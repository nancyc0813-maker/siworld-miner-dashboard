<#
.SYNOPSIS
  SIWORLD Miner + Dashboard one-click installer for Windows (WSL2 + Ubuntu). Unsigned - see README.
.DESCRIPTION
  What it does, in order (nothing else):
   1. Checks your PC: Windows build, 64-bit, AVX2 (x86-64-v3), virtualization, RAM, disk.
   2. Enables WSL2 if missing (the ONLY step that needs administrator; a reboot may be needed,
      setup then resumes by itself via a one-time RunOnce entry) and installs Ubuntu (no Store login).
   3. Inside Ubuntu runs scripts/install.sh, which downloads the OFFICIAL miner from siworld.io over
      HTTPS and verifies the published SHA-256 (aborts on mismatch), then installs the dashboard.
   4. Adds a Startup-folder shortcut that keeps WSL alive, a desktop shortcut, and opens the dashboard
      at http://127.0.0.1:8787/ (loopback only).
  It never touches wallets/seeds/keys, never changes the firewall, Defender or UAC, adds no antivirus
  exclusions, opens no inbound ports and sends no telemetry.
.PARAMETER Check
  Dry run: run all checks and print the plan; change nothing, no admin needed.
.PARAMETER Uninstall
  Remove the dashboard, shortcuts and keepalive. Add -RemoveMiner to also stop/disable/delete the miner
  program (your miner data and any wallet files are never deleted).
.PARAMETER Yes
  Do not ask for confirmation (still never reboots without -Yes either).
#>
[CmdletBinding()]
param(
  [switch]$Check,
  [switch]$Uninstall,
  [switch]$RemoveMiner,
  [switch]$Yes,
  [switch]$Force,
  [switch]$NoOpen,
  [switch]$Resume,
  [string]$Stage = '',
  [string]$PresetAddress = '',
  [Alias('Profile')][ValidateSet('eco', 'balanced', 'max')][string]$ThrottleProfile = 'eco',
  [switch]$AutoStart,
  [string]$Distro = 'Ubuntu',
  [int]$Port = 8787
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

# PSScriptAnalyzer: Write-Host is intentional (interactive installer); unused-parameter warnings are false positives (parameters are read by nested functions).
# ---- build-time constants (scripts/build-release.sh rewrites these lines; do not edit by hand) ----
$script:PinnedRef = 'main'         # @PIN_REF   exact dashboard commit for release builds
$script:EmbeddedInstallB64 = ''    # @EMBED     base64 of scripts/install.sh for release builds
$script:BakedAddress = ''          # @PRESET    optional preset PUBLIC payout address
$script:BakedAutoStart = $false    # @AUTOSTART
# -------------------------------------------------------------------------------------------------
$script:Repo = 'https://github.com/nancyc0813-maker/siworld-miner-dashboard'
$script:RawBase = 'https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard'
$script:AppDir = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'SiworldDashboard' } else { 'SiworldDashboard' }
$script:StartupLnk = 'SIWORLD WSL keepalive.lnk'
$script:FullAddressRegex = '^sivf1[a-z2-7]{2037}$'

function Say([string]$m) { Write-Host "[siworld] $m" -ForegroundColor Cyan }
function Warn([string]$m) { Write-Host "[siworld] WARNING: $m" -ForegroundColor Yellow }
function Fail([string]$m) { Write-Host "[siworld] ERROR: $m" -ForegroundColor Red; throw $m }

function Test-FullAddress([string]$a) {
  if ([string]::IsNullOrWhiteSpace($a)) { return $false }
  return [regex]::IsMatch($a.Trim(), $script:FullAddressRegex)
}

function Get-LauncherName([string]$distro) {
  # Microsoft Store launcher executables: Ubuntu -> ubuntu.exe, Ubuntu-24.04 -> ubuntu2404.exe
  $n = $distro.ToLowerInvariant() -replace '[^a-z0-9]', ''
  if ($n -eq 'ubuntu') { return 'ubuntu.exe' }
  return "$n.exe"
}

function ConvertFrom-WslText([string]$s) {
  if ($null -eq $s) { return '' }
  return ($s -replace "`0", '' -replace "`r", '').Trim()
}

