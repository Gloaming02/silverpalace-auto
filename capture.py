"""Capture the SilverPalace window (client area) to a PNG. Read-only: never clicks or focuses."""
import ctypes, ctypes.wintypes as wt, sys
import mss, mss.tools

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
u = ctypes.windll.user32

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
        s = socket.create_connection(('127.0.0.1', 47321), timeout=5)
        with s, s.makefile('rb') as stream:
            s.sendall(json.dumps({'op':'frame'}).encode())
            data = stream.read(12000000)
        if not data.startswith(b'\x89PNG') or data[-8:-4] != b'IEND': return False
        with open(path,'wb') as out: out.write(data)
        return True
    except Exception:
        return False

def grab(path='shot.png'):
    h = find_window()
    if u.IsIconic(h): raise SystemExit('游戏窗口被最小化了')
    box = client_rect(h)
    if bg_shot(path): return path, box
    with mss.mss() as s:
        img = s.grab(box)
        mss.tools.to_png(img.rgb, img.size, output=path)
    return path, box

if __name__ == '__main__':
    print(grab(sys.argv[1] if len(sys.argv) > 1 else 'shot.png'))
