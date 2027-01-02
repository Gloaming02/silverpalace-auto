"""_ocr_dump.py — 调试用：把当前画面 OCR 文本（带坐标）+ 截图写到 logs\ocr_dump.txt / ocr_dump.png
在子会话里运行（经由 _pending_cmd.ps1 命令通道），用来观察游戏停在哪一屏。
用法：python _ocr_dump.py [备注文字]
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT.parent
sys.path.insert(0, str(ROOT))
import look  # noqa: E402

note = " ".join(sys.argv[1:])
out = INSTALL / "logs" / "ocr_dump.txt"
lines, box = look.look()
with open(out, "w", encoding="utf-8") as f:
    f.write(time.strftime("%H:%M:%S ") + "OCR dump " + note + "\n")
    for l in lines:
        f.write(f"[{l['cx']},{l['cy']}] {l['t']}\n")
try:
    shutil.copyfile(os.path.join(tempfile.gettempdir(), "sp_shot.png"), INSTALL / "logs" / "ocr_dump.png")
except OSError as e:
    print("screenshot copy failed:", e)
print("lines", len(lines))