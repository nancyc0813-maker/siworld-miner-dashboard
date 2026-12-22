"""Polls the miner, keeps history, evaluates alerts and broadcasts snapshots to the browser."""
import collections
import glob
import json
import os
import shutil
import threading
import subprocess
import time
import urllib.request

from . import __version__, economics, localstats, parsers, why
from .alerts import Alerts, is_wsl
from .throttle import Throttle
from .winmetrics import MachineMetrics
from . import wallet as wallet_mod
from .miner import validate_address

UA = "siworld-miner-dashboard/%s (+https://github.com/nancyc0813-maker/siworld-miner-dashboard)" % __version__


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(4 * 1024 * 1024).decode("utf-8"))


def syncing(st):
    """True while the miner is starting or catching up (no height yet, height 0, or well behind the network).
    The dashboard's optional CPU limit must not slow this stage: a throttled first sync stalled on a laptop."""
    if not st or not st.get("running"):
        return False
    if st.get("phase") in ("starting", "waiting_for_current_peer_tip"):
        return True
    h, tip = st.get("local_height"), st.get("tip")
    if not h:
        return True
    return isinstance(tip, int) and isinstance(h, int) and tip - h > 3



_L3 = {}


def recommend(st, l3_kib=None, temp_component=False):
    """1.1.7 (owner): what this PC should use, from its own hardware. New installs get it set once
    automatically (auto_tune); afterwards it is only shown as a suggestion next to each setting.
      threads  - the official recommendation, but no more than the L3 cache holds (RandomX: about 2 MiB per thread)
      randomx  - the official recommendation (fast when there is enough memory, else light)
      max_temp_c - with a real temperature: 95 C (Intel desktop CPUs are rated to 100 C) or 90 C for AMD"""
    hw = (st or {}).get("hardware") or {}
    out = {}
    rec = hw.get("recommended_threads")
    fit = max(1, l3_kib // 2048) if l3_kib else None
    if rec or fit:
        n = min(x for x in (rec, fit) if x)
        out["threads"] = {"value": int(n), "why": "cache" if fit and (not rec or fit < rec) else "official",
                          "official": rec, "fit": fit, "l3_mib": round(l3_kib / 1024) if l3_kib else None}
    if hw.get("recommended_mode") in ("fast", "light"):
        out["randomx"] = {"value": hw["recommended_mode"], "why": hw.get("mode_reason") or "official"}
    if temp_component:
        amd = "AMD" in str(hw.get("cpu_model") or "").upper()
        out["max_temp_c"] = {"value": 90 if amd else 95, "why": "amd" if amd else "intel"}
    return out


def l3_cache_kib():
    """Size of the CPU's L3 cache in KiB (Linux sysfs, else /proc/cpuinfo), or None. Read once."""
    if "v" in _L3:
        return _L3["v"]
    v = None
    try:
        base = "/sys/devices/system/cpu/cpu0/cache"
        for d in sorted(os.listdir(base)):
            try:
                with open(os.path.join(base, d, "level")) as f:
                    if f.read().strip() != "3":
                        continue
                with open(os.path.join(base, d, "size")) as f:
                    txt = f.read().strip().upper()
                n = int("".join(ch for ch in txt if ch.isdigit()) or 0)
                v = n * 1024 if txt.endswith("M") else n
                break
            except (OSError, ValueError):
                continue
    except OSError:
        pass
    if not v:
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.lower().startswith("cache size"):
                        v = int("".join(ch for ch in line.split(":", 1)[1] if ch.isdigit()) or 0) or None
                        break
        except OSError:
            pass
    _L3["v"] = v if v and v >= 512 else None
    return _L3["v"]

ARCHIVE_MAX_BYTES = 300 * 1024 * 1024


def archive_block_events(src_dir, dst_dir, max_bytes=ARCHIVE_MAX_BYTES):
    """Keep a copy of the official node's block-event files (owner decision 2026-12-10: the SIWORLD team asked for
    before/after logs). Copies a file again only when it grew; stops at max_bytes in total. Public block data only."""
    try:
        names = sorted(n for n in os.listdir(src_dir) if n.startswith("native-block-events-") and n.endswith(".jsonl"))
    except OSError:
        return 0
    os.makedirs(dst_dir, exist_ok=True)
    total = sum(os.path.getsize(os.path.join(dst_dir, n)) for n in os.listdir(dst_dir))
    copied = 0
    for n in names:
        src, dst = os.path.join(src_dir, n), os.path.join(dst_dir, n)
        try:
            size = os.path.getsize(src)
            have = os.path.getsize(dst) if os.path.exists(dst) else 0
            if size <= have or total - have + size > max_bytes:
                continue
            shutil.copyfile(src, dst + ".tmp")
            os.replace(dst + ".tmp", dst)
            total += size - have
            copied += 1
        except OSError:
            continue
    return copied


def archive_state(src_dir, dst_dir):
    """What the block-event backup holds now (shown on the Network page and in reports, so the copy promised to the
    SIWORLD team can be checked on every PC): files in the node folder, files and MB kept, newest copy time."""
    def files(d):
        try:
            return [os.path.join(d, n) for n in os.listdir(d) if n.startswith("native-block-events-") and n.endswith(".jsonl")]
        except OSError:
            return []
    kept = files(dst_dir)
    return {"src_files": len(files(src_dir)), "files": len(kept),
            "mb": round(sum(os.path.getsize(p) for p in kept) / 1024 ** 2, 1),
            "last": int(max((os.path.getmtime(p) for p in kept), default=0) * 1000) or None, "checked": int(time.time() * 1000)}


class Collector:
    def __init__(self, cfg, miner, store):
        self.cfg, self.miner, self.store = cfg, miner, store
        self.clients = set()
        self.clients_lock = threading.Lock()
        self.logs = collections.deque(maxlen=4000)
        # the miner's own last output lines (not systemd's), so a report can say WHY a miner does not start (1.1.6)
        self.miner_tail = collections.deque(maxlen=5)
        self.log_id = 0
        self.snapshot = {}
        self.public = {"stats": None, "blocks": [], "error": None, "fetched": None}
        self.local_blocks = collections.deque(maxlen=400)  # accepted block times seen by this node
        # 2.0.6: keep network numbers when siworld.io is down. The last good siworld.io reading survives a restart
        # (shown with its age), and the node's own cumulative work gives a local estimate (localstats.py).
        self.work_samples = []
        try:
            ws = self.store.kv_get("work_samples") or []
            self.work_samples = [list(x) for x in ws if isinstance(x, (list, tuple)) and len(x) == 3][-80:]
            pc = self.store.kv_get("public_cache") or {}
            if isinstance(pc, dict) and isinstance(pc.get("stats"), dict) and pc.get("fetched"):
                self.public = {"stats": pc["stats"], "blocks": [], "error": None, "fetched": float(pc["fetched"])}
        except Exception:  # noqa: BLE001 - an old or damaged value only means no head start
            pass
        self._pow_prev = None        # (run_id, pow_attempts, ts) for the effective hashrate
        # stops of the miner (any phase other than mining while running), last hour: (start_ms, end_ms, block_came)
        self.stops = collections.deque(maxlen=600)
        self._stop_open = None       # (start_ms, height at start)
        self._load_stops()
        # 2.0.2: a miner the user stopped stays stopped after a PC/WSL restart. Users who pressed "stop" on 2.0.1 or
        # earlier only stopped the unit; disable it once so the next restart does not start it again.
        try:
            if str(self.store.kv_get("user_stopped") or "0") == "1" and hasattr(self.miner, "_systemctl"):
                self.miner._systemctl("disable")
        except Exception:  # noqa: BLE001
            pass
        self.prev_cpu = None
        self.prev_proc = None
        self.static = {}
        self.intentional_until = 0
        self.last_watchdog_text = None
        self.alerts = Alerts(cfg, store, self.broadcast)
        self.metrics = miner.demo_metrics() if miner.demo else MachineMetrics(cfg)
        self.throttle = Throttle(cfg, store, self.broadcast, lambda: self._pid, None)
        self.throttle.pid_fn = lambda: self._pid
        self.throttle.dry = miner.demo
        # 2.0.3 (audit H3): nothing in the dashboard starts a miner the user stopped
        self.throttle.may_start = lambda: str(self.store.kv_get("user_stopped") or "0") != "1"
        self.throttle.set_threads = lambda v: self.control("threads", v, source="steady")
        self.throttle.job_busy = lambda: bool(self.miner.job and self.miner.job.get("state") == "running")
        self._pid = None
        self.wallet = wallet_mod.WalletServer(cfg, os.path.join(cfg.data_dir, "official-wallet"))
        self.wallet_lock = threading.Lock()
        self.stop_evt = threading.Event()
        self.started = time.time()
        self.first = True

    # ---------- pub/sub ----------
    def subscribe(self, q):
        with self.clients_lock:
            self.clients.add(q)

    def unsubscribe(self, q):
        with self.clients_lock:
            self.clients.discard(q)

    def broadcast(self, kind, data):
        with self.clients_lock:
            for q in list(self.clients):
                try:
                    q.put_nowait((kind, data))
                except Exception:  # noqa: BLE001 - slow client, drop
                    pass

    def add_log(self, ts_ms, source, level, text, push=True):
        self.log_id += 1
        e = {"id": self.log_id, "ts": ts_ms, "src": source, "lvl": level, "text": text}
        self.logs.append(e)
        if push:
            self.broadcast("log", e)
        return e

    # ---------- static info (refreshed every few minutes) ----------
    def refresh_static(self):
        pkg = self.miner.package_info()
        ver = self.miner.version()
        verify = self.miner.verify_network()
        build = (pkg or {}).get("build") or {}
        self.static = {
            "package": pkg,
            "version": ver,
            "verify_network": verify,
            "binary_matches_build": (ver.get("binary_sha256") == build.get("binary_sha256")) if ver.get("binary_sha256") and build.get("binary_sha256") else None,
            "address_full": self.miner.address(),
            "wsl": is_wsl(),
            "dashboard_version": self._running_version(),
            "service_name": self.cfg["service"],
            "miner_bin": self.cfg["miner_bin"],
            "demo": self.miner.demo,
            # where the official fix would move chain.redb & co. from (relative to the miner folder; read-only check)
            "chain_dirs": self._chain_dirs_rel(),
            "refreshed": int(time.time() * 1000),
        }

    def _temp_status(self):
        try:
            from . import wintemp
            return wintemp.status()
        except Exception:  # noqa: BLE001
            return None

    def _chain_dirs_rel(self):
        try:
            home = self.miner.home.rstrip("/")
            return [os.path.relpath(d, home) for d in self.miner.chain_dirs()]
        except Exception:  # noqa: BLE001 - demo miner or unreadable folder
            return None

    @staticmethod
    def _running_version():
        from .whatsnew import running
        return running()

    # ---------- public network stats ----------
    def public_loop(self):
        while not self.stop_evt.is_set():
            pc = self.cfg["public_stats"]
            if self.miner.demo:
                stats, blocks = self.miner.demo_public_stats()
                self.public = {"stats": stats, "blocks": blocks, "error": None, "fetched": time.time()}
                self.broadcast("chain", self.public_view())
            elif pc.get("enabled"):
                base = pc.get("base_url", "https://siworld.io").rstrip("/")
                net = ((self.static.get("package") or {}).get("network") or {})
                pins = {"network": net.get("network_id"), "genesis": net.get("genesis_id")}
                try:
                    stats = parsers.parse_mining_stats(_get_json(base + "/chain/testnet/v1/mining-stats"), pins)
                    try:
                        blocks = parsers.parse_explorer_blocks(_get_json(base + "/chain/testnet/v1/explorer"))
                    except Exception:  # noqa: BLE001
                        blocks = self.public.get("blocks") or []
                    self.public = {"stats": stats, "blocks": blocks, "error": None, "fetched": time.time()}
                    try:
                        self.store.kv_set("public_cache", {"stats": stats, "fetched": self.public["fetched"]})
                    except Exception:  # noqa: BLE001
                        pass
                except Exception as e:  # noqa: BLE001
                    self.public["error"] = "%s: %s" % (type(e).__name__, str(e)[:160])
                self.broadcast("chain", self.public_view())
            self.stop_evt.wait(max(20, int(pc.get("interval_seconds", 60))))

    def demo_refresh(self):
        stats, blocks = self.miner.demo_public_stats()
        self.public = {"stats": stats, "blocks": blocks, "error": None, "fetched": time.time()}
        self.broadcast("chain", self.public_view())

    PUBLIC_FRESH_S = 600   # siworld.io numbers older than this give way to the local node's own estimate

    def _network_stats(self, node):
        """-> (stats, source). source: "siworld" (fresh or the last good reading when no local estimate exists yet)
        or "local" (siworld.io failing or older than 10 minutes, estimate from this node's chain)."""
        try:
            if node and node.get("height") is not None and node.get("cumulative_work") is not None:
                if localstats.add_sample(self.work_samples, node.get("height"), node.get("cumulative_work"),
                                         node.get("updated_unix_ms") or int(time.time() * 1000)):
                    self.store.kv_set("work_samples", self.work_samples)
        except Exception:  # noqa: BLE001
            pass
        pub = self.public.get("stats") or {}
        fetched = self.public.get("fetched")
        fresh = bool(pub) and fetched and (time.time() - fetched) <= self.PUBLIC_FRESH_S
        if fresh or self.miner.demo:
            return pub, "siworld"
        try:
            bt = {b["height"]: b["ts"] for b in self.local_blocks if b.get("height") is not None and b.get("ts")}
            loc = localstats.estimate(self.work_samples, bt, pub.get("target_interval_seconds") or 300)
        except Exception:  # noqa: BLE001
            loc = None
        if loc:
            for k in ("holder_pool_atoms", "voyager_blocks", "holder_blocks"):   # only siworld.io knows these
                if pub.get(k) is not None:
                    loc[k] = pub[k]
            return loc, "local"
        return pub, ("siworld" if pub else None)

    def public_view(self):
        p = dict(self.public)
        p["local_blocks"] = list(self.local_blocks)[-150:]
        return p

    # ---------- system ----------
    def system(self, pid):
        cur = parsers.parse_proc_stat(_read("/proc/stat"))
        pct = parsers.cpu_percent(self.prev_cpu, cur) if self.prev_cpu else {}
        self.prev_cpu = cur
        cores = [pct.get("cpu%d" % i) for i in range(len([k for k in cur if k != "cpu"]))]
        mem = parsers.parse_meminfo(_read("/proc/meminfo"))
        load = _read("/proc/loadavg").split()[:3]
        up = _read("/proc/uptime").split()
        proc = {"pid": pid, "rss": None, "threads": None, "cpu_pct": None}
        if pid:
            st = _read("/proc/%d/status" % pid)
            for line in st.splitlines():
                if line.startswith("VmRSS:"):
                    proc["rss"] = int(line.split()[1]) * 1024
                elif line.startswith("Threads:"):
                    proc["threads"] = int(line.split()[1])
            # how much of the miner's memory is on huge pages (RandomX is much faster on them)
            for line in _read("/proc/%d/smaps_rollup" % pid).splitlines():
                if line.startswith("AnonHugePages:"):
                    proc["huge_pages_bytes"] = int(line.split()[1]) * 1024
            s = _read("/proc/%d/stat" % pid)
            if s:
                f = s.rsplit(")", 1)[-1].split()
                ticks = int(f[11]) + int(f[12])
                t = time.monotonic()
                if self.prev_proc and self.prev_proc[0] == pid:
                    dt = t - self.prev_proc[2]
                    hz = os.sysconf("SC_CLK_TCK")
                    ncpu = max(1, len(cores))
                    if dt > 0:
                        proc["cpu_pct"] = round(100.0 * (ticks - self.prev_proc[1]) / hz / dt / ncpu, 1)
                self.prev_proc = (pid, ticks, t)
        temp = None
        for z in ("/sys/class/thermal/thermal_zone0/temp",):
            v = _read(z).strip()
            if v.isdigit():
                temp = int(v) / 1000.0
        return {"cpu_total": pct.get("cpu"), "cores": cores, "mem": mem,
                "load": [float(x) for x in load] if load else None,
                "uptime_s": float(up[0]) if up else None, "temp_c": temp, "proc": proc}

    # ---------- main poll ----------
    def poll_logs(self):
        for e in self.miner.journal():
            lvl = "error" if e["prio"] is not None and e["prio"] <= 3 else ("warn" if e["prio"] == 4 else "info")
            self.add_log(e["ts_ms"], "journal", lvl, "%s: %s" % (e["ident"] or "", e["msg"]))
            if (e["ident"] or "") != "systemd" and (e["msg"] or "").strip():
                self.miner_tail.append(str(e["msg"]).strip())
        now = int(time.time() * 1000)
        for p in self.miner.miner_log():
            lvl = "warn" if parsers.is_watchdog_event(p) else "info"
            self.add_log(None if self.first else now, "miner.log", lvl, p["text"])
            if parsers.is_watchdog_event(p):
                self.last_watchdog_text = p["text"]
                if not self.first:
                    self.broadcast("event", self.store.add_event("watchdog", "warning", {"text": p["text"]}))
        for ev in self.miner.block_events():
            if ev["kind"] == "native-block-durably-accepted":
                self.local_blocks.append({"height": ev["height"], "ts": ev["ts_ms"]})
                self.add_log(ev["ts_ms"], "chain", "info", "Block #%s accepted %s…" % (ev["height"], (ev["block_id"] or "")[:16]), push=not self.first)
            elif ev["kind"] in ("native-event-stream-start", "native-event-stream-end"):
                self.add_log(ev["ts_ms"], "chain", "info", ev["kind"].replace("native-", ""), push=not self.first)
            else:
                self.add_log(ev["ts_ms"], "chain", "debug", "%s h=%s" % (ev["kind"].replace("native-", ""), ev["height"]), push=not self.first)

    def build_snapshot(self):
        st, err = self.miner.status()
        svc = self.miner.service()
        node = self.miner.service_status() if (st and st.get("running")) else {}
        sess = self.miner.session() if (st and st.get("running")) else {}
        pid = (svc or {}).get("main_pid") or sess.get("pid")
        self._pid = pid if (st and st.get("running")) else None
        system = self.system(pid)
        machine = self.metrics.snapshot(system)
        machine["phase"] = (st or {}).get("phase")
        machine["syncing"] = syncing(st)
        hr = (st or {}).get("hashrate") or {}
        machine["hashrate"] = hr.get("current") if hr.get("current") is not None else hr.get("m1")
        active = (svc or {}).get("active_state") in ("active", "activating") if svc else bool(st and st.get("running"))
        try:
            self.throttle.tick(machine, active, bool(st and st.get("running")), (st or {}).get("threads"))
            if st and st.get("running"):
                self.throttle.ensure_low_priority(self._pid)
            if self.miner.demo:
                th = self.throttle
                self.miner.level_factor = 0.02 if th.paused else (1.0 if th.level is None else min(1.0, th.level / 83.0))
        except Exception as e:  # noqa: BLE001
            self.throttle.last_error = "%s: %s" % (type(e).__name__, e)
        stats, pub_source = self._network_stats(node)
        local_h = (st or {}).get("local_height")
        tips = [x for x in (stats.get("height"), node.get("peer_tip"), local_h) if x is not None]
        tip = max(tips) if tips else None
        hr_avg_1h, n1 = self.store.avg_hashrate(3600)
        hr_avg_24h, n24 = self.store.avg_hashrate(86400)
        # what was really hashed per second of wall time (the miner's averages leave out its stops between blocks)
        eff_1h, cov1 = self.store.avg_effective(3600)
        eff_24h, cov24 = self.store.avg_effective(86400)
        eff_1h = eff_1h if cov1 >= 900 else None          # at least 15 minutes counted
        eff_24h = eff_24h if cov24 >= 3600 else None      # at least an hour counted
        hr = ((st or {}).get("hashrate") or {})
        my_hr = eff_1h or hr.get("m10") or hr.get("m1") or hr.get("current")
        est = economics.estimate(my_hr, stats.get("expected_hashes_per_block"), local_h or stats.get("height") or 1,
                                 stats.get("average_block_seconds"), (st or {}).get("reward_mode")) if st and st.get("running") else None
        height_now = local_h or stats.get("height") or 1
        vb = economics.voyager(height_now)
        if str((st or {}).get("reward_mode") or "").lower() == "holder":
            vb = dict(economics.holder(height_now), burn=0, voyager_to_pool=0)
        blocks = []
        # maturity needs a chain height: the local node's, else the public tip, else the last one seen (a stopped
        # miner must not make mined blocks disappear from the totals)
        known_h = local_h or stats.get("height") or getattr(self, "_last_height", None)
        if known_h:
            self._last_height = known_h
        for b in self.store.blocks():
            if str(b.get("mode") or "").lower() == "holder":   # 60% now (pool share not known here) + 4 locked parts
                v = economics.holder(b["height"])
                v = dict(v, burn=0, voyager_to_pool=0)
            else:
                v = economics.voyager(b["height"])
            left = v["available_at"] - known_h if known_h else None
            blocks.append(dict(b, available_sip=v["available"] / economics.ATOMS, burn_sip=v["burn"] / economics.ATOMS,
                               pool_sip=v["voyager_to_pool"] / economics.ATOMS, matures_at=v["available_at"],
                               blocks_left=max(0, left) if left is not None else None))
        started = sess.get("started_ms")
        snap = {
            "ts": int(time.time() * 1000),
            "status": st, "status_error": err, "service": svc, "node": node, "session": sess,
            "system": system,
            "network": {"tip": tip, "local_height": local_h, "public_height": stats.get("height"),
                        "peer_tip": node.get("peer_tip"),
                        "progress": (local_h / tip) if (local_h is not None and tip) else None,
                        "behind": (tip - local_h) if (local_h is not None and tip) else None},
            "public": {k: stats.get(k) for k in ("network_hashrate", "network_hashrate_observed", "average_block_seconds",
                                                  "expected_hashes_per_block", "holder_pool_atoms", "voyager_blocks",
                                                  "holder_blocks", "target_interval_seconds", "as_of")} if stats else None,
            "public_error": self.public.get("error"), "public_source": pub_source,
            "local_window_blocks": stats.get("window_blocks") if pub_source == "local" else None, "public_enabled": bool(self.cfg["public_stats"].get("enabled") or self.miner.demo),
            "economics": {"estimate": est, "block": {k: v / economics.ATOMS if isinstance(v, int) and k not in ("available_at",) else v for k, v in vb.items()},
                          "next_change": economics.next_subsidy_change(height_now), "blocks": blocks,
                          "matured_sip": sum(b["available_sip"] for b in blocks if b["blocks_left"] == 0),
                          "pending_sip": sum(b["available_sip"] for b in blocks if b["blocks_left"] != 0),
                          "maturity_blocks": economics.MATURITY_BLOCKS},
            "hr_avg_1h": hr_avg_1h, "hr_avg_1h_n": n1, "hr_avg_24h": hr_avg_24h,
            "hr_eff_1h": eff_1h, "hr_eff_24h": eff_24h, "stops_1h": self.stops_view(),
            "public_age_s": (int(time.time() - self.public["fetched"]) if (self.public.get("fetched") and pub_source == "siworld") else None),
            "uptime_ms": (int(time.time() * 1000) - started) if started else None,
            "job": self.miner.job, "intentional_stop": time.time() < self.intentional_until,
            "user_stopped": str(self.store.kv_get("user_stopped") or "0") == "1",
            "last_watchdog_text": self.last_watchdog_text,
            "network_tip": tip, "sip_per_block": round(vb["available"] / economics.ATOMS, 4),
            "static": self.static,
            "throttle": self.throttle.view(),
            "setup": self.setup_view(st, svc),
            "health": self.health_view(st, local_h, tip),
            "recommend": recommend(st, l3_cache_kib(), bool((self._temp_status() or {}).get("installed"))),
            "miner_update": self.updater.view() if getattr(self, "updater", None) else None,
            "hotfix": self.hotfix.view() if getattr(self, "hotfix", None) else None,
            "block_archive": getattr(self, "archive", None),
            "temp_component": self._temp_status(),
            "miner_tail": list(self.miner_tail),
            "report": self.reporter.view() if getattr(self, "reporter", None) else None,
        }
        # why the miner is not mining, in the desktop app's diagnosis codes (overview banner)
        snap["not_mining"] = why.not_mining(snap)
        return snap

    # ---------- problems the user should fix (shown as banners with a one-click fix) ----------
    def auto_resync(self, health, now=None, snap=None):
        """Run the official fix for 0.1.0 chain data (SIWORLD e-mail 2026-12-10) without the user having to find a
        button, in both cases the team named: stuck at height 0 for a long time, or exiting at start until systemd
        gives up (svc failed, exit code). Never for a miner the user stopped, never before setup, once per PC
        (a kept old-data-*/.stuck-* folder means it was done), at most once a day, never during another action."""
        mins = int(self.cfg.get("auto_resync_minutes", 90) or 0)
        if not mins:
            return False
        h0 = (health or {}).get("stuck_h0")
        s = snap or {}
        svc = s.get("service") or {}
        # 1.1.7 review: "the user stopped it" is kept until the user starts it again (not only 10 minutes), and a miner
        # the throttle stopped is not a start failure
        user_stopped = bool(s.get("intentional_stop")) or str(self.store.kv_get("user_stopped") or "0") == "1"
        start_fail = (svc.get("active_state") == "failed" and svc.get("result") == "exit-code"
                      and not user_stopped and not (s.get("throttle") or {}).get("stopped_by_throttle")
                      and (s.get("setup") or {}).get("configured") is not False and bool(s))
        if user_stopped:
            return False
        if not (start_fail or (h0 and h0.get("minutes", 0) >= mins)):
            return False
        now = now or time.time()
        home = getattr(self.miner, "home", None)
        if home and (glob.glob(home.rstrip("/") + ".stuck-*") or glob.glob(os.path.join(home, "old-data-*"))
                     or glob.glob(os.path.join(home, "*", "old-data-*"))):
            return False
        last = float(self.store.kv_get("auto_resync_at") or 0)
        if (last and now - last < 86400) or (self.miner.job and self.miner.job.get("state") == "running"):
            return False
        if self._miner_update_running():    # never at the same time as an official miner update
            return False
        self.store.kv_set("auto_resync_at", int(now))
        ok, msg = self.control("resync", None, source="auto")
        self.broadcast("event", self.store.add_event("auto_resync" if ok else "auto_resync_skip", "warning" if ok else "error",
                                                     {"why": "start_fail" if start_fail else "stuck_h0",
                                                      "minutes": (h0 or {}).get("minutes"), "started": ok, "msg": msg,
                                                      "log": list(getattr(self, "miner_tail", []))[-3:] if start_fail else None}))
        return ok

    def _pickup_install_flag(self):
        """A new install configured by the installer (desktop app, preset address) leaves auto-tune-pending in the
        data folder: set that PC up once (auto_tune). An install that was ever tuned or kept is never touched."""
        flag = os.path.join(self.cfg.data_dir, "auto-tune-pending")
        if not os.path.exists(flag):
            return
        if self.store.kv_get("auto_tune") is None:
            self.store.kv_set("auto_tune", "pending")
        try:
            os.remove(flag)
        except OSError:
            pass

    def auto_tune(self, snap):
        """Once, for a new install only (owner 2026-12-10): apply this PC's recommended threads (and the temperature
        limit for AMD CPUs) when the miner is configured and has reported its hardware. Existing installs are never
        changed; they only see suggestions. Logged like any other settings change (source "auto")."""
        if self.store.kv_get("auto_tune") != "pending":
            return False
        st = snap.get("status") or {}
        if not st.get("running") or st.get("phase") in (None, "unconfigured", "starting") or syncing(st):
            return False                    # never interrupt the first sync with a restart
        if not ((st.get("hardware") or {}).get("recommended_threads")):
            return False                    # wait until the miner has reported its hardware
        if self.miner.job and self.miner.job.get("state") == "running":
            return False
        rec = snap.get("recommend") or {}
        self.store.kv_set("auto_tune", "done")
        changes = []
        th = (rec.get("threads") or {}).get("value")
        if th and st.get("threads") and int(st["threads"]) != int(th):
            ok, _msg = self.control("threads", str(th), source="auto")
            if ok:
                changes.append({"key": "threads", "from": st.get("threads"), "to": th})
        tc = self.cfg["throttle"]
        tl = (rec.get("max_temp_c") or {}).get("value")
        if tl and tc.get("max_temp_c") == 95 and tl != 95:
            tc["max_temp_c"] = tl
            self.cfg.save()
            changes.append({"key": "max_temp_c", "from": 95, "to": tl})
        summary = ", ".join("%s %s→%s" % (c["key"], c["from"], c["to"]) for c in changes) or "-"
        self.broadcast("event", self.store.add_event("auto_tune", "info", {"changes": changes, "summary": summary}))
        return True

    def _clear_user_stop(self, svc, now=None):
        # 2.0.3 (audit H3): "stop" also disables the unit, so only a deliberate start (the dashboard's or the desktop
        # app's Start, which enable it again) brings it back. A miner that runs while still disabled was started by
        # something else and does not cancel the user's stop.
        if ((svc or {}).get("active_state") == "active" and (now or time.time()) >= self.intentional_until
                and (svc or {}).get("unit_file_state", "enabled") == "enabled"
                and str(self.store.kv_get("user_stopped") or "0") == "1"):
            self.store.kv_set("user_stopped", 0)

    ENFORCE_STOP_EVERY_S = 60

    def _enforce_user_stop(self, svc, now=None):
        """2.0.5 patch 4: a miner the user stopped stays stopped. Something else started it behind the Stop button
        (field case: the official-miner update finished and started the miner it had stopped before the user pressed
        Stop). Running while the unit is still disabled is exactly that case: a deliberate Start enables the unit.
        Returns True when it stopped the miner again."""
        svc = svc or {}
        if getattr(self.miner, "demo", False) or str(self.store.kv_get("user_stopped") or "0") != "1":
            return False
        if svc.get("active_state") not in ("active", "activating") or svc.get("unit_file_state") != "disabled":
            return False
        job = getattr(self.miner, "job", None)
        if job and job.get("state") == "running":      # the user's own Stop (or another action) is still at work
            return False
        now = now or time.time()
        if now - getattr(self, "_enforced_stop_at", 0) < self.ENFORCE_STOP_EVERY_S:
            return False
        ok, msg = self.miner.control("service", "stop")
        if not ok:
            return False
        self._enforced_stop_at = now
        self.intentional_until = now + 600
        self.broadcast("event", self.store.add_event("user_stop_enforced", "warning",
                                                     {"update_running": self._miner_update_running()}))
        return True

    def _miner_update_running(self):
        u = (getattr(getattr(self, "updater", None), "state", None) or {}).get("running")
        if not u:
            return False
        try:
            return subprocess.run(["systemctl", "--user", "is-active", "--quiet", u], timeout=10,
                                  capture_output=True, stdin=subprocess.DEVNULL).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def health_view(self, st, local_h, tip):
        now = time.time()
        out = {}
        running = bool(st and st.get("running"))
        # official known limitation: an old data directory can stay at height 0 after an upgrade
        phase = (st or {}).get("phase")
        if self.store.kv_get("h0_phase") != phase:   # any phase change restarts the timer
            self.store.kv_set("h0_phase", phase)
            self.store.kv_set("h0_since", 0)
        if running and not local_h and tip and tip > 50:
            since = self.store.kv_get("h0_since")
            if not since:
                since = int(now)
                self.store.kv_set("h0_since", since)
            mins = int((now - int(since)) / 60)
            # first sync after a fresh start can legitimately sit at 0 for 30-40 minutes: alert after 60
            out["stuck_h0"] = {"minutes": mins, "tip": tip, "alert": mins >= 60}
        elif self.store.kv_get("h0_since"):
            self.store.kv_set("h0_since", 0)   # height moved, or the miner is not running
        th = (st or {}).get("threads")
        thr = getattr(self, "throttle", None)
        if thr is not None and getattr(thr, "ours", None) and getattr(thr, "full_threads", None):
            th = thr.full_threads        # 2.0.5 steady speed: judge her own setting, not the fewer threads it runs
        rec = ((st or {}).get("hardware") or {}).get("recommended_threads")
        l3 = l3_cache_kib()
        fit = max(1, l3 // 2048) if l3 else None
        best = min(x for x in (rec, fit) if x) if (rec or fit) else None
        # "too few threads" only below half of what this PC should use (cache included), never after auto_tune
        if running and th and best and th < max(1, best // 2):
            out["threads_low"] = {"threads": th, "recommended": best}
        # RandomX needs about 2 MiB of L3 cache per mining thread (RandomX README FAQ); more threads than the
        # cache can hold usually add nothing or slow the PC down. Only a suggestion: the user decides.
        # memory nearly full while mining: the PC gets slow. Official needs (siworld.io/mining.html): fast mode
        # 16 GiB installed, light 12 GiB. Suggest light only when running fast; the user decides.
        hw = (st or {}).get("hardware") or {}
        avail = hw.get("effective_available_memory_bytes") or hw.get("available_memory_bytes")
        if running and isinstance(avail, (int, float)) and avail < 1.5 * 1024 ** 3:
            out["mem_low"] = {"avail_gb": round(avail / 1024 ** 3, 1), "mode": (st or {}).get("randomx_mode")}
        # 1.1.7: light mode (not enough memory for fast). Official: Fast needs 12 GiB available inside WSL; for Windows
        # siworld.io/mining.html recommends 24 GB or more installed. A hint only; nothing is changed.
        if running and (st or {}).get("randomx_mode") == "light":
            tot = hw.get("total_memory_bytes")
            out["light_mode"] = {"linux_gb": round(tot / 1024 ** 3, 1) if isinstance(tot, (int, float)) else None}
        l3 = l3_cache_kib()
        if running and th and l3:
            fit = max(1, l3 // 2048)
            if th > fit:
                out["threads_over_cache"] = {"threads": th, "fit": fit, "l3_mib": round(l3 / 1024)}
        return out

    # ---------- first-run setup (public payout address only) ----------
    def setup_view(self, st, svc):
        phase = (st or {}).get("phase")
        installed = self.miner.demo or os.path.exists(self.cfg.miner_bin)
        return {"miner_installed": installed, "configured": bool(st) and phase != "unconfigured",
                "needs_setup": bool(installed and st and phase == "unconfigured"),
                "service_installed": bool(self.miner.demo or (svc or {}).get("load_state") == "loaded"),
                "wallet": self.wallet.state(), "done": bool(self.cfg.get("setup_done"))}

    def setup_apply(self, address, profile, start):
        ok, why = validate_address(address)
        if not ok:
            return False, "invalid address (%s)" % why
        st = (self.snapshot.get("status") or {})
        configured = bool(st) and st.get("phase") != "unconfigured"
        ok, msg = self.miner.setup_address(address, configured, bool(start))
        if not ok:
            return False, msg
        tc = self.cfg["throttle"]
        before = {"profile": tc.get("profile"), "enabled": tc.get("enabled")}
        if profile in ("smart", "max", "balanced", "eco"):
            tc["profile"] = profile
            tc["enabled"] = True
        else:                       # "official": no tool limit (default)
            tc["enabled"] = False
        self.cfg.data["setup_done"] = True
        if not configured:
            # a brand-new install: set it up for this PC once the miner has reported its hardware (auto_tune)
            self.store.kv_set("auto_tune", "pending")
        self.cfg.save()
        changes = [{"key": k, "from": before[k], "to": tc.get(k)} for k in before if before[k] != tc.get(k)]
        if changes:     # the first-run wizard's choice goes into the log like any other settings change
            self.broadcast("event", self.store.add_event("throttle", "info", {"action": "config", "profile": tc.get("profile"),
                                                                              "enabled": tc.get("enabled"), "changes": changes, "source": "setup"}))
        if start:
            self.intentional_until = 0
            self.store.kv_set("user_stopped", 0)
        self.broadcast("event", self.store.add_event("control", "info", {"action": "setup", "value": "address %s…%s" % (address[:8], address[-4:]), "source": "setup"}))
        return True, msg

    def wallet_open(self):
        """Fetch (once) + serve the OFFICIAL web wallet on a separate loopback port. No keys are touched here."""
        with self.wallet_lock:
            if not wallet_mod.available(self.wallet.root):
                if self.miner.demo:
                    return False, "demo mode: the official wallet is not downloaded", self.wallet.state()
                try:
                    wallet_mod.fetch_official(self.wallet.root)
                except Exception as e:  # noqa: BLE001
                    return False, "download failed: %s" % e, self.wallet.state()
            if not self.wallet.ensure():
                return False, "could not start the local wallet server (port %s busy?)" % self.wallet.port, self.wallet.state()
            return True, "ok", self.wallet.state()

    def stops_view(self, now_ms=None):
        """The miner's stops in the last hour: how many, seconds, and those after which no new block came in."""
        now_ms = now_ms or int(time.time() * 1000)
        cut = now_ms - 3600 * 1000
        done = [x for x in self.stops if x[1] >= cut]
        sec = sum((e - max(s, cut)) / 1000.0 for s, e, _ in done)
        nob = [x for x in done if not x[2]]
        return {"n": len(done), "sec": round(sec), "nob_n": len(nob),
                "nob_sec": round(sum((e - max(s, cut)) / 1000.0 for s, e, _ in nob))}

    def track_stop(self, st, now_ms):
        """Open a stop when the running miner leaves 'mining', close it when it is back; a stop after which the
        height did not move is one where no new block arrived (the node waited for a block it never got)."""
        running, phase, h = st.get("running"), st.get("phase"), st.get("local_height")
        if running and phase and phase != "mining":
            if self._stop_open is None:
                self._stop_open = (now_ms, h)
        elif self._stop_open is not None:
            start, h0 = self._stop_open
            self._stop_open = None
            if running and phase == "mining":
                self.stops.append((start, now_ms, h is not None and h0 is not None and h > h0))
                self._save_stops(now_ms)

    # 2.0.1 (owner 2026-12-11): a dashboard restart must not reset "stops in the last hour"; keep them in the store
    def _save_stops(self, now_ms):
        store = getattr(self, "store", None)
        if store is None:
            return
        cut = now_ms - 3600 * 1000
        try:
            store.kv_set("stops_1h", [[s, e, bool(b)] for s, e, b in self.stops if e >= cut])
        except Exception:  # noqa: BLE001 - the counter is a display aid; never break the collector loop
            pass

    def _load_stops(self, now_ms=None):
        store = getattr(self, "store", None)
        if store is None:
            return
        now_ms = now_ms or int(time.time() * 1000)
        cut = now_ms - 3600 * 1000
        try:
            saved = store.kv_get("stops_1h", []) or []
        except Exception:  # noqa: BLE001
            saved = []
        for x in saved:
            if isinstance(x, list) and len(x) == 3 and isinstance(x[0], (int, float)) and isinstance(x[1], (int, float)) \
                    and x[0] <= x[1] <= now_ms and x[1] >= cut:
                self.stops.append((int(x[0]), int(x[1]), bool(x[2])))

    def record(self, snap):
        st = snap["status"] or {}
        hr = st.get("hashrate") or {}
        mem = snap["system"]["mem"]
        self.track_stop(st, snap["ts"])
        pow_d = dt_ms = None
        pa, run = st.get("pow_attempts"), st.get("run_id")
        if st.get("running") and isinstance(pa, (int, float)):
            prev = self._pow_prev
            if prev and prev[0] == run and pa >= prev[1] and 0 < snap["ts"] - prev[2] <= 120000:
                pow_d, dt_ms = int(pa - prev[1]), int(snap["ts"] - prev[2])
            self._pow_prev = (run, pa, snap["ts"])
        else:
            self._pow_prev = None
        self.store.add_sample({
            "pow_d": pow_d, "dt_ms": dt_ms,
            "ts": snap["ts"], "hr": hr.get("current"), "hr1": hr.get("m1"), "hr10": hr.get("m10"),
            "height": st.get("local_height"), "tip": snap["network"]["tip"], "peers": st.get("connections"),
            "cpu": snap["system"]["cpu_total"],
            "mem_used": (mem["total"] - mem["available"]) if mem.get("total") and mem.get("available") else None,
            "rss": st.get("miner_rss_bytes") or snap["system"]["proc"]["rss"], "running": st.get("running"),
            "sys_cpu": (snap.get("throttle") or {}).get("metrics", {}).get("cpu_total"),
            "others": (snap.get("throttle") or {}).get("metrics", {}).get("others_cpu"),
            # 1.1.7 (audit): CPU temperature kept with every sample (raw reading, and the 30 s average the throttle uses)
            "temp": (snap.get("throttle") or {}).get("metrics", {}).get("cpu_temp"),
            "temp_avg": (snap.get("throttle") or {}).get("cpu_temp_avg"),
            "level": None if not (snap.get("throttle") or {}).get("enabled") or (snap.get("throttle") or {}).get("status") in ("standby", "off")
            else (0 if snap["throttle"]["paused"] else (100 if snap["throttle"]["level"] is None else snap["throttle"]["level"])),
        })
        # found blocks
        mined, h = st.get("session_mined_blocks"), st.get("session_last_mined_height")
        if mined and h and self.store.add_block(h, st.get("last_mined_unix_ms") or snap["ts"], st.get("run_id"), st.get("reward_mode"), "status"):
            self.broadcast("event", self.store.add_event("block_found", "success", {"height": h}))
            self.broadcast("block_found", {"height": h})
        # state-change events for the timeline
        prev = self.snapshot or {}
        pst, psvc = prev.get("status") or {}, prev.get("service") or {}
        svc = snap["service"] or {}
        if prev and psvc.get("active_state") != svc.get("active_state") and svc.get("active_state"):
            sev = "error" if svc.get("active_state") == "failed" else ("warning" if svc.get("active_state") != "active" else "success")
            self.broadcast("event", self.store.add_event("service", sev, {"from": psvc.get("active_state"), "to": svc.get("active_state")}))
        # 1.1.7 review: the desktop app and a reboot start the miner without the dashboard's Start button; once the
        # miner really runs again, it is no longer "stopped by the user" (else the automatic repair would never run)
        self._clear_user_stop(svc)
        self._enforce_user_stop(svc)
        if prev and pst.get("watchdog_restarts") is not None and (st.get("watchdog_restarts") or 0) > pst["watchdog_restarts"]:
            self.broadcast("event", self.store.add_event("watchdog_restart", "warning", {"count": st["watchdog_restarts"]}))
        if prev and pst.get("phase") != st.get("phase") and st.get("phase") and pst.get("phase"):
            self.broadcast("event", self.store.add_event("phase", "info", {"from": pst.get("phase"), "to": st.get("phase")}))
        if prev and pst.get("run_id") and st.get("run_id") and pst["run_id"] != st["run_id"]:
            self.broadcast("event", self.store.add_event("new_run", "info", {"run_id": st["run_id"][:12]}))

    def run(self):
        self.refresh_static()
        self._pickup_install_flag()
        self.metrics.start()
        if not self.miner.demo:
            try:
                if self.throttle.write_dropin():
                    self.store.add_event("throttle", "info", {"action": "dropin", "text": "miner unit drop-in updated (applies on next miner start)"})
            except OSError as e:
                self.throttle.last_error = "drop-in: %s" % e
        threading.Thread(target=self.public_loop, daemon=True).start()
        from .autoupdate import MinerUpdater
        self.updater = MinerUpdater(self.cfg, self.miner, self.store, self.broadcast, self.stop_evt)
        threading.Thread(target=self.updater.loop, daemon=True).start()
        from .hotfix import HotUpdater
        self.hotfix = HotUpdater(self.cfg, self.store, self.stop_evt, demo=self.miner.demo,
                                 busy=lambda: bool(self.miner.job and self.miner.job.get("state") == "running"),
                                 install_id=lambda: self.store.kv_get("report_id"))
        threading.Thread(target=self.hotfix.loop, daemon=True).start()
        if not self.miner.demo:
            from .report import Reporter
            self.reporter = Reporter(self.cfg, self.store, lambda: self.snapshot, self.stop_evt)
            self.throttle.on_mismatch = lambda info: self.reporter.problem("limit_not_holding", **info)
            threading.Thread(target=self.reporter.loop, daemon=True).start()
        self.first = True
        self.poll_logs()
        self.first = False
        if not self.store.kv_get("installed"):
            self.store.kv_set("installed", int(time.time() * 1000))
            self.store.kv_set("whatsnew_seen", self._running_version())   # a fresh install has no update to announce
            self.store.add_event("dashboard", "info", {"text": "dashboard started for the first time"})
        else:
            self.store.add_event("dashboard", "info", {"text": "dashboard started"})
        _dv = self._running_version()
        _prev = self.store.kv_get("dash_version")
        if _prev != _dv:
            if _prev:   # a fresh install is not an update
                self.store.add_event("dashboard_update", "success", {"from": _prev, "to": _dv})
            self.store.kv_set("dash_version", _dv)
        n = 0
        while not self.stop_evt.is_set():
            t0 = time.time()
            try:
                snap = self.build_snapshot()
                self.record(snap)
                self.alerts.evaluate(snap)
                if not self.miner.demo:
                    self.auto_resync(snap.get("health"), snap=snap)
                    self.auto_tune(snap)
                self.snapshot = snap
                self.broadcast("snapshot", snap)
                self.poll_logs()
                n += 1
                if n % 100 == 0:
                    self.refresh_static()
                if n % 1200 == 0:
                    self.store.prune(int(self.cfg["history_days"]))
                if n % 1200 == 20:      # a minute after start, then hourly
                    if not self.miner.demo:
                        src, dst = os.path.join(self.miner.home, "node"), os.path.join(self.cfg.data_dir, "block-events")
                        archive_block_events(src, dst)
                        self.archive = archive_state(src, dst)
            except Exception as e:  # noqa: BLE001 - keep the loop alive
                self.add_log(int(time.time() * 1000), "dashboard", "error", "collector error: %s: %s" % (type(e).__name__, e))
            self.stop_evt.wait(max(1.0, float(self.cfg["poll_seconds"]) - (time.time() - t0)))

    def control(self, action, value, source="panel"):
        st = (self.snapshot.get("status") or {})
        max_threads = (st.get("hardware") or {}).get("maximum_threads")
        ok, msg = self.miner.control(action, value, max_threads=max_threads)
        if ok and action == "threads" and source not in ("auto", "steady"):
            self.store.kv_set("auto_tune", "done")     # 2.0.3 (audit M3): never overwrite a value the user chose
        if ok and action == "threads" and source != "steady" and getattr(self, "throttle", None) is not None:
            self.throttle.user_set_threads(value)      # 2.0.5: her own choice is her full speed from now on
        if ok and action == "service" and value == "stop" and getattr(self, "throttle", None) is not None:
            # (audit H3a) a stop by the user also ends an overheat stop-pause: cooling down must not start it again
            self.throttle.stopped_by_throttle = False
            self.throttle.paused = False
            self.throttle._save_pause()
        if ok:
            if action != "service" or value in ("stop", "restart"):
                self.intentional_until = time.time() + 600
            if action == "service" and value in ("stop", "start", "restart"):
                self.store.kv_set("user_stopped", 1 if value == "stop" else 0)
            self.broadcast("event", self.store.add_event("control", "info", {"action": action, "value": value, "source": source}))
        return ok, msg
