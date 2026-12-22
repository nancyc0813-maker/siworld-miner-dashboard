"""2.0.5 patch 4: a miner the user stopped stays stopped.

Field case (2026-12-23, main PC): the automatic official-miner update stopped the miner at 01:20, the user pressed
Stop at 01:40, the update finished at 01:42:57 and started the miner again ("whatever happens next, a miner this
script stopped is started again"). The Stop button looked broken."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from siwdash.collector import Collector  # noqa: E402

DISABLED_RUNNING = {"active_state": "active", "unit_file_state": "disabled"}


def make(user_stopped="1", job=None):
    c = Collector.__new__(Collector)
    kv = {"user_stopped": user_stopped}
    events = []
    c.store = mock.Mock(kv_get=lambda k: kv.get(k), kv_set=lambda k, v: kv.__setitem__(k, str(v)),
                        add_event=lambda kind, sev, data: (events.append((kind, data)), {"kind": kind})[1])
    c.broadcast = lambda *a: None
    c.intentional_until = 0
    c.miner = mock.Mock(demo=False, job=job)
    c.miner.control.return_value = (True, "started")
    return c, kv, events


class DashboardKeepsTheUsersStop(unittest.TestCase):
    def test_a_miner_started_behind_the_users_stop_is_stopped_again(self):
        c, kv, events = make()
        self.assertTrue(c._enforce_user_stop(DISABLED_RUNNING, now=1000))
        c.miner.control.assert_called_once_with("service", "stop")
        self.assertEqual(kv["user_stopped"], "1")
        self.assertEqual([k for k, _ in events], ["user_stop_enforced"])

    def test_failure_control_no_user_stop_means_hands_off(self):
        # the same running-but-disabled unit without a user stop must be left alone, or the check proves nothing
        c, _, events = make(user_stopped="0")
        self.assertFalse(c._enforce_user_stop(DISABLED_RUNNING, now=1000))
        c.miner.control.assert_not_called()
        self.assertEqual(events, [])

    def test_a_deliberate_start_is_left_running(self):
        # the dashboard's and the desktop app's Start enable the unit: that is the user's own start
        c, _, _ = make()
        self.assertFalse(c._enforce_user_stop({"active_state": "active", "unit_file_state": "enabled"}, now=1000))
        c.miner.control.assert_not_called()

    def test_a_stopped_miner_needs_nothing(self):
        c, _, _ = make()
        for state in ("inactive", "deactivating", "failed"):
            self.assertFalse(c._enforce_user_stop({"active_state": state, "unit_file_state": "disabled"}, now=1000))
        c.miner.control.assert_not_called()

    def test_not_while_another_action_runs_and_not_every_poll(self):
        c, _, _ = make(job={"state": "running"})
        self.assertFalse(c._enforce_user_stop(DISABLED_RUNNING, now=1000))
        c.miner.control.assert_not_called()
        c, _, events = make()
        self.assertTrue(c._enforce_user_stop(DISABLED_RUNNING, now=1000))
        self.assertFalse(c._enforce_user_stop(DISABLED_RUNNING, now=1010))    # the stop itself takes a while
        self.assertTrue(c._enforce_user_stop(DISABLED_RUNNING, now=1100))
        self.assertEqual(c.miner.control.call_count, 2)
        self.assertEqual(len(events), 2)

    def test_a_refused_stop_is_not_reported_as_done(self):
        c, _, events = make()
        c.miner.control.return_value = (False, "another control action is running")
        self.assertFalse(c._enforce_user_stop(DISABLED_RUNNING, now=1000))
        self.assertEqual(events, [])

    def test_the_poll_loop_really_calls_it(self):
        import inspect
        src = inspect.getsource(Collector.record)
        clear, enforce = src.find("self._clear_user_stop(svc)"), src.find("self._enforce_user_stop(svc)")
        self.assertTrue(0 <= clear < enforce, "record() must enforce the user's stop right after the clear check")

    def test_the_timeline_has_words_for_it(self):
        with open(os.path.join(ROOT, "siwdash", "web", "i18n.js"), encoding="utf-8") as f:
            self.assertEqual(len(re.findall(r'\bev_user_stop_enforced:"', f.read())), 3)


FAKE_SYSTEMCTL = """#!/bin/sh
# stand-in for `systemctl --user <verb> siworld-miner.service`
echo "$2" >> "$CALLS"
case "$2" in
  is-enabled) cat "$STATE"; [ "$(cat "$STATE")" = enabled ];;
  *) exit 0;;
esac
"""


class UpdaterKeepsTheUsersStop(unittest.TestCase):
    """The decision install.sh takes before it starts a miner it had stopped for an update."""

    def decide(self, restart, was, now, closed=False):
        with open(os.path.join(ROOT, "scripts", "install.sh"), encoding="utf-8") as f:
            m = re.search(r"^miner_restart_wanted\(\) \{\n.*?^\}\n", f.read(), re.S | re.M)
        self.assertIsNotNone(m, "install.sh has no miner_restart_wanted()")
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, "systemctl"), "w") as f:
                f.write(FAKE_SYSTEMCTL)
            os.chmod(os.path.join(d, "systemctl"), 0o755)
            with open(os.path.join(d, "state"), "w") as f:
                f.write(now)
            script = "set -euo pipefail\n%s\nRESTART_MINER=%s; WAS_ENABLED=%s\nif miner_restart_wanted; then echo START; else echo HOLD; fi\n" % (
                m.group(0), restart, was)
            if closed:      # 2.0.6: the desktop app was closed by the user ("close = everything off")
                os.makedirs(os.path.join(d, ".local", "share", "siworld-dashboard"))
                open(os.path.join(d, ".local", "share", "siworld-dashboard", "closed-by-user"), "w").close()
            env = {"PATH": d + os.pathsep + os.environ["PATH"], "STATE": os.path.join(d, "state"),
                   "CALLS": os.path.join(d, "calls"), "HOME": d}
            p = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stderr)
            return p.stdout.strip()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_stopped_by_the_user_during_the_update_stays_stopped(self):
        self.assertEqual(self.decide("1", "enabled", "disabled"), "HOLD")

    def test_failure_control_an_untouched_miner_is_started_again(self):
        self.assertEqual(self.decide("1", "enabled", "enabled"), "START")

    def test_a_unit_that_was_already_disabled_is_started_again(self):
        # it ran although disabled before the update (an old install): nothing says the user stopped it since
        self.assertEqual(self.decide("1", "disabled", "disabled"), "START")

    def test_a_closed_app_keeps_the_miner_stopped(self):
        self.assertEqual(self.decide("1", "enabled", "enabled", closed=True), "HOLD")

    def test_a_miner_this_script_did_not_stop_is_never_started(self):
        self.assertEqual(self.decide("0", "enabled", "enabled"), "HOLD")

    def test_both_start_paths_ask_first(self):
        with open(os.path.join(ROOT, "scripts", "install.sh"), encoding="utf-8") as f:
            src = f.read()
        starts = [l for l in src.splitlines() if "systemctl --user start siworld-miner.service" in l and not l.lstrip().startswith("#")]
        self.assertEqual(len(starts), 2, starts)          # the EXIT trap and the normal end of the update
        for l in starts:
            self.assertIn("miner_restart_wanted", l, l)


if __name__ == "__main__":
    unittest.main()
