//! Self-diagnosis: why is (or isn't) this PC mining, in plain Chinese, plus an anonymous report to the
//! pool server so problems on any PC can be looked up without asking the user to copy logs.
//!
//! Privacy: the report holds a random install id, tool version, Windows build, memory sizes and the
//! miner's public status fields (phase, sync state, height, peer count, hash rate, failure code).
//! Never the payout address, wallet files, keys or anything typed by the user. Users can turn it off.
use crate::common;
use serde::Serialize;
use serde_json::Value;

pub const DIAG_URL: &str = "https://siworld-pool.nancy-c0813.workers.dev/api/diag";
/// The official miner refuses to start with less than 10 GiB available (Light); MemTotal must be a bit higher.
pub const NEED_WSL_GIB: f64 = 10.4;

#[derive(Serialize, Clone, Debug, Default)]
pub struct Diagnosis {
    pub code: String,
    pub title: String,
    pub detail: String,
    pub ok: bool,
    pub ram: Option<f64>,
    pub wsl_mem: Option<f64>,
    pub phase: Option<String>,
    pub sync: Option<String>,
    pub height: Option<u64>,
    pub net_height: Option<u64>,
    pub conns: Option<u64>,
    pub hr: Option<f64>,
    pub failure: Option<String>,
}

/// Facts gathered from the PC. Pure input for `classify`, so the rules can be tested anywhere.
#[derive(Default, Clone, Debug)]
pub struct Facts {
    pub installed: bool,
    pub wsl_ok: bool,
    pub ram: Option<f64>,
    pub wsl_mem: Option<f64>,
    pub service_active: Option<bool>,
    /// `siworld-miner status --json`, if it could be read
    pub status: Option<Value>,
    pub net_height: Option<u64>,
}

fn s(v: &Value, k: &str) -> Option<String> {
    v.get(k).and_then(|x| x.as_str()).map(|x| x.chars().filter(|c| c.is_ascii_alphanumeric() || "_.: -".contains(*c)).take(80).collect())
}

