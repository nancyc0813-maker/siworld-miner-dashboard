import glob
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

    def test_stops_survive_a_dashboard_restart(self):
        # 2.0.1 (owner 2026-12-11): a panel restart (local update) reset "stops in the last hour" to 1 while the
        # event log showed 17; the stops of the last hour are kept in the store and loaded again on start
        import tempfile, time as _t
        from siwdash.store import Store
        st = Store(os.path.join(tempfile.mkdtemp(), "h.db"))
        now = int(_t.time() * 1000)
        a = self.collector(); a.store = st
        seq = [(-600, "mining", 10), (-590, "awaiting_validated_parent_state", 10), (-560, "mining", 11),
               (-300, "awaiting_validated_parent_state", 11), (-270, "mining", 11)]
        for s, ph, h in seq:
            a.track_stop({"running": True, "phase": ph, "local_height": h}, now + s * 1000)
        b = self.collector(); b.store = st
        b._load_stops(now_ms=now)
        self.assertEqual(b.stops_view(now_ms=now), {"n": 2, "sec": 60, "nob_n": 1, "nob_sec": 30})
        # stops older than an hour are not loaded
        b2 = self.collector(); b2.store = st
        b2._load_stops(now_ms=now + 3600 * 1000)
        self.assertEqual(b2.stops_view(now_ms=now + 3600 * 1000)["n"], 0)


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
        c.control = lambda a, v, source="panel": (c.calls.append(a), (True, "started"))[1]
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


class OfficialResyncTests(unittest.TestCase):
    """The SIWORLD team's fix (e-mail 2026-12-10), exactly: only chain.redb, chain-control.redb and
    checkpoint-import.redb move into old-data-<time> next to them; nothing is deleted; miner.json is untouched."""

    def make(self, d, sub="node"):
        from siwdash import miner as M
        home = os.path.join(d, "siworld-miner")
        data = os.path.join(home, sub) if sub else home
        os.makedirs(data)
        for f in ("chain.redb", "chain-control.redb", "checkpoint-import.redb", "peers.redb"):
            open(os.path.join(data, f), "w").write(f)
        open(os.path.join(home, "miner.json"), "w").write('{"address": "sivf1x", "threads": 6}')
        m = M.RealMiner.__new__(M.RealMiner)
        m.home, m.env = home, {}
        m.cfg = {"service": "siworld-miner.service"}
        m.calls = []
        m._config_steps = lambda args, label=None: [("stop", lambda: (0, "", ""))]
        m._systemctl = lambda a: (m.calls.append(a), (0, "", ""))[1]
        m._is_active = lambda: False
        return M, m, home, data

    def test_moves_exactly_the_three_files_and_keeps_the_config(self):
        with tempfile.TemporaryDirectory() as d:
            M, m, home, data = self.make(d)
            with mock.patch.object(M, "run", return_value=(1, "", "")):     # pgrep: not running
                steps = dict(M.RealMiner._resync_steps(m))
                rc, out, _ = steps[[k for k in steps if "official fix" in k][0]]()
                steps["start miner"]()
            self.assertEqual(rc, 0, out)
            bk = glob.glob(os.path.join(data, "old-data-*"))
            self.assertEqual(len(bk), 1)
            self.assertEqual(sorted(os.listdir(bk[0])), ["chain-control.redb", "chain.redb", "checkpoint-import.redb"])
            self.assertTrue(os.path.exists(os.path.join(data, "peers.redb")))        # anything else stays
            self.assertEqual(open(os.path.join(home, "miner.json")).read(), '{"address": "sivf1x", "threads": 6}')
            self.assertEqual(m.calls, ["reset-failed", "start"])                     # a gave-up unit starts again

    def test_chain_in_the_miner_folder_itself(self):
        with tempfile.TemporaryDirectory() as d:
            M, m, home, data = self.make(d, sub="")
            self.assertEqual(M.RealMiner.chain_dirs(m), [home])

    def test_kept_copies_of_an_earlier_repair_are_not_chain_folders(self):
        with tempfile.TemporaryDirectory() as d:
            M, m, home, data = self.make(d, sub="")
            bk = os.path.join(home, "old-data-20261210-204040")
            os.makedirs(bk)
            open(os.path.join(bk, "chain.redb"), "w").write("x")
            self.assertEqual(M.RealMiner.chain_dirs(m), [home])

    def test_refuses_while_the_miner_runs(self):
        with tempfile.TemporaryDirectory() as d:
            M, m, home, data = self.make(d)
            with mock.patch.object(M, "run", return_value=(0, "123", "")):     # pgrep finds siworld-miner
                steps = dict(M.RealMiner._resync_steps(m))
                rc, _, err = steps[[k for k in steps if "official fix" in k][0]]()
            self.assertEqual(rc, 1)
            self.assertIn("still running", err)
            self.assertTrue(os.path.exists(os.path.join(data, "chain.redb")))

    def test_nothing_to_move(self):
        from siwdash import miner as M
        with tempfile.TemporaryDirectory() as d:
            m = M.RealMiner.__new__(M.RealMiner)
            m.home = d
            self.assertIsInstance(M.RealMiner._resync_steps(m), str)


