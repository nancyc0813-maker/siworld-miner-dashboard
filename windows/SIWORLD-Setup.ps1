<#
.SYNOPSIS
  SIWORLD Miner + Dashboard one-click installer for Windows (WSL2 + Ubuntu). Unsigned - see README.
.DESCRIPTION
  What it does, in order (nothing else):
   1. Checks your PC: Windows build, 64-bit, AVX2 (x86-64-v3), virtualization, RAM, disk.
   2. Enables WSL2 if missing (the ONLY step that needs administrator; a reboot may be needed,
      setup then resumes by itself after you sign in) and installs Ubuntu (no Store login).
   3. Inside Ubuntu runs scripts/install.sh, which downloads the OFFICIAL miner from siworld.io over
      HTTPS and verifies the published SHA-256 (aborts on mismatch), then installs the dashboard.
   4. Adds a Startup keep-alive, Desktop and Start Menu "SIWORLD 礦機" app shortcuts, and opens the
      dashboard in a standalone app window at http://127.0.0.1:8787/ (loopback only).
  It never touches wallets/seeds/keys, never changes the firewall, Defender or UAC unless you pass
  -AddDefenderExclusion (opt-in, miner path only), opens no inbound ports and sends no telemetry.
  Re-runs are idempotent: a half-finished install can be started again and will continue.
.PARAMETER Check
  Dry run: run all checks and print the plan; change nothing, no admin needed.
.PARAMETER Uninstall
  Remove the dashboard, shortcuts and keepalive. Add -RemoveMiner to also stop/disable/delete the miner
  program (your miner data and any wallet files are never deleted).
.PARAMETER Yes
  Accepted for compatibility. The installer is non-interactive by default (no [y/N] prompts).
  It never reboots the PC by itself.
.PARAMETER NoMine
  Install and configure everything (miner downloaded and verified, preset address written) but never
  enable or start the miner, even in a preset build. Used for testing.
.PARAMETER AddDefenderExclusion
  Opt-in. After a successful install, requests one UAC prompt to add a narrowly scoped Microsoft
  Defender exclusion for the miner executable only (the WSL path). Off by default; nothing is added
  unless you pass this switch. See the README.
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
  [switch]$AddDefenderExclusion,
  [string]$PresetAddress = '',
  [Alias('Profile')][ValidateSet('eco', 'balanced', 'max')][string]$ThrottleProfile = 'eco',
  [switch]$AutoStart,
  [switch]$NoMine,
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
$script:ResumeTask = 'SIWORLD-Setup-Resume'
$script:KeepaliveTask = 'SIWORLD-WSL-keepalive'
$script:FullAddressRegex = '^sivf1[a-z2-7]{2037}$'
$script:LogPath = Join-Path $(if ($env:USERPROFILE) { $env:USERPROFILE } elseif ($env:TEMP) { $env:TEMP } elseif ($env:TMPDIR) { $env:TMPDIR } else { [IO.Path]::GetTempPath() }) 'SIWORLD-install.log'
$script:SelfPath = $PSCommandPath
$script:FromBat = ($env:SIWORLD_FROM_BAT -eq '1')
$script:TranscriptStarted = $false
$script:BoundParams = @{} + $PSBoundParameters
$script:SetupMutex = $null
$script:BrokenDistros = @()
$script:WslConfigAdded = @()

function Get-SiworldAppShortcutName {
  # "SIWORLD 礦機" from code points so Windows PowerShell 5.1 can parse this file without a UTF-8 BOM.
  return ('SIWORLD ' + [char]0x7926 + [char]0x6A5F)
}

function Get-UserDesktopPath {
  try {
    $p = (New-Object -ComObject Shell.Application).NameSpace('shell:Desktop').Self.Path
    if ($p) { return $p }
  } catch {}
  return [Environment]::GetFolderPath('Desktop')
}

function Get-StartMenuProgramsPath {
  try {
    $p = (New-Object -ComObject Shell.Application).NameSpace('shell:Programs').Self.Path
    if ($p) { return $p }
  } catch {}
  return [Environment]::GetFolderPath('Programs')
}

function Get-Ps64 {
  # Always the 64-bit host. 32-bit PowerShell sees System32 as SysWOW64; sysnative reaches the real one.
  if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $p = Join-Path $env:SystemRoot 'sysnative\WindowsPowerShell\v1.0\powershell.exe'
    if (Test-Path -LiteralPath $p) { return $p }
  }
  return (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe')
}

function Write-SiworldLog([string]$level, [string]$m) {
  $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $level, $m
  if ($script:TranscriptStarted) {
    # Start-Transcript holds the log open in Windows PowerShell 5.1 (Add-Content fails); the transcript
    # already records Write-Host output, so only echo lines that were not printed (errors / stack traces).
    if ($level -eq 'ERROR') { Write-Host $line -ForegroundColor DarkGray }
    return
  }
  try { Add-Content -LiteralPath $script:LogPath -Value $line -Encoding UTF8 } catch {}
}

function Say([string]$m) { Write-Host "[siworld] $m" -ForegroundColor Cyan; Write-SiworldLog 'INFO' $m }
function Warn([string]$m) { Write-Host "[siworld] WARNING: $m" -ForegroundColor Yellow; Write-SiworldLog 'WARN' $m }
function Fail([string]$m) { Write-Host "[siworld] ERROR: $m" -ForegroundColor Red; Write-SiworldLog 'ERROR' $m; throw $m }

function Test-FullAddress([string]$a) {
  if ([string]::IsNullOrWhiteSpace($a)) { return $false }
  return [regex]::IsMatch($a.Trim(), $script:FullAddressRegex)
}

function ConvertFrom-WslText([string]$s) {
  if ($null -eq $s) { return '' }
  return ($s -replace "`0", '' -replace "`r", '' -replace [char]0xFEFF, '').Trim()
}

function Get-WslDistroName([string]$raw) {
  $t = ConvertFrom-WslText $raw
  $names = New-Object System.Collections.Generic.List[string]
  if ($t) {
    foreach ($line in ($t -split "`n")) {
      $n = $line.Trim().TrimStart('*').Trim() -replace [char]0xFEFF, ''
      if ($n -and $n -match '^[A-Za-z0-9][A-Za-z0-9._-]*$') { [void]$names.Add($n) }
    }
  }
  # Callers should wrap with @(...): an empty list unrolls to $null, @() turns that into a 0-length array.
  return @($names)
}

function Resolve-WslUbuntuName([string[]]$distros, [string]$preferred) {
  # distros found broken in this run (listed but not startable) are never picked again
  $distros = @($distros | Where-Object { $_ -and ($script:BrokenDistros -notcontains $_) })
  if (-not $distros) { return $preferred }
  if ($preferred -and ($distros -contains $preferred)) { return $preferred }
  if (-not $preferred -or $preferred -like 'Ubuntu*') {
    foreach ($n in @('Ubuntu', 'Ubuntu-24.04', 'Ubuntu-22.04', 'Ubuntu-20.04')) {
      if ($distros -contains $n) { return $n }
    }
    $alt = @($distros | Where-Object { $_ -like 'Ubuntu*' }) | Select-Object -First 1
    if ($alt) { return [string]$alt }
  }
  return $preferred
}

function Get-MemoryPlan([double]$ramGiB, [double]$wslGiB) {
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

function ConvertFrom-NativeByteArray([byte[]]$b) {
  # wsl.exe prints UTF-16LE (older builds) or UTF-8 (WSL_UTF8=1 / newer builds): detect by NUL bytes.
  if ($null -eq $b -or $b.Length -eq 0) { return '' }
  if ([Array]::IndexOf($b, [byte]0) -ge 0) { return ConvertFrom-WslText ([Text.Encoding]::Unicode.GetString($b)) }
  return ConvertFrom-WslText ([Text.Encoding]::UTF8.GetString($b))
}

function Invoke-Native {
  param([string]$File, [string[]]$ArgList, [int]$TimeoutSec = 0)
  $psi = New-Object Diagnostics.ProcessStartInfo
  $psi.FileName = $File
  $psi.Arguments = (($ArgList | ForEach-Object { ConvertTo-NativeArgument $_ }) -join ' ')
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  if ($File -match '(?i)wsl(\.exe)?$') {
    try { $psi.EnvironmentVariables['WSL_UTF8'] = '1' } catch {}
  }
  $p = [Diagnostics.Process]::Start($psi)
  $errMs = New-Object IO.MemoryStream
  $errTask = $p.StandardError.BaseStream.CopyToAsync($errMs)
  $outMs = New-Object IO.MemoryStream
  $outTask = $p.StandardOutput.BaseStream.CopyToAsync($outMs)
  if ($TimeoutSec -gt 0) {
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
      try { $p.Kill() } catch {}
      try { [void]$p.WaitForExit(8000) } catch {}
      return @{ Code = -1; Text = "timed out after ${TimeoutSec}s" }
    }
  } else {
    $p.WaitForExit()
  }
  try { [void]$outTask.Wait(2000) } catch {}
  try { [void]$errTask.Wait(2000) } catch {}
  $text = (ConvertFrom-NativeByteArray $outMs.ToArray())
  $err = (ConvertFrom-NativeByteArray $errMs.ToArray())
  if ($err) { $text = ($text + "`n" + $err).Trim() }
  return @{ Code = $p.ExitCode; Text = $text }
}

