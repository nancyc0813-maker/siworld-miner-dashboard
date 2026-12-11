"""update\\pending.json exactly as the desktop app writes it (rollout::pending_json in desktop/src-tauri/src/rollout.rs).

Used by the Windows CI job (.github/workflows/windows-evidence.yml) to drive update-guard.ps1 on a real Windows
PowerShell 5.1 with non-ASCII paths. tests/test_pending_json.py checks that this produces byte for byte what the Rust
code produces (both are compared with tests/fixtures/pending-nonascii.json; the Rust side in rollout.rs's tests).

serde_json::json! (no preserve_order feature) sorts keys and writes compact JSON; ascii_json then escapes every
non-ASCII character as lower-case \\uXXXX (surrogate pairs above U+FFFF). json.dumps(sort_keys, compact,
ensure_ascii) is the same text.

CLI: python pending_json.py OUT new_version new_installer new_sha256 prev_version prev_installer prev_sha256 app_exe
     [--window-s N]   (N >= 60: update-guard.ps1 reads window_s from pending.json; CI uses 60 to finish quickly)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROLLOUT_RS = os.path.join(ROOT, "desktop", "src-tauri", "src", "rollout.rs")


def _const(name):
    src = open(ROLLOUT_RS, encoding="utf-8").read()
    return int(re.search(r"pub const %s: \w+ = (\d+);" % name, src).group(1))


HEALTH_WINDOW_S = _const("HEALTH_WINDOW_S")
HEALTH_MAX_STARTS = _const("HEALTH_MAX_STARTS")


def plain_version(v):
    return v.strip().lstrip("\ufeff").strip().lstrip("v")


def _sha_ok(h):
    return len(h) == 64 and all(c in "0123456789abcdefABCDEF" for c in h)


def pending_json(new_version, new_installer, new_sha256, prev_version, prev_installer, prev_sha256, app_exe, window_s=None):
    if prev_installer and not _sha_ok(prev_sha256):
        raise ValueError("previous installer without a valid SHA-256")
    if not prev_installer:
        prev_installer, prev_sha256 = "", ""
    if not _sha_ok(new_sha256):
        raise ValueError("new installer without a valid SHA-256")
    if not new_installer or not app_exe or not plain_version(new_version):
        raise ValueError("incomplete update plan")
    obj = {
        "new_version": plain_version(new_version),
        "new_installer": new_installer,
        "new_sha256": new_sha256.lower(),
        "prev_version": plain_version(prev_version),
        "prev_installer": prev_installer,
        "prev_sha256": prev_sha256.lower(),
        "app_exe": app_exe,
        "window_s": HEALTH_WINDOW_S if window_s is None else int(window_s),
        "max_starts": HEALTH_MAX_STARTS,
    }
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def main(argv):
    window = None
    if "--window-s" in argv:
        i = argv.index("--window-s")
        window = int(argv[i + 1])
        del argv[i:i + 2]
    out, *rest = argv
    text = pending_json(*rest, window_s=window)
    with open(out, "w", encoding="ascii", newline="") as f:   # no BOM, no newline: as std::fs::write(plan)
        f.write(text)
    print(text)


if __name__ == "__main__":
    main(sys.argv[1:])
