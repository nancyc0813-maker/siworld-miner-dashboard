"""Update log: update lines of the desktop app log plus the dashboard's own update events, newest first."""
import unittest

from siwdash import __version__, updatelog

APP_LOG = """2026-12-09 10:10:29 diagnosis: mining (ram Some(63.9) wsl Some(31.3) conns Some(1) height Some(871)/Some(871))
2026-12-09 16:11:29 auto update: 1.1.1 -> v1.1.2
2026-12-09 16:11:32 update: installer started, exiting
2026-12-09 16:11:36 update installer exit 0
2026-12-09 16:11:37 app 1.1.2 start (background=false, resume=false)
2026-12-09 16:11:39 dashboard refresh exit 1:
2026-12-09 16:11:39 \x1b[31m[siworld] ERROR: cannot reach https://siworld.io (network or TLS).\x1b[0m
2026-12-09 16:11:39 dashboard refresh failed (retried next start): ERROR: cannot reach https://siworld.io
2026-12-09 16:13:39 diagnosis: mining (ram Some(63.9))
"""


class Store:
    def events(self, n):
        return [{"kind": "dashboard_update", "ts": 1796800000000, "severity": "success", "data": {"from": "1.1.1", "to": "1.1.3"}},
                {"kind": "block_found", "ts": 1796800000001, "data": {}}]


class UpdateLogTests(unittest.TestCase):
    def test_keeps_only_update_lines_newest_first_with_results(self):
        entries, app_ver = updatelog.parse_app_log(APP_LOG)
        self.assertEqual(app_ver, "1.1.2")
        texts = [e["text"] for e in entries]
        self.assertTrue(all("diagnosis" not in t for t in texts))
        self.assertEqual(texts[0], "dashboard refresh failed (retried next start): ERROR: cannot reach https://siworld.io")
        self.assertFalse(entries[0]["ok"])
        self.assertIn("auto update: 1.1.1 -> v1.1.2", texts)
        self.assertTrue(next(e for e in entries if e["text"].startswith("update installer exit 0"))["ok"])

    def test_view_merges_dashboard_events_and_versions(self):
        v = updatelog.view(Store(), {"installed": None}, app_log_text=APP_LOG, miner_version_line="siworld-miner 0.1.1")
        self.assertEqual((v["app"], v["dashboard"], v["miner"]), ("1.1.2", __version__, "0.1.1"))
        self.assertTrue(any(e["text"] == "dashboard 1.1.1 -> 1.1.3" for e in v["entries"]))
        self.assertFalse(any("block" in e["text"] for e in v["entries"]))
        self.assertTrue(v["notes"])

    def test_no_app_log_is_said_plainly(self):
        v = updatelog.view(Store(), None, app_log_text="")
        self.assertFalse(v["app_log_found"])
        self.assertIsNone(v["app"])


if __name__ == "__main__":
    unittest.main()
