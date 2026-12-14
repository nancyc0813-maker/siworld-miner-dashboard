"""2.0.5: steady speed (owner 2026-12-14): under a cap the miner runs FEWER threads all the time instead of all its
threads stopped and started many times a second. At 50 % of 6 threads it runs 3 threads, no stop-and-go, and the CPU
temperature no longer saws 60 <-> 87 C. Optional: CPU boost off during the schedule windows (off by default).

Owner rules: a setting is a setting (never over her cap); the thread count only changes when the cap of the time
window changes (a restart costs 1-2 minutes of mining), never for short busy/idle swings; a miner she stopped is
never started; her own thread setting comes back when the window ends or the feature is switched off.
"""
import json
import os
import sys
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_throttle as _tt  # noqa: E402
from siwdash import throttle as T  # noqa: E402

MINING = {"idle_s": 300, "others_cpu": 0.0, "cpu_temp": 70.0, "phase": "mining", "ncpu": 12, "linux_ncpu": 12}
NIGHT = [{"enabled": True, "start": "00:00", "end": "23:59", "profile": "custom", "cap": 50, "days": list(range(7))}]


class FakeStore:
    def __init__(self):
        self.kv = {}

    def kv_get(self, k):
        return self.kv.get(k)

    def kv_set(self, k, v):
        self.kv[k] = v

    def add_event(self, *a, **k):
        return {}


def make(threads_calls, schedule=NIGHT, profile="smart", **kw):
    th = _tt.SmartTickTests.make(_tt.SmartTickTests(), **kw)
    th.cfg["throttle"].update({"enabled": True, "schedule": schedule, "profile": profile, "steady_threads": True})
    th.store = FakeStore()

    def set_threads(v):
        threads_calls.append(v)
        return True, "started"
    th.set_threads = set_threads
    return th


class Planner(unittest.TestCase):
    def test_threads_for_a_cap(self):
        self.assertEqual(T.steady_threads(50, 6), 3)
        self.assertEqual(T.steady_threads(60, 6), 4)      # 3.6 CPUs -> 4 threads at 90 % each (never over the cap)
        self.assertEqual(T.steady_threads(90, 6), 6)
        self.assertEqual(T.steady_threads(100, 6), 6)
        self.assertEqual(T.steady_threads(5, 6), 1)
        self.assertEqual(T.steady_threads(55, 10), 6)

    def test_base_cap_is_the_window_cap_not_the_smart_swing(self):
        tc = {"profile": "smart", "smart_idle_cap": 90, "smart_active_cap": 80, "schedule": []}
        self.assertEqual(T.base_cap(tc), 90)              # idle 90 / active 80 never restarts the miner
        self.assertEqual(T.base_cap(dict(tc, schedule=NIGHT)), 50)
        self.assertEqual(T.base_cap({"profile": "eco", "schedule": []}), 55)
        self.assertEqual(T.base_cap({"profile": "custom", "custom_cap": 70, "schedule": []}), 70)
        self.assertEqual(T.base_cap({"profile": "max", "schedule": []}), 100)
        self.assertIsNone(T.base_cap({"profile": "pause", "schedule": []}))


