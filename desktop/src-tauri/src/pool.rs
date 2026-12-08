//! Optional pool mining (default: solo). Joining registers the user's own PUBLIC address with the pool,
//! switches the official miner's payout address to the pool's address (Voyager mode) and reports work
//! every 10 minutes (the official `pow_attempts` counter). Leaving switches the payout address back.
//! Nothing secret is sent: only the public address, a worker name and the miner's public counters.
//!
//! Safety: the miner's own status is the truth. `status --json` shows the payout address only as a
//! preview ("sivf1abc…xyz"), which is enough to tell "the user's address" from "the pool's address".
//! Every action re-checks it, so the app never believes "solo" while the miner pays the pool.
use crate::common::{self, State};
use serde::Serialize;
use serde_json::Value;

pub const POOL_BASE: &str = "https://siworld-pool.nancy-c0813.workers.dev";

/// Who the miner is paying right now, judged from its address preview.
#[derive(Serialize, Clone, Copy, Debug, PartialEq, Eq, Default)]
#[serde(rename_all = "snake_case")]
pub enum Payee {
    Own,
    Pool,
    Other,
    #[default]
    Unknown,
}

/// Does the miner's preview ("sivf1abcd…wxyz", also accepts "...") belong to this full address?
pub fn preview_matches(preview: &str, full: &str) -> bool {
    if !common::is_full_address(full) {
        return false;
    }
    let p = preview.trim();
    let (a, b) = match p.split_once('…').or_else(|| p.split_once("...")) {
        Some(x) => x,
        None => return p == full,
    };
    a.len() >= 8 && b.len() >= 4 && full.starts_with(a) && full.ends_with(b)
}

pub fn payee(status: Option<&Value>, own: &str, pool: &str) -> Payee {
    let Some(p) = status.and_then(|s| s.get("receiving_address")).and_then(Value::as_str) else { return Payee::Unknown };
    // the pool owner's own PCs: pool address == own address -> that is simply "own"
    if own == pool && preview_matches(p, own) {
        return Payee::Own;
    }
    if preview_matches(p, pool) {
        Payee::Pool
    } else if preview_matches(p, own) {
        Payee::Own
    } else {
        Payee::Other
    }
}

#[derive(Serialize, Clone, Default, Debug)]
pub struct PoolView {
    pub enabled: bool,
    pub name: String,
    pub pool_ready: bool,
    pub message: String,
    pub balance_sip: Option<String>,
    pub pending_sip: Option<String>,
    pub page: String,
    /// The miner pays the pool although the app is not in the pool (e.g. after a reinstall): offer "restore".
    pub needs_restore: bool,
    /// Join is offered only when this is true.
    pub can_join: bool,
    pub payee: Payee,
    pub telegram_linked: bool,
}

fn client() -> reqwest::blocking::Client {
    common::client(15)
}

fn post(path: &str, body: &Value, token: Option<&str>) -> Result<Value, String> {
    let mut rq = client().post(format!("{POOL_BASE}{path}")).header("content-type", "application/json");
    if let Some(t) = token {
        rq = rq.header("authorization", format!("Bearer {t}"));
    }
    let r = rq.body(body.to_string()).send().map_err(|e| format!("連不上礦池：{e}"))?;
    let code = r.status().as_u16();
    let v: Value = r.text().ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    if code >= 400 {
        return Err(format!("礦池回覆 {code}：{}", v.get("error").and_then(Value::as_str).unwrap_or("")));
    }
    Ok(v)
}

/// The pool's public info: (open, pool address).
pub fn pool_info() -> (bool, String) {
    let v = client().get(format!("{POOL_BASE}/api/pool")).send().ok().and_then(|r| r.text().ok()).and_then(|t| serde_json::from_str::<Value>(&t).ok());
    let addr = v.as_ref().and_then(|p| p.get("pool_address")).and_then(Value::as_str).unwrap_or("").to_string();
    let open = v.as_ref().and_then(|p| p.get("pool_open")).and_then(Value::as_bool).unwrap_or(false) && common::is_full_address(&addr);
    (open, addr)
}

