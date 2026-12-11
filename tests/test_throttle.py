import os
import time
import unittest
from unittest import mock

from siwdash.config import DEFAULTS
from siwdash.throttle import decide, schedule_profile


def tc(**kw):
    # the throttle's own behaviour, with the feature switched on (a new install has it off)
    d = dict(DEFAULTS["throttle"], enabled=True, verify_boost=True, low_priority=True, smart_by_cpu=False)
    d.update(kw)
    return d


class DecideTests(unittest.TestCase):
    def test_eco_budget(self):
        # all threads mining (threads unknown = all CPUs): exactly the pre-1.1.4 rule, ECO 55 - others 15
        level, pause, reasons, prof = decide(tc(profile="eco"), {}, {"others_ema": 15.0}, time.time())
        self.assertEqual((level, pause, prof), (40, None, "eco"))

    def test_max_is_unlimited(self):
        level, pause, _, _ = decide(tc(profile="max"), {}, {"others_ema": 5.0}, time.time())
        self.assertIsNone(level)
        self.assertIsNone(pause)

    def decide_n(self, c, m, st, n=3):
        out = None
        for _ in range(n):
            out = decide(c, m, st, time.time())
        return out

    def test_busy_programs_lower_share_but_never_pause(self):
        # unchanged from before 1.1.4 (review finding): other programs at 45 % leave ECO only the floor
        level, pause, reasons, _ = decide(tc(profile="eco"), {}, {"others_ema": 45.0}, time.time())
        self.assertIsNone(pause)
        self.assertEqual(level, 15)
        self.assertIn("others_busy", reasons)

    def test_public_defaults_ignore_gpu_gpu_temp_and_ram(self):
        # the "GPU busy = gaming" false alarm: an idle PC with a busy-looking GPU keeps mining
        m = {"gpu": 99, "gpu_temp": 90, "mem_avail_bytes": 1 * 1024 ** 3, "cpu_temp": 70}
        level, pause, reasons, _ = self.decide_n(tc(profile="eco"), m, {"others_ema": 5.0}, 10)
        self.assertIsNone(pause)
        self.assertEqual(level, 50)
        # smart default: the same false alarm never pauses either
        level, pause, _, _ = self.decide_n(tc(), m, {"others_ema": 5.0}, 10)
        self.assertIsNone(pause)

    def test_cpu_overheat_needs_to_be_sustained(self):
        # 1.1.7: a smoothed temperature over the limit for about a minute (never a few readings after a start)
        st = {"others_ema": 5.0}
        m = {"cpu_temp": 97}
        acts = [decide(tc(), m, st, time.time())[1] for _ in range(30)]
        self.assertNotIn("pause", acts[:25])
        _, pause, reasons, _ = decide(tc(), m, st, time.time())
        self.assertEqual((pause, reasons), ("pause", ["cpu_hot"]))
        # it stays paused until the smoothed temperature is clearly cooler, then resumes
        for _ in range(5):
            self.assertEqual(decide(tc(), {"cpu_temp": 88}, st, time.time())[1], "pause")
        acts = [decide(tc(), {"cpu_temp": 60}, st, time.time())[1] for _ in range(40)]
        self.assertIsNone(acts[-1])

    def test_opt_in_rules_still_work(self):
        m = {"gpu": 80, "cpu_temp": 90, "mem_avail_bytes": 1 * 1024 ** 3}
        c = tc(pause_gpu_percent=50, max_temp_c=85, min_free_ram_gib=2)
        _, pause, reasons, _ = self.decide_n(c, m, {"others_ema": 5.0}, 40)
        self.assertEqual(pause, "pause")
        self.assertEqual(set(reasons), {"gpu_busy", "cpu_hot", "ram_low"})

    def test_idle_only(self):
        c = tc(idle_only=True, idle_minutes=5)
        _, pause, reasons, _ = self.decide_n(c, {"idle_s": 30}, {"others_ema": 5.0})
        self.assertIn("user_active", reasons)
        _, pause, _, _ = decide(c, {"idle_s": 600}, {"others_ema": 5.0}, time.time())
        self.assertIsNone(pause)
        _, pause, _, _ = self.decide_n(c, {"idle_s": None}, {"others_ema": 5.0})
        self.assertIsNone(pause)   # unknown idle time never stops mining

    def test_unknown_metrics_do_not_pause(self):
        level, pause, _, _ = decide(tc(profile="eco"), {"gpu": None, "cpu_temp": None, "mem_avail_bytes": None}, {"others_ema": None}, time.time())
        self.assertEqual((level, pause), (55, None))
        level, pause, _, _ = decide(tc(), {"gpu": None, "cpu_temp": None, "mem_avail_bytes": None, "idle_s": None}, {"others_ema": None}, time.time())
        self.assertEqual((level, pause), (40, None))


class MigrationTests(unittest.TestCase):
    def test_old_sensitive_config_is_migrated(self):
        import json, os, tempfile
        from siwdash.config import Config
        d = tempfile.mkdtemp()
        p = os.path.join(d, "config.json")
        json.dump({"throttle": {"pause_gpu_percent": 50, "max_gpu_temp_c": 83, "heavy_app_percent": 40,
                                "min_free_ram_gib": 2, "max_temp_c": 85, "min_level": 10, "profile": "balanced"}}, open(p, "w"))
        c = Config(p)
        t = c["throttle"]
        self.assertEqual((t["pause_gpu_percent"], t["max_gpu_temp_c"], t["heavy_app_percent"], t["min_free_ram_gib"], t["max_temp_c"]), (0, 0, 0, 0, 95))
        self.assertEqual(t["profile"], "balanced")      # the user's own choice is kept
        self.assertEqual(json.load(open(p))["throttle"]["policy_version"], 2)
        # a later user change survives reloads
        t["pause_gpu_percent"] = 70; c.save()
        self.assertEqual(Config(p)["throttle"]["pause_gpu_percent"], 70)


class ScheduleTests(unittest.TestCase):
    def at(self, hh, mm, wday):
        # find a timestamp with the given local weekday/time
        t = time.mktime((2026, 12, 7, hh, mm, 0, 0, 0, -1))  # 2026-12-07 is a Monday
        return t + wday * 86400

    def test_overnight_window(self):
        sched = [{"enabled": True, "start": "22:00", "end": "07:00", "profile": "max", "days": [0]}]
        self.assertEqual(schedule_profile(sched, self.at(23, 0, 0)), "max")
        self.assertEqual(schedule_profile(sched, self.at(6, 0, 1)), "max")   # Tuesday early = Monday's night
        self.assertIsNone(schedule_profile(sched, self.at(6, 0, 0)))         # Monday early = Sunday's night
        self.assertIsNone(schedule_profile(sched, self.at(12, 0, 0)))

    def test_disabled_and_day_filter(self):
        sched = [{"enabled": False, "start": "00:00", "end": "23:59", "profile": "max"},
                 {"enabled": True, "start": "09:00", "end": "18:00", "profile": "eco", "days": [0, 1, 2, 3, 4]}]
        self.assertEqual(schedule_profile(sched, self.at(10, 0, 0)), "eco")
        self.assertIsNone(schedule_profile(sched, self.at(10, 0, 5)))




