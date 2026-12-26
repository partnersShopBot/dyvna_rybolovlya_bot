#!/usr/bin/env python3
"""Отбор снимков, шаг 1: вырезка рыбы тремя моделями и проверка формы. Наружу — только числа."""
import json, math, os, re, sys, time, urllib.request
import numpy as np, onnxruntime as ort
from PIL import Image, ImageOps
Image.MAX_IMAGE_PIXELS = None
key = sys.argv[1]; LIMIT = int(os.environ.get("LIMIT", "110")); UA = "DyvnaRybolovlyaBot/1.0 (https://github.com/partnersShopBot/dyvna_rybolovlya_bot)"
REL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
CFG = {"isnet": ("isnet-general-use.onnx", 1024, (.5, .5, .5), (1, 1, 1), 0), "u2net": ("u2net.onnx", 320, (.485, .456, .406), (.229, .224, .225), 0),
       "biref": ("BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx", 1024, (.485, .456, .406), (.229, .224, .225), 1)}
S = {}
def get(url, tries=5):
    for i in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=90).read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 404): return None
            time.sleep(min(60, int(e.headers.get("Retry-After") or 0) or 4 * (i + 1)))
        except Exception: time.sleep(3 * (i + 1))
def sess(n):
    if n not in S:
        f = "/tmp/" + CFG[n][0]
        if not os.path.exists(f): open(f, "wb").write(get(REL + CFG[n][0]))
        o = ort.SessionOptions(); o.intra_op_num_threads = 4; o.enable_cpu_mem_arena = False; o.enable_mem_pattern = False
        S[n] = ort.InferenceSession(f, o, providers=["CPUExecutionProvider"])
    return S[n]
