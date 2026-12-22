#!/usr/bin/env bash
# SIWORLD Miner + Dashboard installer for Linux / WSL2. Runs as your normal user (no sudo).
#
#   curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/scripts/install.sh | bash
#
# What it does (nothing else):
#   1. checks CPU (picks the official x86-64-v3 or baseline build) and RAM (warns: <12 GiB Fast, <10 GiB Light)
#   2. downloads the OFFICIAL miner from https://siworld.io/mining.html and verifies its published
#      SHA-256 (archive .sha256, SHA256SUMS inside, BUILD.json binary hash). Refuses on any mismatch.
#   3. installs ~/.local/bin/siworld-miner and the official systemd --user unit (NOT started yet)
#   4. installs this dashboard under ~/.local/share/siworld-dashboard + its systemd --user unit
#   5. opens the first-run wizard URL: you paste YOUR OWN public sivf1 address and press Start.
#
# It never creates, reads or touches wallets/seeds/keys. It does not start the miner unless you
# preset an address AND ask for autostart (see below).
#
# Environment (all optional):
#   SIWDASH_REPO / SIWDASH_REF      dashboard source repo / branch or tag
#   SIWDASH_PORT                    dashboard port (default 8787)
#   SIWDASH_NO_SERVICE=1            do not create systemd units
#   SIWDASH_CHECK=1                 dry run: run checks + show the plan, change nothing
#   SIWDASH_NO_MINER=1              dashboard only (you already have the miner)
#   SIWDASH_FORCE=1                 continue past the CPU/RAM warnings
#   SIWDASH_MINER_SHA256=<hex>      optional: pin the exact miner archive hash you trust (refuse anything else)
#   SIWDASH_PRESET_ADDRESS=sivf1... preset PUBLIC payout address (skips the wizard; never a seed/key)
#   SIWDASH_PRESET_ADDRESS_FILE=f   same, read from a file containing only the address
#   SIWDASH_PROFILE=official|smart|eco|balanced|max   CPU limit for a preset install (default official = none)
#   SIWDASH_MINER_ONLY=1            update only the official miner (used by the dashboard's automatic update)
#   SIWDASH_AUTOSTART=1             with a preset address: enable + start the miner (also at boot)
set -euo pipefail
# one installer at a time (desktop app refresh and the dashboard's automatic miner update could overlap)
mkdir -p "${XDG_DATA_HOME:-$HOME/.local/share}/siworld-dashboard"
exec 9>"${XDG_DATA_HOME:-$HOME/.local/share}/siworld-dashboard/.install.lock"
if command -v flock >/dev/null 2>&1; then flock -w 900 9 || { echo "another SIWORLD install is still running; try again later" >&2; exit 1; }; fi
# systemctl --user needs XDG_RUNTIME_DIR; "wsl --exec" and some sudo/su shells do not set it.
if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -d "/run/user/$(id -u)" ]; then XDG_RUNTIME_DIR="/run/user/$(id -u)"; export XDG_RUNTIME_DIR; fi

REPO="${SIWDASH_REPO:-https://github.com/nancyc0813-maker/siworld-miner-dashboard}"
REF="${SIWDASH_REF:-main}" # @PIN_REF (release builds pin this to an exact commit)
SITE="${SIWDASH_SITE:-https://siworld.io}"
CHECK="${SIWDASH_CHECK:-0}"
case "$SITE" in https://*) ;; *) echo "[siworld] ERROR: SIWDASH_SITE must be https://" >&2; exit 1 ;; esac
case "$REPO" in https://*) ;; *) echo "[siworld] ERROR: SIWDASH_REPO must be https://" >&2; exit 1 ;; esac
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/siworld-dashboard"
APP="$DATA/app"
CONFDIR="${XDG_CONFIG_HOME:-$HOME/.config}"
CONF="$CONFDIR/siworld-dashboard/config.json"
UNIT_DIR="$CONFDIR/systemd/user"
UNIT="$UNIT_DIR/siworld-dashboard.service"
MINER_UNIT="$UNIT_DIR/siworld-miner.service"
BIN_DIR="$HOME/.local/bin"
# smart needs the Windows input idle time (WSL); plain Linux cannot see it, so eco there
# Owner decision: the miner runs with the official settings; a CPU-limit profile only if asked for explicitly.
PROFILE="${SIWDASH_PROFILE:-official}"

