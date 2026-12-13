# SIWORLD Miner update guard (written by the app next to update\pending.json; Windows PowerShell 5.1).
#
# The app that is being replaced starts this script and exits. The script:
#   1. installs the new version (/S) after checking it again against the SHA-256 from the owner-signed SHA256SUMS;
#   2. starts the new app and waits up to window_s seconds for its "started OK" mark (update\health.txt holding
#      the new version, written after this script started). If the app is not running it is started again, at most
#      max_starts times (a crash at start);
#   3. no mark in time: writes the version to update\bad-versions.txt (the app never installs it again) and puts the
#      previous version back ONCE with the kept previous installer, but only if that file still has the SHA-256 the
#      previous release's owner-signed SHA256SUMS lists (checked when it was kept, and again here).
# A HKCU RunOnce entry runs this script again (-Resume) at the next sign-in if the PC restarts during the wait.
# If the app was uninstalled meanwhile, the script stops without reinstalling anything.
# Mining runs in WSL and is never touched; only the window/tray app is replaced. Messages are ASCII on purpose.
# Text files: Windows PowerShell 5.1 reads a file without BOM in the ANSI code page, so every read says UTF8
# (pending.json holds non-ASCII paths, e.g. the install folder, and the app writes it as pure ASCII with \u escapes
# as well) and every write goes through Add-Utf8 (UTF-8 without BOM; the app reads these files as UTF-8).
# The start-check window counts only time the PC is awake: the app's own "started OK" timer stops while the PC sleeps.
param([switch]$Resume)

$ErrorActionPreference = 'Continue'
$Dir = Join-Path $env:LOCALAPPDATA 'SIWORLD Miner'
$Upd = Join-Path $Dir 'update'
$Log = Join-Path $Dir 'logs\app.log'
$PendingPath = Join-Path $Upd 'pending.json'
$Health = Join-Path $Upd 'health.txt'
$Bad = Join-Path $Upd 'bad-versions.txt'
$RunOnce = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
$RunOnceName = 'SIWORLD Miner Update Check'

function Add-Utf8($path, $line) {
    [System.IO.File]::AppendAllText($path, $line + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
}

function Say($m) {
    try { Add-Utf8 $Log ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' update guard: ' + $m) } catch { }
}

