#!/usr/bin/env python3
"""Свободные фото (CC0, общественное достояние) по названиям рыбы на разных языках: Commons и Openverse (Flickr и др.). Наружу — числа."""
import io, json, os, re, sys, time, urllib.parse, collections
import harvest_fn as H
from qa1_common import LAT, get
from PIL import Image
key = sys.argv[1]; FREE = re.compile(r"\s*(public domain|cc0|pd|no restrictions)", re.I)
N = {"wels_catfish": "Silurus glanis|wels catfish|wels|sheatfish|Flusswaller|Waller Fisch|silure glane|silure|siluro|sumec velký|sum europejski|сом обыкновенный|сом рыба|сом європейський|harcsa|meerval|somn pește|European catfish|yayın balığı|Europäischer Wels|samas|europæisk malle",
     "zander": "Sander lucioperca|Stizostedion lucioperca|Lucioperca lucioperca|Lucioperca sandra|zander|pikeperch|pike-perch|sandre|candát|sandacz|судак|gös|kuha|süllő|fogas hal|snoekbaars|șalău|sterkas|starkis|koha kala|Hechtbarsch|Schill Fisch|lucioperca",
     "asp": "Aspius aspius|Leuciscus aspius|asp fish|Rapfen|Schied Fisch|boleń|bolen dravý|жерех|білизна риба|balin hal|roofblei|avat pește|toutain|salatis|tõugjas",
     "salmon": "Salmo salar|Atlantic salmon|Atlantischer Lachs|saumon atlantique|łosoś atlantycki|атлантический лосось|семга|lohi kala|atlantisk laks|atlantlax",
     "barbel": "Barbus barbus|barbel fish|Flussbarbe|barbeau fluviatile|barbo comune|brzana|parma obecná|марена риба|усач обыкновенный|márna|barbeel",
     "vimba": "Vimba vimba|Zährte|certa ryba|podoustev|рыбец|рибець|vimb kala|vimma|blauwneus|szilvaorrú keszeg|morunaș|žiobris",
     "volga_pikeperch": "Sander volgensis|Stizostedion volgense|берш|kősüllő|candát východní|Wolgazander",
     "weatherfish": "Misgurnus fossilis|weatherfish|weather loach|Schlammpeitzger|piskorz|piskoř pruhovaný|вьюн рыба|в'юн риба|modderkruiper|loche d'étang|réticsík|țipar",
     "sabrefish": "Pelecus cultratus|Ziege Fisch|Sichling|sabrefish|ciosa|ostrucha křivočará|чехонь|чехоня|garda hal|sabiță|skärkniv fisk|miekkasärki|nugakala",
     "eel": "Anguilla anguilla|European eel|Europäischer Aal|anguille|węgorz|úhoř říční|угорь|вугор|angolna|paling vis|ål fisk"}[key].split("|")
seen = set()
for f in ("top/index.json", "free/index.json"):
    if os.path.exists(f): seen |= {r["title"] for r in json.load(open(f)).get(key, []) if FREE.match(r.get("lic") or "")}
T = []
for n in N:
    for q in (f'"{n}" haslicense:unrestricted filetype:bitmap', f'intitle:"{n}" haslicense:unrestricted filetype:bitmap'): T += [x["title"] for x in H.api(action="query", list="search", srsearch=q, srnamespace="6", srlimit="200").get("query", {}).get("search", [])]
T = [t for t in dict.fromkeys(T) if t not in seen and re.search(r"\.(jpe?g|png|webp)$", t, re.I) and not H.BADNAME.search(t)]
M = [m for m in H.info(T[:900]) if FREE.match(m["lic"]) and max(m["w"], m["h"]) >= 900 and m["mime"] in ("image/jpeg", "image/png", "image/webp") and m["thumb"]]
for m in M: m["small"] = m["thumb"]
O = []
for n in N[:3] + [x for x in N if x in ("zander", "pikeperch", "wels", "sheatfish", "European catfish")]:
    b = get(f"https://api.openverse.org/v1/images/?q={urllib.parse.quote(n)}&license=cc0,pdm&page_size=20", 2)
    for x in (json.loads(b).get("results", []) if b else []):
        if x.get("source") in ("wikimedia", "inaturalist", "phylopic", "rawpixel", "europeana") or max(x.get("width") or 0, x.get("height") or 0) < 900: continue
        O.append(dict(title=f"Openverse {x['id']}", w=x["width"], h=x["height"], url=x["url"], thumb=x["url"], small=x["url"], lic="CC0" if x["license"] == "cc0" else "Public domain", licurl=x.get("license_url") or "", artist=x.get("creator") or "", credit=x.get("source"), attr="", desc=(x.get("title") or "")[:200], page=x.get("foreign_landing_url"), user=x.get("creator") or "", date=""))
    time.sleep(3)
O = list({o["title"]: o for o in O}.values())
import torch, open_clip
L = json.load(open("rank_q.json")); m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval(); torch.set_num_threads(4); out = []; best = collections.Counter()
with torch.no_grad():
    F0 = m.encode_text(tok([x[1] for x in L])); F0 /= F0.norm(dim=-1, keepdim=True)
    for r in M + O:
        try: im = Image.open(io.BytesIO(get(r["small"], 3))).convert("RGB")
        except Exception: continue
        f = m.encode_image(pre(im)[None]); f /= f.norm(dim=-1, keepdim=True); p = (100 * f @ F0.T).softmax(-1)[0].tolist(); r["p"] = {k: round(v, 3) for (k, _), v in zip(L, p)}; top = max(r["p"], key=r["p"].get); best[top] += 1
        if top in ("land", "map", "other", "boat", "food") or r["p"]["draw"] > .5: continue
        r["score"] = round(r["p"]["under"] + r["p"]["aqua"] + .85 * r["p"]["plain"] + .15 * r["p"]["top"], 3); out.append(r)
os.makedirs("top", exist_ok=True); json.dump({key: out}, open("top/index.json", "w"), ensure_ascii=False)
print(f"ПОИСК {key}: названий {len(N)}, новых файлов {len(T)}, свободных крупных {len(M)}, Openverse {len(O)}, похоже на рыбу {len(out)} | {dict(best.most_common(8))}"); [print("   ", r["title"][:90], "|", r["w"], "x", r["h"], "|", r["lic"], "|", (r.get("desc") or "")[:70].replace("\n", " ")) for r in out[:40]]
