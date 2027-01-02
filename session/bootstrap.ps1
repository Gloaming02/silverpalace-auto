# 子会话守护（01_enter.ps1 通过宿主在原生子会话里以当前账户启动，长期驻留）
#   - 写 session_info.json / bootstrap.log
#   - 启动后台运行器 bg.py（任务从 job.txt 读取）
#   - 之后每 0.6 秒看一次：有 _pending_cmd.ps1 就执行并把输出写到 _cmd_out.txt、完成标记 _cmd_done.txt
# 这个循环同时充当「主会话 → 子会话」的命令通道（主会话脚本通过文件投递命令）。
$ErrorActionPreference = 'Continue'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path   # <安装根目录>\app\session
$root = Split-Path -Parent $dir                          # <安装根目录>\app
$install = Split-Path -Parent $root                      # <安装根目录>（按脚本位置推，装在哪都行）
$logDir = Join-Path $install 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'bootstrap.log'
function Log([string]$m) { "{0} {1}" -f (Get-Date -Format 'HH:mm:ss'), $m | Out-File $log -Append -Encoding UTF8 }

$sid = (Get-Process -Id $PID).SessionId
Log "bootstrap start session=$sid user=$env:USERNAME pid=$PID"
@{ session = $sid; user = "$env:USERNAME"; pid = $PID; at = (Get-Date).ToString('s') } | ConvertTo-Json | Set-Content (Join-Path $dir 'session_info.json') -Encoding UTF8

# 启动后台运行器（先清掉旧标记）
$jobFile = Join-Path $dir 'job.txt'
$job = 'stop'
if (Test-Path $jobFile) { $job = (Get-Content $jobFile -Raw).Trim() }
Log "job=$job"
$py = Join-Path $install 'python\pythonw.exe'
$pyc = Join-Path $install 'python\python.exe'
$bg = Join-Path $root 'bg.py'
if (Test-Path $py) {
    if ($job -and $job -ne 'stop') {
        # 启动链：没开游戏就开启动器并点「开始游戏」→ 导航到红藤秘弈角色页 → 交给 bg.py 看门跑任务
        $chain = Join-Path $dir 'bg_launcher.py'
        if (Test-Path $chain) {
            Start-Process -FilePath $py -ArgumentList "`"$chain`" $job" -WorkingDirectory $root -WindowStyle Hidden
            Log "bg_launcher.py started ($job)"
        } else {
            Start-Process -FilePath $py -ArgumentList "`"$bg`" run $job" -WorkingDirectory $root -WindowStyle Hidden
            Log "bg.py started ($job)"
        }
    } else { Log 'job=stop, bg.py not started' }
} else { Log "python missing: $py" }

# 命令通道循环
$pending = Join-Path $dir '_pending_cmd.ps1'
$outFile = Join-Path $dir '_cmd_out.txt'
$doneFile = Join-Path $dir '_cmd_done.txt'
$pidFile = Join-Path $dir 'daemon.pid'
Set-Content $pidFile $PID -Encoding ASCII
while ($true) {
    if (Test-Path (Join-Path $dir 'daemon.stop')) { Log 'daemon.stop -> exit'; Remove-Item $pidFile -ErrorAction SilentlyContinue; break }
    if (Test-Path $pending) {
        Remove-Item $doneFile -ErrorAction SilentlyContinue
        try {
            "session=$sid user=$env:USERNAME at=$(Get-Date -Format s)" | Set-Content $outFile -Encoding UTF8
            & $pending *>&1 | Out-File -FilePath $outFile -Encoding UTF8 -Append
        } catch { "ERROR: $_" | Out-File -FilePath $outFile -Encoding UTF8 -Append }
        Remove-Item $pending -ErrorAction SilentlyContinue
        Set-Content $doneFile (Get-Date -Format s) -Encoding UTF8
    }
    Start-Sleep -Milliseconds 600
}