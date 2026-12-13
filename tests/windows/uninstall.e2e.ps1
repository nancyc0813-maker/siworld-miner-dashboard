# End-to-end test of the Windows "Apps" uninstaller of the real NSIS installer (CI only: installs the app for the
# current user, writes HKCU Run/RunOnce values, %USERPROFILE%\.wslconfig and a scheduled task).
# Scenario 1: a PC the app set up (state.json) whose .wslconfig the app changed (files exactly as merge_wslconfig
#             leaves them: wslconfig.original / .added / .touched), sign-in entries present; silent uninstall (/S).
# Scenario 2: the CPU temperature component is present (stand-in scheduled task with its name) and the user's own
#             .wslconfig was never changed by the app; silent uninstall leaves the component by design (no
#             administrator prompt under /S) with remove-cpu-temperature.cmd; running that remover removes it.
# WSL is not needed: state.json has no distro, so no WSL command touches a Linux. Every check prints PASS or FAIL.
# ASCII only (Windows PowerShell 5.1 reads .ps1 as ANSI).
param([Parameter(Mandatory = $true)][string]$Installer)
$ErrorActionPreference = 'Stop'
$script:fails = 0
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Host "PASS $what" } else { Write-Host "FAIL $what"; $script:fails++ }
}
$Run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$RunOnce = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
$Task = 'SIWORLD Miner CPU temperature'
$AppDir = Join-Path $env:LOCALAPPDATA 'SIWORLD Miner'
$UserProf = [Environment]::GetFolderPath('UserProfile')
$WslCfg = Join-Path $UserProf '.wslconfig'
$Utf8 = New-Object Text.UTF8Encoding($false)
"PowerShell " + $PSVersionTable.PSVersion
"installer: $Installer  SHA-256 " + (Get-FileHash -Algorithm SHA256 -LiteralPath $Installer).Hash
"user profile: $UserProf"

# ---- what this runner has (documented, not asserted) ----
$wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue
if ($wsl) {
    $o = Join-Path $env:TEMP 'wsl-status.txt'
    $p = Start-Process wsl.exe -ArgumentList '--status' -NoNewWindow -PassThru -RedirectStandardOutput $o
    $null = $p.Handle
    if (-not $p.WaitForExit(30000)) { $p.Kill(); Write-Host 'INFO wsl --status did not answer in 30 s' }
    else { Write-Host ("INFO wsl.exe present, wsl --status exit " + $p.ExitCode + ": " + (([IO.File]::ReadAllText($o)) -replace "`0", '').Trim()) }
} else { Write-Host 'INFO wsl.exe not present on this runner' }

function Uninstall-Key {
    Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall' -ErrorAction SilentlyContinue |
        Where-Object { (Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue).DisplayName -like 'SIWORLD*' } | Select-Object -First 1
}
function Stop-App { Get-Process -Name 'SIWORLD-Miner' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }
function Val($key, $name) { $v = Get-ItemProperty -Path $key -Name $name -ErrorAction SilentlyContinue; if ($v) { $v.$name } else { $null } }
function Siworld-Values {
    foreach ($k in @($Run, $RunOnce)) {
        $props = Get-ItemProperty -Path $k -ErrorAction SilentlyContinue
        if (-not $props) { continue }
        foreach ($pr in $props.PSObject.Properties) {
            if ($pr.Name -like 'PS*') { continue }
            if ($pr.Name -match 'SIWORLD|Siworld' -or [string]$pr.Value -match 'SIWORLD|Siworld') { "$k\$($pr.Name) = $($pr.Value)" }
        }
    }
}
function Task-Exists { return [bool](Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) }