def seg(n, im):
    _, k, mean, std, sig = CFG[n]; a = np.asarray(im.resize((k, k), Image.LANCZOS), np.float32); a = (a / max(a.max(), 1e-6) - np.float32(mean)) / np.float32(std); s = sess(n)
    y = s.run(None, {s.get_inputs()[0].name: a.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    if sig: y = 1 / (1 + np.exp(-y))
    y = (y - y.min()) / (y.max() - y.min() + 1e-6); return np.asarray(Image.fromarray((y * 255).astype(np.uint8)).resize(im.size, Image.LANCZOS))
def iou(a, b): return float((a & b).sum() / max(1, (a | b).sum()))
def largest(m):
    """Доля самого большого куска маски и сам кусок (на уменьшенной копии)."""
    from scipy import ndimage as nd
    l, n = nd.label(m)
    if not n: return 0., m
    c = np.bincount(l.ravel())[1:]; k = int(c.argmax()) + 1; return float(c.max() / c.sum()), l == k
def shape(m):
    ys, xs = np.nonzero(m); H, W = m.shape; p = np.stack([xs, ys], 1).astype(float); c = p.mean(0); q = p - c; ev, V = np.linalg.eigh(np.cov(q[:: max(1, len(q) // 40000)].T)); v = V[:, 1]; v = v if v[0] >= 0 else -v
    ang = math.degrees(math.atan2(v[1], v[0])); u = q @ v; w = q @ np.array([-v[1], v[0]]); lo, hi = np.percentile(u, .05), np.percentile(u, 99.95); L = hi - lo
    b = np.clip(((u - lo) / L * 100).astype(int), 0, 99); t = np.bincount(b, minlength=100) / (L / 100); up = np.array([-w[b == i].min() if (b == i).any() else 0 for i in range(100)]); dn = np.array([w[b == i].max() if (b == i).any() else 0 for i in range(100)])
    def tail(z):                                                          # насколько у этого конца «шейка» и за ней плавник
        i = 5 + int(np.argmin(z[5:36])); return float(z[:i + 1].max() / max(z[i], 1e-3)), i, float(z[i] / L), float(z[:i + 1].max() / L)
    a_, b_ = tail(t), tail(t[::-1]); hull = None
    try:
        from scipy.spatial import ConvexHull
        hull = float(len(p) / ConvexHull(p[:: max(1, len(p) // 20000)]).volume)
    except Exception: pass
    return dict(L=round(L), Lrel=round(L / W, 3), ratio=round(L / float((up + dn).max()), 2), body=round(L / float(np.percentile(t, 97)), 2), ang=round(ang, 1), tl=[round(x, 3) for x in a_], tr=[round(x, 3) for x in b_], thickL=round(float(t[:15].mean() / L), 3), thickR=round(float(t[-15:].mean() / L), 3), solid=round(hull or 0, 3))
ALL = json.load(open("top/index.json"))[key]; first = [r for r in ALL if r["score"] >= .3][:110]; WEAK = {"wels_catfish", "eel", "burbot", "sterlet", "weatherfish", "sabrefish", "grayling", "zander", "bream", "barbel", "ruffe", "gudgeon", "round_goby", "sturgeon", "tench", "silver_carp", "grass_carp", "salmon", "minnow"}
P = lambda r, k: r["p"].get(k, 0)
rest = [r for r in ALL if r not in first and P(r, "hand") < .55 and P(r, "draw") < .35 and P(r, "food") < .35 and P(r, "museum") < .4 and P(r, "map") < .2 and P(r, "land") < .5 and P(r, "boat") < .5 and P(r, "other") < .4 and P(r, "eggs") < .4 and P(r, "head") < .7]
rest.sort(key=lambda r: -(P(r, "dead") + P(r, "plain") + P(r, "aqua") + P(r, "under") - .5 * P(r, "hand"))); rows = (first if key in WEAK else []) + rest[:LIMIT]; print("второй круг:", key, "всего", len(ALL), "первых", len(first), "остальных", len(rest)); os.makedirs("w", exist_ok=True); out = []; why = {}
def no(k): why[k] = why.get(k, 0) + 1
t0 = time.time()
for i, r in enumerate(rows):
    if time.time() - t0 > 4200: print("время вышло на", i); break
    url = r["thumb"].replace("/500px-", "/1280px-") if r["w"] > 1280 else r["url"]; b = get(url)
    if not b: no("не скачалось"); continue
    f = f"w/{i:03d}"; open(f + ".jpg", "wb").write(b)
    try: im = ImageOps.exif_transpose(Image.open(f + ".jpg")).convert("RGB")
    except Exception: no("не открылось"); continue
    try:
        A = seg("isnet", im); U = seg("u2net", im); a, u = A > 128, U > 128; ar = float(a.mean()); q = iou(a, u)
        if ar < .02 or ar > .8: no("площадь"); continue
        if q < .94: no("модели разошлись"); continue
        big, m = largest(a); edge = float((m[0].sum() + m[-1].sum() + m[:, 0].sum() + m[:, -1].sum()) / (2 * sum(m.shape)))
        if big < .985: no("несколько кусков"); continue
        if edge > .004: no("обрезана краем"); continue
        s = shape(m)
        if s["body"] < 1.7: no("не рыба сбоку"); continue
        if s["L"] < 520: no("мелкая"); continue
        B = seg("biref", im); bb = B > 128; q2 = iou(a, bb); soft = float(((A > 40) & (A < 215)).sum() / max(1, m.sum()))
        if q2 < .95: no("третья модель разошлась"); continue
        px = np.asarray(im)[m]; lum = px @ np.array([.2126, .7152, .0722]); ys, xs = np.nonzero(m); th = math.radians(s['ang']); dd = -(xs - xs.mean()) * math.sin(th) + (ys - ys.mean()) * math.cos(th); s['cs'] = round(float(lum[dd > 0].mean() - lum[dd < 0].mean())); Image.fromarray(A).save(f + ".png")
        out.append(dict(i=i, title=r["title"], w=r["w"], h=r["h"], tw=im.size[0], th=im.size[1], q=round(q, 3), q2=round(q2, 3), area=round(ar, 3), big=round(big, 4), soft=round(soft, 3), lum=round(float(lum.mean())), blown=round(float((px.min(1) > 250).mean()), 3), dark=round(float((lum < 12).mean()), 3), sat=round(float((px.max(1) - px.min(1)).mean())), score=r["score"], **s))
    except Exception as e: no("ошибка " + type(e).__name__)
json.dump(dict(rows=out, meta={o["i"]: {k: rows[o["i"]][k] for k in ("title", "lic", "licurl", "artist", "credit", "attr", "desc", "page", "url", "thumb", "user", "p", "date")} for o in out}), open("w/qa1.json", "w"), ensure_ascii=False)
print(f"ИТОГ1 {key}: кандидатов {len(rows)}, прошли {len(out)}, отсев {why}, {round(time.time() - t0)} с")
