"""Desktop staged rollout helper and the update guard script (the Rust decision logic has its own tests)."""
import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
GUARD = os.path.join(ROOT, "desktop", "src-tauri", "src", "update-guard.ps1")

spec = importlib.util.spec_from_file_location("make_rollout", os.path.join(ROOT, "desktop", "make-rollout.py"))
mr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mr)

SUMS = "%s  SIWORLD-Miner_2.0.4_x64-setup.exe\n%s  SIWORLD-Miner_2.0.4_aarch64.dmg\n" % ("a" * 64, "b" * 64)


class MakeRolloutTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        with open(os.path.join(self.d, "SHA256SUMS"), "w") as f:
            f.write(SUMS)

    def sums(self):
        return open(os.path.join(self.d, "SHA256SUMS")).read()

    def test_rollout_is_bound_to_sha256sums(self):
        body = mr.make(self.d, "2.0.4", ["1A2B3C4D"], 1767225600)
        self.assertEqual(json.loads(body), {"version": "2.0.4", "only": ["1a2b3c4d"], "everyone_after": 1767225600})
        line = [l for l in self.sums().splitlines() if l.endswith("  ROLLOUT")]
        self.assertEqual(line, ["%s  ROLLOUT" % hashlib.sha256(open(os.path.join(self.d, "ROLLOUT"), "rb").read()).hexdigest()])
        # running again replaces the line instead of adding a second one
        mr.make(self.d, "2.0.4", ["1a2b3c4d", "ffffffff"])
        self.assertEqual(sum(1 for l in self.sums().splitlines() if "ROLLOUT" in l), 1)
        self.assertTrue(self.sums().startswith(SUMS))

    def test_everyone_removes_the_rollout(self):
        mr.make(self.d, "2.0.4", ["1a2b3c4d"])
        mr.make(self.d, everyone=True)
        self.assertEqual(self.sums(), SUMS)
        self.assertFalse(os.path.exists(os.path.join(self.d, "ROLLOUT")))

    def test_refuses_odd_input(self):
        for kw in ({"version": "2.0.5", "only": ["1a2b3c4d"]},        # no installer of that version
                   {"version": "2.0.4", "only": ["1a2b3c4"]},         # too short
                   {"version": "2.0.4", "only": ["../x"]},
                   {"version": "v2.0.4", "only": ["1a2b3c4d"]},
                   {"version": "2.0.4"}):                             # nobody and no time
            with self.assertRaises(ValueError, msg=kw):
                mr.make(self.d, **kw)
        self.assertEqual(self.sums(), SUMS)
        self.assertEqual(mr._utc_seconds("2026-01-01T00:00:00Z"), 1767225600)
        with self.assertRaises(ValueError):
            mr._utc_seconds("2026-01-01T00:00:00")


class UpdateGuardScriptTests(unittest.TestCase):
    """The guard runs on Windows only; these check its safety rules as text."""

    def setUp(self):
        self.s = open(GUARD, encoding="utf-8").read()

    def test_ascii_only_for_windows_powershell(self):
        # Windows PowerShell 5.1 reads a .ps1 without BOM in the ANSI code page
        self.assertTrue(all(ord(c) < 128 for c in self.s))

    def test_previous_installer_runs_only_after_its_sha256_matches(self):
        check = self.s.index("Get-FileHash -Algorithm SHA256 -LiteralPath $prev")
        refuse = self.s.index("$got -ne $want")
        run = self.s.index("Start-Process -FilePath $prev")
        self.assertLess(check, refuse)
        self.assertLess(refuse, run)
        self.assertEqual(len(re.findall(r"Start-Process -FilePath \$prev", self.s)), 1)

    def test_new_installer_runs_only_after_its_sha256_matches(self):
        check = self.s.index("Get-FileHash -Algorithm SHA256 -LiteralPath $newInst")
        refuse = self.s.index("$gotNew -ne ([string]$p.new_sha256)")
        run = self.s.index("Start-Process -FilePath $newInst")
        self.assertLess(check, refuse)
        self.assertLess(refuse, run)

    def test_bad_mark_and_single_rollback(self):
        bad = self.s.index("Add-Utf8 $Bad $newVersion")
        finish = self.s.index("Finish   # before the rollback")
        self.assertLess(bad, finish)
        self.assertLess(finish, self.s.index("Start-Process -FilePath $prev"))
        # the new version must write ITS version after the guard started
        self.assertIn("$h.LastWriteTime -ge $start", self.s)
        self.assertIn("$v -eq $newVersion", self.s)

    def test_runonce_is_armed_after_the_installer(self):
        install = self.s.index("-ArgumentList '/S' -Wait -PassThru")
        self.assertLess(install, self.s.index("    Arm\n"))
        self.assertIn("Remove-ItemProperty -Path $RunOnce -Name $RunOnceName", self.s)

    def test_text_files_are_read_and_written_as_utf8(self):
        # Windows PowerShell 5.1 reads BOM-less files in the ANSI code page: every read names UTF8
        reads = re.findall(r"Get-Content[^\n|)]*", self.s)
        self.assertGreaterEqual(len(reads), 3)
        for r in reads:
            self.assertIn("-Encoding UTF8", r)
        # writes only through Add-Utf8 (UTF-8 without BOM), never the cmdlets' ANSI / BOM defaults
        for cmd in ("Add-Content", "Set-Content", "Out-File"):
            self.assertNotIn(cmd, self.s)
        self.assertIn("New-Object System.Text.UTF8Encoding($false)", self.s)
        self.assertIn("Add-Utf8 $Log", self.s)
        # the app writes pending.json as pure ASCII (\u escapes)
        ro = open(os.path.join(ROOT, "desktop", "src-tauri", "src", "rollout.rs"), encoding="utf-8").read()
        self.assertIn(".map(|j| ascii_json(&j))", ro)

    def test_start_window_counts_awake_time_only(self):
        loop = self.s[self.s.index("$step = 10"):self.s.index("if ($ok) {")]
        self.assertIn("while ($awake -lt ($window + $extra))", loop)
        self.assertNotIn("$deadline", self.s)
        # a step far longer than it should be (PC slept) counts as one step and extends the window
        self.assertIn("if ($gap -gt ($step + 60) -or $gap -lt 0)", loop)
        self.assertIn("$awake += $step", loop)
        self.assertIn("$extra += 300 - $left", loop)
        self.assertIn("$extra -lt $window", loop)            # bounded
        # one last look at the mark before anything is marked bad
        last = self.s.index("if (-not $ok -and (Test-Healthy)) { $ok = $true }")
        self.assertLess(last, self.s.index("Add-Utf8 $Bad"))

    def test_lib_writes_what_the_guard_reads(self):
        lib = open(os.path.join(ROOT, "desktop", "src-tauri", "src", "lib.rs"), encoding="utf-8").read()
        ro = open(os.path.join(ROOT, "desktop", "src-tauri", "src", "rollout.rs"), encoding="utf-8").read()
        for name in ("health.txt", "bad-versions.txt", "pending.json"):
            self.assertIn(name, lib)
            self.assertIn(name, self.s)
        for key in ("new_version", "new_installer", "new_sha256", "prev_version", "prev_installer", "prev_sha256", "app_exe", "window_s", "max_starts"):
            self.assertIn('"%s"' % key, ro)
            self.assertIn("$p.%s" % key, self.s)


if __name__ == "__main__":
    unittest.main()
