#!/usr/bin/env bash
# Builds the installer release assets into a directory (default: ./release-assets, git-ignored):
#   SIWORLD-Setup.bat   Windows one-click installer (self-contained: a .bat that carries the .ps1)
#   SIWORLD-Setup.ps1   the same installer as plain PowerShell
#   SIWORLD-Online.ps1  in-memory one-liner helper (SHA-256 verified)
#   install.sh          Linux one-liner script
#   SIWORLD-Uninstall.bat/.ps1  public uninstaller
#   SHA256SUMS          checksums of the files
# The dashboard source is PINNED to an exact commit (--ref, default HEAD; it must already be pushed).
# Optional preset build: --preset-file FILE (a file containing ONLY a public sivf1 address) --autostart --profile eco
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=release-assets; REF=""; PRESET_FILE=""; AUTOSTART=0; PROFILE=eco
while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --ref) REF="$2"; shift 2 ;;
    --preset-file) PRESET_FILE="$2"; shift 2 ;;
    --autostart) AUTOSTART=1; shift ;;
    --profile) PROFILE="$2"; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$REF" ] || REF="$(git rev-parse HEAD)"
printf '%s' "$REF" | grep -Eq '^[0-9a-f]{40}$|^v[0-9][0-9A-Za-z._-]*$' || { echo "--ref must be a 40-hex commit or a v* tag" >&2; exit 2; }
ADDR=""
if [ -n "$PRESET_FILE" ]; then
  ADDR="$(tr -d ' \t\r\n' < "$PRESET_FILE")"
  printf '%s' "$ADDR" | grep -Eq '^sivf1[a-z2-7]{2037}$' || { echo "preset file must contain only a full public sivf1 address" >&2; exit 2; }
fi
mkdir -p "$OUT"
python3 - "$OUT" "$REF" "$ADDR" "$AUTOSTART" "$PROFILE" <<'PY'
import base64, re, sys
out, ref, addr, autostart, profile = sys.argv[1:6]
sh = open("scripts/install.sh").read()
sh2, n = re.subn(r'REF="\$\{SIWDASH_REF:-main\}" # @PIN_REF[^\n]*', 'REF="${SIWDASH_REF:-%s}" # pinned by build-release.sh' % ref, sh)
assert n == 1, "pin marker missing in install.sh"
if addr:
    # preset build: bake the PUBLIC address + defaults as overridable env defaults
    sh2 = sh2.replace('\nset -euo pipefail\n', '\nset -euo pipefail\nSIWDASH_PRESET_ADDRESS="${SIWDASH_PRESET_ADDRESS:-%s}"; export SIWDASH_PRESET_ADDRESS\nSIWDASH_PROFILE="${SIWDASH_PROFILE:-%s}"; export SIWDASH_PROFILE\n%s' % (addr, profile, 'SIWDASH_AUTOSTART="${SIWDASH_AUTOSTART:-1}"; export SIWDASH_AUTOSTART\n' if autostart == "1" else ''), 1)
open(out + "/install.sh", "w", newline="\n").write(sh2)
ps = open("windows/SIWORLD-Setup.ps1").read()
def sub(marker, new):
    global ps
    ps, n = re.subn(r"[^\n]*# @%s[^\n]*" % marker, new, ps)
    assert n == 1, marker
sub("PIN_REF", "$script:PinnedRef = '%s'  # pinned by build-release.sh" % ref)
sub("EMBED", "$script:EmbeddedInstallB64 = '%s'  # embedded install.sh" % base64.b64encode(sh2.encode()).decode())
sub("PRESET", "$script:BakedAddress = '%s'  # preset public address" % addr)
sub("AUTOSTART", "$script:BakedAutoStart = %s  # preset autostart" % ("$true" if autostart == "1" else "$false"))
if addr:
    ps = ps.replace("[Alias('Profile')][ValidateSet('eco', 'balanced', 'max')][string]$ThrottleProfile = 'eco',", "[Alias('Profile')][ValidateSet('eco', 'balanced', 'max')][string]$ThrottleProfile = '%s'," % profile)