class SmartProfileTests(unittest.TestCase):
    """'smart': lower share while the user is at the PC, high share once the PC has been idle."""

    def test_user_active_gets_active_cap(self):
        level, pause, reasons, prof = decide(tc(profile="smart"), {"idle_s": 3}, {"others_ema": 2.0}, time.time())
        self.assertEqual((level, pause, prof), (38, None, "smart"))
        self.assertIn("user_active_share", reasons)

    def test_idle_gets_idle_cap(self):
        level, pause, reasons, _ = decide(tc(profile="smart"), {"idle_s": 120}, {"others_ema": 2.0}, time.time())
        self.assertEqual((level, pause), (88, None))
        self.assertIn("idle_boost", reasons)

    def test_unknown_idle_counts_as_active(self):
        level, _, reasons, _ = decide(tc(profile="smart"), {}, {"others_ema": 0.0}, time.time())
        self.assertEqual(level, 40)
        self.assertIn("idle_unknown", reasons)

    def test_busy_programs_still_lower_share_when_idle(self):
        level, pause, reasons, _ = decide(tc(profile="smart"), {"idle_s": 600}, {"others_ema": 60.0}, time.time())
        self.assertIsNone(pause)
        self.assertEqual(level, 30)

    def test_caps_are_configurable_and_bounded(self):
        c = tc(profile="smart", smart_idle_cap=99, smart_active_cap=5)
        self.assertEqual(decide(c, {"idle_s": 999}, {"others_ema": 0.0}, time.time())[0], 95)
        # 2.0.2: an upper limit the owner set wins over the busy floor
        self.assertEqual(decide(c, {"idle_s": 0}, {"others_ema": 0.0}, time.time())[0], 5)

    def test_overheat_still_pauses(self):
        c, st = tc(profile="smart", max_temp_c=90), {"others_ema": 0.0}
        out = None
        for _ in range(40):
            out = decide(c, {"idle_s": 999, "cpu_temp": 97}, st, time.time())
        self.assertEqual(out[1], "pause")

    def test_smart_is_the_default_for_new_installs(self):
        self.assertEqual(DEFAULTS["throttle"]["profile"], "smart")


class SmartTickTests(unittest.TestCase):
    """When the user comes back, the miner's share drops on the next tick (no 15 s wait)."""

    def make(self, **kw):
        from siwdash.throttle import Throttle
        cfg = {"throttle": tc(profile="smart", **kw)}
        th = Throttle.__new__(Throttle)
        th.cfg, th.store, th.broadcast = cfg, None, lambda *a, **k: None
        th.level, th.paused, th.stopped_by_throttle = None, False, False
        th.last_change, th.clear_since, th.state = 0.0, None, {"others_ema": None}
        th.duty, th.reasons, th.status, th.profile, th.last_metrics = None, [], "standby", None, {}
        th.threads, th.applied = None, []
        th.check = {"state": None, "over": 0, "used_cpus": None, "allowed_cpus": None, "measured_pct": None}
        th.on_mismatch, th.override, th.selftest, th.mechanism, th.dry = None, None, None, "cgroup", False
        th.may_start, th._run_since = None, 0.0   # the miner has been running for a while
        th.tc = lambda: cfg["throttle"]
        th._set_quota = lambda level: (True, "test")
        th.log = lambda *a, **k: None
        def apply(level, reasons):
            th.applied.append(level); th.level, th.last_change = level, time.time()
        th._apply = apply
        return th

    def test_quota_lifted_while_miner_not_running(self):
        th = self.make()
        lifted = []
        th._set_quota = lambda level: (lifted.append(level), (True, "test"))[1]
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 40)
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, False)   # miner restarting: no quota, so start never fails
        self.assertEqual(lifted, [None])
        self.assertIsNone(th.level)
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, False)   # only once
        self.assertEqual(lifted, [None])

    def test_no_limit_while_miner_starts_or_syncs(self):
        # 2.0.3 (audit H1): only the start-up thread check runs unlimited (START_WINDOW_S); a sync after that keeps
        # the user's limit and every safety rule
        from siwdash.throttle import START_WINDOW_S
        th = self.make()
        lifted = []
        th._set_quota = lambda level: (lifted.append(level), (True, "test"))[1]
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, False)               # stopped -> lifted
        self.assertEqual(lifted, [None])
        th.tick({"idle_s": 1, "others_cpu": 0.0, "syncing": True}, True, True)
        self.assertIsNone(th.level)
        self.assertEqual(th.reasons, ["miner_starting"])
        th._run_since -= START_WINDOW_S + 1
        th.tick({"idle_s": 1, "others_cpu": 0.0, "syncing": True}, True, True)   # still syncing: limited anyway
        self.assertEqual(th.level, 40)
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 40)

    def test_back_to_pc_drops_immediately(self):
        th = self.make()
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 90)
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)   # same second: no waiting for down_interval_s
        self.assertEqual(th.level, 40)

    def test_idle_boost_comes_back_without_90s_wait(self):
        th = self.make()
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 40)
        th.last_change = time.time() - 20
        th.tick({"idle_s": 120, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 42)   # 2.0.2 (owner: no sudden jumps): every increase ramps 2 points per 10 s

class SmartReviewFixTests(unittest.TestCase):
    def test_unknown_idle_is_labelled_unknown_not_active(self):
        _, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": None}, {"others_ema": 0.0}, time.time())
        self.assertIn("idle_unknown", reasons)

    def test_busy_gpu_counts_as_in_use(self):
        level, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 999, "gpu": 60}, {"others_ema": 10.0}, time.time())
        self.assertEqual(level, 30)
        self.assertIn("gpu_in_use", reasons)

    def test_coming_back_soon_after_boost_doubles_the_wait(self):
        st, c, t0 = {"others_ema": 0.0}, tc(profile="smart"), time.time()
        decide(c, {"idle_s": 70}, st, t0)                    # boost
        decide(c, {"idle_s": 1}, st, t0 + 30)                # back after 30 s
        self.assertEqual(st["smart_need"], 120)
        self.assertEqual(decide(c, {"idle_s": 90}, st, t0 + 120)[2][0], "user_active_share")   # 90 s is no longer enough
        self.assertEqual(decide(c, {"idle_s": 125}, st, t0 + 160)[2][0], "idle_boost")
        decide(c, {"idle_s": 700}, st, t0 + 800)             # a long idle period resets the wait
        self.assertEqual(st["smart_need"], 60)

    def test_bad_values_in_config_do_not_crash(self):
        level, _, _, _ = decide(tc(profile="smart", smart_active_cap="x", smart_idle_s=None), {"idle_s": 1}, {"others_ema": 0.0}, time.time())
        self.assertEqual(level, 50)


