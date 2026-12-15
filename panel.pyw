"""竞秘自动 control panel: start / pause / restart the auto-progression script, live log tail."""
import os, subprocess, sys, socket, time, tkinter as tk
from pathlib import Path
root = Path(__file__).resolve().parent; sys.path.insert(0, str(root))
LOG = root / 'auto.log'
PY = Path(sys.executable).with_name('python.exe')
proc = None

def clicker_up():
    try: socket.create_connection(('127.0.0.1', 47321), timeout=1).close(); return True
    except OSError: return False

def front_game():
    try:
        import act; act.front()
    except Exception: pass

def start():
    global proc
    if proc and proc.poll() is None: return
    if not clicker_up():
        subprocess.Popen(['powershell', '-ExecutionPolicy', 'Bypass', '-File', str(root / 'start_clicker.ps1')])
        status.set('等待点击助手启动（UAC 请点“是”）…')
        for _ in range(30):
            app.update(); time.sleep(1)
            if clicker_up(): break
        else: status.set('点击助手没起来'); return
    front_game(); time.sleep(0.5)
    proc = subprocess.Popen([str(PY), '-I', '-X', 'utf8', str(root / 'campaign.py')], cwd=str(root),
                            creationflags=subprocess.CREATE_NO_WINDOW,
                            stdout=open(root / 'pilot_run.txt', 'a', encoding='utf-8'), stderr=subprocess.STDOUT)

def pause():
    global proc
    if proc and proc.poll() is None: proc.kill(); proc.wait()
    proc = None

def restart():
    pause(); time.sleep(0.5); start()

def tick():
    running = proc is not None and proc.poll() is None
    status.set(('▶ 运行中' if running else '⏸ 已暂停') + '   （F8 也可以停）')
    btn_start.config(state='disabled' if running else 'normal')
    btn_pause.config(state='normal' if running else 'disabled')
    try:
        lines = LOG.read_text(encoding='utf-8', errors='replace').splitlines()[-14:]
        logbox.config(state='normal'); logbox.delete('1.0', 'end')
        logbox.insert('end', '\n'.join(l[:110] for l in lines)); logbox.config(state='disabled')
    except OSError: pass
    app.after(1500, tick)

import ctypes; ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels, so the panel never overlaps the game
app = tk.Tk(); app.title('竞秘自动'); app.geometry('590x760+1962+40')  # right of the game client (ends at x=1944)
status = tk.StringVar()
bar = tk.Frame(app); bar.pack(fill='x', padx=8, pady=6)
font = ('Microsoft YaHei UI', 11)
btn_start = tk.Button(bar, text='▶ 开始 / 继续', font=font, width=12, command=start); btn_start.pack(side='left', padx=4)
btn_pause = tk.Button(bar, text='⏸ 暂停', font=font, width=10, command=pause); btn_pause.pack(side='left', padx=4)
tk.Button(bar, text='↻ 重启脚本', font=font, width=10, command=restart).pack(side='left', padx=4)
tk.Button(bar, text='📄 打开日志', font=font, width=10, command=lambda: os.startfile(LOG)).pack(side='left', padx=4)
tk.Label(app, textvariable=status, font=font, anchor='w').pack(fill='x', padx=12)
tk.Label(app, text='提示：运行时别动鼠标、别把别的窗口放到游戏前面；点了这个面板后脚本会自动把游戏切回最前。',
         font=('Microsoft YaHei UI', 9), fg='#666', anchor='w', wraplength=570, justify='left').pack(fill='x', padx=12)
logbox = tk.Text(app, font=('Consolas', 9), height=30, state='disabled', bg='#111', fg='#ddd'); logbox.pack(fill='both', expand=True, padx=8, pady=6)
app.protocol('WM_DELETE_WINDOW', lambda: (pause(), app.destroy()))
tick(); start(); app.mainloop()
