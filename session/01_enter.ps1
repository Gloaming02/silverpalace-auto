# 进入后台子会话（同账户原生子会话，隐藏运行；主会话普通权限运行即可，宿主会自己提权一次）
# 做的事：启动/复用 SilverPalaceSessionHost → 连接当前 Windows 账户的原生子会话 → 在子会话里拉起守护 bootstrap.ps1
# 用法： .\01_enter.ps1
param([string]$Root = '', [int]$Port = 47322)
$ErrorActionPreference = 'Stop'
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }  # 默认 = 安装根目录（本脚本上两级），装在哪都行
$sessionDir = Join-Path $Root 'app\session'
. (Join-Path $PSScriptRoot 'host_ctl.ps1')

$exe = Join-Path $Root 'host\SilverPalaceSessionHost.exe'
if (-not (Test-Path -LiteralPath $exe)) { Write-Host "找不到子会话宿主：$exe"; exit 1 }

$st = Send-SpHost 'status' -Port $Port
if (-not $st) {
    Write-Host '正在启动子会话宿主（原生子会话，隐藏运行）…'
    $st = Start-SpHost -Root $Root -Port $Port
    if (-not $st) { Write-Host "宿主没有起来：看 $Root\logs\session_host.log"; exit 1 }
}

if ($st.state -ne 'connected') {
    if ($st.state -ne 'connecting') {
        Write-Host '宿主在线，正在连接本机子会话（当前 Windows 账户，不需要密码）…'
        Send-SpHost 'connect' -Port $Port | Out-Null
    }
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 700
        $st = Send-SpHost 'status' -Port $Port
        if ($st -and $st.state -eq 'connected' -and [int]$st.session_id -gt 0) { break }
    }
}
if (-not $st -or $st.state -ne 'connected' -or [int]$st.session_id -le 0) {
    $why = if ($st) { $st.env_error } else { '宿主不在' }
    Write-Host ("子会话没有连上：状态 {0} {1}。看 {2}\logs\session_host.log" -f $(if ($st) { $st.state } else { '?' }), $why, $Root)
    exit 1
}
$sid = [int]$st.session_id
Write-Host ("子会话已就绪：会话 {0}（当前账户 {1}，宿主 pid={2}，隐藏运行中）" -f $sid, $env:USERNAME, $st.pid)

# 子会话守护：已在本会话里跑着就复用，否则请宿主在子会话里启动（SYSTEM 任务 + 用户令牌）
$daemonPidFile = Join-Path $sessionDir 'daemon.pid'
function Get-Daemon {
    $dpid = Get-Content $daemonPidFile -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $dpid) { return $null }
    $p = Get-Process -Id $dpid -ErrorAction SilentlyContinue
    if ($p -and ($p.SessionId -eq $sid)) { return $p }
    return $null
}
$dp = Get-Daemon
if (-not $dp) {
    $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $boot = Join-Path $sessionDir 'bootstrap.ps1'
    $job = @{
        exe       = $psExe
        args      = ('-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $boot + '"')
        cwd       = $sessionDir
        no_window = $true
    } | ConvertTo-Json -Compress
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($job))
    $r = Send-SpHost "launch $b64" -Port $Port -TimeoutMs 60000
    if (-not $r -or -not $r.ok) {
        Write-Host ("子会话守护启动失败：{0}。看 {1}\logs\session_host.log" -f $(if ($r) { $r.error } else { '宿主没有回应' }), $Root)
        exit 1
    }
    $deadline = (Get-Date).AddSeconds(25)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        $dp = Get-Daemon
        if ($dp) { break }
    }
}
if ($dp) {
    Write-Host ("子会话守护在线（pid={0}，会话 {1}）" -f $dp.Id, $sid)
} else {
    Write-Host "子会话已连上，但守护没有起来：看 logs\bootstrap.log"
    exit 1
}
Write-Host '下一步：02_start.ps1 -Job card|coffee|fast3|fast|peak 开始任务；06_view.ps1 看只读预览；04_leave.ps1 退出子会话（游戏一起关）。'