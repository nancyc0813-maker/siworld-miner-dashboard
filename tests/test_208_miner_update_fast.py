"""2.0.8 patch 1 (owner 2026-12-23: "why don't you sync?"): an official miner release must reach every PC within
minutes, not within the hour."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from siwdash import autoupdate


class MinerUpdateIsFast(unittest.TestCase):
    def test_checks_the_official_page_every_five_minutes(self):
        self.assertLessEqual(autoupdate.INTERVAL_S, 300)
        self.assertLessEqual(autoupdate.FIRST_CHECK_S, 120)


if __name__ == "__main__":
    unittest.main()
