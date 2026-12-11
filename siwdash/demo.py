"""Simulated miner for screenshots and trying the UI without a miner. All values are fake."""
import math
import random
import threading
import time

from . import parsers

DEMO_NETWORK = "d38a665e4751c7cb6153ad56df86426303121524edca5158b8d60b4fc53b638f"
DEMO_GENESIS = "38a0af36230754d4b5802e1743da29e4fe8cddec4dc252c0c4cb2307d74c8068"


def _hex(n=64):
    return "".join(random.choice("0123456789abcdef") for _ in range(n))


class DemoMiner:
    demo = True

    def __init__(self, cfg):
        self.cfg = cfg
        self.t0 = time.time() - 6 * 3600 - 1234
        self.height0 = 1840
        self.active = True
        self.threads = 10
        self.rx = "fast"
        self.mined = 2
        self.watchdog = 1
        self.restarts = 0
        self.run_id = _hex()
        self.job = None
        self.job_lock = threading.Lock()
        self.pending_logs = []
        self.last_block_h = None
        self._journal_sent = False
        self.found_heights = [self.height0 + 31, self.height0 + 86]
        self.sim = None     # demo only: simulate a not-mining cause for screenshots (see simulate())

    def height(self):
        return self.height0 + int((time.time() - self.t0) / 238) + getattr(self, 'bonus', 0)

    def hashrate(self, t=None):
        t = t or time.time()
        if not self.active:
            return None
        base = 116.5 * self.threads * getattr(self, "level_factor", 1.0)
        return max(1, round(base + 25 * math.sin(t / 300) * min(1, base / 1000) + random.uniform(-18, 18) * min(1, base / 1000)))

    def status(self):
        h = self.height()
        hr = self.hashrate()
        st = {
            "phase": "mining" if self.active else "stopped", "running": self.active, "ready": self.active,
            "ready_reason": "ready" if self.active else None, "reward_mode": "voyager",
            "sync_status": "caught_up" if self.active else None, "local_height": h if self.active else None,
            "tip": _hex() if self.active else None, "checkpoint_height": (h // 30) * 30 if self.active else None,
            "connections": (2 if int(time.time() / 600) % 3 else 3) if self.active else None,
            "hashrate": {"current": hr, "m1": hr and round(hr * 0.997), "m10": hr and round(hr * 0.985)},
            "pow_attempts": int((time.time() - self.t0) * 1150) if self.active else None,
            "threads": self.threads if self.active else None, "randomx_mode": self.rx if self.active else None,
            "randomx_preference": "auto", "randomx_reason": "fast_mode_threshold_met",
            "miner_rss_bytes": 8_233_517_056 if self.active else None,
            "session_mined_blocks": self.mined if self.active else None,
            "session_last_mined_height": self.found_heights[-1] if self.active else None,
            "last_mined_unix_ms": int((self.t0 + (self.found_heights[-1] - self.height0) * 238) * 1000),
            "watchdog_restarts": self.watchdog, "watchdog_waiting": False, "stall_alarm": None,
            "production_failure": None, "network_id": DEMO_NETWORK, "run_id": self.run_id,
            "short_address": "si1pdemo0000000000000000000000000000000000000000000000000000",
            "address_preview": "sivf1demo000…00000demo", "proof_retention": {"enabled": True, "pruned_through": h - 158},
            "source": "demo",
            "hardware": {"cpu_model": "Demo CPU @ 3.20GHz", "physical_cores": 6, "logical_cores": 12,
                         "available_cpus": 12, "maximum_threads": 11, "recommended_threads": 10,
                         "recommended_mode": "fast", "mode_reason": "fast_mode_threshold_met",
                         "total_memory_bytes": 33_612_300_288, "available_memory_bytes": 24_090_476_544,
                         "effective_available_memory_bytes": 24_090_476_544, "fast_memory_bytes": 12_884_901_888},
        }
        sim = self.sim if self.active else None
        if sim == "no_peers":
            st.update(phase="waiting_for_current_peer_tip", sync_status="behind", connections=0, local_height=h - 40,
                      hashrate={"current": None, "m1": None, "m10": None})
        elif sim == "syncing":
            st.update(phase="syncing", sync_status="behind", local_height=h - 312,
                      hashrate={"current": None, "m1": None, "m10": None})
        elif sim == "failure":
            st.update(phase="production_failed", production_failure="proof_timeout",
                      hashrate={"current": None, "m1": None, "m10": None})
        if self.sim == "low_memory" and not self.active:
            st["hardware"] = dict(st["hardware"], effective_available_memory_bytes=8_100_000_000)
        return st, None

    SIMS = ("no_peers", "syncing", "failure", "overheat", "low_memory")

    def simulate(self, state):
        """Demo only. None/"" = normal mining. "overheat" makes the fake CPU hot so the real overheat rule pauses
        the miner (~1-2 minutes); "low_memory" stops the fake miner with too little memory to start."""
        if state and state not in self.SIMS:
            return False
        self.sim = state or None
        if state == "low_memory":
            self.active = False
        elif not state or state in ("no_peers", "syncing", "failure"):
            self.active = True
        return True

    def service(self):
        return {"active_state": "active" if self.active else "inactive", "sub_state": "running" if self.active else "dead",
                "result": "success", "main_pid": 4242 if self.active else None, "n_restarts": self.restarts,
                "unit_file_state": "enabled", "load_state": "loaded", "active_enter": None,
                "active_enter_us": None, "exec_main_status": 0, "memory_current": 16_100_000_000 if self.active else None,
                "cpu_usage_ns": None}

    def service_status(self):
        h = self.height()
        return {"schema_version": 2, "updated_unix_ms": int(time.time() * 1000), "mesh_neighbors": 2,
                "inbound_reachable": False, "verified_addresses": 3, "outbound_limit": 8, "disconnections": 1,
                "peers": [{"ordinal": 1, "caught_up": True, "initiator": True, "head_height": h, "checkpoint_height": h},
                          {"ordinal": 2, "caught_up": True, "initiator": True, "head_height": h, "checkpoint_height": h - 1}],
                "peer_tip": h, "pow_restarts": self.watchdog, "checkpoint_error": None, "reorganization_status": "ready",
                "pow_progress_fresh": True}

    def session(self):
        return {"pid": 4242, "started_ms": int(self.t0 * 1000)} if self.active else {}

    def journal(self, initial=300):
        out = []
        if not self._journal_sent:
            self._journal_sent = True
            base = int(self.t0 * 1000)
            for i, m in enumerate(["Starting siworld-miner.service - SIWORLD miner...",
                                   "Started siworld-miner.service - SIWORLD miner."]):
                out.append({"ts_ms": base + i * 40, "prio": 6, "level": "info", "ident": "systemd", "msg": m, "cursor": "demo"})
        out += self.pending_logs
        self.pending_logs = []
        return out

    def miner_log(self):
        if getattr(self, "_log_sent", False):
            return []
        self._log_sent = True
        return [parsers.parse_miner_log_line(l) for l in (
            "Reward mode: Voyager", "RandomX mode: fast (fast_mode_threshold_met); search threads: 10",
            "mining_pow_counter_stalled phase=awaiting_validated_parent_state failure=none")]

    def block_events(self):
        out = []
        h = self.height()
        if self.last_block_h is None:
            start = h - 300
        else:
            start = self.last_block_h + 1
        for x in range(max(start, self.height0), h + 1):
            ts = int((self.t0 + (x - self.height0) * 238) * 1000)
            out.append({"kind": "native-block-durably-accepted", "height": x, "block_id": _hex(), "ts_ms": ts,
                        "run_id": self.run_id, "sequence": x, "outcome": None, "peer_id": None, "assembly_us": None})
        self.last_block_h = h
        return out

    def address(self):
        return None

    def package_info(self):
        return {"dir": "siworld-miner-0.1.0-demo", "build": {"version": "0.1.0", "status": "demo",
                "base_commit": "0" * 40, "binary_sha256": "d" * 64, "required_instruction_set": "x86-64-v3"},
                "network": {"genesis_id": DEMO_GENESIS, "network_id": DEMO_NETWORK, "genesis_sha256": "e" * 64,
                            "bootstrap": [{"endpoint": "203.0.113.10:40201", "fingerprint": "a" * 64},
                                          {"endpoint": "198.51.100.20:40201", "fingerprint": "b" * 64},
                                          {"endpoint": "192.0.2.30:40201", "fingerprint": "c" * 64}]}}

    def version(self):
        return {"version": "siworld-miner 0.1.0 (demo)", "binary_sha256": "d" * 64}

    def verify_network(self):
        return {"ok": True, "output": "Network: %s\nGenesis: %s\nVerified bootstrap records: 3 (demo)" % (DEMO_NETWORK, DEMO_GENESIS)}

    def demo_public_stats(self):
        h = self.height()
        target = "0000032a2f116d0c09577d3726fbde39d8d6244a03f3c8ab06a5a2f116d0c095"
        stats = parsers.parse_mining_stats({"version": 1, "network": DEMO_NETWORK, "genesis": DEMO_GENESIS, "height": h,
                                            "tip": _hex(), "next_target": target, "target_interval_seconds": 300,
                                            "window_seconds": 86400, "as_of_unix_seconds": int(time.time()),
                                            "voyager_blocks": 352, "holder_blocks": 9, "average_block_seconds": 238.4,
                                            "holder_pool_atoms": "260991373065"})
        blocks = []
        for x in range(h - 99, h + 1):
            rr = random.Random(x)
            ts = int(self.t0 + (x - self.height0) * 238 + rr.uniform(-60, 60)) if x < h - getattr(self, "bonus", 0) else int(time.time() - 3)
            blocks.append({"height": x, "hash": "%064x" % rr.getrandbits(256), "ts": min(ts, int(time.time())),
                           "mode": "holder" if x % 37 == 0 else "voyager", "work": rr.randint(4_600_000, 5_400_000), "slots": 16 * rr.randint(1, 4)})
        return stats, blocks

    def control(self, action, value=None, max_threads=None):
        if action == "service" and value in ("start", "stop", "restart", "reset-failed"):
            names = {"start": ["start"], "stop": ["stop"], "restart": ["restart"], "reset-failed": ["reset-failed"]}[value]
        elif action == "threads" and (value == "auto" or str(value).isdigit() and 1 <= int(value) <= (max_threads or 11)):
            names = ["stop miner", "siworld-miner config threads %s" % value, "start miner"]
        elif action == "randomx" and value in ("auto", "fast", "light"):
            names = ["stop miner", "siworld-miner config randomx-mode %s" % value, "start miner"]
        else:
            return False, "invalid"
        job = {"id": int(time.time() * 1000), "action": action, "value": value, "state": "running",
               "steps": [{"name": n, "state": "pending", "output": ""} for n in names], "started": time.time()}
        self.job = job

        def worker():
            for s in job["steps"]:
                s["state"] = "running"
                time.sleep(1.2)
                if s["name"] in ("stop", "stop miner"):
                    self.active = False
                elif s["name"] in ("start", "restart", "start miner"):
                    self.active = True
                    self.restarts += 0
                if "threads" in s["name"] and value != "auto":
                    self.threads = int(value)
                if "randomx" in s["name"]:
                    self.rx = "light" if value == "light" else "fast"
                s["state"], s["output"] = "ok", "(demo) done"
            job["state"] = "ok"
        threading.Thread(target=worker, daemon=True).start()
        return True, "started"

    def demo_metrics(self):
        return DemoMetrics(self)

    def setup_address(self, address, configured, start):
        names = ["stop miner", "siworld-miner config %s <your address>" % ("address" if configured else "init")] + (["start miner"] if start else [])
        job = {"id": int(time.time() * 1000), "action": "setup", "value": "address", "state": "running",
               "steps": [{"name": n, "state": "pending", "output": ""} for n in names], "started": time.time()}
        self.job = job

        def run():
            for st in job["steps"]:
                st["state"] = "running"
                time.sleep(0.6)
                st["state"] = "ok"
                st["output"] = "(demo) nothing was changed"
            job["state"] = "ok"
        threading.Thread(target=run, daemon=True).start()
        return True, "started"

    def demo_find_block(self):
        self.bonus = getattr(self, "bonus", 0) + 1
        self.found_heights.append(self.height())
        self.mined += 1


class DemoMetrics:
    """Simulated whole-machine load: office work with a gaming session every ~10 minutes."""

    def __init__(self, miner):
        self.miner = miner

    def start(self):
        pass

    def snapshot(self, linux_system):
        t = time.time()
        phase = (t % 600) / 600
        gaming = 0.55 < phase < 0.75
        others = (38 if gaming else 12) + 6 * math.sin(t / 37) + random.uniform(-3, 3)
        lf = getattr(self.miner, "level_factor", 1.0)
        miner = 0 if not self.miner.active else 83 * lf
        total = min(100, others + miner)
        return {"source": "demo", "cpu_total": total, "miner_cpu": miner, "others_cpu": others,
                "mem_avail_bytes": 21.5 * 1024 ** 3, "mem_total_bytes": 64 * 1024 ** 3,
                "idle_s": 0 if gaming else (t % 420), "gpu": 78 if gaming else 4 + random.uniform(0, 3),
                "gpu_temp": 71 if gaming else 46, "gpu_name": "Demo GPU",
                "cpu_temp": 104 if self.miner.sim == "overheat" else 61 + (8 if gaming else 0),
                "ncpu": 12, "windows_error": None}
