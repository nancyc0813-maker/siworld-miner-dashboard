<# Removes the desktop shortcut and %LOCALAPPDATA%\SiworldDashboard. Does not touch WSL, the miner or any wallet. #>
param([string]$Name = "SIWORLD Miner Dashboard")
$desktop = [Environment]::GetFolderPath("Desktop")
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $desktop ($Name + ".lnk"))
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $env:LOCALAPPDATA "SiworldDashboard")
Write-Output "Removed shortcut and launcher."