class SteadyThreads(unittest.TestCase):
    def test_fifty_percent_runs_three_threads_after_the_settle_time(self):
        calls = []
        th = make(calls)
        th.full_threads, th.full_value = 6, "6"
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(calls, [])                        # not at once: the wish must hold for STEADY_SETTLE_S
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(calls, ["3"])
        self.assertIsNone(th.ours)                         # recorded only once the miner really runs 3
        th.tick(dict(MINING), True, True, 3)
        self.assertEqual(th.ours, 3)

    def test_quota_still_means_share_of_her_full_speed(self):
        # 50 % of her 6 threads = 3 CPUs; with 3 threads running that is all of them: no stop-and-go
        th = make([])
        th.full_threads, th.full_value, th.ours, th.threads = 6, "6", 3, 3
        self.assertEqual(T.quota_percent(50, th._qt(), 12), 300)
        th.ours = None
        th.threads = 6
        self.assertEqual(T.quota_percent(50, th._qt(), 12), 300)

    def test_never_over_the_cap(self):
        th = make([])
        th.full_threads, th.full_value, th.ours, th.threads = 6, "6", 4, 4
        self.assertLessEqual(T.quota_percent(60, th._qt(), 12), 360)

    def test_window_end_brings_her_own_thread_count_back(self):
        calls = []
        th = make(calls, schedule=[], profile="smart", smart_idle_cap=90, smart_active_cap=80)
        th.full_threads, th.full_value, th.ours = 6, "6", 3
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 3)
        self.assertEqual(calls, ["6"])
        th.tick(dict(MINING), True, True, 6)
        self.assertIsNone(th.ours)

    def test_feature_off_restores_her_setting(self):
        calls = []
        th = make(calls)
        th.cfg["throttle"]["steady_threads"] = False
        th.full_threads, th.full_value, th.ours = 6, "auto", 3
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 3)
        self.assertEqual(calls, ["auto"])                  # exactly what she had, "auto" included

    def test_throttle_switched_off_restores_her_setting(self):
        calls = []
        th = make(calls)
        th.cfg["throttle"]["enabled"] = False
        th.full_threads, th.full_value, th.ours = 6, "6", 3
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 3)
        self.assertEqual(calls, ["6"])

    def test_at_most_one_change_per_gap(self):
        calls = []
        th = make(calls)
        th.full_threads, th.full_value = 6, "6"
        th._steady_last = time.time() - 60                 # changed a minute ago
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(calls, [])

    def test_no_change_while_not_mining(self):
        for m in (dict(MINING, phase="syncing"), dict(MINING, phase="refilling"), dict(MINING, syncing=True)):
            calls = []
            th = make(calls)
            th.full_threads, th.full_value = 6, "6"
            th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
            th.tick(m, True, True, 6)
            self.assertEqual(calls, [], m)

    def test_a_miner_she_stopped_is_never_touched(self):
        calls = []
        th = make(calls)
        th.full_threads, th.full_value = 6, "6"
        th.may_start = lambda: False
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 6)
        th.tick(dict(MINING), False, False, None)
        self.assertEqual(calls, [])

    def test_no_change_during_an_overheat_pause_or_selftest(self):
        calls = []
        th = make(calls)
        th.full_threads, th.full_value = 6, "6"
        th.paused = True
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(calls, [])

    def test_learns_her_thread_count_from_the_miner(self):
        th = make([])
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(th.full_threads, 6)
        self.assertEqual(json.loads(th.store.kv["steady_threads"])["full_n"], 6)

    def test_her_own_change_in_the_panel_becomes_her_full_speed(self):
        th = make([])
        th.full_threads, th.full_value, th.ours = 6, "6", 3
        th.user_set_threads("8")
        self.assertEqual((th.full_threads, th.full_value, th.ours), (8, "8", None))
        th.user_set_threads("auto")
        self.assertEqual((th.full_value, th.ours), ("auto", None))
        self.assertIsNone(th.full_threads)                 # learnt again from the miner after its start

    def test_state_survives_a_dashboard_restart(self):
        th = make([])
        th.full_threads, th.full_value, th.ours = 6, "6", 3
        th._save_steady()
        th2 = make([])
        th2.store = th.store
        th2._load_steady()
        self.assertEqual((th2.full_threads, th2.full_value, th2.ours), (6, "6", 3))

    def test_short_busy_spells_never_restart_the_miner(self):
        calls = []
        th = make(calls, schedule=[], profile="smart", smart_idle_cap=90, smart_active_cap=80)
        th.full_threads, th.full_value = 6, "6"
        for i in range(40):                                # at the PC / away / busy programs, back and forth
            m = dict(MINING, idle_s=1 if i % 2 else 600, others_cpu=60.0 if i % 5 == 0 else 1.0)
            th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
            th.tick(m, True, True, 6)
        self.assertEqual(calls, [])


