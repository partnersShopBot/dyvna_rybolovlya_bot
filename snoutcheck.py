#!/usr/bin/env python3
"""Не срезала ли маска морду или хвост: рамка рыбы, рта и пальцев на ИСХОДНОМ фото (Grounding DINO) против маски бота. Наружу — числа. snoutcheck.py <часть> <частей>"""
import io, json, math, os, sys, torch
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
import numpy as np
from PIL import Image, ImageOps
from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
mid = "IDEA-Research/grounding-dino-base"; pr = AutoProcessor.from_pretrained(mid); dm = AutoModelForZeroShotObjectDetection.from_pretrained(mid).eval()
def det(im, text, thr=.2):
    z = min(1., 1333 / max(im.size)); h = im.resize((round(im.size[0] * z), round(im.size[1] * z)), Image.LANCZOS) if z < 1 else im
    with torch.no_grad(): inp = pr(images=h, text=text, return_tensors="pt"); r = pr.post_process_grounded_object_detection(dm(**inp), inp.input_ids, threshold=thr, text_threshold=.15, target_sizes=[h.size[::-1]])[0]
    return sorted(((round(s, 2), [v / z for v in b]) for s, b in zip(r["scores"].tolist(), r["boxes"].tolist())), reverse=True)
def iou(a, b): w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]); i = max(0, w) * max(0, h); return i / max(1, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)
n, N = int(sys.argv[1]), int(sys.argv[2]); D = json.load(open("fish.json", encoding="utf-8")); L = [(k, p) for k, v in D.items() for p in v][n::N]
for k, p in L:
    try:
        A.restart_clock(); im = None
        for u in (p["u"], p["u"].replace("/original.", "/large.")):
            try: im = ImageOps.exif_transpose(Image.open(io.BytesIO(A.http("GET", u, {"User-Agent": A.UA}, timeout=60, tries=2, budget=400)[1]))).convert("RGB"); break
            except Exception as e: er = e
        if im is None: raise er
        W, H = im.size; c = [round(v * (W, H)[i % 2]) for i, v in enumerate(p.get("c") or [0, 0, 1, 1])]; cr = im.crop(c); a = S.mask_of(cr, model(p.get("m", ""))); keep, _ = S.main_piece(a > .5); m = (a * np.clip(keep * 1.2, 0, 1)) > .5; ys, xs = np.nonzero(m); xs, ys = xs + c[0], ys + c[1]; bb = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        t = math.radians(p.get("t") or 0); sg = 1 if p["h"] == "R" else -1; d = (sg * math.cos(t), sg * math.sin(t)); q = xs * d[0] + ys * d[1]; i = int(q.argmax()); tip = (int(xs[i]), int(ys[i])); ln = float(q.max() - q.min())
        F = [(iou(b, bb), s, b) for s, b in det(im, "a fish.")]; f = max(F) if F else None; o = {"key": k, "f": p["f"][:46], "голова": p["h"], "наклон": p.get("t"), "рамка": None}
        if f: b = f[2]; o["рамка"] = round(f[0], 2); o["нос за маской"] = round((b[2] - bb[2] if sg > 0 else bb[0] - b[0]) / ln, 3); o["хвост за маской"] = round((bb[0] - b[0] if sg > 0 else b[2] - bb[2]) / ln, 3); o["верх"] = round((bb[1] - b[1]) / ln, 3); o["низ"] = round((b[3] - bb[3]) / ln, 3)
        r = .24 * ln; hc = (max(0, tip[0] - r - d[0] * r * .55), max(0, tip[1] - r - d[1] * r * .55), min(W, tip[0] + r - d[0] * r * .55), min(H, tip[1] + r - d[1] * r * .55)); h = im.crop(tuple(map(int, hc))); z = 1000 / max(h.size); h = h.resize((round(h.size[0] * z), round(h.size[1] * z)), Image.LANCZOS)
        full = np.zeros((H, W), bool); full[ys, xs] = True
        for name, text, thr in (("рот", "fish mouth.", .25), ("глаз", "fish eye.", .25), ("рука", "hand. finger.", .3), ("крючок", "hook. fishing line. lure.", .3)):
            e = det(h, text, thr)[:2]; R = []
            for s, b in e:
                b = [b[0] / z + int(hc[0]), b[1] / z + int(hc[1]), b[2] / z + int(hc[0]), b[3] / z + int(hc[1])]; x0, y0, x1, y1 = (int(max(0, v)) for v in b)
                far = max((x * d[0] + y * d[1]) for x in (b[0], b[2]) for y in ((b[1] + b[3]) / 2,)); R.append({"p": s, "вперёд маски": round((far - float(q.max())) / ln, 3), "в маске": round(float(full[y0:y1 + 1, x0:x1 + 1].mean()), 2), "до носа": round((float(q.max()) - ((b[0] + b[2]) / 2 * d[0] + (b[1] + b[3]) / 2 * d[1])) / ln, 3), "ширина": round((b[2] - b[0]) / ln, 3)})
            o[name] = R
        print("МОРДА " + json.dumps(o, ensure_ascii=False), flush=True)
    except Exception as e: print("МОРДА " + json.dumps({"key": k, "f": p["f"][:46], "ошибка": repr(e)[:200]}, ensure_ascii=False), flush=True)
