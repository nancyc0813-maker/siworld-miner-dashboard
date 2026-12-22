mod common;
mod diag;
mod pool;
mod rollout;

/// Setup or repair is running: the periodic self-check must not touch WSL meanwhile.
static BUSY: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
/// Releases BUSY when dropped (also when the code holding it panics).
#[cfg_attr(not(windows), allow(dead_code))]
struct BusyRelease;
impl Drop for BusyRelease {
    fn drop(&mut self) {
        BUSY.store(false, std::sync::atomic::Ordering::SeqCst);
    }
}
mod wallet;
#[cfg(target_os = "macos")]
mod mac;
#[cfg(windows)]
mod win;
#[cfg_attr(not(windows), allow(dead_code))]
mod wslcfg;

use common::log;
use serde::Serialize;
use std::sync::Mutex;
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Emitter, Manager, WindowEvent,
};

const REPO: &str = "nancyc0813-maker/siworld-miner-dashboard";

#[derive(Clone, Serialize)]
struct ProgressMsg {
    id: String,
    state: String,
    text: String,
    done: u64,
    total: u64,
}

/// Sends step progress to the setup screen and writes it to the log.
pub struct Progress {
    app: AppHandle,
}

impl Progress {
    fn send(&self, id: &str, state: &str, text: &str, done: u64, total: u64) {
        if state != "pct" {
            log(&format!("[{id}] {state}: {text}"));
        }
        let _ = self.app.emit("progress", ProgressMsg { id: id.into(), state: state.into(), text: text.into(), done, total });
    }
    pub fn run(&self, id: &str, text: &str) {
        self.send(id, "run", text, 0, 0)
    }
    pub fn ok(&self, id: &str, text: &str) {
        self.send(id, "ok", text, 0, 0)
    }
    pub fn pct(&self, id: &str, done: u64, total: u64) {
        self.send(id, "pct", "", done, total)
    }
}

#[derive(Default)]
struct Runtime {
    keepalive: Mutex<Option<std::process::Child>>,
    busy: Mutex<bool>,
    resume: bool,
    /// --auto: started by an AI agent or script; run everything without the Start button.
    auto: bool,
    /// Only an explicit --auto may restart Windows by itself after the countdown. The personal build
    /// also starts by itself but always waits for a click before a restart (no surprise reboots).
    auto_reboot: bool,
    /// 2.0.6: the user opened the app again after closing everything (State.bg_off was set).
    reopened: bool,
}

#[derive(Serialize)]
struct Info {
    platform: &'static str,
    version: &'static str,
    installed: bool,
    port: u16,
    has_address: bool,
    wallet_notice: bool,
    resume: bool,
    auto: bool,
    auto_reboot: bool,
    backup_dir: String,
    log_path: String,
}

fn platform() -> &'static str {
    if cfg!(windows) {
        "windows"
    } else if cfg!(target_os = "macos") {
        "macos"
    } else {
        "other"
    }
}

#[tauri::command]
fn info(rt: tauri::State<Runtime>) -> Info {
    let st = common::load_state();
    #[cfg(target_os = "macos")]
    let installed = mac::app_path().exists();
    #[cfg(not(target_os = "macos"))]
    let installed = st.installed;
    Info {
        platform: platform(),
        version: env!("CARGO_PKG_VERSION"),
        installed,
        port: if st.port == 0 { 8787 } else { st.port },
        has_address: common::is_full_address(&st.address),
        wallet_notice: st.wallet_notice,
        resume: rt.resume,
        auto: rt.auto,
        auto_reboot: rt.auto_reboot,
        backup_dir: wallet::backup_dir().to_string_lossy().into_owned(),
        log_path: common::log_path().to_string_lossy().into_owned(),
    }
}

/// Windows: does this PC still need a new wallet? (No if we made one, or an existing miner is configured.)
#[tauri::command]
async fn wallet_needed() -> Result<bool, String> {
    tauri::async_runtime::spawn_blocking(|| {
        let st = common::load_state();
        if common::is_full_address(&st.address) {
            return false;
        }
        #[cfg(windows)]
        {
            if win::wsl_works() {
                if let Some((d, u)) = win::find_existing(&st) {
                    if win::miner_configured(&d, &u) {
                        return false;
                    }
                }
            }
            true
        }
        #[cfg(not(windows))]
        false
    })
    .await
    .map_err(|e| e.to_string())
}

/// Why is this PC (not) mining: plain-language diagnosis for the status screen; also sends the
/// anonymous report unless the user turned it off.
#[tauri::command]
async fn diagnose() -> Result<diag::Diagnosis, String> {
    tauri::async_runtime::spawn_blocking(run_diagnosis).await.map_err(|e| e.to_string())
}

#[tauri::command]
fn set_diag_reports(enabled: bool) -> bool {
    let mut st = common::load_state();
    st.diag_off = !enabled;
    common::save_state(&st);
    enabled
}

#[tauri::command]
fn diag_info() -> (bool, String) {
    let st = common::load_state();
    (!st.diag_off, st.diag_id.chars().take(8).collect())
}

fn run_diagnosis() -> diag::Diagnosis {
    let later = || diag::Diagnosis { code: "not_installed".into(), title: "正在安裝或修復".into(), detail: "安裝／修復進行中，完成後再檢查。".into(), ..Default::default() };
    if BUSY.load(std::sync::atomic::Ordering::SeqCst) {
        return later();
    }
    // not while (or after) "close everything": a diagnosis may start the miner
    let Some(_work) = wsl_work() else { return later() };
    let mut st = common::load_state();
    if st.diag_id.len() != 32 {
        st.diag_id = diag::new_id();
        common::save_state(&st);
    }
    #[cfg(windows)]
    let (d, os) = (win::diagnose(&st), win::os_label());
    #[cfg(not(windows))]
    let (d, os) = (diag::Diagnosis { code: "unknown".into(), title: "Mac 請看 SIVault".into(), detail: "Mac 版用官方 SIVault 挖礦，狀態請在 SIVault 裡看。".into(), ..Default::default() }, String::from("mac"));
    if !st.diag_off && cfg!(windows) {
        diag::report(&st.diag_id, &os, &d);
    }
    d
}

/// One pool action at a time (join, leave, restore, report): no interleaved miner restarts, no stale saves.
static POOL_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

fn miner_status_now(st: &common::State) -> Option<serde_json::Value> {
    #[cfg(windows)]
    return win::miner_status(st);
    #[cfg(not(windows))]
    {
        let _ = st;
        None
    }
}

#[tauri::command]
async fn pool_view() -> pool::PoolView {
    tauri::async_runtime::spawn_blocking(|| {
        let st = common::load_state();
        let s = miner_status_now(&st);
        pool::view(&st, s.as_ref())
    })
    .await
    .unwrap_or_default()
}

/// Point the miner at `addr` and confirm from the miner's own status that it really pays `addr`.
fn switch_and_verify(st: &common::State, addr: &str) -> Result<(), String> {
    #[cfg(windows)]
    {
        let first = win::set_payout_address(st, addr);
        // the truth is what the miner reports, not whether the script finished
        for _ in 0..6 {
            if let Some(s) = win::miner_status(st) {
                if let Some(p) = s.get("receiving_address").and_then(|v| v.as_str()) {
                    if pool::preview_matches(p, addr) {
                        return Ok(());
                    }
                }
            }
            std::thread::sleep(std::time::Duration::from_secs(10));
        }
        first.and(Err("礦工的收款地址沒有改成功。".into()))
    }
    #[cfg(not(windows))]
    {
        let _ = (st, addr);
        Err("Mac 版沒有礦池功能（SIVault 自己管理收款地址）。".into())
    }
}

