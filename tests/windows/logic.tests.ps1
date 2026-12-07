# Pure-logic tests for windows/SIWORLD-Setup.ps1 (run with: pwsh -File tests/windows/logic.tests.ps1)
$ErrorActionPreference = 'Stop'
$env:SIWORLD_SETUP_LIB = '1'
. (Join-Path $PSScriptRoot '../../windows/SIWORLD-Setup.ps1')
$fail = 0
function Assert([bool]$c, [string]$m) { if ($c) { Write-Output "ok   $m" } else { Write-Output "FAIL $m"; $script:fail++ } }

$good = 'sivf1' + ('abcdefg234567' * 157).Substring(0, 2037)
Assert (Test-FullAddress $good) 'valid full address accepted'
Assert (-not (Test-FullAddress ($good + 'a'))) 'too long rejected'
Assert (-not (Test-FullAddress $good.Substring(0, 100))) 'short rejected'
Assert (-not (Test-FullAddress ('sivf1' + ('A' * 2037)))) 'uppercase rejected'
Assert (-not (Test-FullAddress 'abandon ability able about above absent absorb abstract')) 'recovery words rejected'
Assert (-not (Test-FullAddress '')) 'empty rejected'

$u16 = "U`0b`0u`0n`0t`0u`0`r`0`n`0D`0e`0b`0i`0a`0n`0"
$list = Get-WslDistroName $u16
Assert ($list.Count -eq 2 -and $list[0] -eq 'Ubuntu' -and $list[1] -eq 'Debian') 'decode UTF-16 wsl -l output'
Assert ((Get-WslDistroName "* Ubuntu`r`n") -contains 'Ubuntu') 'default-distro star stripped'
Assert ((Get-WslDistroName "Ubuntu-24.04`nUbuntu") -contains 'Ubuntu-24.04') 'Ubuntu-24.04 kept'
$emptyNames = @(Get-WslDistroName "Windows Subsystem for Linux has no installed distributions.")
Assert ($emptyNames.Count -eq 0) 'prose error line filtered'
Assert ((Get-MemoryPlan 16 8) -match 'only') 'warn <10 GiB'
Assert ((Get-MemoryPlan 16 11) -match 'Light') 'warn <12 GiB (Light)'
Assert ((Get-MemoryPlan 32 16) -eq '') 'no warning >=12 GiB'
$utf16 = [Text.Encoding]::Unicode.GetBytes("Ubuntu`r`nDebian`r`n")
$utf8 = [Text.Encoding]::UTF8.GetBytes("Ubuntu`r`nDebian`r`n")
Assert ((Get-WslDistroName (ConvertFrom-NativeByteArray $utf16)).Count -eq 2) 'decode UTF-16 bytes'
Assert ((Get-WslDistroName (ConvertFrom-NativeByteArray $utf8)).Count -eq 2) 'decode UTF-8 bytes (WSL_UTF8=1)'
$u2404 = [Text.Encoding]::Unicode.GetBytes("Ubuntu-24.04`r`n")
Assert ((@(Get-WslDistroName (ConvertFrom-NativeByteArray $u2404)))[0] -eq 'Ubuntu-24.04') 'UTF-16 Ubuntu-24.04'
$bom = [byte[]](0xFF, 0xFE) + [Text.Encoding]::Unicode.GetBytes("Ubuntu`r`n")
Assert ((Get-WslDistroName (ConvertFrom-NativeByteArray $bom)) -contains 'Ubuntu') 'UTF-16 BOM tolerated'

Assert ((Resolve-WslUbuntuName @('Ubuntu','Debian') 'Ubuntu') -eq 'Ubuntu') 'resolve exact Ubuntu'
Assert ((Resolve-WslUbuntuName @('Ubuntu-24.04','Debian') 'Ubuntu') -eq 'Ubuntu-24.04') 'resolve Ubuntu-24.04 when Ubuntu missing'
Assert ((Resolve-WslUbuntuName @('Ubuntu','Ubuntu-24.04') 'Ubuntu') -eq 'Ubuntu') 'prefer exact name Ubuntu'
Assert ((Resolve-WslUbuntuName @('Debian') 'Ubuntu') -eq 'Ubuntu') 'no Ubuntu variant: keep preferred'
Assert ((Resolve-WslUbuntuName @('Debian') 'Debian') -eq 'Debian') 'non-Ubuntu preferred kept when present'
Assert ((ConvertTo-NativeArgument 'a b') -eq '"a b"') 'arg quoting'
Assert ((ConvertTo-NativeArgument '') -eq '""') 'empty arg quoting'
Assert ((ConvertTo-NativeArgument 'C:\Users\王小明\AppData\Local\SiworldDashboard\Setup\SIWORLD-Setup.ps1') -eq 'C:\Users\王小明\AppData\Local\SiworldDashboard\Setup\SIWORLD-Setup.ps1') 'CJK path without spaces needs no quotes'
$quoted = ConvertTo-NativeArgument 'C:\Users\Jane Doe\AppData\Local\SiworldDashboard\Setup\SIWORLD-Setup.ps1'
Assert ($quoted.StartsWith('"') -and $quoted.EndsWith('"')) 'path with spaces is quoted'
Assert ((Get-SiworldAppShortcutName) -eq ('SIWORLD ' + [char]0x7926 + [char]0x6A5F)) 'app shortcut name 礦機'

