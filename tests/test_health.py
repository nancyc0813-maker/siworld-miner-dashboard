import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from siwdash.collector import Collector  # noqa: E402


class KV:
    def __init__(self):
        self.d = {}

    def kv_get(self, k, default=None):
        return self.d.get(k, default)

    def kv_set(self, k, v):
        self.d[k] = v


class Health(unittest.TestCase):
    def mk(self):
        c = Collector.__new__(Collector)
        c.store = KV()
        return c

    def test_stuck_at_zero_alerts_after_30_minutes(self):
        c = self.mk()
        st = {"running": True, "threads": 14, "hardware": {"recommended_threads": 14}}
        h = c.health_view(st, 0, 836)
        self.assertFalse(h["stuck_h0"]["alert"])
        c.store.d["h0_since"] = int(time.time()) - 31 * 60
        self.assertTrue(c.health_view(st, 0, 836)["stuck_h0"]["alert"])
        self.assertNotIn("stuck_h0", c.health_view(st, 12, 836))   # syncing again: cleared
        self.assertEqual(c.store.d["h0_since"], 0)

    def test_threads_far_below_recommendation(self):
        c = self.mk()
        h = c.health_view({"running": True, "threads": 1, "hardware": {"recommended_threads": 14}}, 800, 836)
        self.assertEqual(h["threads_low"], {"threads": 1, "recommended": 14})
        self.assertNotIn("threads_low", c.health_view({"running": True, "threads": 6, "hardware": {"recommended_threads": 10}}, 800, 836))


if __name__ == "__main__":
    unittest.main()
