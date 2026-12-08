# SIWORLD Miner Dashboard

> ## ⏸ 暂停下载｜更新中
> 旧版安装程序问题较多，**已暂停下载**。新版（Windows / Mac 桌面版，全自动安装、自动建钱包）正在测试，完成后会在这里和 X [@nancy_c813](https://x.com/nancy_c813) 通知，请先不要安装。
> 已经装了旧版的朋友：不用卸载，新版会自动接手原来的地址和数据。


[繁體中文](README.md) · **简体中文** · [English](README.md#english)

![dashboard](docs/screenshots/desktop.png)

| 挖到区块特效 Block found | 实时区块链 + 智能让位 Live chain + throttle | 网络地图 Network map |
|---|---|---|
| ![block found](docs/screenshots/block-found.png) | ![chain](docs/screenshots/chain-throttle.png) | ![network](docs/screenshots/network.png) |

| 手机 Mobile | English | 设置向导 Setup wizard | 终端风格日志 Terminal log |
|---|---|---|---|
| ![mobile](docs/screenshots/mobile.png) | ![english](docs/screenshots/english.png) | ![wizard](docs/screenshots/wizard.png) | ![logs](docs/screenshots/logs.png) |

<sub>截图为内置演示模式（模拟数据）。Screenshots use the built-in demo mode (simulated data).</sub>

## 🚀 下载桌面版（Windows / Mac，全自动）

**[⬇ 下载最新版](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest)**

| 电脑 | 下载这个文件 | 之后 |
|---|---|---|
| **Windows 10 / 11** | `SIWORLD-Miner_…_x64-setup.exe` | 双击安装 → 打开「SIWORLD 礦機」→ 点「开始」。其余全自动：开启 Linux 子系统（点一次「是」，有时要重启一次，重启后自动接着装）→ 安装 Ubuntu → 从 siworld.io 下载官方矿工并核对 SHA-256 → **自动创建钱包** → 开始挖矿，开机自动挖。 |
| **Mac（Apple 芯片 M1 以后）** | `SIWORLD-Miner_…_aarch64.dmg` | 工具自动下载并打开官方 SIVault（核对 SHA-256），在 SIVault 里创建钱包、开始挖矿。Intel Mac 官方不支持。 |

- **钱包**：Windows 版用官方钱包程序在你的电脑上自动创建钱包，24 个助记词、密码和加密备份存在「C:\Users\你的名字\SIWORLD 錢包備份」（不放在 OneDrive 会同步的「文档」）。只存在你的电脑，不会上传。请自己保管，不要给任何人。
- 这是**测试网**，挖到的币目前没有确定的价值。
- 需要：AVX2 CPU（约 2015 年以后）、内存 12 GB 以上（建议 16 GB）、硬盘 15 GB。
- Windows 弹出「Windows 已保护你的电脑」：程序没有付费的代码签名，点「更多信息 → 仍要运行」。
- 用过旧版（一行指令安装）：直接装新版，会**自动沿用原来的地址和数据**，并清掉旧版快捷方式。
- 移除：窗口下方「移除」，再到「设置 → 应用」卸载。

## 🚀 进阶：命令行安装（旧方式）

**Windows 10 / 11**（需要 AVX2 CPU、建议 ≥ 16 GB 内存）

### 方法 1（推荐）：粘贴一行就安装，不用下载文件、不会被 SmartScreen 挡

1. 复制下面这一行。
2. 按键盘 **Windows 键 + R**，粘贴，按 **Enter**。
3. 出现 UAC（管理员）提示时点「是」。如果要求重启，请自己重启，登录后会自动继续。

```
powershell -NoExit -NoP -EP Bypass -c "[Net.ServicePointManager]::SecurityProtocol=3072;irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1|iex"
```

也可以打开 PowerShell 粘贴：`irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1 | iex`

它会先核对 SHA256SUMS 才运行；下载 Ubuntu 时会显示进度，优先直接下载（不经过 Microsoft Store），卡住会自动改用 Ubuntu 官方镜像。窗口会一直开着，方便看结果。

### 方法 2（备用）：下载 .bat 双击

1. 下载 [`SIWORLD-Setup.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Setup.bat)（与 [`SHA256SUMS`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS)），可用 `certutil -hashfile SIWORLD-Setup.bat SHA256` 对照。
2. 双击运行。被 SmartScreen 挡住时点「更多信息 → 仍要运行」（没有代码签名，属正常）。
3. 只想先检查、不改动：`SIWORLD-Setup.bat -Check`。

**解除安装**：下载 [`SIWORLD-Uninstall.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Uninstall.bat) 双击。会停止服务、移除矿工与仪表板、快捷方式、开机项和安装程序加的 `.wslconfig` 设置；**钱包文件默认保留**（要删除需加 `-RemoveWallet`），Ubuntu 默认保留（要删除：在命令提示符执行 `SIWORLD-Uninstall.bat -RemoveUbuntu`；如果 Ubuntu 里还有钱包文件，会拒绝删除并提醒你先备份）。

若 Microsoft Defender 把官方矿工当成「挖矿程序 / PUA」而挡住，可再运行一次并加上 `-AddDefenderExclusion`（会多一次 UAC，只把 WSL 里的 siworld-miner 可执行文件加入排除，不会关防护、也不会排除整个文件夹）。默认不会改 Defender。

**Linux**（一行指令，不需要 root；固定版本的发行档）：

```bash
curl -fsSL https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh | bash
```
想先验证：`curl -fsSLO https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh -O https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS && sha256sum --ignore-missing -c SHA256SUMS && bash install.sh`。

**macOS：** 官方命令行矿工目前只有 Linux（x86_64 / aarch64）；Apple Silicon 的官方挖矿方式是 [SIVault](https://siworld.io/sivault.html)。本仪表板的 macOS 一键安装会在后续版本提供。

**安装程序会更改什么**：Windows 端——启用 WSL2 功能（需管理员，一次）、在 `%LOCALAPPDATA%\SiworldDashboard` 放置启动程序与图标、桌面与开始菜单的「SIWORLD 礦機」快捷方式、启动文件夹与登录任务的 WSL keepalive，（若你**没有** `.wslconfig`）建立内存上限并关闭 WSL 闲置自动关机；若已有 `.wslconfig` 只补上闲置设置、不改你的其他值。只有在你加上 `-AddDefenderExclusion` 时，才会为矿工可执行文件新增一条 Defender 排除。Linux/WSL 端——`~/.local/bin/siworld-miner`、`~/.local/share/siworld-dashboard/`、`~/.config/siworld-dashboard/`、两个 `systemd --user` 服务。**不会**：关闭或修改防火墙 / UAC、开放对外端口、上传任何数据、读取或创建你的钱包（仪表板只听 `127.0.0.1`）。默认也不会改 Defender；只有你主动加上 `-AddDefenderExclusion` 时，才会为矿工可执行文件新增一条排除。

**移除**：Windows：`SIWORLD-Setup.bat -Uninstall`（再加 `-RemoveMiner` 一并移除矿工程序；矿工数据与钱包文件永远不会被删）。Linux：`bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh`。

### 🤖 让你的 AI 帮你安装

把下面这段贴给你的 AI 助理（能操作电脑的 Claude / ChatGPT / Cursor / Codex…），它会照 [`AGENTS.md`](AGENTS.md) 全自动安装：

```text
请帮我安装 SIWORLD 矿机：https://github.com/nancyc0813-maker/siworld-miner-dashboard
请照 repo 根目录 AGENTS.md 最上面「Fastest path for AI agents」逐字执行，全部自动完成。
弹出管理员确认时我自己点「是」；电脑可能自动重启一次，登录后会自动接着装。
钱包由工具在我电脑上自动创建，你不要打开备份文件夹。完成后告诉我结果。
```

### 🔐 本地创建钱包（可选）

设置向导提供「创建钱包」：它在你自己的电脑上，以另一个**只听 127.0.0.1:8788** 的独立来源，离线执行 **SIWORLD 官方网页钱包（GPL-3.0，未修改；文件在安装时从 siworld.io 下载并以 SRI 哈希验证，不放在本 repo）**，CSP 禁止任何对外连接。助记词只显示一次、要你抄下并重新输入 3 个单词确认；官方钱包会要求设置密码并可导出加密的 `.siwallet` 备份档。仪表板与矿工**只拿到公开地址**。助记词与密码绝不会出现在终端、日志或 repo；**AI 代理被明确禁止读取或输出助记词与钱包文件**（见 `AGENTS.md`）。离线时官方钱包会显示「Balance setup did not finish」，这是正常的（余额需要连接）。

---

一个在你自己电脑上执行的 **SIWORLD（SIP）CPU 矿工仪表板 + 控制台 + 智能让位**。
只用 Python 标准函式库，没有任何第三方套件、没有 CDN、数据不离开你的电脑（唯一的对外连接是可关闭的官方公开网络统计 `siworld.io/chain/testnet/v1/*`，以及你自己设置的 Telegram）。

> 这是社群工具，与 SIWORLD 官方无关。SIWORLD 目前是 **公开测试网**，数值与规则可能变动。

## 功能

| | |
|---|---|
| ⚡ **即时算力** | 目前 / 1 分 / 10 分（来自 `siworld-miner status --json`）、1 小时与 24 小时平均、1H/6H/24H/7D 互动图表 |
| ⛓ **链同步** | 本地高度 vs 网络最新（官方统计 + 节点回报）、同步进度、检查点、平均出块时间、全网算力（官方公式 2²⁵⁶/target） |
| ⛏ **区块狩猎** | 依官方难度目标估算每块预期时间、每天预期块数、「这段时间应出块机率」、挖到区块时烟火 + 音效 |
| 💰 **奖励估算** | 依白皮书第 6 节的整数公式：85% 矿工 / 12% 开发基金 / 3% Holder 池；Voyager：75% 于 24 块后可用、20% 进池、5% 烧毁；成熟倒数、下次减产 |
| ⚖ **智能让位** | 监看「整台电脑」（WSL 下透过 `powershell.exe` 读 Windows CPU / 内存 / GPU / 闲置时间，`nvidia-smi` 读 GPU 温度），自动限制矿工 CPU、游戏或重度工作时暂停、闲置时恢复；排程；只在闲置时挖；最低优先权 |
| 🖥 **硬件** | 每核心 CPU、内存（矿工 RSS / 其他 / 可用 / Fast 门槛）、线程、运行时间、看门狗重启次数 |
| 🎛 **控制** | 启动 / 停止 / 重启服务、调整线程、RandomX auto/fast/light（停机→设置→启动，官方要求），全部有确认窗口，严格白名单、没有任意指令 |
| 🔔 **警报** | Windows 通知（从 WSL）+ Telegram：挖到区块、矿工停止/崩溃、同步卡住、0 节点、算力下降、看门狗重启，可在介面设置 |
| 📜 **日志** | journald + miner.log + 链事件，来源/等级筛选、搜寻高亮、跟随、下载 |
| 🔐 **完整性** | 可执行文件 SHA-256 与 BUILD.json 比对、`config verify-network`、引导节点指纹、Network ID / Genesis |
| 🌐 **三语** | 繁体中文（默认）/ 简体中文 / English；浏览器为 zh-CN、zh-SG 时自动选择简体，一键切换；手机版面；快捷键（按 `?`） |

## 安装（Linux / Windows WSL2）

在 WSL / Linux 终端（以挖矿的同一个使用者）：

```bash
curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/scripts/install.sh | bash
```

然后开 <http://127.0.0.1:8787/>。安装程序会建立 `systemd --user` 服务 `siworld-dashboard.service`（需要 systemd；若要不开终端也常驻：`sudo loginctl enable-linger $USER`）。

**Windows 桌面 / 开始菜单快捷方式「SIWORLD 礦機」**（WSL 使用者）：一键安装会自动建立；若只要补快捷方式，在 PowerShell 运行：

```powershell
powershell -ExecutionPolicy Bypass -File \\wsl$\Ubuntu\home\<你的使用者>\.local\share\siworld-dashboard\app\windows\install-shortcut.ps1
```

会在桌面与开始菜单新增「SIWORLD 礦機」（重复运行会覆盖）。点两下会唤醒 WSL、确认仪表板服务已启动，并用 Edge（没有则用 Chrome）以独立应用窗口打开（没有地址栏，约 1100×760）；两者都没有时才退回默认浏览器。

**移除**：`bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh`（加 `--purge` 一并删除设置与历史）；Windows 端执行 `windows/uninstall-shortcut.ps1`。

**试玩（不需要矿工）**：`python3 -m siwdash --demo --port 8799`（模拟数据，截图即为此模式）。

## 设置

配置文件：`~/.config/siworld-dashboard/config.json`（权限 600，首次启动自动建立；范例见 [`config.example.json`](config.example.json)）。
所有路径都可改：`miner_bin`、`miner_home`（同 `SIWORLD_MINER_HOME`）、`service`、`package_dir`（含 BUILD.json / NETWORK.json 的安装包文件夹，留空自动寻找）、`address_file`（选填，只能包含公开 `sivf1`/`si1p` 地址）、`port`。

### 智能让位（默认 ECO）

| 设置 | 默认 | 说明 |
|---|---|---|
| `profile` | `eco` | `max`（不限）/ `balanced`（整机 75%）/ `eco`（整机 55%）/ `custom` / `pause` |
| `heavy_app_percent` | 40 | 其他程序用掉整机 CPU 超过此值 → 暂停挖矿 |
| `pause_gpu_percent` | 50 | GPU 忙碌（游戏、算图）→ 暂停 |
| `max_temp_c` / `max_gpu_temp_c` | 85 / 83 | 读得到温度时，超过即暂停（Windows CPU 温度需 LibreHardwareMonitor 或系统允许的 ACPI 感测器，否则显示 n/a） |
| `min_free_ram_gib` | 2 | 可用内存不足 → 暂停 |
| `idle_only` / `idle_minutes` | 关 / 5 | 只在电脑闲置 N 分钟后挖矿 |
| `schedule` | 两组范例（停用） | 例如夜间 00:00–08:00 MAX、平日白天 ECO |
| `pause_method` | `quota` | `quota`：限流到 1%，节点保持连接；`stop`：停止服务释放内存（只会重新启动自己停掉的矿工） |
| `low_priority` | 开 | 所有矿工线程 nice 19、`CPUWeight=1`，并写入 drop-in 让之后每次启动都是最低优先权 |

运作方式：每 3 秒取样，用 `systemctl --user set-property --runtime <service> CPUQuota=…` 即时调整（cgroup v2，不需重启矿工）；降速 15 秒内、升速至少间隔 90 秒、暂停后需稳定 60 秒才恢复，避免忽快忽慢。cgroup 不可用时退回 SIGSTOP/SIGCONT 工作周期。**它永远不会启动你手动停止的矿工。**

> 小提醒：WSL2 是虚拟机，Linux 的 nice 只在 WSL 内有效，Windows 程序感觉不到；真正让位靠的是上面的 CPU 配额。

## 隐私与安全

- **仪表板本身不连接任何钱包**：没有钱包连接、没有私钥 / 助记词 / 密码处理、没有转帐或签名功能。（可选的「创建钱包」是**未修改的官方网页钱包**，跑在独立的 `127.0.0.1:8788` 来源、CSP 禁止对外连接；仪表板只收到公开地址。）
- **AI 代理禁止读取或输出助记词、密码与钱包文件**（`AGENTS.md`）。安装程序不启用任何遥测、不关防火墙 / Defender / UAC、不加防毒排除、不开对外端口，下载一律 HTTPS + SHA-256 / SRI 验证，没有会执行未验证代码的自动更新。
- 只显示矿工自己回报的**公开收款地址**（`status` 的短地址；或你明确设置的 `address_file`，且内容必须只是一个公开地址）。
- 从矿工文件夹只读取 `miner.log`、`session.json`、`node/service-status.json`、`node/native-block-events-*.jsonl`，**绝不打开** `*.secret`、钱包或任何其他文件。
- 只执行白名单指令（`siworld-miner status/--version/config verify-network/config threads/config randomx-mode`、`systemctl --user start/stop/restart/reset-failed/show/set-property`、`journalctl --user`），参数经验证，不经 shell。
- 默认只听 `127.0.0.1`，检查 Host 标头（防 DNS rebinding）、POST 需要 CSRF token、严格 CSP。手机局域网存取需在设置打开 `lan.enabled`，并以随机 token 登录一次（`/?token=…`）。
- Telegram token 只存在本机配置文件（600），介面不会回传显示；配置文件与历史数据库都在 `.gitignore`。
- 这个 repo 不含任何人的地址、IP、使用者名称或机器路径；测试数据已匿名化。

## 开发

```bash
python3 -m unittest discover -s tests -v   # 解析器、经济模型、让位逻辑测试
python3 -m siwdash --demo --port 8799
```

---
