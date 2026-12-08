import time
import unittest

from siwdash.config import DEFAULTS
from siwdash.throttle import decide, schedule_profile


def tc(**kw):
    d = dict(DEFAULTS["throttle"])
    d.update(kw)
    return d


class DecideTests(unittest.TestCase):
    def test_eco_budget(self):
        level, pause, reasons, prof = decide(tc(), {}, {"others_ema": 15.0}, time.time())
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
        level, pause, reasons, _ = decide(tc(), {}, {"others_ema": 45.0}, time.time())
        self.assertIsNone(pause)
        self.assertEqual(level, 15)
        self.assertIn("others_busy", reasons)

    def test_public_defaults_ignore_gpu_gpu_temp_and_ram(self):
        # the "GPU busy = gaming" false alarm: an idle PC with a busy-looking GPU keeps mining
        m = {"gpu": 99, "gpu_temp": 90, "mem_avail_bytes": 1 * 1024 ** 3, "cpu_temp": 70}
        level, pause, reasons, _ = self.decide_n(tc(), m, {"others_ema": 5.0}, 10)
        self.assertIsNone(pause)
        self.assertEqual(level, 50)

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
        level, pause, _, _ = decide(tc(), {"gpu": None, "cpu_temp": None, "mem_avail_bytes": None}, {"others_ema": None}, time.time())
        self.assertEqual((level, pause), (55, None))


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


if __name__ == "__main__":
    unittest.main()
