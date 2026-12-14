"""Configuration loading. Every path is configurable; nothing user-specific is hard-coded."""
import copy
import json
import os
import secrets
import threading

HOME = os.path.expanduser("~")
XDG_CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
XDG_DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share")

DEFAULT_CONFIG_PATH = os.path.join(XDG_CONFIG, "siworld-dashboard", "config.json")

DEFAULTS = {
    "bind": "127.0.0.1",
    "port": 8787,
    # LAN access is off by default. When enabled the dashboard binds to lan.bind and
    # every request must carry the access token (?token=... once, then a cookie).
    "lan": {"enabled": False, "bind": "0.0.0.0", "token": ""},
    "miner_bin": "~/.local/bin/siworld-miner",
    # Same meaning as the miner's SIWORLD_MINER_HOME. Empty = the miner default.
    "miner_home": "",
    "service": "siworld-miner.service",
    # Optional: folder of the extracted release archive (for BUILD.json / NETWORK.json).
    "package_dir": "",
    # Optional: a file that contains ONLY the public sivf1 receiving address.
    # Leave empty to rely on the short address reported by `siworld-miner status`.
    "address_file": "",
    # Port of the separate, loopback-only server that hosts the OFFICIAL web wallet files (see wallet.py).
    "wallet_port": 8788,
    "setup_done": False,
    "poll_seconds": 3,
    "history_days": 14,
    "public_stats": {"enabled": True, "base_url": "https://siworld.io", "interval_seconds": 60},
    "controls_enabled": True,
    # keep the OFFICIAL miner on the newest version siworld.io publishes (official upgrade steps)
    "auto_update_miner": True,
    # official known limitation: a data directory made by miner 0.1.0 stays at height 0 after the upgrade (signed
    # checkpoint bootstrap never replaces an existing database). After this many minutes at height 0 the dashboard
    # does the official fix by itself: old data renamed (kept), fresh directory with the same address, once a day.
    "auto_resync_minutes": 90,
    # Problem reports (1.1.4, owner decision 2026-12-10): every few minutes a short, anonymous report goes to the
    # project's own Cloudflare Worker so problems on any PC are seen and fixed (setting vs what the PC really
    # does, errors). Never the address, wallet, keys, file names or IP. Users can switch it off ("enabled").
    # The Worker answers with the next interval, so the rate can change without a new release.
    # "url" empty = the project's own receiver (report.DEFAULT_URL); only set it to send somewhere else.
    "report": {"enabled": True, "url": "", "interval_s": 300},
    # Smart auto-throttle (智慧讓位). Percentages (1.1.4+) are of the MINER'S OWN full speed (its threads).
    # Owner decision (2026-12-09): a new install runs the miner exactly with the official settings; every tool
    # feature that changes how the miner runs (CPU limits, schedule, boost, priority) is off until the user
    # turns it on. Saved configs keep what their user chose.
    "throttle": {
        "enabled": False,
        "profile": "smart",            # smart (auto) | max (95%) | balanced (75%) | eco (55%) | custom | pause
        "custom_cap": 60,
        # smart: share of the whole machine while the user is at the PC / after it has been idle a while
        # (same idea as XMRig pause-on-active and NiceHash MinIdleSeconds, but keeps mining while active)
        "smart_active_cap": 40,
        "huge_pages": False,           # opt-in: transparent huge pages for the RandomX dataset (applies on next miner start)
        "smart_idle_cap": 90,
        "smart_idle_s": 60,
        "smart_by_cpu": True,          # 1.1.7: at the PC but other programs need little CPU -> keep the idle cap
        # 0 = off. Public build (2.0): only real CPU overheating pauses mining; busy programs lower the share.
        "heavy_app_percent": 0,        # other programs above this -> pause mining (off: they only lower the share)
        "pause_gpu_percent": 0,        # GPU busy -> pause (off: the CPU miner does not compete with games' GPU)
        "max_temp_c": 95,              # CPU temperature limit (needs a readable sensor): pause after ~1.5 min of the 30 s average at/over it
        "max_gpu_temp_c": 0,           # GPU temperature -> pause (off: a CPU miner does not heat the GPU)
        "min_free_ram_gib": 0,         # low RAM -> pause (off: a CPU-quota pause frees no RAM anyway)
        "idle_only": False,            # only mine after N idle minutes (Windows input idle time)
        "idle_minutes": 5,
        "schedule": [
            {"enabled": False, "start": "00:00", "end": "08:00", "profile": "max", "days": [0, 1, 2, 3, 4, 5, 6]},
            {"enabled": False, "start": "09:00", "end": "18:00", "profile": "eco", "days": [0, 1, 2, 3, 4]},
        ],
        "min_level": 15,               # the miner's share never goes below this while mining
        # 2.0.5 (owner 2026-12-14): under a cap, run fewer miner threads steadily instead of all threads stop-and-go
        # (changes the miner's thread count when the time window's cap changes; her own count comes back after)
        "steady_threads": True,
        # 2.0.5 opt-in: Windows maximum processor state 99 % (CPU boost off) during the schedule windows, restored after
        "boost_off_in_schedule": False,
        "pause_level": 1,              # CPU level kept while paused (node stays connected)
        "pause_method": "quota",       # quota | stop (stop frees RAM, restarted by the throttle only)
        "down_interval_s": 15,
        "resume_after_s": 60,
        "hysteresis": 8,
        "low_priority": False,         # Nice=19 + CPUWeight=1 for the miner
        "windows_metrics": True,
        "policy_version": 2,
    },
    "alerts": {
        "windows_toast": True,
        "telegram": {"enabled": False, "bot_token": "", "chat_id": ""},
        "cooldown_minutes": 30,
        "rules": {
            "block_found": {"enabled": True},
            "miner_stopped": {"enabled": True},
            "miner_crashed": {"enabled": True},
            "watchdog_restart": {"enabled": True},
            "sync_stuck": {"enabled": True, "minutes": 20},
            "no_block": {"enabled": True, "factor": 3},
            "zero_peers": {"enabled": True, "minutes": 10},
            "hashrate_drop": {"enabled": True, "percent": 50, "minutes": 10},
        },
    },
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def expand(p):
    return os.path.abspath(os.path.expanduser(p)) if p else ""


class Config:
    def __init__(self, path=None):
        self.path = path or os.environ.get("SIWDASH_CONFIG") or DEFAULT_CONFIG_PATH
        self.lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
            self.data = _merge(DEFAULTS, raw)
            # read the version from the file itself: after merging, the defaults' version would hide an old file
            rt = raw.get("throttle") if isinstance(raw, dict) else None
            self._migrate(rt.get("policy_version", 1) if isinstance(rt, dict) else 1)

    def _migrate(self, file_version=1):
        """Configs written before 2.0 kept the old, over-sensitive pause rules (GPU >= 50 %, GPU 83 °C,
        other programs >= 40 %, RAM < 2 GiB, CPU 85 °C): idle PCs were paused as "gaming". Move them to the
        2.0 policy once; later user changes are kept."""
        tc = self.data.get("throttle")
        if not isinstance(tc, dict):
            tc = self.data["throttle"] = copy.deepcopy(DEFAULTS["throttle"])
        if not isinstance(file_version, int) or file_version >= 2:
            return
        # 2.0.3 (audit L1, owner: "a setting is a setting"): only the OLD built-in defaults listed above are moved
        # to the 2.0 policy; a value the user picked is kept as it is
        old = {"heavy_app_percent": 40, "pause_gpu_percent": 50, "max_temp_c": 85, "max_gpu_temp_c": 83, "min_free_ram_gib": 2}
        for k, v in old.items():
            if tc.get(k) == v:
                tc[k] = DEFAULTS["throttle"][k]
        tc["policy_version"] = 2
        try:
            self.save()
        except OSError:
            pass

    def __getitem__(self, k):
        return self.data[k]

    def get(self, k, default=None):
        return self.data.get(k, default)

    @property
    def miner_bin(self):
        return expand(self.data["miner_bin"])

    @property
    def miner_home(self):
        return expand(self.data["miner_home"]) or os.path.join(XDG_DATA, "siworld-miner")

    @property
    def data_dir(self):
        d = os.environ.get("SIWDASH_DATA") or os.path.join(XDG_DATA, "siworld-dashboard")
        os.makedirs(d, mode=0o700, exist_ok=True)
        return d

    def ensure_lan_token(self):
        if self.data["lan"]["enabled"] and not self.data["lan"]["token"]:
            self.data["lan"]["token"] = secrets.token_urlsafe(24)
            self.save()

    def save(self):
        with self.lock:
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)

    def public_view(self):
        """Config as shown to the browser: secrets masked."""
        d = copy.deepcopy(self.data)
        tg = d["alerts"]["telegram"]
        tg["bot_token_set"] = bool(tg.get("bot_token"))
        tg["bot_token"] = ""
        d["lan"]["token_set"] = bool(d["lan"].get("token"))
        d["lan"]["token"] = ""
        return d
