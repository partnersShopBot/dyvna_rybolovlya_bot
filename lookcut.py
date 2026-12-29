#!/usr/bin/env python3
"""Листы с вырезками всех рыб из списка — владелец разрешил смотреть их глазами (29.12.2026). lookcut.py <часть> <частей>"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont
n, N = int(sys.argv[1]), int(sys.argv[2]); D = json.load(open("fish.json", encoding="utf-8")); L = [(i, k, p) for i, (k, p) in enumerate((k, p) for k, v in D.items() for p in v)]; per = 6; sheets = [L[i:i + per] for i in range(0, len(L), per)]; os.makedirs("look", exist_ok=True)
try: F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 17)
except Exception: F = ImageFont.load_default()
W, H = 780, 400
for si, sh in list(enumerate(sheets))[n::N]:
    g = Image.new("RGB", (W * 2, H * 3), (92, 116, 114)); d = ImageDraw.Draw(g)
    for j, (i, k, p) in enumerate(sh):
        x, y = (j % 2) * W, (j // 2) * H; d.rectangle((x, y, x + W - 1, y + H - 1), outline=(60, 80, 80)); d.text((x + 8, y + 5), f"#{i} {k} | {p['f'][:58]}" + (" [рисунок]" if p.get("art") else ""), fill=(255, 255, 255), font=F)
        try:
            A.restart_clock(); q = dict(p); a = q.pop("art", None) or {}; c = A.fish_cut(q)
            if a.get("k"): c = c.resize((c.size[0], round(c.size[1] * a["k"])), Image.LANCZOS)
            z = min((W - 24) / c.size[0], (H - 44) / c.size[1]); c = c.resize((round(c.size[0] * z), round(c.size[1] * z)), Image.LANCZOS); g.paste(c, (x + (W - c.size[0]) // 2, y + 32 + (H - 36 - c.size[1]) // 2), c)
        except Exception as e: d.text((x + 8, y + 60), "не вышло: " + repr(e)[:90], fill=(255, 190, 190), font=F)
    g.save(f"look/cut_{si:02d}.jpg", quality=90); print("лист", si, [i for i, _, _ in sh], flush=True)
