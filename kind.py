#!/usr/bin/env python3
"""Вид каждой вырезки по BioCLIP 2: три самых похожих названия."""
import glob, json
import torch, open_clip
from PIL import Image
src = open("qa1_common.py", encoding="utf-8").read(); g = {}; exec(src, g); LAT, OTHER = g["LAT"], g["OTHER"]
MAP = {"asp": "asp", "bitterling": "bitterling"}
m, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip-2"); tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip-2"); m.eval(); names = list(dict.fromkeys(list(LAT.values()) + OTHER))
G = (118, 134, 130)
def on_grey(c, square=False):
    z = (max(c.size),) * 2 if square else c.size; p = int(.04 * max(c.size)); g = Image.new("RGB", (z[0] + 2 * p, z[1] + 2 * p), G); g.paste(c, ((g.size[0] - c.size[0]) // 2, (g.size[1] - c.size[1]) // 2), c); return g
def emb(c):
    f = m.encode_image(torch.stack([pre(on_grey(c, True)), pre(on_grey(c)), pre(on_grey(c.transpose(Image.FLIP_LEFT_RIGHT), True))])); f /= f.norm(dim=-1, keepdim=True); f = f.mean(0); return f / f.norm()
with torch.no_grad(): T = torch.stack([(lambda f: (f / f.norm(dim=-1, keepdim=True)).mean(0))(m.encode_text(tok([f"a photo of {n}.", f"a photo of the fish {n}", n]))) for n in names]); T /= T.norm(dim=-1, keepdim=True)
L = [(k, p) for k, v in json.load(open("fish.json", encoding="utf-8")).items() for p in v if not p.get("art")]
for f in sorted(glob.glob("look/c_*.png")):
    i = int(f[7:-4]); c = Image.open(f).convert("RGBA")
    with torch.no_grad(): s = (100 * emb(c)[None] @ T.T).softmax(-1)[0]
    w = LAT.get(L[i][0].replace(" ", "_")) or LAT.get({"common barbel": "barbel", "crucian carp": "crucian", "weatherfish": "weatherfish"}.get(L[i][0], ""), "?"); r = s.argsort(descending=True).tolist(); k = names.index(w) if w in names else -1
    print("ВИД", json.dumps({"n": i, "k": L[i][0], "f": L[i][1]["f"][:40], "own": round(float(s[k]), 3) if k >= 0 else None, "place": r.index(k) + 1 if k >= 0 else None, "top": [(names[j], round(float(s[j]), 3)) for j in r[:3]]}, ensure_ascii=False), flush=True)