class BoostOff(unittest.TestCase):
    class Power:
        def __init__(self, ac=100, dc=100):
            self.plans = {"bal": [ac, dc], "high": [100, 100]}
            self.active, self.sets = "bal", []

        def active_scheme(self):
            return self.active

        def read_max_state(self, scheme):
            return tuple(self.plans[scheme])

        def set_max_state(self, scheme, ac, dc):
            self.sets.append((ac, dc) if scheme == "bal" else (scheme, ac, dc))
            self.plans[scheme] = [ac, dc]
            return True

    def test_off_by_default(self):
        from siwdash.config import DEFAULTS
        self.assertFalse(DEFAULTS["throttle"]["boost_off_in_schedule"])
        th = make([])
        th.power = self.Power()
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(th.power.sets, [])

    def test_on_only_inside_a_schedule_window_and_restored_after(self):
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True
        th.power = p = self.Power(100, 87)
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.sets, [(99, 87 if 87 < 99 else 99)])
        th.cfg["throttle"]["schedule"] = []
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.sets[-1], (100, 87))            # exactly what she had
        self.assertIsNone(th.store.kv_get("boost_saved") and json.loads(th.store.kv_get("boost_saved")))

    def test_switching_the_option_off_restores_at_once(self):
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True
        th.power = p = self.Power()
        th.tick(dict(MINING), True, True, 6)
        th.cfg["throttle"]["boost_off_in_schedule"] = False
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.sets, [(99, 99), (100, 100)])

    def test_saved_value_survives_a_restart(self):
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True
        th.power = p = self.Power(100, 100)
        th.tick(dict(MINING), True, True, 6)
        th2 = make([])
        th2.store, th2.power = th.store, p                 # new dashboard, boost still off from before
        th2.cfg["throttle"]["boost_off_in_schedule"] = False
        th2.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.sets[-1], (100, 100))           # not "99 is her setting"

    def test_a_windows_failure_changes_nothing_and_does_not_retry_every_tick(self):
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True

        class Broken(self.Power):
            def set_max_state(self, scheme, ac, dc):
                self.sets.append((ac, dc))
                return False
        th.power = p = Broken()
        th.tick(dict(MINING), True, True, 6)
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(len(p.sets), 2)                   # the write, then the roll-back; no retry every tick
        # the roll-back failed too: her values stay saved so they are put back once Windows accepts them
        self.assertEqual(json.loads(th.store.kv_get("boost_saved"))["ac"], 100)

    def test_half_applied_change_keeps_her_values_for_the_restore(self):
        # review H1: AC written, DC refused -> her original values must not be lost
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True
        p = self.Power(100, 100)

        def half(scheme, ac, dc):
            p.sets.append((ac, dc))
            p.plans[scheme][0] = ac                        # only AC went in
            return False
        p.set_max_state = half
        th.power = p
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(json.loads(th.store.kv["boost_saved"])["ac"], 100)
        del p.set_max_state                                # Windows works again
        th._boost_retry = 0
        th.cfg["throttle"]["boost_off_in_schedule"] = False
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.plans["bal"], [100, 100])

    def test_restores_into_the_plan_it_changed_even_after_a_plan_switch(self):
        # review H2
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True
        th.power = p = self.Power(100, 100)
        th.tick(dict(MINING), True, True, 6)
        p.active = "high"
        th.cfg["throttle"]["schedule"] = []
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.plans, {"bal": [100, 100], "high": [100, 100]})

    def test_a_miner_restart_does_not_flip_the_boost(self):
        # review H4: follows the window, not the miner
        th = make([])
        th.cfg["throttle"]["boost_off_in_schedule"] = True
        th.power = p = self.Power()
        th.tick(dict(MINING), True, True, 6)
        th.tick(dict(MINING), True, False, None)
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(p.sets, [(99, 99)])


class ReviewThreads(unittest.TestCase):
    def test_a_failed_restore_never_becomes_her_full_speed(self):
        # review M5: the restore job fails twice; 3 must never be learnt as her setting
        calls = []
        th = make(calls, schedule=[])
        th.full_threads, th.full_value, th.ours = 6, "6", 3
        t = time.time()
        for k in range(12):                                # two hours of ticks, the miner stays at 3
            now = t + k * 700
            with unittest.mock.patch.object(T.time, "time", return_value=now):
                th._steady_since = now - T.STEADY_SETTLE_S - 1
                th.tick(dict(MINING), True, True, 3)
        self.assertEqual(th.full_threads, 6)
        self.assertTrue(all(c == "6" for c in calls))

    def test_her_change_outside_the_dashboard_is_kept(self):
        # review M7: she sets 8 on the command line while the dashboard runs 3
        calls = []
        th = make(calls)
        th.full_threads, th.full_value, th.ours = 6, "6", 3
        t = time.time()
        for k in range(4):
            now = t + k * 700
            with unittest.mock.patch.object(T.time, "time", return_value=now):
                th.tick(dict(MINING), True, True, 8)
        self.assertEqual((th.full_threads, th.ours), (8, None))
        self.assertNotIn("3", calls)                       # her 8 is never put back to the old 3
        self.assertEqual(calls, ["4"])                     # the window's 50 % now means 4 of her 8

    def test_the_gap_survives_a_dashboard_restart(self):
        # review M8
        th = make([])
        th.full_threads, th.full_value, th._steady_last = 6, "6", time.time()
        th._save_steady()
        th2 = make([])
        th2.store = th.store
        th2._load_steady()
        self.assertGreater(th2._steady_last, time.time() - 5)

    def test_her_own_change_counts_as_a_restart(self):
        calls = []
        th = make(calls)
        th.user_set_threads("6")
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(calls, [])

    def test_nothing_learnt_or_changed_while_a_miner_job_runs(self):
        calls = []
        th = make(calls)
        th.job_busy = lambda: True
        th.tick(dict(MINING), True, True, 6)
        self.assertIsNone(th.full_threads)
        th.full_threads, th.full_value = 6, "6"
        th._steady_since = time.time() - T.STEADY_SETTLE_S - 1
        th.tick(dict(MINING), True, True, 6)
        self.assertEqual(calls, [])

    def test_a_bad_value_never_stops_the_throttle(self):
        th = make([])
        th.full_threads, th.full_value = 6, "6"
        th.cfg["throttle"].update(schedule=[], smart_idle_cap=90, smart_active_cap=None, steady_threads=True)
        th.cfg["throttle"]["smart_active_cap"] = "x"       # a hand-edited config
        th.tick(dict(MINING), True, True, 6)               # no exception, the throttle still decided
        self.assertIsNotNone(th.level)


