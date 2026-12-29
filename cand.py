#!/usr/bin/env python3
"""Все свободные (PD/CC0) снимки вида — листами для просмотра глазами. Отбор только грубый и геометрический: рыба целиком в кадре, вытянутая, крупная. cand.py <ключ вида>"""
import io, json, math, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
import harvest as H
key = sys.argv[1]; os.makedirs("look", exist_ok=True); names = {"wild": ["Cyprinus carpio"], **H.SPECIES}[key]; T0 = time.time(); C = []; seen = set()
FREE = re.compile(r"^\s*(cc0|cc-zero|public domain|pd\b)", re.I)
for n in names:
    ts = H.cat_files(n, 3) + H.search_files(n)
    for m in H.info(list(dict.fromkeys(ts))):
        if m["title"] in seen or not FREE.match(m["lic"]) or m["mime"] not in ("image/jpeg", "image/png", "image/webp", "image/tiff") or m["w"] < 900 or H.BADNAME.search(m["title"]): continue
        seen.add(m["title"]); C.append({"src": "commons", "f": m["title"].split(":", 1)[1], "u": m["thumb"].split("?")[0].replace("/500px-", "/1280px-") if m.get("thumb") else m["url"], "orig": m["url"], "w": m["w"], "h": m["h"], "lic": m["lic"], "by": m["artist"][:80], "desc": m["desc"][:160]})
nc = len(C)
for n in names:
    for grade in ("research", "needs_id"):
        for page in (1, 2, 3):
            d = H.get("https://api.inaturalist.org/v1/observations?" + H.urllib.parse.urlencode({"taxon_name": n, "photo_license": "cc0", "quality_grade": grade, "per_page": 200, "page": page, "order_by": "votes"})) or {}; r = d.get("results", []); time.sleep(1.1)
            for o in r:
                for q in o.get("photos", [])[:4]:
                    od = q.get("original_dimensions") or {}
                    if q.get("license_code") != "cc0" or (od.get("width") or 0) < 1000 or q["id"] in seen: continue
                    seen.add(q["id"]); C.append({"src": "inat", "f": f"iNat {q['id']}", "u": q["url"].replace("/square.", "/large."), "orig": q["url"].replace("/square.", "/original."), "w": od["width"], "h": od["height"], "lic": "CC0", "by": o["user"]["login"], "desc": f"{o['taxon']['name'] if o.get('taxon') else ''} {grade} obs {o['id']}"})
            if len(r) < 200: break
        if sum(c["src"] == "inat" for c in C) > 400: break
print("НАЙДЕНО", key, "Commons", nc, "iNat", len(C) - nc, round(time.time() - T0), "с", flush=True)
def load(c):
    for u in (c["u"], c["orig"]):
        b = H.get(u, tries=3, raw=True)
        if b:
            try: im = ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert("RGB"); im.thumbnail((1280, 1280), Image.LANCZOS); return im
            except Exception: pass
F = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15) if os.path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") else ImageFont.load_default(); TW, TH = 390, 250; keep = []; mask = model("")
C = C[:nc] + C[nc:nc + 420]
with ThreadPoolExecutor(6) as ex:
    for c, im in zip(C, ex.map(load, C)):
        if im is None or time.time() - T0 > 55 * 60: continue
        try:
            s = im.copy(); s.thumbnail((640, 640), Image.LANCZOS); a = S.mask_of(s, mask); m, share = S.main_piece(a > .5); m = m > .5; ys, xs = np.nonzero(m)
            if len(xs) < 1200: continue
            p = np.stack([xs, ys], 1).astype(float); mu = p.mean(0); w, v = np.linalg.eigh(np.cov((p - mu).T)); ax = v[:, 1]; ax = ax if ax[0] >= 0 else -ax; t = (p - mu) @ ax; u = (p - mu) @ np.array([-ax[1], ax[0]]); L, B = t.max() - t.min(), u.max() - u.min(); h, ww = m.shape
            edge = (m[:2].sum() + m[-2:].sum() + m[:, :2].sum() + m[:, -2:].sum()) / 2 / L
            if share < .7 or L / B < 1.55 or edge > .06 or L * c["w"] / s.size[0] < 650: continue
            ang = math.degrees(math.atan2(ax[1], ax[0])); k = im.size[0] / s.size[0]; r = im.rotate(ang, Image.BICUBIC, center=(mu[0] * k, mu[1] * k), expand=False, fillcolor=(90, 90, 90)); x0, x1, y0, y1 = (mu[0] + t.min() - .05 * L) * k, (mu[0] + t.max() + .05 * L) * k, (mu[1] + u.min() - .06 * L) * k, (mu[1] + u.max() + .06 * L) * k; g = r.crop(tuple(map(round, (x0, y0, x1, y1)))); z = min((TW - 8) / g.size[0], (TH - 26) / g.size[1]); g = g.resize((max(1, round(g.size[0] * z)), max(1, round(g.size[1] * z))), Image.LANCZOS)
            c.update(ang=round(ang, 1), ratio=round(L / B, 2), len=round(L * c["w"] / s.size[0]), bbox=[round(xs.min() / ww, 3), round(ys.min() / h, 3), round(xs.max() / ww, 3), round(ys.max() / h, 3)]); keep.append((c, g))
        except Exception as e: print("сбой", c["f"], repr(e)[:100])
keep.sort(key=lambda x: (x[0]["src"] != "commons", -x[0]["len"])); keep = keep[:160]; per = 20; idx = []
for i in range(0, len(keep), per):
    sh = Image.new("RGB", (TW * 4, TH * 5), (40, 40, 40)); d = ImageDraw.Draw(sh)
    for j, (c, g) in enumerate(keep[i:i + per]): x, y = j % 4 * TW, j // 4 * TH; sh.paste(g, (x + (TW - g.size[0]) // 2, y + 22 + (TH - 24 - g.size[1]) // 2)); d.text((x + 4, y + 2), f"{i + j} {c['f'][:34]} {c['len']}", fill=(255, 255, 120), font=F); c["n"] = i + j; idx.append(c)
    sh.save(f"look/{key}_{i // per}.jpg", quality=86)
json.dump(idx, open(f"look/{key}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0); print("ГОДНЫХ ПО ФОРМЕ", key, len(idx), "Commons", sum(c["src"] == "commons" for c in idx), round(time.time() - T0), "с")
