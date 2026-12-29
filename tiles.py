#!/usr/bin/env python3
"""Вырезки для просмотра глазами: целиком с сеткой, голова и хвост крупно, плюс заданные куски. tiles.py <часть> <частей>; записи — recs.json [[вид, запись, {zoom: [[x0,x1,y0,y1],…]}], …]. Проверки размера здесь не останавливают: числа пишутся в журнал."""
import io, json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont, ImageOps
n, N = int(sys.argv[1]), int(sys.argv[2]); R = json.load(open("recs.json", encoding="utf-8")); os.makedirs("look", exist_ok=True)
F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13); BG = (92, 116, 114); W = 780
def cut(p):
    _, raw, _ = A.http("GET", p["u"], {"User-Agent": A.UA + " (+https://github.com/partnersShopBot/dyvna_rybolovlya_bot)"}, timeout=60, tries=3); im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    if p.get("c"): im = im.crop(tuple(round(v * im.size[i % 2]) for i, v in enumerate(p["c"])))
    c, num = S.cut_fish(im, model(p.get("m", "")), p["h"], p.get("t", 0), bool(p.get("z")), p.get("x") or (), p.get("p") or ()); return (S.tone(c, p["q"]) if p.get("q") else c), num
def part(c, x0, x1, w, step, y0=0., y1=1.):
    g = c.crop((round(x0 * c.size[0]), round(y0 * c.size[1]), round(x1 * c.size[0]), round(y1 * c.size[1]))); h = max(8, round(w * g.size[1] / g.size[0])); g = g.resize((w, h), Image.LANCZOS); o = Image.new("RGB", (w + 26, h + 18), BG); o.paste(g, (24, 16), g); d = ImageDraw.Draw(o)
    v = -(-x0 // step) * step
    while v <= x1 + 1e-6: x = 24 + (v - x0) / (x1 - x0) * w; d.line((x, 14, x, h + 16), fill=(170, 190, 190)); d.text((x + 1, 0), f"{v:.2f}".lstrip("0"), fill=(255, 255, 0), font=F); v += step
    sy = next(s for s in (.02, .05, .1, .2, .5) if s / (y1 - y0) * h > 22); v = -(-y0 // sy) * sy
    while v <= y1 + 1e-6: y = 16 + (v - y0) / (y1 - y0) * h; d.line((20, y, w + 24, y), fill=(170, 190, 190)); d.text((0, y - 7), f"{v:.2f}".lstrip("0"), fill=(255, 255, 0), font=F); v += sy
    return o
for i, e in enumerate(R):
    if i % N != n: continue
    k, p = e[0], dict(e[1]); o = e[2] if len(e) > 2 else {}; p.pop("art", None)
    try: A.restart_clock(); c, num = cut(p)
    except Exception as x:
        t = Image.new("RGB", (W + 30, 60), (90, 30, 30)); ImageDraw.Draw(t).text((6, 6), f"#{i} {k} {p['f'][:50]}\n{repr(x)[:150]}", fill=(255, 255, 255), font=F); t.save(f"look/t_{i:03d}.png"); print(i, k, repr(x)[:300], flush=True); continue
    P = [part(c, 0, 1, W, .1)]; ey = p.get("eye")
    if ey:                                                                                                 # кружок там, где бот считает глаз
        c = c.copy(); d0 = ImageDraw.Draw(c); r0 = max(4, round(.012 * c.size[0])); X, Y = ey[0] * c.size[0], ey[1] * c.size[1]; d0.ellipse((X - r0, Y - r0, X + r0, Y + r0), outline=(255, 0, 255, 255), width=max(2, r0 // 7))
    if not o.get("short"): head, tail = part(c, .72, 1, 374, .04), part(c, 0, .28, 374, .04); r = Image.new("RGB", (W + 30, max(head.size[1], tail.size[1])), (40, 40, 40)); r.paste(tail, (0, 0)); r.paste(head, (404, 0)); P.append(r)
    for z in o.get("zoom", []): P.append(part(c, z[0], z[1], W, .01 if z[1] - z[0] < .21 else .02 if z[1] - z[0] < .45 else .05, z[2], z[3]))
    H = 20 + sum(q.size[1] + 3 for q in P); t = Image.new("RGB", (W + 30, H), (40, 40, 40)); ImageDraw.Draw(t).text((4, 2), f"#{i} {k} | {p['f'][:44]} | {c.size[0]}x{c.size[1]} {p.get('m','')} {num['share']} {num['edge']}", fill=(255, 255, 255), font=F); y = 20
    for q in P: t.paste(q, (0, y)); y += q.size[1] + 3
    t.save(f"look/t_{i:03d}.png"); print(i, k, c.size, num, flush=True)
