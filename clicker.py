"""Elevated click helper for SilverPalace. Listens on 127.0.0.1:47321 only.
One JSON command per connection. Examples include {"op":"click","x":cx,"y":cy} (game client px),
{"op":"drag","x":..,"y":..,"x2":..,"y2":..}, {"op":"ping"}, {"op":"quit"}.
Default input brings the game forward. Background clients first exchange BG_HELLO / BG_READY
on the same socket, then request click/drag/move with mode=background. This mode briefly moves
the real cursor and posts messages to the game without pulling it to the foreground.
Logs to clicker.log."""

import ctypes, ctypes.wintypes as wt, json, os, select, socket, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import threading
import capture
from act import BG_HELLO, BG_READY, BG_TIMEOUT, INPUT_OPS, check_stop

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


WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x200, 0x201, 0x202, 1
WM_ACTIVATE, WM_SETFOCUS, WM_KILLFOCUS, WM_ACTIVATEAPP = 6, 7, 8, 0x1C
u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]


def bg_pos():
    p = wt.POINT()
    if not u.GetCursorPos(ctypes.byref(p)):
        raise ctypes.WinError()
    return p.x, p.y


def check_window(window):
    if game() != window or u.IsIconic(window[0]):
        raise RuntimeError("游戏窗口、位置、尺寸或焦点已改变")


def buttons_down():
    # The low bit can report a tap that ended between polls.
    return any(u.GetAsyncKeyState(k) & 0x8001 for k in (1, 2, 4, 5, 6))


def wait_idle(still=0.25, limit=5.0, check=check_stop, window=None):
    """Return the last idle position so movement after the wait is detectable."""
    last = None
    since = time.monotonic()
    end = since + limit
    while True:
        if window is not None:
            check_window(window)
        check()
        pressed = buttons_down()
        if pressed and window is not None and window[2]:
            raise RuntimeError("等待期间游戏在前台，检测到鼠标按键，已取消操作")
        p = bg_pos()
        now = time.monotonic()
        if now >= end:
            return None
        if p != last or pressed:
            last, since = p, now
        elif now - since >= still:
            return last
        time.sleep(min(0.03, end - now))


class _MouseBusy(Exception):
    pass


class _Gesture:
    """One background gesture. Once the user takes over, never move the cursor again."""

    def __init__(self, window, old, check):
        self.h, self.box, self.fg = window
        self.check = check
        self.old = self.expected = old
        self.moved = self.pressed = False
        self.sent = 0
        self.undo = []

    def taken(self):
        if not self.moved:
            self.moved = bg_pos() != self.expected or buttons_down()
        return self.moved

    def guard(self):
        check_window((self.h, self.box, self.fg))
        self.check()
        if self.taken():
            raise _MouseBusy

    def pause(self, seconds):
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            time.sleep(min(0.015, remaining))
            self.check()
            if self.taken():
                raise _MouseBusy
        self.guard()

    def move(self, point, held=False):
        x, y = point
        target = self.box["left"] + x, self.box["top"] + y
        if self.expected != target:
            if not u.SetCursorPos(*target):
                raise RuntimeError("无法移动光标")
            self.expected = target
        if held:
            self.guard()
        else:
            self.pause(0.03)
        self.post(WM_MOUSEMOVE, point, MK_LBUTTON if held else 0)

    def post(self, msg, point, flags=0):
        x, y = point
        if not u.PostMessageW(self.h, msg, flags, (y << 16) | x):
            raise RuntimeError(f"后台消息发送失败 0x{msg:04x}")
        self.sent += 1

    def run(self, op, start, end):
        self.guard()  # wait_idle may have taken five seconds
        if not self.fg:
            for msg, wp, undo in ((WM_ACTIVATEAPP, 1, WM_ACTIVATEAPP),
                                  (WM_ACTIVATE, 1, WM_ACTIVATE), (WM_SETFOCUS, 0, WM_KILLFOCUS)):
                if not u.PostMessageW(self.h, msg, wp, 0):
                    raise RuntimeError("后台激活消息发送失败")
                self.undo.append(undo)
            self.pause(0.1)
        self.move(start)
        self.pause(0.08)
        if op == "move":
            return
        self.post(WM_LBUTTONDOWN, start, MK_LBUTTON)
        self.pressed = True
        last = start
        try:
            if op == "click":
                self.pause(0.06)
            else:
                for k in range(1, 13):
                    self.pause(0.03)
                    point = tuple(round(a + (b - a) * k / 12) for a, b in zip(start, end))
                    self.move(point, held=True)
                    last = point
                self.pause(0.15)
        finally:
            # Pair a delivered DOWN even on F8 or a failed drag. Never finish a
            # cancelled drag at a new destination or send UP to a replacement window.
            if game()[0] != self.h:
                raise RuntimeError("按下后游戏窗口已更换")
            self.post(WM_LBUTTONUP, last)
        time.sleep(0.03)

    def restore(self):
        try:
            if not self.taken() and self.expected != self.old:
                if not u.SetCursorPos(*self.old):
                    raise RuntimeError("无法还原光标")
        finally:
            if self.undo:
                time.sleep(0.1)
                # Only undo notifications we actually sent. The user may have
                # switched to the game while the gesture was in progress.
                failed = False
                for msg in reversed(self.undo):
                    h, _, fg = game()
                    if h != self.h or fg:
                        break
                    if not u.PostMessageW(h, msg, 0, 0):
                        failed = True
                if failed:
                    raise RuntimeError("后台激活状态还原失败")


