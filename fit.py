"""Поправка формы: рисунок модели плавно подгоняется под линию спины и брюха точного рисунка; фактура и свет остаются как на фото."""
import sys
import numpy as np
from PIL import Image
import scene as S

def body(a, n=400, deg=6):
    """Линии спины и брюха без плавников (доли высоты вырезки) и участок, где они надёжны. Плавники торчат наружу: точки снаружи плавной линии отбрасываются, линия проводится заново."""
    m = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((n, 400), Image.BILINEAR)) > 127; x = np.linspace(-1, 1, n); out = []
    for v, sgn in ((m.argmax(0), 1), (400 - m[::-1].argmax(0), -1)):
        v = v.astype(np.float64) / 400; ok = (m.sum(0) > 6) & (np.arange(n) > .17 * n) & (np.arange(n) < .985 * n)
        for lim in (.06, .035, .02, .014, .012, .012):
            c = np.polynomial.Polynomial.fit(x[ok], v[ok], deg, domain=[-1, 1]); e = (c(x) - v) * sgn; ok &= e < lim                       # e > 0 — точка снаружи тела
        out.append(c(x))
    return out

def fit(new, ref, limit=.14):
    w = new.size[0]; h = round(w * ref.size[1] / ref.size[0]); d = np.asarray(new.resize((w, h), Image.LANCZOS), np.float32) / 255; ra = np.asarray(ref.getchannel("A").resize((w, h), Image.LANCZOS), np.float32) / 255
    (tn, bn), (tr, br) = body(d[..., 3]), body(ra); n = 400; hold = np.arange(n); hold = np.clip(hold, .17 * n, .985 * n).astype(int)              # у хвоста и на самом кончике морды сдвиг такой же, как рядом
    tn, bn, tr, br = (v[hold] for v in (tn, bn, tr, br)); dt, db = np.clip(tr - tn, -limit, limit), np.clip(br - bn, -limit, limit); tail = np.clip((np.arange(n) / n - .05) / .15, 0, 1); mid = (dt + db) / 2; dt, db = mid + (dt - mid) * tail, mid + (db - mid) * tail
    xs = np.linspace(0, n - 1, w); tn, bn, dt, db = (np.interp(xs, np.arange(n), v).astype(np.float32) * h for v in (tn, bn, dt, db))
    pad = round(.16 * h) + 2; lay = np.concatenate([d[..., :3] * d[..., 3:], d[..., 3:]], -1); lay = np.pad(lay, ((pad, pad), (0, 0), (0, 0))); H = h + 2 * pad; Y = np.arange(H, dtype=np.float32)[:, None] - pad
    T, B = (tn + dt)[None], (bn + db)[None]; t = np.clip((Y - T) / np.maximum(B - T, 4), 0, 1); src = np.where(Y < T, Y - dt[None], np.where(Y > B, Y - db[None], tn[None] + t * (bn - tn)[None])) + pad
    y0 = np.clip(np.floor(src).astype(int), 0, H - 2); f = np.clip(src - y0, 0, 1)[..., None]; x = np.arange(w)[None]; o = lay[y0, x] * (1 - f) + lay[y0 + 1, x] * f; A = o[..., 3:]
    c = Image.fromarray(np.concatenate([np.clip(o[..., :3] / np.maximum(A, 1e-3), 0, 1) * 255, A * 255], -1).round().astype(np.uint8), "RGBA"); return c.crop(c.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox())
