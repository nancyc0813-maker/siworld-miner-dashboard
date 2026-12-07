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

    def test_heavy_apps_pause(self):
        _, pause, reasons, _ = decide(tc(), {}, {"others_ema": 45.0}, time.time())
        self.assertEqual(pause, "pause")
        self.assertIn("heavy_apps", reasons)

    def test_no_budget_pause(self):
        _, pause, reasons, _ = decide(tc(heavy_app_percent=90), {}, {"others_ema": 50.0}, time.time())
        self.assertEqual(reasons, ["no_budget"])

    def test_gpu_temp_ram(self):
        m = {"gpu": 80, "cpu_temp": 90, "mem_avail_bytes": 1 * 1024 ** 3}
        _, pause, reasons, _ = decide(tc(), m, {"others_ema": 5.0}, time.time())
        self.assertEqual(pause, "pause")
        self.assertEqual(set(reasons), {"gpu_busy", "cpu_hot", "ram_low"})

    def test_idle_only(self):
        _, pause, reasons, _ = decide(tc(idle_only=True, idle_minutes=5), {"idle_s": 30}, {"others_ema": 5.0}, time.time())
        self.assertIn("user_active", reasons)
        level, pause, _, _ = decide(tc(idle_only=True, idle_minutes=5), {"idle_s": 600}, {"others_ema": 5.0}, time.time())
        self.assertIsNone(pause)
        _, pause, reasons, _ = decide(tc(idle_only=True), {"idle_s": None}, {"others_ema": 5.0}, time.time())
        self.assertIn("idle_unknown", reasons)

    def test_unknown_metrics_do_not_pause(self):
        level, pause, _, _ = decide(tc(), {"gpu": None, "cpu_temp": None, "mem_avail_bytes": None}, {"others_ema": None}, time.time())
        self.assertEqual((level, pause), (55, None))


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