class UninstallRestore(unittest.TestCase):
    """review H3: removing the dashboard gives back her thread count and power setting"""

    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        # never the real dashboard's files: config AND data in a temp folder (SIWDASH_DATA wins over XDG paths)
        self._env = unittest.mock.patch.dict(os.environ, {"SIWDASH_CONFIG": os.path.join(self.d, "config.json"),
                                                          "SIWDASH_DATA": os.path.join(self.d, "data")})
        self._env.start()
        from siwdash.config import Config
        from siwdash.store import Store
        path = os.path.join(Config().data_dir, "history.db")
        assert path.startswith(self.d), path
        self.store = Store(path)

    def tearDown(self):
        self._env.stop()

    def test_threads_and_boost_are_put_back(self):
        from siwdash import restore, winpower, miner
        self.store.kv_set("steady_threads", json.dumps({"full_n": 6, "full_value": "auto", "ours": 3, "last": 0}))
        self.store.kv_set("boost_saved", json.dumps({"scheme": "g", "ac": 100, "dc": 90, "set": [99, 90]}))
        ran, power = [], []
        steps = lambda args: [("stop miner", lambda: (0, "", "")), ("cfg", lambda: (ran.append(args), (0, "", ""))[1]),
                              ("start miner", lambda: (0, "", ""))]
        with unittest.mock.patch.object(miner.RealMiner, "__init__", lambda self, cfg: None), \
                unittest.mock.patch.object(miner.RealMiner, "_config_steps", lambda self, a: steps(a), create=True), \
                unittest.mock.patch.object(winpower, "set_max_state", lambda *a: (power.append(a), True)[1]):
            self.assertEqual(restore.main(), 0)
        self.assertEqual(ran, [["config", "threads", "auto"]])
        self.assertEqual(power, [("g", 100, 90)])
        self.assertIsNone(json.loads(self.store.kv_get("steady_threads"))["ours"])

    def test_nothing_changed_means_nothing_is_touched(self):
        from siwdash import restore, miner
        self.store.kv_set("steady_threads", json.dumps({"full_n": 6, "full_value": "6", "ours": None, "last": 0}))
        with unittest.mock.patch.object(miner.RealMiner, "__init__", side_effect=AssertionError("touched")):
            self.assertEqual(restore.main(), 0)

    def test_uninstall_script_runs_it_before_removing_the_program(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "uninstall.sh"),
                  encoding="utf-8") as f:
            sh = f.read()
        self.assertLess(sh.index("python3 -m siwdash.restore"), sh.index('rm -rf "$DATA/app"'))

    def test_the_desktop_uninstall_restores_before_stopping_the_miner(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "desktop", "src-tauri", "src", "win.rs"), encoding="utf-8") as f:
            win = f.read()
        un = win[win.index("pub fn uninstall("):win.index("// ---------- CPU temperature")]
        self.assertLess(un.index("python3 -m siwdash.restore"), un.index("disable --now siworld-miner.service"))
        self.assertIn("restore_power_plan(&r.text)", un)
        self.assertIn('strip_prefix("BOOST_RESTORE:")', win)


class PowercfgOutput(unittest.TestCase):
    def test_reads_the_current_ac_and_dc_index_in_any_language(self):
        from siwdash.winpower import parse_query
        zh = ("電源配置 GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (平衡)\n"
              "      GUID 別名: PROCTHROTTLEMAX\n      最小可能的設定: 0x00000000\n      最大可能的設定: 0x00000064\n"
              "      可能的設定增量: 0x00000001\n      可能的設定單位: %\n"
              "    目前的 AC 電源設定索引: 0x00000064\n    目前的 DC 電源設定索引: 0x00000050\n")
        self.assertEqual(parse_query(zh), (100, 80))
        self.assertIsNone(parse_query("Access denied"))
        self.assertIsNone(parse_query(""))


if __name__ == "__main__":
    unittest.main()
