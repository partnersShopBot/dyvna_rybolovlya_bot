#!/usr/bin/env python3
"""Временный сбор кандидатов: фото рыб с Wikimedia Commons (только открытые лицензии), отбор по содержанию снимка."""
import json, os, re, sys, time, threading, urllib.parse, urllib.request, html
from concurrent.futures import ThreadPoolExecutor
API = "https://commons.wikimedia.org/w/api.php"
UA = "DyvnaRybolovlyaBot/1.0 (https://github.com/partnersShopBot/dyvna_rybolovlya_bot)"
SPECIES = {
 "wels_catfish": ["Silurus glanis"], "northern_pike": ["Esox lucius"], "perch": ["Perca fluviatilis"],
 "common_carp": ["Cyprinus carpio", "Mirror carp"], "zander": ["Sander lucioperca"], "bream": ["Abramis brama"],
 "roach": ["Rutilus rutilus"], "silver_crucian": ["Carassius gibelio"], "crucian": ["Carassius carassius"],
 "rainbow_trout": ["Oncorhynchus mykiss"], "brown_trout": ["Salmo trutta fario", "Salmo trutta"], "salmon": ["Salmo salar"],
 "grayling": ["Thymallus thymallus"], "burbot": ["Lota lota"], "tench": ["Tinca tinca"], "asp": ["Leuciscus aspius", "Aspius aspius"],
 "chub": ["Squalius cephalus", "Leuciscus cephalus"], "ruffe": ["Gymnocephalus cernua", "Gymnocephalus cernuus"], "eel": ["Anguilla anguilla"],
 "sturgeon": ["Acipenser gueldenstaedtii", "Acipenser stellatus", "Acipenser baerii", "Acipenser sturio", "Huso huso"], "sterlet": ["Acipenser ruthenus"],
 "bleak": ["Alburnus alburnus"], "silver_carp": ["Hypophthalmichthys molitrix"], "bighead": ["Hypophthalmichthys nobilis"],
 "grass_carp": ["Ctenopharyngodon idella"], "white_bream": ["Blicca bjoerkna"], "round_goby": ["Neogobius melanostomus"], "sabrefish": ["Pelecus cultratus"],
 "ide": ["Leuciscus idus"], "barbel": ["Barbus barbus"], "gudgeon": ["Gobio gobio"], "volga_pikeperch": ["Sander volgensis"],
 "weatherfish": ["Misgurnus fossilis"], "rudd": ["Scardinius erythrophthalmus"], "blue_bream": ["Ballerus ballerus", "Abramis ballerus"],
 "bitterling": ["Rhodeus amarus", "Rhodeus sericeus"], "vimba": ["Vimba vimba"], "minnow": ["Phoxinus phoxinus"], "pumpkinseed": ["Lepomis gibbosus"],
}
BADCAT = re.compile(r"illustrat|anatom|as food|dishes|cuisine|distribution|map|stamp|in art|heraldr|skelet|fossil|coat|logo|audio|video|dna|histolog|parasit|market|canned|smoked|recipes|egg", re.I)
BADNAME = re.compile(r"\b(map|distribution|range|stamp|coin|logo|icon|skelet|skull|bones?|otolith|drawing|illustration|plate|fmib|iconographia|naturalis|karyotyp|chromosom|recipe|soup|smoked|fried|market|coat of arms|wappen|herb|verbreitung)\b", re.I)
lock = threading.Lock(); last = [0.0]

def get(url, tries=5, raw=False):
    for i in range(tries):
        with lock:
            w = last[0] + 0.06 - time.time()
            if w > 0: time.sleep(w)
            last[0] = time.time()
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60)
            b = r.read(); return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code in (404, 400): return None
            time.sleep(min(60, int(e.headers.get("Retry-After") or 0) or 3 * (i + 1)))
        except Exception: time.sleep(2 * (i + 1))
    return None

def api(**p):
    p.update(format="json", formatversion="2", maxlag="8"); return get(API + "?" + urllib.parse.urlencode(p)) or {}

def cat_files(cat, depth=2, seen=None):
    seen = seen if seen is not None else set()
    if cat in seen or len(seen) > 40: return []
    seen.add(cat); out = []; cont = {}
    while True:
        d = api(action="query", list="categorymembers", cmtitle="Category:" + cat, cmtype="file|subcat", cmlimit="500", **cont)
        for m in d.get("query", {}).get("categorymembers", []):
            t = m["title"]
            if t.startswith("File:"): out.append(t)
            elif depth and not BADCAT.search(t): out += cat_files(t.split(":", 1)[1], depth - 1, seen)
        cont = d.get("continue") or {}
        if not cont or len(out) > 900: break
    return out

def search_files(q):
    d = api(action="query", list="search", srsearch=f'"{q}" filetype:bitmap', srnamespace="6", srlimit="300")
    return [x["title"] for x in d.get("query", {}).get("search", [])]

def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def info(titles):
    out = []
    for i in range(0, len(titles), 40):
        d = api(action="query", titles="|".join(titles[i:i + 40]), prop="imageinfo", iiprop="url|size|mime|extmetadata|user", iiurlwidth="500",
                iiextmetadatafilter="LicenseShortName|LicenseUrl|Artist|Credit|ImageDescription|Attribution|UsageTerms|Copyrighted|DateTimeOriginal")
        for p in d.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [None])[0]
            if not ii: continue
            m = {k: clean(v.get("value") if isinstance(v, dict) else v) for k, v in (ii.get("extmetadata") or {}).items()}
            out.append({"title": p["title"], "w": ii["width"], "h": ii["height"], "mime": ii["mime"], "url": ii["url"], "thumb": ii.get("thumburl"), "page": ii["descriptionurl"], "user": ii.get("user"),
                        "lic": m.get("LicenseShortName", ""), "licurl": m.get("LicenseUrl", ""), "artist": m.get("Artist", "")[:160], "credit": m.get("Credit", "")[:160], "attr": m.get("Attribution", "")[:160], "desc": m.get("ImageDescription", "")[:300], "date": m.get("DateTimeOriginal", "")[:30]})
    return out

def main():
    only = sys.argv[1:] ; allmeta = {}
    os.makedirs("cand", exist_ok=True)
    for key, names in SPECIES.items():
        if only and key not in only: continue
        t = []
        for n in names: t += cat_files(n) + search_files(n)
        t = [x for x in dict.fromkeys(t) if re.search(r"\.(jpe?g|png|webp|tiff?)$", x, re.I) and not BADNAME.search(x)][:900]
        meta = [m for m in info(t) if m["w"] >= 900 and m["h"] >= 450 and m["mime"] in ("image/jpeg", "image/png", "image/webp") and m["thumb"]]
        os.makedirs(f"cand/{key}", exist_ok=True)
        def dl(a):
            i, m = a; b = get(m["thumb"], raw=True)
            if b and len(b) > 3000:
                m["file"] = f"{key}/{i:04d}.jpg"; open("cand/" + m["file"], "wb").write(b)
        with ThreadPoolExecutor(6) as ex: list(ex.map(dl, enumerate(meta)))
        allmeta[key] = [m for m in meta if m.get("file")]
        print(key, "файлов:", len(t), "подходят по размеру:", len(meta), "скачано:", len(allmeta[key]), flush=True)
    json.dump(allmeta, open("cand/index.json", "w"), ensure_ascii=False)
if __name__ == "__main__": main()
