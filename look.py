"""Capture game window + local Windows OCR. Prints each text line with its click point
in the computer-use frame (screen px / SCALE). Usage: python look.py [region x0 y0 x1 y1 in client px]"""
import json, os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capture

SCALE = 2560 / 1456  # physical px per computer-use frame unit
HERE = os.path.dirname(os.path.abspath(__file__))
SHOT = os.path.join(tempfile.gettempdir(), 'sp_shot.png')

def clean(s):
    return re.sub(r'(?<=[^\x00-\x7f]) (?=[^\x00-\x7f])', '', s).strip()

_srv = None
_engine = None
_last_backend = None

def ocr_v6(path):
    """PP-OCRv6 small, without the angle classifier. Game labels are horizontal."""
    global _engine
    import cv2, logging, numpy as np
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    if _engine is None:
        _engine = ONNXPaddleOcr(use_angle_cls=False, use_gpu=False, det_limit_side_len=1600,
                                logger=logging.getLogger('silverpalace.ocr'))
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('Unreadable OCR input')
    return _engine.ocr(image, cls=False)[0]

def ocr(path, lang='zh-Hans-CN'):
    global _last_backend
    try:
        res = ocr_v6(path)
        _last_backend = 'PP-OCRv6'
        out = []
        for box, (t, conf) in res:
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            x, y = int(min(xs)), int(min(ys))
            out.append({'t': t, 'w': [{'t': t, 'x': x, 'y': y, 'w': int(max(xs)) - x, 'h': int(max(ys)) - y}]})
        return out
    except Exception:
        _last_backend = 'Windows'
        return ocr_win(path, lang)

def ocr_win(path, lang='zh-Hans-CN'):
    """Persistent OCR process (saves ~1 s PowerShell start per call); falls back to one-shot."""
    global _srv
    try:
        if _srv is None or _srv.poll() is not None:
            _srv = subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                                     os.path.join(HERE, 'ocr_server.ps1')], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        import shutil, glob, time as _t  # WinRT may keep the file open: OCR a uniquely named copy
        tmp = os.path.join(tempfile.gettempdir(), f'sp_ocr_{os.getpid()}_{_t.time_ns()}.png'); shutil.copyfile(path, tmp)
        for old in glob.glob(os.path.join(tempfile.gettempdir(), f'sp_ocr_{os.getpid()}_*.png')):
            if old != tmp:
                try: os.remove(old)
                except OSError: pass
        _srv.stdin.write((tmp + '|' + lang + '\n').encode('utf-8')); _srv.stdin.flush()
        import threading; box = []  # watchdog: a hung WinRT call must not freeze the bot
        th = threading.Thread(target=lambda: box.append(_srv.stdout.readline()), daemon=True); th.start(); th.join(8)
        if not box: _srv.kill(); raise TimeoutError('ocr server hung')
        txt = box[0].decode('utf-8', 'replace').strip()
        if txt and not txt.startswith('ERR'): return json.loads(txt)
    except Exception:
        _srv = None
    return ocr_once(path, lang)

def ocr_once(path, lang='zh-Hans-CN'):
    out = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                          os.path.join(HERE, 'ocr.ps1'), path, lang], capture_output=True, timeout=20)
    txt = out.stdout.decode('utf-8', 'replace').strip()
    if not txt: raise RuntimeError(out.stderr.decode('gbk', 'replace'))
    return json.loads(txt)

def look(region=None):
    path, box = capture.grab(SHOT)
    if region:
        from PIL import Image
        x0, y0, x1, y1 = region
        im = Image.open(path).crop(region); im = im.resize((im.width * 2, im.height * 2))
        im.save(path); f, ox, oy = 2, x0, y0
    else:
        f, ox, oy = 1, 0, 0
    lines = []
    res = [(l, 0) for l in ocr(path)]
    if not res and not region:  # Windows OCR sometimes returns nothing for a full frame; halves still read fine
        from PIL import Image
        im = Image.open(path); res = []
        for k, (a, b) in enumerate(((0, 540), (540, 1080))):
            hp = path.replace('.png', f'_h{k}.png'); im.crop((0, a, im.width, b)).save(hp)
            res += [(l, a) for l in ocr(hp)]
    for l, dy in res:
        ws = l['w']
        x0 = min(w['x'] for w in ws); y0 = min(w['y'] for w in ws) + dy
        x1 = max(w['x'] + w['w'] for w in ws); y1 = max(w['y'] + w['h'] for w in ws) + dy
        cx = ox + (x0 + x1) / 2 / f; cy = oy + (y0 + y1) / 2 / f
        if 'UID' in l['t'].upper() or (cx < 420 and cy > 1035): continue  # account id corner: never read or log it
        lines.append(dict(t=clean(l['t']), cx=int(cx), cy=int(cy),
                          fx=round((box['left'] + cx * box['width'] / 1920) / SCALE), fy=round((box['top'] + cy * box['height'] / 1080) / SCALE)))
    return lines, box

if __name__ == '__main__':
    reg = tuple(map(int, sys.argv[1:5])) if len(sys.argv) >= 5 else None
    lines, box = look(reg)
    for l in lines:
        print(f"[{l['fx']},{l['fy']}] c({l['cx']},{l['cy']}) {l['t']}")
