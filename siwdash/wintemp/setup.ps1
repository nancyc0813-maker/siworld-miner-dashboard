# SIWORLD Miner Dashboard - install / remove the CPU temperature component. Runs ONCE with administrator rights after the
# user approved the Windows prompt. Install: the signed PawnIO driver (official installer, SHA-256 pinned) + the
# LibreHardwareMonitor library (official release, SHA-256 pinned) into an admin-only folder, and a SYSTEM scheduled task
# that runs reader.ps1. Remove: the task and that folder (and PawnIO, if this tool installed it). Never turns off any
# Windows protection. The result is written to %ProgramData%\SIWORLD Miner\temp-setup.json.
param([string]$Action = 'install', [string]$Src = '', [string]$RunId = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$PAWN_URL = 'https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe'
$PAWN_SHA = '1F519A22E47187F70A1379A48CA604981C4FCF694F4E65B734AAA74A9FBA3032'
$LHM_URL  = 'https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip'
$LHM_SHA  = '086D9F1B5A99E643EDC2CFAAAC16051685B551E4C5AC0B32A57C58C0E529C001'
$TASK = 'SIWORLD Miner CPU temperature'
$data = Join-Path $env:ProgramData 'SIWORLD Miner'
$app  = Join-Path $env:ProgramFiles 'SIWORLD Miner Temperature'
$status = Join-Path $data 'temp-setup.json'
function Done([bool]$ok, [string]$step, [string]$msg) {
  $o = [ordered]@{ ok = $ok; action = $Action; run = $RunId; step = $step; msg = $msg; ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
  try { New-Item -ItemType Directory -Force $data | Out-Null; Set-Content $status ($o | ConvertTo-Json -Compress) -Encoding UTF8 } catch {}
  if ($ok) { exit 0 } else { exit 1 }
}
function Get-Verified([string]$url, [string]$sha, [string]$dst) {
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $dst
  $got = (Get-FileHash $dst -Algorithm SHA256).Hash
  if ($got -ne $sha) { Remove-Item -Force $dst; throw "SHA-256 mismatch for $url" }
}
function Stop-Reader {
  Stop-ScheduledTask -TaskName $TASK -ErrorAction SilentlyContinue
  Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like "*$app*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Start-Sleep 2
}
$step = 'start'
Remove-Item -Force $status -ErrorAction SilentlyContinue   # never leave an older result that could be read as this one
try {
  if ($Action -eq 'remove') {
    $step = 'task'; Stop-Reader; Unregister-ScheduledTask -TaskName $TASK -Confirm:$false -ErrorAction SilentlyContinue
    $step = 'files'; Remove-Item -Recurse -Force $app -ErrorAction SilentlyContinue
    Remove-Item -Force (Join-Path $data 'cpu-temp.json') -ErrorAction SilentlyContinue
    $step = 'pawnio'
    if (Test-Path (Join-Path $data 'pawnio-by-siworld')) {
      $u = Join-Path $env:ProgramFiles 'PawnIO\uninstall.exe'
      if (Test-Path $u) { $p = Start-Process $u -ArgumentList '-uninstall','-silent' -PassThru; if (-not $p.WaitForExit(180000)) { $p.Kill() } }
      Remove-Item -Force (Join-Path $data 'pawnio-by-siworld') -ErrorAction SilentlyContinue
    }
    Done $true 'done' 'removed'
  }
  $step = 'folders'
  Stop-Reader      # installing again: the running reader holds the library files open
  foreach ($d in @($data, $app)) {
    if ((Test-Path $d) -and ((Get-Item $d -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "unsafe: $d is a link" }
  }
  New-Item -ItemType Directory -Force $data, $app | Out-Null
  # the reader runs as SYSTEM: only SYSTEM and administrators may change these folders (owner: Administrators, so an
  # account that created a folder first cannot give itself the rights back); everyone may read the result
  foreach ($d in @($app, $data)) {
    & icacls $d /setowner '*S-1-5-32-544' /T /C | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls setowner failed ($LASTEXITCODE)" }
    & icacls $d /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls failed ($LASTEXITCODE)" }
  }
  # nothing left that someone else made (a link or a hard link the SYSTEM reader would write through)
  Get-ChildItem $data -Force | Where-Object { $_.Name -like 'cpu-temp.json*' -or ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } | Remove-Item -Force -Recurse
  $tmp = Join-Path $app 'dl'; New-Item -ItemType Directory -Force $tmp | Out-Null
  $step = 'pawnio'
  $q = sc.exe query PawnIO; $exists = ($LASTEXITCODE -ne 1060)
  if ($exists -and -not ($q -match 'RUNNING')) {
    # PawnIO is already on this PC (installed by another program): never reinstall or claim it, only start it
    sc.exe start PawnIO | Out-Null; $sc = $LASTEXITCODE; Start-Sleep 2
    if ($sc -eq 1072) { throw 'REBOOT: PawnIO is being removed; restart Windows, then try again' }
    if (-not ((sc.exe query PawnIO) -match 'RUNNING')) { throw 'BLOCKED: the PawnIO driver did not start (Windows or antivirus blocked it)' }
  }
  if (-not $exists) {
    $exe = Join-Path $tmp 'PawnIO_setup.exe'
    Get-Verified $PAWN_URL $PAWN_SHA $exe
    if ((Get-AuthenticodeSignature $exe).Status -ne 'Valid') { throw 'PawnIO installer signature is not valid' }
    $p = Start-Process $exe -ArgumentList '-install','-silent' -PassThru
    if (-not $p.WaitForExit(180000)) { $p.Kill(); throw 'PawnIO installer timed out' }
    if ($p.ExitCode -ne 0) { throw "PawnIO installer exit $($p.ExitCode)" }
    Set-Content (Join-Path $data 'pawnio-by-siworld') 'PawnIO was installed by SIWORLD Miner Dashboard'
    Start-Sleep 2
    if (-not ((sc.exe query PawnIO) -match 'RUNNING')) { throw 'BLOCKED: the PawnIO driver did not start (Windows or antivirus blocked it)' }
  }
  $step = 'lhm'
  $zip = Join-Path $tmp 'lhm.zip'
  Get-Verified $LHM_URL $LHM_SHA $zip
  $x = Join-Path $tmp 'x'; Remove-Item -Recurse -Force $x -ErrorAction SilentlyContinue
  Expand-Archive $zip -DestinationPath $x -Force
  $lib = Get-ChildItem $x -Recurse -Filter LibreHardwareMonitorLib.dll | Select-Object -First 1
  if (-not $lib) { throw 'LibreHardwareMonitorLib.dll missing in the release' }
  $lhm = Join-Path $app 'lhm'; New-Item -ItemType Directory -Force $lhm | Out-Null
  Get-ChildItem $lib.DirectoryName -Filter *.dll | Copy-Item -Destination $lhm -Force
  $step = 'reader'
  if (-not $Src) { $Src = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'reader.ps1' }
  Copy-Item $Src (Join-Path $lhm 'reader.ps1') -Force
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
  $step = 'task'
  $act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $lhm 'reader.ps1') + '"')
  $trg = New-ScheduledTaskTrigger -AtStartup
  $pri = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
  $set = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
  Register-ScheduledTask -TaskName $TASK -Action $act -Trigger $trg -Principal $pri -Settings $set -Force | Out-Null
  Start-ScheduledTask -TaskName $TASK
  $step = 'first reading'
  $f = Join-Path $data 'cpu-temp.json'
  for ($i = 0; $i -lt 20; $i++) { Start-Sleep 1; if (Test-Path $f) { $r = Get-Content $f -Raw | ConvertFrom-Json; Done $true 'done' ("temp=" + $r.temp + " sensor=" + $r.sensor) } }
  Done $false 'first reading' 'the reader did not write a temperature within 20 seconds'
} catch {
  Done $false $step ($_.Exception.Message)
}
