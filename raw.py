#!/usr/bin/env python3
"""Сырые рисунки модели: какой моделью вырезки лучше вырезать и что отвечает зрячая модель. Без Telegram."""
import io, json, os
import autopost as A
S, model = A.fish_tools()
from PIL import Image, ImageDraw, ImageFont
os.makedirs("look", exist_ok=True); RAW = []; paint = A.paint
def spy(*a, **k): b = paint(*a, **k); RAW.append(b); return b
A.paint = spy; T = []
for k, p, times in json.load(open("arts.json", encoding="utf-8")):
    q = {a: v for a, v in p.items() if a != "art"}; ref = A.fish_cut(q)
    for n in range(times):
        A.restart_clock(); A.FAILED.clear(); n0 = len(RAW)
        im0 = ref; w, h = ref.size; W, H = 508, 380; z = min(.9 * W / w, .84 * H / h); s = ref.resize((round(w * z), round(h * z)), Image.LANCZOS); bg = Image.new("RGB", (W, H), (104, 128, 118)); bg.paste(s, ((W - s.size[0]) // 2, (H - s.size[1]) // 2), s); b = io.BytesIO(); bg.save(b, "JPEG", quality=95)
        try: raw = A.paint(A.ART_CHAIN[0][0], A.ART_LEAD.format(name=p["art"]["name"], marks=", " + p["art"]["marks"]), {"input_image_0": ("fish.jpg", b.getvalue(), "image/jpeg")}, A.BUDGET_MAIN, A.ART_SIZE)
        except Exception as e: print("сбой", repr(e)[:200]); continue
        im = Image.open(io.BytesIO(raw)).convert("RGB"); im.save(f"look/raw_{len(T)}.jpg", quality=95); row = [im]
        for m in ("", "b"):
            c, num = S.cut_fish(im, model(m), "R", 0); row.append(c); print(len(T), p["f"][:30], m or "обычная", num, "силуэт", round(A.mask_like(ref, c), 3), flush=True)
        for t in ("Does this picture show one large catfish with a wide flat head, long whiskers and smooth skin without scales?", "Is the head of this fish the wide flat head of a wels catfish, with two long whiskers on the upper jaw?", "Does this fish have the head of a perch, trout or carp instead of a wide flat catfish head?"): print("   ?", t[:60], "->", A.see(im, t), flush=True)
        T.append((p["f"][:30], row))
o = Image.new("RGB", (1620, 420 * len(T)), (190, 60, 160)); d = ImageDraw.Draw(o)
for y, (t, r) in enumerate(T):
    for x, c in enumerate(r):
        z = min(530 / c.size[0], 400 / c.size[1]); g = c.resize((round(c.size[0] * z), round(c.size[1] * z)), Image.LANCZOS); o.paste(g, (x * 540 + 5, y * 420 + 16), g if g.mode == "RGBA" else None)
    d.text((6, y * 420 + 2), t, fill=(255, 255, 255))
o.save("look/raws.jpg", quality=92); print("нейроны", round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())))
