"""2.0.2 (owner 2026-12-11: "a setting is a setting", no sudden jumps, a stopped miner stays stopped)."""
import os, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_throttle as _tt  # noqa: E402
tc = _tt.tc


class CapAndRampTests(unittest.TestCase):
    def make(self, **kw):
        return _tt.SmartTickTests.make(self, **kw)

    def tick(self, th, idle=300, n=1, wait=11, others=0.0):
        for _ in range(n):
            th.last_change = time.time() - wait
            th.tick({"idle_s": idle, "others_cpu": others}, True, True)

    def test_lowering_the_cap_a_little_is_followed_at_once(self):
        # audit P1: 90 -> 85 used to be ignored for minutes (inside the 8-point hysteresis)
        th = self.make(smart_active_cap=80, smart_idle_cap=90)
        self.tick(th, n=40)
        self.assertEqual(th.level, 90)
        th.cfg["throttle"]["smart_idle_cap"] = 85
        self.tick(th, wait=1)
        self.assertEqual(th.level, 85)

    def test_failure_control_the_cap_check_is_what_lowers_it(self):
        th = self.make(smart_active_cap=80, smart_idle_cap=90)
        self.tick(th, n=40)
        th.cfg["throttle"]["smart_idle_cap"] = 85
        th.state["cap"] = None
        th.decide_hook = None
        from siwdash import throttle as T
        real = T.decide
        def no_cap(*a, **k):
            r = real(*a, **k); a[2]["cap"] = None; return (90,) + tuple(r[1:])
        T.decide, saved = no_cap, real
        try:
            self.tick(th, wait=1)
        finally:
            T.decide = saved
        self.assertEqual(th.level, 90)       # without the cap rule nothing would lower it

    def test_going_up_is_always_two_points_per_ten_seconds(self):
        th = self.make(smart_active_cap=40, smart_idle_cap=90)
        self.tick(th, idle=1, n=3)
        self.assertEqual(th.level, 40)
        seen = []
        for _ in range(40):
            self.tick(th, idle=300)
            seen.append(th.level)
        ups = [b - a for a, b in zip([40] + seen, seen) if b > a]
        self.assertTrue(ups and max(ups) <= 2, seen)
        self.assertEqual(seen[-1], 90)
        th.last_change = time.time() - 3          # less than 10 s: no step
        lv = th.level
        th.cfg["throttle"]["smart_idle_cap"] = 95
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, lv)

    def test_new_block_never_lifts_the_limit(self):
        th = self.make(smart_active_cap=80, smart_idle_cap=90)
        th.cfg["throttle"]["verify_boost"] = True
        self.tick(th, idle=1, n=5)
        self.assertEqual(th.level, 80)
        for ph in ("verifying", "awaiting_validated_parent_state", "importing"):
            th.last_change = time.time() - 60
            th.tick({"idle_s": 1, "others_cpu": 50.0, "phase": ph, "ncpu": 12}, True, True, threads=6)
            self.assertLessEqual(th.level, 80, ph)

    def test_resume_after_a_pause_starts_low_and_ramps(self):
        th = self.make(smart_active_cap=80, smart_idle_cap=90)
        th.paused, th.level, th.clear_since = True, 1, time.time() - 3600
        resumed = []
        th._resume = lambda lv, r: (resumed.append(lv), setattr(th, "paused", False), setattr(th, "level", lv),
                                    setattr(th, "last_change", time.time()))
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertTrue(resumed and resumed[0] <= 15, resumed)       # min level, then 2-point steps


