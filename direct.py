#!/usr/bin/env python3
"""Старый цветной рисунок чехони ставится в воду прямо как есть (пропорции поправлены), без рисующей модели: похоже ли на фото? Наружу — числа."""
import json, os
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
from PIL import Image, ImageFilter
import sys; key = sys.argv[1]; KK = [float(x) for x in sys.argv[2].split(",")]; en = {"barbel": "common barbel", "volga_pikeperch": "volga pikeperch", "crucian": "crucian carp"}.get(key, key)
os.makedirs("o", exist_ok=True); A.restart_clock(); scene, model = A.fish_tools(); J = []; fc = A.fish_cut
for i, p in enumerate(json.load(open("arts4.json"))[key]):
    A.restart_clock(); raw = dict(p); raw.pop("art")
    try: c = fc(raw)
    except Exception as e: print("не вырезался", i, str(e)[:160]); continue
    c = c.resize((c.size[0], round(c.size[1] * KK[i])), Image.LANCZOS); a = c.getchannel("A"); s = c.convert("RGB").filter(ImageFilter.GaussianBlur(1.1)); s.putalpha(a); s.save(f"o/r{i}.png"); J.append(f"r{i}")
    A.fish_cut = lambda q, c=s: c; A.photo_queue = lambda *a, **k: [raw]
    for l in ("whole", "rise", "big"):
        A.restart_clock(); b, d = A.fish_picture((en, l, "open", "x")); open(f"o/r{i}{l}_scene.jpg", "wb").write(b)
    print("РИСУНОК", i, p["f"][:60], c.size, flush=True)
json.dump(J, open("o/jobs.json", "w"))
