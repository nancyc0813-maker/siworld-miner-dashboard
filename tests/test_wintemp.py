import json
import os
import tempfile
import time
import unittest
from unittest import mock

from siwdash import wintemp, winmetrics


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        p = mock.patch.object(wintemp, "_programdata", return_value=self.d)
        p.start(); self.addCleanup(p.stop)

    def test_not_installed(self):
        s = wintemp.status()
        self.assertFalse(s["installed"]); self.assertIsNone(s["temp"])

    def test_reading(self):
        now = time.time()
        with open(os.path.join(self.d, "cpu-temp.json"), "w", encoding="utf-8-sig") as f:
            json.dump({"ts": int((now - 4) * 1000), "temp": 61.5, "sensor": "CPU Package"}, f)
        s = wintemp.status(now)
        self.assertTrue(s["installed"]); self.assertEqual(s["temp"], 61.5); self.assertEqual(s["age_s"], 4)

    def test_broken_file_is_not_installed(self):
        open(os.path.join(self.d, "cpu-temp.json"), "w").write("{")
        self.assertFalse(wintemp.status()["installed"])


class StartTests(unittest.TestCase):
    def tearDown(self):
        wintemp._job.update(state=None, action=None, started=None, error=None)

    def test_rejects_unknown_action(self):
        self.assertEqual(wintemp.start("format-c")[0], False)

    def test_windows_only(self):
        with mock.patch.object(wintemp, "is_wsl", return_value=False):
            self.assertEqual(wintemp.start("install"), (False, "Windows only"))

    def _run(self, rc, setup):
        with mock.patch.object(wintemp, "is_wsl", return_value=True), \
             mock.patch.object(wintemp, "find_powershell", return_value="/x/powershell.exe"), \
             mock.patch.object(wintemp.uuid, "uuid4", return_value=mock.Mock(hex="RID")), \
             mock.patch.object(wintemp, "_run_elevated", return_value=rc), \
             mock.patch.object(wintemp, "_read", side_effect=lambda n: setup if n == "temp-setup.json" else None):
            self.assertTrue(wintemp.start("install")[0])
            for _ in range(100):
                if wintemp._job["state"] != "running":
                    break
                time.sleep(0.02)
        return dict(wintemp._job)

    def now_ms(self):
        return int(time.time() * 1000)

    def test_declined(self):
        self.assertEqual(self._run(1223, None)["state"], "declined")

    def test_setup_that_did_not_run_is_a_failure_not_a_no(self):
        j = self._run(1, None)
        self.assertEqual((j["state"], j["code"]), ("failed", "not_run"))

    def test_done(self):
        self.assertEqual(self._run(0, {"ok": True, "action": "install", "run": "RID"})["state"], "done")

    def test_old_result_file_is_not_this_runs_result(self):
        j = self._run(1, {"ok": True, "action": "install", "run": "an-earlier-run"})
        self.assertEqual((j["state"], j["code"]), ("failed", "not_run"))

    def test_blocked(self):
        j = self._run(1, {"ok": False, "action": "install", "step": "pawnio", "msg": "BLOCKED: driver not running",
                          "run": "RID"})
        self.assertEqual((j["state"], j["code"]), ("failed", "blocked"))

    def test_reboot_needed(self):
        j = self._run(1, {"ok": False, "action": "install", "step": "pawnio", "run": "RID",
                          "msg": "REBOOT: PawnIO is being removed; restart Windows, then try again"})
        self.assertEqual(j["code"], "reboot_needed")

    def test_one_at_a_time(self):
        wintemp._job["state"] = "running"
        with mock.patch.object(wintemp, "is_wsl", return_value=True), \
             mock.patch.object(wintemp, "find_powershell", return_value="/x"):
            self.assertEqual(wintemp.start("remove"), (False, "already running"))


class SamplerTests(unittest.TestCase):
    def test_sampler_reads_component_first_and_only_fresh(self):
        ps = winmetrics.PS_LOOP
        i = ps.find("cpu-temp.json")
        self.assertGreater(i, 0)
        self.assertLess(i, ps.find("[SiwTemp]::Hwinfo()"))
        self.assertIn("-lt 20000", ps)
        self.assertIn("'siwtemp'", ps)

    def test_scripts_ship(self):
        d = os.path.dirname(wintemp.__file__)
        for n in ("setup.ps1", "reader.ps1"):
            self.assertTrue(os.path.isfile(os.path.join(d, n)))
        s = open(os.path.join(d, "setup.ps1"), encoding="utf-8-sig").read()
        self.assertIn("1060", s)                    # PawnIO counts as ours only when it did not exist
        self.assertIn("Remove-Item -Force $status", s)
        self.assertIn("/setowner", s)
        self.assertIn("$RunId", s)
        self.assertIn("1F519A22", s.upper())  # PawnIO pinned hash
        self.assertIn("086D9F1B", s.upper())  # LibreHardwareMonitor pinned hash


if __name__ == "__main__":
    unittest.main()


class ReportTests(unittest.TestCase):
    def test_report_field(self):
        from siwdash import report
        self.assertIsNone(report._tc(None))
        self.assertIsNone(report._tc({"available": False}))
        r = report._tc({"available": True, "installed": False, "temp": None,
                        "job": {"state": "failed", "code": "step_reader",
                                "error": "reader: Cannot find path 'C:\\Users\\Nancy\\AppData\\Local\\Temp\\x'"}})
        self.assertEqual((r["job"], r["code"]), ("failed", "step_reader"))
        self.assertNotIn("Nancy", json.dumps(r))      # no Windows paths / user names in the anonymous report
