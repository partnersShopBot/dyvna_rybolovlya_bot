#!/usr/bin/env python3
"""Слияние кодом бота (scene.merge). Наружу — только числа. merge2.py <номер образца чехони> <поправка высоты> <основы через запятую>"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
scene, model = A.fish_tools(); fc = A.fish_cut
from PIL import Image
os.makedirs("o", exist_ok=True); i, K, bases = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3].split(","); p = json.load(open("arts4.json"))["sabrefish"][i]; raw = dict(p); raw.pop("art"); A.restart_clock(); ref = fc(raw); ref = ref.resize((ref.size[0], round(ref.size[1] * K)), Image.LANCZOS); J = []; print("ОБРАЗЕЦ", i, p["f"][:40], K, ref.size)
ref.save("o/r.png"); J.append("r")
for n, b in enumerate(bases):
    f = f"draw/base-{b}/x.png"
    if not os.path.exists(f): print("нет основы", b); continue
    c = scene.merge(Image.open(f).convert("RGBA"), ref); c.save(f"o/x{n}.png"); J.append(f"x{n}"); print("ОСНОВА", n, b, c.size)
A.photo_queue = lambda *a, **k: [raw]
for t in J:
    c = Image.open(f"o/{t}.png").convert("RGBA"); A.fish_cut = lambda q, c=c: c
    for l in ("whole", "rise"):
        A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{t}{l}_scene.jpg", "wb").write(b)
json.dump(J, open("o/jobs.json", "w"))
