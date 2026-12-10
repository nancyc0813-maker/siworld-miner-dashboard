"""Anonymous problem reports (1.1.4): what each PC's dashboard measures, sent to the project's own Cloudflare
Worker so a setting that does not hold, or any other mismatch between the dashboard and the PC, is seen on every
PC and fixed in the next forced update.

What is sent (and nothing else): a random install id (no link to the user), versions, CPU model and counts,
miner threads/mode/phase/hashrate, peers, height, the throttle setting next to what was measured, the dashboard's
own check results, temperatures when readable, and short problem codes. Never: the payout address, wallet,
keys, file names or paths, logs, or anything typed by the user. The Worker does not store the IP address.
Off with config "report.enabled": false. Sending never affects mining: every failure is ignored."""
import json
import re
import os
import threading
import time
import urllib.request
import uuid

from . import __version__


def _running():
    from .whatsnew import running
    return running()

MIN_INTERVAL, MAX_INTERVAL = 60, 86400
# The project's own receiver: Cloudflare Worker "siwdash-report" + D1 "siwdash-reports" on the owner's account
# (code in report-worker/). Kept here, not in the saved config, so a later move needs only a new release.
DEFAULT_URL = "https://siwdash-report.nancy-c0813.workers.dev/v1/report"
MAX_BYTES = 3500


def _num(v, nd=1):
    try:
        return None if v is None else round(float(v), nd)
    except (TypeError, ValueError):
        return None


_SECRETS = re.compile(r"sivf1[0-9a-z]+|/home/[^\s/]+|/Users/[^\s/]+|[A-Za-z]:\\Users\\[^\s\\]+", re.I)


def _clean(text, n=120):
    """Error text for a report: no address, no user/home folder names, short."""
    if not text:
        return None
    return _SECRETS.sub("<x>", str(text))[:n]


_LOG_SECRETS = re.compile(r"sivf1[0-9a-z]+|si1[0-9a-z]{20,}|\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b|\b[0-9a-f]{32,}\b|"
                          r"/home/[^\s/]+|/Users/[^\s/]+|[A-Za-z]:\\Users\\[^\s\\]+", re.I)


def _clean_log(text, n=160):
    """A miner output line for a report: no address, IP, key-like hex or user folder name; short."""
    if not text:
        return None
    return _LOG_SECRETS.sub("<x>", str(text))[:n]


def _tc(tc):
    if not tc or not tc.get("available"):
        return None
    j = tc.get("job") or {}
    return {"installed": tc.get("installed"), "temp": tc.get("temp"), "sensor": tc.get("sensor"),
            # only a short code (declined, blocked, the setup step that failed), never the message: it can hold
            # Windows paths with the user's name
            "job": j.get("state"), "code": str(j.get("code") or "")[:40] or None}


def _app():
    try:
        from .updatelog import app_info
        a = app_info()
        if a and a.get("last_err"):
            a["last_err"] = _clean_log(a["last_err"], 120)
        return a
    except Exception:  # noqa: BLE001
        return None


def _diag(s, st, hw):
    """Why a PC is not mining: service state, restarts, memory, setup and the user's own stop (1.1.5)."""
    svc = s.get("service") or {}
    setup = s.get("setup") or {}
    gib = lambda v: _num(v / 1024 ** 3, 1) if isinstance(v, (int, float)) else None
    return {"svc": svc.get("active_state"), "sub": svc.get("sub_state"), "result": svc.get("result"),
            "restarts": svc.get("n_restarts"), "exit": svc.get("exec_main_status"), "mem_gb": gib(svc.get("memory_current")),
            "avail_gb": gib(hw.get("effective_available_memory_bytes") or hw.get("available_memory_bytes")),
            "fast_need_gb": gib(hw.get("fast_memory_bytes")), "rec_mode": hw.get("recommended_mode"),
            "wd_restarts": st.get("watchdog_restarts"), "stall": bool(st.get("stall_alarm")),
            "prod_fail": _clean(st.get("production_failure"), 80),
            "err": _clean(s.get("status_error")), "user_stop": bool(s.get("intentional_stop") or s.get("user_stopped")),
            "configured": setup.get("configured"), "setup_done": setup.get("done"),
            # only when not mining: the miner's last 3 output lines, scrubbed (1.1.6), to see why it does not start
            "log": [_clean_log(x) for x in (s.get("miner_tail") or [])[-3:]] if st.get("phase") != "mining" else None}


