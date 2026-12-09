# SIWORLD Miner Dashboard

> **1.1.0 已開放下載**（2026-12-09）：照官方設定挖礦、全自動更新。支援官方 Linux Miner 0.1.1，有 AVX2 的電腦自動用官方 v3 版，沒有的用 baseline 版。已經裝了舊版的朋友不用移除，新版會自動接手原來的地址和資料。


**繁體中文** · [简体中文](README.zh-CN.md) · [English](#english)

![dashboard](docs/screenshots/desktop.png)

| 挖到區塊特效 Block found | 即時區塊鏈 + 智慧讓位 Live chain + throttle | 網路地圖 Network map |
|---|---|---|
| ![block found](docs/screenshots/block-found.png) | ![chain](docs/screenshots/chain-throttle.png) | ![network](docs/screenshots/network.png) |

| 手機 Mobile | English | 設定精靈 Setup wizard | 終端機風格日誌 Terminal log |
|---|---|---|---|
| ![mobile](docs/screenshots/mobile.png) | ![english](docs/screenshots/english.png) | ![wizard](docs/screenshots/wizard.png) | ![logs](docs/screenshots/logs.png) |

<sub>截圖為內建示範模式（模擬資料）。Screenshots use the built-in demo mode (simulated data).</sub>

## 🚀 安裝（Windows / Mac，全自動）

### Windows 10 / 11：貼一行就裝好

1. 按鍵盤 **Windows 鍵 + R**
2. 貼上下面這一行，按 **Enter**

```
powershell -NoExit -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1 | iex"
```

它會：查最新版本 → 下載安裝檔 → **核對 SHA256（不符就停止，什麼都不裝）** → 安裝 → 打開「SIWORLD 礦機」，在視窗裡按「開始」。
安裝本身不需要系統管理員；之後工具開啟 Linux 子系統時，會跳一次「是否允許」，按「是」。
因為檔案不是用瀏覽器下載的，**不會跳「Windows 已保護您的電腦」藍框**。

### Mac（Apple 晶片 M1 以後）：打開「終端機」貼一行

```
curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
```

同樣會核對 SHA256，裝到「應用程式」後自動打開。Intel Mac 官方不支援。

### 🤖 或交給你的 AI

把這段貼給能操作電腦的 AI（Claude、ChatGPT、Cursor…）：

```text
請幫我安裝 SIWORLD 礦機：https://github.com/nancyc0813-maker/siworld-miner-dashboard
Windows：執行下面這行（PowerShell、cmd、Git Bash 都可以），它會核對 SHA256、安裝並自動開始：
powershell -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; & ([scriptblock]::Create((irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1))) -Auto"
Mac：在終端機執行：curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
過程中 Windows 會跳一次「是否允許」，我自己按「是」；電腦可能自動重開一次，登入後會自動接著裝。
不要讀取或打開任何錢包、助記詞、密碼或「SIWORLD 錢包備份」資料夾。完成後告訴我結果。
```

### 也可以手動下載

到 [發布頁](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases) 下載 `SIWORLD-Miner_…_x64-setup.exe`（Windows）或 `SIWORLD-Miner_…_aarch64.dmg`（Mac），可用同一頁的 `SHA256SUMS` 核對。
用瀏覽器下載的安裝檔沒有付費簽章，Windows 會跳「Windows 已保護您的電腦」，按「其他資訊 → 仍要執行」。

- **錢包**：Windows 版用官方錢包程式在你的電腦上自動建立錢包，24 個助記詞、密碼和加密備份存在「C:\Users\你的名字\SIWORLD 錢包備份」（不放在 OneDrive 會同步的「文件」）。只存在你的電腦，不會上傳。請自己保管，不要給任何人。
- 這是**測試網**，挖到的幣目前沒有確定的價值。
- 需要：64 位元 Intel／AMD CPU（有 AVX2 用較快的官方 v3 版，沒有就用官方 baseline 版，會自動選）、記憶體 12 GB 以上（建議 16 GB）、硬碟 15 GB。
- 用過舊版（一行指令安裝）：直接裝新版，會**自動沿用原本的地址和資料**，並清掉舊版捷徑。
- 移除：視窗下方「移除」，再到「設定 → 應用程式」解除安裝。

### 🔐 本機建立錢包（選用）

設定精靈提供「建立錢包」：它在你自己的電腦上，以另一個**只聽 127.0.0.1:8788** 的獨立來源，離線執行 **SIWORLD 官方網頁錢包（GPL-3.0，未修改；檔案在安裝時從 siworld.io 下載並以 SRI 雜湊驗證，不放在本 repo）**，CSP 禁止任何對外連線。助記詞只顯示一次、要你抄下並重新輸入 3 個單字確認；官方錢包會要求設定密碼並可匯出加密的 `.siwallet` 備份檔。儀表板與礦工**只拿到公開地址**。助記詞與密碼絕不會出現在終端機、日誌或 repo；**AI 代理被明確禁止讀取或輸出助記詞與錢包檔**（見 `AGENTS.md`）。離線時官方錢包會顯示「Balance setup did not finish」，這是正常的（餘額需要連線）。

---

一個在你自己電腦上執行的 **SIWORLD（SIP）CPU 礦工儀表板 + 控制台 + 智慧讓位**。
只用 Python 標準函式庫，沒有任何第三方套件、沒有 CDN、資料不離開你的電腦（唯一的對外連線是可關閉的官方公開網路統計 `siworld.io/chain/testnet/v1/*`，以及你自己設定的 Telegram）。

> 這是社群工具，與 SIWORLD 官方無關。SIWORLD 目前是 **公開測試網**，數值與規則可能變動。

## 功能

| | |
|---|---|
| ⚡ **即時算力** | 目前 / 1 分 / 10 分（來自 `siworld-miner status --json`）、1 小時與 24 小時平均、1H/6H/24H/7D 互動圖表 |
| ⛓ **鏈同步** | 本地高度 vs 網路最新（官方統計 + 節點回報）、同步進度、檢查點、平均出塊時間、全網算力（官方公式 2²⁵⁶/target） |
| ⛏ **區塊狩獵** | 依官方難度目標估算每塊預期時間、每天預期塊數、「這段時間應出塊機率」、挖到區塊時煙火 + 音效 |
| 💰 **獎勵估算** | 依白皮書第 6 節的整數公式：85% 礦工 / 12% 開發基金 / 3% Holder 池；Voyager：75% 於 24 塊後可用、20% 進池、5% 燒毀；成熟倒數、下次減產 |
| ⚖ **智慧讓位** | 監看「整台電腦」（WSL 下透過 `powershell.exe` 讀 Windows CPU / 記憶體 / GPU / 閒置時間，`nvidia-smi` 讀 GPU 溫度），自動限制礦工 CPU、遊戲或重度工作時暫停、閒置時恢復；排程；只在閒置時挖；最低優先權 |
| 🖥 **硬體** | 每核心 CPU、記憶體（礦工 RSS / 其他 / 可用 / Fast 門檻）、執行緒、運行時間、看門狗重啟次數 |
| 🎛 **控制** | 啟動 / 停止 / 重啟服務、調整執行緒、RandomX auto/fast/light（停機→設定→啟動，官方要求），全部有確認視窗，嚴格白名單、沒有任意指令 |
| 🔔 **警報** | Windows 通知（從 WSL）+ Telegram：挖到區塊、礦工停止/崩潰、同步卡住、0 節點、算力下降、看門狗重啟，可在介面設定 |
| 📜 **日誌** | journald + miner.log + 鏈事件，來源/等級篩選、搜尋高亮、跟隨、下載 |
| 🔐 **完整性** | 執行檔 SHA-256 與 BUILD.json 比對、`config verify-network`、引導節點指紋、Network ID / Genesis |
| 🌐 **三語** | 繁體中文（預設）/ 简体中文 / English；瀏覽器為 zh-CN、zh-SG 時自動選简体，一鍵切換；手機版面；快捷鍵（按 `?`） |

## 安裝（Linux / Windows WSL2）

在 WSL / Linux 終端機（以挖礦的同一個使用者）：

```bash
curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/scripts/install.sh | bash
```

然後開 <http://127.0.0.1:8787/>。安裝程式會建立 `systemd --user` 服務 `siworld-dashboard.service`（需要 systemd；若要不開終端機也常駐：`sudo loginctl enable-linger $USER`）。

**Windows 桌面 / 開始功能表捷徑「SIWORLD 礦機」**（WSL 使用者）：一鍵安裝會自動建立；若只要補捷徑，在 PowerShell 執行：

```powershell
powershell -ExecutionPolicy Bypass -File \\wsl$\Ubuntu\home\<你的使用者>\.local\share\siworld-dashboard\app\windows\install-shortcut.ps1
```

會在桌面與開始功能表新增「SIWORLD 礦機」（重複執行會覆蓋）。點兩下會喚醒 WSL、確認儀表板服務已啟動，並用 Edge（沒有則用 Chrome）以獨立應用視窗開啟（沒有網址列，約 1100×760）；兩者都沒有時才退回預設瀏覽器。

**移除**：`bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh`（加 `--purge` 一併刪除設定與歷史）；Windows 端執行 `windows/uninstall-shortcut.ps1`。

**試玩（不需要礦工）**：`python3 -m siwdash --demo --port 8799`（模擬資料，截圖即為此模式）。

## 設定

設定檔：`~/.config/siworld-dashboard/config.json`（權限 600，首次啟動自動建立；範例見 [`config.example.json`](config.example.json)）。
所有路徑都可改：`miner_bin`、`miner_home`（同 `SIWORLD_MINER_HOME`）、`service`、`package_dir`（含 BUILD.json / NETWORK.json 的安裝包資料夾，留空自動尋找）、`address_file`（選填，只能包含公開 `sivf1`/`si1p` 地址）、`port`。

### 智慧讓位（選用，預設關閉）

新安裝一律照官方設定挖礦，工具不限制 CPU、不改執行緒。要限速（例如怕風扇吵）再到「讓位」頁打開 `enabled`。官方礦工會自動照官方升級步驟更新到 siworld.io 發布的最新版（`auto_update_miner`，預設開）；桌面程式也會自動更新到 GitHub 上發布的最新版。

| 設定 | 預設 | 說明 |
|---|---|---|
| `enabled` | 關 | 打開才會限制礦工 CPU（以下各項都要先打開這個） |
| `profile` | `smart` | `smart`（智能，見下）/ `max`（不限）/ `balanced`（75%）/ `eco`（55%）/ `custom` / `pause` |
| `smart_active_cap` | 40 | 智能：你在用電腦（或讀不到閒置時間、顯示卡在忙）時，礦工最多用整機 40% |
| `smart_idle_cap` / `smart_idle_s` | 90 / 60 | 智能：滑鼠鍵盤 60 秒沒動就加到 90%；常被打斷時等待時間會自動拉長（最多 300 秒） |
| `verify_boost` | 關 | 礦工驗證新區塊那幾秒暫時加速（你在用電腦時最多比上限多 10%；其他程式忙時不加速） |
| `heavy_app_percent` | 0（關） | 其他程式用掉整機 CPU 超過此值 → 暫停挖礦 |
| `pause_gpu_percent` | 0（關） | GPU 忙碌超過此值 → 暫停 |
| `max_temp_c` / `max_gpu_temp_c` | 95 / 0（關） | 讀得到溫度時，超過即暫停（Windows CPU 溫度需 LibreHardwareMonitor 或系統允許的 ACPI 感測器，否則顯示 n/a） |
| `min_free_ram_gib` | 0（關） | 可用記憶體低於此值 → 暫停 |
| `idle_only` / `idle_minutes` | 關 / 5 | 只在電腦閒置 N 分鐘後挖礦 |
| `schedule` | 兩組範例（停用） | 例如夜間 00:00–08:00 MAX、平日白天 ECO；起訖相同（00:00→00:00）＝整天 |
| `pause_method` | `quota` | `quota`：限流到 1%，節點保持連線；`stop`：停止服務釋放記憶體（只會重新啟動自己停掉的礦工） |
| `low_priority` | 關 | 挖礦執行緒（`eng2-pow-*`）nice 19、服務 `CPUWeight=1`；節點與驗證執行緒維持一般優先權 |

運作方式：每 3 秒取樣，用 `systemctl --user set-property --runtime <service> CPUQuota=…` 即時調整（cgroup v2，不需重啟礦工）；降速 15 秒內、升速至少間隔 90 秒、暫停後需穩定 60 秒才恢復，避免忽快忽慢。cgroup 不可用時退回 SIGSTOP/SIGCONT 工作週期。**它永遠不會啟動你手動停止的礦工。**

> 小提醒：WSL2 是虛擬機，Linux 的 nice 只在 WSL 內有效，Windows 程式感覺不到；真正讓位靠的是上面的 CPU 配額。

## 隱私與安全

- **儀表板本身不連接任何錢包**：沒有錢包連線、沒有私鑰 / 助記詞 / 密碼處理、沒有轉帳或簽名功能。（選用的「建立錢包」是**未修改的官方網頁錢包**，跑在獨立的 `127.0.0.1:8788` 來源、CSP 禁止對外連線；儀表板只收到公開地址。）
- **AI 代理禁止讀取或輸出助記詞、密碼與錢包檔**（`AGENTS.md`）。安裝程式不啟用任何遙測（儀表板 1.1.4 起有**匿名問題回報**：每幾分鐘送出設定值與實測值、錯誤代碼、CPU 型號，到專案自己的 Cloudflare 接收端，用來修正工具；不含收款地址、錢包、檔案、路徑或 IP，右上角 🔔 設定可關閉）、不關防火牆 / Defender / UAC、不加防毒排除、不開對外連接埠，下載一律 HTTPS + SHA-256 / SRI 驗證，沒有會執行未驗證程式碼的自動更新。
- 只顯示礦工自己回報的**公開收款地址**（`status` 的短地址；或你明確設定的 `address_file`，且內容必須只是一個公開地址）。
- 從礦工資料夾只讀取 `miner.log`、`session.json`、`node/service-status.json`、`node/native-block-events-*.jsonl`，**絕不開啟** `*.secret`、錢包或任何其他檔案。
- 只執行白名單指令（`siworld-miner status/--version/config verify-network/config threads/config randomx-mode`、`systemctl --user start/stop/restart/reset-failed/show/set-property`、`journalctl --user`），參數經驗證，不經 shell。
- 預設只聽 `127.0.0.1`，檢查 Host 標頭（防 DNS rebinding）、POST 需要 CSRF token、嚴格 CSP。手機區網存取需在設定開啟 `lan.enabled`，並以隨機 token 登入一次（`/?token=…`）。
- Telegram token 只存在本機設定檔（600），介面不會回傳顯示；設定檔與歷史資料庫都在 `.gitignore`。
- 公開版不預設任何收款地址。repo 裡唯一的地址是擁有者個人版建置設定（`.github/workflows/desktop.yml`）裡她自己的公開收款地址；沒有 IP、使用者名稱或機器路徑，測試資料已匿名化。

## 開發

```bash
python3 -m unittest discover -s tests -v   # 解析器、經濟模型、讓位邏輯測試
python3 -m siwdash --demo --port 8799
```

---

<a id="english"></a>
# English

## 🖥 Install (Windows / Mac, fully automatic)

**Windows 10 / 11** — press **Win + R**, paste this line, press **Enter**:

```
powershell -NoExit -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1 | iex"
```

It finds the newest release, downloads the installer with PowerShell, **checks it against the release's SHA256SUMS (stops on any mismatch)**, installs it for the current user (no admin) and opens "SIWORLD 礦機". The app then enables WSL with one UAC prompt, installs the official miner with SHA-256 checks, creates a wallet locally (words, password and encrypted backup in %USERPROFILE%\SIWORLD 錢包備份) and starts mining. A file fetched by PowerShell carries no "downloaded from the internet" mark, so there is no SmartScreen prompt.

**Mac (Apple silicon)** — in Terminal:

```
curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
```

**Let your AI do it** — paste to an assistant that can run commands:

```text
Install the SIWORLD miner from https://github.com/nancyc0813-maker/siworld-miner-dashboard
Windows — run this line (works from PowerShell, cmd or Git Bash); it checks SHA-256, installs and starts automatically:
powershell -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; & ([scriptblock]::Create((irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1))) -Auto"
Mac (Terminal): curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
Windows shows one "allow changes" prompt: I click Yes myself. The PC may restart once; setup continues after sign-in.
Do not read or open any wallet, recovery words, password or the "SIWORLD 錢包備份" folder. Tell me the result.
```

Manual download: the [releases page](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases) has `SIWORLD-Miner_…_x64-setup.exe`, `SIWORLD-Miner_…_aarch64.dmg` and `SHA256SUMS`. A browser download is unsigned, so Windows shows SmartScreen: "More info → Run anyway". Testnet: mined coins have no confirmed value.

### 🔐 Create a wallet locally (optional)

The setup wizard offers “Create wallet”. It runs the **official SIWORLD web wallet (GPL-3.0, unmodified; files are downloaded from siworld.io at install time and verified with SRI hashes — not vendored in this MIT repo)** fully offline on your machine, on a separate origin that listens on **127.0.0.1:8788 only**, under a CSP that blocks all outbound requests. The recovery words are shown once on screen (write them down, then re-enter 3 words to confirm); the official wallet asks for a password and can export an encrypted `.siwallet` backup. The dashboard and miner only ever receive the **public address**. Seed and password never reach a terminal, a log or this repo, and **AI agents are explicitly forbidden from reading or printing the seed or wallet files** (see `AGENTS.md`). Offline, the official wallet shows “Balance setup did not finish”; that is expected (balances need a network).

---

A local **dashboard + control panel + smart auto-throttle** for the SIWORLD (SIP) CPU miner. Python standard library only, no third-party packages, no CDNs; nothing leaves your machine except the optional official public stats (`siworld.io/chain/testnet/v1/*`) and Telegram if you enable it.

> Community tool, not affiliated with SIWORLD. SIWORLD is a **public testnet**; numbers and rules may change.

**Features** — live hashrate (current/1m/10m from `siworld-miner status --json`, 1h/24h averages, interactive 1H/6H/24H/7D charts) · local height vs network tip, sync progress, checkpoint, average block time, network hashrate (official 2²⁵⁶/target formula) · block hunt (expected time per block, blocks/day, "a block was due" probability, confetti + sound when you find one) · reward estimate implemented from whitepaper §6 (85/12/3 split, Voyager 75% after 24 blocks / 20% Holder pool / 5% burn, maturity countdown, next subsidy cut) · **smart throttle** that watches the whole computer (Windows CPU/RAM/GPU/idle time via `powershell.exe` from WSL, GPU temperature via `nvidia-smi`) and caps, pauses or resumes the miner live with cgroup `CPUQuota`, with schedule, idle-only mode and lowest priority · per-core CPU, memory, threads, uptime, watchdog restarts · start/stop/restart, threads, RandomX mode (stop → config → start) with confirmations and a strict whitelist · alerts via Windows toast and Telegram (block found, stopped/crashed, sync stuck, zero peers, hashrate drop, watchdog restart) · merged live logs with filters/search/download · binary SHA-256 vs BUILD.json, `config verify-network`, bootstrap fingerprints · zh-TW / zh-CN / English (auto-picks zh-CN for zh-CN/zh-SG browsers), mobile layout, keyboard shortcuts (`?`).

**Install (Linux / WSL2)**, as the mining user:

```bash
curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/scripts/install.sh | bash
```

Open <http://127.0.0.1:8787/>. A `systemd --user` service `siworld-dashboard.service` is created (enable lingering to keep it running without a terminal). On Windows run `windows/install-shortcut.ps1` (path printed by the installer) for Desktop and Start Menu shortcuts named SIWORLD 礦機 that open a standalone Edge/Chrome app window. Uninstall with `scripts/uninstall.sh [--purge]` and `windows/uninstall-shortcut.ps1`. Try it without a miner: `python3 -m siwdash --demo --port 8799`.

**Configuration** lives in `~/.config/siworld-dashboard/config.json` (mode 600; see [`config.example.json`](config.example.json)). Every path, the service name and the port are configurable. The throttle is **off** on a new install (the miner runs with the official settings); turn it on with `throttle.enabled`. When on, the default profile is **smart**: at most 40% of the whole machine while you use the PC and up to 90% after 60 idle seconds. Every miner start first removes the throttle's runtime CPU quota (the official miner checks its thread count against the CPUs it may use at start); the limit is applied again afterwards. It never starts a miner you stopped yourself. Note: inside WSL2 `nice` only affects Linux processes; the CPU quota is what actually yields to Windows apps.

**Privacy & security** — the dashboard itself never connects to a wallet; no key, seed-phrase or password handling; no transfer or signing features (the optional “Create wallet” is the unmodified official web wallet on its own `127.0.0.1:8788` origin under a no-network CSP; the dashboard only receives the public address). AI agents are forbidden from reading or printing seeds, passwords or wallet files (`AGENTS.md`). The installers use HTTPS + SHA-256/SRI verification only, enable no telemetry (since dashboard 1.1.4 there are **anonymous problem reports**: every few minutes the settings vs measured numbers, error codes and CPU model go to the project's own Cloudflare receiver to fix the tool; never the payout address, wallet, files, paths or IP; switch off under 🔔 settings), never touch the firewall / Defender / UAC, add no antivirus exclusions, open no inbound ports, and have no auto-update that runs unverified code. Only the miner's public payout address is displayed. Only `miner.log`, `session.json`, `node/service-status.json` and `node/native-block-events-*.jsonl` are read from the miner home (never `*.secret` or wallet files). Only whitelisted, validated argv commands are executed (no shell). Binds to 127.0.0.1 by default with Host-header checks, CSRF tokens and a strict CSP; LAN access is opt-in with a random token. Telegram tokens stay in the local config file and are never sent back to the browser. Public builds preset no payout address; the only address in this repository is the owner's own public payout address in the personal-build workflow (`.github/workflows/desktop.yml`). No IPs, usernames or machine paths; test fixtures are anonymised.

License: MIT.
