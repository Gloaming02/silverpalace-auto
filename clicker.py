"""Elevated click helper for SilverPalace. Listens on 127.0.0.1:(47400 + Windows session id) only
(main session -> 47401, RDP child session -> 47403 ...; a different desktop cannot see our windows).
Accepts one JSON per connection: {"op":"click","x":cx,"y":cy} (game client px),
{"op":"drag","x":..,"y":..,"x2":..,"y2":..}, {"op":"ping"}, {"op":"quit"}.
Acts only while the SilverPalace window is in the foreground. Logs to clicker.log."""

import ctypes, ctypes.wintypes as wt, json, os, socket, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import threading
import capture

u = ctypes.windll.user32
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clicker.log")


class MI(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("d", wt.DWORD),
        ("f", wt.DWORD),
        ("t", wt.DWORD),
        ("e", ctypes.c_size_t),
    ]


class IN(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("mi", MI), ("pad", ctypes.c_byte * 8)]


def send(flags, dx=0, dy=0):  # same approach as the proven coffee.py
    u.mouse_event(flags, 0, 0, 0, 0)
    return 1


def pos():
    p = wt.POINT()
    u.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move_to(x, y):
    u.SetCursorPos(int(round(x)), int(round(y)))
    time.sleep(0.065)
    q = pos()
    return int(abs(q[0] - round(x)) <= 5 and abs(q[1] - round(y)) <= 5)


def game():
    h = capture.find_window()
    fg = u.GetForegroundWindow() == h
    return h, capture.client_rect(h), fg


