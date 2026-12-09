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
