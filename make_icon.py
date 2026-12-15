"""Draws the original app icon (icon_public.ico / .png): two gold-edged cards and a coffee cup on a dark tile."""
import math, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

S = 1024
GOLD, GOLD2, DARK, INK, CREAM = (201, 164, 92), (240, 210, 140), (22, 24, 32), (36, 40, 52), (244, 236, 220)


def card(angle, dx, dy, pip):
    """One playing card drawn upright on its own layer, then rotated into place."""
    w, h = 360, 500
    lay = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    x0, y0 = (S - w) // 2, (S - h) // 2
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), 36, fill=CREAM, outline=GOLD, width=14)
    d.rounded_rectangle((x0 + 30, y0 + 30, x0 + w - 30, y0 + h - 30), 22, outline=GOLD2, width=4)
    cx, cy = S // 2, S // 2
    if pip == 'diamond':
        r = 70; d.polygon([(cx, cy - r * 1.35), (cx + r, cy), (cx, cy + r * 1.35), (cx - r, cy)], fill=(178, 42, 58))
    else:  # crescent moon, the game's 月牙 suit
        d.ellipse((cx - 85, cy - 85, cx + 85, cy + 85), fill=GOLD)
        d.ellipse((cx - 45, cy - 105, cx + 115, cy + 55), fill=CREAM)
    lay = lay.rotate(angle, resample=Image.BICUBIC, center=(cx, cy))
    out = Image.new('RGBA', (S, S), (0, 0, 0, 0)); out.paste(lay, (dx, dy), lay); return out


def main(out_dir):
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    bg = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(bg)
    d.rounded_rectangle((24, 24, S - 24, S - 24), 200, fill=DARK, outline=GOLD, width=18)
    img.alpha_composite(bg)
    m = Image.new('L', (S, S), 0); ImageDraw.Draw(m).ellipse((S / 2 - 300, S / 2 - 360, S / 2 + 300, S / 2 + 240), fill=90)
    glow = Image.new('RGBA', (S, S), GOLD + (0,)); glow.putalpha(m.filter(ImageFilter.GaussianBlur(110)))  # soft warm glow
    inside = Image.new('L', (S, S), 0); ImageDraw.Draw(inside).rounded_rectangle((42, 42, S - 42, S - 42), 185, fill=255)
    glow.putalpha(Image.composite(glow.split()[3], inside, inside).point(lambda v: v)); img.alpha_composite(glow)
    shadow = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    for c in (card(-14, -120, -50, 'moon'), card(12, 80, -80, 'diamond')):
        sh = Image.new('RGBA', (S, S), (0, 0, 0, 0)); sh.paste((0, 0, 0, 150), (0, 0), c.split()[3])
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)), (14, 22)); img.alpha_composite(c)
    d = ImageDraw.Draw(img)  # coffee cup, front right
    cx, cy = 690, 760
    d.ellipse((cx - 190, cy + 95, cx + 190, cy + 165), fill=GOLD)                         # saucer
    d.pieslice((cx - 150, cy - 150, cx + 150, cy + 150), 0, 180, fill=INK, outline=GOLD, width=14)  # bowl
    d.rectangle((cx - 150, cy - 6, cx + 150, cy + 2), fill=INK)
    d.ellipse((cx - 150, cy - 34, cx + 150, cy + 30), fill=(92, 58, 36), outline=GOLD, width=14)   # coffee surface
    d.arc((cx + 110, cy - 10, cx + 220, cy + 100), -90, 90, fill=GOLD, width=22)           # handle
    for k, x in enumerate((cx - 60, cx + 10, cx + 80)):  # steam
        pts = [(x + 22 * math.sin(t / 9 + k), cy - 60 - t * 2.2) for t in range(0, 60)]
        d.line(pts, fill=GOLD2, width=14, joint='curve')
    out_dir = Path(out_dir)
    img.save(out_dir / 'icon_public.png')
    img.save(out_dir / 'icon_public.ico', sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent)