/// What the screen shows. `status` = the miner's status (None if unreadable).
pub fn view(st: &State, status: Option<&Value>) -> PoolView {
    let (open, pool_addr) = pool_info();
    let mut v = PoolView { enabled: st.pool_enabled, name: st.pool_name.clone(), page: POOL_BASE.into(), pool_ready: open, ..Default::default() };
    let pool_ref = if st.pool_address.is_empty() { pool_addr.as_str() } else { st.pool_address.as_str() };
    v.payee = payee(status, &st.address, pool_ref);
    if common::is_full_address(&st.address) {
        if let Ok(t) = client().get(format!("{POOL_BASE}/api/member")).query(&[("address", st.address.as_str())]).send().and_then(|r| r.text()) {
            if let Ok(m) = serde_json::from_str::<Value>(&t) {
                v.balance_sip = m.get("balance_sip").and_then(Value::as_str).map(String::from);
                v.pending_sip = m.get("pending_sip").and_then(Value::as_str).map(String::from);
            }
        }
    }
    if st.pool_enabled && !st.pool_miner_id.is_empty() {
        let q = serde_json::json!({ "miner_id": st.pool_miner_id, "action": "status" });
        v.telegram_linked = post("/api/tg/link", &q, Some(&st.pool_token)).ok().and_then(|r| r.get("linked").and_then(Value::as_bool)).unwrap_or(false);
    }
    v.needs_restore = !st.pool_enabled && v.payee == Payee::Pool;
    v.can_join = !st.pool_enabled && open && common::is_full_address(&st.address) && v.payee == Payee::Own;
    v.message = if v.needs_restore {
        "⚠️ 礦工目前把挖到的幣付給礦池，但這台沒有在礦池裡記帳（可能是重裝過）。請按「改回自己挖」把收款地址改回你自己的。".into()
    } else if st.pool_enabled && v.payee == Payee::Own {
        "⚠️ 這台登記在礦池，但礦工實際付給你自己的地址。請按「退出礦池」整理狀態。".into()
    } else if st.pool_enabled {
        format!("已加入礦池（礦機名稱：{}），每 10 分鐘自動回報算力。", st.pool_name)
    } else if !open {
        "礦池尚未開放。目前自己挖（solo），挖到的直接進你的地址。".into()
    } else if !common::is_full_address(&st.address) || v.payee == Payee::Other {
        "這台礦工的收款地址不是本工具建立的，為了避免改錯，不提供加入礦池。".into()
    } else if v.payee == Payee::Unknown {
        "讀不到礦工狀態（可能正在啟動），稍後再試。".into()
    } else {
        "目前自己挖（solo）。加入礦池後，大家一起挖、按算力平分（PPLNS，抽成 1%），收入比較穩定。".into()
    };
    v
}

/// Member extras (worker token required): a read-only share link, or a Telegram alert link.
/// `path` is "/api/watch" or "/api/tg/link"; `action` "revoke"/"unlink" turns it off (returns "").
/// The returned URL is only accepted if it points where it should (the pool's share page or t.me).
pub fn member_link(path: &str, miner_id: &str, token: &str, action: Option<&str>) -> Result<String, String> {
    let mut body = serde_json::json!({ "miner_id": miner_id });
    if let Some(a) = action {
        body["action"] = Value::from(a);
    }
    let v = post(path, &body, Some(token))?;
    if action.is_some() {
        return Ok(String::new());
    }
    let url = v.get("url").and_then(Value::as_str).unwrap_or("");
    if link_ok(path, url) { Ok(url.to_string()) } else { Err("礦池回傳的連結不對，沒有打開。".into()) }
}

fn link_ok(path: &str, url: &str) -> bool {
    let tail = |prefix: &str, ok: &dyn Fn(char) -> bool| url.strip_prefix(prefix).map_or(false, |t| !t.is_empty() && t.len() <= 80 && t.chars().all(ok));
    match path {
        "/api/watch" => tail(&format!("{POOL_BASE}/watch.html#"), &|c| c.is_ascii_hexdigit()),
        "/api/tg/link" => url.strip_prefix("https://t.me/").and_then(|t| t.split_once("?start=")).map_or(false, |(bot, code)| {
            (5..=32).contains(&bot.len())
                && bot.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
                && code.len() == 16
                && code.chars().all(|c| c.is_ascii_hexdigit())
        }),
        _ => false,
    }
}

/// Clean a worker name the same way for the pool and for the screen.
pub fn clean_name(name: &str) -> String {
    let c: String = name.chars().filter(|c| c.is_alphanumeric() || "._- ".contains(*c)).take(32).collect();
    let c = c.trim().to_string();
    if c.is_empty() { "pc".into() } else { c }
}

/// Register with the pool. Returns (miner_id, token, pool_address).
pub fn register(own: &str, name: &str) -> Result<(String, String, String), String> {
    let r = post("/api/join", &serde_json::json!({ "address": own, "name": name }), None)?;
    let pool_addr = r.get("pool_address").and_then(Value::as_str).unwrap_or("").to_string();
    let id = r.get("miner_id").and_then(Value::as_str).unwrap_or("").to_string();
    let token = r.get("token").and_then(Value::as_str).unwrap_or("").to_string();
    if id.len() != 32 || token.len() != 64 {
        return Err("礦池回覆格式不對，維持自己挖。".into());
    }
    if !common::is_full_address(&pool_addr) || pool_addr == own {
        let _ = deregister(&id, &token);
        return Err("礦池尚未開放，維持自己挖。".into());
    }
    Ok((id, token, pool_addr))
}

