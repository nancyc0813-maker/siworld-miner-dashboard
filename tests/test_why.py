"""Why the overview says the PC is not mining (siwdash/why.py): the desktop app's diagnosis codes, from the snapshot."""
import os
import re
import unittest

from siwdash import parsers
from siwdash.why import not_mining

ROOT = os.path.join(os.path.dirname(__file__), "..")
FIX = os.path.join(ROOT, "tests", "fixtures")
WEB = os.path.join(ROOT, "siwdash", "web")


def _read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def snap(status=None, **kw):
    s = {"status": status, "service": {"active_state": "active"}, "throttle": {"paused": False, "reasons": []},
         "network_tip": 500, "user_stopped": False, "intentional_stop": False, "job": None,
         "setup": {"configured": True}}
    s.update(kw)
    return s


def mining(**kw):
    st = {"running": True, "phase": "mining", "sync_status": "caught_up", "connections": 2, "local_height": 499,
          "production_failure": None, "stall_alarm": None}
    st.update(kw)
    return st


class WhyTests(unittest.TestCase):
    def code(self, s):
        r = not_mining(s)
        return None if r is None else (r["code"], r["by"])

    def test_mining_is_none(self):
        self.assertIsNone(not_mining(snap(mining())))
        # real status from the official miner
        st = parsers.parse_status_json(_read(FIX, "status_running.json"))
        self.assertIsNone(not_mining(snap(st, network_tip=st.get("local_height"))))

    def test_between_blocks_is_still_mining(self):
        # diag.rs: caught up, only stopped for a moment between two blocks
        s = snap(mining(phase="awaiting_validated_parent_state", sync_status="awaiting_validated_parent_state"))
        self.assertIsNone(not_mining(s))
        # far behind and waiting: that is syncing
        s = snap(mining(phase="awaiting_validated_parent_state", sync_status="awaiting_validated_parent_state",
                        local_height=300))
        r = not_mining(s)
        self.assertEqual((r["code"], r["h"], r["tip"], r["pct"]), ("syncing", 300, 500, 60.0))

    def test_user_stop_offers_start(self):
        r = not_mining(snap(mining(running=False, phase="stopped"), user_stopped=True,
                            service={"active_state": "inactive"}))
        self.assertEqual((r["code"], r["by"], r["action"]), ("miner_stopped", "user", "start"))

    def test_user_stop_wins_over_everything(self):
        st = mining(running=False, hardware={"effective_available_memory_bytes": 4 * 1024 ** 3})
        s = snap(st, user_stopped=True, throttle={"paused": True, "reasons": ["cpu_hot"]})
        self.assertEqual(self.code(s), ("miner_stopped", "user"))

    def test_throttle_pause(self):
        # quota pause: the process still runs and says "mining", but the dashboard holds it at ~1 %
        r = not_mining(snap(mining(), throttle={"paused": True, "reasons": ["cpu_hot", "made_up"], "resume_in_s": 40}))
        self.assertEqual((r["code"], r["by"], r["action"]), ("miner_stopped", "throttle", None))
        self.assertEqual(r["reasons"], ["cpu_hot"])          # codes without wording are dropped
        self.assertEqual(r["resume_in_s"], 40)
        # stop-pause: the service is down by the tool
        s = snap(mining(running=False), service={"active_state": "inactive"},
                 throttle={"paused": True, "stopped_by_throttle": True, "reasons": ["schedule_pause"]})
        self.assertEqual(self.code(s), ("miner_stopped", "throttle"))

    def test_applying_a_setting(self):
        s = snap(mining(running=False), job={"state": "running"}, intentional_stop=True,
                 service={"active_state": "inactive"})
        self.assertEqual(self.code(s), ("miner_stopped", "restart"))
        # intentional_stop lasts 10 minutes: once the job is over, a stopped miner is a real stop
        s = snap(mining(running=False), job={"state": "ok"}, intentional_stop=True, service={"active_state": "failed"})
        r = not_mining(s)
        self.assertEqual((r["code"], r["by"], r["failed"], r["action"]), ("miner_stopped", None, True, "start"))

    def test_low_memory(self):
        st = mining(running=False, hardware={"effective_available_memory_bytes": 8_000_000_000})
        r = not_mining(snap(st, service={"active_state": "failed"}))
        self.assertEqual((r["code"], r["gb"], r["action"]), ("low_wsl_memory", 7.5, "start"))
        # enough memory: a plain stop
        st = mining(running=False, hardware={"effective_available_memory_bytes": 24 * 1024 ** 3})
        self.assertEqual(self.code(snap(st, service={"active_state": "inactive"})), ("miner_stopped", None))

    def test_unknown_and_not_installed(self):
        self.assertEqual(self.code(snap(None)), ("unknown", None))
        self.assertEqual(self.code(snap(None, setup={"configured": False})), ("not_installed", None))
        self.assertEqual(self.code(snap(None, service={"active_state": "activating"})), ("syncing", None))

    def test_failure_and_peers(self):
        s = snap(mining(phase="production_failed", sync_status="behind", production_failure="proof_timeout"))
        self.assertEqual(self.code(s), ("miner_failure", None))
        self.assertEqual(self.code(snap(mining(phase="syncing", sync_status="behind", stall_alarm="yes"))),
                         ("miner_failure", None))
        s = snap(mining(phase="waiting_for_current_peer_tip", sync_status="behind", connections=0))
        self.assertEqual(self.code(s), ("no_peers", None))
        # diag.rs: mining wins over stale warnings (old failure text, 0 peers for a moment)
        self.assertIsNone(not_mining(snap(mining(connections=0, production_failure="old"))))

    def test_starting(self):
        r = not_mining(snap(mining(phase="starting", sync_status=None, local_height=None)))
        self.assertEqual((r["code"], r["starting"]), ("syncing", True))
        r = not_mining(snap(mining(phase="syncing", sync_status="behind", local_height=120)))
        self.assertEqual((r["code"], r["starting"], r["pct"]), ("syncing", False, 24.0))

    def test_no_address_in_result(self):
        st = mining(running=False, address_preview="sivf1abc", short_address="si1pabc")
        self.assertNotIn("sivf1", repr(not_mining(snap(st, service={"active_state": "inactive"}))))

    def test_demo_simulation(self):
        from siwdash.demo import DemoMiner
        m = DemoMiner({})
        for state, code in (("syncing", "syncing"), ("no_peers", "no_peers"), ("failure", "miner_failure")):
            self.assertTrue(m.simulate(state))
            st, _ = m.status()
            self.assertEqual(not_mining(snap(st, network_tip=m.height()))["code"], code, state)
        self.assertTrue(m.simulate("low_memory"))
        st, _ = m.status()
        self.assertEqual(not_mining(snap(st, service=m.service()))["code"], "low_wsl_memory")
        self.assertFalse(m.simulate("bogus"))
        self.assertTrue(m.simulate(""))
        st, _ = m.status()
        self.assertIsNone(not_mining(snap(st, network_tip=m.height())))


