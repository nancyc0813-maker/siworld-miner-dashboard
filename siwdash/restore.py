"""2.0.5: put back what the dashboard changed for "steady speed" and "CPU boost off", before it is removed.

Run by scripts/uninstall.sh (dashboard removed, miner kept): `python3 -m siwdash.restore`.
  * the miner's thread count: her own setting again ("6" or "auto"), if the dashboard was running fewer threads.
    A running miner is stopped, set and started again; a stopped miner is only set, never started.
  * Windows "maximum processor state": her values back into the power plan they were taken from.
Prints one line per action. Never raises; exit code 0 even when there was nothing to do."""
import json
import os
import sys


def _kv(store, key):
    try:
        v = store.kv_get(key)
        return json.loads(v) if isinstance(v, str) else v
    except Exception:  # noqa: BLE001
        return None


def main():
    from .config import Config
    from .store import Store
    cfg = Config()
    db = os.path.join(cfg.data_dir, "history.db")
    if not os.path.exists(db):
        print("[siwdash] restore: no dashboard data, nothing to put back")
        return 0
    store = Store(db)
    # 2.0.6: the desktop app closing everything only needs the Windows power setting back; the miner's threads stay
    # as they are (the dashboard goes on from there when the app is opened again)
    only_boost = os.environ.get("SIWDASH_RESTORE_ONLY") == "boost"
    st = _kv(store, "steady_threads") or {}
    if not only_boost and st.get("ours") and st.get("full_value"):
        from .miner import RealMiner
        m = RealMiner(cfg)
        steps = m._config_steps(["config", "threads", str(st["full_value"])])
        ok = True
        for name, fn in steps:
            rc, out, err = fn()
            if rc != 0:
                ok = False
                print("[siwdash] restore: %s failed: %s" % (name, (err or out or "")[:200]))
                break
        if ok:
            store.kv_set("steady_threads", json.dumps(dict(st, ours=None)))
            print("[siwdash] restore: miner threads back to %s" % st["full_value"])
    b = _kv(store, "boost_saved")
    if b and b.get("scheme"):
        from . import winpower
        if winpower.set_max_state(b["scheme"], b["ac"], b["dc"]):
            store.kv_set("boost_saved", json.dumps(None))
            print("[siwdash] restore: maximum processor state back to %s/%s %%" % (b["ac"], b["dc"]))
        else:
            # Windows side not reachable from here: say exactly what to set, the user (or the Windows uninstaller) does it
            print("BOOST_RESTORE:%s:%s:%s" % (b["scheme"], b["ac"], b["dc"]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 - an uninstall must never stop here
        print("[siwdash] restore skipped: %s: %s" % (type(e).__name__, e))
        sys.exit(0)
