#!/usr/bin/env python3
"""Проба скорости: один рисунок-образец превращается в фото на процессоре сервера. Наружу — числа."""
import json, os, subprocess, sys, time
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
from PIL import Image
p = json.load(open("arts4.json"))["barbel"][0]; raw = dict(p); art = raw.pop("art"); cut = A.fish_cut(raw); s = 508; k = min(.9 * s / cut.size[0], .8 * 380 / cut.size[1]); g = Image.new("RGB", (508, 380), (200, 206, 200)); c = cut.resize((round(cut.size[0] * k), round(cut.size[1] * k))); g.paste(c, ((508 - c.size[0]) // 2, (380 - c.size[1]) // 2), c); g.save("/tmp/ref.png")
exe = json.load(open("/tmp/sd/exe.json"))["exe"]; W, H = int(sys.argv[1]), int(sys.argv[2]); t0 = time.time()
r = subprocess.run([exe, "--diffusion-model", "/tmp/sd/dit.gguf", "--vae", "/tmp/sd/vae.safetensors", "--llm", "/tmp/sd/llm.gguf", "-r", "/tmp/ref.png", "-p", A.ART_LEAD.format(name=art["name"], marks=", " + art["marks"]), "--cfg-scale", "1.0", "--sampling-method", "euler", "--steps", "4", "-W", str(W), "-H", str(H), "--seed", "7", "--diffusion-fa", "-t", "4", "-v", "-o", "/tmp/out.png"], capture_output=True, text=True); out = (r.stdout + r.stderr)
print("код", r.returncode, "время", round(time.time() - t0), "с"); print("\n".join(l[:200] for l in out.splitlines() if any(w in l.lower() for w in ("error", "taking", "took", "s/it", "completed", "cost", "memory", "unknown", "version", "fail", "model")))[-3500:])
if os.path.exists("/tmp/out.png"):
    scene, model = A.fish_tools(); im = Image.open("/tmp/out.png").convert("RGB"); n, q = scene.cut_fish(im, model(""), "R", 0); print("ПРОБА", im.size, n.size, q, "силуэт", round(A.mask_like(cut, n), 2))