if (Get-Variable -Name IsLinux -ValueOnly -ErrorAction SilentlyContinue) {
  $r = Invoke-Native -File '/bin/echo' -ArgList @('hello world')
  Assert ($r.Code -eq 0 -and $r.Text -eq 'hello world') 'Invoke-Native runs a program'
  $r = Invoke-Native -File '/bin/sh' -ArgList @('-c','echo err >&2; exit 3')
  Assert ($r.Code -eq 3 -and $r.Text -match 'err') 'Invoke-Native exit code + stderr'
  $r = Invoke-Native -File '/bin/sleep' -ArgList @('8') -TimeoutSec 1
  Assert ($r.Code -eq -1 -and $r.Text -match 'timed out') 'Invoke-Native timeout'
}

# security / regression properties of the script text
$src = Get-Content -Raw (Join-Path $PSScriptRoot '../../windows/SIWORLD-Setup.ps1')
Assert ($src -notmatch 'ubuntu\.exe|ubuntu2404\.exe|Get-LauncherName') 'no legacy ubuntu.exe / ubuntu2404.exe launcher'
Assert ($src -match '--no-launch') 'uses wsl --install --no-launch'
Assert ($src -match "wsl\.exe' -ArgList" -or $src -match 'File ''wsl.exe''') 'talks to the distro via wsl.exe'
Assert ($src -match 'Unblock-File') 'Unblock-File is used'
Assert ($src -match 'SIWORLD-install\.log') 'writes SIWORLD-install.log'
Assert ($src -match 'chcp 65001') 'sets UTF-8 code page'
Assert ($src -match 'sysnative') 're-execs 64-bit PowerShell via sysnative'
Assert ($src -match 'instanceIdleTimeout') 'disables WSL instance idle shutdown'
Assert ($src -match 'AddDefenderExclusion') 'optional Defender exclusion switch exists'
Assert ($src -notmatch 'Set-MpPreference|Add-MpPreference(?![^\n]*ExclusionPath)|netsh\s+advfirewall|New-NetFirewallRule|EnableLUA|Set-NetFirewallProfile') 'no Defender/firewall/UAC changes besides the opt-in exclusion path'
Assert ($src -notmatch 'Invoke-Expression|\biex\b') 'no Invoke-Expression in the setup script itself'
Assert ($src -notmatch 'http://(?!127\.0\.0\.1)') 'no plain-http URLs (loopback only)'
Assert ($src -notmatch 'Invoke-RestMethod|Invoke-WebRequest[^\r\n]*-Method\s+(Post|Put)') 'no uploads'
# Restart-Computer must not run automatically (no -Yes auto-reboot)
Assert ($src -notmatch 'Restart-Computer') 'never auto-reboots Windows'
$sc = Get-Content -Raw (Join-Path $PSScriptRoot '../../windows/install-shortcut.ps1')
Assert ($sc -match '--app=') 'shortcut opens a standalone --app window'
Assert ($sc -match 'window-size=1100,760') 'app window size 1100x760'
Assert ($sc -match 'shell:Desktop') 'uses the official Desktop folder (OneDrive-aware)'
Assert ($sc -match 'shell:Programs') 'creates a Start Menu shortcut'

# merge idle-timeout into a fake .wslconfig
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('siw-wslconfig-' + [guid]::NewGuid().ToString() + '.wslconfig')
try {
  [IO.File]::WriteAllText($tmp, "[wsl2]`r`nmemory=12GB`r`n")
  $changed = Merge-WslConfigIdleTimeout $tmp $null
  $got = [IO.File]::ReadAllText($tmp)
  Assert ($changed -eq $true) 'merge reports a change'
  Assert ($got -match 'memory=12GB') 'existing memory= kept'
  Assert ($got -match 'instanceIdleTimeout=-1') 'instanceIdleTimeout added'
  Assert ($got -match 'vmIdleTimeout=-1') 'vmIdleTimeout added'
  $changed2 = Merge-WslConfigIdleTimeout $tmp $null
  Assert ($changed2 -eq $false) 'second merge is idempotent'
} finally { Remove-Item -Force -ErrorAction SilentlyContinue $tmp }