function Get-WslDistroList([string]$raw) {
  $t = ConvertFrom-WslText $raw
  if (-not $t) { return @() }
  return @($t -split "`n" | ForEach-Object { $_.Trim().TrimStart('*').Trim() } | Where-Object { $_ })
}

function Get-MemoryPlan([double]$ramGiB, [double]$wslGiB) {
  # Returns warning text (or '') following the miner requirement: Fast needs 12 GiB, Light 10 GiB.
  if ($wslGiB -lt 10) { return "WSL would get only $([math]::Round($wslGiB,1)) GiB; the miner needs at least 10 GiB (Light) or 12 GiB (Fast)." }
  if ($wslGiB -lt 12) { return "WSL would get $([math]::Round($wslGiB,1)) GiB: Fast mode (12 GiB) will not fit, Light mode (10 GiB) will be used." }
  return ''
}

function Test-Admin {
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function ConvertTo-NativeArgument([string]$a) {
  if ($a -eq '') { return '""' }
  if ($a -notmatch '[\s"]') { return $a }
  return '"' + ($a -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function ConvertFrom-NativeBytes([byte[]]$b) {
  # wsl.exe prints UTF-16LE (older builds) or UTF-8 (WSL_UTF8=1 / newer builds): detect by NUL bytes.
  if ($null -eq $b -or $b.Length -eq 0) { return '' }
  if ([Array]::IndexOf($b, [byte]0) -ge 0) { return ConvertFrom-WslText ([Text.Encoding]::Unicode.GetString($b)) }
  return ConvertFrom-WslText ([Text.Encoding]::UTF8.GetString($b))
}

function Invoke-Native {
  # Runs a program, returns @{Code; Text} (stdout+stderr as text; bytes decoded by ConvertFrom-NativeBytes).
  param([string]$File, [string[]]$ArgList)
  $psi = New-Object Diagnostics.ProcessStartInfo
  $psi.FileName = $File
  $psi.Arguments = (($ArgList | ForEach-Object { ConvertTo-NativeArgument $_ }) -join ' ')
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $p = [Diagnostics.Process]::Start($psi)
  $errMs = New-Object IO.MemoryStream
  $errTask = $p.StandardError.BaseStream.CopyToAsync($errMs)
  $outMs = New-Object IO.MemoryStream
  $p.StandardOutput.BaseStream.CopyTo($outMs)
  $errTask.Wait()
  $p.WaitForExit()
  $text = (ConvertFrom-NativeBytes $outMs.ToArray())
  $err = (ConvertFrom-NativeBytes $errMs.ToArray())
  if ($err) { $text = ($text + "`n" + $err).Trim() }
  return @{ Code = $p.ExitCode; Text = $text }
}

function Invoke-Wsl {
  param([string[]]$WslArgs)
  return (Invoke-Native -File 'wsl.exe' -ArgList $WslArgs)
}

function Invoke-WslUtf8 {
  param([string]$DistroName, [string]$User, [string[]]$Cmd)
  $a = @('-d', $DistroName)
  if ($User) { $a += @('-u', $User) }
  $a += @('--') + $Cmd
  return (Invoke-Native -File 'wsl.exe' -ArgList $a)
}

function Get-HostFact {
  $f = [ordered]@{}
  $os = Get-CimInstance Win32_OperatingSystem
  $f.Build = [int]$os.BuildNumber
  $f.Caption = $os.Caption
  $f.Is64 = [Environment]::Is64BitOperatingSystem
  $f.RamGiB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
  $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
  $f.Cpu = $cpu.Name.Trim()
  $f.VirtEnabled = $true
  try {
    $hv = (Get-CimInstance Win32_ComputerSystem).HypervisorPresent
    if (-not $hv -and $null -ne $cpu.VirtualizationFirmwareEnabled) { $f.VirtEnabled = [bool]$cpu.VirtualizationFirmwareEnabled }
  } catch { $f.VirtEnabled = $true }
  $f.Avx2 = $null
  try {
    Add-Type -Namespace Siw -Name Cpu -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool IsProcessorFeaturePresent(uint f);' -ErrorAction Stop
    $f.Avx2 = [bool][Siw.Cpu]::IsProcessorFeaturePresent(40)
  } catch { $f.Avx2 = $null }
  $drv = Get-PSDrive -Name ($env:SystemDrive.TrimEnd(':')) -ErrorAction SilentlyContinue
  $f.FreeGiB = if ($drv) { [math]::Round($drv.Free / 1GB, 1) } else { 0 }
  $wc = Join-Path $env:USERPROFILE '.wslconfig'
  $f.WslConfig = $wc
  $f.WslConfigExists = Test-Path $wc
  $f.WslMemGiB = [math]::Round($f.RamGiB / 2, 1)   # WSL default = 50% of RAM
  if ($f.WslConfigExists) {
    $m = Select-String -Path $wc -Pattern '^\s*memory\s*=\s*([0-9.]+)\s*(GB|MB)?' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($m) { $v = [double]$m.Matches[0].Groups[1].Value; if ($m.Matches[0].Groups[2].Value -eq 'MB') { $v = $v / 1024 }; $f.WslMemGiB = $v }
  }
  return $f
}

function Get-WslState([string]$distroName) {
  $s = [ordered]@{ Distros = @(); HasWslExe = $false; WslWorks = $false; DistroPresent = $false; SystemdOn = $null; User = '' }
  if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $s }
  $s.HasWslExe = $true
  $st = Invoke-Wsl @('--status')
  $l = Invoke-Wsl @('-l', '-q')
  if ($st.Code -eq 0 -or $l.Code -eq 0) { $s.WslWorks = $true }
  if ($l.Code -eq 0) { $s.Distros = @(Get-WslDistroList $l.Text); $s.DistroPresent = $s.Distros -contains $distroName }
  if ($s.DistroPresent) {
    $u = Invoke-WslUtf8 $distroName '' @('id', '-un')
    if ($u.Code -eq 0) { $s.User = $u.Text }
    $sd = Invoke-WslUtf8 $distroName '' @('test', '-d', '/run/systemd/system')
    $s.SystemdOn = ($sd.Code -eq 0)
  }
  return $s
}

function Confirm-Step([string]$q) {
  if ($Yes) { return $true }
  $a = Read-Host "$q [y/N]"
  return ($a -match '^(y|yes)$')
}

function Get-InstallScriptPath {
  $dest = Join-Path $env:TEMP 'siworld-install.sh'
  if ($script:EmbeddedInstallB64) {
    $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($script:EmbeddedInstallB64))
  } else {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $url = "$($script:RawBase)/$($script:PinnedRef)/scripts/install.sh"
    if (-not $url.StartsWith('https://')) { Fail 'refusing non-HTTPS URL' }
    Say "downloading installer script: $url"
    $text = (Invoke-WebRequest -UseBasicParsing -Uri $url).Content
  }
  $text = $text -replace "`r`n", "`n"
  [IO.File]::WriteAllText($dest, $text, (New-Object Text.UTF8Encoding($false)))
  return $dest
}

function Register-Resume {
  $dir = Join-Path $script:AppDir 'Setup'
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $copy = Join-Path $dir 'SIWORLD-Setup.ps1'
  Copy-Item -Force $PSCommandPath $copy
  $argLine = "-NoProfile -ExecutionPolicy Bypass -File `"$copy`" -Resume"
  if ($Yes) { $argLine += ' -Yes' }
  if ($PresetAddress) { $argLine += " -PresetAddress $PresetAddress" }
  if ($AutoStart -or $script:BakedAutoStart) { $argLine += ' -AutoStart' }
  $argLine += " -ThrottleProfile $ThrottleProfile -Distro $Distro -Port $Port"
  New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'SiworldSetup' -Value "powershell.exe $argLine" -PropertyType String -Force | Out-Null
  Say 'registered a one-time RunOnce entry: setup will continue after you sign in again'
}

function Enable-WslFeature {
  # Stage run as administrator: ONLY enables WSL2, installs no distro.
  $r = Invoke-Wsl @('--install', '--no-distribution')
  Write-Host $r.Text
  $needReboot = ($r.Text -match 'restart|reboot') -or ($r.Code -eq 3010)
  $marker = Join-Path $env:TEMP 'siworld-wsl-stage.txt'
  Set-Content -Path $marker -Value $(if ($needReboot) { 'reboot' } else { 'ok' })
  if ($r.Code -ne 0 -and $r.Code -ne 3010 -and -not $needReboot) { Set-Content -Path $marker -Value "fail:$($r.Code)" }
}

function Invoke-AdminStage {
  if (Test-Admin) { Enable-WslFeature; return }
  Say 'a Windows administrator prompt (UAC) will appear: it is only used to enable the WSL2 feature'
  $marker = Join-Path $env:TEMP 'siworld-wsl-stage.txt'
  Remove-Item -Force -ErrorAction SilentlyContinue $marker
  $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Stage', 'EnableWsl')
  Start-Process -FilePath 'powershell.exe' -ArgumentList $a -Verb RunAs -Wait
}

function Show-Plan($f, $w, [string]$preset) {
  Say "PC: $($f.Caption) build $($f.Build), $($f.Cpu), RAM $($f.RamGiB) GiB, free disk $($f.FreeGiB) GiB"
  $steps = New-Object System.Collections.Generic.List[string]
  if (-not $w.WslWorks) { $steps.Add('enable WSL2 (administrator prompt; a restart may be required, setup then resumes)') }
  if (-not $w.DistroPresent) { $steps.Add("install $Distro for WSL (creates a Linux user 'siworld' without password; no Windows changes)") }
  if (-not $w.DistroPresent -or $w.SystemdOn -eq $false) { $steps.Add('turn on systemd in /etc/wsl.conf inside that distro (needed for services)') }
  if (-not $f.WslConfigExists -and $f.RamGiB -ge 13) { $steps.Add("create $($f.WslConfig) giving WSL $([math]::Min([math]::Floor($f.RamGiB - 3), 14)) GiB (only because no file exists)") }
  $steps.Add('inside WSL: download the OFFICIAL miner from siworld.io (HTTPS) and verify its SHA-256 (abort on mismatch)')
  $steps.Add('inside WSL: install the dashboard from the pinned source and the systemd --user services')
  if ($preset) { $steps.Add("preset PUBLIC payout address $($preset.Substring(0,10))...$($preset.Substring($preset.Length-6)) with profile $ThrottleProfile") }
  else { $steps.Add('no address preset: the dashboard first-run wizard asks for YOUR OWN sivf1 address') }
  if ($preset -and ($AutoStart -or $script:BakedAutoStart)) { $steps.Add('enable + start the miner (it will also start at boot)') } else { $steps.Add('the miner is NOT started until you press Start in the wizard') }
  $steps.Add("add Startup shortcut '$($script:StartupLnk)' (keeps WSL alive) and a desktop shortcut")
  $steps.Add("open http://127.0.0.1:$Port/ (loopback only)")
  Say 'PLAN:'
  $i = 1; foreach ($s in $steps) { Write-Host ("   {0}. {1}" -f $i, $s); $i++ }
  Say 'NOT done by this installer: firewall/Defender/UAC changes, antivirus exclusions, inbound ports, telemetry, wallet/seed handling.'
}

function Invoke-Uninstall {
  Say 'uninstalling (miner data and wallet files are never deleted)'
  $lnk = Join-Path ([Environment]::GetFolderPath('Startup')) $script:StartupLnk
  Remove-Item -Force -ErrorAction SilentlyContinue $lnk
  $desk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'SIWORLD Miner Dashboard.lnk'
  Remove-Item -Force -ErrorAction SilentlyContinue $desk
  Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'SiworldSetup' -ErrorAction SilentlyContinue
  $w = Get-WslState $Distro
  if (-not $w.DistroPresent -and -not $PSBoundParameters.ContainsKey('Distro')) {
    $alt = @($w.Distros | Where-Object { $_ -like 'Ubuntu*' }) | Select-Object -First 1
    if ($alt) { $script:Distro = $alt; $w = Get-WslState $Distro }
  }
  if ($w.DistroPresent) {
    $sh = 'bash "$HOME/.local/share/siworld-dashboard/app/scripts/uninstall.sh" || true'
    if ($RemoveMiner) {
      $sh += '; export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user disable --now siworld-miner.service 2>/dev/null || true; rm -f "$HOME/.config/systemd/user/siworld-miner.service" "$HOME/.local/bin/siworld-miner"'
    }
    $u = if ($w.User -and $w.User -ne 'root') { $w.User } else { 'siworld' }
    $r = Invoke-WslUtf8 $Distro $u @('bash', '-c', $sh)
    Write-Host $r.Text
  }
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $script:AppDir
  Say 'done. WSL/Ubuntu were left installed (remove with: wsl --unregister Ubuntu - this deletes that distro).'
}

function Main {
  if ($Stage -eq 'EnableWsl') { Enable-WslFeature; return }
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  if ($Uninstall) { Invoke-Uninstall; return }

  $preset = if ($PresetAddress) { $PresetAddress.Trim() } else { $script:BakedAddress }
  if ($preset -and -not (Test-FullAddress $preset)) { Fail 'the preset address is not a full public sivf1 address. Never pass recovery words or keys here.' }
  $autostart = [bool]($AutoStart -or $script:BakedAutoStart)

  Say "SIWORLD installer (source ref: $($script:PinnedRef))"
  $f = Get-HostFact
  $block = @()
  if ($f.Build -lt 19041) { $block += "Windows build $($f.Build) is too old for WSL2 (need 19041+, i.e. Windows 10 2004 or newer)." }
  if (-not $f.Is64) { $block += 'a 64-bit Windows is required.' }
  if ($f.Avx2 -eq $false) { $block += 'this CPU has no AVX2 (x86-64-v3), which the official miner requires.' }
  if ($null -eq $f.Avx2) { Warn 'could not verify AVX2; the Linux installer will check again inside WSL.' }
  if (-not $f.VirtEnabled) { $block += 'hardware virtualization looks disabled in BIOS/UEFI; enable it (Intel VT-x / AMD-V) for WSL2.' }
  if ($f.FreeGiB -lt 15) { $block += "only $($f.FreeGiB) GiB free on $env:SystemDrive; at least 15 GiB are needed." }
  $mw = Get-MemoryPlan $f.RamGiB $(if ($f.WslConfigExists -or $f.RamGiB -lt 13) { $f.WslMemGiB } else { [math]::Min([math]::Floor($f.RamGiB - 3), 14) })
  if ($f.RamGiB -lt 10) { $block += "only $($f.RamGiB) GiB RAM; the miner needs at least 10 GiB." }
  elseif ($mw) { Warn $mw }
  if ($block.Count -gt 0) {
    foreach ($b in $block) { Warn $b }
    if (-not $Force) { Fail 'checks failed (use -Force to continue anyway, not recommended)' }
  } else { Say 'hardware checks passed' }

  $w = Get-WslState $Distro
  if (-not $w.DistroPresent -and -not $PSBoundParameters.ContainsKey('Distro')) {
    $alt = @($w.Distros | Where-Object { $_ -like 'Ubuntu*' }) | Select-Object -First 1
    if ($alt) { Say "using the existing distro '$alt'"; $script:Distro = $alt; $w = Get-WslState $Distro }
  }
  Show-Plan $f $w $preset
  if ($Check) { Say 'check mode: nothing was changed.'; return }
  if (-not $Resume -and -not (Confirm-Step 'Continue with the installation?')) { Say 'cancelled.'; return }

  # ---- WSL2 feature (admin only here) ----
  if (-not $w.WslWorks) {
    Invoke-AdminStage
    $marker = Join-Path $env:TEMP 'siworld-wsl-stage.txt'
    $res = if (Test-Path $marker) { (Get-Content $marker -Raw).Trim() } else { 'unknown' }
    if ($res -like 'fail:*') { Fail "enabling WSL failed ($res). Try running 'wsl --install --no-distribution' in an administrator PowerShell." }
    if ($res -eq 'reboot' -or $res -eq 'unknown') {
      Register-Resume
      Say 'Windows must restart to finish enabling WSL2.'
      if (Confirm-Step 'Restart now? (save your work first)') { Restart-Computer -Force } else { Say 'please restart Windows yourself; setup resumes when you sign in.' }
      return
    }
    $w = Get-WslState $Distro
    if (-not $w.WslWorks) { Register-Resume; Fail 'WSL is not ready yet; restart Windows, setup will resume.' }
  }

  # optional .wslconfig (only if none exists and nothing is running)
  if (-not $f.WslConfigExists -and $f.RamGiB -ge 13) {
    $running = Invoke-Wsl @('-l', '--running', '-q')
    if (-not (Get-WslDistroList $running.Text) -or $running.Code -ne 0) {
      $gib = [math]::Min([math]::Floor($f.RamGiB - 3), 14)
      Set-Content -Path $f.WslConfig -Value "[wsl2]`r`nmemory=${gib}GB`r`n" -Encoding ASCII
      Say "created $($f.WslConfig): WSL memory limit ${gib} GiB"
    } else { Warn "WSL is running; not creating $($f.WslConfig). The default (50% of RAM) may be too small for the miner." }
  }

  # ---- distro ----
  if (-not $w.DistroPresent) {
    Say "installing $Distro (this downloads about 300 MB)"
    $r = Invoke-Wsl @('--install', '-d', $Distro, '--no-launch')
    if ($r.Code -ne 0) { Warn $r.Text; $r = Invoke-Wsl @('--install', '-d', $Distro, '--no-launch', '--web-download') }
    if ($r.Code -ne 0) { Fail "could not install $Distro`: $($r.Text)" }
    $launcher = Get-LauncherName $Distro
    if (-not (Get-Command $launcher -ErrorAction SilentlyContinue)) { Start-Sleep -Seconds 5 }
    if (Get-Command $launcher -ErrorAction SilentlyContinue) {
      $ErrorActionPreference = 'Continue'
      & $launcher install --root | Out-Host
      $ErrorActionPreference = 'Stop'
    } else { Fail "$launcher not found after install; open '$Distro' once from the Start menu, then re-run this installer." }
    $w = Get-WslState $Distro
    if (-not $w.DistroPresent) { Fail "$Distro did not register." }
  }

  # ---- Linux user, systemd, packages (root inside the distro, no Windows rights) ----
  $user = $w.User
  $rootSetup = @'
set -e
U="$1"
if [ "$U" = "root" ] || [ -z "$U" ]; then
  U=siworld
  id "$U" >/dev/null 2>&1 || useradd -m -s /bin/bash "$U"
fi
need=""
for c in python3 curl tar sha256sum; do command -v "$c" >/dev/null || need="$need $c"; done
if [ -n "$need" ]; then export DEBIAN_FRONTEND=noninteractive; apt-get update -qq && apt-get install -y -qq python3 curl ca-certificates tar coreutils >/dev/null; fi
command -v git >/dev/null || { export DEBIAN_FRONTEND=noninteractive; apt-get install -y -qq git >/dev/null 2>&1 || true; }
touch /etc/wsl.conf
grep -q '^\[boot\]' /etc/wsl.conf || printf '\n[boot]\nsystemd=true\n' >> /etc/wsl.conf
grep -q '^systemd *= *true' /etc/wsl.conf || sed -i '/^\[boot\]/a systemd=true' /etc/wsl.conf
if ! grep -q '^default *=' /etc/wsl.conf; then
  grep -q '^\[user\]' /etc/wsl.conf || printf '\n[user]\n' >> /etc/wsl.conf
  sed -i "/^\[user\]/a default=$U" /etc/wsl.conf
fi
echo "$U"
'@
  $rsPath = Join-Path $env:TEMP 'siworld-rootsetup.sh'
  [IO.File]::WriteAllText($rsPath, ($rootSetup -replace "`r`n", "`n"), (New-Object Text.UTF8Encoding($false)))
  $lin = (Invoke-Wsl @('-d', $Distro, '-u', 'root', '--', 'wslpath', '-a', $rsPath)).Text
  $rr = Invoke-WslUtf8 $Distro 'root' @('bash', $lin, $user)
  if ($rr.Code -ne 0) { Fail "preparing $Distro failed: $($rr.Text)" }
  $user = ($rr.Text -split "`n" | Select-Object -Last 1).Trim()
  [void](Invoke-Wsl @('--terminate', $Distro))
  Start-Sleep -Seconds 2
  # restart (starts systemd), enable linger, wait for the user manager
  [void](Invoke-WslUtf8 $Distro 'root' @('bash', '-c', "loginctl enable-linger $user || true"))
  $ready = $false
  for ($i = 0; $i -lt 30 -and -not $ready; $i++) {
    $t = Invoke-WslUtf8 $Distro $user @('bash', '-c', 'export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user show-environment >/dev/null 2>&1')
    if ($t.Code -eq 0) { $ready = $true } else { Start-Sleep -Seconds 2 }
  }
  if (-not $ready) { Warn 'systemd user session is not ready; services may be skipped (open Ubuntu once and re-run).' }

  # ---- Linux installer ----
  $inst = Get-InstallScriptPath
  $linInst = (Invoke-Wsl @('-d', $Distro, '-u', $user, '--', 'wslpath', '-a', $inst)).Text
  $envMap = [ordered]@{ SIWDASH_REF = $script:PinnedRef; SIWDASH_PORT = "$Port" }
  if ($preset) { $envMap.SIWDASH_PRESET_ADDRESS = $preset; $envMap.SIWDASH_PROFILE = $ThrottleProfile; if ($autostart) { $envMap.SIWDASH_AUTOSTART = '1' } }
  foreach ($k in $envMap.Keys) { Set-Item -Path "Env:$k" -Value $envMap[$k] }
  $env:WSLENV = (($envMap.Keys) -join ':')
  Say 'running the Linux installer inside WSL (official miner download + SHA-256 verification)'
  $ErrorActionPreference = 'Continue'
  & wsl.exe -d $Distro -u $user -- bash -c "export XDG_RUNTIME_DIR=/run/user/`$(id -u); exec bash '$linInst'" | Out-Host
  $ErrorActionPreference = 'Stop'
  if ($LASTEXITCODE -ne 0) { Fail 'the Linux installer reported an error (see above). Nothing unverified was installed.' }
  Remove-Item -Force -ErrorAction SilentlyContinue $inst, $rsPath

  # ---- Windows side: keepalive + shortcut ----
  $startup = [Environment]::GetFolderPath('Startup')
  $ws = New-Object -ComObject WScript.Shell
  $k = $ws.CreateShortcut((Join-Path $startup $script:StartupLnk))
  $k.TargetPath = Join-Path $env:SystemRoot 'System32\conhost.exe'
  $k.Arguments = "--headless wsl.exe -d $Distro -u $user --exec /usr/bin/sleep infinity"
  $k.WindowStyle = 7
  $k.Description = 'Keeps WSL (and the SIWORLD miner/dashboard services) running after sign-in'
  $k.Save()
  Say "keepalive added to Startup: $($script:StartupLnk)"
  Start-Process -WindowStyle Hidden -FilePath (Join-Path $env:SystemRoot 'System32\conhost.exe') -ArgumentList "--headless wsl.exe -d $Distro -u $user --exec /usr/bin/sleep infinity"

  $appWin = (Invoke-Wsl @('-d', $Distro, '-u', $user, '--', 'wslpath', '-w', "/home/$user/.local/share/siworld-dashboard/app/windows")).Text
  $tmpWin = Join-Path $env:TEMP 'siworld-shortcut'
  New-Item -ItemType Directory -Force -Path $tmpWin | Out-Null
  foreach ($n in 'install-shortcut.ps1', 'siworld-dashboard.ico') { Copy-Item -Force (Join-Path $appWin $n) $tmpWin }
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $tmpWin 'install-shortcut.ps1') -Port $Port -Distro $Distro | Out-Host
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmpWin

  $url = "http://127.0.0.1:$Port/"
  $up = $false
  for ($i = 0; $i -lt 30 -and -not $up; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 ($url + 'healthz') | Out-Null; $up = $true } catch { Start-Sleep -Seconds 1 }
  }
  if ($up) { Say "dashboard is healthy: $url" } else { Warn "dashboard did not answer yet at $url (use the desktop shortcut)" }
  if (-not $NoOpen) { Start-Process $url }
  Say 'finished.'
}

if (-not $env:SIWORLD_SETUP_LIB) {
  try { Main } catch { Write-Host "[siworld] stopped: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
}
