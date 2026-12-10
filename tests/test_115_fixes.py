"""1.1.5: sync-stuck alert only when really behind, 'no block for a long time' alert, the real (wall-time)
hashrate, and counting the miner's stops between blocks."""
import collections
import copy
import os
import tempfile
import unittest
from unittest import mock

from siwdash import alerts, config, store
from siwdash.collector import Collector


class FakeStore:
    def __init__(self):
        self.events = []

    def add_event(self, kind, severity="info", data=None, ts=None):
        self.events.append((kind, data))
        return {"kind": kind, "data": data}


def make_alerts():
    cfg = {"alerts": copy.deepcopy(config.DEFAULTS["alerts"])}
    cfg["alerts"]["windows_toast"] = False
    cfg["alerts"]["telegram"] = {"enabled": False}
    st = FakeStore()
    a = alerts.Alerts(cfg, st, lambda *a: None)
    return a, st


def rules_sent(st):
    return [d.get("rule") for k, d in st.events if k == "alert"]


def snap(h, tip, sync="caught_up", phase="mining", est=None, blocks=None):
    return {"status": {"running": True, "local_height": h, "sync_status": sync, "phase": phase, "connections": 2},
            "service": {"active_state": "active"}, "network_tip": tip,
            "economics": {"estimate": {"seconds_per_block": est} if est else None, "blocks": blocks or []}}


class SyncStuckTests(unittest.TestCase):
    def run_seq(self, seq):
        a, st = make_alerts()
        with mock.patch.object(alerts.time, "time") as t:
            for now, s in seq:
                t.return_value = now
                a.evaluate(s)
        return rules_sent(st)

    def test_quiet_network_then_a_new_header_is_not_stuck(self):
        # 2026-12-09 03:33: no block for 20+ minutes, then a header arrives -> briefly "behind" for seconds
        T = 100_000   # real clocks are never 0
        seq = [(T + t, snap(782, 782)) for t in range(0, 1500, 10)]
        seq += [(T + 1500 + t, snap(782, 783, sync="awaiting_validated_parent_state", phase="awaiting_validated_parent_state")) for t in range(0, 12, 2)]
        seq += [(T + 1515, snap(783, 783))]
        self.assertNotIn("sync_stuck", self.run_seq(seq))

    def test_really_behind_for_twenty_minutes_is_stuck(self):
        T = 100_000
        seq = [(T + t, snap(1008, 1009, sync="waiting_for_current_peer_tip", phase="networking")) for t in range(0, 1300, 10)]
        self.assertIn("sync_stuck", self.run_seq(seq))


class NoBlockTests(unittest.TestCase):
    def test_alert_only_when_unlikely(self):
        a, st = make_alerts()
        with mock.patch.object(alerts.time, "time") as t:
            last = [{"ts": int((10_000 - 2_500) * 1000)}]
            t.return_value = 5_000.0                             # mining since before that block
            a.evaluate(snap(5, 5, est=1000, blocks=last))
            t.return_value = 10_000.0
            a.evaluate(snap(5, 5, est=1000, blocks=last))       # 2.5x expected: 8% chance, no alert
            self.assertNotIn("no_block", rules_sent(st))
            t.return_value = 10_600.0                            # 3.1x expected: ~4.5% chance
            a.evaluate(snap(5, 5, est=1000, blocks=last))
        self.assertIn("no_block", rules_sent(st))
        body = [d["body"] for k, d in st.events if k == "alert" and d["rule"] == "no_block"][0]
        self.assertIn("0.9 小時", body)


class EffectiveHashrateTests(unittest.TestCase):
    def test_wall_time_rate_counts_the_stops(self):
        with tempfile.TemporaryDirectory() as d:
            s = store.Store(os.path.join(d, "h.db"))
            import time as _t
            now = int(_t.time() * 1000)
            # 10 samples of 10 s: 8 with 1000 H/s of hashing, 2 stopped (no hashes)
            for i in range(10):
                s.add_sample({"ts": now - (10 - i) * 10000, "pow_d": 10000 if i < 8 else 0, "dt_ms": 10000})
            rate, cov = s.avg_effective(3600)
        self.assertAlmostEqual(rate, 800.0)
        self.assertAlmostEqual(cov, 100.0)


