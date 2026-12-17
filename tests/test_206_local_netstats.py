"""2.0.6: network numbers keep working when siworld.io is down (local node estimate + last good reading kept)."""
import time
import unittest

from siwdash import localstats


def chain(n, work=6_000_000, dt=300, h0=3200, w0=23_000_000_000, t0=1_797_490_000_000):
    s = []
    for i in range(n):
        localstats.add_sample(s, h0 + i, w0 + i * work, t0 + i * dt * 1000)
    return s


class LocalStats(unittest.TestCase):
    def test_estimate_matches_work_and_time(self):
        st = localstats.estimate(chain(10), interval=300)
        self.assertAlmostEqual(st["expected_hashes_per_block"], 6_000_000)
        self.assertAlmostEqual(st["average_block_seconds"], 300)
        self.assertAlmostEqual(st["network_hashrate"], 20_000)
        self.assertEqual(st["source"], "local")

    def test_too_few_blocks_gives_none(self):
        self.assertIsNone(localstats.estimate(chain(3)))      # 2 blocks apart < MIN_BLOCKS
        self.assertIsNotNone(localstats.estimate(chain(4)))   # 3 blocks apart

    def test_failure_control_wrong_work_changes_result(self):
        # the estimate must follow the data: double work per block -> double expected hashes
        a = localstats.estimate(chain(10, work=6_000_000))["expected_hashes_per_block"]
        b = localstats.estimate(chain(10, work=12_000_000))["expected_hashes_per_block"]
        self.assertAlmostEqual(b / a, 2.0)

    def test_window_is_capped(self):
        s = chain(60, work=1_000_000)
        for i in range(60, 70):   # difficulty doubled for the last 10 blocks
            localstats.add_sample(s, 3200 + i, s[-1][1] + 2_000_000, s[-1][2] + 300_000)
        st = localstats.estimate(s)
        self.assertLessEqual(st["window_blocks"], localstats.MAX_BLOCKS)

    def test_block_event_times_preferred(self):
        s = chain(10, dt=300)
        bt = {3200: 1_000_000, 3209: 1_000_000 + 9 * 200_000}
        self.assertAlmostEqual(localstats.estimate(s, bt)["average_block_seconds"], 200)

    def test_same_height_not_added_and_reorg_resets(self):
        s = chain(5)
        self.assertFalse(localstats.add_sample(s, 3204, s[-1][1], 1))
        self.assertTrue(localstats.add_sample(s, 3100, 1000, 1))
        self.assertEqual(len(s), 1)

    def test_bad_values_ignored(self):
        s = []
        self.assertFalse(localstats.add_sample(s, None, 5, 1))
        self.assertFalse(localstats.add_sample(s, 10, 0, 1))
        self.assertEqual(s, [])


class FakeStore:
    def __init__(self):
        self.kv = {}

    def kv_get(self, k, default=None):
        return self.kv.get(k, default)

    def kv_set(self, k, v):
        self.kv[k] = v


class CollectorChoice(unittest.TestCase):
    def make(self, public):
        from siwdash.collector import Collector
        c = Collector.__new__(Collector)
        c.store = FakeStore()
        c.public = public
        c.work_samples = chain(10)
        c.local_blocks = []

        class M:
            demo = False
        c.miner = M()
        return c

    def test_down_site_uses_local(self):
        c = self.make({"stats": None, "blocks": [], "error": "HTTPError: 503", "fetched": None})
        stats, src = c._network_stats({"height": 3210, "cumulative_work": c.work_samples[-1][1] + 6_000_000, "updated_unix_ms": 1})
        self.assertEqual(src, "local")
        self.assertAlmostEqual(stats["expected_hashes_per_block"], 6_000_000)
        self.assertIn("work_samples", c.store.kv)

    def test_fresh_site_wins(self):
        c = self.make({"stats": {"expected_hashes_per_block": 9}, "blocks": [], "error": None, "fetched": time.time()})
        stats, src = c._network_stats({})
        self.assertEqual((src, stats["expected_hashes_per_block"]), ("siworld", 9))

    def test_old_site_reading_gives_way_to_local(self):
        c = self.make({"stats": {"expected_hashes_per_block": 9, "holder_pool_atoms": 5}, "blocks": [], "error": "x",
                       "fetched": time.time() - 3600})
        stats, src = c._network_stats({})
        self.assertEqual(src, "local")
        self.assertEqual(stats["holder_pool_atoms"], 5)

    def test_nothing_known(self):
        c = self.make({"stats": None, "blocks": [], "error": "x", "fetched": None})
        c.work_samples = []
        self.assertEqual(c._network_stats({}), ({}, None))


if __name__ == "__main__":
    unittest.main()
