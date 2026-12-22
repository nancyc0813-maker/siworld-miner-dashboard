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

    def test_the_close_script_stops_the_dashboard_then_the_miner(self):
        m = re.search(r'pub const CLOSE_SCRIPT: &str = "(.*?)";', self.win, re.S)
        self.assertIsNotNone(m)
        s = m.group(1)
        d, mi = s.find("stop siworld-dashboard.service"), s.find("stop siworld-miner.service")
        self.assertTrue(0 <= d < mi, "the dashboard must stop first (it would report the stopped miner as a fault)")
        # stopped, never disabled: a disabled unit means "the user pressed Stop" and would not mine after reopening
        self.assertNotIn("disable", s)

    def test_failure_control_the_uninstaller_is_what_disables(self):
        # the same search finds "disable" where it belongs, so the assertion above can fail
        self.assertIn("disable --now siworld-miner.service", self.win)

    def test_only_our_own_distro_is_shut_down(self):
        body = fn_body(self.win, "close_everything")
        self.assertIn("terminates_distro(&st.distro)", body)
        self.assertIn('"--terminate", NEW_DISTRO', body)
        self.assertNotIn("--shutdown", body)                     # never every distro on the PC (Docker, dev setups)
        self.assertIn("distro == NEW_DISTRO", fn_body(self.win, "terminates_distro"))
        self.assertIn("KEEPALIVE_SECS", body)                    # the keep-alive that holds WSL open ends too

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
        self.assertIn("win::close_everything(&st)", closing)
        run = self.lib[self.lib.index("pub fn run()"):]
        skip, builder = run.find("skip_background_start(background, reopened)"), run.find("tauri::Builder::default()")
        self.assertTrue(0 < skip < builder, "the autostart must stop before the app (and WSL) is started")
        self.assertIn("s.bg_off = false", run[:builder])

    def test_opening_it_again_mines_again_unless_stopped_by_the_user(self):
        body = fn_body(self.win, "resume_after_close")
        hold, go = body.find("miner_on_hold(st)"), body.find("ensure_mining(")
        self.assertTrue(0 <= hold < go)
        self.assertIn("miner_configured(", body)
        self.assertIn("win::resume_after_close(&st)", self.lib)

    def test_never_in_the_middle_of_an_install_or_update(self):
        closing = fn_body(self.lib, "close_everything")
        self.assertIn("BUSY.compare_exchange(false, true", closing)
        busy_exit = closing[closing.index("if !got"):closing.index("let st = common::load_state()")]
        self.assertNotIn("win::close_everything", busy_exit)

    def test_release_notes_say_it_in_three_languages(self):
        from siwdash import whatsnew, __version__
        self.assertEqual(__version__, "2.0.6")
        with open(os.path.join(ROOT, "siwdash", "whatsnew.py"), encoding="utf-8") as f:
            src = f.read()
        entry = src[src.index('("2.0.6", {'):]
        for lang in ('"zh"', '"zh-CN"', '"en"'):
            self.assertIn(lang, entry)
        with open(os.path.join(ROOT, "desktop", "RELEASE_NOTES.md"), encoding="utf-8") as f:
            self.assertIn("**2.0.6**", f.read())
        self.assertTrue(whatsnew)


if __name__ == "__main__":
    unittest.main()
