<#
  SIWORLD Miner Dashboard - in-memory Windows installer (no Mark-of-the-Web).
  Downloads SIWORLD-Setup.ps1 from the latest GitHub release, verifies its SHA-256
  against SHA256SUMS, then runs it. Nothing is "downloaded" in the browser, so
  SmartScreen / "this file came from the Internet" prompts do not apply.

  Public (paste into Windows PowerShell):
    irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1 | iex

  Dry run:
    & ([scriptblock]::Create((irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1))) -Check

  Preset (your PUBLIC sivf1 address only — never a seed or key):
    & ([scriptblock]::Create((irm https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download/SIWORLD-Online.ps1))) -PresetAddress 'sivf1...' -AutoStart -ThrottleProfile eco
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
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$base = if ($Release -eq 'latest') {
  'https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/latest/download'
} else {
  "https://github.com/nancyc0813-maker/siworld-miner-dashboard/releases/download/$Release"
}
$wc = New-Object Net.WebClient
$wc.Headers['User-Agent'] = 'SIWORLD-Online-installer'
Write-Host "[siworld] downloading SHA256SUMS and SIWORLD-Setup.ps1 from $base"
$sums = [Text.Encoding]::UTF8.GetString($wc.DownloadData("$base/SHA256SUMS"))
$bytes = $wc.DownloadData("$base/SIWORLD-Setup.ps1")
$got = ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($bytes))).Replace('-', '').ToLowerInvariant()
$want = $null
foreach ($line in ($sums -split '\r?\n')) {
  if ($line -match '^\s*([0-9a-fA-F]{64})\s+\*?SIWORLD-Setup\.ps1\s*$') { $want = $Matches[1].ToLowerInvariant(); break }
}
if (-not $want) { throw "SHA256SUMS did not list SIWORLD-Setup.ps1. Refusing to run." }
if ($got -ne $want) { throw "SHA-256 MISMATCH for SIWORLD-Setup.ps1 (published $want, got $got). Refusing to run." }
Write-Host "[siworld] SIWORLD-Setup.ps1 SHA-256 verified: $got"
# Decode as UTF-8 (skip a BOM if present) and invoke with the same switches you passed in.
$offset = 0
if ($bytes.Length -ge 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191) { $offset = 3 }
$text = [Text.Encoding]::UTF8.GetString($bytes, $offset, $bytes.Length - $offset)
$cmd = [scriptblock]::Create($text)
$pass = @{}
if ($Check) { $pass.Check = $true }
if ($Uninstall) { $pass.Uninstall = $true }
if ($RemoveMiner) { $pass.RemoveMiner = $true }
if ($Yes) { $pass.Yes = $true }
if ($Force) { $pass.Force = $true }
if ($NoOpen) { $pass.NoOpen = $true }
if ($AddDefenderExclusion) { $pass.AddDefenderExclusion = $true }
if ($PresetAddress) { $pass.PresetAddress = $PresetAddress }
if ($PSBoundParameters.ContainsKey('ThrottleProfile')) { $pass.ThrottleProfile = $ThrottleProfile }
if ($AutoStart) { $pass.AutoStart = $true }
if ($PSBoundParameters.ContainsKey('Distro')) { $pass.Distro = $Distro }
if ($PSBoundParameters.ContainsKey('Port')) { $pass.Port = $Port }
& $cmd @pass