function Invoke-Wsl {
  param([string[]]$WslArgs, [int]$TimeoutSec = 0)
  return (Invoke-Native -File 'wsl.exe' -ArgList $WslArgs -TimeoutSec $TimeoutSec)
}

function Invoke-WslUtf8 {
  param([string]$DistroName, [string]$User, [string[]]$Cmd, [int]$TimeoutSec = 0)
  $a = @('-d', $DistroName)
  if ($User) { $a += @('-u', $User) }
  # --exec (not --): '--' hands the rest to the Linux login shell, which strips the backslashes of
  # Windows paths (C:\Users\x -> C:Usersx) and expands $ in arguments. --exec passes argv verbatim.
  $a += @('--cd', '~', '--exec') + $Cmd
  return (Invoke-Native -File 'wsl.exe' -ArgList $a -TimeoutSec $TimeoutSec)
}

function Test-WslRoot([string]$name) {
  if (-not $name) { return $false }
  $r = Invoke-WslUtf8 $name 'root' @('true') -TimeoutSec 60
  return ($r.Code -eq 0)
}

function Wait-WslDistro([string]$preferred, [int]$Seconds = 60) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  do {
    $l = Invoke-Wsl @('-l', '-q') -TimeoutSec 30
    $names = @(Get-WslDistroName $l.Text)
    $hit = Resolve-WslUbuntuName $names $preferred
    if ($hit -and ($names -contains $hit)) { return $hit }
    Start-Sleep -Seconds 2
  } while ((Get-Date) -lt $deadline)
  return $null
}

function Test-TcpPortFree([int]$portNum) {
  try {
    $l = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $portNum)
    $l.Start()
    $l.Stop()
    return $true
  } catch { return $false }
}

function Test-SiworldDashboardUp([int]$portNum) {
  try {
    $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 ("http://127.0.0.1:{0}/healthz" -f $portNum)
    return ($r.StatusCode -eq 200 -and $r.Content -match '"ok"\s*:\s*true')
  } catch { return $false }
}

function Resolve-DashboardPort([int]$preferred) {
  if ($preferred -lt 1) { $preferred = 8787 }
  if (Test-TcpPortFree $preferred) { return $preferred }
  # Re-run: the port is busy because OUR dashboard is already serving it. Keep it.
  if (Test-SiworldDashboardUp $preferred) { Say "the SIWORLD dashboard is already running on port $preferred; keeping it"; return $preferred }
  for ($p = 8788; $p -le 8799; $p++) {
    if ($p -ne $preferred -and (Test-TcpPortFree $p)) {
      Warn "port $preferred is already in use; the dashboard will use http://127.0.0.1:$p/ instead"
      return $p
    }
  }
  Fail "ports $preferred and 8788-8799 are all in use. Stop the other program, or re-run with -Port <free-port>."
}

function Unblock-SiworldFile([string]$path) {
  if (-not $path -or -not (Test-Path -LiteralPath $path)) { return }
  try { Unblock-File -LiteralPath $path -ErrorAction SilentlyContinue } catch {}
  try {
    $s = Get-Item -LiteralPath $path -Stream Zone.Identifier -ErrorAction SilentlyContinue
    if ($s) { Remove-Item -LiteralPath ($path + ':Zone.Identifier') -Force -ErrorAction SilentlyContinue }
  } catch {}
}

function Get-HostFact {
  $f = [ordered]@{}
  $os = Get-CimInstance Win32_OperatingSystem
  $f.Build = [int]$os.BuildNumber
  $f.Caption = $os.Caption
  $f.Is64 = [Environment]::Is64BitOperatingSystem
  $f.Is64Process = [Environment]::Is64BitProcess
  $f.RamGiB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
  $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
  $f.Cpu = $cpu.Name.Trim()
  $f.VirtEnabled = $null
  $f.HypervisorPresent = $null
  try {
    $cs = Get-CimInstance Win32_ComputerSystem
    $f.HypervisorPresent = [bool]$cs.HypervisorPresent
    if ($f.HypervisorPresent) { $f.VirtEnabled = $true }
    elseif ($null -ne $cpu.VirtualizationFirmwareEnabled) { $f.VirtEnabled = [bool]$cpu.VirtualizationFirmwareEnabled }
  } catch {}
  $f.Avx2 = $null
  try {
    Add-Type -Namespace Siw -Name Cpu -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool IsProcessorFeaturePresent(uint f);' -ErrorAction Stop
    $f.Avx2 = [bool][Siw.Cpu]::IsProcessorFeaturePresent(40)
  } catch { $f.Avx2 = $null }
  $drv = Get-PSDrive -Name ($env:SystemDrive.TrimEnd(':')) -ErrorAction SilentlyContinue
  $f.FreeGiB = if ($drv) { [math]::Round($drv.Free / 1GB, 1) } else { 0 }
  $wc = Join-Path $env:USERPROFILE '.wslconfig'
  $f.WslConfig = $wc
  $f.WslConfigExists = Test-Path -LiteralPath $wc
  $f.WslMemGiB = [math]::Round($f.RamGiB / 2, 1)   # WSL default = 50% of RAM
  if ($f.WslConfigExists) {
    $m = Select-String -LiteralPath $wc -Pattern '^\s*memory\s*=\s*([0-9.]+)\s*(GB|MB)?' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($m) { $v = [double]$m.Matches[0].Groups[1].Value; if ($m.Matches[0].Groups[2].Value -eq 'MB') { $v = $v / 1024 }; $f.WslMemGiB = $v }
  }
  return $f
}

function Get-WslState([string]$distroName) {
  $s = [ordered]@{ Distros = @(); HasWslExe = $false; WslWorks = $false; DistroPresent = $false; ResolvedName = $distroName; SystemdOn = $null; User = ''; RootOk = $false; Version = $null }
  if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $s }
  $s.HasWslExe = $true
  $st = Invoke-Wsl @('--status') -TimeoutSec 30
  $l = Invoke-Wsl @('-l', '-q') -TimeoutSec 30
  if ($st.Code -eq 0 -or $l.Code -eq 0) { $s.WslWorks = $true }
  if ($l.Code -eq 0 -or $l.Text) { $s.Distros = @(Get-WslDistroName $l.Text) }
  $resolved = Resolve-WslUbuntuName $s.Distros $distroName
  $s.ResolvedName = $resolved
  $s.DistroPresent = ($resolved -and ($s.Distros -contains $resolved))
  if ($s.DistroPresent) {
    $s.RootOk = Test-WslRoot $resolved
    if ($s.RootOk) {
      $u = Invoke-WslUtf8 $resolved 'root' @('bash', '-c', 'U=""; if [ -f /etc/wsl.conf ]; then U=$(awk -F= "/^\\[user\\]/{s=1;next} /^\\[/{s=0} s && \$1 ~ /^ *default */{gsub(/ /,\"\",\$2); print \$2; exit}" /etc/wsl.conf); fi; if [ -z "$U" ] || [ "$U" = "root" ]; then if id siworld >/dev/null 2>&1; then U=siworld; else U=root; fi; fi; printf "%s" "$U"') -TimeoutSec 60
      if ($u.Code -eq 0 -and $u.Text) { $s.User = ($u.Text -split "`n" | Select-Object -Last 1).Trim() }
      $sd = Invoke-WslUtf8 $resolved 'root' @('test', '-d', '/run/systemd/system') -TimeoutSec 30
      $s.SystemdOn = ($sd.Code -eq 0)
    }
    $lv = Invoke-Wsl @('-l', '-v') -TimeoutSec 30
    if ($lv.Text -match [regex]::Escape($resolved) + '\s+\w+\s+1\b') { $s.Version = 1 }
    elseif ($lv.Text -match [regex]::Escape($resolved) + '\s+\w+\s+2\b') { $s.Version = 2 }
  }
  return $s
}

