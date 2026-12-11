//! Staged rollout and "never retry a bad version" for the automatic desktop update.
//!
//! Pure decision logic only (serde_json + sha2 + hex, no tauri, no network, no files), so it is tested on any
//! machine, also where the tauri crates cannot be built.
//!
//! Staged rollout (modelled on the dashboard hot update's owner-signed `only` list):
//! a release may carry a file `ROLLOUT` next to its installers. It is bound to the release by the owner's
//! signature: its SHA-256 must be listed in SHA256SUMS, and SHA256SUMS is checked against SHA256SUMS.sig (the
//! owner's offline Ed25519 key) before this logic is even asked. So nobody without that key can add, change or
//! remove a rollout. Format (JSON):
//!   {"version": "2.0.4", "only": ["1a2b3c4d", "<32-hex install id>"], "everyone_after": 1767225600}
//!   - version:        must equal the release version (a rollout file is never valid for another release);
//!   - only:           install ids (the app's anonymous id, shown as 8 characters on the status screen; an entry
//!                     of 8 to 32 hex characters matches an id that starts with it) that get the release now;
//!   - everyone_after: unix seconds (UTC); from then on every PC gets it. Optional.
//! A release whose SHA256SUMS does not list ROLLOUT is for everyone (every release published so far).
//! Anything unexpected (file listed but missing, wrong hash, bad JSON, wrong version) means "not now": the
//! update is skipped and tried again at the next check. Never "install anyway".
use sha2::{Digest, Sha256};

pub const ROLLOUT_FILE: &str = "ROLLOUT";
pub const MAX_ROLLOUT_BYTES: usize = 16 * 1024;
/// How long the update guard waits for the new version's "started OK" mark before it puts the previous one back.
pub const HEALTH_WINDOW_S: u64 = 900;
/// How often the guard starts the new app again when it is not running (a crash at start) inside that window.
pub const HEALTH_MAX_STARTS: u32 = 3;

#[derive(Debug, PartialEq, Eq)]
pub enum Gate {
    /// no rollout file: a normal release for every PC
    Everyone,
    /// this PC is in the signed `only` list
    Listed,
    /// the signed `everyone_after` time has passed
    AfterTime,
    /// not for this PC (yet), or the rollout could not be checked; the text says why (for the log)
    Skip(String),
}

impl Gate {
    #[cfg(test)]
    pub fn allows(&self) -> bool {
        !matches!(self, Gate::Skip(_))
    }
}

/// The SHA-256 that a SHA256SUMS text lists for `file` ("<64 hex>  [*]name"), lower case.
pub fn listed_hash(sums: &str, file: &str) -> Option<String> {
    sums.lines().find_map(|line| {
        let mut it = line.split_whitespace();
        let (h, n) = (it.next()?, it.next()?);
        (n.trim_start_matches('*') == file && h.len() == 64 && h.chars().all(|c| c.is_ascii_hexdigit())).then(|| h.to_ascii_lowercase())
    })
}

fn plain_version(v: &str) -> &str {
    // a UTF-8 BOM (bad-versions.txt edited or written by another tool) is not whitespace for trim()
    v.trim().trim_start_matches('\u{feff}').trim().trim_start_matches('v')
}

fn id_matches(entry: &str, install_id: &str) -> bool {
    let e = entry.trim().to_ascii_lowercase();
    let id = install_id.trim().to_ascii_lowercase();
    let hex = |s: &str| s.chars().all(|c| c.is_ascii_hexdigit());
    id.len() == 32 && hex(&id) && (8..=32).contains(&e.len()) && hex(&e) && id.starts_with(&e)
}

