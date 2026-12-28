#!/usr/bin/env python3
"""Совпадает ли глаз на картинке модели с глазом точного рисунка (после подгонки), и не двоится ли он в готовой рыбе. Наружу — числа."""
import glob, json, os, torch
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
from PIL import Image
from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
mid = "IDEA-Research/grounding-dino-tiny"; pr = AutoProcessor.from_pretrained(mid); dm = AutoModelForZeroShotObjectDetection.from_pretrained(mid).eval()
def det(c, thr=.15):
    p = int(.04 * max(c.size)); g = Image.new("RGB", (c.size[0] + 2 * p, c.size[1] + 2 * p), (118, 134, 130)); g.paste(c, (p, p), c); h = g.crop((int(g.size[0] * .68), 0, g.size[0], g.size[1])); z = 900 / h.size[0]; h = h.resize((900, round(h.size[1] * z)), Image.LANCZOS)      # только голова, крупно
    with torch.no_grad(): inp = pr(images=h, text="fish eye.", return_tensors="pt"); r = pr.post_process_grounded_object_detection(dm(**inp), inp.input_ids, threshold=thr, text_threshold=.15, target_sizes=[h.size[::-1]])[0]
    out = []
    for s, b in sorted(zip(r["scores"].tolist(), r["boxes"].tolist()), reverse=True):
        x, y, d = ((b[0] + b[2]) / 2 / z + int(g.size[0] * .68) - p) / c.size[0], ((b[1] + b[3]) / 2 / z - p) / c.size[0], (b[2] - b[0]) / z / c.size[0]                                      # всё в долях ДЛИНЫ рыбы
        if d < .12 and all(abs(x - q[0]) + abs(y - q[1]) > .012 for q in out): out.append((round(x, 3), round(y, 3), round(d, 3), round(s, 2)))
    return out[:4]
raw = dict(json.load(open("arts4.json"))["sabrefish"][3]); raw.pop("art"); A.restart_clock(); ref = A.fish_cut(raw); print("ГЛАЗ рисунка", det(ref), "по списку", raw["eye"], ref.size, flush=True)
for f in sorted(glob.glob("cf/cf-?/x?.png")):
    c = Image.open(f).convert("RGBA"); F = S.fit(c, ref); e = det(F); r = det(ref.resize((F.size[0], round(F.size[0] * ref.size[1] / ref.size[0])), Image.LANCZOS)); n = f.split("cf-")[1][:4]
    print("ГЛАЗ", n, "у модели", e[:1], "у рисунка", r[:1], "сдвиг, доли длины", (round(e[0][0] - r[0][0], 3), round(e[0][1] - r[0][1], 3)) if e and r else None, "| в готовой .5", det(S.refine(c, ref, .5)), "| .65", det(S.refine(c, ref, .65)), flush=True)