class StartFailAutoResyncTests(unittest.TestCase):
    """Xeon E5-2686 case (2026-12-10): the miner exited with code 1 at every start until systemd gave up."""

    def make(self):
        return AutoResyncTests.make(self)

    def failed(self, **kw):
        s = {"service": {"active_state": "failed", "result": "exit-code", "n_restarts": 6},
             "intentional_stop": False, "setup": {"configured": True}}
        s.update(kw)
        return s

    def test_start_failure_runs_the_official_fix_once(self):
        c = self.make()
        self.assertTrue(c.auto_resync({}, now=1000, snap=self.failed()))
        self.assertEqual(c.calls, ["resync"])
        self.assertFalse(c.auto_resync({}, now=2000, snap=self.failed()))             # not again the same day

    def test_not_for_a_miner_the_user_stopped_or_a_running_one(self):
        c = self.make()
        self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed(intentional_stop=True)))
        self.assertFalse(c.auto_resync({}, now=1000, snap={"service": {"active_state": "active", "result": "success"}}))
        self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed(setup={"configured": False})))
        self.assertEqual(c.calls, [])

    def test_user_stop_is_remembered_beyond_ten_minutes(self):
        c = self.make()
        c.store.kv_set("user_stopped", 1)
        self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed()))
        c.store.kv_set("user_stopped", 0)
        self.assertTrue(c.auto_resync({}, now=1000, snap=self.failed()))

    def test_started_again_outside_the_dashboard_counts_as_started(self):
        # the desktop app / a reboot starts the miner without the Start button: the repair must work again later
        c = self.make()
        c.intentional_until = 0
        c.store.kv_set("user_stopped", 1)
        c._clear_user_stop({"active_state": "inactive"})
        self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed()))
        c._clear_user_stop({"active_state": "active"})
        self.assertTrue(c.auto_resync({}, now=1000, snap=self.failed()))

    def test_not_for_a_miner_the_throttle_stopped(self):
        c = self.make()
        self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed(throttle={"stopped_by_throttle": True})))

    def test_not_during_an_official_miner_update(self):
        c = self.make()
        c._miner_update_running = lambda: True
        self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed()))

    def test_event_says_when_the_repair_did_not_run(self):
        c = self.make()
        c.control = lambda a, v, source="panel": (False, "no chain.redb in the miner folder: nothing to move")
        c.auto_resync({}, now=1000, snap=self.failed())
        self.assertEqual(c.store.add_event.call_args[0][0], "auto_resync_skip")

    def test_once_per_pc_old_data_folder(self):
        c = self.make()
        with tempfile.TemporaryDirectory() as d:
            c.miner.home = d
            os.makedirs(os.path.join(d, "node", "old-data-20261210-190000"))
            self.assertFalse(c.auto_resync({}, now=1000, snap=self.failed()))



