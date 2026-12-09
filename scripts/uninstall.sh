#!/usr/bin/env bash
# Removes the dashboard service and program files. Keeps config + history unless --purge.
# Never touches the miner, its service, its data or any wallet files.
set -euo pipefail
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/siworld-dashboard"
CONFDIR="${XDG_CONFIG_HOME:-$HOME/.config}/siworld-dashboard"
UNIT="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/siworld-dashboard.service"
if command -v systemctl >/dev/null; then
  systemctl --user disable --now siworld-dashboard.service 2>/dev/null || true
fi
rm -f "$UNIT"
rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/siworld-miner.service.d"   # the dashboard's drop-in (not the miner)
command -v systemctl >/dev/null && systemctl --user daemon-reload 2>/dev/null || true
rm -rf "$DATA/app"
if [ "${1:-}" = "--purge" ]; then
  rm -rf "$DATA" "$CONFDIR"
  echo "[siwdash] removed program, history and config"
else
  echo "[siwdash] removed program and service (kept $CONFDIR and $DATA history; use --purge to delete)"
fi
echo "[siwdash] on Windows, run windows/uninstall-shortcut.ps1 to remove the desktop shortcut"