/// Join the pool: register, switch the miner's payout to the pool, verify. Any failure puts the
/// miner back on the user's own address and tells the pool the worker is gone.
#[tauri::command]
async fn pool_join(name: String) -> Result<pool::PoolView, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let Ok(_g) = POOL_LOCK.try_lock() else { return Err("處理中，請稍候。".into()) };
        if BUSY.load(std::sync::atomic::Ordering::SeqCst) {
            return Err("安裝或修復進行中，完成後再加入。".into());
        }
        let mut st = common::load_state();
        let status = miner_status_now(&st);
        let v = pool::view(&st, status.as_ref());
        if !v.can_join {
            return Err(v.message);
        }
        let name = pool::clean_name(&name);
        let (id, token, pool_addr) = pool::register(&st.address, &name)?;
        if let Err(e) = switch_and_verify(&st, &pool_addr) {
            // roll back: own address again, and close the worker on the pool
            let back = switch_and_verify(&st, &st.address);
            if pool::deregister(&id, &token).is_err() {
                st.pool_pending_leave = Some((id, token));
                common::save_state(&st);
            }
            return Err(match back {
                Ok(()) => format!("{e} 已改回你自己的地址，維持自己挖。"),
                Err(_) => format!("{e} 也沒能改回你的地址，請按「檢查／修復」。"),
            });
        }
        st.pool_enabled = true;
        st.pool_name = name;
        st.pool_miner_id = id;
        st.pool_token = token;
        st.pool_address = pool_addr;
        // blocks mined before joining are not the pool's
        st.pool_last_mined = status.as_ref().and_then(|s| s.get("session_last_mined_height")).and_then(|h| h.as_u64()).unwrap_or(0);
        common::save_state(&st);
        drop(_g);
        pool_report_once();
        let st = common::load_state();
        let s = miner_status_now(&st);
        Ok(pool::view(&st, s.as_ref()))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Leave (or repair "the miner pays the pool but the app is solo"): payout back to the user's own
/// address, verified, then tell the pool.
#[tauri::command]
async fn pool_leave() -> Result<pool::PoolView, String> {
    tauri::async_runtime::spawn_blocking(|| {
        let Ok(_g) = POOL_LOCK.try_lock() else { return Err("處理中，請稍候。".into()) };
        let mut st = common::load_state();
        let status = miner_status_now(&st);
        let v = pool::view(&st, status.as_ref());
        if !st.pool_enabled && !v.needs_restore {
            return Ok(v);
        }
        if !common::is_full_address(&st.address) {
            return Err("找不到你自己的收款地址，請按「檢查／修復」。".into());
        }
        if v.payee != pool::Payee::Own {
            switch_and_verify(&st, &st.address)?;
        }
        if pool::deregister(&st.pool_miner_id, &st.pool_token).is_err() {
            st.pool_pending_leave = Some((st.pool_miner_id.clone(), st.pool_token.clone()));
        }
        st.pool_enabled = false;
        st.pool_miner_id.clear();
        st.pool_token.clear();
        common::save_state(&st);
        let s = miner_status_now(&st);
        Ok(pool::view(&st, s.as_ref()))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Every 10 minutes: retry an undelivered leave, then report work while in the pool.
fn pool_report_once() {
    let Ok(_g) = POOL_LOCK.try_lock() else { return };
    if BUSY.load(std::sync::atomic::Ordering::SeqCst) {
        return;
    }
    let st = common::load_state();
    if let Some((id, token)) = st.pool_pending_leave.clone() {
        if pool::deregister(&id, &token).is_ok() {
            let mut s2 = common::load_state();
            s2.pool_pending_leave = None;
            common::save_state(&s2);
        }
    }
    if !st.pool_enabled {
        return;
    }
    let Some(s) = miner_status_now(&st) else { return };
    let Some((body, newest)) = pool::report_body(&st.pool_miner_id, &s, &st.pool_name, st.pool_last_mined) else { return };
    match pool::send_report(&st.pool_token, &body) {
        Ok(()) if newest != st.pool_last_mined => {
            // save only this field, and only if nothing else changed meanwhile
            let mut s2 = common::load_state();
            if s2.pool_enabled && s2.pool_miner_id == st.pool_miner_id {
                s2.pool_last_mined = newest;
                common::save_state(&s2);
            }
        }
        Ok(()) => {}
        Err(e) => common::log(&format!("pool report: {e}")),
    }
}

#[tauri::command]
async fn wallet_engine() -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(wallet::fetch_engine).await.map_err(|e| e.to_string())?
}

#[tauri::command]
fn save_wallet(words: String, password: String, sealed: String, address: String) -> Result<String, String> {
    let dir = wallet::save_backup(&words, &password, &sealed, &address)?;
    let mut st = common::load_state();
    st.address = address;
    st.wallet_notice = true;
    common::save_state(&st);
    Ok(dir)
}

#[tauri::command]
fn ack_wallet() {
    let mut st = common::load_state();
    st.wallet_notice = false;
    common::save_state(&st);
}

#[derive(Clone, Serialize)]
struct DoneMsg {
    ok: bool,
    need_reboot: bool,
    port: u16,
    error: String,
}

#[tauri::command]
fn start_setup(app: AppHandle, rt: tauri::State<Runtime>) -> Result<(), String> {
    // claim BUSY atomically: the dashboard sync and the automatic update use the same flag
    if BUSY.compare_exchange(false, true, std::sync::atomic::Ordering::SeqCst, std::sync::atomic::Ordering::SeqCst).is_err() {
        return Err("正在更新儀表板，約 1 分鐘，請稍後再按。".into());
    }
    {
        let mut b = rt.busy.lock().unwrap();
        if *b {
            BUSY.store(false, std::sync::atomic::Ordering::SeqCst);
            return Err("安裝正在進行中".into());
        }
        *b = true;
    }
    let app2 = app.clone();
    std::thread::spawn(move || {
        let p = Progress { app: app2.clone() };
        log(&format!("=== setup start, app {} ===", env!("CARGO_PKG_VERSION")));
        let res: Result<DoneMsg, String> = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            #[cfg(windows)]
            {
                match win::setup(&p, common::load_state())? {
                    win::Outcome::NeedReboot => Ok(DoneMsg { ok: false, need_reboot: true, port: 0, error: String::new() }),
                    win::Outcome::Done(st) => {
                        let rt = app2.state::<Runtime>();
                        restart_keepalive(&rt, &st.distro, &st.user);
                        Ok(DoneMsg { ok: true, need_reboot: false, port: st.port, error: String::new() })
                    }
                }
            }
            #[cfg(target_os = "macos")]
            {
                mac::setup(&p)?;
                Ok(DoneMsg { ok: true, need_reboot: false, port: 0, error: String::new() })
            }
            #[cfg(not(any(windows, target_os = "macos")))]
            {
                let _ = &p;
                Err("這個版本只支援 Windows 和 Mac。Linux 請用 install.sh。".to_string())
            }
        }))
        .unwrap_or_else(|_| Err("程式內部錯誤，請按「重試」，並把錯誤紀錄傳給推薦你的人。".to_string()));
        let msg = res.unwrap_or_else(|e| {
            log(&format!("setup failed: {e}"));
            DoneMsg { ok: false, need_reboot: false, port: 0, error: e }
        });
        *app2.state::<Runtime>().busy.lock().unwrap() = false;
        BUSY.store(false, std::sync::atomic::Ordering::SeqCst);
        let _ = app2.emit("setup-done", msg);
    });
    Ok(())
}

#[cfg(windows)]
fn restart_keepalive(rt: &Runtime, distro: &str, user: &str) {
    let mut k = rt.keepalive.lock().unwrap();
    if let Some(mut c) = k.take() {
        let _ = c.kill();
    }
    *k = win::start_keepalive(distro, user);
}

#[tauri::command]
async fn reboot_now() -> Result<(), String> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(win::reboot_now).await.map_err(|e| e.to_string())?
    }
    #[cfg(not(windows))]
    Err("not needed".into())
}

/// PC checks only (no changes). Runs before a wallet is created.
#[tauri::command]
async fn precheck(app: AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(move || win::check(&Progress { app }).map(|_| ())).await.map_err(|e| e.to_string())?
    }
    #[cfg(not(windows))]
    {
        let _ = app;
        Ok(())
    }
}

/// Wait until the dashboard answers, then show it in this window.
#[tauri::command]
async fn open_dashboard(app: AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    {
        let st = common::load_state();
        let port = if st.port == 0 { 8787 } else { st.port };
        let ok = tauri::async_runtime::spawn_blocking(move || {
            for _ in 0..90 {
                if win::health(port) {
                    return true;
                }
                std::thread::sleep(std::time::Duration::from_secs(1));
            }
            false
        })
        .await
        .unwrap_or(false);
        if !ok {
            return Err("儀表板沒有回應。請按「修復」，工具會重新檢查並修好。".into());
        }
        let url: tauri::Url = format!("http://127.0.0.1:{port}/").parse().unwrap();
        if let Some(w) = app.get_webview_window("main") {
            w.navigate(url).map_err(|e| e.to_string())?;
        }
        Ok(())
    }
    #[cfg(target_os = "macos")]
    {
        let _ = app;
        mac::open_sivault()
    }
    #[cfg(not(any(windows, target_os = "macos")))]
    {
        let _ = app;
        Err("unsupported".into())
    }
}