# v1.1.2 regressions
$setupSrc = Get-Content -Raw (Join-Path $PSScriptRoot '../../windows/SIWORLD-Setup.ps1')
Assert ($setupSrc -match "'--exec'\) \+ \`$Cmd") 'Invoke-WslUtf8 uses --exec (no Linux shell re-parsing of Windows paths)'
Assert ($setupSrc -notmatch "'--', 'wslpath'") 'wslpath is never called through "wsl --" (bash would strip backslashes)'
Assert ($setupSrc -notmatch "-u \`$user -- bash -c") 'Linux installer started with --exec, not "-- bash -c"'
Assert ($setupSrc -notmatch "'-Command', \`$script") 'Defender exclusion uses -EncodedCommand'
$onl = [IO.File]::ReadAllBytes((Join-Path $PSScriptRoot '../../windows/online-install.ps1'))
Assert (-not ($onl.Length -ge 3 -and $onl[0] -eq 239 -and $onl[1] -eq 187)) 'online script has no BOM (PS 5.1 irm|iex)'
Assert (@($onl | Where-Object { $_ -gt 127 }).Count -eq 0) 'online script is ASCII-only (irm decodes Latin-1)'
$e = $null; [void][Management.Automation.Language.Parser]::ParseInput([Text.Encoding]::GetEncoding(28591).GetString($onl), [ref]$null, [ref]$e)
Assert ($e.Count -eq 0) 'online script parses when decoded as Latin-1 (what PS 5.1 irm does)'
# resume settings round-trip (long address must not go on a command line)
$tmpApp = Join-Path ([IO.Path]::GetTempPath()) ('siw-app-' + [guid]::NewGuid().ToString())
$script:AppDir = $tmpApp
New-Item -ItemType Directory -Force -Path (Join-Path $tmpApp 'Setup') | Out-Null
try {
  $cfg = [ordered]@{ PresetAddress = $good; AutoStart = $true; AddDefenderExclusion = $false; ThrottleProfile = 'balanced'; Distro = 'Ubuntu-24.04'; Port = 8790 }
  [IO.File]::WriteAllText((Get-ResumeFile), (ConvertTo-Json $cfg -Compress))
  $script:BoundParams = @{ Resume = $true }
  $script:PresetAddress = ''; $script:AutoStart = $false; $script:ThrottleProfile = 'eco'; $script:Distro = 'Ubuntu'; $script:Port = 8787
  Import-ResumeSettings
  Assert ($script:PresetAddress -eq $good) 'resume restores the full 2042-char address from resume.json'
  Assert ([bool]$script:AutoStart -and $script:ThrottleProfile -eq 'balanced' -and $script:Distro -eq 'Ubuntu-24.04' -and $script:Port -eq 8790) 'resume restores autostart/profile/distro/port'
  $script:BoundParams = @{ Resume = $true; ThrottleProfile = 'max' }; $script:ThrottleProfile = 'max'
  Import-ResumeSettings
  Assert ($script:ThrottleProfile -eq 'max') 'explicit parameter wins over resume.json'
  $ps64Len = 'C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe'.Length + 2
  $cmdLen = $ps64Len + (' -NoProfile -ExecutionPolicy Bypass -File "C:\Users\ABCDEFGHIJKLMNOPQRST\AppData\Local\SiworldDashboard\Setup\SIWORLD-Setup.ps1" -Resume').Length
  Assert ($cmdLen -lt 260) "RunOnce command fits in 260 chars even with a 20-char user name ($cmdLen)"
  Assert ($setupSrc -notmatch "argList \+= @\('-PresetAddress'") 'resume command line never carries the address'
} finally { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmpApp }

# v1.1.3: broken distros are skipped; install path uses --web-download first and has a direct-image fallback
$script:BrokenDistros = @('Ubuntu')
Assert ((Resolve-WslUbuntuName @('Ubuntu','Ubuntu-24.04') 'Ubuntu-24.04') -eq 'Ubuntu-24.04') 'broken Ubuntu skipped, Ubuntu-24.04 chosen'
Assert ((Resolve-WslUbuntuName @('Ubuntu') 'Ubuntu-24.04') -eq 'Ubuntu-24.04') 'only broken one listed: preferred kept (will be installed)'
$script:BrokenDistros = @()
$setupSrc3 = Get-Content -Raw (Join-Path $PSScriptRoot '../../windows/SIWORLD-Setup.ps1')
Assert ($setupSrc3 -match "'--install', '-d', \`$online, '--web-download', '--no-launch'") 'first install attempt is --web-download'
Assert ($setupSrc3 -match "Invoke-WslLive @\('--update', '--web-download'\)") 'update uses --web-download first'
Assert ($setupSrc3 -match 'releases\.ubuntu\.com/noble/SHA256SUMS') 'direct image fallback verifies Ubuntu SHA256SUMS'
Assert ($setupSrc3 -notmatch "Invoke-Wsl @\('--install'") 'wsl --install is never run with captured (hidden) output'

if ($fail) { Write-Output "$fail failed"; exit 1 } else { Write-Output 'all windows logic tests passed' }
