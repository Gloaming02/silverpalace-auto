"""Single-file launcher: SilverPalace.exe = this (PyInstaller onefile) + the release zip appended to its end.
First run unpacks the program to %LOCALAPPDATA%\\SilverPalace\\<version>; later runs start it straight away,
so logs, progress and settings persist (a plain onefile build would lose them in a fresh temp dir every run)."""
import ctypes, os, shutil, subprocess, sys, zipfile
from pathlib import Path

VER = '1.0.5'
home = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'SilverPalace'
base = home / VER
exe = base / 'SilverPalace' / 'SilverPalace.exe'


def box(text, flags=0x40):
    ctypes.windll.user32.MessageBoxW(None, text, 'SilverPalace 鑷姩鍔╂墜', flags)


def unpack():
    tmp = home / (VER + '.part')
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(sys.executable) as z:  # the zip sits at the end of this exe
        z.extractall(tmp)
    shutil.rmtree(base, ignore_errors=True)
    tmp.rename(base)


try:
    if not exe.exists():
        unpack()
    subprocess.Popen([str(exe)] + sys.argv[1:], cwd=str(exe.parent))
except Exception as e:
    box(f'鍚姩澶辫触锛歿e}\n\n璇锋鏌?{base} 鐨勫啓鍏ユ潈闄愩€?, 0x10)
