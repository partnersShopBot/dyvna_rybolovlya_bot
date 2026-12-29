#!/usr/bin/env python3
"""Новые вырезки для просмотра глазами: целиком с сеткой, крупно голова и хвост. tiles.py <часть> <частей>; записи — recs.json [[вид, запись], …]"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont
n, N = int(sys.argv[1]), int(sys.argv[2]); R = json.load(open("recs.json", encoding="utf-8")); os.makedirs("look", exist_ok=True)
F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13); BG = (92, 116, 114); W = 780
def part(c, x0, x1, w, step):
    """Кусок вырезки от x0 до x1 (доли) шириной w с сеткой через step."""
    g = c.crop((round(x0 * c.size[0]), 0, round(x1 * c.size[0]), c.size[1])); h = round(w * g.size[1] / g.size[0]); g = g.resize((w, h), Image.LANCZOS); o = Image.new("RGB", (w + 26, h + 18), BG); o.paste(g, (24, 16), g); d = ImageDraw.Draw(o)
    v = x0
    while v <= x1 + 1e-6: x = 24 + (v - x0) / (x1 - x0) * w; d.line((x, 14, x, h + 16), fill=(170, 190, 190)); d.text((x + 1, 0), f"{v:.2f}".lstrip("0"), fill=(255, 255, 0), font=F); v += step
    sy = .1 if h > 150 else .2; v = 0
    while v <= 1 + 1e-6: y = 16 + v * h; d.line((20, y, w + 24, y), fill=(170, 190, 190)); d.text((0, y - 7), f"{v:.1f}".lstrip("0"), fill=(255, 255, 0), font=F); v += sy
    return o
for i, (k, p) in enumerate(R):
    if i % N != n: continue
    q = dict(p); q.pop("art", None); out = []; 
    try:
        A.restart_clock(); c = A.fish_cut(q); num = A._FISH.get("last") if hasattr(A, "_FISH") else None
    except Exception as e:
        t = Image.new("RGB", (W + 30, 60), (90, 30, 30)); ImageDraw.Draw(t).text((6, 6), f"#{i} {k} {p['f'][:50]}\n{repr(e)[:150]}", fill=(255, 255, 255), font=F); t.save(f"look/t_{i:03d}.png"); print(i, k, repr(e)[:300], flush=True); continue
    whole = part(c, 0, 1, W, .1); head = part(c, .72, 1, 374, .04); tail = part(c, 0, .28, 374, .04); H = whole.size[1] + max(head.size[1], tail.size[1]) + 24
    t = Image.new("RGB", (W + 30, H), (40, 40, 40)); ImageDraw.Draw(t).text((4, 2), f"#{i} {k} | {p['f'][:52]} | {c.size[0]}x{c.size[1]} {p.get('m','')}", fill=(255, 255, 255), font=F); t.paste(whole, (0, 20)); t.paste(tail, (0, 22 + whole.size[1])); t.paste(head, (404, 22 + whole.size[1])); t.save(f"look/t_{i:03d}.png"); print(i, k, c.size, num, flush=True)
