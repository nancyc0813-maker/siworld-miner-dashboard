<#
.SYNOPSIS
  SIWORLD Miner + Dashboard uninstaller for Windows. 解除安裝 SIWORLD 礦機與儀表板。
.DESCRIPTION
  Removes what SIWORLD-Setup installed:
   - inside WSL: stops and disables the siworld-miner and siworld-dashboard services, removes the miner
     program, the systemd unit files, the dashboard program/config/history and the miner's data folder;
   - on Windows: the "SIWORLD 礦機" Desktop / Start Menu shortcuts, the Startup keep-alive, the scheduled
     tasks, the RunOnce resume entry, %LOCALAPPDATA%\SiworldDashboard, and ONLY the .wslconfig lines that
     the installer added (recorded in wslconfig-added.txt).
  It never deletes wallet files unless you pass -RemoveWallet (files whose name looks like a wallet, keystore,
  seed, mnemonic or key are kept and listed). The Ubuntu distro itself is kept unless you pass -RemoveUbuntu
  (it may hold your other files).
.PARAMETER RemoveUbuntu
  Also unregister the Ubuntu distro used by SIWORLD (deletes EVERYTHING inside it). Asks for confirmation unless -Yes.
.PARAMETER RemoveWallet
  Also delete wallet-like files inside the SIWORLD miner data folder. Asks for confirmation unless -Yes.
.PARAMETER Yes
  Do not ask for confirmation (for scripts / testing).
.PARAMETER Distro
  The WSL distro to clean. Default: the one recorded by the installer, else every Ubuntu* distro that has SIWORLD files.
.PARAMETER WhatIf
  Show what would be removed; change nothing.
#>
[CmdletBinding()]
param(
  [switch]$RemoveUbuntu,
  [switch]$RemoveWallet,
  [switch]$Yes,
  [string]$Distro = '',
  [switch]$WhatIf
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false; chcp 65001 | Out-Null } catch {}

$AppDir = Join-Path $env:LOCALAPPDATA 'SiworldDashboard'
$AppName = 'SIWORLD ' + [char]0x7926 + [char]0x6A5F
$FromBat = ($env:SIWORLD_FROM_BAT -eq '1')
$script:Problems = 0

