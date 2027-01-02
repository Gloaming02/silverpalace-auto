# 后台 / 子会话运行说明（SilverPalace 自动助手）

「后台子会话」模式：勾选后，任务在 Windows **原生子会话**里运行——和当前桌面**同一个 Windows 账户**、同一份用户目录，不新建账户、不要密码、不改 `termsrv.dll`；主桌面的鼠标键盘不受影响。宿主程序用系统自带的 RDP 控件连到子会话，可随时打开只读预览；「退出子窗口 / 退出软件」会注销子会话，游戏一起关闭。

> 安装目录可以自选（exe 首次运行让你选解压位置，默认 `D:\SilverPalaceAuto`）；脚本都按自身所在位置定位。下文以 `<安装目录>` 代替。

---

## 1. 日常用法

### 界面（`app.pyw`）

- 打开软件后 **「后台子会话」默认不勾选**：
  - 勾上「后台子会话」再点「开始…」：自动启动并连接子会话（几秒，窗口隐藏）→ 游戏没开会自动开游戏并点「开始游戏」→ 自动导航到对应玩法 → 开始任务；
  - 不勾就点开始：本机模式（游戏要在当前桌面、简体中文、16:9 画面，至少 1280×720，推荐 1920×1080）。
- **托盘图标**（右下角通知区域）：
  - 最小化（—）或关闭窗口（X）只是藏到托盘，任务照常跑；
  - 左键单击托盘图标 / 双击桌面快捷方式 = 打开主界面；
  - 右键菜单：
    - 打开主界面
    - 打开子窗口 = 显示子会话只读预览（内嵌 RDP 画面窗口）
    - 隐藏子窗口 = 隐藏预览窗口（不断开子会话）
    - 退出子窗口 = 停任务 + 注销子会话（游戏一起关），主界面不关
    - 退出软件 = 停任务 + 注销子会话 + 关闭主界面
- 预览窗口（标题「SilverPalace 自动助手 · 只读预览」）：
  - 工具栏可切换：只读 / 可操作、置顶、隐藏、修改位置和尺寸；
  - 点窗口 X 只是隐藏预览，不会断开子会话。

### 命令行（主会话，普通权限即可；脚本在 `<安装目录>\app\session\`）

| 脚本 | 作用 |
| --- | --- |
| `01_enter.ps1` | 启动子会话宿主（没在跑时）并连接子会话，等就绪后在子会话里启动守护 `bootstrap.ps1`；已就绪时直接返回 |
| `02_start.ps1 -Job card\|coffee\|fast3\|fast\|peak [-Extra "…"]` | 投递任务：写 `job.txt` → 游戏窗口不在先 `launch_game.py` 开游戏并点「开始游戏」→ 导航（`goto_scarlet.py` / `goto_coffee.py`）→ 在子会话里启动 `bg.py` |
| `03_stop.ps1` | 停止当前任务（写停止标志） |
| `04_leave.ps1` | 停任务 + 注销子会话并断开（子会话里的游戏、启动器、脚本、守护一起结束）；宿主继续后台待命 |
| `05_status.ps1` | 看 Windows 会话、宿主状态、守护、运行器状态与日志 |
| `06_view.ps1` | 显示子会话预览窗口；`-Operable` 可操作；`-Hide` 隐藏 |
| `cleanup_uninstall.ps1` | 清理后台 / 卸载（一般双击 `清理后台和卸载.cmd`） |

任务类型：`card`（红藤秘奕 / 推关）、`coffee`（咖啡工坊 · 日常营业）、`fast3`（第五关速刷）、`fast`（第七关速刷）、`peak`（峰值营业）。

---

## 2. 工作原理

1. **系统子会话**：Windows 8 起自带的 Child Sessions 功能。
   - 宿主（管理员）检查并打开开关：`WTSEnableChildSessions(true)`；
   - 内嵌 RDP ActiveX 控件设置 `ConnectToChildSession=true`、`Server="localhost"` 后连接——系统用**当前登录账户**自动建一个本地子会话（同一用户目录、独立桌面），无需用户名密码。
