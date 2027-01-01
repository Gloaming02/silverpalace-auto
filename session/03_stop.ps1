# 停止子会话里的自动任务（主会话普通权限运行即可）
param([string]$Root = '')
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }  # 默认 = 安装根目录（本脚本上两级），装在哪都行
$app = Join-Path $Root 'app'
$work = Join-Path $app 'session'
# 直接写停止标志：bg.py 的看门循环和 campaign/coffee 自己都会读
Set-Content -Path (Join-Path $app 'bg.stop') -Value (Get-Date -Format s) -Encoding ASCII
Set-Content -Path (Join-Path $app 'card.stop') -Value (Get-Date -Format s) -Encoding ASCII
Set-Content -Path (Join-Path $app 'coffee\stop.flag') -Value 'stop' -Encoding ASCII
Write-Host '已发送停止请求（bg.stop / card.stop / coffee\stop.flag）'
$deadline = (Get-Date).AddSeconds(8)
while ((Get-Date) -lt $deadline) {
    $state = Join-Path $app 'bg_state.json'
    if (-not (Test-Path $state)) { Write-Host '运行器已退出'; exit 0 }
    Start-Sleep -Milliseconds 500
}
Write-Host '运行器还在收尾（最多 45 秒后强停子进程），可运行 05_status.ps1 查看。'