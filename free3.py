#!/usr/bin/env python3
"""Свободные (CC0 / Public domain) снимки живой рыбы из каталога GBIF: Observation.org, arter.dk и другие, кроме iNaturalist (он уже просмотрен) и музеев. Наружу — числа."""
import collections, io, json, os, re, sys, time, urllib.parse, urllib.request
from PIL import Image
from qa1_common import LAT, get
key = sys.argv[1]; INAT = "50c9509d-22c7-4a22-a47d-8c48425ef4a7"; FREE = re.compile(r"publicdomain|cc0|public domain", re.I); t0 = time.time()
MORE = {"sturgeon": ["Acipenser stellatus", "Acipenser baerii"], "gudgeon": ["Gobio"], "bitterling": ["Rhodeus sericeus"], "silver_crucian": ["Carassius auratus"], "rudd": []}
def js(u, **q):
    u = "https://api.gbif.org/v1/" + u + "?" + urllib.parse.urlencode(q, doseq=True)
    for k in range(5):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "fish-photo-check/1.0", "Accept": "application/json"}), timeout=90).read())
        except Exception as e: err = e; time.sleep(4 * (k + 1))
    print("ошибка GBIF", str(err)[:100]); return {}
BOR = ["HUMAN_OBSERVATION", "OBSERVATION", "OCCURRENCE", "LIVING_SPECIMEN"]; rows = []; seen = set(); nrec = 0; names = {}
for lat in [LAT[key]] + MORE.get(key, []):
    m = js("species/match", name=lat, kingdom="Animalia"); t = m.get("usageKey")
    if not t or m.get("matchType") == "NONE": print("нет вида", lat); continue
    f = js("occurrence/search", taxonKey=t, mediaType="StillImage", basisOfRecord=BOR, limit=0, facet="datasetKey", facetLimit=60)
    for c in (f.get("facets") or [{}])[0].get("counts", []):
        if c["name"] == INAT or "observation.org" in (js("dataset/" + c["name"]).get("title") or "").lower(): continue      # Observation.org роботам с GitHub не отвечает — туда не ходим
        off = 0
        while off < min(c["count"], 30000) and time.time() - t0 < 1200:
            r = js("occurrence/search", taxonKey=t, mediaType="StillImage", basisOfRecord=BOR, datasetKey=c["name"], limit=300, offset=off); off += 300; nrec += len(r.get("results", []))
            for o in r.get("results", []):
                for m_ in o.get("media", []):
                    u = m_.get("identifier") or ""
                    if not FREE.search(m_.get("license") or "") or not u or u in seen or "observation.org" in u or "waarneming.nl" in u: continue
                    seen.add(u); src = re.sub(r"^https?://(www\.|assets[^.]*\.)?", "", u).split("/")[0]; no = re.sub(r"\.(jpe?g|png)$", "", u.rstrip("/").split("/")[-1], flags=re.I)
                    rows.append(dict(title=f"{src} {no}", url=u, thumb=u, small=u, lic="CC0", licurl=m_.get("license"), artist=m_.get("creator") or m_.get("rightsHolder") or "", credit=o.get("datasetName") or src, attr="", desc=f"{lat}; {o.get('lifeStage') or ''}; obs {o.get('key')}", page=m_.get("references") or o.get("references") or f"https://www.gbif.org/occurrence/{o.get('key')}", user="", date=(o.get("eventDate") or "")[:10]))
            if r.get("endOfRecords", True): break
import torch, open_clip
L = json.load(open("rank_q.json")); m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval(); torch.set_num_threads(4); out = []; best = collections.Counter(); why = collections.Counter(); sizes = collections.Counter()
with torch.no_grad():
    F0 = m.encode_text(tok([x[1] for x in L])); F0 /= F0.norm(dim=-1, keepdim=True)
    for r in rows:
        if time.time() - t0 > 2400: why["время"] += 1; continue
        try: b = get(r["url"], 3); im = Image.open(io.BytesIO(b)); r["w"], r["h"] = im.size; im = im.convert("RGB")
        except Exception as e: why["не скачалось " + type(e).__name__] += 1; continue
        sizes[max(im.size) // 200 * 200] += 1
        if max(im.size) < 800: why["мелкое"] += 1; continue
        im.thumbnail((800, 800)); f = m.encode_image(pre(im)[None]); f /= f.norm(dim=-1, keepdim=True); p = (100 * f @ F0.T).softmax(-1)[0].tolist(); r["p"] = {k: round(v, 3) for (k, _), v in zip(L, p)}; top = max(r["p"], key=r["p"].get); best[top] += 1
        if top in ("land", "map", "other", "boat", "food") or r["p"]["draw"] > .5: continue
        r["score"] = round(r["p"]["under"] + r["p"]["aqua"] + .85 * r["p"]["plain"] + .15 * r["p"]["top"], 3); out.append(r)
os.makedirs("top", exist_ok=True); json.dump({key: out}, open("top/index.json", "w"), ensure_ascii=False)
print(f"ПОИСК {key}: записей {nrec}, свободных снимков {len(rows)}, авторы {dict(collections.Counter(r['artist'] for r in rows).most_common(6))}, размеры {dict(sorted(sizes.items()))}, отсев {dict(why)}, похоже на рыбу {len(out)} | {dict(best.most_common(8))} | {round(time.time() - t0)} с")
if os.environ.get("GITHUB_ENV"): open(os.environ["GITHUB_ENV"], "a").write(f"FOUND={len(out)}\n")
