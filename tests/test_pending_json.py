"""tests/windows/pending_json.py (used by the Windows CI job to drive update-guard.ps1) writes the same bytes as the
app's rollout::pending_json. Both are compared with tests/fixtures/pending-nonascii.json (the Rust side in
rollout.rs: pending_json_matches_the_ci_fixture)."""
import importlib.util
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("pending_json", os.path.join(ROOT, "tests", "windows", "pending_json.py"))
pj = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pj)

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "pending-nonascii.json")
ARGS = ("v2.0.4", "C:\\測試 用戶\\AppData\\Local\\Temp\\SIWORLD-Miner_2.0.4_x64-setup.exe", "AB" * 32, "2.0.3",
        "C:\\測試 用戶\\AppData\\Local\\SIWORLD Miner\\update\\prev-\U0002000b.exe", "cd" * 32,
        "C:\\測試 用戶\\AppData\\Local\\SIWORLD 礦機\\SIWORLD-Miner.exe")


class PendingJsonTests(unittest.TestCase):
    def test_same_bytes_as_the_rust_fixture(self):
        want = open(FIXTURE, "rb").read().decode("ascii").rstrip("\n")
        self.assertEqual(pj.pending_json(*ARGS), want)

    def test_rust_test_uses_the_same_fixture_and_inputs(self):
        ro = open(os.path.join(ROOT, "desktop", "src-tauri", "src", "rollout.rs"), encoding="utf-8").read()
        t = ro[ro.index("fn pending_json_matches_the_ci_fixture"):]
        self.assertIn('include_str!("../../../tests/fixtures/pending-nonascii.json")', t)
        for a in ARGS:
            if a.startswith("C:"):
                self.assertIn(json.dumps(a, ensure_ascii=False)[1:-1].replace("\U0002000b", "𠀋"), t)

    def test_pure_ascii_and_reads_back(self):
        t = pj.pending_json(*ARGS)
        self.assertTrue(t.isascii())
        self.assertIn("\\ud840\\udc0b", t)
        v = json.loads(t)
        self.assertEqual(v["app_exe"], ARGS[6])
        self.assertEqual(v["window_s"], pj.HEALTH_WINDOW_S)
        self.assertEqual(json.loads(pj.pending_json(*ARGS, window_s=60))["window_s"], 60)

    def test_constants_come_from_rollout_rs(self):
        self.assertEqual((pj.HEALTH_WINDOW_S, pj.HEALTH_MAX_STARTS), (900, 3))


if __name__ == "__main__":
    unittest.main()
