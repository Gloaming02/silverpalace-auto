"""SilverPalace 自动助手 · 后台子会话版 —— 单文件安装/启动器（带应用图标）

双击运行：
  1. 首次（没找到已安装的程序）：弹出文件夹选择框，自己选解压到哪（默认推荐 D:\\SilverPalaceAuto，
     也可以选别的盘 / 文件夹）——选好后把内置的程序包解压过去（约 1 分钟，340 MB）；
     选过的位置记在 %LOCALAPPDATA%\\SilverPalaceAuto\\root.txt，下次双击直接启动
     （记住的位置被删了 / 不是完整安装时，双击会重新弹出文件夹选择框；--choose 可强制重选）
  2. 桌面没有「SilverPalace 自动助手」快捷方式就补一个（带图标）；安装目录里也放一份快捷方式
     和「创建桌面快捷方式.cmd」（桌面快捷方式被误删时双击它 / 再双击 exe 都能补回来）；
     再放一个「清理后台和卸载.cmd」并从内置包刷新 app\\session\\cleanup_uninstall.ps1
  3. 启动主界面：<ROOT>\\python\\pythonw.exe -I -X utf8 <ROOT>\\app\\app.pyw

调试/测试用环境变量：
  SP_ROOT          程序目录（设了就直接用它，不读配置也不弹选择框）
  SP_SHORTCUT_DIR  快捷方式目录（默认 桌面）
  SP_CONFIG        记住安装位置的配置文件（默认 %LOCALAPPDATA%\\SilverPalaceAuto\\root.txt）
  SP_PICK_DIR      模拟用户在文件夹选择框里选了某个目录（不弹框，测试用）
  SP_FORCE_ASK     1 = 强制重新弹出选择框（测试用）
命令行参数：
  --no-launch      只解压 / 建快捷方式，不启动主界面
  --check          把检查结果写到 %TEMP%\\SilverPalaceStub_check.txt（不弹确认框）
  --choose         忽略记住的安装位置，重新弹出文件夹选择框（换位置用）
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import filedialog
except Exception:  # noqa: BLE001
    tk = None
    filedialog = None

TITLE = "SilverPalace 自动助手"
LNK_NAME = "SilverPalace 自动助手.lnk"
TEMP = Path(os.environ.get("TEMP") or ".")
CHECK = TEMP / "SilverPalaceStub_check.txt"
ARGS = sys.argv[1:]
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DESKTOP = Path(os.environ.get("SP_SHORTCUT_DIR") or (Path(os.environ.get("USERPROFILE") or str(Path.home())) / "Desktop"))
CONFIG = Path(os.environ.get("SP_CONFIG") or (Path(os.environ.get("LOCALAPPDATA") or str(TEMP)) / "SilverPalaceAuto" / "root.txt"))
LEGACY_ROOT = Path(r"D:\SilverPalaceAuto")  # 老版本默认装的固定位置：已经装过就直接沿用，不弹选择框

# 安装目录里放的「创建桌面快捷方式.cmd」：桌面快捷方式被删时双击它，调用 app\session\make_shortcut.ps1 重建（纯 ASCII，避免代码页问题）
RESTORE_CMD = (
    "@echo off\r\n"
    'set "SP_SCRIPT="\r\n'
    'if exist "%~dp0app\\session\\make_shortcut.ps1" set "SP_SCRIPT=%~dp0app\\session\\make_shortcut.ps1"\r\n'
    'if not defined SP_SCRIPT if exist "%~dp0SilverPalaceAuto\\app\\session\\make_shortcut.ps1" set "SP_SCRIPT=%~dp0SilverPalaceAuto\\app\\session\\make_shortcut.ps1"\r\n'
    'if not defined SP_SCRIPT if exist "%~dp0session\\make_shortcut.ps1" set "SP_SCRIPT=%~dp0session\\make_shortcut.ps1"\r\n'
    "if not defined SP_SCRIPT (\r\n"
    "  echo make_shortcut.ps1 not found. Keep this file next to the SilverPalaceAuto folder or inside the install folder.\r\n"
    "  pause\r\n"
    "  exit /b 1\r\n"
    ")\r\n"
    'powershell -NoProfile -ExecutionPolicy Bypass -File "%SP_SCRIPT%"\r\n'
    "if errorlevel 1 pause\r\n"
)

# 安装目录里放的「清理后台和卸载.cmd」：双击后菜单选 1=清理后台 / 2=卸载，调用 app\session\cleanup_uninstall.ps1（纯 ASCII）
CLEANUP_CMD_NAME = "清理后台和卸载.cmd"
CLEANUP_CMD = (
    "@echo off\r\n"
    "setlocal\r\n"
    'cd /d "%TEMP%"\r\n'
    'set "SP_SCRIPT="\r\n'
    'set "SP_ROOT_HINT="\r\n'
    'if exist "%LOCALAPPDATA%\\SilverPalaceAuto\\root.txt" set /p SP_ROOT_HINT=<"%LOCALAPPDATA%\\SilverPalaceAuto\\root.txt"\r\n'
    'if exist "%~dp0app\\session\\cleanup_uninstall.ps1" set "SP_SCRIPT=%~dp0app\\session\\cleanup_uninstall.ps1"\r\n'
    'if not defined SP_SCRIPT if exist "%~dp0SilverPalaceAuto\\app\\session\\cleanup_uninstall.ps1" set "SP_SCRIPT=%~dp0SilverPalaceAuto\\app\\session\\cleanup_uninstall.ps1"\r\n'
    'if not defined SP_SCRIPT if exist "%~dp0session\\cleanup_uninstall.ps1" set "SP_SCRIPT=%~dp0session\\cleanup_uninstall.ps1"\r\n'
    "if not defined SP_SCRIPT (\r\n"
    "  echo cleanup_uninstall.ps1 not found. Keep this file inside the SilverPalaceAuto folder or next to it.\r\n"
    "  pause\r\n"
    "  exit /b 1\r\n"
    ")\r\n"
    "if defined SP_ROOT_HINT (\r\n"
    '  powershell -NoProfile -ExecutionPolicy Bypass -File "%SP_SCRIPT%" -Root "%SP_ROOT_HINT%" %*\r\n'
    ") else (\r\n"
    '  powershell -NoProfile -ExecutionPolicy Bypass -File "%SP_SCRIPT%" %*\r\n'
    ")\r\n"
    "exit /b %errorlevel%\r\n"
)

MB_YESNO = 0x4
MB_ICONQUESTION = 0x20
MB_ICONWARNING = 0x30
MB_DEFBUTTON2 = 0x100
MB_TOPMOST = 0x40000        # 确认框永远置顶，不落到其他窗口后面
MB_SETFOREGROUND = 0x10000
IDYES = 6


def box(text, flags=0x40):
    ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags | MB_TOPMOST | MB_SETFOREGROUND)


def textbox(text, flags):
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags | MB_TOPMOST | MB_SETFOREGROUND) == IDYES


def log(msg):
    try:
        with open(TEMP / "SilverPalaceStub.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")
    except OSError:
        pass


def payload():
    return Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__).resolve()


def installed(root):
    return all((root / p).is_file() for p in (
        r"python\pythonw.exe", r"app\app.pyw", r"host\SilverPalaceSessionHost.exe", r"app\session\01_enter.ps1"))


def unpack(root):
    part = root.with_name(root.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(payload()) as z:
        z.extractall(part)
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    part.rename(root)


def make_shortcut(lnk, root):
    """在 lnk 处生成指向 root 的快捷方式（pythonw.exe -I -X utf8 app.pyw，带图标）。"""
    try:
        Path(lnk).parent.mkdir(parents=True, exist_ok=True)
        ps = (
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
            "$s.TargetPath='%s';$s.Arguments='-I -X utf8 \"%s\"';$s.WorkingDirectory='%s';$s.IconLocation='%s,0';$s.Save()"
            % (lnk, root / "python" / "pythonw.exe", root / "app" / "app.pyw", root / "app", root / "app" / "icon_public.ico")
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=CREATE_NO_WINDOW, timeout=60)
        return Path(lnk).is_file()
    except Exception as e:  # noqa: BLE001
        log("shortcut failed (%s): %r" % (lnk, e))
        return False


def ensure_shortcut(root):
    """桌面快捷方式 + 安装目录里也放一份快捷方式和「创建桌面快捷方式.cmd」（桌面快捷方式误删时双击它重建）。"""
    lnk = DESKTOP / LNK_NAME
    ok = make_shortcut(lnk, root)
    try:
        make_shortcut(root / LNK_NAME, root)  # 安装目录里带一份快捷方式，可直接复制到桌面
    except OSError:
        pass
    try:
        cmd = root / "创建桌面快捷方式.cmd"
        if not cmd.is_file():
            cmd.write_bytes(RESTORE_CMD.encode("ascii"))
    except OSError:
        pass
    return ok


def ensure_cleanup(root):
    """安装目录里放「清理后台和卸载.cmd」，并从内置包刷新 app\\session\\cleanup_uninstall.ps1（老安装目录也补上）。"""
    try:
        cmd = root / CLEANUP_CMD_NAME
        if not cmd.is_file():
            cmd.write_bytes(CLEANUP_CMD.encode("ascii"))
    except OSError:
        pass
    try:
        with zipfile.ZipFile(payload()) as z:
            data = z.read("app/session/cleanup_uninstall.ps1")
        dst = root / "app" / "session" / "cleanup_uninstall.ps1"
        if not dst.is_file() or dst.read_bytes() != data:
            dst.write_bytes(data)
    except Exception:  # noqa: BLE001
        pass


def launch(root):
    subprocess.Popen(
        [str(root / "python" / "pythonw.exe"), "-I", "-X", "utf8", str(root / "app" / "app.pyw")],
        cwd=str(root / "app"),
    )


def write_check(lines):
    try:
        CHECK.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass


def read_config():
    try:
        text = CONFIG.read_text(encoding="utf-8").strip()
        return Path(text) if text else None
    except OSError:
        return None


def save_config(root):
    try:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(str(root), encoding="utf-8")
        return True
    except OSError as e:  # noqa: BLE001
        log("save config failed: %r" % e)
        return False


def default_parent():
    """文件夹选择框打开时先落在哪：有 D 盘就开在 D:\\，否则开在用户主目录。"""
    if Path("D:\\").exists():
        return Path("D:\\")
    return Path.home()


def root_from_pick(picked):
    """选中的文件夹本身就叫 SilverPalaceAuto 就直接用它，否则在里面建一个 SilverPalaceAuto 子文件夹。"""
    p = Path(picked)
    return p if p.name.lower() == "silverpalaceauto" else p / "SilverPalaceAuto"


def pick_directory(initial):
    """弹出系统文件夹选择框，返回选中的路径（取消返回 ''）。"""
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
        root.update()
    except Exception:  # noqa: BLE001
        pass
    try:
        return filedialog.askdirectory(
            parent=root,
            title="选择 SilverPalace 自动助手的安装位置（会在所选文件夹里创建 SilverPalaceAuto 文件夹）",
            initialdir=str(initial),
            mustexist=True,
        )
    finally:
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass


def pick_initial():
    """文件夹选择框打开时先落在哪：上次记住的位置的上级目录（还在的话）→ 有 D 盘就 D:\\，否则用户主目录。"""
    cfg = read_config()
    if cfg and cfg.parent.is_dir():
        return cfg.parent
    return default_parent()


def choose_root(check):
    """首次运行（或 --choose）：让用户挑解压位置。返回 (root, picked)；用户取消返回 (None, False)。"""
    picked = os.environ.get("SP_PICK_DIR")
    while True:
        if not picked:
            if tk is None:
                log("tkinter unavailable, fallback to default root")
                return default_parent() / "SilverPalaceAuto", True
            try:
                picked = pick_directory(pick_initial())
            except Exception as e:  # noqa: BLE001
                log("picker failed: %r" % e)
                return default_parent() / "SilverPalaceAuto", True
            log("picker -> %r" % picked)
        if not picked:
            return None, False  # 用户取消
        root = root_from_pick(picked)
        picked = None  # 若下面被拒绝，下一轮重新弹框
        if root.exists() and any(root.iterdir()) and not installed(root):
            if not check and not textbox(
                "所选位置里已经有文件夹：\n%s\n\n它不是完整的 SilverPalace 自动助手安装，继续会把里面的东西清空。\n\n要继续吗？" % root,
                MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2,
            ):
                continue
        if not check and not textbox(
            "将把 SilverPalace 自动助手解压到：\n\n%s\n\n大约 1 分钟，约占 340 MB。是否继续？" % root,
            MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2,
        ):
            return None, False
        return root, True


def resolve_root(check, force_ask):
    """决定程序目录：SP_ROOT > 记住的位置（还在且完整）> 老的 D:\\SilverPalaceAuto（完整）> 弹框让用户选。"""
    env_root = os.environ.get("SP_ROOT")
    if env_root:
        return Path(env_root), False
    if not force_ask:
        cfg = read_config()
        if cfg and installed(cfg):
            return cfg, False
        if installed(LEGACY_ROOT):
            return LEGACY_ROOT, False
    return choose_root(check)


def main():
    check = "--check" in ARGS
    force_ask = ("--choose" in ARGS) or os.environ.get("SP_FORCE_ASK") == "1"
    try:
        t0 = time.time()
        root, picked = resolve_root(check, force_ask)
        if root is None:
            log("cancelled by user")
            write_check(["cancelled=1", "elapsed=%.1fs" % (time.time() - t0)])
            return
        lines = ["root=%s" % root, "picked=%s" % ("1" if picked else "0"), "installed_before=%s" % installed(root)]
        if picked:
            save_config(root)
        if not installed(root):
            try:
                unpack(root)
            except Exception as e:  # noqa: BLE001
                write_check(["ERROR: %r" % e, "root=%s" % root])
                log("unpack failed: %r" % e)
                if not check:
                    box("无法写入：\n%s\n\n%r\n\n请换一个位置后重新运行（或运行：SilverPalace 自动助手.exe --choose 重新选择位置）。" % (root, e), 0x10)
                return
            lines.append("unpacked=%.1fs" % (time.time() - t0))
        lines.append("shortcut=%s (%s)" % (ensure_shortcut(root), DESKTOP / LNK_NAME))
        ensure_cleanup(root)
        lines.append("cleanup=%s" % (root / CLEANUP_CMD_NAME).is_file())
        lines.append("installed_after=%s" % installed(root))
        if "--no-launch" not in ARGS:
            launch(root)
            lines.append("launched=1")
        lines.append("elapsed=%.1fs" % (time.time() - t0))
        write_check(lines)
    except Exception as e:  # noqa: BLE001
        write_check(["ERROR: %r" % e])
        if not check:
            box("启动失败：%r\n\n请检查写入权限后重试。" % e, 0x10)


if __name__ == "__main__":
    main()