"""Alert rules + notifiers (Windows toast from WSL, Telegram). Notifications run in background threads."""
import glob
import json
import math
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

TEXT = {
    "block_found": ("⛏️ 挖到區塊！Block found", "高度 Height {height} · Voyager 約 {sip} SIP（24 個區塊後可用 / matures after 24 blocks）"),
    "miner_stopped": ("⏹ 礦工已停止 Miner stopped", "服務狀態 Service state: {state}"),
    "miner_crashed": ("💥 礦工異常 Miner crashed", "systemd 結果 result={result}, 重啟次數 restarts={restarts}"),
    "watchdog_restart": ("🐕 看門狗重啟 Watchdog restart", "累計 Total: {count} · {detail}"),
    "sync_stuck": ("⏳ 同步卡住 Sync stuck", "本地高度 {height} 已 {minutes} 分鐘未前進（網路 {tip}）/ local height unchanged"),
    "no_block": ("⌛ 很久沒挖到區塊 No block for a long time", "已 {hours:.1f} 小時沒挖到區塊；照目前算力平均約 {avg:.1f} 小時一塊，這麼久都沒挖到的機率約 {p:.0f}% / {hours:.1f} h without a block (about {avg:.1f} h expected)"),
    "zero_peers": ("🔌 沒有節點連線 Zero peers", "已 {minutes} 分鐘 0 個連線 / no peers"),
    "hashrate_drop": ("📉 算力下降 Hashrate drop", "1 分鐘 {now:.0f} H/s，低於 1 小時平均 {avg:.0f} H/s 的 {percent}%"),
    "recovered": ("✅ 已恢復 Recovered", "{what}"),
    "test": ("🔔 SIWORLD Dashboard 測試通知", "通知設定正常 · Notifications work"),
}

PS_TOAST = r"""
$ErrorActionPreference='Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
$null = $t.Item(0).AppendChild($x.CreateTextNode($env:SIWDASH_TITLE))
$null = $t.Item(1).AppendChild($x.CreateTextNode($env:SIWDASH_BODY))
$n = [Windows.UI.Notifications.ToastNotification]::new($x)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show($n)
"""


def is_wsl():
    try:
        with open("/proc/version", encoding="utf-8") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def find_powershell():
    p = shutil.which("powershell.exe")
    if p:
        return p
    for c in ("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",):
        if os.path.exists(c):
            return c
    return None


def _interop_env():
    env = dict(os.environ)
    if not env.get("WSL_INTEROP"):
        # systemd user services do not inherit WSL_INTEROP; pick the newest interop socket.
        socks = sorted(glob.glob("/run/WSL/*_interop"), key=lambda p: os.path.getmtime(p), reverse=True)
        if socks:
            env["WSL_INTEROP"] = socks[0]
    return env


def windows_toast(title, body):
    ps = find_powershell()
    if not ps:
        return False, "powershell.exe not found (toast only works under WSL)"
    env = _interop_env()
    env["SIWDASH_TITLE"], env["SIWDASH_BODY"] = title, body
    env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV", ""), "SIWDASH_TITLE", "SIWDASH_BODY"]))
    try:
        p = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", PS_TOAST], env=env,
                           capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        return p.returncode == 0, (p.stderr or p.stdout).strip()[:300]
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def telegram(token, chat_id, title, body):
    if not token or not chat_id:
        return False, "telegram not configured"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": "%s\n%s" % (title, body)}).encode()
    try:
        with urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % token, data=data, timeout=15) as r:
            ok = json.loads(r.read().decode()).get("ok")
        return bool(ok), "ok" if ok else "telegram rejected the message"
    except Exception as e:  # noqa: BLE001 - never leak the token in errors
        return False, type(e).__name__ + ": " + str(e).replace(token, "***")[:200]