class VerifyBoostTests(unittest.TestCase):
    def test_verification_never_goes_over_the_owner_cap(self):
        # 2.0.2 (owner 2026-12-11 03:00): the quiet-hours schedule (custom 60) jumped to 69 at every new block and
        # the fan surged; the boost may never raise the miner over the cap the owner set
        level, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "awaiting_validated_parent_state", "ncpu": 12, "threads": 6}, {"others_ema": 5.0}, time.time())
        self.assertEqual(level, 40)
        self.assertNotIn("verify_boost", reasons)
        level, _, reasons, _ = decide(tc(profile="custom", custom_cap=60), {"idle_s": 900, "phase": "preparing", "ncpu": 12, "threads": 6}, {"others_ema": 2.0}, time.time())
        self.assertEqual(level, 60)
        self.assertNotIn("verify_boost", reasons)

    def test_floor_never_goes_over_a_lower_cap(self):
        # a cap set below the busy floor (min_level) still wins: the setting is the setting
        level, _, _, _ = decide(tc(profile="custom", custom_cap=8, min_level=15), {"idle_s": 900, "ncpu": 12, "threads": 6}, {"others_ema": 95.0}, time.time())
        self.assertLessEqual(level, 8)

    def test_no_boost_when_other_programs_are_busy(self):
        _, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "preparing", "ncpu": 12}, {"others_ema": 30.0}, time.time())
        self.assertNotIn("verify_boost", reasons)

    def test_boost_while_user_active_stays_at_cap(self):
        level, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "preparing", "ncpu": 4}, {"others_ema": 0.0}, time.time())
        self.assertNotIn("verify_boost", reasons)
        self.assertLessEqual(level, 40)

    def test_no_boost_while_hashing(self):
        _, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "mining", "ncpu": 12}, {"others_ema": 30.0}, time.time())
        self.assertNotIn("verify_boost", reasons)

    def test_dropin_has_no_nice_and_optional_thp(self):
        from siwdash.throttle import dropin_text
        self.assertNotIn("Nice=", dropin_text({}))
        self.assertIn("hugetlb=1", dropin_text({"huge_pages": True}))



class WholeDaySchedule(unittest.TestCase):
    def test_same_start_end_is_whole_day(self):
        from siwdash.throttle import schedule_profile
        w = [{"enabled": True, "start": "00:00", "end": "00:00", "profile": "max", "days": list(range(7))}]
        for hh in (0, 7, 13, 23):
            now = time.mktime((2026, 12, 9, hh, 30, 0, 0, 0, -1))
            self.assertEqual(schedule_profile(w, now), "max", hh)


class ScheduleCap(unittest.TestCase):
    def test_window_cap_overrides_custom_cap(self):
        from siwdash.throttle import decide
        c = tc(profile="custom", custom_cap=90, schedule=[{"enabled": True, "start": "03:00", "end": "11:00", "profile": "custom", "cap": 80, "days": list(range(7))}])
        at = lambda hh: time.mktime((2026, 12, 9, hh, 0, 0, 0, 0, -1))
        self.assertLessEqual(decide(c, {"idle_s": 999, "ncpu": 12}, {"others_ema": 0.0}, at(5))[0], 80)
        self.assertGreater(decide(c, {"idle_s": 999, "ncpu": 12}, {"others_ema": 0.0}, at(14))[0], 80)


class NewInstallDefaults(unittest.TestCase):
    def test_tool_features_start_off(self):
        t = DEFAULTS["throttle"]
        self.assertFalse(t["enabled"])
        self.assertNotIn("verify_boost", t)        # 2.0.3: removed (it did nothing since 2.0.2)
        self.assertNotIn("up_interval_s", t)       # 2.0.3: removed (the ramp is fixed: +2 every 10 s)
        self.assertFalse(t["low_priority"])


class DropIn(unittest.TestCase):
    def test_every_start_lifts_the_quota(self):
        from siwdash.throttle import dropin_text
        t = dropin_text({"low_priority": False})
        self.assertIn("ExecStartPre=-", t)
        self.assertIn("CPUQuota=", t)
        self.assertNotIn("CPUWeight", t)
        self.assertIn("CPUWeight=1", dropin_text({}))

if __name__ == "__main__":
    unittest.main()


class SyncingDetection(unittest.TestCase):
    def test_states(self):
        from siwdash.collector import syncing
        self.assertTrue(syncing({"running": True, "phase": "starting"}))
        self.assertTrue(syncing({"running": True, "phase": "waiting_for_current_peer_tip", "local_height": 0}))
        self.assertTrue(syncing({"running": True, "phase": "x", "local_height": None, "tip": 860}))
        self.assertTrue(syncing({"running": True, "phase": "x", "local_height": 500, "tip": 860}))
        self.assertFalse(syncing({"running": True, "phase": "searching", "local_height": 864, "tip": 864}))
        self.assertFalse(syncing({"running": False, "phase": "starting"}))
        self.assertFalse(syncing(None))