pub fn classify(f: &Facts) -> Diagnosis {
    let mut d = Diagnosis { ram: f.ram, wsl_mem: f.wsl_mem, net_height: f.net_height, ..Default::default() };
    if let Some(st) = &f.status {
        d.phase = s(st, "phase");
        d.sync = s(st, "sync_status");
        d.height = st.get("local_height").and_then(Value::as_u64);
        d.conns = st.get("connections").and_then(Value::as_u64);
        // official status --json: hashrate.{current_hps, one_minute_hps, ten_minutes_hps}
        d.hr = ["/hashrate/ten_minutes_hps", "/hashrate/one_minute_hps", "/hashrate/current_hps"]
            .iter()
            .find_map(|k| st.pointer(k).and_then(Value::as_f64));
        d.failure = s(st, "production_failure").or_else(|| s(st, "stall_alarm"));
    }
    let set = |d: &mut Diagnosis, code: &str, title: &str, detail: String, ok: bool| {
        d.code = code.into();
        d.title = title.into();
        d.detail = detail;
        d.ok = ok;
    };
    // a PC that is actually mining is "mining", whatever the other checks would say
    let running = f.status.as_ref().and_then(|v| v.get("running")).and_then(Value::as_bool).unwrap_or(false);
    if running && d.phase.as_deref() == Some("mining") && d.sync.as_deref() == Some("caught_up") {
        let hr = d.hr.map(|h| format!("，十分鐘平均 {h:.0} H/s")).unwrap_or_default();
        let h = d.height.map(|h| format!("高度 {h}")).unwrap_or_default();
        set(&mut d, "mining", "正常挖礦中", format!("已跟上官方區塊鏈（{h}）{hr}。"), true);
        return d;
    }
    if let Some(r) = f.ram {
        if r > 0.0 && r < 15.0 {
            let detail = format!("這台電腦的記憶體是 {r:.0} GB。官方礦工至少要 10 GB 給 Linux，再加上 Windows 自己要用的，需要 16 GB 以上的電腦。這台沒辦法挖礦。");
            set(&mut d, "low_ram", "電腦記憶體不足", detail, false);
            return d;
        }
    }
    if !f.installed {
        set(&mut d, "not_installed", "還沒裝好", "請在工具裡按「開始」，或重新打開工具繼續安裝。".into(), false);
        return d;
    }
    if !f.wsl_ok {
        set(&mut d, "no_wsl", "Linux 子系統不能用", "打開工具會自動修復；如果一直出現，請重開機一次後再打開工具。".into(), false);
        return d;
    }
    if let Some(m) = f.wsl_mem {
        if m > 0.0 && m < NEED_WSL_GIB {
            let detail = format!("Linux 目前只分到 {m:.0} GB 記憶體，官方礦工要 10 GB 以上才會啟動。打開工具會自動調高並重新啟動 Linux 一次。");
            set(&mut d, "low_wsl_memory", "分給 Linux 的記憶體不足", detail, false);
            return d;
        }
    }
    // the miner itself says how much memory it can use: below 10 GiB it will not start
    let eff = f.status.as_ref().and_then(|v| v.pointer("/hardware/effective_available_memory_bytes")).and_then(Value::as_f64).map(|b| b / 1073741824.0);
    if !running && eff.is_some_and(|e| e > 0.0 && e < 10.0) {
        let detail = format!("礦工可用的記憶體只有 {:.1} GB，官方礦工要 10 GB 以上才會啟動。打開工具會自動調高並重新啟動 Linux 一次；如果還是不夠，請關掉其他佔記憶體的程式或重開機。", eff.unwrap());
        set(&mut d, "low_wsl_memory", "分給 Linux 的記憶體不足", detail, false);
        return d;
    }
    if f.service_active == Some(false) || (f.status.is_some() && !running) {
        set(&mut d, "miner_stopped", "礦工沒在跑", "如果是你自己按停止、或過熱暫停，工具會維持停止；否則工具會自動重新啟動礦工，幾分鐘後再看一次。".into(), false);
        return d;
    }
    if f.status.is_none() {
        set(&mut d, "unknown", "讀不到礦工狀態", "礦工可能正在啟動（第一次約需 5–10 分鐘）。如果一直這樣，請重新打開工具。".into(), false);
        return d;
    }
    if let Some(fail) = d.failure.clone().filter(|x| !x.is_empty() && x != "null") {
        set(&mut d, "miner_failure", "礦工回報錯誤", format!("官方礦工回報：{fail}。工具會自動重試；持續出現請把診斷編號給管理員。"), false);
        return d;
    }
    if d.conns == Some(0) {
        set(&mut d, "no_peers", "連不上官方節點", "官方節點目前可能已滿或暫時連不上。不用做任何事：礦工會自動重試，有空位就會開始同步和挖礦。".into(), false);
        return d;
    }
    // Every new block on the network makes the miner stop for a few seconds to take it in and prepare the next
    // one (these phases); a caught-up miner in them is still mining, not syncing.
    const BETWEEN_BLOCKS: [&str; 6] = ["awaiting_validated_parent_state", "preparing", "refilling", "networking", "committing", "waiting_for_padding"];
    let between = d.phase.as_deref().is_some_and(|p| BETWEEN_BLOCKS.contains(&p));
    let behind = matches!((d.height, f.net_height), (Some(h), Some(n)) if n > h + 1);
    let caught_up = d.sync.as_deref() == Some("caught_up") || (between && !behind);
    if !caught_up || !(d.phase.as_deref() == Some("mining") || between) {
        let detail = match (d.height, f.net_height) {
            (Some(h), Some(n)) if n > h => format!("正在跟上官方區塊鏈：{h} / {n}。跟上之後會自動開始挖。"),
            _ => "正在準備或同步，跟上官方區塊鏈之後會自動開始挖。".into(),
        };
        set(&mut d, "syncing", "同步中", detail, true);
        return d;
    }
    let hr = d.hr.map(|h| format!("，十分鐘平均 {h:.0} H/s")).unwrap_or_default();
    let h = d.height.map(|h| format!("高度 {h}")).unwrap_or_default();
    set(&mut d, "mining", "正常挖礦中", format!("已跟上官方區塊鏈（{h}）{hr}。"), true);
    d
}

/// Random anonymous id for this install (not derived from any address or hardware id).
pub fn new_id() -> String {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};
    let mut seed = Vec::new();
    for _ in 0..4 {
        let mut h = RandomState::new().build_hasher();
        h.write_u128(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0));
        h.write_u32(std::process::id());
        seed.extend_from_slice(&h.finish().to_le_bytes());
    }
    common::sha256_hex(&seed)[..32].to_string()
}