function Merge-WslConfigIdleTimeout([string]$path, [string]$memoryLine) {
  # Merge idle-timeout keys so WSL does not shut the distro/VM down after a short idle period.
  # Never overwrites an existing memory= (or other) setting the user already has.
  $orig = ''
  if (Test-Path -LiteralPath $path) { $orig = [IO.File]::ReadAllText($path) }
  $t = $orig
  if ($memoryLine -and $t -notmatch '(?im)^\s*memory\s*=') {
    if ($t -notmatch '(?im)^\[wsl2\]') { $t = $t.TrimEnd() + "`r`n[wsl2]`r`n" }
    $t = $t + $(if ($t -notmatch "`n$") { "`r`n" } else { '' }) + $memoryLine + "`r`n"
  }
  if ($t -notmatch '(?im)^\[general\]') { $t = $t.TrimEnd() + "`r`n[general]`r`n" }
  if ($t -notmatch '(?im)^\s*instanceIdleTimeout\s*=') {
    $t = [regex]::Replace($t, '(?im)^\[general\]\s*$', "[general]`r`ninstanceIdleTimeout=-1", 1)
  }
  if ($t -notmatch '(?im)^\[wsl2\]') { $t = $t.TrimEnd() + "`r`n[wsl2]`r`n" }
  if ($t -notmatch '(?im)^\s*vmIdleTimeout\s*=') {
    $t = [regex]::Replace($t, '(?im)^\[wsl2\]\s*$', "[wsl2]`r`nvmIdleTimeout=-1", 1)
  }
  $t = $t.TrimEnd() + "`r`n"
  if ($t -ne $orig) {
    foreach ($k in @('memory', 'instanceIdleTimeout', 'vmIdleTimeout')) {
      if (($orig -notmatch "(?im)^\s*$k\s*=") -and ($t -match "(?im)^\s*($k\s*=.*)$")) { $script:WslConfigAdded += $Matches[1].Trim() }
    }
    [IO.File]::WriteAllText($path, $t, [Text.UTF8Encoding]::new($false))
    return $true
  }
  return $false
}

function Save-SelfToAppDir {
  $dir = Join-Path $script:AppDir 'Setup'
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $dest = Join-Path $dir 'SIWORLD-Setup.ps1'
  $same = $false
  try { $same = ($PSCommandPath -and ([IO.Path]::GetFullPath($PSCommandPath) -eq [IO.Path]::GetFullPath($dest))) } catch {}
  if ($same) {
    # already running from the saved copy (resume after reboot): nothing to copy
  } elseif ($PSCommandPath -and (Test-Path -LiteralPath $PSCommandPath)) {
    Copy-Item -Force -LiteralPath $PSCommandPath $dest
  } elseif ($script:SelfPath -and (Test-Path -LiteralPath $script:SelfPath)) {
    Copy-Item -Force -LiteralPath $script:SelfPath $dest
  } elseif ($script:SourceText) {
    $utf8 = New-Object Text.UTF8Encoding $true
    [IO.File]::WriteAllText($dest, $script:SourceText, $utf8)
  } else {
    return $null
  }
  Unblock-SiworldFile $dest
  $script:SelfPath = $dest
  return $dest
}

function Unregister-Resume {
  Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'SiworldSetup' -ErrorAction SilentlyContinue
  Remove-Item -Force -ErrorAction SilentlyContinue (Get-ResumeFile)
  try { Unregister-ScheduledTask -TaskName $script:ResumeTask -Confirm:$false -ErrorAction SilentlyContinue } catch {}
  try { schtasks.exe /Delete /TN $script:ResumeTask /F 2>$null | Out-Null } catch {}
}

function Get-ResumeFile { return (Join-Path (Join-Path $script:AppDir 'Setup') 'resume.json') }

function Register-Resume {
  # Resume after reboot via ONE HKCU RunOnce entry (no second scheduled task = no two installers racing).
  # Settings (incl. a long preset address, ~2042 chars) go to resume.json: RunOnce is limited to ~260 chars.
  $copy = Save-SelfToAppDir
  if (-not $copy) { Warn 'could not save a copy of the installer for resume-after-reboot'; return }
  $cfg = [ordered]@{
    PresetAddress = $(if ($PresetAddress) { $PresetAddress.Trim() } else { '' })
    AutoStart = [bool]($AutoStart -or $script:BakedAutoStart)
    AddDefenderExclusion = [bool]$AddDefenderExclusion
    ThrottleProfile = $ThrottleProfile; Distro = $Distro; Port = [int]$Port
  }
  [IO.File]::WriteAllText((Get-ResumeFile), (ConvertTo-Json $cfg -Compress), (New-Object Text.UTF8Encoding($false)))
  $ps64 = Get-Ps64
  $runOnce = '"{0}" -NoProfile -ExecutionPolicy Bypass -File {1} -Resume' -f $ps64, (ConvertTo-NativeArgument $copy)
  New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'SiworldSetup' -Value $runOnce -PropertyType String -Force | Out-Null
  if ($runOnce.Length -gt 259) {
    Warn "the resume command is $($runOnce.Length) characters (RunOnce allows ~260); also adding a sign-in task"
    try {
      $action = New-ScheduledTaskAction -Execute $ps64 -Argument ('-NoProfile -ExecutionPolicy Bypass -File {0} -Resume' -f (ConvertTo-NativeArgument $copy))
      $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
      $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
      Register-ScheduledTask -TaskName $script:ResumeTask -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
    } catch { Warn "could not register the sign-in task: $($_.Exception.Message)" }
  }
  Say 'registered a one-time RunOnce entry: setup will continue after you sign in again'
}

function Import-ResumeSettings {
  # -Resume: restore the settings saved by Register-Resume (explicit parameters still win).
  $f = Get-ResumeFile
  if (-not (Test-Path -LiteralPath $f)) { return }
  try { $c = [IO.File]::ReadAllText($f) | ConvertFrom-Json } catch { Warn "could not read $f"; return }
  if (-not $script:BoundParams.ContainsKey('PresetAddress') -and $c.PresetAddress) { $script:PresetAddress = [string]$c.PresetAddress }
  if (-not $script:BoundParams.ContainsKey('AutoStart') -and $c.AutoStart) { $script:AutoStart = [switch]$true }
  if (-not $script:BoundParams.ContainsKey('AddDefenderExclusion') -and $c.AddDefenderExclusion) { $script:AddDefenderExclusion = [switch]$true }
  if (-not $script:BoundParams.ContainsKey('ThrottleProfile') -and $c.ThrottleProfile -in @('eco', 'balanced', 'max')) { $script:ThrottleProfile = [string]$c.ThrottleProfile }
  if (-not $script:BoundParams.ContainsKey('Distro') -and $c.Distro -match '^[A-Za-z0-9._-]+$') { $script:Distro = [string]$c.Distro }
  if (-not $script:BoundParams.ContainsKey('Port') -and [int]$c.Port -gt 0) { $script:Port = [int]$c.Port }
}

