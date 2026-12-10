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
                           "問題回報多帶兩個 Windows 自己的整機數字，用來找出某些電腦上整機 CPU 跟工作管理員差很多的原因。"],
               "todo": ["不用做任何事，你的設定都沒改；看到執行緒建議時，要不要改由你決定。"]},
        "zh-CN": {"changes": ["「让位」页：矿工实际用得比设置少很多时（例如其他程序在用、电脑跑不到），不再显示「实测跟设置一致」，改成黄色「实测低于设置」并写出允许几颗、实际几颗。",
                              "新增建议：线程开得比 CPU 缓存撑得住的还多时（挖矿每条要 2 MB L3 缓存），会提醒建议条数，可以一键改，也可以按「维持现在」不再提醒。",
                              "问题回报多带两个 Windows 自己的整机数字，用来找出某些电脑上整机 CPU 跟任务管理器差很多的原因。"],
                  "todo": ["不用做任何事，你的设置都没改；看到线程建议时，要不要改由你决定。"]},
        "en": {"changes": ["Throttle page: when the miner uses clearly less than allowed (other programs busy, PC cannot reach it) it now shows a yellow \"below the setting\" with allowed vs used CPUs, not \"matches\".",
                           "New suggestion: when more threads run than the CPU's L3 cache can hold (about 2 MB per mining thread) you get a suggested thread count with a one-click change, or \"Keep as is\".",
                           "Problem reports carry two more Windows whole-PC figures to find why some PCs show a total far from Task Manager."],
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
]

# Installs from before this note existed recorded nothing: treat them as coming from the last release without it.
BASELINE = "1.1.1"


def _vt(v):
    out = []
    for x in str(v or "").strip().lstrip("v").split("."):
        out.append(int(x) if x.isdigit() else 0)
    return tuple(out)


def unseen(seen, current=__version__):
    """Entries newer than the version the user last acknowledged, up to the running one (oldest first)."""
    base = _vt(seen or BASELINE)
    return [{"version": v, "notes": n} for v, n in NOTES if base < _vt(v) <= _vt(current)]


def history(current=__version__):
    """Every release note up to the running version (oldest first), for the "update history" view."""
    return [{"version": v, "notes": n} for v, n in NOTES if _vt(v) <= _vt(current)]