class MinerRelativeQuotaTests(unittest.TestCase):
    """1.1.4: a cap is % of the miner's OWN full speed, so it works on every PC and thread count."""

    def test_quota_follows_the_miner_threads(self):
        from siwdash.throttle import quota_percent
        self.assertEqual(quota_percent(60, 6, 12), 360)      # 60 % of 6 CPUs = 3.6 CPUs
        self.assertEqual(quota_percent(100, 6, 12), 600)
        self.assertEqual(quota_percent(30, 6, 12), 180)
        self.assertEqual(quota_percent(60, None, 4), 240)    # unknown threads: all CPUs
        self.assertEqual(quota_percent(500, 6, 12), 1200)    # never more than the whole machine
        self.assertEqual(quota_percent(0, 6, 12), 1)

    def test_the_1_1_3_bug_is_gone(self):
        # Nancy's PC: 6 threads on 12 CPUs. 1.1.3 turned a 65 % cap into 7.8 CPUs (no limit at all).
        from siwdash.throttle import quota_percent
        self.assertLess(quota_percent(65, 6, 12), 600)
        for cap in (90, 80, 65, 55, 30):
            self.assertLess(quota_percent(cap, 6, 12), 600, cap)

    def test_other_programs_keep_the_old_protection(self):
        # miner + others within the cap of the whole machine, miner within the cap of its own full speed
        m = {"ncpu": 12, "threads": 6}
        d = lambda o: decide(tc(profile="eco"), m, {"others_ema": o}, time.time())
        self.assertEqual(d(10.0)[0], 55)     # ECO 55 % of 6 CPUs = 27.5 % of the machine: room enough
        self.assertEqual(d(30.0)[0], 50)     # (55 - 30) % of 12 CPUs = 3 CPUs = 50 % of the miner
        self.assertEqual(d(40.0)[0], 30)
        level, pause, reasons = d(50.0)[:3]
        self.assertEqual((level, pause), (15, None))      # busy: the floor, never a stop
        self.assertIn("others_busy", reasons)
        # all threads mining: identical to the old rule (55 - 15 = 40)
        self.assertEqual(decide(tc(profile="eco"), {"ncpu": 12, "threads": 12}, {"others_ema": 15.0}, time.time())[0], 40)

    def test_nancys_schedule_cap_is_what_she_gets(self):
        # 6 of 12 threads, schedule window custom 65 %, light background load: the level is her number
        win = {"enabled": True, "start": "00:00", "end": "00:00", "profile": "custom", "cap": 65, "days": list(range(7))}
        level = decide(tc(profile="smart", schedule=[win]), {"ncpu": 12, "threads": 6}, {"others_ema": 4.4}, time.time())[0]
        self.assertEqual(level, 65)

    def test_failure_control_old_room_rule_would_be_caught(self):
        # the review found 1.1.4's first draft let the miner use 6.6 CPUs next to busy programs; this is the guard
        m = {"ncpu": 12, "threads": 12}
        level = decide(tc(profile="smart"), dict(m, idle_s=3), {"others_ema": 40.0}, time.time())[0]
        self.assertLessEqual(level, 15)

    def test_custom_schedule_cap_is_used_as_is(self):
        win = {"enabled": True, "start": "00:00", "end": "00:00", "profile": "custom", "cap": 65, "days": list(range(7))}
        level, _, _, prof = decide(tc(profile="smart", schedule=[win]), {"ncpu": 12, "threads": 6}, {"others_ema": 0.0}, time.time())
        self.assertEqual((level, prof), (65, "custom"))

    def test_verification_boost_stays_within_the_cap(self):
        # 2.0.2 (owner): the boost no longer goes past the cap, even with few mining threads
        lvl = decide(tc(profile="eco"), {"ncpu": 12, "threads": 2, "phase": "awaiting_validated_parent_state"},
                     {"others_ema": 0.0}, time.time())[0]
        self.assertLessEqual(lvl, 55)


class LimitCheckTests(unittest.TestCase):
    """The dashboard checks by itself that the limit really holds (setting vs what the miner uses)."""

    def make(self):
        th = SmartTickTests.make(SmartTickTests())
        th.cfg["throttle"].update(profile="custom", custom_cap=30)
        th.found = []
        th.on_mismatch = th.found.append
        return th

    def m(self, used_pct):
        return {"idle_s": 999, "others_cpu": 0.0, "phase": "mining", "linux_ncpu": 12, "ncpu": 12, "miner_proc_pct": used_pct}

    def test_limit_that_holds_is_ok(self):
        th = self.make()
        th.tick(self.m(15.0), True, True, 6)          # 30 % of 6 threads = 1.8 CPUs allowed
        th.last_change = 0
        for _ in range(8):
            th.tick(self.m(14.0), True, True, 6)       # 1.68 CPUs used
        self.assertEqual(th.check["state"], "ok")
        self.assertEqual(th.check["allowed_cpus"], 1.8)
        self.assertEqual(th.check["measured_pct"], 28)
        self.assertEqual(th.found, [])

    def test_limit_that_does_not_hold_is_reported_once(self):
        th = self.make()
        th.tick(self.m(50.0), True, True, 6)
        th.last_change = 0
        for _ in range(10):
            th.tick(self.m(50.0), True, True, 6)       # 6 CPUs used, 1.8 allowed: the 1.1.3 bug
        self.assertEqual(th.check["state"], "over_limit")
        self.assertEqual(len(th.found), 1)
        self.assertEqual(th.found[0]["kind"], "limit_not_holding")

    def test_one_odd_sample_is_not_an_alarm(self):
        th = self.make()
        th.tick(self.m(15.0), True, True, 6)
        th.last_change = 0
        for v in (14.0, 50.0, 14.0, 50.0, 14.0, 50.0, 14.0):
            th.tick(self.m(v), True, True, 6)
        self.assertNotEqual(th.check["state"], "over_limit")
        self.assertEqual(th.found, [])

    def test_no_check_right_after_a_change_or_while_verifying(self):
        th = self.make()
        for _ in range(10):
            th.tick(self.m(50.0), True, True, 6)       # last_change is "now": the new limit needs a moment
        self.assertIsNone(th.check["state"])
        th.last_change = 0
        for _ in range(10):
            th.tick(dict(self.m(50.0), phase="awaiting_validated_parent_state"), True, True, 6)
        self.assertNotEqual(th.check["state"], "over_limit")


class SelfTestTests(unittest.TestCase):
    """Self-test: 100/30/60/90 %, measured, then back to normal; the saved settings never change."""

    def test_runs_measures_and_restores(self):
        import copy
        from unittest import mock
        th = SmartTickTests.make(SmartTickTests())
        th.cfg["throttle"].update(profile="custom", custom_cap=65)
        saved = copy.deepcopy(th.cfg["throttle"])
        clock = [1000.0]
        full_hr = 1300.0
        with mock.patch("siwdash.throttle.time.time", side_effect=lambda: clock[0]):
            ok, _ = th.start_selftest(step_s=120)
            self.assertTrue(ok)
            for _ in range(int(4 * 120 / 5) + 10):
                lvl = th.level
                share = 1.0 if lvl is None else lvl / 100.0
                th.tick({"idle_s": 999, "others_cpu": 0.0, "phase": "mining", "linux_ncpu": 12, "ncpu": 12,
                         "miner_proc_pct": 50.0 * share, "hashrate": full_hr * share}, True, True, 6)
                clock[0] += 5
        t = th.selftest
        self.assertEqual(t["state"], "done")
        self.assertTrue(t["pass"], t["results"])
        self.assertEqual([r["level"] for r in t["results"]], [65, 30, 60])   # 2.0.3: never over the cap (65)
        self.assertEqual(th.cfg["throttle"], saved)       # never touches the saved settings
        self.assertIsNone(th.override)

    def test_a_limit_that_does_not_hold_fails_the_self_test(self):
        from unittest import mock
        th = SmartTickTests.make(SmartTickTests())
        clock = [1000.0]
        with mock.patch("siwdash.throttle.time.time", side_effect=lambda: clock[0]):
            th.start_selftest(step_s=120)
            for _ in range(int(4 * 120 / 5) + 10):
                th.tick({"idle_s": 999, "others_cpu": 0.0, "phase": "mining", "linux_ncpu": 12, "ncpu": 12,
                         "miner_proc_pct": 50.0, "hashrate": 1300.0}, True, True, 6)   # always full speed
                clock[0] += 5
        self.assertEqual(th.selftest["state"], "done")
        self.assertFalse(th.selftest["pass"])


