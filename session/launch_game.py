"""launch_game.py — 在子会话里把《白银之城》拉起来（无界面）
流程：已经有 SilverPalace 游戏窗口 → 直接成功；否则启动启动器 → 等启动器窗口出现 →
对启动器窗口截图做 OCR，找到「开始游戏」并点它 → 等游戏窗口出现。

用法：python launch_game.py [--timeout 180]
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))

LAUNCHER = Path(r"D:\Game\SilverPalaceLauncherCN\Launcher.exe")
U = ctypes.windll.user32


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} [launch_game] {msg}", flush=True)


def game_window():
    try:
        import capture

        return capture.find_window()
    except SystemExit:
        return 0


def find_launcher_window():
    """可见窗口里标题含「白银之城」的启动器窗口（排除游戏本体 SilverPalace）"""
    hits = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if not U.IsWindowVisible(h):
            return True
        n = U.GetWindowTextLengthW(h)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            U.GetWindowTextW(h, b, n + 1)
            t = b.value.strip()
            if ("白银之城" in t) and t != "SilverPalace":
                r = wt.RECT()
                U.GetWindowRect(h, ctypes.byref(r))
                if r.right - r.left > 200 and r.bottom - r.top > 200:
                    hits.append((h, r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True

    U.EnumWindows(cb, 0)
    return hits[0] if hits else None


def click(x, y):
    U.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    U.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    time.sleep(0.08)
    U.mouse_event(0x0004, 0, 0, 0, 0)  # left up


def find_and_click_start(win, debug_png=None):
    """截图启动器窗口，OCR 找「开始游戏」，点击其中心"""
    import mss
    import look

    h, x, y, w, hh = win
    img_path = str(Path(os.environ.get("TEMP", ".")) / "sp_launcher.png")
    with mss.mss() as s:
        img = s.grab({"left": x, "top": y, "width": w, "height": hh})
        mss.tools.to_png(img.rgb, img.size, output=img_path)
    if debug_png:
        try:
            import shutil

            shutil.copyfile(img_path, debug_png)
        except OSError:
            pass
    lines = look.ocr(img_path)
    for l in lines:
        ws = l["w"]
        x0 = min(q["x"] for q in ws)
        y0 = min(q["y"] for q in ws)
        x1 = max(q["x"] + q["w"] for q in ws)
        y1 = max(q["y"] + q["h"] for q in ws)
        if "开始游戏" in l["t"] or "开始" in l["t"] and "游戏" in l["t"]:
            cx, cy = x + (x0 + x1) / 2, y + (y0 + y1) / 2
            log(f"找到「{l['t']}」 点击屏幕坐标 ({cx:.0f},{cy:.0f})")
            # 启动器窗口先拉到前台再点
            try:
                U.SetForegroundWindow(h)
            except Exception:
                pass
            time.sleep(0.4)
            click(cx, cy)
            return True
    log("启动器窗口里没识别到「开始游戏」：" + " | ".join(l["t"] for l in lines)[:300])
    return False


def main():
    timeout = 180
    if "--timeout" in sys.argv:
        timeout = int(sys.argv[sys.argv.index("--timeout") + 1])
    deadline = time.monotonic() + timeout

    if game_window():
        log("游戏窗口已存在")
        return 0

    if LAUNCHER.exists():
        log("启动启动器")
        subprocess.Popen(
            [str(LAUNCHER), "--from-shortcut"],
            cwd=str(LAUNCHER.parent),
        )
    else:
        log(f"找不到启动器：{LAUNCHER}")
        return 2

    # 等启动器窗口
    win = None
    while time.monotonic() < deadline:
        win = find_launcher_window()
        if win:
            break
        time.sleep(1.5)
    if not win:
        log("等不到启动器窗口")
        return 3
    log(f"启动器窗口出现 hwnd={win[0]} rect=({win[1]},{win[2]},{win[3]}x{win[4]})")
    time.sleep(5)  # 等界面画完 / 更新检查

    clicked_at = 0
    while time.monotonic() < deadline:
        if game_window():
            log("游戏窗口已出现")
            return 0
        # 启动器可能还在加载：每 6 秒试一次点「开始游戏」
        if time.monotonic() - clicked_at > 6:
            win = find_launcher_window()
            if win:
                if find_and_click_start(win, debug_png=str(APP.parent / "logs" / "launcher_shot.png")):
                    clicked_at = time.monotonic()
                else:
                    clicked_at = time.monotonic()
        time.sleep(2)

    log("超时：没等到游戏窗口")
    return 4


if __name__ == "__main__":
    sys.exit(main())