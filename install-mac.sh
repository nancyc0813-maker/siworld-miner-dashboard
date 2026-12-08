#!/usr/bin/env bash
# SIWORLD 礦機：一行安裝（Mac，Apple 晶片）
#
#   curl -fsSL https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install-mac.sh | bash
#
# 查最新版本 → 用 curl 下載 dmg（不經過瀏覽器，沒有隔離標記，不會跳「無法確認開發者」）→ 核對
# SHA256SUMS，不符就中止 → 複製到「應用程式」→ 打開。不讀、不傳任何錢包、助記詞、密碼或金鑰。
# 測試用：SIWORLD_TAG、SIWORLD_NO_LAUNCH=1、SIWORLD_APPS（安裝目錄，預設 /Applications）。
set -euo pipefail
REPO=nancyc0813-maker/siworld-miner-dashboard
APPS="${SIWORLD_APPS:-/Applications}"
fail() { printf '\n安裝停止：%s\n' "$1" >&2; exit 1; }
# 暫停下載中：等官方 Linux Miner 0.1.1 上線並驗證後才恢復（恢復時改成 0）。
SIWORLD_PAUSED=0
if [ "$SIWORLD_PAUSED" = 1 ] && [ "${SIWORLD_FORCE_PAUSED:-}" != 1 ]; then
  printf '暫停下載中：正在等官方 Linux Miner 0.1.1，上線並測試後才開放。這次沒有下載或安裝任何東西。\nPaused: waiting for the official Linux Miner 0.1.1. Nothing was downloaded or installed.\n'
  exit 0
fi

[ "$(uname -s)" = Darwin ] || fail '這個指令只給 Mac 用。'
[ "$(uname -m)" = arm64 ] || fail '官方只支援 Apple 晶片（M1 以後）的 Mac。'

echo '1/5 查詢最新版本…'
REL_JSON='[]'; [ "${SIWORLD_NO_API:-}" = 1 ] || REL_JSON="$(curl -fsSL -H 'User-Agent: siworld-install' "https://api.github.com/repos/$REPO/releases?per_page=15" 2>/dev/null || echo '[]')"
# JSON is read with macOS's own JavaScript engine (osascript), so a new Mac needs no extra tools.
PICK="$(TAG_WANT="${SIWORLD_TAG:-}" REL_JSON="$REL_JSON" osascript -l JavaScript -e '
  const env = $.NSProcessInfo.processInfo.environment;
  const get = (k) => { const v = env.objectForKey(k); return v ? v.js : ""; };
  const want = get("TAG_WANT");
  let out = "";
  for (const r of JSON.parse(get("REL_JSON"))) {
    if (r.draft || (want && r.tag_name !== want)) continue;
    const a = {}; (r.assets || []).forEach((x) => { a[x.name] = x.browser_download_url; });
    const dmg = Object.keys(a).filter((n) => n.startsWith("SIWORLD-Miner_") && n.endsWith("_aarch64.dmg"));
    if (dmg.length && a["SHA256SUMS"]) { out = [r.tag_name, a[dmg[0]], dmg[0], a["SHA256SUMS"]].join(" "); break; }
  }
  out;' 2>/dev/null || true)"
read -r TAG DMG_URL DMG_NAME SUM_URL <<<"$PICK" || true
if [ -z "${DMG_URL:-}" ]; then
  # GitHub API 每小時有次數限制；被擋時改讀發布頁 RSS，再從 SHA256SUMS 找檔名。
  if [ -n "${SIWORLD_TAG:-}" ]; then TAGS="$SIWORLD_TAG"
  else TAGS="$(curl -fsSL "https://github.com/$REPO/releases.atom" | grep -oE '/releases/tag/[^"]+' | sed 's#.*/tag/##')" || fail '連不上 GitHub（API 和發布頁都讀不到），請稍後再試。'; fi
  for t in $TAGS; do
    u="https://github.com/$REPO/releases/download/$t/SHA256SUMS"
    n="$(curl -fsSL "$u" 2>/dev/null | grep -oE 'SIWORLD-Miner_[^ *]+_aarch64\.dmg' | head -1)" || true
    if [ -n "$n" ]; then TAG="$t"; DMG_NAME="$n"; SUM_URL="$u"; DMG_URL="https://github.com/$REPO/releases/download/$t/$n"; break; fi
  done
fi
[ -n "${DMG_URL:-}" ] || fail '找不到附 Mac 安裝檔和 SHA256SUMS 的版本。'
echo "    版本 $TAG"

WORK="$(mktemp -d)"; MNT=""
cleanup() { if [ -n "$MNT" ]; then hdiutil detach -quiet "$MNT" 2>/dev/null || true; rmdir "$MNT" 2>/dev/null || true; fi; rm -rf "$WORK"; }
trap cleanup EXIT

echo '2/5 下載安裝檔…'
curl -fsSL -o "$WORK/$DMG_NAME" "$DMG_URL"
curl -fsSL -o "$WORK/SHA256SUMS" "$SUM_URL"

echo '3/5 核對 SHA256…'
WANT="$(awk -v n="$DMG_NAME" '{f=$2; sub(/^\*/, "", f)} f==n {print tolower($1)}' "$WORK/SHA256SUMS")"
GOT="$(shasum -a 256 "$WORK/$DMG_NAME" | cut -d' ' -f1)"
[ -n "$WANT" ] || fail "SHA256SUMS 裡沒有 $DMG_NAME。"
[ "$GOT" = "$WANT" ] || fail "SHA256 不符（應為 $WANT，實際 $GOT），已中止。"
echo "    相符 $GOT"

echo '4/5 安裝到「應用程式」…'
MNT="$(mktemp -d)"
hdiutil attach -nobrowse -readonly -quiet -mountpoint "$MNT" "$WORK/$DMG_NAME"
APP_SRC="$(find "$MNT" -maxdepth 1 -name '*.app' -print -quit)"
[ -n "$APP_SRC" ] || fail 'dmg 裡找不到程式。'
APP_DST="$APPS/$(basename "$APP_SRC")"
# copy next to the old app first, then swap: a failed copy never leaves the user without an app
NEW="$APPS/.siworld-new-$$.app"
rm -rf "$NEW"
ditto "$APP_SRC" "$NEW" || { rm -rf "$NEW"; fail '複製程式失敗，舊版沒有被動到。'; }
xattr -dr com.apple.quarantine "$NEW" 2>/dev/null || true
if [ -e "$APP_DST" ]; then
  OLD="$APPS/.siworld-old-$$.app"
  { mv "$APP_DST" "$OLD" && mv "$NEW" "$APP_DST"; } || { [ -e "$OLD" ] && [ ! -e "$APP_DST" ] && mv "$OLD" "$APP_DST"; rm -rf "$NEW"; fail '替換程式失敗，已還原舊版。'; }
  rm -rf "$OLD" 2>/dev/null || true
else
  mv "$NEW" "$APP_DST"
fi
echo "    已安裝：$APP_DST"

if [ "${SIWORLD_NO_LAUNCH:-}" = 1 ]; then echo '5/5 略過開啟（測試模式）。'; else echo '5/5 打開「SIWORLD 礦機」…'; open "$APP_DST"; fi
echo
echo '完成。接下來的步驟會在工具視窗裡自動進行。'
