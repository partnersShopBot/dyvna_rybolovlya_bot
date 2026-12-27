#!/usr/bin/env python3
"""Почему не прошли свободные снимки известных авторов (живые рыбы, общественное достояние). Наружу — числа и причины."""
import io, json, math, os, re, sys, time
sys.argv = [sys.argv[0], "bream"]
import numpy as np
from PIL import Image, ImageOps
src = open("qa1.py", encoding="utf-8").read(); exec(compile(src[:src.index("ALL = json.load(")], "qa1", "exec"))
import harvest_fn as H, torch
from qa1_common import LAT
from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
mid = "IDEA-Research/grounding-dino-tiny"; pr = AutoProcessor.from_pretrained(mid); dm = AutoModelForZeroShotObjectDetection.from_pretrained(mid).eval()
def det(im, text, thr):
    with torch.no_grad(): inp = pr(images=im, text=text, return_tensors="pt"); r = pr.post_process_grounded_object_detection(dm(**inp), inp.input_ids, threshold=thr, text_threshold=.2, target_sizes=[im.size[::-1]])[0]
    return sorted([(float(s), str(l), [float(v) for v in b]) for s, l, b in zip(r["scores"], r.get("text_labels", r["labels"]), r["boxes"])], reverse=True)
CZ = {"cejn velk": "bream", "candát": "zander", "okoun": "perch", "štika": "northern_pike", "sumec": "wels_catfish", "kapr": "common_carp", "plotice": "roach", "lín obecn": "tench", "bolen": "asp", "jelec tlou": "chub", "jelec jesen": "ide", "perlín": "rudd", "úhoř": "eel", "mník": "burbot", "parma": "barbel", "podoustev": "vimba", "lipan": "grayling", "cejnek": "white_bream", "ježdík": "ruffe", "ouklej": "bleak", "karas": "silver_crucian"}
T = []
for u, rx in (("Karelj", r"Vltava"), ("Pohled 111", r"Sázava|Czech Republic|cm\.jpg|" + "|".join(CZ)), ("George Chernilevsky", r"G\d+\b"), ("Ellicrum", r"Vltava")):
    c = {}; k = 0
    while k < 40:
        d = H.api(action="query", list="allimages", aiuser=u, aisort="timestamp", ailimit="500", **c); k += 1
        T += [x["title"] for x in d.get("query", {}).get("allimages", []) if re.search(rx, x["title"], re.I)]; c = d.get("continue") or {}
        if not c: break
    print("автор", u, "файлов подходящих", len(T), flush=True)
def sp(t):
    l = t.lower()
    for k, v in LAT.items():
        if v.lower() in l or (k == "asp" and "aspius aspius" in l) or (k == "rudd" and "scardinius" in l) or (k == "chub" and "leuciscus cephalus" in l): return k
    return next((v for k, v in CZ.items() if k in l), None)
W_ = [(t, sp(t)) for t in dict.fromkeys(T)]; W_ = [(t, s) for t, s in W_ if s]; M = {m["title"]: m for m in H.info([t for t, _ in W_])}; print("рыб нужных видов:", len(W_), flush=True)
t0 = time.time()
for t, s in sorted(W_, key=lambda x: x[1]):
    r = M.get(t)
    if not r or not re.match(r"public domain|cc0|pd", r["lic"], re.I): continue
    if time.time() - t0 > 3300: print("время вышло"); break
    b = H.get(r["thumb"].replace("/500px-", "/1920px-") if r["w"] > 1920 else r["url"], raw=True)
    if not b: print(s, t, "не скачалось"); continue
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert("RGB"); W, Hh = im.size; small = im.copy(); small.thumbnail((1000, 1000)); k = W / small.size[0]; D = [(round(c, 2), [round(v * k) for v in bb]) for c, l, bb in det(small, "fish.", .28) if "fish" in l][:4]
    C = im.copy(); C.thumbnail((1280, 1280)); A = seg("isnet", C) > 128; B = seg("biref", C) > 128; f = lambda m: (lambda big, mm: (round(big, 3), round(float((mm[0].sum() + mm[-1].sum() + mm[:, 0].sum() + mm[:, -1].sum()) / (2 * sum(mm.shape))), 4), round(float(m.mean()), 3)))(*largest(m))
    print("ОСОБЫЙ", s, "|", t[5:70], "|", r["w"], "x", r["h"], r["lic"], "| рыб", len(D), [(c, [round(b_[0] / W, 2), round(b_[1] / Hh, 2), round(b_[2] / W, 2), round(b_[3] / Hh, 2)]) for c, b_ in D], "| isnet кусок/край/доля", f(A), "| biref", f(B), "| совпадение", round(iou(A, B), 3), flush=True)
