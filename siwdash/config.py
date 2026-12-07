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
    # Smart auto-throttle (智慧讓位). Percentages are of the WHOLE machine (all logical CPUs).
    "throttle": {
        "enabled": True,
        "profile": "eco",              # max (95%) | balanced (75%) | eco (55%) | custom | pause
        "custom_cap": 60,
        "heavy_app_percent": 40,       # other programs above this -> pause mining
        "pause_gpu_percent": 50,       # GPU busy (games, rendering) -> pause
        "max_temp_c": 85,              # CPU temperature limit (needs a readable sensor)
        "max_gpu_temp_c": 83,
        "min_free_ram_gib": 2,
        "idle_only": False,            # only mine after N idle minutes (Windows input idle time)
        "idle_minutes": 5,
        "schedule": [
            {"enabled": False, "start": "00:00", "end": "08:00", "profile": "max", "days": [0, 1, 2, 3, 4, 5, 6]},
            {"enabled": False, "start": "09:00", "end": "18:00", "profile": "eco", "days": [0, 1, 2, 3, 4]},
        ],
        "min_level": 10,               # below this budget, pause instead
        "pause_level": 1,              # CPU level kept while paused (node stays connected)
        "pause_method": "quota",       # quota | stop (stop frees RAM, restarted by the throttle only)
        "down_interval_s": 15,
        "up_interval_s": 90,
        "resume_after_s": 60,
        "hysteresis": 8,
        "low_priority": True,          # Nice=19 + CPUWeight=1 for the miner
        "windows_metrics": True,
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
                self.data = _merge(DEFAULTS, json.load(f))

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