open(out + "/SIWORLD-Setup.ps1", "w", newline="\r\n", encoding="utf-8-sig").write(ps)
bat = ("@echo off\r\nchcp 65001 >nul\r\nsetlocal\r\ntitle SIWORLD Miner Setup\r\n"
       "set \"SELF=%~f0\"\r\nset \"TMPPS=%TEMP%\\SIWORLD-Setup.ps1\"\r\n"
       "set \"PS64=%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe\"\r\n"
       "if exist \"%SystemRoot%\\Sysnative\\WindowsPowerShell\\v1.0\\powershell.exe\" set \"PS64=%SystemRoot%\\Sysnative\\WindowsPowerShell\\v1.0\\powershell.exe\"\r\n"
       "set SIWORLD_FROM_BAT=1\r\n"
       "\"%PS64%\" -NoProfile -ExecutionPolicy Bypass -Command \"Unblock-File -LiteralPath $env:SELF -ErrorAction SilentlyContinue; $t=[IO.File]::ReadAllText($env:SELF); $i=$t.IndexOf('#'+'#PS1#'+'#'); if ($i -lt 0) { Write-Host '[siworld] ERROR: installer payload missing'; exit 1 }; [IO.File]::WriteAllText($env:TMPPS,$t.Substring($i+7),(New-Object Text.UTF8Encoding($true))); Unblock-File -LiteralPath $env:TMPPS -ErrorAction SilentlyContinue\"\r\n"
       "if errorlevel 1 (\r\n  echo [siworld] failed to extract the installer.\r\n  pause\r\n  exit /b 1\r\n)\r\n"
       "\"%PS64%\" -NoProfile -ExecutionPolicy Bypass -File \"%TMPPS%\" %*\r\n"
       "set RC=%ERRORLEVEL%\r\nif not %RC%==0 pause\r\nexit /b %RC%\r\n"
       "##PS1##\r\n")
# NO BOM in the .bat: on an English (CP437) console a BOM turns line 1 into "'\ufeff@echo' is not recognized"
# and leaves echo on. ReadAllText() still reads the UTF-8 payload correctly without a BOM.
open(out + "/SIWORLD-Setup.bat", "w", newline="", encoding="utf-8").write(bat + ps.replace("\r\n", "\n").replace("\n", "\r\n"))
# public uninstaller: same self-extracting .bat wrapper around windows/SIWORLD-Uninstall.ps1
un = open("windows/SIWORLD-Uninstall.ps1", encoding="utf-8").read()
open(out + "/SIWORLD-Uninstall.ps1", "w", newline="\r\n", encoding="utf-8-sig").write(un)
ubat = bat.replace("SIWORLD Miner Setup", "SIWORLD Uninstall").replace("SIWORLD-Setup.ps1", "SIWORLD-Uninstall.ps1")
open(out + "/SIWORLD-Uninstall.bat", "w", newline="", encoding="utf-8").write(ubat + un.replace("\r\n", "\n").replace("\n", "\r\n"))
PY
if [ -f windows/online-install.ps1 ]; then
  # ASCII, NO BOM: PS 5.1 'irm' decodes release assets as Latin-1, so a BOM breaks '| iex' (parse errors).
  python3 -c "import pathlib; t=pathlib.Path('windows/online-install.ps1').read_text(encoding='utf-8'); t.encode('ascii'); pathlib.Path('$OUT/SIWORLD-Online.ps1').write_text(t, encoding='ascii', newline='\r\n')"
fi
(cd "$OUT" && sha256sum SIWORLD-Setup.bat SIWORLD-Setup.ps1 install.sh SIWORLD-Online.ps1 SIWORLD-Uninstall.bat SIWORLD-Uninstall.ps1 > SHA256SUMS 2>/dev/null || sha256sum SIWORLD-Setup.bat SIWORLD-Setup.ps1 install.sh > SHA256SUMS)

echo "built into $OUT (pinned ref $REF$( [ -n "$ADDR" ] && echo ', PRESET build' ))"
