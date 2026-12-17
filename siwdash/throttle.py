"""Smart auto-throttle (智慧讓位): keep the whole machine responsive while mining.

Mechanism (no miner restarts needed):
  * level  = share of the MINER'S OWN full speed (0-100 % of the CPUs its threads can use). A user's
             "60 %" means the miner runs at about 60 % of what it does unlimited, on any PC and any thread count.
  * apply  = `systemctl --user set-property --runtime <unit> CPUQuota=<level*threads>%` (cgroup v2; systemd's
             CPUQuota is relative to ONE CPU, so 100 % = one CPU and N*100 % = N CPUs). Before 1.1.4 the quota
             was level*ALL_CPUS, so on a PC where the miner uses half the CPUs every cap above 50 % did nothing.
  * pause  = a tiny CPUQuota (the node stays connected) or, if configured, `systemctl --user stop`
             (frees RAM). A paused-by-stop miner is only restarted by the throttle itself.
  * fallback when cgroup quotas are unavailable: SIGSTOP/SIGCONT duty-cycling of the miner process.
  * low priority: renice every miner thread to 19 and CPUWeight=1, plus a drop-in so it persists.
Never starts a miner the user stopped."""
import os
import signal
import subprocess
import threading
import json
import math
import re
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
# 1.1.6 hot fix (owner: the fan surged up and down since 1.1.4 made the caps real): the idle boost climbs
# RAMP_STEP points every RAMP_S seconds instead of jumping, so a short pause at the PC no longer spins the fan up;
# coming back to the PC still lowers the limit at once.
RAMP_STEP = 2
RAMP_S = 10
# Coming back to the PC also steps down when the gap is small (the owner's 95 -> 85): the user still has the CPUs
# the miner does not use, and the fan no longer drops and surges with every short visit. A big gap (e.g. idle 90 ->
# active 40), busy programs, overheating or a slowdown still lower the limit at once.
# 1.1.7 (owner: decide by what the PC's other programs really use, not by mouse/keyboard activity): while the
# user is at the PC, other programs under BUSY_OFF % of the machine count as light use (the miner keeps the idle
# cap); at BUSY_ON % or more they count as busy (the miner drops to the active cap at once). Hysteresis in between.
BUSY_ON = 25.0
BUSY_OFF = 15.0
RAMP_BIG = 20                # also for going up: after busy programs (floor -> 95) the limit returns at once
# The quota is enforced over a short period (systemd default 100 ms): the whole miner, its block verification
# and networking included, is never frozen for long stretches (kernel sched-bwc: a small period gives a
# consistent latency response). Older systemd without CPUQuotaPeriodSec keeps the plain quota.
QUOTA_PERIOD = "20ms"
# 2.0.3 (audit H1/M2): the miner checks its thread count against the CPUs it may use only WHEN IT STARTS. The quota
# is lifted for that start only (the unit's ExecStartPre) and put back START_WINDOW_S seconds later, not for the
# whole sync (a sync after a restart can take an hour, and the user's cap and the overheat pause held for none of it).
START_WINDOW_S = 30
# 2.0.5 steady speed (owner 2026-12-14: "50 % should run about 3 threads steadily, not 6 threads that run and stop"):
# under a cap the miner runs fewer threads (steady_threads()), so the cap is reached with threads that run all the
# time instead of all of them being stopped and started by the CPU quota many times a second (the CPU temperature
# sawed 60 <-> 87 C at 50 % and 60 %). Changing the thread count restarts the miner (1-2 minutes without mining), so
# it follows only the cap of the time window (base_cap(): schedule window / profile), never the short busy or idle
# swings, which the CPU quota still handles. A new thread count must be wanted for STEADY_SETTLE_S, and the miner is
# restarted at most once per STEADY_GAP_S.
STEADY_SETTLE_S = 120
STEADY_GAP_S = 600
# Optional, off by default: Windows "maximum processor state" 99 % (= CPU boost off) during the schedule windows;
# exactly the values found before are put back afterwards. A failed change is tried again after BOOST_RETRY_S.
BOOST_MAX_STATE = 99
BOOST_RETRY_S = 600


def steady_threads(cap, full):
    """Threads that reach `cap` % of `full` threads running all the time: rounded up, so each thread runs at
    least most of the time and the CPU quota (cap % of full) still keeps the miner exactly at the cap."""
    full = max(1, int(full))
    try:
        cap = float(cap)
    except (TypeError, ValueError):
        return full
    return max(1, min(full, int(math.ceil(cap / 100.0 * full - 1e-9))))


def base_cap(tc, now=None):
    """The cap of the current time window, without the short swings (smart at the PC / away, busy programs):
    a schedule window's own cap or profile, else the profile. Smart counts its higher (away) cap. None = pause."""
    win = schedule_window(tc.get("schedule"), now)
    profile = (win.get("profile", "eco") if win else None) or tc.get("profile", "eco")
    if profile == "pause":
        return None
    if profile == "max":
        return 100
    if profile == "smart":
        return max(int(tc.get("smart_idle_cap", 90) or 90), int(tc.get("smart_active_cap", 40) or 40))
    if profile == "custom":
        return int((win.get("cap") if win and win.get("cap") else None) or tc.get("custom_cap", 60))
    return PROFILES.get(profile, 55)


def dropin_text(tc):
    return (DROPIN + DROPIN_LIFT + (DROPIN_LOW if tc.get("low_priority", True) else "")
            + (DROPIN_THP if tc.get("huge_pages") else ""))


def miner_cpus(threads, ncpu):
    """CPUs the miner's hashing threads can use: its thread count (1..ncpu); all CPUs when unknown."""
    ncpu = max(1, int(ncpu or 1))
    try:
        t = int(threads)
    except (TypeError, ValueError):
        t = 0
    return ncpu if t <= 0 else min(t, ncpu)


