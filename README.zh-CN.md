# SIWORLD Miner Dashboard

> **1.1.0 已开放下载**（2026-12-09）：按官方设置挖矿、全自动更新。支持官方 Linux Miner 0.1.1，有 AVX2 的电脑自动用官方 v3 版，没有的用 baseline 版。已经装了旧版的朋友不用卸载，新版会自动接手原来的地址和数据。


[繁體中文](README.md) · **简体中文** · [English](README.md#english)

![dashboard](docs/screenshots/desktop.png)

| 挖到区块特效 Block found | 实时区块链 + 智能让位 Live chain + throttle | 网络地图 Network map |
|---|---|---|
| ![block found](docs/screenshots/block-found.png) | ![chain](docs/screenshots/chain-throttle.png) | ![network](docs/screenshots/network.png) |

| 手机 Mobile | English | 设置向导 Setup wizard | 终端风格日志 Terminal log |
|---|---|---|---|
| ![mobile](docs/screenshots/mobile.png) | ![english](docs/screenshots/english.png) | ![wizard](docs/screenshots/wizard.png) | ![logs](docs/screenshots/logs.png) |

<sub>截图为内置演示模式（模拟数据）。Screenshots use the built-in demo mode (simulated data).</sub>

## 🚀 安装（Windows / Mac，全自动）

### Windows 10 / 11：贴一行就装好

1. 按键盘 **Windows 键 + R**
2. 贴上下面这一行，按 **Enter**

```
powershell -NoExit -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1 | iex"
```

它会：查最新版本 → 下载安装档 → **核对 SHA256（不符就停止，什么都不装）** → 安装 → 打开“SIWORLD 矿机”，在窗口里按“开始”。
安装本身不需要系统管理员；之后工具开启 Linux 子系统时，会跳一次“是否允许”，按“是”。
因为档案不是用浏览器下载的，**不会跳“Windows 已保护您的电脑”蓝框**。

### Mac（Apple 晶片 M1 以后）：打开“终端机”贴一行

```
curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
```

同样会核对 SHA256，装到“应用程式”后自动打开。Intel Mac 官方不支援。

### 🤖 或交给你的 AI

把这段贴给能操作电脑的 AI（Claude、ChatGPT、Cursor…）：

```text
请帮我安装 SIWORLD 矿机：https://github.com/nancyc0813-maker/siworld-miner-dashboard
Windows：执行下面这行（PowerShell、cmd、Git Bash 都可以），它会核对 SHA256、安装并自动开始：
powershell -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; & ([scriptblock]::Create((irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1))) -Auto"
Mac：在终端机执行：curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
过程中 Windows 会跳一次“是否允许”，我自己按“是”；电脑可能自动重开一次，登入后会自动接著装。
不要读取或打开任何钱包、助记词、密码或“SIWORLD 錢包備份”资料夹。完成后告诉我结果。
```

### 也可以手动下载

到 [发布页](https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases) 下载 `SIWORLD-Miner_…_x64-setup.exe`（Windows）或 `SIWORLD-Miner_…_aarch64.dmg`（Mac），可用同一页的 `SHA256SUMS` 核对。
用浏览器下载的安装档没有付费签章，Windows 会跳“Windows 已保护您的电脑”，按“其他资讯 → 仍要执行”。

- **钱包**：Windows 版用官方钱包程式在你的电脑上自动建立钱包，24 个助记词、密码和加密备份存在“C:\Users\你的名字\SIWORLD 錢包備份”（文件夹名是繁体字）（不放在 OneDrive 会同步的“文件”）。只存在你的电脑，不会上传。请自己保管，不要给任何人。
- 这是**测试网**，挖到的币目前没有确定的价值。
- 需要：64 位 Intel／AMD CPU（有 AVX2 用较快的官方 v3 版，没有就用官方 baseline 版，会自动选）、记忆体 12 GB 以上（建议 16 GB）、硬碟 15 GB。
- 用过旧版（一行指令安装）：直接装新版，会**自动沿用原本的地址和资料**，并清掉旧版捷径。
- 移除：视窗下方“移除”，再到“设定 → 应用程式”解除安装。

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

### 智能让位（选用，默认关闭）

新安装一律按官方设置挖矿，工具不限制 CPU、不改线程。要限速（例如怕风扇吵）再到「让位」页打开 `enabled`。官方矿工会自动按官方升级步骤更新到 siworld.io 发布的最新版（`auto_update_miner`，默认开）；桌面程序也会自动更新到 GitHub 上发布的最新版。

| 设置 | 默认 | 说明 |
|---|---|---|
| `enabled` | 关 | 打开才会限制矿工 CPU（以下各项都要先打开这个） |
| `profile` | `smart` | `smart`（智能，见下）/ `max`（不限）/ `balanced`（75%）/ `eco`（55%）/ `custom` / `pause` |
| `smart_active_cap` | 40 | 智能：你在用电脑（或读不到闲置时间、显卡在忙）时，矿工最多用整机 40% |
| `smart_idle_cap` / `smart_idle_s` | 90 / 60 | 智能：鼠标键盘 60 秒没动就加到 90%；常被打断时等待时间会自动拉长（最多 300 秒） |
| `verify_boost` | 关 | 矿工验证新区块那几秒暂时加速（你在用电脑时最多比上限多 10%；其他程序忙时不加速） |
| `heavy_app_percent` | 0（关） | 其他程序用掉整机 CPU 超过此值 → 暂停挖矿 |
| `pause_gpu_percent` | 0（关） | GPU 忙碌超过此值 → 暂停 |
| `max_temp_c` / `max_gpu_temp_c` | 95 / 0（关） | 读得到温度时，超过即暂停（Windows CPU 温度需 LibreHardwareMonitor 或系统允许的 ACPI 感测器，否则显示 n/a） |
| `min_free_ram_gib` | 0（关） | 可用内存低于此值 → 暂停 |
| `idle_only` / `idle_minutes` | 关 / 5 | 只在电脑闲置 N 分钟后挖矿 |
| `schedule` | 两组范例（停用） | 例如夜间 00:00–08:00 MAX、平日白天 ECO；起止相同（00:00→00:00）＝整天 |
| `pause_method` | `quota` | `quota`：限流到 1%，节点保持连接；`stop`：停止服务释放内存（只会重新启动自己停掉的矿工） |
| `low_priority` | 关 | 挖矿线程（`eng2-pow-*`）nice 19、服务 `CPUWeight=1`；节点与验证线程维持一般优先级 |

运作方式：每 3 秒取样，用 `systemctl --user set-property --runtime <service> CPUQuota=…` 即时调整（cgroup v2，不需重启矿工）；降速 15 秒内、升速至少间隔 90 秒、暂停后需稳定 60 秒才恢复，避免忽快忽慢。cgroup 不可用时退回 SIGSTOP/SIGCONT 工作周期。**它永远不会启动你手动停止的矿工。**

> 小提醒：WSL2 是虚拟机，Linux 的 nice 只在 WSL 内有效，Windows 程序感觉不到；真正让位靠的是上面的 CPU 配额。

## 隐私与安全

- **仪表板本身不连接任何钱包**：没有钱包连接、没有私钥 / 助记词 / 密码处理、没有转帐或签名功能。（可选的「创建钱包」是**未修改的官方网页钱包**，跑在独立的 `127.0.0.1:8788` 来源、CSP 禁止对外连接；仪表板只收到公开地址。）
- **AI 代理禁止读取或输出助记词、密码与钱包文件**（`AGENTS.md`）。安装程序不启用任何遥测（仪表板 1.1.4 起有**匿名问题回报**：每几分钟送出设置值与实测值、错误代码、CPU 型号，到项目自己的 Cloudflare 接收端，用来修正工具；不含收款地址、钱包、文件、路径或 IP，右上角 🔔 设置可关闭）、不关防火墙 / Defender / UAC、不加防毒排除、不开对外端口，下载一律 HTTPS + SHA-256 / SRI 验证，没有会执行未验证代码的自动更新。
- 只显示矿工自己回报的**公开收款地址**（`status` 的短地址；或你明确设置的 `address_file`，且内容必须只是一个公开地址）。
- 从矿工文件夹只读取 `miner.log`、`session.json`、`node/service-status.json`、`node/native-block-events-*.jsonl`，**绝不打开** `*.secret`、钱包或任何其他文件。
- 只执行白名单指令（`siworld-miner status/--version/config verify-network/config threads/config randomx-mode`、`systemctl --user start/stop/restart/reset-failed/show/set-property`、`journalctl --user`），参数经验证，不经 shell。
- 默认只听 `127.0.0.1`，检查 Host 标头（防 DNS rebinding）、POST 需要 CSRF token、严格 CSP。手机局域网存取需在设置打开 `lan.enabled`，并以随机 token 登录一次（`/?token=…`）。
- Telegram token 只存在本机配置文件（600），介面不会回传显示；配置文件与历史数据库都在 `.gitignore`。
- 公开版不预设任何收款地址。repo 里唯一的地址是拥有者个人版构建设置（`.github/workflows/desktop.yml`）里她自己的公开收款地址；没有 IP、用户名或机器路径，测试数据已匿名化。

## 开发

```bash
python3 -m unittest discover -s tests -v   # 解析器、经济模型、让位逻辑测试
python3 -m siwdash --demo --port 8799
```

---
