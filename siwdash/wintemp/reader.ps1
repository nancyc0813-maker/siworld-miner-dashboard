# SIWORLD Miner Dashboard - CPU temperature reader (runs as SYSTEM from a scheduled task, installed only when the
# user pressed "Show temperature" and approved the Windows administrator prompt). Reads the CPU sensors through
# LibreHardwareMonitorLib + the signed PawnIO driver and writes ONE number to %ProgramData%\SIWORLD Miner\cpu-temp.json
# every 3 seconds. Nothing is sent anywhere.
$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Get-ChildItem $dir -Filter *.dll | ForEach-Object { try { [Reflection.Assembly]::LoadFrom($_.FullName) | Out-Null } catch {} }
$out = Join-Path $env:ProgramData 'SIWORLD Miner\cpu-temp.json'
$c = New-Object LibreHardwareMonitor.Hardware.Computer
$c.IsCpuEnabled = $true
$c.Open()
while ($true) {
  $pick = $null; $pickRank = 0; $name = $null; $max = $null; $maxName = $null
  foreach ($h in $c.Hardware) {
    if ([string]$h.HardwareType -ne 'Cpu') { continue }
    $h.Update()
    foreach ($s in $h.Sensors) {
      if ([string]$s.SensorType -ne 'Temperature' -or $null -eq $s.Value -or $s.Value -le 0 -or $s.Value -gt 125) { continue }
      # Tdie (the real die temperature) first; AMD's Tctl can read up to ~27 C higher on older Ryzen, so it only
      # counts when there is neither Tdie nor a Package sensor
      $rank = if ($s.Name -match 'Tdie') { 3 } elseif ($s.Name -match 'Package') { 2 } elseif ($s.Name -match 'Tctl') { 1 } else { 0 }
      if ($rank -gt 0) { if ($null -eq $pick -or $rank -gt $pickRank -or ($rank -eq $pickRank -and $s.Value -gt $pick)) { $pick = [double]$s.Value; $name = $s.Name; $pickRank = $rank } }
      elseif ($s.Name -match 'Core') { if ($null -eq $max -or $s.Value -gt $max) { $max = [double]$s.Value; $maxName = $s.Name } }
    }
  }
  if ($null -eq $pick) { $pick = $max; $name = $maxName }
  $o = [ordered]@{ ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); temp = $(if ($null -ne $pick) { [math]::Round($pick, 1) } else { $null }); sensor = $name }
  try { Set-Content -Path ($out + '.tmp') -Value ($o | ConvertTo-Json -Compress) -Encoding ASCII; Move-Item -Force ($out + '.tmp') $out } catch {}
  Start-Sleep -Seconds 3
}
