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

from ..alerts import _interop_env, find_powershell, is_wsl

HERE = os.path.dirname(os.path.abspath(__file__))
_lock = threading.Lock()
_job = {"state": None, "action": None, "started": None, "error": None}


def _programdata():
    """The Windows %ProgramData%\\SIWORLD Miner folder as seen from WSL (or None)."""
    for d in sorted(glob.glob("/mnt/*/ProgramData")):
        return os.path.join(d, "SIWORLD Miner")
    return None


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
    return {"available": bool(is_wsl() and find_powershell()), "installed": bool(t),
            "temp": (t or {}).get("temp"), "sensor": (t or {}).get("sensor"), "age_s": age,
            "setup": _read("temp-setup.json"), "job": dict(_job)}


def _win_path(p):
    out = subprocess.run(["wslpath", "-w", p], capture_output=True, text=True, timeout=10)
    return out.stdout.strip()


def _run_elevated(action):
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
    args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%s\" %s -Src \"%s\"" % (setup, action, reader)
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
        _job.update(state="running", action=action, started=int(time.time()), error=None)

    def work():
        try:
            rc = _run_elevated(action)
            st = _read("temp-setup.json") or {}
            if rc == 1223 or (rc != 0 and not st):
                _job.update(state="declined", error="the Windows administrator prompt was declined")
            elif st.get("ok") and st.get("action") == action:
                _job.update(state="done", error=None)
            else:
                _job.update(state="failed", error="%s: %s" % (st.get("step"), st.get("msg")))
        except Exception as e:  # noqa: BLE001
            _job.update(state="failed", error="%s: %s" % (type(e).__name__, e))
    threading.Thread(target=work, daemon=True).start()
    return True, "started"
