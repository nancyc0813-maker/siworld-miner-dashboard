#!/usr/bin/env bash
# Packs the dashboard payload with desktop/pack-payload.py (LF line endings, self-checked).
# Python rather than sed/tar, so Git Bash on Windows behaves exactly like Linux and macOS.
set -euo pipefail
cd "$(dirname "$0")/.."
for py in python3 python py; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    exec "$py" desktop/pack-payload.py
  fi
done
echo "Python 3.8+ is needed to pack the dashboard payload" >&2
exit 1
