import os
import tempfile
import unittest

from siwdash import wallet


class HashedNames(unittest.TestCase):
    def test_base_name(self):
        h = "17cef5a2527ef0f53296df70461a64f1f400d957b4f2f1b3f34e4c25076e9619"
        self.assertEqual(wallet.base_name("assets/wallet-bundle.%s.js" % h), "assets/wallet-bundle.js")
        self.assertEqual(wallet.base_name("assets/wallet-bundle.js"), "assets/wallet-bundle.js")
        self.assertEqual(wallet.base_name("assets/siworld-icon.svg"), "assets/siworld-icon.svg")

    def test_skip_hashed_online_engine(self):
        html = '<script src="assets/wallet-bundle.%s.js"></script>' % ("a" * 64)
        bundle = '"assets/wallet-engine.%s.js" "assets/wallet-online-engine.%s.js"' % ("b" * 64, "c" * 64)
        got = wallet.discover(html, bundle)
        self.assertIn("assets/wallet-engine.%s.js" % ("b" * 64), got)
        self.assertFalse(any("online-engine" in p for p in got))

    def test_available_with_hashed_bundle(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "assets"))
        open(os.path.join(d, "wallet.html"), "w").close()
        self.assertFalse(wallet.available(d))
        open(os.path.join(d, "assets", "wallet-bundle.%s.js" % ("d" * 64)), "w").close()
        self.assertTrue(wallet.available(d))


if __name__ == "__main__":
    unittest.main()