function Enter-SiworldSetupLock {
  # One installer at a time (double-click twice, or a resume racing a manual re-run).
  try {
    $script:SetupMutex = New-Object Threading.Mutex($false, 'Local\SIWORLD-Setup')
    try { return $script:SetupMutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { return $true }
  } catch { return $true }
}

function Invoke-AdminStage {
  # The ONLY elevated action (unless -AddDefenderExclusion): enable the WSL2 feature.
  # The elevated process runs a fixed inline command (never a user-writable script file).
  $cmd = 'wsl.exe --install --no-distribution; exit $LASTEXITCODE'
  if (Test-Admin) {
    & wsl.exe --install --no-distribution | Out-Host
    return $LASTEXITCODE
  }
  Say 'a Windows administrator prompt (UAC) will appear: it is only used to run "wsl --install --no-distribution"'
  $p = Start-Process -FilePath (Get-Ps64) -ArgumentList @('-NoProfile', '-Command', $cmd) -Verb RunAs -Wait -PassThru
  return $p.ExitCode
}

function Set-WslDefaultVersion2 {
  $r = Invoke-Wsl @('--set-default-version', '2') -TimeoutSec 30
  if ($r.Code -ne 0 -and $r.Text) { Warn "could not set the default WSL version to 2: $($r.Text)" }
}

function Convert-WslDistroToV2([string]$name) {
  if (-not $name) { return }
  $lv = Invoke-Wsl @('-l', '-v') -TimeoutSec 30
  if ($lv.Text -match [regex]::Escape($name) + '\s+\w+\s+1\b') {
    Say "converting $name from WSL 1 to WSL 2 (this can take several minutes)"
    $r = Invoke-Wsl @('--set-version', $name, '2') -TimeoutSec 1800
    if ($r.Code -ne 0) { Fail "could not convert $name to WSL 2: $($r.Text)" }
  }
}

function Invoke-WslLive {
  # Runs wsl.exe with its output going STRAIGHT to this console (its own progress bar stays visible),
  # prints a heartbeat every 10 s, and kills it after a hard timeout. Nothing is captured or hidden.
  param([string[]]$WslArgs, [int]$TimeoutSec, [string]$Label)
  $psi = New-Object Diagnostics.ProcessStartInfo
  $psi.FileName = 'wsl.exe'
  $psi.Arguments = (($WslArgs | ForEach-Object { ConvertTo-NativeArgument $_ }) -join ' ')
  $psi.UseShellExecute = $false
  try { $psi.EnvironmentVariables['WSL_UTF8'] = '1' } catch {}
  Say ("running: wsl " + ($WslArgs -join ' ') + "  (time limit $([int]($TimeoutSec / 60)) min)")
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $p = [Diagnostics.Process]::Start($psi)
  $next = 10
  while (-not $p.WaitForExit(1000)) {
    $s = [int]$sw.Elapsed.TotalSeconds
    if ($s -ge $next) {
      $mmss = '{0}:{1:00}' -f [int][math]::Floor($s / 60), ($s % 60)
      Write-Host ("[siworld] {0}… 仍在進行中，已經過 {1}（still working, {1} elapsed; limit {2} min）" -f $Label, $mmss, [int]($TimeoutSec / 60)) -ForegroundColor DarkCyan
      $next += 10
    }
    if ($s -ge $TimeoutSec) {
      Warn "$Label took longer than $([int]($TimeoutSec / 60)) minutes; stopping it and trying another way. 超過時間，改用其他方式。"
      try { & taskkill.exe /PID $p.Id /T /F 2>$null | Out-Null } catch {}
      try { $p.Kill() } catch {}
      return @{ Code = -1; TimedOut = $true }
    }
  }
  $p.WaitForExit()
  Write-SiworldLog 'INFO' ("wsl {0} exited {1} after {2:n0}s" -f ($WslArgs -join ' '), $p.ExitCode, $sw.Elapsed.TotalSeconds)
  return @{ Code = $p.ExitCode; TimedOut = $false }
}

function Stop-StuckWslInstall {
  # A previous attempt may have left "wsl --install/--update/--import" running in the background (window
  # closed, download stuck). Two installs at once fight each other, so stop the old one first.
  try {
    $old = @(Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" -ErrorAction Stop | Where-Object {
      $_.ProcessId -ne $PID -and "$($_.CommandLine)" -match '\s--(install|update|import)\b' })
  } catch { return }
  foreach ($o in $old) {
    Warn "發現上一次還沒結束的 WSL 下載/安裝（PID $($o.ProcessId)），先把它停止。Stopping a leftover WSL process from a previous attempt: $($o.CommandLine)"
    try { & taskkill.exe /PID $o.ProcessId /T /F 2>$null | Out-Null } catch {}
  }
  if ($old.Count -gt 0) { Start-Sleep -Seconds 3 }
}

function Get-WslClientVersion {
  $r = Invoke-Wsl @('--version') -TimeoutSec 30
  if ($r.Code -eq 0 -and $r.Text -match '(\d+)\.(\d+)\.(\d+)') { return [Version]::new([int]$Matches[1], [int]$Matches[2], [int]$Matches[3]) }
  return $null
}

function Update-WslKernel {
  # Only update when WSL is older than 2.4.4 (needed for --no-launch/--name/--web-download installs of the
  # new image format). "wsl --update" from the Microsoft Store is a frequent hang, so --web-download goes first.
  $v = Get-WslClientVersion
  if ($v -and $v -ge [Version]::new(2, 4, 4)) { Say "WSL $v is up to date (no update needed). WSL 版本已是最新。"; return }
  Say '更新 WSL（直接從 GitHub 下載，不經過 Microsoft Store）。Updating WSL (web download, not the Store).'
  $r = Invoke-WslLive @('--update', '--web-download') -TimeoutSec 600 -Label '更新 WSL / updating WSL'
  if ($r.Code -eq 0) { return }
  $r2 = Invoke-WslLive @('--update') -TimeoutSec 600 -Label '更新 WSL（Store）/ updating WSL (Store)'
  if ($r2.Code -ne 0) { Warn 'wsl --update did not succeed; continuing because wsl.exe already works. WSL 更新沒有成功，先繼續安裝。' }
}

function Save-UrlWithProgress([string]$url, [string]$dest, [string]$label) {
  if (-not $url.StartsWith('https://')) { Fail 'refusing non-HTTPS URL' }
  for ($try = 1; $try -le 3; $try++) {
    $in = $null; $out = $null; $resp = $null
    try {
      $req = [Net.HttpWebRequest]::Create($url)
      $req.UserAgent = 'SIWORLD-Setup'
      $req.Timeout = 60000
      $req.ReadWriteTimeout = 120000   # stalls longer than 2 min count as a failure
      $resp = $req.GetResponse()
      $total = $resp.ContentLength
      $in = $resp.GetResponseStream()
      $out = [IO.File]::Create($dest)
      $buf = New-Object byte[] 1048576
      $done = [long]0
      $sw = [Diagnostics.Stopwatch]::StartNew(); $next = 0
      while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
        $out.Write($buf, 0, $n); $done += $n
        if ($sw.Elapsed.TotalSeconds -ge $next) {
          $pct = if ($total -gt 0) { ' ({0:n0}%)' -f (100.0 * $done / $total) } else { '' }
          Write-Host ('[siworld] {0}: 已下載 {1:n0} / {2:n0} MB{3}' -f $label, ($done / 1MB), ($total / 1MB), $pct) -ForegroundColor DarkCyan
          $next += 10
        }
      }
      $out.Close(); $out = $null
      if ($total -gt 0 -and $done -ne $total) { throw "incomplete download ($done of $total bytes)" }
      return
    } catch {
      Warn "download failed (try $try/3): $url - $($_.Exception.Message)"
      Start-Sleep -Seconds (3 * $try)
    } finally {
      if ($out) { $out.Close() }
      if ($in) { $in.Close() }
      if ($resp) { $resp.Close() }
    }
  }
  Fail "could not download $url. Check the internet connection and re-run the installer. 下載失敗，請確認網路後再執行一次。"
}

