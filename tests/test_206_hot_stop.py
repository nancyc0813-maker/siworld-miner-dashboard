"""2.0.5 patch 2: an overheat pause stops the miner (no tiny quota the official watchdog restarts)."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_throttle as _tt  # noqa: E402
from siwdash import throttle as T  # noqa: E402

HOT = {"idle_s": 300, "others_cpu": 0.0, "cpu_temp": 99.0}
COOL = {"idle_s": 300, "others_cpu": 0.0, "cpu_temp": 50.0}


def make(**kw):
    th = _tt.SmartTickTests.make(_tt.SmartTickTests(), **kw)
    th.mechanism, th.dry = "cgroup", False
    th.cfg["service"] = "siworld-miner.service"
    return th


def run_ticks(th, m, n):
    """The unit is inactive while the throttle has it stopped (what systemctl stop really does)."""
    for _ in range(n):
        th.last_change = 0
        up = not th.stopped_by_throttle
        th.tick(dict(m), up, up, 6)


class HotStops(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.p = mock.patch.object(T, "_run", side_effect=lambda argv, timeout=20: (self.calls.append(list(argv)), (0, ""))[1])
        self.p.start()
        self.q = mock.patch.object(T.Throttle, "_set_quota", lambda self, lvl: (True, "quota %s" % lvl))
        self.q.start()

    def tearDown(self):
        self.p.stop()
        self.q.stop()

    def stops(self):
        return [c for c in self.calls if "stop" in c]

    def test_overheat_pause_stops_the_miner(self):
        th = make(max_temp_c=95)
        run_ticks(th, HOT, 60)
        self.assertTrue(th.paused)
        self.assertTrue(th.stopped_by_throttle)
        self.assertEqual(len(self.stops()), 1, self.calls)

    def test_failure_control_other_pause_reason_keeps_the_quota(self):
        th = make(max_temp_c=95)
        th._pause(["ram_low"])
        self.assertTrue(th.paused)
        self.assertFalse(th.stopped_by_throttle)
        self.assertEqual(self.stops(), [])

    def test_cooled_down_starts_it_again(self):
        th = make(max_temp_c=95)
        run_ticks(th, HOT, 60)
        self.assertTrue(th.stopped_by_throttle)
        th.may_start = lambda: True
        th.cfg["throttle"]["resume_after_s"] = 0
        run_ticks(th, COOL, 400)
        self.assertTrue(any("start" in c for c in self.calls), self.calls)
        self.assertFalse(th.paused)

    def test_old_quota_pause_turns_into_a_stop(self):
        th = make(max_temp_c=95)
        run_ticks(th, HOT, 60)
        th.stopped_by_throttle = False          # as left by the old version (tiny quota, miner still up)
        self.calls.clear()
        run_ticks(th, HOT, 5)
        self.assertEqual(len(self.stops()), 1, self.calls)
        self.assertTrue(th.stopped_by_throttle)

    def test_user_stop_still_wins_after_cooling(self):
        th = make(max_temp_c=95)
        run_ticks(th, HOT, 60)
        th.may_start = lambda: False
        th.cfg["throttle"]["resume_after_s"] = 0
        run_ticks(th, COOL, 400)
        self.assertFalse(any("start" in c for c in self.calls), self.calls)


if __name__ == "__main__":
    unittest.main()