def quota_percent(level, threads, ncpu):
    """systemd CPUQuota value for a level in % of the miner's own full speed (may exceed 100 for the
    verification boost, never more than the whole machine)."""
    ncpu = max(1, int(ncpu or 1))
    return max(1, min(ncpu * 100, int(round(level / 100.0 * miner_cpus(threads, ncpu) * 100))))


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
# 1.1.6: Windows cannot report the CPU temperature without a kernel driver. When no temperature is available, the
# CPU slowing itself down (Windows "% Performance Limit", which drops when the CPU throttles for heat or power)
# stands in for "too hot": the miner is lowered by SLOW_STEP points (never paused) until the CPU runs freely again.
SLOW_ON_PCT, SLOW_OFF_PCT, SLOW_STEP = 90, 98, 20
# 1.1.7 (temperature component): a real CPU temperature never slows the miner down (owner 2026-12-10: "the
# temperature jumps around, cutting the speed is no solution"). Her i7-8700 "CPU Package" reads 84-91 C from one
# reading to the next while mining. The temperature shown and used is smoothed (about 30 s), and only the safety
# net stays: the miner pauses when the SMOOTHED temperature has been at or over the user's limit for HOT_SUSTAIN
# readings in a row (after TEMP_WARMUP readings and the usual SUSTAIN check: about a minute and a half at one
# reading every 3 s), never right after a start or on single spikes, and resumes once the smoothed temperature is
# HOT_OFF degrees under the limit (then the user's "resume after" wait).
TEMP_ALPHA, TEMP_WARMUP, HOT_SUSTAIN, HOT_OFF, TEMP_GAP = 0.1, 10, 20, 5, 10


def _temp_ema(temp, state):
    """Smoothed CPU temperature (about 30 s at one reading every 3 s). A missing reading keeps the average and an
    overheat pause in place; only TEMP_GAP missing readings in a row drop them (the sensor is gone)."""
    if temp is None:
        state["temp_miss"] = state.get("temp_miss", 0) + 1
        if state["temp_miss"] >= TEMP_GAP:
            state["temp_ema"], state["temp_n"], state["hot_n"], state["hot_on"] = None, 0, 0, False
        return state.get("temp_ema")
    state["temp_miss"] = 0
    ema = state.get("temp_ema")
    ema = float(temp) if ema is None else ema + TEMP_ALPHA * (float(temp) - ema)
    state["temp_ema"], state["temp_n"] = ema, state.get("temp_n", 0) + 1
    return ema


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
    elif tc.get("smart_by_cpu", True) and state.get("others_ema") is not None:
        busy = state.get("user_busy", False)
        o = state["others_ema"]
        busy = o >= BUSY_ON or (busy and o > BUSY_OFF)
        state["user_busy"] = busy
        mode, reason = ("active", "user_busy") if busy else ("idle", "light_use")
    else:
        mode, reason = "active", "user_active_share"
    if mode != prev:
        if prev == "idle" and mode == "active" and now - state.get("smart_since", 0) < 120:
            need = min(300, need * 2)                     # came back soon after the boost: wait longer next time
        state["smart_switch"] = "to_" + mode if prev else None
        state["back_from_idle"] = prev == "idle" and mode == "active"   # 2.0.2: only this switch may glide down
        state["smart_since"] = now
    if mode == "idle" and idle is not None and idle >= 600:
        need = base
    state["smart_mode"], state["smart_need"] = mode, need
    cap = idle_cap if mode == "idle" else active_cap
    state["cap"] = cap
    return cap, reason


def _slowdown(pl, state):
    """True while the CPU is slowing itself down: on after SUSTAIN readings below SLOW_ON_PCT, off after SUSTAIN
    readings at or above SLOW_OFF_PCT (no flapping around one number). No reading keeps the current state."""
    on = bool(state.get("slow_on"))
    if isinstance(pl, (int, float)):
        if not on and pl < SLOW_ON_PCT:
            state["slow_n"] = state.get("slow_n", 0) + 1
        elif on and pl >= SLOW_OFF_PCT:
            state["slow_n"] = state.get("slow_n", 0) + 1
        else:
            state["slow_n"] = 0
        if state["slow_n"] >= SUSTAIN:
            on, state["slow_n"] = not on, 0
    state["slow_on"] = on
    return on


