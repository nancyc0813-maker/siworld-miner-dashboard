"""Smart auto-throttle (智慧讓位): keep the whole machine responsive while mining.

Mechanism (no miner restarts needed):
  * level  = share of the whole machine the miner may use (0-100 %).
  * apply  = `systemctl --user set-property --runtime <unit> CPUQuota=<level*ncpu>%` (cgroup v2).
  * pause  = a tiny CPUQuota (the node stays connected) or, if configured, `systemctl --user stop`
             (frees RAM). A paused-by-stop miner is only restarted by the throttle itself.
  * fallback when cgroup quotas are unavailable: SIGSTOP/SIGCONT duty-cycling of the miner process.
  * low priority: renice every miner thread to 19 and CPUWeight=1, plus a drop-in so it persists.
Never starts a miner the user stopped."""
import os
import signal
import subprocess
import threading
import time

PROFILES = {"max": 95, "balanced": 75, "eco": 55}
DROPIN_NAME = "50-siwdash-priority.conf"
# The miner's own block verification (ZK proofs, 4 rayon threads) must not be starved: only the hashing
# threads (named eng2-pow-*) are niced at run time, so the unit itself no longer sets Nice=19.
# Nice/CPUWeight only rank processes inside the WSL VM; Windows programs are protected by the CPU quota.
DROPIN = "# Written by SIWORLD Miner Dashboard.\n[Service]\n"
# The official miner checks its thread count against the CPUs it may use WHEN IT STARTS, and a cgroup CPU quota
# counts as fewer CPUs ("Search threads must be 1..4"): every start (ours, systemd's automatic restart, a reboot,
# the desktop app) first removes the dashboard's runtime quota; the dashboard applies its limit again afterwards.
DROPIN_LIFT = "ExecStartPre=-/bin/sh -c 'systemctl --user set-property --runtime %n CPUQuota= || true'\n"
DROPIN_LOW = "CPUWeight=1\n"
# Optional: let glibc back the RandomX dataset with transparent huge pages (no root, no reserved memory).
DROPIN_THP = "Environment=GLIBC_TUNABLES=glibc.malloc.hugetlb=1\n"
# Phases where the miner is not hashing but verifying/preparing: give it room so it gets back to hashing sooner.
VERIFY_PHASES = ("awaiting_validated_parent_state", "preparing", "refilling")


def dropin_text(tc):
    return (DROPIN + DROPIN_LIFT + (DROPIN_LOW if tc.get("low_priority", True) else "")
            + (DROPIN_THP if tc.get("huge_pages") else ""))


def _run(argv, timeout=20):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def _hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def schedule_profile(schedule, now=None):
    """Return the profile of the first enabled schedule window covering `now` (local time), else None."""
    w = schedule_window(schedule, now)
    return w.get("profile", "eco") if w else None


def schedule_window(schedule, now=None):
    """Return the first enabled schedule window covering `now` (local time), else None."""
    t = time.localtime(now)
    minute = t.tm_hour * 60 + t.tm_min
    wd = t.tm_wday  # Monday = 0
    for w in schedule or []:
        if not w.get("enabled"):
            continue
        try:
            a, b = _hm(w["start"]), _hm(w["end"])
        except (KeyError, ValueError):
            continue
        days = w.get("days") or list(range(7))
        if a == b:                      # same start and end (e.g. 00:00 -> 00:00) = the whole day
            inside, day = True, wd
        else:
            inside = (a <= minute < b) if a < b else (minute >= a or minute < b)
            day = wd if (a < b or minute >= a) else (wd - 1) % 7
        if inside and day in days:
            return w
    return None


# How many decisions in a row a pause reason must be seen before mining pauses (about 15 s at a 5 s tick).
# One odd sensor reading must never stop mining.
SUSTAIN = 3


