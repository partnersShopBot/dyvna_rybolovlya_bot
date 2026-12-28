#!/usr/bin/env python3
"""Второй проход: образец — слитая рыба (верная форма, свет от модели), модель делает из неё фото. cpu_gen2.py <образец> <высота> <основа> <зерно> <запрос>"""
import json, os, subprocess, sys, time
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
scene, model = A.fish_tools()
from PIL import Image
i, K, base, seed, var = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3], int(sys.argv[4]), sys.argv[5]; os.makedirs("o", exist_ok=True); p = json.load(open("arts4.json"))["sabrefish"][i]; raw = dict(p); raw.pop("art"); A.restart_clock(); ref = A.fish_cut(raw); ref = ref.resize((ref.size[0], round(ref.size[1] * K)), Image.LANCZOS)
cut = scene.merge(Image.open(f"draw/base-{base}/x.png").convert("RGBA"), ref); cut.save("o/p.png")
T = {"n": "Make this picture of a live sabrefish (Pelecus cultratus) look like one natural underwater photograph. Do not change the fish: exactly the same body outline, almost straight back, curved belly, head with the upturned mouth, big eye, wavy side line, tiny scales and the same fins in the same places. Only remove the traces of retouching: no ink lines, no brush strokes, soft natural skin with real wet shine. Only this one whole fish in plain empty hazy green water",
     "o": "Unretouched underwater photo of exactly this fish, unchanged: the same shape, the same head, mouth, eye and fins, the same place in the frame. Real skin with fine natural grain, soft daylight, hazy green water, nothing else in the frame"}
w, h = cut.size; k = min(.9 * 508 / w, .84 * 380 / h); c = cut.resize((round(w * k), round(h * k)), Image.LANCZOS); g = Image.new("RGB", (508, 380), (104, 128, 118)); g.paste(c, ((508 - c.size[0]) // 2, (380 - c.size[1]) // 2), c); g.save("/tmp/ref.jpg", "JPEG", quality=95)
exe = json.load(open("/tmp/sd/exe.json"))["exe"]; t0 = time.time()
r = subprocess.run([exe, "--diffusion-model", "/tmp/sd/dit.gguf", "--vae", "/tmp/sd/vae.safetensors", "--llm", "/tmp/sd/llm.gguf", "-r", "/tmp/ref.jpg", "-p", T[var], "--cfg-scale", "1.0", "--sampling-method", "euler", "--steps", "4", "-W", "768", "-H", "576", "--seed", str(seed), "--diffusion-fa", "-t", "4", "-o", "o/x_full.png"], capture_output=True, text=True)
if r.returncode or not os.path.exists("o/x_full.png"): print("НЕ НАРИСОВАЛА", r.returncode, (r.stdout + r.stderr)[-800:]); sys.exit(1)
im = Image.open("o/x_full.png").convert("RGB"); n, q = scene.cut_fish(im, model(""), "R", 0); n.save("o/x.png"); print("НАРИСОВАНО второй проход", i, base, "зерно", seed, "запрос", var, "длина к высоте", round(n.size[0] / n.size[1], 2), n.size, q, "| силуэт", round(A.mask_like(cut, n), 2), "|", round(time.time() - t0), "с", flush=True); json.dump(["p", "x"], open("o/jobs.json", "w"))
A.fish_cut = lambda q: n; A.photo_queue = lambda *a, **k: [raw]
for l in ("whole", "rise"):
    A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{l}_scene.jpg", "wb").write(b)
