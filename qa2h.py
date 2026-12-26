#!/usr/bin/env python3
"""Отбор, шаг 2: вырезка кодом бота, поворот головой вправо, глаз, плавник, вид, двойники. Наружу — числа и подписи с Commons."""
import json, os, re, sys, time, urllib.request
import numpy as np, onnxruntime as ort, torch
from PIL import Image, ImageOps
import scene
from qa1_common import LAT, OTHER, get
key = sys.argv[1]; torch.set_num_threads(4); D = json.load(open("w/qa1.json")); rows, meta = D["rows"], D["meta"]; os.makedirs("cuts", exist_ok=True); why = {}
def no(o, k): why[k] = why.get(k, 0) + 1; o["bad"] = k
GREY = (118, 134, 130)
def on_grey(c, square=False, pad=.04):
    s = (max(c.size),) * 2 if square else c.size; p = int(pad * max(c.size)); g = Image.new("RGB", (s[0] + 2 * p, s[1] + 2 * p), GREY); g.paste(c, ((g.size[0] - c.size[0]) // 2, (g.size[1] - c.size[1]) // 2), c); return g, p
if rows:
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
    mid = "IDEA-Research/grounding-dino-tiny"; pr = AutoProcessor.from_pretrained(mid); dm = AutoModelForZeroShotObjectDetection.from_pretrained(mid).eval()
    def det(im, text, thr):
        with torch.no_grad(): inp = pr(images=im, text=text, return_tensors="pt"); r = pr.post_process_grounded_object_detection(dm(**inp), inp.input_ids, threshold=thr, text_threshold=.2, target_sizes=[im.size[::-1]])[0]
        return sorted([(float(s), str(l), [float(v) for v in b]) for s, l, b in zip(r["scores"], r.get("text_labels", r["labels"]), r["boxes"])], reverse=True)
    so = ort.SessionOptions(); so.intra_op_num_threads = 4; so.enable_cpu_mem_arena = False; so.enable_mem_pattern = False; ses0 = ort.InferenceSession("/tmp/isnet-general-use.onnx", so, providers=["CPUExecutionProvider"]); hs = None
    class Hard:
        kind = "birefnet"
        def __init__(s, f): s.s = ort.InferenceSession(f, so, providers=["CPUExecutionProvider"])
        def run(s, *a): return s.s.run(*a)
        def get_inputs(s): return s.s.get_inputs()
    for o in rows:
        M = meta[str(o["i"])]
        try:
            small = ImageOps.exif_transpose(Image.open(f"w/{o['i']:03d}.jpg")).convert("RGB"); a = det(small, "fish. human hand. person. ruler.", .3)
            o["fish"] = sum("fish" in l for _, l, _ in a); o["hands"] = round(max([s for s, l, _ in a if "hand" in l or "person" in l] or [0]), 2); o["ruler"] = round(max([s for s, l, _ in a if "ruler" in l] or [0]), 2)
            url = o.get("use") or (M["thumb"].replace("/500px-", "/1920px-") if o["w"] > 1920 else M["url"]); big = ImageOps.exif_transpose(Image.open(__import__("io").BytesIO(get(url)))).convert("RGB")
            if o.get("c"): big = big.crop(tuple(round(v * big.size[j % 2]) for j, v in enumerate(o["c"])))
            # сторона головы: голосуют форма хвоста, поиск головы, хвоста и глаза на вырезке
            forkless = key in ("wels_catfish", "eel", "burbot", "weatherfish", "round_goby", "ruffe"); geo = "L" if o["tr"][0] > max(1.12, o["tl"][0]) else "R" if o["tl"][0] > max(1.12, o["tr"][0]) else ("L" if o["thickL"] > 1.25 * o["thickR"] else "R" if o["thickR"] > 1.25 * o["thickL"] else "?")
            if o.get("m") == "b" and hs is None: hs = Hard("/tmp/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx")
            ses = hs if o.get("m") == "b" else ses0
            c0, st = scene.cut_fish(big, ses, "R", o["ang"]); g, p = on_grey(c0); W = g.size[0]; mx = lambda b: (b[0] + b[2]) / 2 / W; sm = lambda b, k=.6: (b[2] - b[0]) / W < k; V = {}
            h = det(g, "head of a fish. tail fin.", .2); hd = [mx(b) for s, l, b in h if "head" in l and sm(b)]; tl = [mx(b) for s, l, b in h if "tail" in l and sm(b)]; ey = [mx(b) for s, l, b in det(g, "eye.", .15) if sm(b, .16)]
            if hd: V["H"] = "R" if hd[0] > .5 else "L"
            if tl: V["T"] = "L" if tl[0] > .5 else "R"
            if ey and abs(ey[0] - .5) > .12: V["E"] = "R" if ey[0] > .5 else "L"
            if geo != "?" and not forkless: V["G"] = geo
            r_, l_ = sum(v == "R" for v in V.values()), sum(v == "L" for v in V.values()); o["votes"] = "".join(k + v for k, v in V.items()) + "/" + geo
            if not (max(r_, l_) >= 2 and (min(r_, l_) == 0 or (max(r_, l_) >= 3 and min(r_, l_) == 1))): no(o, "голова непонятно где " + o["votes"]); continue
            votes = ["R" if r_ > l_ else "L"]
            head = votes[0]; c = c0.transpose(Image.FLIP_LEFT_RIGHT) if head == "L" else c0; g, p = on_grey(c); W, H = g.size
            e = [(s, b) for s, l, b in det(g, "eye.", .15) if (b[2] - b[0]) / W < .16 and mx(b) > .55]; o["eye"] = [round(((e[0][1][0] + e[0][1][2]) / 2 - p) / c.size[0], 3), round(((e[0][1][1] + e[0][1][3]) / 2 - p) / c.size[1], 3), round((e[0][1][2] - e[0][1][0]) / c.size[0], 3), round(e[0][0], 2)] if e else None
            f = [(s, b) for s, l, b in det(g, "dorsal fin.", .2) if (b[2] - b[0]) / W < .7 and (b[3] - b[1]) / H < .7]; o["dors"] = [round((b[0] + b[2]) / 2 / W, 2) for s, b in f[:1]] + [round((b[1] + b[3]) / 2 / H, 2) for s, b in f[:1]]
            o.update(head=head, cut=list(c.size), Lorig=round(o["Lrel"] * o["w"]), share=st["share"], edge=st["edge"], a=st["area"], use=url); c.save(f"cuts/{o['i']:03d}.png")
            if st["share"] < .97 or st["edge"] > .01: no(o, "вырезка на полном размере хуже")
            elif o["hands"] >= .45: no(o, "руки")
            elif c.size[0] < 760: no(o, "мелкая")
        except Exception as ex: no(o, "ошибка " + type(ex).__name__ + " " + str(ex)[:60])
    del dm
    import open_clip
    good = [o for o in rows if "bad" not in o]
    m, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip-2"); tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip-2"); m.eval(); names = list(LAT.values()) + OTHER; E = []
    with torch.no_grad():
        T = torch.stack([(lambda f: (f / f.norm(dim=-1, keepdim=True)).mean(0))(m.encode_text(tok([f"a photo of {n}.", f"a photo of the fish {n}", n]))) for n in names]); T /= T.norm(dim=-1, keepdim=True)
        for o in good:
            c = Image.open(f"cuts/{o['i']:03d}.png"); f = m.encode_image(torch.stack([pre(on_grey(c, True)[0]), pre(on_grey(c)[0]), pre(on_grey(c.transpose(Image.FLIP_LEFT_RIGHT), True)[0])])); f /= f.norm(dim=-1, keepdim=True); f = f.mean(0); f /= f.norm(); E.append(f)
            p = (100 * f[None] @ T.T).softmax(-1)[0]; k = p.topk(3); o["sp"] = round(float(p[names.index(LAT[key])]), 3); o["rank"] = int((p > p[names.index(LAT[key])]).sum()) + 1; o["top3"] = [f"{names[i]} {v:.2f}" for v, i in zip(k.values.tolist(), k.indices.tolist())]
    del m
    m, _, pre = open_clip.create_model_and_transforms("ViT-B-16", pretrained="laion2b_s34b_b88k"); tok = open_clip.get_tokenizer("ViT-B-16"); m.eval()
    Q = [("live", "a photo of a live healthy fish, side view"), ("dead", "a photo of a dead rotten dried fish"), ("blood", "a photo of a fish with blood and wounds"), ("hand", "a photo of a hand holding a fish"), ("two", "a photo of two fish"), ("part", "a cropped photo of a part of a fish"), ("toy", "a plastic toy fish or a fishing lure"), ("draw", "a drawing or an illustration of a fish"), ("stuffed", "a stuffed taxidermy fish"), ("above", "a fish seen from above"), ("hook", "a fish with a hook and a fishing line in its mouth")]
    with torch.no_grad():
        T = m.encode_text(tok([q[1] for q in Q])); T /= T.norm(dim=-1, keepdim=True)
        for o in good: c = Image.open(f"cuts/{o['i']:03d}.png"); f = m.encode_image(pre(on_grey(c, True)[0])[None]); f /= f.norm(dim=-1, keepdim=True); p = (100 * f @ T.T).softmax(-1)[0].tolist(); o["cl"] = {q[0]: round(v, 2) for q, v in zip(Q, p) if v >= .08}
    # один и тот же снимок под разными именами
    for a in range(len(good)):
        for b in range(a):
            if "bad" not in good[b] and float(E[a] @ E[b]) > .955 and abs(good[a]["ratio"] - good[b]["ratio"]) < .08:
                worse = a if good[a]["Lorig"] <= good[b]["Lorig"] else b; no(good[worse], f"двойник {good[b if worse == a else a]['i']}")
                if worse == a: break
    good = [o for o in good if "bad" not in o]; good.sort(key=lambda o: -(o["q"] + o["q2"] - o["soft"] * .5 + min(o["Lorig"], 2000) / 20000 + min(o["sp"], .5) * .1))
BAD = {"draw": .35, "dead": .45, "blood": .45, "hand": .3, "stuffed": .45, "toy": .3, "part": .3, "hook": .4}
ok_ = lambda o: "bad" not in o and o["rank"] <= 6 and o["sp"] >= .04 and all(o["cl"].get(k, 0) < v for k, v in BAD.items())
json.dump([o["i"] for o in sorted((o for o in rows if ok_(o)), key=lambda o: -(o["q"] + o["q2"] - o["soft"] * .5 + min(o["Lorig"], 2000) / 20000 + min(o["sp"], .5) * .1))], open("cuts/ok.json", "w"))
for o in rows:
    if "bad" in o: continue
    M = meta[str(o["i"])]; print("СНИМОК " + json.dumps({"key": key, **{k: o.get(k) for k in ("i", "title", "w", "h", "Lorig", "cut", "q", "q2", "soft", "ratio", "body", "ang", "cs", "votes", "head", "eye", "dors", "sp", "rank", "top3", "cl", "fish", "hands", "ruler", "lum", "blown", "dark", "sat", "a", "c", "m", "use")}, "lic": M["lic"], "licurl": M["licurl"], "artist": M["artist"], "attr": M["attr"], "user": M["user"], "desc": M["desc"][:140]}, ensure_ascii=False))
print(f"ИТОГ2 {key}: годных {len([o for o in rows if 'bad' not in o])}, отсев {why}")
