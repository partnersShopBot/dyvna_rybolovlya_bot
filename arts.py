#!/usr/bin/env python3
"""Рыбы, которые рисует модель по старым рисункам: что получается на самом деле. По два раза каждую — листом для просмотра. Без Telegram."""
import json, os, sys
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont
D = json.load(open("fish.json", encoding="utf-8")); L = [(k, p) for k, v in D.items() for p in v if p.get("art")]; os.makedirs("look", exist_ok=True); F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 17); W, H = 780, 400; T = []
for k, p in L:
    for n in range(2):
        A.restart_clock(); A.FAILED.clear()
        try: c = A.fish_cut(p); c.save(f"look/{k.replace(' ', '_')}_{n}_{len(T)}.png"); T.append((f"{k} {n} | {p['f'][:44]}", c))
        except Exception as e: print("сбой", k, repr(e)[:200])
for s in range(0, len(T), 6):
    g = Image.new("RGB", (W * 2, H * 3), (92, 116, 114)); d = ImageDraw.Draw(g)
    for j, (t, c) in enumerate(T[s:s + 6]): x, y = j % 2 * W, j // 2 * H; z = min((W - 24) / c.size[0], (H - 44) / c.size[1]); c = c.resize((round(c.size[0] * z), round(c.size[1] * z)), Image.LANCZOS); g.paste(c, (x + (W - c.size[0]) // 2, y + 32 + (H - 36 - c.size[1]) // 2), c); d.text((x + 8, y + 5), t, fill=(255, 255, 255), font=F); d.rectangle((x, y, x + W - 1, y + H - 1), outline=(60, 80, 80))
    g.save(f"look/arts_{s // 6}.jpg", quality=90)
print("нейроны", round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())))