say()  { printf '\033[36m[siworld]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[siworld] WARNING: %s\033[0m\n' "$*" >&2; }
die()  { printf '\033[31m[siworld] ERROR: %s\033[0m\n' "$*" >&2; exit 1; }
doit() { if [ "$CHECK" = "1" ]; then say "(check mode) would run: $*"; else "$@"; fi; }
# HTTPS only, with retries. --retry-all-errors needs curl 7.71+ (Ubuntu 22.04+); fall back if unknown.
curl_get() {
  extra="--retry 5 --retry-delay 2 --retry-connrefused --proto =https --proto-redir =https"
  if curl --help all 2>/dev/null | grep -q -- --retry-all-errors; then extra="$extra --retry-all-errors"; fi
  # shellcheck disable=SC2086
  curl -fsSL $extra "$@"
}
pick_port() {
  python3 -c 'import socket,sys
start=int(sys.argv[1])
for p in [start]+[i for i in range(8788,8800) if i!=start]:
    s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    try:
        s.bind(("127.0.0.1",p)); s.close(); print(p); raise SystemExit
    except OSError:
        s.close()
print(start)
' "$1"
}

[ "$(id -u)" != "0" ] || die "do not run as root; run as your normal user"

# ---------- 0. prerequisites ----------
for c in python3 curl tar sha256sum; do command -v "$c" >/dev/null || die "$c is required (sudo apt install $c)"; done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || die "Python 3.8+ is required"

ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=aarch64 ;;
  *) die "unsupported CPU architecture: $ARCH (the official miner supports x86_64 and aarch64)" ;;
esac

# ---------- 1. hardware checks ----------
if [ "$ARCH" = "x86_64" ]; then
  ok=0
  if [ -x /lib64/ld-linux-x86-64.so.2 ] && /lib64/ld-linux-x86-64.so.2 --help 2>/dev/null | grep -q 'x86-64-v3 (supported'; then ok=1
  elif grep -qw avx2 /proc/cpuinfo 2>/dev/null && grep -qw bmi2 /proc/cpuinfo && grep -qw fma /proc/cpuinfo; then ok=1; fi
  # since 0.1.1 there is an official x86-64 baseline build for CPUs without AVX2
  if [ "$ok" != 1 ]; then say "CPU check: no AVX2/x86-64-v3, the official baseline build will be used"
  else say "CPU check: x86-64-v3 / AVX2 OK (the official v3 build will be used)"; fi
fi
MEM_KB=$(awk '/^MemTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)
MEM_GIB=$(python3 -c "print(round($MEM_KB/1048576,1))")
say "RAM visible to Linux: ${MEM_GIB} GiB (miner needs ~12 GiB for Fast, ~10 GiB for Light)"
if python3 -c "import sys; sys.exit(0 if $MEM_KB < 10*1048576*0.97 else 1)"; then
  warn "under 10 GiB: the miner will likely refuse to start. $(grep -qi microsoft /proc/version 2>/dev/null && echo 'On WSL raise the limit in %UserProfile%\.wslconfig (memory=...).')"
elif python3 -c "import sys; sys.exit(0 if $MEM_KB < 12*1048576*0.97 else 1)"; then
  warn "under 12 GiB: Fast mode will not fit; the miner will use Light mode (slower)."
fi

HAS_SYSTEMD=0
if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then HAS_SYSTEMD=1; fi
[ "${SIWDASH_NO_SERVICE:-0}" != "1" ] || HAS_SYSTEMD=0
if [ "$HAS_SYSTEMD" = 0 ] && [ "${SIWDASH_NO_SERVICE:-0}" != "1" ]; then
  warn "systemd --user is not available (on WSL add 'systemd=true' under [boot] in /etc/wsl.conf, then 'wsl --shutdown'). Services will be skipped."
fi

# ---------- preset address (public payout address only) ----------
PRESET=""
if [ -n "${SIWDASH_PRESET_ADDRESS_FILE:-}" ]; then PRESET="$(tr -d ' \t\r\n' < "$SIWDASH_PRESET_ADDRESS_FILE")"; fi
[ -z "${SIWDASH_PRESET_ADDRESS:-}" ] || PRESET="$(printf '%s' "$SIWDASH_PRESET_ADDRESS" | tr -d ' \t\r\n')"
if [ -n "$PRESET" ]; then
  printf '%s' "$PRESET" | grep -Eq '^sivf1[a-z2-7]{2037}$' || die "the preset address is not a full public sivf1 address (it looks wrong). Never pass recovery words or keys here."
  case "$PROFILE" in official|smart|eco|balanced|max) ;; *) die "SIWDASH_PROFILE must be official, smart, eco, balanced or max" ;; esac
  say "preset payout address accepted (${PRESET:0:10}…${PRESET: -6}), profile=$PROFILE"