fn open_path(p: &std::path::Path) {
    let _ = std::fs::create_dir_all(if p.extension().is_some() { p.parent().unwrap_or(p) } else { p });
    #[cfg(windows)]
    let _ = std::process::Command::new("explorer.exe").arg(p).spawn();
    #[cfg(target_os = "macos")]
    let _ = std::process::Command::new("/usr/bin/open").arg(p).spawn();
}

#[tauri::command]
fn open_folder(which: String) {
    match which.as_str() {
        "backup" => open_path(&wallet::backup_dir()),
        _ => open_path(&common::log_path()),
    }
}

/// Open a URL that pool::member_link already checked (the pool's share page or t.me only).
fn open_checked_url(url: &str) {
    #[cfg(windows)]
    let _ = std::process::Command::new("explorer.exe").arg(url).spawn();
    #[cfg(target_os = "macos")]
    let _ = std::process::Command::new("/usr/bin/open").arg(url).spawn();
    #[cfg(not(any(windows, target_os = "macos")))]
    let _ = url;
}

/// Pool member extras. kind: "share" (read-only link, returned so the screen can copy it) or
/// "telegram" (opens the bot so the member presses Start). off = turn it off.
#[tauri::command]
async fn pool_member_link(kind: String, off: bool) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let st = common::load_state();
        if !st.pool_enabled || st.pool_miner_id.is_empty() {
            return Err("先加入礦池才能用這個功能。".into());
        }
        let (path, action) = match (kind.as_str(), off) {
            ("share", false) => ("/api/watch", None),
            ("share", true) => ("/api/watch", Some("revoke")),
            ("telegram", false) => ("/api/tg/link", None),
            ("telegram", true) => ("/api/tg/link", Some("unlink")),
            _ => return Err("unknown".into()),
        };
        let url = pool::member_link(path, &st.pool_miner_id, &st.pool_token, action)?;
        if kind == "telegram" && !url.is_empty() {
            open_checked_url(&url);
        }
        Ok(url)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Open the pool page in the default browser (fixed URL only).
#[tauri::command]
fn open_pool_page() {
    #[cfg(windows)]
    let _ = std::process::Command::new("explorer.exe").arg(pool::POOL_BASE).spawn();
    #[cfg(target_os = "macos")]
    let _ = std::process::Command::new("/usr/bin/open").arg(pool::POOL_BASE).spawn();
}

#[tauri::command]
fn read_log() -> String {
    let t = std::fs::read_to_string(common::log_path()).unwrap_or_default();
    let lines: Vec<&str> = t.lines().collect();
    lines[lines.len().saturating_sub(200)..].join("\n")
}

#[derive(Serialize, Default)]
struct UpdateInfo {
    available: bool,
    latest: String,
    critical: bool,
    notes: String,
    page: String,
}


/// The public build never picks up a personal installer ("Nancy" in the name). The personal build takes a
/// personal installer if a release has one, else the public one, but only once this PC is set up: then the
/// owner's address is saved in state.json and in the miner's own config, and the public build keeps using it
/// (it creates a wallet only when no address exists).
fn installer_fits(name: &str) -> bool {
    if !name.ends_with("-setup.exe") {
        return false;
    }
    if common::preset_address().is_none() {
        return !name.contains("Nancy");
    }
    let st = common::load_state();
    name.contains("Nancy") || (st.installed && common::is_full_address(&st.address))
}

/// The installer this PC takes from a list of release file names: the personal one if it fits, else the x64 one.
/// `version`: only an installer of exactly that version (used to keep the previous installer).
#[cfg_attr(not(windows), allow(dead_code))]
fn pick_installer(names: &[&str], version: Option<&str>) -> Option<String> {
    let ok = |n: &str| installer_fits(n) && version.map_or(true, |v| n.contains(&format!("_{v}_")));
    let find = |pred: &dyn Fn(&str) -> bool| names.iter().map(|n| *n).find(|&n| ok(n) && pred(n)).map(str::to_string);
    find(&|n| n.contains("Nancy") && n.contains("x64")).or_else(|| find(&|n| n.contains("x64"))).or_else(|| find(&|_| true))
}

/// Files of the update machinery: %LOCALAPPDATA%\SIWORLD Miner\update (health mark, bad versions, kept installer).
fn update_dir() -> std::path::PathBuf {
    let d = common::app_dir().join("update");
    let _ = std::fs::create_dir_all(&d);
    d
}

/// The app's anonymous install id (the same random id the self-diagnosis uses; its first 8 characters are shown on
/// the status screen). A staged release names the PCs that get it first by this id. It never leaves the PC for this.
fn install_id() -> String {
    let mut st = common::load_state();
    if st.diag_id.len() != 32 {
        st.diag_id = diag::new_id();
        common::save_state(&st);
    }
    st.diag_id
}

/// "Started OK": this version runs and its update loop is alive. The update guard waits for this mark after an
/// update and puts the previous version back if it does not come.
#[cfg_attr(not(windows), allow(dead_code))]
fn mark_healthy() {
    let _ = std::fs::write(update_dir().join("health.txt"), rollout::health_mark(env!("CARGO_PKG_VERSION")));
}

fn bad_versions() -> String {
    std::fs::read_to_string(update_dir().join("bad-versions.txt")).unwrap_or_default()
}

/// SHA256SUMS of release `tag` and the release's download base, only if the owner's signature over it checks out.
fn signed_sums(tag: &str) -> Result<(String, String), String> {
    if tag.is_empty() || !tag.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)) {
        return Err(format!("odd release tag {tag:?}"));
    }
    let base = format!("https://github.com/{REPO}/releases/download/{tag}/");
    let sums = common::get_text(&format!("{base}SHA256SUMS"), 3)?;
    // the release must carry SHA256SUMS.sig made with the owner's offline key; no signature, no update
    let sig = common::get_text(&format!("{base}SHA256SUMS.sig"), 3).map_err(|_| format!("{tag} 沒有簽章檔 SHA256SUMS.sig，不更新"))?;
    if !common::sums_signature_ok(sums.as_bytes(), &sig) {
        return Err(format!("{tag} 簽章驗證失敗，不更新"));
    }
    Ok((sums, base))
}

/// May this PC install release `tag` now? Not a version the update guard marked bad, signed SHA256SUMS, and the
/// signed staged rollout (if the release has one) includes this PC. Returns the signed SHA256SUMS and download base.
fn release_gate(tag: &str) -> Result<(String, String), String> {
    if rollout::is_bad_version(&bad_versions(), tag) {
        return Err(format!("{tag} 曾在這台電腦啟動失敗（已退回上一版），不再自動安裝"));
    }
    let (sums, base) = signed_sums(tag)?;
    let ro = if rollout::listed_hash(&sums, rollout::ROLLOUT_FILE).is_some() {
        common::get_bytes(&format!("{base}{}", rollout::ROLLOUT_FILE), 2).ok()
    } else {
        None
    };
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0);
    match rollout::rollout_gate(&sums, ro.as_deref(), tag, &install_id(), now) {
        rollout::Gate::Skip(why) => Err(why),
        rollout::Gate::Everyone => Ok((sums, base)),
        g => {
            log_once(&format!("staged release {tag}: this PC is included ({g:?})"));
            Ok((sums, base))
        }
    }
}

/// Log a "not updating" reason only when it changes (the check runs every 10 minutes).
fn log_once(msg: &str) {
    static LAST: Mutex<String> = Mutex::new(String::new());
    let mut l = LAST.lock().unwrap_or_else(|e| e.into_inner());
    if *l != msg {
        log(msg);
        *l = msg.to_string();
    }
}