class ReviewFixes114Tests(unittest.TestCase):
    """Fixes from the in-project AI review of 1.1.4 (each test fails on the first 1.1.4 draft)."""

    def m(self, **kw):
        d = {"idle_s": 999, "others_cpu": 0.0, "phase": "mining", "linux_ncpu": 12, "ncpu": 12,
             "miner_proc_pct": 50.0, "hashrate": 1300.0}
        d.update(kw)
        return d

    def test_self_test_stops_when_the_cpu_overheats(self):
        from unittest import mock
        th = SmartTickTests.make(SmartTickTests())
        th.cfg["throttle"].update(max_temp_c=85)
        clock = [1000.0]
        with mock.patch("siwdash.throttle.time.time", side_effect=lambda: clock[0]):
            th.start_selftest(step_s=120)
            for _ in range(40):
                th.tick(self.m(cpu_temp=97), True, True, 6)
                clock[0] += 5
        self.assertNotEqual(th.selftest["state"], "running")
        self.assertIn("cpu_hot", th.selftest["state"])
        self.assertIsNone(th.override)
        self.assertTrue(th.paused)                         # the normal safety pause took over

    def test_self_test_stops_when_the_miner_stops(self):
        th = SmartTickTests.make(SmartTickTests())
        th.start_selftest(step_s=120)
        th.tick(self.m(), True, True, 6)
        th.tick(self.m(), False, False, 6)
        self.assertNotEqual(th.selftest["state"], "running")
        self.assertIsNone(th.override)

    def test_mismatch_warning_at_most_every_half_hour(self):
        from unittest import mock
        th = LimitCheckTests.make(LimitCheckTests())
        clock = [1000.0]
        with mock.patch("siwdash.throttle.time.time", side_effect=lambda: clock[0]):
            th.tick(LimitCheckTests.m(LimitCheckTests(), 50.0), True, True, 6)
            th.last_change = 0
            for i in range(720):                           # one hour, the reading flipping all the time
                th.tick(LimitCheckTests.m(LimitCheckTests(), 50.0 if i % 7 else 14.0), True, True, 6)
                clock[0] += 5
        self.assertLessEqual(len(th.found), 2)
        self.assertGreaterEqual(len(th.found), 1)


class UnderLimitTests(unittest.TestCase):
    def test_much_lower_than_allowed_is_not_called_matching(self):
        th = LimitCheckTests.make(LimitCheckTests())
        th.tick(LimitCheckTests.m(LimitCheckTests(), 50.0), True, True, 6)
        th.last_change = 0
        for _ in range(8):      # allowed 3.9 of 12 at the default test level; using only ~1.2 CPUs
            th.tick(LimitCheckTests.m(LimitCheckTests(), 10.0), True, True, 6)
        self.assertEqual(th.check["state"], "under")
        for _ in range(2):
            th.tick(LimitCheckTests.m(LimitCheckTests(), th.check["allowed_cpus"] / 12 * 100), True, True, 6)
        self.assertEqual(th.check["state"], "ok")


class CpuSlowdownWithoutTemperature(unittest.TestCase):
    """1.1.6: no CPU temperature (Windows without a sensor app): the CPU slowing itself down lowers the miner."""
    TC = {"profile": "custom", "custom_cap": 80, "max_temp_c": 95, "min_level": 15}

    def run_ticks(self, readings, temp=None, tc=None):
        from siwdash import throttle
        state, out = {}, []
        for pl in readings:
            m = {"perf_limit": pl, "cpu_temp": temp, "ncpu": 12, "threads": 12, "phase": "mining"}
            out.append(throttle.decide(tc or self.TC, m, state, 0))
        return out

    def test_lowers_after_sustained_slowdown_and_recovers(self):
        r = self.run_ticks([100, 70, 70, 70, 70, 99, 99, 99, 99])
        self.assertEqual([x[0] for x in r], [80, 80, 80, 60, 60, 60, 60, 80, 80])
        self.assertIn("cpu_slowdown", r[3][2])
        self.assertNotIn("cpu_slowdown", r[-1][2])
        self.assertTrue(all(x[1] is None for x in r))          # never a pause

    def test_no_flapping_between_thresholds(self):
        r = self.run_ticks([70, 70, 70, 95, 95, 95, 95])        # 95 is between ON (90) and OFF (98): stays lowered
        self.assertEqual(r[-1][0], 60)

    def test_ignored_when_temperature_is_known_or_limit_off(self):
        self.assertEqual(self.run_ticks([60] * 5, temp=70)[-1][0], 80)
        self.assertEqual(self.run_ticks([60] * 5, tc=dict(self.TC, max_temp_c=0))[-1][0], 80)

    def test_never_below_floor(self):
        r = self.run_ticks([50] * 5, tc=dict(self.TC, custom_cap=25))
        self.assertEqual(r[-1][0], 15)


