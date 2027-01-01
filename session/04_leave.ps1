# 离开子会话：停任务 → 记 job.txt=stop → 请求宿主注销子会话并断开（会话里的游戏 / 启动器 / 守护一起结束）
# 宿主继续在后台待命；下次 01_enter.ps1 / 点「开始」会重新连一个新子会话。
param([string]$Root = '', [int]$Port = 47322)
$ErrorActionPreference = 'Continue'
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }  # 默认 = 安装根目录（本脚本上两级），装在哪都行
$app = Join-Path $Root 'app'
$work = Join-Path $app 'session'

& (Join-Path $PSScriptRoot '03_stop.ps1') -Root $Root

# 下次进入子会话时不要自动重跑上一次的任务
Set-Content -Path (Join-Path $work 'job.txt') -Value 'stop' -Encoding ASCII -NoNewline
Remove-Item (Join-Path $work '_pending_cmd.ps1') -ErrorAction SilentlyContinue

Start-Sleep -Seconds 1
. (Join-Path $PSScriptRoot 'host_ctl.ps1')
$st = Send-SpHost 'status' -Port $Port
if ($st) {
    $logout = $null
    if ($st.state -ne 'disconnected' -or [int]$st.session_id -gt 0) {
        Write-Host '正在注销子会话（会话里的游戏、脚本一并关闭）…'
        $r = Send-SpHost 'disconnect' -Port $Port -TimeoutMs 30000
        if (-not $r -or -not $r.ok) {
            Write-Host ("宿主注销子会话失败：{0}" -f $(if ($r) { $r.error } else { '宿主没有回应（超时）' }))
            exit 1
        }
    } else {
        Write-Host '宿主没有已连接的子会话。'
    }
} else {
    Write-Host '宿主没在运行（子会话应该已经不在）。'
}

# 确认子会话里的守护进程已经不在（注销后进程应全部结束）
$dpid = Get-Content (Join-Path $work 'daemon.pid') -ErrorAction SilentlyContinue | Select-Object -First 1
if ($dpid) {
    $dp = Get-Process -Id $dpid -ErrorAction SilentlyContinue
    if ($dp) {
        Write-Host ("警告：守护进程还在（pid={0}，会话 {1}），子会话可能没有完全注销；可再运行一次 04_leave.ps1 或 05_status.ps1 查看。" -f $dpid, $dp.SessionId)
        exit 1
    }
}
Write-Host '子会话已退出：该会话里的游戏、启动器、脚本与守护都已关闭（宿主继续在后台待命）。'