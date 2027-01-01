"""_coffee_probe.py — 调试用：在子会话里看 coffee.py 怎么认当前画面
输出 match 模板分数 + levels(a) 到 logs\coffee_probe.txt
"""
import ctypes as c
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP / "coffee"))
import coffee  # noqa: E402

u = coffee.u
h = 0
for title in ("SilverPalace  ", "SilverPalace"):
    k = 0
    while not h:
        k = u.FindWindowExW(None, k, None, title)
        if not k:
            break
        cls = c.create_unicode_buffer(64)
        u.GetClassNameW(k, cls, 64)
        if cls.value not in ("CabinetWClass", "ExploreWClass"):
            h = k
coffee.h = h
u.SetForegroundWindow(h)
time.sleep(0.6)
out = []
keys = sorted(k for k in coffee.UI.keys() if (k + "xy") in coffee.UI)
out.append("templates: " + ", ".join(keys))
for _ in range(3):  # 采几帧，看是否稳定
    try:
        a = coffee.screen()
    except SystemExit as e:
        out.append("screen() exit: " + str(e))
        break
    out.append(" ".join(f"{k}={coffee.match(a, k):.2f}" for k in keys))
    try:
        out.append("levels(a)=" + repr(coffee.levels(a)))
    except Exception as e:  # noqa: BLE001
        out.append("levels err: " + repr(e))
    time.sleep(0.4)
open(APP.parent / "logs" / "coffee_probe.txt", "w", encoding="utf-8").write("\n".join(out))
print("\n".join(out))