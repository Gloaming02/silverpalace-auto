"""One-click runner: starts the admin clicker if needed (UAC prompt), then plays 竞秘 until stopped (F8).
Keeps going through difficulties: settles each clear, skips rewards if 空闲行程 is short, starts the newest level."""
import os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE); sys.path.insert(0, HERE)
from act import act

def clicker_up():
    try: return act('ping').get('ok')
    except Exception: return False

if not clicker_up():
    print('启动点击助手（请在 UAC 弹窗点“是”）...')
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(HERE, 'start_clicker.ps1')])
    for _ in range(30):
        time.sleep(1)
        if clicker_up(): break
    else:
        input('点击助手没起来。确认游戏已打开、UAC 点了“是”，按回车退出'); sys.exit(1)
print('开始自动竞秘。按 F8 停止。日志: auto.log')
sys.exit(subprocess.call([sys.executable, '-I', '-X', 'utf8', os.path.join(HERE, 'campaign.py')]))
