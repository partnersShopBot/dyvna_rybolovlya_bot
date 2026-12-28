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
from eyefind import find
bad = 0
for f in sorted(glob.glob("cf/cf-?/x?.png") + glob.glob("cf/base-*/x.png")):
    c = Image.open(f).convert("RGBA"); F = S.fit(c, ref); e = det(F); q = find(F, .88, .985); H = F.size[1] / F.size[0]; n = f.split("cf/")[1]
    d = [round(q[0] - e[0][0], 3), round(q[1] * H - e[0][1], 3)] if e else None; bad += bool(d and max(map(abs, d)) > .012)
    print("ГЛАЗ", n, "сеть", e[:2], "| мой поиск", (round(q[0], 3), round(q[1] * H, 3), round(q[2], 3)), "| расхождение", d, flush=True)
print("ГЛАЗ расхождений больше .012:", bad)
for i in (0, 1, 3):
    raw = dict(json.load(open("arts4.json"))["sabrefish"][i]); raw.pop("art"); A.restart_clock(); r = A.fish_cut(raw); q = find(r, .88, .985); print("ГЛАЗ рисунок", i, "сеть", det(r)[:1], "| мой поиск", (round(q[0], 3), round(q[1] * r.size[1] / r.size[0], 3), round(q[2], 3)), flush=True)
