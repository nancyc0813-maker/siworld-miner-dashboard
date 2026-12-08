//! macOS: the official way to mine on a Mac is SIVault (official app: wallet + CPU mining, Apple
//! Silicon only). This installs the latest SIVault from siworld.io after checking its published
//! SHA-256, then opens it. Intel Macs are not supported by the official release.
#![cfg(target_os = "macos")]
use crate::common::{self, log};
use crate::Progress;
use std::path::PathBuf;
use std::process::Command;
use std::time::{Duration, Instant};

const SITE: &str = "https://siworld.io/";

pub fn app_path() -> PathBuf {
    dirs::home_dir().unwrap_or_default().join("Applications").join("SIVault.app")
}

fn sysctl(key: &str) -> String {
    Command::new("/usr/sbin/sysctl").args(["-n", key]).output().map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string()).unwrap_or_default()
}

pub fn setup(p: &Progress) -> Result<(), String> {
    p.run("check", "檢查電腦");
    let arm = sysctl("hw.optional.arm64") == "1";
    if !arm {
        return Err("這台是 Intel 晶片的 Mac。官方目前只支援 Apple 晶片（M1 以後）的 Mac，所以沒辦法挖。".into());
    }
    let ram = sysctl("hw.memsize").parse::<f64>().unwrap_or(0.0) / 1073741824.0;
    if ram > 0.0 && ram < 15.5 {
        p.ok("check", &format!("記憶體 {ram:.0} GB：可以挖（Light 模式，官方建議 16 GB 以上）"));
    } else {
        p.ok("check", &format!("Apple 晶片、記憶體 {ram:.0} GB"));
    }

    p.run("distro", "查詢官方 SIVault 最新版");
    let page = common::get_text(&format!("{SITE}sivault.html"), 4)?;
    let re = regex::Regex::new(r#"downloads/(SIVault-[0-9A-Za-z._-]+-macOS-arm64\.zip)"#).unwrap();
    let file = re.captures(&page).ok_or("官方網頁上找不到 Mac 版 SIVault")?[1].to_string();
    let sha_txt = common::get_text(&format!("{SITE}downloads/{file}.sha256"), 4)?;
    let sha = sha_txt.split_whitespace().next().unwrap_or("").to_ascii_lowercase();
    if sha.len() != 64 {
        return Err("讀不到官方公布的 SHA-256".into());
    }
    let marker = common::app_dir().join("sivault.sha256");
    let installed_same = app_path().exists() && std::fs::read_to_string(&marker).map(|s| s.trim() == sha).unwrap_or(false);
    if installed_same {
        p.ok("distro", "SIVault 已是最新版");
    } else {
        let dl = common::app_dir().join("download");
        std::fs::create_dir_all(&dl).map_err(|e| e.to_string())?;
        let zip = dl.join(&file);
        let mut last = Instant::now();
        common::download_verified(&format!("{SITE}downloads/{file}"), &zip, &sha, |d, t| {
            if last.elapsed() > Duration::from_millis(700) {
                last = Instant::now();
                p.pct("distro", d, t);
            }
        })?;
        p.run("distro", "安裝 SIVault");
        let apps = app_path().parent().unwrap().to_path_buf();
        std::fs::create_dir_all(&apps).map_err(|e| e.to_string())?;
        let stage = dl.join("unzip");
        let _ = std::fs::remove_dir_all(&stage);
        let o = Command::new("/usr/bin/ditto").args(["-x", "-k"]).arg(&zip).arg(&stage).output().map_err(|e| e.to_string())?;
        if !o.status.success() {
            return Err(format!("解壓縮失敗：{}", String::from_utf8_lossy(&o.stderr)));
        }
        let new_app = stage.join("SIVault.app");
        if !new_app.join("Contents").exists() {
            return Err("官方壓縮檔裡沒有 SIVault.app，沒有安裝".into());
        }
        // quit a running SIVault only (asking a non-existent app to quit opens a "Where is it?" dialog)
        let running = Command::new("/usr/bin/pgrep").args(["-f", "SIVault.app/Contents/MacOS"]).output().map(|o| o.status.success()).unwrap_or(false);
        if running {
            let _ = Command::new("/usr/bin/osascript").args(["-e", "tell application \"SIVault\" to quit"]).output();
            std::thread::sleep(Duration::from_secs(3));
        }
        let old = app_path().with_extension("old");
        let _ = std::fs::remove_dir_all(&old);
        if app_path().exists() {
            std::fs::rename(app_path(), &old).map_err(|e| e.to_string())?;
        }
        if let Err(e) = std::fs::rename(&new_app, app_path()) {
            let _ = std::fs::rename(&old, app_path());
            return Err(e.to_string());
        }
        let _ = std::fs::remove_dir_all(&old);
        let _ = std::fs::write(&marker, &sha);
        let _ = std::fs::remove_file(&zip);
        let _ = std::fs::remove_dir_all(&stage);
        log(&format!("installed {} ({sha})", app_path().display()));
        p.ok("distro", "官方 SIVault 已安裝（SHA-256 核對通過）");
    }
    p.run("miner", "打開 SIVault");
    open_sivault()?;
    p.ok("miner", "SIVault 已打開");
    Ok(())
}

pub fn open_sivault() -> Result<(), String> {
    let o = Command::new("/usr/bin/open").arg(app_path()).output().map_err(|e| e.to_string())?;
    if o.status.success() {
        Ok(())
    } else {
        Err(format!("打不開 SIVault：{}", String::from_utf8_lossy(&o.stderr)))
    }
}
