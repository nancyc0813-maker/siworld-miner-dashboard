"""Keep the OFFICIAL miner on the latest version siworld.io publishes (owner decision 2026-12-09).

Every 6 hours (first check 10 minutes after the dashboard starts) the dashboard reads the official download
page. When a newer Linux miner is published, it runs this tool's own installer as a separate, detached user
job (systemd-run), so the update survives the dashboard restarting itself. The installer follows the
official upgrade steps: verify the archive against the published SHA-256, SHA256SUMS and BUILD.json, stop the
miner, keep the previous executable and a backup of the data directory, replace, start. The miner's
configuration (payout address, threads, reward mode) is not touched. Nothing here reads wallet files.
"""
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.request

# the official Linux miner is listed on mining.html (moved from sivault.html on 2026-12-09); read both
PAGES = ("https://siworld.io/mining.html", "https://siworld.io/sivault.html")
FIRST_CHECK_S = 120     # 2 minutes after the dashboard starts (was 10)
INTERVAL_S = 300         # then every 5 minutes (was 1 h): an official miner release reaches every PC within minutes


def _vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def cpu_variant():
    """The build install.sh picks: x86-64-v3 when the official loader check says so, else baseline."""
    try:
        out = subprocess.run(["/lib64/ld-linux-x86-64.so.2", "--help"], capture_output=True, text=True, timeout=10).stdout
        return "v3" if "x86-64-v3 (supported" in out else "baseline"
    except (OSError, subprocess.SubprocessError):
        return "baseline"


def latest_published(page_html, arch=None, variant=None):
    """Highest official Linux miner version linked on the download page for THIS machine's build, chosen
    exactly like install.sh (arch, then _v3/_baseline suffix, else an unsuffixed archive)."""
    arch = arch or platform.machine() or "x86_64"
    rx = r"siworld-miner-(\d+\.\d+\.\d+)-linux-%s(_[a-z0-9]+)?\.tar\.gz" % re.escape(arch)
    found = re.findall(rx, page_html)
    if arch == "x86_64":
        variant = variant or cpu_variant()
        pick = [v for v, suf in found if suf == "_" + variant] or [v for v, suf in found if suf == "_baseline"] \
            or [v for v, suf in found if not suf]
    else:
        pick = [v for v, _ in found]
    return max(pick, key=_vt) if pick else None


def installed_version(version_line):
    """'siworld-miner 0.1.1 (r3-…)' -> '0.1.1'."""
    m = re.search(r"(\d+\.\d+\.\d+)", version_line or "")
    return m.group(1) if m else None


def newer(published, installed):
    return bool(published and installed and _vt(published) > _vt(installed))


class MinerUpdater:
    def __init__(self, cfg, miner, store, broadcast, stop_evt):
        self.cfg, self.miner, self.store, self.broadcast, self.stop_evt = cfg, miner, store, broadcast, stop_evt
        self.state = {"checked": None, "published": None, "installed": None, "running": None, "error": None}

    def view(self):
        return dict(self.state, enabled=bool(self.cfg.get("auto_update_miner", True)))

    def loop(self):
        if self.miner.demo:
            return
        if self.stop_evt.wait(FIRST_CHECK_S):
            return
        while not self.stop_evt.is_set():
            try:
                self.check_once()
            except Exception as e:  # noqa: BLE001 - never stop the dashboard over an update check
                self.state["error"] = "%s: %s" % (type(e).__name__, e)
            if self.stop_evt.wait(INTERVAL_S):
                return

    def check_once(self):
        html, errs = "", []
        for url in PAGES:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "siworld-miner-dashboard"})
                with urllib.request.urlopen(req, timeout=30) as r:  # nosec - fixed official https origin
                    html += r.read(4 << 20).decode("utf-8", "replace") + "\n"
            except Exception as e:  # noqa: BLE001 - one page down is fine if the other answers
                errs.append("%s: %s" % (url, e))
        if not html:
            raise OSError("; ".join(errs))
        pub = latest_published(html)
        cur = installed_version((self.miner.version() or {}).get("version"))
        self.state.update(checked=int(time.time() * 1000), published=pub, installed=cur, error=None)
        if not self.cfg.get("auto_update_miner", True) or not newer(pub, cur):
            return False
        if self.miner.job and self.miner.job.get("state") == "running":
            return False   # a control action is running: try again at the next check
        # one try per version per day: a failed or no-op install must not repeat every check
        tried = self.store.kv_get("miner_update_tried") or ""
        if tried.startswith(pub + "@") and time.time() - float(tried.split("@", 1)[1]) < 86400:
            return False
        self.store.kv_set("miner_update_tried", "%s@%d" % (pub, int(time.time())))
        return self.launch(cur, pub)

    def launch(self, cur, pub):
        app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.isfile(os.path.join(app, "scripts", "install.sh")):
            self.state["error"] = "installer not found in " + app
            return False
        src = os.path.expanduser("~/.cache/siworld-autoupdate-src")
        shutil.rmtree(src, ignore_errors=True)
        shutil.copytree(app, src, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        log = os.path.join(os.path.expanduser("~/.local/share/siworld-dashboard"), "miner-update.log")
        unit = "siworld-miner-update-%d" % int(time.time())
        argv = ["systemd-run", "--user", "--unit=" + unit, "--collect",
                "--setenv=SIWDASH_LOCAL_SRC=" + src, "--setenv=SIWDASH_PORT=%s" % self.cfg["port"],
                "--setenv=SIWDASH_MINER_ONLY=1",
                "--property=StandardOutput=append:" + log, "--property=StandardError=append:" + log,
                "/bin/bash", os.path.join(src, "scripts", "install.sh")]
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        ok = p.returncode == 0
        self.state["running"] = unit if ok else None
        if not ok:
            self.state["error"] = (p.stdout + p.stderr).strip()[:300]
        self.broadcast("event", self.store.add_event("miner_update", "info" if ok else "error",
                                                     {"from": cur, "to": pub, "started": ok}))
        return ok
