# 在桌面创建（或修复）「SilverPalace 自动助手」快捷方式 —— 指向本脚本所在的安装目录
# 用法：双击安装目录里的「创建桌面快捷方式.cmd」；或命令行：
#   powershell -NoProfile -ExecutionPolicy Bypass -File <安装目录>\app\session\make_shortcut.ps1
param([string]$DesktopDir = '')
$ErrorActionPreference = 'Stop'
$sessionDir = $PSScriptRoot                                   # <安装目录>\app\session
$root = Split-Path -Parent (Split-Path -Parent $sessionDir)   # <安装目录>
$app = Join-Path $root 'app'
if (-not $DesktopDir) {
    $DesktopDir = $env:SP_DESKTOP_DIR
    if (-not $DesktopDir) { $DesktopDir = [Environment]::GetFolderPath('Desktop') }
}
$target = Join-Path $root 'python\pythonw.exe'
$argsLine = "-I -X utf8 `"$app\app.pyw`""
$icon = (Join-Path $app 'icon_public.ico') + ',0'
New-Item -ItemType Directory -Force -Path $DesktopDir | Out-Null
$ws = New-Object -ComObject WScript.Shell
$lnk = Join-Path $DesktopDir 'SilverPalace 自动助手.lnk'
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = $target; $s.Arguments = $argsLine; $s.WorkingDirectory = $app; $s.IconLocation = $icon; $s.Save()
Write-Host "已在桌面创建快捷方式：$lnk"
# 顺便刷新安装目录里那份快捷方式（<安装目录>\SilverPalace 自动助手.lnk，可直接复制到桌面）
try {
    $local = $ws.CreateShortcut((Join-Path $root 'SilverPalace 自动助手.lnk'))
    $local.TargetPath = $target; $local.Arguments = $argsLine; $local.WorkingDirectory = $app; $local.IconLocation = $icon; $local.Save()
} catch { }