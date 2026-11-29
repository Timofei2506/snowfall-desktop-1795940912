#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Генерация иконки Snowfall (PNG / ICO / ICNS) через Pillow."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).parent
OUT = ROOT / "assets"
OUT.mkdir(exist_ok=True)

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# Фон: скруглённый квадрат с синим градиентом
bg = Image.new("RGBA", (S, S))
bd = ImageDraw.Draw(bg)
for y in range(S):
    t = y / S
    bd.line([(0, y), (S, y)],
            fill=(int(30 + 40 * t), int(90 + 60 * t), int(160 + 60 * t), 255))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, S, S], radius=220, fill=255)
img.paste(bg, (0, 0), mask)

# Снежинка: 6 лучей с веточками
flake = Image.new("RGBA", (S, S), (0, 0, 0, 0))
fd = ImageDraw.Draw(flake)
c = S / 2
R = S * 0.36
w = int(S * 0.045)


def line(p1, p2, width):
    fd.line([p1, p2], fill=(255, 255, 255, 255), width=width)
    r = width / 2
    for p in (p1, p2):
        fd.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r],
                   fill=(255, 255, 255, 255))


for k in range(6):
    a = math.radians(60 * k - 90)
    ex, ey = c + R * math.cos(a), c + R * math.sin(a)
    line((c, c), (ex, ey), w)
    for frac, bl in ((0.5, 0.34), (0.75, 0.26)):
        bx, by = c + R * frac * math.cos(a), c + R * frac * math.sin(a)
        for s in (-1, 1):
            ba = a + s * math.radians(40)
            line((bx, by), (bx + R * bl * math.cos(ba), by + R * bl * math.sin(ba)),
                 int(w * 0.7))

img.alpha_composite(flake.filter(ImageFilter.GaussianBlur(18)))
img.alpha_composite(flake)

img.save(OUT / "icon.png")
img.save(OUT / "icon.ico",
         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
try:
    img.save(OUT / "icon.icns", sizes=[16, 32, 64, 128, 256, 512, 1024])
    print("icon.icns: ok")
except Exception as e:
    print("icon.icns failed:", e)

print("Иконки готовы:", OUT)