2. **宿主 `SilverPalaceSessionHost.exe`**（`host\`，.NET 9 WinForms，单文件自带运行时）：
   - 启动时做环境准备（见第 4 节），然后连接子会话；连接后调 `WTSGetChildSessionId` 取得子会话号并汇报状态；
   - 控制口 `127.0.0.1:47322`（一行文本命令 → 一行 JSON）：`status`、`connect`、`disconnect`、`launch <base64(JSON)>`、`preview on|off`、`hide`、`readonly on|off`、`topmost on|off`、`bounds x,y,w,h`、`quit`；
   - `status` 主要字段：`state`（`starting` / `connecting` / `retrying` / `connected` / `disconnected`）、`session_id`、`pid`、`user`、`admin`、`env_ready`、`env_error`、`child_sessions`、`preview`、`readonly`。
   - **启动项抑制**（`StartupGuard.cs`）：子会话用当前账户登录时会像正常登录一样跑该账户的开机启动项（坚果云、Mem Reduct 等）。宿主在连接前把 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`（含 `RunOnce`）的值备份到 `logs\startup_guard.json` 后临时移除，子会话就绪（或连接失败 / 断开 / 退出）时立刻按原值写回；宿主异常退出没来得及写回时，下次启动自动兜底恢复。不走 `Run`、而由计划任务 / UWP 启动项在登录时拉起的残留（Process Lasso、NVIDIA 更新器等），子会话就绪后在子会话里按名单结束（只动子会话里的进程，不影响主会话）。
3. **在子会话里启动进程**：宿主本身没有 SYSTEM 令牌，不能直接把进程建到别的会话，所以 `launch` 采用：
   - 写一次性 job JSON（`logs\launch\`）→ 建一次性 SYSTEM 计划任务 `SilverPalaceHostLaunch-<id>` 并运行（`SilverPalaceSessionHost.exe --launch-worker <job>`）→ 用完立即删除任务和临时文件；
   - SYSTEM 侧用 `WTSQueryUserToken(子会话号)` 拿当前用户令牌，并换成同一用户的**完整（已提权）令牌**，再 `CreateProcessAsUser` 到子会话默认桌面（`winsta0\default`）；
   - 用完整令牌的原因：子会话里弹不出 UAC，而游戏启动器会用 `ShellExecuteEx("runas")` 提权自己（中完整性令牌下会失败并提示「不支持该请求」）。
4. **子会话守护**：`01_enter.ps1` 经 `launch` 在子会话里启动 `bootstrap.ps1`（记录在 `session\daemon.pid` / `session_info.json`）；它轮询 `job.txt` 和 `02_start.ps1` 投递的 `_pending_cmd.ps1`，统一拉起 / 重启 `bg.py`。
5. **注销**：`disconnect` 会调用 `WTSLogoffSession(子会话号)`（失败时在子会话里执行 `shutdown /l /f`），子会话内所有进程随之结束；宿主继续在后台待命。宿主退出 / 收到 `quit` 时也会先注销子会话。
6. **只读预览**：宿主窗口内嵌 RDP 控件显示子会话的实时画面；「只读」模式下鼠标键盘不作用于子会话。

---

## 3. 目录与文件

```
SilverPalaceAuto\
  app\
    app.pyw                        主界面（tkinter）：勾选后台子会话、托盘、预览、开始/停止
    session\
      01_enter.ps1                 启动宿主 + 连接子会话 + 启动子会话守护
      02_start.ps1                 投递任务（开游戏 / 导航 / 启动运行器）
      03_stop.ps1                  停止任务
      04_leave.ps1                 停任务 + 注销子会话并断开
      05_status.ps1                状态与日志
      06_view.ps1                  显示 / 隐藏 / 切换预览窗口
      bootstrap.ps1                子会话守护（轮询 job.txt / _pending_cmd.ps1）
      bg_launcher.py               子会话里启动 bg.py 的入口
      goto_scarlet.py              导航：红藤秘奕 / 推关 / 峰值营业
      goto_coffee.py               导航：咖啡工坊
      nav_common.py                导航公用
      launch_game.py               启动启动器并 OCR 点「开始游戏」
      host_ctl.ps1                 与宿主控制口通信（Send-SpHost / Start-SpHost）
      make_shortcut.ps1            创建桌面快捷方式
      cleanup_uninstall.ps1        清理后台 / 卸载
      host\                        宿主 C# 源码（Native / EnvironmentGuard / SessionLauncher / StartupGuard / SessionExit / Diagnostics / HostForm / HostServer / Program）+ csproj
  host\SilverPalaceSessionHost.exe 宿主（单文件，自带 .NET 运行时）
  python\                          自带 Python 3.11 运行环境（含 OCR 等依赖）
  logs\                            宿主日志、bootstrap 日志、launch 临时目录
  README_后台子会话.md
  创建桌面快捷方式.cmd / 清理后台和卸载.cmd
