#!/usr/bin/env python3
"""Свободные (CC0 / Public domain) снимки рыб в GBIF, кроме iNaturalist (он уже просмотрен). Наружу — только названия наборов, числа и подписи."""
import collections, json, re, sys, time, urllib.parse, urllib.request
S = {"zander": "Sander lucioperca", "asp": "Leuciscus aspius", "salmon": "Salmo salar", "wels_catfish": "Silurus glanis", "barbel": "Barbus barbus", "vimba": "Vimba vimba", "sabrefish": "Pelecus cultratus", "volga_pikeperch": "Sander volgensis", "weatherfish": "Misgurnus fossilis",
     "eel": "Anguilla anguilla", "crucian_carp": "Carassius carassius", "ide": "Leuciscus idus", "bitterling": "Rhodeus amarus", "white_bream": "Blicca bjoerkna", "bream": "Abramis brama", "grass_carp": "Ctenopharyngodon idella", "sturgeon": "Acipenser gueldenstaedtii"}
INAT = "50c9509d-22c7-4a22-a47d-8c48425ef4a7"; FREE = re.compile(r"publicdomain|cc0|public domain|no known copyright", re.I)
def get(u, **q):
    u = "https://api.gbif.org/v1/" + u + ("?" + urllib.parse.urlencode(q, doseq=True) if q else "")
    for k in range(4):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "fish-photo-check/1.0", "Accept": "application/json"}), timeout=60).read())
        except Exception as e: err = e; time.sleep(3 * (k + 1))
    print("  ошибка", u[:160], err); return {}
names = {}
def ds(k):
    if k not in names: names[k] = (get("dataset/" + k).get("title") or k)[:70]
    return names[k]
for key, lat in S.items():
    t = get("species/match", name=lat, kingdom="Animalia").get("usageKey"); f = get("occurrence/search", taxonKey=t, mediaType="StillImage", limit=0, facet="datasetKey", facetLimit=60); c = {x["name"]: x["count"] for x in (f.get("facets") or [{}])[0].get("counts", [])}
    print("ВИД", key, lat, t, "всего с фото", f.get("count"), "| наборов", len(c), flush=True); got = collections.Counter(); lic = collections.Counter(); rows = []
    for d, n in c.items():
        if d == INAT: continue
        off = 0
        while off < min(n, 3000):
            r = get("occurrence/search", taxonKey=t, mediaType="StillImage", datasetKey=d, limit=300, offset=off); off += 300
            for o in r.get("results", []):
                for m in o.get("media", []):
                    L = m.get("license") or ("" if m.get("rightsHolder") else o.get("license") or ""); lic[(ds(d)[:40], re.sub(r"https?://|creativecommons.org/|/legalcode|licenses/", "", L)[:40])] += 1
                    if FREE.search(L) and m.get("identifier"): got[ds(d)] += 1; rows.append((ds(d)[:40], o.get("basisOfRecord"), m.get("identifier"), (m.get("creator") or m.get("rightsHolder") or "")[:40], (m.get("title") or m.get("description") or "")[:60], o.get("key")))
            if r.get("endOfRecords", True): break
    print("   свободных:", dict(got)); print("   лицензии:", [f"{a}|{b}: {n}" for (a, b), n in lic.most_common(14)])
    live = [r for r in rows if r[1] not in ("PRESERVED_SPECIMEN", "FOSSIL_SPECIMEN", "MATERIAL_SAMPLE")]; print("   из них не музейных", len(live))
    for r in live[:25]: print("     ", *r, sep=" | ")
    for r in [r for r in rows if r not in live][:4]: print("      музей", *r, sep=" | ")
