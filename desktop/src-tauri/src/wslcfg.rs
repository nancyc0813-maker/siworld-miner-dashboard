//! %USERPROFILE%\.wslconfig on uninstall: take out exactly what this app added (merge_wslconfig / force_wsl_memory in
//! win.rs) and give back the user's own values. Text only (no file access), so it is tested on every platform.

/// Settings without spaces, lower case: "Memory = 12GB" and "memory=12gb" are the same line.
fn norm(l: &str) -> String {
    l.chars().filter(|c| !c.is_whitespace()).collect::<String>().to_ascii_lowercase()
}

/// The key of a "key=value" line (lower case); None for sections, comments and blank lines.
fn key(l: &str) -> Option<String> {
    let t = l.trim();
    if t.is_empty() || t.starts_with('[') || t.starts_with('#') || t.starts_with(';') {
        return None;
    }
    t.split_once('=').map(|(k, _)| k.trim().to_ascii_lowercase())
}

fn section(l: &str) -> Option<String> {
    let t = l.trim();
    (t.starts_with('[') && t.ends_with(']')).then(|| t[1..t.len() - 1].trim().to_ascii_lowercase())
}

/// Installs made before the app kept a list of what it wrote: the exact lines it writes ("memory=12GB",
/// "vmIdleTimeout=-1", "instanceIdleTimeout=-1").
pub fn is_own_line(l: &str) -> bool {
    let n = norm(l);
    n == "vmidletimeout=-1"
        || n == "instanceidletimeout=-1"
        || n.strip_prefix("memory=").and_then(|v| v.strip_suffix("gb")).is_some_and(|v| !v.is_empty() && v.bytes().all(|b| b.is_ascii_digit()))
}

/// The list of lines the app wrote, with `line` added (a newer value of the same key replaces the older one).
pub fn record(list: &str, line: &str) -> String {
    let k = key(line);
    let mut v: Vec<&str> = list.lines().map(str::trim).filter(|l| !l.is_empty() && key(l) != k).collect();
    v.push(line.trim());
    v.join("\n") + "\n"
}

/// What the app knows about its own changes to .wslconfig. Since this marker exists the app writes
/// `wslconfig.touched` (in the app folder) every time merge_wslconfig / force_wsl_memory look at the file, even when
/// they write nothing, so uninstall can tell "the app wrote nothing" from "an older version wrote lines but kept no
/// list". The marker says which: "clean" = every line the app wrote is in wslconfig.added (or the file was never
/// changed); "legacy" = the PC was set up, or .wslconfig changed, by a version before the marker existed.
#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum Touched {
    /// no marker: nothing ran since the marker exists (never set up, or set up by an older version)
    No,
    Clean,
    Legacy,
}

/// Text of a new marker. `before`: the PC was already set up, or wslconfig.original / wslconfig.added exist, without
/// a marker (an older version may have written lines it did not record).
pub fn touched_marker(before: bool) -> &'static str {
    if before {
        "legacy\n"
    } else {
        "clean\n"
    }
}

pub fn parse_touched(marker: Option<&str>) -> Touched {
    match marker.map(|m| m.trim_start_matches('\u{feff}').trim()) {
        None => Touched::No,
        Some("clean") => Touched::Clean,
        Some(_) => Touched::Legacy, // unreadable or unknown: behave like an older install
    }
}

/// What uninstall does with .wslconfig.
#[derive(Debug, PartialEq, Eq)]
pub enum Undo {
    /// leave the file exactly as it is: the app never changed it
    Nothing,
    /// take out exactly the recorded lines (revert_recorded): no guessing
    Recorded,
    /// older install that may have written lines without a list: revert (recorded lines plus is_own_line guesses)
    Guess,
}

/// `has_backup`: wslconfig.original exists; `has_record`: wslconfig.added exists; `installed`: state.json exists.
/// The guess (is_own_line) is used only where an older version may really have written unrecorded lines: with a
/// "clean" marker but neither backup nor list the user's file was never changed (e.g. it already had memory,
/// vmIdleTimeout and instanceIdleTimeout), so it is left alone.
pub fn undo_plan(t: Touched, has_backup: bool, has_record: bool, installed: bool) -> Undo {
    match t {
        Touched::Clean if !has_backup && !has_record => Undo::Nothing,
        Touched::Clean => Undo::Recorded,
        Touched::No if !has_backup && !has_record && !installed => Undo::Nothing,
        Touched::No | Touched::Legacy => Undo::Guess,
    }
}

/// Like revert, but only the exact recorded lines are the app's (installs that kept the list from the start).
pub fn revert_recorded(current: &str, original: Option<&str>, written: &[String]) -> Option<String> {
    revert_inner(current, original, written, false)
}

