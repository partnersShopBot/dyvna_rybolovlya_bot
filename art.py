#!/usr/bin/env python3
"""Старинные цветные рисунки рыб в общественном достоянии (по ним видно точный вид): кандидаты в top/index.json для qa4.py. Наружу — числа и подписи."""
import json, os, re, sys, collections
import harvest_fn as H
from qa1_common import LAT
key = sys.argv[1]; names = list(dict.fromkeys([LAT[key]] + H.SPECIES.get(key, []))); FREE = re.compile(r"\s*(public domain|cc0|pd)", re.I)
WORDS = ("illustration", "drawing", "painting", "plate", "Sundman", "Wright", "Bloch", "Fries", "Smitt", "Flussfische", "Süsswasserfische", "poissons", "fishes", "Gervais", "Couch", "Lydon", "Houghton", "Heckel", "Vogt", "Denton", "Iconographia")
T = []; cats = []
for n in names:
    d = H.api(action="query", list="search", srsearch=f'"{n}"', srnamespace="14", srlimit="60"); cs = [x["title"].split(":", 1)[1] for x in d.get("query", {}).get("search", [])]
    cs = [c for c in cs if re.search(r"illustrat|drawing|paint|art\b|plates|scientific", c, re.I) and n.split()[1].lower() in c.lower()]; cats += cs
    for c in cs[:6]: T += H.cat_files(c, 1)
    for w in WORDS: T += [x["title"] for x in H.api(action="query", list="search", srsearch=f'"{n}" {w} filetype:bitmap', srnamespace="6", srlimit="40").get("query", {}).get("search", [])]
    for f in H.cat_files(n, 1): T.append(f)
T = [x for x in dict.fromkeys(T) if re.search(r"\.(jpe?g|png|webp|tiff?)$", x, re.I) and not re.search(r"\b(map|distribution|range|stamp|coin|logo|skelet|skull|bones?|otolith|karyotyp|recipe|smoked|market|coat of arms|wappen|x-ray|radiograph)\b", x, re.I)]
M = [m for m in H.info(T[:700]) if FREE.match(m["lic"]) and m["w"] >= 800 and m["mime"] in ("image/jpeg", "image/png", "image/webp", "image/tiff") and m["thumb"]]
import torch, open_clip
from PIL import Image
import io
L = json.load(open("rank_q.json")); m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval(); torch.set_num_threads(4); out = []
with torch.no_grad():
    F0 = m.encode_text(tok([x[1] for x in L])); F0 /= F0.norm(dim=-1, keepdim=True)
    for r in M:
        try:
            im = Image.open(io.BytesIO(H.get(r["thumb"], raw=True))).convert("RGB"); f = m.encode_image(pre(im)[None]); f /= f.norm(dim=-1, keepdim=True); p = (100 * f @ F0.T).softmax(-1)[0].tolist(); P = {k: v for (k, _), v in zip(L, p)}
            import numpy as np
            a = np.asarray(im.resize((64, 64)), float); r["sat"] = float((a.max(2) - a.min(2)).mean())
            if P["draw"] < .3 or P["map"] > .4: continue
            r["p"] = {}; r["score"] = 1 + min(r["w"], 3000) / 3000 + min(r["sat"], 60) / 60; r["draw"] = round(P["draw"], 2); out.append(r)
        except Exception as e: print("не открылось", r["title"][:50], type(e).__name__)
if not re.match(r"File:.*tif", "x"): pass
for r in out:                                                                 # tiff браузерной копией
    if r["mime"] == "image/tiff": r["url"] = r["thumb"].replace("/500px-", "/1920px-")
os.makedirs("top", exist_ok=True); json.dump({key: out}, open("top/index.json", "w"), ensure_ascii=False)
print(f"РИСУНКИ {key}: категории {cats[:8]}, файлов {len(T)}, свободных {len(M)}, рисунков {len(out)}")
