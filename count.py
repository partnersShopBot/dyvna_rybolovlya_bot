#!/usr/bin/env python3
"""Сколько свободных фото (CC0 / общественное достояние) есть по каждому виду. Наружу — только числа."""
import json, time, urllib.parse, collections
from qa1_common import LAT, get
def js(u):
    b = get(u, 4); return json.loads(b) if b else {}
KEYS = [k for k in LAT if k not in ("bighead",)]
print("вид | iNaturalist CC0: наблюдений (research), всего | фото CC0 на первой странице, крупных (≥1000) | Openverse cc0+pdm")
for k in KEYS:
    n = LAT[k]; q = urllib.parse.quote(n); t = js(f"https://api.inaturalist.org/v1/taxa?q={q}&rank=species&per_page=5"); time.sleep(1.1)
    tid = next((x["id"] for x in t.get("results", []) if x["name"] == n), None) or (t.get("results") or [{}])[0].get("id")
    a = js(f"https://api.inaturalist.org/v1/observations?taxon_id={tid}&photo_license=cc0&photos=true&quality_grade=research&per_page=200"); time.sleep(1.1)
    b = js(f"https://api.inaturalist.org/v1/observations?taxon_id={tid}&photo_license=cc0&photos=true&per_page=1"); time.sleep(1.1)
    ph = [p for o in a.get("results", []) for p in o.get("photos", []) if (p.get("license_code") or "") == "cc0"]
    big = sum(max((p.get("original_dimensions") or {}).get("width") or 0, (p.get("original_dimensions") or {}).get("height") or 0) >= 1000 for p in ph); us = collections.Counter(o["user"]["login"] for o in a.get("results", [])).most_common(3)
    o = js(f"https://api.openverse.org/v1/images/?q={urllib.parse.quote(chr(34) + n + chr(34))}&license=cc0,pdm&page_size=20"); src = collections.Counter(x.get("source") for x in o.get("results", [])); time.sleep(1.5)
    print(f"{k:16s} id {tid} | {a.get('total_results')} , {b.get('total_results')} | {len(ph)}, {big} | {o.get('result_count')} {dict(src)} | {us}", flush=True)