def shot(h):
    """Background capture: PrintWindow with full-content rendering works while the game is covered."""
    from PIL import Image

    g = ctypes.windll.gdi32
    r = wt.RECT()
    u.GetClientRect(h, ctypes.byref(r))
    W, H = r.right, r.bottom
    hdc = u.GetDC(h)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, W, H)
    g.SelectObject(mdc, bmp)
    ok = u.PrintWindow(h, mdc, 3)

    class BIH(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", ctypes.c_long),
            ("biHeight", ctypes.c_long),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("a", ctypes.c_long),
            ("b", ctypes.c_long),
            ("c", wt.DWORD),
            ("d", wt.DWORD),
        ]

    bi = BIH(ctypes.sizeof(BIH), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(W * H * 4)
    g.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(h, hdc)
    im = Image.frombuffer("RGB", (W, H), buf, "raw", "BGRX", 0, 1)
    blank = im.getextrema() == ((0, 0), (0, 0), (0, 0))
    if ok and not blank:
        import io

        from PIL import ImageDraw

        im = im.copy()
        ImageDraw.Draw(im).rectangle((0, H - (H+23)//24, (W*7+31)//32, H), fill=(0, 0, 0))  # UID corner
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=1)
        return dict(ok=True, data=buf.getvalue())
    return dict(ok=bool(ok) and not blank, w=W, h=H, blank=blank)


_saved = {"hwnd": None, "pos": None, "t": 0.0}


def remember():
    """Called when we must steal focus: keep the user's window and cursor to give back later."""
    if _saved["hwnd"] is None:
        fg = u.GetForegroundWindow()
        t = ctypes.create_unicode_buffer(200)
        u.GetWindowTextW(fg, t, 200)
        if (
            t.value != "SilverPalace 自动助手"
        ):  # the user just pressed Start in our window: don't bounce back to it
            _saved["hwnd"] = fg
            _saved["pos"] = pos()
    touch()


def touch():
    _saved["t"] = time.time()


def _giveback():
    while True:
        time.sleep(0.3)
        if (
            _saved["hwnd"] and time.time() - _saved["t"] > 8
        ):  # only after a real pause, not between every move
            hw, p = _saved["hwnd"], _saved["pos"]
            _saved["hwnd"] = None
            try:
                u.SetCursorPos(*p)
                u.keybd_event(0x12, 0, 0, 0)
                u.SetForegroundWindow(hw)
                u.keybd_event(0x12, 0, 2, 0)
            except Exception:
                pass


def vk_of(k):
    """键盘按键名 -> 虚拟键码（给导航用：Tab 开功能轮盘、Esc 返回等）"""
    if isinstance(k, int):
        return k
    return {
        "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "enter": 0x0D, "return": 0x0D, "space": 0x20,
        "back": 0x08, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
        "alt": 0x12, "shift": 0x10, "ctrl": 0x11,
    }.get(str(k).lower().strip()) or (ord(k.upper()) if isinstance(k, str) and len(k) == 1 and k.isalnum() else 0)


def handle(cmd):
    op = cmd.get("op")
    if op == "frame":
        return shot(capture.find_window())
    if op == "ping":
        h, box, fg = game()
        return dict(ok=True, fg=fg, box=box, pos=pos(), sid=capture.session_id())
    if op == "quit":
        return dict(ok=True, quit=True)
    h, box, fg = game()
    if not fg:
        remember()
    elif op in ("click", "drag", "move", "key"):
        touch()
    if not fg:  # bring the game forward (Alt tap lets SetForegroundWindow succeed)
        for _ in range(
            3
        ):  # Windows may refuse SetForegroundWindow: attach to the foreground thread and retry
            fgw = u.GetForegroundWindow()
            a = u.GetWindowThreadProcessId(fgw, None)
            b = ctypes.windll.kernel32.GetCurrentThreadId()
            u.AttachThreadInput(b, a, True)
            u.keybd_event(0x12, 0, 0, 0)
            if u.IsIconic(h):
                u.ShowWindow(
                    h, 9
                )  # only touch the game's show state when it really is minimized
            u.BringWindowToTop(h)
            u.SetForegroundWindow(h)
            u.keybd_event(0x12, 0, 2, 0)
            u.AttachThreadInput(b, a, False)
            time.sleep(0.3)
            h, box, fg = game()
            if fg:
                break
        if not fg:
            return dict(ok=False, err="游戏不在前台，切换失败，未操作")
    if op == "focus":
        return dict(ok=True, fg=True)
    if op == "key":
        # {"op":"key","key":"tab"} 或 {"op":"key","keys":["alt","f"]}
        names = cmd.get("keys") or [cmd.get("key")]
        vks = [vk_of(k) for k in names]
        if not all(vks):
            return dict(ok=False, err="unknown key")
        for v in vks:
            u.keybd_event(v, 0, 0, 0)
            time.sleep(0.05)
        time.sleep(float(cmd.get("hold", 0.08)))
        for v in reversed(vks):
            u.keybd_event(v, 0, 2, 2)
            time.sleep(0.03)
        return dict(ok=True, key=vks, fg=True)
    if op in ("keydown", "keyup"):
        # 长按类菜单用：先 keydown，截图/悬停后再 keyup（分开两个连接）
        names = cmd.get("keys") or [cmd.get("key")]
        vks = [vk_of(k) for k in names]
        if not all(vks):
            return dict(ok=False, err="unknown key")
        flag = 0 if op == "keydown" else 2
        for v in vks:
            u.keybd_event(v, 0, flag, 0)
            time.sleep(0.04)
        return dict(ok=True, key=vks, fg=True)
    size = box["width"], box["height"]
    if op not in ("click", "move", "drag") or tuple(cmd.get("size", capture.SIZE)) != size or not capture.supported(*size):
        return dict(ok=False, err="invalid mode or game size")
    for suffix in (("", "2") if op == "drag" else ("",)):
        x, y = "x" + suffix, "y" + suffix
        cmd[x], cmd[y] = capture.native_point(cmd[x], cmd[y], *size)
    sx, sy = box["left"] + cmd["x"], box["top"] + cmd["y"]
    n = (
        move_to(sx, sy) or move_to(sx, sy) or move_to(sx, sy)
    )  # the user's hand may nudge the mouse: try 3 times
    if not n:
        return dict(
            ok=False, err="鼠标没移到目标位置，未点击", target=(sx, sy), pos=pos()
        )
    if op in ("click", "drag"):
        time.sleep(0.08)
        if game() != (h, box, True):
            return dict(ok=False, err="窗口位置、尺寸或焦点改变，未点击")
    if op == "click":
        n += send(0x2)
        time.sleep(0.06)
        n += send(0x4)
    elif op == "drag":
        ex, ey = box["left"] + cmd["x2"], box["top"] + cmd["y2"]
        n += send(0x2)
        for k in range(1, 13):
            time.sleep(0.03)
            move_to(sx + (ex - sx) * k / 12, sy + (ey - sy) * k / 12)
        time.sleep(0.15)
        n += send(0x4)
    elif op != "move":
        return dict(ok=False, err="unknown op")
    return dict(ok=n > 0, sent=n, target=(sx, sy), pos=pos())


def main():
    # 每个 Windows 会话只跑一个点击助手（本会话已有就不重复起，免得抢端口）
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, r"Local\SilverPalaceClicker")
    if not mutex or kernel.GetLastError() == 183:
        return
    threading.Thread(target=_giveback, daemon=True).start()
    # Windows replaces a process's FIRST ShowWindow call with the show mode it was started with.
    # Started minimized, that first call would minimize the GAME, so spend it on a throwaway window.
    dummy = u.CreateWindowExW(
        0, "STATIC", "sp-clicker", 0, 0, 0, 0, 0, None, None, None, None
    )
    if dummy:
        u.ShowWindow(dummy, 0)
        u.DestroyWindow(dummy)
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    port = capture.clicker_port()  # 按 Windows 会话分开：主会话 47401，子会话 47403…
    s.bind(("127.0.0.1", port))
    s.listen(1)
    try:
        if os.path.getsize(LOG) > 2_000_000:
            os.replace(LOG, LOG + ".old")
    except OSError:
        pass
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"start admin={ctypes.windll.shell32.IsUserAnAdmin()} sid={capture.session_id()} port={port}\n")
        log.flush()
        while True:
            c, _ = s.accept()
            with c:
                c.settimeout(5)
                try:
                    r = handle(json.loads(c.recv(4096).decode()))
                except (Exception, SystemExit) as e:
                    r = dict(ok=False, err=str(e) if isinstance(e, SystemExit) else repr(e), sid=capture.session_id())
                data = r.pop("data", None)
                if not (r.get("ok") and ("fg" in r or data)):  # skip successful ping/frame
                    log.write(json.dumps(r, ensure_ascii=False) + "\n")
                    log.flush()
                try:
                    c.sendall(data or json.dumps(r, ensure_ascii=False).encode())
                except OSError:
                    continue
                if r.get("quit"):
                    break


if __name__ == "__main__":
    main()
