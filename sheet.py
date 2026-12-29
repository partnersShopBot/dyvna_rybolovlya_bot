#!/usr/bin/env python3
"""Складывает плитки look/t_*.png в листы по две в ряд, чтобы лист был не выше 1560."""
import glob
from PIL import Image
L = [Image.open(f) for f in sorted(glob.glob("look/t_*.png"))]; pages = []; cur = [[], []]; hs = [0, 0]
for t in L:
    j = 0 if hs[0] <= hs[1] else 1
    if hs[j] + t.size[1] > 1500: j = 1 - j
    if hs[j] + t.size[1] > 1500: pages.append(cur); cur = [[], []]; hs = [0, 0]; j = 0
    cur[j].append((hs[j], t)); hs[j] += t.size[1] + 8
pages.append(cur)
for n, c in enumerate(pages):
    H = max([y + t.size[1] for col in c for y, t in col] or [10]); o = Image.new("RGB", (1630, H), (20, 20, 20))
    for j, col in enumerate(c):
        for y, t in col: o.paste(t, (j * 818, y))
    o.save(f"look/sheet_{n:02d}.jpg", quality=88)
print(len(L), "плиток", len(pages), "листов")
