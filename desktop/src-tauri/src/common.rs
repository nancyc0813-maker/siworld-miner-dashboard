//! Shared helpers: app folders, log file, saved state, HTTPS downloads with SHA-256 checks.
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fs;
use std::io::{Read, Write};
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::Duration;

pub const APP_DIR_NAME: &str = "SIWORLD Miner";
pub const UA: &str = concat!("SIWORLD-Miner-App/", env!("CARGO_PKG_VERSION"));

static LOG_LOCK: Mutex<()> = Mutex::new(());

/// %LOCALAPPDATA%\SIWORLD Miner (Windows) or ~/Library/Application Support/SIWORLD Miner (macOS).
pub fn app_dir() -> PathBuf {
    let base = dirs::data_local_dir().unwrap_or_else(std::env::temp_dir);
    let d = base.join(APP_DIR_NAME);
    let _ = fs::create_dir_all(&d);
    d
}

pub fn log_path() -> PathBuf {
    let d = app_dir().join("logs");
    let _ = fs::create_dir_all(&d);
    d.join("app.log")
}

/// Append one line to the log. Never panics. Keeps the file under ~2 MB.
pub fn log(msg: &str) {
    let _g = LOG_LOCK.lock();
    let p = log_path();
    if let Ok(m) = fs::metadata(&p) {
        if m.len() > 2_000_000 {
            let _ = fs::rename(&p, p.with_extension("old.log"));
        }
    }
    if let Ok(mut f) = fs::OpenOptions::new().create(true).append(true).open(&p) {
        let ts = chrono::Local::now().format("%Y-%m-%d %H:%M:%S");
        for line in msg.lines() {
            let _ = writeln!(f, "{ts} {line}");
        }
    }
}

#[derive(Serialize, Deserialize, Default, Clone, Debug)]
pub struct State {
    /// WSL distro that runs the miner (Windows only).
    #[serde(default)]
    pub distro: String,
    /// Linux user inside that distro.
    #[serde(default)]
    pub user: String,
    #[serde(default)]
    pub port: u16,
    /// Public payout address created by this app (never a seed or key).
    #[serde(default)]
    pub address: String,
    #[serde(default)]
    pub installed: bool,
    #[serde(default)]
    pub version: String,
    /// A wallet was created by this app and the user has not seen the "your wallet" notice yet.
    #[serde(default)]
    pub wallet_notice: bool,
    /// Restarts this app asked for. Never more than one: no restart loops.
    #[serde(default)]
    pub reboots: u32,
    /// Random anonymous id for self-diagnosis reports (not linked to any address).
    #[serde(default)]
    pub diag_id: String,
    /// The user turned anonymous self-diagnosis reports off.
    #[serde(default)]
    pub diag_off: bool,
    /// Pool mining (optional; default solo). The token is the worker's pool credential, kept only here.
    #[serde(default)]
    pub pool_enabled: bool,
    #[serde(default)]
    pub pool_name: String,
    #[serde(default)]
    pub pool_miner_id: String,
    #[serde(default)]
    pub pool_token: String,
    #[serde(default)]
    pub pool_last_mined: u64,
    /// The pool address the miner was switched to (to recognise it later).
    #[serde(default)]
    pub pool_address: String,
    /// A "leave" the pool did not receive yet: (miner_id, token); retried by the report thread.
    #[serde(default)]
    pub pool_pending_leave: Option<(String, String)>,
    /// 2.0.6: the user closed the app for good ("close" = everything off). Nothing of this tool runs in the background
    /// until the user opens the app again: the sign-in autostart (--background) does nothing while this is set.
    #[serde(default)]
    pub bg_off: bool,
}

pub fn state_path() -> PathBuf {
    app_dir().join("state.json")
}

/// Personal build only: the owner's PUBLIC payout address, baked in at build time
/// (SIWORLD_PRESET_ADDRESS). The public build has none and creates a wallet for each user instead.
/// Hand-out build (owner request 12/9): no address baked in, but it runs the whole setup by itself on
/// double-click, including creating the user's own wallet on their PC (same steps as pressing Start).
pub fn autostart_build() -> bool {
    option_env!("SIWORLD_AUTOSTART").map(|v| v.trim() == "1").unwrap_or(false)
}

pub fn preset_address() -> Option<&'static str> {
    option_env!("SIWORLD_PRESET_ADDRESS").map(str::trim).filter(|a| is_full_address(a))
}

