#!/usr/bin/env python3
"""Оценка содержания снимков (CLIP): целая живая рыба сбоку — наверх; люди, рисунки, еда, кости — вниз."""
import json, os, shutil, torch, open_clip
from PIL import Image
L = [("under", "a photo of one live fish swimming underwater, whole body, side view"), ("aqua", "a photo of a live fish in an aquarium, whole body, side view"), ("plain", "a photo of a whole fish on a plain white or black background, side view"),
     ("school", "a photo of a school of many fish underwater"), ("head", "a close-up photo of a fish head"), ("hand", "a photo of a person holding a caught fish"), ("dead", "a photo of a dead fish lying on grass, sand, ice or a table"),
     ("draw", "a drawing, painting or scientific illustration of a fish"), ("food", "cooked fish or raw fish as food on a plate"), ("museum", "a stuffed fish, museum specimen in a jar, skeleton or bones"),
     ("land", "a landscape with a river or a lake"), ("map", "a map, a diagram or a text"), ("eggs", "fish eggs or tiny fish larvae"), ("other", "a bird, a mammal, an insect or a plant"), ("top", "fish seen from above through the water surface"), ("boat", "people fishing, a boat or a fishing net")]
m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval(); torch.set_num_threads(4)
with torch.no_grad():
    T = m.encode_text(tok([x[1] for x in L])); T /= T.norm(dim=-1, keepdim=True)
idx = json.load(open("cand/index.json")); keep = {}
for key, rows in idx.items():
    names = [", ".join([key.replace("_", " ")])]
    for i in range(0, len(rows), 32):
        b = rows[i:i + 32]; ims = []
        for r in b:
            try: ims.append(pre(Image.open("cand/" + r["file"]).convert("RGB")))
            except Exception: ims.append(torch.zeros(3, 224, 224))
        with torch.no_grad(): F = m.encode_image(torch.stack(ims)); F /= F.norm(dim=-1, keepdim=True); P = (100 * F @ T.T).softmax(-1)
        for r, p in zip(b, P.tolist()):
            r["p"] = {n: round(v, 3) for (n, _), v in zip(L, p)}; r["score"] = round(r["p"]["under"] + r["p"]["aqua"] + .85 * r["p"]["plain"] + .25 * r["p"]["school"] + .15 * r["p"]["top"], 3)
    rows.sort(key=lambda r: -r["score"]); keep[key] = rows
    print(key, len(rows), [r["score"] for r in rows[:5]], flush=True)
os.makedirs("top", exist_ok=True); N = int(os.environ.get("TOP", "60"))
for key, rows in keep.items():
    os.makedirs("top/" + key, exist_ok=True)
    for r in rows[:N]: shutil.copy("cand/" + r["file"], "top/" + r["file"])
json.dump(keep, open("top/index.json", "w"), ensure_ascii=False)
