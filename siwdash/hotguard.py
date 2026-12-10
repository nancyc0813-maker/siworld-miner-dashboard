"""Boot guard for hot updates. Standard library only; never replaced by a hot update itself (like __init__.py and
__main__.py), so a broken patch can always be undone.

State lives next to the package, in <app>/HOTFIX.json:
  {"base": "1.1.6", "patch": 2, "pending": false, "boots": 0, "prev_patch": 1, "added": [...], "bad": [3], ...}
A newly applied patch is "pending" until the dashboard has served its own API for a while (confirm()). Every start
while pending counts a boot; after MAX_BOOTS failed starts the previous files come back from <app>/.hotfix-prev/."""
import json
import os
import shutil
import time

STATE = "HOTFIX.json"
PREV = ".hotfix-prev"
MAX_BOOTS = 3
# files a hot update may never touch: the version, the entry point and this guard
PROTECTED = ("siwdash/__init__.py", "siwdash/__main__.py", "siwdash/hotguard.py")


def app_dir():
    """<app> = the directory that holds the siwdash package."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _installed_version(app):
    try:
        for line in open(os.path.join(app, "siwdash", "__init__.py"), encoding="utf-8"):
            if line.startswith("__version__"):
                return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return None


def load(app):
    try:
        with open(os.path.join(app, STATE), encoding="utf-8") as f:
            st = json.load(f)
        if isinstance(st, dict):
            return st
    except (OSError, ValueError):
        pass
    return {}


def save(app, st):
    tmp = os.path.join(app, STATE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(app, STATE))


def current(app, version):
    """State for the installed version; a different base (a full install happened) counts as no patch."""
    st = load(app)
    if st.get("base") != version:
        return {"base": version, "patch": 0, "pending": False, "boots": 0, "bad": []}
    st.setdefault("patch", 0)
    st.setdefault("bad", [])
    return st


def effective_version(app=None, version=None):
    """"1.1.6" without a hot update, "1.1.6.2" with patch 2."""
    app = app or app_dir()
    version = version or _installed_version(app) or "0"
    n = int(current(app, version).get("patch") or 0)
    return "%s.%d" % (version, n) if n > 0 else version


def rollback(app, st):
    """Put back the files saved before the pending patch; remove files it added."""
    patch = st.get("patch")
    saved = os.path.join(app, PREV, str(patch))
    for rel in st.get("replaced") or []:
        src = os.path.join(saved, rel)
        if os.path.isfile(src):
            dst = os.path.join(app, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst + ".hfrb")
            os.replace(dst + ".hfrb", dst)
    for rel in st.get("added") or []:
        try:
            os.remove(os.path.join(app, rel))
        except OSError:
            pass
    bad = sorted(set((st.get("bad") or []) + [patch]))
    restored = dict(st.get("prev_state") or {})
    restored.update({"base": st.get("base"), "patch": st.get("prev_patch") or 0, "pending": False, "boots": 0,
                     "bad": bad, "rolled_back": {"patch": patch, "ts": int(time.time())}})
    restored.pop("prev_state", None)
    save(app, restored)
    return restored


def on_boot(app=None):
    """Call first thing at start. Returns "ok", "trying" (a pending patch gets another start) or "rolled_back"."""
    app = app or app_dir()
    version = _installed_version(app)
    st = load(app)
    if not st:
        return "ok"
    if st.get("base") != version:
        # a full install replaced everything: forget patches made for the old version
        save(app, {"base": version, "patch": 0, "pending": False, "boots": 0, "bad": [],
                   "reset_from": {"base": st.get("base"), "patch": st.get("patch")}})
        shutil.rmtree(os.path.join(app, PREV), ignore_errors=True)
        return "ok"
    if not st.get("pending"):
        return "ok"
    st["boots"] = int(st.get("boots") or 0) + 1
    if st["boots"] > MAX_BOOTS:
        rollback(app, st)
        return "rolled_back"
    save(app, st)
    return "trying"


def confirm(app=None):
    """The patched dashboard works: keep it."""
    app = app or app_dir()
    st = load(app)
    if st.get("pending"):
        st["pending"] = False
        st["boots"] = 0
        st["confirmed_ts"] = int(time.time())
        st.pop("prev_state", None)
        save(app, st)
        return True
    return False


def watch(port, app=None, wait_s=None, attempts=3, fetch=None):
    """Run in a thread after start: when a patch is pending, check our own API and confirm, else exit so the
    service manager starts us again (each start counts toward the rollback)."""
    app = app or app_dir()
    if not load(app).get("pending"):
        return None
    import urllib.request
    fetch = fetch or (lambda url: urllib.request.urlopen(url, timeout=10).read())  # nosec - our own localhost API
    time.sleep(wait_s if wait_s is not None else int(os.environ.get("SIWDASH_HOTFIX_CONFIRM_S") or 90))  # env: tests only
    for _ in range(attempts):
        try:
            body = json.loads(fetch("http://127.0.0.1:%d/api/snapshot" % port))
            if isinstance(body, dict) and "ts" in body:
                confirm(app)
                return True
        except Exception:  # noqa: BLE001 - any failure means "not working yet"
            pass
        time.sleep(15)
    os._exit(75)
