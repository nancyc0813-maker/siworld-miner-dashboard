# Security model and review notes

## Reporting
Open a GitHub issue (no secrets in it) or contact the repository owner. Never post recovery words, passwords or wallet files anywhere.

## Desktop app (`desktop/`, v2)
- Windows: one elevated step (`wsl --install --no-distribution`, falling back to `dism /enable-feature` for WSL + VirtualMachinePlatform) run as a fixed inline script. Restart only when the user presses "Restart now"; setup resumes via one HKCU RunOnce entry. Ubuntu 24.04 is imported from releases.ubuntu.com (or cloud-images.ubuntu.com) after a SHA-256 check against Ubuntu's SHA256SUMS. A distro that already has the miner is reused (address and data kept). `.wslconfig` gets `memory=`, `vmIdleTimeout=-1`, `instanceIdleTimeout=-1` only where those keys are missing; the old file is backed up.
- Wallet: the official engine is loaded the same way siworld.io loads it (wallet.html over HTTPS → bundle SRI → `ENGINE_INTEGRITY` → engine, also checked against the SHA-256 in its file name) and runs in a Web Worker in the app. The app writes words, a random password, the encrypted `.swnvlt` and the public address to `%USERPROFILE%/SIWORLD 錢包備份` (not the OneDrive-synced Documents). Nothing is sent anywhere. Public builds never contain a preset address.
- Updates: the app compares its version with the latest GitHub release; the one-click update downloads the installer and checks it against that release's `SHA256SUMS` before running it.
- The app is not code-signed (Windows SmartScreen / macOS Gatekeeper will warn).

## What the installers do / never do
| | |
|---|---|
| Miner download | Only from `https://siworld.io/sivault.html` links (path restricted to `downloads/siworld-miner-*-linux-<arch>.tar.gz`), HTTPS only (`--proto =https --proto-redir =https`). The archive must match the published `.sha256`, the `SHA256SUMS` inside the archive and `BUILD.json`'s `binary_sha256`; any mismatch aborts before anything is installed. Optional pin: `SIWDASH_MINER_SHA256=<hex>`. The trust anchor is siworld.io over TLS (SIWORLD publishes no separate signature). |
| Dashboard source | Release installers are pinned to an exact commit; no self-update, no code is fetched or executed after install. |
| Privileges | Linux: no root (the script refuses root). Windows: the only elevated action is `wsl --install --no-distribution` run as a fixed inline command (not a script file on disk). Everything else, including the Ubuntu distro, runs as the normal user. Inside WSL, root is used only to create a Linux user, enable systemd in `/etc/wsl.conf` and install missing `python3/curl` packages. |
| Network exposure | Dashboard binds `127.0.0.1:8787`; the optional wallet page `127.0.0.1:8788`. No inbound ports are opened, no firewall rule is created. LAN access is opt-in (`lan.enabled`). |
| Never | disable or modify the firewall, Defender or UAC; add antivirus exclusions; send telemetry other than the anonymous problem reports of dashboard 1.1.4+ (`siwdash/report.py`: settings vs measured, error codes, CPU model; never addresses, wallets, files, paths or IP; can be switched off); read, create or handle seeds/keys/passwords; run `Invoke-Expression`/`iex` on downloaded text. |
| Windows changes | WSL2 feature; Ubuntu distro; `%LOCALAPPDATA%\SiworldDashboard`; Startup / sign-in keepalive; Desktop and Start Menu shortcuts "SIWORLD 礦機"; `.wslconfig` idle-timeout (and a memory limit **only if none exists**); a one-time RunOnce + scheduled task only while waiting for a reboot. A Defender exclusion for the miner executable is added **only** with `-AddDefenderExclusion`. `-Uninstall` removes them. |

## Wallet
The optional "Create wallet" runs the unmodified official web wallet (GPL-3.0). Its files are downloaded from siworld.io at install time and verified against the SRI hashes in the official page; they are served from a separate loopback origin with a CSP that forbids any outbound request (`connect-src 'self'`). The dashboard never reads wallet storage and only receives the public address. AI agents must never read or print seeds or wallet files (see `AGENTS.md`).

## Static checks run before release
`shellcheck` (no findings), PSScriptAnalyzer (no findings except intentional `Write-Host`), unit tests (Python + PowerShell logic tests incl. "no Defender/firewall/UAC changes, no iex, no plain-http, no uploads"), and a literal run of `AGENTS.md` in a fresh Ubuntu 24.04 root filesystem.
