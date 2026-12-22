//! Windows: run the official Linux miner inside a dedicated WSL2 distro, fully automatic.
//! Steps: check PC -> (find an old install) -> enable WSL (1 UAC) -> [restart, resumes by itself]
//! -> import Ubuntu 24.04 (official image, SHA-256) -> prepare it -> install miner + dashboard
//! (official miner, SHA-256 x3, done by scripts/install.sh) -> keep it running.
#![cfg(windows)]
use crate::common::{self, log, State};
use crate::Progress;
use std::io::{Read, Write};
use std::os::windows::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};
use wait_timeout::ChildExt;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
pub const NEW_DISTRO: &str = "SIWORLD";
const PAYLOAD: &[u8] = include_bytes!("../payload/dashboard.tar.gz");

pub struct Out {
    pub code: i32,
    pub text: String,
}

/// wsl.exe prints UTF-16LE (older builds) or UTF-8 (WSL_UTF8=1): detect by NUL bytes.
fn decode(b: &[u8]) -> String {
    let s = if b.iter().any(|&c| c == 0) {
        let u: Vec<u16> = b.chunks_exact(2).map(|c| u16::from_le_bytes([c[0], c[1]])).collect();
        String::from_utf16_lossy(&u)
    } else {
        String::from_utf8_lossy(b).into_owned()
    };
    s.replace(['\0', '\r', '\u{feff}'], "").trim().to_string()
}

fn run(exe: &str, args: &[&str], stdin: Option<&[u8]>, envs: &[(&str, &str)], timeout_s: u64) -> Out {
    let mut cmd = Command::new(exe);
    cmd.args(args).creation_flags(CREATE_NO_WINDOW).stdout(Stdio::piped()).stderr(Stdio::piped());
    cmd.env("WSL_UTF8", "1");
    for (k, v) in envs {
        cmd.env(k, v);
    }
    cmd.stdin(if stdin.is_some() { Stdio::piped() } else { Stdio::null() });
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return Out { code: -2, text: format!("cannot start {exe}: {e}") },
    };
    if let (Some(data), Some(mut si)) = (stdin, child.stdin.take()) {
        let _ = si.write_all(data);
    }
    let mut so = child.stdout.take().unwrap();
    let mut se = child.stderr.take().unwrap();
    let t1 = std::thread::spawn(move || {
        let mut v = Vec::new();
        let _ = so.read_to_end(&mut v);
        v
    });
    let t2 = std::thread::spawn(move || {
        let mut v = Vec::new();
        let _ = se.read_to_end(&mut v);
        v
    });
    let code = match child.wait_timeout(Duration::from_secs(timeout_s)) {
        Ok(Some(st)) => st.code().unwrap_or(-1),
        _ => {
            let _ = Command::new("taskkill.exe").args(["/PID", &child.id().to_string(), "/T", "/F"]).creation_flags(CREATE_NO_WINDOW).output();
            let _ = child.kill();
            let _ = child.wait();
            return Out { code: -1, text: format!("timed out after {timeout_s}s") };
        }
    };
    let mut text = decode(&t1.join().unwrap_or_default());
    let err = decode(&t2.join().unwrap_or_default());
    if !err.is_empty() {
        text = format!("{text}\n{err}").trim().to_string();
    }
    Out { code, text }
}

pub fn wsl(args: &[&str], timeout_s: u64) -> Out {
    run("wsl.exe", args, None, &[], timeout_s)
}

fn wsl_as(distro: &str, user: &str, cmd: &[&str], timeout_s: u64) -> Out {
    let mut a = vec!["-d", distro, "-u", user, "--cd", "~", "--exec"];
    a.extend_from_slice(cmd);
    wsl(&a, timeout_s)
}

/// A multi-line script as the Linux user, fed through stdin (no Windows command-line quoting of newlines or quotes).
fn bash_user(distro: &str, user: &str, script: &str, timeout_s: u64) -> Out {
    let a = ["-d", distro, "-u", user, "--cd", "~", "--exec", "bash", "-s"];
    run("wsl.exe", &a, Some(script.replace("\r\n", "\n").as_bytes()), &[], timeout_s)
}

fn bash_root(distro: &str, script: &str, args: &[&str], timeout_s: u64) -> Out {
    let mut a = vec!["-d", distro, "-u", "root", "--exec", "bash", "-s", "--"];
    a.extend_from_slice(args);
    run("wsl.exe", &a, Some(script.replace("\r\n", "\n").as_bytes()), &[], timeout_s)
}

fn powershell(script: &str, timeout_s: u64) -> Out {
    let ps = format!("{}\\System32\\WindowsPowerShell\\v1.0\\powershell.exe", std::env::var("SystemRoot").unwrap_or("C:\\Windows".into()));
    let enc: Vec<u8> = script.encode_utf16().flat_map(|u| u.to_le_bytes()).collect();
    use base64::Engine as _;
    let b64 = base64::engine::general_purpose::STANDARD.encode(enc);
    run(&ps, &["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", &b64], None, &[], timeout_s)
}

pub fn distros() -> Vec<String> {
    let o = wsl(&["-l", "-q"], 30);
    if o.code != 0 {
        return vec![];
    }
    o.text
        .lines()
        .map(|l| l.trim().trim_start_matches('*').trim().to_string())
        .filter(|n| !n.is_empty() && n.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)))
        .collect()
}

/// Distros that are running right now. None = WSL did not answer (timed out or could not be started): unknown.
pub fn running_distros() -> Option<Vec<String>> {
    let o = wsl(&["-l", "--running", "-q"], 30);
    parse_running(&o.text)
}

/// `wsl -l --running -q`: one name per line. With nothing running WSL prints a sentence in the Windows language (not
/// a distro name) and an error code, so the code cannot be used; only "it did not run at all" is unknown.
pub fn parse_running(text: &str) -> Option<Vec<String>> {
    if text.starts_with("timed out after") || text.starts_with("cannot start") {
        return None;
    }
    Some(
        text.lines()
            .map(|l| l.trim().trim_start_matches('*').trim().to_string())
            .filter(|n| !n.is_empty() && n.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)))
            .collect(),
    )
}

/// `wsl -l -q` (installed distros) names ours: WSL answered with a real list, not with an error text.
pub fn wsl_answers(listing: &str, distro: &str) -> bool {
    parse_running(listing).map_or(false, |names| names.iter().any(|n| n.eq_ignore_ascii_case(distro)))
}

pub fn wsl_works() -> bool {
    wsl(&["--status"], 30).code == 0 || wsl(&["-l", "-q"], 30).code == 0
}

fn reboot_pending() -> bool {
    use winreg::{enums::HKEY_LOCAL_MACHINE, RegKey};
    let hk = RegKey::predef(HKEY_LOCAL_MACHINE);
    hk.open_subkey("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending").is_ok()
        || hk.open_subkey("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired").is_ok()
}

// ---------- PC facts ----------
pub struct Facts {
    pub build: u32,
    pub ram_gib: f64,
    pub free_gib: f64,
    pub arch: String,
    pub avx2: Option<bool>,
}

pub fn facts() -> Facts {
    use windows_sys::Win32::System::SystemInformation::{GlobalMemoryStatusEx, MEMORYSTATUSEX};
    let mut ms: MEMORYSTATUSEX = unsafe { std::mem::zeroed() };
    ms.dwLength = std::mem::size_of::<MEMORYSTATUSEX>() as u32;
    let ram = if unsafe { GlobalMemoryStatusEx(&mut ms) } != 0 { ms.ullTotalPhys as f64 / 1073741824.0 } else { 0.0 };
    let mut free: u64 = 0;
    let root: Vec<u16> = common::app_dir().to_string_lossy().chars().take(3).collect::<String>().encode_utf16().chain(Some(0)).collect();
    unsafe {
        windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW(root.as_ptr(), &mut free, std::ptr::null_mut(), std::ptr::null_mut());
    }
    let build = {
        use winreg::{enums::HKEY_LOCAL_MACHINE, RegKey};
        RegKey::predef(HKEY_LOCAL_MACHINE)
            .open_subkey("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion")
            .and_then(|k| k.get_value::<String, _>("CurrentBuildNumber"))
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(0)
    };
    let arch = std::env::var("PROCESSOR_ARCHITEW6432").or_else(|_| std::env::var("PROCESSOR_ARCHITECTURE")).unwrap_or_default();
    #[cfg(target_arch = "x86_64")]
    let avx2 = Some(std::is_x86_feature_detected!("avx2") && std::is_x86_feature_detected!("fma") && std::is_x86_feature_detected!("bmi2"));
    #[cfg(not(target_arch = "x86_64"))]
    let avx2 = None;
    Facts { build, ram_gib: ram, free_gib: free as f64 / 1073741824.0, arch, avx2 }
}

