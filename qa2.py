#!/usr/bin/env python3
"""Отбор снимков, шаг 2: одна ли рыба, нет ли рук, где голова, тот ли вид. Наружу — только числа и подписи с Commons."""
import json, os, sys, time
import numpy as np, torch
from PIL import Image, ImageOps
key = sys.argv[1]; torch.set_num_threads(4); Image.MAX_IMAGE_PIXELS = None
D = json.load(open("w/qa1.json")); rows, meta = D["rows"], D["meta"]
LAT = {"wels_catfish": "Silurus glanis", "northern_pike": "Esox lucius", "perch": "Perca fluviatilis", "common_carp": "Cyprinus carpio", "zander": "Sander lucioperca", "bream": "Abramis brama", "roach": "Rutilus rutilus", "silver_crucian": "Carassius gibelio", "crucian": "Carassius carassius", "rainbow_trout": "Oncorhynchus mykiss", "brown_trout": "Salmo trutta", "salmon": "Salmo salar", "grayling": "Thymallus thymallus", "burbot": "Lota lota", "tench": "Tinca tinca", "asp": "Leuciscus aspius", "chub": "Squalius cephalus", "ruffe": "Gymnocephalus cernua", "eel": "Anguilla anguilla", "sturgeon": "Acipenser gueldenstaedtii", "sterlet": "Acipenser ruthenus", "bleak": "Alburnus alburnus", "silver_carp": "Hypophthalmichthys molitrix", "bighead": "Hypophthalmichthys nobilis", "grass_carp": "Ctenopharyngodon idella", "white_bream": "Blicca bjoerkna", "round_goby": "Neogobius melanostomus", "sabrefish": "Pelecus cultratus", "ide": "Leuciscus idus", "barbel": "Barbus barbus", "gudgeon": "Gobio gobio", "volga_pikeperch": "Sander volgensis", "weatherfish": "Misgurnus fossilis", "rudd": "Scardinius erythrophthalmus", "blue_bream": "Ballerus ballerus", "bitterling": "Rhodeus amarus", "vimba": "Vimba vimba", "minnow": "Phoxinus phoxinus", "pumpkinseed": "Lepomis gibbosus"}
OTHER = ["Carassius auratus", "Acipenser stellatus", "Acipenser baerii", "Huso huso", "Micropterus salmoides", "Perca flavescens", "Sander vitreus", "Esox masquinongy", "Salvelinus fontinalis", "Pseudorasbora parva", "Chondrostoma nasus", "Hucho hucho", "Coregonus lavaretus", "Ameiurus nebulosus"]
def load(o): return ImageOps.exif_transpose(Image.open(f"w/{o['i']:03d}.jpg")).convert("RGB")
def cut(o, im):
    A = Image.open(f"w/{o['i']:03d}.png"); box = Image.fromarray(np.uint8(np.asarray(A) > 60) * 255).getbbox(); g = Image.new("RGB", im.size, (128, 140, 136)); g.paste(im, (0, 0), A); return g.crop(box), box