/// Keep the installer of the version running now, so the update guard can put it back if the new version does not
/// start. Taken only from this version's own release and only if that release's owner signature checks out; reused
/// when already kept. Older kept installers are removed.
#[cfg(windows)]
fn keep_previous_installer() -> Result<(std::path::PathBuf, String), String> {
    let cur = env!("CARGO_PKG_VERSION");
    let (sums, base) = signed_sums(&format!("v{cur}"))?;
    let names: Vec<&str> = sums.lines().filter_map(|l| l.split_whitespace().nth(1)).map(|n| n.trim_start_matches('*')).collect();
    let name = pick_installer(&names, Some(cur)).ok_or(format!("v{cur} 沒有這台電腦能用的安裝檔"))?;
    if !name.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)) {
        return Err("odd installer name".into());
    }
    let want = common::sum_for(&sums, &name).ok_or("SHA256SUMS 裡沒有安裝檔")?;
    let dir = update_dir().join("prev");
    let _ = std::fs::create_dir_all(&dir);
    if let Ok(rd) = std::fs::read_dir(&dir) {
        for e in rd.flatten() {
            if e.file_name().to_string_lossy() != name.as_str() {
                let _ = std::fs::remove_file(e.path());
            }
        }
    }
    let dest = dir.join(&name);
    common::download_verified(&format!("{base}{name}"), &dest, &want, |_, _| {})?;
    Ok((dest, want))
}

/// The release everyone should run, read like 罗宾猫雷达 does: from the release files themselves
/// (github.com/.../releases/latest/download/SHA256SUMS), not from the GitHub API, which allows only 60 requests
/// an hour per internet address (an office with several PCs would be refused). The result has the shape of an API
/// release (tag_name, assets with browser_download_url) so the rest of the update code is unchanged. Falls back to
/// the API (newest published release, test releases excluded) only if the files cannot be read. An installed app
/// updates whenever its version differs from this one, whatever the numbers (owner decision).
fn latest_release() -> Result<serde_json::Value, String> {
    let base = format!("https://github.com/{REPO}/releases/latest/download/");
    match common::get_text(&format!("{base}SHA256SUMS"), 1).ok().and_then(|sums| release_from_sums(&sums, REPO)) {
        Some(r) => Ok(r),
        None => {
            let b = common::get_bytes(&format!("https://api.github.com/repos/{REPO}/releases?per_page=15"), 1)?;
            let v: serde_json::Value = serde_json::from_slice(&b).map_err(|e| e.to_string())?;
            v.as_array()
                .and_then(|a| a.iter().find(|r| !r["draft"].as_bool().unwrap_or(false) && !r["prerelease"].as_bool().unwrap_or(false) && r["tag_name"].as_str().unwrap_or("").starts_with('v')))
                .cloned()
                .ok_or_else(|| "no desktop release".to_string())
        }
    }
}

/// Builds a release description from a SHA256SUMS file ("<sha>  <name>" lines). The version comes from the
/// installer names (SIWORLD-Miner_<version>_x64-setup.exe / _aarch64.dmg); None if no installer is listed.
fn release_from_sums(sums: &str, repo: &str) -> Option<serde_json::Value> {
    let names: Vec<String> = sums
        .lines()
        .filter_map(|l| l.split_whitespace().nth(1).map(|n| n.trim_start_matches('*').to_string()))
        .filter(|n| n.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)))
        .collect();
    let ver = names.iter().find_map(|n| {
        let rest = n.strip_prefix("SIWORLD-Miner_")?;
        let v = rest.split('_').next()?;
        (!v.is_empty() && v.chars().all(|c| c.is_ascii_digit() || c == '.')).then(|| v.to_string())
    })?;
    let tag = format!("v{ver}");
    let mut assets: Vec<serde_json::Value> = names
        .iter()
        .map(|n| serde_json::json!({"name": n, "browser_download_url": format!("https://github.com/{repo}/releases/download/{tag}/{n}")}))
        .collect();
    assets.push(serde_json::json!({"name": "SHA256SUMS", "browser_download_url": format!("https://github.com/{repo}/releases/download/{tag}/SHA256SUMS")}));
    Some(serde_json::json!({"tag_name": tag, "draft": false, "body": "", "html_url": format!("https://github.com/{repo}/releases/tag/{tag}"), "assets": assets}))
}

/// How often an installed PC looks for a newly published release (owner decision: updates reach users promptly).
#[cfg_attr(not(windows), allow(dead_code))]
const UPDATE_CHECK_S: u64 = 600;
/// How often the dashboard inside WSL is compared with (and forced to) this app's version.
#[cfg_attr(not(windows), allow(dead_code))]
const DASHBOARD_SYNC_S: u64 = 600;

/// The dashboard must run exactly this app's version. If its version cannot be read, refresh only when this app
/// has not already brought it up to date (otherwise an unreadable file would reinstall it every 10 minutes).
#[cfg_attr(not(windows), allow(dead_code))]
fn dashboard_needs_refresh(installed: Option<&str>, recorded: &str, app: &str) -> bool {
    match installed {
        Some(v) => v.trim() != app,
        None => recorded.trim() != app,
    }
}

/// A few seconds to a couple of minutes, different on every PC, so PCs behind one internet address do not all
/// ask GitHub at the same moment.
#[cfg_attr(not(windows), allow(dead_code))]
fn jitter_s() -> u64 {
    let n = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.subsec_nanos()).unwrap_or(0);
    (n as u64 ^ std::process::id() as u64) % 120
}

/// Seconds to wait before the next dashboard refresh attempt: quick retries first, then every 10 minutes.
#[cfg_attr(not(windows), allow(dead_code))]
fn refresh_retry_delay_s(attempt: u32) -> u64 {
    match attempt {
        0 => 30,
        1 => 60,
        2 => 120,
        3 => 300,
        _ => 600,
    }
}

fn same_version(tag: &str) -> bool {
    tag.trim().trim_start_matches('v') == env!("CARGO_PKG_VERSION")
}

/// 1.1.7: only a NEWER release is an update (a test build on the owner's PC was "updated" back to the older
/// published release, because any different version counted). Numbers compared part by part: 1.1.10 > 1.1.9.
fn version_newer(tag: &str, current: &str) -> bool {
    let parse = |v: &str| -> Vec<u64> { v.trim().trim_start_matches('v').split('.').map(|x| x.parse::<u64>().unwrap_or(0)).collect() };
    let (a, b) = (parse(tag), parse(current));
    for i in 0..a.len().max(b.len()) {
        let (x, y) = (a.get(i).copied().unwrap_or(0), b.get(i).copied().unwrap_or(0));
        if x != y {
            return x > y;
        }
    }
    false
}

#[tauri::command]
async fn check_update() -> UpdateInfo {
    tauri::async_runtime::spawn_blocking(|| {
        let r = match latest_release() {
            Ok(r) => r,
            Err(e) => {
                log(&format!("update check failed: {e}"));
                return UpdateInfo::default();
            }
        };
        let tag = r["tag_name"].as_str().unwrap_or("").to_string();
        let notes = r["body"].as_str().unwrap_or("").to_string();
        let has_installer = r["assets"].as_array().map_or(false, |a| {
            a.iter().any(|x| installer_fits(x["name"].as_str().unwrap_or(""))) && a.iter().any(|x| x["name"].as_str() == Some("SHA256SUMS"))
        });
        let mut available = has_installer && !tag.is_empty() && !same_version(&tag) && version_newer(&tag, env!("CARGO_PKG_VERSION"));
        if available {
            // signed, not marked bad here, and (staged rollout) meant for this PC now
            if let Err(e) = release_gate(&tag) {
                log_once(&format!("update {tag} not installed on this PC now: {e}"));
                available = false;
            }
        }
        UpdateInfo {
            available,
            critical: notes.contains("[critical]"),
            notes: notes.lines().take(8).collect::<Vec<_>>().join("\n"),
            page: r["html_url"].as_str().unwrap_or("").to_string(),
            latest: tag,
        }
    })
    .await
    .unwrap_or_default()
}

/// The update guard (see update-guard.ps1): installs the new version, waits for its "started OK" mark and puts the
/// kept previous version back once if the mark does not come.
#[cfg(windows)]
const UPDATE_GUARD_PS1: &str = include_str!("update-guard.ps1");