/// Memory to give WSL: enough for the miner (Light 10 GiB / Fast 12 GiB free at start), but always
/// leave Windows at least 4 GiB so the PC stays usable.
pub fn wsl_memory_gib(ram: f64) -> u32 {
    let r = ram.floor() as i64;
    let v = if r >= 24 { (r - 8).clamp(14, 20) } else { (r - 4).max(10) };
    v as u32
}

/// Memory Linux actually has (GiB). The official miner refuses to start with less than 10 GiB
/// available (Light) / 12 GiB (Fast), and Windows gives WSL only half the PC's RAM by default, so a
/// 16 GB PC cannot mine until .wslconfig is raised AND WSL has restarted.
fn wsl_mem_gib(distro: &str, user: &str) -> f64 {
    let o = wsl_as(distro, user, &["awk", "/^MemTotal:/{print $2}", "/proc/meminfo"], 60);
    // wsl.exe may add warnings (e.g. proxy notices) to the output: take the first number
    o.text.lines().find_map(|l| l.trim().parse::<f64>().ok()).map(|kib| kib / 1048576.0).unwrap_or(0.0)
}

/// Give Linux enough memory for the miner and make sure the setting is really in effect: the earlier
/// version only restarted WSL when no other distro ran, so an adopted install kept WSL's default half
/// of the RAM and the miner never started on 16 GB PCs.
fn ensure_wsl_memory(p: &Progress, distro: &str, user: &str, ram: f64) -> Result<(), String> {
    const NEED: f64 = 10.4; // Light needs 10 GiB available at start; MemTotal must be a bit higher
    let have = wsl_mem_gib(distro, user);
    log(&format!("WSL memory {have:.1} GiB (PC {ram:.1} GiB)"));
    if have >= NEED || have == 0.0 {
        return Ok(());
    }
    let want = wsl_memory_gib(ram);
    if ram > 0.0 && ((want as f64) < NEED + 0.5 || ram < NEED + 2.0) {
        return Err(format!(
            "這台電腦的記憶體是 {ram:.0} GB，分給挖礦的 Linux 最多只能有 {have:.0} GB；官方礦工至少要 10 GB 才會啟動，所以這台沒辦法挖礦。\n需要 16 GB 以上記憶體的電腦。"
        ));
    }
    if !force_wsl_memory(want) {
        return Err(format!(
            "Linux 只分到 {have:.0} GB 記憶體（礦工要 10 GB 以上）。本工具讀不懂這台電腦的 %USERPROFILE%\\.wslconfig（可能是 UTF-16 編碼），為了不弄壞它沒有修改。請把裡面 [wsl2] 的 memory 設成 {want}GB，存成 UTF-8 後再打開本工具。"
        ));
    }
    // memory only changes after a full WSL restart; never stop the user's own running Linux programs
    let others: Vec<String> = wsl(&["-l", "--running", "-q"], 30)
        .text
        .lines()
        .map(|l| l.trim().trim_matches('\0').to_string())
        .filter(|n| !n.is_empty() && n != distro && n != NEW_DISTRO && n.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)))
        .collect();
    if !others.is_empty() {
        log(&format!("WSL memory raised to {want} GB; not restarting WSL because other distros run: {others:?}"));
        return Err(format!(
            "已把挖礦用的記憶體設成 {want} GB，但要重新啟動 Linux 才會生效。這台電腦還有其他 Linux 程式在跑（{}），為了不中斷它們，本工具沒有自動重啟。\n請關掉它們（例如 Docker）後按「重試」，或重開機一次，工具會自動繼續。",
            others.join("、")
        ));
    }
    p.run("wsl", &format!("把挖礦用的記憶體從 {have:.0} GB 調到 {want} GB（Linux 會重新啟動一次，約 10 秒）"));
    let _ = wsl(&["--shutdown"], 90);
    std::thread::sleep(Duration::from_secs(8));
    let after = wsl_mem_gib(distro, user);
    log(&format!("WSL memory after restart {after:.1} GiB"));
    if after < NEED {
        return Err(format!(
            "已經把挖礦用的記憶體設為 {want} GB，但 Linux 目前只拿到 {after:.0} GB（Windows 可能有其他設定限制）。請重開機一次後再打開本工具；如果還是一樣，請把 %USERPROFILE%\\.wslconfig 的 memory 設成 {want}GB。"
        ));
    }
    p.ok("wsl", &format!("挖礦用的記憶體 {after:.0} GB"));
    Ok(())
}

/// Set [wsl2] memory to `gib` even if .wslconfig already has a smaller value. The user's original file
/// is kept once as wslconfig.original in the app folder. Returns false if the file could not be read.
fn force_wsl_memory(gib: u32) -> bool {
    let Some(path) = dirs::home_dir().map(|h| h.join(".wslconfig")) else { return false };
    let Some(orig) = read_wslconfig(&path) else { return false };
    mark_wslconfig_touched();
    backup_wslconfig_once(&path);
    let mut t = orig.replace("\r\n", "\n");
    let re = regex::Regex::new(r"(?im)^\s*memory\s*=.*$").unwrap();
    if re.is_match(&t) {
        t = re.replace_all(&t, format!("memory={gib}GB").as_str()).into_owned();
    } else if regex::Regex::new(r"(?im)^\[wsl2\]\s*$").unwrap().is_match(&t) {
        t = regex::Regex::new(r"(?im)^\[wsl2\]\s*$").unwrap().replacen(&t, 1, format!("[wsl2]\nmemory={gib}GB").as_str()).into_owned();
    } else {
        t = format!("{}\n[wsl2]\nmemory={gib}GB\n", t.trim_end());
    }
    let ok = std::fs::write(&path, format!("{}\n", t.trim()).replace('\n', "\r\n")).is_ok();
    if ok {
        record_wslconfig(&[format!("memory={gib}GB")]);
    }
    ok
}

// ---------- existing installs ----------
/// Find a distro that already has the miner (old PowerShell installer or an earlier run): reuse it,
/// so the user's address, chain data and settings are kept.
pub fn find_existing(st: &State) -> Option<(String, String)> {
    let list = distros();
    let mut order: Vec<String> = Vec::new();
    if !st.distro.is_empty() {
        order.push(st.distro.clone());
    }
    order.push(NEW_DISTRO.into());
    for d in &list {
        if !order.contains(d) {
            order.push(d.clone());
        }
    }
    for d in order {
        if !list.contains(&d) || d.starts_with("docker-desktop") {
            continue;
        }
        let o = bash_root(
            &d,
            "for h in /home/*; do [ -x \"$h/.local/bin/siworld-miner\" ] && { basename \"$h\"; exit 0; }; done; exit 3",
            &[],
            90,
        );
        if o.code == 0 {
            if let Some(u) = o.text.lines().last() {
                let u = u.trim();
                if !u.is_empty() && u.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)) {
                    return Some((d, u.to_string()));
                }
            }
        }
    }
    None
}

pub fn miner_configured(distro: &str, user: &str) -> bool {
    let o = wsl_as(distro, user, &["bash", "-c", "\"$HOME/.local/bin/siworld-miner\" status --json 2>/dev/null"], 60);
    o.text.contains("\"phase\"") && !o.text.contains("\"unconfigured\"")
}

// ---------- steps ----------
/// Returns true when Windows reported that a restart is needed.
fn enable_wsl(p: &Progress) -> Result<bool, String> {
    p.run("wsl", "開啟 Windows 的 Linux 子系統（會跳出一次管理員確認，請按「是」）");
    // One elevated PowerShell does everything that needs admin. It runs a fixed inline script.
    let elevated = r#"
$r = 1
$out = ''
try { $out = (& wsl.exe --install --no-distribution 2>&1 | Out-String); $r = $LASTEXITCODE } catch { $r = 1 }
$out = $out -replace "`0", ''
if ($r -eq 0 -and $out -match '(?i)restart|reboot|重新啟動|重新开机|重新開機|重启|重新啟動') { $r = 3010 }
if ($r -ne 0 -and $r -ne 3010) {
  & dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart | Out-Null; $a = $LASTEXITCODE
  & dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart | Out-Null; $b = $LASTEXITCODE
  if (($a -eq 0 -or $a -eq 3010) -and ($b -eq 0 -or $b -eq 3010)) { $r = 3010 } else { $r = 20 }
}
exit $r
"#;
    let enc: Vec<u8> = elevated.encode_utf16().flat_map(|u| u.to_le_bytes()).collect();
    use base64::Engine as _;
    let b64 = base64::engine::general_purpose::STANDARD.encode(enc);
    let outer = format!(
        "try {{ $p = Start-Process -FilePath powershell.exe -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand','{b64}'); exit $p.ExitCode }} catch {{ exit 1223 }}"
    );
    let o = powershell(&outer, 1800);
    log(&format!("enable WSL (elevated) exit {}: {}", o.code, o.text));
    if o.code == 1223 {
        return Err("你按了「否」，所以沒辦法開啟 Linux 子系統。請再按一次「開始」，跳出確認時按「是」。".into());
    }
    if o.code == 20 {
        return Err("Windows 拒絕開啟 Linux 子系統。請確認是 Windows 10（2004 以後）或 Windows 11，並已安裝最新的 Windows 更新。".into());
    }
    Ok(o.code == 3010)
}

