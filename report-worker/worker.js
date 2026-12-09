// SIWORLD Miner Dashboard - problem-report receiver (Cloudflare Worker + D1, free plan).
// Receives the small anonymous reports sent by siwdash/report.py. Stores no IP address.
// Free-plan budget (Cloudflare docs): 100,000 requests/day, D1 100,000 rows written/day, 5 GB.
// Each report writes 1 row (latest state per install); a history row is added only when the report has a
// problem or once an hour, so 1 PC at a 5-minute interval costs about 288 + 24 rows a day.
// The answer tells the dashboards how often to report (env INTERVAL, seconds) - changed here, no new release.
const MAX = 4096;

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const interval = Math.max(60, Math.min(86400, Number(env.INTERVAL || 300)));
    if (req.method === "POST" && url.pathname === "/v1/report") {
      if (Number(req.headers.get("content-length") || 0) > MAX) return json({ error: "too_large" }, 413);
      const text = await req.text();
      if (text.length > MAX) return json({ error: "too_large" }, 413);
      let b;
      try { b = JSON.parse(text); } catch (e) { return json({ error: "bad_json" }, 400); }
      if (!b || typeof b !== "object" || !/^[0-9a-f]{32}$/.test(String(b.id || ""))) return json({ error: "bad_id" }, 400);
      const now = Math.floor(Date.now() / 1000);
      const prev = await env.DB.prepare("SELECT ts, hist_ts FROM latest WHERE id = ?").bind(b.id).first();
      if (prev && now - prev.ts < interval / 2) return json({ interval });          // too soon: ignore, no write
      const problems = Array.isArray(b.problems) ? b.problems : [];
      const bad = problems.length > 0 || (b.check && b.check.state === "over_limit");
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
    if (req.method === "GET" && url.pathname === "/") return new Response("siwdash report receiver\n");
    return json({ error: "not_found" }, 404);
  },
  // daily: keep 14 days of history, drop installs silent for 30 days
  async scheduled(event, env) {
    const now = Math.floor(Date.now() / 1000);
    await env.DB.batch([
      env.DB.prepare("DELETE FROM reports WHERE ts < ?").bind(now - 14 * 86400),
      env.DB.prepare("DELETE FROM latest WHERE ts < ?").bind(now - 30 * 86400),
    ]);
  },
};
