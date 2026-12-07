# SIWORLD Miner Dashboard

> [!WARNING]
> **⏸ 暂停下载：** 旧版 Windows 安装程序在新版 WSL 上会出错（找不到 `ubuntu.exe`），已暂时下架。修正版 **v1.1.1** 即将发布，请稍候再下载。已经装到一半的电脑，之后直接运行新版就会接着完成。

[繁體中文](README.md) · **简体中文** · [English](README.md#english)

![dashboard](docs/screenshots/desktop.png)

| 挖到区块特效 Block found | 实时区块链 + 智能让位 Live chain + throttle | 网络地图 Network map |
|---|---|---|
| ![block found](docs/screenshots/block-found.png) | ![chain](docs/screenshots/chain-throttle.png) | ![network](docs/screenshots/network.png) |

| 手机 Mobile | English | 设置向导 Setup wizard | 终端风格日志 Terminal log |
|---|---|---|---|
| ![mobile](docs/screenshots/mobile.png) | ![english](docs/screenshots/english.png) | ![wizard](docs/screenshots/wizard.png) | ![logs](docs/screenshots/logs.png) |

<sub>截图为内置演示模式（模拟数据）。Screenshots use the built-in demo mode (simulated data).</sub>

## 🚀 快速开始（一键安装）

**Windows 10 / 11**（需要 AVX2 CPU、建议 ≥ 16 GB 内存）：

1. 下载 [`SIWORLD-Setup.bat`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Setup.bat)（与 [`SHA256SUMS`](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS)），对照哈希：`certutil -hashfile SIWORLD-Setup.bat SHA256`。
2. 双击执行。可先试跑（只检查、不改动任何东西）：`SIWORLD-Setup.bat -Check`。
3. 它会：检查电脑 → 启用 WSL2（**只有这一步需要系统管理员权限**，可能需要重新启动，重启并登录后会自动继续）→ 安装 Ubuntu → 在 Ubuntu 内从 **siworld.io 官方网站** 下载矿工并验证官方公布的 **SHA-256（不符就中止）** → 安装仪表板与服务 → 桌面快捷方式 + 登录时保持 WSL 运行 → 打开 <http://127.0.0.1:8787/>。
4. 第一次打开会出现**设置向导**：粘贴**你自己的** `sivf1…` 收款地址（或按「创建钱包」在本地离线创建）→ 选择方案（默认 **ECO**）→ 按「开始挖矿」。

> ⚠️ **SmartScreen「Windows 已保护您的电脑 / 未知的发布者」**：安装程序**没有代码签名**（开源项目，没有付费凭证）。请先核对上面的 SHA-256，再按「更多信息 → 仍要运行」。你也可以先打开 `SIWORLD-Setup.bat` 用记事本阅读，内容就是公开的 PowerShell 脚本（源码在 [`windows/SIWORLD-Setup.ps1`](windows/SIWORLD-Setup.ps1)）。

**Linux**（一行指令，不需要 root；固定版本的发行档）：

```bash
curl -fsSL https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh | bash
```
想先验证：`curl -fsSLO https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/install.sh -O https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SHA256SUMS && sha256sum --ignore-missing -c SHA256SUMS && bash install.sh`。

**安装程序会更改什么**：Windows 端——启用 WSL2 功能（需管理员，一次）、在 `%LOCALAPPDATA%\SiworldDashboard` 放置快捷方式文件、桌面快捷方式、启动文件夹的「SIWORLD WSL keepalive」快捷方式，（若你**没有** `.wslconfig`）建立一个设置内存上限的 `.wslconfig`。Linux/WSL 端——`~/.local/bin/siworld-miner`、`~/.local/share/siworld-dashboard/`、`~/.config/siworld-dashboard/`、两个 `systemd --user` 服务。**不会**：关闭或修改防火墙 / Defender / UAC、加入杀毒软件排除项、开放对外端口、上传任何数据、读取或创建你的钱包（仪表板只听 `127.0.0.1`）。

**移除**：Windows：`SIWORLD-Setup.bat -Uninstall`（再加 `-RemoveMiner` 一并移除矿工程序；矿工数据与钱包文件永远不会被删）。Linux：`bash ~/.local/share/siworld-dashboard/app/scripts/uninstall.sh`。

### 🤖 让你的 AI 帮你安装

把下面整段贴给你的 AI 助理（Claude / ChatGPT / Cursor / Codex…），它会照 [`AGENTS.md`](AGENTS.md) 的固定步骤安装：

```text
请帮我安装 SIWORLD 矿工仪表板：https://github.com/nancyc0813-maker/siworld-miner-dashboard
先完整阅读 repo 根目录的 AGENTS.md 并逐字照做。重点：只能用官方来源并验证 SHA-256（不符就中止）；
需要系统管理员权限、重新开机或安装系统套件前一定要先问我；不要关闭防火墙 / Defender / UAC；
绝对不要读取、显示或处理我的钱包文件、助记词、私钥或密码；只向我要「公开的 sivf1 收款地址」，
如果我还没有钱包，请我自己在仪表板的设置向导按「创建钱包」并自行完成，你不要查看。默认使用 ECO 方案。
完成后告诉我仪表板网址与健康检查结果。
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

**Windows 桌面快捷方式**（WSL 使用者）：安装完成时终端会显示路径，或在 PowerShell 运行：

```powershell
powershell -ExecutionPolicy Bypass -File \\wsl$\Ubuntu\home\<你的使用者>\.local\share\siworld-dashboard\app\windows\install-shortcut.ps1
```

会在桌面新增「SIWORLD Miner Dashboard」，点两下即唤醒 WSL、启动仪表板并开浏览器。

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