fn update_wsl(p: &Progress) {
    let v = wsl(&["--version"], 30);
    let new_enough = v.code == 0
        && regex::Regex::new(r"(\d+)\.(\d+)\.(\d+)")
            .unwrap()
            .captures(&v.text)
            .map(|c| (c[1].parse::<u32>().unwrap_or(0), c[2].parse::<u32>().unwrap_or(0)) >= (2, 1))
            .unwrap_or(false);
    if new_enough {
        return;
    }
    p.run("wsl", "更新 Linux 子系統元件（直接下載，不經過 Microsoft Store）");
    let o = wsl(&["--update", "--web-download"], 900);
    log(&format!("wsl --update --web-download: {} {}", o.code, o.text));
    if o.code != 0 {
        let o2 = wsl(&["--update"], 900);
        log(&format!("wsl --update: {} {}", o2.code, o2.text));
    }
}

/// Read %USERPROFILE%\.wslconfig without ever losing it: missing -> empty; unreadable (e.g. UTF-16)
/// -> None so callers leave it alone. A UTF-8 BOM is dropped.
fn read_wslconfig(path: &std::path::Path) -> Option<String> {
    if !path.exists() {
        return Some(String::new());
    }
    match std::fs::read(path) {
        Ok(b) => String::from_utf8(b).ok().map(|t| t.trim_start_matches('\u{feff}').to_string()),
        Err(_) => None,
    }
}

/// Keep the user's ORIGINAL .wslconfig once (never overwritten by later runs).
fn backup_wslconfig_once(path: &std::path::Path) {
    let b = common::app_dir().join("wslconfig.original");
    if path.exists() && !b.exists() {
        let _ = std::fs::copy(path, &b);
    }
}

fn merge_wslconfig(ram: f64) -> bool {
    let path = match dirs::home_dir() {
        Some(h) => h.join(".wslconfig"),
        None => return false,
    };
    let Some(orig) = read_wslconfig(&path) else {
        log(".wslconfig is not UTF-8; left untouched");
        return false;
    };
    mark_wslconfig_touched(); // also when nothing is written: then uninstall knows the user's file is all theirs
    let mut t = orig.replace("\r\n", "\n");
    let has = |t: &str, k: &str| regex::Regex::new(&format!(r"(?im)^\s*{k}\s*=")).unwrap().is_match(t);
    let has_sec = |t: &str, s: &str| regex::Regex::new(&format!(r"(?im)^\[{s}\]\s*$")).unwrap().is_match(t);
    if !has_sec(&t, "wsl2") {
        t = format!("{}\n[wsl2]\n", t.trim_end());
    }
    let mut add_wsl2: Vec<String> = Vec::new();
    if !has(&t, "memory") {
        add_wsl2.push(format!("memory={}GB", wsl_memory_gib(ram)));
    }
    if !has(&t, "vmIdleTimeout") {
        add_wsl2.push("vmIdleTimeout=-1".into());
    }
    if !add_wsl2.is_empty() {
        let re = regex::Regex::new(r"(?im)^\[wsl2\]\s*$").unwrap();
        t = re.replacen(&t, 1, format!("[wsl2]\n{}", add_wsl2.join("\n")).as_str()).into_owned();
    }
    if !has_sec(&t, "general") {
        t = format!("{}\n\n[general]\n", t.trim_end());
    }
    let mut added = add_wsl2.clone();
    if !has(&t, "instanceIdleTimeout") {
        let re = regex::Regex::new(r"(?im)^\[general\]\s*$").unwrap();
        t = re.replacen(&t, 1, "[general]\ninstanceIdleTimeout=-1").into_owned();
        added.push("instanceIdleTimeout=-1".into());
    }
    let t = format!("{}\n", t.trim()).replace('\n', "\r\n");
    if t.replace("\r\n", "\n").trim() == orig.replace("\r\n", "\n").trim() {
        return false;
    }
    backup_wslconfig_once(&path);
    let ok = std::fs::write(&path, t).is_ok();
    if ok {
        record_wslconfig(&added);
    }
    log(&format!("updated {} (backup in app folder): {ok}", path.display()));
    ok
}

/// Write wslconfig.touched once (see wslcfg::Touched). "legacy" if a version before the marker already set this PC
/// up or changed .wslconfig (it may have written lines without recording them), else "clean".
fn mark_wslconfig_touched() {
    let dir = common::app_dir();
    let m = dir.join("wslconfig.touched");
    if m.exists() {
        return;
    }
    let before = common::load_state().installed || dir.join("wslconfig.original").exists() || dir.join("wslconfig.added").exists();
    let _ = std::fs::write(&m, crate::wslcfg::touched_marker(before));
}

/// Remember the exact lines this app wrote into .wslconfig (wslconfig.added in the app folder), so uninstall takes
/// out only those and never a value the user set.
fn record_wslconfig(lines: &[String]) {
    let p = common::app_dir().join("wslconfig.added");
    let mut t = std::fs::read_to_string(&p).unwrap_or_default();
    for l in lines {
        t = crate::wslcfg::record(&t, l);
    }
    let _ = std::fs::write(&p, t);
}

/// Uninstall: give the user's .wslconfig back (see wslcfg::revert). The user's original file (wslconfig.original)
/// comes back as it was; a file this app created loses only the lines it wrote (deleted if nothing else is in it).
/// `installed`: this PC was set up by the app (state.json). Which lines count as ours: wslcfg::undo_plan. With the
/// wslconfig.touched marker only recorded lines are removed, and a file the app never changed is left alone; the
/// old guess (is_own_line) is kept only for installs made before the marker, which may have unrecorded lines.
/// Returns a short note for the user, or "" when nothing was changed.
fn restore_wslconfig(installed: bool) -> String {
    let dir = common::app_dir();
    let (bak, rec, mark) = (dir.join("wslconfig.original"), dir.join("wslconfig.added"), dir.join("wslconfig.touched"));
    let Some(path) = dirs::home_dir().map(|h| h.join(".wslconfig")) else { return String::new() };
    let written: Option<Vec<String>> = std::fs::read_to_string(&rec).ok().map(|t| t.lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()).collect());
    let touched = crate::wslcfg::parse_touched(if mark.exists() { Some(std::fs::read_to_string(&mark).unwrap_or_default()) } else { None }.as_deref());
    let plan = crate::wslcfg::undo_plan(touched, bak.exists(), written.is_some(), installed);
    log(&format!("uninstall: .wslconfig marker {touched:?}, backup {}, list {}: {plan:?}", bak.exists(), written.is_some()));
    if plan == crate::wslcfg::Undo::Nothing {
        let _ = std::fs::remove_file(&mark);
        return String::new(); // nothing of ours (never changed, or "移除" in the app already ran)
    }
    let original = if bak.exists() {
        match read_wslconfig(&bak) {
            Some(t) => Some(t),
            None => {
                log("wslconfig.original is not UTF-8; .wslconfig left as it is");
                return String::new();
            }
        }
    } else {
        None
    };
    let done = || {
        let _ = std::fs::remove_file(&bak);
        let _ = std::fs::remove_file(&rec);
        let _ = std::fs::remove_file(&mark);
    };
    if !path.exists() {
        done(); // the user removed it: never bring it back
        return String::new();
    }
    let Some(cur) = read_wslconfig(&path) else {
        log(".wslconfig is not UTF-8; left as it is on uninstall");
        return String::new();
    };
    let reverted = match plan {
        crate::wslcfg::Undo::Recorded => crate::wslcfg::revert_recorded(&cur, original.as_deref(), written.as_deref().unwrap_or(&[])),
        _ => crate::wslcfg::revert(&cur, original.as_deref(), written.as_deref()),
    };
    let res = match reverted {
        None => std::fs::remove_file(&path).map(|_| "deleted"),
        Some(t) if original.as_deref() == Some(t.as_str()) => std::fs::copy(&bak, &path).map(|_| "restored"),
        Some(t) if t.trim() == cur.replace("\r\n", "\n").trim() => Ok("unchanged"),
        Some(t) => std::fs::write(&path, t.replace('\n', "\r\n")).map(|_| "cleaned"),
    };
    log(&format!("uninstall: .wslconfig {res:?}"));
    match res {
        Ok("unchanged") => {
            done();
            String::new()
        }
        Ok(_) => {
            done();
            "已把 Linux 子系統的設定（.wslconfig）改回原本的樣子。".into()
        }
        Err(_) => String::new(),
    }
}