pub fn load_state() -> State {
    let mut st: State = fs::read_to_string(state_path())
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default();
    if !is_full_address(&st.address) {
        if let Some(a) = preset_address() {
            st.address = a.to_string();
        }
    }
    st
}

pub fn save_state(s: &State) {
    if let Ok(t) = serde_json::to_string_pretty(s) {
        let p = state_path();
        let tmp = p.with_extension("tmp");
        if fs::write(&tmp, t).is_ok() {
            let _ = fs::rename(&tmp, &p);
        }
    }
}

pub fn client(timeout_s: u64) -> reqwest::blocking::Client {
    reqwest::blocking::Client::builder()
        .user_agent(UA)
        .https_only(true)
        .connect_timeout(Duration::from_secs(30))
        .timeout(Duration::from_secs(timeout_s))
        .build()
        .expect("http client")
}

/// GET a small HTTPS resource with retries.
pub fn get_bytes(url: &str, tries: u32) -> Result<Vec<u8>, String> {
    if !url.starts_with("https://") {
        return Err(format!("refusing non-HTTPS URL: {url}"));
    }
    let mut last = String::new();
    for i in 1..=tries {
        match client(120).get(url).send().and_then(|r| r.error_for_status()) {
            Ok(r) => match r.bytes() {
                Ok(b) => return Ok(b.to_vec()),
                Err(e) => last = e.to_string(),
            },
            Err(e) => last = e.to_string(),
        }
        log(&format!("download failed (try {i}/{tries}) {url}: {last}"));
        std::thread::sleep(Duration::from_secs(2 * i as u64));
    }
    Err(format!("{url}: {last}"))
}

pub fn get_text(url: &str, tries: u32) -> Result<String, String> {
    get_bytes(url, tries).map(|b| String::from_utf8_lossy(&b).into_owned())
}

pub fn sha256_hex(data: &[u8]) -> String {
    hex::encode(Sha256::digest(data))
}