/// One-click (and automatic) update: download the new installer from the latest GitHub release, check it against
/// that release's owner-signed SHA256SUMS (and its signed staged rollout), keep this version's own signed installer
/// for a rollback, then hand over to the update guard, which installs silently and watches the new version start.
#[tauri::command]
async fn do_update(app: AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    {
        let (path, new_sha, tag, prev) = tauri::async_runtime::spawn_blocking(|| -> Result<(std::path::PathBuf, String, String, Option<(std::path::PathBuf, String)>), String> {
            let r = latest_release()?;
            let tag = r["tag_name"].as_str().unwrap_or("").to_string();
            if !version_newer(&tag, env!("CARGO_PKG_VERSION")) {
                return Err("已經是最新版".into());   // never install an older release over a newer build
            }
            let assets = r["assets"].as_array().cloned().unwrap_or_default();
            let names: Vec<&str> = assets.iter().filter_map(|a| a["name"].as_str()).collect();
            let name = pick_installer(&names, None).ok_or("新版沒有可用的 Windows 安裝檔")?;
            let (sums, base) = release_gate(&tag)?;
            let want = common::sum_for(&sums, &name).ok_or("SHA256SUMS 裡沒有安裝檔")?;
            let dest = std::env::temp_dir().join(&name);
            common::download_verified(&format!("{base}{name}"), &dest, &want, |_, _| {})?;
            let prev = match keep_previous_installer() {
                Ok(p) => Some(p),
                Err(e) => {
                    // e.g. a test build that was never published: update anyway, but say that no automatic way back exists
                    log(&format!("update: could not keep the installer of {} ({e}); no automatic rollback for this update", env!("CARGO_PKG_VERSION")));
                    None
                }
            };
            Ok((dest, want, tag, prev))
        })
        .await
        .map_err(|e| e.to_string())??;
        let exe = std::env::current_exe().map_err(|e| e.to_string())?;
        let (path_s, exe_s) = (path.display().to_string(), exe.display().to_string());
        let prev_s = prev.as_ref().map(|(p, h)| (p.display().to_string(), h.clone()));
        let plan = rollout::pending_json(&rollout::Pending {
            new_version: &tag,
            new_installer: &path_s,
            new_sha256: &new_sha,
            prev_version: env!("CARGO_PKG_VERSION"),
            prev_installer: prev_s.as_ref().map(|(p, h)| (p.as_str(), h.as_str())),
            app_exe: &exe_s,
        })?;
        let dir = update_dir();
        let guard = dir.join("update-guard.ps1");
        std::fs::write(dir.join("pending.json"), plan).map_err(|e| e.to_string())?;
        std::fs::write(&guard, UPDATE_GUARD_PS1.replace("\r\n", "\n").replace('\n', "\r\n")).map_err(|e| e.to_string())?;
        use std::os::windows::process::CommandExt;
        std::process::Command::new("powershell.exe")
            .args(["-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File"])
            .arg(&guard)
            .creation_flags(0x0800_0000)
            .spawn()
            .map_err(|e| e.to_string())?;
        log(&format!("update: guard started for {tag} (previous installer kept: {}), exiting", prev.is_some()));
        app.exit(0);
        Ok(())
    }
    #[cfg(not(windows))]
    {
        let _ = app;
        let _ = std::process::Command::new("/usr/bin/open").arg(format!("https://github.com/{REPO}/releases/latest")).spawn();
        Ok(())
    }
}

#[tauri::command]
async fn uninstall(app: AppHandle, remove_everything: bool) -> String {
    #[cfg(windows)]
    {
        if let Some(mut c) = app.state::<Runtime>().keepalive.lock().unwrap().take() {
            let _ = c.kill();
        }
        tauri::async_runtime::spawn_blocking(move || win::uninstall(remove_everything, false)).await.unwrap_or_default()
    }
    #[cfg(not(windows))]
    {
        let _ = (app, remove_everything);
        "請直接把 SIVault 和本工具拖到垃圾桶。".into()
    }
}

// ---------- 2.0.6 (owner 2026-12-23): closing the tool closes it ----------
/// The window's X asks once what to do; the tray's "quit" closes everything without asking.
#[cfg_attr(not(windows), allow(dead_code))]
#[derive(Debug, PartialEq, Clone, Copy)]
enum CloseChoice {
    /// stop mining, stop the dashboard, let WSL go: nothing runs until the user opens the app again
    Everything,
    /// hide the window, keep mining in the background (what X always did before 2.0.6)
    WindowOnly,
    Cancel,
}

#[cfg_attr(not(windows), allow(dead_code))]
const CLOSE_QUESTION: &str = "要完全關閉 SIWORLD 礦機嗎？\n\n「是」：停止挖礦，挖礦用的 WSL 也一起關閉，不再佔用電腦。下次打開工具才會再挖。\n「否」：只關視窗，繼續在背景挖礦。\n「取消」：回到視窗。";

/// X asks whenever this tool is set up (something of ours runs in the background); before that it hides as before.
/// An install or update at work does not change the question: "close everything" then waits or says "not now".
#[cfg_attr(not(windows), allow(dead_code))]
fn close_asks(installed: bool) -> bool {
    installed
}

/// After "close everything" the sign-in autostart (--background) does nothing until the user opens the app.
fn skip_background_start(background: bool, bg_off: bool) -> bool {
    background && bg_off
}

/// The answer of the Yes / No / Cancel box (Windows ids: 6 = Yes, 7 = No, anything else = Cancel or closed).
#[cfg_attr(not(windows), allow(dead_code))]
fn close_choice(answer: i32) -> CloseChoice {
    match answer {
        6 => CloseChoice::Everything,
        7 => CloseChoice::WindowOnly,
        _ => CloseChoice::Cancel,
    }
}

#[cfg(windows)]
static CLOSING: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

#[cfg(windows)]
fn on_close_clicked(app: &AppHandle) {
    use std::sync::atomic::Ordering::SeqCst;
    let st = common::load_state();
    if !close_asks(st.installed && !st.distro.is_empty()) {
        if let Some(w) = app.get_webview_window("main") {
            let _ = w.hide();
        }
        return;
    }
    if CLOSING.swap(true, SeqCst) {
        return; // the question is already on the screen
    }
    use windows_sys::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONQUESTION, MB_SETFOREGROUND, MB_TOPMOST, MB_YESNOCANCEL};
    let w16 = |t: &str| t.encode_utf16().chain(std::iter::once(0)).collect::<Vec<u16>>();
    let (text, title) = (w16(CLOSE_QUESTION), w16("SIWORLD 礦機"));
    let answer = unsafe { MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), MB_YESNOCANCEL | MB_ICONQUESTION | MB_SETFOREGROUND | MB_TOPMOST) };
    CLOSING.store(false, SeqCst);
    match close_choice(answer) {
        CloseChoice::Everything => close_everything(app),
        CloseChoice::WindowOnly => {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.hide();
            }
        }
        CloseChoice::Cancel => {}
    }
}

/// True from the moment "close everything" starts: every background loop that talks to WSL stands still, so nothing
/// wakes WSL up again behind the shutdown.
static CLOSING_ALL: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

fn closing() -> bool {
    CLOSING_ALL.load(std::sync::atomic::Ordering::SeqCst)
}

/// Every background job that talks to WSL holds this from its first WSL call to its last. "Close everything" takes it
/// after raising CLOSING_ALL and keeps it: a job that was running has finished, and none starts afterwards, so
/// nothing can undo the shutdown (remove the "closed" marker, start the miner, wake WSL up again).
static WSL_WORK: Mutex<()> = Mutex::new(());

fn wsl_work() -> Option<std::sync::MutexGuard<'static, ()>> {
    let g = WSL_WORK.lock().unwrap_or_else(|e| e.into_inner());
    if closing() {
        None
    } else {
        Some(g)
    }
}

#[cfg(windows)]
fn tell(text: &str) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONINFORMATION, MB_OK, MB_SETFOREGROUND, MB_TOPMOST};
    let w16 = |t: &str| t.encode_utf16().chain(std::iter::once(0)).collect::<Vec<u16>>();
    let (text, title) = (w16(text), w16("SIWORLD 礦機"));
    unsafe { MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), MB_OK | MB_ICONINFORMATION | MB_SETFOREGROUND | MB_TOPMOST) };
}

