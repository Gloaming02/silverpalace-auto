"""Artwork for the activity header. Procedural by default (no game assets ship with the program);
if art/card.jpg or art/coffee.jpg exist locally (your own game screenshots), they are used instead."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import math, random

ART = Path(__file__).resolve().parent / "art"


def banner(width, height, coffee):
    scale = 3
    w, h = width * scale, height * scale
    bg = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(bg)
    c1, c2 = ((54, 36, 32), (112, 62, 38)) if coffee else ((21, 43, 47), (29, 86, 82))
    for i in range(w):
        f = min(1, i / w * 1.17)
        d.line(
            (i, 0, i, h), fill=tuple(round(a * (1 - f) + b * f) for a, b in zip(c1, c2))
        )
    photo = ART / ("coffee.jpg" if coffee else "card.jpg")
    if photo.exists():  # local game picture: right side, fading into the gradient under the text
        try:
            im = Image.open(photo).convert("RGB")
            im = im.resize((round(im.width * h / im.height), h), Image.Resampling.LANCZOS)
            fade = Image.new("L", im.size, 255)
            fd = ImageDraw.Draw(fade)
            edge = im.width * 0.45
            for i in range(round(edge)):
                fd.line((i, 0, i, h), fill=round(255 * (i / edge) ** 1.6))
            bg.paste(im, (w - im.width, 0), fade)
            return _round(bg, w, h, width, height, scale)
        except OSError:
            pass
    gold = "#edce8e"
    pale = "#ffedc2"
    ink = "#123b3c"
    muted = "#996849" if coffee else "#38716b"
    S = h / 168
    ox = w - 112 * S
    oy = h * 0.6

    def point(x, y):
        return ox + x * S, oy + y * S

    def radial(x, y, r, t):
        return (x + math.cos(t) * r, y + math.sin(t) * r)

    def circle(x, y, r, c, fill=None, l=0.7):
        d.ellipse(
            [point(x - r, y - r), point(x + r, y + r)],
            outline=c,
            fill=fill,
            width=max(1, round(S * l)),
        )

    def line(points, c=gold, l=0.8):
        d.line(
            [point(x, y) for x, y in points],
            fill=c,
            width=max(1, round(S * l)),
            joint="curve",
        )

    def star(x, y, r, c):
        d.polygon(
            [
                point(*radial(x, y, r if i % 2 == 0 else r * 0.23, i * math.pi / 4))
                for i in range(8)
            ],
            fill=c,
        )

    for r in (76, 81, 97, 99, 132, 165):
        circle(0, 0, r, muted)
    for i in range(96):
        t = i * math.pi / 48
        line(
            [radial(0, 0, 100, t), radial(0, 0, 105 if i % 4 else 114, t)], muted, 0.55
        )
    rng = random.Random(51)
    for i in range(44):
        x, y = rng.uniform(-159, 108), rng.uniform(-97, 60)
        star(x, y, rng.uniform(1, 2.4), gold if i % 2 else muted)
    for x, y, r in [
        (-99, -35, 8),
        (69, -65, 5),
        (89, -12, 8),
        (-66, -78, 4),
        (-124, 14, 4),
    ]:
        star(x, y, r, pale)
    if not coffee:
        for x, y, angle, color in [
            (-40, 10, 22, "#0c3236"),
            (30, 9, -19, "#682e3a"),
            (-2, -4, 4, "#f2e3bf"),
        ]:
            tile = Image.new("RGBA", (int(80 * S), int(119 * S)))
            t = ImageDraw.Draw(tile)
            outline = "#957043" if angle == 4 else gold

            def xy(a, b):
                return round(a * S), round(b * S)

            for m in [1, 5, 7]:
                t.rounded_rectangle(
                    [xy(m, m), xy(80 - m, 119 - m)],
                    radius=round((7 if m == 1 else 3) * S),
                    fill=color if m == 1 else None,
                    outline=outline,
                    width=round(S * (1.3 if m == 1 else 0.5)),
                )
            if angle == 4:
                try:
                    t.text(
                        xy(10, 7),
                        "A",
                        font=ImageFont.truetype("georgiab.ttf", int(14 * S)),
                        fill=ink,
                    )
                except OSError:
                    pass
                t.ellipse([xy(18, 37), xy(62, 81)], fill=ink)
                t.ellipse([xy(26, 32), xy(65, 72)], fill=color)
                for j in range(8):
                    a = j * math.pi / 4
                    t.line(
                        [
                            xy(*radial(44, 53, 3, a)),
                            xy(*radial(44, 53, 12 if j % 2 == 0 else 7, a)),
                        ],
                        fill=outline,
                        width=round(S),
                    )
                t.ellipse([xy(40, 49), xy(48, 57)], fill=outline)
                for j in range(36):
                    a = j * math.pi / 18
                    t.ellipse(
                        [
                            xy(*radial(39, 59, 28, a)),
                            xy(*[v + 1 for v in radial(39, 59, 28, a)]),
                        ],
                        fill=outline,
                    )
            else:
                for j in range(10, 72, 8):
                    t.line([xy(j, 8), xy(72, 80 - j)], fill=outline, width=1)
                    t.line([xy(8, j), xy(j, 8)], fill=outline, width=1)
                t.polygon(
                    [xy(40, 16), xy(68, 59), xy(40, 102), xy(12, 59)],
                    outline=outline,
                    width=3,
                )
            rot = tile.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
            X, Y = point(x, y)
            bg.paste(rot, (round(X - rot.width / 2), round(Y - rot.height / 2)), rot)
    else:

        def oval(x, y, rx, ry, c, fill=None, l=1):
            d.ellipse(
                [point(x - rx, y - ry), point(x + rx, y + ry)],
                fill=fill,
                outline=c,
                width=round(S * l),
            )

        oval(-3, 35, 77, 16, gold, "#522f25")
        oval(-3, 34, 65, 11, gold)
        oval(48, 1, 21, 20, gold, "#552d20", 6)
        oval(-5, 32, 32, 7, gold, pale)
        d.polygon(
            [
                point(-58, -13),
                point(-53, 6),
                point(-43, 19),
                point(-27, 31),
                point(16, 31),
                point(35, 19),
                point(45, 4),
                point(48, -13),
            ],
            fill=pale,
        )
        oval(-5, -14, 53, 14, gold, pale, 2)
        oval(-5, -12, 46, 10, "#c58444", "#482217", 2)
        oval(-4, -12, 35, 6, "#a9623a")
        for x in (-20, -5, 10):
            line([(x + math.sin(k / 7) * 5, -16 - k) for k in range(49)], pale, 1.3)
        star(-5, 14, 10, "#986232")
    return _round(bg, w, h, width, height, scale)


def _round(bg, w, h, width, height, scale):
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, w - 1, h - 1), radius=14 * scale, fill=255
    )
    bg.putalpha(mask)
    return bg.resize((width, height), Image.Resampling.LANCZOS)
