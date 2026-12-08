# AGENTS.md — instructions for AI coding/assistant agents

> **STOP — installs are paused (2026-12-08).** The old installers are withdrawn while a new desktop version is tested.
> Do not install anything from this repository now. Tell the human: "SIWORLD 矿机正在更新，暂停下载，等 @nancy_c813 通知新版。"


This file tells an AI agent (Claude, ChatGPT, Cursor, Codex, Gemini, …) how to install the **SIWORLD Miner
Dashboard + official SIWORLD miner** for a human. Follow it literally. When something is not covered, stop and ask the human.

Release assets: `https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/`
(`install.sh`, `SIWORLD-Setup.bat`, `SIWORLD-Setup.ps1`, `SHA256SUMS`).

## Fastest path for AI agents: the desktop app does everything (use this first)

The human gave you this repository link and wants SIWORLD mining set up. Do exactly this. Tell the human first, in one message:
*"I will install the SIWORLD miner app. Windows may show ONE administrator prompt — please click Yes yourself. The PC may restart once by
itself (30-second countdown); after you sign in, setup continues automatically. A wallet is created on your PC and its backup is saved in
your user folder → SIWORLD 錢包備份. I will not open it."*

**Windows 10/11** — run in PowerShell (no admin needed):
```powershell
$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=3072
$d=Join-Path $env:TEMP 'siworld-app'; New-Item -ItemType Directory -Force $d | Out-Null; Set-Location $d
$r=Invoke-RestMethod https://api.github.com/repos/nancyc0813-maker/siworld-miner-dashboard/releases/latest
$exe=$r.assets | Where-Object name -like '*_x64-setup.exe' | Select-Object -First 1
$sum=$r.assets | Where-Object name -eq 'SHA256SUMS'
Invoke-WebRequest $exe.browser_download_url -OutFile setup.exe -UseBasicParsing
Invoke-WebRequest $sum.browser_download_url -OutFile SHA256SUMS -UseBasicParsing
$want=((Get-Content SHA256SUMS) | Where-Object { $_ -match [regex]::Escape($exe.name) } | Select-Object -First 1).Split(' ')[0]
if ((Get-FileHash setup.exe -Algorithm SHA256).Hash -ne $want.ToUpper()) { throw 'SHA-256 mismatch: STOP, do not run it' }
Start-Process .\setup.exe -ArgumentList '/S' -Wait
Start-Process (Join-Path $env:LOCALAPPDATA ('SIWORLD ' + [char]0x7926 + [char]0x6A5F + '\SIWORLD-Miner.exe')) -ArgumentList '--auto'
```
`--auto` starts the whole setup without any button: PC check → official wallet engine creates a wallet → WSL (one UAC prompt for the human)
→ at most ONE restart (it never loops; if WSL still fails after that restart it stops and shows the exact fix, e.g. enable VT-x/SVM in BIOS)
→ Ubuntu 24.04 (SHA-256) → official miner from siworld.io (SHA-256 ×3) → mining starts and runs at every sign-in.
Progress and errors: the app window, and `%LOCALAPPDATA%\SIWORLD Miner\logs\app.log` (safe to read; it never contains words or passwords).
A PC that already has the miner (older installer) is reused: its payout address and data are kept.

**macOS (Apple silicon only)** — the official app is SIVault. In Terminal:
```bash
set -e; cd "$(mktemp -d)"
F=$(curl -fsSL https://siworld.io/sivault.html | grep -oE 'SIVault-[0-9A-Za-z._-]+-macOS-arm64\.zip' | head -1)
curl -fsSLO "https://siworld.io/downloads/$F" -O "https://siworld.io/downloads/$F.sha256"
[ "$(shasum -a 256 "$F" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$F.sha256")" ] || { echo 'SHA-256 mismatch: STOP'; exit 1; }
mkdir -p ~/Applications && ditto -x -k "$F" . && rm -rf ~/Applications/SIVault.app && mv SIVault.app ~/Applications/ && open ~/Applications/SIVault.app
```
Then the human creates the wallet inside SIVault and presses Start (you do not look at the words). Intel Macs are not supported.