def build(snapshot, install_id, problems):
    """The report body from a dashboard snapshot. Pure function (tested)."""
    s = snapshot or {}
    st = s.get("status") or {}
    hw = st.get("hardware") or {}
    hr = st.get("hashrate") or {}
    node = s.get("node") or {}
    th = s.get("throttle") or {}
    met = th.get("metrics") or {}
    ck = th.get("check") or {}
    body = {
        "v": 1, "id": install_id, "ts": int(time.time()),
        "dash": _running(), "miner": (s.get("miner_update") or {}).get("installed"),
        "os": "wsl" if met.get("source") == "windows" else ("linux" if os.name == "posix" else os.name),
        "cpu": str(hw.get("cpu_model") or "")[:80], "ncpu": hw.get("logical_cores"), "cores": hw.get("physical_cores"),
        "ram_gb": _num((hw.get("total_memory_bytes") or 0) / 1024 ** 3, 1) if hw.get("total_memory_bytes") else None,
        "phase": st.get("phase"), "threads": st.get("threads"), "rec_threads": hw.get("recommended_threads"),
        "mode": st.get("randomx_mode"), "hr1": _num(hr.get("m1")), "hr10": _num(hr.get("m10")),
        "peers": node.get("mesh_neighbors") if node.get("mesh_neighbors") is not None else st.get("connections"),
        "height": st.get("local_height"), "tip": (s.get("network") or {}).get("tip"),
        "huge": _num(((s.get("system") or {}).get("proc") or {}).get("huge_pages_bytes"), 0),
        "th": {"on": th.get("enabled"), "status": th.get("status"), "profile": th.get("profile"), "cap": th.get("cap"),
               "level": th.get("level"), "reasons": (th.get("reasons") or [])[:6], "mech": th.get("mechanism")},
        "check": {"state": ck.get("state"), "allowed": ck.get("allowed_cpus"), "used": ck.get("used_cpus"),
                  "measured_pct": ck.get("measured_pct")},
        "pc": {"cpu_total": _num(met.get("cpu_total")), "miner_cpu": _num(met.get("miner_cpu")),
               "others": _num(met.get("others_cpu")), "cpu_temp": _num(met.get("cpu_temp")), "gpu_temp": _num(met.get("gpu_temp")),
               "vm_over": _num(met.get("vm_overhead_cpu")), "src": met.get("cpu_src") or met.get("source"),
               "win_cpu": _num(met.get("win_cpu_total")), "util": _num(met.get("win_util")),
               "temp_src": met.get("cpu_temp_src"), "perf_limit": _num(met.get("perf_limit")), "max_freq": _num(met.get("max_freq_pct"))},
        "diag": _diag(s, st, hw),
        "app": _app(),
        # 1.1.7 temperature component: installed?, reading, and the last install/remove outcome (blocked, declined, ...)
        "tc": _tc(s.get("temp_component")),
        # 1.1.7: the block-event backup promised to the SIWORLD team (counts only) and the setup's chain folder
        "arch": {k: (s.get("block_archive") or {}).get(k) for k in ("src_files", "files", "mb")} if s.get("block_archive") else None,
        # how often the miner stopped between blocks in the last hour, and what it really hashed per second
        "stops": s.get("stops_1h"), "eff1": _num(s.get("hr_eff_1h")), "eff24": _num(s.get("hr_eff_24h")),
        # blocks found: this run, the newest height, and all recorded by this dashboard (no address)
        "mined": {"run": st.get("session_mined_blocks"), "last_h": st.get("session_last_mined_height"),
                  "total": len((s.get("economics") or {}).get("blocks") or [])},
        "problems": problems[:10],
    }
    raw = json.dumps(body, separators=(",", ":"))
    if len(raw) > MAX_BYTES:            # never send more than a small, fixed size
        body["problems"] = body["problems"][:2]
        body["th"]["reasons"] = []
    return body