/// Closing could not be done now (an install, an app update or an official-miner update is at work): everything stays
/// as it was, the tray icon comes back and the user is told why.
#[cfg(windows)]
fn close_refused(app: &AppHandle, why: &str) {
    CLOSING_ALL.store(false, std::sync::atomic::Ordering::SeqCst);
    if let Some(t) = app.tray_by_id("tray") {
        let _ = t.set_visible(true);
    }
    log(&format!("close refused: {why}"));
    tell(why);
}

/// Stop mining, stop the dashboard, block every restart, shut the mining distro (and WSL when nothing else runs in
/// it) down, remember it, quit. Nothing of this tool uses the PC afterwards until the user opens the app again.
#[cfg(windows)]
fn close_everything(app: &AppHandle) {
    use std::sync::atomic::Ordering::SeqCst;
    if CLOSING_ALL.swap(true, SeqCst) {
        return; // already closing
    }
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.hide();
    }
    // closed means gone from the screen at once; stopping the miner cleanly can take a minute or two
    if let Some(t) = app.tray_by_id("tray") {
        let _ = t.set_visible(false);
    }
    // a background job that is talking to WSL right now finishes first (and none starts after it: CLOSING_ALL)
    let mut work = None;
    for _ in 0..120 {
        match WSL_WORK.try_lock() {
            Ok(g) => {
                work = Some(g);
                break;
            }
            Err(std::sync::TryLockError::Poisoned(e)) => {
                work = Some(e.into_inner());
                break;
            }
            Err(std::sync::TryLockError::WouldBlock) => std::thread::sleep(std::time::Duration::from_secs(1)),
        }
    }
    // an update check holds BUSY for a few seconds: wait for it; a real install or repair keeps it much longer
    let mut got = false;
    if work.is_some() {
        for _ in 0..60 {
            if BUSY.compare_exchange(false, true, SeqCst, SeqCst).is_ok() {
                got = true;
                break;
            }
            std::thread::sleep(std::time::Duration::from_secs(1));
        }
    }
    if !got {
        drop(work);
        close_refused(app, "正在安裝或更新，現在還不能關閉。請幾分鐘後再關一次。");
        return;
    }
    let work_guard = work; // kept until the app exits
    let release = BusyRelease;
    let st = common::load_state();
    if st.installed && !st.distro.is_empty() {
        let closed = win::close_services(&st);
        if closed == win::Closed::UpdateRunning {
            drop(release);
            drop(work_guard); // the message box below can stay open for hours: background work must not wait for it
            close_refused(app, "官方礦工正在更新，現在還不能關閉。請幾分鐘後再關一次。");
            return;
        }
        if let Some(mut c) = app.state::<Runtime>().keepalive.lock().unwrap().take() {
            let _ = c.kill();
        }
        let mut s = common::load_state();
        s.bg_off = true;
        common::save_state(&s);
        log(&format!("closed by the user: everything off ({closed:?})"));
        // the very last step: once WSL is down nothing here may talk to it again
        log(&format!("closed by the user: {}", win::close_wsl(&st)));
    }
    // closed by the user shortly after an update: the guard must not take that for a version that fails to start
    mark_healthy();
    app.exit(0);
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

fn setup_page_url() -> tauri::Url {
    page_url("repair=1")
}

