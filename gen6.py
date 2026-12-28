#!/usr/bin/env python3
"""Чехоня на Cloudflare: образец — свободное фото вяленой рыбы, модель «оживляет» её; потом подгонка под линию спины и брюха точного рисунка и примесь его деталей. Без Telegram. Наружу — числа.
gen6.py <запрос i|m> <сколько> <предел нейронов> <метка>"""
import io, json, os, sys, time
import autopost as A
T0 = time.time(); WAIT = 80; var, N, CAP, TAG = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; os.makedirs("o", exist_ok=True); S, model = A.fish_tools()
import numpy as np
from PIL import Image
from fit import fit
say = lambda *a: print(*a, flush=True); spent = lambda: round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())); L = json.load(open("arts4.json"))["sabrefish"]; src = open("cpu_gen.py", encoding="utf-8").read()
import re
PR = {k: re.search(r'"%s": "!([^"]+)"' % k, src).group(1) for k in ("h", "i", "m")}
def cutout(i, K): raw = dict(L[i]); raw.pop("art"); A.restart_clock(); c = fc(raw); return c.resize((c.size[0], round(c.size[1] * K)), Image.LANCZOS)
def sample(cut):
    w, h = cut.size; k = min(.9 * 508 / w, .84 * 380 / h); c = cut.resize((round(w * k), round(h * k)), Image.LANCZOS); g = Image.new("RGB", (508, 380), (104, 128, 118)); g.paste(c, ((508 - c.size[0]) // 2, (380 - c.size[1]) // 2), c); b = io.BytesIO(); g.save(b, "JPEG", quality=95); return b.getvalue()
def mixed(f, m, k):
    m = np.asarray(m.resize(f.size, Image.LANCZOS), np.float32); f_ = np.asarray(f, np.float32); a = S.blur((m[..., 3] > 250).astype(np.float32), 3)[..., None] * k; return Image.fromarray(np.concatenate([f_[..., :3] * (1 - a) + m[..., :3] * a, f_[..., 3:]], -1).round().astype(np.uint8), "RGBA")
fc = A.fish_cut; dry = cutout(4, 1.14); refs = {"b": cutout(1, .78), "l": cutout(3, 1.)}; files = {"input_image_0": ("a.jpg", sample(dry), "image/jpeg")}
if var == "m": files["input_image_1"] = ("b.jpg", sample(cutout(0, .78)), "image/jpeg")
raw = dict(L[0]); raw.pop("art"); A.photo_queue = lambda *a, **k: [raw]; J = []; M = "@cf/black-forest-labs/flux-2-klein-4b"
def scenes(t, c, ls):
    keep = {k: os.environ.pop(k, None) for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN")}; A.fish_cut = lambda q: c
    for l in ls:
        A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{t}{l}_scene.jpg", "wb").write(b)
    os.environ.update({k: v for k, v in keep.items() if v}); A.fish_cut = fc
for n in range(N):
    if spent() + 118 > CAP: say("предел"); break
    img = None
    while time.time() - T0 < WAIT * 60:
        A.restart_clock(); A.FAILED.clear()
        try: img = A.paint(M, PR[var], files, 200, (1024, 768)); break
        except Exception as e: say("жду", time.strftime("%H:%M:%S", time.gmtime()), str(e)[:90] if "daily free" not in str(e) else "лимит"); time.sleep(100)
    if not img: say("НЕ НАРИСОВАНО", n); break
    im = Image.open(io.BytesIO(img)).convert("RGB"); c, q = S.cut_fish(im, model(""), "R", 0); t = f"x{n}"; c.save(f"o/{t}.png"); J.append(t); say("НАРИСОВАНО", TAG, n, time.strftime("%H:%M:%S", time.gmtime()), "запрос", var, c.size, q, "длина к высоте", round(c.size[0] / c.size[1], 2), "силуэт к вяленой", round(A.mask_like(dry, c), 2), {k: round(A.mask_like(r, c), 2) for k, r in refs.items()}, "нейронов", spent())
    for k, r in refs.items(): F = fit(c, r); H = mixed(F, S.merge(F, r), .5); u = f"{t}{k}"; H.save(f"o/{u}.png"); J.append(u); say("   подгонка", k, H.size, round(A.mask_like(r, H), 2)); scenes(u, H, ("whole",))
json.dump(J, open("o/jobs.json", "w")); say("нейронов всего", spent())
