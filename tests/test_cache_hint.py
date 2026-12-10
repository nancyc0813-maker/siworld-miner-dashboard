"""1.1.4: suggest fewer threads when they exceed what the L3 cache can hold (RandomX: ~2 MiB per thread)."""
import unittest
from unittest import mock

from siwdash import collector


class CacheHintTests(unittest.TestCase):
    def view(self, threads, l3_kib):
        c = collector.Collector.__new__(collector.Collector)
        store = {}
        c.store = mock.Mock(kv_get=lambda k: store.get(k), kv_set=lambda k, v: store.__setitem__(k, v))
        with mock.patch.object(collector, "l3_cache_kib", return_value=l3_kib):
            return c.health_view({"running": True, "threads": threads, "phase": "mining", "hardware": {}}, 100, 100)

    def test_laptop_14_threads_on_24_mib_suggests_12(self):
        self.assertEqual(self.view(14, 24 * 1024)["threads_over_cache"], {"threads": 14, "fit": 12, "l3_mib": 24})

    def test_failure_control_fits_in_cache_no_hint(self):
        self.assertNotIn("threads_over_cache", self.view(6, 12 * 1024))   # Nancy's i7-8700: 12 MiB, 6 threads

    def test_unknown_cache_no_hint(self):
        self.assertNotIn("threads_over_cache", self.view(14, None))
