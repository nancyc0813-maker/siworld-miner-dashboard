"""Hot updates: dashboard fixes reach every PC in minutes, without building a new installer (owner decision
2026-12-10, modelled on the owner's RobinCat Radar updater: a signed manifest plus a SHA-256 for every file).

Every 10 minutes the dashboard reads a small manifest from this project's GitHub repository:
  {"base": "1.1.6", "patch": 2, "commit": "<git commit>", "files": {"siwdash/web/app.js": "<sha256>", ...},
   "notes": {"zh": [...], "zh-CN": [...], "en": [...]}}
It is applied only if ALL of these hold:
  - the Ed25519 signature (the owner's key, the same one the desktop app checks releases with) is valid;
  - "base" is exactly the installed version and "patch" is newer than the one running (and has not failed before);
  - every path is a file under siwdash/ (never __init__.py, __main__.py or hotguard.py);
  - every file, downloaded from that exact commit, has the listed SHA-256.
Then the old files are kept in <app>/.hotfix-prev/<patch>/, the new ones are put in place and the dashboard starts
itself again. The miner is a separate service and keeps running. hotguard.py undoes the patch if the new
dashboard does not come up. The installed __version__ never changes, so the desktop app (which re-installs the
dashboard when its version differs) leaves a hot update alone; a new installer resets everything.
"""
import base64
import hashlib
import json
import os
import random
import re
import shutil
import sys
import time
import urllib.request

from . import __version__, ed25519, hotguard

REPO = "nancyc0813-maker/siworld-miner-dashboard"
# one manifest per installed version (1.1.7+), so PCs still on an older version keep getting their own fixes from
# hotfix-manifest.json (the name 1.1.6 reads) while newer versions read hotfix-manifest-<version>.json
MANIFEST_URL = "https://raw.githubusercontent.com/%s/hotfix/hotfix-manifest-%s.json" % (REPO, __version__)
FILE_URL = "https://raw.githubusercontent.com/" + REPO + "/%(commit)s/%(path)s"
PUBKEY_B64 = "TZAsqOx2DuK1JGV6RNnF3aome/rW9sYmhYEDfBryPX4="
MAX_FILES = 40
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
FIRST_CHECK_S = 120
INTERVAL_S = 600
STAGE = ".hotfix-stage"
# one apply at a time (the GitHub check and the desktop-folder watch run in two threads)
APPLY_LOCK = __import__("threading").Lock()
PATH_RX = re.compile(r"^siwdash/[A-Za-z0-9_][A-Za-z0-9_./-]*$")
EXTS = (".py", ".js", ".css", ".html", ".json", ".md", ".txt", ".svg")
# a package or compiled module with a protected name would shadow the protected file itself
PROTECTED_NAMES = ("__init__", "__main__", "hotguard")


def _fetch(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "siwdash/" + __version__, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=30) as r:  # nosec - fixed https origin, content is signature-checked
        return r.read(limit + 1)


def _path_ok(rel):
    if not (isinstance(rel, str) and PATH_RX.match(rel) and rel.endswith(EXTS)):
        return False
    parts = rel.split("/")
    if ".." in parts or "" in parts or "__pycache__" in parts or rel in hotguard.PROTECTED:
        return False
    top = parts[1].split(".")[0]        # siwdash/<top>... : no hotguard/ package, no hotguard.xyz, no __main__/
    return top not in PROTECTED_NAMES


# 1.1.7 (owner, 2026-12-10: "update my own PC first, test it there, then publish" - the RobinCat way): a signed patch
# dropped into a folder on the Windows desktop is applied within seconds, without GitHub and without waiting for
# the 10-minute check. Same rules as a hot update: the owner's signature, base version, file list and SHA-256.
# It runs even with auto_hotfix off (that switch is about the public GitHub channel); only the owner can sign.
LOCAL_DIR_GLOBS = ("/mnt/*/Users/*/Desktop/挖礦/面板更新", "/mnt/*/Users/*/OneDrive/Desktop/挖礦/面板更新")
LOCAL_POLL_S = 10


FINAL_SKIPS = ("signature", "base ", "not newer", "failed before", "test patch for other PCs", "manifest format",
               "path not allowed", "sha256 format", "too many files", "commit format", "bad signature file", "manifest too large")


def _final(r):
    """A local check whose answer cannot change until the folder's content changes."""
    sk = str((r or {}).get("skip") or "")
    return bool(sk) and any(x in sk for x in FINAL_SKIPS)


