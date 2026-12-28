import sys
import numpy as np, scene as S
from PIL import Image
def find(cut, lo=.80, hi=.975):
    """Глаз на вырезке (голова справа): самое заметное тёмное пятнышко со светлым ободком в передней части головы. (x, y, сила) в долях ширины и высоты вырезки."""
    w = 400; h = max(20, round(w * cut.size[1] / cut.size[0])); a = np.asarray(cut.resize((w, h), Image.LANCZOS), np.float32) / 255; m = a[..., 3]; L = (a[..., :3] @ S.LUM) ** .6; best = (0, 0, 0)
    nb = lambda x, r: S.blur(x * m, r) / np.maximum(S.blur(m, r), 1e-3); inside = S.blur(m, 3) > .97; X = np.arange(w)[None] / w; Y = np.arange(h)[:, None]
    top = np.where(m.max(0) > .5, (m > .5).argmax(0), 0); bot = np.where(m.max(0) > .5, h - (m > .5)[::-1].argmax(0), h); t = (Y - top[None]) / np.maximum(bot - top, 4)[None]                  # глубина в голове: 0 — темя, 1 — горло
    ok = inside & (X > lo) & (X < hi) & (t > .10) & (t < .72)
    for r in (2.6, 3.4, 4.4, 5.6):
        d = nb(L, 2.3 * r) - nb(L, .62 * r); d = np.where(ok, d, -1); i = np.unravel_index(d.argmax(), d.shape)
        if d[i] > best[2]: best = (i[1] / w, i[0] / h, float(d[i]))
    return best
if __name__ == "__main__":
    P = "/home/claude/out/photo_work/proto/"
    for f in ("tarp_cut.png", "tench_cut.png", "tench_isnet-general-use.png"):
        c = Image.open(P + f).convert("RGBA"); a = np.asarray(c).copy(); a[..., 3] = np.where(a[..., 3] > 150, a[..., 3], 0); c = Image.fromarray(a); c = c.crop(c.getchannel("A").getbbox()); print(f, c.size, [round(float(v), 3) for v in find(c)])
