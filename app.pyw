"""SilverPalace 自动助手 — one window for both activities.

竞秘 · 红藤秘弈 : runs campaign.py (auto progression through difficulties and characters)
咖啡工坊         : runs coffee/coffee.py elevated (日常营业 all stages, or 峰值营业 single run)
"""
import ctypes, json, os, re, socket, subprocess, sys, threading, time, tkinter as tk
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = Path(sys.executable).with_name('python.exe')
FROZEN = getattr(sys, 'frozen', False)  # running as SilverPalace.exe: one exe runs every part (see bottom)
CARD_LOG, COFFEE_DIR = ROOT / 'auto.log', (ROOT if FROZEN else ROOT / 'coffee')

def sub(mode):
    """Command line that runs one part: the exe with a mode word, or the plain script in development."""
    if FROZEN: return [sys.executable, mode]
    return [str(PY), '-I', '-X', 'utf8', str({'card': ROOT / 'campaign.py', 'clicker': ROOT / 'clicker.py'}[mode])]
COFFEE_LOG = COFFEE_DIR / 'coffee.log'
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
# own taskbar identity, so Windows shows our icon instead of grouping the window under Python's
ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('SilverPalace.AutoHelper')  # real pixels: sit beside the game, not on it

# ---------- palette ----------
BG, PANEL, CARD, LINE = '#14161c', '#1c1f27', '#242833', '#2f3442'
TEXT, MUTED, ACCENT = '#e8e6e3', '#8b90a0', '#c9a45c'          # gold accent, matches the game's UI
GREEN, RED, BLUE, AMBER = '#5fbf7f', '#e06c6c', '#6ea8e0', '#e0b85f'
FONT, MONO = 'Microsoft YaHei UI', 'Consolas'


# ---------- helpers ----------
def clicker_up():
    try: socket.create_connection(('127.0.0.1', 47321), timeout=0.5).close(); return True
    except OSError: return False

def game_found():
    u = ctypes.windll.user32
    return bool(u.FindWindowW(None, 'SilverPalace  ') or u.FindWindowW(None, 'SilverPalace'))

def find_card_proc():
    """campaign.py may have been started by the old panel: find it so we can show / stop it."""
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process | "
                              "Where-Object { $_.CommandLine -match 'campaign\\.py|\\s+card\\s*$' } | % ProcessId"],
                             capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=8)
        return [int(x) for x in out.stdout.split()]
    except Exception:
        return []

def tail(path, n):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - 40000))
            return f.read().decode('utf-8', 'replace').splitlines()[-n:]
    except OSError:
        return []


# ---------- widgets ----------
class Btn(tk.Label):
    """Flat rounded-feel button with hover; tk.Button can't be themed this cleanly on Windows."""
    def __init__(self, parent, text, cmd, kind='normal', **kw):
        colors = {'primary': (ACCENT, '#14161c', '#d8b673'), 'danger': ('#3a2326', RED, '#4a2a2e'),
                  'normal': (CARD, TEXT, LINE)}[kind]
        self.bg, self.fg, self.hover = colors; self.cmd = cmd; self.enabled = True
        super().__init__(parent, text=text, bg=self.bg, fg=self.fg, font=(FONT, 11, 'bold'), padx=16, pady=9,
                         cursor='hand2', **kw)
        self.bind('<Enter>', lambda e: self.enabled and self.config(bg=self.hover))
        self.bind('<Leave>', lambda e: self.config(bg=self.bg if self.enabled else PANEL))
        self.bind('<Button-1>', lambda e: self.enabled and self.cmd())

    def set(self, enabled):
        self.enabled = enabled
        self.config(bg=self.bg if enabled else PANEL, fg=self.fg if enabled else '#555a66',
                    cursor='hand2' if enabled else 'arrow')


class Pill(tk.Label):
    def __init__(self, parent):
        super().__init__(parent, font=(FONT, 9), padx=10, pady=3, bg=CARD)

    def show(self, ok, yes, no):
        self.config(text=('●  ' + yes) if ok else ('●  ' + no), fg=GREEN if ok else RED)


