"""The huge-pages option is reachable from the panel, shows whether it took effect, and never restarts by itself."""
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
WEB = os.path.join(ROOT, "siwdash", "web")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class HugePagesUiTests(unittest.TestCase):
    def setUp(self):
        self.html, self.app, self.i18n = _read("index.html"), _read("app.js"), _read("i18n.js")

    def test_switch_is_in_the_throttle_form(self):
        form = self.html[self.html.index('id="thForm"'):self.html.index('id="thSched"')]
        self.assertIn('data-k="huge_pages"', form)

    def test_memory_card_shows_huge_page_use(self):
        self.assertIn('id="hugeMem"', self.html)
        self.assertRegex(self.app, r"setText\('#hugeMem'.*huge_pages_bytes")

    def test_change_asks_before_restarting(self):
        # restart goes through control(), which always asks first (confirmBox); no direct /api/control call
        m = re.search(r"huge_pages[^\n]*\n?[^\n]*control\('service', 'restart', t\('huge_restart'\), t\('huge_restart_b'\)\)", self.app)
        self.assertIsNotNone(m, "a huge-pages change must offer the restart through control() (asks first)")

    def test_texts_exist_in_every_language(self):
        for key in ("f_huge", "huge_mem", "huge_restart", "huge_restart_b"):
            self.assertEqual(len(re.findall(r'(?:^|[\s{,])%s:"' % key, self.i18n)), 3, key)


if __name__ == "__main__":
    unittest.main()
