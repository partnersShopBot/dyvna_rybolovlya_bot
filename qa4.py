#!/usr/bin/env python3
"""Отбор, третий круг: рыба ищется детектором, снимок обрезается до одной рыбы, маску isnet проверяет BiRefNet. Наружу — только числа."""
import io, json, math, os, re, sys, time
import numpy as np, torch
from PIL import Image, ImageOps
sys.argv = [sys.argv[0], sys.argv[1]]; key = sys.argv[1]
src = open("qa1.py", encoding="utf-8").read(); exec(compile(src[:src.index("ALL = json.load(")], "qa1", "exec"))   # общие функции первого шага
torch.set_num_threads(4); LIMIT3 = int(os.environ.get("LIMIT3", "150")); DONE = set(json.load(open("done.json")).get(key, [])) | set(json.load(open("taken3.json")).get(key, []))
from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
mid = "IDEA-Research/grounding-dino-tiny"; pr = AutoProcessor.from_pretrained(mid); dm = AutoModelForZeroShotObjectDetection.from_pretrained(mid).eval()
def det(im, text, thr):
    with torch.no_grad(): inp = pr(images=im, text=text, return_tensors="pt"); r = pr.post_process_grounded_object_detection(dm(**inp), inp.input_ids, threshold=thr, text_threshold=.2, target_sizes=[im.size[::-1]])[0]
    return sorted([(float(s), str(l), [float(v) for v in b]) for s, l, b in zip(r["scores"], r.get("text_labels", r["labels"]), r["boxes"])], reverse=True)