function Install-App {
    $p = Start-Process -FilePath $Installer -ArgumentList '/S' -PassThru -Wait
    Write-Host "installer /S exit $($p.ExitCode)"
    Start-Sleep -Seconds 5
    $running = @(Get-Process -Name 'SIWORLD-Miner' -ErrorAction SilentlyContinue).Count
    Write-Host "INFO app processes after silent install: $running (stopped for the test)"
    Stop-App
    $k = Uninstall-Key
    if (-not $k) { throw 'no Apps (Uninstall) entry for SIWORLD after install' }
    $props = Get-ItemProperty -LiteralPath $k.PSPath
    $u = [string]$props.UninstallString
    $exe = if ($u.StartsWith('"')) { $u.Substring(1, $u.IndexOf('"', 1) - 1) } else { ($u -split ' /')[0] }
    $dir = if ($props.InstallLocation) { ([string]$props.InstallLocation).Trim('"').TrimEnd('\') } else { Split-Path $exe }
    Write-Host "Apps entry: $($k.PSChildName)  uninstaller: $exe  QuietUninstallString: $($props.QuietUninstallString)"
    return @{ Key = $k.PSPath; Uninstaller = $exe; Dir = $dir }
}

function Uninstall-App($i) {
    # what "Uninstall" in Settings > Apps runs, silent. NSIS copies itself to %TEMP% and returns at once: wait for it.
    $t0 = Get-Date
    $p = Start-Process -FilePath $i.Uninstaller -ArgumentList '/S' -PassThru -Wait
    Write-Host "uninstaller /S exit $($p.ExitCode)"
    while (((Get-Date) - $t0).TotalSeconds -lt 300) {
        $busy = Get-Process | Where-Object { $_.Name -like 'Un_*' -or $_.Name -eq 'SIWORLD-Miner' -or $_.Name -like 'uninstall*' }
        if (-not $busy -and -not (Test-Path -LiteralPath $i.Dir)) { break }
        Start-Sleep -Seconds 3
    }
    Start-Sleep -Seconds 3
    Write-Host ("uninstall finished after " + [int]((Get-Date) - $t0).TotalSeconds + " s")
}

function App-Log { $l = Join-Path $AppDir 'logs\app.log'; if (Test-Path -LiteralPath $l) { [IO.File]::ReadAllText($l, [Text.Encoding]::UTF8) } else { '' } }

$hadCfg = Test-Path -LiteralPath $WslCfg
if ($hadCfg) { Copy-Item -LiteralPath $WslCfg "$WslCfg.ci-backup" -Force }
if (Task-Exists) { throw "runner already has a task named $Task" }

# ===================== scenario 1 =====================
Write-Host "`n=== scenario 1: set-up PC, .wslconfig changed by the app, silent uninstall ==="
New-Item -ItemType Directory -Force $AppDir | Out-Null
foreach ($f in 'wslconfig.original', 'wslconfig.added', 'wslconfig.touched', 'remove-cpu-temperature.cmd', 'remove-cpu-temperature.ps1') { Remove-Item -LiteralPath (Join-Path $AppDir $f) -Force -ErrorAction SilentlyContinue }
# a set-up PC without a WSL distro (no WSL on the runner): installed, nothing to stop in Linux
[IO.File]::WriteAllText((Join-Path $AppDir 'state.json'), '{"installed":true,"version":"2.0.3"}', $Utf8)
$i = Install-App
Check (Test-Path -LiteralPath (Join-Path $i.Dir 'SIWORLD-Miner.exe')) "pre: app installed in $($i.Dir)"
Check ([bool](Val $Run 'SIWORLD Miner')) 'pre: HKCU Run "SIWORLD Miner" written by the installer (state.json exists)'
# the user's own file, then the app's change exactly as merge_wslconfig writes it (it had memory, so only the idle
# timeouts were added, and recorded)
$orig = "[wsl2]`r`nmemory=6GB`r`nprocessors=2`r`n"
$merged = "[wsl2]`r`nvmIdleTimeout=-1`r`nmemory=6GB`r`nprocessors=2`r`n`r`n[general]`r`ninstanceIdleTimeout=-1`r`n"
[IO.File]::WriteAllText((Join-Path $AppDir 'wslconfig.original'), $orig, $Utf8)
[IO.File]::WriteAllText((Join-Path $AppDir 'wslconfig.added'), "vmIdleTimeout=-1`ninstanceIdleTimeout=-1`n", $Utf8)
[IO.File]::WriteAllText((Join-Path $AppDir 'wslconfig.touched'), "clean`n", $Utf8)
[IO.File]::WriteAllText($WslCfg, $merged, $Utf8)
$exeQ = '"' + (Join-Path $i.Dir 'SIWORLD-Miner.exe') + '"'
if (-not (Test-Path $RunOnce)) { New-Item -Path $RunOnce -Force | Out-Null }   # a fresh profile has no RunOnce key
Set-ItemProperty -Path $RunOnce -Name 'SIWORLD Miner Setup' -Value "$exeQ --resume"
Set-ItemProperty -Path $RunOnce -Name 'SIWORLD Miner Update Check' -Value ('powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + (Join-Path $AppDir 'update\update-guard.ps1') + '" -Resume')
Write-Host ("pre: sign-in entries:`n  " + ((Siworld-Values) -join "`n  "))
Check (-not (Task-Exists)) "pre: no scheduled task '$Task'"

Uninstall-App $i
$log = App-Log
Write-Host "--- app.log (uninstall lines) ---"
($log -split "`r?`n" | Where-Object { $_ -match 'uninstall' }) | ForEach-Object { Write-Host "  $_" }
Check (-not (Test-Path -LiteralPath $i.Dir)) 'install folder removed'
Check (-not (Test-Path -LiteralPath $i.Key)) 'Apps (Uninstall) registry entry removed'
Check ($null -eq (Val $Run 'SIWORLD Miner')) 'HKCU Run "SIWORLD Miner" removed'
Check ($null -eq (Val $RunOnce 'SIWORLD Miner Setup')) 'HKCU RunOnce "SIWORLD Miner Setup" removed'
Check ($null -eq (Val $RunOnce 'SIWORLD Miner Update Check')) 'HKCU RunOnce "SIWORLD Miner Update Check" removed'
$left = @(Siworld-Values)
Check ($left.Count -eq 0) ("no HKCU Run/RunOnce value mentions SIWORLD" + $(if ($left.Count) { ': ' + ($left -join '; ') } else { '' }))
Check (-not (Task-Exists)) "no scheduled task '$Task'"
Check ($log -match 'uninstall from Windows Apps') 'the app''s --uninstall clean-up ran (app.log)'
Check ($log -match 'Recorded') '.wslconfig plan: only recorded lines (wslconfig.touched = clean)'
$now = if (Test-Path -LiteralPath $WslCfg) { [IO.File]::ReadAllText($WslCfg) } else { '<deleted>' }
Write-Host "--- .wslconfig after uninstall ---`n$now---"
Check ($now -eq $orig) '.wslconfig is the user''s original file again (byte for byte)'
Check ($now -match '(?m)^memory=6GB' -and $now -match '(?m)^processors=2') 'user-written .wslconfig values (memory=6GB, processors=2) preserved'
Check ($now -notmatch 'IdleTimeout') 'the app''s idle-timeout lines removed'
Check (-not (Test-Path -LiteralPath (Join-Path $AppDir 'wslconfig.touched')) -and -not (Test-Path -LiteralPath (Join-Path $AppDir 'wslconfig.added'))) 'app''s .wslconfig records cleared'
Check (-not (Test-Path -LiteralPath (Join-Path $AppDir 'state.json'))) 'state.json removed'
Check (@(Get-Process -Name 'SIWORLD-Miner' -ErrorAction SilentlyContinue).Count -eq 0) 'no SIWORLD-Miner process left'

# ===================== scenario 2 =====================
Write-Host "`n=== scenario 2: CPU temperature component present, user's own .wslconfig, silent uninstall ==="
foreach ($f in 'wslconfig.original', 'wslconfig.added', 'wslconfig.touched', 'state.json', 'remove-cpu-temperature.cmd', 'remove-cpu-temperature.ps1') { Remove-Item -LiteralPath (Join-Path $AppDir $f) -Force -ErrorAction SilentlyContinue }
$own = "[wsl2]`r`nmemory=4GB`r`nvmIdleTimeout=-1`r`n"   # looks like the app's line, but the user wrote it
[IO.File]::WriteAllText($WslCfg, $own, $Utf8)
$i = Install-App
$act = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c exit 0'
$trg = New-ScheduledTaskTrigger -Once -At (Get-Date).AddYears(1)
Register-ScheduledTask -TaskName $Task -Action $act -Trigger $trg -Force | Out-Null
Check (Task-Exists) "pre: stand-in scheduled task '$Task' registered"
Uninstall-App $i
$log = App-Log
Check (-not (Test-Path -LiteralPath $i.Dir)) 'scenario 2: install folder removed'
Check (@(Siworld-Values).Count -eq 0) 'scenario 2: no HKCU Run/RunOnce value mentions SIWORLD'
Check ([IO.File]::ReadAllText($WslCfg) -eq $own) 'scenario 2: .wslconfig the app never changed left exactly as the user wrote it'
$cmd = Join-Path $AppDir 'remove-cpu-temperature.cmd'
Check ($log -match 'silent \(--quiet\), so no administrator prompt') 'scenario 2: silent uninstall showed no administrator prompt (logged)'
Check ((Task-Exists) -and (Test-Path -LiteralPath $cmd) -and (Test-Path -LiteralPath (Join-Path $AppDir 'remove-cpu-temperature.ps1'))) 'scenario 2: component left on purpose with remove-cpu-temperature.cmd/.ps1'
# the user runs the left remover as administrator later (this runner is already elevated)
$p = Start-Process powershell.exe -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $AppDir 'remove-cpu-temperature.ps1') + '" remove') -PassThru -Wait
Check ($p.ExitCode -eq 0) "scenario 2: remove-cpu-temperature.ps1 remove exit $($p.ExitCode)"
Check (-not (Task-Exists)) "scenario 2: after the remover, no scheduled task '$Task'"

# leave the runner as it was
Unregister-ScheduledTask -TaskName $Task -Confirm:$false -ErrorAction SilentlyContinue
if ($hadCfg) { Move-Item "$WslCfg.ci-backup" $WslCfg -Force } else { Remove-Item -LiteralPath $WslCfg -Force -ErrorAction SilentlyContinue }

Write-Host "`nuninstall e2e: $script:fails failure(s)"
if ($script:fails) { exit 1 }
exit 0
