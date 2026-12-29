#!/usr/bin/env python3
"""Весь список fish.json кодом бота: слева вырезка с кружком на глазу, справа готовая картинка в простой воде. allcut.py <часть> <частей>. Наружу ничего не уходит."""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
import numpy as np
from PIL import Image, ImageDraw, ImageFont
n, N = int(sys.argv[1]), int(sys.argv[2]); L = [(k, p) for k, v in json.load(open("fish.json", encoding="utf-8")).items() for p in v if not p.get("art")]; os.makedirs("look", exist_ok=True); F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13); LAY = ("whole", "head", "big", "flank", "rise")
for i, (k, p) in enumerate(L):
    if i % N != n: continue
    t = Image.new("RGB", (806, 318), (40, 40, 40)); d = ImageDraw.Draw(t); A.restart_clock()
    try: c = A.fish_cut(p); q = A._FISH["last"]
    except Exception as x: d.text((4, 2), f"#{i} {k} | {p['f'][:52]}\n{str(x)[:150]}", fill=(255, 120, 120), font=F); t.save(f"look/a_{i:03d}.png"); print("СБОЙ", i, k, p["f"], str(x)[:200], flush=True); continue
    c.save(f"look/c_{i:03d}.png"); rng = np.random.default_rng(i); eye = tuple(p["eye"][:2]); lay = LAY[i % 5]; img = S.build(S.water(A.SCENE_SIZE, rng), [c], lay, rng, eye, bottom=False)
    z = min(396 / c.size[0], 290 / c.size[1]); g = Image.new("RGB", (400, 296), (92, 116, 114)); s = c.resize((round(c.size[0] * z), round(c.size[1] * z)), Image.LANCZOS); x0, y0 = (400 - s.size[0]) // 2, (296 - s.size[1]) // 2; g.paste(s, (x0, y0), s); X, Y = x0 + eye[0] * s.size[0], y0 + eye[1] * s.size[1]; ImageDraw.Draw(g).ellipse((X - 9, Y - 9, X + 9, Y + 9), outline=(255, 0, 255), width=2)
    img = img.convert("RGB"); img.thumbnail((400, 296), Image.LANCZOS); t.paste(g, (0, 20)); t.paste(img, (404, 20)); d.text((4, 2), f"#{i} {k} | {p['f'][:52]} | {c.size[0]}x{c.size[1]} {lay}", fill=(255, 255, 255), font=F); t.save(f"look/a_{i:03d}.png"); print("ВЫРЕЗКА", json.dumps({"n": i, "k": k, "f": p["f"], "a": q["area"], "share": q["share"], "edge": q["edge"], "size": c.size}, ensure_ascii=False), flush=True)
