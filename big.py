#!/usr/bin/env python3
"""Отдельные рыбы крупно, с сеткой по десятым долям, чтобы точно указать, что стереть. big.py <часть> <частей> <номера через запятую; z после номера — закрыть дыры>"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont
n, N = int(sys.argv[1]), int(sys.argv[2]); D = json.load(open("fish.json", encoding="utf-8")); L = [(k, p) for k, v in D.items() for p in v]; os.makedirs("look", exist_ok=True); F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
for s in sys.argv[3].split(",")[n::N]:
    i = int(s.rstrip("z")); k, p = L[i]; q = dict(p); q.pop("art", None)
    if s.endswith("z"): q["z"] = 1
    try: A.restart_clock(); c = A.fish_cut(q)
    except Exception as e: print(s, repr(e)[:200]); continue
    w = 1500; h = round(w * c.size[1] / c.size[0]); c = c.resize((w, h), Image.LANCZOS); g = Image.new("RGB", (w + 40, h + 50), (92, 116, 114)); g.paste(c, (30, 40), c); d = ImageDraw.Draw(g)
    for t in range(11): x, y = 30 + t * w / 10, 40 + t * h / 10; d.line((x, 34, x, h + 40), fill=(255, 255, 255) if t % 5 == 0 else (150, 170, 170)); d.line((24, y, w + 30, y), fill=(255, 255, 255) if t % 5 == 0 else (150, 170, 170)); d.text((x + 2, 16), f".{t}", fill=(255, 255, 0), font=F); d.text((2, y - 8), f".{t}", fill=(255, 255, 0), font=F)
    d.text((60, 0), f"#{s} {k} {p['f'][:70]}", fill=(255, 255, 255), font=F); g.save(f"look/big_{i:03d}.jpg", quality=88); print(s, c.size)
