#!/usr/bin/env bash
# Called by the Windows shortcut: make sure the dashboard user service is running inside WSL.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
systemctl --user start siworld-dashboard.service 2>/dev/null || true
