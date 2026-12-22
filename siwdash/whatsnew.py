"""What changed in each release and what the user has to do, shown once in the dashboard after an update.

Every release adds an entry here (a test fails if the running version has none). Each entry has, in every
language, the changes ("changes") and what the user needs to do ("todo"; say so plainly when nothing is needed).
"""
from . import __version__

# oldest first
NOTES = [
    ("1.1.2", {
        "go": "huge_pages",   # optional: a button that takes the user straight to the setting
        "zh": {"changes": ["「讓位 → 進階設定」新增「大分頁記憶體（可加速）」開關，預設關閉。",
                           "「挖礦 → 記憶體」多一行「大分頁使用」，看得到礦工實際用了多少大分頁記憶體。"],
               "todo": ["不用做任何事。",
                        "想試試看：到「讓位 → 進階設定」打開「大分頁記憶體」，按「儲存」，再按「確認」重啟礦工（約 1～2 分鐘）。"]},
        "zh-CN": {"changes": ["「让位 → 高级设置」新增「大页内存（可加速）」开关，默认关闭。",
                              "「挖矿 → 内存」多一行「大页使用」，看得到矿工实际用了多少大页内存。"],
                  "todo": ["不用做任何事。",
                           "想试试看：到「让位 → 高级设置」打开「大页内存」，按「保存」，再按「确认」重启矿工（约 1～2 分钟）。"]},
        "en": {"changes": ["Throttle → Advanced has a new \"Huge pages (speed-up)\" switch, off by default.",
                           "Mining → Memory shows how much of the miner's memory is on huge pages."],
               "todo": ["Nothing.",
                        "To try it: Throttle → Advanced, turn on Huge pages, Save, then Confirm the miner restart (about 1-2 minutes)."]},
    }),
    ("1.1.3", {
        "zh": {"changes": ["新版發布後，10 分鐘內會自動更新（以前最多要等 6 小時）。",
                           "面板會自動保持最新：更新失敗會自己重試，不用重開程式。",
                           "每次更新後會跳出這個說明，告訴你改了什麼、要不要做事。",
                           "「日誌」頁新增「更新日誌」：程式、面板、礦工各是哪一版，每次更新的時間和成功或失敗。"],
               "todo": ["不用做任何事，挖礦不受影響。"]},
        "zh-CN": {"changes": ["新版发布后，10 分钟内会自动更新（以前最多要等 6 小时）。",
                              "面板会自动保持最新：更新失败会自己重试，不用重开程序。",
                              "每次更新后会弹出这个说明，告诉你改了什么、要不要做事。",
                              "「日志」页新增「更新日志」：程序、面板、矿工各是哪一版，每次更新的时间和成功或失败。"],
                  "todo": ["不用做任何事，挖矿不受影响。"]},
        "en": {"changes": ["New releases now install within about 10 minutes (it used to take up to 6 hours).",
                           "The dashboard keeps itself up to date and retries by itself if an update fails.",
                           "After every update this note shows what changed and whether you need to do anything.",
                           "Logs has a new Update log: the versions running here and every update with its time and result."],
               "todo": ["Nothing. Mining is not affected."]},
    }),
    ("1.1.5", {
        "go": "throttle",
        "zh": {"changes": ["「讓位」頁：礦工實際用得比設定少很多時（例如其他程式在用、電腦跑不到），不再顯示「實測跟設定一致」，改成黃色「實測低於設定」並寫出允許幾顆、實際幾顆。",
                           "新增建議：執行緒開得比 CPU 快取撐得住的還多時（挖礦每條要 2 MB L3 快取），會提醒建議條數，可以一鍵改，也可以按「維持現在」不再提醒。",
                           "問題回報多帶兩個 Windows 自己的整機數字，用來找出某些電腦上整機 CPU 跟工作管理員差很多的原因。",
                           "「同步卡住」不再誤報：以前全網 20 分鐘沒出塊、下一塊剛傳來的那幾秒，就會被當成卡住（19 小時誤報 6 次）；現在要真的落後 20 分鐘才會通知。",
                           "「24 小時均」改成實際算力：用礦工真正做了多少次運算除以時間，包含每出一塊新區塊礦工停下來換塊的時間（以前不含，所以偏高約 1 成多）。預估出塊時間也改用實際算力。",
                           "算力下方多一行：最近 1 小時礦工換塊停了幾次、幾秒，其中幾次是沒等到新區塊白停（官方礦工的行為，已回報官方）。",
                           "新提醒「很久沒挖到區塊」：沒挖到的時間超過你這台平均出塊時間的 3 倍（機率低於 5%）才通知，可在 🔔 設定關掉。",
                           "官網資料超過 5 分鐘沒更新時，全網算力和平均出塊會變灰並寫「幾分鐘前」，不再把舊數字當最新的。",
                           "電腦版：已經跟上區塊鏈、只是在換下一塊的那幾秒，不再顯示「同步中」。",
                           "Windows CPU 溫度：電腦有開 HWiNFO、AIDA64、LibreHardwareMonitor 這類軟體時，直接讀它們的溫度（不用另外裝驅動）；讀不到時改顯示「CPU 有沒有因為過熱或省電而降速」。",
                           "記憶體不夠 fast 模式時會建議改 light 模式（一鍵改或維持現在，由你決定）。",
                           "自動更新更安全：新版一定要有擁有者的數位簽章才會安裝，不再安裝測試版。",
                           "問題回報多帶：沒在挖礦時的原因（給找出不挖礦的電腦用）、換塊停頓、實際算力、這次挖到幾塊（不含地址）。",
                           "礦工卡在高度 0 超過 90 分鐘（官方已知問題：0.1.0 留下的舊資料在升級後會卡住）時，工具會自動照官方做法重新同步：舊資料改名保留、不刪，用同一個收款地址和原本的執行緒重新設定，約 30～40 分鐘同步好。每台電腦最多自動做 1 次；你自己停掉的礦工不會動。"],
               "todo": ["不用做任何事，你的設定都沒改；看到執行緒建議時，要不要改由你決定。"]},
        "zh-CN": {"changes": ["「让位」页：矿工实际用得比设置少很多时（例如其他程序在用、电脑跑不到），不再显示「实测跟设置一致」，改成黄色「实测低于设置」并写出允许几颗、实际几颗。",
                              "新增建议：线程开得比 CPU 缓存撑得住的还多时（挖矿每条要 2 MB L3 缓存），会提醒建议条数，可以一键改，也可以按「维持现在」不再提醒。",
                              "问题回报多带两个 Windows 自己的整机数字，用来找出某些电脑上整机 CPU 跟任务管理器差很多的原因。",
                           "「同步卡住」不再误报：以前全网 20 分钟没出块、下一块刚传来的那几秒，就会被当成卡住（19 小时误报 6 次）；现在要真的落后 20 分钟才会通知。",
                           "「24 小时均」改成实际算力：用矿工真正做了多少次运算除以时间，包含每出一块新区块矿工停下来换块的时间（以前不含，所以偏高约 1 成多）。预估出块时间也改用实际算力。",
                           "算力下方多一行：最近 1 小时矿工换块停了几次、几秒，其中几次是没等到新区块白停（官方矿工的行为，已回报官方）。",
                           "新提醒「很久没挖到区块」：没挖到的时间超过你这台平均出块时间的 3 倍（概率低于 5%）才通知，可在 🔔 设置关掉。",
                           "官网数据超过 5 分钟没更新时，全网算力和平均出块会变灰并写「几分钟前」，不再把旧数字当最新的。",
                           "电脑版：已经跟上区块链、只是在换下一块的那几秒，不再显示「同步中」。",
                           "Windows CPU 温度：电脑有开 HWiNFO、AIDA64、LibreHardwareMonitor 这类软件时，直接读它们的温度（不用另外装驱动）；读不到时改显示「CPU 有没有因为过热或省电而降速」。",
                           "内存不够 fast 模式时会建议改 light 模式（一键改或维持现在，由你决定）。",
                           "自动更新更安全：新版一定要有拥有者的数字签名才会安装，不再安装测试版。",
                           "问题回报多带：没在挖矿时的原因（给找出不挖矿的电脑用）、换块停顿、实际算力、这次挖到几块（不含地址）。",
                           "矿工卡在高度 0 超过 90 分钟（官方已知问题：0.1.0 留下的旧数据在升级后会卡住）时，工具会自动按官方做法重新同步：旧数据改名保留、不删，用同一个收款地址和原本的线程重新设置，约 30～40 分钟同步好。每台电脑最多自动做 1 次；你自己停掉的矿工不会动。"],
                  "todo": ["不用做任何事，你的设置都没改；看到线程建议时，要不要改由你决定。"]},
        "en": {"changes": ["Throttle page: when the miner uses clearly less than allowed (other programs busy, PC cannot reach it) it now shows a yellow \"below the setting\" with allowed vs used CPUs, not \"matches\".",
                           "New suggestion: when more threads run than the CPU's L3 cache can hold (about 2 MB per mining thread) you get a suggested thread count with a one-click change, or \"Keep as is\".",
                           "Problem reports carry two more Windows whole-PC figures to find why some PCs show a total far from Task Manager.",
                           "\"Sync stuck\" no longer fires falsely: after 20 quiet minutes on the network, the few seconds when the next block arrives used to count as stuck (6 false alerts in 19 h). Now only 20 minutes really behind alerts.",
                           "\"24h avg\" is now the real rate: hashes actually done divided by time, including the miner's stops between blocks (it was about 10%+ too high). The time-to-block estimate uses it too.",
                           "A line under the hashrate: the miner's stops between blocks in the last hour, and how many were waits for a block that never came (official miner behaviour, reported upstream).",
                           "New alert \"No block for a long time\": only after 3x this PC's average time per block (chance below 5%); can be turned off in 🔔 settings.",
                           "When siworld.io data is more than 5 minutes old, network hashrate and block time turn grey and say how old they are.",
                           "Desktop app: a caught-up miner between two blocks no longer shows \"Syncing\".",
                           "Windows CPU temperature from HWiNFO, AIDA64 or LibreHardwareMonitor when one is running (no driver to install); otherwise whether the CPU is slowed by heat or power.",
                           "When memory is too low for fast mode, a suggestion to switch to light mode (one click or keep as is; your call).",
                           "Safer automatic updates: a new version installs only with the owner's digital signature; test releases are never installed.",
                           "Problem reports also carry: why a PC is not mining, the stops between blocks, the real hashrate, and blocks found this run (no address).",
                           "A miner stuck at height 0 for more than 90 minutes (official known issue: data left by 0.1.0 stays stuck after the upgrade) is resynced automatically the official way: old data renamed and kept, same payout address and thread count, about 30-40 minutes to sync. At most once per PC; a miner you stopped is left alone."],
               "todo": ["Nothing. Your settings are unchanged; the thread suggestion is your call."]},
    }),
    ("1.1.4", {
        "go": "throttle",
        "zh": {"changes": ["修正讓位／降挖沒有生效的錯誤：以前百分比是以「整台電腦」來算，礦工執行緒比電腦少時（例如 12 個裡只用 6 個），設 50% 以上全部等於沒限。現在百分比是「礦工全速的 %」，設多少就真的降多少，任何電腦都一樣。",
                           "你原本的設定數字完全沒改，只是從現在起真的生效：有開讓位的電腦會比之前慢，慢多少就看你設的 %（例如 ECO 55% ＝ 礦工全速的 55%，比之前少將近一半）。其他程式忙的時候照舊會再讓一些。",
                           "「讓位」頁新增「實測：礦工全速的 %」，跟設定並排；限速沒生效時會顯示紅字警告。",
                           "日誌會寫清楚每次改了哪個設定、從多少改成多少、是在面板改的還是程式改的。",
                           "Windows 電腦的「整機 CPU」改用 Windows Hyper-V 的實測數字（以前漏算了 Linux 子系統裡挖礦用掉的部分，所以比工作管理員低很多）；礦工佔用改用 Linux 裡實際量到的數字，另外多一格「Linux 虛擬機負擔」，三個加起來就是整機。",
                           "每幾分鐘（目前 5 分鐘）自動送一份匿名的問題回報（設定值和實測值是否一致、錯誤代碼、CPU 型號），用來找出並修好各種電腦上的問題。不含收款地址、錢包、檔案或 IP；不想送可以在右上角 🔔 設定裡關掉。"],
               "todo": ["不用做任何事，你的設定都沒改。",
                        "有開讓位的話，可以到「讓位」頁看「實測」是否跟你的設定一致。"]},
        "zh-CN": {"changes": ["修正让位／降挖没有生效的错误：以前百分比是以「整台电脑」来算，矿工线程比电脑少时（例如 12 个里只用 6 个），设 50% 以上全部等于没限。现在百分比是「矿工全速的 %」，设多少就真的降多少，任何电脑都一样。",
                              "你原本的设置数字完全没改，只是从现在起真的生效：有开让位的电脑会比之前慢，慢多少就看你设的 %（例如 ECO 55% ＝ 矿工全速的 55%，比之前少将近一半）。其他程序忙的时候照旧会再让一些。",
                              "「让位」页新增「实测：矿工全速的 %」，跟设置并排；限速没生效时会显示红字警告。",
                              "日志会写清楚每次改了哪个设置、从多少改成多少、是在面板改的还是程序改的。",
                              "Windows 电脑的「整机 CPU」改用 Windows Hyper-V 的实测数字（以前漏算了 Linux 子系统里挖矿用掉的部分，所以比任务管理器低很多）；矿工占用改用 Linux 里实际量到的数字，另外多一格「Linux 虚拟机负担」，三个加起来就是整机。",
                              "每几分钟（目前 5 分钟）自动送一份匿名的问题回报（设置值和实测值是否一致、错误代码、CPU 型号），用来找出并修好各种电脑上的问题。不含收款地址、钱包、文件或 IP；不想送可以在右上角 🔔 设置里关掉。"],
                  "todo": ["不用做任何事，你的设置都没改。",
                           "有开让位的话，可以到「让位」页看「实测」是否跟你的设置一致。"]},
        "en": {"changes": ["Fixed: throttle caps did not take effect. Percentages used to be of the whole computer, so when the miner uses fewer threads than the PC has (e.g. 6 of 12) every cap above 50% did nothing. Percentages are now of the miner's own full speed: the cap you set is what you get, on every PC.",
                           "Your saved numbers are unchanged; they now really apply, so a PC with the throttle on mines slower than before, by as much as the % you set (e.g. ECO 55% = 55% of the miner's full speed, almost half less than before). Busy programs still get extra room as before.",
                           "The Throttle page shows \"Measured: miner at X% of full speed\" next to the setting, with a red warning if a limit does not hold.",
                           "The log records every settings change: which setting, from what to what, and whether it came from the dashboard or a script.",
                           "On Windows, \"Machine CPU\" now comes from the Hyper-V counters (it used to miss most of what the Linux VM, i.e. the miner, uses, so it read far below Task Manager); the miner's share is measured inside Linux, and a new \"Linux VM overhead\" tile makes the three add up.",
                           "Every few minutes (now 5) an anonymous problem report is sent (setting vs measured, error codes, CPU model) so problems on any PC can be found and fixed. No payout address, wallet, files or IP; switch it off under 🔔 settings (top right)."],
               "todo": ["Nothing. Your settings are unchanged.",
                        "If the throttle is on, check on the Throttle page that \"Measured\" matches your setting."]},
    }),
    ("1.1.6", {
        "zh": {"changes": ["面板的小修正以後幾分鐘內就自動送到每台電腦，不用再等新安裝檔：一定要有擁有者的數位簽章、每個檔案都核對過才會換上；換上後面板沒正常啟動，會自動換回原本的檔案。礦工照常挖，不會停。",
                           "過熱保護：Windows 讀不到 CPU 溫度時（沒開 HWiNFO 這類軟體），改看 CPU 有沒有因為過熱自己降頻；一降頻礦工就先降速 20%，恢復後自動回來，不用安裝任何東西。",
                           "礦工啟動不了時，問題回報會多帶礦工最後 3 行訊息（已去掉地址、IP 等資料），用來找出原因。",
                           "自動保留官方礦工的區塊事件紀錄（最多 300 MB），之後官方出新版時可以比較改之前和改之後。",
                           "說明文字更正：卡在高度 0 的自動重新同步是「每台電腦最多 1 次」。"],
               "todo": ["不用做任何事，你的設定都沒改。"]},
        "zh-CN": {"changes": ["面板的小修正以后几分钟内就自动送到每台电脑，不用再等新安装包：一定要有拥有者的数字签名、每个文件都核对过才会换上；换上后面板没正常启动，会自动换回原本的文件。矿工照常挖，不会停。",
                              "过热保护：Windows 读不到 CPU 温度时（没开 HWiNFO 这类软件），改看 CPU 有没有因为过热自己降频；一降频矿工就先降速 20%，恢复后自动回来，不用安装任何东西。",
                              "矿工启动不了时，问题回报会多带矿工最后 3 行信息（已去掉地址、IP 等数据），用来找出原因。",
                              "自动保留官方矿工的区块事件记录（最多 300 MB），之后官方出新版时可以比较改之前和改之后。",
                              "说明文字更正：卡在高度 0 的自动重新同步是「每台电脑最多 1 次」。"],
                  "todo": ["不用做任何事，你的设置都没改。"]},
        "en": {"changes": ["Small dashboard fixes now reach every PC within minutes, without a new installer: only with the owner's digital signature and a checked SHA-256 for every file; if the dashboard does not start after a fix, the previous files are put back. The miner keeps mining.",
                           "Overheat protection without a sensor app: when Windows cannot read the CPU temperature, a CPU slowing itself down lowers the miner by 20 points until it runs freely again. Nothing to install.",
                           "When a miner cannot start, problem reports carry its last 3 output lines (addresses, IPs and similar removed) to find the cause.",
                           "A copy of the official node's block-event records is kept (up to 300 MB) for before/after comparisons of new miner versions.",
                           "Wording fix: the automatic resync for a miner stuck at height 0 runs at most once per PC."],
               "todo": ["Nothing. Your settings are unchanged."]},
    }),
    ("2.0.0", {
        "zh": {"changes": ['面板重開或更新時，會接著目前的限速慢慢調，不會先掉 10% 再爬回來；因溫度暫停時遇到礦工短暫「同步中」也不會被提早解除；CPU 溫度會記進歷史紀錄，日誌也會寫明每個操作是面板、工具自動還是安裝精靈做的。',
                              '風扇忽快忽慢修好了：離開電腦時礦工每 10 秒慢慢加 2%，回來用電腦時小差距也是慢慢降，不再一下全速一下全停；限速改用 20 毫秒為單位分配，礦工跑得更平均。', '讓位改看「其他程式實際用多少 CPU」：只是開著網頁、聊天這類輕度使用，礦工照閒置的速度挖；其他程式真的忙起來才立刻讓出來。', '修正礦工重新啟動後，面板顯示 95% 但實際沒限速的錯誤；另外每分鐘自我檢查，設了限速卻沒生效會寫進日誌。', '礦工卡在高度 0、或一啟動就失敗（例如 Xeon 這類電腦），工具會完全照官方的做法自動修：停礦工、只把 3 個舊的區塊鏈檔案搬到旁邊的 old-data 資料夾保留（不刪）、設定完全不動、再啟動。每台電腦最多自動做 1 次；你自己停掉的礦工不會動。', '新增「CPU 溫度」：Windows 電腦按一下「開啟溫度顯示」、在 Windows 跳出的視窗按「是」，就會裝好有數位簽章的官方溫度元件（PawnIO＋LibreHardwareMonitor），之後一直顯示 CPU 溫度，過熱保護也改看真溫度。不想要可以一鍵移除；被防毒擋住也不影響挖礦。', '右上角新增「更新紀錄」按鈕，按過「知道了」之後也能隨時回頭看每一版改了什麼（依版本排序）。', '網路頁顯示官方區塊事件紀錄的備份狀況；記憶體不夠、在用省記憶體模式時會提醒。', '問題回報改成 20 分鐘一次，多帶桌面程式版本和溫度元件狀態（不含地址、錢包、IP）。'],
               "todo": ['不用做任何事，你的設定都沒改。', '想看 CPU 溫度的話，按面板上的「開啟溫度顯示」，Windows 問的時候按「是」（只要一次）。']},
        "zh-CN": {"changes": ['面板重开或更新时，会接着当前的限速慢慢调，不会先掉 10% 再爬回来；因温度暂停时遇到矿工短暂「同步中」也不会被提前解除；CPU 温度会记进历史记录，日志也会写明每个操作是面板、工具自动还是设置向导做的。',
                              '风扇忽快忽慢修好了：离开电脑时矿工每 10 秒慢慢加 2%，回来用电脑时小差距也是慢慢降，不再一下全速一下全停；限速改用 20 毫秒为单位分配，矿工跑得更平均。', '让位改看「其他程序实际用多少 CPU」：只是开着网页、聊天这类轻度使用，矿工照闲置的速度挖；其他程序真的忙起来才立刻让出来。', '修正矿工重新启动后，面板显示 95% 但实际没限速的错误；另外每分钟自我检查，设了限速却没生效会写进日志。', '矿工卡在高度 0、或一启动就失败（例如 Xeon 这类电脑），工具会完全照官方的做法自动修：停矿工、只把 3 个旧的区块链文件搬到旁边的 old-data 文件夹保留（不删）、设置完全不动、再启动。每台电脑最多自动做 1 次；你自己停掉的矿工不会动。', '新增「CPU 温度」：Windows 电脑按一下「开启温度显示」、在 Windows 跳出的窗口按「是」，就会装好有数字签名的官方温度组件（PawnIO＋LibreHardwareMonitor），之后一直显示 CPU 温度，过热保护也改看真温度。不想要可以一键移除；被杀毒软件挡住也不影响挖矿。', '右上角新增「更新记录」按钮，按过「知道了」之后也能随时回头看每一版改了什么（依版本排序）。', '网络页显示官方区块事件记录的备份状况；内存不够、在用省内存模式时会提醒。', '问题回报改成 20 分钟一次，多带桌面程序版本和温度组件状态（不含地址、钱包、IP）。'],
                  "todo": ['不用做任何事，你的设置都没改。', '想看 CPU 温度的话，按面板上的「开启温度显示」，Windows 问的时候按「是」（只要一次）。']},
        "en": {"changes": ["When the dashboard restarts or updates it continues from the limit in place and glides, instead of dropping 10 points and climbing back; an overheat pause is no longer lifted by a moment of 'syncing'; the CPU temperature is kept in the history, and the log says whether each action came from the dashboard, the tool itself or the setup wizard.",
                              'Fan surging fixed: when you leave the PC the miner climbs 2 points every 10 s, and coming back lowers small gaps gradually too, instead of jumping between full speed and a hard limit; the limit is now enforced over 20 ms periods so the miner runs evenly.', 'Yielding now looks at how much CPU other programs really use: light use (a browser, chat) keeps the idle speed; the miner steps aside at once only when other programs are really busy.', 'Fixed: after a miner restart the dashboard showed 95% while no limit was applied; a self-check every minute now logs a limit that is set but not in effect.', 'A miner stuck at height 0 or failing at every start (e.g. some Xeon PCs) is repaired exactly the way the SIWORLD team describes: stop, move only the 3 old chain files into an old-data folder next to them (nothing deleted), configuration untouched, start. At most once per PC; a miner you stopped is left alone.', 'New CPU temperature on Windows: press "Show temperature" and choose Yes in the Windows prompt; the digitally signed official component (PawnIO + LibreHardwareMonitor) is installed, the temperature is shown from then on and overheat protection uses it. One click removes it; if an antivirus blocks it, mining is not affected.', 'New "Update history" button (top right): every version\'s changes stay available after "Got it", sorted by version.', 'The Network page shows the block-event backup; a hint appears when the PC mines in the slower light (low-memory) mode.', 'Problem reports every 20 minutes, now with the desktop app version and the temperature component state (no address, wallet or IP).'],
               "todo": ['Nothing. Your settings are unchanged.', 'To see the CPU temperature, press "Show temperature" on the dashboard and choose Yes when Windows asks (once).']},
    }),
    ("2.0.1", {
        "zh": {"changes": ['右上角不再顯示 CPU 溫度：溫度改在「讓位」頁看（30 秒平均），「開啟溫度顯示」的說明也改成這樣寫。', '面板重新啟動或更新後，「最近 1 小時停頓」的次數和秒數不會再歸零（之前重啟後會從 0 開始算，數字偏低）。'],
               "todo": ['不用做任何事，你的設定都沒改。']},
        "zh-CN": {"changes": ['右上角不再显示 CPU 温度：温度改在「让位」页看（30 秒平均），「开启温度显示」的说明也改成这样写。', '面板重新启动或更新后，「最近 1 小时停顿」的次数和秒数不会再归零（之前重启后会从 0 开始算，数字偏低）。'],
                  "todo": ['不用做任何事，你的设置都没改。']},
        "en": {"changes": ['The CPU temperature chip is gone from the top bar: the temperature (30 s average) is on the Throttle page, and the "Show temperature" text now says so.', 'After a dashboard restart or update, "stops in the last hour" no longer starts again from zero (it read too low after a restart).'],
               "todo": ['Nothing. Your settings are unchanged.']},
    }),
    ("2.0.2", {
        "zh": {"changes": ['你設的上限一定不會被超過：安靜時段、換新區塊、別的程式忙時都一樣；把上限調低，工具會立刻跟著降。', '提速一律慢慢加（每 10 秒最多 +2%），不再瞬間衝高，風扇不會忽然大聲；暫停後恢復也是從低慢慢加。', '你按「停止」的礦工會一直停著：電腦或 WSL 重開、桌面程式自我檢查，都不會再自己把它打開。'],
               "todo": ['不用做任何事，你的設定都沒改。']},
        "zh-CN": {"changes": ['你设的上限一定不会被超过：安静时段、换新区块、别的程序忙时都一样；把上限调低，工具会立刻跟着降。', '提速一律慢慢加（每 10 秒最多 +2%），不再瞬间冲高，风扇不会忽然变大声；暂停后恢复也是从低慢慢加。', '你按「停止」的矿工会一直停着：电脑或 WSL 重开、桌面程序自我检查，都不会再自己把它打开。'],
                  "todo": ['不用做任何事，你的设置都没改。']},
        "en": {"changes": ['The limit you set is never exceeded: in quiet hours, at a new block and when other programs are busy. Lowering the limit takes effect at once.', 'Speeding up is always gradual (at most +2 % every 10 s), so the fan no longer roars up suddenly; resuming after a pause also starts low.', 'A miner you stopped stays stopped: a PC or WSL restart or the desktop app\'s self-check no longer starts it again.'],
               "todo": ['Nothing. Your settings are unchanged.']},
    }),
    ("2.0.3", {
        "zh": {"changes": ['你設的上限一定不超過，礦工重啟後也一樣：只有礦工剛啟動那 30 秒（官方礦工要先檢查執行緒）不限制，之後馬上套回。', '過熱保護一定有效：讓位功能關著也會保護；礦工重啟、同步中、面板更新後都不會失效。', '你按「停止」的礦工，任何功能都不會再自己把它打開（過熱恢復、桌面程式修復、礦池切換都一樣）。', '拿掉兩個按了沒作用的設定（新區塊加速、升速間隔）；設定精靈「只儲存」不會再讓礦工停著；存設定只送你改的欄位，不會蓋掉工具自動改好的值。'],
               "todo": ['不用做任何事，你的設定都沒改。']},
        "zh-CN": {"changes": ['你设的上限一定不超过，矿工重启后也一样：只有矿工刚启动那 30 秒（官方矿工要先检查线程）不限制，之后马上套回。', '过热保护一定有效：让位功能关着也会保护；矿工重启、同步中、面板更新后都不会失效。', '你按「停止」的矿工，任何功能都不会再自己把它打开（过热恢复、桌面程序修复、矿池切换都一样）。', '拿掉两个按了没作用的设置（新区块加速、升速间隔）；设置向导「只保存」不会再让矿工停着；保存设置只送你改的字段，不会盖掉工具自动改好的值。'],
                  "todo": ['不用做任何事，你的设置都没改。']},
        "en": {"changes": ['Your cap holds after a miner restart too: only the first 30 seconds of a start (the official miner checks its threads) run unlimited, then the cap is back at once.', 'Overheat protection always works: also with the throttle off, after a miner restart, while syncing and after a dashboard update.', 'A miner you stopped is never started by anything else (cool-down, the desktop app repair, a pool switch).', 'Removed two settings that did nothing (new-block boost, speed-up interval); the setup wizard "save only" no longer leaves the miner stopped; saving sends only the fields you changed, so a value the tool set is not overwritten.'],
               "todo": ['Nothing. Your settings are unchanged.']},
    }),
    ("2.0.4", {
        "zh": {"changes": ['沒在挖的時候，總覽頁最上面會寫出原因和該怎麼做（例如你按了停止、過熱暫停、同步中、沒連上節點、記憶體不夠），停止時可以直接按「開始挖礦」。', '解除安裝會清乾淨：停止礦工、移除本工具裝的溫度元件、把 .wslconfig 還原（你自己設的值保留）。', '更新更安全：新版可以先只給指定的電腦；更新後新版 15 分鐘內沒正常啟動，會自動退回上一版，而且不再裝那一版。'],
               "todo": ['不用做任何事，你的設定都沒改。']},
        "zh-CN": {"changes": ['没在挖的时候，总览页最上面会写出原因和该怎么做（例如你按了停止、过热暂停、同步中、没连上节点、内存不够），停止时可以直接按「开始挖矿」。', '卸载会清干净：停止矿工、移除本工具装的温度组件、把 .wslconfig 还原（你自己设的值保留）。', '更新更安全：新版可以先只给指定的电脑；更新后新版 15 分钟内没正常启动，会自动退回上一版，而且不再装那一版。'],
                  "todo": ['不用做任何事，你的设置都没改。']},
        "en": {"changes": ['When the miner is not mining, the top of the Overview page says why and what to do (for example you pressed Stop, an overheat pause, syncing, no node connection, not enough memory); when it is stopped you can press "Start mining" right there.', 'Uninstalling cleans up: it stops the miner, removes the temperature component this tool installed and restores .wslconfig (values you set yourself are kept).', 'Safer updates: a new version can go to chosen PCs first; if the new version does not start normally within 15 minutes after an update, it goes back to the previous version by itself and does not install that version again.'],
               "todo": ['Nothing. Your settings are unchanged.']},
    }),
    ("2.0.5", {
        "zh": {"changes": ['均速：設了上限（例如晚上 50%）時，礦工改用較少線程一直穩定跑，不再全部線程跑一下停一下；同樣的 CPU 用量，算力明顯變高。只在時段上限改變時換一次線程（礦工重啟 1–2 分鐘），時段結束自動換回你自己的設定。', '新選項「排程時段關閉 CPU 加速」（預設關，在進階設定裡）：排程時段 CPU 溫度穩、風扇安靜，時段結束自動改回原本的電源設定。', '移除面板或解除安裝時，會把線程數和電源設定改回原本的值。'],
               "todo": ['不用做任何事。有開讓位上限的電腦，礦工會在時段開始時自動換一次線程。']},
        "zh-CN": {"changes": ['均速：设了上限（例如晚上 50%）时，矿工改用较少线程一直稳定跑，不再全部线程跑一下停一下；同样的 CPU 用量，算力明显变高。只在时段上限改变时换一次线程（矿工重启 1–2 分钟），时段结束自动换回你自己的设置。', '新选项「排程时段关闭 CPU 加速」（默认关，在高级设置里）：排程时段 CPU 温度稳、风扇安静，时段结束自动改回原本的电源设置。', '移除面板或卸载时，会把线程数和电源设置改回原本的值。'],
                  "todo": ['不用做任何事。有开让位上限的电脑，矿工会在时段开始时自动换一次线程。']},
        "en": {"changes": ['Steady speed: under a cap (for example 50 % at night) the miner runs fewer threads all the time instead of all threads stopping and starting; the same CPU use gives clearly more hashrate. Threads change only when the time window\'s cap changes (the miner restarts for 1-2 minutes); your own setting comes back when the window ends.', 'New option "CPU boost off during schedule windows" (off by default, in Advanced): steadier CPU temperature and a quieter fan in the windows; your power setting comes back when the window ends.', 'Removing the dashboard or uninstalling puts the thread count and the power setting back.'],
               "todo": ['Nothing. On PCs with a cap, the miner changes its threads once when the window starts.']},
    }),
    ("2.0.7", {
        "zh": {"changes": ['關掉工具就是真的關掉：按視窗右上角的 X 會問一次。選「是」＝停止挖礦，挖礦用的 WSL 也一起關閉，不再佔用電腦；之後打開工具才會再挖，開機也不會自己在背景啟動；選「否」＝只關視窗，繼續在背景挖礦（跟以前一樣）。右下角圖示的「結束程式」也是完全關閉。', '修正：你按了「停止」之後，官方礦工自動更新做完又把礦工啟動。現在你按過停止，礦工就會一直停著，直到你自己按「啟動」。'],
               "todo": ['不用做任何事。想讓它繼續在背景挖，關視窗時選「否」。']},
        "zh-CN": {"changes": ['关掉工具就是真的关掉：按窗口右上角的 X 会问一次。选「是」＝停止挖矿，挖矿用的 WSL 也一起关闭，不再占用电脑；之后打开工具才会再挖，开机也不会自己在后台启动；选「否」＝只关窗口，继续在后台挖矿（跟以前一样）。右下角图标的「结束程序」也是完全关闭。', '修正：你按了「停止」之后，官方矿工自动更新做完又把矿工启动。现在你按过停止，矿工就会一直停着，直到你自己按「启动」。'],
                  "todo": ['不用做任何事。想让它继续在后台挖，关窗口时选「否」。']},
        "en": {"changes": ['Closing the tool really closes it: the window\'s X asks once. "Yes" stops mining and shuts down the WSL it mines in, so the tool uses nothing on the PC; mining starts again when you open the tool (not at sign-in). "No" closes only the window and keeps mining in the background, as before. "Quit" in the tray icon menu also closes everything.', 'Fixed: after you pressed Stop, a finished automatic official-miner update started the miner again. A miner you stopped now stays stopped until you press Start.'],
               "todo": ['Nothing. To keep mining in the background, answer "No" when you close the window.']},
    }),
    ("2.0.8", {
        "zh": {"changes": ['關掉工具時更穩：官方礦工正在更新而不能關時，背景的自動檢查不再跟著卡住；WSL 回報錯誤時不會把電腦上其他的 WSL（例如 Docker）一起關掉；重新打開工具後一定會把礦工啟動。'],
               "todo": ['不用做任何事。']},
        "zh-CN": {"changes": ['关掉工具时更稳：官方矿工正在更新而不能关时，后台的自动检查不再跟着卡住；WSL 报错时不会把电脑上其他的 WSL（例如 Docker）一起关掉；重新打开工具后一定会把矿工启动。'],
                  "todo": ['不用做任何事。']},
        "en": {"changes": ['Closing the tool is more robust: when the official miner is updating and the tool cannot close yet, background checks no longer wait for the message box; when WSL answers with an error, other WSL systems on the PC (Docker, for example) are not shut down; opening the tool again always starts the miner.'],
               "todo": ['Nothing to do.']},
    }),
]

