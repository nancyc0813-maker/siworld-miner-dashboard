"""Backfill 24h of simulated history so demo charts are not empty."""
import math
import random
import time


def backfill(store, miner):
    now = time.time()
    t = now - 24 * 3600
    h = miner.height0 - int(18 * 3600 / 238)
    while t < now:
        running = not (now - 9 * 3600 < t < now - 9 * 3600 + 420)
        hr = 116.5 * 10 + 25 * math.sin(t / 300) + random.uniform(-18, 18) if running else None
        if now - 14 * 3600 < t < now - 13.2 * 3600 and hr:
            hr *= 0.55
        phase = (t % 600) / 600
        gaming = 0.55 < phase < 0.75
        others = (38 if gaming else 12) + 6 * math.sin(t / 37) + random.uniform(-3, 3)
        level = 0 if (gaming or not running) else max(10, min(55, round((55 - others) / 8) * 8))
        if hr:
            hr = hr * (0.02 if level == 0 else level / 83.0)
        h_t = miner.height0 + int((t - miner.t0) / 238)
        store.add_sample({"ts": int(t * 1000), "hr": hr, "hr1": hr and hr - 3, "hr10": hr and hr * 0.99,
                          "height": h_t if running else None, "tip": h_t, "peers": (2 if int(t / 600) % 3 else 3) if running else None,
                          "cpu": (88 + random.uniform(-4, 4)) if running else 4.0, "mem_used": 9.4e9 + random.uniform(-2e8, 2e8),
                          "rss": 8.23e9 if running else None, "running": running,
                          "sys_cpu": min(100, others + (0 if level == 0 else level)), "others": others, "level": level if running else None})
        t += 30
    s9 = int((now - 9 * 3600) * 1000)
    store.add_event("service", "warning", {"from": "active", "to": "inactive"}, ts=s9)
    store.add_event("control", "info", {"action": "service", "value": "start"}, ts=s9 + 400_000)
    store.add_event("service", "success", {"from": "inactive", "to": "active"}, ts=s9 + 420_000)
    store.add_event("alert", "warning", {"rule": "hashrate_drop", "title": "📉 算力下降 Hashrate drop", "body": "1 分鐘 640 H/s"}, ts=int((now - 13.9 * 3600) * 1000))
    store.add_event("watchdog_restart", "warning", {"count": 1}, ts=int((now - 5.7 * 3600) * 1000))
    for k in range(6):
        tt = int((now - (k * 600 + 200)) * 1000)
        store.add_event("throttle", "warning", {"action": "pause", "reason": "gpu_busy,heavy_apps", "how": "CPUQuota=12% (demo)"}, ts=tt)
        store.add_event("throttle", "info", {"action": "resume", "to": 40, "reason": "cap", "how": "CPUQuota=480% (demo)"}, ts=tt + 150000)
    for fh in miner.found_heights:
        ts = int((miner.t0 + (fh - miner.height0) * 238) * 1000)
        store.add_block(fh, ts, miner.run_id, "voyager", "demo")
        store.add_event("block_found", "success", {"height": fh}, ts=ts)