/// Decide whether this PC may install `version` now.
/// `sums` must already be signature-checked; `rollout` is the downloaded ROLLOUT file, if any.
pub fn rollout_gate(sums: &str, rollout: Option<&[u8]>, version: &str, install_id: &str, now_unix: i64) -> Gate {
    let Some(want) = listed_hash(sums, ROLLOUT_FILE) else { return Gate::Everyone };
    let Some(raw) = rollout else { return Gate::Skip("ROLLOUT is listed in SHA256SUMS but could not be downloaded".into()) };
    if raw.len() > MAX_ROLLOUT_BYTES {
        return Gate::Skip("ROLLOUT too large".into());
    }
    if hex::encode(Sha256::digest(raw)) != want {
        return Gate::Skip("ROLLOUT does not match its SHA-256 in the signed SHA256SUMS".into());
    }
    let Ok(v) = serde_json::from_slice::<serde_json::Value>(raw) else { return Gate::Skip("ROLLOUT is not valid JSON".into()) };
    let Some(obj) = v.as_object() else { return Gate::Skip("ROLLOUT is not a JSON object".into()) };
    match obj.get("version").and_then(|x| x.as_str()) {
        Some(rv) if plain_version(rv) == plain_version(version) && !plain_version(rv).is_empty() => {}
        _ => return Gate::Skip(format!("ROLLOUT is not for version {}", plain_version(version))),
    }
    let only = match obj.get("only") {
        None | Some(serde_json::Value::Null) => None,
        Some(serde_json::Value::Array(a)) => {
            let mut ids = Vec::new();
            for x in a {
                match x.as_str() {
                    Some(s) => ids.push(s.to_string()),
                    None => return Gate::Skip("ROLLOUT 'only' must list strings".into()),
                }
            }
            Some(ids)
        }
        Some(_) => return Gate::Skip("ROLLOUT 'only' must be a list".into()),
    };
    let after = match obj.get("everyone_after") {
        None | Some(serde_json::Value::Null) => None,
        Some(x) => match x.as_i64() {
            Some(t) => Some(t),
            None => return Gate::Skip("ROLLOUT 'everyone_after' must be unix seconds".into()),
        },
    };
    if only.as_ref().is_some_and(|ids| ids.iter().any(|e| id_matches(e, install_id))) {
        return Gate::Listed;
    }
    if after.is_some_and(|t| now_unix >= t) {
        return Gate::AfterTime;
    }
    if only.is_none() && after.is_none() {
        return Gate::Everyone;
    }
    Gate::Skip(match after {
        Some(t) => format!("staged rollout: this PC is not listed; everyone from unix time {t}"),
        None => "staged rollout: this PC is not listed".into(),
    })
}

/// Versions the update guard marked bad (one per line, written by update-guard.ps1). Never installed again.
pub fn is_bad_version(bad_list: &str, version: &str) -> bool {
    let v = plain_version(version);
    !v.is_empty() && bad_list.lines().any(|l| plain_version(l) == v)
}

/// The text the new app writes once it is running fine ("started OK" mark): just its version.
pub fn health_mark(version: &str) -> String {
    format!("{}\n", plain_version(version))
}

/// What the update guard needs (update/pending.json). The previous installer is optional: without it the guard
/// can still mark a failed version bad, but cannot put the previous version back by itself.
pub struct Pending<'a> {
    pub new_version: &'a str,
    pub new_installer: &'a str,
    /// SHA-256 of the new installer from the owner-signed SHA256SUMS; the guard checks it again before running it
    pub new_sha256: &'a str,
    pub prev_version: &'a str,
    pub prev_installer: Option<(&'a str, &'a str)>,
    pub app_exe: &'a str,
}

/// JSON text with every non-ASCII character written as \uXXXX (UTF-16, surrogate pairs above U+FFFF), so the file is
/// pure ASCII. Windows PowerShell 5.1 reads a BOM-less file in the ANSI code page; the paths in pending.json always
/// hold non-ASCII (the install folder "SIWORLD 礦機", Chinese user names in %TEMP%). Valid because serde_json puts
/// non-ASCII only inside strings, where \u escapes mean the same character.
pub fn ascii_json(json: &str) -> String {
    let mut out = String::with_capacity(json.len());
    for c in json.chars() {
        if c.is_ascii() {
            out.push(c);
        } else {
            let mut buf = [0u16; 2];
            for u in c.encode_utf16(&mut buf) {
                out.push_str(&format!("\\u{:04x}", u));
            }
        }
    }
    out
}

