# SIWORLD Miner Dashboard

> ## ⏸ 暫停下載｜更新中
> 舊版安裝程式問題較多，**已暫停下載**。新版（Windows / Mac 桌面版，全自動安裝、自動建錢包）正在測試，完成後會在這裡和 X [@nancy_c813](https://x.com/nancy_c813) 通知，請先不要安裝。
> 已經裝了舊版的朋友：不用移除，新版會自動接手原來的地址和資料。
>
> **Downloads paused / 暂停下载**：the old installer is withdrawn while a new desktop version is being tested. Please do not install for now.


**繁體中文** · [简体中文](README.zh-CN.md) · [English](#english)

![dashboard](docs/screenshots/desktop.png)

| 挖到區塊特效 Block found | 即時區塊鏈 + 智慧讓位 Live chain + throttle | 網路地圖 Network map |
|---|---|---|
| ![block found](docs/screenshots/block-found.png) | ![chain](docs/screenshots/chain-throttle.png) | ![network](docs/screenshots/network.png) |

| 手機 Mobile | English | 設定精靈 Setup wizard | 終端機風格日誌 Terminal log |
|---|---|---|---|
| ![mobile](docs/screenshots/mobile.png) | ![english](docs/screenshots/english.png) | ![wizard](docs/screenshots/wizard.png) | ![logs](docs/screenshots/logs.png) |

<sub>截圖為內建示範模式（模擬資料）。Screenshots use the built-in demo mode (simulated data).</sub>

## 🚀 下載桌面版（Windows / Mac，全自動）

**[⬇ 下載最新版](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest)**

| 電腦 | 下載這個檔案 | 之後 |
|---|---|---|
| **Windows 10 / 11** | `SIWORLD-Miner_…_x64-setup.exe` | 點兩下安裝 → 打開「SIWORLD 礦機」→ 按「開始」。其餘全自動：開啟 Linux 子系統（按一次「是」，有時要重開機一次，重開後自動接著裝）→ 安裝 Ubuntu → 從 siworld.io 下載官方礦工並核對 SHA-256 → **自動建立錢包** → 開始挖礦，開機自動挖。 |
| **Mac（Apple 晶片 M1 以後）** | `SIWORLD-Miner_…_aarch64.dmg` | 工具自動下載並打開官方 SIVault（核對 SHA-256），在 SIVault 裡建立錢包、開始挖礦。Intel Mac 官方不支援。 |

- **錢包**：Windows 版用官方錢包程式在你的電腦上自動建立錢包，24 個助記詞、密碼和加密備份存在「C:\Users\你的名字\SIWORLD 錢包備份」（不放在 OneDrive 會同步的「文件」）。只存在你的電腦，不會上傳。請自己保管，不要給任何人。
- 這是**測試網**，挖到的幣目前沒有確定的價值。
- 需要：AVX2 CPU（約 2015 年以後）、記憶體 12 GB 以上（建議 16 GB）、硬碟 15 GB。
- Windows 跳出「Windows 已保護您的電腦」：程式沒有付費的程式碼簽章，按「其他資訊 → 仍要執行」。
- 用過舊版（一行指令安裝）：直接裝新版，會**自動沿用原本的地址和資料**，並清掉舊版捷徑。
- 移除：視窗下方「移除」，再到「設定 → 應用程式」解除安裝。

## 🚀 進階：命令列安裝（舊方式）

**Windows 10 / 11**（需要 AVX2 CPU、建議 ≥ 16 GB 記憶體）

### 方法 1（建議）：貼一行就安裝，不用下載檔案、不會被 SmartScreen 擋

1. 複製下面這一行。
2. 按鍵盤 **Windows 鍵 + R**，貼上，按 **Enter**。
3. 出現 UAC（系統管理員）提示時按「是」。如果要求重新開機，請自己重開，登入後會自動繼續。

```
powershell -NoExit -NoP -EP Bypass -c "[Net.ServicePointManager]::SecurityProtocol=3072;irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1|iex"
```

也可以打開 PowerShell 貼上：`irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1 | iex`

它會先核對 SHA256SUMS 才執行；下載 Ubuntu 時會顯示進度，優先直接下載（不經過 Microsoft Store），卡住會自動改用 Ubuntu 官方映像檔。視窗會一直開著，方便看結果。

### 方法 2（備用）：下載 .bat 雙擊

1. 下載 [`SIWORLD-Setup.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Setup.bat)（與 [`SHA256SUMS`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS)），可用 `certutil -hashfile SIWORLD-Setup.bat SHA256` 對照。
2. 雙擊執行。被 SmartScreen 擋住時按「其他資訊 → 仍要執行」（沒有程式碼簽章，屬正常）。
3. 只想先檢查、不更動：`SIWORLD-Setup.bat -Check`。

**安裝流程**：檢查電腦 → 啟用 WSL2（**只有這一步需要系統管理員權限**，可能需要重開機，安裝程式**不會自行重開機**）→ 安裝 Ubuntu 24.04 → 在 Ubuntu 內從 **siworld.io 官方網站** 下載礦工並驗證 **SHA-256（不符就中止）** → 安裝儀表板與服務 → 桌面與開始功能表「SIWORLD 礦機」（獨立視窗）→ 自動開啟。第一次開啟會出現**設定精靈**：貼上**你自己的** `sivf1…` 收款地址 → 選方案（預設 **ECO**）→ 開始挖礦。

**解除安裝**：下載 [`SIWORLD-Uninstall.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Uninstall.bat) 雙擊。會停止服務、移除礦工與儀表板、捷徑、開機項目與安裝程式加的 `.wslconfig` 設定；**錢包檔案預設保留**（要刪除需加 `-RemoveWallet`），Ubuntu 預設保留（要刪除：在命令提示字元執行 `SIWORLD-Uninstall.bat -RemoveUbuntu`；如果 Ubuntu 裡還有錢包檔案，會拒絕刪除並提醒你先備份）。

安裝紀錄：`%USERPROFILE%\SIWORLD-install.log`。出錯時視窗會停住，不會一閃而過。

若 Microsoft Defender 把官方礦工當成「挖礦程式 / PUA」而擋住，可再執行一次並加上 `-AddDefenderExclusion`（會多一次 UAC，只把 WSL 裡的 siworld-miner 可執行檔加入排除，不會關防護、也不會排除整個資料夾）。預設不會改 Defender。

**Linux**（一行指令，不需要 root；固定版本的發行檔）：

```bash
curl -fsSL https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh | bash
```
想先驗證：`curl -fsSLO https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh -O https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS && sha256sum --ignore-missing -c SHA256SUMS && bash install.sh`。

**macOS：** 官方命令列礦工目前只有 Linux（x86_64 / aarch64）；Apple Silicon 的官方挖礦方式是 [SIVault](https://siworld.io/sivault.html)。本儀表板的 macOS 一鍵安裝會在後續版本提供。

**安裝程式會變更什麼**：Windows 端——啟用 WSL2 功能（需管理員，一次）、在 `%LOCALAPPDATA%\SiworldDashboard` 放置啟動程式與圖示、桌面與開始功能表的「SIWORLD 礦機」捷徑、啟動資料夾與登入工作的 WSL keepalive，（若你**沒有** `.wslconfig`）建立記憶體上限並關閉 WSL 閒置自動關機；若已有 `.wslconfig` 只補上閒置設定、不改你的其他值。只有在你加上 `-AddDefenderExclusion` 時，才會為礦工可執行檔新增一條 Defender 排除。Linux/WSL 端——`~/.local/bin/siworld-miner`、`~/.local/share/siworld-dashboard/`、`~/.config/siworld-dashboard/`、兩個 `systemd --user` 服務。**不會**：關閉或修改防火牆 / UAC、開放對外連接埠、上傳任何資料、讀取或建立你的錢包（儀表板只聽 `127.0.0.1`）。預設也不會改 Defender；只有你主動加上 `-AddDefenderExclusion` 時，才會為礦工可執行檔新增一條排除。

**移除**：Windows：`SIWORLD-Setup.bat -Uninstall`（再加 `-RemoveMiner` 一併移除礦工程式；礦工資料與錢包檔永遠不會被刪）。Linux：`bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh`。

### 🤖 讓你的 AI 幫你安裝

把下面這段貼給你的 AI 助理（能操作電腦的 Claude / ChatGPT / Cursor / Codex…），它會照 [`AGENTS.md`](AGENTS.md) 全自動安裝：

```text
請幫我安裝 SIWORLD 礦機：https://github.com/nancyc0813-maker/siworld-miner-dashboard
請照 repo 根目錄 AGENTS.md 最上面「Fastest path for AI agents」逐字執行，全部自動完成。
跳出管理員確認時我自己按「是」；電腦可能自動重開一次，登入後會自動接著裝。
錢包由工具在我電腦上自動建立，你不要打開備份資料夾。完成後告訴我結果。
```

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

### 智慧讓位（預設 ECO）

| 設定 | 預設 | 說明 |
|---|---|---|
| `profile` | `eco` | `max`（不限）/ `balanced`（整機 75%）/ `eco`（整機 55%）/ `custom` / `pause` |
| `heavy_app_percent` | 40 | 其他程式用掉整機 CPU 超過此值 → 暫停挖礦 |
| `pause_gpu_percent` | 50 | GPU 忙碌（遊戲、算圖）→ 暫停 |
| `max_temp_c` / `max_gpu_temp_c` | 85 / 83 | 讀得到溫度時，超過即暫停（Windows CPU 溫度需 LibreHardwareMonitor 或系統允許的 ACPI 感測器，否則顯示 n/a） |
| `min_free_ram_gib` | 2 | 可用記憶體不足 → 暫停 |
| `idle_only` / `idle_minutes` | 關 / 5 | 只在電腦閒置 N 分鐘後挖礦 |
| `schedule` | 兩組範例（停用） | 例如夜間 00:00–08:00 MAX、平日白天 ECO |
| `pause_method` | `quota` | `quota`：限流到 1%，節點保持連線；`stop`：停止服務釋放記憶體（只會重新啟動自己停掉的礦工） |
| `low_priority` | 開 | 所有礦工執行緒 nice 19、`CPUWeight=1`，並寫入 drop-in 讓之後每次啟動都是最低優先權 |

運作方式：每 3 秒取樣，用 `systemctl --user set-property --runtime <service> CPUQuota=…` 即時調整（cgroup v2，不需重啟礦工）；降速 15 秒內、升速至少間隔 90 秒、暫停後需穩定 60 秒才恢復，避免忽快忽慢。cgroup 不可用時退回 SIGSTOP/SIGCONT 工作週期。**它永遠不會啟動你手動停止的礦工。**

> 小提醒：WSL2 是虛擬機，Linux 的 nice 只在 WSL 內有效，Windows 程式感覺不到；真正讓位靠的是上面的 CPU 配額。

## 隱私與安全

- **儀表板本身不連接任何錢包**：沒有錢包連線、沒有私鑰 / 助記詞 / 密碼處理、沒有轉帳或簽名功能。（選用的「建立錢包」是**未修改的官方網頁錢包**，跑在獨立的 `127.0.0.1:8788` 來源、CSP 禁止對外連線；儀表板只收到公開地址。）
- **AI 代理禁止讀取或輸出助記詞、密碼與錢包檔**（`AGENTS.md`）。安裝程式不啟用任何遙測、不關防火牆 / Defender / UAC、不加防毒排除、不開對外連接埠，下載一律 HTTPS + SHA-256 / SRI 驗證，沒有會執行未驗證程式碼的自動更新。
- 只顯示礦工自己回報的**公開收款地址**（`status` 的短地址；或你明確設定的 `address_file`，且內容必須只是一個公開地址）。
- 從礦工資料夾只讀取 `miner.log`、`session.json`、`node/service-status.json`、`node/native-block-events-*.jsonl`，**絕不開啟** `*.secret`、錢包或任何其他檔案。
- 只執行白名單指令（`siworld-miner status/--version/config verify-network/config threads/config randomx-mode`、`systemctl --user start/stop/restart/reset-failed/show/set-property`、`journalctl --user`），參數經驗證，不經 shell。
- 預設只聽 `127.0.0.1`，檢查 Host 標頭（防 DNS rebinding）、POST 需要 CSRF token、嚴格 CSP。手機區網存取需在設定開啟 `lan.enabled`，並以隨機 token 登入一次（`/?token=…`）。
- Telegram token 只存在本機設定檔（600），介面不會回傳顯示；設定檔與歷史資料庫都在 `.gitignore`。
- 這個 repo 不含任何人的地址、IP、使用者名稱或機器路徑；測試資料已匿名化。

## 開發

```bash
python3 -m unittest discover -s tests -v   # 解析器、經濟模型、讓位邏輯測試
python3 -m siwdash --demo --port 8799
```

---

<a id="english"></a>
# English

## 🖥 Desktop app (Windows / Mac, fully automatic)

**[⬇ Download the latest release](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest)** — Windows: `SIWORLD-Miner_…_x64-setup.exe` (install, open, press Start: it enables WSL with one UAC prompt and at most one restart, imports Ubuntu 24.04, installs the official miner with SHA-256 checks, creates a wallet locally with the official wallet engine — words, password and encrypted backup saved in %USERPROFILE%\SIWORLD 錢包備份 (not OneDrive-synced Documents) — and starts mining at every sign-in). Mac (Apple silicon): `SIWORLD-Miner_…_aarch64.dmg` installs and opens the official SIVault after checking its SHA-256. Testnet: mined coins have no confirmed value.

## 🚀 Command-line install (advanced)

**Windows 10 / 11** (AVX2 CPU required, ≥ 16 GB RAM recommended)

**Method 1 (recommended): one line, no file download, no SmartScreen prompt**

1. Copy the line below.
2. Press **Windows key + R**, paste, press **Enter**.
3. Click **Yes** on the UAC prompt. If a restart is requested, restart yourself; setup resumes after you sign in.

```
powershell -NoExit -NoP -EP Bypass -c "[Net.ServicePointManager]::SecurityProtocol=3072;irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1|iex"
```

Or in a PowerShell window: `irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1 | iex`

It verifies SHA256SUMS before running anything. The Ubuntu download shows progress, uses the direct web download first (not the Microsoft Store) and falls back to the official ubuntu.com image if it stalls.

**Method 2 (backup): download the .bat and double-click it** — [`SIWORLD-Setup.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Setup.bat) + [`SHA256SUMS`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS). SmartScreen: “More info → Run anyway” (unsigned). Dry run: `SIWORLD-Setup.bat -Check`.

**Uninstall**: [`SIWORLD-Uninstall.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Uninstall.bat). Stops the services, removes the miner, dashboard, shortcuts, startup entries and the `.wslconfig` lines the installer added. Wallet files are kept unless `-RemoveWallet`; the Ubuntu distro is kept unless you run `SIWORLD-Uninstall.bat -RemoveUbuntu` from a command prompt (it refuses while wallet-like files are still inside, until you back them up and add `-RemoveWallet`).

If Microsoft Defender flags the official miner as a PUA / coin miner, re-run with `-AddDefenderExclusion` (one extra UAC prompt; adds an exclusion for the siworld-miner executable inside WSL only). Off by default; Defender is otherwise left alone.

**Linux** (one line, no root, pinned release build):

```bash
curl -fsSL https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh | bash
```
To verify first: `curl -fsSLO https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh -O https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS && sha256sum --ignore-missing -c SHA256SUMS && bash install.sh`.

**macOS:** the official command-line miner is Linux-only (x86_64 / aarch64). On Apple Silicon, official mining is via [SIVault](https://siworld.io/sivault.html). A one-click macOS installer for this dashboard will follow in a later release.

**What the installer changes** — Windows: enables the WSL2 feature (admin, once), files under `%LOCALAPPDATA%\SiworldDashboard`, Desktop and Start Menu shortcuts named SIWORLD 礦機, a Startup-folder / sign-in keepalive for WSL, and `.wslconfig` entries that disable WSL idle shutdown (a memory limit is written only if you have **no** `.wslconfig`). A Defender exclusion is added only if you pass `-AddDefenderExclusion`, and only for the miner executable. Linux/WSL: `~/.local/bin/siworld-miner`, `~/.local/share/siworld-dashboard/`, `~/.config/siworld-dashboard/`, two `systemd --user` services. It does **not**: touch the firewall / UAC, open inbound ports, upload anything, or read/create your wallet (the dashboard listens on `127.0.0.1` only). Defender is left alone unless you pass `-AddDefenderExclusion` (miner executable only).

**Uninstall** — Windows: `SIWORLD-Setup.bat -Uninstall` (add `-RemoveMiner` to also remove the miner program; miner data and wallet files are never deleted). Linux: `bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh`.

### 🤖 Let your AI install it

Paste this to your AI assistant (Claude / ChatGPT / Cursor / Codex …); it follows the fixed steps in [`AGENTS.md`](AGENTS.md):

```text
Please install the SIWORLD miner: https://github.com/nancyc0813-maker/siworld-miner-dashboard
Follow "Fastest path for AI agents" at the top of AGENTS.md exactly and do everything automatically.
I will click Yes on the administrator prompt myself; the PC may restart once and setup continues after I sign in.
The app creates my wallet on my PC; do not open the backup folder. Tell me the result when done.
```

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

**Configuration** lives in `~/.config/siworld-dashboard/config.json` (mode 600; see [`config.example.json`](config.example.json)). Every path, the service name and the port are configurable. Throttle defaults to **ECO** (miner capped so the whole machine stays ≤ ~55%, pause when other apps use ≥ 40% CPU, GPU ≥ 50%, free RAM < 2 GiB or temperatures exceed limits). Changes are applied with `systemctl --user set-property --runtime … CPUQuota=` (no miner restart), with hysteresis (down within 15 s, up at most every 90 s, 60 s stable before resuming). It never starts a miner you stopped yourself. Note: inside WSL2 `nice` only affects Linux processes; the CPU quota is what actually yields to Windows apps.

**Privacy & security** — the dashboard itself never connects to a wallet; no key, seed-phrase or password handling; no transfer or signing features (the optional “Create wallet” is the unmodified official web wallet on its own `127.0.0.1:8788` origin under a no-network CSP; the dashboard only receives the public address). AI agents are forbidden from reading or printing seeds, passwords or wallet files (`AGENTS.md`). The installers use HTTPS + SHA-256/SRI verification only, enable no telemetry, never touch the firewall / Defender / UAC, add no antivirus exclusions, open no inbound ports, and have no auto-update that runs unverified code. Only the miner's public payout address is displayed. Only `miner.log`, `session.json`, `node/service-status.json` and `node/native-block-events-*.jsonl` are read from the miner home (never `*.secret` or wallet files). Only whitelisted, validated argv commands are executed (no shell). Binds to 127.0.0.1 by default with Host-header checks, CSRF tokens and a strict CSP; LAN access is opt-in with a random token. Telegram tokens stay in the local config file and are never sent back to the browser. This repository contains no personal addresses, IPs, usernames or machine paths; test fixtures are anonymised.

License: MIT.
