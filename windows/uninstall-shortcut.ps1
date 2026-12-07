<#
  Removes the Desktop and Start Menu "SIWORLD 礦機" shortcuts (and the older
  "SIWORLD Miner Dashboard" name) plus %LOCALAPPDATA%\SiworldDashboard.
  Does not touch WSL, the miner or any wallet.
#>
param([string]$Name = "")
$ErrorActionPreference = "Continue"
function Get-SiworldAppShortcutName {
  return ('SIWORLD ' + [char]0x7926 + [char]0x6A5F)
}
if (-not $Name) { $Name = Get-SiworldAppShortcutName }
$names = @($Name, "SIWORLD Miner Dashboard")
function Get-UserDesktopPath {
  try {
    $p = (New-Object -ComObject Shell.Application).NameSpace('shell:Desktop').Self.Path
    if ($p) { return $p }
  } catch {}
  return [Environment]::GetFolderPath("Desktop")
}
function Get-StartMenuProgramsPath {
  try {
    $p = (New-Object -ComObject Shell.Application).NameSpace('shell:Programs').Self.Path
    if ($p) { return $p }
  } catch {}
  return [Environment]::GetFolderPath("Programs")
}
$folders = @((Get-UserDesktopPath), (Get-StartMenuProgramsPath), [Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))

foreach ($folder in $folders) {
  if (-not $folder) { continue }
  foreach ($n in $names) {
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $folder ($n + ".lnk"))
  }
}
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $env:LOCALAPPDATA "SiworldDashboard")
Write-Output "Removed shortcuts and launcher."
