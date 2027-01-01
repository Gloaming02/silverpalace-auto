# 显示「只读预览」窗口（原生子会话画面，流畅；参考 AzurPromilia-AutoPilot 的只读预览）
#   - 预览窗口就是子会话宿主（SilverPalaceSessionHost.exe）内嵌 RDP ActiveX 控件的窗口本身：原生渲染，不是截图轮询
#   - 默认只读（锁定键鼠，点不动游戏）+ 置顶；工具栏可切「允许操作 / 取消置顶 / 隐藏」
#   - 关窗、-Hide 都只是藏回后台，不会断开会话（宿主进程继续隐藏运行）
# 用法： .\06_view.ps1                  默认 960x540，只读 + 置顶
#        .\06_view.ps1 -Operable        允许鼠标键盘操作子会话（不带 -Operable 再运行一次即回到只读）
#        .\06_view.ps1 -Width 1280 -Height 720
#        .\06_view.ps1 -Hide            隐藏预览窗口（会话不断）
param(
    [string]$Root = '',
    [int]$Port = 47322,
    [int]$Width = 960,
    [int]$Height = 540,
    [switch]$Operable,
    [switch]$NoTopMost,
    [switch]$Hide
)
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }  # 默认 = 安装根目录（本脚本上两级），装在哪都行
. (Join-Path $PSScriptRoot 'host_ctl.ps1')

$st = Send-SpHost 'status' -Port $Port
if ($Hide) {
    if ($st) { Send-SpHost 'hide' -Port $Port | Out-Null; Write-Host '预览窗口已隐藏（子会话照常运行）。' }
    else { Write-Host '宿主没在运行。' }
    exit 0
}

if (-not $st) {
    # 宿主没跑：先启动宿主（自动连接子会话）
    $st = Start-SpHost -Root $Root -Port $Port
    if (-not $st) { Write-Host "宿主启动失败：看 $Root\logs\session_host.log"; exit 1 }
}
if ($st.state -in @('disconnected', 'starting', 'retrying')) {
    Send-SpHost 'connect' -Port $Port | Out-Null
    Write-Host '宿主在线，正在连接子会话…'
}

# 尺寸与位置（主屏右上角）：外框 = 画面 + 边框/工具栏/状态条/标题栏
Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
$wa = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$w = [Math]::Max(480, [Math]::Min($Width, $wa.Width - 16))
$h = [Math]::Max(270, [Math]::Min($Height, $wa.Height - 120))
$outerW = $w + 16
$outerH = $h + 36 + 26 + 39
$x = [Math]::Max($wa.Left, $wa.Right - $outerW - 24)
$y = $wa.Top + 24
Send-SpHost "bounds $x,$y,$outerW,$outerH" -Port $Port | Out-Null
Send-SpHost ("readonly " + $(if ($Operable) { 'off' } else { 'on' })) -Port $Port | Out-Null
Send-SpHost ("topmost " + $(if ($NoTopMost) { 'off' } else { 'on' })) -Port $Port | Out-Null
$r = Send-SpHost 'preview on' -Port $Port
if ($r -and $r.ok) {
    Write-Host ("已显示预览：{0}×{1}，{2}，{3}。画面是原生子会话窗口（流畅）；关窗不会断会话。" -f $w, $h, $(if ($Operable) { '可操作' } else { '只读（锁定键鼠）' }), $(if ($NoTopMost) { '不置顶' } else { '置顶' }))
}
else {
    Write-Host "显示预览失败：看 $Root\logs\session_host.log"
    exit 1
}