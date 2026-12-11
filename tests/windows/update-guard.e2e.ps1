# End-to-end test of desktop/src-tauri/src/update-guard.ps1 on real Windows PowerShell 5.1 (CI only: it writes to
# HKCU RunOnce and creates C:\<non-ASCII>\...). Non-ASCII user folder, pending.json written exactly as the app writes
# it (tests/windows/pending_json.py == rollout::pending_json, see tests/test_pending_json.py), stub installers whose
# SHA-256 match, a fake app that writes the "started OK" mark (healthy) or crashes at start (broken).
# window_s is taken from pending.json (the guard's own input, minimum 60); CI uses 60 instead of 900 to finish quickly.
# Every check prints PASS or FAIL; exit 1 if any FAIL. ASCII only (Windows PowerShell 5.1 reads .ps1 as ANSI).
param([int]$WindowS = 60)
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$GuardSrc = Join-Path $Repo 'desktop\src-tauri\src\update-guard.ps1'
$script:fails = 0
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Host "PASS $what" } else { Write-Host "FAIL $what"; $script:fails++ }
}
function U([int[]]$codes) { -join ($codes | ForEach-Object { [char]$_ }) }

"PowerShell " + $PSVersionTable.PSVersion + " (" + $PSVersionTable.PSEdition + ")"
Check ($PSVersionTable.PSVersion.Major -eq 5) 'running under Windows PowerShell 5.1'

# C:\<ce shi> <yong hu>\AppData\Local\SIWORLD <kuang ji>  (Chinese user name and install folder)
$User = U @(0x6E2C, 0x8A66)
$User = $User + ' ' + (U @(0x7528, 0x6236))
$Root = 'C:\' + $User
$Lad = Join-Path $Root 'AppData\Local'
$InstDir = Join-Path $Lad ('SIWORLD ' + (U @(0x7926, 0x6A5F)))
$AppDir = Join-Path $Lad 'SIWORLD Miner'
$Upd = Join-Path $AppDir 'update'
$TempDir = Join-Path $Lad 'Temp'
$AppExe = Join-Path $InstDir 'SIWORLD-Miner.exe'
$NewInst = Join-Path $TempDir 'SIWORLD-Miner_2.0.4_x64-setup.exe'
$PrevInst = Join-Path $Upd ('prev-' + (U @(0x7926)) + '-SIWORLD-Miner_2.0.3_x64-setup.exe')
$RunOnce = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
$RunOnceName = 'SIWORLD Miner Update Check'
Write-Host "test folder: $Lad"

# ---- stub programs (compiled once into an ASCII folder) ----
$tmp = $env:RUNNER_TEMP
if (-not $tmp) { $tmp = $env:TEMP }
$Bin = Join-Path $tmp 'guard-stubs'
New-Item -ItemType Directory -Force $Bin | Out-Null
$app = @'
using System; using System.IO; using System.Text; using System.Threading;
public static class FakeApp {
  public static int Main(string[] args) {
    string dir = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "SIWORLD Miner");
    File.AppendAllText(Path.Combine(dir, "fakeapp-launches.txt"), "launch " + string.Join(" ", args) + "\r\n", new UTF8Encoding(false));
#if HEALTHY
    Thread.Sleep(3000);
    File.WriteAllText(Path.Combine(Path.Combine(dir, "update"), "health.txt"), "2.0.4\n", new UTF8Encoding(false));
    Thread.Sleep(30000);
    return 0;
#else
    return 1;
#endif
  }
}
'@
$inst = @'
using System; using System.IO; using System.Text;
public static class FakeInstaller {
  public static int Main(string[] args) {
    string me = System.Reflection.Assembly.GetEntryAssembly().Location;
    File.AppendAllText(me + ".runs.txt", "ran " + string.Join(" ", args) + "\r\n", new UTF8Encoding(false));
    return 0;
  }
}
'@
function Build($src, $out, $define) {
    $p = New-Object System.CodeDom.Compiler.CompilerParameters
    $p.GenerateExecutable = $true
    $p.OutputAssembly = $out
    $p.CompilerOptions = '/target:winexe' + $define
    $r = (New-Object Microsoft.CSharp.CSharpCodeProvider).CompileAssemblyFromSource($p, $src)
    if ($r.Errors.HasErrors) { $r.Errors | ForEach-Object { Write-Host $_ }; throw "compile failed: $out" }
}
Build $app (Join-Path $Bin 'healthy.exe') ' /define:HEALTHY'
Build $app (Join-Path $Bin 'broken.exe') ''
Build $inst (Join-Path $Bin 'installer.exe') ''