fi

# ---------- 2. official miner ----------
MINER="$BIN_DIR/siworld-miner"
PAGE=""
if [ "${SIWDASH_NO_MINER:-0}" != "1" ]; then
  # the official Linux miner moved from sivault.html to mining.html (2026-12-09); read both
  say "looking up the official miner on $SITE/mining.html"
  PAGE="$(curl_get --max-time 30 "$SITE/mining.html" || true)
$(curl_get --max-time 30 "$SITE/sivault.html" || true)"
  case "$PAGE" in *siworld*) PAGE_OK=1 ;; *) PAGE_OK=0 ;; esac   # no pipe: a large page cannot SIGPIPE a grep -q
  if [ "$PAGE_OK" != 1 ]; then
    # A dashboard update must not depend on siworld.io being reachable at that moment: keep the miner that is
    # already installed (the dashboard's automatic miner update tries again later). A first install, or a
    # miner-only update, still stops here.
    if [ -x "$MINER" ] && [ "${SIWDASH_MINER_ONLY:-0}" != 1 ]; then
      warn "cannot reach $SITE right now: keeping the installed miner ($MINER) and updating the dashboard only"
      SIWDASH_NO_MINER=1
    else
      die "cannot reach $SITE (network or TLS). Re-run when the network is back."
    fi
  fi
