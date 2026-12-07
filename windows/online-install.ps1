<#
  SIWORLD Miner Dashboard - in-memory Windows installer (no browser download, so no SmartScreen prompt).
  Downloads SIWORLD-Setup.ps1 from the GitHub release, verifies its SHA-256 against SHA256SUMS
  (fails closed: nothing runs on a mismatch or a missing entry), then runs it with Windows PowerShell.
  This file is ASCII-only and has NO byte-order mark on purpose: Windows PowerShell 5.1 "irm" decodes
  GitHub release assets as Latin-1, so a BOM would become "i>>?" text and break "| iex".

  Win+R (Windows key + R), paste, Enter:
    powershell -NoExit -NoP -EP Bypass -c "[Net.ServicePointManager]::SecurityProtocol=3072;irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1|iex"

  PowerShell window:
    irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1 | iex

  Dry run (changes nothing):
    $env:SIW_CHECK='1'; irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1 | iex
#>
[CmdletBinding()]
param(
  [switch]$Check,
  [switch]$Uninstall,
  [switch]$RemoveMiner,
  [switch]$Yes,
  [switch]$Force,
  [switch]$NoOpen,
  [switch]$AddDefenderExclusion,
  [string]$PresetAddress = '',
  [Alias('Profile')][ValidateSet('eco', 'balanced', 'max')][string]$ThrottleProfile = 'eco',
  [switch]$AutoStart,
  [string]$Distro = 'Ubuntu',
  [int]$Port = 8787,
  [string]$Release = 'latest'
)
$ErrorActionPreference = 'Stop'
try {
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 }
if ($Release -notmatch '^(latest|v[0-9][0-9A-Za-z._-]*)$') { throw "invalid -Release '$Release'" }
$base = if ($Release -eq 'latest') {
  'https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download'
} else {
  "https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/download/$Release"
}

function Get-SiwBytes([string]$url) {
  $last = $null
  for ($i = 1; $i -le 4; $i++) {
    try {
      $wc = New-Object Net.WebClient
      $wc.Headers['User-Agent'] = 'SIWORLD-Online-installer'
      return , $wc.DownloadData($url)
    } catch { $last = $_; Write-Host "[siworld] download failed (try $i/4): $url - $($_.Exception.Message)" -ForegroundColor Yellow; Start-Sleep -Seconds (2 * $i) }
  }
  throw "could not download $url ($($last.Exception.Message)). Check the internet connection and try again."
}
function Get-SiwSha256([byte[]]$b) {
  $h = [Security.Cryptography.SHA256]::Create()
  try { return ([BitConverter]::ToString($h.ComputeHash($b))).Replace('-', '').ToLowerInvariant() } finally { $h.Dispose() }
}

try {
  Write-Host "[siworld] downloading SHA256SUMS and SIWORLD-Setup.ps1 from $base"
  $sums = [Text.Encoding]::UTF8.GetString((Get-SiwBytes "$base/SHA256SUMS"))
  $bytes = Get-SiwBytes "$base/SIWORLD-Setup.ps1"
  $want = $null
  foreach ($line in ($sums -split '\r?\n')) {
    if ($line -match '^\s*([0-9a-fA-F]{64})\s+\*?SIWORLD-Setup\.ps1\s*$') { $want = $Matches[1].ToLowerInvariant(); break }
  }
  if (-not $want) { throw 'SHA256SUMS did not list SIWORLD-Setup.ps1. Refusing to run.' }
  $got = Get-SiwSha256 $bytes
  if ($got -ne $want) { throw "SHA-256 MISMATCH for SIWORLD-Setup.ps1 (published $want, got $got). Refusing to run." }
  Write-Host "[siworld] SIWORLD-Setup.ps1 SHA-256 verified: $got"

  # Run it as a real script file in 64-bit Windows PowerShell (same as the .bat): correct script scope,
  # resume-after-reboot can copy it, and the execution policy of this window does not matter.
  $root = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { [IO.Path]::GetTempPath() }
  $dir = Join-Path (Join-Path $root 'SiworldDashboard') 'Setup'
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $file = Join-Path $dir 'SIWORLD-Setup-online.ps1'
  [IO.File]::WriteAllBytes($file, $bytes)
  if ((Get-SiwSha256 ([IO.File]::ReadAllBytes($file))) -ne $want) { throw "the saved copy of SIWORLD-Setup.ps1 changed on disk ($file). Refusing to run." }

  $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $n = Join-Path $env:SystemRoot 'sysnative\WindowsPowerShell\v1.0\powershell.exe'
    if (Test-Path -LiteralPath $n) { $ps = $n }
  }
  $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $file)
  if ($Check -or $env:SIW_CHECK -eq '1') { $a += '-Check' }
  if ($Uninstall) { $a += '-Uninstall' }
  if ($RemoveMiner) { $a += '-RemoveMiner' }
  if ($Yes) { $a += '-Yes' }
  if ($Force) { $a += '-Force' }
  if ($NoOpen) { $a += '-NoOpen' }
  if ($AddDefenderExclusion) { $a += '-AddDefenderExclusion' }
  if ($PresetAddress) {
    $pa = $PresetAddress.Trim()
    if ($pa -notmatch '^sivf1[a-z2-7]{2037}$') { throw 'the preset address is not a full public sivf1 address. Never paste recovery words or keys.' }
    $a += @('-PresetAddress', $pa)
  }
  if ($PSBoundParameters.ContainsKey('ThrottleProfile') -or $PresetAddress) { $a += @('-ThrottleProfile', $ThrottleProfile) }
  if ($AutoStart) { $a += '-AutoStart' }
  if ($PSBoundParameters.ContainsKey('Distro')) { $a += @('-Distro', $Distro) }
  if ($PSBoundParameters.ContainsKey('Port')) { $a += @('-Port', "$Port") }
  & $ps @a
  $global:LASTEXITCODE = $LASTEXITCODE
} catch {
  Write-Host "[siworld] ERROR: $($_.Exception.Message)" -ForegroundColor Red
  Write-Host '[siworld] Nothing was installed by this step. Copy this window and send it to whoever helps you.' -ForegroundColor Yellow
  $global:LASTEXITCODE = 1
}
