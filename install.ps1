# SIWORLD 礦機：一行安裝（Windows 10 / 11）
#
#   powershell -NoExit -NoP -c "[Net.ServicePointManager]::SecurityProtocol=3072; irm https://raw.githubusercontent.com/nancyc0813-maker/siworld-miner-dashboard/main/install.ps1 | iex"
#
# 做的事：查最新版本 → 用 PowerShell 下載安裝檔（不經過瀏覽器，所以沒有「來自網路」的標記，
# 不會跳 SmartScreen 藍框）→ 核對 GitHub 發布頁上的 SHA256SUMS，不符就中止 → 安裝到目前使用者
# （不需要系統管理員）→ 打開「SIWORLD 礦機」。之後的步驟（Linux 子系統、官方礦工、錢包）由工具自己完成。
# 不讀、不傳任何錢包、助記詞、密碼或金鑰。
#
# 選項（環境變數）：SIWORLD_AUTO=1（AI 代裝用：打開時帶 --auto，不用按「開始」，必要時會自動重開機一次）、
# SIWORLD_TAG（指定版本）、SIWORLD_NO_LAUNCH=1（裝完不開）、SIWORLD_KEEP=1（保留下載的檔案）。

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}
$Repo = 'nancyc0813-maker/siworld-miner-dashboard'
$Ua = @{ 'User-Agent' = 'siworld-install' }

function Say([string]$m) { Write-Host $m }
function Fail([string]$m) { Write-Host ''; Write-Host "安裝停止：$m" -ForegroundColor Red; throw $m }

$work = $null
try {
    if ([Environment]::Is64BitOperatingSystem -eq $false) { Fail '需要 64 位元的 Windows。' }

    Say '1/5 查詢最新版本…'
    $rels = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases?per_page=15" -Headers $Ua
    $rel = $rels | Where-Object {
        -not $_.draft -and
        (-not $env:SIWORLD_TAG -or $_.tag_name -eq $env:SIWORLD_TAG) -and
        ($_.assets | Where-Object { $_.name -match '^SIWORLD-Miner_.+_x64-setup\.exe$' }) -and
        ($_.assets | Where-Object { $_.name -eq 'SHA256SUMS' })
    } | Select-Object -First 1
    if (-not $rel) { Fail '找不到可安裝的版本（GitHub 上沒有附 Windows 安裝檔和 SHA256SUMS 的版本）。' }
    $exeAsset = $rel.assets | Where-Object { $_.name -match '^SIWORLD-Miner_.+_x64-setup\.exe$' } | Select-Object -First 1
    $sumAsset = $rel.assets | Where-Object { $_.name -eq 'SHA256SUMS' } | Select-Object -First 1
    Say "    版本 $($rel.tag_name)"

    $work = Join-Path $env:TEMP ('siworld-install-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    New-Item -ItemType Directory -Path $work | Out-Null
    $exe = Join-Path $work $exeAsset.name
    $sums = Join-Path $work 'SHA256SUMS'

    Say "2/5 下載安裝檔（$([math]::Round($exeAsset.size / 1MB, 1)) MB）…"
    Invoke-WebRequest $exeAsset.browser_download_url -OutFile $exe -UseBasicParsing -Headers $Ua
    Invoke-WebRequest $sumAsset.browser_download_url -OutFile $sums -UseBasicParsing -Headers $Ua

    Say '3/5 核對 SHA256…'
    $want = $null
    foreach ($line in Get-Content $sums) {
        $p = $line.Trim() -split '\s+', 2
        if ($p.Count -eq 2 -and $p[1].TrimStart('*') -eq $exeAsset.name) { $want = $p[0].ToLower() }
    }
    if (-not $want) { Fail "SHA256SUMS 裡沒有 $($exeAsset.name)。" }
    $got = (Get-FileHash -Algorithm SHA256 $exe).Hash.ToLower()
    if ($got -ne $want) { Fail "SHA256 不符（應為 $want，實際 $got）。檔案可能下載不完整或被竄改，已中止。" }
    Say "    相符 $got"
    # 這個檔案是 PowerShell 下載的，Windows 不會加「來自網路」的標記；萬一有，也一併移除。
    if (Get-Item $exe -Stream Zone.Identifier -ErrorAction SilentlyContinue) { Unblock-File $exe }

    Say '4/5 安裝中（不需要系統管理員）…'
    $proc = Start-Process -FilePath $exe -ArgumentList '/S' -Wait -PassThru
    if ($proc.ExitCode -ne 0) { Fail "安裝程式回傳錯誤碼 $($proc.ExitCode)。" }

    $app = $null
    foreach ($k in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*') {
        $e = Get-ItemProperty $k -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'SIWORLD*' } | Select-Object -First 1
        if ($e -and $e.InstallLocation) { $c = Join-Path $e.InstallLocation 'SIWORLD-Miner.exe'; if (Test-Path $c) { $app = $c; break } }
    }
    if (-not $app) {
        $c = Get-ChildItem (Join-Path $env:LOCALAPPDATA '*\SIWORLD-Miner.exe') -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { $app = $c.FullName }
    }
    if (-not $app) { Fail '安裝完成，但找不到 SIWORLD-Miner.exe。' }
    Say "    已安裝：$app"

    if ($env:SIWORLD_NO_LAUNCH -eq '1') { Say '5/5 略過開啟（測試模式）。' }
    elseif ($env:SIWORLD_AUTO -eq '1') { Say '5/5 打開「SIWORLD 礦機」並自動開始…'; Start-Process -FilePath $app -ArgumentList '--auto' }
    else { Say '5/5 打開「SIWORLD 礦機」…'; Start-Process -FilePath $app }
    Say ''
    Say '完成。請在工具視窗按「開始」，之後的步驟（開啟 Linux 子系統、下載官方礦工、建立錢包）會自動進行。'
}
finally {
    if ($work -and (Test-Path $work) -and $env:SIWORLD_KEEP -ne '1') { Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue }
}