/// Tell the pool this worker left. Err = not delivered (keep it for a retry).
pub fn deregister(id: &str, token: &str) -> Result<(), String> {
    if id.is_empty() || token.is_empty() {
        return Ok(());
    }
    match post("/api/worker", &serde_json::json!({ "miner_id": id, "leave": true }), Some(token)) {
        Ok(_) => Ok(()),
        Err(e) if e.contains(" 401") => Ok(()), // already gone
        Err(e) => Err(e),
    }
}

/// Build the 10-minute report from the official `status --json`. Pure, so it can be tested.
/// `last_mined` is the newest height already reported; returns (body, newest mined height).
pub fn report_body(miner_id: &str, status: &Value, name: &str, last_mined: u64) -> Option<(Value, u64)> {
    let pow = status.get("pow_attempts").and_then(Value::as_u64)?;
    let hr = ["/hashrate/ten_minutes_hps", "/hashrate/current_hps"].iter().find_map(|k| status.pointer(k).and_then(Value::as_f64));
    let mut mined = Vec::new();
    let mut newest = last_mined;
    if let Some(h) = status.get("session_last_mined_height").and_then(Value::as_u64) {
        if h > last_mined {
            let ts = status.get("last_mined_unix_ms").and_then(Value::as_u64);
            mined.push(serde_json::json!({ "height": h, "ts_ms": ts }));
            newest = h;
        }
    }
    let body = serde_json::json!({
        "miner_id": miner_id, "pow_attempts": pow, "hashrate_m10": hr,
        "local_height": status.get("local_height").and_then(Value::as_u64), "name": name, "mined": mined,
    });
    Some((body, newest))
}

pub fn send_report(token: &str, body: &Value) -> Result<(), String> {
    post("/api/report", body, Some(token)).map(|_| ())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn report_from_status() {
        let s = json!({"pow_attempts": 1464451, "hashrate": {"ten_minutes_hps": 226.0}, "local_height": 485,
            "session_last_mined_height": 572, "last_mined_unix_ms": 1796660000000u64, "receiving_address": "sivf1secret…abc"});
        let (b, newest) = report_body("a".repeat(32).as_str(), &s, "home", 0).unwrap();
        assert_eq!(newest, 572);
        assert_eq!(b["pow_attempts"], 1464451);
        assert_eq!(b["mined"][0]["height"], 572);
        assert!(!b.to_string().contains("sivf1"), "never send the address in reports");
        let (b, newest) = report_body("a".repeat(32).as_str(), &s, "home", 572).unwrap();
        assert_eq!((b["mined"].as_array().unwrap().len(), newest), (0, 572));
        assert!(report_body("x", &json!({"running": false}), "n", 0).is_none());
    }
    #[test]
    fn only_expected_links_are_opened() {
        assert!(link_ok("/api/watch", &format!("{POOL_BASE}/watch.html#{}", "ab".repeat(24))));
        assert!(!link_ok("/api/watch", "https://evil.example/watch.html#abcd"));
        assert!(!link_ok("/api/watch", &format!("{POOL_BASE}/watch.html#\"><script>")));
        assert!(link_ok("/api/tg/link", "https://t.me/siworld_pool_bot?start=0123456789abcdef"));
        assert!(!link_ok("/api/tg/link", "https://t.me.evil.example/x"));
        assert!(!link_ok("/api/tg/link", "https://t.me/a b"));
        assert!(!link_ok("/api/tg/link", "https://t.me/joinchat?x=1"));
        assert!(!link_ok("/api/tg/link", "https://t.me/bot_name?start=0123456789abcdeg"));
        assert!(!link_ok("/api/other", "https://t.me/x"));
    }
    #[test]
    fn who_is_paid() {
        let own = format!("sivf1aaaaaaa{}zzzz", "b".repeat(2026));
        let pool = format!("sivf1ccccccc{}yyyy", "d".repeat(2026));
        let st = |p: &str| json!({ "receiving_address": p });
        assert_eq!(payee(Some(&st("sivf1aaaaaaa…zzzz")), &own, &pool), Payee::Own);
        assert_eq!(payee(Some(&st("sivf1ccccccc…yyyy")), &own, &pool), Payee::Pool);
        assert_eq!(payee(Some(&st("sivf1eeeeeee…xxxx")), &own, &pool), Payee::Other);
        assert_eq!(payee(None, &own, &pool), Payee::Unknown);
        assert!(!preview_matches("sivf1…z", &own), "too-short previews never match");
        assert_eq!(clean_name("  home pc; rm -rf / "), "home pc rm -rf");
        assert_eq!(clean_name(";;;"), "pc");
    }
}
