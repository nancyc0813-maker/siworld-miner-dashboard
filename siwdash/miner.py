"""Adapters that talk to the real miner (CLI, systemd --user, files in the miner home).

Security model:
* Only whitelisted argv lists are executed (never a shell).
* The only files read from the miner home are: miner.log, session.json,
  node/service-status.json and node/native-block-events-*.jsonl. Nothing that holds keys
  (e.g. node/native-peer-identity.secret) or wallet data is ever opened.
* An optional address file is read only if it contains nothing but a public sivf1/si1p address.
"""
import glob
import hashlib
import json
import os
import re
import subprocess
import threading
import time

from . import parsers

SERVICE_PROPS = ("ActiveState,SubState,Result,MainPID,NRestarts,UnitFileState,LoadState,ActiveEnterTimestamp,"
                 "ActiveEnterTimestampMonotonic,ExecMainStatus,MemoryCurrent,CPUUsageNSec")
ALLOWED_SERVICE_ACTIONS = ("start", "stop", "restart", "reset-failed")
ALLOWED_RX = ("auto", "fast", "light")
ADDRESS_RE = re.compile(r"^(sivf1[0-9a-z]{20,4000}|si1p[0-9a-z]{20,200})$")
# Full receiving address as issued by the official wallet: "sivf1" + 2037 lowercase base32 chars (2042 total).
# The miner itself performs the final checksum/network validation when the address is saved.
FULL_ADDRESS_RE = re.compile(r"^sivf1[a-z2-7]{2037}$")


def validate_address(addr):
    """Return (ok, reason_code). Pure format check; never touches the network or any file."""
    a = (addr or "").strip()
    if not a:
        return False, "empty"
    if a != a.lower() or re.search(r"\s", a):
        return False, "chars"
    if not a.startswith("sivf1"):
        return False, "prefix"
    if len(a) != 2042:
        return False, "length"
    if not FULL_ADDRESS_RE.match(a):
        return False, "chars"
    return True, "ok"


def run(argv, timeout=15, env=None):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env,
                           stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", "not found: %s" % argv[0]
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"




class TailFile:
    """Incremental reader that survives truncation/rotation."""

    def __init__(self, path, backfill_bytes=65536):
        self.path, self.pos, self.ino, self.backfill = path, None, None, backfill_bytes

    def read_new(self):
        try:
            st = os.stat(self.path)
        except OSError:
            return []
        if self.pos is None or st.st_ino != self.ino or st.st_size < self.pos:
            self.pos = max(0, st.st_size - self.backfill) if self.pos is None else 0
            self.ino = st.st_ino
        if st.st_size == self.pos:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read(4 * 1024 * 1024)
        end = data.rfind(b"\n")
        if end < 0:
            return []
        self.pos += end + 1
        lines = data[: end + 1].decode("utf-8", "replace").splitlines()
        return lines


