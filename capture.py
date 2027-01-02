"""Capture the SilverPalace window (client area) to a PNG. Read-only: never clicks or focuses."""
import ctypes, ctypes.wintypes as wt, sys, time
import mss, mss.tools
from PIL import Image

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
u = ctypes.windll.user32

def session_id():
    """当前进程所在的 Windows 会话号：主会话通常是 1，RDP 子会话是 3/9…"""
    try:
        k = ctypes.windll.kernel32
        sid = wt.DWORD(0)
        if k.ProcessIdToSessionId(k.GetCurrentProcessId(), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:
        pass
    return 1

def clicker_port():
    """点击助手端口按 Windows 会话分开：47400 + 会话号（主会话 1 → 47401，子会话 3 → 47403…）。
    不同会话的桌面互相看不到对方窗口，各用各的点击助手，主会话里残留的点击助手就不会被子会话脚本误连。"""
    sid = session_id()
    return 47400 + sid if 1 <= sid < 600 else 47401

def find_window(title='SilverPalace'):
    hits = []
    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        n = u.GetWindowTextLengthW(h)
        if n and u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
            if b.value.strip() == title:
                c = ctypes.create_unicode_buffer(64); u.GetClassNameW(h, c, 64)
                if c.value not in ('CabinetWClass', 'ExploreWClass'): hits.append(h)  # not an Explorer folder window
        return True
    u.EnumWindows(cb, 0)
    if not hits: raise SystemExit('找不到 SilverPalace 窗口')
    return hits[0]

def client_rect(h):
    r = wt.RECT(); u.GetClientRect(h, ctypes.byref(r))
    p = wt.POINT(0, 0); u.ClientToScreen(h, ctypes.byref(p))
    return dict(left=p.x, top=p.y, width=r.right, height=r.bottom)

def bg_shot(path):
    # Ask the elevated clicker for a PrintWindow capture: works while other windows cover the game.
    import json, os, socket
    try:
        s = socket.create_connection(('127.0.0.1', clicker_port()), timeout=5)
        with s, s.makefile('rb') as stream:
            s.sendall(json.dumps({'op':'frame'}).encode())
            data = stream.read(36_000_000)
        if not data.startswith(b'\x89PNG') or data[-8:-4] != b'IEND': return False
        with open(path,'wb') as out: out.write(data)
        return True
    except Exception:
        return False

SIZE = (1920, 1080)  # OCR, crops and strategy always use logical pixels
last_size = None


def supported(w, h):
    # Allow rounded 16:9 modes such as 1366x768.
    return w >= 1280 and h >= 720 and abs(9*w - 16*h) <= 0.005 * 16*h


def native_point(x, y, w, h):
    if not supported(w, h) or not (0 <= x < SIZE[0] and 0 <= y < SIZE[1]):
        raise ValueError("outside game or unsupported size")
    return min(w - 1, round(x*w/SIZE[0])), min(h - 1, round(y*h/SIZE[1]))


def normalize(im):
    if im.size == SIZE:
        return im
    if not supported(*im.size):
        raise ValueError("unsupported game size")
    import cv2, numpy as np
    method = cv2.INTER_AREA if im.width > SIZE[0] else cv2.INTER_CUBIC
    return Image.fromarray(cv2.resize(np.asarray(im.convert("RGB")), SIZE, interpolation=method))


SIZE_ERR = '分辨率异常'  # campaign.py stops at once on this prefix instead of retrying

def grab(path='shot.png', retries=3):
    """Capture the client area. The window can change size between the size check before a click and
    this capture (fullscreen switching, alt-tab), so check the client rect and the saved image both,
    wait and retry a few times, then stop with the size we saw."""
    global last_size
    for i in range(retries + 1):
        if i: time.sleep(.3)
        h = find_window()
        if u.IsIconic(h): raise SystemExit('游戏窗口被最小化了')
        box = client_rect(h); size = (box['width'], box['height'])
        if not supported(*size): continue
        if not bg_shot(path):
            with mss.mss() as s:
                img = s.grab(box)
                mss.tools.to_png(img.rgb, img.size, output=path)
        with Image.open(path) as im:
            if im.size != size:  # resize between checking the window and capture
                size = im.size
                continue
            if size != SIZE:
                frame = normalize(im)
        if size != SIZE:
            frame.save(path, format="PNG", compress_level=1)
        last_size = size
        return path, box
    raise SystemExit(f'{SIZE_ERR}：游戏画面是 {size[0]}×{size[1]}，需要 16:9 且至少 1280×720')

if __name__ == '__main__':
    print(grab(sys.argv[1] if len(sys.argv) > 1 else 'shot.png'))