fi
# Failures of the network or of the official page skip the miner step when a miner is already installed and
# this is not a miner-only update: the dashboard update goes on with the installed miner, and the dashboard's
# automatic miner update tries again later. Integrity failures (any SHA-256 mismatch) always stop the installer.
miner_soft_fail() {
  if [ -x "$MINER" ] && [ "${SIWDASH_MINER_ONLY:-0}" != 1 ]; then
    warn "$1 Keeping the installed miner ($MINER) and continuing."
  else
    die "$1"
  fi
}
# A miner the user stopped while this update ran stays stopped. The dashboard's Stop also disables the unit, so a
# unit that was enabled when this script stopped it and is disabled now was stopped by the user in the meantime.
miner_restart_wanted() {
  [ "${RESTART_MINER:-0}" = 1 ] || return 1
  # 2.0.6: the desktop app was closed by the user ("close = everything off"): nothing starts until it is opened again
  [ ! -e "$HOME/.local/share/siworld-dashboard/closed-by-user" ] || return 1
  if [ "${WAS_ENABLED:-}" != disabled ] && [ "$(systemctl --user is-enabled siworld-miner.service 2>/dev/null || true)" = disabled ]; then
    return 1
  fi
  return 0
}
miner_step() {
  # 0.1.1+: two x86-64 builds. x86-64-v3 (AVX2) when this CPU supports it (the official check: ld.so --help),
  # otherwise the baseline build. Older pages had one archive per arch without a suffix.
  LINKS="$(printf '%s' "$PAGE" | grep -oE "downloads/(linux-miner-[0-9][A-Za-z0-9._-]*/)?siworld-miner-[0-9][A-Za-z0-9._-]*-linux-${ARCH}(_[a-z0-9]+)?\.tar\.gz" | sort -u || true)"
  VARIANT=baseline
  if [ "$ARCH" = x86_64 ] && { /lib64/ld-linux-x86-64.so.2 --help 2>/dev/null || true; } | grep -q 'x86-64-v3 (supported'; then VARIANT=v3; fi
  [ -n "${SIWDASH_MINER_VARIANT:-}" ] && VARIANT="$SIWDASH_MINER_VARIANT"
  REL="$(printf '%s\n' "$LINKS" | grep -E "_${VARIANT}\.tar\.gz$" | sort -V | tail -1 || true)"
  [ -n "$REL" ] || REL="$(printf '%s\n' "$LINKS" | grep -E "_baseline\.tar\.gz$" | sort -V | tail -1 || true)"
  [ -n "$REL" ] || REL="$(printf '%s\n' "$LINKS" | grep -E -- "-linux-${ARCH}\.tar\.gz$" | sort -V | tail -1 || true)"
  REL="${REL#/}"
  [ -n "$REL" ] || { miner_soft_fail "could not find a Linux $ARCH miner archive on the official page (miner links found: $(printf '%s' "$PAGE" | grep -oE 'downloads/siworld-miner[^"'"'"' ]*' | sort -u | tr '\n' ' '))"; return 0; }
  URL="$SITE/$REL"; NAME="$(basename "$REL")"
  say "official archive: $NAME (CPU build: $VARIANT)"
  if [ "$CHECK" = "1" ]; then
    say "(check mode) would download $URL and $URL.sha256, verify, install to $MINER"
  else
    TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
    curl_get --max-time 600 -o "$TMP/$NAME" "$URL" || { miner_soft_fail "download failed: $URL (network or TLS). Re-run this installer; nothing unverified was installed."; return 0; }
    curl_get --max-time 60 -o "$TMP/$NAME.sha256" "$URL.sha256" || { miner_soft_fail "cannot fetch the published SHA-256 checksum from $URL.sha256 (network or TLS). Re-run this installer."; return 0; }
    WANT="$(awk '{print tolower($1)}' "$TMP/$NAME.sha256" | head -1)"
    GOT="$(sha256sum "$TMP/$NAME" | awk '{print $1}')"
    if [ -n "${SIWDASH_MINER_SHA256:-}" ] && [ "$(printf '%s' "$SIWDASH_MINER_SHA256" | tr 'A-F' 'a-f')" != "$GOT" ]; then die "archive hash does not match the SHA-256 you pinned in SIWDASH_MINER_SHA256 (got $GOT). Refusing to install."; fi
    [ -n "$WANT" ] && [ "$WANT" = "$GOT" ] || die "SHA-256 MISMATCH for $NAME (published by siworld.io: $WANT; file we downloaded: $GOT). The download is not the official miner (or it was truncated). Nothing was installed. Re-run this installer, or compare the hash by hand at https://siworld.io/mining.html."
    say "archive SHA-256 verified: $GOT"
    mkdir -p "$TMP/x" && tar xzf "$TMP/$NAME" -C "$TMP/x" --strip-components=1
    (cd "$TMP/x" && sha256sum --quiet -c SHA256SUMS) || die "SHA256SUMS inside the archive do not match. Refusing to install."
    BHASH="$(python3 -c "import json;print(json.load(open('$TMP/x/BUILD.json'))['binary_sha256'])")"
    [ "$BHASH" = "$(sha256sum "$TMP/x/bin/siworld-miner" | awk '{print $1}')" ] || die "binary hash differs from BUILD.json. Refusing to install."
    say "miner binary SHA-256 verified against SHA256SUMS + BUILD.json: $BHASH"
    mkdir -p "$BIN_DIR"
    # keep the verified official build metadata so the dashboard can show version and integrity (BUILD.json etc.)
    PKGMETA="$DATA/miner-package"
    mkdir -p "$PKGMETA" && cp -f "$TMP/x/BUILD.json" "$TMP/x/NETWORK.json" "$TMP/x/SHA256SUMS" "$PKGMETA/" 2>/dev/null || true
    RESTART_MINER=0
    if [ -x "$MINER" ] && [ "$(sha256sum "$MINER" | awk '{print $1}')" = "$BHASH" ]; then
      say "miner already installed and identical: $MINER"
    else
      # official upgrade steps: verify, stop the old miner, replace the executable, restart
      if [ "$HAS_SYSTEMD" = 1 ] && systemctl --user is-active --quiet siworld-miner.service; then
        say "stopping the running miner to replace it with the new official version"
        WAS_ENABLED="$(systemctl --user is-enabled siworld-miner.service 2>/dev/null || true)"
        systemctl --user stop siworld-miner.service && RESTART_MINER=1
        # whatever happens next, a miner this script stopped is started again, unless the user stopped it meanwhile
        trap 'if miner_restart_wanted; then systemctl --user start siworld-miner.service || true; fi; rm -rf "$TMP"' EXIT
      fi
      if [ -x "$MINER" ]; then
        # official upgrade steps: keep the verified previous executable and a backup of the stopped data
        # directory until the new version has opened it (roll back = stop, restore both, start)
        OLDV="$("$MINER" --version 2>/dev/null | awk '{print $2}' || true)"; OLDV="${OLDV:-old}"
        cp -p "$MINER" "$MINER.prev-$OLDV" && say "kept the previous executable: $MINER.prev-$OLDV"
        DATA_DIR="${SIWORLD_MINER_HOME:-$HOME/.local/share/siworld-miner}"
        if [ -d "$DATA_DIR" ] && ! systemctl --user is-active --quiet siworld-miner.service 2>/dev/null; then
          BK="$DATA_DIR.backup-$OLDV"
          NEED_K="$(du -sk "$DATA_DIR" 2>/dev/null | awk '{print $1}' || true)"; FREE_K="$(df -Pk "$(dirname "$DATA_DIR")" 2>/dev/null | awk 'NR==2{print $4}' || true)"
          if [ -e "$BK" ]; then
            say "data backup already exists: $BK"
          elif [ -n "$NEED_K" ] && [ -n "$FREE_K" ] && [ "$FREE_K" -gt $((NEED_K * 2 + 1048576)) ]; then
            # keep only the newest upgrade backup (each one is a full copy of the chain data)
            for old in "$DATA_DIR".backup-*; do [ -d "$old" ] && rm -rf "$old" && say "removed older backup $old"; done
            cp -a --reflink=auto "$DATA_DIR" "$BK" && say "backed up the stopped data directory: $BK" || warn "data backup failed (continuing; the data directory itself is untouched)"
          else
            warn "not enough free disk space to back up $DATA_DIR (needs about $((NEED_K / 1024)) MiB); continuing without a backup"
          fi
        fi
      fi
      if install -m 755 "$TMP/x/bin/siworld-miner" "$MINER.new" && mv -f "$MINER.new" "$MINER"; then
        say "installed $MINER"
      else
        rm -f "$MINER.new"; die "could not replace $MINER (the old version is kept)"
      fi
    fi
    if "$MINER" config verify-network >/dev/null 2>&1; then say "config verify-network: OK"; else warn "config verify-network failed (run it manually: $MINER config verify-network)"; fi
    if [ "$HAS_SYSTEMD" = 1 ]; then
      mkdir -p "$UNIT_DIR"
      if [ ! -f "$MINER_UNIT" ]; then
        install -m 644 "$TMP/x/systemd/siworld-miner.service" "$MINER_UNIT"; say "installed $MINER_UNIT (not started)"
      elif ! cmp -s "$TMP/x/systemd/siworld-miner.service" "$MINER_UNIT"; then
        install -m 644 "$TMP/x/systemd/siworld-miner.service" "$MINER_UNIT"; say "updated $MINER_UNIT from the official package"
      fi
      systemctl --user daemon-reload || true
      if [ "$RESTART_MINER" = 1 ]; then
        # the miner checks its threads against the CPUs it may use at start; a throttle CPU quota left on the
        # unit counts as fewer CPUs and makes the start fail. The dashboard re-applies its limit afterwards.
        systemctl --user set-property --runtime siworld-miner.service CPUQuota= 2>/dev/null || true
        if ! miner_restart_wanted; then say "the miner was stopped by the user while the update ran: left stopped (press Start in the dashboard to mine)"; RESTART_MINER=0; elif systemctl --user start siworld-miner.service; then say "miner restarted on the new version"; RESTART_MINER=0; else warn "could not restart the miner (start it from the dashboard)"; fi
      fi
    fi
  fi
}
if [ "${SIWDASH_NO_MINER:-0}" = "1" ]; then
  say "skipping miner download (SIWDASH_NO_MINER=1 or $SITE unreachable)"