class SmoothAndPeriodTests(unittest.TestCase):
    """1.1.6 hot fix: the idle boost climbs a few points at a time (no fan surges), the user's return still
    drops at once, and the quota is enforced over a short period (no long freezes of the whole miner)."""

    def make(self):
        return SmartTickTests.make(self)

    def owner(self):
        th = self.make()
        th.cfg["throttle"].update(smart_active_cap=85, smart_idle_cap=95)
        return th

    def tick(self, th, idle, n=1, wait=11):
        for _ in range(n):
            th.last_change = time.time() - wait
            th.tick({"idle_s": idle, "others_cpu": 0.0}, True, True)

    def test_idle_boost_climbs_in_small_steps(self):
        th = self.owner()
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 85)
        self.tick(th, 300, wait=20)
        self.assertEqual(th.level, 87)                       # not straight to 95
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 87)                       # next step only after RAMP_S
        self.tick(th, 300, n=10)
        self.assertEqual(th.level, 95)
        steps = [b - a for a, b in zip(th.applied, th.applied[1:])]
        self.assertTrue(max(steps) <= 2, steps)

    def test_short_visit_mid_glide_still_reaches_the_idle_cap(self):
        # review finding: back for a few seconds (95 -> 93 -> 91), then idle again: it must climb back to 95
        th = self.owner()
        self.tick(th, 300)
        self.assertEqual(th.level, 95)
        self.tick(th, 1)
        self.tick(th, 1)
        self.assertEqual(th.level, 91)
        self.tick(th, 300, n=5)
        self.assertEqual(th.level, 95)

    def test_coming_back_waits_between_steps_from_the_first_step_on(self):
        # review finding: right after the switch down_wait is 0; later steps must still wait RAMP_S
        th = self.owner()
        self.tick(th, 300)
        self.tick(th, 1)
        self.assertEqual(th.level, 93)
        self.tick(th, 1, n=3, wait=4)                         # 3 s polls: no extra steps
        self.assertEqual(th.level, 93)

    def test_return_to_pc_still_drops_at_once_mid_ramp(self):
        th = self.owner()
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.tick(th, 300, wait=20)
        self.tick(th, 300)
        self.assertEqual(th.level, 89)
        self.tick(th, 1)
        self.assertEqual(th.level, 87)                       # small gap: steps down too (no fan drop)
        self.tick(th, 1, n=3)
        self.assertEqual(th.level, 85)                       # stops at the user's active cap

    def test_owner_95_to_85_steps_down_and_big_gap_drops_at_once(self):
        th = self.make()
        th.cfg["throttle"].update(smart_active_cap=85, smart_idle_cap=95)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 95)
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 93)
        for _ in range(10):
            th.last_change = time.time() - 11
            th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 85)
        self.assertTrue(all(abs(b - a) <= 2 for a, b in zip(th.applied[1:], th.applied[2:])), th.applied)
        th2 = self.make()                                    # default 40 / 90: a big gap still drops at once
        th2.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        th2.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th2.level, 40)

    def test_busy_programs_still_drop_at_once(self):
        th = self.make()
        th.cfg["throttle"].update(smart_active_cap=85, smart_idle_cap=95)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        th.state["others_ema"] = 90.0
        th.tick({"idle_s": 1, "others_cpu": 90.0}, True, True)
        self.assertLess(th.level, 85)

    def test_verify_boost_is_not_slowed_down(self):
        th = self.make()
        th.tick({"idle_s": 1, "others_cpu": 0.0, "ncpu": 12}, True, True, threads=6)
        self.assertEqual(th.level, 40)
        th.tick({"idle_s": 1, "others_cpu": 0.0, "ncpu": 12, "phase": "preparing"}, True, True, threads=6)
        self.assertEqual(th.level, 40)                       # 2.0.2: no boost over the owner's cap

    def test_quota_uses_short_period_and_falls_back(self):
        from siwdash import throttle as T
        th = self.make()
        del th._set_quota
        th.cfg["service"], th.threads = "siworld-miner.service", 6
        calls = []

        def old_systemd(argv, timeout=20):
            calls.append(argv)
            bad = any(a.startswith("CPUQuotaPeriodSec") for a in argv)
            return (1, "Unknown assignment") if bad else (0, "")
        orig, T._run = T._run, old_systemd
        try:
            ok, how = th._set_quota(85)
        finally:
            T._run = orig
        self.assertTrue(ok)
        self.assertIn("CPUQuotaPeriodSec=%s" % T.QUOTA_PERIOD, calls[0])
        self.assertEqual(calls[1][-1], "CPUQuota=%d%%" % T.quota_percent(85, 6, os.cpu_count() or 1))
        self.assertEqual(th.mechanism, "cgroup")              # an old systemd never falls back to SIGSTOP
        self.assertEqual(T.QUOTA_PERIOD, "20ms")
        n = len(calls)
        T._run = old_systemd
        try:
            th._set_quota(70)                                  # remembered: no failing attempt every time
        finally:
            T._run = orig
        self.assertEqual(len(calls), n + 1)
        calls.clear()
        th = self.make()                                       # a current systemd: period every time
        del th._set_quota
        th.cfg["service"], th.threads = "siworld-miner.service", 6
        T._run = lambda argv, timeout=20: (calls.append(argv), (0, ""))[1]
        try:
            th._set_quota(70)
            th._set_quota(None)                                # lifting also resets the period
        finally:
            T._run = orig
        self.assertIn("CPUQuotaPeriodSec=%s" % T.QUOTA_PERIOD, calls[0])
        self.assertEqual(calls[-1][-2:], ["CPUQuota=", "CPUQuotaPeriodSec="])


class CapComesBackTests(unittest.TestCase):
    """Found on the owner's PC 2026-12-10 18:23: after a miner restart the quota is lifted; an idle cap of 95 is
    within the hysteresis of 'unlimited' (100), so the limit never came back: the panel said 95 %, the miner ran
    without any limit."""

    def test_high_cap_is_applied_again_after_a_restart(self):
        th = SmartTickTests.make(self, smart_idle_cap=95, smart_active_cap=85)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, False)    # restarting: lifted
        self.assertIsNone(th.level)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)     # 2.0.3: the start-up window (thread check)
        self.assertIsNone(th.level)
        self.assertEqual(th.reasons, ["miner_starting"])
        th._run_since -= 31
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)     # mining again
        self.assertEqual(th.level, 95)

    def test_unlimited_profile_stays_unlimited(self):
        th = SmartTickTests.make(self)
        th.cfg["throttle"]["profile"] = "max"
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertIsNone(th.level)


class PeriodTransientTests(unittest.TestCase):
    def test_a_transient_failure_does_not_drop_the_period_for_good(self):
        # review finding: a bus timeout made both calls fail; that is not "this systemd lacks the property"
        from siwdash import throttle as T
        th = SmartTickTests.make(self)
        del th._set_quota
        th.cfg["service"], th.threads = "siworld-miner.service", 6
        th.pid_fn = lambda: None
        orig, T._run = T._run, (lambda argv, timeout=20: (1, "Connection timed out"))
        try:
            th._set_quota(85)
        finally:
            T._run = orig
            th._duty(None)                                     # stop the SIGSTOP fallback thread this left running
        self.assertFalse(th.__dict__.get("_no_period", False))


