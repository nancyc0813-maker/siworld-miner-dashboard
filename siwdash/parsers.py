"""Pure parsers for the miner's real output formats. Unknown/missing values become None."""
import json
import re

UNAVAILABLE = {"unavailable", "collecting", "n/a", "none", ""}


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        s = str(v).strip()
        return int(s) if re.fullmatch(r"-?\d+", s) else float(s)
    except (TypeError, ValueError):
        return None


def _dig(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def parse_status_json(text):
    """`siworld-miner status --json` -> normalized dict (schema seen in miner 0.1.0)."""
    raw = json.loads(text)
    if not isinstance(raw, dict):
        raise ValueError("status json is not an object")
    hr = raw.get("hashrate") or {}
    hw = raw.get("hardware") or {}
    return {
        "source": "status-json",
        "phase": raw.get("phase"),
        "running": raw.get("running"),
        "ready": raw.get("ready"),
        "ready_reason": raw.get("ready_reason"),
        "reward_mode": raw.get("reward_mode"),
        "sync_status": raw.get("sync_status"),
        "local_height": _num(raw.get("local_height")),
        "tip": raw.get("tip"),
        "checkpoint_height": _num(raw.get("checkpoint_effective_height")),
        "connections": _num(raw.get("connections")),
        "hashrate": {
            "current": _num(hr.get("current_hps")),
            "m1": _num(hr.get("one_minute_hps")),
            "m10": _num(hr.get("ten_minutes_hps")),
        },
        "pow_attempts": _num(raw.get("pow_attempts")),
        "threads": _num(raw.get("threads")),
        "randomx_mode": raw.get("randomx_mode"),
        "randomx_preference": raw.get("randomx_preference"),
        "randomx_reason": raw.get("randomx_selection_reason"),
        "miner_rss_bytes": _num(raw.get("miner_rss_bytes")),
        "session_mined_blocks": _num(raw.get("session_mined_blocks")),
        # miner 0.1.2+: the node's own count of expected hits / blocks produced, accepted, discarded (passed through as is)
        "mining_accounting": raw.get("mining_accounting") if isinstance(raw.get("mining_accounting"), dict) else None,
        "session_last_mined_height": _num(raw.get("session_last_mined_height")),
        "last_mined_unix_ms": _num(raw.get("last_mined_unix_ms")),
        "watchdog_restarts": _num(raw.get("watchdog_restarts")),
        "watchdog_waiting": raw.get("watchdog_waiting_for_worker"),
        "stall_alarm": raw.get("stall_alarm"),
        "production_failure": raw.get("production_failure"),
        "network_id": raw.get("network_id"),
        "run_id": raw.get("run_id"),
        "short_address": raw.get("receiving_short_address"),
        "address_preview": raw.get("receiving_address"),
        "proof_retention": raw.get("proof_retention"),
        "hardware": {
            "cpu_model": hw.get("cpu_model"),
            "physical_cores": _num(hw.get("physical_cores")),
            "logical_cores": _num(hw.get("logical_cores")),
            "available_cpus": _num(hw.get("available_cpus")),
            "maximum_threads": _num(hw.get("maximum_threads")),
            "recommended_threads": _num(hw.get("recommended_threads")),
            "recommended_mode": hw.get("recommended_mode"),
            "mode_reason": hw.get("mode_reason"),
            "total_memory_bytes": _num(hw.get("total_memory_bytes")),
            "available_memory_bytes": _num(hw.get("available_memory_bytes")),
            "effective_available_memory_bytes": _num(hw.get("effective_available_memory_bytes")),
            "fast_memory_bytes": _num(hw.get("fast_memory_bytes")),
        },
    }


_HR = re.compile(r"(\d+(?:\.\d+)?)\s*H/s", re.I)


def _hr_field(s):
    m = _HR.search(s or "")
    return _num(m.group(1)) if m else None


def parse_status_text(text):
    """Fallback for the human `siworld-miner status` panel ("Key: value" lines)."""
    kv = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            kv[k.strip().lower()] = v.strip()

    def val(key):
        v = kv.get(key)
        return None if v is None or v.lower() in UNAVAILABLE else v

    hr_line = kv.get("search hashrate (current / 1 min / 10 min)", "")
    parts = [p.strip() for p in hr_line.split("/ ") if p.strip()] if hr_line else []
    hr = [_hr_field(p) for p in parts] + [None, None, None]
    state = (val("state") or "").lower() or None
    mode = val("randomx mode")
    rx = mode.split(" ", 1)[0] if mode else None
    if rx in ("unavailable",):
        rx = None
    return {
        "source": "status-text",
        "phase": state,
        "running": None if state is None else state not in ("stopped",),
        "reward_mode": (val("reward mode") or "").lower() or None,
        "sync_status": val("sync status"),
        "local_height": _num(val("local height")),
        "checkpoint_height": _num(val("effective checkpoint height")),
        "connections": _num(val("connected peers")),
        "hashrate": {"current": hr[0], "m1": hr[1], "m10": hr[2]},
        "threads": _num(val("search threads")),
        "randomx_mode": rx,
        "session_mined_blocks": _num(val("blocks mined this run")),
        "last_mined_unix_ms": _num(val("last mined block timestamp (unix ms)")),
        "watchdog_restarts": _num(val("watchdog restarts")),
        "stall_alarm": val("stall alarm"),
        "production_failure": val("production failure"),
        "short_address": val("receiving short address"),
    }


def parse_systemctl_show(text):
    """`systemctl --user show UNIT -p ...` -> dict of KEY=VALUE."""
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return {
        "active_state": out.get("ActiveState"),
        "sub_state": out.get("SubState"),
        "result": out.get("Result"),
        "main_pid": _num(out.get("MainPID")) or None,
        "n_restarts": _num(out.get("NRestarts")),
        "unit_file_state": out.get("UnitFileState"),
        "load_state": out.get("LoadState"),
        "active_enter_us": _num(out.get("ActiveEnterTimestampMonotonic")),
        "active_enter": out.get("ActiveEnterTimestamp") or None,
        "exec_main_status": _num(out.get("ExecMainStatus")),
        "memory_current": _num(out.get("MemoryCurrent")) if out.get("MemoryCurrent", "").isdigit() else None,
        "cpu_usage_ns": _num(out.get("CPUUsageNSec")) if out.get("CPUUsageNSec", "").isdigit() else None,
    }


_PRIO = {0: "emerg", 1: "alert", 2: "crit", 3: "err", 4: "warning", 5: "notice", 6: "info", 7: "debug"}


def parse_journal_json(text):
    """`journalctl -o json` lines -> [{ts_ms, prio, level, ident, msg, cursor}]."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        msg = d.get("MESSAGE")
        if isinstance(msg, list):  # binary message as byte array
            try:
                msg = bytes(msg).decode("utf-8", "replace")
            except (TypeError, ValueError):
                msg = "<binary>"
        prio = _num(d.get("PRIORITY"))
        ts = _num(d.get("__REALTIME_TIMESTAMP"))
        out.append({
            "ts_ms": ts // 1000 if isinstance(ts, int) else None,
            "prio": prio,
            "level": _PRIO.get(prio, "info"),
            "ident": d.get("SYSLOG_IDENTIFIER") or d.get("_COMM"),
            "msg": msg if msg is not None else "",
            "cursor": d.get("__CURSOR"),
        })
    return out


_KV = re.compile(r"(\w+)=(\S+)")


def parse_miner_log_line(line):
    """miner.log lines are untimestamped. Known shapes:
    'Reward mode: Voyager'
    'RandomX mode: fast (fast_mode_threshold_met); search threads: 10'
    'mining_pow_counter_stalled phase=awaiting_validated_parent_state failure=none'
    """
    line = line.rstrip("\r\n")
    if not line.strip():
        return None
    m = re.match(r"^([a-z][a-z0-9_]+)((?:\s+\w+=\S+)+)\s*$", line)
    if m:
        return {"kind": "event", "event": m.group(1), "fields": dict(_KV.findall(m.group(2))), "text": line}
    m = re.match(r"^RandomX mode:\s*(\w+)\s*\(([^)]*)\);\s*search threads:\s*(\d+)", line)
    if m:
        return {"kind": "config", "randomx_mode": m.group(1), "reason": m.group(2), "threads": int(m.group(3)), "text": line}
    m = re.match(r"^Reward mode:\s*(\w+)", line)
    if m:
        return {"kind": "config", "reward_mode": m.group(1).lower(), "text": line}
    return {"kind": "text", "text": line}


WATCHDOG_EVENTS = ("stall", "watchdog", "restart")


def is_watchdog_event(parsed):
    return bool(parsed and parsed.get("kind") == "event" and any(w in parsed["event"] for w in WATCHDOG_EVENTS))


def parse_block_event(line):
    """node/native-block-events-N.jsonl record -> compact dict or None."""
    try:
        d = json.loads(line)
    except ValueError:
        return None
    if not isinstance(d, dict) or "kind" not in d:
        return None
    ts = d.get("accepted_unix_ms") or d.get("qualified_unix_ms") or d.get("forwarded_unix_ms") or d.get("event_unix_ms")
    return {
        "kind": d.get("kind"),
        "height": _num(d.get("height")),
        "block_id": d.get("block_id"),
        "ts_ms": _num(ts),
        "run_id": d.get("run_id"),
        "sequence": _num(d.get("sequence")),
        "outcome": d.get("outcome"),
        "peer_id": d.get("peer_id"),
        "assembly_us": _num(d.get("assembly_excluding_pow_us")),
    }


def parse_service_status(d):
    """node/service-status.json (schema_version 2) -> the subset the dashboard uses."""
    if not isinstance(d, dict):
        return {}
    pro = d.get("peer_round_observation") or {}
    peers = []
    for c in pro.get("connections") or []:
        if not isinstance(c, dict):
            continue
        peers.append({
            "ordinal": _num(c.get("ordinal")),
            "caught_up": c.get("caught_up"),
            "initiator": c.get("initiator"),
            "head_height": _num(_dig(c, "completed_head", "height")),
            "checkpoint_height": _num(_dig(c, "checkpoint_head", "height")),
            "last_fetch_bytes": _num(_dig(c, "latest_fetch", "received_bytes")),
        })
    md = pro.get("mesh_discovery") or {}
    return {
        "schema_version": d.get("schema_version"),
        "updated_unix_ms": _num(d.get("updated_unix_ms")),
        "phase": d.get("phase"),
        "height": _num(d.get("height")),
        "cumulative_work": _num(d.get("cumulative_work")),
        "pow_restarts": _num(d.get("pow_restarts")),
        "pow_stall": d.get("pow_stall"),
        "pow_stall_age_ms": _num(d.get("pow_stall_age_ms")),
        "pow_progress_fresh": d.get("pow_progress_fresh"),
        "mined_blocks": _num(d.get("mined_blocks")),
        "checkpoint_error": d.get("checkpoint_error"),
        "checkpoint_observed_height": _num(d.get("checkpoint_observed_height")),
        "reorganization_status": d.get("reorganization_status"),
        "reorganization_alarm": d.get("reorganization_alarm"),
        "sync_progress": d.get("sync_progress"),
        "mesh_neighbors": _num(_dig(d, "mesh_status", "neighbors")),
        "inbound_reachable": _dig(d, "mesh_status", "inbound_reachable"),
        "verified_addresses": _num(md.get("verified_addresses")),
        "outbound_limit": _num(md.get("outbound_limit")),
        "disconnections": _num(pro.get("disconnections")),
        "peers": peers,
        "peer_tip": max([p["head_height"] for p in peers if p["head_height"] is not None], default=None),
        "error_code": d.get("error_code"),
        "wallet_export_stage": d.get("wallet_export_stage"),
    }


HASH64 = re.compile(r"^[0-9a-f]{64}$")


def parse_mining_stats(d, pins=None):
    """Public https://siworld.io/chain/testnet/v1/mining-stats (version 1)."""
    if not isinstance(d, dict) or d.get("version") != 1:
        raise ValueError("unexpected mining-stats format")
    if pins:
        for k in ("network", "genesis"):
            if pins.get(k) and d.get(k) != pins[k]:
                raise ValueError("mining-stats %s does not match pinned value" % k)
    target_hex = d.get("next_target")
    if not (isinstance(target_hex, str) and HASH64.match(target_hex)):
        raise ValueError("bad target")
    target = int(target_hex, 16)
    interval = _num(d.get("target_interval_seconds")) or 300
    avg = _num(d.get("average_block_seconds"))
    expected_hashes = (2 ** 256) / max(target, 1)
    return {
        "height": _num(d.get("height")),
        "tip": d.get("tip"),
        "next_target": target_hex,
        "expected_hashes_per_block": expected_hashes,
        # Same formula as the official mining page: 2^256 / target / target interval.
        "network_hashrate": expected_hashes / interval,
        "network_hashrate_observed": expected_hashes / avg if avg else None,
        "target_interval_seconds": interval,
        "average_block_seconds": avg,
        "window_seconds": _num(d.get("window_seconds")),
        "voyager_blocks": _num(d.get("voyager_blocks")),
        "holder_blocks": _num(d.get("holder_blocks")),
        "holder_pool_atoms": _num(d.get("holder_pool_atoms")),
        "as_of": _num(d.get("as_of_unix_seconds")),
    }


def parse_explorer_blocks(d):
    """Public explorer projection -> recent blocks [{height, ts, mode, work, slots}]."""
    if not isinstance(d, dict) or d.get("version") != 1:
        raise ValueError("unexpected explorer format")
    out = []
    for b in d.get("blocks") or []:
        if isinstance(b, dict):
            out.append({
                "height": _num(b.get("height")),
                "hash": b.get("hash"),
                "ts": _num(b.get("timestamp")),
                "mode": b.get("reward_mode"),
                "work": _num(b.get("work")),
                "slots": _num(b.get("slots_including_padding")),
            })
    out.sort(key=lambda b: b["height"] or 0)
    return out


def parse_proc_stat(text):
    """/proc/stat -> {'cpu': (busy, total), 'cpu0': ...}"""
    out = {}
    for line in text.splitlines():
        if line.startswith("cpu"):
            p = line.split()
            vals = [int(x) for x in p[1:]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            total = sum(vals[:8]) if len(vals) >= 8 else sum(vals)
            out[p[0]] = (total - idle, total)
    return out


def cpu_percent(prev, cur):
    res = {}
    for k, (busy, total) in cur.items():
        if k in prev:
            db, dt = busy - prev[k][0], total - prev[k][1]
            res[k] = round(100.0 * db / dt, 1) if dt > 0 else 0.0
    return res


def parse_meminfo(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r"(\w+):\s+(\d+)\s*kB", line)
        if m:
            out[m.group(1)] = int(m.group(2)) * 1024
    return {
        "total": out.get("MemTotal"),
        "available": out.get("MemAvailable"),
        "swap_total": out.get("SwapTotal"),
        "swap_free": out.get("SwapFree"),
    }
