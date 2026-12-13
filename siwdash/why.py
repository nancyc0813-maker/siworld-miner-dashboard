"""Why is this PC not mining right now? One plain answer for the overview banner.

Same codes and order as the desktop app's self-diagnosis (desktop/src-tauri/src/diag.rs `classify`, listed in
DIAGNOSIS.md), worked out from the dashboard snapshot alone. The dashboard knows two things the desktop check
does not, and names them with `by` under the code `miner_stopped`:
  by="user"     the user pressed Stop (stays stopped until they press Start)
  by="throttle" the dashboard's own safety rules paused it (overheat, schedule, low RAM, ...; resumes by itself)
  by="restart"  the dashboard is applying a setting (stop, change, start) right now
  by=None       stopped for another reason (the service is down or failed)
Pure function (tested in tests/test_why.py). Returns None while the miner mines.
"""

# diag.rs BETWEEN_BLOCKS: a caught-up miner stops for a few seconds per new block; that is still mining
BETWEEN_BLOCKS = ("awaiting_validated_parent_state", "preparing", "refilling", "networking", "committing",
                  "waiting_for_padding")
# the official miner refuses to start below 10 GiB available (Light mode); diag.rs uses the same number
NEED_GIB = 10.0
# throttle pause reasons that have plain wording in the panel (rs_* strings); anything else is not shown raw
PAUSE_REASONS = ("cpu_hot", "gpu_hot", "ram_low", "gpu_busy", "user_active", "heavy_apps", "schedule_pause")


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _failure(st):
    for k in ("production_failure", "stall_alarm"):
        v = st.get(k)
        if v not in (None, "", "null", False):
            return True
    return False


def not_mining(snap):
    """{"code", "by", "action", ...facts} when the miner is not mining, else None. `action` is "start" when the
    user's own Start button is the fix, else None (the miner or the dashboard fixes it by itself)."""
    s = snap or {}
    st = s.get("status") or {}
    svc = s.get("service") or {}
    th = s.get("throttle") or {}
    job = s.get("job") or {}
    running = bool(st.get("running"))
    phase = st.get("phase")
    h, tip = _int(st.get("local_height")), _int(s.get("network_tip"))

    def out(code, **kw):
        d = {"code": code, "by": None, "action": None}
        d.update(kw)
        return d

    # 1. the user's own stop wins over everything: only they start it again
    if s.get("user_stopped") and not running:
        return out("miner_stopped", by="user", action="start")
    # 2. the dashboard's safety pause (it may keep the miner process alive at ~1 %: not mining either way)
    if th.get("paused") or th.get("stopped_by_throttle"):
        reasons = [r for r in (th.get("reasons") or []) if r in PAUSE_REASONS]
        return out("miner_stopped", by="throttle", reasons=reasons, resume_in_s=th.get("resume_in_s"))
    # 3. mining (diag.rs: caught up and in the mining phase, or only between two blocks)
    behind = h is not None and tip is not None and tip > h + 1
    caught_up = st.get("sync_status") == "caught_up" or (phase in BETWEEN_BLOCKS and bool(h) and not behind)
    if running and caught_up and (phase == "mining" or phase in BETWEEN_BLOCKS):
        return None
    # 4. a setting is being applied (stop -> change -> start): it comes back by itself
    # (only while the job runs: "intentional_stop" stays set for 10 minutes and would hide a real crash)
    if not running and job.get("state") == "running":
        return out("miner_stopped", by="restart")
    # 5. not enough memory for the official miner to start (its own number, as in diag.rs)
    eff = (st.get("hardware") or {}).get("effective_available_memory_bytes")
    if not running and isinstance(eff, (int, float)) and 0 < eff < NEED_GIB * 1024 ** 3:
        return out("low_wsl_memory", gb=round(eff / 1024 ** 3, 1), action="start")
    # 6. setup not finished (the setup wizard asks for the address)
    if (s.get("setup") or {}).get("configured") is False:
        return out("not_installed")
    # 7. the service is down
    if svc.get("active_state") == "activating":
        return out("syncing", starting=True, h=h, tip=tip)
    if svc.get("active_state") in ("failed", "inactive") or (s.get("status") is not None and not running):
        return out("miner_stopped", failed=svc.get("active_state") == "failed", action="start")
    if not s.get("status"):
        return out("unknown")
    # 8. the miner says something is wrong
    if _failure(st):
        return out("miner_failure")
    # 9. no official node to talk to
    if st.get("connections") == 0:
        return out("no_peers")
    # 10. starting or catching up
    starting = phase in (None, "starting", "unconfigured", "waiting_for_current_peer_tip") or not h
    return out("syncing", starting=starting, h=h, tip=tip,
               pct=round(100.0 * h / tip, 1) if h and tip and tip >= h else None)
