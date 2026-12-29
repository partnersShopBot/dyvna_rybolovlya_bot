#!/usr/bin/env python3
"""Плитки look/a_*.png -> листы по 2 в ряд, 5 рядов."""
import glob
from PIL import Image
L = sorted(glob.glob("look/a_*.png"))
for s in range(0, len(L), 10):
    q = L[s:s + 10]; o = Image.new("RGB", (1620, 322 * ((len(q) + 1) // 2)), (20, 20, 20))
    for j, f in enumerate(q): o.paste(Image.open(f), (j % 2 * 812, j // 2 * 322))
    o.save(f"look/all_{s // 10:02d}.jpg", quality=88)
print(len(L))
