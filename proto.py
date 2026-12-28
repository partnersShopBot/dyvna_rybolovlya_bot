#!/usr/bin/env python3
"""Как выглядят настоящие рыбы разных видов в глазах BioCLIP: по снимкам, прошедшим отбор. Нужны только для сравнения с нарисованными. Наружу — числа. proto.py cut ЧАСТЬ ЧАСТЕЙ | embed ЧАСТЬ | join"""
import glob, io, json, os, sys, urllib.request
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
mode = sys.argv[1]; G = (118, 134, 130)
if mode == "cut":
    import autopost as A
    part, parts = int(sys.argv[2]), int(sys.argv[3]); os.makedirs("pc", exist_ok=True); scene, model = A.fish_tools(); D = json.load(open("proto.json")); W = [(k, p) for k, v in D.items() for p in v][part::parts]; n = 0; bad = 0
    for k, p in W:
        A.restart_clock()
        try: A.fish_cut(p).save(f"pc/{k}__{part}_{n}.png"); n += 1
        except Exception as e: bad += 1; print("не вырезалось", k, p["f"][:50], str(e)[:120], flush=True)
    if part == 0:                                                                       # берш: свободных фото нет, для сравнения — наблюдения iNaturalist с подтверждённым видом
        from PIL import Image; q = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.inaturalist.org/v1/observations?taxon_name=Sander%20volgensis&quality_grade=research&photos=true&per_page=60", headers={"User-Agent": A.UA}), timeout=60).read()); print("берш: наблюдений", q.get("total_results")); m = 0
        for o in q.get("results", []):
            for f in o.get("photos", [])[:2]:
                A.restart_clock()
                try:
                    im = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(f["url"].replace("/square.", "/large."), headers={"User-Agent": A.UA}), timeout=60).read())).convert("RGB"); c, z = scene.cut_fish(im, model(""), "R", 0); r = c.size[0] / c.size[1]
                    if z["share"] > .93 and 2 < r < 6.5 and c.size[0] > 420: c.save(f"pc/volga_pikeperch__i_{m}.png"); m += 1
                except Exception as e: print("берш не вырезался", str(e)[:100])
        print("берш: вырезок", m)
    print("вырезано", n, "не вышло", bad)
elif mode == "embed":
    import numpy as np, torch, open_clip
    from PIL import Image
    m, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip-2"); m.eval(); N = []; V = []
    def on_grey(c, square=False): s = (max(c.size),) * 2 if square else c.size; p = int(.04 * max(c.size)); g = Image.new("RGB", (s[0] + 2 * p, s[1] + 2 * p), G); g.paste(c, ((g.size[0] - c.size[0]) // 2, (g.size[1] - c.size[1]) // 2), c); return g
    with torch.no_grad():
        for f in sorted(glob.glob("pc/*.png")):
            c = Image.open(f).convert("RGBA"); e = m.encode_image(torch.stack([pre(on_grey(c, True)), pre(on_grey(c)), pre(on_grey(c.transpose(Image.FLIP_LEFT_RIGHT), True))])); e /= e.norm(dim=-1, keepdim=True); e = e.mean(0); V.append((e / e.norm()).numpy()); N.append(os.path.basename(f)[:-4])
    os.makedirs("vec", exist_ok=True); np.savez(f"vec/{sys.argv[2]}.npz", n=np.array(N), v=np.array(V)); print("векторов", len(N))
else:
    import numpy as np, collections
    Z = [np.load(f) for f in glob.glob("vec/**/*.npz", recursive=True)]; N = [str(x).split("__")[0] for z in Z for x in z["n"]]; V = np.concatenate([z["v"] for z in Z]); K = sorted(set(N)); N = np.array(N); os.makedirs("all", exist_ok=True); np.savez("all/proto.npz", n=N, v=V); print({k: int((N == k).sum()) for k in K}); ok = collections.Counter()
    for i in range(len(N)):                                                              # каждый снимок сравниваем с остальными: узнаётся ли вид
        s = {k: float(V[i] @ (lambda p: p / np.linalg.norm(p))(V[(N == k) & (np.arange(len(N)) != i)].mean(0))) for k in K if ((N == k) & (np.arange(len(N)) != i)).sum() >= 1}; r = sorted(s, key=s.get, reverse=True); hit = r.index(N[i]) + 1 if N[i] in r else 99; ok[(N[i], min(hit, 3))] += 1
        if N[i] in ("barbel", "volga_pikeperch"): print("  ", N[i], "место", hit, [(k, round(s[k], 3)) for k in r[:4]])
    for k in K: print("УЗНАЁТСЯ", k, "сразу", ok[(k, 1)], "второй", ok[(k, 2)], "хуже", ok[(k, 3)])
