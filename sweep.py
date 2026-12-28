#!/usr/bin/env python3
"""Сколько деталей точного рисунка примешивать к картинке Cloudflare (рисунок Линнея). Наружу — числа. sweep.py <метка артефакта>"""
import glob, json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools(); fc = A.fish_cut
import numpy as np
from PIL import Image
from fit import fit
def mixed(f, m, k):
    m = np.asarray(m.resize(f.size, Image.LANCZOS), np.float32); f_ = np.asarray(f, np.float32); a = S.blur((m[..., 3] > 250).astype(np.float32), 3)[..., None] * k; return Image.fromarray(np.concatenate([f_[..., :3] * (1 - a) + m[..., :3] * a, f_[..., 3:]], -1).round().astype(np.uint8), "RGBA")
os.makedirs("o", exist_ok=True); L = json.load(open("arts4.json"))["sabrefish"]; raw = dict(L[3]); raw.pop("art"); A.restart_clock(); ref = fc(raw); A.photo_queue = lambda *a, **k: [raw]; J = []
for f in sorted(glob.glob(f"cf/cf-{sys.argv[1]}/x?.png")):
    n = os.path.basename(f)[1]; c = Image.open(f).convert("RGBA"); F = fit(c, ref); M = S.merge(F, ref)
    for t, k in (("s", .65), ("t", .8)):
        H = mixed(F, M, k); u = f"{t}{n}"; H.save(f"o/{u}.png"); J.append(u); A.fish_cut = lambda q, c=H: c
        for l in ("whole", "rise"): A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{u}{l}_scene.jpg", "wb").write(b)
json.dump(J, open("o/jobs.json", "w")); print("вырезки", J)