def square(im):
    s = max(im.size); g = Image.new("RGB", (int(s * 1.1),) * 2, (128, 140, 136)); g.paste(im, ((g.size[0] - im.size[0]) // 2, (g.size[1] - im.size[1]) // 2)); return g
if rows:
    import open_clip
    # вид рыбы
    m, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip-2"); tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip-2"); m.eval(); names = list(LAT.values()) + OTHER
    with torch.no_grad():
        T = torch.stack([(lambda f: (f / f.norm(dim=-1, keepdim=True)).mean(0))(m.encode_text(tok([f"a photo of {n}.", f"a photo of the fish {n}", n]))) for n in names]); T /= T.norm(dim=-1, keepdim=True)
        for o in rows:
            im = load(o); c, box = cut(o, im); o["box"] = box; x = torch.stack([pre(square(c)), pre(im.crop(box)), pre(square(im.crop(box)))]); f = m.encode_image(x); f /= f.norm(dim=-1, keepdim=True); p = (100 * f.mean(0, keepdim=True) / f.mean(0).norm() @ T.T).softmax(-1)[0]; k = p.topk(3)
            o["sp"] = round(float(p[names.index(LAT[key])]), 3); o["top3"] = [f"{names[i]} {v:.2f}" for v, i in zip(k.values.tolist(), k.indices.tolist())]
    del m
    # содержание вырезки
    m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval()
    Q = [("good", "a clean photo of one whole fish, side view, natural colours"), ("dead", "a photo of a dead dried rotten fish"), ("blood", "a photo of a fish with blood and wounds"), ("hand", "a photo of a hand holding a fish"), ("two", "a photo of two or more fish"), ("part", "a photo of a part of a fish, cropped"), ("toy", "a plastic toy fish or a fishing lure"), ("draw", "a drawing or an illustration of a fish"), ("museum", "a stuffed fish, a model or a museum specimen"), ("top", "a fish seen from above"), ("front", "a fish seen from the front"), ("xray", "a skeleton or an x-ray of a fish")]
    with torch.no_grad():
        T = m.encode_text(tok([q[1] for q in Q])); T /= T.norm(dim=-1, keepdim=True)
        for o in rows: f = m.encode_image(pre(square(cut(o, load(o))[0]))[None]); f /= f.norm(dim=-1, keepdim=True); p = (100 * f @ T.T).softmax(-1)[0].tolist(); o["cl"] = {q[0]: round(v, 2) for q, v in zip(Q, p) if v >= .08}
    del m
    # где голова, сколько рыб, нет ли рук
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
    mid = "IDEA-Research/grounding-dino-tiny"; pr = AutoProcessor.from_pretrained(mid); dm = AutoModelForZeroShotObjectDetection.from_pretrained(mid).eval()
    def det(im, text, thr):
        with torch.no_grad(): inp = pr(images=im, text=text, return_tensors="pt"); r = pr.post_process_grounded_object_detection(dm(**inp), inp.input_ids, threshold=thr, text_threshold=.2, target_sizes=[im.size[::-1]])[0]
        return [(round(float(s), 2), str(l), [float(v) for v in b]) for s, l, b in zip(r["scores"], r.get("text_labels", r["labels"]), r["boxes"])]
    for o in rows:
        im = load(o); W, H = im.size; x0, y0, x1, y1 = o["box"]; c, _ = cut(o, im); cw, ch = c.size
        try:
            a = det(im, "fish. human hand. person. ruler.", .3); fb = [b for s, l, b in a if "fish" in l]; far = [b for b in fb if not (b[0] < x1 and b[2] > x0 and b[1] < y1 and b[3] > y0)]
            o["fish"] = len(fb); o["hands"] = max([s for s, l, b in a if any(z in l for z in ("hand", "person", "ruler"))] or [0]); o["far"] = len(far)
            e = [z for z in det(c, "eye of a fish.", .2)]; e.sort(key=lambda z: -z[0]); o["eye"] = [round((e[0][2][0] + e[0][2][2]) / 2 / cw, 3), round((e[0][2][1] + e[0][2][3]) / 2 / ch, 3), round((e[0][2][2] - e[0][2][0]) / cw, 3), e[0][0]] if e else None
            h = [z for z in det(c, "head of a fish. tail fin.", .2)]; hd = [z for z in h if "head" in z[1]]; tl = [z for z in h if "tail" in z[1]]; mid_ = lambda z: round((z[2][0] + z[2][2]) / 2 / cw, 2); o["head"] = mid_(max(hd)) if hd else None; o["tail"] = mid_(max(tl)) if tl else None
        except Exception as ex: o["det"] = type(ex).__name__ + str(ex)[:80]
for o in rows:
    M = meta[str(o["i"])]; print("СНИМОК " + json.dumps({"key": key, **{k: v for k, v in o.items() if k not in ("box",)}, "lic": M["lic"], "artist": M["artist"], "attr": M["attr"], "desc": M["desc"][:160]}, ensure_ascii=False))
print(f"ИТОГ2 {key}: {len(rows)}")
