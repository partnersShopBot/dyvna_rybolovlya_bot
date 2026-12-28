#!/usr/bin/env python3
"""Старый точный рисунок → фото той же рыбы, на процессоре сервера GitHub (FLUX.2 klein 4B), без Cloudflare. Запрос и образец — те же, что у бота. Наружу — числа. cpu_gen.py <вид> <номер рисунка> <зерно> <вариант запроса>"""
import json, os, subprocess, sys, time
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
from PIL import Image
key, i, seed, var = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; K = float(sys.argv[5]) if len(sys.argv) > 5 else 1.; os.makedirs("o", exist_ok=True); scene, model = A.fish_tools()
p = json.load(open("arts4.json"))[key][i]; raw = dict(p); art = raw.pop("art"); cut = A.fish_cut(raw); cut = cut.resize((cut.size[0], round(cut.size[1] * K)), Image.LANCZOS) if K != 1 else cut; cut.save("o/p.png")       # K — поправка: на старых рисунках рыба выше, чем настоящая
MARKS = {"a": art["marks"], "b": {"volga_pikeperch": "the two separate back fins, both with small dark spots, and the narrow dark vertical bars. It is a pikeperch and not a yellow perch: long low body, silvery-grey sides, greenish-grey back, white belly, large pale glassy eye, colourless pale lower fins, no yellow and no orange anywhere",
                                  "barbel": "the four fleshy barbels around the mouth, the mouth on the underside of the long snout, the thick lips. Bronze-brown back and sides with small scales, pale belly, orange-tinged lower fins"}[key]}
MARKS["c"] = MARKS["b"] + ". It must look like an unretouched photo from an underwater camera and not like an illustration: uneven natural light, slightly irregular small scales, soft shadow on the belly"; PH = ". It must look like an unretouched photo from an underwater camera and not like an illustration: uneven natural light, soft shadow on the belly"
MARKS["d"] = {"barbel": "the four barbels on the mouth, the thick lips, the very small smooth scales and the dull olive-brown colours"}.get(key, MARKS["b"]) + PH; MARKS["e"] = MARKS["a"] + PH; MARKS = MARKS[var]
w, h = cut.size; k = min(.9 * 508 / w, .84 * 380 / h); c = cut.resize((round(w * k), round(h * k)), Image.LANCZOS); g = Image.new("RGB", (508, 380), (104, 128, 118)); g.paste(c, ((508 - c.size[0]) // 2, (380 - c.size[1]) // 2), c); g.save("/tmp/ref.jpg", "JPEG", quality=95)      # как в revive()
exe = json.load(open("/tmp/sd/exe.json"))["exe"]; t0 = time.time(); prompt = A.ART_LEAD.format(name=art["name"], marks=", " + MARKS)
r = subprocess.run([exe, "--diffusion-model", "/tmp/sd/dit.gguf", "--vae", "/tmp/sd/vae.safetensors", "--llm", "/tmp/sd/llm.gguf", "-r", "/tmp/ref.jpg", "-p", prompt, "--cfg-scale", "1.0", "--sampling-method", "euler", "--steps", "4", "-W", "768", "-H", "576", "--seed", str(seed), "--diffusion-fa", "-t", "4", "-o", "o/x_full.png"], capture_output=True, text=True)
if r.returncode or not os.path.exists("o/x_full.png"): print("НЕ НАРИСОВАЛА", r.returncode, (r.stdout + r.stderr)[-800:]); sys.exit(1)
im = Image.open("o/x_full.png").convert("RGB"); n, q = scene.cut_fish(im, model(""), "R", 0); n.save("o/x.png"); print("НАРИСОВАНО", key, i, "зерно", seed, "запрос", var, "высота", K, "длина к высоте", round(n.size[0] / n.size[1], 2), "|", p["f"][:50], "|", n.size, q, "| силуэт", round(A.mask_like(cut, n), 2), "|", round(time.time() - t0), "с", flush=True); json.dump(["p", "x"], open("o/jobs.json", "w"))
en = {"barbel": "common barbel", "volga_pikeperch": "volga pikeperch"}[key]; A.fish_cut = lambda q: n; A.photo_queue = lambda *a, **k: [raw]                                    # готовая картинка: ставит в воду сам бот (простая вода)
for l in ("whole", "rise"):
    A.restart_clock(); A.FAILED.clear()
    try: b, d = A.fish_picture((en, l, "open", "x")); open(f"o/{l}_scene.jpg", "wb").write(b); print("СЦЕНА", l, len(b))
    except Exception as e: print("СЦЕНА не вышла", l, str(e)[:200])