class RealMiner:
    demo = False

    def __init__(self, cfg):
        self.cfg = cfg
        self.env = dict(os.environ)
        if cfg.get("miner_home"):
            self.env["SIWORLD_MINER_HOME"] = cfg.miner_home
        self.home = cfg.miner_home
        self.journal_cursor = None
        self.log_tail = TailFile(os.path.join(self.home, "miner.log"))
        self.event_tails = {}
        self._sha = (None, None)
        self.job = None
        self.job_lock = threading.Lock()

    # ---------- reads ----------
    def status(self):
        rc, out, err = run([self.cfg.miner_bin, "status", "--json"], env=self.env)
        if rc == 0 and out.strip().startswith("{"):
            try:
                return parsers.parse_status_json(out), None
            except ValueError as e:
                err = str(e)
        rc2, out2, err2 = run([self.cfg.miner_bin, "status"], env=self.env)
        if rc2 == 0 and out2.strip():
            return parsers.parse_status_text(out2), None
        return None, (err or err2 or out or "status failed").strip()[:300]

    def service(self):
        rc, out, err = run(["systemctl", "--user", "show", self.cfg["service"], "-p", SERVICE_PROPS])
        if rc != 0:
            return None
        return parsers.parse_systemctl_show(out)

    def service_status(self):
        p = os.path.join(self.home, "node", "service-status.json")
        try:
            with open(p, encoding="utf-8") as f:
                return parsers.parse_service_status(json.load(f))
        except (OSError, ValueError):
            return {}

    def session(self):
        try:
            with open(os.path.join(self.home, "session.json"), encoding="utf-8") as f:
                d = json.load(f)
            return {"pid": d.get("pid"), "started_ms": d.get("started_ms")}
        except (OSError, ValueError):
            return {}

    def journal(self, initial=300):
        argv = ["journalctl", "--user", "-u", self.cfg["service"], "-o", "json", "--no-pager"]
        if self.journal_cursor:
            argv += ["--after-cursor", self.journal_cursor]
        else:
            argv += ["-n", str(initial)]
        rc, out, err = run(argv, timeout=10)
        if rc != 0:
            return []
        entries = parsers.parse_journal_json(out)
        if entries:
            self.journal_cursor = entries[-1]["cursor"] or self.journal_cursor
        return entries

    def miner_log(self):
        return [p for p in (parsers.parse_miner_log_line(l) for l in self.log_tail.read_new()) if p]

    def block_events(self):
        out = []
        for path in sorted(glob.glob(os.path.join(self.home, "node", "native-block-events-*.jsonl"))):
            t = self.event_tails.setdefault(path, TailFile(path, backfill_bytes=2 * 1024 * 1024))
            for line in t.read_new():
                ev = parsers.parse_block_event(line)
                if ev:
                    out.append(ev)
        out.sort(key=lambda e: (e["ts_ms"] or 0, e["sequence"] or 0))
        return out

    def address(self):
        p = self.cfg.get("address_file")
        if not p:
            return None
        p = os.path.abspath(os.path.expanduser(p))
        try:
            if os.path.getsize(p) > 8192:
                return None
            with open(p, encoding="utf-8") as f:
                a = f.read().strip()
        except OSError:
            return None
        return a if ADDRESS_RE.match(a) else None

    def package_info(self):
        cands = []
        if self.cfg.get("package_dir"):
            cands.append(os.path.expanduser(self.cfg["package_dir"]))
        home = os.path.expanduser("~")
        cands.append(os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share"), "siworld-dashboard", "miner-package"))   # install.sh
        cands += sorted(glob.glob(os.path.join(home, "siworld-miner-*")) + glob.glob(os.path.join(home, "*", "siworld-miner-*")), reverse=True)
        for d in cands:
            b, n = os.path.join(d, "BUILD.json"), os.path.join(d, "NETWORK.json")
            if os.path.isfile(b) and os.path.isfile(n):
                try:
                    with open(b, encoding="utf-8") as f:
                        build = json.load(f)
                    with open(n, encoding="utf-8") as f:
                        net = json.load(f)
                    return {"dir": os.path.basename(d.rstrip("/")), "build": build, "network": net}
                except (OSError, ValueError):
                    continue
        return None

    def version(self):
        rc, out, err = run([self.cfg.miner_bin, "--version"], timeout=10, env=self.env)
        ver = out.strip() if rc == 0 else None
        sha = None
        try:
            st = os.stat(self.cfg.miner_bin)
            key = (st.st_mtime, st.st_size)
            if self._sha[0] != key:
                h = hashlib.sha256()
                with open(self.cfg.miner_bin, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                self._sha = (key, h.hexdigest())
            sha = self._sha[1]
        except OSError:
            pass
        return {"version": ver, "binary_sha256": sha}

    def verify_network(self):
        rc, out, err = run([self.cfg.miner_bin, "config", "verify-network"], timeout=15, env=self.env)
        return {"ok": rc == 0, "output": (out or err).strip()[:500]}

    # ---------- controls (whitelisted) ----------
    def _systemctl(self, action):
        assert action in ALLOWED_SERVICE_ACTIONS
        return run(["systemctl", "--user", action, self.cfg["service"]], timeout=330)

    def _is_active(self):
        s = self.service() or {}
        return s.get("active_state") in ("active", "activating", "reloading")

    def _wait_stopped(self, timeout=330):
        t0 = time.time()
        while time.time() - t0 < timeout:
            st, _ = self.status()
            if not self._is_active() and (not st or not st.get("running")):
                return True
            time.sleep(2)
        return False

    def control(self, action, value=None, max_threads=None):
        """Validate and start a control job. Returns (ok, message)."""
        if action == "service":
            if value not in ALLOWED_SERVICE_ACTIONS:
                return False, "invalid service action"
            steps = [("systemctl " + value, lambda: self._systemctl(value))]
        elif action == "threads":
            if value != "auto":
                try:
                    n = int(value)
                except (TypeError, ValueError):
                    return False, "threads must be an integer or auto"
                hi = max_threads or 256
                if not 1 <= n <= hi:
                    return False, "threads must be 1..%d" % hi
                value = str(n)
            steps = self._config_steps(["config", "threads", value])
        elif action == "randomx":
            if value not in ALLOWED_RX:
                return False, "invalid randomx mode"
            steps = self._config_steps(["config", "randomx-mode", value])
        elif action == "resync":
            steps = self._resync_steps()
            if isinstance(steps, str):
                return False, steps
        else:
            return False, "unknown action"
        return self._start_job(action, value, steps)

    def _resync_steps(self):
        """Official fix for a miner stuck at height 0 after an upgrade: stop it, keep the old data directory
        (renamed, never deleted), configure a fresh directory with the SAME public address and reward mode,
        keep the user's thread setting, start. Signed-checkpoint bootstrap then syncs the fresh directory."""
        try:
            with open(os.path.join(self.home, "miner.json")) as f:
                old = json.load(f)
        except (OSError, ValueError):
            return "cannot read the miner configuration (miner.json)"
        addr = str(old.get("address") or "")
        if not validate_address(addr)[0]:
            return "no full public address in the miner configuration"
        mode = old.get("reward_mode") if old.get("reward_mode") in ("voyager", "holder") else "voyager"
        state = {"backup": None}
        stop = self._config_steps(["--version"])[0][1]

        def move():
            dst = "%s.stuck-%s" % (self.home.rstrip("/"), time.strftime("%Y%m%d-%H%M%S"))
            try:
                os.rename(self.home, dst)
            except OSError as e:
                return 1, "", str(e)
            state["backup"] = dst
            return 0, "old data kept at " + dst, ""

        def init():
            args = ["config", "init", addr, "--reward-mode", mode] + (["--confirm-holder"] if mode == "holder" else [])
            r = run([self.cfg.miner_bin] + args, timeout=60, env=self.env)
            if r[0] != 0 and state["backup"] and not os.path.exists(os.path.join(self.home, "miner.json")):
                import shutil
                shutil.rmtree(self.home, ignore_errors=True)
                os.rename(state["backup"], self.home)   # put the old directory back
            return r

        def threads():
            # keep the user's own thread setting; the official recommendation only when none was set
            st, _ = self.status()
            n = old.get("threads") or ((st or {}).get("hardware") or {}).get("recommended_threads") or 1
            return run([self.cfg.miner_bin, "config", "threads", str(int(n))], timeout=30, env=self.env)

        return [("stop miner", stop), ("keep old data (rename)", move),
                ("siworld-miner config init <same address>", init), ("threads = same as before", threads),
                ("start miner", lambda: self._systemctl("start"))]

    def _config_steps(self, args, label=None):
        state = {"was_active": False}

        def stop():
            state["was_active"] = self._is_active()
            if state["was_active"]:
                r = self._systemctl("stop")
                if r[0] != 0:
                    return r
            else:
                st, _ = self.status()
                if st and st.get("running"):
                    return 1, "", "miner is running outside the service; stop it first"
            return (0, "", "") if self._wait_stopped() else (1, "", "miner did not stop in time")

        def apply():
            return run([self.cfg.miner_bin] + args, timeout=30, env=self.env)

        def start():
            if state["was_active"]:
                return self._systemctl("start")
            return 0, "service was not running; left stopped", ""
        return [("stop miner", stop), (label or "siworld-miner " + " ".join(args), apply), ("start miner", start)]

    def setup_address(self, address, configured, start):
        """First-run wizard: save the PUBLIC payout address (config init / config address). Never starts unless asked."""
        ok, why = validate_address(address)
        if not ok:
            return False, "invalid address (%s)" % why
        if not os.path.exists(self.cfg.miner_bin):
            return False, "miner not installed"
        svc = self.service() or {}
        if svc.get("load_state") not in ("loaded",):
            return False, "miner service is not installed (re-run the installer)"
        args = ["config", "address", address] if configured else ["config", "init", address, "--reward-mode", "voyager"]
        steps = self._config_steps(args, label="siworld-miner config %s <your address>" % ("address" if configured else "init"))
        steps = steps[:2]
        if start:
            steps.append(("start miner", lambda: self._systemctl("start")))
        return self._start_job("setup", "address", steps)

    def _start_job(self, action, value, steps):
        with self.job_lock:
            if self.job and self.job["state"] == "running":
                return False, "another control action is running"
            job = {"id": int(time.time() * 1000), "action": action, "value": value, "state": "running",
                   "steps": [{"name": n, "state": "pending", "output": ""} for n, _ in steps], "started": time.time()}
            self.job = job

        def worker():
            for i, (name, fn) in enumerate(steps):
                job["steps"][i]["state"] = "running"
                rc, out, err = fn()
                job["steps"][i]["output"] = (out + err).strip()[:400]
                job["steps"][i]["state"] = "ok" if rc == 0 else "failed"
                if rc != 0:
                    if 1 <= i < len(steps) - 1 and steps[-1][0] == "start miner":  # a later step failed: bring the miner back
                        steps[-1][1]()
                    job["state"] = "failed"
                    return
            job["state"] = "ok"
        threading.Thread(target=worker, daemon=True).start()
        return True, "started"