class Stat(tk.Frame):
    def __init__(self, parent, label):
        super().__init__(parent, bg=CARD, padx=14, pady=10)
        self.v = tk.Label(self, text='–', bg=CARD, fg=TEXT, font=(FONT, 17, 'bold'), anchor='w')
        self.v.pack(fill='x')
        tk.Label(self, text=label, bg=CARD, fg=MUTED, font=(FONT, 9), anchor='w').pack(fill='x')

    def set(self, v, color=TEXT): self.v.config(text=v, fg=color)


class LogView(tk.Text):
    RULES = [(r'胜利|通关|满星|已领取|领取', GREEN), (r'STOP|出错|异常|停止|卡住|失败', RED),
             (r'买入|补记', ACCENT), (r'商店', BLUE), (r'等一下|重试|重新', AMBER)]

    def __init__(self, parent):
        super().__init__(parent, bg='#101217', fg='#c8cad0', font=(MONO, 9), relief='flat', wrap='none',
                         padx=10, pady=8, highlightthickness=0, insertbackground=TEXT, state='disabled')
        for i, (_, c) in enumerate(self.RULES): self.tag_config(f't{i}', foreground=c)
        self.tag_config('time', foreground='#5c6170'); self.last = None

    def show(self, lines):
        if lines == self.last: return
        self.last = lines; self.config(state='normal'); self.delete('1.0', 'end')
        for ln in lines:
            ln = ln[:140]
            m = re.match(r'(\d\d:\d\d:\d\d )(.*)', ln)
            t, body = (m[1], m[2]) if m else ('', ln)
            tag = next((f't{i}' for i, (p, _) in enumerate(self.RULES) if re.search(p, body)), None)
            self.insert('end', t, 'time'); self.insert('end', body + '\n', tag)
        self.config(state='disabled'); self.see('end')


# ---------- pages ----------
class CardPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG); self.app = app; self.proc = None; self.ext = []
        top = tk.Frame(self, bg=BG); top.pack(fill='x', pady=(0, 12))
        self.state = tk.Label(top, text='', bg=BG, fg=MUTED, font=(FONT, 12, 'bold')); self.state.pack(side='left')
        bar = tk.Frame(self, bg=BG); bar.pack(fill='x', pady=(0, 14))
        self.b_start = Btn(bar, '▶  开始 / 继续', self.start, 'primary'); self.b_start.pack(side='left')
        self.b_stop = Btn(bar, '⏸  暂停', self.stop, 'danger'); self.b_stop.pack(side='left', padx=8)
        Btn(bar, '↻  重启', self.restart).pack(side='left')
        Btn(bar, '📄 日志', lambda: os.startfile(CARD_LOG)).pack(side='right')
        grid = tk.Frame(self, bg=BG); grid.pack(fill='x', pady=(0, 14))
        self.s_round, self.s_diff, self.s_win, self.s_loss = (Stat(grid, n) for n in ('当前回合', '今日通关难度', '今日胜利回合', '今日失败'))
        for i, s in enumerate((self.s_round, self.s_diff, self.s_win, self.s_loss)):
            s.grid(row=0, column=i, sticky='nsew', padx=(0 if i == 0 else 8, 0)); grid.columnconfigure(i, weight=1)
        tk.Label(self, text='运行时不要动鼠标；游戏可以被别的窗口挡住，但不能最小化。F8 随时停止。',
                 bg=BG, fg=MUTED, font=(FONT, 9), anchor='w').pack(fill='x', pady=(0, 6))
        self.log = LogView(self); self.log.pack(fill='both', expand=True)

    def running(self):
        return (self.proc is not None and self.proc.poll() is None) or bool(self.ext)

    def start(self):
        if self.running(): return
        if not clicker_up():
            if not self.app.start_clicker(): return
        self.proc = subprocess.Popen(sub('card'), cwd=str(ROOT),
                                     creationflags=subprocess.CREATE_NO_WINDOW,
                                     stdout=open(ROOT / 'pilot_run.txt', 'a', encoding='utf-8'), stderr=subprocess.STDOUT)

    def stop(self):
        if self.proc and self.proc.poll() is None: self.proc.kill(); self.proc.wait()
        for pid in self.ext:
            subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.proc = None; self.ext = []

    def restart(self):
        self.stop(); self.after(600, self.start)

    def refresh(self):
        run = self.running()
        self.state.config(text='●  运行中' if run else '●  已暂停', fg=GREEN if run else MUTED)
        self.b_start.set(not run); self.b_stop.set(run)
        lines = tail(CARD_LOG, 400); self.log.show(lines[-60:])
        today = [l for l in lines if l[:2].isdigit()]
        rnd = next((m[1] for l in reversed(today) if (m := re.search(r' (\d+/\d+) ', l))), '–')
        self.s_round.set(rnd); self.s_diff.set(str(sum('通关，点结算' in l for l in today)), ACCENT)
        self.s_win.set(str(sum('胜利' in l for l in today)), GREEN)
        losses = sum(('失败' in l and '次' in l) for l in today); self.s_loss.set(str(losses), RED if losses else TEXT)