def inter(a, b): w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1]); return max(0, w) * max(0, h)
ar_ = lambda b: (b[2] - b[0]) * (b[3] - b[1])
ALL = json.load(open("top/index.json"))[key]; P = lambda r, k: r["p"].get(k, 0)
OK_ = lambda r: P(r, "draw") < .4 and P(r, "food") < .4 and P(r, "museum") < .4 and P(r, "map") < .3 and P(r, "land") < .7 and P(r, "boat") < .7 and P(r, "eggs") < .5 and P(r, "hand") < .8
rows = [r for r in ALL if r["title"] not in DONE and (P(r, "draw") < .6 and P(r, "map") < .6 if os.environ.get("RELAX") == "2" else not OK_(r) and P(r, "draw") < .6 and P(r, "map") < .6 if os.environ.get("RELAX") else OK_(r))]      # RELAX — те, до которых в прошлый раз не дошло
rows.sort(key=lambda r: -(r["score"] + .5 * (P(r, "aqua") + P(r, "under") + P(r, "plain") + P(r, "dead")) - .4 * P(r, "hand"))); print("третий круг:", key, "всего", len(ALL), "смотрю", min(len(rows), LIMIT3)); rows = rows[:LIMIT3]
os.makedirs("w", exist_ok=True); out = []; meta = {}; why = {}; t0 = time.time(); n = 0
def no(k): why[k] = why.get(k, 0) + 1
for r in rows:
    if time.time() - t0 > 3000: print("время вышло"); break
    url = r["thumb"].replace("/500px-", "/1920px-") if r["w"] > 1920 else r["url"]; b = get(url)
    if not b: no("не скачалось"); continue
    try: im = ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert("RGB")
    except Exception: no("не открылось"); continue
    try:
        W, H = im.size; small = im.copy(); small.thumbnail((1000, 1000)); k = W / small.size[0]; D = det(small, "fish. human hand. person.", .28); fb = [(s, [v * k for v in b]) for s, l, b in D if "fish" in l]; hb = [(s, [v * k for v in b]) for s, l, b in D if "hand" in l or "person" in l]
        good = []
        for s, b in fb:
            L = max(b[2] - b[0], b[3] - b[1]); Lo = L * r["w"] / W
            if s < .3 or Lo < 640 or ar_(b) > .93 * W * H and len(fb) > 1: continue
            if b[0] < 3 or b[1] < 3 or b[2] > W - 3 or b[3] > H - 3: continue                      # край кадра
            if any(inter(b, o) > .35 * min(ar_(b), ar_(o)) and ar_(o) < .85 * ar_(b) for _, o in fb if o is not b): continue   # внутри рамки ещё одна рыба
            if any(inter(b, o) > .6 * ar_(o) or inter(b, o) > .5 * ar_(b) for hs, o in hb if hs > .4): continue
            good.append((s, b, L, Lo))
        if not good: no("нет целой одиночной рыбы"); continue
        for s, b, L, Lo in sorted(good, key=lambda g: -g[2])[:2]:
            use = url; I = im; kk = 1.
            if L < 1000 and r["w"] > 3840:                                                          # рыба мелкая, но оригинал большой
                bb = get(r["thumb"].replace("/500px-", "/3840px-"))
                if bb: I = ImageOps.exif_transpose(Image.open(io.BytesIO(bb))).convert("RGB"); kk = I.size[0] / W; use = r["thumb"].replace("/500px-", "/3840px-")
            if L * kk < 640: no("мелкая"); continue
            m = .10 * L; hard = False; c = [max(0, b[0] - m) / W, max(0, b[1] - m) / H, min(W, b[2] + m) / W, min(H, b[3] + m) / H]; c = [round(v, 4) for v in c]; w_, h_ = I.size; C = I.crop((round(c[0] * w_), round(c[1] * h_), round(c[2] * w_), round(c[3] * h_)))
            C1 = C.copy(); C1.thumbnail((1280, 1280)); A = seg("isnet", C1); a = A > 128; B = seg("biref", C1); bb = B > 128; hard = iou(a, bb) < .955; info = (r["title"][5:60], round(iou(a, bb), 3))
            if hard: A = B
            a0 = a; a = bb if hard else a; ar = float(a.mean())
            if ar < .06 or ar > .85: no("площадь"); continue
            big, mm = largest(a); edge = float((mm[0].sum() + mm[-1].sum() + mm[:, 0].sum() + mm[:, -1].sum()) / (2 * sum(mm.shape)))
            if big < .96: no("несколько кусков"); print("  мимо", info, "куски", round(big, 3)); continue
            if edge > .008: no("обрезана краем"); print("  мимо", info, "край", round(edge, 4)); continue
            if hard and iou(a0, bb) < .55: no("модели совсем разошлись"); print("  мимо", info); continue
            sh = shape(mm)
            if sh["body"] < 1.7: no("не рыба сбоку"); continue
            q2 = iou(a0, bb); soft = float(((A > 40) & (A < 215)).sum() / max(1, mm.sum())); U = seg("u2net", C1); q = iou(bb if hard else a, U > 128)
            px = np.asarray(C1)[mm]; lum = px @ np.array([.2126, .7152, .0722]); ys, xs = np.nonzero(mm); th = math.radians(sh["ang"]); dd = -(xs - xs.mean()) * math.sin(th) + (ys - ys.mean()) * math.cos(th); sh["cs"] = round(float(lum[dd > 0].mean() - lum[dd < 0].mean()))
            C1.save(f"w/{n:03d}.jpg", quality=92); f = dict(sh); f["m"] = "b" if hard else ""; print("ТРУДНЫЙ" if hard else "ЛЁГКИЙ", info, "u2net", round(q, 3), "край", round(soft, 3)); f["Lrel"] = round(sh["L"] / C1.size[0] * (c[2] - c[0]), 4)
            out.append(dict(i=n, title=r["title"], w=r["w"], h=r["h"], c=c, use=use, q=round(q, 3), q2=round(q2, 3), area=round(ar, 3), big=round(big, 4), soft=round(soft, 3), lum=round(float(lum.mean())), blown=round(float((px.min(1) > 250).mean()), 3), dark=round(float((lum < 12).mean()), 3), sat=round(float((px.max(1) - px.min(1)).mean())), score=r["score"], **f)); meta[n] = r; n += 1
    except Exception as e: no("ошибка " + type(e).__name__ + str(e)[:40])
json.dump(dict(rows=out, meta={i: {k: r.get(k) for k in ("title", "lic", "licurl", "artist", "credit", "attr", "desc", "page", "url", "thumb", "user", "p", "date")} for i, r in meta.items()}), open("w/qa1.json", "w"), ensure_ascii=False)
print(f"ИТОГ1 {key}: снимков {len(rows)}, вырезок {len(out)}, отсев {why}, {round(time.time() - t0)} с")