def _smart(tc, m, state, now):
    """'smart' profile: about half the machine while the user is at the PC, more after it has been idle.
    Idle = Windows input idle time (keyboard/mouse). A busy GPU (games, video) also counts as 'in use'.
    If the user keeps coming back right after a boost, the idle wait doubles (60 -> 120 -> 240 -> 300 s)
    so the fan does not go up and down every minute; 10 idle minutes reset it."""
    def num(k, d, lo, hi):
        try:
            return max(lo, min(hi, float(tc.get(k, d))))
        except (TypeError, ValueError):
            return d
    active_cap, idle_cap, base = num("smart_active_cap", 50, 5, 95), num("smart_idle_cap", 90, 5, 95), num("smart_idle_s", 60, 15, 3600)
    need = state.get("smart_need") or base
    idle, gpu = m.get("idle_s"), m.get("gpu")
    prev = state.get("smart_mode")
    if idle is None:
        mode, reason = "active", "idle_unknown"          # cannot see the user (Linux, sampler down): stay polite
    elif gpu is not None and gpu >= 30:
        mode, reason = "active", "gpu_in_use"            # gamepad games / video do not move the mouse
    elif idle >= need:
        mode, reason = "idle", "idle_boost"
    else:
        mode, reason = "active", "user_active_share"
    if mode != prev:
        if prev == "idle" and mode == "active" and now - state.get("smart_since", 0) < 120:
            need = min(300, need * 2)                     # came back soon after the boost: wait longer next time
        state["smart_switch"] = "to_" + mode if prev else None
        state["smart_since"] = now
    if mode == "idle" and idle is not None and idle >= 600:
        need = base
    state["smart_mode"], state["smart_need"] = mode, need
    cap = idle_cap if mode == "idle" else active_cap
    state["cap"] = cap
    return cap, reason


