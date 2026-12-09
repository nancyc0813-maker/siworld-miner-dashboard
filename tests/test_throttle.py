import time
import unittest

from siwdash.config import DEFAULTS
from siwdash.throttle import decide, schedule_profile


def tc(**kw):
    # the throttle's own behaviour, with the feature switched on (a new install has it off)
    d = dict(DEFAULTS["throttle"], enabled=True, verify_boost=True, low_priority=True)
    d.update(kw)
    return d


class DecideTests(unittest.TestCase):
    def test_eco_budget(self):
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
        st = {"others_ema": 5.0}
        m = {"cpu_temp": 97}
        self.assertIsNone(decide(tc(), m, st, time.time())[1])
        self.assertIsNone(decide(tc(), m, st, time.time())[1])
        _, pause, reasons, _ = decide(tc(), m, st, time.time())
        self.assertEqual((pause, reasons), ("pause", ["cpu_hot"]))
        # one cool reading resets the count
        decide(tc(), {"cpu_temp": 60}, st, time.time())
        self.assertIsNone(decide(tc(), m, st, time.time())[1])

    def test_opt_in_rules_still_work(self):
        m = {"gpu": 80, "cpu_temp": 90, "mem_avail_bytes": 1 * 1024 ** 3}
        c = tc(pause_gpu_percent=50, max_temp_c=85, min_free_ram_gib=2)
        _, pause, reasons, _ = self.decide_n(c, m, {"others_ema": 5.0})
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
        self.assertEqual(decide(c, {"idle_s": 0}, {"others_ema": 0.0}, time.time())[0], c["min_level"])

    def test_overheat_still_pauses(self):
        c, st = tc(profile="smart", max_temp_c=90), {"others_ema": 0.0}
        out = None
        for _ in range(3):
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
        th = self.make()
        lifted = []
        th._set_quota = lambda level: (lifted.append(level), (True, "test"))[1]
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 40)
        th.tick({"idle_s": 1, "others_cpu": 0.0, "syncing": True}, True, True)
        self.assertIsNone(th.level)
        self.assertEqual(lifted, [None])
        self.assertEqual(th.reasons, ["miner_syncing"])
        th.tick({"idle_s": 1, "others_cpu": 0.0, "syncing": True}, True, True)   # only once
        self.assertEqual(lifted, [None])
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)   # mining: the limit comes back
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
        self.assertEqual(th.level, 90)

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
    def test_verification_gets_four_cpus(self):
        level, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "awaiting_validated_parent_state", "ncpu": 12}, {"others_ema": 5.0}, time.time())
        self.assertEqual(level, 36)
        self.assertIn("verify_boost", reasons)

    def test_no_boost_when_other_programs_are_busy(self):
        _, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "preparing", "ncpu": 12}, {"others_ema": 30.0}, time.time())
        self.assertNotIn("verify_boost", reasons)

    def test_boost_while_user_active_stays_near_cap(self):
        level, _, reasons, _ = decide(tc(profile="smart"), {"idle_s": 1, "phase": "preparing", "ncpu": 4}, {"others_ema": 0.0}, time.time())
        self.assertIn("verify_boost", reasons)
        self.assertLessEqual(level, 50)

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
        self.assertFalse(t["verify_boost"])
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