Never: approve UAC for the human, disable Defender/firewall, open or read the `SIWORLD 錢包備份` folder, or preset someone else's address.
The manual steps below are only for Linux, or when the human explicitly asks for them.

## 0. HARD SAFETY RULES (never break these)

1. **Wallet and seed are off limits.** NEVER read, open, print, copy, summarize, screenshot or transmit recovery words (seed phrase),
   private keys, passwords, `*.siwallet` backup files, `wallet/` folders, `*.secret` files, browser wallet storage (IndexedDB) or the
   official wallet's screens. NEVER generate keys/wallets yourself, never type or paste a seed or password for the human, never store them.
   If the human needs a new wallet, tell them to click **“Create wallet”** in the dashboard setup wizard (it runs the official wallet offline,
   in their browser) and complete it **themselves**; you wait and do not look at the screen contents or the files.
2. **Only the public payout address** (`sivf1…`, 2042 characters, lowercase base32) may ever be handled by you, and only if the human gives it
   to you. If the text you are given contains spaces or words (looks like recovery words), **stop, do not use it, tell the human to delete it**.
3. **No money movement.** No transfers, signing, wallet connect, token approvals.
4. **Do not weaken the machine's security.** Do not disable or modify the firewall, Windows Defender/antivirus, UAC, SELinux/AppArmor; no
   antivirus exclusions; no inbound ports; no remote access tools.
5. **Ask the human first** before anything that needs administrator/root, a reboot, installing system packages, or WSL/virtualization changes.
   Do not run `sudo`/elevated commands on your own initiative.
6. **Only official sources.** The miner comes only from `https://siworld.io/sivault.html` downloads, with SHA-256 verification. If a hash
   mismatches: **abort, do not install, tell the human**. Never use a mirror, a different URL, or `--no-check-certificate`/`-k`.
7. Never change an already-working miner configuration, never delete miner data, never uninstall other software.
8. Do not send telemetry, do not post the address or logs anywhere unless the human explicitly asks.
9. The dashboard must stay on `127.0.0.1`. Do not enable `lan.enabled`, do not forward ports.

## 1. Detect the platform

| Result | Path |
|---|---|
| `uname -s` = `Linux`, `uname -m` = `x86_64` or `aarch64` | **Linux** (section 2) |
| Inside WSL (`grep -qi microsoft /proc/version`) | **Linux in WSL** (section 2; the Windows side is already handled by section 3) |
| Windows 10 2004+/11, 64-bit | **Windows** (section 3) |
| macOS or anything else | **Unsupported** by the official CPU miner build. Tell the human; do not improvise. |

Requirements: x86-64-v3 (AVX2) CPU on x86_64, ≥ 12 GiB RAM for Fast mode (≥ 10 GiB Light), ~15 GiB disk. The installers check this and warn.

## 2. Linux (and WSL2 Ubuntu)

Prerequisites (check, do not install silently): a **non-root** user, `python3` ≥ 3.8, `curl`, `tar`, `sha256sum`.

```bash
id -u                      # must NOT be 0
python3 --version          # >= 3.8
command -v curl tar sha256sum
systemctl --user show-environment >/dev/null && echo systemd-user-ok   # recommended; installer warns if missing
```
If something is missing, tell the human what and how (e.g. `sudo apt install python3 curl`) and **ask** before running it.

Download the installer **and verify it** (pinned release build), then dry-run, then install:

```bash
cd "$(mktemp -d)"
BASE=https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download
curl -fsSL --proto '=https' -O "$BASE/install.sh" -O "$BASE/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS            # must print: install.sh: OK   (otherwise STOP)
SIWDASH_CHECK=1 bash install.sh                      # dry run: checks only, changes nothing
bash install.sh                                      # real install (no sudo)
```
The installer downloads the official miner for the CPU architecture from siworld.io, verifies the published SHA-256 three ways (archive `.sha256`,
`SHA256SUMS` inside, `BUILD.json`), runs `siworld-miner config verify-network`, installs `~/.local/bin/siworld-miner`, the systemd `--user` units and the
dashboard, and **does not start or configure the miner**. It prints `dashboard healthy: …/healthz -> 200` on success.

