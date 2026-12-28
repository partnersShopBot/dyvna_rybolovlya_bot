#!/usr/bin/env python3
"""Свободные (CC0, общественное достояние) снимки редких рыб, в том числе музейные экспонаты с подписью вида. Наружу — названия файлов и числа."""
import collections, io, json, os, re, sys, time
import harvest_fn as H
from qa1_common import LAT, get
from PIL import Image
key = sys.argv[1]; FREE = re.compile(r"\s*(public domain|cc0|pd|no restrictions)", re.I); t0 = time.time()
src = open("free2.py", encoding="utf-8").read(); i = src.index("N = {"); j = src.index("}[key].split"); NAMES = eval(src[i + 4:j + 1]); H.SPECIES.setdefault("sturgeon", [])
SKIP = re.compile(r"\b(map|distribution|range|stamp|coin|logo|icon|skelet\w*|skull|bones?|otolith|fmib|iconographia|karyotyp|chromosom|recipe|soup|smoked|fried|market|coat of arms|wappen|verbreitung|fossil\w*)\b", re.I)
lat = H.SPECIES[key]; N = list(dict.fromkeys(lat + NAMES.get(key, "").split("|"))); N = [n for n in N if n]; T = []
for n in lat: T += H.cat_files(n, 3)
for n in N:
    for q in (f'"{n}" haslicense:unrestricted filetype:bitmap',) + ((f'"{n}" (museum OR exhibit OR Naturkunde OR muzeum OR musée OR museet OR diorama) haslicense:unrestricted filetype:bitmap',) if n in lat[:2] else ()):
        T += [x["title"] for x in H.api(action="query", list="search", srsearch=q, srnamespace="6", srlimit="300").get("query", {}).get("search", [])]
T = [t for t in dict.fromkeys(T) if re.search(r"\.(jpe?g|png|webp|tiff?)$", t, re.I) and not SKIP.search(t)]
A = H.info(T[:1500]); M = [m for m in A if FREE.match(m["lic"]) and max(m["w"], m["h"]) >= 800 and m["thumb"]]
known = set(json.load(open("known.json")).get(key, []))
import torch, open_clip
L = json.load(open("rank_q.json")); m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval(); torch.set_num_threads(4); out = []; best = collections.Counter()
with torch.no_grad():
    F0 = m.encode_text(tok([x[1] for x in L])); F0 /= F0.norm(dim=-1, keepdim=True)
    for r in M:
        r["small"] = r["thumb"]
        try: im = Image.open(io.BytesIO(get(r["thumb"], 3))).convert("RGB")
        except Exception: best["не скачалось"] += 1; continue
        f = m.encode_image(pre(im)[None]); f /= f.norm(dim=-1, keepdim=True); p = (100 * f @ F0.T).softmax(-1)[0].tolist(); r["p"] = {k: round(v, 3) for (k, _), v in zip(L, p)}; top = max(r["p"], key=r["p"].get); best[top] += 1; r["top"] = top
        r["score"] = round(r["p"]["under"] + r["p"]["aqua"] + .85 * r["p"]["plain"] + .5 * r["p"]["museum"], 3)
        if top in ("land", "map", "other", "boat", "food", "eggs", "draw") or r["title"] in known: continue
        out.append(r)
os.makedirs("top", exist_ok=True); json.dump({key: out}, open("top/index.json", "w"), ensure_ascii=False)
print(f"ПОИСК {key}: файлов {len(T)}, свободных от 800 точек {len(M)}, уже разобрано {sum(r['title'] in known for r in M)}, новых похожих на рыбу {len(out)} | {dict(best.most_common(12))} | {round(time.time() - t0)} с")
for r in sorted(M, key=lambda r: -r.get("score", 0)):
    if r.get("top") not in ("draw", None): print("  ФАЙЛ", "новый" if r["title"] not in known else "был  ", r["title"][5:100], "|", r["w"], "x", r["h"], "|", r["lic"], "|", r.get("top"), "|", (r.get("desc") or "")[:80].replace("\n", " "))
if os.environ.get("GITHUB_ENV"): open(os.environ["GITHUB_ENV"], "a").write(f"FOUND={len(out)}\n")