class ArchiveStateTests(unittest.TestCase):
    def test_counts_kept_and_source_files(self):
        from siwdash.collector import archive_block_events, archive_state
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "node"), os.path.join(d, "kept")
            os.makedirs(src)
            for i in range(3):
                open(os.path.join(src, "native-block-events-%d.jsonl" % i), "w").write("x" * 1000)
            open(os.path.join(src, "other.json"), "w").write("{}")
            archive_block_events(src, dst)
            st = archive_state(src, dst)
            self.assertEqual((st["src_files"], st["files"]), (3, 3))
            self.assertIsNotNone(st["last"])


class LightModeHintTests(unittest.TestCase):
    def test_light_mode_is_flagged_while_mining(self):
        c = Collector.__new__(Collector)
        c.cfg = {}
        kv = {}
        c.store = mock.Mock()
        c.store.kv_get.side_effect = kv.get
        c.store.kv_set.side_effect = kv.__setitem__
        st = {"running": True, "phase": "mining", "randomx_mode": "light", "threads": 14,
              "hardware": {"total_memory_bytes": 11.7 * 1024 ** 3, "recommended_threads": 14}}
        h = Collector.health_view(c, st, 100, 100)
        self.assertEqual(h["light_mode"]["linux_gb"], 11.7)
        st["randomx_mode"] = "fast"
        self.assertNotIn("light_mode", Collector.health_view(c, st, 100, 100))


class RecommendTests(unittest.TestCase):
    """1.1.7 (owner): set a new install up for its PC once; afterwards only suggest."""

    def test_threads_capped_by_the_cache(self):
        from siwdash.collector import recommend
        r = recommend({"hardware": {"recommended_threads": 10, "recommended_mode": "fast"}}, l3_kib=12 * 1024)
        self.assertEqual((r["threads"]["value"], r["threads"]["why"]), (6, "cache"))
        self.assertEqual(r["randomx"]["value"], "fast")
        self.assertNotIn("max_temp_c", r)

    def test_official_when_the_cache_holds_more(self):
        from siwdash.collector import recommend
        r = recommend({"hardware": {"recommended_threads": 4}}, l3_kib=32 * 1024)
        self.assertEqual((r["threads"]["value"], r["threads"]["why"]), (4, "official"))

    def test_temperature_limit_by_vendor(self):
        from siwdash.collector import recommend
        self.assertEqual(recommend({"hardware": {"cpu_model": "AMD Ryzen 5 5500U"}}, None, True)["max_temp_c"]["value"], 90)
        self.assertEqual(recommend({"hardware": {"cpu_model": "Intel(R) Core(TM) i7-8700"}}, None, True)["max_temp_c"]["value"], 95)