function Sha($f) { (Get-FileHash -Algorithm SHA256 -LiteralPath $f).Hash }
function Runs($f) { $r = "$f.runs.txt"; if (Test-Path -LiteralPath $r) { @(Get-Content -LiteralPath $r -Encoding UTF8 | Where-Object { $_ }) } else { @() } }
function Stop-Fake { Get-Process -Name 'SIWORLD-Miner' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 1 }

function Start-Guard([string[]]$extra) {
    $guard = Join-Path $Upd 'update-guard.ps1'
    $old = $env:LOCALAPPDATA
    $env:LOCALAPPDATA = $Lad     # the guard finds its files through %LOCALAPPDATA%, like on a user's PC
    try {
        $a = '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $guard + '"'
        if ($extra) { $a += ' ' + ($extra -join ' ') }
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $a -PassThru
        $null = $p.Handle   # keep the handle, or ExitCode stays empty in Windows PowerShell 5.1
    } finally { $env:LOCALAPPDATA = $old }
    $t0 = Get-Date
    if (-not $p.WaitForExit(900000)) { $p.Kill(); throw 'guard did not finish within 15 minutes' }
    $p.WaitForExit()
    return @{ Code = $p.ExitCode; Secs = [int]((Get-Date) - $t0).TotalSeconds }
}

function Prepare([string]$kind, [bool]$tamper) {
    Stop-Fake
    if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force }
    foreach ($d in @($InstDir, $Upd, (Join-Path $AppDir 'logs'), $TempDir)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
    Copy-Item -LiteralPath (Join-Path $Bin "$kind.exe") -Destination $AppExe
    Copy-Item -LiteralPath (Join-Path $Bin 'installer.exe') -Destination $NewInst
    Copy-Item -LiteralPath (Join-Path $Bin 'installer.exe') -Destination $PrevInst
    [IO.File]::WriteAllText((Join-Path $Upd 'bad-versions.txt'), "1.9.9`r`n", (New-Object Text.UTF8Encoding($false)))
    $newSha = Sha $NewInst
    if ($tamper) { $newSha = ('0' * 64) }   # the installer on disk no longer matches the signed SHA-256
    & python (Join-Path $Repo 'tests\windows\pending_json.py') (Join-Path $Upd 'pending.json') 'v2.0.4' $NewInst $newSha '2.0.3' $PrevInst (Sha $PrevInst) $AppExe --window-s $WindowS | Out-Null
    if ($LASTEXITCODE) { throw 'pending_json.py failed' }
    $pj = [IO.File]::ReadAllBytes((Join-Path $Upd 'pending.json'))
    Check (-not ($pj | Where-Object { $_ -gt 127 })) "pending.json is pure ASCII ($($pj.Length) bytes)"
    # what the app writes (lib.rs do_update): the script with CRLF line ends
    $g = [IO.File]::ReadAllText($GuardSrc).Replace("`r`n", "`n").Replace("`n", "`r`n")
    [IO.File]::WriteAllText((Join-Path $Upd 'update-guard.ps1'), $g, (New-Object Text.UTF8Encoding($false)))
    Remove-ItemProperty -Path $RunOnce -Name $RunOnceName -ErrorAction SilentlyContinue
}

function Log { $l = Join-Path $AppDir 'logs\app.log'; if (Test-Path -LiteralPath $l) { [IO.File]::ReadAllText($l, [Text.Encoding]::UTF8) } else { '' } }
function Launches { $f = Join-Path $AppDir 'fakeapp-launches.txt'; if (Test-Path -LiteralPath $f) { @(Get-Content -LiteralPath $f -Encoding UTF8 | Where-Object { $_ }) } else { @() } }
function RunOnceSet { $null -ne (Get-ItemProperty -Path $RunOnce -Name $RunOnceName -ErrorAction SilentlyContinue) }
function BadLines { @(Get-Content -LiteralPath (Join-Path $Upd 'bad-versions.txt') -Encoding UTF8 | Where-Object { $_ }) }

# ---------------- case 1: healthy new version ----------------
Write-Host "`n=== case 1: healthy new version (window $WindowS s) ==="
Prepare 'healthy' $false
$badBefore = Sha (Join-Path $Upd 'bad-versions.txt')
$r = Start-Guard @()
Write-Host "guard exit $($r.Code) after $($r.Secs) s"
Write-Host (Log)
Check ($r.Code -eq 0) 'healthy: guard exit code 0'
Check ((Runs $NewInst).Count -eq 1 -and (Runs $NewInst)[0] -eq 'ran /S') 'healthy: new installer (non-ASCII path from pending.json) ran once with /S'
Check ((Runs $PrevInst).Count -eq 0) 'healthy: previous installer NOT run (no rollback)'
Check ((Sha (Join-Path $Upd 'bad-versions.txt')) -eq $badBefore) 'healthy: bad-versions.txt untouched'
Check ((Log) -match 'version 2\.0\.4 started OK') 'healthy: log says started OK'
Check ((Log) -notmatch 'marked bad|rolled back') 'healthy: log has no rollback'
Check (-not (Test-Path -LiteralPath (Join-Path $Upd 'pending.json'))) 'healthy: pending.json removed'
Check (-not (RunOnceSet)) 'healthy: RunOnce update check removed'
Check ($r.Secs -lt $WindowS) "healthy: finished before the window ran out ($($r.Secs) s < $WindowS s)"
Stop-Fake

