"""Настоящая рыба в новой сцене. Рыба вырезается с фото, сцену (воду без рыбы) рисует модель, здесь всё собирается в одну картинку:
свет, оттенок и дымка берутся у сцены. Нужны Pillow, numpy и onnxruntime; если их нет, autopost.py ставит их сам."""
import io, math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

Image.MAX_IMAGE_PIXELS = 120_000_000
LUM = np.array([.2126, .7152, .0722], np.float32)


# ───────────── цвет и размытие ─────────────
def lin(x):
    x = np.asarray(x, np.float32) / 255
    return np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4).astype(np.float32)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= .0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - .055) * 255


def _gauss(a, r):
    n = max(1, int(3 * r + .5)); x = np.arange(-n, n + 1); g = np.exp(-x * x / (2 * r * r)).astype(np.float32); g /= g.sum()
    for axis in (0, 1):
        p = np.pad(a, [(n, n) if i == axis else (0, 0) for i in range(2)], "edge"); c = np.zeros_like(a)
        for i, w in enumerate(g): c += w * (p[i:i + a.shape[0]] if axis == 0 else p[:, i:i + a.shape[1]])
        a = c
    return a


def blur(a, r):
    """Гауссово размытие массива дробных чисел (Pillow такого не умеет). Большие радиусы считаются на уменьшенной копии."""
    if r <= .3: return a
    b = a if a.ndim == 3 else a[..., None]; h, w = b.shape[:2]; k = max(1, int(r / 4)); out = []
    for c in range(b.shape[2]):
        x = b[..., c].astype(np.float32)
        if k == 1: out.append(_gauss(x, r)); continue
        s = np.asarray(Image.fromarray(x, "F").resize((max(2, w // k), max(2, h // k)), Image.BOX))
        out.append(np.asarray(Image.fromarray(_gauss(s, r / k), "F").resize((w, h), Image.BICUBIC)))
    out = np.stack(out, -1)
    return out if a.ndim == 3 else out[..., 0]


def _box(a, r):
    """Среднее в квадрате (2r+1)² — для уточнения кромки."""
    p = np.pad(a, r + 1, "edge").astype(np.float64).cumsum(0).cumsum(1); d = 2 * r + 1
    return ((p[d:, d:] - p[:-d, d:] - p[d:, :-d] + p[:-d, :-d]) / d ** 2)[:a.shape[0], :a.shape[1]].astype(np.float32)


# ───────────── вырезка рыбы с фото ─────────────
def mask_of(im, session):
    """Маска главного предмета (модель isnet-general-use, 1024×1024; для трудных снимков — BiRefNet: у сеанса стоит пометка kind)."""
    a = np.asarray(im.resize((1024, 1024), Image.LANCZOS), np.float32); a = a / max(float(a.max()), 1e-6); hard = getattr(session, "kind", "") == "birefnet"
    a = (a - np.float32((.485, .456, .406))) / np.float32((.229, .224, .225)) if hard else a - .5
    y = session.run(None, {session.get_inputs()[0].name: a.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    if hard: y = 1 / (1 + np.exp(-y))
    y = (y - y.min()) / (y.max() - y.min() + 1e-6)
    return np.asarray(Image.fromarray((y * 255).astype(np.uint8)).resize(im.size, Image.BICUBIC), np.float32) / 255


def main_piece(m):
    """Самый большой кусок маски и его доля; мелкие пятна отбрасываются. Считается на уменьшенной копии обходом соседей."""
    h, w = m.shape; k = max(1, max(h, w) // 320); s = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((max(1, w // k), max(1, h // k)), Image.BOX)) > 100
    lab = np.zeros(s.shape, np.int32); best = (0, 0); n = 0; H, W = s.shape
    for sy, sx in zip(*np.nonzero(s)):
        if lab[sy, sx]: continue
        n += 1; stack = [(sy, sx)]; lab[sy, sx] = n; c = 0
        while stack:
            y, x = stack.pop(); c += 1
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1), (y - 1, x - 1), (y - 1, x + 1), (y + 1, x - 1), (y + 1, x + 1)):
                if 0 <= yy < H and 0 <= xx < W and s[yy, xx] and not lab[yy, xx]: lab[yy, xx] = n; stack.append((yy, xx))
        best = max(best, (c, n))
    keep = Image.fromarray(np.uint8(lab == best[1]) * 255).filter(ImageFilter.MaxFilter(5)).resize((w, h), Image.BILINEAR)
    return np.asarray(keep, np.float32) / 255, best[0] / max(1, int(s.sum()))


def fill_holes(a):
    """Дыры и полупрозрачные места внутри рыбы (светлый зрачок, белое брюхо на рисунке) закрываются: всё, до чего фон не доходит от краёв кадра, — рыба."""
    h, w = a.shape; k = max(1, max(h, w) // 480); m = np.pad(np.asarray(Image.fromarray(np.uint8(a * 255)).resize((max(1, w // k), max(1, h // k)), Image.BOX)) > 110, 1); bg = np.zeros_like(m); bg[0], bg[-1], bg[:, 0], bg[:, -1] = True, True, True, True
    while True:
        n = bg.copy(); n[1:] |= bg[:-1]; n[:-1] |= bg[1:]; n[:, 1:] |= n[:, :-1]; n[:, :-1] |= n[:, 1:]; n &= ~m
        if (n == bg).all(): break
        bg = n
    body = Image.fromarray(np.uint8(~bg[1:-1, 1:-1]) * 255).filter(ImageFilter.MinFilter(5)).resize((w, h), Image.BILINEAR); return np.asarray(body, np.float32) / 255


def wipe(cut, polys):
    """Стереть с вырезки лишнее (травинку, чужой плавник): polys — многоугольники в долях ширины и высоты вырезки."""
    from PIL import ImageDraw
    w, h = cut.size; m = Image.new("L", (w, h), 255); d = ImageDraw.Draw(m)
    for q in polys: d.polygon([(x * w, y * h) for x, y in q], fill=0)
    a = np.asarray(cut.getchannel("A"), np.float32) * np.asarray(m.filter(ImageFilter.GaussianBlur(1.6)), np.float32) / 255; cut = cut.copy(); cut.putalpha(Image.fromarray(np.uint8(a)))
    return cut.crop(cut.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox())


def heal(cut, spots):
    """Закрасить пятно (каплю, травинку, блик) кожей рядом: spots — [x, y, радиус, откуда взять по x, по y]; x и радиус — в долях ширины вырезки, y — в долях высоты."""
    a = np.asarray(cut, np.float32).copy(); h, w = a.shape[:2]; a[..., :3] *= a[..., 3:] / 255
    for x, y, r, dx, dy in spots:
        X, Y, R, DX, DY = x * w, y * h, max(3., r * w), round(dx * w), round(dy * h); x0, x1, y0, y1 = max(0, int(X - R)), min(w, int(X + R) + 1), max(0, int(Y - R)), min(h, int(Y + R) + 1)
        yy, xx = np.mgrid[y0:y1, x0:x1]; m = np.clip((R - np.hypot(xx - X, yy - Y)) / (.35 * R), 0, 1)[..., None]
        a[y0:y1, x0:x1] = a[y0:y1, x0:x1] * (1 - m) + a[np.clip(yy + DY, 0, h - 1), np.clip(xx + DX, 0, w - 1)] * m
    a[..., :3] = np.clip(a[..., :3] / np.maximum(a[..., 3:] / 255, 1e-3), 0, 255); return Image.fromarray(a.round().astype(np.uint8), "RGBA")


def tone(cut, sat=1., to=None, k=0.):
    """Цвет вырезки: sat — насыщенность (снимок под лампой аквариума бывает слишком жёлтым), to и k — на какую долю подтянуть общий оттенок к оттенку to (три числа, средняя яркость 1)."""
    a = np.asarray(cut, np.float32); c = a[..., :3]; c = (c @ LUM)[..., None] * (1 - sat) + c * sat
    if to is not None: c = c * (np.asarray(to, np.float32) / np.maximum(hue(cut), 1e-3)) ** k
    return Image.fromarray(np.dstack([np.clip(c, 0, 255), a[..., 3]]).round().astype(np.uint8), "RGBA")


def hue(cut):
    """Общий оттенок рыбы: средний цвет, делённый на среднюю яркость."""
    a = np.asarray(cut, np.float32); m = a[..., 3] > 200; c = a[..., :3][m].mean(0) if m.any() else np.ones(3, np.float32); return c / max(float(c @ LUM), 1e-3)


def cut_fish(im, session, head, tilt=0., holes=False, extra=(), spots=()):
    """Фото -> (вырезка RGBA: рыба горизонтально, головой вправо; числа для проверки). head — «L» или «R»: где голова на фото; tilt — наклон рыбы на фото; holes — закрыть дыры внутри рыбы; extra — что стереть; spots — что закрасить кожей рядом (места — на вырезке до стирания)."""
    im = im.convert("RGB"); a = mask_of(im, session); keep, share = main_piece(a > .5); a = a * np.clip(keep * 1.2, 0, 1)
    H, W = a.shape; edge = float(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]).mean()); area = float((a > .5).mean()); fill = fill_holes(a) if holes else np.zeros_like(a)
    ys, xs = np.nonzero(a > .02)
    if len(xs) < 500: raise ValueError("рыба на фото не найдена")
    p = max(8, W // 100); x0, x1, y0, y1 = max(0, xs.min() - p), min(W, xs.max() + p), max(0, ys.min() - p), min(H, ys.max() + p)
    rgb = np.asarray(im)[y0:y1, x0:x1].astype(np.float32); fill = fill[y0:y1, x0:x1]; a = np.maximum(a[y0:y1, x0:x1], fill)
    r = max(2, round((x1 - x0) / 320)); g = (rgb @ LUM) / 255                # кромка уточняется по самому фото (guided filter)
    mg, ma = _box(g, r), _box(a, r); va = _box(g * g, r) - mg * mg; ca = (_box(g * a, r) - mg * ma) / (va + 6e-4); cb = ma - ca * mg
    fine = np.clip(_box(ca, r) * g + _box(cb, r), 0, 1); a = np.where((a > .97) & (fine > .8), 1, np.where(a < .03, 0, fine))
    a = np.maximum(np.clip((a - .16) / .74, 0, 1), fill)                     # срезаем тонкую полоску фона
    core = (np.asarray(Image.fromarray(np.uint8(a * 255)).filter(ImageFilter.MinFilter(2 * max(1, r // 2) + 1)), np.float32) / 255 > .97).astype(np.float32)
    inner = blur(rgb * core[..., None], 2.2 * r) / np.maximum(blur(core, 2.2 * r), 1e-3)[..., None]   # у края вместо цвета фона — цвет рыбы изнутри
    k = np.clip((1 - a) * 1.4, 0, 1)[..., None] * (blur(core, 2.2 * r) > .02)[..., None]
    rgb = rgb * (1 - k) + inner * k
    cut = Image.fromarray(np.dstack([np.clip(rgb, 0, 255), a * 255]).astype(np.uint8), "RGBA")
    if abs(tilt) > 1.5: cut = cut.rotate(tilt, Image.BICUBIC, expand=True)
    if head == "L": cut = cut.transpose(Image.FLIP_LEFT_RIGHT)
    cut = cut.crop(cut.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox())
    if spots: cut = heal(cut, spots)
    return wipe(cut, extra) if extra else cut, {"share": round(share, 3), "edge": round(edge, 4), "area": round(area, 3)}


# ───────────── рыба в сцене ─────────────
def vary(cut, eye, rng, tone=.85, spots=.7, shape=.7):
    """Снимок, который уже выходил, второй раз не повторяется: рыба чуть полнее или стройнее, повёрнута к камере головой или хвостом, тон и пятна света другие.
    Вид рыбы от этого не меняется. Возвращает (новая вырезка, новое место глаза в долях вырезки)."""
    u = lambda a, b: float(rng.uniform(a, b)); w, h = cut.size; a = np.asarray(cut, np.float32); al = a[..., 3:] / 255; c = a[..., :3] / 255
    lum = (c @ LUM)[..., None]; warm = u(-.05, .05) * tone; c = np.clip(lum + (c - lum) * (1 + u(-.18, .18) * tone), 0, 1) ** (1 + u(-.14, .16) * tone) * np.float32((1 + warm, 1, 1 - warm))      # насыщенность, контраст, теплее или холоднее
    n = np.asarray(Image.fromarray(rng.normal(size=(5, max(8, round(5 * w / h)))).astype(np.float32), "F").resize((w, h), Image.BICUBIC)); c = c * (1 + .05 * spots * np.clip(n, -2, 2))[..., None]      # пятна света и тени
    lay = np.concatenate([np.clip(c, 0, 1) * al, al], -1); pad = np.zeros((1, w, 4), np.float32); lay = np.concatenate([pad, lay, pad])
    q = u(.04, .11) * (1 if rng.random() < .5 else -1) * shape; t = np.linspace(0, 1, w); k = 1 + q * (2 * t - 1); x = np.cumsum(1 / k); x = (x - x[0]) / (x[-1] - x[0]); k = k / k.max()      # ближний к камере конец крупнее
    H = max(8, round(h * (1 + u(-.06, .07) * shape))); y = h / 2 + (np.arange(H)[:, None] + .5 - H / 2) * h / H / k[None] + .5; y0 = np.floor(y).astype(int); fy = (y - y0)[..., None].astype(np.float32)
    xs = x * (w - 1); x0 = np.minimum(np.floor(xs).astype(int), w - 2); fx = (xs - x0)[None, :, None].astype(np.float32); at = lambda i, j: lay[np.clip(i, 0, h + 1), j[None]]
    o = (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy; A = o[..., 3:]
    out = Image.fromarray(np.concatenate([np.clip(o[..., :3] / np.maximum(A, 1e-3), 0, 1) * 255, A * 255], -1).round().astype(np.uint8), "RGBA")
    te = float(np.interp(eye[0], x, t)); return out, (te, .5 + (eye[1] - .5) * float(np.interp(te, t, k)))


def _spine(a, n=400):
    """Линии спины и брюха без плавников: по n столбцам, в долях высоты вырезки. Плавники торчат наружу — точки снаружи плавной линии отбрасываются, и линия проводится заново."""
    m = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((n, 400), Image.BILINEAR)) > 127; x = np.linspace(-1, 1, n); c = np.arange(n); out = []
    for v, side in ((m.argmax(0), 1), (400 - m[::-1].argmax(0), -1)):
        v = v / 400.; ok = (m.sum(0) > 6) & (c > .17 * n) & (c < .985 * n)
        for lim in (.06, .035, .02, .014, .012, .012): p = np.polynomial.Polynomial.fit(x[ok], v[ok], 6, domain=[-1, 1]); ok &= (p(x) - v) * side < lim
        out.append(p(x)[np.clip(c, .17 * n, .985 * n).astype(int)])           # у хвоста и на кончике морды — как рядом
    return out


def fit(new, ref, limit=.14):
    """Картинка модели плавно подгоняется по высоте под линию спины и брюха точного рисунка. Чешуя, свет и плавники остаются как были."""
    w = new.size[0]; h = round(w * ref.size[1] / ref.size[0]); d = np.asarray(new.resize((w, h), Image.LANCZOS), np.float32) / 255; ra = np.asarray(ref.getchannel("A").resize((w, h), Image.LANCZOS), np.float32) / 255
    (tn, bn), (tr, br) = _spine(d[..., 3]), _spine(ra); n = len(tn); dt, db = np.clip(tr - tn, -limit, limit), np.clip(br - bn, -limit, limit); mid = (dt + db) / 2; t = np.clip((np.arange(n) / n - .05) / .15, 0, 1); dt, db = mid + (dt - mid) * t, mid + (db - mid) * t
    tn, bn, dt, db = (np.interp(np.linspace(0, n - 1, w), np.arange(n), v).astype(np.float32) * h for v in (tn, bn, dt, db)); pad = round(.16 * h) + 2; H = h + 2 * pad
    lay = np.pad(np.concatenate([d[..., :3] * d[..., 3:], d[..., 3:]], -1), ((pad, pad), (0, 0), (0, 0))); y = np.arange(H, dtype=np.float32)[:, None] - pad; T, B = (tn + dt)[None], (bn + db)[None]
    src = np.where(y < T, y - dt[None], np.where(y > B, y - db[None], tn[None] + np.clip((y - T) / np.maximum(B - T, 4), 0, 1) * (bn - tn)[None])) + pad; y0 = np.clip(np.floor(src).astype(int), 0, H - 2); f = np.clip(src - y0, 0, 1)[..., None]; x = np.arange(w)[None]
    o = lay[y0, x] * (1 - f) + lay[y0 + 1, x] * f; A = o[..., 3:]; c = Image.fromarray(np.concatenate([np.clip(o[..., :3] / np.maximum(A, 1e-3), 0, 1) * 255, A * 255], -1).round().astype(np.uint8), "RGBA")
    return c.crop(c.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox())


def merge(new, ref, r=.022, keep=.9, skin=.7, chroma=.5):
    """Свет, цвет и фактура кожи — с картинки модели; форма, голова, плавники и боковая линия — точно с образца. С картинки модели берутся только крупные пятна света, поэтому чужой глаз и чужие плавники не просвечивают."""
    w = max(new.size[0], min(ref.size[0], 1300)); h = round(w * ref.size[1] / ref.size[0]); p, d = (np.asarray(x.resize((w, h), Image.LANCZOS), np.float32) / 255 for x in (ref, new)); pa, da = p[..., 3], d[..., 3]; pc, dc = p[..., :3], d[..., :3]
    g = pc @ LUM; q = max(2, round(w / 470)); mg = _box(g, q); vg = _box(g * g, q) - mg * mg; a = _box(vg / (vg + .035 ** 2), q); pc = np.stack([a * pc[..., i] + (1 - a) * _box(pc[..., i], q) for i in range(3)], -1)      # штрихи и зерно печати уходят, края остаются
    even = lambda c, m, x: blur(c * m[..., None], x) / np.maximum(blur(m, x), 1e-3)[..., None]; R = r * w
    k = np.clip(blur(da, R) * 2.5 - .25, 0, 1)[..., None]; base = even(dc, da, R) * k + even(dc, da, 4 * R) * (1 - k)      # где у модели рыбы нет — цвет ближайших мест
    pb = even(pc, pa, R); lp, lb = pc @ LUM, pb @ LUM; det = .3 * np.tanh((lp - lb) / .3); col = (pc - lp[..., None]) - (pb - lb[..., None])
    ld = dc @ LUM; near = lambda x: blur(ld * da, x) / np.maximum(blur(da, x), 1e-3); fine = np.clip(ld - near(2.2), -.045, .045) * (blur(da, 3) > .98) * np.clip(1 - 7 * blur(np.abs(det), 3), 0, 1) * np.clip(1.6 - 14 * blur(np.abs(ld - near(7)), 5), 0, 1)
    out = np.clip(base + keep * det[..., None] + chroma * col + skin * fine[..., None], 0, 1)
    return Image.fromarray(np.dstack([out * 255, pa * 255]).round().astype(np.uint8), "RGBA")


def no_porthole(im):
    """Модель иногда рисует воду как в круглом иллюминаторе: углы кадра чёрные. Такая сцена обрезается до светлых углов и растягивается обратно. Обычная темнота (глубина, чёрная вода у дна) не трогается."""
    W, H = im.size; a = np.asarray(im.convert("L").resize((160, 120), Image.BOX), np.float32) / 255
    def dark(z):
        x, y = round(z * 160), round(z * 120); b = a[y:120 - y, x:160 - x]; h, w = b.shape; k, m = max(3, h // 14), h // 2; n = w // 2; e = lambda r, c: float(b[r, c].mean()); t, d, l, r = slice(0, k), slice(h - k, h), slice(0, k), slice(w - k, w); mx, my = slice(n - 2 * k, n + 2 * k), slice(m - 2 * k, m + 2 * k)
        return sum(e(p, q) < .12 and min(e(p, mx), e(my, q)) > max(.17, 2.8 * e(p, q)) for p in (t, d) for q in (l, r))      # угол чёрный, а середины обеих сторон рядом светлые
    if dark(0) < 2: return im
    z = next((z for z in (.04, .06, .08, .1, .12, .14, .16, .18, .2, .22) if not dark(z)), .24) + .02
    return im.crop((round(z * W), round(z * H), round((1 - z) * W), round((1 - z) * H))).resize((W, H), Image.LANCZOS)


def trim(new, ref):
    """Модель любит пририсовать рыбе лишний плавничок у хвоста: на спине (он бывает только у лососёвых) или под брюхом. Небольшой выступ там, где у точного рисунка ref ничего не торчит, срезается по линии спины или брюха."""
    n = 400; al = lambda c: np.asarray(c.getchannel("A").resize((n, 400), Image.BILINEAR)) > 127; w, h = new.size; X = np.linspace(0, n - 1, w); y = np.arange(h, dtype=np.float32)[:, None]; A = np.asarray(new.getchannel("A"), np.float32); cut = False
    lines, base = _spine(np.asarray(new.getchannel("A"), np.float32) / 255), _spine(np.asarray(ref.getchannel("A"), np.float32) / 255); m, r = al(new), al(ref)
    for side in (0, 1):                                                      # 0 — спина, 1 — брюхо
        out = lambda q, line: line - q.argmax(0) / 400. if side == 0 else (400 - q[::-1].argmax(0)) / 400. - line
        a, own = out(m, lines[side]), np.convolve(out(r, base[side]) > .02, np.ones(23), "same") > 0; bad = np.zeros(n, bool); i = round(.18 * n)
        while i < round(.5 * n):                                             # выступ — от места, где контур отошёл от линии, до места, где вернулся
            if a[i] > .008:
                j = i
                while j < n and a[j] > .008: j += 1
                q = (j - i) // 4
                if .018 < a[i:j].max() < .12 and j - i < .1 * n and not own[i + q:j - q].any(): bad[max(0, i - 2):j + 2] = True
                i = j
            i += 1
        if not bad.any(): continue
        line = np.interp(X, np.arange(n), lines[side]) * h; on = np.interp(X, np.arange(n), bad.astype(np.float32)) > .5; d = (y - line[None]) * (1 if side == 0 else -1)
        A = A * np.where(on[None], np.clip(d / max(1.5, h / 200) + .5, 0, 1), 1); cut = True
    if not cut: return new
    c = new.copy(); c.putalpha(Image.fromarray(np.uint8(A))); return c.crop(c.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox())


def refine(new, ref, k=.6, head=.845):
    """Редкий вид модель уводит в похожий (чехоню — в уклейку). Поправка по точному рисунку вида ref: линия спины и брюха и доля k его деталей — боковая линия, чешуя, плавники.
    Дальше head по длине, то есть в самой голове, примеси нет: глаз модели и глаз рисунка стоят не точно друг на друге и двоились бы. Проверено 28–29.12.2026."""
    f = fit(new, ref); w, h = f.size; m = np.asarray(merge(f, ref).resize((w, h), Image.LANCZOS), np.float32); d = np.asarray(f, np.float32)
    a = (blur((m[..., 3] > 250).astype(np.float32), 3) * np.clip((head - np.linspace(0, 1, w)[None]) / .08, 0, 1))[..., None] * k
    return Image.fromarray(np.concatenate([d[..., :3] * (1 - a) + m[..., :3] * a, d[..., 3:]], -1).round().astype(np.uint8), "RGBA")


def _warp(cut, size, cx, cy, width, angle, flip, bend):
    """(цвет, умноженный на прозрачность; прозрачность) рыбы на холсте size, в линейном свете."""
    W, H = size; w0, h0 = cut.size; k = width / w0
    while k < .5: cut = cut.reduce(2); k *= 2                                # сильное уменьшение — ступенями, без ряби
    cut = cut.resize((max(8, round(width)), max(4, round(h0 * width / w0))), Image.LANCZOS)
    if flip: cut = cut.transpose(Image.FLIP_LEFT_RIGHT)
    w, h = cut.size; pad = int(.06 * w + abs(bend) * w) + 4; big = Image.new("RGBA", (w + 2 * pad, h + 2 * pad)); big.paste(cut, (pad, pad))
    a = np.asarray(big, np.float32); alpha = a[..., 3:] / 255; lay = np.concatenate([lin(a[..., :3]) * alpha, alpha], -1)
    if bend:                                                               # тело чуть изгибается к хвосту
        hh, ww = lay.shape[:2]; x = (np.arange(ww) - pad) / w; t = np.clip((x if flip else 1 - x) - .35, 0, 1) ** 2; ys = np.arange(hh)[:, None] + (bend * w * t)[None]
        y0 = np.floor(ys).astype(int); f = (ys - y0)[..., None].astype(np.float32); xs = np.arange(ww)[None]
        lay = lay[np.clip(y0, 0, hh - 1), xs] * (1 - f) + lay[np.clip(y0 + 1, 0, hh - 1), xs] * f
    out = np.zeros((H, W, 4), np.float32); hh, ww = lay.shape[:2]; c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))   # угол > 0 — против часовой стрелки
    data = (c, -s, ww / 2 - c * cx + s * cy, s, c, hh / 2 - s * cx - c * cy)
    for i in range(4): out[..., i] = np.asarray(Image.fromarray(lay[..., i], "F").transform((W, H), Image.AFFINE, data, Image.BICUBIC))
    return np.clip(out[..., :3], 0, None), np.clip(out[..., 3], 0, 1)


def place(B, cut, cx, cy, width, angle=0, flip=False, bend=0., haze=.2, light=1., tint=.45, soft=.6, shadow=None):
    """Ставит рыбу на сцену B (линейный свет). Координаты и ширина рыбы — в точках. Возвращает (сцена с рыбой, маска рыбы)."""
    H, W = B.shape[:2]; F, A = _warp(cut, (W, H), cx, cy, width, angle, flip, bend)
    if soft: F, A = blur(F, soft), blur(A, soft)
    m = A > .5
    if m.sum() < 50: return B, A
    S = np.clip(blur(B, max(8, min(width, W) / 7)), 1e-4, None)              # свет сцены вокруг рыбы
    water = S[m].mean(0); wl = float(water @ LUM); col = F / np.maximum(A, 1e-3)[..., None]; fl = float(col[m].mean(0) @ LUM)
    tinted = col * (1 - tint) + col * np.clip(water / wl, .25, 2.2) * tint   # оттенок воды
    target = min(light * (.55 * wl + .45 * min(fl, .22)), 3 * wl + .035)          # не ярче, чем позволяет сцена, но и не чёрный силуэт
    gain = target / max(float(tinted[m].mean(0) @ LUM), 1e-4)
    field = np.clip((S @ LUM) / wl, .25, 4)[..., None] ** .65                 # с той стороны, где светлее, рыба светлее
    out = tinted * gain * field
    out = np.where(out > .8, .8 + (out - .8) * .35, out)                     # блики не выжигаются
    out = out * (1 - haze) + S * haze                                        # вода между камерой и рыбой
    if shadow:                                                               # мягкая тень на дне: (сдвиг x, y, полуширина, полувысота, сила)
        sx, sy, sw, sh, sa = shadow; im = Image.new("L", (W, H)); ImageDraw.Draw(im).ellipse((cx + sx - sw, sy - sh, cx + sx + sw, sy + sh), fill=255)
        B = B * (1 - sa * np.asarray(im.filter(ImageFilter.GaussianBlur(sh * .9)), np.float32)[..., None] / 255)
    wrap = np.clip(1 - blur(A, max(1.2, min(width, W) / 420)), 0, 1)[..., None] * .6   # на кромке — свет фона, чтобы контур не выглядел вырезанным
    out = out * (1 - wrap) + S * wrap
    R = B * (1 - A[..., None]) + out * A[..., None]
    rays = np.clip(blur(B, 9) - S, 0, None)                                  # лучи света проходят и перед рыбой
    return R + rays * .22 * A[..., None], A


def nose(cut):
    """Высота кончика морды на вырезке (доля высоты): средняя строка непрозрачных точек у правого края."""
    a = np.asarray(cut.getchannel("A").resize((200, max(20, round(200 * cut.size[1] / cut.size[0])))), np.float32)[:, 196:]; r = a.sum(1)
    return float((r * np.arange(len(r))).sum() / max(r.sum(), 1) / len(r)) if r.sum() else .5


def snout(cut, cx, cy, width, angle, flip):
    """Где на картинке кончик морды."""
    x = (-.495 if flip else .495) * width; y = (nose(cut) - .5) * width * cut.size[1] / cut.size[0]; c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return cx + c * x + s * y, cy - s * x + c * y


def _draw_layer(size, fn, r, k=2):
    im = Image.new("L", (size[0] * k, size[1] * k)); fn(ImageDraw.Draw(im), k)
    im = im.resize(size, Image.LANCZOS)
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r)) if r else im, np.float32)[..., None] / 255


def line_to(B, x, y, x2, y2):
    """Леска от рта рыбы к краю кадра."""
    H, W = B.shape[:2]; L = _draw_layer((W, H), lambda d, k: d.line((x * k, y * k, x2 * k, y2 * k), fill=210, width=max(2, round(1.3 * k))), .5)
    return B * (1 - .55 * L) + np.array([.62, .68, .66], np.float32) * .55 * L


def silt(B, x, y, r, rng):
    """Облачко мути у рта рыбы, которая роется в дне."""
    H, W = B.shape[:2]; n = blur(rng.random((H // 6 + 1, W // 6 + 1)).astype(np.float32), 3); n = np.asarray(Image.fromarray((n - n.min()) / (n.max() - n.min() + 1e-6), "F").resize((W, H), Image.BICUBIC))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); d = np.exp(-(((xx - x) / r) ** 2 + ((yy - y) / (r * .55)) ** 2)); a = np.clip(d * (.35 + n * .9), 0, .75)[..., None]
    S = blur(B, 30); col = S * .75 + S.mean() * np.array([.33, .27, .18], np.float32)
    return B * (1 - a) + col * a


def finish(R, rng, dust=24):
    """Взвесь в воде, мелкое зерно, перевод в обычную картинку."""
    H, W = R.shape[:2]
    if dust:
        def dots(d, k):
            for _ in range(dust):
                x, y, r = rng.uniform(0, W), rng.uniform(H * .15, H), rng.choice([1, 1, 1.5, 2, 2.6]); d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=int(rng.uniform(60, 200)))
        R = R + _draw_layer((W, H), dots, 1.1) * blur(R, 24) * .55
    g = _gauss(rng.normal(0, 3.4, (H, W)).astype(np.float32), .6)[..., None]
    return Image.fromarray(np.clip(srgb(R) + g, 0, 255).astype(np.uint8))


def jpeg(im, q=92):
    b = io.BytesIO(); im.save(b, "JPEG", quality=q); return b.getvalue()


# ───────────── вода без модели ─────────────
def water(size, rng):
    """Простая толща воды: цвет, лучи сверху, муть. Запасной фон на случай, если рисующие модели не ответили или кончился лимит."""
    W, H = size; tones = (((.30, .52, .42), (.045, .16, .12), (.008, .035, .030)), ((.22, .46, .50), (.030, .12, .16), (.005, .025, .040)), ((.42, .46, .24), (.10, .13, .05), (.020, .028, .012)), ((.30, .50, .30), (.05, .14, .06), (.010, .032, .016)))
    top, mid, low = (np.array(c, np.float32) for c in tones[int(rng.integers(len(tones)))]); y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]; k = float(rng.uniform(.38, .55))
    B = (np.where(y < k, top + (mid - top) * np.clip(y / k, 0, 1) ** .7, mid + (low - mid) * np.clip((y - k) / (1 - k), 0, 1) ** .8) * np.ones((1, W, 1), np.float32)).astype(np.float32)
    def cloud(n, r): a = blur(rng.random((H // n + 2, W // n + 2)).astype(np.float32), r); a = (a - a.min()) / (a.max() - a.min()); return np.asarray(Image.fromarray(a, "F").resize((W, H), Image.BICUBIC))[..., None]
    B = B * (.80 + .40 * cloud(12, 7)) * (.92 + .16 * cloud(4, 5)); xx, yy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)); sx, rays = W * float(rng.uniform(.25, .75)), np.zeros((H, W), np.float32)
    for _ in range(int(rng.integers(6, 11))):                               # лучи расходятся от одной точки над водой
        a = float(rng.uniform(-.62, .62)); w = float(rng.uniform(.012, .05)); ang = np.arctan2(xx - sx, yy + H * .35); rays += float(rng.uniform(.3, 1)) * np.exp(-((ang - a) / w) ** 2)
    B = B + (rays * np.exp(-3.2 * yy / H))[..., None] * top * .55
    ripple = blur(rng.normal(0, 1, (H // 3 + 1, W // 14 + 1)).astype(np.float32), 1.2); ripple = np.asarray(Image.fromarray(ripple, "F").resize((W, H), Image.BICUBIC)); B = B * (1 + .55 * ripple * np.exp(-14 * yy / H))[..., None]
    return Image.fromarray(np.clip(srgb(blur(np.clip(B, 0, None), 1.5)), 0, 255).astype(np.uint8))


# ───────────── макеты ─────────────
def build(bg, cuts, layout, rng, eye=(.93, .4), bottom=False, calm=False):
    """Готовая картинка: bg — сцена без рыбы (PIL), cuts — вырезки (первая главная), layout — макет, eye — где глаз на первой вырезке (доли ширины и высоты)."""
    bg = bg.convert("RGB"); W, H = bg.size; B = lin(bg); u = rng.uniform; flip = bool(rng.random() < .5); c = cuts[0]; asp = c.size[1] / c.size[0]; bend = float(u(-.03, .03))
    fit = lambda w, share=.62: min(w, share * H / asp)                       # высокая рыба не должна занимать всю высоту кадра
    side = (lambda s: s if not flip else -s)                                 # знак угла: «нос вниз» не зависит от того, куда смотрит рыба
    if layout == "school":
        n = int(rng.integers(5, 8)); items = []; mean = np.mean([hue(k) for k in cuts], 0); cuts = [tone(k, 1, mean, .75) for k in cuts]      # одна стая — один оттенок, хотя снимки разные
        for i in range(n): z = i / (n - 1); items.append((z, cuts[int(rng.integers(0, len(cuts)))]))
        xs = rng.permutation(n)
        for (z, k), xi in zip(items, xs):                                    # дальние — меньше, бледнее и размытее, рисуются первыми
            w = min(W * (.20 + .34 * z), .42 * H / (k.size[1] / k.size[0])); x = W * (.12 + .76 * (xi + .5) / n) if z < 1 else W * u(.42, .58); y = H * (u(.2, .8) if z < 1 else u(.45, .6)); x = max(x, w / 2 + .03 * W) if flip else min(x, W - w / 2 - .03 * W)      # голова не режется краем кадра
            B, _ = place(B, k, x, y, w, side(float(u(-6, 6))), flip, float(u(-.03, .03)), haze=.55 - .36 * z, light=1 + .1 * z, soft=2.6 - 2 * z)
        return finish(B, rng)
    if layout == "head":                                                     # крупно голова: рыба больше кадра, фон не в фокусе
        ex, ey = eye; B = blur(B, 7); w = min(W * float(u(1.75, 2.15)), 1.45 * c.size[0], 1.35 * H / asp * 1.25); w = max(w, W * .95)
        fx, fy = (W * float(u(.36, .42)) if flip else W * float(u(.58, .64))), H * float(u(.42, .5)); dx, dy = (ex - .5) * w, (ey - .5) * w * asp
        ang = side(float(u(-6, 4))); a = math.radians(ang); dx = -dx if flip else dx; cx, cy = fx - (math.cos(a) * dx + math.sin(a) * dy), fy - (-math.sin(a) * dx + math.cos(a) * dy)
        B, _ = place(B, c, cx, cy, w, ang, flip, 0, haze=.10, light=1.12, tint=.38, soft=.5); return finish(B, rng, 14)
    if layout == "flank":                                                    # крупно бок: чешуя, боковая линия. Голова в кадре всегда целиком, за край уходит только хвост: глаз у самого края выглядит браком
        B = blur(B, 6); w = min(W * float(u(1.1, 1.28)), max(1.45 * c.size[0], W * .8), .84 * H / asp); w = min(w, W * .86) if w < W * 1.09 else w; cx = max(W * float(u(.06, .09)) + w / 2, W * .5)      # хвост или уходит за край заметно, или виден целиком
        B, _ = place(B, c, cx if flip else W - cx, H * .5, w, side(float(u(-4, 4))), flip, 0, haze=.10, light=1.12, tint=.38, soft=.5); return finish(B, rng, 14)
    if layout == "feed":                                                     # кормится у дна: нос вниз, облачко мути
        w = fit(W * float(u(.52, .62)), .55); ang = side(-float(u(20, 30))); h = w * asp; cx = W * (.5 + (-.04 if flip else .04)) + float(u(-30, 30)); cy = H * .84 - math.sin(math.radians(abs(ang))) * w / 2 - h * .12
        mx, my = snout(c, cx, cy, w, ang, flip); B, _ = place(B, c, cx, cy, w, ang, flip, bend, haze=.17, shadow=(0, H * .9, w * .4, H * .025, .3)); B = silt(B, mx, my + H * .02, W * .085, rng); return finish(B, rng)
    if layout in ("rise", "fight"):                                          # идёт вверх к поверхности; fight — на леске
        w = fit(W * float(u(.54, .66)), .55); ang = side(float(u(12, 24) if layout == "rise" else u(16, 30))); cx, cy = W * float(u(.46, .54)), H * float(u(.5, .58))
        B, _ = place(B, c, cx, cy, w, ang, flip, bend * 1.5, haze=.16, light=1.08)
        if layout == "fight": x, y = snout(c, cx, cy, w, ang, flip); B = line_to(B, x, y, x + (-1 if flip else 1) * W * float(u(.05, .22)), -10)
        return finish(B, rng)
    if layout == "air":                                                      # выпрыгнула из воды: дымки нет, свет дневной
        w = fit(W * float(u(.46, .56)), .5); ang = side(float(u(28, 42))); B, _ = place(B, c, W * float(u(.45, .55)), H * float(u(.36, .42)), w, ang, flip, float(u(.02, .05)), haze=.03, light=1.1, tint=.2, soft=.5); return finish(B, rng, 0)
    low = bottom or layout == "bottom"; w = fit(W * float(u(.60, .74) if layout != "big" else u(.76, .86))); h = w * asp; ang = side(float(u(-3, 3) if low or calm else u(-9, 9)))
    cx = W * float(u(.46, .54)); cy = H * .845 - h * .5 if low else H * float(u(.44, .56))
    if layout == "pair" and len(cuts) > 1: k = cuts[1]; w2 = min(w * .72, .4 * H / (k.size[1] / k.size[0])); B, _ = place(B, k, cx + side(-.16) * W, cy - H * .2, w2, side(float(u(-6, 6))), flip, float(u(-.03, .03)), haze=.4, soft=1.6)
    B, _ = place(B, c, cx, cy, w, ang, flip, 0 if low else bend, haze=.18 if low else .2, shadow=(0, min(H * .955, cy + h * .47), w * .42, max(8, h * .10), .42) if low else (0, H * .9, w * .4, H * .02, .16))
    return finish(B, rng)