/// Send the report (best effort, silent on failure). Only whitelisted fields leave the PC.
pub fn report(id: &str, os: &str, d: &Diagnosis) {
    let body = serde_json::json!({
        "id": id, "v": env!("CARGO_PKG_VERSION"), "os": os, "code": d.code,
        "ram": d.ram, "wsl_mem": d.wsl_mem, "phase": d.phase, "sync": d.sync,
        "height": d.height, "conns": d.conns, "hr": d.hr, "failure": d.failure,
    });
    let text = body.to_string();
    if text.contains("sivf1") || text.contains("si1p") {
        return; // never send anything that looks like an address
    }
    let _ = common::client(20).post(DIAG_URL).header("content-type", "application/json").body(text).send();
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    fn base() -> Facts {
        Facts { installed: true, wsl_ok: true, ram: Some(32.0), wsl_mem: Some(24.0), service_active: Some(true), status: None, net_height: Some(500) }
    }
    fn st(v: Value) -> Facts {
        Facts { status: Some(v), ..base() }
    }
    #[test]
    fn rules() {
        assert_eq!(classify(&Facts { ram: Some(8.0), ..base() }).code, "low_ram");
        assert_eq!(classify(&Facts { installed: false, ..base() }).code, "not_installed");
        assert_eq!(classify(&Facts { wsl_ok: false, ..base() }).code, "no_wsl");
        assert_eq!(classify(&Facts { wsl_mem: Some(7.8), ..base() }).code, "low_wsl_memory");
        assert_eq!(classify(&Facts { service_active: Some(false), ..base() }).code, "miner_stopped");
        assert_eq!(classify(&base()).code, "unknown");
        assert_eq!(classify(&st(json!({"running": true, "connections": 0, "phase": "syncing"}))).code, "no_peers");
        assert_eq!(classify(&st(json!({"running": true, "production_failure": "proof_timeout", "connections": 1}))).code, "miner_failure");
        let d = classify(&st(json!({"running": true, "connections": 1, "phase": "syncing", "sync_status": "behind", "local_height": 300})));
        assert_eq!((d.code.as_str(), d.ok), ("syncing", true));
        // caught up, only stopped for a moment between two blocks: still "mining", not "syncing"
        let d = classify(&st(json!({"running": true, "connections": 2, "phase": "awaiting_validated_parent_state", "sync_status": "awaiting_validated_parent_state", "local_height": 1176})));
        assert_eq!(d.code, "mining");
        let d = classify(&st(json!({"running": true, "connections": 2, "phase": "preparing", "sync_status": "caught_up", "local_height": 1176})));
        assert_eq!(d.code, "mining");
        // far behind the network and waiting: that is syncing
        let d = classify(&st(json!({"running": true, "connections": 2, "phase": "awaiting_validated_parent_state", "sync_status": "awaiting_validated_parent_state", "local_height": 300})));
        assert_eq!(d.code, "syncing");
        assert!(d.detail.contains("300 / 500"));
        let d = classify(&st(json!({"running": true, "connections": 1, "phase": "mining", "sync_status": "caught_up", "local_height": 499,
            "hashrate": {"current_hps": 230, "ten_minutes_hps": 226.4}, "production_failure": null, "address_preview": "sivf1abc"})));
        assert_eq!((d.code.as_str(), d.ok, d.hr), ("mining", true, Some(226.4)));
        // the address in status never reaches the report fields
        assert!(!serde_json::to_string(&d).unwrap().contains("sivf1"));
        // mining wins over stale warnings (old failure text, 0 peers for a moment, odd RAM reading)
        let d = classify(&Facts { ram: Some(14.8), wsl_mem: Some(9.9), ..st(json!({"running": true, "connections": 0, "phase": "mining", "sync_status": "caught_up", "production_failure": "old"})) });
        assert_eq!(d.code, "mining");
        // the miner refuses to start: its own memory number names the cause
        let d = classify(&st(json!({"running": false, "hardware": {"effective_available_memory_bytes": 8_000_000_000u64}})));
        assert_eq!(d.code, "low_wsl_memory");
    }
    #[test]
    fn real_status_fixture() {
        let v: Value = serde_json::from_str(include_str!("../../../tests/fixtures/status_running.json")).unwrap();
        let d = classify(&st(v));
        assert_eq!(d.code, "mining");
        assert_eq!(d.hr, Some(1131.0));
        assert!(!serde_json::to_string(&d).unwrap().contains("sivf1"));
    }
    #[test]
    fn ids() {
        let a = new_id();
        assert_eq!(a.len(), 32);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, new_id());
    }
}