fn page_url(q: &str) -> tauri::Url {
    let base = if cfg!(windows) { "http://tauri.localhost/index.html" } else { "tauri://localhost/index.html" };
    format!("{base}?{q}").parse().unwrap()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let args: Vec<String> = std::env::args().collect();
    // Windows "Apps" uninstaller (windows-hooks.nsh), before it deletes the app files: the same clean-up as "移除" in
    // the app (stop mining, CPU temperature component, .wslconfig). Runs before the single-instance check on purpose.
    #[cfg(windows)]
    if args.iter().any(|a| a == "--uninstall") {
        // silent uninstall (/S -> --quiet): no administrator prompt and no message box
        let quiet = args.iter().any(|a| a == "--quiet");
        let msg = win::uninstall(false, quiet);
        log(&format!("uninstall from Windows Apps: {msg}"));
        // the administrator prompt was declined: say how to remove the CPU temperature component later
        let left = win::temperature_installed();
        if left && !quiet {
            use windows_sys::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONINFORMATION, MB_OK};
            let w = |t: &str| t.encode_utf16().chain(std::iter::once(0)).collect::<Vec<u16>>();
            let (text, title) = (w(&msg), w("SIWORLD 礦機"));
            unsafe { MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), MB_OK | MB_ICONINFORMATION) };
        }
        std::process::exit(if left { 3 } else { 0 });
    }
    #[cfg(windows)]
    retire_legacy_copy();
    let background = args.iter().any(|a| a == "--background");
    let resume = args.iter().any(|a| a == "--resume");
    // the personal build (address baked in) runs by itself on double-click: nothing to choose
    let auto_reboot = args.iter().any(|a| a == "--auto");
    // the personal build (address baked in) and the hand-out build run by themselves on double-click
    let auto = auto_reboot || common::preset_address().is_some() || common::autostart_build();
    // 2.0.6: closed by the user = nothing runs until the user opens the app again
    let reopened = common::load_state().bg_off;
    if skip_background_start(background, reopened) {
        log("background start skipped: the app was closed by the user (it starts again when the user opens it)");
        // an update guard that started us is waiting for "started OK": staying closed on purpose is not a failed
        // start (without the mark it would call this version bad and put the previous one back)
        mark_healthy();
        return;
    }

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
            // A second launch (desktop icon, RunOnce --resume, autostart) just brings this window back.
            if closing() {
                return; // this copy is shutting everything down and exits in a moment: do not show it again
            }
            show_main(app);
            if argv.iter().any(|a| a == "--resume" || a == "--auto") {
                let _ = app.emit("resume", ());
            }
        }))
        .manage(Runtime { resume, auto, auto_reboot, reopened, ..Default::default() })
        .invoke_handler(tauri::generate_handler![
            info,
            diagnose,
            set_diag_reports,
            diag_info,
            pool_view,
            pool_join,
            pool_leave,
            open_pool_page,
            pool_member_link,
            wallet_needed,
            wallet_engine,
            save_wallet,
            ack_wallet,
            start_setup,
            reboot_now,
            precheck,
            open_dashboard,
            open_folder,
            read_log,
            check_update,
            do_update,
            uninstall
        ])
        .setup(move |app| {
            // only the one running copy gets here (a second launch ends in the single-instance check above): the
            // user opened the app again, so "closed" is over
            if reopened {
                let mut s = common::load_state();
                s.bg_off = false;
                common::save_state(&s);
            }
            // pool: retry undelivered leaves and report work every 10 minutes (returns at once when solo)
            std::thread::spawn(|| loop {
                std::thread::sleep(std::time::Duration::from_secs(600));
                let Some(_work) = wsl_work() else { continue };
                let _ = std::panic::catch_unwind(pool_report_once);
            });
            log(&format!("app {} start (background={background}, resume={resume})", env!("CARGO_PKG_VERSION")));
            let open_i = MenuItem::with_id(app, "open", "打開 SIWORLD 礦機", true, None::<&str>)?;
            let status_i = MenuItem::with_id(app, "status", "這台電腦有在挖嗎？", true, None::<&str>)?;
            let repair_i = MenuItem::with_id(app, "repair", "檢查／修復", true, None::<&str>)?;
            let backup_i = MenuItem::with_id(app, "backup", "錢包備份資料夾", true, None::<&str>)?;
            let log_i = MenuItem::with_id(app, "log", "錯誤紀錄", true, None::<&str>)?;
            let quit_i = MenuItem::with_id(app, "quit", if cfg!(windows) { "結束程式（停止挖礦，背景全部關閉）" } else { "結束程式" }, true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open_i, &status_i, &repair_i, &backup_i, &log_i, &quit_i])?;
            TrayIconBuilder::with_id("tray")
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("SIWORLD 礦機")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, e| match e.id.as_ref() {
                    "open" => show_main(app),
                    "status" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.navigate(page_url("diag=1"));
                        }
                        show_main(app)
                    }
                    "repair" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.navigate(setup_page_url());
                        }
                        show_main(app)
                    }
                    "backup" => open_path(&wallet::backup_dir()),
                    "log" => open_path(&common::log_path()),
                    "quit" => {
                        #[cfg(windows)]
                        {
                            let a = app.clone();
                            std::thread::spawn(move || close_everything(&a));
                        }
                        #[cfg(not(windows))]
                        app.exit(0)
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, e| {
                    if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = e {
                        show_main(tray.app_handle());
                    }
                })
                .build(app)?;

            if background {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.hide();
                }
            }
            #[cfg(windows)]
            {
                let st = common::load_state();
                if st.installed && !st.distro.is_empty() {
                    // also repairs the sign-in entry after an update or a moved install
                    win::register_autostart();
                    // automatic updates (owner decision: every published update reaches every PC promptly):
                    // 3 minutes after start, then every 10 minutes, install the published release if this app's
                    // version differs from it (SHA-256 checked; mining keeps running)
                    let ha = app.handle().clone();
                    std::thread::spawn(move || loop {
                        std::thread::sleep(std::time::Duration::from_secs(180 + jitter_s()));
                        if closing() {
                            continue;
                        }
                        // this version runs and its updater is alive: the update guard waits for this mark
                        mark_healthy();
                        // hold BUSY from the check until the installer takes over (or the update fails), so the
                        // dashboard sync never starts an install that the app's exit would cut off
                        if BUSY.compare_exchange(false, true, std::sync::atomic::Ordering::SeqCst, std::sync::atomic::Ordering::SeqCst).is_ok() {
                            let _release = BusyRelease;
                            let u = tauri::async_runtime::block_on(check_update());
                            if u.available {
                                common::log(&format!("auto update: {} -> {}", env!("CARGO_PKG_VERSION"), u.latest));
                                if let Err(e) = tauri::async_runtime::block_on(do_update(ha.clone())) {
                                    common::log(&format!("auto update failed (retried later): {e}"));
                                }
                            }
                        }
                        std::thread::sleep(std::time::Duration::from_secs(UPDATE_CHECK_S - 180));
                    });
                    // The dashboard inside WSL is forced to this app's version: checked at start and every 10
                    // minutes, whatever happened before (a failed refresh, an older app, a manual change). A mismatch
                    // reinstalls it from the payload in this app; a failure is retried by itself.
                    let hr = app.handle().clone();
                    std::thread::spawn(move || {
                        // give WSL and its systemd a minute after sign-in before the first check
                        std::thread::sleep(std::time::Duration::from_secs(60));
                        let mut failures: u32 = 0;
                        let mut last_ok: Option<std::time::Instant> = None;
                        loop {
                            let Some(work) = wsl_work() else {
                                std::thread::sleep(std::time::Duration::from_secs(5));
                                continue;
                            };
                            let mut wait = DASHBOARD_SYNC_S;
                            let st = common::load_state();
                            // read the version without holding BUSY (wsl can take a while)
                            let have = win::dashboard_version(&st.distro, &st.user);
                            let recently_ok = last_ok.map(|t| t.elapsed().as_secs() < 24 * 3600).unwrap_or(false);
                            if dashboard_needs_refresh(have.as_deref(), &st.version, env!("CARGO_PKG_VERSION")) {
                                if recently_ok {
                                    // refreshed fine but the version still differs (a packaging mistake): do not
                                    // reinstall every 10 minutes; try again a day later
                                    common::log(&format!("dashboard still {} after a successful update to {}: not retrying for 24 h", have.as_deref().unwrap_or("unknown"), env!("CARGO_PKG_VERSION")));
                                } else if BUSY.compare_exchange(false, true, std::sync::atomic::Ordering::SeqCst, std::sync::atomic::Ordering::SeqCst).is_ok() {
                                    let release = BusyRelease;
                                    common::log(&format!("dashboard {} -> {}: updating", have.as_deref().unwrap_or("unknown"), env!("CARGO_PKG_VERSION")));
                                    let r = std::panic::catch_unwind(|| win::refresh_dashboard(&st))
                                        .unwrap_or_else(|_| Err("refresh panicked".into()));
                                    drop(release);
                                    match r {
                                        Ok(()) => {
                                            failures = 0;
                                            last_ok = Some(std::time::Instant::now());
                                            let mut s = common::load_state();
                                            s.version = env!("CARGO_PKG_VERSION").into();
                                            common::save_state(&s);
                                            // a window opened before the refresh still shows the old page
                                            if let Some(w) = hr.get_webview_window("main") {
                                                if w.url().map(|u| u.host_str() == Some("127.0.0.1")).unwrap_or(false) {
                                                    let _ = w.eval("location.reload()");
                                                }
                                            }
                                        }
                                        Err(e) => {
                                            wait = refresh_retry_delay_s(failures);
                                            failures += 1;
                                            common::log(&format!("dashboard update failed (retrying in {wait} s): {e}"));
                                        }
                                    }
                                } else {
                                    wait = 30; // an update or setup holds BUSY: look again shortly
                                }
                            }
                            drop(work); // never across the wait: "close everything" needs it
                            std::thread::sleep(std::time::Duration::from_secs(wait));
                        }
                    });
                    let h = app.handle().clone();
                    std::thread::spawn(move || {
                        let rt = h.state::<Runtime>();
                        // held to the end: a close that comes right after the start waits until this is done
                        let Some(_work) = wsl_work() else { return };
                        restart_keepalive(&rt, &st.distro, &st.user);
                        if rt.reopened {
                            win::resume_after_close(&st);
                        }
                    });
                    // self-check every 30 minutes: restarts a stopped miner, reports the anonymous status
                    std::thread::spawn(|| loop {
                        std::thread::sleep(std::time::Duration::from_secs(120));
                        let _ = std::panic::catch_unwind(run_diagnosis);
                        std::thread::sleep(std::time::Duration::from_secs(1680));
                    });

                } else {
                    // not set up yet (no update loop): "started OK" after a minute of running
                    std::thread::spawn(|| {
                        std::thread::sleep(std::time::Duration::from_secs(60));
                        mark_healthy();
                    });
                }
            }
            Ok(())
        })
        .on_window_event(|w, e| {
            // 2.0.6: X asks once: close everything (stop mining, background off) or only the window (keep mining).
            if let WindowEvent::CloseRequested { api, .. } = e {
                if w.label() == "main" {
                    api.prevent_close();
                    #[cfg(windows)]
                    {
                        let a = w.app_handle().clone();
                        std::thread::spawn(move || on_close_clicked(&a));
                    }
                    #[cfg(not(windows))]
                    {
                        let _ = w.hide();
                    }
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|_app, _e| {});
}

#[cfg(test)]
mod tests {
    #[test]
    fn release_is_read_from_the_checksum_file() {
        let sums = "6add  SIWORLD-Miner_1.1.4_aarch64.dmg\n0965 *SIWORLD-Miner_1.1.4_x64-setup.exe\n";
        let r = super::release_from_sums(sums, "o/r").unwrap();
        assert_eq!(r["tag_name"], "v1.1.4");
        let a = r["assets"].as_array().unwrap();
        assert!(a.iter().any(|x| x["name"] == "SIWORLD-Miner_1.1.4_x64-setup.exe"
            && x["browser_download_url"] == "https://github.com/o/r/releases/download/v1.1.4/SIWORLD-Miner_1.1.4_x64-setup.exe"));
        assert!(a.iter().any(|x| x["name"] == "SHA256SUMS"));
        assert!(super::release_from_sums("garbage", "o/r").is_none());
        assert!(super::release_from_sums("ab  ../evil_1.0_x64-setup.exe", "o/r").is_none());
    }

    #[test]
    fn dashboard_is_forced_to_the_app_version() {
        assert!(!super::dashboard_needs_refresh(Some("1.1.3"), "1.1.1", "1.1.3"));
        assert!(!super::dashboard_needs_refresh(Some(" 1.1.3\n"), "1.1.3", "1.1.3"));
        assert!(super::dashboard_needs_refresh(Some("1.1.1"), "1.1.3", "1.1.3")); // the file wins over the record
        assert!(super::dashboard_needs_refresh(Some("2.1.7"), "1.1.3", "1.1.3")); // any difference, not only older
        assert!(super::dashboard_needs_refresh(None, "1.1.1", "1.1.3"));
        assert!(!super::dashboard_needs_refresh(None, "1.1.3", "1.1.3")); // unreadable, already refreshed: no loop
        assert!(super::jitter_s() < 120);
        assert_eq!(super::UPDATE_CHECK_S, 600);
        assert_eq!(super::DASHBOARD_SYNC_S, 600);
    }

    #[test]
    fn closing_the_tool_closes_it() {
        use super::CloseChoice::*;
        // the Yes / No / Cancel box: Yes closes everything, No keeps mining with the window hidden
        assert_eq!(super::close_choice(6), Everything);
        assert_eq!(super::close_choice(7), WindowOnly);
        for other in [2, 0, -1, 1] {
            assert_eq!(super::close_choice(other), Cancel); // Cancel, Esc, a failed box: nothing happens
        }
        // X asks only when this tool has something running in the background and no install/update is at work
        assert!(super::close_asks(true));
        assert!(!super::close_asks(false));
        // closed by the user: the sign-in autostart stays quiet; opening the app by hand always starts
        assert!(super::skip_background_start(true, true));
        assert!(!super::skip_background_start(false, true));
        assert!(!super::skip_background_start(true, false));
        assert!(super::CLOSE_QUESTION.contains("停止挖礦") && super::CLOSE_QUESTION.contains("繼續在背景挖礦"));
        assert!(!super::closing());
    }

    #[cfg(windows)]
    #[test]
    fn what_the_close_script_answered() {
        use crate::win::{parse_closed, shutdown_wanted, Closed};
        assert_eq!(parse_closed("noise\nCLOSE_UPDATE_RUNNING\n"), Closed::UpdateRunning);
        assert_eq!(parse_closed("warn\nclosed miner=inactive dashboard=inactive\n"), Closed::Done("closed miner=inactive dashboard=inactive".into()));
        assert_eq!(parse_closed(""), Closed::NoAnswer);
        assert_eq!(parse_closed("wsl: error"), Closed::NoAnswer);
        // WSL as a whole goes down only when no other distro is left running
        assert!(shutdown_wanted(Some(&[])));
        assert!(!shutdown_wanted(Some(&["docker-desktop".to_string()])));
        assert!(!shutdown_wanted(None)); // WSL did not answer: unknown is not "nothing else runs"
        use crate::win::parse_running;
        assert_eq!(parse_running("Ubuntu\ndocker-desktop\n"), Some(vec!["Ubuntu".to_string(), "docker-desktop".to_string()]));
        assert_eq!(parse_running("沒有執行中的發行版。\n"), Some(vec![]));
        assert_eq!(parse_running("timed out after 30s"), None);
        assert_eq!(parse_running("cannot start wsl.exe: not found"), None);
        // 2.0.8: the whole VM is shut down only when WSL's own list of installed distros names ours
        use crate::win::wsl_answers;
        assert!(wsl_answers("Ubuntu\ndocker-desktop\n", "Ubuntu"));
        assert!(wsl_answers("ubuntu\n", "Ubuntu"));
        assert!(!wsl_answers("存取被拒。\nError code: Wsl/Service/E_ACCESSDENIED\n", "Ubuntu"));
        assert!(!wsl_answers("", "Ubuntu"));
        assert!(!wsl_answers("timed out after 30s", "Ubuntu"));
        assert!(!wsl_answers("docker-desktop\n", "Ubuntu"));
    }

    #[test]
    fn dashboard_refresh_keeps_retrying_every_ten_minutes() {
        let d: Vec<u64> = (0..7).map(super::refresh_retry_delay_s).collect();
        assert_eq!(d, vec![30, 60, 120, 300, 600, 600, 600]);
        assert_eq!(super::refresh_retry_delay_s(u32::MAX), 600);
    }

    #[test]
    fn public_build_never_takes_the_personal_installer() {
        let public = "SIWORLD-Miner_2.2.0_x64-setup.exe";
        let personal = "SIWORLD-Nancy_2.2.0_x64-setup.exe";
        if crate::common::preset_address().is_some() {
            assert!(super::installer_fits(personal) && !super::installer_fits(public));
        } else {
            assert!(super::installer_fits(public) && !super::installer_fits(personal));
        }
        assert!(!super::installer_fits("SHA256SUMS"));
    }

    #[test]
    fn previous_installer_is_exactly_this_version() {
        let names = ["SHA256SUMS", "ROLLOUT", "SIWORLD-Miner_2.0.3_aarch64.dmg", "SIWORLD-Miner_2.0.3_x64-setup.exe", "SIWORLD-Miner_2.0.30_x64-setup.exe"];
        if crate::common::preset_address().is_none() {
            assert_eq!(super::pick_installer(&names, Some("2.0.3")).as_deref(), Some("SIWORLD-Miner_2.0.3_x64-setup.exe"));
            assert_eq!(super::pick_installer(&names, Some("2.0.30")).as_deref(), Some("SIWORLD-Miner_2.0.30_x64-setup.exe"));
            assert!(super::pick_installer(&names, Some("2.0.4")).is_none());
            assert!(super::pick_installer(&names, None).is_some());
        }
        assert!(super::pick_installer(&["SHA256SUMS", "ROLLOUT"], None).is_none());
    }

    #[test]
    fn versions() {
        let me = env!("CARGO_PKG_VERSION");
        assert!(super::same_version(&format!("v{me}")) && super::same_version(me));
        assert!(!super::same_version("v0.0.1"));
        assert!(super::version_newer("v1.1.8", "1.1.7") && super::version_newer("1.1.10", "1.1.9") && super::version_newer("1.2", "1.1.9"));
        assert!(!super::version_newer("v1.1.6", "1.1.7") && !super::version_newer("v1.1.7", "1.1.7") && !super::version_newer("", "1.1.7"));
    }
}

/// Until 2.1.5 the personal build copied itself to %LOCALAPPDATA%\SIWORLD Miner\SIWORLD-Nancy.exe and ran
/// that copy; updates then kept running (and autostarting) the old copy. Now everything runs from the
/// installed exe. Once: close a running old copy (only the window/tray app; mining runs in WSL) and delete it.
/// register_autostart() later points the sign-in entry at this exe.
#[cfg(windows)]
fn retire_legacy_copy() {
    let legacy = common::app_dir().join("SIWORLD-Nancy.exe");
    if !legacy.exists() {
        return;
    }
    let Ok(me) = std::env::current_exe() else { return };
    use std::os::windows::process::CommandExt;
    if me.canonicalize().ok() == legacy.canonicalize().ok() {
        // started from the old copy (old sign-in entry): hand over to the installed app, which then
        // deletes this copy and points the sign-in entry at itself. Wait 2 s so the single-instance
        // check in the installed app does not find this process still running.
        let Some(base) = std::env::var_os("LOCALAPPDATA") else { return };
        let installed = std::path::Path::new(&base).join("SIWORLD 礦機").join("SIWORLD-Miner.exe");
        if !installed.exists() {
            return; // nothing installed to hand over to: keep running from this copy
        }
        let args: Vec<String> = std::env::args().skip(1).map(|a| format!("'{}'", a.replace('\'', "''"))).collect();
        let script = format!(
            "Start-Sleep -Seconds 2; Start-Process -FilePath '{}'{}",
            installed.display().to_string().replace('\'', "''"),
            if args.is_empty() { String::new() } else { format!(" -ArgumentList {}", args.join(",")) }
        );
        if std::process::Command::new("powershell.exe")
            .args(["-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", &script])
            .creation_flags(0x0800_0000)
            .spawn()
            .is_ok()
        {
            common::log("old SIWORLD-Nancy.exe copy started: handing over to the installed app");
            std::process::exit(0);
        }
        return;
    }
    // the old copy is only the window/tray app (closing its window just hides it), so end it directly
    let _ = std::process::Command::new("taskkill")
        .args(["/F", "/IM", "SIWORLD-Nancy.exe"])
        .creation_flags(0x0800_0000)
        .output();
    for i in 0..10 {
        if std::fs::remove_file(&legacy).is_ok() {
            common::log("retired the old SIWORLD-Nancy.exe copy; running from the installed app");
            return;
        }
        if i == 4 {
            let _ = std::process::Command::new("taskkill")
                .args(["/F", "/IM", "SIWORLD-Nancy.exe"])
                .creation_flags(0x0800_0000)
                .output();
        }
        std::thread::sleep(std::time::Duration::from_millis(500));
    }
    common::log("could not remove the old SIWORLD-Nancy.exe copy (will retry next start)");
}
