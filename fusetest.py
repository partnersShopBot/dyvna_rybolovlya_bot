#!/usr/bin/env python3
"""Слияние «свет и цвет от модели + форма и детали от точного рисунка (или фото)». Наружу — только числа. fusetest.py <образец: P|V> <основы через запятую>"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
A.fish_tools()
from PIL import Image
from fuse import fuse
os.makedirs("o", exist_ok=True); who, bases = sys.argv[1], sys.argv[2].split(","); REF = {"P": "base-0-22-f", "V": "base-4-11-i"}[who]; ref = Image.open(f"draw/{REF}/p.png").convert("RGBA"); J = ["r"]; ref.save("o/r.png")
VAR = {"a": (.022, .9, .7), "b": (.045, .9, .7), "c": (.022, .7, 1.), "d": (.012, .8, .7)}
for n, b in enumerate(bases):
    if not os.path.exists(f"draw/base-{b}/x.png"): print("нет основы", b); continue
    x = Image.open(f"draw/base-{b}/x.png").convert("RGBA")
    if n == 0: x.save("o/m.png"); J.append("m")
    for v, (r, keep, skin) in VAR.items(): t = f"{v}{n}"; fuse(x, ref, r, keep, skin).save(f"o/{t}.png"); J.append(t)
p = json.load(open("arts4.json"))["sabrefish"][0 if who == "P" else 4]; raw = dict(p); raw.pop("art"); A.photo_queue = lambda *a, **k: [raw]
for t in J:
    c = Image.open(f"o/{t}.png").convert("RGBA"); A.fish_cut = lambda q, c=c: c
    for l in ("whole",) if t[1:] == "1" else ("whole", "rise"):
        A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{t}{l}_scene.jpg", "wb").write(b)
json.dump(J, open("o/jobs.json", "w")); print("вырезки", J, flush=True)
