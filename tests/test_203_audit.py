"""2.0.3: the full audit of 2026-12-11 (two independent reviewers). Each test names the finding it covers.

Owner rules (Nancy): a setting is a setting (never over her cap, a lower cap at once); no sudden jumps; a miner she
stopped is never started by anything; overheat protection must really protect; no feature that does nothing.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_throttle as _tt  # noqa: E402
from siwdash import throttle as T  # noqa: E402

HOT = {"idle_s": 300, "others_cpu": 0.0, "cpu_temp": 99.0}
COOL = {"idle_s": 300, "others_cpu": 0.0, "cpu_temp": 60.0}


def make(**kw):
    return _tt.SmartTickTests.make(_tt.SmartTickTests(), **kw)


def heat(th, n=60, running=True):
    for _ in range(n):
        th.last_change = 0
        th.tick(dict(HOT), True, running, 6)


class SafetyAlwaysOn(unittest.TestCase):
    def test_overheat_pauses_even_with_the_throttle_switched_off(self):
        # audit H2: the default install (throttle off) had no overheat protection at all
        th = make(max_temp_c=95)
        th.cfg["throttle"]["enabled"] = False
        heat(th)
        self.assertTrue(th.paused)
        self.assertEqual(th.status, "paused")

    def test_failure_control_no_limit_set_means_no_pause(self):
        th = make(max_temp_c=0)
        th.cfg["throttle"]["enabled"] = False
        heat(th)
        self.assertFalse(th.paused)
        self.assertEqual(th.status, "off")

    def test_throttle_off_and_cool_stays_unlimited(self):
        th = make(max_temp_c=95)
        th.cfg["throttle"]["enabled"] = False
        for _ in range(20):
            th.last_change = 0
            th.tick(dict(COOL), True, True, 6)
        self.assertIsNone(th.level)
        self.assertEqual(th.status, "off")


class PauseSurvivesRestarts(unittest.TestCase):
    def test_a_miner_restart_does_not_end_an_overheat_pause(self):
        # audit H1: a restart wiped the pause and the hot miner ran again at full speed
        th = make(max_temp_c=95)
        heat(th)
        self.assertTrue(th.paused)
        for _ in range(5):
            th.tick(dict(HOT), True, False, 6)       # restarting
        self.assertTrue(th.paused)
        th._run_since = None
        th.tick(dict(HOT), True, True, 6)            # back up, still hot
        th._run_since -= T.START_WINDOW_S + 1
        for _ in range(5):
            th.tick(dict(HOT), True, True, 6)
        self.assertTrue(th.paused)

    def test_syncing_after_start_keeps_overheat_and_the_cap(self):
        # audit H1: a sync used to lift every limit, overheat included, for up to an hour
        th = make(max_temp_c=95, smart_idle_cap=60, smart_active_cap=60)
        for _ in range(3):
            th.last_change = 0
            th.tick(dict(COOL, syncing=True), True, True, 6)
        self.assertEqual(th.level, 60)
        th._run_since = time.time() - 3600
        for _ in range(60):
            th.last_change = 0
            th.tick(dict(HOT, syncing=True), True, True, 6)
        self.assertTrue(th.paused)


class UserStopWins(unittest.TestCase):
    def test_cooling_down_does_not_start_a_miner_the_user_stopped(self):
        # audit H3a
        th = make(max_temp_c=95)
        th.paused, th.stopped_by_throttle, th.clear_since = True, True, time.time() - 3600
        th.may_start = lambda: False
        calls = []
        with mock.patch.object(T, "_run", side_effect=lambda argv, timeout=20: (calls.append(argv), (0, ""))[1]):
            th._resume(5, ["ramp"])
        self.assertFalse(any("start" in a for a in calls), calls)
        self.assertFalse(th.paused)
        self.assertFalse(th.stopped_by_throttle)

    def test_failure_control_without_a_user_stop_it_starts(self):
        th = make(max_temp_c=95)
        th.paused, th.stopped_by_throttle = True, True
        th.cfg["service"] = "siworld-miner.service"
        th.may_start = lambda: True
        calls = []
        with mock.patch.object(T, "_run", side_effect=lambda argv, timeout=20: (calls.append(argv), (0, ""))[1]):
            th._resume(5, ["ramp"])
        self.assertTrue(any("start" in a for a in calls), calls)

    def test_a_running_but_disabled_unit_does_not_cancel_the_users_stop(self):
        from siwdash.collector import Collector
        c = Collector.__new__(Collector)
        kv = {"user_stopped": "1"}
        c.store = mock.Mock(kv_get=lambda k: kv.get(k), kv_set=lambda k, v: kv.__setitem__(k, str(v)))
        c.intentional_until = 0
        c._clear_user_stop({"active_state": "active", "unit_file_state": "disabled"})
        self.assertEqual(kv["user_stopped"], "1")
        c._clear_user_stop({"active_state": "active", "unit_file_state": "enabled"})   # a deliberate Start
        self.assertEqual(kv["user_stopped"], "0")


class UserThreadChange(unittest.TestCase):
    def test_a_users_thread_change_ends_auto_tune(self):
        # audit M3: auto_tune overwrote threads the user had set during the first sync
        from siwdash.collector import Collector
        c = Collector.__new__(Collector)
        c.snapshot, c.broadcast, c.intentional_until = {"status": {}}, (lambda *a: None), 0
        kv = {}
        c.store = mock.Mock(kv_set=lambda k, v: kv.__setitem__(k, v), add_event=lambda *a: {})
        c.miner = mock.Mock()
        c.miner.control.return_value = (False, "another control action is running")
        c.control("threads", "6")
        self.assertNotIn("auto_tune", kv)                   # refused: nothing recorded
        c.miner.control.return_value = (True, "started")
        c.control("threads", "6")
        self.assertEqual(kv.get("auto_tune"), "done")


class StartWindowKeepsPause(unittest.TestCase):
    def test_an_overheat_pause_holds_while_the_miner_starts(self):
        # review 2.0.3 #4: a crash-restart ran the hot miner at full speed for the start-up window
        th = make(max_temp_c=95)
        heat(th)
        self.assertTrue(th.paused)
        quotas = []
        th._set_quota = lambda level: (quotas.append(level), (True, "t"))[1]
        th.tick(dict(HOT), True, False, 6)
        th.tick(dict(HOT), True, True, 6)          # inside the start-up window
        self.assertTrue(th.paused)
        self.assertEqual(quotas[-1], th.cfg["throttle"].get("pause_level", 1))


class NoFakeFeatures(unittest.TestCase):
    def test_removed_switches_are_gone_from_the_page_and_the_api(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        html = open(os.path.join(root, "siwdash", "web", "index.html"), encoding="utf-8").read()
        self.assertNotIn('data-k="verify_boost"', html)
        self.assertNotIn('data-k="up_interval_s"', html)
        srv = open(os.path.join(root, "siwdash", "server.py"), encoding="utf-8").read()
        self.assertNotIn('"verify_boost"', srv)
        self.assertNotIn('"up_interval_s"', srv)

    def test_every_form_field_is_read_by_the_code(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        html = open(os.path.join(root, "siwdash", "web", "index.html"), encoding="utf-8").read()
        code = "".join(open(os.path.join(root, "siwdash", f), encoding="utf-8").read()
                       for f in ("throttle.py", "collector.py", "alerts.py", "miner.py"))
        for k in set(re.findall(r'id="thForm".*', html, re.S) and re.findall(r'data-k="([a-z_]+)"', html)):
            self.assertTrue(('"%s"' % k) in code, "form field %s is never read" % k)


class OtherFindings(unittest.TestCase):
    def test_wizard_save_only_starts_a_miner_that_was_running(self):
        from siwdash.miner import RealMiner
        m = RealMiner.__new__(RealMiner)
        m.cfg = mock.Mock(miner_bin=__file__)
        m.service = lambda: {"load_state": "loaded"}
        got = {}
        m._start_job = lambda a, v, steps: (got.setdefault("steps", [n for n, _ in steps]), (True, "ok"))[1]
        m.setup_address("sivf1" + "q" * 2037, True, False)
        self.assertEqual(got["steps"][0], "stop miner")
        self.assertEqual(got["steps"][-1], "start miner")      # it only starts if it was running (see _config_steps)

    def test_hashrate_drop_is_not_raised_for_a_limit_the_throttle_set(self):
        from siwdash.alerts import Alerts
        cfg = {"alerts": {"rules": {"hashrate_drop": {"enabled": True, "percent": 50, "minutes": 1},
                                    "sync_stuck": {"minutes": 20}, "zero_peers": {"minutes": 10}, "no_block": {}},
                          "cooldown_minutes": 1, "windows_toast": False, "telegram": {}}}
        a = Alerts(cfg, mock.Mock(), lambda *x: None)
        sent = []
        a.send = lambda kind, **kw: sent.append(kind)
        snap = {"status": {"running": True, "hashrate": {"m1": 100.0}}, "service": {"active_state": "active"},
                "hr_avg_1h": 1000.0, "hr_avg_1h_n": 500,
                "throttle": {"last_change": int(time.time() * 1000) - 60000, "paused": False, "level": 40}}
        a.state["low_since"] = time.time() - 3600
        a.evaluate(snap)
        self.assertNotIn("hashrate_drop", sent)
        snap["throttle"]["last_change"] = int(time.time() * 1000) - 2 * 3600 * 1000   # control: a real drop
        a.state["low_since"] = time.time() - 3600
        a.evaluate(snap)
        self.assertIn("hashrate_drop", sent)

    def test_old_config_migration_keeps_values_the_user_chose(self):
        from siwdash.config import Config
        d = tempfile.mkdtemp()
        p = os.path.join(d, "config.json")
        json.dump({"throttle": {"max_temp_c": 88, "pause_gpu_percent": 50}}, open(p, "w"))
        c = Config(p)
        self.assertEqual(c["throttle"]["max_temp_c"], 88)              # her own value
        self.assertNotEqual(c["throttle"]["pause_gpu_percent"], 50)    # the old default moved to the 2.0 policy

    def test_selftest_never_runs_over_her_cap(self):
        th = make()
        th.cfg["throttle"].update(profile="custom", custom_cap=55, schedule=[])
        th.start_selftest(step_s=120)
        self.assertEqual(th.selftest["levels"], [55, 30])


if __name__ == "__main__":
    unittest.main()