else
  miner_step
fi
# automatic miner update from the dashboard: the dashboard itself is not reinstalled or restarted
if [ "${SIWDASH_MINER_ONLY:-0}" = 1 ]; then say "miner-only update finished"; exit 0; fi

# ---------- 3. dashboard ----------
if [ "$CHECK" = "1" ]; then
  say "(check mode) would install the dashboard from $REPO ($REF) into $APP"
else
  mkdir -p "$DATA" && chmod 700 "$DATA"
  # Fetch into app.new and swap only on success: a network failure on a re-run keeps the working copy.
  NEWAPP="$DATA/app.new.$$"
  rm -rf "$NEWAPP" "$DATA/app.new"; mkdir -p "$NEWAPP"
  if [ -n "${SIWDASH_LOCAL_SRC:-}" ]; then
    cp -a "$SIWDASH_LOCAL_SRC"/. "$NEWAPP"/; say "dashboard copied from $SIWDASH_LOCAL_SRC"
  elif command -v git >/dev/null; then
    say "fetching $REPO @ $REF (HTTPS)"
    git -C "$NEWAPP" init -q
    git -C "$NEWAPP" remote add origin "$REPO"
    if ! git -C "$NEWAPP" fetch -q --depth 1 origin "$REF"; then rm -rf "$NEWAPP"; die "could not fetch the dashboard source ($REPO @ $REF). Re-run this installer."; fi
    git -C "$NEWAPP" -c advice.detachedHead=false checkout -q FETCH_HEAD
  else
    say "downloading $REPO @ $REF (HTTPS)"
    curl_get --max-time 300 "$REPO/archive/$REF.tar.gz" | tar xz --strip-components=1 -C "$NEWAPP" || { rm -rf "$NEWAPP"; die "could not download the dashboard source ($REPO @ $REF). Re-run this installer."; }
  fi
  [ -f "$NEWAPP/siwdash/__main__.py" ] || { rm -rf "$NEWAPP"; die "the downloaded dashboard source is incomplete"; }
  rm -rf "$APP"; mv "$NEWAPP" "$APP"
  if [ ! -f "$CONF" ]; then
    (cd "$APP" && python3 -m siwdash --init-config >/dev/null)
    WANT_PORT="${SIWDASH_PORT:-8787}"
    FREE_PORT="$(pick_port "$WANT_PORT")"
    if [ "$FREE_PORT" != "$WANT_PORT" ]; then
      if [ -n "${SIWDASH_PORT:-}" ]; then
        warn "port $WANT_PORT is already in use; using $FREE_PORT instead"
      else
        say "port 8787 is already in use; the dashboard will listen on $FREE_PORT"
      fi
    fi
    python3 -c "import json,sys; p,port=sys.argv[1],int(sys.argv[2]); d=json.load(open(p)); d['port']=port; json.dump(d, open(p,'w'), indent=2)" "$CONF" "$FREE_PORT"
    chmod 600 "$CONF"; say "created config $CONF"
  else
    say "keeping existing config $CONF"
  fi
  PORT=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('port',8787))" "$CONF")

  # ---------- 3b. preset address (public address only) ----------
  if [ -n "$PRESET" ] && [ "${SIWDASH_NO_MINER:-0}" != "1" ]; then
    CONFIGURED=$("$MINER" status --json 2>/dev/null | python3 -c "import json,sys
try: print('no' if json.load(sys.stdin).get('phase')=='unconfigured' else 'yes')
except Exception: print('unknown')")
    if [ "$CONFIGURED" = "no" ]; then
      if [ "$HAS_SYSTEMD" = 1 ] && systemctl --user is-active --quiet siworld-miner.service; then systemctl --user stop siworld-miner.service; fi
      if "$MINER" config init "$PRESET" --reward-mode voyager >/dev/null; then say "miner configured with the preset payout address (Voyager reward mode)"; else die "miner rejected the preset address"; fi
      # threads: the official default here; the dashboard sets this new install up for its PC once (1.1.7 auto_tune)
      : > "$DATA/auto-tune-pending" || true
    else
      warn "the miner is already configured; leaving its mining config untouched"
    fi
    python3 - "$CONF" "$PROFILE" <<'PY'
import json, sys
p, prof = sys.argv[1], sys.argv[2]
d = json.load(open(p)); t = d.setdefault("throttle", {})
if prof == "official":
    t["enabled"] = False
else:
    t["profile"] = prof; t["enabled"] = True
d["setup_done"] = True
json.dump(d, open(p, "w"), indent=2)
PY
    say "CPU limit: $( [ "$PROFILE" = official ] && echo "off (official settings)" || echo "$PROFILE")"
  fi

  # official web wallet files for the wizard's "create wallet" (hash-verified, optional)
  if [ -z "$PRESET" ]; then
    if (cd "$APP" && python3 -m siwdash --fetch-wallet) >/dev/null 2>&1; then say "official wallet files fetched + hash-verified"; else warn "could not pre-fetch the official wallet (the wizard will retry)"; fi
  fi

  if [ "$HAS_SYSTEMD" = 1 ]; then
    mkdir -p "$UNIT_DIR"
    cat > "$UNIT" <<UNIT
[Unit]
Description=SIWORLD Miner Dashboard (local web UI)
After=default.target

[Service]
Type=simple
WorkingDirectory=$APP
ExecStart=$(command -v python3) -m siwdash
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=yes

[Install]
WantedBy=default.target
UNIT
    systemctl --user daemon-reload
    systemctl --user enable siworld-dashboard.service >/dev/null 2>&1 || true
    systemctl --user restart siworld-dashboard.service
    if [ -n "$PRESET" ] && [ "${SIWDASH_AUTOSTART:-0}" = "1" ] && [ "${SIWDASH_NO_MINER:-0}" != "1" ]; then
      if systemctl --user enable --now siworld-miner.service >/dev/null 2>&1; then say "miner enabled (starts at boot) and started"; else warn "could not start the miner service: journalctl --user -u siworld-miner -n 50"; fi
    fi
    if command -v loginctl >/dev/null; then loginctl enable-linger "$USER" 2>/dev/null || warn "could not enable linger; services stop when you log out (run: sudo loginctl enable-linger $USER)"; fi
  else
    say "no systemd: start the dashboard manually: cd $APP && python3 -m siwdash"
    if [ -n "$PRESET" ] && [ "${SIWDASH_AUTOSTART:-0}" = "1" ]; then warn "autostart needs systemd --user; the miner was NOT started. Start it yourself: $MINER start --background"; fi
  fi

  OKH=0
  for _ in $(seq 1 30); do curl -fsS --max-time 2 "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 && { OKH=1; break; }; sleep 1; done
  if [ "$OKH" = 1 ]; then say "dashboard healthy: http://127.0.0.1:$PORT/healthz -> 200"; else warn "dashboard did not answer on port $PORT (journalctl --user -u siworld-dashboard -n 50)"; fi
  say "open http://127.0.0.1:$PORT/   $( [ -z "$PRESET" ] && echo '(first-run wizard: paste your own sivf1 address, Start)')"
  if grep -qi microsoft /proc/version 2>/dev/null; then
    say "Windows desktop shortcut: $APP/windows/install-shortcut.ps1 (the Windows installer does this for you)"
  fi
fi
[ "$CHECK" != "1" ] || say "check mode finished: nothing was changed"
