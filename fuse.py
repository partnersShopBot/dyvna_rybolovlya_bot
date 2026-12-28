"""Слияние: крупный свет и цвет — с картинки модели, форма и детали — с точного рисунка вида."""
import sys
import numpy as np
from PIL import Image, ImageFilter
import scene as S

def fuse(new, ref, r=.022, keep=.9, skin=.7, chroma=.5, ink=2):
    """new — вырезка, нарисованная моделью; ref — вырезка с рисунка. Возвращает рыбу с формой, головой, плавниками рисунка и светом, цветом, кожей картинки модели."""
    w = new.size[0]; h = round(w * ref.size[1] / ref.size[0]); ref = ref.resize((w, h), Image.LANCZOS); new = new.resize((w, h), Image.LANCZOS)
    p = np.asarray(ref, np.float32) / 255; d = np.asarray(new, np.float32) / 255; pa, da = p[..., 3], d[..., 3]
    pc = p[..., :3]
    if ink:                                                    # штрихи и зерно печати: сглаживание с сохранением краёв (guided filter по яркости)
        g = pc @ S.LUM; e = .035 ** 2; mg = S._box(g, ink); vg = S._box(g * g, ink) - mg * mg; a = vg / (vg + e)
        pc = np.stack([S._box(a, ink) * pc[..., i] + S._box((1 - a) * S._box(pc[..., i], ink), ink) for i in range(3)], -1)
    dc = d[..., :3]; R = r * w; norm = lambda c, a, q: S.blur(c * a[..., None], q) / np.maximum(S.blur(a, q), 1e-3)[..., None]
    near, wide = norm(dc, da, R), norm(dc, da, 4 * R); k = np.clip(S.blur(da, R) * 2.5 - .25, 0, 1)[..., None]; base = near * k + wide * (1 - k)
    pb = norm(pc, pa, R); lp, lb = pc @ S.LUM, pb @ S.LUM; det = lp - lb; col = (pc - lp[..., None]) - (pb - lb[..., None])
    det = np.where(det < 0, -.30 * np.tanh(-det / .30), .30 * np.tanh(det / .30))      # самые резкие штрихи — мягче
    ld = dc @ S.LUM; fine = (ld - S.blur(ld * da, 2.2) / np.maximum(S.blur(da, 2.2), 1e-3)) * (S.blur(da, 3) > .98) * np.clip(1 - 7 * S.blur(np.abs(det), 3), 0, 1)
    out = np.clip(base + keep * det[..., None] + chroma * col + skin * fine[..., None], 0, 1)
    return Image.fromarray(np.dstack([out * 255, pa * 255]).round().astype(np.uint8), "RGBA")