```

重新编译宿主（需要 .NET 9 SDK，x64）：

```
cd session\host
dotnet publish -c Release -r win-x64 --self-contained true ^
  -p:PublishSingleFile=true -p:EnableCompressionInSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -o publish_sc
```

生成的 `publish_sc\SilverPalaceSessionHost.exe` 复制到 `<安装目录>\host\`。

重新打包安装器（单文件 exe + 发布 zip；做法同 `build.ps1 -Public` / `package_release.py`）：

```
.\build_installer.ps1 -Python C:\Python312\python.exe
```

- 启动器 `setup_launcher.py` 每次都用 PyInstaller `--onefile` 现打（缺 PyInstaller 时自动装到 `build\installer\pyinstaller`），不会沿用旧启动器。
- 安装树：`app\` 取自本仓库，`host\` 由 `dotnet publish` 现编，`python\` 取自 `..\build_assets\python`（上一版发布 zip 里的 `SilverPalaceAuto\python`，含 OCR 依赖）。
- 打包时剔除运行用不到的部分（`setup\` 安装包、pip / ensurepip、idlelib / unittest 等、cv2 的 ffmpeg 后端 dll、`tests_data`），`package_installer.py` 校验必需文件、禁止内容与 zip 完整性。
- 产物（默认输出到仓库上一级）：`SilverPalace 自动助手.exe`、`SilverPalace自动助手-后台子会话版-<日期>.zip`。

---

## 4. 系统层面的改动（可还原）

宿主第一次启动时会自动检查 / 准备以下项目，修改过的原值备份在注册表 `HKLM\SOFTWARE\SilverPalaceAuto`：

| 项目 | 值 | 说明 | 备份值 |
| --- | --- | --- | --- |
| 子会话开关 | `WTSEnableChildSessions(true)` | 原本关闭时才打开 | `ChildSessionsOriginal = 0` |
| GPU 策略 | `HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services\bEnumerateHWBeforeSW = 1` | 子会话优先使用硬件 GPU（与 AzurPromilia-AutoPilot 相同） | `GpuPolicyOriginal`（-1 表示原来没有该值） |
| TermService 服务 | 未运行时改为手动并启动 | 原生子会话依赖 Terminal Services | `SvcStart_TermService = 4`（仅原本被禁用时记录） |
| Schedule 服务 | 未运行时改为自动并启动 | 跨会话启动进程用一次性计划任务 | `SvcStart_Schedule = 4`（仅原本被禁用时记录） |

- 一次性计划任务 `SilverPalaceHostLaunch-<id>` 只在启动进程的瞬间存在，用完即删。
- 连接子会话的瞬间会临时移出开机启动项，子会话就绪（或失败 / 断开 / 退出）后立刻按原值写回：
  - 注册表：`HKCU` / `HKLM` 的 `Run`、`RunOnce`（含 `HKLM\Software\WOW6432Node\...` 的 32 位项）；
  - 启动文件夹：当前用户「启动」和「所有用户」公共「启动」里的文件（挪到 `logs\startup_guard_files\`，写回时移回原处）；
  - 备份在 `logs\startup_guard.json`，带 3 分钟租约（`LeaseUntil`）与宿主 pid；宿主异常退出没来得及写回时，下次启动自动恢复；也可单独运行 `SilverPalaceSessionHost.exe --restore-startup`（弹窗提示结果，加 `--silent` 只写日志）；卸载脚本也会先检查并恢复残留备份。只影响运行期，不改长期配置，卸载时无需还原。
- 退出子会话的确认不只看 RDP 断开：宿主记住「子会话号 + 登录时间戳（`WTSINFOW.LogonTime`）」，注销前核对身份（会话号被系统复用时拒绝注销）；注销后枚举会话 + 进程（`WTSEnumerateSessions` / `WTSEnumerateProcesses`），两者都清空才算确认成功、才允许重连。未确认时保留身份，再次 `disconnect` 会重试，不盲注销别的会话；连接前清理残留子会话也只清当前用户的。
- 卸载时 `cleanup_uninstall.ps1` 按备份键还原：子会话开关（`WTSEnableChildSessions(false)`）、GPU 策略值、服务启动类型，最后删除备份键。
- 宿主本身不创建任何本地账户、不改 RDP 设置、不改 `termsrv.dll`。

---

## 5. 日志与状态文件

| 路径 | 内容 |
| --- | --- |
| `logs\session_host.log` | 宿主日志（环境检查、`[阶段]` 时间线、`[诊断]` RDP 事件与错误码、连接、子会话号、退出确认、预览、进程启动） |
| `logs\bootstrap.log` | 子会话守护日志 |
| `logs\launch\` | 启动进程的临时 job 文件（用完自动删） |
| `logs\startup_guard.json` | 启动项保护期间的备份：注册表 Run 值、启动文件夹文件清单、租约（写回后自动删除） |
| `logs\startup_guard_files\` | 启动项保护期间挪走的启动文件夹文件（写回后自动删除） |
| `app\logs\` | 界面 / 启动器截图等（`launcher_shot.png`） |
| `app\goto.log`、`app\bg.log`、`app\auto.log`、`app\bg_state.json` | 导航、运行器、任务、运行器状态 |
| `app\session\daemon.pid`、`session_info.json` | 子会话守护进程号与会话号 |
| `app\session\job.txt`、`_pending_cmd.ps1`、`_cmd_out.txt` | 当前任务与命令通道 |
| `%LOCALAPPDATA%\SilverPalaceAuto\root.txt` | 安装位置记录（exe 安装器使用） |

控制口 `status` 返回的 JSON 里带诊断字段：`child_slot`（子会话槽：`empty` / 会话号 / `unknown`）、`session_owned`（已记住登录时间的子会话号）、`startup_guard`（启动项保护状态：未启用 / 进行中（含租约）/ 有待恢复的备份）、`diag`（阶段化诊断：`stage`、`ms`、`timeline`、`failure`、`error`、`rdp_disconnect`、`rdp_fatal`、`logon_error`）。连接问题先看 `diag.timeline` 卡在哪个阶段（Check / Guard / Connect / RdpConnected / Logon / Ready），再看 `rdp_*` 与 `[诊断]` 日志里的错误码解释。

---

## 6. 清理后台 / 卸载

双击安装目录（或压缩包顶层）的 `清理后台和卸载.cmd`，按提示选择：

- **1 = 清理后台**：发送停止请求 → 注销子会话并断开 → 退出子会话宿主 → 结束主界面 / 点击助手 / 运行器等相关进程 → 清理残留标记文件和一次性启动任务。**软件保留**，下次照常使用。
- **2 = 卸载**：在清理后台的基础上，还原宿主改过的系统项（第 4 节），再删除桌面快捷方式、安装位置记录 `%LOCALAPPDATA%\SilverPalaceAuto`、安装器临时文件、整个安装目录。

脚本会自动请求管理员权限；卸载前会列出将要删除的内容并要求输入 `y` 确认。只预览不改任何东西：

```
powershell -NoProfile -ExecutionPolicy Bypass -File <安装目录>\app\session\cleanup_uninstall.ps1 -DryRun
```

其他参数：`-Mode clean|uninstall`（跳过菜单）、`-Yes`（跳过确认）、`-NoPause`、`-Root <安装目录>`。

---

## 7. 环境要求与注意事项

- Windows 10 / 11 x64（子会话是 Windows 8 起自带的系统功能），1920×1080 桌面；管理员账户。
- 游戏需已安装（默认 `D:\Game\SilverPalaceLauncherCN\Launcher.exe`，简体中文）；首次启动游戏较慢，可能需要 1~3 分钟。
- 系统服务 `TermService`（Remote Desktop Services）和 `Schedule`（Task Scheduler）需可用，不能被精简或禁用。
- 宿主、界面、脚本运行时会请求管理员权限（界面由 exe 启动时自带 UAC；宿主自身也会自动提权）。
- 子会话只在宿主存活期间存在：宿主被结束、注销或 `quit` 后，子会话里的游戏和脚本都会一起关闭。
- 子会话是独立桌面：主桌面看不到里面的窗口，需要查看 / 操作时用托盘「打开子窗口」或 `06_view.ps1 -Operable`。
- 子会话不会拉起当前账户 / 本机的开机启动项（坚果云、Mem Reduct、Steam 等）：连接前临时移出 HKCU/HKLM 的 Run/RunOnce 和启动文件夹，就绪后写回。
- 清理 / 卸载请走 `清理后台和卸载.cmd`，这样系统项会被还原。