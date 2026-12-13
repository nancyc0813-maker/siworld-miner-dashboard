# Why isn't this PC mining? (diagnosis codes)

The desktop app checks itself: tray icon → **這台電腦有在挖嗎？** (Is this PC mining?). It shows one of the codes below in plain language.
AI agents can use this table directly. Each row gives a code, its cause and the fix. Never ask the user for wallet words, passwords or keys. None of these fixes need them.

| Code | What it means | What happens / what to do |
| --- | --- | --- |
| `mining` | Caught up with the official chain and searching for blocks. | Nothing to do. |
| `syncing` | The miner is catching up with the official chain. Height `local / official` is shown. | Wait. Mining starts by itself once caught up. A first sync can take a while. |
| `no_peers` | The miner has **0 connections** to the official nodes. The official nodes admit a limited number of public miners, and they may be full right now. | Nothing to do: the miner retries by itself and starts once a slot frees. If this lasts for hours, it is the official network's capacity, not this PC. |
| `low_wsl_memory` | Linux (WSL) has less than ~10 GB. The official miner refuses to start below 10 GiB available (Light mode). Windows gives WSL only half the RAM by default. | Reopen the app. It raises `[wsl2] memory` in `%USERPROFILE%\.wslconfig` (it keeps a backup in the app folder) and restarts Linux once. If it is still low, restart Windows once. |
| `low_ram` | The PC has less than ~16 GB of RAM. | This PC cannot mine with the official miner. Use a PC with 16 GB or more. |
| `miner_stopped` | The miner service is not running. | The app restarts it automatically. Check again after a few minutes. |
| `miner_failure` | The official miner reports a failure (`production_failure` / `stall_alarm`). | The miner retries by itself. If it repeats, give the **diagnosis id** to the admin. |
| `no_wsl` | Linux (WSL) does not run. | Reopen the app; it repairs WSL. It restarts Windows at most once. If WSL still fails after that restart, the app explains how to turn on virtualization in the BIOS. |
| `not_installed` | Setup has not finished. | Open the app and let it finish (it continues by itself). |
| `unknown` | The miner status could not be read, for example during startup. | Wait 5–10 minutes and check again. Reopen the app if it stays like this. |

The dashboard overview shows the same codes as a banner while the PC is not mining (`not_mining` in `/api/snapshot`,
worked out by `siwdash/why.py`). For `miner_stopped` it also says who stopped it: `by: "user"` (Stop was pressed; a Start
button is shown), `by: "throttle"` (the dashboard's own safety pause, e.g. overheat; it resumes by itself) or `by: "restart"`
(a setting is being applied).

## Anonymous diagnosis reports

So the admin can help without asking for logs, the app sends one small report every 30 minutes to the pool server. It sends nothing else.

- Fields sent:
  - a random install id (not linked to any address or hardware)
  - the app version and Windows build
  - PC and Linux memory sizes
  - the miner's public status: phase, sync state, height, number of official connections, hash rate and failure code
- Never sent: the payout address, wallet files, recovery words, passwords, keys or anything the user typed. The app refuses to send a report that contains anything looking like an address, and so does the server.
- Turn it off on the same screen: uncheck **匿名回報診斷結果** (anonymous diagnosis reports).
- The screen shows the first 8 characters of the install id as the **診斷編號** (diagnosis id). Give it to the admin when asking for help.
