"""The "update log": which versions run here and every update attempt with its result, in one place.

Sources (read-only, local): the Windows desktop app's log (reached from WSL under /mnt/<drive>/Users/...), and the
dashboard's own events (miner updates, dashboard version changes). Only update-related lines are shown.
"""
import glob
import os
import re
import time

from . import __version__, whatsnew

APP_LOG_GLOB = "/mnt/*/Users/*/AppData/Local/SIWORLD Miner/logs/app.log"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (.*)$")
KEEP = re.compile(r"auto update|^update[: ]|update installer exit|update check failed|dashboard (refresh|update|\S+ -> )|"
                  r"^app \d[\w.]* start|miner update|SIVault")
BAD = re.compile(r"fail|error|exit [1-9]|mismatch|refus", re.I)
APP_START = re.compile(r"^app (\d[\w.]*) start")


def _app_log(pattern=APP_LOG_GLOB, tail_bytes=400_000):
    """Text of the newest desktop-app log visible from here, or ''."""
    try:
        paths = sorted(glob.glob(pattern), key=lambda p: os.path.getmtime(p), reverse=True)
    except OSError:
        return ""
    for p in paths:
        try:
            with open(p, "rb") as f:
                f.seek(0, os.SEEK_END)
                n = f.tell()
                f.seek(max(0, n - tail_bytes))
                return f.read().decode("utf-8", "replace")
        except OSError:
            continue
    return ""


def parse_app_log(text, limit=200):
    """Update-related lines of the app log, newest first: [{ts_ms, text, ok}]; also the app version last started."""
    out, app_ver = [], None
    for raw in text.splitlines():
        m = LINE.match(ANSI.sub("", raw).rstrip())
        if not m:
            continue
        ts, msg = m.group(1), m.group(2).strip()
        s = APP_START.match(msg)
        if s:
            app_ver = s.group(1)
        if not KEEP.search(msg):
            continue
        try:
            ms = int(time.mktime(time.strptime(ts, "%Y-%m-%d %H:%M:%S")) * 1000)
        except ValueError:
            continue
        out.append({"ts": ms, "source": "app", "text": msg[:300], "ok": not BAD.search(msg)})
    out.reverse()
    return out[:limit], app_ver


def view(store, miner_update=None, app_log_text=None, miner_version_line=None):
    text = _app_log() if app_log_text is None else app_log_text
    entries, app_ver = parse_app_log(text)
    for e in store.events(2000):
        if e.get("kind") in ("miner_update", "dashboard_update", "hotfix", "hotfix_rollback"):
            d = e.get("data") or {}
            txt = ("dashboard %s -> %s" % (d.get("from") or "?", d.get("to")) if e["kind"] == "dashboard_update"
                   else "hot update %s downloaded and checked (%s files), restarting dashboard" % (d.get("version"), d.get("files"))
                   if e["kind"] == "hotfix" else "hot update undone: " + str(d.get("text"))
                   if e["kind"] == "hotfix_rollback" else "miner update %s -> %s%s" % (d.get("from") or "?", d.get("to") or "?", "" if d.get("started", True) else " (not started)"))
            entries.append({"ts": e.get("ts"), "source": "dashboard", "text": txt, "ok": e.get("severity") != "error"})
    entries.sort(key=lambda x: x.get("ts") or 0, reverse=True)
    mu = miner_update or {}
    mv = mu.get("installed")
    if not mv and miner_version_line:   # "siworld-miner 0.1.1"
        parts = str(miner_version_line).split()
        mv = parts[1] if len(parts) > 1 else parts[0] if parts else None
    return {"dashboard": whatsnew.running(), "app": app_ver, "miner": mv, "miner_published": mu.get("published"),
            "app_log_found": bool(text), "entries": entries[:300], "notes": whatsnew.history()}


def app_info(text=None, path_pattern=APP_LOG_GLOB, now=None):
    """For the anonymous report (1.1.7): which desktop-app version last started, how long ago the app last wrote its
    log, and its last update failure (short). Tells why a PC does not update (app closed, no signature, ...)."""
    now = now or time.time()
    age = None
    if text is None:
        try:
            paths = sorted(glob.glob(path_pattern), key=os.path.getmtime, reverse=True)
            if paths:
                age = int((now - os.path.getmtime(paths[0])) // 60)
        except OSError:
            pass
        text = _app_log(path_pattern)
    if not text:
        return None
    entries, ver = parse_app_log(text)
    err = next((e["text"] for e in entries if not e.get("ok")), None)
    return {"ver": ver, "log_age_min": age, "last_err": err[:120] if err else None}
