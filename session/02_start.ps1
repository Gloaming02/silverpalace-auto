# 在子会话里开始一个自动任务（主会话普通权限运行即可）
# 用法： 01_enter.ps1 之后执行  .\02_start.ps1 -Job card   (card | coffee | fast3 | fast | peak)
#       -Extra 可追加 bg.py 选项（界面勾选项用）：--rewards --no-rewards --enhanced --classic --skip-selection-check
# 做的事：停掉旧运行器 → （游戏窗口不在时先跑 launch_game.py 开游戏）→ 导航：竞秘到「红藤秘弈」角色页（goto_scarlet.py）；
#       咖啡工坊到「日常营业 / 峰值营业」页签（goto_coffee.py --tab daily|peak）→ 用 pythonw 起 bg.py run <Job> [选项]
param(
    [Parameter(Position = 0)][ValidateSet('card', 'coffee', 'fast3', 'fast', 'peak')][string]$Job = 'card',
    [string]$Extra = '',
    [string]$Root = '',
    [int]$NavTimeout = 600
)
$ErrorActionPreference = 'Stop'
# 默认 Root = 本脚本所在目录的上两级（<Root>\app\session\02_start.ps1 → <Root>），装在哪都行
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
$extraTokens = @($Extra -split '\s+' | Where-Object { $_ -in '--rewards', '--no-rewards', '--enhanced', '--classic', '--skip-selection-check' })
$argLine = (@('run', $Job) + $extraTokens) -join ' '
$app = Join-Path $Root 'app'
$work = Join-Path $app 'session'
$daemonPid = Get-Content (Join-Path $work 'daemon.pid') -ErrorAction SilentlyContinue | Select-Object -First 1
$dp = if ($daemonPid) { Get-Process -Id $daemonPid -ErrorAction SilentlyContinue } else { $null }
$mySid = (Get-Process -Id $PID).SessionId
if (-not $dp -or $dp.SessionId -eq $mySid) {
    Write-Host '子会话守护没在跑：先运行 01_enter.ps1（或在主界面点「开始」）'
    exit 1
}

# 记下任务（下次子会话登录时自动按它启动）
Set-Content -Path (Join-Path $work 'job.txt') -Value $Job -Encoding ASCII -NoNewline

# 投递命令：先停旧运行器 → 清停止标志 → 导航 → 起新的 bg.py
$py = Join-Path $Root 'python\pythonw.exe'
$pyc = Join-Path $Root 'python\python.exe'
$bg = Join-Path $app 'bg.py'
if ($Job -eq 'card') {
    $navScript = Join-Path $work 'goto_scarlet.py'
    $navArgs = "--timeout $NavTimeout"
} else {
    # 咖啡工坊：coffee（日常营业）/ fast（第七关速刷）/ fast3（第五关速刷）都在「日常营业」页签，peak 在「峰值营业」页签
    $navTab = if ($Job -eq 'peak') { 'peak' } else { 'daily' }
    $navScript = Join-Path $work 'goto_coffee.py'
    $navArgs = "--tab $navTab --timeout $NavTimeout"
}
$cmd = @"
`$sid = (Get-Process -Id `$PID).SessionId
& '$pyc' '$bg' stop | Out-Null
Start-Sleep -Seconds 2
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" | Where-Object { `$_.SessionId -eq `$sid -and `$_.CommandLine -notmatch 'clicker\.py' } | ForEach-Object { Stop-Process -Id `$_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 800
Remove-Item '$(Join-Path $app 'bg.stop')','$(Join-Path $app 'card.stop')','$(Join-Path $app 'coffee\stop.flag')' -ErrorAction SilentlyContinue
& '$pyc' -c "import sys; sys.path.insert(0, r'$app'); import capture; capture.find_window()" 2>`$null | Out-Null
if (`$LASTEXITCODE -ne 0) {
    '游戏窗口不在 → launch_game.py'
    & '$pyc' '$(Join-Path $work 'launch_game.py')' --timeout 240 | Out-Null
    "launch rc=`$LASTEXITCODE"
}
& '$pyc' '$navScript' $navArgs | Out-Null
"goto rc=`$LASTEXITCODE"
Start-Process -FilePath '$py' -ArgumentList '"$bg" $argLine' -WorkingDirectory '$app' -WindowStyle Hidden
Start-Sleep -Seconds 1
'started job=$Job'
"@
$done = Join-Path $work '_cmd_done.txt'
Remove-Item $done -ErrorAction SilentlyContinue
Set-Content -Path (Join-Path $work '_pending_cmd.ps1') -Value $cmd -Encoding UTF8
$deadline = (Get-Date).AddSeconds($NavTimeout + 300)
while ((Get-Date) -lt $deadline -and -not (Test-Path $done)) { Start-Sleep -Milliseconds 400 }
$out = Join-Path $work '_cmd_out.txt'
if ((Test-Path $out) -and (Test-Path $done)) { Get-Content $out -Encoding UTF8 }
else { Write-Host '子会话没有回应（守护掉线了？）' }
Write-Host "任务已投递：$Job $($extraTokens -join ' ')。日志：$app\bg.log 、$app\auto.log 、$app\goto.log"