/// update/pending.json, pure ASCII (see ascii_json).
pub fn pending_json(p: &Pending) -> Result<String, String> {
    let sha_ok = |h: &str| h.len() == 64 && h.chars().all(|c| c.is_ascii_hexdigit());
    let (prev_path, prev_sha) = p.prev_installer.unwrap_or(("", ""));
    if !prev_path.is_empty() && !sha_ok(prev_sha) {
        return Err("previous installer without a valid SHA-256".into());
    }
    if !sha_ok(p.new_sha256) {
        return Err("new installer without a valid SHA-256".into());
    }
    if p.new_installer.is_empty() || p.app_exe.is_empty() || plain_version(p.new_version).is_empty() {
        return Err("incomplete update plan".into());
    }
    Ok(serde_json::json!({
        "new_version": plain_version(p.new_version),
        "new_installer": p.new_installer,
        "new_sha256": p.new_sha256.to_ascii_lowercase(),
        "prev_version": plain_version(p.prev_version),
        "prev_installer": prev_path,
        "prev_sha256": prev_sha.to_ascii_lowercase(),
        "app_exe": p.app_exe,
        "window_s": HEALTH_WINDOW_S,
        "max_starts": HEALTH_MAX_STARTS,
    })
    .to_string())
    .map(|j| ascii_json(&j))
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "1a2b3c4d5e6f708192a3b4c5d6e7f809";

    fn sums_with(rollout: &[u8]) -> String {
        format!("{}  SIWORLD-Miner_2.0.4_x64-setup.exe\n{}  ROLLOUT\n", "a".repeat(64), hex::encode(Sha256::digest(rollout)))
    }

    #[test]
    fn no_rollout_file_means_everyone() {
        let sums = format!("{}  SIWORLD-Miner_2.0.4_x64-setup.exe\n", "a".repeat(64));
        assert_eq!(rollout_gate(&sums, None, "2.0.4", ID, 0), Gate::Everyone);
        assert_eq!(rollout_gate(&sums, Some(b"garbage"), "2.0.4", "", 0), Gate::Everyone); // an unlisted file is ignored
    }

    #[test]
    fn listed_pc_gets_it_others_skip() {
        let r = br#"{"version":"2.0.4","only":["1A2B3C4D"]}"#;
        let s = sums_with(r);
        assert_eq!(rollout_gate(&s, Some(r), "v2.0.4", ID, 0), Gate::Listed); // 8-char prefix, any case
        let full = format!(r#"{{"version":"2.0.4","only":["{ID}"]}}"#);
        assert_eq!(rollout_gate(&sums_with(full.as_bytes()), Some(full.as_bytes()), "2.0.4", ID, 0), Gate::Listed);
        assert!(!rollout_gate(&s, Some(r), "2.0.4", "ffffffffffffffffffffffffffffffff", 0).allows());
        assert!(!rollout_gate(&s, Some(r), "2.0.4", "", 0).allows()); // no id yet: not listed
        assert!(!rollout_gate(&s, Some(r), "2.0.4", "1a2b3c4d", 0).allows()); // an id must be 32 hex
    }

    #[test]
    fn short_or_odd_entries_never_match() {
        for e in ["1a2b3c4", "", "*", "1a2b3c4d5e6f708192a3b4c5d6e7f8090", "1a2b3c4g"] {
            let r = format!(r#"{{"version":"2.0.4","only":["{e}"]}}"#);
            assert!(!rollout_gate(&sums_with(r.as_bytes()), Some(r.as_bytes()), "2.0.4", ID, 0).allows(), "{e}");
        }
    }

    #[test]
    fn everyone_after_the_signed_time() {
        let r = br#"{"version":"2.0.4","only":[],"everyone_after":1000}"#;
        let s = sums_with(r);
        let other = "ffffffffffffffffffffffffffffffff";
        assert!(!rollout_gate(&s, Some(r), "2.0.4", other, 999).allows());
        assert_eq!(rollout_gate(&s, Some(r), "2.0.4", other, 1000), Gate::AfterTime);
        let only_time = br#"{"version":"2.0.4","everyone_after":1000}"#;
        assert!(!rollout_gate(&sums_with(only_time), Some(only_time), "2.0.4", ID, 5).allows());
        let empty = br#"{"version":"2.0.4"}"#;
        assert_eq!(rollout_gate(&sums_with(empty), Some(empty), "2.0.4", "", 0), Gate::Everyone);
    }

    #[test]
    fn a_rollout_that_cannot_be_trusted_blocks_the_update() {
        let r = br#"{"version":"2.0.4","only":["1a2b3c4d"]}"#;
        let s = sums_with(r);
        // listed but missing (deleted from the release): skip, do not fall back to "everyone"
        assert!(!rollout_gate(&s, None, "2.0.4", ID, 0).allows());
        // changed after signing
        let forged = br#"{"version":"2.0.4","only":["ffffffff"]}"#;
        assert!(!rollout_gate(&s, Some(forged), "2.0.4", "ffffffffffffffffffffffffffffffff", 0).allows());
        // a rollout made for another release
        assert!(!rollout_gate(&s, Some(r), "2.0.5", ID, 0).allows());
        for bad in [&b"not json"[..], b"[]", br#"{"only":["1a2b3c4d"]}"#, br#"{"version":"2.0.4","only":"1a2b3c4d"}"#,
                    br#"{"version":"2.0.4","only":[1]}"#, br#"{"version":"2.0.4","everyone_after":"2027-01-01"}"#] {
            assert!(!rollout_gate(&sums_with(bad), Some(bad), "2.0.4", ID, i64::MAX).allows(), "{}", String::from_utf8_lossy(bad));
        }
        let big = vec![b' '; MAX_ROLLOUT_BYTES + 1];
        assert!(!rollout_gate(&sums_with(&big), Some(&big), "2.0.4", ID, 0).allows());
    }

    #[test]
    fn bad_versions_are_never_retried() {
        let list = "2.0.4\r\n v2.0.6 \n";
        assert!(is_bad_version(list, "v2.0.4") && is_bad_version(list, "2.0.6"));
        assert!(!is_bad_version(list, "2.0.5") && !is_bad_version(list, "") && !is_bad_version("", "2.0.4"));
        assert!(!is_bad_version("2.0.40", "2.0.4"));
        assert!(is_bad_version("\u{feff}2.0.4\r\n", "2.0.4"));
        assert_eq!(health_mark("v2.0.4"), "2.0.4\n");
    }

    #[test]
    fn pending_plan_for_the_guard() {
        let sha = "b".repeat(64);
        let p = Pending { new_version: "v2.0.4", new_installer: "C:\\t\\new.exe", new_sha256: &sha, prev_version: "2.0.3", prev_installer: Some(("C:\\p\\old.exe", &sha)), app_exe: "C:\\a\\SIWORLD-Miner.exe" };
        let v: serde_json::Value = serde_json::from_str(&pending_json(&p).unwrap()).unwrap();
        assert_eq!(v["new_version"], "2.0.4");
        assert_eq!(v["prev_sha256"], sha.as_str());
        assert_eq!(v["window_s"], HEALTH_WINDOW_S);
        // non-ASCII paths (install folder "SIWORLD 礦機", a Chinese user name, a character above U+FFFF) come out as
        // pure ASCII and read back unchanged
        let exe = "C:\\Users\\王小明\\AppData\\Local\\SIWORLD 礦機\\SIWORLD-Miner.exe";
        let odd = "C:\\Users\\𠀋\\new.exe";
        let wide = Pending { app_exe: exe, new_installer: odd, ..p };
        let j = pending_json(&wide).unwrap();
        assert!(j.is_ascii(), "{j}");
        assert!(j.contains("\\u7926\\u6a5f") && j.contains("\\ud840\\udc0b"), "{j}");
        let v: serde_json::Value = serde_json::from_str(&j).unwrap();
        assert_eq!(v["app_exe"], exe);
        assert_eq!(v["new_installer"], odd);
        assert_eq!(ascii_json("{\"a\":\"é\"}"), "{\"a\":\"\\u00e9\"}");
        let no_prev = Pending { prev_installer: None, ..p };
        let v: serde_json::Value = serde_json::from_str(&pending_json(&no_prev).unwrap()).unwrap();
        assert_eq!(v["prev_installer"], "");
        let bad_sha = Pending { prev_installer: Some(("C:\\p\\old.exe", "1234")), ..no_prev };
        assert!(pending_json(&bad_sha).is_err());
        let no_new_sha = Pending { new_sha256: "", ..no_prev };
        assert!(pending_json(&no_new_sha).is_err());
    }

    /// The Windows CI job writes pending.json with tests/windows/pending_json.py; tests/test_pending_json.py checks that
    /// script against the same fixture, so CI drives update-guard.ps1 with exactly the bytes the app writes.
    #[test]
    fn pending_json_matches_the_ci_fixture() {
        let (new_sha, prev_sha) = ("AB".repeat(32), "cd".repeat(32));
        let p = Pending {
            new_version: "v2.0.4",
            new_installer: "C:\\測試 用戶\\AppData\\Local\\Temp\\SIWORLD-Miner_2.0.4_x64-setup.exe",
            new_sha256: &new_sha,
            prev_version: "2.0.3",
            prev_installer: Some(("C:\\測試 用戶\\AppData\\Local\\SIWORLD Miner\\update\\prev-𠀋.exe", &prev_sha)),
            app_exe: "C:\\測試 用戶\\AppData\\Local\\SIWORLD 礦機\\SIWORLD-Miner.exe",
        };
        assert_eq!(pending_json(&p).unwrap(), include_str!("../../../tests/fixtures/pending-nonascii.json").trim_end());
    }
}
