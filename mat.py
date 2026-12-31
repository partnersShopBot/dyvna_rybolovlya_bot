#!/usr/bin/env python3
"""Материалы для примера ролика: вырезки рыб в полном размере, вертикальные сцены без рыбы и карты глубины. В Telegram ничего не уходит."""
import io, json, os, sys, urllib.request
import autopost as A
S, model = A.fish_tools()
import numpy as np, onnxruntime as ort
from PIL import Image
os.makedirs("mat", exist_ok=True); N = json.load(open("fish.json", encoding="utf-8"))
WANT = [("perch", "iNat 537599623"), ("perch", "iNat 217690139"), ("perch", "Perca fluviatilis Prague Vltava 2"), ("perch", "Perca fluviatilis Prague Vltava 3"), ("perch", "Perca fluviatilis 2008 G1"),
        ("northern pike", "Esox lucius Prague Vltava 1"), ("northern pike", "Esox lucius Prague Vltava 2"), ("northern pike", "Esox lucius juvenile"), ("northern pike", "iNat 139913636"), ("northern pike", "Esox on snow"),
        ("tench", "Tinca tinca Prague Vltava 1"), ("tench", "Tinca tinca Prague Vltava 3"), ("zander", "Sander lucioperca 1"), ("zander", "iNat 435417903"), ("burbot", "Burbot (51239920460)")]
info = {}
for i, (k, n) in enumerate(WANT):
    p = next(p for p in N[k] if p["f"].startswith(n)); A.restart_clock()
    try: c = A.fish_cut(p)
    except Exception as e: print("сбой", k, n, repr(e)[:200]); continue
    f = f"fish_{k.replace(' ', '_')}_{sum(v['k'] == k for v in info.values())}.png"; c.save("mat/" + f); info[f] = {"k": k, "f": p["f"], "eye": p["eye"][:2], "size": c.size}; print(f, p["f"][:50], c.size, flush=True)
W = A.WATER; SC = [("open0", W["open"][0]), ("open1", W["open"][1]), ("weeds0", W["weeds"][0]), ("weeds2", W["weeds"][2]), ("snag0", W["snag"][0]), ("deep0", W["deep"][0]), ("sand0", W["sand"][0]), ("gravel0", W["gravel"][0])]
HEAD = "Vertical underwater photograph of an empty place, portrait format. "
try:
    b = None
    for u in ("https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx", "https://huggingface.co/Xenova/depth-anything-small-hf/resolve/main/onnx/model.onnx"):
        try: b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": A.UA}), timeout=120).read(); print("глубина", u, len(b)); break
        except Exception as e: print("нет", u, repr(e)[:120])
    D = ort.InferenceSession(b) if b else None
except Exception as e: D = None; print("глубина не загрузилась", repr(e)[:200])
def depth(im):
    w, h = im.size; z = 700 / max(w, h); s = (round(w * z / 14) * 14, round(h * z / 14) * 14); x = np.asarray(im.resize(s, Image.BICUBIC), np.float32) / 255; x = ((x - [.485, .456, .406]) / [.229, .224, .225]).astype(np.float32).transpose(2, 0, 1)[None]
    d = D.run(None, {D.get_inputs()[0].name: x})[0].squeeze(); d = (d - d.min()) / max(1e-6, d.max() - d.min()); return Image.fromarray(np.uint8(d * 255)).resize((w, h), Image.BICUBIC)
for n, w in SC:
    A.restart_clock()
    for t in range(2):
        try: im = Image.open(io.BytesIO(A.paint(A.SCENE_MODEL, HEAD + w + "." + A.SCENE_TAIL, None, A.BUDGET_ALL, (864, 1536)))).convert("RGB")
        except Exception as e: print("сбой сцены", n, repr(e)[:200]); continue
        g = A.scene_guests(im); im = S.no_porthole(im); print("сцена", n, im.size, "лишнее:", g, flush=True)
        if not g: break
    im.save(f"mat/scene_{n}.jpg", quality=95)
    if D is not None: depth(im).save(f"mat/depth_{n}.png")
json.dump(info, open("mat/info.json", "w"), ensure_ascii=False); print("нейроны", round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())))
