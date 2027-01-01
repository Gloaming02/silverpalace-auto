"""Send a command to the elevated clicker. Usage: act.py ping | click X Y | drag X Y X2 Y2 | move X Y | quit [--input=background]
X/Y are game client pixels (as printed by look.py in c(...))."""
import hashlib, json, select, socket, sys, time
from pathlib import Path

def front():
    import ctypes, time; u = ctypes.windll.user32  # clicks are lost when another window covers the game
    h = u.FindWindowW(None, 'SilverPalace  ') or u.FindWindowW(None, 'SilverPalace')
    if h and u.GetForegroundWindow() != h:
        u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0); u.SetForegroundWindow(h); time.sleep(0.3)

MODE = 'front'
INPUT_OPS = ('click', 'drag', 'move')
BG_TIMEOUT = 8.0
STOP_FILE = Path(__file__).resolve().with_name('card.stop')


def _scope(stop_file):
    return hashlib.sha256(str(stop_file).casefold().encode()).hexdigest()


def ready_message(stop_file):
    return json.dumps({'background': 4, 'scope': _scope(stop_file)}).encode() + b'\n'


# The helper can outlive the GUI. Both must watch the same stop file.
BG_HELLO = {'op': 'ping', 'prepare': 'background', 'scope': _scope(STOP_FILE)}
BG_READY = ready_message(STOP_FILE)


class BackgroundInputError(SystemExit):
    """Stop the campaign without replaying a possibly completed action."""


def check_stop():
    import ctypes
    if STOP_FILE.exists() or ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8001:
        raise SystemExit('F8')


def _game_foreground(hwnd):
    import ctypes
    return ctypes.windll.user32.GetForegroundWindow() == hwnd


def _wait_ready(s, cmd, deadline):
    ready = b''
    while ready != BG_READY:
        if select.select([s], [], [], 0.03)[0]:
            part = s.recv(4096)
            ready += part
            if not part or not BG_READY.startswith(ready):
                raise BackgroundInputError('点击助手版本或运行目录不符，请退出旧助手后重启')
        check_stop()
        if time.monotonic() >= deadline:
            raise BackgroundInputError('后台请求已过期，未发送操作')
        if 'game_foreground' in cmd and _game_foreground(cmd['hwnd']) != cmd['game_foreground']:
            raise BackgroundInputError('游戏窗口焦点已改变，未发送操作')


def background_request(cmd):
    # Older helpers ignore "mode". Send only a ping until this connection is confirmed.
    deadline = time.monotonic() + BG_TIMEOUT
    sending_input = False
    try:
        if cmd['op'] in INPUT_OPS:
            cmd = dict(cmd, deadline=deadline, game_foreground=_game_foreground(cmd['hwnd']))
        with socket.create_connection(('127.0.0.1', 47321), timeout=10) as s, s.makefile('rb') as stream:
            s.sendall(json.dumps(BG_HELLO).encode())
            _wait_ready(s, cmd, deadline)
            sending_input = cmd['op'] in INPUT_OPS
            s.sendall(json.dumps(cmd).encode() + b'\n')
            r = json.loads(stream.readline(65536))
            if not isinstance(r, dict) or r.get('mode') != 'background' or type(r.get('ok')) is not bool:
                raise ValueError('invalid background reply')
    except (Exception, KeyboardInterrupt) as e:
        if sending_input:
            raise BackgroundInputError('后台点击通信中断，操作结果不确定，请核对游戏画面') from e
        raise BackgroundInputError('后台点击助手未就绪，未发送操作') from e
    if r.get('uncertain'):
        raise BackgroundInputError('后台操作结果不确定，请核对游戏画面：' + str(r.get('err')))
    if not r['ok']:
        if r.get('err') == 'F8':
            raise SystemExit('F8')
        raise BackgroundInputError(r.get('err', '后台点击失败'))
    if cmd['op'] == 'start' and r.get('sent') != 0:
        raise BackgroundInputError('后台点击助手初始化确认失败')
    return r


def act(op, *a):
    cmd = {'op': op}
    if op in ('click','drag','move'):
        import ctypes
        if Path(__file__).with_name("card.stop").exists() or ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8001: raise SystemExit('F8')
        import capture
        h=capture.find_window()
        box = capture.client_rect(h)
        size = box['width'], box['height']
        if capture.u.IsIconic(h) or not capture.supported(*size) or capture.last_size not in (None, size):
            raise SystemExit(capture.SIZE_ERR + '：游戏最小化或尺寸改变')
        cmd['size'] = size
    if len(a) >= 2: cmd.update(x=int(a[0]), y=int(a[1]))
    if len(a) >= 4: cmd.update(x2=int(a[2]), y2=int(a[3]))
    if MODE == 'background':
        if op in INPUT_OPS:
            return background_request(dict(cmd, mode=MODE, hwnd=h))
        if op not in ('ping', 'frame', 'quit'):
            raise BackgroundInputError('不支持此后台操作')
    s = socket.create_connection(('127.0.0.1', 47321), timeout=10)
    s.sendall(json.dumps(cmd).encode())
    r = json.loads(s.recv(65536).decode()); s.close()
    if not r.get('ok'): raise SystemExit(str(r))
    return r

def mode_arg(argv, default='front'):
    """--input=front|background from a command line; anything else keeps the default."""
    v = next((a.split('=', 1)[1] for a in argv if a.startswith('--input=')), default)
    return v if v in ('front', 'background') else default

if __name__ == '__main__':
    MODE = mode_arg(sys.argv)
    print(json.dumps(act(*[a for a in sys.argv[1:] if not a.startswith('--input=')]), ensure_ascii=False))