class StopTests(unittest.TestCase):
    def collector(self):
        c = Collector.__new__(Collector)
        c.stops = collections.deque(maxlen=600)
        c._stop_open = None
        return c

    def test_stops_with_and_without_a_new_block(self):
        c = self.collector()
        t0 = 10_000_000
        seq = [(0, "mining", 1175), (2, "awaiting_validated_parent_state", 1175), (32, "preparing", 1175), (38, "mining", 1175),
               (60, "awaiting_validated_parent_state", 1175), (80, "preparing", 1176), (90, "mining", 1176)]
        for s, ph, h in seq:
            c.track_stop({"running": True, "phase": ph, "local_height": h}, t0 + s * 1000)
        v = c.stops_view(now_ms=t0 + 100_000)
        self.assertEqual(v, {"n": 2, "sec": 66, "nob_n": 1, "nob_sec": 36})


if __name__ == "__main__":
    unittest.main()


class AutoResyncTests(unittest.TestCase):
    def make(self):
        c = Collector.__new__(Collector)
        c.cfg = {"auto_resync_minutes": 90}
        kv = {}
        c.store = mock.Mock()
        c.store.kv_get.side_effect = kv.get
        c.store.kv_set.side_effect = kv.__setitem__
        c.store.add_event.return_value = {}
        c.broadcast = lambda *a: None
        c.miner = mock.Mock(job=None, home="/nonexistent/siworld-node")
        c.calls = []
        c.control = lambda a, v: (c.calls.append(a), (True, "started"))[1]
        return c

    def test_only_after_the_wait_and_once_a_day(self):
        c = self.make()
        self.assertFalse(c.auto_resync({"stuck_h0": {"minutes": 45}}, now=1000))      # first sync can take 30-40 min
        self.assertFalse(c.auto_resync({}, now=1000))                                  # not stuck (or stopped by user)
        self.assertTrue(c.auto_resync({"stuck_h0": {"minutes": 95}}, now=2000))
        self.assertFalse(c.auto_resync({"stuck_h0": {"minutes": 200}}, now=2000 + 3600))   # not again the same day
        self.assertTrue(c.auto_resync({"stuck_h0": {"minutes": 200}}, now=2000 + 90000))
        self.assertEqual(c.calls, ["resync", "resync"])

    def test_never_while_another_action_runs(self):
        c = self.make()
        c.miner.job = {"state": "running"}
        self.assertFalse(c.auto_resync({"stuck_h0": {"minutes": 120}}, now=5000))

    def test_only_once_per_pc(self):
        c = self.make()
        with tempfile.TemporaryDirectory() as d:
            c.miner.home = os.path.join(d, "node")
            os.makedirs(c.miner.home + ".stuck-20261210-120000")
            self.assertFalse(c.auto_resync({"stuck_h0": {"minutes": 500}}, now=500000))

    def test_off_when_set_to_zero(self):
        c = self.make()
        c.cfg["auto_resync_minutes"] = 0
        self.assertFalse(c.auto_resync({"stuck_h0": {"minutes": 500}}, now=5000))


class ResyncKeepsThreadsTests(unittest.TestCase):
    def test_threads_step_keeps_the_users_setting(self):
        import json as _json
        from siwdash import miner as M
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, "node")
            os.makedirs(home)
            addr = "sivf1" + "q" * 100
            with open(os.path.join(home, "miner.json"), "w") as f:
                _json.dump({"address": addr, "reward_mode": "voyager", "threads": 4}, f)
            m = M.RealMiner.__new__(M.RealMiner)
            m.home, m.env = home, {}
            m.cfg = mock.Mock(miner_bin="/bin/true")
            m.status = lambda: ({"hardware": {"recommended_threads": 10}}, None)
            m._config_steps = lambda args, label=None: [("stop", lambda: (0, "", ""))]
            m._systemctl = lambda a: (0, "", "")
            with mock.patch.object(M, "validate_address", return_value=(True, "")), \
                 mock.patch.object(M, "run", return_value=(0, "", "")) as run:
                steps = M.RealMiner._resync_steps(m)
                dict(steps)["threads = same as before"]()
            self.assertEqual(run.call_args[0][0][-1], "4")