# Installs from before this note existed recorded nothing: treat them as coming from the last release without it.
BASELINE = "1.1.1"


def _vt(v):
    out = []
    for x in str(v or "").strip().lstrip("v").split("."):
        out.append(int(x) if x.isdigit() else 0)
    return tuple(out)


TODO_NONE = {"zh": ["不用做任何事。"], "zh-CN": ["不用做任何事。"], "en": ["Nothing to do."]}


def running():
    """The installed version plus the hot-update level, e.g. "1.1.6.2"."""
    from . import hotguard
    try:
        return hotguard.effective_version(version=__version__)
    except Exception:  # noqa: BLE001
        return __version__


def _hot_notes(current):
    """The applied hot update's own notes (from its signed manifest), as one more entry."""
    from . import hotguard
    try:
        st = hotguard.current(hotguard.app_dir(), __version__)
    except Exception:  # noqa: BLE001
        return []
    n, notes = int(st.get("patch") or 0), st.get("notes") or {}
    ver = "%s.%d" % (__version__, n)
    if n <= 0 or not isinstance(notes, dict) or _vt(ver) > _vt(current) or any(v == ver for v, _ in NOTES):
        return []
    out = {}
    for lang, val in notes.items():
        if isinstance(val, list):
            out[lang] = {"changes": [str(x) for x in val][:20], "todo": TODO_NONE.get(lang, TODO_NONE["en"])}
        elif isinstance(val, dict):
            out[lang] = {"changes": [str(x) for x in val.get("changes") or []][:20],
                         "todo": [str(x) for x in val.get("todo") or TODO_NONE.get(lang, TODO_NONE["en"])][:10]}
    return [(ver, out)] if out else []


def _all(current):
    # oldest first by version number (the list in this file is not in order: 1.1.5 came before 1.1.4)
    return sorted(list(NOTES) + _hot_notes(current), key=lambda e: _vt(e[0]))


def unseen(seen, current=None):
    """Entries newer than the version the user last acknowledged, up to the running one (oldest first)."""
    current = current or running()
    base = _vt(seen or BASELINE)
    return [{"version": v, "notes": n} for v, n in _all(current) if base < _vt(v) <= _vt(current)]


def history(current=None):
    """Every release note up to the running version (oldest first), for the "update history" view."""
    current = current or running()
    return [{"version": v, "notes": n} for v, n in _all(current) if _vt(v) <= _vt(current)]