def decide(tc, m, state, now):
    """Pure decision function. Returns (target_level or None for unlimited, 'pause'|None, reasons, profile).

    Public-build policy (2.0): mining keeps going. Busy CPU from other programs only LOWERS the miner's share
    (never below min_level). A full pause happens only for a real, sustained problem: CPU overheating, or
    an optional rule the user switched on (GPU busy, GPU temperature, low RAM, other programs, idle-only)."""
    win = schedule_window(tc.get("schedule"), now)
    profile = (win.get("profile", "eco") if win else None) or tc.get("profile", "eco")
    if profile == "pause":
        return 0, "pause", ["schedule_pause"], profile
    smart_reason = None
    state["smart_switch"] = None
    if profile == "smart":
        cap, smart_reason = _smart(tc, m, state, now)
    else:
        state.pop("smart_mode", None)
        if profile == "custom":   # a schedule window may carry its own custom cap
            cap = (win.get("cap") if win and win.get("cap") else None) or tc.get("custom_cap", 60)
        else:
            cap = PROFILES.get(profile, 55)
    raw = []
    temp = m.get("cpu_temp")
    if temp is not None and tc.get("max_temp_c") and temp >= tc["max_temp_c"]:
        raw.append("cpu_hot")
    gtemp = m.get("gpu_temp")
    if gtemp is not None and tc.get("max_gpu_temp_c") and gtemp >= tc["max_gpu_temp_c"]:
        raw.append("gpu_hot")
    avail = m.get("mem_avail_bytes")
    if avail is not None and tc.get("min_free_ram_gib") and avail < tc["min_free_ram_gib"] * 1024 ** 3:
        raw.append("ram_low")
    if m.get("gpu") is not None and tc.get("pause_gpu_percent") and m["gpu"] >= tc["pause_gpu_percent"]:
        raw.append("gpu_busy")
    idle = m.get("idle_s")
    if tc.get("idle_only") and idle is not None and idle < tc.get("idle_minutes", 5) * 60:
        raw.append("user_active")
    others = state.get("others_ema")
    if others is not None and tc.get("heavy_app_percent") and others >= tc["heavy_app_percent"]:
        raw.append("heavy_apps")
    # a reason counts only after SUSTAIN consecutive sightings
    seen = state.setdefault("seen", {})
    for k in list(seen):
        if k not in raw:
            del seen[k]
    for k in raw:
        seen[k] = seen.get(k, 0) + 1
    reasons = [k for k in raw if seen[k] >= SUSTAIN]
    if reasons:
        return 0, "pause", reasons, profile
    if profile == "max" and cap >= 95:
        return None, None, ["full_power"], profile
    floor = max(tc.get("min_level", 10), 1)
    budget = cap - (others or 0.0)
    tag = [smart_reason] if smart_reason else ["cap"]
    if budget < floor:
        # other programs are busy: keep mining at the floor instead of stopping
        level, tag = floor, tag + ["others_busy"]
    else:
        level = round(min(100.0, budget))
    # verifying a new block uses 4 threads; under a low quota that step took longer and nothing was mined meanwhile
    # Never when other programs are busy; while the user is at the PC at most 10 points over the smart cap.
    if m.get("phase") in VERIFY_PHASES and tc.get("verify_boost", True) and "others_busy" not in tag:
        ncpu = m.get("ncpu") or os.cpu_count() or 4
        need = min(95, -(-400 // max(1, int(ncpu))) + 2)   # about 4 CPUs worth of the machine
        if state.get("smart_mode") == "active":
            need = min(need, cap + 10)
        need = min(need, tc.get("smart_idle_cap", 90))
        if level < need:
            level, tag = need, tag + ["verify_boost"]
    return level, None, tag, profile


class Throttle:
    def __init__(self, cfg, store, broadcast, service_fn, pid_fn):
        self.cfg, self.store, self.broadcast = cfg, store, broadcast
        self.service_fn, self.pid_fn = service_fn, pid_fn
        self.level = None          # currently applied level (None = unlimited)
        self.paused = False
        self.stopped_by_throttle = False
        self.last_change = 0.0
        self.clear_since = None
        self.state = {"others_ema": None}
        self.mechanism = "cgroup"
        self.duty = None
        self.reasons = []
        self.status = "standby"
        self.profile = None
        self.last_metrics = {}
        self.last_error = None
        self.lowprio_pid = None
        self.lowprio_t = 0
        self.history = []
        self.threads = None
        self.dry = False

    @property
    def unit(self):
        return self.cfg["service"]

    def tc(self):
        return self.cfg["throttle"]

    # ---------- mechanisms ----------
    def _set_quota(self, level):
        ncpu = os.cpu_count() or 1
        if level is None:
            val = "CPUQuota="
        else:
            val = "CPUQuota=%d%%" % max(1, round(level / 100.0 * ncpu * 100))
        if self.dry:
            return True, val + " (demo)"
        if self.mechanism == "cgroup":
            rc, out = _run(["systemctl", "--user", "set-property", "--runtime", self.unit, val])
            if rc == 0:
                return True, val
            self.last_error = out[:200]
            self.mechanism = "signal"
        self._duty(level)
        return True, "duty-cycle %s" % ("off" if level is None else "%d%%" % level)

    def _duty(self, level):
        if level is None:
            if self.duty:
                self.duty["stop"] = True
                self.duty = None
            return
        if not self.duty:
            self.duty = {"stop": False, "frac": level / 100.0}
            threading.Thread(target=self._duty_loop, args=(self.duty,), daemon=True).start()
        self.duty["frac"] = level / 100.0

    def _duty_loop(self, d):
        period = 0.25
        ncpu = os.cpu_count() or 1
        while not d["stop"]:
            pid = self.pid_fn()
            st = self.threads or ncpu
            frac = min(1.0, d["frac"] * ncpu / max(1, st))  # quota is of the machine, the miner uses `threads` CPUs
            if not pid or frac >= 0.99:
                time.sleep(period)
                continue
            try:
                os.kill(pid, signal.SIGCONT)
                time.sleep(period * max(0.02, frac))
                os.kill(pid, signal.SIGSTOP)
                time.sleep(period * (1 - max(0.02, frac)))
            except OSError:
                time.sleep(period)
        pid = self.pid_fn()
        if pid:
            try:
                os.kill(pid, signal.SIGCONT)
            except OSError:
                pass

    def ensure_low_priority(self, pid):
        if not self.tc().get("low_priority", True) or not pid or self.dry:
            return
        now = time.time()
        if pid == self.lowprio_pid and now - self.lowprio_t < 60:
            return
        self.lowprio_t = now
        n = 0
        try:
            for tid in os.listdir("/proc/%d/task" % pid):
                try:
                    with open("/proc/%d/task/%s/comm" % (pid, tid)) as f:
                        if not f.read().startswith("eng2-pow"):
                            continue   # leave verification/network threads at normal priority
                    if os.getpriority(os.PRIO_PROCESS, int(tid)) < 19:
                        os.setpriority(os.PRIO_PROCESS, int(tid), 19)
                        n += 1
                except OSError:
                    pass
        except OSError:
            return
        if pid != self.lowprio_pid:
            _run(["systemctl", "--user", "set-property", "--runtime", self.unit, "CPUWeight=1"])
            self.lowprio_pid = pid
            self.log("low_priority", {"pid": pid, "reniced": n})

    def write_dropin(self):
        """Persist the start-time quota lift, CPUWeight=1 and optional huge pages for future starts.
        Does not start or restart anything."""
        d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user", self.unit + ".d")
        p = os.path.join(d, DROPIN_NAME)
        want = dropin_text(self.tc())
        try:
            with open(p, encoding="utf-8") as f:
                if f.read() == want:
                    return False
        except OSError:
            pass
        os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(want)
        _run(["systemctl", "--user", "daemon-reload"])
        return True

    # ---------- loop ----------
    def log(self, kind, data):
        ev = self.store.add_event("throttle", "info" if kind != "pause" else "warning", dict(data, action=kind))
        self.history.insert(0, ev)
        del self.history[60:]
        self.broadcast("event", ev)

    def release(self, why):
        if self.level is not None or self.paused:
            self._set_quota(None)
            self.log("release", {"reason": why})
        self.level, self.paused = None, False

    def tick(self, m, svc_active, miner_running, threads=None):
        tc = self.tc()
        now = time.time()
        self.last_metrics = m
        self.threads = threads
        o = m.get("others_cpu")
        if o is not None:
            ema = self.state["others_ema"]
            self.state["others_ema"] = o if ema is None else ema + 0.35 * (o - ema)
        if not tc.get("enabled"):
            self.release("disabled")
            self.status, self.reasons = "off", []
            return
        if self.stopped_by_throttle and not svc_active:
            running_ok = True
        else:
            running_ok = svc_active and miner_running
            if self.stopped_by_throttle and svc_active:
                self.stopped_by_throttle = False
        if running_ok and m.get("syncing") and not self.stopped_by_throttle:
            # starting / first sync: never limit it (official defaults); the limit applies once it mines
            self.status, self.reasons = "standby", ["miner_syncing"]
            if self.level is not None or self.paused or not self.__dict__.get("_lifted"):
                ok, how = self._set_quota(None)
                self.log("level", {"from": self.level, "to": None, "reason": "miner_syncing", "how": how})
                self._lifted = True
            self.level, self.paused = None, False
            if self.duty:
                self._duty(None)
            return
        if not running_ok:
            self.status, self.reasons = "standby", ["miner_stopped"]
            if self.level is not None or self.paused or not self.__dict__.get("_lifted"):
                # The miner checks its thread count against the CPUs it may use WHEN IT STARTS, and a CPU
                # quota counts as fewer CPUs ("threads must be 1..4"). Lift our quota while it is not running
                # so a start or watchdog restart never fails; the limit is applied again once it runs.
                ok, how = self._set_quota(None)
                self.log("level", {"from": self.level, "to": None, "reason": "miner_not_running", "how": how})
                self._lifted = True
            self.level, self.paused = None, False
            if self.duty:
                self._duty(None)
            return
        self._lifted = False
        if (self.level is not None or self.paused) and not self.stopped_by_throttle and now - self.__dict__.get("_asserted", 0) >= 60:
            # a quick restart (missed by this loop) removed the limit at start: put it back without logging
            self._set_quota(self.level if not self.paused else tc.get("pause_level", 1))
            self._asserted = now
        target, pause, reasons, profile = decide(tc, m, self.state, now)
        self.profile, self.reasons = profile, reasons
        hyst = tc.get("hysteresis", 8)
        since = now - self.last_change
        if pause:
            self.clear_since = None
            if not self.paused and since >= tc.get("down_interval_s", 15):
                self._pause(reasons)
        else:
            if self.paused:
                self.clear_since = self.clear_since or now
                if now - self.clear_since >= tc.get("resume_after_s", 60):
                    self._resume(target, reasons)
            else:
                cur = 100 if self.level is None else self.level
                tgt = 100 if target is None else target
                # smart: only the switch itself is fast (user back -> give the CPU back now; idle -> boost
                # without the 90 s wait); small ups and downs from other programs keep the normal pace
                mode, since_sw = self.state.get("smart_mode"), now - self.state.get("smart_since", 0)
                down_wait = 0 if mode == "active" and since_sw < 30 else tc.get("down_interval_s", 15)
                up_wait = min(15, tc.get("up_interval_s", 90)) if mode == "idle" and since_sw < 120 else tc.get("up_interval_s", 90)
                if "verify_boost" in reasons:
                    up_wait = 0   # verification runs for seconds, not minutes
                if tgt < cur - hyst and since >= down_wait:
                    self._apply(target, reasons)
                elif tgt > cur + hyst and since >= up_wait:
                    self._apply(target, reasons)
                elif target is None and self.level is not None and since >= tc.get("up_interval_s", 90):
                    self._apply(None, reasons)
        self.status = "paused" if self.paused else ("full" if self.level is None else "throttled")

    def _apply(self, level, reasons):
        ok, how = self._set_quota(level)
        self.log("level", {"from": self.level, "to": level, "reason": ",".join(reasons), "how": how})
        self.level, self.last_change = level, time.time()

    def _pause(self, reasons):
        tc = self.tc()
        if tc.get("pause_method") == "stop" and not self.dry:
            rc, out = _run(["systemctl", "--user", "stop", self.unit], timeout=330)
            self.stopped_by_throttle = rc == 0
            how = "systemctl stop" if rc == 0 else "stop failed: " + out[:120]
        else:
            ok, how = self._set_quota(tc.get("pause_level", 1))
        self.paused, self.last_change = True, time.time()
        self.log("pause", {"reason": ",".join(reasons), "how": how})

    def _resume(self, target, reasons):
        if self.stopped_by_throttle:
            _run(["systemctl", "--user", "start", self.unit], timeout=60)
            self.stopped_by_throttle = False
        ok, how = self._set_quota(target)
        self.paused, self.level, self.last_change, self.clear_since = False, target, time.time(), None
        self.log("resume", {"to": target, "reason": ",".join(reasons), "how": how})

    def view(self):
        tc = self.tc()
        return {"enabled": tc.get("enabled"), "status": self.status, "level": self.level, "paused": self.paused,
                "profile": self.profile or tc.get("profile"), "configured_profile": tc.get("profile"),
                "reasons": self.reasons, "mechanism": self.mechanism, "last_error": self.last_error,
                "last_change": int(self.last_change * 1000) if self.last_change else None,
                "others_ema": self.state.get("others_ema"), "metrics": self.last_metrics,
                "stopped_by_throttle": self.stopped_by_throttle, "cap": self._cap_view(tc),
                "smart_need_idle_s": self.state.get("smart_need"),
                "resume_in_s": (max(0, int(tc.get("resume_after_s", 60) - (time.time() - self.clear_since)))
                                if self.paused and self.clear_since else None)}

    def _cap_view(self, tc):
        prof = self.profile or tc.get("profile")
        if prof == "smart":
            return self.state.get("cap") or tc.get("smart_active_cap", 50)
        if prof == "custom":
            w = schedule_window(tc.get("schedule"))
            if w and w.get("profile") == "custom" and w.get("cap"):
                return w["cap"]
        return PROFILES.get(prof) or tc.get("custom_cap")