fn import_ubuntu(p: &Progress) -> Result<(), String> {
    p.run("distro", "下載 Ubuntu 24.04（官方映像檔，約 400 MB）");
    let arch = if facts().arch.eq_ignore_ascii_case("ARM64") { "arm64" } else { "amd64" };
    let (url, file, sha) = {
        let mut pick = None;
        if let Ok(sums) = common::get_text("https://releases.ubuntu.com/noble/SHA256SUMS", 3) {
            let re = regex::Regex::new(&format!(r"(?m)^([0-9a-f]{{64}}) \*?(ubuntu-24\.04(?:\.(\d+))?-wsl-{arch}\.wsl)\s*$")).unwrap();
            let mut best: Option<(u32, String, String)> = None;
            for c in re.captures_iter(&sums) {
                let pt = c.get(3).map(|m| m.as_str().parse().unwrap_or(0)).unwrap_or(0);
                if best.as_ref().map(|b| pt > b.0).unwrap_or(true) {
                    best = Some((pt, c[2].to_string(), c[1].to_string()));
                }
            }
            if let Some((_, f, h)) = best {
                pick = Some((format!("https://releases.ubuntu.com/noble/{f}"), f, h));
            }
        }
        match pick {
            Some(x) => x,
            None => {
                let base = "https://cloud-images.ubuntu.com/wsl/releases/24.04/current/";
                let f = format!("ubuntu-noble-wsl-{arch}-24.04lts.rootfs.tar.gz");
                let sums = common::get_text(&format!("{base}SHA256SUMS"), 3)?;
                let h = common::sum_for(&sums, &f).ok_or("找不到 Ubuntu 官方映像檔的 SHA-256")?;
                (format!("{base}{f}"), f, h)
            }
        }
    };
    let dl = common::app_dir().join("download");
    std::fs::create_dir_all(&dl).map_err(|e| e.to_string())?;
    let img = dl.join(&file);
    let mut last = Instant::now();
    common::download_verified(&url, &img, &sha, |d, t| {
        if last.elapsed() > Duration::from_millis(700) {
            last = Instant::now();
            p.pct("distro", d, t);
        }
    })?;
    p.run("distro", "安裝 Ubuntu（約 1–3 分鐘）");
    let dir = common::app_dir().join("wsl").join(NEW_DISTRO);
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let o = wsl(&["--import", NEW_DISTRO, &dir.to_string_lossy(), &img.to_string_lossy(), "--version", "2"], 1200);
    log(&format!("wsl --import: {} {}", o.code, o.text));
    if o.code != 0 {
        return Err(explain_wsl_error(&o.text));
    }
    let _ = std::fs::remove_file(&img);
    Ok(())
}

/// After the one allowed restart WSL still does not run: find out why instead of restarting again.
fn no_wsl_after_restart() -> String {
    let o = powershell(
        "$c=Get-CimInstance Win32_ComputerSystem; $p=Get-CimInstance Win32_Processor | Select-Object -First 1; \"hv=$($c.HypervisorPresent) fw=$($p.VirtualizationFirmwareEnabled)\"",
        60,
    );
    log(&format!("virtualization facts: {}", o.text));
    if o.text.contains("hv=False") && o.text.contains("fw=False") {
        return "這台電腦 BIOS 裡的「虛擬化」是關閉的，所以 Linux 子系統跑不起來（重開機也沒用，工具不會再要求重開）。\n\
                請這樣做：重開機時按 Del 或 F2 進入 BIOS → 找到 Intel Virtualization Technology（VT-x）或 SVM Mode（AMD）→ 設為 Enabled → 存檔離開。\n\
                開回 Windows 後打開「SIWORLD 礦機」，會自動接著裝。"
            .into();
    }
    "已經重開機過一次，Linux 子系統還是沒辦法啟動，所以工具停在這裡（不會再要求重開）。\n\
     請打開「控制台 → 程式和功能 → 開啟或關閉 Windows 功能」，確認「Windows 子系統 Linux 版」和「虛擬機器平台」都有勾，再按「重試」。\n\
     若仍失敗，請把錯誤紀錄傳給推薦你的人。"
        .into()
}

pub fn explain_wsl_error(t: &str) -> String {
    let low = t.to_ascii_lowercase();
    if low.contains("0x80370102") || low.contains("hcs_e_hyperv_not_installed") || low.contains("virtualization") || low.contains("虛擬化") || low.contains("虚拟化") {
        return "電腦的「虛擬化」沒有開，Linux 子系統跑不起來。請重開機進入 BIOS，把 Intel VT-x／AMD-V（SVM）設為 Enabled，存檔後再打開本工具，會自動接著裝。".into();
    }
    if low.contains("0x800701bc") || low.contains("kernel") {
        return "Linux 子系統的核心需要更新。請按「重試」，工具會自動更新後繼續。".into();
    }
    if low.contains("0x80370114") {
        return "Windows 的「虛擬機器平台」功能沒有開。請按「重試」，工具會再開一次（可能需要重開機）。".into();
    }
    format!("Linux 子系統回報錯誤：{}", t.lines().take(4).collect::<Vec<_>>().join(" "))
}

const ROOT_SETUP: &str = r#"
set -e
U="$1"
wait_apt() { i=0; while [ "$i" -lt 90 ]; do if command -v fuser >/dev/null 2>&1 && { fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || fuser /var/lib/apt/lists/lock >/dev/null 2>&1; }; then i=$((i+1)); sleep 2; else return 0; fi; done; }
case "$U" in ''|root) U=siworld ;; esac
id "$U" >/dev/null 2>&1 || useradd -m -s /bin/bash "$U"
need=""
for c in python3 curl tar sha256sum; do command -v "$c" >/dev/null || need="$need $c"; done
if [ -n "$need" ]; then
  export DEBIAN_FRONTEND=noninteractive
  n=0
  until wait_apt && apt-get update -qq && apt-get install -y -qq python3 curl ca-certificates tar coreutils >/dev/null; do
    n=$((n+1)); [ "$n" -ge 6 ] && { echo "APT_FAILED" >&2; exit 1; }; sleep 5
  done
fi
touch /etc/wsl.conf
before=$(md5sum /etc/wsl.conf | cut -d' ' -f1)
grep -q '^\[boot\]' /etc/wsl.conf || printf '\n[boot]\nsystemd=true\n' >> /etc/wsl.conf
if grep -q '^systemd *=' /etc/wsl.conf; then sed -i 's/^systemd *=.*/systemd=true/' /etc/wsl.conf; else sed -i '/^\[boot\]/a systemd=true' /etc/wsl.conf; fi
if ! grep -q '^default *=' /etc/wsl.conf; then
  grep -q '^\[user\]' /etc/wsl.conf || printf '\n[user]\n' >> /etc/wsl.conf
  sed -i "/^\[user\]/a default=$U" /etc/wsl.conf
fi
after=$(md5sum /etc/wsl.conf | cut -d' ' -f1)
[ -d /run/systemd/system ] || echo "SYSTEMD_OFF"
[ "$before" = "$after" ] || echo "WSLCONF_CHANGED"
echo "USER=$U"
"#;

fn prepare(p: &Progress, distro: &str, user: &str) -> Result<String, String> {
    p.run("prepare", "設定 Ubuntu（建立使用者、安裝必要套件，第一次約 2–5 分鐘）");
    let o = bash_root(distro, ROOT_SETUP, &[user], 1500);
    log(&format!("root setup: {} {}", o.code, o.text));
    if o.code != 0 {
        if o.text.contains("APT_FAILED") {
            return Err("Ubuntu 下載套件失敗（網路不穩）。請確認網路後按「重試」。".into());
        }
        return Err(format!("設定 Ubuntu 失敗：{}", o.text.lines().last().unwrap_or("")));
    }
    let user = o.text.lines().filter_map(|l| l.strip_prefix("USER=")).last().unwrap_or("siworld").trim().to_string();
    if o.text.contains("WSLCONF_CHANGED") || o.text.contains("SYSTEMD_OFF") {
        p.run("prepare", "重新啟動 Ubuntu 讓設定生效");
        let _ = wsl(&["--terminate", distro], 60);
        std::thread::sleep(Duration::from_secs(3));
    }
    let _ = bash_root(distro, "loginctl enable-linger \"$1\" || true", &[&user], 60);
    for _ in 0..45 {
        let t = wsl_as(distro, &user, &["bash", "-c", "export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user show-environment >/dev/null 2>&1"], 30);
        if t.code == 0 {
            return Ok(user);
        }
        std::thread::sleep(Duration::from_secs(2));
    }
    Err("Ubuntu 的背景服務（systemd）沒有啟動。請按「重試」；如果一直失敗，請重開機後再打開本工具。".into())
}