if (-not (Test-Path -LiteralPath $PendingPath)) { exit 0 }
try { $p = Get-Content -LiteralPath $PendingPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { Say 'pending.json unreadable; nothing to do'; exit 0 }
$newVersion = [string]$p.new_version

function Finish {
    Remove-ItemProperty -Path $RunOnce -Name $RunOnceName -ErrorAction SilentlyContinue
    # remove the plan only if it is still ours (the new app may already have started a newer update)
    try {
        $now = Get-Content -LiteralPath $PendingPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ([string]$now.new_version -eq $newVersion) { Remove-Item -LiteralPath $PendingPath -Force -ErrorAction SilentlyContinue }
    } catch { }
}

# survive a restart during the wait: run again once at the next sign-in. Set after the installer, because an
# upgrade runs the old uninstaller first.
function Arm {
    $me = 'powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $PSCommandPath + '" -Resume'
    try { if (-not (Test-Path $RunOnce)) { New-Item -Path $RunOnce -Force | Out-Null } } catch { }
    Set-ItemProperty -Path $RunOnce -Name $RunOnceName -Value $me -ErrorAction SilentlyContinue
}

$start = Get-Date
$installOk = $true
if (-not $Resume) {
    Start-Sleep -Seconds 2   # let the old app exit
    $newInst = [string]$p.new_installer
    $code = -1
    $gotNew = ''
    try { $gotNew = (Get-FileHash -Algorithm SHA256 -LiteralPath $newInst).Hash.ToLower() } catch { }
    if ($gotNew.Length -ne 64 -or $gotNew -ne ([string]$p.new_sha256).ToLower()) {
        # changed on disk since the app checked it: install nothing, the old version stays
        Say ("new installer does not match its signed SHA-256; refused, nothing installed")
        Finish
        Start-Process -FilePath ([string]$p.app_exe) -ErrorAction SilentlyContinue
        exit 1
    }
    try {
        $r = Start-Process -FilePath $newInst -ArgumentList '/S' -Wait -PassThru
        $code = $r.ExitCode
    } catch { $code = -1 }
    Say ("installer for " + $newVersion + " exit " + $code)
    $installOk = ($code -eq 0)
    Arm
    Start-Process -FilePath ([string]$p.app_exe) -ErrorAction SilentlyContinue
} else {
    Say ("resumed after sign-in, waiting for " + $newVersion)
    Arm
    Start-Sleep -Seconds 30  # the sign-in entry starts the app itself
}

# the new version's "started OK" mark: its version, written after this script started
function Test-Healthy {
    if (-not (Test-Path -LiteralPath $Health)) { return $false }
    $h = Get-Item -LiteralPath $Health
    $v = ''
    try { $v = (Get-Content -LiteralPath $Health -Raw -Encoding UTF8).Trim([char[]]@([char]0xFEFF, [char]32, [char]9, [char]13, [char]10)) } catch { }
    # a failed install leaves the old version in place: then any fresh mark means the app works again
    return ($h.LastWriteTime -ge $start -and ($v -eq $newVersion -or -not $installOk))
}

$window = [int]$p.window_s
if ($window -lt 60) { $window = 900 }
$maxStarts = [int]$p.max_starts
$starts = 0
$ok = $false
# Awake time only. Wall clock (Get-Date) runs on while the PC sleeps (lid closed) but the app's timer does not, so a
# healthy version would miss a wall-clock deadline and be rolled back. Sum the loop's steps instead; a step that took
# far longer than it should is a sleep (or a clock jump): count only the step and leave the app at least 5 awake
# minutes from then on (the extra time is limited to one more window).
$step = 10
$awake = 0
$extra = 0
$last = Get-Date
while ($awake -lt ($window + $extra)) {
    if ($installOk -and -not (Test-Path -LiteralPath ([string]$p.app_exe))) {
        Say 'app was uninstalled during the check; nothing more to do'
        Finish
        exit 0
    }
    if (Test-Healthy) { $ok = $true; break }
    if (-not (Get-Process -Name 'SIWORLD-Miner' -ErrorAction SilentlyContinue) -and $starts -lt $maxStarts) {
        $starts++
        Say ("app not running; start " + $starts + "/" + $maxStarts)
        Start-Process -FilePath ([string]$p.app_exe) -ArgumentList '--background' -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds $step
    $now = Get-Date
    $gap = ($now - $last).TotalSeconds
    $last = $now
    if ($gap -gt ($step + 60) -or $gap -lt 0) {
        $left = $window + $extra - $awake - $step
        if ($left -lt 300 -and $extra -lt $window) { $extra += 300 - $left }
        Say ("the PC slept or the clock jumped (" + [int]$gap + " s for a " + $step + " s step); start check extended, awake " + [int]$awake + " s of " + ($window + $extra) + " s")
        $awake += $step
    } else {
        $awake += $gap
    }
}
# one last look before anything is marked bad (the mark may have come during the last step)
if (-not $ok -and (Test-Healthy)) { $ok = $true }

if ($ok) {
    Say ("version " + $newVersion + " started OK")
    Finish
    exit 0
}

# not healthy in time: never again this version, and put the previous one back once
if ($installOk) {
    try { Add-Utf8 $Bad $newVersion } catch { Say ("could not write bad-versions.txt: " + $_) }
    Say ("version " + $newVersion + " failed the start check (no OK mark within " + [int]$awake + " s awake time); marked bad, it will not be installed again")
}
Finish   # before the rollback: whatever happens next, it runs only once

$prev = [string]$p.prev_installer
$want = ([string]$p.prev_sha256).ToLower()
if (-not $prev -or -not (Test-Path -LiteralPath $prev)) {
    Say ("no kept installer of " + $p.prev_version + "; install that version by hand from the GitHub releases page")
    exit 1
}
$got = ''
try { $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $prev).Hash.ToLower() } catch { }
if ($want.Length -ne 64 -or $got -ne $want) {
    Say ("kept installer of " + $p.prev_version + " does not match its signed SHA-256; not run")
    exit 1
}
Get-Process -Name 'SIWORLD-Miner' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
try {
    $r = Start-Process -FilePath $prev -ArgumentList '/S' -Wait -PassThru
    Say ("rolled back to " + $p.prev_version + ": installer exit " + $r.ExitCode)
} catch { Say ("rollback installer could not start: " + $_) }
Start-Process -FilePath ([string]$p.app_exe) -ArgumentList '--background' -ErrorAction SilentlyContinue
exit 0