**Ask the human for their payout address.** Say exactly: *“Please paste your own public SIWORLD receiving address (it starts with `sivf1`). If you do not have a
wallet yet, say so — you will create one yourself in the dashboard; I will not see or touch it. Never paste recovery words here.”*
- If they paste an address: validate it with `printf '%s' "$ADDR" | grep -Eq '^sivf1[a-z2-7]{2037}$'` (length must be 2042). If it fails, ask again.
- Then configure with the installer (idempotent; refuses if the miner is already configured) — **ECO profile, the default**:
  ```bash
  SIWDASH_PRESET_ADDRESS="$ADDR" SIWDASH_PROFILE=eco SIWDASH_AUTOSTART=1 bash install.sh
  ```
  (`SIWDASH_AUTOSTART=1` enables the miner service at boot and starts it. Omit it if the human wants to press Start in the dashboard themselves.)
- If they have no wallet: open `http://127.0.0.1:8787/` for them (or tell them to), the setup wizard appears → **Create wallet**. They write the words on
  paper and set a backup password themselves, then paste the resulting public address into the wizard and press **Start**. You do nothing else.

Verify (read-only):
```bash
curl -fsS http://127.0.0.1:8787/healthz                 # HTTP 200, small JSON
~/.local/bin/siworld-miner status --json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["phase"], d.get("running"), d.get("hashrate"))'
systemctl --user is-active siworld-dashboard siworld-miner
ss -ltn | grep -E ':8787|:8788'                          # must show 127.0.0.1 only
```
Expected after start: `phase` becomes `syncing`/`mining` within a few minutes and the dashboard shows hashrate. Report the dashboard URL and the status to the human.
Do **not** print `config`/`status` output beyond these fields.

Manual miner SHA-256 re-check (optional, read-only): `sha256sum ~/.local/bin/siworld-miner` must equal `binary_sha256` in the archive's `BUILD.json`
(printed by the installer).

Uninstall (ask first): `bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh` (dashboard only). To also remove the miner program:
`systemctl --user disable --now siworld-miner.service; rm -f ~/.config/systemd/user/siworld-miner.service ~/.local/bin/siworld-miner`.
Never delete the miner data directory or any wallet folder.

## 3. Windows 10/11 (WSL2)

Do all of this **with the human watching**; step 3 and 5 need their consent.
1. Download `SIWORLD-Setup.bat` and `SHA256SUMS` from the release URL above into the Downloads folder and verify:
   `certutil -hashfile SIWORLD-Setup.bat SHA256` must equal the line for `SIWORLD-Setup.bat` in `SHA256SUMS` (otherwise STOP).
2. Dry run (changes nothing, no admin): `SIWORLD-Setup.bat -Check`. Read the PLAN to the human.
3. Tell the human: *“The installer will enable WSL2 (Windows asks for administrator permission once, a restart may be needed — it resumes by itself after sign-in), install
   Ubuntu, download the official miner from siworld.io and verify its SHA-256. It is unsigned, so SmartScreen may say ‘unknown publisher’ — choose More info → Run anyway only if the checksum matched.”*
   Get a clear yes, then ask them to double-click `SIWORLD-Setup.bat` (or run it for them if they asked you to). **Do not click UAC prompts for them. Do not restart the PC without asking.**
4. Address / wallet: same rules as Linux section 2. With a pasted address the human runs
   `SIWORLD-Setup.bat -PresetAddress <sivf1…> -AutoStart` (ECO is the default profile); otherwise the wizard opens in the browser at `http://127.0.0.1:8787/`.
5. Verify: `curl.exe -fsS http://127.0.0.1:8787/healthz` returns 200; the dashboard shows the miner running.
6. Uninstall: `SIWORLD-Setup.bat -Uninstall` (add `-RemoveMiner` to also remove the miner program). WSL/Ubuntu and all wallet/miner data are left untouched.

## 4. What to report to the human
The dashboard URL, whether `/healthz` is 200, miner phase/hashrate, which profile (ECO), the verified miner SHA-256, and what was changed on disk. Nothing else — never the address-file or wallet contents.

## 5. If something fails
Read the installer's last lines, then `journalctl --user -u siworld-dashboard -n 50` / `-u siworld-miner -n 50`. Do not “fix” by weakening security, running as root, or using
unofficial downloads. Explain the failure to the human and ask how to proceed.