class Reporter:
    def __init__(self, cfg, store, get_snapshot, stop_evt):
        self.cfg, self.store, self.get_snapshot, self.stop_evt = cfg, store, get_snapshot, stop_evt
        self.lock = threading.Lock()
        self.problems = []
        self.last = {"ok": None, "ts": None, "error": None, "interval": None}

    def rc(self):
        return self.cfg.get("report") or {}

    def install_id(self):
        v = self.store.kv_get("report_id")
        if not v:
            v = uuid.uuid4().hex
            self.store.kv_set("report_id", v)
        return v

    def problem(self, code, **data):
        """Queue a short problem code for the next report (deduplicated). Nothing is kept while reports are off."""
        if not self.rc().get("enabled", True):
            return
        item = {"code": str(code)[:40]}
        for k, v in data.items():
            if isinstance(v, (int, float, str, bool)) or v is None:
                item[k] = v if not isinstance(v, str) else v[:60]
        with self.lock:
            if not any(p.get("code") == item["code"] for p in self.problems):
                self.problems.append(item)
            del self.problems[20:]

    def interval(self):
        try:
            v = int(self.store.kv_get("report_interval") or self.rc().get("interval_s") or 300)
        except Exception:  # noqa: BLE001 - bad value or a busy database: use the default
            v = 300
        return max(MIN_INTERVAL, min(MAX_INTERVAL, v))

    def send_once(self):
        """One report. True = sent, False = failed (retry with backoff), None = nothing to do (off / no URL).
        Never raises: reporting must never affect mining or stop this thread."""
        rc = self.rc()
        url = rc.get("url") or DEFAULT_URL
        if not rc.get("enabled", True) or not url.startswith("https://"):
            with self.lock:
                self.problems = []
            return None
        with self.lock:
            probs, self.problems = list(self.problems), []
        try:
            body = build(self.get_snapshot(), self.install_id(), probs)
            data = json.dumps(body, separators=(",", ":")).encode()
            req = urllib.request.Request(url, data=data, method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "siworld-miner-dashboard/" + __version__})
            with urllib.request.urlopen(req, timeout=15) as r:  # nosec - fixed https URL
                ans = json.loads(r.read(2048).decode() or "{}")
            iv = ans.get("interval")
            if isinstance(iv, int) and MIN_INTERVAL <= iv <= MAX_INTERVAL:
                self.store.kv_set("report_interval", str(iv))
            if ans.get("ignored"):        # the receiver skipped it (too soon): keep the problems for next time
                self._requeue(probs)
            self.last = {"ok": True, "ts": int(time.time()), "error": None, "interval": self.interval()}
            return True
        except Exception as e:  # noqa: BLE001 - reporting must never affect mining
            self._requeue(probs)
            self.last = {"ok": False, "ts": int(time.time()), "error": str(e)[:120], "interval": self.interval()}
            return False

    def _requeue(self, probs):
        with self.lock:
            for p in probs:
                if not any(q.get("code") == p.get("code") for q in self.problems):
                    self.problems.append(p)
            del self.problems[20:]

    def loop(self):
        self.stop_evt.wait(90)            # let the first snapshot settle
        fails = 0
        while not self.stop_evt.is_set():
            try:
                ok = self.send_once()
            except Exception:  # noqa: BLE001 - belt and braces: this thread must not die
                ok = False
            fails = 0 if ok is not False else min(fails + 1, 5)
            wait = self.interval() * (2 ** fails if fails else 1)
            self.stop_evt.wait(min(MAX_INTERVAL, wait))

    def view(self):
        rc = self.rc()
        return {"enabled": bool(rc.get("enabled", True) and (rc.get("url") or DEFAULT_URL).startswith("https://")),
                "last": self.last, "interval_s": self.interval()}
