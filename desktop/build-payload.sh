#!/usr/bin/env bash
# Packs the dashboard (UI + backend + Linux installer) that the Windows app installs inside WSL.
# Everything in it runs on Linux, so text files are packed with LF line endings no matter how the
# repository was checked out (a Windows checkout may have CRLF; "pipefail\r" then breaks install.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
out=desktop/src-tauri/payload/dashboard.tar.gz
mkdir -p "$(dirname "$out")"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
cp -R siwdash scripts config.example.json LICENSE README.md "$stage"/
mkdir -p "$stage/windows" && cp windows/siworld-dashboard.ico "$stage/windows/"
find "$stage" \( -name '__pycache__' -o -name '*.pyc' \) -prune -exec rm -rf {} +
find "$stage" -type f \( -name '*.sh' -o -name '*.py' -o -name '*.json' -o -name '*.md' -o -name '*.html' -o -name '*.css' -o -name '*.js' -o -name '*.txt' -o -name '*.service' -o -name 'LICENSE' \) \
  -exec sed -i 's/\r$//' {} +
chmod +x "$stage"/scripts/*.sh
tar --sort=name --mtime='2026-01-01 00:00Z' --owner=0 --group=0 --numeric-owner \
  -czf "$out" -C "$stage" siwdash scripts config.example.json LICENSE README.md windows/siworld-dashboard.ico
# refuse to ship a payload with a CR in any script
bad="$(tar -xzOf "$out" --wildcards '*.sh' '*.py' | grep -c $'\r' || true)"
if [ "$bad" != "0" ]; then echo "payload has CRLF lines in scripts ($bad); refusing" >&2; exit 1; fi
echo "payload: $out ($(wc -c <"$out") bytes, scripts LF only)"
