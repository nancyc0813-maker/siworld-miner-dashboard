"""Uninstall leaves the PC clean (desktop app "移除" and Windows "Apps" uninstaller): mining stopped, the CPU temperature
component removed with the dashboard's own setup.ps1, .wslconfig given back. Text checks: the Rust/NSIS code only
builds and runs on Windows; the .wslconfig logic itself has Rust unit tests in desktop/src-tauri/src/wslcfg.rs."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAURI = os.path.join(ROOT, "desktop", "src-tauri")


def read(*p):
    return open(os.path.join(*p), encoding="utf-8-sig").read()


class UninstallTests(unittest.TestCase):
    def setUp(self):
        self.win = read(TAURI, "src", "win.rs")
        self.un = self.win[self.win.index("pub fn uninstall("):self.win.index("// ---------- CPU temperature")]

    def test_stops_mining_and_keepalive(self):
        self.assertIn("disable --now siworld-miner.service", self.un)
        self.assertIn("KEEPALIVE_SECS", self.un)
        # terminate / unregister only the distro this tool created, never a reused one of the user's
        for m in re.finditer(r'"--(terminate|unregister)", (\w+)', self.un):
            self.assertEqual(m.group(2), "NEW_DISTRO")

    def test_wsl_shutdown_only_when_no_other_distro_runs(self):
        i = self.un.index('"--shutdown"')
        self.assertLess(self.un.index('"--running"'), i)
        self.assertIn("running.iter().all(|d| d == NEW_DISTRO)", self.un[:i])

    def test_temperature_component_uses_the_dashboard_script(self):
        m = re.search(r'include_str!\("([^"]+)"\)', self.win[self.win.index("const TEMP_SETUP_PS1"):])
        path = os.path.normpath(os.path.join(TAURI, "src", m.group(1)))
        self.assertEqual(path, os.path.join(ROOT, "siwdash", "wintemp", "setup.ps1"))
        rm = self.win[self.win.index("fn remove_temperature"):]
        self.assertIn("-Verb RunAs", rm)
        self.assertIn("remove -RunId", rm)
        self.assertIn("exit 1223", rm)                       # a "No" is an answer, the uninstall goes on
        self.assertIn("remove-cpu-temperature.cmd", rm)      # and the user is told how to remove it later
        self.assertIn("remove_temperature(quiet)", self.un)
        # same task name as the script
        self.assertIn("'SIWORLD Miner CPU temperature'", read(ROOT, "siwdash", "wintemp", "setup.ps1"))
        self.assertIn('"SIWORLD Miner CPU temperature"', self.win)

    def test_pawnio_only_removed_when_this_tool_installed_it(self):
        s = read(ROOT, "siwdash", "wintemp", "setup.ps1")
        rm = s[s.index("if ($Action -eq 'remove')"):s.index("Done $true 'done' 'removed'")]
        self.assertLess(rm.index("pawnio-by-siworld"), rm.index("PawnIO\\uninstall.exe"))

    def test_wslconfig_given_back(self):
        self.assertIn("restore_wslconfig(installed)", self.un)
        # every place that writes .wslconfig records what it wrote
        for fn in ("fn force_wsl_memory", "fn merge_wslconfig"):
            body = self.win[self.win.index(fn):]
            body = body[:body.index("\n}\n")]
            self.assertIn("record_wslconfig(", body)

    def test_apps_uninstaller_runs_the_clean_up_but_not_on_upgrade(self):
        h = read(TAURI, "windows-hooks.nsh")
        pre = h[h.index("!macro NSIS_HOOK_PREUNINSTALL"):]
        pre = pre[:pre.index("!macroend")]
        i = pre.index("--uninstall")
        self.assertLess(pre.index("${If} $UpdateMode <> 1"), i)
        self.assertLess(pre.index("${AndIf} $EXEDIR != $INSTDIR"), i)
        post = h[h.index("!macro NSIS_HOOK_POSTINSTALL"):]
        self.assertNotIn("--uninstall", post[:post.index("!macroend")])
        lib = read(TAURI, "src", "lib.rs")
        run = lib[lib.index("pub fn run()"):]
        # handled before the single-instance plugin would hand it to an already running window
        self.assertLess(run.index('"--uninstall"'), run.index("tauri_plugin_single_instance"))
        self.assertIn("win::uninstall(false, quiet)", run)   # never deletes the miner's Linux / chain data

    def test_apps_uninstaller_removes_an_armed_update_check(self):
        # update-guard.ps1 arms HKCU RunOnce 'SIWORLD Miner Update Check'; a real uninstall must not leave it behind,
        # an upgrade must (the guard arms it again after the installer, see update-guard.ps1 "Arm")
        h = read(TAURI, "windows-hooks.nsh")
        pre = h[h.index("!macro NSIS_HOOK_PREUNINSTALL"):]
        pre = pre[:pre.index("!macroend")]
        name = read(TAURI, "src", "update-guard.ps1").split("$RunOnceName = '")[1].split("'")[0]
        i = pre.index('"%s"' % name)
        self.assertLess(pre.index("${AndIf} $EXEDIR != $INSTDIR"), i)
        self.assertIn("DeleteRegValue HKCU", pre[pre.rindex("\n", 0, i - 60):i])

    def test_silent_uninstall_shows_no_administrator_prompt(self):
        rm = self.win[self.win.index("fn remove_temperature"):]
        rm = rm[:rm.index("\n}\n")]
        # under --quiet the function returns before the RunAs prompt and leaves the .cmd
        self.assertLess(rm.index("if quiet {"), rm.index("-Verb RunAs"))
        q = rm[rm.index("if quiet {"):rm.index("-Verb RunAs")]
        self.assertIn("leave_temperature_remover()", q)
        self.assertIn("log(", q)
        lib = read(TAURI, "src", "lib.rs")
        run = lib[lib.index("pub fn run()"):]
        self.assertIn('let quiet = args.iter().any(|a| a == "--quiet");', run)

    def test_wslconfig_touched_marker(self):
        # both writers set the marker even when they write nothing, before deciding
        for fn in ("fn force_wsl_memory", "fn merge_wslconfig"):
            body = self.win[self.win.index(fn):]
            body = body[:body.index("\n}\n")]
            self.assertIn("mark_wslconfig_touched();", body)
            self.assertLess(body.index("mark_wslconfig_touched();"), body.index("std::fs::write(&path"))
        m = self.win[self.win.index("fn merge_wslconfig"):]
        self.assertLess(m.index("mark_wslconfig_touched();"), m.index("return false;\n    }\n    backup_wslconfig_once"))
        r = self.win[self.win.index("fn restore_wslconfig"):]
        r = r[:r.index("\n}\n")]
        self.assertIn("wslcfg::undo_plan(", r)
        self.assertIn("Undo::Recorded => crate::wslcfg::revert_recorded(", r)
        self.assertIn("remove_file(&mark)", r)


if __name__ == "__main__":
    unittest.main()
