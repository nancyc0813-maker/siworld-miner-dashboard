#!/usr/bin/env bash
# Packs the dashboard (UI + backend + Linux installer) that the Windows app installs inside WSL.
set -euo pipefail
cd "$(dirname "$0")/.."
out=desktop/src-tauri/payload/dashboard.tar.gz
mkdir -p "$(dirname "$out")"
tar --sort=name --mtime='2026-01-01 00:00Z' --owner=0 --group=0 --numeric-owner \
  --exclude='__pycache__' --exclude='*.pyc' \
  -czf "$out" siwdash scripts config.example.json LICENSE README.md windows/siworld-dashboard.ico
echo "payload: $out ($(wc -c <"$out") bytes)"
