"""Windows "maximum processor state" of the active power plan, read and set from WSL with powercfg.exe.

2.0.5 (owner 2026-12-14, optional, off by default): during the schedule windows the dashboard can set it to 99 %, which
switches the CPU's boost (Turbo Boost / Precision Boost) off, and puts back exactly the values that were there before.
Standard library only; every call is short and never raises."""
import os
import re
import shutil
import subprocess

from .alerts import _interop_env, is_wsl

SUB = "SUB_PROCESSOR"
SETTING = "PROCTHROTTLEMAX"     # 最高處理器狀態 / Maximum processor state


def find_powercfg():
    p = shutil.which("powercfg.exe")
    if p:
        return p
    c = "/mnt/c/Windows/System32/powercfg.exe"
    return c if os.path.exists(c) else None


def _run(args, timeout=15):
    exe = find_powercfg()
    if not exe or not is_wsl():
        return 127, ""
    try:
        p = subprocess.run([exe] + args, capture_output=True, timeout=timeout, env=_interop_env())
        return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def parse_query(text):
    """(ac, dc) percentages from `powercfg /q` output in any Windows language. The output lists the possible values
    first (minimum, maximum, increment) and ends with the current AC and DC indexes: the last two 0x numbers."""
    vals = re.findall(r"0x([0-9a-fA-F]{8})", text)
    if len(vals) < 2:
        return None
    ac, dc = int(vals[-2], 16), int(vals[-1], 16)
    if not (0 <= ac <= 100 and 0 <= dc <= 100):
        return None
    return ac, dc


GUID_RE = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def parse_scheme(text):
    m = re.search(GUID_RE, text or "")
    return m.group(0).lower() if m else None


def active_scheme():
    """GUID of the active power plan (saved with the old values, so they go back into the same plan)."""
    rc, out = _run(["/getactivescheme"])
    return parse_scheme(out) if rc == 0 else None


def read_max_state(scheme):
    rc, out = _run(["/q", scheme, SUB, SETTING])
    return parse_query(out) if rc == 0 else None


def set_max_state(scheme, ac, dc):
    """Write both values into `scheme`; re-activate it only if it is the active plan (never switches plans)."""
    for flag, v in (("/setacvalueindex", ac), ("/setdcvalueindex", dc)):
        rc, _ = _run([flag, scheme, SUB, SETTING, str(int(v))])
        if rc != 0:
            return False
    if active_scheme() == scheme:
        rc, _ = _run(["/setactive", scheme])     # the new index takes effect only for the re-activated plan
        if rc != 0:
            return False
    return read_max_state(scheme) == (int(ac), int(dc))