class NoLimitCheckTests(unittest.TestCase):
    def test_missing_limit_is_reported_as_a_mismatch(self):
        th = SmartTickTests.make(self)
        logged = []
        th.log = lambda kind, data: logged.append((kind, data))
        th.threads, th._target, th.level, th.last_change = 6, 95, None, 0
        for _ in range(th.CHECK_TICKS):
            th._check_limit({"phase": "mining", "linux_ncpu": 12, "miner_proc_pct": 50}, time.time())
        self.assertEqual(th.check["state"], "no_limit")
        self.assertEqual(logged[0][0], "mismatch")
        self.assertEqual(logged[0][1]["should_be"], 95)
        self.assertEqual(th.level, 95)                     # and the limit is put back

    def test_max_profile_without_limit_is_fine(self):
        th = SmartTickTests.make(self)
        th.threads, th._target, th.level, th.last_change = 6, None, None, 0
        for _ in range(10):
            th._check_limit({"phase": "mining", "linux_ncpu": 12, "miner_proc_pct": 50}, time.time())
        self.assertNotEqual(th.check["state"], "no_limit")


    def test_selftest_full_speed_step_is_not_a_missing_limit(self):
        th = SmartTickTests.make(self)
        th.threads, th._target, th.level, th.last_change = 6, 40, None, 0
        th.override = {"level": None, "until": time.time() + 300}
        for _ in range(th.CHECK_TICKS + 2):
            th._check_limit({"phase": "mining", "linux_ncpu": 12, "miner_proc_pct": 50}, time.time())
        self.assertNotEqual(th.check["state"], "no_limit")

    def test_limit_missing_in_the_cgroup_is_put_back_and_reported(self):
        th = SmartTickTests.make(self)
        logged, applied = [], []
        th.log = lambda kind, data: logged.append((kind, data))
        th._set_quota = lambda lv: applied.append(lv) or (True, "")
        th.cpu_max_fn = lambda: "max"
        th.threads, th._target, th.level, th.last_change = 6, 85, 85, 0
        for _ in range(th.CHECK_TICKS):
            th._check_limit({"phase": "mining", "linux_ncpu": 12, "miner_proc_pct": 50}, time.time())
        self.assertEqual(th.check["state"], "no_limit")
        self.assertEqual(applied, [85])
        self.assertEqual(logged[0][1]["cgroup"], "max")

    def test_limit_in_place_in_the_cgroup_is_fine(self):
        th = SmartTickTests.make(self)
        th.cpu_max_fn = lambda: "102000"
        th.threads, th._target, th.level, th.last_change = 6, 85, 85, 0
        for _ in range(th.CHECK_TICKS + 2):
            th._check_limit({"phase": "mining", "linux_ncpu": 12, "miner_proc_pct": 50}, time.time())
        self.assertNotEqual(th.check["state"], "no_limit")


class PeriodRefusalTests(unittest.TestCase):
    def test_transient_failure_keeps_the_period(self):
        from siwdash import throttle as T
        th = SmartTickTests.make(self)
        th.cfg["service"] = "siworld-miner.service"
        th.mechanism, th.dry = "cgroup", False
        del th._set_quota                       # the helper stubs it; test the real one
        calls = iter([(1, "Failed to connect to bus"), (0, "")])
        with mock.patch.object(T, "_run", side_effect=lambda argv: next(calls)):
            th._set_quota(85)
        self.assertFalse(th.__dict__.get("_no_period"))

    def test_unknown_property_drops_the_period(self):
        from siwdash import throttle as T
        th = SmartTickTests.make(self)
        th.cfg["service"] = "siworld-miner.service"
        th.mechanism, th.dry = "cgroup", False
        del th._set_quota                       # the helper stubs it; test the real one
        calls = iter([(1, "Unknown assignment: CPUQuotaPeriodSec=20ms"), (0, "")])
        with mock.patch.object(T, "_run", side_effect=lambda argv: next(calls)):
            th._set_quota(85)
        self.assertTrue(th._no_period)


class SmartByCpuTests(unittest.TestCase):
    """1.1.7: at the PC, decide by what other programs really use (owner's request), not by input alone."""

    def c(self):
        return tc(profile="smart", smart_by_cpu=True, smart_active_cap=85, smart_idle_cap=95, smart_idle_s=20)

    def test_light_use_keeps_the_idle_cap(self):
        level, _, reasons, _ = decide(self.c(), {"idle_s": 1, "ncpu": 12, "threads": 6}, {"others_ema": 8.0}, time.time())
        self.assertEqual((level, reasons[0]), (95, "light_use"))

    def test_busy_programs_drop_to_the_active_cap_with_hysteresis(self):
        st, c = {"others_ema": 30.0}, self.c()
        level, _, reasons, _ = decide(c, {"idle_s": 1, "ncpu": 12, "threads": 6}, st, time.time())
        self.assertEqual((level, reasons[0]), (85, "user_busy"))
        st["others_ema"] = 20.0                                    # between BUSY_OFF and BUSY_ON: stays busy
        self.assertEqual(decide(c, {"idle_s": 1, "ncpu": 12, "threads": 6}, st, time.time())[2][0], "user_busy")
        st["others_ema"] = 12.0
        self.assertEqual(decide(c, {"idle_s": 1, "ncpu": 12, "threads": 6}, st, time.time())[2][0], "light_use")

    def test_no_windows_metrics_falls_back_to_input(self):
        level, _, reasons, _ = decide(self.c(), {"idle_s": 1, "ncpu": 12, "threads": 6}, {"others_ema": None}, time.time())
        self.assertEqual((level, reasons[0]), (85, "user_active_share"))

    def test_switch_off_restores_the_old_rule(self):
        c = self.c(); c["smart_by_cpu"] = False
        self.assertEqual(decide(c, {"idle_s": 1, "ncpu": 12, "threads": 6}, {"others_ema": 5.0}, time.time())[2][0], "user_active_share")

    def test_busy_drops_at_once_on_the_tick(self):
        th = SmartTickTests.make(self)
        th.cfg["throttle"].update(smart_by_cpu=True, smart_active_cap=85, smart_idle_cap=95)
        th.tick({"idle_s": 1, "others_cpu": 5.0, "ncpu": 12}, True, True, threads=6)
        self.assertEqual(th.level, 95)                             # light use
        th.state["others_ema"] = 40.0
        th.tick({"idle_s": 1, "others_cpu": 40.0, "ncpu": 12}, True, True, threads=6)
        self.assertEqual(th.level, 85)                             # busy: no glide, straight down