/// The .wslconfig text to leave after uninstall, or None to delete the file (there was none before and nothing of the
/// user's is left). `original`: the user's file before the app first changed it (wslconfig.original), if there was one.
/// `written`: the lines the app wrote (None: an older install without that list). A key missing from the list (written
/// by a version before the list existed) is judged by is_own_line; a key in the list only by its exact line, so a value
/// the user changed later is never ours. Only lines the app wrote are touched: they go back to the user's original value of that key, or are removed. Anything the
/// user set or changed is kept. A [wsl2] / [general] heading the app added is removed when nothing is left under it.
pub fn revert(current: &str, original: Option<&str>, written: Option<&[String]>) -> Option<String> {
    revert_inner(current, original, written.unwrap_or(&[]), true)
}

fn revert_inner(current: &str, original: Option<&str>, w: &[String], guess: bool) -> Option<String> {
    let own = |l: &str| w.iter().any(|x| norm(x) == norm(l)) || (guess && is_own_line(l) && !w.iter().any(|x| key(x) == key(l)));
    let orig = original.map(|o| o.trim_start_matches('\u{feff}').replace("\r\n", "\n")).unwrap_or_default();
    // the user's original value of a key in a section
    let orig_line = |sec: &str, k: &str| {
        let mut s = String::new();
        orig.lines().find(|l| {
            if let Some(x) = section(l) {
                s = x;
            }
            s == sec && key(l).as_deref() == Some(k)
        })
    };
    let orig_has_section = |sec: &str| orig.lines().any(|l| section(l).as_deref() == Some(sec));
    let cur = current.trim_start_matches('\u{feff}').replace("\r\n", "\n");
    // pass 1: our lines back to the user's value, or out
    let mut out: Vec<String> = Vec::new();
    let mut sec = String::new();
    for l in cur.lines() {
        if let Some(x) = section(l) {
            sec = x;
        }
        if key(l).is_some() && own(l) {
            if let Some(o) = orig_line(&sec, &key(l).unwrap()) {
                out.push(o.to_string());
            }
            continue;
        }
        out.push(l.to_string());
    }
    // pass 2: headings the app added that have nothing left under them
    let mut res: Vec<String> = Vec::new();
    for (i, l) in out.iter().enumerate() {
        if let Some(x) = section(l) {
            let empty = out[i + 1..].iter().take_while(|n| section(n).is_none()).all(|n| n.trim().is_empty());
            if empty && (x == "wsl2" || x == "general") && !orig_has_section(&x) {
                while res.last().is_some_and(|p| p.trim().is_empty()) {
                    res.pop();
                }
                continue;
            }
        }
        res.push(l.clone());
    }
    let text = res.join("\n").trim().to_string();
    if original.is_none() && text.is_empty() {
        return None;
    }
    // nothing else changed: the user's file exactly as it was
    if original.is_some() && text == orig.trim() {
        return Some(original.unwrap().to_string());
    }
    Some(text + "\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn w(v: &[&str]) -> Vec<String> {
        v.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn file_the_app_created_is_deleted() {
        let cur = "[wsl2]\r\nmemory=12GB\r\nvmIdleTimeout=-1\r\n\r\n[general]\r\ninstanceIdleTimeout=-1\r\n";
        let rec = w(&["memory=12GB", "vmIdleTimeout=-1", "instanceIdleTimeout=-1"]);
        assert_eq!(revert(cur, None, Some(&rec)), None);
        assert_eq!(revert(cur, None, None), None); // older install without the list
    }

    #[test]
    fn values_the_user_added_or_changed_later_are_kept() {
        let cur = "[wsl2]\nmemory=16GB\nvmIdleTimeout=-1\nswap=0\n\n[general]\ninstanceIdleTimeout=-1\n";
        let rec = w(&["memory=12GB", "vmIdleTimeout=-1", "instanceIdleTimeout=-1"]);
        assert_eq!(revert(cur, None, Some(&rec)).unwrap(), "[wsl2]\nmemory=16GB\nswap=0\n");
    }

    #[test]
    fn original_file_comes_back_exactly() {
        let orig = "\u{feff}[wsl2]\r\nmemory=8GB\r\nprocessors=4\r\n";
        // force_wsl_memory replaced memory, merge_wslconfig added the idle settings
        let cur = "[wsl2]\r\nvmIdleTimeout=-1\r\nmemory=12GB\r\nprocessors=4\r\n\r\n[general]\r\ninstanceIdleTimeout=-1\r\n";
        let rec = w(&["vmIdleTimeout=-1", "instanceIdleTimeout=-1", "memory=12GB"]);
        assert_eq!(revert(cur, Some(orig), Some(&rec)).unwrap(), orig);
        assert_eq!(revert(cur, Some(orig), None).unwrap(), orig);
    }

    #[test]
    fn user_values_that_look_like_ours_are_not_removed() {
        // the user had these before the app ran: the app never wrote them, so they stay
        let orig = "[wsl2]\nmemory=12GB\nvmIdleTimeout=-1\n";
        let cur = "[wsl2]\nmemory=12GB\nvmIdleTimeout=-1\n\n[general]\ninstanceIdleTimeout=-1\n";
        assert_eq!(revert(cur, Some(orig), None).unwrap(), orig);
        assert_eq!(revert(cur, Some(orig), Some(&w(&["instanceIdleTimeout=-1"]))).unwrap(), orig);
        // a later user edit next to restored values is kept
        let cur = "[wsl2]\nmemory=12GB\nvmIdleTimeout=-1\nnetworkingMode=mirrored\n\n[general]\ninstanceIdleTimeout=-1\n";
        assert_eq!(revert(cur, Some(orig), None).unwrap(), "[wsl2]\nmemory=12GB\nvmIdleTimeout=-1\nnetworkingMode=mirrored\n");
    }

    #[test]
    fn existing_sections_and_comments_stay() {
        let orig = "# mine\n[general]\n";
        let cur = "# mine\n[general]\ninstanceIdleTimeout=-1\n\n[wsl2]\nmemory=12GB\nvmIdleTimeout=-1\n";
        assert_eq!(revert(cur, Some(orig), None).unwrap(), orig);
        assert_eq!(revert("# note\n[wsl2]\nmemory=12GB\n", None, None).unwrap(), "# note\n");
    }

    #[test]
    fn own_lines_and_record() {
        assert!(is_own_line("memory=12GB") && is_own_line(" Memory = 20gb ") && is_own_line("vmIdleTimeout=-1"));
        assert!(!is_own_line("memory=12") && !is_own_line("memory=GB") && !is_own_line("vmIdleTimeout=60000") && !is_own_line("swap=12GB"));
        let r = record("", "memory=12GB");
        let r = record(&r, "vmIdleTimeout=-1");
        let r = record(&r, "memory=14GB");
        assert_eq!(r, "vmIdleTimeout=-1\nmemory=14GB\n");
    }

    #[test]
    fn lines_from_before_the_list_existed_are_still_ours() {
        // an older version wrote the idle settings; after the update only memory was recorded
        let cur = "[wsl2]\nmemory=14GB\nvmIdleTimeout=-1\n\n[general]\ninstanceIdleTimeout=-1\n";
        assert_eq!(revert(cur, None, Some(&w(&["memory=14GB"]))), None);
        // but a recorded key the user changed later stays
        let cur = "[wsl2]\nmemory=16GB\nvmIdleTimeout=-1\n";
        assert_eq!(revert(cur, None, Some(&w(&["memory=14GB"]))).unwrap(), "[wsl2]\nmemory=16GB\n");
    }

    #[test]
    fn user_file_the_app_never_changed_is_left_alone() {
        // the user already had all three settings: merge_wslconfig wrote nothing, no backup, no list, only the marker
        assert_eq!(undo_plan(parse_touched(Some("clean\n")), false, false, true), Undo::Nothing);
        assert_eq!(undo_plan(parse_touched(Some("\u{feff}clean\r\n")), false, false, true), Undo::Nothing);
        // with a list (or a backup) only exact recorded lines go
        assert_eq!(undo_plan(Touched::Clean, false, true, true), Undo::Recorded);
        assert_eq!(undo_plan(Touched::Clean, true, false, true), Undo::Recorded);
        let cur = "[wsl2]\nmemory=12GB\nvmIdleTimeout=-1\n\n[general]\ninstanceIdleTimeout=-1\n";
        // the user's own vmIdleTimeout / instanceIdleTimeout are not guessed to be ours
        assert_eq!(revert_recorded(cur, None, &w(&["memory=12GB"])).unwrap(), "[wsl2]\nvmIdleTimeout=-1\n\n[general]\ninstanceIdleTimeout=-1\n");
        assert_eq!(revert_recorded(cur, None, &[]).unwrap().trim(), cur.trim());
        // the legacy guess would have deleted the whole file
        assert_eq!(revert(cur, None, Some(&w(&["memory=12GB"]))), None);
    }

    #[test]
    fn older_installs_still_get_their_lines_removed() {
        assert_eq!(touched_marker(false), "clean\n");
        assert_eq!(parse_touched(Some(touched_marker(true))), Touched::Legacy);
        assert_eq!(parse_touched(Some("???")), Touched::Legacy);
        assert_eq!(parse_touched(None), Touched::No);
        // set up by a version before the marker: guess as before
        assert_eq!(undo_plan(Touched::No, false, false, true), Undo::Guess);
        assert_eq!(undo_plan(Touched::No, false, true, false), Undo::Guess);
        assert_eq!(undo_plan(Touched::Legacy, false, false, true), Undo::Guess);
        // never set up and nothing of ours: nothing to do
        assert_eq!(undo_plan(Touched::No, false, false, false), Undo::Nothing);
    }
}