/// After an app update: replace the dashboard inside WSL with the copy built into this app, and bring the
/// official miner to the latest verified version (install.sh follows the official upgrade steps: stop, keep the
/// previous executable and a data backup, replace, start; nothing happens if it is already current). The
/// miner's config, address and the dashboard config are kept.
/// Version of the dashboard installed inside WSL (its siwdash/__init__.py), or None if it cannot be read.
pub fn dashboard_version(distro: &str, user: &str) -> Option<String> {
    if distro.is_empty() || user.is_empty() {
        return None;
    }
    let o = wsl_as(distro, user, &["sh", "-c", "sed -n 's/^__version__ = \"\\(.*\\)\"$/\\1/p' \"${XDG_DATA_HOME:-$HOME/.local/share}/siworld-dashboard/app/siwdash/__init__.py\""], 60);
    let v = o.text.trim();
    if o.code == 0 && !v.is_empty() && v.len() < 32 && v.chars().all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '-') {
        Some(v.to_string())
    } else {
        None
    }
}

pub fn refresh_dashboard(st: &common::State) -> Result<(), String> {
    if st.distro.is_empty() || st.user.is_empty() {
        return Err("not installed".into());
    }
    let tmp = std::env::temp_dir().join("siworld-dashboard-refresh.tar.gz");
    std::fs::write(&tmp, PAYLOAD).map_err(|e| e.to_string())?;
    let lin = wsl_as(&st.distro, &st.user, &["wslpath", "-a", &tmp.to_string_lossy()], 60);
    if lin.code != 0 || !lin.text.starts_with('/') {
        let _ = std::fs::remove_file(&tmp);
        return Err(format!("wslpath: {}", lin.text));
    }
    let script = r#"set -e
SRC="$HOME/.cache/siworld-dashboard-src-refresh"
rm -rf "$SRC"; mkdir -p "$SRC"; tar xzf "$1" -C "$SRC"
export SIWDASH_LOCAL_SRC="$SRC"
[ -n "$2" ] && [ "$2" != 0 ] && export SIWDASH_PORT="$2"
bash "$SRC/scripts/install.sh"
"#;
    let port_s = st.port.to_string();
    let a = vec!["-d", st.distro.as_str(), "-u", st.user.as_str(), "--cd", "~", "--exec", "bash", "-s", "--", lin.text.trim(), port_s.as_str()];
    let o = run("wsl.exe", &a, Some(script.as_bytes()), &[], 2400);
    let _ = std::fs::remove_file(&tmp);
    log(&format!("dashboard refresh exit {}:\n{}", o.code, o.text));
    if o.code != 0 {
        return Err(o.text.lines().rev().find(|l| l.contains("ERROR")).unwrap_or("install.sh failed").to_string());
    }
    Ok(())
}

fn install_miner(p: &Progress, distro: &str, user: &str, address: &str, port: u16) -> Result<u16, String> {
    p.run("miner", "從 siworld.io 下載官方礦工，並核對 SHA-256");
    let tmp = std::env::temp_dir().join("siworld-dashboard.tar.gz");
    std::fs::write(&tmp, PAYLOAD).map_err(|e| e.to_string())?;
    let lin = wsl_as(distro, user, &["wslpath", "-a", &tmp.to_string_lossy()], 60);
    if lin.code != 0 || !lin.text.starts_with('/') {
        return Err(format!("無法讀取安裝檔：{}", lin.text));
    }
    let script = r#"set -e
SRC="$HOME/.cache/siworld-dashboard-src"
rm -rf "$SRC"; mkdir -p "$SRC"; tar xzf "$1" -C "$SRC"
export SIWDASH_LOCAL_SRC="$SRC" SIWDASH_PORT="$2"
if [ -n "$3" ]; then export SIWDASH_PRESET_ADDRESS="$3" SIWDASH_AUTOSTART=1; fi
bash "$SRC/scripts/install.sh"
"#;
    let mut a = vec!["-d", distro, "-u", user, "--cd", "~", "--exec", "bash", "-s", "--", lin.text.trim()];
    let port_s = port.to_string();
    a.push(&port_s);
    a.push(address);
    let o = run("wsl.exe", &a, Some(script.as_bytes()), &[], 2400);
    log(&format!("install.sh exit {}:\n{}", o.code, o.text));
    let _ = std::fs::remove_file(&tmp);
    if o.code != 0 {
        if o.text.contains("SHA-256 MISMATCH") || o.text.contains("do not match") || o.text.contains("differs from BUILD.json") {
            return Err("下載的礦工和官方公布的 SHA-256 不一樣，為了安全已停止，什麼都沒安裝。請稍後按「重試」。".into());
        }
        if o.text.contains("cannot reach") || o.text.contains("download failed") {
            return Err("連不上 siworld.io 下載官方礦工。請確認網路後按「重試」。".into());
        }
        return Err(format!("安裝礦工失敗：{}", o.text.lines().rev().find(|l| l.contains("ERROR")).unwrap_or("請看錯誤紀錄")));
    }
    let pc = wsl_as(distro, user, &["python3", "-c", "import json,os;print(json.load(open(os.path.expanduser('~/.config/siworld-dashboard/config.json'))).get('port',8787))"], 60);
    Ok(pc.text.trim().parse().unwrap_or(port))
}

/// Make sure the miner service is enabled and running (an adopted old install may have it stopped).
/// 2.0.3 (audit H3): the one rule every start path of the desktop app follows. A miner is held (not started) when
/// the user stopped it (the dashboard's Stop also disables the unit, so this works without the dashboard) or the
/// dashboard says it is paused for heat / stopped by the user. A dashboard that does not answer does not hold it.
fn miner_on_hold(st: &State) -> bool {
    let en = wsl_as(&st.distro, &st.user, &["bash", "-c", "export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user is-enabled siworld-miner.service 2>/dev/null"], 30);
    if en.text.lines().any(|l| l.trim() == "disabled") {
        return true;
    }
    let port = if st.port == 0 { 8787 } else { st.port };
    let probe = format!("curl -fsS -m 8 http://127.0.0.1:{port}/api/snapshot | python3 -c 'import json,sys; d=json.load(sys.stdin); t=d.get(\"throttle\") or {{}}; print(\"HOLD\" if d.get(\"user_stopped\") or t.get(\"paused\") else \"GO\")'");
    let q = wsl_as(&st.distro, &st.user, &["bash", "-c", &probe], 30);
    q.text.lines().any(|l| l.trim() == "HOLD")
}

fn ensure_mining(distro: &str, user: &str) {
    let o = wsl_as(
        distro,
        user,
        &["bash", "-c", &format!("rm -f \"$HOME/{CLOSED_MARK}\"; export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user enable --now siworld-miner.service >/dev/null 2>&1; systemctl --user is-active siworld-miner.service")],
        90,
    );
    log(&format!("ensure mining: {} {}", o.code, o.text));
}

// ---------- keep-alive, autostart, old version cleanup ----------
pub fn register_autostart() {
    use winreg::{enums::HKEY_CURRENT_USER, RegKey};
    if let Ok(exe) = std::env::current_exe() {
        if let Ok((k, _)) = RegKey::predef(HKEY_CURRENT_USER).create_subkey("Software\\Microsoft\\Windows\\CurrentVersion\\Run") {
            let _ = k.set_value("SIWORLD Miner", &format!("\"{}\" --background", exe.display()));
        }
    }
}

pub fn unregister_autostart() {
    use winreg::{enums::HKEY_CURRENT_USER, RegKey};
    if let Ok(k) = RegKey::predef(HKEY_CURRENT_USER).open_subkey_with_flags("Software\\Microsoft\\Windows\\CurrentVersion\\Run", winreg::enums::KEY_SET_VALUE) {
        let _ = k.delete_value("SIWORLD Miner");
    }
}

fn register_resume() {
    use winreg::{enums::HKEY_CURRENT_USER, RegKey};
    if let Ok(exe) = std::env::current_exe() {
        if let Ok((k, _)) = RegKey::predef(HKEY_CURRENT_USER).create_subkey("Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce") {
            let _ = k.set_value("SIWORLD Miner Setup", &format!("\"{}\" --resume", exe.display()));
        }
    }
}

pub fn reboot_now() -> Result<(), String> {
    register_resume();
    let o = run("shutdown.exe", &["/r", "/t", "5", "/c", "SIWORLD 礦機：重新開機以完成安裝，登入後會自動繼續。"], None, &[], 30);
    if o.code == 0 { Ok(()) } else { Err(o.text) }
}