class WhyUiTests(unittest.TestCase):
    def setUp(self):
        self.html, self.app, self.i18n = _read(WEB, "index.html"), _read(WEB, "app.js"), _read(WEB, "i18n.js")

    def test_banner_is_on_the_overview(self):
        i = self.html.index('id="whyBox"')
        sec = self.html.rfind("<section", 0, i)
        self.assertIn('data-page="overview"', self.html[sec:i])
        self.assertLess(i, self.html.index('id="mined"'))      # above the earnings band

    def test_every_text_exists_in_every_language(self):
        keys = set(re.findall(r"'(why_[a-z_]+|earn_idle|mined_idle|st_paused)'", self.app))
        keys |= set(re.findall(r'data-i18n="(why_[a-z_]+|earn_idle|mined_idle)"', self.html))
        # keys built from the diagnosis code: every code why.py returns has a title and a text
        for code in ("low_wsl_memory", "no_peers", "miner_failure", "not_installed", "unknown"):
            keys |= {"why_t_" + code, "why_b_" + code}
        self.assertGreater(len(keys), 25)
        for k in sorted(keys):
            self.assertEqual(len(re.findall(r'(?:^|[\s{,])%s:"' % k, self.i18n)), 3, k)

    def test_no_raw_codes_shown(self):
        body = self.app[self.app.index("function whyView"):self.app.index("function renderWhy")]
        # the cause code only picks a text; it is never written to the page
        self.assertNotRegex(body, r"(title|body) = [^;]*nm\.(code|by)\b(?!\s*===)")
        self.assertIn("has('rs_' + r)", body)                  # throttle reasons only with a label

    def test_reward_card_empty_state(self):
        self.assertIn('id="earnEmpty"', self.html)
        self.assertRegex(self.app, r"\$\('#earnBig'\)\.hidden = \$\('#splitBar'\)\.hidden = \$\('#splitLegend'\)\.hidden = !!v")


if __name__ == "__main__":
    unittest.main()