class CoffeePage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG); self.app = app
        top = tk.Frame(self, bg=BG); top.pack(fill='x', pady=(0, 12))
        self.state = tk.Label(top, text='', bg=BG, fg=MUTED, font=(FONT, 12, 'bold')); self.state.pack(side='left')
        modes = tk.Frame(self, bg=BG); modes.pack(fill='x', pady=(0, 12)); self.mode = tk.StringVar(value='daily')
        for val, txt, sub in (('daily', '日常营业', '自动打所有未通关关卡并领奖'), ('peak', '峰值营业 · 单局', '只跑一局，结算请自己核对费用')):
            f = tk.Frame(modes, bg=CARD, padx=12, pady=8, cursor='hand2'); f.pack(side='left', padx=(0, 8), fill='x', expand=True)
            rb = tk.Radiobutton(f, text=txt, value=val, variable=self.mode, bg=CARD, fg=TEXT, selectcolor=PANEL,
                                activebackground=CARD, activeforeground=TEXT, font=(FONT, 11, 'bold'), anchor='w')
            rb.pack(fill='x'); tk.Label(f, text=sub, bg=CARD, fg=MUTED, font=(FONT, 9), anchor='w').pack(fill='x')
            f.bind('<Button-1>', lambda e, v=val: self.mode.set(v))
        bar = tk.Frame(self, bg=BG); bar.pack(fill='x', pady=(0, 14))
        self.b_start = Btn(bar, '▶  开始', self.start, 'primary'); self.b_start.pack(side='left')
        self.b_stop = Btn(bar, '■  停止', self.stop, 'danger'); self.b_stop.pack(side='left', padx=8)
        Btn(bar, '📄 日志', lambda: os.startfile(COFFEE_LOG) if COFFEE_LOG.exists() else None).pack(side='right')
        tk.Label(self, text='先在游戏里打开咖啡工坊对应页面再点开始。会弹一次管理员确认（UAC）。\n'
                            '运行时游戏必须在最前面、不要动鼠标；切出游戏或按 F8 会停。',
                 bg=BG, fg=MUTED, font=(FONT, 9), anchor='w', justify='left').pack(fill='x', pady=(0, 6))
        self.log = LogView(self); self.log.pack(fill='both', expand=True)

    def running(self): return (COFFEE_DIR / 'running.flag').exists()

    def start(self):
        if self.running(): return
        (COFFEE_DIR / 'stop.flag').unlink(missing_ok=True)
        if self.app.card.running():
            self.app.toast('竞秘脚本正在运行，先暂停它再开咖啡'); return
        peak = ' peak' if self.mode.get() == 'peak' else ''
        exe, args = (sys.executable, 'coffee' + peak) if FROZEN else (str(PY.with_name('pythonw.exe')), f'-B "{COFFEE_DIR / "coffee.py"}"' + peak)
        # the game runs elevated, so keyboard/mouse input must come from an elevated process
        ctypes.windll.shell32.ShellExecuteW(None, 'runas', exe, args, str(COFFEE_DIR), 1)  # 1, not minimized: see clicker.main

    def stop(self):
        (COFFEE_DIR / 'stop.flag').write_text('stop')

    def refresh(self):
        run = self.running()
        self.state.config(text='●  运行中' if run else '●  未运行', fg=GREEN if run else MUTED)
        self.b_start.set(not run); self.b_stop.set(run)
        self.log.show(tail(COFFEE_LOG, 60))