/// Keeps the WSL VM (and the miner's systemd services) alive while Windows is signed in.
const KEEPALIVE_SECS: &str = "3153600007";

pub fn start_keepalive(distro: &str, user: &str) -> Option<Child> {
    // stop an older keep-alive of ours first (unique duration = only ours), so launches do not pile up
    let _ = wsl(&["-d", distro, "-u", "root", "--exec", "pkill", "-f", &format!("sleep {KEEPALIVE_SECS}")], 30);
    let child = Command::new("wsl.exe")
        .args(["-d", distro, "-u", user, "--exec", "/usr/bin/sleep", KEEPALIVE_SECS])
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .ok();
    // 2.0.6: the app is open again: whatever "close everything" blocked may start again
    let _ = wsl_as(distro, user, &["bash", "-c", &format!("rm -f \"$HOME/{CLOSED_MARK}\"")], 60);
    let _ = wsl_as(distro, user, &["bash", ".local/share/siworld-dashboard/app/scripts/wsl-start.sh"], 60);
    child
}

/// 2.0.6 (owner 2026-12-23: "closing the tool closes everything: no mining, no resources"). Inside WSL, in this order:
///   * an official-miner update that is running is not cut off: say so and leave everything as it is;
///   * a marker file plus a systemd condition on both units: while the marker is there nothing can start the miner or
///     the dashboard again (a WSL start by another program, a finished update, a manual start). Opening the app
///     removes the marker;
///   * the dashboard stops first (it would report the stopped miner as a fault), then the miner (stopped, not
///     disabled: opening the app mines again unless the user had pressed Stop);
///   * the Windows "maximum processor state" goes back if the dashboard had lowered it for a schedule window;
///   * the keep-alive that holds WSL open ends.
pub const CLOSED_MARK: &str = ".local/share/siworld-dashboard/closed-by-user";
pub const CLOSE_SCRIPT: &str = r#"export XDG_RUNTIME_DIR=/run/user/$(id -u)
D="$HOME/.local/share/siworld-dashboard"
if systemctl --user list-units 'siworld-miner-update-*' --state=active,activating --no-legend 2>/dev/null | grep -q .; then echo CLOSE_UPDATE_RUNNING; exit 0; fi
mkdir -p "$D" && : > "$D/closed-by-user"
for u in siworld-miner siworld-dashboard; do
  mkdir -p "$HOME/.config/systemd/user/$u.service.d"
  printf '[Unit]\nConditionPathExists=!%%h/.local/share/siworld-dashboard/closed-by-user\n' > "$HOME/.config/systemd/user/$u.service.d/90-siwdash-closed.conf"
done
systemctl --user daemon-reload 2>/dev/null
systemctl --user stop siworld-dashboard.service 2>/dev/null
systemctl --user stop siworld-miner.service 2>/dev/null
( cd "$D/app" 2>/dev/null && SIWDASH_RESTORE_ONLY=boost timeout 60 python3 -m siwdash.restore ) </dev/null 2>/dev/null || true
pkill -u "$(id -u)" -f '^/usr/bin/sleep 3153600007$' 2>/dev/null
echo closed miner=$(systemctl --user is-active siworld-miner.service 2>/dev/null) dashboard=$(systemctl --user is-active siworld-dashboard.service 2>/dev/null)
"#;

/// What the script inside WSL answered.
#[derive(Debug, PartialEq)]
pub enum Closed {
    /// an official-miner update is running: nothing was changed, try again in a few minutes
    UpdateRunning,
    /// both services are stopped; the text is for the log
    Done(String),
    /// WSL did not answer (it may be off already): go on and shut it down
    NoAnswer,
}

pub fn parse_closed(out: &str) -> Closed {
    let lines: Vec<&str> = out.lines().map(|l| l.trim()).collect();
    if lines.iter().any(|l| *l == "CLOSE_UPDATE_RUNNING") {
        return Closed::UpdateRunning;
    }
    match lines.iter().rev().find(|l| l.starts_with("closed ")) {
        Some(l) => Closed::Done(l.to_string()),
        None => Closed::NoAnswer,
    }
}

/// Step 1 of closing: stop everything of ours inside WSL. Returns what happened and a note for the log.
pub fn close_services(st: &State) -> Closed {
    // a miner can take a minute or two to stop cleanly (systemd waits for it)
    let o = bash_user(&st.distro, &st.user, CLOSE_SCRIPT, 400);
    let note = restore_power_plan(&o.text);
    if !note.is_empty() {
        log(&format!("close: {note}"));
    }
    parse_closed(&o.text)
}

/// WSL is shut down as a whole only when no other distro is running (Docker Desktop and the like keep theirs).
pub fn shutdown_wanted(running_after: Option<&[String]>) -> bool {
    // unknown (WSL did not answer) is not "nothing else runs": never shut other people's distros down on a guess
    matches!(running_after, Some(r) if r.is_empty())
}

/// Step 2 of closing, the very last thing before the app exits: the distro that mined is shut down (the owner's rule:
/// closed means no resources; whatever else runs inside that distro ends with it), then WSL itself when no other
/// distro is running. Returns a line for the log.
pub fn close_wsl(st: &State) -> String {
    let t = wsl(&["--terminate", &st.distro], 60);
    let running = running_distros();
    // 2.0.8: an error text from wsl.exe has no distro names in it and would read as "nothing is running". Shut the
    // whole VM down only when WSL demonstrably answers: its list of installed distros names ours.
    let answers = wsl_answers(&wsl(&["-l", "-q"], 30).text, &st.distro);
    let mut out = format!("terminate {}={} still running: {:?} wsl answers: {}", st.distro, t.code, running, answers);
    if answers && shutdown_wanted(running.as_deref()) {
        let s = wsl(&["--shutdown"], 60);
        out.push_str(&format!(" shutdown={}", s.code));
    }
    out
}

/// Opening the app again after "close = everything off": mine again, unless the user had pressed Stop (or the
/// dashboard holds the miner for heat) or no address is set up yet.
pub fn resume_after_close(st: &State) {
    if !miner_configured(&st.distro, &st.user) {
        return;
    }
    if miner_on_hold(st) {
        log("reopened: the miner stays stopped (stopped by the user or paused for heat)");
    } else {
        ensure_mining(&st.distro, &st.user);
    }
}

/// Remove what the old PowerShell installer added on the Windows side (never the distro, miner or data).
pub fn cleanup_old_version() {
    let ps = r#"
$ErrorActionPreference = 'SilentlyContinue'
$sh = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Startup'))) {
  Get-ChildItem -LiteralPath $dir -Filter '*.lnk' | ForEach-Object {
    $t = $sh.CreateShortcut($_.FullName)
    if (($t.TargetPath -match 'powershell|msedge|chrome') -and ($t.Arguments -match 'SiworldDashboard|siworld|127\.0\.0\.1:87')) { Remove-Item -LiteralPath $_.FullName -Force }
  }
}
Unregister-ScheduledTask -TaskName 'SIWORLD-WSL-keepalive' -Confirm:$false
Unregister-ScheduledTask -TaskName 'SIWORLD-Setup-Resume' -Confirm:$false
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'SiworldSetup'
$old = Join-Path $env:LOCALAPPDATA 'SiworldDashboard'
if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
"#;
    let o = powershell(ps, 120);
    log(&format!("old version cleanup: {} {}", o.code, o.text));
}

pub fn health(port: u16) -> bool {
    reqwest::blocking::Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(3))
        .build()
        .ok()
        .and_then(|c| c.get(format!("http://127.0.0.1:{port}/healthz")).send().ok())
        .map(|r| r.status().is_success())
        .unwrap_or(false)
}

/// A port that is free on the Windows side too (or already ours). install.sh keeps an existing config's port.
fn pick_port(want: u16) -> u16 {
    let free = |p: u16| std::net::TcpListener::bind(("127.0.0.1", p)).is_ok();
    if health(want) || free(want) {
        return want;
    }
    (8788..8800).find(|&p| free(p)).unwrap_or(want)
}

// ---------- the whole flow ----------
pub enum Outcome {
    Done(State),
    NeedReboot,
}

pub fn check(p: &Progress) -> Result<Facts, String> {
    p.run("check", "檢查電腦");
    let f = facts();
    log(&format!("PC: build {} ram {:.1} GiB free {:.1} GiB arch {} avx2 {:?}", f.build, f.ram_gib, f.free_gib, f.arch, f.avx2));
    if f.build != 0 && f.build < 19041 {
        return Err(format!("Windows 版本太舊（{}）。需要 Windows 10 2004 以後或 Windows 11，請先做 Windows 更新。", f.build));
    }
    // no AVX2: since 0.1.1 the installer picks the official x86-64 baseline build instead
    if f.ram_gib > 0.0 && f.ram_gib < 11.5 {
        return Err(format!("記憶體只有 {:.0} GB，官方礦工至少需要 12 GB。", f.ram_gib));
    }
    if f.free_gib > 0.0 && f.free_gib < 15.0 {
        return Err(format!("C 槽只剩 {:.0} GB，至少需要 15 GB。請清出空間後按「重試」。", f.free_gib));
    }
    p.ok("check", &format!("記憶體 {:.0} GB、硬碟剩 {:.0} GB", f.ram_gib, f.free_gib));
    Ok(f)
}

