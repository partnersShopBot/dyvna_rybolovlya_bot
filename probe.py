#!/usr/bin/env python3
"""Что отвечает сайт на запрос свободного снимка и отдаёт ли его официальный кеш GBIF. Наружу — коды ответа, типы и размеры."""
import hashlib, io, re, urllib.request, urllib.error
from PIL import Image
UA = "DyvnaRybolovlyaBot/1.0 (https://github.com/partnersShopBot/dyvna_rybolovlya_bot)"
def go(u):
    try: r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=90); b = r.read(); return r.status, r.headers.get("Content-Type"), b, r.geturl()
    except urllib.error.HTTPError as e: b = e.read(); return e.code, e.headers.get("Content-Type"), b, u
    except Exception as e: return 0, str(e)[:120], b"", u
Z = [(4460191127, "81512654"), (3722940939, "45897753"), (3822980557, "46283447"), (3822980557, "46283448"), (3996886775, "59479339"), (3732923450, "43530105"), (3732923450, "43530106"), (1973027456, "11521545"), (1957436652, "3777210")]
c, t, b, g = go("https://observation.org/robots.txt"); print("robots", c, t, len(b), re.sub(r"\s+", " ", b.decode("utf-8", "replace"))[:700])
for i, (k, n) in enumerate(Z):
    u = f"https://observation.org/photos/{n}.jpg"
    if i < 2: c, t, b, g = go(u); print("сайт", n, c, t, len(b), g, "|", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", b[:6000].decode("utf-8", "replace")))[:300] if not (t or "").startswith("image") else "")
    v = f"https://api.gbif.org/v1/image/cache/occurrence/{k}/media/{hashlib.md5(u.encode()).hexdigest()}"; c, t, b, g = go(v); s = ""
    try: s = Image.open(io.BytesIO(b)).size
    except Exception as e: s = re.sub(r"\s+", " ", b[:200].decode("utf-8", "replace"))
    print("GBIF", n, c, t, len(b), s, flush=True)
