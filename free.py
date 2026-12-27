#!/usr/bin/env python3
"""Кандидаты, под которыми автора указывать не нужно: CC0 с iNaturalist и общественное достояние / CC0 с Commons. Оценка содержания (CLIP) по уменьшенным копиям. Наружу — числа."""
import io, json, os, re, sys, time, urllib.parse, collections
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
from qa1_common import LAT, get
FREE = re.compile(r"\s*(public domain|cc0|pd)", re.I); TOP = json.load(open("top/index.json")); DONE = json.load(open("done.json")); T3 = json.load(open("taken3.json")); t0 = time.time()
MORE = {"sturgeon": ["Acipenser stellatus", "Acipenser baerii", "Acipenser sturio"], "minnow": ["Phoxinus"], "gudgeon": ["Gobio"], "barbel": ["Barbus barbus"]}
def js(u):
    b = get(u, 4); return json.loads(b) if b else {}
def inat(name):
    t = js(f"https://api.inaturalist.org/v1/taxa?q={urllib.parse.quote(name)}&per_page=10"); time.sleep(1); tid = next((x["id"] for x in t.get("results", []) if x["name"] == name), None); out = []; tot = 0
    if not tid: print("нет такого вида на iNaturalist:", name); return [], 0
    for page in range(1, 5):
        a = js(f"https://api.inaturalist.org/v1/observations?taxon_id={tid}&photo_license=cc0&photos=true&per_page=200&page={page}&order_by=id"); time.sleep(1); R = a.get("results", []); tot = a.get("total_results", 0)
        for o in R:
            for p in o.get("photos", []):
                d = p.get("original_dimensions") or {}; w, h = d.get("width") or 0, d.get("height") or 0
                if (p.get("license_code") or "") != "cc0" or max(w, h) < 900 or not p.get("url"): continue
                u = re.sub(r"/square\.", "/original.", p["url"].split("?")[0])
                if "/original." not in u: continue
                out.append(dict(title=f"iNat {p['id']}", w=w, h=h, url=u, thumb=u, small=u.replace("/original.", "/medium."), lic="CC0", licurl="https://creativecommons.org/publicdomain/zero/1.0/", artist=o["user"]["login"], credit="iNaturalist", attr="", desc=f"{name}; {o.get('quality_grade')}; obs {o['id']}", page=f"https://www.inaturalist.org/photos/{p['id']}", user=o["user"]["login"], date=str(o.get("observed_on") or "")))
        if len(R) < 200: break
    return out, tot
import torch, open_clip
src = open("rank_q.json", encoding="utf-8").read(); L = json.loads(src)
m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval(); torch.set_num_threads(4)
with torch.no_grad(): T = m.encode_text(tok([x[1] for x in L])); T /= T.norm(dim=-1, keepdim=True)
IDX = {}
for key in LAT:
    if key == "bighead": continue
    rows = [r for r in TOP.get(key, []) if FREE.match(r.get("lic") or "")]; old = len(rows); rows = [r for r in rows if r["title"] not in set(DONE.get(key, [])) | set(T3.get(key, []))]; c0 = len(rows); new = []; tot = []
    for n in dict.fromkeys([LAT[key]] + MORE.get(key, [])): a, t_ = inat(n); new += a; tot.append(t_)
    seen = set(); new = [r for r in new if not (r["title"] in seen or seen.add(r["title"]))]
    def dl(r): b = get(r["small"], 3); return pre(Image.open(io.BytesIO(b)).convert("RGB")) if b else None
    def safe(r):
        try: return dl(r)
        except Exception: return None
    with ThreadPoolExecutor(8) as ex: ims = list(ex.map(safe, new))
    good = [(r, i) for r, i in zip(new, ims) if i is not None]
    for k in range(0, len(good), 32):
        with torch.no_grad(): F = m.encode_image(torch.stack([i for _, i in good[k:k + 32]])); F /= F.norm(dim=-1, keepdim=True); P = (100 * F @ T.T).softmax(-1).tolist()
        for (r, _), p in zip(good[k:k + 32], P): r["p"] = {n: round(v, 3) for (n, _), v in zip(L, p)}; r["score"] = round(r["p"]["under"] + r["p"]["aqua"] + .85 * r["p"]["plain"] + .25 * r["p"]["school"] + .15 * r["p"]["top"], 3)
    IDX[key] = rows + [r for r, _ in good]; best = collections.Counter(max(r["p"], key=r["p"].get) for r, _ in good)
    print(f"{key:16s} Commons свободных {old}, ещё не смотрел {c0} | iNat наблюдений {tot}, фото CC0 {len(new)}, скачано {len(good)} | что на них: {dict(best.most_common(5))} | {round(time.time() - t0)} с", flush=True)
os.makedirs("free", exist_ok=True); json.dump(IDX, open("free/index.json", "w"), ensure_ascii=False)