pub fn setup(p: &Progress, mut st: State) -> Result<Outcome, String> {
    let f = check(p)?;

    // 1. WSL itself
    let mut just_enabled = false;
    if !wsl_works() {
        let need = enable_wsl(p)?;
        just_enabled = true;
        if need || !wsl_works() || reboot_pending() {
            if st.reboots >= 1 && !wsl_works() {
                // already restarted once for this: a second restart would not help (old tool looped here)
                return Err(no_wsl_after_restart());
            }
            if st.reboots == 0 {
                log("WSL enabled; Windows restart required");
                st.reboots += 1;
                common::save_state(&st);
                register_resume();
                return Ok(Outcome::NeedReboot);
            }
        }
    }
    update_wsl(p);
    let _ = wsl(&["--set-default-version", "2"], 30);
    if merge_wslconfig(f.ram_gib) {
        // memory / idle settings only take effect after a full WSL restart. Never stop the user's other
        // running Linux distros (Docker, dev setups): then the settings apply at the next restart.
        let running: Vec<String> = wsl(&["-l", "--running", "-q"], 30)
            .text
            .lines()
            .map(|l| l.trim().to_string())
            .filter(|n| !n.is_empty() && n.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)))
            .collect();
        if running.iter().all(|d| d == NEW_DISTRO) {
            let _ = wsl(&["--shutdown"], 60);
            std::thread::sleep(Duration::from_secs(3));
        } else {
            log(&format!("other distros running ({running:?}); .wslconfig applies after the next restart"));
        }
    }
    p.ok("wsl", "Linux 子系統可以用了");

    // 2. distro: reuse an existing miner install (keeps address + data), else our own fresh distro
    let (distro, mut user) = match find_existing(&st) {
        Some((d, u)) => {
            p.ok("distro", &format!("找到已安裝的礦機（{d}），沿用原本的地址和資料"));
            (d, u)
        }
        None => {
            if distros().iter().any(|d| d == NEW_DISTRO) {
                p.ok("distro", "Ubuntu 已安裝");
            } else {
                if let Err(e) = import_ubuntu(p) {
                    if just_enabled && e.contains("虛擬化") && st.reboots == 0 {
                        // first import right after enabling WSL: Windows still needs its restart
                        log("import failed right after enabling WSL; asking for the restart");
                        st.reboots += 1;
                        common::save_state(&st);
                        register_resume();
                        return Ok(Outcome::NeedReboot);
                    }
                    if e.contains("虛擬化") {
                        return Err(no_wsl_after_restart());
                    }
                    return Err(e);
                }
                p.ok("distro", "Ubuntu 已安裝");
            }
            (NEW_DISTRO.to_string(), String::new())
        }
    };
    user = prepare(p, &distro, &user)?;
    p.ok("prepare", "Ubuntu 設定完成");
    ensure_wsl_memory(p, &distro, &user, f.ram_gib)?;

    // 3. miner + dashboard (install.sh keeps an existing miner config untouched)
    let configured = miner_configured(&distro, &user);
    let addr = if configured { String::new() } else { st.address.clone() };
    if !configured && !common::is_full_address(&addr) {
        return Err("還沒有收款地址（錢包沒有建立成功）。請按「重試」。".into());
    }
    let port = install_miner(p, &distro, &user, &addr, pick_port(if st.port == 0 { 8787 } else { st.port }))?;
    // 2.0.3 (audit H3b): a repair never starts a miner the user stopped; a first install starts it
    let held = configured && miner_on_hold(&State { distro: distro.clone(), user: user.clone(), port, ..st.clone() });
    if held {
        p.ok("miner", "官方礦工已安裝（你先前按了停止，維持停止）");
    } else {
        ensure_mining(&distro, &user);
        p.ok("miner", "官方礦工已安裝並開始挖礦");
    }

    // 4. keep running
    p.run("service", "設定開機自動執行");
    register_autostart();
    cleanup_old_version();
    st.distro = distro;
    st.user = user;
    st.port = port;
    st.installed = true;
    st.reboots = 0;
    st.version = env!("CARGO_PKG_VERSION").into();
    // keep diagnosis settings that may have changed while setup ran
    let now = common::load_state();
    st.diag_id = now.diag_id;
    st.diag_off = now.diag_off;
    common::save_state(&st);
    p.ok("service", "開機後會自動在背景挖礦");
    Ok(Outcome::Done(st))
}

/// `quiet`: silent uninstall (/S): never show a Windows prompt (no administrator prompt for the CPU temperature
/// component; it is left with remove-cpu-temperature.cmd).
pub fn uninstall(remove_everything: bool, quiet: bool) -> String {
    let st = common::load_state();
    let installed = common::state_path().exists();
    unregister_autostart();
    let mut msg = String::from("已移除開機自動執行。");
    // never leave a miner paying the pool behind: payout back to the user's own address, tell the pool
    if st.pool_enabled && common::is_full_address(&st.address) && !st.distro.is_empty() {
        let _ = set_payout_address(&st, &st.address);
        let _ = crate::pool::deregister(&st.pool_miner_id, &st.pool_token);
        msg.push_str("已退出礦池並改回你自己的收款地址。");
    }
    if !st.distro.is_empty() {
        // 2.0.5: give back what the dashboard's "steady speed" / "CPU boost off" changed (the miner's own thread
        // count, the Windows maximum processor state) before it goes; the dashboard is stopped first so it cannot
        // change them again meanwhile
        let r = wsl_as(
            &st.distro,
            &st.user,
            &["bash", "-c", "export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user stop siworld-dashboard.service 2>/dev/null; cd \"$HOME/.local/share/siworld-dashboard/app\" 2>/dev/null && timeout 420 python3 -m siwdash.restore; true"],
            480,
        );
        log(&format!("uninstall: restore: {}", r.text.trim()));
        msg.push_str(&restore_power_plan(&r.text));
        // stop and disable both services; a miner process left over without systemd is ended too
        let _ = wsl_as(
            &st.distro,
            &st.user,
            &["bash", "-c", "export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user disable --now siworld-miner.service siworld-dashboard.service 2>/dev/null; rm -f \"$HOME/.local/share/siworld-dashboard/closed-by-user\" \"$HOME/.config/systemd/user/siworld-miner.service.d/90-siwdash-closed.conf\" \"$HOME/.config/systemd/user/siworld-dashboard.service.d/90-siwdash-closed.conf\"; pkill -u \"$(id -u)\" -f '/\\.local/bin/siworld-miner( |$)' 2>/dev/null; true"],
            120,
        );
        // our keep-alive (it kept WSL, and with it a miner, running until the next restart)
        let _ = wsl(&["-d", &st.distro, "-u", "root", "--exec", "pkill", "-f", &format!("sleep {KEEPALIVE_SECS}")], 30);
        msg.push_str("已停止挖礦。");
        if remove_everything && st.distro == NEW_DISTRO {
            let _ = wsl(&["--unregister", NEW_DISTRO], 300);
            msg.push_str("已刪除本工具建立的 Ubuntu（SIWORLD）。");
        } else if st.distro == NEW_DISTRO {
            let _ = wsl(&["--terminate", NEW_DISTRO], 60); // our own distro only; a reused one is the user's
        }
    }
    msg.push_str(&remove_temperature(quiet));
    msg.push_str(&restore_wslconfig(installed));
    // the restored settings (and no more vmIdleTimeout=-1) apply once WSL restarts; never stop other running distros
    let r = wsl(&["-l", "--running", "-q"], 30);
    let running: Vec<String> = r
        .text
        .lines()
        .map(|l| l.trim().to_string())
        .filter(|n| !n.is_empty() && n.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c)))
        .collect();
    if r.code > -1 && running.iter().all(|d| d == NEW_DISTRO) {
        let _ = wsl(&["--shutdown"], 60);
    } else {
        log(&format!("uninstall: other distros running ({running:?}); WSL not shut down"));
    }
    let _ = std::fs::remove_file(common::state_path());
    msg.push_str("錢包備份資料夾沒有刪除。");
    msg
}

