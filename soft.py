#!/usr/bin/env python3
"""Слияние, где детали рисунка смягчены (без штрихов и контура), а резкая фактура — с картинки модели. Наружу — числа. soft.py <номер образца> <высота> <основа>"""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools(); fc = A.fish_cut
import numpy as np
from PIL import Image
i, K, base = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3]; os.makedirs("o", exist_ok=True); p = json.load(open("arts4.json"))["sabrefish"][i]; raw = dict(p); raw.pop("art"); A.restart_clock(); ref = fc(raw); ref = ref.resize((ref.size[0], round(ref.size[1] * K)), Image.LANCZOS); new = Image.open(f"draw/base-{base}/x.png").convert("RGBA"); print("ОБРАЗЕЦ", i, K, base)
def mix(new, ref, r=.022, keep=.9, skin=1.2, chroma=.5, dull=2., edge=0, cap=.07, W=940):
    w = W; h = round(w * ref.size[1] / ref.size[0]); p, d = (np.asarray(x.resize((w, h), Image.LANCZOS), np.float32) / 255 for x in (ref, new)); pa, da = p[..., 3], d[..., 3]; pc, dc = p[..., :3], d[..., :3]
    even = lambda c, m, x: S.blur(c * m[..., None], x) / np.maximum(S.blur(m, x), 1e-3)[..., None]; R = r * w; pc = even(pc, pa, dull)
    k = np.clip(S.blur(da, R) * 2.5 - .25, 0, 1)[..., None]; b = even(dc, da, R) * k + even(dc, da, 4 * R) * (1 - k)
    pb = even(pc, pa, R); lp, lb = pc @ S.LUM, pb @ S.LUM; det = .3 * np.tanh((lp - lb) / .3); col = (pc - lp[..., None]) - (pb - lb[..., None])
    if edge: det = np.where(det < 0, det * np.clip((S.blur(pa, edge) - .5) / .45, 0, 1), det)                                                     # тёмный контур тушью по краю тела гасится
    ld = dc @ S.LUM; near = lambda x: S.blur(ld * da, x) / np.maximum(S.blur(da, x), 1e-3); fine = np.clip(ld - near(2.6), -cap, cap) * (S.blur(da, 3) > .98) * np.clip(1.6 - 9 * S.blur(np.abs(ld - near(7)), 5), 0, 1) * np.clip(1 - 5 * S.blur(np.abs(det), 3), .25, 1)
    out = np.clip(b + keep * det[..., None] + chroma * col + skin * fine[..., None], 0, 1); return Image.fromarray(np.dstack([out * 255, pa * 255]).round().astype(np.uint8), "RGBA")
V = {"s2": dict(dull=2.), "s3": dict(dull=3.2, edge=9), "s4": dict(dull=2., keep=.6, edge=9), "s5": dict(dull=4.5, edge=14, skin=1.5), "s6": dict(dull=3.2, keep=.7, chroma=.2, edge=9, r=.03)}; J = []
A.photo_queue = lambda *a, **k: [raw]
for t, kw in V.items():
    c = mix(new, ref, **kw); c.save(f"o/{t}.png"); J.append(t); A.fish_cut = lambda q, c=c: c
    for l in ("whole", "rise"):
        A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{t}{l}_scene.jpg", "wb").write(b)
json.dump(J, open("o/jobs.json", "w"))
