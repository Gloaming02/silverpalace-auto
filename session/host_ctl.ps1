# 与 SilverPalaceSessionHost.exe 的本地控制口通信（127.0.0.1:47322；一行文本命令 → 一行 JSON）
# 由其它脚本 dot-source 使用：  . "$PSScriptRoot\host_ctl.ps1"
#   Send-SpHost 'status'                 # 没有宿主在跑时返回 $null
#   Send-SpHost 'preview on'             # 显示只读预览窗口
#   Start-SpHost [-Root <安装根目录>] [-Preview] [-NoConnect]
# 命令：status | preview on|off | hide | readonly on|off | topmost on|off | bounds x,y,w,h
#       connect | disconnect | launch <base64(JSON)> | quit

if (-not (Get-Variable -Name SpHostPort -Scope Script -ErrorAction SilentlyContinue)) { $script:SpHostPort = 47322 }
# 记下本文件所在的 session 目录（在别的脚本里 dot-source 时 $PSScriptRoot 会变成调用方的，所以在这里先存一份）
if ($PSScriptRoot) { $script:SpHostDir = $PSScriptRoot }

function Send-SpHost {
    param([Parameter(Mandatory = $true)][string]$Command, [int]$Port = $script:SpHostPort, [int]$TimeoutMs = 4000)
    $c = $null
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $iar = $c.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs)) { return $null }
        $c.EndConnect($iar)
        $c.ReceiveTimeout = $TimeoutMs
        $c.SendTimeout = $TimeoutMs
        $ns = $c.GetStream()
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Command + "`n")
        $ns.Write($bytes, 0, $bytes.Length)
        $ns.Flush()
        $reader = New-Object System.IO.StreamReader($ns, [System.Text.Encoding]::UTF8)
        $line = $reader.ReadLine()
        if (-not $line) { return $null }
        return ($line | ConvertFrom-Json)
    } catch {
        return $null
    } finally {
        if ($c) { try { $c.Dispose() } catch { } }
    }
}

function Start-SpHost {
    param([string]$Root = '', [int]$Port = $script:SpHostPort, [switch]$Preview, [switch]$NoConnect, [int]$WaitSec = 15)
    if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $script:SpHostDir) }  # 默认 = 安装根目录（host_ctl.ps1 在 <Root>\app\session\）
    $exe = Join-Path $Root 'host\SilverPalaceSessionHost.exe'
    if (-not (Test-Path -LiteralPath $exe)) { Write-Host "找不到宿主程序：$exe"; return $null }
    $argList = @('--port', "$Port")
    if ($Preview) { $argList += '--preview' }
    if ($NoConnect) { $argList += '--no-connect' }
    # 宿主需要管理员权限：自己会弹一次 UAC 并以管理员身份重新启动（从主界面启动时已继承管理员，不会弹）
    Start-Process -FilePath $exe -ArgumentList $argList -WindowStyle Hidden
    $deadline = (Get-Date).AddSeconds($WaitSec)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 400
        $st = Send-SpHost 'status' -Port $Port
        if ($st) { return $st }
    }
    return $null
}