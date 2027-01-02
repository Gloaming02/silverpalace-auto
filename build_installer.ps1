# Builds the one-file installer for the portable edition (same scheme as build.ps1 -Public / package_release.py):
#   <OutDir>\SilverPalace 自动助手.exe                       = setup_launcher.py stub (PyInstaller --onefile) + install-tree zip appended
#   <OutDir>\SilverPalace自动助手-后台子会话版-<ver>.zip      = SilverPalaceAuto\ (install tree) + silverpalace-auto\ (sources) + top-level docs/cmds
#
# Inputs:
#   - <InstallTree>\python : portable Python 3.11 runtime with the OCR packages (extracted once from a release zip)
#   - this repo            : app sources, session scripts, host project, docs, icon, setup_launcher.py
#
# Needs:
#   - a python.org Python WITH tkinter to build the launcher stub (pyinstaller is pip-installed into build\installer\pyinstaller if missing)
#   - the .NET SDK (`dotnet`) to publish SilverPalaceSessionHost.exe
# Example:
#   .\build_installer.ps1 -Python C:\Python312\python.exe
param(
    [string]$Python = 'python',
    [string]$InstallTree = (Join-Path $PSScriptRoot '..\build_assets'),
    [string]$OutDir = (Split-Path $PSScriptRoot -Parent),
    [string]$Dotnet = 'dotnet',
    [string]$Version = (Get-Date -Format 'yyyyMMdd'),
    [switch]$SkipHost
)
$ErrorActionPreference = 'Stop'
$d = $PSScriptRoot
$build = Join-Path $d 'build\installer'
$stage = Join-Path $build 'stage'
$py = (Get-Command $Python -ErrorAction Stop).Source

$pyrt = Join-Path $InstallTree 'python'
if (-not (Test-Path -LiteralPath (Join-Path $pyrt 'pythonw.exe'))) {
    throw "缺少 portable Python：$pyrt（把上一版发布 zip 里的 SilverPalaceAuto\python 解压到 $InstallTree\python）"
}
& $py -c 'import tkinter' 2>$null
if ($LASTEXITCODE) { throw "打包启动器需要带 tkinter 的 Python（python.org 安装版），当前：$py" }

if (-not (Test-Path -LiteralPath (Join-Path $build 'pyinstaller\PyInstaller\__init__.py'))) {
    & $py -m pip install --quiet --disable-pip-version-check --target (Join-Path $build 'pyinstaller') pyinstaller
    if ($LASTEXITCODE) { throw 'pip install pyinstaller failed' }
}
$env:PYTHONPATH = Join-Path $build 'pyinstaller'

if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null

# 1) app\ = repo sources (no git, tests, build outputs, installer scripts)
$app = Join-Path $stage 'app'
New-Item -ItemType Directory -Force -Path $app | Out-Null
$skipTop = @('.git', '.github', 'tests_data', 'build', 'dist', 'dist_public', 'setup_launcher.py', 'build_installer.ps1', 'package_installer.py')
Get-ChildItem -LiteralPath $d -Force | Where-Object { $skipTop -notcontains $_.Name } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $app -Recurse -Force
}
foreach ($junk in 'session\host\bin', 'session\host\obj', 'session\host\publish_sc', 'session\host\cache', 'session\cache', 'cache') {
    $p = Join-Path $app $junk
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
}
Get-ChildItem -LiteralPath $app -Recurse -Force -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $app -Recurse -Force -File | Where-Object { $_.Extension -in '.pyc', '.log' } | Remove-Item -Force

# 2) host\ = freshly published SilverPalaceSessionHost.exe (single file, self-contained)
$hostOut = Join-Path $stage 'host'
New-Item -ItemType Directory -Force -Path $hostOut | Out-Null
if (-not $SkipHost) {
    & $Dotnet publish (Join-Path $d 'session\host\SilverPalaceSessionHost.csproj') -c Release -r win-x64 --self-contained true `
        -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -o $hostOut
    if ($LASTEXITCODE) { throw 'dotnet publish SilverPalaceSessionHost failed' }
    Get-ChildItem -LiteralPath $hostOut -Filter '*.pdb' -File | Remove-Item -Force
}
if (-not (Test-Path -LiteralPath (Join-Path $hostOut 'SilverPalaceSessionHost.exe'))) { throw 'host\SilverPalaceSessionHost.exe missing' }

# 3) python\ = portable runtime, pruned to what the app needs at runtime
$pydst = Join-Path $stage 'python'
Copy-Item -LiteralPath $pyrt -Destination $pydst -Recurse -Force
$sp = Join-Path $pydst 'Lib\site-packages'
Get-ChildItem -LiteralPath (Join-Path $sp 'cv2') -Filter 'opencv_videoio_ffmpeg*.dll' -File | Remove-Item -Force  # never used (same as build.ps1)
foreach ($rel in 'Lib\ensurepip', 'Lib\idlelib', 'Lib\lib2to3', 'Lib\pydoc_data', 'Lib\unittest', 'Lib\venv', 'Lib\distutils',
                 'Lib\test', 'Tools', 'include', 'libs', 'NEWS.txt', 'Lib\site-packages\pip', 'Lib\site-packages\pip-24.0.dist-info') {
    $p = Join-Path $pydst $rel
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
}
Get-ChildItem -LiteralPath $pydst -Recurse -Force -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

# 4) top-level docs / helper cmds
$proj = Split-Path $d -Parent
foreach ($doc in '使用说明.txt') { Copy-Item -LiteralPath (Join-Path $proj $doc) -Destination $stage -Force }
foreach ($doc in 'README_后台子会话.md', '创建桌面快捷方式.cmd', '清理后台和卸载.cmd') { Copy-Item -LiteralPath (Join-Path $d $doc) -Destination $stage -Force }

# 5) launcher stub (PyInstaller onefile, windowed, icon)
$launcherDir = Join-Path $build 'launcher'
$pyiArgs = @('-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
             '--icon', (Join-Path $d 'icon_public.ico'),
             '--name', 'SilverPalace自动助手',
             '--distpath', $launcherDir, '--workpath', (Join-Path $build 'lwork'), '--specpath', $build,
             (Join-Path $d 'setup_launcher.py'))
& $py @pyiArgs
if ($LASTEXITCODE) { throw 'Launcher build failed' }
$launcher = Join-Path $launcherDir 'SilverPalace自动助手.exe'

# 6) payload zip + exe + shareable zip, with integrity checks
& $py (Join-Path $d 'package_installer.py') $Version $stage $launcher $OutDir (Join-Path $build 'payload.zip') $d
if ($LASTEXITCODE) { throw 'Installer packaging failed' }