def bg_input(op, cmd, peer=None):
    result = dict(ok=False, mode="background", sent=0)
    gesture = None
    # Both endpoints run on this computer and share the monotonic clock.
    limit = time.monotonic() + BG_TIMEOUT
    deadline = cmd.get("deadline", limit)
    if type(deadline) not in (int, float) or not 0 < deadline < float("inf"):
        return dict(result, err="后台请求已过期或时限无效")
    deadline = min(deadline, limit)

    def check():
        check_stop()
        # No more bytes are expected after the request. A readable socket
        # means the client disconnected or violated the one-action protocol.
        if time.monotonic() >= deadline or (peer is not None and select.select([peer], [], [], 0)[0]):
            raise RuntimeError("后台请求已过期或连接已断开")

    try:
        check()
        window = game()
        h, box, fg = window
        if cmd.get("game_foreground", fg) is not fg:
            raise RuntimeError("游戏窗口焦点已改变，已取消操作")
        size = box["width"], box["height"]
        if (h != cmd.get("hwnd") or u.IsIconic(h) or not capture.supported(*size)
                or tuple(cmd.get("size", ())) != size):
            raise RuntimeError("游戏窗口已更换、最小化或尺寸改变")
        start = capture.native_point(cmd["x"], cmd["y"], *size)
        end = capture.native_point(cmd["x2"], cmd["y2"], *size) if op == "drag" else start
        old = wait_idle(check=check, window=window)
        if old is None:
            raise RuntimeError("等待鼠标空闲超时，已取消操作")
        gesture = _Gesture(window, old, check)
        try:
            gesture.run(op, start, end)
        finally:
            gesture.restore()
        result["ok"] = True
    except _MouseBusy:
        if gesture and gesture.pressed:
            result["err"] = "按下后鼠标被接管"
        else:
            result["err"] = "鼠标被接管，已取消操作"
    except (Exception, SystemExit) as e:
        result["err"] = str(e)
    if gesture:
        result.update(sent=gesture.sent, moved=gesture.moved)
        if gesture.pressed and not result["ok"]:
            result["uncertain"] = True
    return result


_saved = {"hwnd": None, "pos": None, "t": 0.0}
_giveback_lock = threading.Lock()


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
        with _giveback_lock:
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


def _disarm_giveback():
    # A recent foreground run may still have a delayed focus/cursor restore.
    with _giveback_lock:
        _saved["hwnd"] = None


def handle(cmd, peer=None):
    op = cmd.get("op")
    if op == "frame":
        return shot(capture.find_window())
    if op == "ping":
        h, box, fg = game()
        return dict(ok=True, fg=fg, box=box, pos=pos())
    if op == "quit":
        return dict(ok=True, quit=True)
    if cmd.get("mode") == "background" and op in INPUT_OPS:
        _disarm_giveback()
        return bg_input(op, cmd, peer)
    if cmd.get("mode", "front") != "front":
        return dict(ok=False, err="invalid input mode")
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


def request(c):
    cmd = json.loads(c.recv(4096).decode())
    if cmd == BG_HELLO:
        _disarm_giveback()
        c.sendall(BG_READY)
        with c.makefile("rb") as stream:
            line = stream.readline(4096)
        if not line:  # The caller stopped or rejected this helper.
            return dict(ok=False, err="后台输入请求已取消")
        cmd = json.loads(line)
        if cmd == {"op": "start", "mode": "background"}:
            return dict(ok=True, mode="background", sent=0)
        if cmd.get("mode") != "background" or cmd.get("op") not in INPUT_OPS:
            return dict(ok=False, err="invalid background operation")
        if "deadline" not in cmd:
            return dict(ok=False, mode="background", sent=0, err="后台请求缺少时限")
        if type(cmd.get("game_foreground")) is not bool:
            return dict(ok=False, mode="background", sent=0, err="后台请求缺少有效的游戏焦点状态")
        return handle(cmd, c)
    if cmd.get("mode") == "background":
        # An older campaign would retry even a result marked uncertain.
        return dict(ok=False, err="后台点击需要配套的新版主程序")
    return handle(cmd)


def main():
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
                    r = request(c)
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