class AutoTuneTests(unittest.TestCase):
    def make(self):
        c = AutoResyncTests.make(self)

        class Cfg(dict):
            saved = 0

            def save(self):
                Cfg.saved += 1
        c.cfg = Cfg(throttle={"max_temp_c": 95})
        return c

    def snap(self, threads=10, rec=6, temp=None):
        r = {"threads": {"value": rec}}
        if temp:
            r["max_temp_c"] = {"value": temp}
        return {"status": {"running": True, "phase": "mining", "threads": threads, "local_height": 100, "tip": 100,
                           "hardware": {"recommended_threads": 10}}, "recommend": r}

    def test_existing_installs_are_never_changed(self):
        c = self.make()
        self.assertFalse(c.auto_tune(self.snap()))
        self.assertEqual(c.calls, [])

    def test_new_install_is_tuned_once(self):
        c = self.make()
        c.store.kv_set("auto_tune", "pending")
        self.assertTrue(c.auto_tune(self.snap()))
        self.assertEqual(c.calls, ["threads"])
        self.assertFalse(c.auto_tune(self.snap()))           # only once
        self.assertEqual(c.calls, ["threads"])

    def test_waits_for_the_miner(self):
        c = self.make()
        c.store.kv_set("auto_tune", "pending")
        self.assertFalse(c.auto_tune({"status": {"running": True, "phase": "unconfigured"}, "recommend": {}}))
        self.assertEqual(c.store.kv_get("auto_tune"), "pending")

    def test_not_during_the_first_sync_or_before_the_hardware_is_known(self):
        c = self.make()
        c.store.kv_set("auto_tune", "pending")
        snap = self.snap()
        snap["status"]["local_height"] = 0                 # first sync
        self.assertFalse(c.auto_tune(snap))
        snap = self.snap()
        snap["status"]["hardware"] = {}
        self.assertFalse(c.auto_tune(snap))
        self.assertEqual((c.calls, c.store.kv_get("auto_tune")), ([], "pending"))

    def test_installer_flag_makes_a_new_install_pending(self):
        import tempfile as _t
        c = self.make()
        d = _t.mkdtemp()
        open(os.path.join(d, "auto-tune-pending"), "w").close()
        c.cfg = mock.Mock(data_dir=d)
        flag = os.path.join(d, "auto-tune-pending")
        c._pickup_install_flag()
        self.assertEqual(c.store.kv_get("auto_tune"), "pending")
        self.assertFalse(os.path.exists(flag))

    def test_amd_temperature_limit_on_a_new_install(self):
        c = self.make()
        c.store.kv_set("auto_tune", "pending")
        c.auto_tune(self.snap(threads=6, rec=6, temp=90))
        self.assertEqual(c.cfg["throttle"]["max_temp_c"], 90)
        self.assertEqual(c.calls, [])                         # threads already right


class HistoryTempTests(unittest.TestCase):
    def test_temperature_is_kept_in_history(self):
        import tempfile as _t
        from siwdash.store import Store
        st = Store(os.path.join(_t.mkdtemp(), "h.db"))
        import time as _time
        now = int(_time.time() * 1000)
        st.add_sample({"ts": now - 1000, "cpu": 40, "temp": 91.0, "temp_avg": 86.5})
        rows = st.history(60, 10)["rows"]
        self.assertEqual((rows[-1]["temp_max"], rows[-1]["temp_avg"]), (91.0, 86.5))


class SourceAndSampleTests(unittest.TestCase):
    def test_automatic_actions_say_so(self):
        c = AutoResyncTests.make(self)
        seen = []
        c.control = lambda a, v, source="panel": (seen.append((a, source)), (True, "ok"))[1]
        c.auto_resync({}, now=1000, snap=StartFailAutoResyncTests.failed(StartFailAutoResyncTests()))
        self.assertEqual(seen, [("resync", "auto")])

    def test_control_event_carries_its_source(self):
        c = AutoResyncTests.make(self)
        c.snapshot = {"status": {}}
        c.intentional_until = 0
        c.miner.control.return_value = (True, "ok")
        Collector.control(c, "threads", "6", source="auto")
        self.assertEqual(c.store.add_event.call_args[0][2]["source"], "auto")

    def test_sample_keeps_the_temperature(self):
        c = AutoResyncTests.make(self)
        c._pow_prev = None
        c.snapshot = {}
        c.track_stop = lambda *a: None
        c.broadcast = lambda *a: None
        snap = {"ts": 1, "status": {}, "service": {}, "system": {"mem": {}, "cpu_total": 40, "proc": {"rss": 1}}, "network": {"tip": 5},
                "throttle": {"enabled": True, "status": "throttled", "paused": False, "level": 90, "cpu_temp_avg": 86.5,
                             "metrics": {"cpu_temp": 91.0, "cpu_total": 50, "others_cpu": 3}}}
        Collector.record(c, snap)
        s = c.store.add_sample.call_args[0][0]
        self.assertEqual((s["temp"], s["temp_avg"]), (91.0, 86.5))
