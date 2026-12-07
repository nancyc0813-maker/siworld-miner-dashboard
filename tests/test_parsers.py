import json
import os
import unittest

from siwdash import economics, parsers

F = os.path.join(os.path.dirname(__file__), "fixtures")


def fx(name):
    with open(os.path.join(F, name), encoding="utf-8") as f:
        return f.read()


class StatusTests(unittest.TestCase):
    def test_status_json_running(self):
        s = parsers.parse_status_json(fx("status_running.json"))
        self.assertEqual(s["phase"], "mining")
        self.assertTrue(s["running"])
        self.assertEqual(s["local_height"], 390)
        self.assertEqual(s["hashrate"], {"current": 1166, "m1": 1169, "m10": 1131})
        self.assertEqual(s["threads"], 10)
        self.assertEqual(s["randomx_mode"], "fast")
        self.assertEqual(s["hardware"]["maximum_threads"], 11)
        self.assertEqual(s["watchdog_restarts"], 1)
        self.assertIsNone(s["last_mined_unix_ms"])

    def test_status_json_stopped_has_nulls(self):
        s = parsers.parse_status_json(fx("status_stopped.json"))
        self.assertFalse(s["running"])
        self.assertEqual(s["hashrate"], {"current": None, "m1": None, "m10": None})
        self.assertIsNone(s["local_height"])

    def test_status_text_matches_json(self):
        t = parsers.parse_status_text(fx("status_running.txt"))
        j = parsers.parse_status_json(fx("status_running.json"))
        for k in ("local_height", "connections", "threads", "randomx_mode", "watchdog_restarts", "checkpoint_height"):
            self.assertEqual(t[k], j[k], k)
        self.assertEqual(t["hashrate"], j["hashrate"])
        self.assertEqual(t["phase"], "mining")

    def test_status_text_unavailable(self):
        t = parsers.parse_status_text(fx("status_stopped.txt"))
        self.assertEqual(t["phase"], "stopped")
        self.assertFalse(t["running"])
        self.assertIsNone(t["local_height"])
        self.assertEqual(t["hashrate"], {"current": None, "m1": None, "m10": None})
        self.assertIsNone(t["randomx_mode"])


class OtherParsers(unittest.TestCase):
    def test_systemctl(self):
        s = parsers.parse_systemctl_show(fx("systemctl_show.txt"))
        self.assertEqual(s["active_state"], "active")
        self.assertEqual(s["main_pid"], 279)
        self.assertEqual(s["n_restarts"], 0)

    def test_journal(self):
        j = parsers.parse_journal_json(fx("journal.jsonl"))
        self.assertEqual(len(j), 3)
        self.assertEqual(j[0]["ts_ms"], 1796633578480)
        self.assertEqual(j[2]["msg"], "hi")
        self.assertEqual(j[2]["level"], "err")

    def test_miner_log(self):
        lines = [parsers.parse_miner_log_line(l) for l in fx("miner.log").splitlines()]
        self.assertEqual(lines[0]["reward_mode"], "voyager")
        self.assertEqual(lines[1]["threads"], 10)
        self.assertEqual(lines[2]["event"], "mining_pow_counter_stalled")
        self.assertEqual(lines[2]["fields"]["phase"], "awaiting_validated_parent_state")
        self.assertTrue(parsers.is_watchdog_event(lines[2]))
        self.assertIsNone(parsers.parse_miner_log_line("   "))

    def test_block_events(self):
        evs = [parsers.parse_block_event(l) for l in fx("block_events.jsonl").splitlines()]
        self.assertIsNone(evs[-1])
        self.assertEqual(evs[1]["kind"], "native-block-durably-accepted")
        self.assertEqual(evs[1]["height"], 390)
        self.assertEqual(evs[1]["ts_ms"], 1796639983102)

    def test_service_status(self):
        s = parsers.parse_service_status(json.loads(fx("service_status.json")))
        self.assertEqual(s["peer_tip"], 390)
        self.assertEqual(s["mesh_neighbors"], 1)
        self.assertEqual(s["pow_restarts"], 1)
        self.assertEqual(s["cumulative_work"], 1125798743)
        self.assertEqual(parsers.parse_service_status(None), {})

    def test_mining_stats(self):
        d = json.loads(fx("mining_stats.json"))
        s = parsers.parse_mining_stats(d, {"network": d["network"], "genesis": d["genesis"]})
        self.assertAlmostEqual(s["expected_hashes_per_block"], 5301225.45, places=1)
        self.assertAlmostEqual(s["network_hashrate"], 17670.75, places=1)
        with self.assertRaises(ValueError):
            parsers.parse_mining_stats(d, {"network": "0" * 64})
        with self.assertRaises(ValueError):
            parsers.parse_mining_stats({"version": 2})

    def test_proc(self):
        a = parsers.parse_proc_stat("cpu  100 0 100 800 0 0 0 0 0 0\ncpu0 50 0 50 400 0 0 0 0 0 0\n")
        b = parsers.parse_proc_stat("cpu  200 0 200 800 0 0 0 0 0 0\ncpu0 100 0 100 400 0 0 0 0 0 0\n")
        self.assertEqual(parsers.cpu_percent(a, b)["cpu"], 100.0)
        m = parsers.parse_meminfo("MemTotal:       32823536 kB\nMemAvailable:   23525856 kB\n")
        self.assertEqual(m["total"], 32823536 * 1024)


class EconomicsTests(unittest.TestCase):
    """Reference numbers are quoted in the SIWORLD whitepaper, section 6."""

    def test_initial_split(self):
        s = economics.split(1)
        self.assertEqual(s, {"subsidy": 3_394_524_515, "dev_fund": 407_342_941, "holder_pool": 101_835_735, "miner_base": 2_885_345_839})

    def test_voyager(self):
        v = economics.voyager(1)
        self.assertEqual(v["burn"], 144_267_291)
        self.assertEqual(v["available"], 2_164_009_381)
        self.assertEqual(v["available_at"], 25)

    def test_holder(self):
        h = economics.holder(1, 4032 * 10 ** 8)
        self.assertEqual(h["locked_each"], 288_534_583)
        self.assertEqual(h["available"], 1_831_207_507)

    def test_decay_and_tail(self):
        self.assertEqual(economics.subsidy(4032), economics.R0)
        self.assertLess(economics.subsidy(4033), economics.R0)
        self.assertEqual(economics.subsidy(2_274_049), 10 ** 8)
        self.assertGreater(economics.subsidy(2_274_048), 10 ** 8)
        self.assertEqual(economics.subsidy(0), 0)

    def test_estimate(self):
        e = economics.estimate(1166, 5301225.45, 390, 238.4)
        self.assertAlmostEqual(e["seconds_per_block"] / 60, 75.78, places=1)
        self.assertIsNone(economics.estimate(None, 1, 1))


if __name__ == "__main__":
    unittest.main()