def decide(tc, m, state, now):
    """Pure decision function. Returns (target_level or None for unlimited, 'pause'|None, reasons, profile).

    Public-build policy (2.0): mining keeps going. Busy CPU from other programs only LOWERS the miner's share
    (never below min_level). A full pause happens only for a real, sustained problem: CPU overheating, or
    an optional rule the user switched on (GPU busy, GPU temperature, low RAM, other programs, idle-only)."""
    state["cap"] = None        # 2.0.2 review: a profile with no cap (max) must not keep the last mode's cap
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
    # the pause uses the smoothed temperature too: a package sensor jumps several degrees from one reading to the next.
    # Throttle.tick() keeps the average up to date on every tick (also while it does not decide); called alone,
    # decide() updates it itself.
    temp_s = state.get("temp_ema") if state.get("_ema_by_tick") else _temp_ema(temp, state)
    lim = tc.get("max_temp_c")
    if temp_s is None or not lim:
        state["hot_n"], state["hot_on"] = 0, False
    elif temp is None:
        pass                                               # a missing reading changes nothing (see _temp_ema)
    elif state.get("hot_on"):
        state["hot_on"] = temp_s >= lim - HOT_OFF          # resume only once it is clearly cooler
    else:
        hot = state.get("temp_n", 0) >= TEMP_WARMUP and temp_s >= lim
        state["hot_n"] = state.get("hot_n", 0) + 1 if hot else 0
        state["hot_on"] = state["hot_n"] >= HOT_SUSTAIN
    if state.get("hot_on"):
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
    # Levels are % of the MINER'S OWN full speed. Other programs keep the protection they had before 1.1.4:
    # miner + other programs stay within the cap of the whole machine (old "cap - others"), and the miner
    # never goes over the cap of its own full speed. With all threads mining (threads = CPUs) both are the
    # same number and the result is exactly the old rule.
    ncpu = max(1, int(m.get("ncpu") or os.cpu_count() or 4))
    mcpu = miner_cpus(m.get("threads"), ncpu)
    budget = min(float(cap), (float(cap) - (others or 0.0)) * ncpu / mcpu)
    tag = [smart_reason] if smart_reason else ["cap"]
    if budget < floor:
        # other programs are busy: keep mining at the floor instead of stopping
        level, tag = floor, tag + ["others_busy"]
    else:
        level = int(round(min(100.0, budget)))
    # verifying a new block uses 4 threads; under a low quota that step took longer and nothing was mined meanwhile
    # Boost to about 4 CPUs (this can be more than the miner's mining threads), never over 95% of the machine.
    # Never when other programs are busy; while the user is at the PC at most 10 points over the smart cap.
    if temp is None and tc.get("max_temp_c") and _slowdown(m.get("perf_limit"), state):
        level, tag = max(floor, level - SLOW_STEP), tag + ["cpu_slowdown"]
    # 2.0.2 (owner 2026-12-11, audit): the new-block boost is gone. It lifted the miner over the owner's quiet-hours
    # cap at every block (60 -> 69) and, with busy programs, swung 15 <-> 69 every few minutes; the wait at a new
    # block is the network delivering the block, which a higher CPU quota does not shorten.
    # 2.0.2 (owner: "a setting is a setting"): nothing in here may put the miner over the cap the owner set
    try:
        level = min(level, int(cap))
        state["cap"] = int(cap)
    except (TypeError, ValueError):
        state["cap"] = None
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
        # live check that the applied limit really holds (setting vs what the miner actually uses)
        self.check = {"state": None, "over": 0, "under": 0, "used_cpus": None, "allowed_cpus": None, "measured_pct": None}
        self.on_mismatch = None    # callback(dict) when the limit does not hold; set by the collector
        # self-test: try a few limits for a few minutes each, measure, then go back to normal. It never
        # touches the saved settings (they stay exactly as the user left them).
        self.override = None       # {"level": int|None, "until": ts}
        self.selftest = None
        self.may_start = None      # 2.0.3: callable -> False while the user has stopped the miner (set by the collector)
        self._run_since = None
        # 2.0.5 steady speed: the user's own thread setting ("6" or "auto") and count, and the count the dashboard
        # runs instead under a cap (None = hers). set_threads(value) changes the miner's threads (set by the collector).
        self.full_threads, self.full_value, self.ours = None, None, None
        self.set_threads = None
        self.job_busy = None       # callable -> True while a miner control job (stop/config/start) runs
        self.power = None          # winpower module (tests put a fake here)
        self._load_pause()
        self._load_steady()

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
            val = "CPUQuota=%d%%" % quota_percent(level, self._qt(), ncpu)
        if self.dry:
            return True, val + " (demo)"
        if self.mechanism == "cgroup":
            base = ["systemctl", "--user", "set-property", "--runtime", self.unit, val]
            period = "CPUQuotaPeriodSec=" + ("" if level is None else QUOTA_PERIOD)
            tried = False
            if not self.__dict__.get("_no_period"):
                rc, out = _run(base + [period])
                if rc == 0:
                    return True, val + (" /" + QUOTA_PERIOD if level is not None else "")
                tried = True
            first_out = out if tried else ""
            rc, out = _run(base)
            if rc == 0:
                if tried and ("CPUQuotaPeriod" in first_out or "nknown" in first_out or "not supported" in first_out):
                    self._no_period = True      # only the period was refused: this systemd does not know it
                return True, val
            self.last_error = out[:200]
            self.mechanism = "signal"
        self._duty(level)
        return True, "duty-cycle %s" % ("off" if level is None else "%d%%" % level)

    def _level_from_cgroup(self, m):
        """The level matching the CPU limit now on the miner (cpu.max "quota period"), or None (no limit/unreadable)."""
        raw = self._real_cpu_max_full()
        if not raw or raw[0] == "max":
            return None
        try:
            cpus = int(raw[0]) / float(raw[1])
        except (ValueError, ZeroDivisionError, IndexError):
            return None
        ncpu = max(1, int(m.get("linux_ncpu") or os.cpu_count() or 1))
        lv = int(round(cpus / miner_cpus(self._qt(), ncpu) * 100))
        return lv if 1 <= lv <= 100 else None

    def _real_cpu_max_full(self):
        if self.dry or self.mechanism != "cgroup":
            return None
        fn = self.__dict__.get("cpu_max_full_fn")
        if fn:
            return fn()
        if self._real_cpu_max() is None:            # also finds the cgroup path
            return None
        cg = self.__dict__.get("_cg")
        if not cg:
            return None
        try:
            with open("/sys/fs/cgroup" + cg + "/cpu.max") as f:
                return f.read().split()
        except OSError:
            return None

    def _real_cpu_max(self):
        """The limit systemd really put on the miner's cgroup: "max" (none) or a number; None if it cannot be read."""
        if self.dry or self.mechanism != "cgroup":
            return None
        fn = self.__dict__.get("cpu_max_fn")
        if fn:
            return fn()
        cg = self.__dict__.get("_cg")
        if not cg:
            unit = self.cfg.get("service")
            if not unit:
                return None
            rc, out = _run(["systemctl", "--user", "show", "-p", "ControlGroup", "--value", unit])
            cg = out.strip() if rc == 0 else ""
            if not cg.startswith("/"):
                return None
            self._cg = cg
        try:
            with open("/sys/fs/cgroup" + cg + "/cpu.max") as f:
                return f.read().split()[0]
        except (OSError, IndexError):
            self._cg = None
            return None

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
        while not d["stop"]:
            pid = self.pid_fn()
            frac = min(1.0, d["frac"])  # level is already % of the miner's own full speed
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

    def restore_priority(self):
        """Low priority switched off: give the unit its normal CPU weight back at once. The hashing threads' nice 19
        cannot be raised again without privileges; it ends at the miner's next start (the panel offers that)."""
        if self.dry:
            return
        _run(["systemctl", "--user", "set-property", "--runtime", self.unit, "CPUWeight="])
        self.lowprio_pid = None
        self.log("low_priority", {"text": "off: CPU weight restored, nice 19 ends at the next miner start"})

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
        ev = self.store.add_event("throttle", "warning" if kind in ("pause", "mismatch") else "info", dict(data, action=kind))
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
        if threads:
            m["threads"] = self._qt()      # levels are % of the user's own full speed, also while fewer threads run
        try:
            self._boost(tc, miner_running and svc_active, now)
        except Exception as e:  # noqa: BLE001
            self.last_error = "boost: %s: %s" % (type(e).__name__, e)
        # the CPU temperature average follows every reading, whatever the throttle does (it is also what the
        # panel shows); a miner that is not running (and not paused by the throttle) starts its warm-up again
        self.state["_ema_by_tick"] = True
        _temp_ema(m.get("cpu_temp"), self.state)
        if not miner_running and not self.paused and not self.stopped_by_throttle and not self.state.get("hot_on"):
            # a miner that is not running starts its warm-up again; an overheat in progress is kept (audit H1:
            # a restart used to wipe it and the hot miner ran again at full speed)
            self.state["temp_n"], self.state["hot_n"] = 0, 0
        o = m.get("others_cpu")
        if o is not None:
            ema = self.state["others_ema"]
            self.state["others_ema"] = o if ema is None else ema + 0.35 * (o - ema)
        if self.selftest and self.selftest.get("state") == "running" and \
                now - self.selftest["started"] > len(self.selftest["levels"]) * self.selftest["step_s"] * 2 + 300:
            self.stop_selftest("timeout")     # the miner was not mining long enough: give up, normal rules again
        if self.selftest and self.selftest.get("state") == "running":
            # the safety rules still win during a self-test: miner stopped, overheating, low RAM, a schedule
            # pause or any other pause rule ends the test and normal rules take over at once
            if not (svc_active and miner_running):
                self.stop_selftest("stopped: miner not running")
            else:
                _lv, act, why, _pf = decide(tc, m, self.state, now)
                self._selftest_allowed = _lv if tc.get("enabled") else None
                if act == "pause":
                    self.stop_selftest("stopped: " + ",".join(why))
        if self.selftest and self.selftest.get("state") == "running":
            if svc_active and miner_running and not m.get("syncing"):
                self._selftest_step(m, now)
            if self.override and now < self.override["until"]:
                lvl = self.override["level"]
                # 2.0.3 (audit M4): a test step never goes over what the user's settings allow right now
                allowed = self.__dict__.get("_selftest_allowed")
                if allowed is not None and (lvl is None or lvl > allowed):
                    lvl = allowed
                if self.paused and not self.stopped_by_throttle:
                    self._resume(lvl, ["selftest"])
                elif lvl != self.level:
                    self._apply(lvl, ["selftest"])
                self.status = "full" if self.level is None else "throttled"
                self.reasons = ["selftest"]
                self._check_limit(m, now)
                return
        enabled = bool(tc.get("enabled"))
        if not enabled:
            # 2.0.3 (audit H2): "no limit" is not "no protection". The overheat / GPU / RAM safety net the user set
            # (max_temp_c etc.) always works; only the limits and the schedule are off.
            tc = dict(tc, profile="max", schedule=[], heavy_app_percent=0, idle_only=False, pause_gpu_percent=0)
        if self.stopped_by_throttle and not svc_active:
            running_ok = True
        else:
            running_ok = svc_active and miner_running
            if self.stopped_by_throttle and svc_active:
                self.stopped_by_throttle = False
        if not running_ok:
            self._run_since = None
            self.status, self.reasons = ("paused" if self.paused else "standby"), (self.reasons if self.paused else ["miner_stopped"])
            if self.level is not None or not self.__dict__.get("_lifted"):
                # The miner checks its thread count against the CPUs it may use WHEN IT STARTS, and a CPU
                # quota counts as fewer CPUs ("threads must be 1..4"). Lift our quota while it is not running
                # so a start or watchdog restart never fails; the limit is applied again once it runs.
                ok, how = self._set_quota(None)
                self.log("level", {"from": self.level, "to": None, "reason": "miner_not_running", "how": how})
                self._lifted = True
            self.level = None          # an overheat pause (self.paused) is kept: it ends by its own rule only
            if self.duty:
                self._duty(None)
            if self.paused:
                self._pause_rules(tc, m, now)
            return
        if self.__dict__.get("_run_since") is None:
            self._run_since = now
        if now - self._run_since < START_WINDOW_S and not self.stopped_by_throttle:
            # start-up: the miner's thread check runs now (see START_WINDOW_S); every limit comes back right after.
            # An overheat pause holds even here (review 2.0.3): the miner already reports "running", so its thread
            # check is done, and a hot CPU must not run at full speed for these seconds.
            if self.paused:
                self._set_quota(tc.get("pause_level", 1))
                self.status = "paused"
                self._pause_rules(tc, m, now)
                return
            self.status, self.reasons = "standby", ["miner_starting"]
            return
        self._lifted = False
        if (self.level is not None or self.paused) and not self.stopped_by_throttle and now - self.__dict__.get("_asserted", 0) >= 60:
            # a quick restart (missed by this loop) removed the limit at start: put it back without logging
            self._set_quota(self.level if not self.paused else tc.get("pause_level", 1))
            self._asserted = now
        if self.level is None and not self.paused and not self.__dict__.get("_adopted") and self.threads:
            # (audit: every dashboard start dropped the limit by 10 at once) a limit left in place by the previous
            # dashboard is still in the miner's cgroup: take it as the current level, so a change from there glides.
            # Only once the miner's thread count is known (the conversion needs it).
            self._adopted = True
            lv = self._level_from_cgroup(m)
            if lv is not None:
                # continue gliding from here to the target (2026-12-10 23:32 on the owner's PC: adopted 84 with a
                # target of 90 stayed at 84, because a 6-point gap is inside the hysteresis when not gliding)
                self.level, self.last_change, self._glide = lv, now - 3600, True
                self.log("level", {"from": None, "to": lv, "reason": "adopted_from_cgroup", "how": "kept the limit in place"})
        if not self.paused:
            try:
                self._steady(self.tc(), m, now)
            except Exception as e:  # noqa: BLE001 - review M9: never skip the throttle for this
                self.last_error = "steady: %s: %s" % (type(e).__name__, e)
        target, pause, reasons, profile = decide(tc, m, self.state, now)
        self.profile, self.reasons = profile, reasons
        self._target = None if pause else target     # what the user's settings ask for right now (None = no limit)
        hyst = tc.get("hysteresis", 8)
        since = now - self.last_change
        if pause or self.paused:
            self._pause_rules(tc, m, now, (target, pause, reasons))
        else:
            # 2.0.2 (owner: "a setting is a setting"; no sudden jumps): three plain rules.
            #  1. over the cap the owner set -> down to it at once (also right after a cap/schedule change);
            #  2. a target clearly lower (busy programs, slowdown) -> down after the usual short wait;
            #  3. a higher target -> up RAMP_STEP points every RAMP_S seconds, never a jump (after a pause,
            #     a busy spell, the end of quiet hours or a dashboard restart alike).
            cur = 100 if self.level is None else self.level
            tgt = 100 if target is None else target
            cap_now = self.state.get("cap")
            mode, since_sw = self.state.get("smart_mode"), now - self.state.get("smart_since", 0)
            down_wait = 0 if mode == "active" and since_sw < 30 else tc.get("down_interval_s", 15)
            self._glide = False
            if cap_now is None or cur <= cap_now:
                self.state["back_from_idle"] = False     # the glide is over (or there is nothing to glide)
            if self.level is None and target is not None:
                self._apply(target, reasons)            # from "no limit" down to the limit the user set
            elif cap_now is not None and cur > cap_now:
                # the one exception the owner asked for (2026-12-10, "95 -> 85"): coming back to the PC in
                # the smart profile steps a small gap down 2 points at a time (first step at once, then every
                # RAMP_S), never above her idle cap. Every other cap (custom, schedule, busy programs, a lower
                # setting) is applied at once.
                smart_back = (self.profile == "smart" and mode == "active" and self.state.get("back_from_idle")
                              and cur - cap_now <= RAMP_BIG
                              and bool({"user_active_share", "idle_unknown"} & set(reasons))   # a game gets its CPU at once (audit L2)
                              and not {"others_busy", "cpu_slowdown"} & set(reasons)
                              and cur <= int(tc.get("smart_idle_cap", 90) or 90))
                if not smart_back:
                    self._apply(min(tgt, cap_now), reasons)
                elif since >= RAMP_S or self.__dict__.get("_back_for") != self.state.get("smart_since"):
                    self._back_for = self.state.get("smart_since")     # the first step right at the switch
                    nxt = max(min(tgt, cap_now), cur - RAMP_STEP)
                    self._apply(nxt, reasons + (["ramp"] if nxt > min(tgt, cap_now) else []))
            elif tgt < cur - min(hyst, RAMP_STEP) and (now - self.__dict__.get("_last_down", 0) >= down_wait or tgt < cur - hyst):
                # 2.0.2 review: busy programs get their CPU back quickly; a big drop at once, a small one after
                # the usual short wait (counted from the last step DOWN, not from the last ramp step up)
                self._last_down = now
                self._apply(target, reasons)
            elif tgt > cur and since >= RAMP_S:
                nxt = cur + RAMP_STEP
                if nxt >= tgt:
                    self._apply(target, reasons)        # reached (None = no limit)
                else:
                    self._apply(nxt, reasons + ["ramp"])
        self.status = "paused" if self.paused else ("off" if not enabled else ("full" if self.level is None else "throttled"))
        if not enabled and not self.paused:
            self.reasons = []
        self._check_limit(m, now)

    def _pause_rules(self, tc, m, now, decided=None):
        """Pause / resume by the safety rules. Runs while the miner mines AND while it is down, so a restart never
        ends an overheat pause by itself (audit H1)."""
        if decided is None:
            target, pause, reasons, _pf = decide(dict(tc, schedule=tc.get("schedule")), m, self.state, now)
        else:
            target, pause, reasons = decided
        if pause:
            self.clear_since = None
            if not self.paused and now - self.last_change >= tc.get("down_interval_s", 15):
                self._pause(reasons)
            elif self.paused:
                if {"cpu_hot", "gpu_hot"} & set(reasons) and not self.stopped_by_throttle and not self.dry \
                        and now - self.__dict__.get("_hot_stop_try", 0) >= 300:
                    # an overheat pause made with the old tiny quota (before this update, or a stop that failed):
                    # stop the miner now so its watchdog cannot restart it hot; retried at most every 5 minutes
                    self._hot_stop_try = now
                    self._pause(reasons)
                    return
                self._pause_reasons = reasons
                self._save_pause()
        elif self.paused:
            self.clear_since = self.clear_since or now
            self._save_pause()
            if now - self.clear_since >= tc.get("resume_after_s", 60):
                # 2.0.2: come back low and ramp up (was a jump from 1 straight to the target)
                start = max(1, min(100 if target is None else target, int(tc.get("pause_level", 1) or 1) + RAMP_STEP))
                self._resume(start, reasons + ["ramp"])

    # ---------- 2.0.5 steady speed ----------
    def _qt(self):
        """Thread count the levels refer to: the user's own full speed when known (also while the dashboard runs
        fewer threads), else what the miner reports."""
        return self.__dict__.get("full_threads") or self.threads

    def _kv(self, key):
        try:
            v = self.store.kv_get(key) if self.store is not None else None
            return json.loads(v) if isinstance(v, str) else v
        except Exception:  # noqa: BLE001
            return None

    def _kv_put(self, key, value):
        try:
            if self.store is not None:
                self.store.kv_set(key, json.dumps(value))
        except Exception:  # noqa: BLE001
            pass

    def _save_steady(self):
        d = self.__dict__
        self._kv_put("steady_threads", {"full_n": d.get("full_threads"), "full_value": d.get("full_value"),
                                        "ours": d.get("ours"), "last": d.get("_steady_last", 0)})

    def _load_steady(self):
        d = self._kv("steady_threads") or {}
        self.full_threads = d.get("full_n") if isinstance(d.get("full_n"), int) else None
        self.full_value = d.get("full_value") if isinstance(d.get("full_value"), str) else None
        self.ours = d.get("ours") if isinstance(d.get("ours"), int) else None
        # review: the once-per-STEADY_GAP_S rule also holds across a dashboard restart
        self._steady_last = float(d.get("last") or 0) if isinstance(d.get("last"), (int, float)) else 0.0

    def user_set_threads(self, value):
        """The user (or the tool's own one-time tuning) chose a thread count: that is her full speed from now on.
        Counts as a restart for the once-per-STEADY_GAP_S rule (the miner restarts for her change)."""
        v = str(value)
        now = time.time()
        self.full_value, self.ours = v, None
        self.full_threads = int(v) if v.isdigit() else None    # "auto": learnt from the miner once it runs again
        self._steady_last, self._steady_since, self._steady_pending = now, None, None
        self._save_steady()

    def _busy(self):
        jb = self.__dict__.get("job_busy")
        try:
            return bool(jb and jb())
        except Exception:  # noqa: BLE001
            return True

    def _steady(self, tc, m, now):
        d = self.__dict__
        for k in ("full_threads", "full_value", "ours", "set_threads"):
            d.setdefault(k, None)
        try:
            threads = int(self.threads) if self.threads else None
        except (TypeError, ValueError):
            threads = None
        if not threads or self.dry:
            return
        busy = self._busy()
        pend = d.get("_steady_pending")
        if pend:
            if threads == pend[0] and not busy:
                # our change is in place: only now is it recorded (a failed job changes nothing)
                self.ours = None if pend[0] == self.full_threads else pend[0]
                d["_steady_pending"] = None
                self._save_steady()
            elif busy or now - pend[1] <= STEADY_GAP_S:
                return
            else:
                d["_steady_pending"] = None       # the change did not happen: try again after the gap
        # her own count is learnt only when nothing of ours (or hers) changed the miner for a while (review M5/M6)
        quiet = not busy and now - d.get("_steady_last", 0) >= STEADY_GAP_S
        known = {self.full_threads, self.ours}
        if not quiet:
            d["_other_since"] = None
        elif self.full_threads is None and self.ours is None:
            self.full_threads, self.full_value = threads, self.full_value or str(threads)
            self._save_steady()
        elif threads not in known:
            # changed outside the dashboard (command line, another tool) and held: that is her setting now (review M7)
            d["_other_since"] = d.get("_other_since") or now
            if now - d["_other_since"] >= STEADY_GAP_S:
                self.full_threads, self.full_value, self.ours, d["_other_since"] = threads, str(threads), None, None
                self._save_steady()
                return
        else:
            d["_other_since"] = None
        full = self.full_threads
        if not full or self.set_threads is None or threads not in known:
            return
        on = bool(tc.get("enabled")) and tc.get("steady_threads", True)
        cap = base_cap(tc, now) if on else 100
        if cap is None:
            return                                 # a pause window: the quota pauses, the threads stay
        want = steady_threads(cap, full) if on else full
        if want == threads:
            d["_steady_since"] = None
            return
        if d.get("_steady_since") is None:
            d["_steady_since"] = now
        if (now - d["_steady_since"] < STEADY_SETTLE_S or now - d.get("_steady_last", 0) < STEADY_GAP_S or busy
                or m.get("phase") != "mining" or m.get("syncing") or self.override
                or (self.may_start is not None and not self.may_start())):
            return
        value = (self.full_value or str(full)) if want == full else str(want)
        d["_steady_last"] = now
        try:
            ok, msg = self.set_threads(value)
        except Exception as e:  # noqa: BLE001
            ok, msg = False, "%s: %s" % (type(e).__name__, e)
        if ok:
            d["_steady_pending"], d["_steady_since"] = (want, now), None
        self._save_steady()
        self.log("threads", {"from": threads, "to": want, "reason": "steady" if want != full else "own_setting",
                             "cap": cap, "how": "siworld-miner config threads %s: %s" % (value, msg if ok else "failed: " + str(msg)[:120])})

    def _boost(self, tc, running, now):
        """Optional: CPU boost off (maximum processor state 99 %) during the schedule windows, put back after.
        Follows the window only (not miner restarts, review H4). The real powercfg calls run on a worker thread so
        the throttle loop never waits for Windows (review H4); a test's fake power object runs inline."""
        d = self.__dict__
        want_off = bool(tc.get("enabled") and tc.get("boost_off_in_schedule")
                        and schedule_window(tc.get("schedule"), now) is not None)
        saved = self._kv("boost_saved")
        if want_off == bool(saved) or now < d.get("_boost_retry", 0):
            return
        power = d.get("power")
        if power is not None:
            self._boost_step(power, want_off, now)
            return
        if self.dry:
            return
        w = d.get("_boost_worker")
        if w is not None and w.is_alive():
            return
        from . import winpower
        w = threading.Thread(target=self._boost_step, args=(winpower, want_off, now), daemon=True)
        self._boost_worker = w
        w.start()

    def _boost_step(self, power, want_off, now):
        d = self.__dict__
        try:
            if want_off:
                scheme = power.active_scheme()
                cur = power.read_max_state(scheme) if scheme else None
                if cur is None:
                    d["_boost_retry"] = now + BOOST_RETRY_S
                    return
                new = (min(cur[0], BOOST_MAX_STATE), min(cur[1], BOOST_MAX_STATE))
                if new == tuple(cur):
                    d["_boost_retry"] = now + BOOST_RETRY_S     # boost already off in her plan: nothing to do
                    return
                # review H1/H2: her values and the plan they belong to are saved BEFORE anything is written
                self._kv_put("boost_saved", {"scheme": scheme, "ac": cur[0], "dc": cur[1], "set": list(new)})
                if power.set_max_state(scheme, *new):
                    self.log("boost", {"to": "off", "how": "maximum processor state %d %% (was %d %%)" % (new[0], cur[0])})
                    return
                d["_boost_retry"] = now + BOOST_RETRY_S
                if power.set_max_state(scheme, cur[0], cur[1]):
                    self._kv_put("boost_saved", None)            # rolled back: nothing of ours is left
                self.log("boost", {"to": "off", "how": "failed: Windows did not accept the power setting"})
            else:
                saved = self._kv("boost_saved") or {}
                scheme = saved.get("scheme")
                cur = power.read_max_state(scheme) if scheme else None
                ours = list(zip(saved.get("set") or [None, None], (saved.get("ac"), saved.get("dc"))))
                # each value still ours (what we set, or hers if our write never got that far): put hers back
                if cur is not None and not all(v in pair for v, pair in zip(cur, ours)):
                    self._kv_put("boost_saved", None)            # she changed that plan herself meanwhile: hers stays
                    self.log("boost", {"to": "on", "how": "kept the user's own power setting"})
                elif scheme and power.set_max_state(scheme, saved["ac"], saved["dc"]):
                    self._kv_put("boost_saved", None)
                    self.log("boost", {"to": "on", "how": "maximum processor state back to %d %%" % saved["ac"]})
                else:
                    d["_boost_retry"] = now + BOOST_RETRY_S
                    self.log("boost", {"to": "on", "how": "failed: Windows did not accept the power setting"})
        except Exception as e:  # noqa: BLE001
            d["_boost_retry"] = now + BOOST_RETRY_S
            self.last_error = "boost: %s: %s" % (type(e).__name__, e)

    # ---------- self-test ----------
    SELFTEST_LEVELS = (None, 30, 60, 90)   # None = unlimited (the miner's full speed, the reference)
    SELFTEST_STEP_S = 300
    SELFTEST_SKIP_S = 60                   # the first minute of each step is not measured

    def start_selftest(self, step_s=None, levels=None):
        if self.selftest and self.selftest.get("state") == "running":
            return False, "already running"
        step = max(self.SELFTEST_SKIP_S + 60, int(step_s or self.SELFTEST_STEP_S))   # at least a minute of measuring
        lv = list(levels) if levels else list(self.SELFTEST_LEVELS)
        # 2.0.3 (audit M4, owner: "a setting is a setting"): the test never runs over the cap the user's settings
        # allow right now; the reference step is that cap itself, and only the levels under it are tried
        tc = self.tc()
        top = self.__dict__.get("_target", "unset") if tc.get("enabled") else None
        if top == "unset":
            import copy
            top, _p, _r, _pf = decide(tc, dict(self.last_metrics or {}), copy.deepcopy(self.state), time.time())
        if top is not None:
            lv = [top] + [x for x in lv if x is not None and x < top]
        self._selftest_ref = lv[0]
        self.selftest = {"state": "running", "started": time.time(), "step_s": step, "levels": lv, "i": -1, "results": []}
        self.log("selftest", {"text": "start %s" % ",".join("full" if x is None else "%d%%" % x for x in lv)})
        return True, "started"

    def stop_selftest(self, why="stopped"):
        if self.selftest and self.selftest.get("state") == "running":
            self.selftest["state"] = why
            self.override = None
            self.last_change = 0          # let the normal rules apply again right away
            self.log("selftest", {"text": why})

    def _selftest_step(self, m, now):
        t = self.selftest
        if not t or t.get("state") != "running":
            return
        if t["i"] >= 0:
            r = t["results"][t["i"]]
            if now - r["start"] >= self.SELFTEST_SKIP_S and m.get("phase") == "mining":
                c = self.check
                if c.get("used_cpus") is not None:
                    r["used"].append(c["used_cpus"])
                if m.get("hashrate"):
                    r["hr"].append(float(m["hashrate"]))
        if t["i"] < 0 or now - t["results"][t["i"]]["start"] >= t["step_s"]:
            if t["i"] >= 0:
                self._selftest_close(t["results"][t["i"]])
            t["i"] += 1
            if t["i"] >= len(t["levels"]):
                self._selftest_finish(t)
                return
            lvl = t["levels"][t["i"]]
            t["results"].append({"level": lvl, "start": now, "used": [], "hr": []})
            self.override = {"level": lvl, "until": now + t["step_s"] + 30}

    def _selftest_close(self, r):
        ncpu = max(1, int((self.last_metrics or {}).get("linux_ncpu") or os.cpu_count() or 1))
        r["allowed_cpus"] = None if r["level"] is None else round(quota_percent(r["level"], self._qt(), ncpu) / 100.0, 2)
        r["used_cpus"] = round(sum(r["used"]) / len(r["used"]), 2) if r["used"] else None
        r["hashrate"] = round(sum(r["hr"]) / len(r["hr"]), 1) if r["hr"] else None
        r["samples"] = len(r["hr"])
        r.pop("used"), r.pop("hr")

    def _selftest_finish(self, t):
        self.override = None
        self.last_change = 0
        ref_lv = self.__dict__.get("_selftest_ref")
        full = next((r for r in t["results"] if r["level"] == ref_lv and r.get("hashrate")), None)
        ok = bool(full)
        for i, r in enumerate(t["results"]):
            if i == 0:
                r["pass"], r["reference"] = r.get("hashrate") is not None, True
                continue
            r["speed_pct"] = round(100.0 * r["hashrate"] / full["hashrate"], 1) if (full and r.get("hashrate")) else None
            expect = 100.0 * r["level"] / (100.0 if ref_lv is None else ref_lv)
            holds = r.get("used_cpus") is not None and r["used_cpus"] <= r["allowed_cpus"] * 1.10 + 0.25
            close = r.get("speed_pct") is not None and abs(r["speed_pct"] - expect) <= 10
            r["pass"] = bool(holds and close)
            ok = ok and r["pass"]
        t["state"], t["finished"], t["pass"] = "done", time.time(), ok
        self.log("selftest", {"text": "done: %s" % ("PASS" if ok else "FAIL"), "results": t["results"]})

    # ---------- setting vs reality ----------
    CHECK_TICKS = 6        # about 30 s at a 5 s tick, so one odd sample never raises an alarm
    CHECK_SETTLE_S = 60    # a new limit needs a moment to take effect
    CHECK_ALERT_EVERY_S = 1800   # one warning per half hour at most, however often the reading flips

    def _check_limit(self, m, now):
        """Compare what the miner really uses (Linux, where the limit is applied) with what the limit allows.
        measured_pct = the miner's speed share as % of its own full speed (what the user's % means)."""
        c = self.check
        ncpu = max(1, int(m.get("linux_ncpu") or os.cpu_count() or 1))
        mcpu = miner_cpus(self._qt(), ncpu)
        pct = m.get("miner_proc_pct")
        used = None if pct is None else round(pct / 100.0 * ncpu, 2)
        c["used_cpus"] = used
        c["measured_pct"] = None if used is None else int(round(min(100.0, used / mcpu * 100)))
        if self.paused:
            c["allowed_cpus"] = round(quota_percent(self.tc().get("pause_level", 1), self._qt(), ncpu) / 100.0, 2)
        elif self.level is None:
            c["allowed_cpus"] = None
        else:
            c["allowed_cpus"] = round(quota_percent(self.level, self._qt(), ncpu) / 100.0, 2)
        # the panel shows a limit from the user's settings but none is in place (found on the owner's PC 2026-12-10:
        # "95 %" on screen, no quota after a miner restart): a data mismatch, reported like a limit that does not hold
        # (not during the self-test: its full-speed step has no limit on purpose). 1.1.7 review: also read the
        # limit systemd really applied, so "the tool thinks a limit is set but the cgroup has none" is caught too.
        base_ok = (not self.paused and not self.override and self.tc().get("enabled") and m.get("phase") == "mining"
                   and self.mechanism == "cgroup" and not self.dry and now - self.last_change >= self.CHECK_SETTLE_S)
        real = self._real_cpu_max() if base_ok else None
        c["cpu_max"] = real
        no_limit = base_ok and ((self.level is None and self.__dict__.get("_target") is not None)
                                or (self.level is not None and real == "max"))
        if no_limit:
            c["nolimit"] = c.get("nolimit", 0) + 1
            if c["nolimit"] == self.CHECK_TICKS:
                # put the missing limit back (once per episode), then report it
                want = self.level if self.level is not None else self._target
                ok, _how = self._set_quota(want)
                if ok and self.level is None:
                    self.level, self.last_change = want, now
            if c["nolimit"] >= self.CHECK_TICKS and c.get("state") != "no_limit":
                c["state"] = "no_limit"
                if now - (c.get("last_alert") or 0) >= self.CHECK_ALERT_EVERY_S:
                    c["last_alert"] = now
                    info = {"level": self.level, "should_be": self.level if self.level is not None else self._target,
                            "cgroup": real, "threads": self.threads, "ncpu": ncpu,
                            "allowed_cpus": None, "used_cpus": used, "mechanism": self.mechanism}
                    self.log("mismatch", info)
                    if self.on_mismatch:
                        try:
                            self.on_mismatch(dict(info, kind="limit_missing"))
                        except Exception:  # noqa: BLE001
                            pass
            return
        c["nolimit"] = 0
        steady = (m.get("phase") == "mining" and self.mechanism == "cgroup" and not self.dry
                  and now - self.last_change >= self.CHECK_SETTLE_S and c["allowed_cpus"] is not None)
        if not steady or used is None:
            c["over"], c["under"], c["state"] = 0, 0, None
            return
        if used > c["allowed_cpus"] * 1.10 + 0.25:
            c["over"] += 1
            c["under"] = 0
        elif used < c["allowed_cpus"] * 0.85 - 0.25:
            # the miner uses clearly LESS than allowed (other programs busy, a slow or hot PC): not "matches"
            c["over"] = 0
            c["under"] = c.get("under", 0) + 1
            if c["under"] >= self.CHECK_TICKS:
                c["state"] = "under"
        else:
            c["over"], c["under"] = 0, 0
            c["state"] = "ok"
        if c["over"] >= self.CHECK_TICKS and c.get("state") != "over_limit":
            c["state"] = "over_limit"
            if now - (c.get("last_alert") or 0) < self.CHECK_ALERT_EVERY_S:
                return            # still shown on the page; the log and the report get it at most every 30 min
            c["last_alert"] = now
            info = {"level": self.level, "paused": self.paused, "threads": self.threads, "ncpu": ncpu,
                    "allowed_cpus": c["allowed_cpus"], "used_cpus": used, "mechanism": self.mechanism}
            self.log("mismatch", info)
            if self.on_mismatch:
                try:
                    self.on_mismatch(dict(info, kind="limit_not_holding"))
                except Exception:  # noqa: BLE001
                    pass

    def _apply(self, level, reasons):
        ok, how = self._set_quota(level)
        self.log("level", {"from": self.level, "to": level, "reason": ",".join(reasons), "how": how})
        self.level, self.last_change = level, time.time()

    def _pause(self, reasons):
        tc = self.tc()
        # 2.0.5 patch 2 (owner 2026-12-17): an OVERHEAT pause stops the miner instead of a tiny CPU quota. Starved
        # at ~1 %, the official miner's own five-minute PoW watchdog called it stalled and restarted it (18:47 pause,
        # 18:54 restart), and the restart refills RandomX at full speed - heat while the CPU is already too hot.
        # Stopped, it uses no CPU at all; _resume starts it again once the CPU has cooled (a user stop still wins).
        hot = bool({"cpu_hot", "gpu_hot"} & set(reasons or []))
        try:
            unit = self.unit
        except Exception:  # noqa: BLE001 - no unit known: the quota pause below still protects
            unit = None
        if (tc.get("pause_method") == "stop" or hot) and unit and not self.dry:
            rc, out = _run(["systemctl", "--user", "stop", unit], timeout=330)
            self.stopped_by_throttle = rc == 0
            how = "systemctl stop" if rc == 0 else "stop failed: " + out[:120]
        else:
            ok, how = self._set_quota(tc.get("pause_level", 1))
        self.paused, self.last_change = True, time.time()
        self._pause_reasons = reasons
        self._save_pause()
        self.log("pause", {"reason": ",".join(reasons), "how": how})

    def _resume(self, target, reasons):
        if self.stopped_by_throttle:
            self.stopped_by_throttle = False
            if self.may_start is not None and not self.may_start():
                # 2.0.3 (audit H3a): the user stopped the miner meanwhile: the pause ends, the miner stays stopped
                self.paused, self.level, self.last_change, self.clear_since = False, None, time.time(), None
                self._save_pause()
                self.log("resume", {"to": None, "reason": ",".join(reasons), "how": "kept stopped (stopped by the user)"})
                return
            rc, out = _run(["systemctl", "--user", "start", self.unit], timeout=60)
            if rc != 0:
                self.last_error = "resume start failed: " + out[:120]
                self.log("resume", {"to": target, "reason": ",".join(reasons), "how": "start failed: " + out[:120]})
        ok, how = self._set_quota(target)
        self.paused, self.level, self.last_change, self.clear_since = False, target, time.time(), None
        self._save_pause()
        self.log("resume", {"to": target, "reason": ",".join(reasons), "how": how})

    # 2.0.2 review: an overheat pause survives a dashboard restart (it was lost, and the miner ran hot again or the
    # desktop app saw a "stopped" miner with no pause and started it)
    def _save_pause(self):
        try:
            if self.store is not None:
                st = self.state
                self.store.kv_set("throttle_pause", json.dumps({
                    "paused": bool(self.paused), "stopped": bool(self.stopped_by_throttle), "t": time.time(),
                    # 2.0.3 (audit M1): the whole overheat state, so a dashboard restart keeps its hysteresis
                    "hot_on": bool(st.get("hot_on")), "temp_ema": st.get("temp_ema"), "temp_n": st.get("temp_n", 0),
                    "seen": st.get("seen") or {}, "clear_since": self.clear_since,
                    "reasons": self.__dict__.get("_pause_reasons") or []}))
        except Exception:  # noqa: BLE001
            pass

    def _load_pause(self):
        try:
            d = json.loads(self.store.kv_get("throttle_pause") or "{}") if self.store is not None else {}
        except Exception:  # noqa: BLE001
            d = {}
        if d.get("paused") and time.time() - float(d.get("t") or 0) < 6 * 3600:
            self.paused, self.stopped_by_throttle, self.last_change = True, bool(d.get("stopped")), time.time()
            self.clear_since = d.get("clear_since")
            self.state.update({"hot_on": bool(d.get("hot_on")), "temp_ema": d.get("temp_ema"),
                               "temp_n": int(d.get("temp_n") or 0), "seen": dict(d.get("seen") or {})})
            self._pause_reasons = list(d.get("reasons") or [])

    def view(self):
        tc = self.tc()
        return {"enabled": tc.get("enabled"), "status": self.status, "level": self.level, "paused": self.paused,
                "profile": self.profile or tc.get("profile"), "configured_profile": tc.get("profile"),
                "reasons": self.reasons, "mechanism": self.mechanism, "last_error": self.last_error,
                "last_change": int(self.last_change * 1000) if self.last_change else None,
                "others_ema": self.state.get("others_ema"), "metrics": self.last_metrics,
                "cpu_temp_avg": None if self.state.get("temp_ema") is None else round(self.state["temp_ema"], 1),
                "stopped_by_throttle": self.stopped_by_throttle, "cap": self._cap_view(tc),
                "smart_need_idle_s": self.state.get("smart_need"),
                "unit": "miner", "threads": self.threads, "check": dict(self.check), "selftest": self.selftest,
                "full_threads": self.__dict__.get("full_threads"), "steady_threads": self.__dict__.get("ours"),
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
