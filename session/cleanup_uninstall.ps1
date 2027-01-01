#Requires -Version 5.1
<#
SilverPalace 自动助手 —— 清理后台 / 卸载脚本
  一般不用直接运行本文件：双击安装目录（或压缩包顶层）的「清理后台和卸载.cmd」，在菜单里选：
    1 = 清理后台：停任务 → 注销原生子会话（游戏一起关）→ 退出子会话宿主、主界面、点击助手、运行器；
        软件保留，下次照常使用。
    2 = 卸载：在清理后台的基础上，再删除桌面快捷方式、安装位置记录、安装目录，
        并还原宿主改过的系统项（子会话开关 / GPU 策略 / 服务启动类型）。

命令行用法：
  powershell -NoProfile -ExecutionPolicy Bypass -File cleanup_uninstall.ps1 [-Mode clean|uninstall] [-Root <安装目录>] [-Yes] [-DryRun] [-NoPause]
    -Mode       clean / uninstall；不写则弹菜单选择
    -Root       指定安装目录（不写则自动找：脚本自身所在安装目录 → 安装位置记录 root.txt → D:\SilverPalaceAuto）
    -Yes        卸载时不再确认
    -DryRun     预览：只显示将要做的操作，不做任何修改（不需要管理员）
    -NoPause    结束后不等回车
    -SkipSystem 测试用：跳过系统项还原（注册表 / 子会话开关 / 服务）
#>
param(
    [ValidateSet('clean', 'uninstall')][string]$Mode = '',
    [string]$Root = '',
    [switch]$Yes,
    [switch]$DryRun,
    [switch]$NoPause,
    [switch]$SkipSystem
)

$ErrorActionPreference = 'Continue'
$script:DryRun = [bool]$DryRun
$script:SkipSystem = [bool]$SkipSystem
$script:Issues = 0
$script:LnkName = 'SilverPalace 自动助手.lnk'
$script:BackupKey = 'HKLM:\SOFTWARE\SilverPalaceAuto'
$script:TsPolicyKey = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services'

if ($Root) { try { $Root = [IO.Path]::GetFullPath($Root) } catch { } }
try { Set-Location -LiteralPath $env:TEMP } catch { }   # 工作目录挪出安装目录，卸载时才能把安装目录整个删掉

# ---------- 输出 ----------
function Write-Head([string]$t) { Write-Host ''; Write-Host ("=== " + $t + " ===") }
function Step([string]$name, [string]$state, [string]$msg = '') {
    $tagMap = @{ OK = '完成'; SKIP = '跳过'; PLAN = '计划'; FAIL = '失败'; NOTE = '说明' }
    $tag = $tagMap[$state]; if (-not $tag) { $tag = $state }
    $line = "  [{0}] {1}" -f $tag, $name
    if ($msg) { $line += " —— " + $msg }
    Write-Host $line
    if ($state -eq 'FAIL') { $script:Issues++ }
}