class StopStaysStoppedTests(unittest.TestCase):
    def make(self):
        from siwdash import miner as M
        m = M.RealMiner.__new__(M.RealMiner)
        m.cfg = {"service": "siworld-miner.service"}
        got = {}
        m._start_job = lambda a, v, steps: (got.setdefault("steps", [s[0] for s in steps]), (True, "ok"))[1]
        return m, got

    def test_stop_also_disables_and_start_enables(self):
        m, got = self.make()
        m.control("service", "stop")
        self.assertEqual(got["steps"], ["systemctl stop", "systemctl disable"])
        m, got = self.make()
        m.control("service", "start")
        self.assertEqual(got["steps"], ["systemctl enable", "systemctl start"])

    def test_enable_disable_are_not_open_to_the_api(self):
        m, got = self.make()
        self.assertFalse(m.control("service", "disable")[0])
        self.assertFalse(m.control("service", "enable")[0])

    def test_desktop_diagnosis_asks_the_dashboard_before_restarting(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "desktop", "src-tauri", "src", "win.rs"), encoding="utf-8").read()
        # every start path of the desktop app goes through miner_on_hold (2.0.3, audit H3)
        hold = src[src.index("fn miner_on_hold"):src.index("fn ensure_mining")]
        for word in ("is-enabled", "disabled", "user_stopped", "paused", "HOLD"):
            self.assertIn(word, hold)
        i = src.index('if d.code == "miner_stopped"')
        self.assertLess(src.index("miner_on_hold", i), src.index("ensure_mining", i))
        setup = src[src.index("let port = install_miner("):src.index('p.run("service"')]
        self.assertLess(setup.index("miner_on_hold"), setup.index("ensure_mining"))
        pool = src[src.index("pub fn set_payout_address"):src.index("pub fn miner_status")]
        self.assertIn('was\\" = active', pool.replace('\\"', '\\"'))
        self.assertLess(pool.index("miner_on_hold"), pool.index("ensure_mining"))

class ReviewFindingTests(unittest.TestCase):
    def make(self, **kw):
        return _tt.SmartTickTests.make(self, **kw)

    def test_max_after_custom_is_not_held_at_the_old_cap(self):
        th = self.make()
        th.cfg["throttle"].update(profile="custom", custom_cap=60)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 60)
        th.cfg["throttle"]["profile"] = "max"
        for _ in range(40):
            th.last_change = time.time() - 11
            th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertIsNone(th.level)            # ramped up to "no limit", 2 points at a time

    def test_lowering_the_active_cap_while_gaming_is_followed_at_once(self):
        th = self.make(smart_active_cap=60, smart_idle_cap=90)
        for _ in range(3):
            th.last_change = time.time() - 11
            th.tick({"idle_s": 1, "gpu": 80, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 60)
        th.cfg["throttle"]["smart_active_cap"] = 55
        th.tick({"idle_s": 1, "gpu": 80, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 55)

    def test_coming_back_from_idle_still_glides_down(self):
        th = self.make(smart_active_cap=85, smart_idle_cap=95)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 95)
        th.tick({"idle_s": 1, "others_cpu": 0.0}, True, True)
        self.assertEqual(th.level, 93)

    def test_pause_survives_a_dashboard_restart(self):
        from siwdash.throttle import Throttle
        kv = {}
        class Store:
            def kv_get(self, k): return kv.get(k)
            def kv_set(self, k, v): kv[k] = v
        th = Throttle.__new__(Throttle)
        th.store, th.paused, th.stopped_by_throttle = Store(), True, True
        th.state, th.clear_since = {"hot_on": True, "temp_ema": 96.0}, None
        th._save_pause()
        th2 = Throttle({"throttle": tc()}, Store(), lambda *a, **k: None, lambda: None, lambda: None)
        self.assertTrue(th2.paused)
        self.assertTrue(th2.stopped_by_throttle)
        self.assertTrue(th2.state["hot_on"])            # the hysteresis survives too (audit M1)
        th2.paused = False
        th2._save_pause()
        th3 = Throttle({"throttle": tc()}, Store(), lambda *a, **k: None, lambda: None, lambda: None)
        self.assertFalse(th3.paused)

    def test_resume_starts_just_above_the_pause_level(self):
        th = self.make(smart_active_cap=80, smart_idle_cap=90)
        th.paused, th.level, th.clear_since = True, 1, time.time() - 3600
        got = []
        th._resume = lambda lv, r: got.append(lv)
        th.tick({"idle_s": 300, "others_cpu": 0.0}, True, True)
        self.assertEqual(got, [3])


if __name__ == "__main__":
    unittest.main()
