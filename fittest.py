#!/usr/bin/env python3
"""Подгонка картинки модели под линию спины и брюха точного рисунка. Наружу — числа. fittest.py <номер образца> <высота> <основа>"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools(); fc = A.fish_cut
import numpy as np
from PIL import Image
from fit import fit
i, K, base = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3]; os.makedirs("o", exist_ok=True); p = json.load(open("arts4.json"))["sabrefish"][i]; raw = dict(p); raw.pop("art"); A.restart_clock(); ref = fc(raw); ref = ref.resize((ref.size[0], round(ref.size[1] * K)), Image.LANCZOS); new = Image.open(f"draw/base-{base}/x.png").convert("RGBA")
def mixed(f, m, k):
    m = np.asarray(m.resize(f.size, Image.LANCZOS), np.float32); f_ = np.asarray(f, np.float32); a = S.blur((m[..., 3] > 250).astype(np.float32), 3)[..., None] * k; return Image.fromarray(np.concatenate([f_[..., :3] * (1 - a) + m[..., :3] * a, f_[..., 3:]], -1).round().astype(np.uint8), "RGBA")
F = fit(new, ref); M = S.merge(F, ref); V = {"x": new, "F": F, "G": mixed(F, M, .3), "H": mixed(F, M, .5)}; print("ОБРАЗЕЦ", i, K, base, "силуэт до", round(A.mask_like(ref, new), 2), "после", round(A.mask_like(ref, F), 2), {t: c.size for t, c in V.items()}); J = []
A.photo_queue = lambda *a, **k: [raw]
for t, c in V.items():
    c.save(f"o/{t}.png"); J.append(t); A.fish_cut = lambda q, c=c: c
    for l in ("whole", "rise") if t != "x" else ():
        A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{t}{l}_scene.jpg", "wb").write(b)
json.dump(J, open("o/jobs.json", "w"))
