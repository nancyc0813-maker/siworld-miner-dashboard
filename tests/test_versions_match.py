"""The dashboard packed into the app must have the app's version, or the app would keep forcing a refresh."""
import json
import os
import re
import unittest

from siwdash import __version__

ROOT = os.path.join(os.path.dirname(__file__), "..")


class VersionsMatchTests(unittest.TestCase):
    def test_dashboard_app_and_cargo_versions_are_the_same(self):
        with open(os.path.join(ROOT, "desktop", "src-tauri", "tauri.conf.json"), encoding="utf-8") as f:
            tauri = json.load(f)["version"]
        with open(os.path.join(ROOT, "desktop", "src-tauri", "Cargo.toml"), encoding="utf-8") as f:
            cargo = re.search(r'^version = "([^"]+)"', f.read(), re.M).group(1)
        self.assertEqual({__version__, tauri, cargo}, {__version__})


if __name__ == "__main__":
    unittest.main()
