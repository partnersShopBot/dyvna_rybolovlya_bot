#!/usr/bin/env python3
"""Взгляд на редких рыб: вырезка и готовые картинки. Числа и слова."""
import base64, glob, io, json, math, os, re, subprocess, sys, time, urllib.request
from PIL import Image
src = open("vlm.py", encoding="utf-8").read(); exec(compile(src[src.index("def fetch_server"):src.index("srv = subprocess")], "v", "exec"))
srv = subprocess.check_output("find /tmp/ll -name llama-server -type f | head -1", shell=True, text=True).strip(); os.chmod(srv, 0o755)
p = subprocess.Popen([srv, "-hf", "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M", "-t", "4", "-c", "4096", "-np", "1", "--port", "8088", "--no-webui"], stdout=open("/tmp/srv.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "LD_LIBRARY_PATH": os.path.dirname(srv)})
for _ in range(400):
    try: urllib.request.urlopen("http://127.0.0.1:8088/health", timeout=3); break
    except Exception: time.sleep(2)
    if p.poll() is not None: print(open("/tmp/srv.log").read()[-1500:]); sys.exit(1)
def ask(b64, text, n, probs=False):
    body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}, {"type": "text", "text": text}]}], "temperature": 0, "max_tokens": n, "cache_prompt": True, **({"logprobs": True, "top_logprobs": 12} if probs else {})}
    r = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8088/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=900).read())["choices"][0]
    if not probs: return r["message"]["content"].strip()
    y = n_ = 0.
    for t in r["logprobs"]["content"][0]["top_logprobs"]:
        w = t["token"].strip().lower(); v = math.exp(t["logprob"])
        if w.startswith("yes"): y += v
        elif w.startswith("no"): n_ += v
    return round(y / max(y + n_, 1e-6), 2)
def enc(im, w=768): im = im.convert("RGB"); im.thumbnail((w, w)); z = io.BytesIO(); im.save(z, "JPEG", quality=92); return base64.b64encode(z.getvalue()).decode()
J = json.load(open("o/jobs.json"))
Q = {"вверх ногами": "Is the fish upside down, with its belly at the top? Answer yes or no.", "спина сверху": "Is the back of the fish, with the dorsal fin, at the top of the picture? Answer yes or no.", "брюхо снизу": "Is the pale belly of the fish at the bottom of the picture? Answer yes or no.", "парные плавники снизу": "Are the paired pelvic fins at the bottom of the picture? Answer yes or no.", "плывёт нормально": "Is this fish in its normal swimming position? Answer yes or no."}
for n, k, f_ in J:
    c = Image.open(f"o/{n}_cut.png").convert("RGBA"); q = int(.06 * c.size[0]); g = Image.new("RGB", (c.size[0] + 2 * q, c.size[1] + 2 * q), (118, 134, 130)); g.paste(c, (q, q), c); r = {}
    for t, im in (("как есть", g), ("перевёрнута", g.transpose(Image.FLIP_TOP_BOTTOM))): b = enc(im, 768); r[t] = {x: ask(b, y, 1, True) for x, y in Q.items()}
    print("ПОВОРОТ", k, "|", f_[:60], "|", json.dumps(r, ensure_ascii=False), flush=True)
p.terminate()
