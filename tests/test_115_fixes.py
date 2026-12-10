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
