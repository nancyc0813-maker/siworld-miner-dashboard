"""After an update the dashboard tells the user what changed and what to do, once per version."""
import os
import re
import unittest

from siwdash import __version__, whatsnew

WEB = os.path.join(os.path.dirname(__file__), "..", "siwdash", "web")


class WhatsNewTests(unittest.TestCase):
    def test_running_version_has_a_note_in_every_language(self):
        notes = dict(whatsnew.NOTES)
        self.assertIn(__version__, notes, "add an entry to siwdash/whatsnew.py for every release")
        for v, n in whatsnew.NOTES:
            for lang in ("zh", "zh-CN", "en"):
                self.assertTrue(n[lang]["changes"], (v, lang))
                self.assertTrue(n[lang]["todo"], (v, lang))   # "nothing to do" must be said, not left blank

    def test_unseen_lists_every_newer_release_once(self):
        self.assertEqual([e["version"] for e in whatsnew.unseen(None, "1.1.3")], ["1.1.2", "1.1.3"])
        self.assertEqual([e["version"] for e in whatsnew.unseen("1.1.2", "1.1.3")], ["1.1.3"])
        self.assertEqual(whatsnew.unseen("1.1.3", "1.1.3"), [])
        self.assertEqual([e["version"] for e in whatsnew.unseen(None, "1.1.2")], ["1.1.2"])

    def test_history_has_every_release_up_to_now(self):
        self.assertEqual([e["version"] for e in whatsnew.history("1.1.3")], ["1.1.2", "1.1.3"])

    def test_go_targets_are_known(self):
        for v, n in whatsnew.NOTES:
            self.assertIn(n.get("go"), (None, "huge_pages", "throttle"), v)
        app = open(os.path.join(os.path.dirname(__file__), "..", "siwdash", "web", "app.js"), encoding="utf-8").read()
        for target in ("huge_pages", "throttle"):
            self.assertIn("where === '%s'" % target, app)

    def test_dashboard_shows_it_and_records_it(self):
        with open(os.path.join(WEB, "app.js"), encoding="utf-8") as f:
            app = f.read()
        with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="whatsnew"', html)
        self.assertIn("openWn(b.whatsnew)", app)
        self.assertIn("/api/whatsnew/seen", app)
        with open(os.path.join(WEB, "i18n.js"), encoding="utf-8") as f:
            i18n = f.read()
        for k in ("wn_title", "wn_changes", "wn_todo", "wn_ok", "wn_go", "wn_history"):
            self.assertEqual(len(re.findall(r'(?:^|[\s{,])%s:"' % k, i18n)), 3, k)


if __name__ == "__main__":
    unittest.main()


class HistoryOrderTests(unittest.TestCase):
    def test_history_is_in_version_order(self):
        from siwdash import whatsnew as W
        vs = [e["version"] for e in W.history("9.9.9")]
        self.assertEqual(vs, sorted(vs, key=W._vt))
