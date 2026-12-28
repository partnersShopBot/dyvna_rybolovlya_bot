#!/usr/bin/env python3
"""Чехоня: глаз не должен двоиться. n — в голове примеси нет; e — голова рисунка сдвинута так, чтобы его глаз лёг на глаз модели, внутри глаза примеси нет. Наружу — числа. headtest.py <метка>"""
import glob, json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools(); fc = A.fish_cut
import numpy as np
from PIL import Image
from eyefind import find
os.makedirs("o", exist_ok=True); L = json.load(open("arts4.json"))["sabrefish"]; raw = dict(L[3]); raw.pop("art"); A.restart_clock(); ref = fc(raw); A.photo_queue = lambda *a, **k: [raw]; J = []; EX = raw["eye"][0]
def along(im, knots):
    """Сдвиг по длине: knots — (где должно быть, откуда взять)."""
    a = np.asarray(im, np.float32); a = np.concatenate([a[..., :3] * a[..., 3:] / 255, a[..., 3:]], -1); w = a.shape[1]; o, s = zip(*knots); x = np.interp(np.linspace(0, 1, w), o, s); r = max(1, w // 80); x = np.convolve(np.pad(x, r, "edge"), np.ones(2 * r + 1) / (2 * r + 1), "valid") * (w - 1); x0 = np.clip(np.floor(x).astype(int), 0, w - 2); f = (x - x0)[None, :, None]; b = a[:, x0] * (1 - f) + a[:, x0 + 1] * f
    return Image.fromarray(np.concatenate([np.clip(b[..., :3] / np.maximum(b[..., 3:], 1) * 255, 0, 255), b[..., 3:]], -1).round().astype(np.uint8), "RGBA")
def blend(f, m, a): m = np.asarray(m.resize(f.size, Image.LANCZOS), np.float32); d = np.asarray(f, np.float32); a = (S.blur((m[..., 3] > 250).astype(np.float32), 3) * a)[..., None]; return Image.fromarray(np.concatenate([d[..., :3] * (1 - a) + m[..., :3] * a, d[..., 3:]], -1).round().astype(np.uint8), "RGBA")
for g in sorted(glob.glob(f"cf/cf-{sys.argv[1]}/x?.png")):
    n = os.path.basename(g)[1]; c = Image.open(g).convert("RGBA"); F = S.fit(c, ref); w, h = F.size; X = np.linspace(0, 1, w)[None]; Y = np.linspace(0, 1, h)[:, None]; e = find(F, .88, .985); V = {}
    head = np.clip((.845 - X) / .08, 0, 1) * np.ones((h, 1)); M = S.merge(F, ref); V["n"] = blend(F, M, .5 * head); V["N"] = blend(F, M, .7 * head)
    r2 = along(ref, [(0, 0), (.72, .72), (e[0], EX), (1, 1)]); hole = 1 - np.clip((.046 - np.hypot(X - e[0], (Y - e[1]) * h / w)) / .012, 0, 1); M2 = S.merge(F, r2); V["e"] = blend(F, M2, .5 * hole); V["E"] = blend(F, M2, .7 * hole)
    print("ГОЛОВА", sys.argv[1], n, "глаз", [round(float(v), 3) for v in e], flush=True)
    for t, H in V.items():
        u = t + n; H.save(f"o/{u}.png"); J.append(u); A.fish_cut = lambda q, c=H: c
        for l in ("whole",): A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{u}{l}_scene.jpg", "wb").write(b)
json.dump(J, open("o/jobs.json", "w"))
