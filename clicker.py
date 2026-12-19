"""Elevated click helper for SilverPalace. Listens on 127.0.0.1:47321 only.
Accepts one JSON per connection: {"op":"click","x":cx,"y":cy} (game client px),
{"op":"drag","x":..,"y":..,"x2":..,"y2":..}, {"op":"ping"}, {"op":"quit"}.
Optional "mode" on click/drag/move: "front" (default) brings the game forward and moves the real
mouse; "background" posts window messages and never brings the game forward (see bg_input).
Logs to clicker.log."""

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
        ImageDraw.Draw(im).rectangle((0, H - 45, 420, H), fill=(0, 0, 0))  # UID corner
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=1)
        return dict(ok=True, data=buf.getvalue())
    return dict(ok=bool(ok) and not blank, w=W, h=H, blank=blank)


WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x200, 0x201, 0x202, 0x1
WM_ACTIVATE, WM_SETFOCUS, WM_ACTIVATEAPP = 0x6, 0x7, 0x1C
u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]


def wait_idle(still=0.25, limit=5.0):
    """Background clicks borrow the real cursor: only once the user has not moved it (or held a
    button) for `still` seconds, so a hand on the mouse cannot drag it off the button mid-click."""
    end = time.monotonic() + limit
    last, since = pos(), time.monotonic()
    while time.monotonic() < end:
        time.sleep(0.03)
        p = pos()
        if p != last or any(u.GetAsyncKeyState(k) & 0x8000 for k in (0x01, 0x02, 0x04)):
            last, since = p, time.monotonic()
        elif time.monotonic() - since >= still:
            return True
    return False


def bg_input(op, cmd):
    """Background input: post mouse messages to the game window and never bring it forward (covered
    is fine, minimized is not). Posted messages alone only reach buttons that fire on press (the Q/E
    arrows): Unreal takes hover from the real cursor and ignores buttons that fire on release (挑战,
    返回, hand cards, 出牌) while it thinks it is inactive. So tell it it is active for the click and
    inactive again afterwards, and park the cursor on the target while the messages are processed
    (about 0.25 s), then put it back where the user had it."""
    h, box, _ = game()
    if (box["width"], box["height"]) != (1920, 1080):
        return dict(ok=False, err="invalid mode or game size")
    ends = [(cmd["x"], cmd["y"])] + ([(cmd["x2"], cmd["y2"])] if op == "drag" else [])
    if not all(0 <= x < 1920 and 0 <= y < 1080 for x, y in ends):
        return dict(ok=False, err="outside game")
    if not wait_idle():
        return dict(ok=False, err="鼠标正在使用，未点击")  # campaign retries this as transient
    old, n, moved = pos(), 0, False

    def at(x, y, wp=0, msg=WM_MOUSEMOVE):
        u.SetCursorPos(int(box["left"] + x), int(box["top"] + y))
        return u.PostMessageW(h, msg, wp, (int(y) << 16) | int(x))

    x, y = ends[0]
    for m, w in ((WM_ACTIVATEAPP, 1), (WM_ACTIVATE, 1), (WM_SETFOCUS, 0)):
        u.PostMessageW(h, m, w, 0)
    time.sleep(0.1)
    try:
        u.SetCursorPos(int(box["left"] + x), int(box["top"] + y))
        time.sleep(0.03)
        n += at(x, y)
        time.sleep(0.08)
        if op == "click":
            n += at(x, y, MK_LBUTTON, WM_LBUTTONDOWN)
            time.sleep(0.06)
            n += at(x, y, 0, WM_LBUTTONUP)
        elif op == "drag":
            ex, ey = ends[1]
            n += at(x, y, MK_LBUTTON, WM_LBUTTONDOWN)
            for k in range(1, 13):
                time.sleep(0.03)
                at(x + (ex - x) * k / 12, y + (ey - y) * k / 12, MK_LBUTTON)
            time.sleep(0.15)
            n += at(ex, ey, 0, WM_LBUTTONUP)
        time.sleep(0.03)
        last, q = ends[-1], pos()  # the user's hand pushed the cursor off: click may be lost
        moved = abs(q[0] - box["left"] - last[0]) > 3 or abs(q[1] - box["top"] - last[1]) > 3
    finally:
        u.SetCursorPos(*old)
        time.sleep(0.1)
        u.PostMessageW(h, WM_ACTIVATE, 0, 0)
        u.PostMessageW(h, WM_ACTIVATEAPP, 0, 0)
    want = {"click": 3, "drag": 3, "move": 1}[op]
    return dict(
        ok=n == want,
        sent=n,
        mode="background",
        **({"moved": True} if moved else {}),
        target=(box["left"] + x, box["top"] + y),
        **({} if n == want else {"err": "后台消息发送失败，未操作"}),
    )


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


threading.Thread(target=_giveback, daemon=True).start()


def handle(cmd):
    op = cmd.get("op")
    if op == "frame":
        return shot(capture.find_window())
    if op == "ping":
        h, box, fg = game()
        return dict(ok=True, fg=fg, box=box, pos=pos())
    if op == "quit":
        return dict(ok=True, quit=True)
    if cmd.get("mode") == "background" and op in ("click", "drag", "move"):
        return bg_input(op, cmd)
    h, box, fg = game()
    if not fg:
        remember()
    elif op in ("click", "drag", "move"):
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
    if op not in ("click", "move", "drag") or (box["width"], box["height"]) != (
        1920,
        1080,
    ):
        return dict(ok=False, err="invalid mode or game size")
    for suffix in (("", "2") if op == "drag" else ("",)):
        if not (0 <= cmd["x" + suffix] < 1920 and 0 <= cmd["y" + suffix] < 1080):
            return dict(ok=False, err="outside game")
    sx, sy = box["left"] + cmd["x"], box["top"] + cmd["y"]
    n = (
        move_to(sx, sy) or move_to(sx, sy) or move_to(sx, sy)
    )  # the user's hand may nudge the mouse: try 3 times
    if not n:
        return dict(
            ok=False, err="鼠标没移到目标位置，未点击", target=(sx, sy), pos=pos()
        )
    if op == "click":
        time.sleep(0.08)
        n += send(0x2)
        time.sleep(0.06)
        n += send(0x4)
    elif op == "drag":
        ex, ey = box["left"] + cmd["x2"], box["top"] + cmd["y2"]
        time.sleep(0.08)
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
    s.bind(("127.0.0.1", 47321))
    s.listen(1)
    try:
        if os.path.getsize(LOG) > 2_000_000:
            os.replace(LOG, LOG + ".old")
    except OSError:
        pass
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"start admin={ctypes.windll.shell32.IsUserAnAdmin()}\n")
        log.flush()
        while True:
            c, _ = s.accept()
            with c:
                c.settimeout(5)
                try:
                    r = handle(json.loads(c.recv(4096).decode()))
                except (Exception, SystemExit) as e:
                    r = dict(ok=False, err=str(e) if isinstance(e, SystemExit) else repr(e))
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
