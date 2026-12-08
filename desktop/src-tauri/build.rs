// The Windows installer embeds the dashboard (payload/dashboard.tar.gz) and installs it inside WSL.
// Re-pack it on every build where the dashboard sources changed, so an installer can never ship an
// older dashboard than the source it was built from (that happened once: 2.0.0 shipped the old throttle).
use std::{path::Path, process::Command};

fn main() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    for d in ["siwdash", "scripts", "config.example.json", "windows/siworld-dashboard.ico", "LICENSE", "README.md", "desktop/build-payload.sh"] {
        println!("cargo:rerun-if-changed={}", root.join(d).display());
    }
    let payload = Path::new(env!("CARGO_MANIFEST_DIR")).join("payload/dashboard.tar.gz");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        // BASH lets a Windows host pick Git Bash instead of System32\\bash.exe (WSL)
        println!("cargo:rerun-if-env-changed=BASH");
        let bash = std::env::var("BASH").unwrap_or_else(|_| "bash".into());
        let st = Command::new(bash).arg(root.join("desktop/build-payload.sh")).status()
            .expect("bash is needed to pack the dashboard payload (desktop/build-payload.sh)");
        assert!(st.success(), "desktop/build-payload.sh failed");
        let len = std::fs::metadata(&payload).map(|m| m.len()).unwrap_or(0);
        assert!(len > 10_000, "dashboard payload is missing or empty ({len} bytes)");
    } else if !payload.exists() {
        // macOS/Linux builds do not install the dashboard; an empty placeholder keeps include_bytes! happy
        std::fs::create_dir_all(payload.parent().unwrap()).unwrap();
        std::fs::write(&payload, b"").unwrap();
    }
    tauri_build::build()
}