# ---------- 环境探测 ----------
function Test-Admin {
    try {
        $id = [Security.Principal.WindowsIdentity]::GetCurrent()
        $pr = New-Object Security.Principal.WindowsPrincipal($id)
        return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch { return $false }
}

function Get-ConfigFile {
    if ($env:SP_CONFIG) { return $env:SP_CONFIG }
    return (Join-Path $env:LOCALAPPDATA 'SilverPalaceAuto\root.txt')
}

function Get-ConfigDir { return (Split-Path -Parent (Get-ConfigFile)) }

function Test-InstallDir([string]$dir) {
    if (-not $dir) { return $false }
    try {
        if (-not (Test-Path -LiteralPath $dir -PathType Container)) { return $false }
        if (Test-Path -LiteralPath (Join-Path $dir 'app\app.pyw') -PathType Leaf) { return $true }
        if (((Split-Path -Leaf $dir) -ieq 'SilverPalaceAuto') -and (Test-Path -LiteralPath (Join-Path $dir 'app') -PathType Container)) { return $true }
    } catch { }
    return $false
}

function Resolve-InstallRoot([string]$Given) {
    $cands = New-Object System.Collections.ArrayList
    if ($Given) { [void]$cands.Add($Given) }
    if ($PSScriptRoot) {
        $up2 = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
        if ($up2) { [void]$cands.Add($up2) }
    }
    $cfg = Get-ConfigFile
    if (Test-Path -LiteralPath $cfg -PathType Leaf) {
        $t = ''
        try { $t = [IO.File]::ReadAllText($cfg).Trim() } catch { }
        if ($t) { [void]$cands.Add($t) }
    }
    [void]$cands.Add('D:\SilverPalaceAuto')
    foreach ($c in $cands) {
        $cc = ''
        try { $cc = [IO.Path]::GetFullPath([string]$c) } catch { continue }
        if (Test-InstallDir $cc) { return $cc }
    }
    return ''
}

function Get-DesktopDirs {
    if ($env:SP_SHORTCUT_DIR) { return @($env:SP_SHORTCUT_DIR) }
    $out = @()
    try { $d = [Environment]::GetFolderPath('Desktop'); if ($d) { $out += $d } } catch { }
    try {
        $pd = Join-Path $env:PUBLIC 'Desktop'
        if ($pd -and (Test-Path -LiteralPath $pd) -and ($out -notcontains $pd)) { $out += $pd }
    } catch { }
    return $out
}

# 宿主控制口客户端（host_ctl.ps1 与脚本在同一目录）
$script:HostCtlPath = Join-Path $PSScriptRoot 'host_ctl.ps1'
if (Test-Path -LiteralPath $script:HostCtlPath) { try { . $script:HostCtlPath } catch { } }

function Get-HostStatus {
    if ($script:DryRun) { return $null }
    if (Get-Command Send-SpHost -ErrorAction SilentlyContinue) {
        try { return (Send-SpHost 'status' -TimeoutMs 1200) } catch { return $null }
    }
    return $null
}

# 软件相关进程：可执行文件在安装目录下（自带 python 跑的一切）、或名为 SilverPalaceSessionHost 的宿主
function Get-SpProcesses([string]$RootDir) {
    $out = @()
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    $rootLower = ''
    if ($RootDir) { $rootLower = $RootDir.TrimEnd('\').ToLowerInvariant() }
    foreach ($p in $all) {
        if ($p.ProcessId -eq $PID) { continue }
        $name = [string]$p.Name
        $exe = [string]$p.ExecutablePath
        $cmd = [string]$p.CommandLine
        $exeL = $exe.ToLowerInvariant()
        $cmdL = $cmd.ToLowerInvariant()
        $hit = $false
        if ($name -ieq 'SilverPalaceSessionHost.exe') { $hit = $true }
        elseif ($rootLower) {
            if ($exeL.StartsWith($rootLower + '\')) { $hit = $true }
            elseif (($name -ieq 'python.exe' -or $name -ieq 'pythonw.exe') -and $cmdL.Contains($rootLower + '\')) { $hit = $true }
            elseif (($name -like 'SilverPalace*.exe') -and $cmdL.Contains($rootLower)) { $hit = $true }
        } else {
            if (($name -ieq 'python.exe' -or $name -ieq 'pythonw.exe') -and $cmdL.Contains('silverpalaceauto')) { $hit = $true }
        }
        if ($hit) { $out += [pscustomobject]@{ ProcessId = [int]$p.ProcessId; SessionId = [int]$p.SessionId; Name = $name } }
    }
    return $out
}

function Get-SpLaunchTasks {
    try {
        return @(Get-ScheduledTask -ErrorAction Stop | Where-Object { $_.TaskName -like 'SilverPalaceHostLaunch-*' } | ForEach-Object { $_.TaskName })
    } catch { return @() }
}

function Get-SystemBackup {
    if (-not (Test-Path -LiteralPath $script:BackupKey)) { return $null }
    try { return (Get-ItemProperty -LiteralPath $script:BackupKey -ErrorAction Stop) } catch { return $null }
}

function Show-Summary([string]$RootDir) {
    Write-Head '当前状态'
    if ($RootDir) { Write-Host ("  安装目录：{0}" -f $RootDir) } else { Write-Host '  安装目录：未找到（可能已经删除）' }
    $h = Get-HostStatus
    $hp = @(Get-Process -Name 'SilverPalaceSessionHost' -ErrorAction SilentlyContinue)
    if ($h) { Write-Host ("  子会话宿主：运行中 pid={0} 状态={1} 子会话号={2}" -f $h.pid, $h.state, $h.session_id) }
    elseif ($hp.Count -gt 0) { Write-Host ("  子会话宿主：运行中 pid=" + (($hp | ForEach-Object Id) -join ',')) }
    else { Write-Host '  子会话宿主：未运行' }
    $ps = @(Get-SpProcesses $RootDir)
    if ($ps.Count -gt 0) { Write-Host ("  相关进程：{0} 个（{1}）" -f $ps.Count, (($ps | ForEach-Object { "$($_.Name)#$($_.ProcessId)" }) -join ', ')) }
    else { Write-Host '  相关进程：无' }
    $bk = Get-SystemBackup
    if ($bk) {
        $names = @($bk.PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' } | ForEach-Object Name)
        Write-Host ("  宿主改过的系统项：{0}（卸载时会还原）" -f ($names -join ', '))
    } else {
        Write-Host '  宿主改过的系统项：无记录（说明子会话开关 / GPU 策略 / 服务本来就是系统现在的样子）'
    }
}

# ---------- 清理后台 ----------
function Invoke-CleanBackground([string]$RootDir) {
    $app = ''
    if ($RootDir) { $app = Join-Path $RootDir 'app' }
    $work = ''
    if ($app) { $work = Join-Path $app 'session' }

    # 1) 停止标志（让运行器 / 脚本优雅收尾）
    if ($app -and (Test-Path -LiteralPath $app -PathType Container)) {
        if ($script:DryRun) {
            Step '发送停止请求（bg.stop / card.stop / coffee\stop.flag / job.txt=stop）' 'PLAN'
        } else {
            try {
                $now = Get-Date -Format s
                foreach ($pair in @(@('coffee\stop.flag', 'stop'), @('bg.stop', $now), @('card.stop', $now))) {
                    $f = Join-Path $app $pair[0]
                    $d = Split-Path -Parent $f
                    if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
                    Set-Content -LiteralPath $f -Value $pair[1] -Encoding ASCII -ErrorAction SilentlyContinue
                }
                if ($work -and (Test-Path -LiteralPath $work -PathType Container)) {
                    Set-Content -LiteralPath (Join-Path $work 'job.txt') -Value 'stop' -Encoding ASCII -ErrorAction SilentlyContinue
                }
                Step '发送停止请求（bg.stop / card.stop / coffee\stop.flag / job.txt=stop）' 'OK'
            } catch { Step '发送停止请求' 'FAIL' "$_" }
            Start-Sleep -Milliseconds 1200
        }
    } else {
        Step '发送停止请求' 'SKIP' '安装目录不在，跳过'
    }

    # 2) 子会话宿主：先让它注销子会话（游戏 / 守护一起结束）再退出
    $hostProcs = @(Get-Process -Name 'SilverPalaceSessionHost' -ErrorAction SilentlyContinue)
    if ($script:DryRun) {
        if ($hostProcs.Count -gt 0) { Step '注销子会话并退出子会话宿主 SilverPalaceSessionHost.exe' 'PLAN' ("pid=" + (($hostProcs | ForEach-Object Id) -join ',')) }
        else { Step '注销子会话并退出子会话宿主' 'SKIP' '没在运行' }
    } elseif ($hostProcs.Count -eq 0) {
        Step '注销子会话并退出子会话宿主' 'SKIP' '没在运行'
    } else {
        if (Get-Command Send-SpHost -ErrorAction SilentlyContinue) {
            try {
                $st = Send-SpHost 'status' -TimeoutMs 1500
                if ($st -and ($st.state -ne 'disconnected' -or [int]$st.session_id -gt 0)) { Send-SpHost 'disconnect' -TimeoutMs 30000 | Out-Null }
                Send-SpHost 'quit' -TimeoutMs 2000 | Out-Null
            } catch { }
        }
        $deadline = (Get-Date).AddSeconds(8)
        while ((Get-Date) -lt $deadline -and @(Get-Process -Name 'SilverPalaceSessionHost' -ErrorAction SilentlyContinue).Count -gt 0) { Start-Sleep -Milliseconds 300 }
        $left = @(Get-Process -Name 'SilverPalaceSessionHost' -ErrorAction SilentlyContinue)
        if ($left.Count -gt 0) { foreach ($x in $left) { try { Stop-Process -Id $x.Id -Force -ErrorAction Stop } catch { } }; Start-Sleep -Milliseconds 600 }
        $left = @(Get-Process -Name 'SilverPalaceSessionHost' -ErrorAction SilentlyContinue)
        if ($left.Count -gt 0) { Step '注销子会话并退出子会话宿主' 'FAIL' ("残留 pid=" + (($left | ForEach-Object Id) -join ',')) }
        else { Step '注销子会话并退出子会话宿主' 'OK' '已注销子会话并退出' }
    }

    # 3) 软件相关进程（界面 app.pyw / 点击助手 / bg.py 运行器 / 咖啡 …）
    $ps = @(Get-SpProcesses $RootDir)
    if ($script:DryRun) {
        if ($ps.Count -gt 0) { Step '结束软件相关进程（界面 / 点击助手 / 运行器 / 咖啡…）' 'PLAN' (($ps | ForEach-Object { "$($_.Name)#$($_.ProcessId)" }) -join ', ') }
        else { Step '结束软件相关进程' 'SKIP' '没在运行' }
    } elseif ($ps.Count -eq 0) {
        Step '结束软件相关进程' 'SKIP' '没在运行'
    } else {
        $killed = @()
        foreach ($x in $ps) {
            try { Stop-Process -Id $x.ProcessId -Force -ErrorAction Stop; $killed += ("{0}#{1}" -f $x.Name, $x.ProcessId) } catch { }
        }
        Start-Sleep -Milliseconds 600
        $still = @(Get-SpProcesses $RootDir)
        if ($still.Count -gt 0) {
            foreach ($x in $still) {
                try { Stop-Process -Id $x.ProcessId -Force -ErrorAction Stop; $killed += ("{0}#{1}" -f $x.Name, $x.ProcessId) } catch { }
            }
            Start-Sleep -Milliseconds 500
        }
        $still = @(Get-SpProcesses $RootDir)
        if ($still.Count -gt 0) { Step '结束软件相关进程' 'FAIL' ("残留：" + (($still | ForEach-Object { "$($_.Name)#$($_.ProcessId)" }) -join ', ')) }
        else { Step '结束软件相关进程' 'OK' ("已结束：" + (($killed | Select-Object -Unique) -join ', ')) }
    }

    # 4) 子会话里残留的守护 / 命令文件、一次性启动任务和临时文件
    $stale = @()
    if ($work -and (Test-Path -LiteralPath $work -PathType Container)) {
        foreach ($n in 'daemon.pid', 'session_info.json', '_pending_cmd.ps1', '_cmd_done.txt', '_cmd_out.txt') {
            $f = Join-Path $work $n
            if (Test-Path -LiteralPath $f -PathType Leaf) { $stale += $f }
        }
    }
    $tasks = @(Get-SpLaunchTasks)
    if ($script:DryRun) {
        if ($stale.Count -gt 0) { Step '清理子会话残留标记文件' 'PLAN' ("{0} 个" -f $stale.Count) } else { Step '清理子会话残留标记文件' 'SKIP' '没有' }
        if ($tasks.Count -gt 0) { Step '清理一次性启动任务（SilverPalaceHostLaunch-*）' 'PLAN' ($tasks -join ', ') } else { Step '清理一次性启动任务' 'SKIP' '没有' }
    } else {
        $n = 0
        foreach ($f in $stale) { try { Remove-Item -LiteralPath $f -Force -ErrorAction Stop; $n++ } catch { } }
        if ($n -gt 0) { Step '清理子会话残留标记文件' 'OK' ("{0} 个" -f $n) } else { Step '清理子会话残留标记文件' 'SKIP' '没有' }
        if ($tasks.Count -gt 0) {
            $dn = 0
            foreach ($t in $tasks) { try { & schtasks.exe /Delete /TN $t /F 2>&1 | Out-Null; $dn++ } catch { } }
            Step '清理一次性启动任务（SilverPalaceHostLaunch-*）' 'OK' ("{0} 个" -f $dn)
        } else { Step '清理一次性启动任务' 'SKIP' '没有' }
        if ($RootDir) {
            $lj = Join-Path $RootDir 'logs\launch'
            if (Test-Path -LiteralPath $lj) { try { Remove-Item -LiteralPath $lj -Recurse -Force -ErrorAction SilentlyContinue } catch { } }
        }
    }
}

# ---------- 卸载 ----------
function Invoke-RestoreSystem([string]$RootDir) {
    # 0) 启动项保护残留（宿主异常退出没来得及把 Run 项 / 启动文件夹写回）
    $sg = ''
    $hostExe = ''
    if ($RootDir) {
        $sg = Join-Path $RootDir 'logs\startup_guard.json'
        $hostExe = Join-Path $RootDir 'host\SilverPalaceSessionHost.exe'
    }
    if ($script:DryRun) {
        if ($sg -and (Test-Path -LiteralPath $sg)) { Step '恢复启动项保护（上次未写回的 Run 项 / 启动文件夹）' 'PLAN' }
        else { Step '恢复启动项保护' 'SKIP' '没有残留备份' }
    } elseif ($sg -and (Test-Path -LiteralPath $sg)) {
        if (Test-Path -LiteralPath $hostExe) {
            & $hostExe --restore-startup --silent | Out-Null
            if ($LASTEXITCODE -eq 0) { Step '恢复启动项保护（上次未写回的 Run 项 / 启动文件夹）' 'OK' }
            else { Step '恢复启动项保护' 'FAIL' ("exit=" + $LASTEXITCODE + "（备份保留在 logs\startup_guard.json，可再运行宿主 --restore-startup）") }
        } else {
            Step '恢复启动项保护' 'FAIL' '找不到宿主程序，无法恢复（备份保留在 logs\startup_guard.json）'
        }
    } else {
        Step '恢复启动项保护' 'SKIP' '没有残留备份'
    }

    $bk = Get-SystemBackup
    if ($script:DryRun) {
        if ($bk) { Step '还原宿主改过的系统项（子会话开关 / GPU 策略 / 服务启动类型）' 'PLAN' }
        else { Step '还原宿主改过的系统项' 'SKIP' '没有记录' }
        return
    }
    if ($script:SkipSystem) { Step '还原宿主改过的系统项' 'SKIP' '（测试跳过系统项）'; return }
    if (-not $bk) { Step '还原宿主改过的系统项' 'SKIP' '没有记录'; return }

    # 1) 系统子会话开关（只有当初是"关"、被宿主打开过才关回去）
    $orig = $null
    try { $orig = $bk.ChildSessionsOriginal } catch { }
    if ($null -ne $orig -and [int]$orig -eq 0) {
        try {
            if (-not ('SpClean.Wts2' -as [type])) {
                Add-Type -Namespace SpClean -Name Wts2 -MemberDefinition @'
[DllImport("wtsapi32.dll", SetLastError=true)] public static extern bool WTSEnableChildSessions(bool enabled);
'@ -ErrorAction Stop
            }
            $r = [SpClean.Wts2]::WTSEnableChildSessions($false)
            Step '还原系统子会话开关（WTSEnableChildSessions=false）' $(if ($r) { 'OK' } else { 'FAIL' }) ("err=" + [Runtime.InteropServices.Marshal]::GetLastWin32Error())
        } catch { Step '还原系统子会话开关' 'FAIL' "$_" }
    } else {
        Step '还原系统子会话开关' 'SKIP' '本来就是开启的（不是宿主打开的）'
    }

    # 2) GPU 策略 bEnumerateHWBeforeSW
    $gpu = $null
    try { $gpu = $bk.GpuPolicyOriginal } catch { }
    if ($null -ne $gpu) {
        try {
            if ([int]$gpu -eq -1) {
                Remove-ItemProperty -Path $script:TsPolicyKey -Name 'bEnumerateHWBeforeSW' -ErrorAction SilentlyContinue
                # 如果这个策略键是空的（没有其它值/子键），顺手删掉
                try {
                    $k = Get-Item -LiteralPath $script:TsPolicyKey -ErrorAction Stop
                    if ($k.ValueCount -eq 0 -and $k.SubKeyCount -eq 0) { Remove-Item -LiteralPath $script:TsPolicyKey -ErrorAction SilentlyContinue }
                } catch { }
                Step '还原 GPU 策略（移除 bEnumerateHWBeforeSW）' 'OK'
            } else {
                Set-ItemProperty -Path $script:TsPolicyKey -Name 'bEnumerateHWBeforeSW' -Value ([int]$gpu) -Type DWord -Force
                Step '还原 GPU 策略（bEnumerateHWBeforeSW）' 'OK' ("原值 {0}" -f [int]$gpu)
            }
        } catch { Step '还原 GPU 策略' 'FAIL' "$_" }
    } else {
        Step '还原 GPU 策略' 'SKIP' '没有改动过'
    }

    # 3) 服务启动类型（只有当初被禁用、宿主改成手动/自动的才改回禁用）
    foreach ($svc in 'TermService', 'Schedule') {
        $prop = $null
        try { $prop = $bk."SvcStart_$svc" } catch { }
        if ($null -ne $prop -and [int]$prop -eq 4) {
            & sc.exe config $svc start= disabled 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { Step ("还原服务 {0} 启动类型（禁用）" -f $svc) 'OK' } else { Step ("还原服务 {0} 启动类型" -f $svc) 'FAIL' }
        }
    }

    try { Remove-Item -LiteralPath $script:BackupKey -Recurse -Force -ErrorAction Stop; Step '删除系统项改动记录（HKLM\SOFTWARE\SilverPalaceAuto）' 'OK' }
    catch { Step '删除系统项改动记录' 'FAIL' "$_" }
}

function Invoke-Uninstall([string]$RootDir) {
    # 5) 还原系统项
    Invoke-RestoreSystem -RootDir $RootDir

    # 6) 桌面快捷方式
    $deskDirs = @(Get-DesktopDirs)
    if ($script:DryRun) {
        $have = @($deskDirs | Where-Object { Test-Path -LiteralPath (Join-Path $_ $script:LnkName) })
        if ($have.Count -gt 0) { Step '删除桌面快捷方式' 'PLAN' ($have -join ' ; ') } else { Step '删除桌面快捷方式' 'SKIP' '没有' }
    } else {
        $del = @()
        foreach ($d in $deskDirs) {
            $f = Join-Path $d $script:LnkName
            if (Test-Path -LiteralPath $f -PathType Leaf) {
                try { Remove-Item -LiteralPath $f -Force -ErrorAction Stop; $del += $f } catch { }
            }
        }
        if ($del.Count -gt 0) { Step '删除桌面快捷方式' 'OK' ($del -join ' ; ') } else { Step '删除桌面快捷方式' 'SKIP' '没有' }
    }

    # 7) 安装位置记录
    $cfgDir = Get-ConfigDir
    if ($script:DryRun) {
        if (Test-Path -LiteralPath $cfgDir) { Step '删除安装位置记录（%LOCALAPPDATA%\SilverPalaceAuto）' 'PLAN' $cfgDir } else { Step '删除安装位置记录' 'SKIP' '没有' }
    } else {
        if (Test-Path -LiteralPath $cfgDir) {
            try { Remove-Item -LiteralPath $cfgDir -Recurse -Force -ErrorAction Stop; Step '删除安装位置记录（%LOCALAPPDATA%\SilverPalaceAuto）' 'OK' $cfgDir }
            catch { Step '删除安装位置记录' 'FAIL' "$_" }
        } else { Step '删除安装位置记录' 'SKIP' '没有' }
    }

    # 8) 安装器临时文件
    $tmpFiles = @()
    foreach ($n in 'SilverPalaceStub.log', 'SilverPalaceStub_check.txt') {
        $f = Join-Path $env:TEMP $n
        if (Test-Path -LiteralPath $f -PathType Leaf) { $tmpFiles += $f }
    }
    try { $tmpFiles += @(Get-ChildItem -LiteralPath $env:TEMP -Filter 'sp_task_*.xml' -File -ErrorAction SilentlyContinue | ForEach-Object FullName) } catch { }
    if ($script:DryRun) {
        if ($tmpFiles.Count -gt 0) { Step '删除安装器临时文件' 'PLAN' ($tmpFiles -join ' ; ') } else { Step '删除安装器临时文件' 'SKIP' '没有' }
    } else {
        $n = 0
        foreach ($f in $tmpFiles) { try { Remove-Item -LiteralPath $f -Force -ErrorAction Stop; $n++ } catch { } }
        if ($n -gt 0) { Step '删除安装器临时文件' 'OK' ("{0} 个" -f $n) } else { Step '删除安装器临时文件' 'SKIP' '没有' }
    }

    # 9) 删除安装目录
    if (-not $RootDir) {
        Step '删除安装目录' 'SKIP' '没有找到安装目录'
    } elseif ($script:DryRun) {
        Step '删除安装目录' 'PLAN' $RootDir
    } else {
        $safe = $false
        try {
            if ((Split-Path -Leaf $RootDir) -ieq 'SilverPalaceAuto') { $safe = $true }
            elseif ((Test-Path -LiteralPath (Join-Path $RootDir 'app\app.pyw') -PathType Leaf) -and ((Test-Path -LiteralPath (Join-Path $RootDir 'python\pythonw.exe') -PathType Leaf) -or (Test-Path -LiteralPath (Join-Path $RootDir 'host\SilverPalaceSessionHost.exe') -PathType Leaf))) { $safe = $true }
        } catch { }
        if (-not $safe) {
            Step '删除安装目录' 'FAIL' ("目录不像 SilverPalace 安装目录，拒绝删除：$RootDir")
        } else {
            try { Set-Location -LiteralPath $env:TEMP } catch { }
            $ok = $false; $err = ''
            try { Remove-Item -LiteralPath $RootDir -Recurse -Force -ErrorAction Stop; $ok = $true } catch { $err = $_.Exception.Message }
            if (-not $ok -and (Test-Path -LiteralPath $RootDir)) {
                # 被占用 / 权限不足：交给 cmd 在脚本退出后延迟强删
                try {
                    Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\cmd.exe') -ArgumentList ('/c ping -n 3 127.0.0.1 >nul & rmdir /s /q "' + $RootDir + '"') -WindowStyle Hidden
                    $ok = $true; $err = '有文件被占用，已安排在脚本退出约 2 秒后自动删除'
                } catch { }
            }
            if ($ok) { Step '删除安装目录' 'OK' ($RootDir + $(if ($err) { "（$err）" } else { '' })) }
            elseif (Test-Path -LiteralPath $RootDir) { Step '删除安装目录' 'FAIL' ("$RootDir —— $err") }
            else { Step '删除安装目录' 'OK' $RootDir }
        }
    }
}

# ============================== 主流程 ==============================
Write-Host ''
Write-Host '=================================================='
Write-Host '  SilverPalace 自动助手 · 清理后台 / 卸载'
Write-Host '=================================================='

if (-not $Mode) {
    Write-Host '请选择要执行的操作：'
    Write-Host '  1 = 清理后台   停任务、注销子会话（游戏一起关）、退出宿主 / 界面 / 点击助手 / 运行器；软件保留'
    Write-Host '  2 = 卸载       在清理后台的基础上，再删除安装目录、快捷方式，并还原宿主改过的系统项'
    Write-Host '  0 = 退出'
    while ($true) {
        $sel = ''
        try { $sel = Read-Host '输入 1 / 2 / 0 后按回车' } catch { $sel = '0' }
        if ($null -eq $sel) { $sel = '0' }
        $sel = ('' + $sel).Trim()
        if ($sel -eq '1') { $Mode = 'clean'; break }
        if ($sel -eq '2') { $Mode = 'uninstall'; break }
        if ($sel -eq '0' -or $sel -eq '') { Write-Host '已取消，什么都没做。'; exit 0 }
        Write-Host '请输入 1、2 或 0。'
    }
}

# 提权（预览 / 测试开关不需要管理员）
if (-not ($script:DryRun -or $script:SkipSystem) -and -not (Test-Admin)) {
    Write-Host ''
    Write-Host '需要管理员权限：正在请求提权，请在弹出的「用户账户控制」窗口点「是」…'
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $PSCommandPath + '"'), '-Mode', $Mode)
    if ($Yes) { $argList += '-Yes' }
    if ($NoPause) { $argList += '-NoPause' }
    try {
        $p = Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $argList -Wait -PassThru -ErrorAction Stop
        exit $p.ExitCode
    } catch {
        Write-Host ("没有获得管理员权限（UAC 被取消或启动失败）：{0}" -f $_.Exception.Message)
        Write-Host '未做任何修改。'
        if (-not $NoPause) { try { Read-Host '按回车键关闭' | Out-Null } catch { } }
        exit 1
    }
}

if ($script:DryRun) { Write-Host ''; Write-Host '【预览模式】只显示将要执行的操作，不会做任何修改。' }

$RootDir = Resolve-InstallRoot $Root
Show-Summary $RootDir

if ($Mode -eq 'uninstall' -and -not $Yes -and -not $script:DryRun) {
    Write-Host ''
    $ans = ''
    try { $ans = Read-Host '确认卸载？将删除上述安装目录、桌面快捷方式，并还原宿主改过的系统项。输入 y 回车继续，直接回车取消' } catch { $ans = '' }
    if (([string]$ans).Trim() -notmatch '^(y|yes|是)$') { Write-Host '已取消，什么都没做。'; exit 0 }
}

if ($script:DryRun) { Write-Head '预览 · 清理后台' } else { Write-Head '清理后台' }
Invoke-CleanBackground $RootDir

if ($Mode -eq 'uninstall') {
    if ($script:DryRun) { Write-Head '预览 · 卸载' } else { Write-Head '卸载' }
    Invoke-Uninstall $RootDir
}

Write-Head '结果'
if ($script:Issues -eq 0) {
    if ($script:DryRun) { Write-Host '预览完成（没有做任何修改）。' }
    elseif ($Mode -eq 'uninstall') { Write-Host '清理后台并卸载完成。需要再次使用请重新运行 exe 安装。' }
    else { Write-Host '后台已清理，软件保留。下次照常打开桌面快捷方式即可使用。' }
} else {
    Write-Host ("有 {0} 项失败，见上面 [失败] 行。" -f $script:Issues)
}
if (-not $NoPause) {
    try { Read-Host '按回车键关闭' | Out-Null } catch { }
}
if ($script:Issues -gt 0) { exit 1 }
exit 0