# ---------------- case 2: broken new version ----------------
Write-Host "`n=== case 2: broken new version (crashes at start, never writes the mark) ==="
Prepare 'broken' $false
$r = Start-Guard @()
Write-Host "guard exit $($r.Code) after $($r.Secs) s"
Write-Host (Log)
$bad = BadLines
Write-Host ("bad-versions.txt: " + ($bad -join ' | '))
Write-Host ("fake app launches: " + ((Launches) -join ' | '))
Check ($r.Code -eq 0) 'broken: guard exit code 0'
Check ($r.Secs -ge $WindowS) "broken: waited the whole window ($($r.Secs) s >= $WindowS s)"
Check ((Runs $NewInst).Count -eq 1) 'broken: new installer ran once'
Check (@($bad | Where-Object { $_ -eq '2.0.4' }).Count -eq 1) 'broken: 2.0.4 written to bad-versions.txt exactly once'
Check (@($bad | Where-Object { $_ -eq '1.9.9' }).Count -eq 1) 'broken: earlier bad-versions.txt entry kept'
$bb = [IO.File]::ReadAllBytes((Join-Path $Upd 'bad-versions.txt'))
Check (-not ($bb[0] -eq 0xEF -and $bb[1] -eq 0xBB)) 'broken: bad-versions.txt has no BOM'
$prevRuns = Runs $PrevInst
Check ($prevRuns.Count -eq 1 -and $prevRuns[0] -eq 'ran /S') 'broken: previous installer ran exactly once with /S (rollback)'
Check ((Log) -match 'version 2\.0\.4 failed the start check') 'broken: log says failed the start check'
Check ((Log) -match 'rolled back to 2\.0\.3: installer exit 0') 'broken: log says rolled back to 2.0.3'
$restarts = @((Launches) | Where-Object { $_ -match '--background' }).Count
# max_starts restarts inside the window + the one start after the rollback
Check ($restarts -le 4) "broken: app restarted at most max_starts (3) times + once after rollback ($restarts --background starts)"
Check (-not (Test-Path -LiteralPath (Join-Path $Upd 'pending.json'))) 'broken: pending.json removed (the plan runs only once)'
Check (-not (RunOnceSet)) 'broken: RunOnce update check removed'
Stop-Fake
# no loop: the guard started again (as at the next sign-in, and normally) does nothing more
$r2 = Start-Guard @('-Resume')
$r3 = Start-Guard @()
Start-Sleep -Seconds 5
Check ($r2.Code -eq 0 -and $r3.Code -eq 0 -and $r2.Secs -lt 20 -and $r3.Secs -lt 20) "no loop: guard run again (-Resume and normal) exits at once ($($r2.Secs) s, $($r3.Secs) s)"
Check ((Runs $PrevInst).Count -eq 1) 'no loop: previous installer still ran only once'
Check ((Runs $NewInst).Count -eq 1) 'no loop: new installer still ran only once'
Check (@(BadLines | Where-Object { $_ -eq '2.0.4' }).Count -eq 1) 'no loop: 2.0.4 still listed once'
Check (-not (RunOnceSet)) 'no loop: no RunOnce entry'
Stop-Fake

# ---------------- case 3: installer changed on disk ----------------
Write-Host "`n=== case 3: new installer does not match its signed SHA-256 ==="
Prepare 'healthy' $true
$badBefore = Sha (Join-Path $Upd 'bad-versions.txt')
$r = Start-Guard @()
Write-Host (Log)
Check ($r.Code -eq 1) 'tampered: guard exit code 1'
Check ((Runs $NewInst).Count -eq 0 -and (Runs $PrevInst).Count -eq 0) 'tampered: no installer run'
Check ((Log) -match 'does not match its signed SHA-256; refused') 'tampered: log says refused'
Check ((Sha (Join-Path $Upd 'bad-versions.txt')) -eq $badBefore) 'tampered: bad-versions.txt untouched'
Check (-not (Test-Path -LiteralPath (Join-Path $Upd 'pending.json'))) 'tampered: pending.json removed'
Check (-not (RunOnceSet)) 'tampered: no RunOnce entry'
Stop-Fake

Write-Host "`nupdate guard e2e: $script:fails failure(s)"
if ($script:fails) { exit 1 }
exit 0
