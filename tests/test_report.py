"""1.1.4 problem reports: small, anonymous, never the address/wallet, never break mining."""
import json
import threading
import unittest
from unittest import mock

from siwdash import report


SNAP = {
    "status": {"phase": "mining", "threads": 6, "randomx_mode": "fast", "local_height": 1019,
               "short_address": "si1pant7whzrl9x04phkaqcmhuwlhs3r0zslnmqdw5604u22fpgla5ds9hdp6u",
               "address_preview": "sivf1ahjyuzs…rdmjezpw", "hashrate": {"m1": 1257, "m10": 1254},
               "hardware": {"cpu_model": "Intel(R) Core(TM) i7-8700 CPU @ 3.20GHz", "logical_cores": 12,
                            "physical_cores": 6, "recommended_threads": 10, "total_memory_bytes": 33612304384}},
    "node": {"mesh_neighbors": 1},
    "network": {"tip": 1019},
    "system": {"proc": {"huge_pages_bytes": 5542772736}},
    "throttle": {"enabled": True, "status": "throttled", "profile": "custom", "cap": 65, "level": 63,
                 "reasons": ["cap"], "mechanism": "cgroup",
                 "metrics": {"source": "windows", "cpu_total": 43.9, "miner_cpu": 39.5, "others_cpu": 4.4, "cpu_temp": None, "gpu_temp": 39},
                 "check": {"state": "over_limit", "allowed_cpus": 3.78, "used_cpus": 6.2, "measured_pct": 100}},
}


class FakeStore:
    def __init__(self):
        self.kv = {}

    def kv_get(self, k, default=None):
        return self.kv.get(k, default)

    def kv_set(self, k, v):
        self.kv[k] = v


class ReportBodyTests(unittest.TestCase):
    def test_never_contains_the_address_or_wallet(self):
        raw = json.dumps(report.build(SNAP, "abc", []))
        for secret in ("si1pant7", "sivf1", "rdmjezpw", "address", "wallet"):
            self.assertNotIn(secret, raw)

    def test_failure_control_the_check_above_can_fail(self):
        # if an address ever slipped into the body the test above must catch it
        raw = json.dumps(dict(report.build(SNAP, "abc", []), leaked=SNAP["status"]["short_address"]))
        self.assertIn("si1pant7", raw)

    def test_setting_next_to_measured(self):
        b = report.build(SNAP, "abc", [{"code": "limit_not_holding"}])
        self.assertEqual(b["th"]["cap"], 65)
        self.assertEqual(b["check"], {"state": "over_limit", "allowed": 3.78, "used": 6.2, "measured_pct": 100})
        self.assertEqual(b["threads"], 6)
        self.assertEqual(b["problems"], [{"code": "limit_not_holding"}])

    def test_small(self):
        b = report.build(SNAP, "abc", [{"code": "x" * 40, "a": "y" * 60}] * 10)
        self.assertLess(len(json.dumps(b, separators=(",", ":"))), 4096)

    def test_empty_snapshot_does_not_crash(self):
        b = report.build({}, "abc", [])
        self.assertEqual(b["id"], "abc")


class ReporterTests(unittest.TestCase):
    def make(self, url="https://example.invalid/v1/report", enabled=True):
        cfg = {"report": {"enabled": enabled, "url": url, "interval_s": 300}}
        return report.Reporter(cfg, FakeStore(), lambda: SNAP, threading.Event())

    def test_install_id_is_random_and_stable(self):
        r = self.make()
        a = r.install_id()
        self.assertEqual(a, r.install_id())
        self.assertEqual(len(a), 32)
        self.assertNotEqual(a, self.make().install_id())

    def test_off_or_insecure_url_sends_nothing(self):
        with mock.patch.object(report.urllib.request, "urlopen") as op:
            self.assertFalse(self.make(enabled=False).send_once())
            self.assertFalse(self.make(enabled=False, url="").send_once())
            self.assertFalse(self.make(url="http://insecure.example/").send_once())
            op.assert_not_called()

    def test_empty_url_uses_the_project_receiver_and_obeys_its_interval(self):
        seen = {}

        class Ans:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                return b'{"interval": 600}'

        def fake(req, timeout):
            seen["url"], seen["body"] = req.full_url, json.loads(req.data)
            return Ans()
        r = self.make(url="")
        with mock.patch.object(report.urllib.request, "urlopen", side_effect=fake):
            self.assertTrue(r.send_once())
        self.assertEqual(seen["url"], report.DEFAULT_URL)
        self.assertTrue(report.DEFAULT_URL.startswith("https://"))
        self.assertEqual(r.interval(), 600)
        self.assertNotIn("sivf1", json.dumps(seen["body"]))
        self.assertTrue(r.view()["enabled"])
        self.assertFalse(self.make(url="", enabled=False).view()["enabled"])

    def test_network_failure_never_raises_and_keeps_problems(self):
        r = self.make(url="https://127.0.0.1:9/never")
        r.problem("limit_not_holding", used_cpus=6.2)
        self.assertFalse(r.send_once())
        self.assertEqual([p["code"] for p in r.problems], ["limit_not_holding"])
        self.assertFalse(r.last["ok"])

    def test_problem_codes_are_deduplicated_and_short(self):
        r = self.make()
        for _ in range(5):
            r.problem("limit_not_holding", text="z" * 500, obj={"a": 1})
        self.assertEqual(len(r.problems), 1)
        self.assertEqual(len(r.problems[0]["text"]), 60)
        self.assertNotIn("obj", r.problems[0])

    def test_interval_is_bounded(self):
        r = self.make()
        r.store.kv_set("report_interval", "5")
        self.assertEqual(r.interval(), report.MIN_INTERVAL)
        r.store.kv_set("report_interval", "999999999")
        self.assertEqual(r.interval(), report.MAX_INTERVAL)


    def test_a_broken_database_never_kills_the_reporter(self):
        r = self.make()

        def boom(*a, **k):
            raise RuntimeError("database is locked")
        r.store.kv_get = boom
        r.store.kv_set = boom
        r.problem("x")
        self.assertFalse(r.send_once())                 # failed, but no exception
        self.assertEqual([p["code"] for p in r.problems], ["x"])
        self.assertEqual(r.interval(), 300)

    def test_off_sends_nothing_keeps_nothing_and_is_not_a_failure(self):
        r = self.make(enabled=False)
        r.problem("x")
        self.assertIsNone(r.send_once())
        self.assertEqual(r.problems, [])

    def test_receiver_skipped_it_so_problems_are_kept(self):
        class Ans:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                return b'{"interval": 300, "ignored": true}'
        r = self.make()
        r.problem("limit_not_holding")
        with mock.patch.object(report.urllib.request, "urlopen", return_value=Ans()):
            self.assertTrue(r.send_once())
        self.assertEqual([p["code"] for p in r.problems], ["limit_not_holding"])


if __name__ == "__main__":
    unittest.main()


class DiagTests(unittest.TestCase):
    def test_diag_never_carries_address_or_home_folder(self):
        snap = dict(SNAP, status_error="cannot read /home/alice/.config/x for sivf1qqqqqqqqqqqqqqqqqq",
                    service={"active_state": "activating", "n_restarts": 7}, intentional_stop=True)
        body = report.build(snap, "a" * 32, [])
        txt = json.dumps(body)
        self.assertNotIn("alice", txt)
        self.assertNotIn("sivf1", txt)
        self.assertEqual(body["diag"]["restarts"], 7)
        self.assertTrue(body["diag"]["user_stop"])
        self.assertLess(len(txt), report.MAX_BYTES)
