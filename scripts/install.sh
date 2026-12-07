#!/usr/bin/env bash
# SIWORLD Miner Dashboard installer for Linux / WSL2 (runs as your normal user, no sudo).
#   curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/scripts/install.sh | bash
# Environment overrides: SIWDASH_REPO, SIWDASH_REF (branch/tag), SIWDASH_PORT, SIWDASH_NO_SERVICE=1
set -euo pipefail

REPO="${SIWDASH_REPO:-https://github.com/nancyc0813-maker/siworld-miner-dashboard}"
REF="${SIWDASH_REF:-main}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/siworld-dashboard"
APP="$DATA/app"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/siworld-dashboard/config.json"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/siworld-dashboard.service"

say() { printf '\033[36m[siwdash]\033[0m %s\n' "$*"; }
die() { printf '\033[31m[siwdash] %s\033[0m\n' "$*" >&2; exit 1; }

command -v python3 >/dev/null || die "python3 is required (sudo apt install python3)"
python3 - <<'PY' || die "Python 3.8+ is required"
import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)
PY

mkdir -p "$DATA" && chmod 700 "$DATA"
if [ -d "$APP/.git" ] && command -v git >/dev/null; then
  say "updating $APP"
  git -C "$APP" fetch --depth 1 origin "$REF" && git -C "$APP" checkout -q FETCH_HEAD
elif command -v git >/dev/null; then
  rm -rf "$APP"
  say "cloning $REPO ($REF)"
  git clone -q --depth 1 --branch "$REF" "$REPO" "$APP"
else
  rm -rf "$APP"; mkdir -p "$APP"
  say "downloading $REPO ($REF)"
  curl -fsSL "$REPO/archive/$REF.tar.gz" | tar xz --strip-components=1 -C "$APP"
fi

if [ ! -f "$CONF" ]; then
  (cd "$APP" && python3 -m siwdash --init-config >/dev/null)
  if [ -n "${SIWDASH_PORT:-}" ]; then
    python3 - "$CONF" "$SIWDASH_PORT" <<'PY'
import json, sys
p, port = sys.argv[1], int(sys.argv[2])
d = json.load(open(p)); d["port"] = port
json.dump(d, open(p, "w"), indent=2)
PY
  fi
  chmod 600 "$CONF"
  say "created config $CONF"
else
  say "keeping existing config $CONF"
fi
PORT=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('port',8787))" "$CONF")

MINER_BIN=$(python3 -c "import json,os,sys;print(os.path.expanduser(json.load(open(sys.argv[1])).get('miner_bin','~/.local/bin/siworld-miner')))" "$CONF")
[ -x "$MINER_BIN" ] || say "note: miner not found at $MINER_BIN (edit miner_bin in $CONF)"

if [ "${SIWDASH_NO_SERVICE:-0}" != "1" ] && command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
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
  systemctl --user enable --now siworld-dashboard.service >/dev/null 2>&1 || true
  systemctl --user restart siworld-dashboard.service
  sleep 2
  systemctl --user is-active --quiet siworld-dashboard.service && say "service siworld-dashboard.service is running" \
    || say "service did not start; see: journalctl --user -u siworld-dashboard -n 50"
  if command -v loginctl >/dev/null && [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != "yes" ]; then
    say "tip: run 'sudo loginctl enable-linger $USER' so the dashboard runs without an open terminal"
  fi
else
  say "systemd --user not available; start manually: cd $APP && python3 -m siwdash"
fi

say "open http://127.0.0.1:$PORT/"
if grep -qi microsoft /proc/version 2>/dev/null; then
  say "Windows desktop shortcut: in PowerShell run"
  say "  powershell -ExecutionPolicy Bypass -File \"\$(wslpath -w "$APP/windows/install-shortcut.ps1")\" -Port $PORT"
  WIN_PS=$(wslpath -w "$APP/windows/install-shortcut.ps1" 2>/dev/null || true)
  [ -n "$WIN_PS" ] && say "  (path: $WIN_PS)"
fi
