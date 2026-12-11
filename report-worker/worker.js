// SIWORLD Miner Dashboard - problem-report receiver (Cloudflare Worker + D1, free plan).
// Receives the small anonymous reports sent by siwdash/report.py. Stores no IP address.
// Free-plan budget (Cloudflare docs): 100,000 requests/day, D1 100,000 rows written/day, 5 GB.
// Each report writes 1 row (latest state per install); a history row is added only when the report has a
// problem or once an hour, so 1 PC at a 5-minute interval costs about 288 + 24 rows a day.
// The answer tells the dashboards how often to report (env INTERVAL, seconds) - changed here, no new release.
const MAX = 4096;
// Only these fields are stored (the dashboard sends nothing else; anything extra is dropped).
const FIELDS = ["v", "id", "ts", "dash", "miner", "os", "cpu", "ncpu", "cores", "ram_gb", "phase", "threads",
  "rec_threads", "mode", "hr1", "hr10", "peers", "height", "tip", "huge", "th", "check", "pc", "diag", "stops", "eff1", "eff24", "mined", "problems",
  "app", "tc", "arch"];   // 2.0.3 (audit): desktop-app errors, temperature component, block-archive counts were dropped here

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const interval = Math.max(60, Math.min(86400, Number(env.INTERVAL || 300)));
    const newPerDay = Math.max(1, Number(env.NEW_PER_DAY || 2000));   // new installs accepted per day (abuse guard)
    if (req.method === "POST" && url.pathname === "/v1/report") {
      if (Number(req.headers.get("content-length") || 0) > MAX) return json({ error: "too_large" }, 413);
      const raw = await req.text();
      if (new TextEncoder().encode(raw).length > MAX) return json({ error: "too_large" }, 413);
      let b;
      try { b = JSON.parse(raw); } catch (e) { return json({ error: "bad_json" }, 400); }
      if (!b || typeof b !== "object" || !/^[0-9a-f]{32}$/.test(String(b.id || ""))) return json({ error: "bad_id" }, 400);
      const keep = {};
      for (const k of FIELDS) if (k in b) keep[k] = b[k];
      const text = JSON.stringify(keep);
      const now = Math.floor(Date.now() / 1000);
      const problems = Array.isArray(b.problems) ? b.problems : [];
      const bad = problems.length > 0 || (b.check && b.check.state === "over_limit");
      const prev = await env.DB.prepare("SELECT ts, hist_ts FROM latest WHERE id = ?").bind(b.id).first();
      // too soon: skip it, and say so, so the dashboard keeps its problems for the next report.
      // A report that carries a problem is taken after 30 s already.
      if (prev && now - prev.ts < (bad ? 30 : interval / 2)) return json({ interval, ignored: true });
      if (!prev) {
        const day = new Date(now * 1000).toISOString().slice(0, 10);
        const cur = await env.DB.prepare("SELECT n FROM meta WHERE day = ?").bind(day).first();
        if (cur && cur.n >= newPerDay) return json({ interval, ignored: true, error: "busy" }, 429);   // no write
        await env.DB.prepare(
          "INSERT INTO meta (day, n) VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET n = n + 1").bind(day).run();
      }
      const hist = bad || !prev || now - (prev.hist_ts || 0) >= 3600;
      const dash = String(b.dash || "").slice(0, 16), cpu = String(b.cpu || "").slice(0, 80);
      const stmts = [env.DB.prepare(
        "INSERT INTO latest (id, ts, dash, cpu, bad, body, hist_ts) VALUES (?, ?, ?, ?, ?, ?, ?) " +
        "ON CONFLICT(id) DO UPDATE SET ts = excluded.ts, dash = excluded.dash, cpu = excluded.cpu, bad = excluded.bad, " +
        "body = excluded.body, hist_ts = CASE WHEN ? THEN excluded.ts ELSE latest.hist_ts END"
      ).bind(b.id, now, dash, cpu, bad ? 1 : 0, text, hist ? now : (prev ? prev.hist_ts : now), hist ? 1 : 0)];
      if (hist) stmts.push(env.DB.prepare("INSERT INTO reports (ts, id, dash, bad, body) VALUES (?, ?, ?, ?, ?)")
        .bind(now, b.id, dash, bad ? 1 : 0, text));
      await env.DB.batch(stmts);
      return json({ interval });
    }
    if (req.method === "GET" && url.pathname === "/v1/summary") {
      // aggregate only (no install ids, no bodies): for the owner's daily check of how the tool behaves
      const now = Math.floor(Date.now() / 1000), day = now - 86400;
      const [tot, vers, probs, idle, over] = await Promise.all([
        env.DB.prepare("SELECT count(*) n, sum(ts > ?) active24h, sum(bad) bad FROM latest").bind(day).first(),
        env.DB.prepare("SELECT dash, count(*) n FROM latest WHERE ts > ? GROUP BY dash ORDER BY n DESC LIMIT 20").bind(day).all(),
        env.DB.prepare("SELECT json_extract(p.value, '$.code') code, count(*) n FROM reports, json_each(reports.body, '$.problems') p " +
          "WHERE reports.ts > ? GROUP BY code ORDER BY n DESC LIMIT 20").bind(day).all(),
        env.DB.prepare("SELECT cpu, json_extract(body,'$.phase') phase, json_extract(body,'$.mode') mode, json_extract(body,'$.ram_gb') ram, " +
          "json_extract(body,'$.diag') diag FROM latest WHERE ts > ? AND coalesce(json_extract(body,'$.phase'),'') <> 'mining' LIMIT 50").bind(day).all(),
        env.DB.prepare("SELECT cpu, json_extract(body,'$.threads') threads, json_extract(body,'$.th.level') level, " +
          "json_extract(body,'$.check.allowed') allowed, json_extract(body,'$.check.used') used, json_extract(body,'$.hr10') hr10, " +
          "json_extract(body,'$.pc.cpu_total') pc_total, json_extract(body,'$.pc.src') src FROM latest WHERE ts > ? AND bad = 1 LIMIT 50").bind(day).all(),
      ]);
      return json({ ts: now, interval, installs: tot, versions24h: vers.results, problems24h: probs.results, not_mining: idle.results, bad_now: over.results });
    }
    if (req.method === "GET" && url.pathname === "/") return new Response("siwdash report receiver\n");
    return json({ error: "not_found" }, 404);
  },
  // daily: keep 14 days of history, drop installs silent for 30 days
  async scheduled(event, env) {
    const now = Math.floor(Date.now() / 1000);
    await env.DB.batch([
      env.DB.prepare("DELETE FROM reports WHERE ts < ?").bind(now - 14 * 86400),
      env.DB.prepare("DELETE FROM latest WHERE ts < ?").bind(now - 30 * 86400),
      env.DB.prepare("DELETE FROM meta WHERE day < ?").bind(new Date((now - 7 * 86400) * 1000).toISOString().slice(0, 10)),
    ]);
  },
};