def local_dirs():
    import glob
    out = []
    for g in LOCAL_DIR_GLOBS:
        out += [d for d in sorted(glob.glob(g)) if os.path.isfile(os.path.join(d, "hotfix-manifest.json"))]
    return out


def _local_fetch(folder):
    def fetch(url, limit):
        path = os.path.realpath(url)
        root = os.path.realpath(folder)
        if not path.startswith(root + os.sep):
            raise OSError("outside the update folder")
        with open(path, "rb") as f:
            return f.read(limit + 1)
    return fetch


def check_and_apply(app, fetch=_fetch, pubkey_b64=PUBKEY_B64, version=__version__, install_id=None, local=None):
    """One check. Returns {"applied": patch, ...}, {"skip": reason, ...} or {"error": text}.
    local: a folder holding hotfix-manifest.json(.sig) and the files at their siwdash/... paths."""
    # test-only overrides (a local copy of the repository); the owner's signature is still required
    murl = os.environ.get("SIWDASH_HOTFIX_MANIFEST") or MANIFEST_URL
    furl = os.environ.get("SIWDASH_HOTFIX_FILES") or FILE_URL
    if local:
        murl, fetch = os.path.join(local, "hotfix-manifest.json"), _local_fetch(local)
        furl = os.path.join(local.replace("%", "%%"), "%(path)s")
    try:
        raw = fetch(murl, MAX_MANIFEST_BYTES)
        sig_txt = fetch(murl + ".sig", 1024)
    except Exception as e:  # noqa: BLE001 - offline, GitHub down, no manifest published yet
        return {"error": "%s: %s" % (type(e).__name__, e)}
    if len(raw) > MAX_MANIFEST_BYTES:
        return {"skip": "manifest too large"}
    try:
        sig = base64.b64decode(sig_txt.strip(), validate=True)
    except ValueError:
        return {"skip": "bad signature file"}
    if not ed25519.verify(base64.b64decode(pubkey_b64), raw, sig):
        return {"skip": "signature does not match the owner's key"}
    try:
        man = json.loads(raw.decode("utf-8"))
        base, patch, commit, files = man["base"], int(man["patch"]), str(man["commit"]), man["files"]
        assert isinstance(files, dict) and files
    except Exception:  # noqa: BLE001
        return {"skip": "manifest format"}
    if base != version:
        return {"skip": "base %s is not this version %s" % (base, version)}
    only = man.get("only")
    if only is not None and (not isinstance(only, list) or install_id not in only):
        # a test patch the owner signed for listed PCs only (her own PC first, then everyone)
        return {"skip": "test patch for other PCs"}
    st = hotguard.current(app, version)
    if patch <= int(st.get("patch") or 0):
        return {"skip": "patch %d not newer than %s" % (patch, st.get("patch"))}
    if patch in (st.get("bad") or []):
        return {"skip": "patch %d failed before; not retried" % patch}
    if st.get("pending"):
        return {"skip": "patch %s still pending confirmation" % st.get("patch")}
    if len(files) > MAX_FILES:
        return {"skip": "too many files"}
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        return {"skip": "commit format"}
    for rel, h in files.items():
        if not _path_ok(rel):
            return {"skip": "path not allowed: %r" % rel}
        if not (isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h)):
            return {"skip": "sha256 format for %s" % rel}

    # download everything first; nothing changes unless every file checks out
    stage = os.path.join(app, STAGE)
    shutil.rmtree(stage, ignore_errors=True)
    try:
        for rel, h in files.items():
            data = fetch(furl % {"commit": commit, "path": rel}, MAX_FILE_BYTES)
            if len(data) > MAX_FILE_BYTES:
                shutil.rmtree(stage, ignore_errors=True)
                return {"skip": "file too large: %s" % rel}
            if hashlib.sha256(data).hexdigest() != h:
                shutil.rmtree(stage, ignore_errors=True)
                return {"skip": "sha256 mismatch: %s" % rel}
            dst = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(data)
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(stage, ignore_errors=True)
        return {"error": "download: %s: %s" % (type(e).__name__, e)}

    # keep the files being replaced, then swap each one in with an atomic rename
    prev = os.path.join(app, hotguard.PREV, str(patch))
    shutil.rmtree(prev, ignore_errors=True)
    replaced, added = [], []
    for rel in files:
        cur = os.path.join(app, rel)
        if os.path.isfile(cur):
            keep = os.path.join(prev, rel)
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            shutil.copy2(cur, keep)
            replaced.append(rel)
        else:
            added.append(rel)
    prev_state = {k: v for k, v in st.items() if k != "prev_state"}
    new_state = {"base": version, "patch": patch, "commit": commit, "pending": True, "boots": 0,
                 "prev_patch": int(st.get("patch") or 0), "replaced": replaced, "added": added,
                 "bad": st.get("bad") or [], "notes": man.get("notes") or {}, "applied_ts": int(time.time()),
                 "prev_state": prev_state, "swapped": False}
    hotguard.save(app, new_state)          # saved first: an interrupted swap is still rolled back
    for rel in files:
        dst = os.path.join(app, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(os.path.join(stage, rel), dst)
    new_state["swapped"] = True
    hotguard.save(app, new_state)
    shutil.rmtree(stage, ignore_errors=True)
    return {"applied": patch, "files": len(files)}


def restart_self():
    """Start this dashboard again in the same process (same PID for systemd); the miner is not touched."""
    os.execv(sys.executable, [sys.executable, "-m", "siwdash"] + sys.argv[1:])


class HotUpdater:
    def __init__(self, cfg, store, stop_evt, demo=False, app=None, busy=None, install_id=None):
        self.cfg, self.store, self.stop_evt, self.demo = cfg, store, stop_evt, demo
        self.app = app or hotguard.app_dir()
        # True while the dashboard runs a miner job (threads, mode, resync...): never restart in the middle of one
        self.busy = busy or (lambda: False)
        self.install_id = install_id or (lambda: None)
        self.state = {"checked": None, "result": None}

    def view(self):
        st = hotguard.current(self.app, __version__)
        return {"version": hotguard.effective_version(self.app, __version__), "patch": st.get("patch") or 0,
                "pending": bool(st.get("pending")), "rolled_back": st.get("rolled_back"),
                "checked": self.state["checked"], "result": self.state["result"]}

    def _wait_idle(self, max_s=3600):
        end = time.time() + max_s
        while self.busy() and time.time() < end:
            if self.stop_evt.wait(10):
                return False
        return not self.busy()

    def check_once(self, local=None):
        """One round; returns the result. Restarts the dashboard (not the miner) after a patch is applied."""
        if self.busy():
            r = {"skip": "a miner job is running; checking later"}
        else:
            try:
                with APPLY_LOCK:
                    r = check_and_apply(self.app, install_id=self.install_id(), local=local)
            except Exception as e:  # noqa: BLE001 - never stop the update thread
                r = {"error": "%s: %s" % (type(e).__name__, e)}
        self.state.update(checked=int(time.time()), result=r)
        if r.get("applied"):
            try:
                self.store.add_event("hotfix", "info", {"version": "%s.%d" % (__version__, r["applied"]),
                                                        "files": r.get("files")})
            except Exception:  # noqa: BLE001
                pass
            if self._wait_idle():      # a job that started during the download finishes first
                time.sleep(1)
                restart_self()
        return r

    def local_loop(self):
        """Watch the desktop update folder; a new or changed signed manifest there is applied at once."""
        seen = {}
        while not self.stop_evt.wait(LOCAL_POLL_S):
            for d in local_dirs():
                m = os.path.join(d, "hotfix-manifest.json")
                try:
                    key = (os.path.getmtime(m), os.path.getsize(m))
                except OSError:
                    continue
                if seen.get(d) == key:
                    continue
                r = self.check_once(local=d)
                if r.get("applied"):
                    return               # restarted (or about to): the new dashboard watches again
                if _final(r):
                    seen[d] = key        # nothing will change until the folder does
                # anything else (half-copied folder, a miner job running, a patch still pending, a read error)
                # is tried again on the next round

    def loop(self):
        if not self.demo:
            import threading
            threading.Thread(target=self.local_loop, daemon=True).start()
        if self.demo or not self.cfg.get("auto_hotfix", True):
            return
        first = int(os.environ.get("SIWDASH_HOTFIX_FIRST_S") or FIRST_CHECK_S + random.randint(0, 60))  # env: tests only
        if self.stop_evt.wait(first):
            return
        while not self.stop_evt.is_set():
            self.check_once()
            if self.stop_evt.wait(int(os.environ.get("SIWDASH_HOTFIX_INTERVAL_S") or INTERVAL_S + random.randint(0, 120))):
                return
