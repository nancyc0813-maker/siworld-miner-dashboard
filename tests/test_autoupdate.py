import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from siwdash.autoupdate import installed_version, latest_published, newer  # noqa: E402

PAGE = ('<a href="/downloads/linux-miner-0.1.1/siworld-miner-0.1.1-linux-x86_64_v3.tar.gz">'
        '<a href="/downloads/linux-miner-0.1.1/siworld-miner-0.1.1-linux-x86_64_baseline.tar.gz">'
        '<a href="/downloads/siworld-miner-0.1.0-linux-x86_64.tar.gz">'
        '<a href="/downloads/linux-miner-0.1.1/siworld-miner-0.1.1-linux-aarch64.tar.gz">')


class AutoUpdate(unittest.TestCase):
    def test_reads_the_official_page(self):
        self.assertEqual(latest_published(PAGE, "x86_64", "v3"), "0.1.1")
        self.assertEqual(latest_published(PAGE, "x86_64", "baseline"), "0.1.1")
        # a newer v3-only build must not look new to a baseline machine (install.sh would not install it)
        page = PAGE + '<a href="/downloads/linux-miner-0.1.2/siworld-miner-0.1.2-linux-x86_64_v3.tar.gz">'
        self.assertEqual(latest_published(page, "x86_64", "baseline"), "0.1.1")
        self.assertEqual(latest_published(page, "x86_64", "v3"), "0.1.2")
        self.assertEqual(latest_published(PAGE, "aarch64"), "0.1.1")
        self.assertIsNone(latest_published("<html></html>", "x86_64"))

    def test_versions(self):
        self.assertEqual(installed_version("siworld-miner 0.1.1 (r3-49121b9e)"), "0.1.1")
        self.assertTrue(newer("0.1.10", "0.1.9"))
        self.assertFalse(newer("0.1.1", "0.1.1"))
        self.assertFalse(newer(None, "0.1.1"))
        self.assertFalse(newer("0.1.1", None))


if __name__ == "__main__":
    unittest.main()