/// `BOOST_RESTORE:<plan GUID>:<ac>:<dc>` from siwdash.restore = it could not reach Windows from WSL: put the user's
/// maximum processor state back into that power plan here. Returns a note for the user (empty when nothing to do).
fn restore_power_plan(out: &str) -> String {
    for line in out.lines() {
        let Some(rest) = line.trim().strip_prefix("BOOST_RESTORE:") else { continue };
        let parts: Vec<&str> = rest.split(':').collect();
        if parts.len() != 3 { continue; }
        let guid_ok = parts[0].len() == 36 && parts[0].chars().all(|c| c.is_ascii_hexdigit() || c == '-');
        let val = |v: &str| v.parse::<u32>().ok().filter(|n| *n <= 100);
        let (Some(ac), Some(dc)) = (val(parts[1]), val(parts[2])) else { continue };
        if !guid_ok { continue; }
        const SUB: &str = "54533251-82be-4824-96c1-47b60b740d00"; // SUB_PROCESSOR
        const SET: &str = "bc5038f7-23e0-4960-96da-33abaf5935ec"; // PROCTHROTTLEMAX
        let a = run("powercfg.exe", &["/setacvalueindex", parts[0], SUB, SET, &ac.to_string()], None, &[], 30).code;
        let d = run("powercfg.exe", &["/setdcvalueindex", parts[0], SUB, SET, &dc.to_string()], None, &[], 30).code;
        let _ = run("powercfg.exe", &["/setactive", "SCHEME_CURRENT"], None, &[], 30);
        log(&format!("uninstall: power plan {} maximum processor state back to {ac}/{dc}: {a}/{d}", parts[0]));
        return if a == 0 && d == 0 { "已把 CPU 加速設定改回原本的值。".into() } else { String::new() };
    }
    String::new()
}

// ---------- CPU temperature component (siwdash/wintemp) ----------
/// The dashboard's own script: uninstall runs its "remove" exactly like the dashboard's remove button does
/// (scheduled task, its folder, and PawnIO only if this tool installed it).
const TEMP_SETUP_PS1: &str = include_str!("../../../siwdash/wintemp/setup.ps1");
const TEMP_TASK: &str = "SIWORLD Miner CPU temperature";

/// Something of the component is on this PC: its folder, PawnIO installed by it, or its scheduled task.
pub fn temperature_installed() -> bool {
    let env = |v: &str| std::path::PathBuf::from(std::env::var_os(v).unwrap_or_default());
    env("ProgramFiles").join("SIWORLD Miner Temperature").is_dir()
        || env("ProgramData").join("SIWORLD Miner").join("pawnio-by-siworld").is_file()
        || run("schtasks.exe", &["/Query", "/TN", TEMP_TASK], None, &[], 30).code == 0
}

/// Needs administrator rights: Windows shows ONE prompt. A "No" (or a failure) does not stop the uninstall; the
/// script is left in the app folder with a .cmd the user can run as administrator later. `quiet` (silent uninstall):
/// no prompt at all, straight to that .cmd. Returns a note for the user.
fn remove_temperature(quiet: bool) -> String {
    if !temperature_installed() {
        return String::new();
    }
    if quiet {
        log("uninstall: silent (--quiet), so no administrator prompt; CPU temperature component left, see remove-cpu-temperature.cmd");
        return leave_temperature_remover();
    }
    let secs = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let dir = std::env::temp_dir().join(format!("siworld-temp-{secs}"));
    let setup = dir.join("setup.ps1");
    let mut code = -2;
    if std::fs::create_dir_all(&dir).is_ok() && std::fs::write(&setup, TEMP_SETUP_PS1).is_ok() {
        let args = format!("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{}\" remove -RunId uninstall-{secs}", setup.display());
        let ps = format!(
            "try {{ $p = Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList '{}'; exit $p.ExitCode }} catch {{ exit 1223 }}",
            args.replace('\'', "''")
        );
        code = powershell(&ps, 900).code;
    }
    let _ = std::fs::remove_dir_all(&dir);
    let left = temperature_installed();
    log(&format!("uninstall: CPU temperature component remove exit {code}, still there: {left}"));
    if !left {
        return "已移除 CPU 溫度元件。".into();
    }
    leave_temperature_remover()
}

/// The component stays: put its remove script and a .cmd for "Run as administrator" in the app folder.
fn leave_temperature_remover() -> String {
    let app = common::app_dir();
    let _ = std::fs::write(app.join("remove-cpu-temperature.ps1"), TEMP_SETUP_PS1);
    let _ = std::fs::write(
        app.join("remove-cpu-temperature.cmd"),
        "@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File \"%~dp0remove-cpu-temperature.ps1\" remove\r\necho exit code %ERRORLEVEL% (0 = removed)\r\npause\r\n",
    );
    format!(
        "CPU 溫度元件沒有移除（Windows 的管理員確認被拒絕或沒有完成）。之後要移除：打開資料夾 {}，在 remove-cpu-temperature.cmd 按右鍵 →「以系統管理員身分執行」。",
        app.display()
    )
}

// ---------- self-diagnosis ----------
/// Gather the facts for `diag::classify`. Restarts a stopped miner (the only automatic action here).
pub fn diagnose(st: &State) -> crate::diag::Diagnosis {
    use crate::diag::{classify, Facts};
    let f = facts();
    let mut x = Facts { installed: st.installed && !st.distro.is_empty(), ram: Some(f.ram_gib).filter(|r| *r > 0.0), ..Default::default() };
    x.net_height = common::get_text("https://siworld.io/chain/testnet/v1/mining-stats", 1)
        .ok()
        .and_then(|t| serde_json::from_str::<serde_json::Value>(&t).ok())
        .and_then(|v| v.get("height").and_then(|h| h.as_u64()));
    if x.installed {
        x.wsl_ok = wsl_works();
        if x.wsl_ok {
            x.wsl_mem = Some(wsl_mem_gib(&st.distro, &st.user)).filter(|m| *m > 0.0);
            let svc = wsl_as(&st.distro, &st.user, &["bash", "-c", "export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user is-active siworld-miner.service"], 60);
            x.service_active = Some(svc.text.lines().any(|l| l.trim() == "active"));
            let o = wsl_as(&st.distro, &st.user, &["bash", "-c", "timeout 60 ~/.local/bin/siworld-miner status --json"], 90);
            // output may carry wsl.exe warnings around the JSON
            x.status = match (o.text.find('{'), o.text.rfind('}')) {
                (Some(a), Some(b)) if b > a => serde_json::from_str(&o.text[a..=b]).ok(),
                _ => None,
            };
        }
    }
    let d = classify(&x);
    if d.code == "miner_stopped" {
        if miner_on_hold(st) {
            log("diagnosis: miner stopped on purpose (by the user or an overheat pause); not restarting it");
        } else {
            ensure_mining(&st.distro, &st.user);
        }
    }
    log(&format!("diagnosis: {} (ram {:?} wsl {:?} conns {:?} height {:?}/{:?})", d.code, d.ram, d.wsl_mem, d.conns, d.height, d.net_height));
    d
}

pub fn os_label() -> String {
    format!("win {}", facts().build)
}

// ---------- pool ----------
/// Point the official miner's payout at `addr` (Voyager mode) and restart it.
pub fn set_payout_address(st: &State, addr: &str) -> Result<(), String> {
    if !common::is_full_address(addr) {
        return Err("地址格式不對".into());
    }
    // 2.0.3 (audit H3c): a stopped miner stays stopped after the address change; only a running one is started again
    let script = "export XDG_RUNTIME_DIR=/run/user/$(id -u); set -e; was=$(systemctl --user is-active siworld-miner.service || true); \
        systemctl --user stop siworld-miner.service; \
        ~/.local/bin/siworld-miner config reward-mode voyager >/dev/null; ~/.local/bin/siworld-miner config address \"$1\" >/dev/null; \
        if [ \"$was\" = active ]; then systemctl --user start siworld-miner.service; fi; echo SWITCHED";
    let o = wsl_as(&st.distro, &st.user, &["bash", "-c", script, "switch", addr], 180);
    if o.text.lines().any(|l| l.trim() == "SWITCHED") {
        log("payout address switched (pool join/leave)");
        Ok(())
    } else {
        // get the miner running again unless the user stopped it
        if !miner_on_hold(st) {
            ensure_mining(&st.distro, &st.user);
        }
        Err("切換收款地址失敗，礦工維持原本的設定。".into())
    }
}

pub fn miner_status(st: &State) -> Option<serde_json::Value> {
    let o = wsl_as(&st.distro, &st.user, &["bash", "-c", "timeout 60 ~/.local/bin/siworld-miner status --json"], 90);
    match (o.text.find('{'), o.text.rfind('}')) {
        (Some(a), Some(b)) if b > a => serde_json::from_str(&o.text[a..=b]).ok(),
        _ => None,
    }
}
