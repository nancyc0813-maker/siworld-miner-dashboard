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
Assert ((Get-LauncherName 'Ubuntu') -eq 'ubuntu.exe') 'launcher Ubuntu'
Assert ((Get-LauncherName 'Ubuntu-24.04') -eq 'ubuntu2404.exe') 'launcher Ubuntu-24.04'
$u16 = "U`0b`0u`0n`0t`0u`0`r`0`n`0D`0e`0b`0i`0a`0n`0"
$list = Get-WslDistroName $u16
Assert ($list.Count -eq 2 -and $list[0] -eq 'Ubuntu' -and $list[1] -eq 'Debian') 'decode UTF-16 wsl -l output'
Assert ((Get-WslDistroName "* Ubuntu`r`n") -contains 'Ubuntu') 'default-distro star stripped'
Assert ((Get-MemoryPlan 16 8) -match 'only') 'warn <10 GiB'
Assert ((Get-MemoryPlan 16 11) -match 'Light') 'warn <12 GiB (Light)'
Assert ((Get-MemoryPlan 32 16) -eq '') 'no warning >=12 GiB'
$utf16 = [Text.Encoding]::Unicode.GetBytes("Ubuntu`r`nDebian`r`n")
$utf8 = [Text.Encoding]::UTF8.GetBytes("Ubuntu`r`nDebian`r`n")
Assert ((Get-WslDistroName (ConvertFrom-NativeByteArray $utf16)).Count -eq 2) 'decode UTF-16 bytes'
Assert ((Get-WslDistroName (ConvertFrom-NativeByteArray $utf8)).Count -eq 2) 'decode UTF-8 bytes (WSL_UTF8=1)'
Assert ((ConvertTo-NativeArgument 'a b') -eq '"a b"') 'arg quoting'
Assert ((ConvertTo-NativeArgument '') -eq '""') 'empty arg quoting'
if ($IsLinux) { $r = Invoke-Native -File '/bin/echo' -ArgList @('hello world'); Assert ($r.Code -eq 0 -and $r.Text -eq 'hello world') 'Invoke-Native runs a program' ; $r = Invoke-Native -File '/bin/sh' -ArgList @('-c','echo err >&2; exit 3'); Assert ($r.Code -eq 3 -and $r.Text -match 'err') 'Invoke-Native exit code + stderr' }
# security properties of the script text
$src = Get-Content -Raw (Join-Path $PSScriptRoot '../../windows/SIWORLD-Setup.ps1')
Assert ($src -notmatch 'Set-MpPreference|Add-MpPreference|netsh\s+advfirewall|New-NetFirewallRule|EnableLUA|Set-NetFirewallProfile') 'no Defender/firewall/UAC changes'
Assert ($src -notmatch 'Invoke-Expression|\biex\b') 'no Invoke-Expression'
Assert ($src -notmatch 'http://(?!127\.0\.0\.1)') 'no plain-http URLs (loopback only)'
Assert ($src -notmatch 'Invoke-RestMethod|Invoke-WebRequest[^\r\n]*-Method\s+(Post|Put)') 'no uploads'
if ($fail) { Write-Output "$fail failed"; exit 1 } else { Write-Output 'all windows logic tests passed' }
