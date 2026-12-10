"""SQLite history: samples for charts, events for the timeline, found blocks."""
import json
import os
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
  ts INTEGER PRIMARY KEY,           -- unix ms
  hr REAL, hr1 REAL, hr10 REAL,
  height INTEGER, tip INTEGER, peers INTEGER,
  cpu REAL, mem_used INTEGER, rss INTEGER, running INTEGER
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER NOT NULL, kind TEXT NOT NULL, severity TEXT NOT NULL, data TEXT
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS blocks (
  height INTEGER PRIMARY KEY, ts INTEGER, run_id TEXT, mode TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


class Store:
    def __init__(self, path):
        self.path = path
        new = not os.path.exists(path)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        if new:
            os.chmod(path, 0o600)
        self.lock = threading.Lock()
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(samples)")}
            for c in ("sys_cpu REAL", "others REAL", "level REAL", "pow_d INTEGER", "dt_ms INTEGER", "temp REAL", "temp_avg REAL"):
                if c.split()[0] not in cols:
                    self.db.execute("ALTER TABLE samples ADD COLUMN " + c)

    def add_sample(self, s):
        with self.lock:
            self.db.execute(
                "INSERT OR REPLACE INTO samples (ts,hr,hr1,hr10,height,tip,peers,cpu,mem_used,rss,running,sys_cpu,others,level,pow_d,dt_ms,temp,temp_avg)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (s["ts"], s.get("hr"), s.get("hr1"), s.get("hr10"), s.get("height"), s.get("tip"),
                 s.get("peers"), s.get("cpu"), s.get("mem_used"), s.get("rss"),
                 None if s.get("running") is None else int(bool(s["running"])), s.get("sys_cpu"), s.get("others"), s.get("level"),
                 s.get("pow_d"), s.get("dt_ms"), s.get("temp"), s.get("temp_avg")))

    def history(self, seconds, points=360):
        now = int(time.time() * 1000)
        since = now - seconds * 1000
        bucket = max(1000, seconds * 1000 // points)
        with self.lock:
            rows = self.db.execute(
                """SELECT (ts/?)*? AS b, AVG(hr), AVG(hr1), AVG(hr10), MAX(height), MAX(tip), AVG(peers),
                          AVG(cpu), AVG(mem_used), AVG(rss), MIN(running),
                          AVG(sys_cpu), AVG(others), AVG(level), MAX(temp), AVG(temp_avg)
                   FROM samples WHERE ts>=? GROUP BY b ORDER BY b""",
                (bucket, bucket, since)).fetchall()
        cols = ["ts", "hr", "hr1", "hr10", "height", "tip", "peers", "cpu", "mem_used", "rss", "running", "sys_cpu", "others", "level", "temp_max", "temp_avg"]
        return {"bucket_ms": bucket, "since": since, "rows": [dict(zip(cols, r)) for r in rows]}

    def avg_effective(self, seconds):
        """Hashes actually done per second of wall time (pauses between blocks included), from the miner's own
        work counter. -> (H/s, seconds covered); (None, covered) when nothing was counted."""
        since = int(time.time() * 1000) - seconds * 1000
        with self.lock:
            r = self.db.execute("SELECT SUM(pow_d), SUM(dt_ms) FROM samples WHERE ts>=? AND pow_d IS NOT NULL AND dt_ms>0",
                                (since,)).fetchone()
        done, ms = r[0], r[1] or 0
        return (done * 1000.0 / ms if done is not None and ms else None), ms / 1000.0

    def avg_hashrate(self, seconds):
        since = int(time.time() * 1000) - seconds * 1000
        with self.lock:
            r = self.db.execute("SELECT AVG(hr1), COUNT(*) FROM samples WHERE ts>=? AND hr1 IS NOT NULL", (since,)).fetchone()
        return r[0], r[1]

    def add_event(self, kind, severity="info", data=None, ts=None):
        ts = ts or int(time.time() * 1000)
        with self.lock:
            cur = self.db.execute("INSERT INTO events (ts,kind,severity,data) VALUES (?,?,?,?)",
                                  (ts, kind, severity, json.dumps(data or {}, ensure_ascii=False)))
        return {"id": cur.lastrowid, "ts": ts, "kind": kind, "severity": severity, "data": data or {}}

    def events(self, limit=200, since=None):
        q = "SELECT id,ts,kind,severity,data FROM events"
        args = []
        if since:
            q += " WHERE ts>=?"
            args.append(since)
        q += " ORDER BY ts DESC, id DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.db.execute(q, args).fetchall()
        return [{"id": r[0], "ts": r[1], "kind": r[2], "severity": r[3], "data": json.loads(r[4] or "{}")} for r in rows]

    def add_block(self, height, ts, run_id, mode, source):
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO blocks VALUES (?,?,?,?,?)", (height, ts, run_id, mode, source))
        return cur.rowcount > 0

    def blocks(self):
        with self.lock:
            rows = self.db.execute("SELECT height,ts,run_id,mode,source FROM blocks ORDER BY height DESC").fetchall()
        return [{"height": r[0], "ts": r[1], "run_id": r[2], "mode": r[3], "source": r[4]} for r in rows]

    def kv_get(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def kv_set(self, k, v):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))

    def prune(self, days):
        cut = int(time.time() * 1000) - days * 86400 * 1000
        with self.lock:
            self.db.execute("DELETE FROM samples WHERE ts<?", (cut,))
            self.db.execute("DELETE FROM events WHERE ts<?", (cut * 1 - 0,))