# ---------- app ----------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        ico = next((p for p in (ROOT / 'icon.ico', ROOT / 'icon_public.ico') if p.exists()), None)  # personal icon.ico wins, kept local
        if ico: self.iconbitmap(default=str(ico))
        self.title('SilverPalace 自动助手'); self.configure(bg=BG); self.geometry(self.place()); self.minsize(460, 420)
        try: ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.windll.user32.GetParent(self.winfo_id()), 20,
                                                         ctypes.byref(ctypes.c_int(1)), 4)  # dark title bar
        except Exception: pass
        head = tk.Frame(self, bg=PANEL, padx=20, pady=14); head.pack(fill='x')
        tk.Label(head, text='SilverPalace', bg=PANEL, fg=ACCENT, font=('Georgia', 18, 'bold italic')).pack(side='left')
        tk.Label(head, text='  自动助手', bg=PANEL, fg=TEXT, font=(FONT, 13)).pack(side='left', pady=(4, 0))
        pills = tk.Frame(head, bg=PANEL); pills.pack(side='right')
        self.p_game, self.p_click = Pill(pills), Pill(pills)
        self.p_game.pack(side='top', anchor='e', pady=(0, 4)); self.p_click.pack(side='top', anchor='e')
        self.p_click.bind('<Button-1>', lambda e: clicker_up() or self.start_clicker()); self.p_click.config(cursor='hand2')

        tabs = tk.Frame(self, bg=PANEL, padx=20); tabs.pack(fill='x')
        body = tk.Frame(self, bg=BG, padx=20, pady=18); body.pack(fill='both', expand=True)
        self.card, self.coffee = CardPage(body, self), CoffeePage(body, self)
        self.tabs = {}
        for key, txt, page in (('card', '🃏  竞秘 · 红藤秘弈', self.card), ('coffee', '☕  咖啡工坊', self.coffee)):
            t = tk.Label(tabs, text=txt, bg=PANEL, fg=MUTED, font=(FONT, 11, 'bold'), padx=4, pady=10, cursor='hand2')
            t.pack(side='left', padx=(0, 22)); t.bind('<Button-1>', lambda e, k=key: self.show(k))
            line = tk.Frame(tabs, bg=PANEL, height=3); line.place(in_=t, relx=0, rely=1, relwidth=1, y=-3)
            self.tabs[key] = (t, line, page)
        self.toast_lbl = tk.Label(self, text='', bg=AMBER, fg='#14161c', font=(FONT, 10, 'bold'), padx=12, pady=6)
        self.show('card'); self.protocol('WM_DELETE_WINDOW', self.close)
        threading.Thread(target=self.watch_ext, daemon=True).start(); self.tick()

    WIN_FILE = ROOT / 'window.txt'  # last size/position the user left the window at

    @staticmethod
    def _work_area():  # usable desktop (screen minus taskbar), real pixels
        r = wintypes.RECT(); ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom

    def place(self):
        """Fit any screen: reuse the last spot if it is still on screen, else sit right of the game when there is
        room, else at the right edge of the screen; never taller or wider than the usable desktop."""
        L, T, R, B = self._work_area()
        k = self.winfo_fpixels('1i') / 96  # display scaling (125 % -> 1.25); fonts already scale, the box needn't
        try:
            w, h, x, y = map(int, re.match(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', self.WIN_FILE.read_text()).groups())
            if x >= L - 8 and y >= T - 8 and x + w <= R + 8 and y + h <= B + 8:
                return f'{w}x{h}+{x}+{y}'
        except Exception: pass
        w = min(580, R - L - 16)
        h = min(900, B - T - int(50 * k))  # leave room for the title bar
        x = R - w - 16
        g = ctypes.windll.user32.FindWindowW(None, 'SilverPalace'); gr = wintypes.RECT()
        if g and ctypes.windll.user32.GetWindowRect(g, ctypes.byref(gr)) and gr.right + 8 + w <= R:
            x = gr.right + 8
        return f'{w}x{h}+{max(L, x)}+{T + 8}'

    def close(self):
        try:
            if self.state() == 'normal': self.WIN_FILE.write_text(self.geometry())
        except Exception: pass
        self.destroy()

    def show(self, key):
        for k, (t, line, page) in self.tabs.items():
            on = k == key; t.config(fg=TEXT if on else MUTED); line.config(bg=ACCENT if on else PANEL)
            page.pack(fill='both', expand=True) if on else page.pack_forget()

    def toast(self, msg):
        self.toast_lbl.config(text=msg); self.toast_lbl.place(relx=0.5, rely=0.97, anchor='s')
        self.after(3500, self.toast_lbl.place_forget)

    def start_clicker(self):
        exe, args = (sys.executable, 'clicker') if FROZEN else (str(PY.with_name('pythonw.exe')), f'-I "{ROOT / "clicker.py"}"')
        ctypes.windll.shell32.ShellExecuteW(None, 'runas', exe, args, str(ROOT), 1)  # admin for the elevated game; 1 = never minimize it
        self.toast('正在启动点击助手，UAC 请点「是」')
        for _ in range(40):
            self.update(); time.sleep(0.5)
            if clicker_up(): return True
        self.toast('点击助手没启动起来'); return False

    def watch_ext(self):
        while True:  # a campaign.py started elsewhere (old panel, a restart) still shows as running here
            own = self.card.proc.pid if self.card.proc and self.card.proc.poll() is None else None
            self.card.ext = [p for p in find_card_proc() if p != own]; time.sleep(4)

    def tick(self):
        self.p_game.show(game_found(), '游戏已找到', '没找到游戏窗口')
        self.p_click.show(clicker_up(), '点击助手已连接', '点击助手未启动（点此启动）')
        self.card.refresh(); self.coffee.refresh()
        self.after(1200, self.tick)


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == 'selftest':  # SilverPalace.exe selftest: check every part loads and OCR works, touch nothing
        out = []
        try:
            sys.path.insert(0, str(ROOT)); sys.path.insert(1, str(ROOT / 'coffee'))
            import campaign, clicker, pilot, coffee, look  # noqa: F401
            from PIL import Image, ImageDraw, ImageFont
            im = Image.new('RGB', (400, 120), 'white'); ImageDraw.Draw(im).text((20, 30), '竞秘成功 1234', fill='black', font=ImageFont.truetype('msyh.ttc', 40))
            p = os.path.join(os.environ.get('TEMP', '.'), 'sp_selftest.png'); im.save(p)
            out.append('ocr: ' + ' | '.join(l['t'] for l in look.ocr(p))); out.append('ok')
        except Exception:
            import traceback; out.append(traceback.format_exc())
        (Path(os.environ.get('TEMP', '.')) / 'sp_selftest.txt').write_text('\n'.join(out), encoding='utf-8'); sys.exit()
    if mode in ('card', 'coffee', 'clicker'):  # SilverPalace.exe <mode>: run one part without the window
        if sys.stdout is None: sys.stdout = sys.stderr = open(os.devnull, 'w', encoding='utf-8')
        sys.path.insert(0, str(ROOT)); sys.path.insert(1, str(ROOT / 'coffee'))
        if mode == 'card':
            import campaign; campaign.main()
        elif mode == 'clicker':
            import clicker; clicker.main()
        else:
            import runpy; sys.argv = [sys.argv[0]] + sys.argv[2:]; runpy.run_module('coffee', run_name='__main__')
    else:
        u = ctypes.windll.user32  # one window only: a second launch just brings the open one forward
        ctypes.windll.kernel32.CreateMutexW(None, False, 'SilverPalaceAutoHelper')
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            h = u.FindWindowW(None, 'SilverPalace 自动助手')
            if h: u.ShowWindow(h, 9); u.SetForegroundWindow(h)
            sys.exit()
        try:
            App().mainloop()
        except Exception:  # windowed exe has no console: leave the reason in a file
            import traceback; (Path(os.environ.get('TEMP', '.')) / 'sp_gui_error.txt').write_text(traceback.format_exc(), encoding='utf-8'); raise
