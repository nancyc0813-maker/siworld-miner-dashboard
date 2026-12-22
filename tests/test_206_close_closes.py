"""2.0.6 (owner 2026-12-23): closing the tool closes it.

The window's X used to hide the app while the dashboard, the keep-alive and WSL kept running, and "quit" in the tray
left all of that behind. These tests read the desktop sources (the Rust unit tests in lib.rs run in CI on Windows)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "desktop", "src-tauri", "src")


def read(name):
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        return f.read()


def fn_body(src, name):
    m = re.search(r"\bfn %s\b[^{]*\{" % re.escape(name), src)
    assert m, "no fn %s" % name
    depth, i = 1, m.end()
    while depth and i < len(src):
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.end():i]


class CloseEverything(unittest.TestCase):
    def setUp(self):
        self.lib, self.win, self.common = read("lib.rs"), read("win.rs"), read("common.rs")

    def script(self):
        m = re.search(r'pub const CLOSE_SCRIPT: &str = r#"(.*?)"#;', self.win, re.S)
        self.assertIsNotNone(m)
        return m.group(1)

    def test_the_close_script_stops_the_dashboard_then_the_miner(self):
        s = self.script()
        d, mi = s.find("stop siworld-dashboard.service"), s.find("stop siworld-miner.service")
        self.assertTrue(0 <= d < mi, "the dashboard must stop first (it would report the stopped miner as a fault)")
        # stopped, never disabled: a disabled unit means "the user pressed Stop" and would not mine after reopening
        self.assertNotIn("disable", s)

    def test_failure_control_the_uninstaller_is_what_disables(self):
        # the same search finds "disable" where it belongs, so the assertion above can fail
        self.assertIn("disable --now siworld-miner.service", self.win)

    def test_nothing_can_start_them_again_until_the_app_is_opened(self):
        s = self.script()
        mark, stop = s.find(': > "$D/closed-by-user"'), s.find("systemctl --user stop")
        self.assertTrue(0 <= mark < stop, "the block must be in place before anything is stopped")
        self.assertIn("ConditionPathExists=!%%h/.local/share/siworld-dashboard/closed-by-user", s)
        self.assertIn("for u in siworld-miner siworld-dashboard", s)
        self.assertIn("daemon-reload", s)
        # opening the app removes the block before it starts the dashboard
        ka = fn_body(self.win, "start_keepalive")
        self.assertTrue(0 <= ka.find("CLOSED_MARK") < ka.find("wsl-start.sh"))
        # the official-miner updater does not start a miner behind the block either
        with open(os.path.join(ROOT, "scripts", "install.sh"), encoding="utf-8") as f:
            self.assertIn('[ ! -e "$HOME/.local/share/siworld-dashboard/closed-by-user" ] || return 1', f.read())

    def test_a_running_official_miner_update_is_not_cut_off(self):
        s = self.script()
        chk = s.find("CLOSE_UPDATE_RUNNING")
        self.assertTrue(0 <= chk < s.find("closed-by-user\""), "checked before anything is changed")
        closing = fn_body(self.lib, "close_everything")
        refused = closing[closing.index("win::Closed::UpdateRunning"):]
        self.assertLess(refused.find("close_refused"), refused.find("bg_off = true"))

    def test_the_keep_alive_ends_without_killing_the_script_itself(self):
        # pkill -f matches command lines: the pattern is anchored so the bash running this script is not a match
        self.assertIn("pkill -u \"$(id -u)\" -f '^/usr/bin/sleep 3153600007$'", self.script())
        self.assertIn('const KEEPALIVE_SECS: &str = "3153600007"', self.win)
        self.assertIn('"/usr/bin/sleep", KEEPALIVE_SECS', self.win)

    def test_the_power_setting_goes_back_but_threads_stay(self):
        self.assertIn("SIWDASH_RESTORE_ONLY=boost", self.script())
        self.assertIn("restore_power_plan(&o.text)", fn_body(self.win, "close_services"))

    def test_wsl_is_shut_down_last_and_only_whole_when_nothing_else_runs(self):
        body = fn_body(self.win, "close_wsl")
        t, sh = body.find('"--terminate", &st.distro'), body.find('"--shutdown"')
        self.assertTrue(0 <= t < sh)
        self.assertIn("shutdown_wanted(running.as_deref())", body)
        closing = fn_body(self.lib, "close_everything")
        self.assertTrue(closing.find("bg_off = true") < closing.find("win::close_wsl(&st)") < closing.find("app.exit(0)"))
        self.assertNotIn("sleep(std::time::Duration::from_secs(25))", closing)

    def test_background_work_cannot_undo_the_shutdown(self):
        # every job that talks to WSL holds WSL_WORK; closing takes it after raising CLOSING_ALL and keeps it
        self.assertGreaterEqual(self.lib.count("wsl_work()"), 5)       # fn + diagnosis, pool, dashboard sync, start
        self.assertIn("let Some(_work) = wsl_work() else { return later() };", fn_body(self.lib, "run_diagnosis"))
        closing = fn_body(self.lib, "close_everything")
        flag, lock, services = closing.find("CLOSING_ALL.swap(true, SeqCst)"), closing.find("WSL_WORK.try_lock()"), closing.find("win::close_services(&st)")
        self.assertTrue(0 <= flag < lock < services)
        self.assertIn("let work_guard = work;", closing)               # kept until the app exits
        self.assertIn("drop(work); // never across the wait", self.lib)
        start = self.lib[self.lib.index("held to the end: a close that comes right after the start"):][:400]
        self.assertTrue(0 <= start.find("wsl_work()") < start.find("restart_keepalive(") < start.find("resume_after_close("))

    def test_a_refused_close_does_not_keep_background_work_waiting(self):
        # 2.0.8: "the official miner is updating" is a message box that can stay open for hours; the lock that every
        # background job waits for is given back before it is shown, in both refusals
        closing = fn_body(self.lib, "close_everything")
        update = closing[closing.index("win::Closed::UpdateRunning"):]
        self.assertTrue(0 <= update.find("drop(work_guard);") < update.find("close_refused("))
        busy = closing[closing.index("if !got"):closing.index("let work_guard = work;")]
        self.assertTrue(0 <= busy.find("drop(work);") < busy.find("close_refused("))

    def test_wsl_goes_down_only_when_wsl_answers_with_our_distro(self):
        # 2.0.8: an error text from wsl.exe has no names in it and read as "nothing else runs" (Docker would go down)
        close = fn_body(self.win, "close_wsl")
        self.assertIn('wsl_answers(&wsl(&["-l", "-q"], 30).text, &st.distro)', close)
        self.assertIn("if answers && shutdown_wanted(running.as_deref())", close)
        self.assertIn("eq_ignore_ascii_case(distro)", fn_body(self.win, "wsl_answers"))

    def test_opening_again_removes_the_marker_before_it_starts_the_miner(self):
        # 2.0.8: if the first removal timed out (cold WSL), "enable --now" was refused by the condition, silently
        start = fn_body(self.win, "ensure_mining")
        self.assertTrue(0 <= start.find('rm -f \\"$HOME/{CLOSED_MARK}\\"') < start.find("enable --now siworld-miner.service"))

    def test_a_second_launch_during_closing_does_not_cancel_closed(self):
        run = self.lib[self.lib.index("pub fn run()"):]
        builder, setup = run.find("tauri::Builder::default()"), run.find(".setup(move |app| {")
        self.assertNotIn("bg_off = false", run[:builder])              # before the single-instance check: never
        self.assertIn("s.bg_off = false", run[setup:setup + 500])
        self.assertIn("if closing() {\n                return;", run[builder:setup])

    def test_wsl_is_not_shut_down_on_a_guess(self):
        self.assertIn("matches!(running_after, Some(r) if r.is_empty())", fn_body(self.win, "shutdown_wanted"))
        self.assertIn('text.starts_with("timed out after")', fn_body(self.win, "parse_running"))
        # the restore step must not eat the rest of the script that bash reads from stdin
        self.assertIn("python3 -m siwdash.restore ) </dev/null", self.script())

    def test_the_update_guard_is_not_fooled_by_a_deliberate_close(self):
        closing = fn_body(self.lib, "close_everything")
        self.assertTrue(0 <= closing.rfind("mark_healthy()") < closing.rfind("app.exit(0)"))
        run = self.lib[self.lib.index("pub fn run()"):]
        skip = run[run.index("skip_background_start(background, reopened)"):][:700]
        self.assertTrue(0 <= skip.find("mark_healthy()") < skip.find("return;"))

    def test_x_asks_and_quit_closes_everything(self):
        handler = self.lib[self.lib.index(".on_window_event("):]
        self.assertIn("on_close_clicked", handler[:900])
        asked = fn_body(self.lib, "on_close_clicked")
        self.assertIn("MB_YESNOCANCEL", asked)
        self.assertIn("CloseChoice::Everything => close_everything(app)", asked)
        quit_arm = self.lib[self.lib.index('"quit" => {'):][:400]
        self.assertIn("close_everything(&a)", quit_arm)
        self.assertNotIn("挖礦會在背景繼續", self.lib)             # the old tray text promised the opposite

    def test_closed_stays_closed_until_the_user_opens_it(self):
        self.assertRegex(self.common, r"pub bg_off: bool")
        closing = fn_body(self.lib, "close_everything")
        self.assertIn("s.bg_off = true", closing)
        self.assertIn("win::close_services(&st)", closing)
        run = self.lib[self.lib.index("pub fn run()"):]
        skip, builder = run.find("skip_background_start(background, reopened)"), run.find("tauri::Builder::default()")
        self.assertTrue(0 < skip < builder, "the autostart must stop before the app (and WSL) is started")

    def test_opening_it_again_mines_again_unless_stopped_by_the_user(self):
        body = fn_body(self.win, "resume_after_close")
        hold, go = body.find("miner_on_hold(st)"), body.find("ensure_mining(")
        self.assertTrue(0 <= hold < go)
        self.assertIn("miner_configured(", body)
        self.assertIn("win::resume_after_close(&st)", self.lib)

    def test_never_in_the_middle_of_an_install_or_update(self):
        closing = fn_body(self.lib, "close_everything")
        self.assertIn("BUSY.compare_exchange(false, true", closing)
        busy = closing[closing.index("if !got"):closing.index("let work_guard = work;")]
        self.assertIn("close_refused", busy)
        self.assertNotIn("app.exit", busy)           # it used to quit while mining went on: say so and stay instead
        refused = fn_body(self.lib, "close_refused")
        self.assertIn("CLOSING_ALL.store(false", refused)
        self.assertIn("set_visible(true)", refused)

    def test_release_notes_say_it_in_three_languages(self):
        from siwdash import whatsnew, __version__
        self.assertEqual(__version__, "2.0.8")
        with open(os.path.join(ROOT, "siwdash", "whatsnew.py"), encoding="utf-8") as f:
            src = f.read()
        entry = src[src.index('("2.0.7", {'):]
        for lang in ('"zh"', '"zh-CN"', '"en"'):
            self.assertIn(lang, entry)
        with open(os.path.join(ROOT, "desktop", "RELEASE_NOTES.md"), encoding="utf-8") as f:
            self.assertIn("**2.0.7**", f.read())
        self.assertTrue(whatsnew)


if __name__ == "__main__":
    unittest.main()
