#!/usr/bin/env python3
"""Рыбы, которые модель рисует по точному рисунку: по два раза каждую, листом для просмотра; рядом сам рисунок. Записи — arts.json. Без Telegram."""
import json, os
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont
L = json.load(open("arts.json", encoding="utf-8")); os.makedirs("look", exist_ok=True); F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15); W, H = 540, 330; o = Image.new("RGB", (W * 3, H * len(L)), (92, 116, 114)); d = ImageDraw.Draw(o)
def put(c, x, y, t):
    if c is not None: z = min((W - 16) / c.size[0], (H - 34) / c.size[1]); s = c.resize((round(c.size[0] * z), round(c.size[1] * z)), Image.LANCZOS); o.paste(s, (x * W + (W - s.size[0]) // 2, y * H + 26 + (H - 30 - s.size[1]) // 2), s)
    d.text((x * W + 6, y * H + 4), t, fill=(255, 255, 255), font=F)
for y, (k, p, times) in enumerate(L):
    q = dict(p); art = q.pop("art"); A.restart_clock(); ref = None
    try: ref = A.fish_cut(q)
    except Exception as e: print("рисунок", k, repr(e)[:200])
    put(ref, 0, y, f"{k} | {p['f'][:44]}"); print(k, p["f"][:40], A._FISH.get("last"), flush=True)
    for n in range(times):
        A.restart_clock(); A.FAILED.clear()
        try: c = A.fish_cut(p); c.save(f"look/art_{y}_{n}.png"); put(c, 1 + n, y, f"{n}")
        except Exception as e: put(None, 1 + n, y, repr(e)[:70]); print("сбой", k, repr(e)[:300], flush=True)
o.save("look/arts.jpg", quality=92); print("нейроны", round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())))
