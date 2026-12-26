#!/usr/bin/env python3
"""Проверка поворота: на самих вырезках (прямо, зеркально, вверх ногами, и то и другое) обучается простой распознаватель; каждая рыба проверяется тем, кто её не видел."""
import glob, json, os, re, sys
import numpy as np, torch
from PIL import Image
torch.set_num_threads(4); GREY = (118, 134, 130)
def sq(c, pad=.05):
    s = int(max(c.size) * (1 + 2 * pad)); g = Image.new("RGB", (s, s), GREY); g.paste(c, ((s - c.size[0]) // 2, (s - c.size[1]) // 2), c); return g.resize((448, 448), Image.LANCZOS)
F = sorted(f for f in glob.glob("all/*/*.png") if re.search(r"/\d+\.png$", f)); print("вырезок", len(F))
m = torch.hub.load("facebookresearch/dinov2", "dinov2_vitb14", verbose=False).eval(); M, S = torch.tensor([.485, .456, .406])[:, None, None], torch.tensor([.229, .224, .225])[:, None, None]
def emb(ims):
    x = torch.stack([(torch.from_numpy(np.asarray(i).copy()).permute(2, 0, 1).float() / 255 - M) / S for i in ims])
    with torch.no_grad(): o = m.forward_features(x); t = o["x_norm_patchtokens"].reshape(len(ims), 32, 32, -1); q = [t[:, a:a + 16, b:b + 16].mean((1, 2)) for a in (0, 16) for b in (0, 16)]; v = torch.cat([o["x_norm_clstoken"]] + q, -1)   # четыре четверти кадра по отдельности: где голова, где спина
    return (v / v.norm(dim=-1, keepdim=True)).numpy()
X = []; ids = []
for f in F:
    try: g = sq(Image.open(f).convert("RGBA"))
    except Exception as e: print("не открылось", f, e); continue
    X.append(emb([g, g.transpose(Image.FLIP_LEFT_RIGHT), g.transpose(Image.FLIP_TOP_BOTTOM), g.transpose(Image.ROTATE_180)])); ids.append(f)
X = np.stack(X); n = len(X); print("признаки", X.shape, flush=True)
from sklearn.linear_model import LogisticRegression
rng = np.random.default_rng(0); fold = rng.permutation(n) % 8; up = np.zeros((n, 4)); right = np.zeros((n, 4)); w = np.ones(n)
Y_up, Y_right = np.array([1, 1, 0, 0]), np.array([1, 0, 1, 0])
for turn in range(3):                                                        # после первого прохода сомнительные рыбы в обучение не идут
    for k in range(8):
        tr, te = (fold != k) & (w > 0), fold == k
        for Y, out in ((Y_up, up), (Y_right, right)):
            c = LogisticRegression(C=30, max_iter=3000).fit(X[tr].reshape(-1, X.shape[-1]), np.tile(Y, tr.sum())); out[te] = c.predict_proba(X[te].reshape(-1, X.shape[-1]))[:, 1].reshape(-1, 4)
    pu = (up[:, 0] + up[:, 1] + 1 - up[:, 2] + 1 - up[:, 3]) / 4; pr = (right[:, 0] + 1 - right[:, 1] + right[:, 2] + 1 - right[:, 3]) / 4; w = ((pu > .5) & (pr > .5)).astype(float); print(f"проход {turn}: спина вверху {np.mean(pu > .5):.3f}, голова справа {np.mean(pr > .5):.3f}, уверенно оба {np.mean((pu > .8) & (pr > .8)):.3f}", flush=True)
for f, a, b in zip(ids, pu, pr):
    d, i = f.split("/")[1:]; r = "1" if d.startswith("cuts-") else d[4]; print("ПОВОРОТ " + json.dumps({"key": d.split("-", 1)[1], "r": r, "i": int(i[:-4]), "up": round(float(a), 2), "head": round(float(b), 2)}))
