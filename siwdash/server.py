"""HTTP server: static UI, JSON API, Server-Sent Events. Python stdlib only."""
import math
import hmac
import http.cookies
import copy
import json
import mimetypes
import os
import queue
import secrets
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .alerts import windows_toast, telegram
from . import __version__, updatelog, whatsnew

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
CSRF = secrets.token_urlsafe(32)
MAX_BODY = 16 * 1024


def _qint(q, k, default):
    try:
        return int((q.get(k) or [default])[0])
    except (TypeError, ValueError):
        return default


def make_handler(cfg, col):
    lan = cfg["lan"]
    port = cfg["port"]
    local_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port, "[::1]:%d" % port}

    class H(BaseHTTPRequestHandler):
        server_version = "siwdash"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet
            pass

        # ---------- helpers ----------
        def _sec_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                             "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")

        def send_json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._sec_headers()
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            if not lan.get("enabled"):
                if self.headers.get("Host", "") not in local_hosts:
                    self.send_json({"error": "forbidden host"}, 403)
                    return False
                return True
            token = lan.get("token") or ""
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            c = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
            given = (q.get("token") or [""])[0] or (c["siwdash"].value if "siwdash" in c else "")
            if token and hmac.compare_digest(given.encode(), token.encode()):
                if (q.get("token") or [""])[0]:
                    self.send_response(302)
                    self.send_header("Set-Cookie", "siwdash=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000" % token)
                    self.send_header("Location", "/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return False
                return True
            self.send_json({"error": "access token required: open /?token=YOUR_TOKEN"}, 401)
            return False

        def read_json(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("body too large")
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

        def csrf_ok(self):
            return hmac.compare_digest(self.headers.get("X-CSRF", "").encode(), CSRF.encode()) and \
                self.headers.get("Content-Type", "").startswith("application/json")

        # ---------- GET ----------
        def do_GET(self):
            if not self.authorized():
                return
            u = urllib.parse.urlparse(self.path)
            p = u.path
            q = urllib.parse.parse_qs(u.query)
            if p == "/api/stream":
                return self.stream()
            if p == "/api/bootstrap":
                return self.send_json({
                    "csrf": CSRF, "config": cfg.public_view(), "snapshot": col.snapshot,
                    "logs": list(col.logs)[-1500:], "events": col.store.events(300),
                    "chain": col.public_view(), "server_time": int(time.time() * 1000),
                    "whatsnew": whatsnew.unseen(col.store.kv_get("whatsnew_seen")),
                    "whatsnew_history": whatsnew.history()})
            if p == "/api/history":
                rng = min(max(_qint(q, "range", 3600), 300), 30 * 86400)
                return self.send_json(col.store.history(rng, min(max(_qint(q, "points", 360), 10), 2000)))
            if p == "/api/events":
                return self.send_json(col.store.events(min(max(_qint(q, "limit", 300), 1), 2000)))
            if p == "/api/updates":
                st_ = getattr(col, "static", None) or {}
                return self.send_json(updatelog.view(col.store, getattr(getattr(col, "updater", None), "state", None),
                                                     miner_version_line=(st_.get("version") or {}).get("version")))
            if p == "/api/snapshot":
                return self.send_json(col.snapshot)
            if p == "/healthz":
                return self.send_json({"ok": True})
            return self.static(p)

        def static(self, p):
            if p in ("/", ""):
                p = "/index.html"
            path = os.path.normpath(os.path.join(WEB, p.lstrip("/")))
            if not path.startswith(WEB + os.sep) or not os.path.isfile(path):
                return self.send_json({"error": "not found"}, 404)
            with open(path, "rb") as f:
                body = f.read()
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self._sec_headers()
            self.end_headers()
            self.wfile.write(body)

        def stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self._sec_headers()
            self.end_headers()
            self.close_connection = True
            q = queue.Queue(maxsize=500)
            col.subscribe(q)
            try:
                self.wfile.write(b"retry: 3000\n\n")
                if col.snapshot:
                    self.wfile.write(("event: snapshot\ndata: %s\n\n" % json.dumps(col.snapshot, default=str)).encode())
                self.wfile.flush()
                while True:
                    try:
                        kind, data = q.get(timeout=15)
                        msg = "event: %s\ndata: %s\n\n" % (kind, json.dumps(data, ensure_ascii=False, default=str))
                    except queue.Empty:
                        msg = ": ping\n\n"
                    self.wfile.write(msg.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                col.unsubscribe(q)

        # ---------- POST ----------
        def do_POST(self):
            if not self.authorized():
                return
            if not self.csrf_ok():
                return self.send_json({"error": "bad csrf token"}, 403)
            try:
                body = self.read_json()
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
            p = urllib.parse.urlparse(self.path).path
            if p == "/api/temp":
                # 1.1.7: install / remove the CPU temperature component (Windows asks for administrator approval)
                from . import wintemp
                if not cfg["controls_enabled"]:
                    return self.send_json({"error": "controls disabled"}, 403)
                ok, msg = wintemp.start(str(body.get("action", "")))
                return self.send_json({"ok": ok, "message": msg, "temp": wintemp.status()}, 200 if ok else 400)
            if p == "/api/control":
                if not cfg["controls_enabled"]:
                    return self.send_json({"ok": False, "error": "controls disabled in config"}, 403)
                ok, msg = col.control(str(body.get("action", "")), None if body.get("value") is None else str(body["value"]))
                return self.send_json({"ok": ok, "message": msg, "job": col.miner.job}, 200 if ok else 400)
            if p == "/api/throttle/selftest":
                # try 100 / 30 / 60 / 90 % for a few minutes each and measure; saved settings are never changed
                if not cfg["controls_enabled"]:
                    return self.send_json({"ok": False, "error": "controls disabled in config"}, 403)
                if body.get("stop"):
                    col.throttle.stop_selftest("stopped")
                    return self.send_json({"ok": True, "selftest": col.throttle.selftest})
                try:
                    step = max(60, min(900, int(body.get("step_s") or col.throttle.SELFTEST_STEP_S)))
                except (TypeError, ValueError):
                    step = col.throttle.SELFTEST_STEP_S
                ok, msg = col.throttle.start_selftest(step)
                return self.send_json({"ok": ok, "message": msg, "selftest": col.throttle.selftest}, 200 if ok else 409)
            if p == "/api/alerts/config":
                return self.save_alerts(body)
            if p == "/api/alerts/test":
                a = cfg["alerts"]
                res = {}
                if body.get("channel") in (None, "toast"):
                    ok, d = windows_toast("🔔 SIWORLD Dashboard", "測試通知 Test notification ✓")
                    res["toast"] = {"ok": ok, "detail": d}
                if body.get("channel") in (None, "telegram"):
                    tg = a["telegram"]
                    # 2.0.3 (audit): test what is typed in the form, saved or not (the stored values otherwise)
                    tok = str(body.get("bot_token") or "").strip() or tg.get("bot_token")
                    chat = str(body.get("chat_id") or "").strip() or tg.get("chat_id")
                    ok, d = telegram(tok, chat, "🔔 SIWORLD Dashboard", "測試通知 Test notification ✓")
                    res["telegram"] = {"ok": ok, "detail": d}
                return self.send_json({"ok": True, "results": res})
            if p == "/api/throttle/config":
                return self.save_throttle(body)
            if p == "/api/setup/validate":
                from .miner import validate_address
                ok, why = validate_address(str(body.get("address", "")))
                return self.send_json({"ok": ok, "reason": why})
            if p == "/api/setup/apply":
                if not cfg["controls_enabled"]:
                    return self.send_json({"ok": False, "error": "controls disabled in config"}, 403)
                ok, msg = col.setup_apply(str(body.get("address", "")).strip(), str(body.get("profile", "official")), bool(body.get("start")))
                return self.send_json({"ok": ok, "message": msg, "job": col.miner.job}, 200 if ok else 400)
            if p == "/api/wallet/open":
                ok, msg, st = col.wallet_open()
                return self.send_json({"ok": ok, "message": msg, "wallet": st}, 200 if ok else 502)
            if p == "/api/whatsnew/seen":
                col.store.kv_set("whatsnew_seen", whatsnew.running())
                return self.send_json({"ok": True})
            if p == "/api/setup/dismiss":
                cfg.data["setup_done"] = True
                cfg.save()
                return self.send_json({"ok": True})
            if p == "/api/demo/sim" and col.miner.demo:     # demo only: show a not-mining cause
                ok = col.miner.simulate(str(body.get("state") or ""))
                return self.send_json({"ok": ok}, 200 if ok else 400)
            if p == "/api/demo/block" and col.miner.demo:
                col.miner.demo_find_block()
                col.demo_refresh()
                return self.send_json({"ok": True})
            return self.send_json({"error": "not found"}, 404)

        def save_throttle(self, body):
            live = cfg["throttle"]
            tc = json.loads(json.dumps(live))   # validate everything on a copy; apply only if all of it is valid
            ints = {"custom_cap": (5, 100), "heavy_app_percent": (0, 100), "pause_gpu_percent": (0, 100),
                    "max_temp_c": (0, 110), "max_gpu_temp_c": (0, 110), "idle_minutes": (1, 240),
                    "min_level": (1, 90), "pause_level": (1, 20), "down_interval_s": (5, 3600),
                    "resume_after_s": (10, 3600), "hysteresis": (2, 50),
                    "smart_active_cap": (5, 95), "smart_idle_cap": (5, 95), "smart_idle_s": (15, 3600)}
            try:
                for k, (lo, hi) in ints.items():
                    if k in body and body[k] is not None:
                        tc[k] = max(lo, min(hi, int(body[k])))
                if "min_free_ram_gib" in body:
                    v = float(body["min_free_ram_gib"])
                    if not math.isfinite(v):
                        raise ValueError("min_free_ram_gib must be a number")
                    tc["min_free_ram_gib"] = max(0.0, min(64.0, v))
                for k in ("enabled", "idle_only", "low_priority", "huge_pages", "steady_threads", "boost_off_in_schedule"):
                    if k in body:
                        tc[k] = bool(body[k])
                if body.get("profile") in ("smart", "max", "balanced", "eco", "custom", "pause"):
                    tc["profile"] = body["profile"]
                if body.get("pause_method") in ("quota", "stop"):
                    tc["pause_method"] = body["pause_method"]
                if isinstance(body.get("schedule"), list):
                    sched = []
                    for w in body["schedule"][:8]:
                        st_, en_ = str(w.get("start", "")), str(w.get("end", ""))
                        for v in (st_, en_):
                            h, m = v.split(":")
                            if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                                raise ValueError("bad time")
                        prof = w.get("profile") if w.get("profile") in ("smart", "max", "balanced", "eco", "custom", "pause") else "eco"
                        days = sorted({int(d) for d in (w.get("days") or range(7)) if 0 <= int(d) <= 6})
                        item = {"enabled": bool(w.get("enabled")), "start": st_, "end": en_, "profile": prof, "days": days}
                        if w.get("cap") not in (None, ""):
                            item["cap"] = max(5, min(100, int(w["cap"])))
                        sched.append(item)
                    tc["schedule"] = sched
            except (TypeError, ValueError, AttributeError, OverflowError) as e:
                return self.send_json({"ok": False, "error": str(e)}, 400)
            cfg.data["throttle"] = tc   # one assignment: readers see the old or the new settings, never a mix
            cfg.save()
            dropin_err = None
            try:
                col.throttle.write_dropin()   # e.g. huge pages on/off: applies on the miner's next start
            except OSError as e:
                # 2.0.3 (audit): the user is told the setting could not be written (it used to say "saved")
                dropin_err = "drop-in: %s" % e
                col.throttle.last_error = dropin_err
                col.broadcast("event", col.store.add_event("throttle", "error", {"action": "dropin", "how": "failed: %s" % e}))
            if live.get("low_priority") and not tc.get("low_priority"):
                col.throttle.restore_priority()   # 2.0.3: CPUWeight back now; nice 19 ends at the miner's next start
            # what changed, from what to what, and from where (the dashboard page marks its own requests;
            # anything else, e.g. a script, shows as "api") - so a setting can always be traced back
            changes = [{"key": k, "from": live.get(k), "to": tc.get(k)}
                       for k in sorted(set(live) | set(tc)) if live.get(k) != tc.get(k)]
            src = "panel" if self.headers.get("X-Siwdash-Source") == "panel" else "api"
            col.broadcast("event", col.store.add_event("throttle", "info", {"action": "config", "profile": tc["profile"],
                                                                               "enabled": tc["enabled"], "changes": changes, "source": src}))
            return self.send_json({"ok": True, "config": cfg.public_view(), "warning": dropin_err})

        def save_alerts(self, body):
            # 2.0.3 (audit): check everything on a copy first; a bad field changes nothing (it used to keep the
            # fields before it half-saved)
            a = copy.deepcopy(cfg["alerts"])
            rep = copy.deepcopy(cfg.data.get("report") or {})
            try:
                if "windows_toast" in body:
                    a["windows_toast"] = bool(body["windows_toast"])
                if "cooldown_minutes" in body:
                    a["cooldown_minutes"] = max(1, min(1440, int(body["cooldown_minutes"])))
                for name, r in (body.get("rules") or {}).items():
                    if name not in a["rules"] or not isinstance(r, dict):
                        continue
                    dst = a["rules"][name]
                    if "enabled" in r:
                        dst["enabled"] = bool(r["enabled"])
                    for k, lo, hi in (("minutes", 1, 1440), ("percent", 5, 95)):
                        if k in r and k in dst:
                            dst[k] = max(lo, min(hi, int(r[k])))
                tg = body.get("telegram")
                if isinstance(tg, dict):
                    if "enabled" in tg:
                        a["telegram"]["enabled"] = bool(tg["enabled"])
                    if tg.get("chat_id") is not None:
                        a["telegram"]["chat_id"] = str(tg["chat_id"]).strip()[:64]
                    if tg.get("bot_token"):  # empty = keep existing
                        a["telegram"]["bot_token"] = str(tg["bot_token"]).strip()[:128]
                    if tg.get("clear_token"):
                        a["telegram"]["bot_token"] = ""
                rp = body.get("report")          # anonymous problem reports on/off (1.1.4)
                if isinstance(rp, dict) and "enabled" in rp:
                    rep["enabled"] = bool(rp["enabled"])
            except (TypeError, ValueError) as e:
                return self.send_json({"ok": False, "error": str(e)}, 400)
            cfg.data["alerts"] = a
            if rep:
                cfg.data["report"] = rep
            cfg.save()
            return self.send_json({"ok": True, "config": cfg.public_view()})

    return H


def serve(cfg, col):
    host = cfg["lan"]["bind"] if cfg["lan"]["enabled"] else cfg["bind"]
    httpd = ThreadingHTTPServer((host, int(cfg["port"])), make_handler(cfg, col))
    httpd.daemon_threads = True
    return httpd