function Install-UbuntuFromImage([string]$name) {
  # Last resort: the official Ubuntu 24.04 WSL image straight from ubuntu.com over HTTPS, SHA-256 checked
  # against Ubuntu's published SHA256SUMS, then "wsl --import" (no Microsoft Store involved).
  Say '改用 Ubuntu 官方網站直接下載 Ubuntu 24.04 映像檔（約 400 MB，會顯示進度並核對 SHA-256）。Downloading the official Ubuntu 24.04 WSL image from ubuntu.com.'
  $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'amd64' }
  $file = $null; $url = $null; $want = $null
  try {
    $sums = Invoke-HttpGet 'https://releases.ubuntu.com/noble/SHA256SUMS' 3 60
    $best = $null
    foreach ($line in ($sums -split "`n")) {
      if ($line -match ('^([0-9a-f]{64}) \*?(ubuntu-24\.04(?:\.(\d+))?-wsl-' + $arch + '\.wsl)\s*$')) {
        $pt = if ($Matches[3]) { [int]$Matches[3] } else { 0 }
        if (-not $best -or $pt -gt $best.Point) { $best = @{ Sha = $Matches[1]; File = $Matches[2]; Point = $pt } }
      }
    }
    if ($best) { $file = $best.File; $want = $best.Sha; $url = 'https://releases.ubuntu.com/noble/' + $file }
  } catch { Warn "releases.ubuntu.com SHA256SUMS: $($_.Exception.Message)" }
  if (-not $url) {
    $sums = Invoke-HttpGet 'https://cloud-images.ubuntu.com/wsl/releases/24.04/current/SHA256SUMS' 3 60
    $f = "ubuntu-noble-wsl-$arch-24.04lts.rootfs.tar.gz"
    foreach ($line in ($sums -split "`n")) { if ($line -match ('^([0-9a-f]{64})\s+\*?' + [regex]::Escape($f) + '\s*$')) { $want = $Matches[1] } }
    if (-not $want) { Fail 'could not find the official Ubuntu 24.04 WSL image checksum' }
    $file = $f; $url = 'https://cloud-images.ubuntu.com/wsl/releases/24.04/current/' + $f
  }
  $dlDir = Join-Path $script:AppDir 'wsl\download'
  New-Item -ItemType Directory -Force -Path $dlDir | Out-Null
  $img = Join-Path $dlDir $file
  $have = $false
  if (Test-Path -LiteralPath $img) { $have = ((Get-FileHash -LiteralPath $img -Algorithm SHA256).Hash.ToLowerInvariant() -eq $want) }
  if (-not $have) { Save-UrlWithProgress $url $img 'Ubuntu 24.04' }
  $got = (Get-FileHash -LiteralPath $img -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($got -ne $want) { Remove-Item -Force -ErrorAction SilentlyContinue $img; Fail "SHA-256 mismatch for $file (expected $want, got $got). Nothing was installed. 檔案核對失敗，沒有安裝。" }
  Say "Ubuntu image SHA-256 verified: $got"
  $dir = Join-Path $script:AppDir ('wsl\' + $name)
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $r = Invoke-WslLive @('--import', $name, $dir, $img, '--version', '2') -TimeoutSec 900 -Label '匯入 Ubuntu / importing Ubuntu'
  if ($r.Code -ne 0) { Fail "wsl --import $name failed (exit $($r.Code)). Re-run this installer. 匯入失敗，請再執行一次。" }
  Remove-Item -Force -ErrorAction SilentlyContinue $img
  return $name
}

function Install-WslUbuntu([string]$name) {
  # Installs Ubuntu 24.04. A name that is not an Ubuntu* store name (e.g. a test distro) is registered with
  # --name/--location. Order: web download (GitHub/CDN) -> official ubuntu.com image + wsl --import.
  # The Microsoft Store path is skipped: it is the step that most often sits for many minutes with no output.
  Stop-StuckWslInstall
  $online = 'Ubuntu-24.04'
  $target = if ($name -like 'Ubuntu*') { $online } else { $name }
  $a = @('--install', '-d', $online, '--web-download', '--no-launch')
  if ($target -ne $online) { $a += @('--name', $target, '--location', (Join-Path $script:AppDir ('wsl\' + $target))) }
  Say '下載並安裝 Ubuntu 24.04（約 400 MB，下面會顯示進度；最多等 20 分鐘，超過會自動改用其他下載方式）。Downloading Ubuntu 24.04 (web download, up to 20 min, then a fallback).'
  if ($env:SIWORLD_TEST_FORCE_IMAGE -eq '1') {
    # test hook: exercise the ubuntu.com image fallback as if the web download had failed
    Warn 'SIWORLD_TEST_FORCE_IMAGE=1: skipping the web download'
    $r = @{ Code = -2; TimedOut = $false }
  } else {
    $r = Invoke-WslLive $a -TimeoutSec 1200 -Label '下載 Ubuntu / downloading Ubuntu'
  }
  $found = Wait-WslDistro $target 30
  if ($found -and (Test-WslRoot $found)) { return $found }
  if ($found) {
    # listed but not usable (e.g. a killed half install): remove only this fresh, empty registration
    Warn "$found was registered but does not start; removing that incomplete registration and retrying."
    [void](Invoke-Wsl @('--unregister', $found) -TimeoutSec 120)
  }
  Warn "wsl --install --web-download did not finish (exit $($r.Code)); using the direct ubuntu.com image instead. 改用備用下載方式。"
  Stop-StuckWslInstall
  try {
    $n = Install-UbuntuFromImage $target
    if (Test-WslRoot $n) { return $n }
  } catch { Warn "direct image install failed: $($_.Exception.Message)" }
  if ($target -eq $online) {
    Warn '最後嘗試 Microsoft Store 的安裝方式（最多 20 分鐘）。Last resort: the Microsoft Store install.'
    Stop-StuckWslInstall
    [void](Invoke-WslLive @('--install', '-d', $online, '--no-launch') -TimeoutSec 1200 -Label 'Microsoft Store')
    $found = Wait-WslDistro $target 30
    if ($found -and (Test-WslRoot $found)) { return $found }
  }
  return $null
}

function Register-Keepalive([string]$distroName, [string]$user) {
  $dir = $script:AppDir
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $ka = Join-Path $dir 'keepalive.ps1'
  $body = @"
# Generated by SIWORLD-Setup.ps1 — keeps WSL (and the dashboard service) running after sign-in.
`$ErrorActionPreference = 'Continue'
`$distro = '$distroName'
`$user = '$user'
Start-Process -WindowStyle Hidden -FilePath (Join-Path `$env:SystemRoot 'System32\conhost.exe') -ArgumentList @('--headless','wsl.exe','-d',`$distro,'-u',`$user,'--exec','/usr/bin/sleep','infinity') -ErrorAction SilentlyContinue
`$wslArgs = @('-d', `$distro)
if (`$user) { `$wslArgs += @('-u', `$user) }
`$wslArgs += @('--cd','~','--','bash','.local/share/siworld-dashboard/app/scripts/wsl-start.sh')
Start-Process -WindowStyle Hidden -FilePath 'wsl.exe' -ArgumentList `$wslArgs -ErrorAction SilentlyContinue
"@
  [IO.File]::WriteAllText($ka, $body, [Text.UTF8Encoding]::new($true))
  Unblock-SiworldFile $ka
  $startup = [Environment]::GetFolderPath('Startup')
  $ws = New-Object -ComObject WScript.Shell
  $k = $ws.CreateShortcut((Join-Path $startup $script:StartupLnk))
  $k.TargetPath = (Get-Ps64)
  $k.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ka`""
  $k.WindowStyle = 7
  $k.WorkingDirectory = $dir
  $k.Description = 'Keeps WSL (and the SIWORLD miner/dashboard services) running after sign-in'
  $k.Save()
  Say "keepalive added to Startup: $($script:StartupLnk)"
  try {
    $action = New-ScheduledTaskAction -Execute (Get-Ps64) -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ka`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $script:KeepaliveTask -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
    Say "keepalive scheduled task registered: $($script:KeepaliveTask)"
  } catch { Warn "could not register the sign-in keepalive task (the Startup shortcut is still in place): $($_.Exception.Message)" }
  # Run it once now so this session stays alive.
  Start-Process -WindowStyle Hidden -FilePath (Get-Ps64) -ArgumentList @('-NoProfile','-WindowStyle','Hidden','-ExecutionPolicy','Bypass','-File',$ka)
}

function Get-DefenderMinerStatus {
  $info = [ordered]@{ Available = $false; Threats = @(); Note = '' }
  try {
    if (-not (Get-Command Get-MpComputerStatus -ErrorAction SilentlyContinue)) { $info.Note = 'Microsoft Defender cmdlets not available'; return $info }
    $info.Available = $true
    $threats = @()
    try { $threats += @(Get-MpThreat -ErrorAction SilentlyContinue) } catch {}
    try { $threats += @(Get-MpThreatDetection -ErrorAction SilentlyContinue) } catch {}
    # Get-MpThreat and Get-MpThreatDetection return different shapes: read properties defensively (StrictMode).
    $hit = @($threats | Where-Object {
      $o = $_; if (-not $o) { return $false }
      $name = ''; $res = ''
      if ($o.PSObject.Properties['ThreatName']) { $name = [string]$o.ThreatName }
      if ($o.PSObject.Properties['Resources']) { $res = [string]($o.Resources -join ' ') }
      ($name -match 'Miner|CoinMiner') -or ($res -match 'siworld-miner')
    })
    $info.Threats = $hit
  } catch { $info.Note = $_.Exception.Message }
  return $info
}

function Add-MinerDefenderExclusion([string]$distroName, [string]$user) {
  # Narrow, opt-in only: the miner executable inside WSL. Never adds a folder-wide or Windows-wide exclusion.
  $rel = "/home/$user/.local/bin/siworld-miner"
  $win = "\\wsl`$\$distroName" + ($rel -replace '/', '\')
  $elevated = "try { Add-MpPreference -ExclusionPath '" + ($win -replace "'", "''") + "'; exit 0 } catch { exit 1 }"
  $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($elevated))
  if (Test-Admin) {
    Say "adding a Microsoft Defender exclusion for the miner only: $win"
    try { Add-MpPreference -ExclusionPath $win; Say "Defender exclusion added: $win" } catch { Warn "could not add the exclusion: $($_.Exception.Message)" }
    return
  }
  Say 'a one-time UAC prompt will appear to add a Microsoft Defender exclusion for the miner executable only'
  $p = Start-Process -FilePath (Get-Ps64) -ArgumentList @('-NoProfile', '-EncodedCommand', $enc) -Verb RunAs -Wait -PassThru
  if ($p.ExitCode -eq 0) { Say "Defender exclusion added: $win" } else { Warn "the Defender exclusion was not added (you can add it later: Windows Security → Virus & threat protection → exclusions → $win)" }
}

function Show-Plan($f, $w, [string]$preset, [int]$portNum) {
  $appName = Get-SiworldAppShortcutName
  Say "PC: $($f.Caption) build $($f.Build), $($f.Cpu), RAM $($f.RamGiB) GiB, free disk $($f.FreeGiB) GiB"
  $steps = New-Object System.Collections.Generic.List[string]
  if (-not $w.WslWorks) { $steps.Add('enable WSL2 (administrator prompt; a restart may be required, setup then resumes after you sign in — it will not reboot by itself)') }
  if (-not $w.DistroPresent) { $steps.Add("install Ubuntu 24.04 for WSL (web download with progress; fallback: official ubuntu.com image + SHA-256; creates a Linux user 'siworld' without password; no Windows changes; no Welcome-to-WSL click-through)") }
  if (-not $w.DistroPresent -or $w.SystemdOn -eq $false) { $steps.Add('turn on systemd in /etc/wsl.conf inside that distro (needed for services), then restart the distro') }
  if ($w.Version -eq 1) { $steps.Add("convert existing distro '$($w.ResolvedName)' from WSL 1 to WSL 2") }
  if (-not $f.WslConfigExists -and $f.RamGiB -ge 13) { $steps.Add("create $($f.WslConfig) giving WSL $([math]::Min([math]::Floor($f.RamGiB - 3), 14)) GiB and disable WSL idle shutdown (only because no file exists)") }
  else { $steps.Add("merge WSL idle-timeout settings into $($f.WslConfig) without changing your other values") }
  $steps.Add('inside WSL: download the OFFICIAL miner from siworld.io (HTTPS, with retries) and verify its SHA-256 (abort on mismatch)')
  $steps.Add('inside WSL: install the dashboard from the pinned source and the systemd --user services')
  if ($preset) { $steps.Add("preset PUBLIC payout address $($preset.Substring(0,10))...$($preset.Substring($preset.Length-6)) with profile $ThrottleProfile") }
  else { $steps.Add('no address preset: the dashboard first-run wizard asks for YOUR OWN sivf1 address') }
  if ($preset -and ($AutoStart -or $script:BakedAutoStart) -and -not $NoMine) { $steps.Add('enable + start the miner (it will also start at boot)') } else { $steps.Add('the miner is NOT started until you press Start in the wizard') }
  $steps.Add("add Startup keep-alive and Desktop + Start Menu shortcuts '$appName' (standalone app window, no address bar)")
  $steps.Add("open the $appName app window at http://127.0.0.1:$portNum/ (loopback only)")
  if ($AddDefenderExclusion) { $steps.Add('opt-in: add a Microsoft Defender exclusion for the miner executable path only (one extra UAC prompt)') }
  Say 'PLAN:'
  $i = 1; foreach ($s in $steps) { Write-Host ("   {0}. {1}" -f $i, $s); $i++ }
  Say 'NOT done by this installer: firewall/UAC changes, antivirus exclusions (unless you passed -AddDefenderExclusion), inbound ports, telemetry, wallet/seed handling.'
  Say "a full log will be written to $($script:LogPath)"
}

function Invoke-HttpGet([string]$url, [int]$retries = 5, [int]$timeoutSec = 60) {
  if (-not $url.StartsWith('https://')) { Fail 'refusing non-HTTPS URL' }
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $last = $null
  for ($i = 1; $i -le $retries; $i++) {
    try {
      $c = (Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec $timeoutSec).Content
      # PS 5.1 returns byte[] (not a string) when the server does not send a text/* content type
      if ($c -is [byte[]]) { $c = [Text.Encoding]::UTF8.GetString($c) }
      return [string]$c
    } catch {
      $last = $_
      Warn "download failed (try $i/$retries): $url — $($_.Exception.Message)"
      Start-Sleep -Seconds ([Math]::Min(2 * $i, 15))
    }
  }
  Fail "could not download $url after $retries tries (TLS or network). Last error: $($last.Exception.Message). Check your internet connection and try again."
}

function Get-InstallScriptPath {
  $dest = Join-Path $env:TEMP 'siworld-install.sh'
  if ($script:EmbeddedInstallB64) {
    $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($script:EmbeddedInstallB64))
  } else {
    $url = "$($script:RawBase)/$($script:PinnedRef)/scripts/install.sh"
    Say "downloading installer script: $url"
    $text = Invoke-HttpGet $url
  }
  $text = $text -replace "`r`n", "`n"
  [IO.File]::WriteAllText($dest, $text, (New-Object Text.UTF8Encoding($false)))
  Unblock-SiworldFile $dest
  return $dest
}

function Remove-SiworldShortcuts {
  $names = @((Get-SiworldAppShortcutName), 'SIWORLD Miner Dashboard')
  foreach ($folder in @((Get-UserDesktopPath), (Get-StartMenuProgramsPath), [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    if (-not $folder) { continue }
    foreach ($n in $names) {
      Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $folder ($n + '.lnk'))
    }
  }
  $startup = [Environment]::GetFolderPath('Startup')
  Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $startup $script:StartupLnk)
}

function Invoke-Uninstall {
  Say 'uninstalling (miner data and wallet files are never deleted)'
  Unregister-Resume
  try { Unregister-ScheduledTask -TaskName $script:KeepaliveTask -Confirm:$false -ErrorAction SilentlyContinue } catch {}
  try { schtasks.exe /Delete /TN $script:KeepaliveTask /F 2>$null | Out-Null } catch {}
  Remove-SiworldShortcuts
  $w = Get-WslState $Distro
  if ($w.DistroPresent -and $w.ResolvedName) { $script:Distro = $w.ResolvedName }
  if ($w.DistroPresent) {
    $sh = 'bash "$HOME/.local/share/siworld-dashboard/app/scripts/uninstall.sh" || true'
    if ($RemoveMiner) {
      $sh += '; export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user disable --now siworld-miner.service 2>/dev/null || true; rm -f "$HOME/.config/systemd/user/siworld-miner.service" "$HOME/.local/bin/siworld-miner"'
    }
    $u = if ($w.User -and $w.User -ne 'root') { $w.User } else { 'siworld' }
    $r = Invoke-WslUtf8 $Distro $u @('bash', '-c', $sh) -TimeoutSec 180
    Write-Host $r.Text
  }
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $script:AppDir
  Say 'done. WSL/Ubuntu were left installed (remove with: wsl --unregister Ubuntu - this deletes that distro).'
}

function Invoke-WslShutdown {
  [void](Invoke-Wsl @('--shutdown') -TimeoutSec 60)
  Start-Sleep -Seconds 3
}

function Main {
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  if ($Uninstall) { Invoke-Uninstall; return }
  if ($Resume) { Import-ResumeSettings }

  $preset = if ($PresetAddress) { $PresetAddress.Trim() } else { $script:BakedAddress }
  if ($preset -and -not (Test-FullAddress $preset)) { Fail 'the preset address is not a full public sivf1 address. Never pass recovery words or keys here.' }
  $autostart = [bool](($AutoStart -or $script:BakedAutoStart) -and -not $NoMine)
  if ($NoMine) { Say '-NoMine: the miner will be installed and configured but NOT enabled or started.' }

  Say "SIWORLD installer (source ref: $($script:PinnedRef))"
  Say "log: $($script:LogPath)"
  if ($Resume) { Say 'resuming after a Windows restart' }

  $f = Get-HostFact
  $block = @()
  if ($f.Build -lt 19041) { $block += "Windows build $($f.Build) is too old for WSL2 (need 19041+, i.e. Windows 10 2004 or newer)." }
  if (-not $f.Is64) { $block += 'a 64-bit Windows is required.' }
  if ($f.Avx2 -eq $false) { $block += 'this CPU has no AVX2 (x86-64-v3), which the official miner requires.' }
  if ($null -eq $f.Avx2) { Warn 'could not verify AVX2; the Linux installer will check again inside WSL.' }
  if ($f.VirtEnabled -eq $false) {
    $block += @'
hardware virtualization looks disabled. WSL2 cannot run until you enable it:
  1. Reboot and enter BIOS/UEFI (often Del, F2 or F10 at startup).
  2. Enable Intel VT-x / Intel Virtualization Technology, or AMD-V / SVM.
  3. Save, boot Windows, then run this installer again.
硬體虛擬化似乎已關閉，WSL2 無法執行。請重開機進入 BIOS/UEFI，開啟 Intel VT-x 或 AMD-V，儲存後再執行一次安裝程式。
Also turn on Windows features "Virtual Machine Platform" and "Windows Subsystem for Linux" if they were disabled (this installer will try to enable them after virtualization is on).
'@
  }
  if ($null -eq $f.VirtEnabled -and -not $f.HypervisorPresent) {
    Warn 'could not confirm that hardware virtualization is enabled. If setup later fails to start WSL, enable Intel VT-x or AMD-V in BIOS/UEFI.'
  }
  if ($f.FreeGiB -lt 15) { $block += "only $($f.FreeGiB) GiB free on $env:SystemDrive; at least 15 GiB are needed." }
  $mw = Get-MemoryPlan $f.RamGiB $(if ($f.WslConfigExists -or $f.RamGiB -lt 13) { $f.WslMemGiB } else { [math]::Min([math]::Floor($f.RamGiB - 3), 14) })
  if ($f.RamGiB -lt 10) { $block += "only $($f.RamGiB) GiB RAM; the miner needs at least 10 GiB." }
  elseif ($mw) { Warn $mw }
  if ($block.Count -gt 0) {
    foreach ($b in $block) { Warn $b }
    if (-not $Force) { Fail 'checks failed (use -Force to continue anyway, not recommended)' }
  } else { Say 'hardware checks passed' }

  $Port = Resolve-DashboardPort $Port
  $w = Get-WslState $Distro
  if ($w.DistroPresent -and $w.ResolvedName -and $w.ResolvedName -ne $Distro) {
    Say "using the existing distro '$($w.ResolvedName)'"
    $script:Distro = $w.ResolvedName
    $w = Get-WslState $Distro
  }
  Show-Plan $f $w $preset $Port
  if ($Check) { Say 'check mode: nothing was changed.'; return }
  if (-not (Enter-SiworldSetupLock)) {
    if ($Resume) { Say 'another SIWORLD installer is already running; this copy exits.'; return }
    Fail 'another SIWORLD installer window is already running. Let it finish (or close it), then try again.'
  }
  if ($Resume) { Unregister-Resume }
  # Non-interactive by default: no [y/N] confirmation, and never auto-reboot.

  # ---- WSL2 feature (admin only here) ----
  if (-not $w.WslWorks) {
    $code = Invoke-AdminStage
    $w = Get-WslState $Distro
    if (-not $w.WslWorks) {
      if ($code -ne 0 -and $code -ne 3010 -and $null -ne $code) { Warn "'wsl --install --no-distribution' returned $code." }
      Register-Resume
      Say 'Windows must restart to finish enabling WSL2. This installer will NOT reboot by itself.'
      Say '請自行重新啟動 Windows；登入後安裝會自動繼續。Please restart Windows yourself; setup resumes when you sign in.'
      Say "A log is at $($script:LogPath)"
      try { Read-Host 'Press Enter after you have read this (then restart Windows)' | Out-Null } catch {}
      return
    }
  }

  Stop-StuckWslInstall
  Update-WslKernel
  Set-WslDefaultVersion2

  # optional .wslconfig memory (only if none exists) + idle-timeout merge
  $memLine = $null
  if (-not $f.WslConfigExists -and $f.RamGiB -ge 13) {
    $running = Invoke-Wsl @('-l', '--running', '-q') -TimeoutSec 30
    if (-not (Get-WslDistroName $running.Text) -or $running.Code -ne 0) {
      $gib = [math]::Min([math]::Floor($f.RamGiB - 3), 14)
      $memLine = "memory=${gib}GB"
      Say "will give WSL a memory limit of ${gib} GiB in $($f.WslConfig)"
    } else { Warn "WSL is running; not setting a new memory= line in $($f.WslConfig). The default (50% of RAM) may be too small for the miner." }
  }
  if (Merge-WslConfigIdleTimeout $f.WslConfig $memLine) {
    Say "updated $($f.WslConfig) (idle shutdown disabled; existing settings kept)"
    # remembered so SIWORLD-Uninstall removes exactly the lines this installer added
    try {
      New-Item -ItemType Directory -Force -Path $script:AppDir | Out-Null
      Add-Content -LiteralPath (Join-Path $script:AppDir 'wslconfig-added.txt') -Value $script:WslConfigAdded -Encoding UTF8
    } catch {}
  }

  # ---- distro ----
  if ($w.DistroPresent -and -not $w.RootOk) {
    [void](Invoke-Wsl @('--terminate', $Distro) -TimeoutSec 30)
    if (-not (Test-WslRoot $Distro)) {
      $script:BrokenDistros += $Distro
      $alt = if ($Distro -ne 'Ubuntu-24.04') { 'Ubuntu-24.04' } else { 'SIWORLD-Ubuntu' }
      Warn "'$Distro' is listed but does not start (probably an unfinished earlier install). It is left untouched; installing a fresh '$alt' instead. 舊的 $Distro 無法啟動，改裝一個新的 $alt。"
      $script:Distro = $alt
      $w = Get-WslState $Distro
    }
  }
  if (-not $w.DistroPresent) {
    $found = Install-WslUbuntu $Distro
    if ($found) { $script:Distro = $found }
  }
  # Dismiss a stuck Welcome / OOBE window so we can configure the user as root.
  [void](Invoke-Wsl @('--terminate', $Distro) -TimeoutSec 30)
  Start-Sleep -Seconds 2
  $w = Get-WslState $Distro
  if ($w.ResolvedName) { $script:Distro = $w.ResolvedName; $w = Get-WslState $Distro }
  if (-not $w.DistroPresent -and -not (Test-WslRoot $Distro)) {
    Fail "Ubuntu did not register and 'wsl -d $Distro -u root' does not work yet. Re-run this installer. If a 'Welcome to WSL' window is open, close it first. Log: $($script:LogPath)"
  }
  Convert-WslDistroToV2 $Distro

  # ---- Linux user, systemd, packages (root inside the distro, no Windows rights) ----
  $user = $w.User
  $rootSetup = @'
set -e
U="$1"
wait_apt() {
  i=0
  while [ "$i" -lt 60 ]; do
    if command -v fuser >/dev/null 2>&1; then
      if fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || fuser /var/lib/apt/lists/lock >/dev/null 2>&1; then
        i=$((i+1)); sleep 2; continue
      fi
    fi
    return 0
  done
}
if [ "$U" = "root" ] || [ -z "$U" ]; then
  U=siworld
  id "$U" >/dev/null 2>&1 || useradd -m -s /bin/bash "$U"
fi
need=""
for c in python3 curl tar sha256sum; do command -v "$c" >/dev/null || need="$need $c"; done
if [ -n "$need" ]; then
  wait_apt
  export DEBIAN_FRONTEND=noninteractive
  n=0
  until apt-get update -qq && apt-get install -y -qq python3 curl ca-certificates tar coreutils >/dev/null; do
    n=$((n+1)); [ "$n" -ge 8 ] && exit 1
    echo "apt retry $n" >&2
    wait_apt
    sleep 3
  done
fi
command -v git >/dev/null || { wait_apt; export DEBIAN_FRONTEND=noninteractive; apt-get install -y -qq git >/dev/null 2>&1 || true; }
touch /etc/wsl.conf
before=$(md5sum /etc/wsl.conf | cut -d' ' -f1)
grep -q '^\[boot\]' /etc/wsl.conf || printf '\n[boot]\nsystemd=true\n' >> /etc/wsl.conf
if grep -q '^systemd *=' /etc/wsl.conf; then sed -i 's/^systemd *=.*/systemd=true/' /etc/wsl.conf; else sed -i '/^\[boot\]/a systemd=true' /etc/wsl.conf; fi
if ! grep -q '^default *=' /etc/wsl.conf; then
  grep -q '^\[user\]' /etc/wsl.conf || printf '\n[user]\n' >> /etc/wsl.conf
  sed -i "/^\[user\]/a default=$U" /etc/wsl.conf
fi
after=$(md5sum /etc/wsl.conf | cut -d' ' -f1)
[ "$before" = "$after" ] || echo "WSLCONF_CHANGED"
echo "$U"
'@
  $rsPath = Join-Path $env:TEMP 'siworld-rootsetup.sh'
  [IO.File]::WriteAllText($rsPath, ($rootSetup -replace "`r`n", "`n"), (New-Object Text.UTF8Encoding($false)))
  Unblock-SiworldFile $rsPath
  $lin = (Invoke-WslUtf8 $Distro 'root' @('wslpath', '-a', $rsPath) -TimeoutSec 60).Text
  if (-not $lin -or -not $lin.StartsWith('/')) { Fail "could not translate $rsPath for WSL: $lin" }
  Say '在 Ubuntu 裡建立使用者、開啟 systemd、安裝必要套件（第一次可能要幾分鐘）。Preparing Ubuntu (user, systemd, packages).'
  $rr = Invoke-WslUtf8 $Distro 'root' @('bash', $lin, $user) -TimeoutSec 900
  if ($rr.Code -ne 0) { Fail "preparing $Distro failed: $($rr.Text)" }
  $user = ($rr.Text -split "`n" | Select-Object -Last 1).Trim()
  # Apply /etc/wsl.conf (systemd + default user) with a full shutdown, only when it changed or systemd is off
  # (a re-run must not stop a running miner / other distros for nothing).
  if (($rr.Text -match 'WSLCONF_CHANGED') -or ($w.SystemdOn -ne $true)) {
    Say '重新啟動 WSL 讓設定生效（其他 Linux 發行版也會一起重啟）。Restarting WSL so systemd and the default user take effect.'
    Invoke-WslShutdown
  } else { Say 'WSL settings unchanged; no WSL restart needed.' }
  # restart (starts systemd), enable linger, wait for the user manager
  [void](Invoke-WslUtf8 $Distro 'root' @('bash', '-c', "loginctl enable-linger $user || true") -TimeoutSec 60)
  $ready = $false
  for ($i = 0; $i -lt 30 -and -not $ready; $i++) {
    $t = Invoke-WslUtf8 $Distro $user @('bash', '-c', 'export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user show-environment >/dev/null 2>&1') -TimeoutSec 30
    if ($t.Code -eq 0) { $ready = $true } else { Start-Sleep -Seconds 2 }
  }
  if (-not $ready) { Warn 'systemd user session is not ready; services may be skipped (open the SIWORLD 礦機 shortcut later, or re-run this installer).' }

  # ---- Linux installer ----
  $inst = Get-InstallScriptPath
  $linInst = (Invoke-WslUtf8 $Distro $user @('wslpath', '-a', $inst) -TimeoutSec 60).Text
  if (-not $linInst -or -not $linInst.StartsWith('/')) { Fail "could not translate $inst for WSL: $linInst" }
  $envMap = [ordered]@{ SIWDASH_REF = $script:PinnedRef; SIWDASH_PORT = "$Port" }
  if ($preset) { $envMap.SIWDASH_PRESET_ADDRESS = $preset; $envMap.SIWDASH_PROFILE = $ThrottleProfile; if ($autostart) { $envMap.SIWDASH_AUTOSTART = '1' } }
  foreach ($k in $envMap.Keys) { Set-Item -Path "Env:$k" -Value $envMap[$k] }
  $env:WSLENV = (($envMap.Keys) -join ':')
  Say 'running the Linux installer inside WSL (official miner download + SHA-256 verification)'
  $ErrorActionPreference = 'Continue'
  # --exec: the path is passed verbatim (spaces / CJK user names are safe); install.sh sets XDG_RUNTIME_DIR itself.
  & wsl.exe -d $Distro -u $user --cd '~' --exec bash $linInst | Out-Host
  $linuxCode = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($linuxCode -ne 0) { Fail 'the Linux installer reported an error (see above). If you saw a SHA-256 mismatch, the download is not the official miner — nothing was installed. Network errors can be fixed by re-running this installer. Log: ' + $script:LogPath }
  Remove-Item -Force -ErrorAction SilentlyContinue $inst, $rsPath
  # install.sh keeps an existing config (and its port) on re-runs: use the port it really listens on.
  $pc = Invoke-WslUtf8 $Distro $user @('python3', '-c', 'import json,os;print(json.load(open(os.path.expanduser("~/.config/siworld-dashboard/config.json"))).get("port",8787))') -TimeoutSec 60
  if ($pc.Code -eq 0 -and $pc.Text -match '^\d+$' -and [int]$pc.Text -ne $Port) { Say "the dashboard is configured for port $($pc.Text); shortcuts will use it"; $Port = [int]$pc.Text }

  # ---- Windows side: keepalive + app shortcuts ----
  Register-Keepalive $Distro $user

  $appWin = (Invoke-WslUtf8 $Distro $user @('wslpath', '-w', "/home/$user/.local/share/siworld-dashboard/app/windows") -TimeoutSec 60).Text
  $tmpWin = Join-Path $env:TEMP 'siworld-shortcut'
  New-Item -ItemType Directory -Force -Path $tmpWin | Out-Null
  foreach ($n in 'install-shortcut.ps1', 'siworld-dashboard.ico') { Copy-Item -Force (Join-Path $appWin $n) $tmpWin }
  Unblock-SiworldFile (Join-Path $tmpWin 'install-shortcut.ps1')
  Unblock-SiworldFile (Join-Path $tmpWin 'siworld-dashboard.ico')
  & (Get-Ps64) -NoProfile -ExecutionPolicy Bypass -File (Join-Path $tmpWin 'install-shortcut.ps1') -Port $Port -Distro $Distro | Out-Host
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmpWin

  $url = "http://127.0.0.1:$Port/"
  $up = $false
  for ($i = 0; $i -lt 40 -and -not $up; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 ($url + 'healthz') | Out-Null; $up = $true } catch { Start-Sleep -Seconds 1 }
  }
  if ($up) { Say "dashboard is healthy: $url" } else { Warn "dashboard did not answer yet at $url (use the desktop shortcut '$($appName = Get-SiworldAppShortcutName; $appName)')" }

  $def = Get-DefenderMinerStatus
  if ($def.Available -and $def.Threats -and @($def.Threats).Count -gt 0) {
    Warn 'Microsoft Defender appears to have flagged a miner-related file. This official siworld-miner binary is a known CPU miner and some antivirus products treat miners as PUA (potentially unwanted). If the miner cannot start, re-run with -AddDefenderExclusion to add a narrow exclusion for the miner executable only, or see the README.'
  }
  if ($AddDefenderExclusion) { Add-MinerDefenderExclusion $Distro $user }

  if (-not $NoOpen) {
    $open = Join-Path $script:AppDir 'open-dashboard.ps1'
    if (Test-Path -LiteralPath $open) {
      Unblock-SiworldFile $open
      Start-Process -FilePath (Get-Ps64) -ArgumentList @('-NoProfile','-WindowStyle','Hidden','-ExecutionPolicy','Bypass','-File',$open)
    } else { Start-Process $url }
  }
  Unregister-Resume
  $appName = Get-SiworldAppShortcutName
  Say "finished. Open '$appName' on the Desktop or Start Menu (standalone window, no address bar)."
  Say "log: $($script:LogPath)"
}

function Start-SiworldLogging {
  try {
    $dir = Split-Path $script:LogPath
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $needHeader = -not (Test-Path -LiteralPath $script:LogPath)
    Start-Transcript -Path $script:LogPath -Append -ErrorAction SilentlyContinue | Out-Null
    $script:TranscriptStarted = $true
    if ($needHeader) { Write-SiworldLog 'INFO' '=== SIWORLD installer log started ===' }
  } catch {}
}

function Complete-Setup([int]$code) {
  if ($script:SetupMutex) { try { $script:SetupMutex.ReleaseMutex() } catch {} }
  if ($script:TranscriptStarted) { try { Stop-Transcript | Out-Null } catch {} }
  if ($code -ne 0) {
    Write-Host ''
    Write-Host "[siworld] The installer stopped with an error. A log was saved to:" -ForegroundColor Red
    Write-Host "          $($script:LogPath)" -ForegroundColor Yellow
    Write-Host "          安裝失敗，完整紀錄已寫入上面的檔案。請把這個檔案傳給協助你的人。" -ForegroundColor Yellow
    if (-not $script:FromBat) {
      try { Read-Host 'Press Enter to close' | Out-Null } catch {}
    }
  }
  if ($PSCommandPath -and -not $env:SIWORLD_SETUP_LIB) { exit $code }
  $global:LASTEXITCODE = $code
}

function Restart-As64BitIfNeeded {
  if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $exe = Get-Ps64
    $copy = $PSCommandPath
    if (-not $copy -or -not (Test-Path -LiteralPath $copy)) { $copy = Save-SelfToAppDir }
    if (-not $copy) { Fail 'this installer must run in 64-bit PowerShell, but the 32-bit host could not re-launch it. Open "Windows PowerShell" (not "Windows PowerShell (x86)") and try again.' }
    $arg = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $copy)
    $map = @{
      Check = $Check; Uninstall = $Uninstall; RemoveMiner = $RemoveMiner; Yes = $Yes; Force = $Force
      NoOpen = $NoOpen; Resume = $Resume; AddDefenderExclusion = $AddDefenderExclusion; AutoStart = $AutoStart; NoMine = $NoMine
    }
    foreach ($k in $map.Keys) { if ($map[$k]) { $arg += "-$k" } }
    if ($PresetAddress) { $arg += @('-PresetAddress', $PresetAddress) }
    $arg += @('-ThrottleProfile', $ThrottleProfile, '-Distro', $Distro, '-Port', "$Port")
    $p = Start-Process -FilePath $exe -ArgumentList $arg -Wait -PassThru -NoNewWindow
    exit $p.ExitCode
  }
}

try {
  if ($PSCommandPath) { $script:SourceText = $null } else { $script:SourceText = $MyInvocation.MyCommand.ScriptBlock.ToString() }
} catch { $script:SourceText = $null }

if (-not $env:SIWORLD_SETUP_LIB) {
  try {
    try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false; [Console]::InputEncoding = [Console]::OutputEncoding; $OutputEncoding = [Console]::OutputEncoding; chcp 65001 | Out-Null } catch {}
    Restart-As64BitIfNeeded
    Start-SiworldLogging
    Save-SelfToAppDir | Out-Null
    Main
    Complete-Setup 0
  } catch {
    Write-Host "[siworld] stopped: $($_.Exception.Message)" -ForegroundColor Red
    Write-SiworldLog 'ERROR' $_.Exception.Message
    if ($_.ScriptStackTrace) { Write-SiworldLog 'ERROR' $_.ScriptStackTrace }
    Complete-Setup 1
  }
}
