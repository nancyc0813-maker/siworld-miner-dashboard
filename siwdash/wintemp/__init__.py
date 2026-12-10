"""CPU temperature on Windows (1.1.7, owner decision 2026-12-10: every user should see the CPU temperature).

Windows only reports CPU temperatures to a kernel driver. On the user's click the dashboard runs setup.ps1 ONCE with
administrator rights (Windows shows its own prompt; the user decides). It installs the signed PawnIO driver and the
LibreHardwareMonitor library (official releases, SHA-256 pinned) into an admin-only folder and a SYSTEM scheduled task
that writes the CPU temperature to %ProgramData%\\SIWORLD Miner\\cpu-temp.json; the Windows sampler (winmetrics) reads
that file. If Windows or an antivirus blocks the driver, nothing is turned off: the dashboard says so and keeps using the
CPU slowdown signal. remove() undoes it. Tested on a Windows Server 2025 runner (install, SYSTEM task, file ACL, remove).
"""
import glob
import json
import os
import shutil
import subprocess
import threading
import time
import uuid

from ..alerts import _interop_env, find_powershell, is_wsl

HERE = os.path.dirname(os.path.abspath(__file__))
_lock = threading.Lock()
_job = {"state": None, "action": None, "started": None, "code": None, "error": None}


_win_dirs = {}
_win_miss = {}          # var -> time of a failed lookup: retried after 10 minutes, not on every snapshot


def _win_dir(var):
    """A Windows folder (%ProgramData%, %ProgramFiles%) as seen from WSL, asked from Windows itself once (works with
    any WSL automount root); falls back to /mnt/<drive>/... ."""
    if var not in _win_dirs:
        if time.time() - _win_miss.get(var, 0) < 600:
            return None
        path = None
        try:
            ps = find_powershell()
            if ps:
                w = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", "$env:" + var], capture_output=True,
                                   text=True, timeout=30, env=_interop_env()).stdout.strip()
                if w:
                    path = subprocess.run(["wslpath", "-u", w], capture_output=True, text=True, timeout=10).stdout.strip() or None
        except (OSError, subprocess.TimeoutExpired):
            path = None
        if not path:
            g = sorted(glob.glob("/mnt/*/" + ("ProgramData" if var == "ProgramData" else "Program Files")))
            path = g[0] if g else None
        if path:
            _win_dirs[var] = path
        else:
            _win_miss[var] = time.time()
        return path
    return _win_dirs[var]


def _programdata():
    """The Windows %ProgramData%\\SIWORLD Miner folder as seen from WSL (or None)."""
    d = _win_dir("ProgramData")
    return os.path.join(d, "SIWORLD Miner") if d else None


def _leftovers():
    """Something of the component is on this PC (its folder, or PawnIO installed by it) even without a reading."""
    pf, pd = _win_dir("ProgramFiles"), _programdata()
    return bool((pf and os.path.isdir(os.path.join(pf, "SIWORLD Miner Temperature")))
                or (pd and os.path.isfile(os.path.join(pd, "pawnio-by-siworld"))))


def _read(name):
    pd = _programdata()
    if not pd:
        return None
    try:
        with open(os.path.join(pd, name), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def status(now=None):
    """{"available", "installed", "temp", "sensor", "age_s", "setup", "job"} for the page and the report."""
    now = now or time.time()
    t = _read("cpu-temp.json")
    age = None if not t or not t.get("ts") else round(now - t["ts"] / 1000.0)
    avail = bool(is_wsl() and find_powershell())
    return {"available": avail, "installed": bool(t) or (avail and _leftovers()),
            "temp": (t or {}).get("temp"), "sensor": (t or {}).get("sensor"), "age_s": age,
            "setup": _read("temp-setup.json"), "job": dict(_job)}


def _win_path(p):
    out = subprocess.run(["wslpath", "-w", p], capture_output=True, text=True, timeout=10)
    return out.stdout.strip()


def _run_elevated(action, run_id=""):
    """Copy the two scripts to the user's Windows temp folder and start setup.ps1 with "Run as administrator".
    Windows shows its prompt; a "No" leaves everything as it was."""
    ps = find_powershell()
    env = _interop_env()
    tmp = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", "[IO.Path]::GetTempPath()"],
                         capture_output=True, text=True, timeout=30, env=env).stdout.strip()
    wsl_tmp = subprocess.run(["wslpath", "-u", tmp], capture_output=True, text=True, timeout=10).stdout.strip()
    dst = os.path.join(wsl_tmp, "siworld-temp-%d" % int(time.time()))
    os.makedirs(dst, exist_ok=True)
    for n in ("setup.ps1", "reader.ps1"):
        shutil.copyfile(os.path.join(HERE, n), os.path.join(dst, n))
    setup, reader = _win_path(os.path.join(dst, "setup.ps1")), _win_path(os.path.join(dst, "reader.ps1"))
    args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%s\" %s -Src \"%s\" -RunId %s" % (setup, action, reader, run_id)
    cmd = "try { $p = Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList '%s'; exit $p.ExitCode } catch { exit 1223 }" % args.replace("'", "''")
    r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True,
                       timeout=900, env=env)
    shutil.rmtree(dst, ignore_errors=True)
    return r.returncode


def start(action):
    """Run install or remove in the background. Returns (ok, message)."""
    if action not in ("install", "remove"):
        return False, "unknown action"
    if not (is_wsl() and find_powershell()):
        return False, "Windows only"
    with _lock:
        if _job["state"] == "running":
            return False, "already running"
        _job.update(state="running", action=action, started=int(time.time()), code=None, error=None)

    def work():
        try:
            run_id = uuid.uuid4().hex
            rc = _run_elevated(action, run_id)
            st = _read("temp-setup.json") or {}
            if st.get("run") != run_id:
                st = {}                      # a result from an earlier run is not this run's result
            if rc == 1223:
                _job.update(state="declined", code="declined", error="the Windows administrator prompt was declined")
            elif rc == 0 and st.get("ok") and st.get("action") == action:
                _job.update(state="done", code="ok", error=None)
            elif not st:
                _job.update(state="failed", code="not_run", error="the setup did not run (exit code %s)" % rc)
            else:
                msg = str(st.get("msg") or "")
                _job.update(state="failed", code="blocked" if msg.startswith("BLOCKED") else "reboot_needed" if msg.startswith("REBOOT") else "step_" + str(st.get("step")),
                            error="%s: %s" % (st.get("step"), msg))
        except Exception as e:  # noqa: BLE001
            _job.update(state="failed", code="error_" + type(e).__name__, error="%s: %s" % (type(e).__name__, e))
    threading.Thread(target=work, daemon=True).start()
    return True, "started"