function Say([string]$m) { Write-Host "[siworld] $m" -ForegroundColor Cyan }
function Warn([string]$m) { Write-Host "[siworld] WARNING: $m" -ForegroundColor Yellow; $script:Problems++ }
function Confirm-Danger([string]$what) {
  if ($Yes) { return $true }
  Write-Host ''
  Write-Host "[siworld] !!! $what" -ForegroundColor Red
  $a = Read-Host '輸入 DELETE 並按 Enter 確認，直接按 Enter 取消 / Type DELETE and press Enter to confirm, or just Enter to cancel'
  return ($a -eq 'DELETE')
}
function Invoke-WslRaw([string[]]$a, [int]$TimeoutSec = 120) {
  $psi = New-Object Diagnostics.ProcessStartInfo
  $psi.FileName = 'wsl.exe'
  $psi.Arguments = (($a | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"' } elseif ($_ -eq '') { '""' } else { $_ } }) -join ' ')
  $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true; $psi.CreateNoWindow = $true
  try { $psi.EnvironmentVariables['WSL_UTF8'] = '1' } catch {}
  $p = [Diagnostics.Process]::Start($psi)
  $o = $p.StandardOutput.ReadToEndAsync(); $e = $p.StandardError.ReadToEndAsync()
  if (-not $p.WaitForExit($TimeoutSec * 1000)) { try { $p.Kill() } catch {}; return @{ Code = -1; Text = 'timed out' } }
  $t = (($o.Result + "`n" + $e.Result) -replace "`0", '' -replace "`r", '').Trim()
  return @{ Code = $p.ExitCode; Text = $t }
}
function Get-Distros {
  $r = Invoke-WslRaw @('-l', '-q') 30
  if ($r.Code -ne 0) { return @() }
  return @($r.Text -split "`n" | ForEach-Object { $_.Trim() -replace [char]0xFEFF, '' } | Where-Object { $_ -match '^[A-Za-z0-9][A-Za-z0-9._-]*$' })
}

# Inside WSL (as root): every home folder with SIWORLD files. Prints KEPT:<path> for wallet-like files kept.
$linux = @'
set -u
RW="$1"; WHATIF="$2"
pat='(wallet|keystore|seed|mnemonic|\.siwallet$|\.key$)'
for h in /root /home/*; do
  [ -d "$h" ] || continue
  u=$(stat -c %U "$h")
  has=0
  for p in "$h/.local/bin/siworld-miner" "$h/.local/share/siworld-dashboard" "$h/.config/siworld-dashboard" "$h/.config/systemd/user/siworld-miner.service" "$h/.config/systemd/user/siworld-dashboard.service" "$h/.local/share/siworld-miner"; do [ -e "$p" ] && has=1; done
  [ "$has" = 1 ] || continue
  echo "USER:$u"
  if [ "$WHATIF" = 1 ]; then
    echo "WOULD: stop/disable services and remove SIWORLD files of $u"
    find "$h/.local/share/siworld-miner" -type f 2>/dev/null | grep -Ei "$pat" | sed 's/^/WALLET:/'
    continue
  fi
  uid=$(id -u "$u")
  if [ -d "/run/user/$uid" ]; then
    runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user disable --now siworld-miner.service siworld-dashboard.service >/dev/null 2>&1 || true
  fi
  pkill -u "$u" -f "$h/.local/bin/siworld-miner" 2>/dev/null || true
  rm -f "$h/.config/systemd/user/siworld-miner.service" "$h/.config/systemd/user/siworld-dashboard.service" \
        "$h/.config/systemd/user/default.target.wants/siworld-miner.service" "$h/.config/systemd/user/default.target.wants/siworld-dashboard.service" \
        "$h/.local/bin/siworld-miner"
  rm -rf "$h/.config/systemd/user/siworld-miner.service.d" "$h/.config/systemd/user/siworld-dashboard.service.d"
  [ -d "/run/user/$uid" ] && runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user daemon-reload >/dev/null 2>&1 || true
  rm -rf "$h/.local/share/siworld-dashboard" "$h/.config/siworld-dashboard"
  md="$h/.local/share/siworld-miner"
  if [ -d "$md" ]; then
    if [ "$RW" = 1 ]; then
      rm -rf "$md"; echo "REMOVED:$md (including wallet-like files)"
    else
      find "$md" -type f | while IFS= read -r f; do
        if printf '%s' "$f" | grep -Eiq "$pat"; then echo "KEPT:$f"; else rm -f "$f"; fi
      done
      find "$md" -depth -type d -empty -delete 2>/dev/null || true
    fi
  fi
  echo "DONE:$u"
done
'@

$code = 0
try {
  Say '解除安裝 SIWORLD 礦機與儀表板 / uninstalling SIWORLD miner + dashboard'
  if ($WhatIf) { Say '(-WhatIf) only showing what would be removed; nothing is changed.' }

  # ---- which distro(s) ----
  $targets = @()
  $all = @()
  if (Get-Command wsl.exe -ErrorAction SilentlyContinue) { $all = Get-Distros }
  if ($Distro) { $targets = @($Distro) }
  else {
    $ka = Join-Path $AppDir 'keepalive.ps1'
    if (Test-Path -LiteralPath $ka) {
      $m = Select-String -LiteralPath $ka -Pattern "^\`$distro = '([A-Za-z0-9._-]+)'" | Select-Object -First 1
      if ($m) { $targets = @($m.Matches[0].Groups[1].Value) }
    }
    if (-not $targets) { $targets = @($all | Where-Object { $_ -like 'Ubuntu*' -or $_ -like 'SIWORLD*' }) }
  }
  $targets = @($targets | Where-Object { $all -contains $_ })
  if (-not $targets) { Say 'no WSL distro with SIWORLD found (nothing to clean inside WSL)' }

  # ---- inside WSL ----
  $tmp = Join-Path $env:TEMP 'siworld-uninstall.sh'
  [IO.File]::WriteAllText($tmp, ($linux -replace "`r`n", "`n"), (New-Object Text.UTF8Encoding($false)))
  $walletKept = @{}
  foreach ($d in $targets) {
    $lin = (Invoke-WslRaw @('-d', $d, '-u', 'root', '--exec', 'wslpath', '-a', $tmp) 60).Text
    if (-not $lin.StartsWith('/')) { Warn "could not reach $d ($lin)"; continue }
    $rw = '0'
    if ($RemoveWallet -and -not $WhatIf) {
      if (Confirm-Danger "-RemoveWallet: wallet-like files in the SIWORLD miner data folder of '$d' will be DELETED. Make sure you have your recovery words / backup first. 錢包檔案將被刪除，請先確認已備份恢復詞！") { $rw = '1' }
      else { Say 'wallet files will be kept' }
    }
    $r = Invoke-WslRaw @('-d', $d, '-u', 'root', '--exec', 'bash', $lin, $rw, $(if ($WhatIf) { '1' } else { '0' })) 300
    if ($r.Code -ne 0) { Warn "cleanup inside $d exited $($r.Code): $($r.Text)" }
    $found = $false
    foreach ($line in ($r.Text -split "`n")) {
      if ($line -match '^USER:(.+)$') { $found = $true; Say "${d}: SIWORLD files of Linux user '$($Matches[1])'" }
      elseif ($line -match '^DONE:(.+)$') { Say "${d}: removed services, miner program, dashboard and miner data for '$($Matches[1])'" }
      elseif ($line -match '^KEPT:(.+)$') { $walletKept[$d] = $true; Write-Host "[siworld] KEPT (wallet-like, not deleted): $($Matches[1])" -ForegroundColor Yellow }
      elseif ($line -match '^WALLET:(.+)$') { $walletKept[$d] = $true; Write-Host "[siworld] would KEEP (wallet-like): $($Matches[1])" -ForegroundColor Yellow }
      elseif ($line -match '^(WOULD|REMOVED):(.+)$') { Say $line }
    }
    if (-not $found) { Say "${d}: no SIWORLD files found" }
  }
  Remove-Item -Force -ErrorAction SilentlyContinue $tmp

  # ---- Windows side ----
  $desk = $null; $progs = $null
  try { $desk = (New-Object -ComObject Shell.Application).NameSpace('shell:Desktop').Self.Path } catch {}
  try { $progs = (New-Object -ComObject Shell.Application).NameSpace('shell:Programs').Self.Path } catch {}
  $files = @()
  foreach ($folder in @($desk, $progs, [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) | Select-Object -Unique) {
    if (-not $folder) { continue }
    foreach ($n in @($AppName, 'SIWORLD Miner Dashboard')) { $files += (Join-Path $folder ($n + '.lnk')) }
  }
  $files += (Join-Path ([Environment]::GetFolderPath('Startup')) 'SIWORLD WSL keepalive.lnk')
  foreach ($f in $files) {
    if (Test-Path -LiteralPath $f) { if ($WhatIf) { Say "would remove $f" } else { Remove-Item -Force -LiteralPath $f; Say "removed $f" } }
  }
  foreach ($t in @('SIWORLD-WSL-keepalive', 'SIWORLD-Setup-Resume')) {
    $task = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
    if ($task) { if ($WhatIf) { Say "would remove scheduled task $t" } else { Unregister-ScheduledTask -TaskName $t -Confirm:$false; Say "removed scheduled task $t" } }
  }
  $ro = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
  if ((Get-ItemProperty -Path $ro -ErrorAction SilentlyContinue) -and (Get-ItemProperty -Path $ro).PSObject.Properties['SiworldSetup']) {
    if ($WhatIf) { Say 'would remove the RunOnce resume entry' } else { Remove-ItemProperty -Path $ro -Name 'SiworldSetup'; Say 'removed the RunOnce resume entry' }
  }
  # stop the hidden keep-alive (wsl.exe ... sleep infinity) started by the installer
  $kaNames = @($targets | Where-Object { $_ } | ForEach-Object { [regex]::Escape($_) })
  $kaRe = if ($kaNames.Count) { '(-d|--distribution)\s+"?(' + ($kaNames -join '|') + ')"?\s' } else { $null }
  try {
    Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object {
      # only the keep-alive our installer starts for this distro (-d <distro> ... --exec /usr/bin/sleep infinity)
      # or the dashboard starter; never other "sleep infinity" keep-alives the user made themselves
      $cl = "$($_.CommandLine)"
      ($kaRe -and $cl -match $kaRe -and $cl -match '--exec\s+/usr/bin/sleep\s+infinity') -or ($cl -match 'siworld-dashboard/app/scripts/wsl-start\.sh')
    } | ForEach-Object {
      if ($WhatIf) { Say "would stop keep-alive process $($_.ProcessId)" } else { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
  } catch {}
  # .wslconfig: remove only the exact lines the installer recorded
  $wc = Join-Path $env:USERPROFILE '.wslconfig'
  $rec = Join-Path $AppDir 'wslconfig-added.txt'
  if ((Test-Path -LiteralPath $wc) -and (Test-Path -LiteralPath $rec)) {
    $added = @(Get-Content -LiteralPath $rec -Encoding UTF8 | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $lines = @(Get-Content -LiteralPath $wc)
    $keep = @($lines | Where-Object { $added -notcontains $_.Trim() })
    if ($keep.Count -ne $lines.Count) {
      # drop section headers left empty
      $out = New-Object System.Collections.Generic.List[string]
      for ($i = 0; $i -lt $keep.Count; $i++) {
        $l = $keep[$i]
        if ($l -match '^\s*\[.+\]\s*$') {
          $j = $i + 1; $body = $false
          while ($j -lt $keep.Count -and $keep[$j] -notmatch '^\s*\[.+\]\s*$') { if ($keep[$j].Trim()) { $body = $true }; $j++ }
          if (-not $body) { $i = $j - 1; continue }
        }
        $out.Add($l)
      }
      if ($WhatIf) { Say "would remove from ${wc}: $($added -join ', ')" }
      elseif (-not ($out | Where-Object { $_.Trim() })) { Remove-Item -Force -LiteralPath $wc; Say "removed $wc (it only contained SIWORLD settings)" }
      else { [IO.File]::WriteAllText($wc, (($out -join "`r`n").TrimEnd() + "`r`n"), (New-Object Text.UTF8Encoding($false))); Say "removed the SIWORLD lines from $wc (your other settings kept)" }
      Say 'WSL picks up .wslconfig changes after "wsl --shutdown" or a restart.'
    }
  }

  # ---- optional: the distro itself ----
  if ($RemoveUbuntu) {
    foreach ($d in $targets) {
      if ($walletKept[$d] -and -not $RemoveWallet) {
        # unregistering would delete the kept wallet-like files with the distro
        Warn "NOT removing '$d': it still has wallet-like files (listed above). Copy them somewhere safe first, then run again with -RemoveUbuntu -RemoveWallet. 這個 Ubuntu 裡還有錢包相關檔案，為了安全沒有刪除。"
        continue
      }
      if ($WhatIf) { Say "would unregister WSL distro '$d' (deletes everything inside it)"; continue }
      if (Confirm-Danger "-RemoveUbuntu: the WSL distro '$d' and EVERYTHING inside it will be deleted. 整個 $d（裡面所有檔案）都會被刪除！") {
        $r = Invoke-WslRaw @('--unregister', $d) 300
        if ($r.Code -eq 0) { Say "unregistered $d" } else { Warn "could not unregister ${d}: $($r.Text)" }
      } else { Say "kept $d" }
    }
  }
  # AppDir last; a distro disk installed under AppDir\wsl is kept unless that distro was removed
  if (Test-Path -LiteralPath $AppDir) {
    $still = @(Get-Distros)
    $wslDir = Join-Path $AppDir 'wsl'
    $keepWsl = @()
    if (Test-Path -LiteralPath $wslDir) { $keepWsl = @(Get-ChildItem -LiteralPath $wslDir -Directory | Where-Object { $still -contains $_.Name }) }
    if ($WhatIf) { Say "would remove $AppDir$(if ($keepWsl) { ' (keeping the disk of: ' + (($keepWsl | ForEach-Object Name) -join ', ') + ')' })" }
    else {
      Get-ChildItem -LiteralPath $AppDir -Force | Where-Object { $_.Name -ne 'wsl' } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
      if (Test-Path -LiteralPath $wslDir) {
        Get-ChildItem -LiteralPath $wslDir -Force | Where-Object { @($keepWsl | ForEach-Object { $_.Name }) -notcontains $_.Name } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
      }
      if (-not $keepWsl) { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $AppDir }
      Say "removed $AppDir$(if ($keepWsl) { ' (kept the WSL disk of: ' + (($keepWsl | ForEach-Object Name) -join ', ') + ')' })"
    }
  }
  Say $(if ($WhatIf) { 'done (nothing changed).' } else { '完成。解除安裝結束。Done.' })
} catch {
  Write-Host "[siworld] ERROR: $($_.Exception.Message)" -ForegroundColor Red
  $code = 1
}
# keep the window open so the result can be read (the .bat closes it right after)
if (-not $Yes -or ($code -ne 0 -and -not $FromBat)) { try { Read-Host '按 Enter 關閉 / Press Enter to close' | Out-Null } catch {} }
if ($PSCommandPath) { exit $code }
