# 查看子会话与自动任务状态（主会话普通权限运行即可）
param([string]$Root = '')
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }  # 默认 = 安装根目录（本脚本上两级），装在哪都行
$app = Join-Path $Root 'app'
$work = Join-Path $app 'session'
Write-Host '=== Windows 会话 ==='
& "$env:SystemRoot\System32\qwinsta.exe" 2>$null
. (Join-Path $PSScriptRoot 'host_ctl.ps1') -ErrorAction SilentlyContinue
$hostSt = Send-SpHost 'status'
if ($hostSt) {
    Write-Host "`n=== 子会话宿主（同账户原生子会话，隐藏运行）==="
    Write-Host ("pid={0} 状态={1} 子会话号={2} 预览={3} 只读={4} 置顶={5} 画面区={6}" -f $hostSt.pid, $hostSt.state, $hostSt.session_id, $hostSt.preview, $hostSt.readonly, $hostSt.topmost, $hostSt.bounds)
    if ($hostSt.env_error) { Write-Host ("环境提示：{0}" -f $hostSt.env_error) }
}
else { Write-Host "`n=== 子会话宿主 === 没在运行（01_enter.ps1 会启动它）" }
$info = Join-Path $work 'session_info.json'
if (Test-Path $info) { Write-Host "`n=== 子会话守护 session_info.json ==="; Get-Content $info -Raw -Encoding UTF8 }
$dpid = Get-Content (Join-Path $work 'daemon.pid') -ErrorAction SilentlyContinue | Select-Object -First 1
if ($dpid) {
    $dp = Get-Process -Id $dpid -ErrorAction SilentlyContinue
    if ($dp) { Write-Host ("守护进程 pid={0} session={1} 在线" -f $dpid, $dp.SessionId) } else { Write-Host '守护进程不在' }
} else { Write-Host '守护进程不在（没启动过）' }
Write-Host "`n=== 后台运行器 bg_state.json ==="
$st = Join-Path $app 'bg_state.json'
if (Test-Path $st) { Get-Content $st -Raw -Encoding UTF8 } else { Write-Host '（无：运行器没在跑）' }
Write-Host "`n=== bg.log（最后 15 行）==="
$bl = Join-Path $app 'bg.log'
if (Test-Path $bl) { Get-Content $bl -Tail 15 -Encoding UTF8 } else { Write-Host '（无）' }
Write-Host "`n=== auto.log（最后 8 行）==="
$al = Join-Path $app 'auto.log'
if (Test-Path $al) { Get-Content $al -Tail 8 -Encoding UTF8 } else { Write-Host '（无）' }
Write-Host "`n=== goto.log（最后 8 行）==="
$gl = Join-Path $app 'goto.log'
if (Test-Path $gl) { Get-Content $gl -Tail 8 -Encoding UTF8 } else { Write-Host '（无）' }