class SmoothedTemperatureTests(unittest.TestCase):
    """1.1.7 (owner): the temperature never slows the miner down; spikes never pause it; only a smoothed
    temperature over the limit for about a minute pauses it. Owner's i7-8700 package reads 84-92 C while mining."""

    def run_temps(self, temps, limit=95, st=None):
        c = tc(profile="custom", custom_cap=90, max_temp_c=limit)
        st = st if st is not None else {"others_ema": 0.0}
        return [decide(c, {"ncpu": 12, "threads": 6, "cpu_temp": t}, st, time.time()) for t in temps], st

    def test_owner_readings_never_slow_or_pause(self):
        for limit in (95, 90):
            outs, _ = self.run_temps([92, 86, 83, 88, 84, 87, 86, 86, 95, 84, 91, 85] * 20, limit)
            self.assertTrue(all(o[1] is None and o[0] == 90 for o in outs), limit)

    def test_high_first_reading_after_a_start_does_not_pause(self):
        # 2026-12-10 21:39: the dashboard restarted, the first readings were high and the miner was paused at once
        outs, _ = self.run_temps([96, 97, 96, 90, 86, 85, 87], 95)
        self.assertTrue(all(o[1] is None for o in outs))

    def test_smoothed_value_is_shown(self):
        _, st = self.run_temps([80] * 30 + [95])
        self.assertLess(st["temp_ema"], 83)

    def test_average_follows_readings_while_the_throttle_does_not_decide(self):
        th = SmartTickTests.make(self)
        th.tc()["enabled"] = False
        for _ in range(25):
            th.tick({"idle_s": 1, "others_cpu": 0.0, "cpu_temp": 88}, True, True, 6)
        for _ in range(50):
            th.tick({"idle_s": 1, "others_cpu": 0.0, "cpu_temp": 45}, True, True, 6)
        self.assertLess(th.state["temp_ema"], 50)

    def test_a_missing_reading_keeps_an_overheat_pause(self):
        c = tc(profile="custom", custom_cap=90, max_temp_c=90)
        st = {"others_ema": 0.0}
        for _ in range(40):
            decide(c, {"ncpu": 12, "threads": 6, "cpu_temp": 100}, st, time.time())
        self.assertEqual(decide(c, {"ncpu": 12, "threads": 6, "cpu_temp": None}, st, time.time())[1], "pause")
        self.assertEqual(decide(c, {"ncpu": 12, "threads": 6, "cpu_temp": 99}, st, time.time())[1], "pause")

    def test_sampler_restart_glides_instead_of_jumping(self):
        from siwdash import throttle as T
        th = SmartTickTests.make(self, smart_active_cap=80, smart_idle_cap=90)
        levels = []
        clock = [10000.0]
        th._apply = lambda lv, reasons: (levels.append(lv), setattr(th, "level", lv), setattr(th, "last_change", clock[0]))
        th.level, th.last_change = 90, 0.0
        for _ in range(40):
            clock[0] += 3
            with mock.patch.object(T.time, "time", return_value=clock[0]):
                th.tick({"idle_s": None, "others_cpu": 0.0, "phase": "mining", "ncpu": 12}, True, True, threads=6)
        self.assertEqual(th.level, 80)
        self.assertEqual(levels[0], 80, levels)   # 2.0.2: over the user's cap -> down to it at once, then never up

    def test_start_adopts_the_limit_left_in_the_cgroup_and_glides(self):
        # audit: every dashboard start dropped 90 -> 80 at once
        from siwdash import throttle as T
        th = SmartTickTests.make(self, smart_active_cap=80, smart_idle_cap=90)
        th.cpu_max_full_fn = lambda: ["108000", "20000"]          # 5.4 CPUs = 90 % of 6 threads
        levels, clock = [], [10000.0]
        th._apply = lambda lv, reasons: (levels.append(lv), setattr(th, "level", lv), setattr(th, "last_change", clock[0]))
        for _ in range(30):
            clock[0] += 3
            with mock.patch.object(T.time, "time", return_value=clock[0]):
                th.tick({"idle_s": None, "others_cpu": 0.0, "phase": "mining", "ncpu": 12, "linux_ncpu": 12}, True, True, threads=6)
        self.assertEqual(levels[0], 80, levels)   # 2.0.2: adopted 90 is over the cap 80 -> down to it at once
        self.assertTrue(all(lv <= 80 for lv in levels), levels)

    def test_a_pause_holds_through_syncing(self):
        th = SmartTickTests.make(self)
        th.paused, th.level = True, None
        lifted = []
        th._set_quota = lambda lv: (lifted.append(lv), (True, ""))[1]
        th.tick({"idle_s": 1, "others_cpu": 0.0, "syncing": True}, True, True, threads=6)
        self.assertTrue(th.paused)
        self.assertNotIn(None, lifted)                    # the pause limit may be re-asserted, never lifted

    def test_adoption_is_logged_and_waits_for_the_thread_count(self):
        from siwdash import throttle as T
        th = SmartTickTests.make(self, smart_active_cap=80, smart_idle_cap=90)
        th.cpu_max_full_fn = lambda: ["108000", "20000"]
        logged = []
        th.log = lambda kind, data: logged.append((kind, data))
        th._apply = lambda lv, reasons: setattr(th, "level", lv)
        with mock.patch.object(T.time, "time", return_value=10000.0):
            th.tick({"idle_s": None, "others_cpu": 0.0, "phase": "mining", "linux_ncpu": 12}, True, True, threads=None)
        self.assertFalse(th.__dict__.get("_adopted"))       # 5.4 CPUs of 12 would read as 45: wait
        th.level = None
        with mock.patch.object(T.time, "time", return_value=10003.0):
            th.tick({"idle_s": None, "others_cpu": 0.0, "phase": "mining", "linux_ncpu": 12}, True, True, threads=6)
        self.assertIn(("level", {"from": None, "to": 90, "reason": "adopted_from_cgroup", "how": "kept the limit in place"}), logged)

    def test_adopted_level_keeps_gliding_to_a_close_target(self):
        from siwdash import throttle as T
        th = SmartTickTests.make(self, smart_active_cap=80, smart_idle_cap=90, smart_idle_s=20)
        th.cpu_max_full_fn = lambda: ["100800", "20000"]          # 84 % of 6 threads
        levels, clock = [], [10000.0]
        th._apply = lambda lv, reasons: (levels.append(lv), setattr(th, "level", lv), setattr(th, "last_change", clock[0]))
        for _ in range(30):
            clock[0] += 3
            with mock.patch.object(T.time, "time", return_value=clock[0]):
                th.tick({"idle_s": 999, "others_cpu": 0.0, "phase": "mining", "ncpu": 12, "linux_ncpu": 12}, True, True, threads=6)
        self.assertEqual(th.level, 90, levels)
        self.assertEqual(levels, [86, 88, 90])
