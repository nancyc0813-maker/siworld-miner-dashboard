import argparse
import os
import signal
import sys
import threading

# Hot-update boot guard: runs before any other dashboard module is imported, so a broken hot update (one that
# fails on import or never serves its API) is undone after a few starts. hotguard.py is never hot-updated.
from . import hotguard
try:
    HOT_BOOT = hotguard.on_boot()
    hotguard.start_deadline()          # a pending patch that hangs instead of crashing is also undone
except Exception:  # noqa: BLE001 - the guard must never stop the dashboard
    HOT_BOOT = "error"

from . import __version__
from .config import Config, DEFAULT_CONFIG_PATH
from .store import Store
from .collector import Collector
from .server import serve


def main(argv=None):
    ap = argparse.ArgumentParser(prog="siwdash", description="SIWORLD miner dashboard")
    ap.add_argument("--config", help="config file (default ~/.config/siworld-dashboard/config.json)")
    ap.add_argument("--demo", action="store_true", help="run with a simulated miner")
    ap.add_argument("--port", type=int)
    ap.add_argument("--init-config", action="store_true", help="write a default config file and exit")
    ap.add_argument("--fetch-wallet", action="store_true",
                    help="download + verify the official web wallet files (no keys are created) and exit")
    ap.add_argument("--version", action="version", version="siwdash " + __version__)
    a = ap.parse_args(argv)
    if a.demo and not a.config and not os.environ.get("SIWDASH_CONFIG"):
        # the demo never writes the real dashboard settings
        a.config = os.path.join(os.path.dirname(DEFAULT_CONFIG_PATH), "config-demo.json")
    cfg = Config(a.config)
    if a.init_config:
        if not os.path.exists(cfg.path):
            cfg.save()
        print(cfg.path)
        return 0
    if a.fetch_wallet:
        from . import wallet
        try:
            meta = wallet.fetch_official(os.path.join(cfg.data_dir, "official-wallet"))
        except Exception as e:  # noqa: BLE001
            print("official wallet download failed: %s" % e, file=sys.stderr)
            return 1
        print("official wallet files verified: %d" % len(meta["files"]))
        return 0
    if a.port:
        cfg.data["port"] = a.port
    cfg.ensure_lan_token()
    if a.demo:
        from .demo import DemoMiner
        miner = DemoMiner(cfg)
        os.environ.setdefault("SIWDASH_DATA", os.path.join(cfg.data_dir, "demo"))
        db = os.path.join(cfg.data_dir, "history-demo.db")
        if os.path.exists(db):
            os.remove(db)
    else:
        from .miner import RealMiner
        miner = RealMiner(cfg)
        db = os.path.join(cfg.data_dir, "history.db")
    store = Store(db)
    if a.demo:
        from .demo_history import backfill
        backfill(store, miner)
    col = Collector(cfg, miner, store)
    httpd = serve(cfg, col)
    threading.Thread(target=col.run, daemon=True).start()
    host, port = httpd.server_address[:2]
    if not a.demo:
        threading.Thread(target=hotguard.watch, args=(lambda: bool((col.snapshot or {}).get("ts")),),
                         daemon=True).start()
    if HOT_BOOT == "rolled_back":
        store.add_event("hotfix_rollback", "error", {"text": "a hot update did not start; the previous files were restored"})
    print("SIWORLD dashboard %s on http://%s:%d %s" % (__version__, "127.0.0.1" if host in ("0.0.0.0", "127.0.0.1") else host, port,
                                                        "(demo)" if a.demo else ""), flush=True)
    if cfg["lan"]["enabled"]:
        print("LAN mode ON: open http://<this-ip>:%d/?token=<token from config>" % port, flush=True)
    def _term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        m = getattr(col, "metrics", None)
        if hasattr(m, "shutdown"):
            m.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