pub fn sha256_file(p: &std::path::Path) -> Result<String, String> {
    let mut f = fs::File::open(p).map_err(|e| e.to_string())?;
    let mut h = Sha256::new();
    let mut buf = vec![0u8; 1 << 20];
    loop {
        let n = f.read(&mut buf).map_err(|e| e.to_string())?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(hex::encode(h.finalize()))
}

/// Large download with resume (HTTP Range), retries and progress callback (done, total).
/// Verifies the SHA-256 at the end; a mismatch deletes the file and fails.
pub fn download_verified(
    url: &str,
    dest: &std::path::Path,
    want_sha256: &str,
    mut progress: impl FnMut(u64, u64),
) -> Result<(), String> {
    if !url.starts_with("https://") {
        return Err(format!("refusing non-HTTPS URL: {url}"));
    }
    let want = want_sha256.to_ascii_lowercase();
    if dest.exists() && sha256_file(dest).ok().as_deref() == Some(want.as_str()) {
        return Ok(());
    }
    let part = dest.with_extension("part");
    let mut last = String::new();
    for attempt in 1..=6u32 {
        let have = fs::metadata(&part).map(|m| m.len()).unwrap_or(0);
        let mut req = client(3600).get(url);
        if have > 0 {
            req = req.header("Range", format!("bytes={have}-"));
        }
        let res = req.send();
        match res {
            Ok(mut r) if r.status().is_success() => {
                let resumed = r.status().as_u16() == 206;
                let len = r.content_length().unwrap_or(0);
                let (mut done, total) = if resumed { (have, have + len) } else { (0, len) };
                let mut f = match fs::OpenOptions::new()
                    .create(true)
                    .write(true)
                    .append(resumed)
                    .truncate(!resumed)
                    .open(&part)
                {
                    Ok(f) => f,
                    Err(e) => return Err(e.to_string()),
                };
                let mut buf = vec![0u8; 1 << 20];
                let mut ok = true;
                loop {
                    match r.read(&mut buf) {
                        Ok(0) => break,
                        Ok(n) => {
                            if let Err(e) = f.write_all(&buf[..n]) {
                                return Err(e.to_string());
                            }
                            done += n as u64;
                            progress(done, total);
                        }
                        Err(e) => {
                            last = e.to_string();
                            ok = false;
                            break;
                        }
                    }
                }
                drop(f);
                if ok && (total == 0 || done >= total) {
                    let got = sha256_file(&part)?;
                    if got != want {
                        let _ = fs::remove_file(&part);
                        return Err(format!(
                            "SHA-256 mismatch (expected {want}, got {got}); the file was deleted, nothing was installed"
                        ));
                    }
                    let _ = fs::remove_file(dest);
                    fs::rename(&part, dest).map_err(|e| e.to_string())?;
                    return Ok(());
                }
            }
            Ok(r) => {
                last = format!("HTTP {}", r.status());
                if r.status().as_u16() == 416 {
                    let _ = fs::remove_file(&part);
                }
            }
            Err(e) => last = e.to_string(),
        }
        log(&format!("download interrupted (try {attempt}/6) {url}: {last}"));
        std::thread::sleep(Duration::from_secs(3 * attempt as u64));
    }
    Err(format!("download failed: {url}: {last}"))
}

/// Find the hash for `file` in a SHA256SUMS-style text ("<hex>  [*]name").
/// Public half of the release signing key (Ed25519, raw 32 bytes, base64). The private half stays offline on the
/// owner's PC; every release's SHA256SUMS is signed there and published as SHA256SUMS.sig. An update is installed
/// only if that signature checks out, so a stolen GitHub account alone cannot push a build to every PC.
pub const UPDATE_PUBKEY_B64: &str = "TZAsqOx2DuK1JGV6RNnF3aome/rW9sYmhYEDfBryPX4=";

/// True only if `sig_b64` (base64 of a 64-byte Ed25519 signature) signs exactly `sums` under the release key.
pub fn sums_signature_ok(sums: &[u8], sig_b64: &str) -> bool {
    use base64::Engine;
    let b64 = base64::engine::general_purpose::STANDARD;
    let (Ok(pk), Ok(sig)) = (b64.decode(UPDATE_PUBKEY_B64), b64.decode(sig_b64.trim())) else { return false };
    if pk.len() != 32 || sig.len() != 64 {
        return false;
    }
    ring::signature::UnparsedPublicKey::new(&ring::signature::ED25519, pk).verify(sums, &sig).is_ok()
}

pub fn sum_for(sums: &str, file: &str) -> Option<String> {
    for line in sums.lines() {
        let mut it = line.split_whitespace();
        if let (Some(h), Some(n)) = (it.next(), it.next()) {
            if n.trim_start_matches('*') == file && h.len() == 64 && h.chars().all(|c| c.is_ascii_hexdigit()) {
                return Some(h.to_ascii_lowercase());
            }
        }
    }
    None
}

pub fn is_full_address(a: &str) -> bool {
    let a = a.trim();
    a.len() == 2042 && a.starts_with("sivf1") && a[5..].bytes().all(|c| c.is_ascii_lowercase() || (b'2'..=b'7').contains(&c))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sums() {
        let s = "abc  x\n0123456789abcdef0123456789abcdef0123456789abcdef0123456789ABCDEF *ubuntu.wsl\n";
        assert_eq!(sum_for(s, "ubuntu.wsl").unwrap(), "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef");
        assert!(sum_for(s, "x").is_none());
    }
    #[test]
    fn address() {
        let ok = format!("sivf1{}", "a".repeat(2037));
        assert!(is_full_address(&ok));
        assert!(!is_full_address(&format!("sivf1{}", "A".repeat(2037))));
        assert!(!is_full_address("sivf1abc"));
        assert!(!is_full_address("word word word"));
    }
}

#[cfg(test)]
mod signature_tests {
    use super::sums_signature_ok;
    // made with the real release key on the owner's PC (sign_sums.py) for the text below
    const MSG: &[u8] = b"abc  test\n";
    const SIG: &str = "4p9Lc/nxMXtbgZ1i9YHaS4xVmqAYafPvZAXDtEXDe5AZFs4yGboddobwh8SPZIz4+XfYG12jHzPa7Tqvpmx7Bw==";

    #[test]
    fn accepts_the_owner_signature() {
        assert!(sums_signature_ok(MSG, SIG));
    }
    #[test]
    fn rejects_changed_sums_or_bad_signatures() {
        assert!(!sums_signature_ok(b"abd  test\n", SIG));
        let mut s = SIG.to_string();
        s.replace_range(0..1, "5");
        assert!(!sums_signature_ok(MSG, &s));
        assert!(!sums_signature_ok(MSG, ""));
        assert!(!sums_signature_ok(MSG, "not base64!"));
    }
}