class Alerts:
    def __init__(self, cfg, store, broadcast):
        self.cfg, self.store, self.broadcast = cfg, store, broadcast
        self.last_sent = {}
        self.state = {"height": None, "height_since": None, "zero_since": None, "low_since": None,
                      "active": None, "watchdog": None, "mined": None, "n_restarts": None, "result": None,
                      "behind_since": None, "mining_since": None, "flags": set()}

    def _acfg(self):
        return self.cfg["alerts"]

    def send(self, kind, force=False, **kw):
        a = self._acfg()
        rule = a["rules"].get(kind, {"enabled": True})
        if not force and not rule.get("enabled", True):
            return
        now = time.time()
        cool = a.get("cooldown_minutes", 30) * 60
        if not force and kind not in ("block_found", "recovered") and now - self.last_sent.get(kind, 0) < cool:
            return
        self.last_sent[kind] = now
        t, b = TEXT[kind]
        try:
            body = b.format(**kw)
        except (KeyError, ValueError):
            body = b
        sev = {"block_found": "success", "recovered": "success", "test": "info"}.get(kind, "warning")
        ev = self.store.add_event("alert", sev, {"rule": kind, "title": t, "body": body, **{k: v for k, v in kw.items() if isinstance(v, (int, float, str))}})
        self.broadcast("event", ev)

        def deliver():
            results = {}
            if a.get("windows_toast") and (is_wsl() or force):
                results["toast"] = windows_toast(t, body)
            tg = a.get("telegram", {})
            if tg.get("enabled"):
                results["telegram"] = telegram(tg.get("bot_token"), tg.get("chat_id"), t, body)
            self.broadcast("alert_delivery", {"rule": kind, "results": {k: {"ok": v[0], "detail": v[1]} for k, v in results.items()}})
        threading.Thread(target=deliver, daemon=True).start()

    def evaluate(self, snap):
        """Called every poll with the merged snapshot."""
        s, r = self.state, self._acfg()["rules"]
        now = time.time()
        st = snap.get("status") or {}
        svc = snap.get("service") or {}
        active = svc.get("active_state") if svc else ("active" if st.get("running") else ("inactive" if st else None))

        # service stopped / crashed
        if s["active"] in ("active",) and active in ("inactive", "failed", "deactivating"):
            if active == "failed" or svc.get("result") not in (None, "success"):
                self.send("miner_crashed", result=svc.get("result"), restarts=svc.get("n_restarts"))
            elif not snap.get("intentional_stop") and not (snap.get("throttle") or {}).get("stopped_by_throttle"):
                self.send("miner_stopped", state=active)
        if s["n_restarts"] is not None and (svc.get("n_restarts") or 0) > s["n_restarts"]:
            self.send("miner_crashed", result=svc.get("result"), restarts=svc.get("n_restarts"))
        s["active"], s["n_restarts"] = active, svc.get("n_restarts")

        # watchdog
        wd = st.get("watchdog_restarts")
        if wd is not None and s["watchdog"] is not None and wd > s["watchdog"]:
            self.send("watchdog_restart", count=wd, detail=snap.get("last_watchdog_text") or "")
        if wd is not None:
            s["watchdog"] = wd

        # block found (mined counter in this run)
        mined = st.get("session_mined_blocks")
        if mined is not None and s["mined"] is not None and mined > s["mined"]:
            h = st.get("session_last_mined_height") or st.get("local_height")
            self.send("block_found", height=h, sip=snap.get("sip_per_block") or "?")
        if mined is not None or not st.get("running"):
            s["mined"] = mined if mined is not None else (0 if st else s["mined"])

        if not st.get("running"):
            s["height_since"] = s["zero_since"] = s["low_since"] = s["behind_since"] = s["mining_since"] = None
            return

        # sync stuck: height not moving while the network is ahead, or not caught up for long
        h = st.get("local_height")
        if h is not None and h != s["height"]:
            s["height"], s["height_since"] = h, now
            if "sync_stuck" in s["flags"]:
                s["flags"].discard("sync_stuck")
                self.send("recovered", what="同步恢復 Sync moving again (height %s)" % h)
        tip = snap.get("network_tip")
        mins = r["sync_stuck"].get("minutes", 20)
        # Only a node that has been behind the whole time is stuck. A new block's header arriving makes the node
        # briefly "behind" for a few seconds; after 20 quiet minutes on the network that moment alone used to fire
        # this alert although nothing was wrong (6 of 7 alerts on 2026-12-09).
        behind = (tip and h is not None and tip > h) or st.get("sync_status") not in ("caught_up", None)
        if behind:
            s["behind_since"] = s["behind_since"] or now
        else:
            s["behind_since"] = None
        if (s["height_since"] and now - s["height_since"] > mins * 60
                and s["behind_since"] and now - s["behind_since"] > mins * 60):
            if "sync_stuck" not in s["flags"]:
                s["flags"].add("sync_stuck")
                self.send("sync_stuck", height=h, tip=tip or "n/a", minutes=mins)

        # no block for much longer than this machine's own expected time per block (chance below 5%)
        if st.get("phase") == "mining" or s["mining_since"]:
            s["mining_since"] = s["mining_since"] or now
        est = ((snap.get("economics") or {}).get("estimate") or {}).get("seconds_per_block")
        blocks = (snap.get("economics") or {}).get("blocks") or []
        last = max([b.get("ts") or 0 for b in blocks] or [0]) / 1000.0
        since = now - max(last, s["mining_since"] or now)
        factor = r.get("no_block", {}).get("factor", 3)
        if (snap.get("throttle") or {}).get("paused"):
            pass                                     # (audit L3) paused for heat / schedule on purpose: not a fault
        elif est and est > 0 and since > factor * est:
            if "no_block" not in s["flags"]:
                s["flags"].add("no_block")
                self.send("no_block", hours=since / 3600.0, avg=est / 3600.0, p=100.0 * math.exp(-since / est))
        elif "no_block" in s["flags"] and since < factor * (est or 0):
            s["flags"].discard("no_block")

        # zero peers
        peers = st.get("connections")
        if peers == 0:
            s["zero_since"] = s["zero_since"] or now
            if now - s["zero_since"] > r["zero_peers"].get("minutes", 10) * 60 and "zero_peers" not in s["flags"]:
                s["flags"].add("zero_peers")
                self.send("zero_peers", minutes=r["zero_peers"].get("minutes", 10))
        elif peers:
            s["zero_since"] = None
            if "zero_peers" in s["flags"]:
                s["flags"].discard("zero_peers")
                self.send("recovered", what="節點已連線 Peers: %s" % peers)

        # hashrate drop vs 1h average
        hr1 = (st.get("hashrate") or {}).get("m1")
        avg = snap.get("hr_avg_1h")
        pct = r["hashrate_drop"].get("percent", 50)
        # 2.0.3 (audit L3): a lower hashrate the throttle asked for (pause, a lower cap, fewer threads, the user at the
        # PC) is not a fault; only a drop while the throttle held its limit for the whole hour counts
        thr = snap.get("throttle") or {}
        lc = (thr.get("last_change") or 0) / 1000.0
        lv = thr.get("level")
        planned = bool(thr.get("paused")) or bool(lc and now - lc < 3600 and lv is not None and lv < 90)
        if planned:
            s["low_since"] = None
        if not planned and hr1 is not None and avg and snap.get("hr_avg_1h_n", 0) > 100 and hr1 < avg * pct / 100.0:
            s["low_since"] = s["low_since"] or now
            if now - s["low_since"] > r["hashrate_drop"].get("minutes", 10) * 60 and "hashrate_drop" not in s["flags"]:
                s["flags"].add("hashrate_drop")
                self.send("hashrate_drop", now=hr1, avg=avg, percent=pct)
        elif hr1 is not None:
            s["low_since"] = None
            if "hashrate_drop" in s["flags"] and avg and hr1 >= avg * pct / 100.0:
                s["flags"].discard("hashrate_drop")
                self.send("recovered", what="算力恢復 Hashrate %.0f H/s" % hr1)
