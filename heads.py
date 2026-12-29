#!/usr/bin/env python3
"""Крупно голова каждой рыбы из списка: на месте ли рот, не срезана ли морда, чётко ли видно. Наружу — только числа и слова. heads.py <часть> <частей>"""
import base64, io, json, math, os, re, subprocess, sys, time, urllib.request
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
S, model = A.fish_tools()
import numpy as np
from PIL import Image
n, N = int(sys.argv[1]), int(sys.argv[2]); D = json.load(open("fish.json", encoding="utf-8")); L = [(k, p) for k, v in D.items() for p in v]; L = L[n::N]
src = open("vlm.py", encoding="utf-8").read(); exec(compile(src[src.index("def fetch_server"):src.index("srv = subprocess")], "v", "exec"))
srv = subprocess")], "v", "exec"))
if "fetch_server" in globals():
    try: fetch_server()
    except TypeError: pass
srv = subprocess.check_output("find /tmp/ll -name llama-server -type f | head -1", shell=True, text=True).strip(); os.chmod(srv, 0o755)
p_ = subprocess.Popen([srv, "-hf", "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M", "-t", "4", "-c", "4096", "-np", "1", "--port", "8088", "--no-webui"], stdout=open("/tmp/srv.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "LD_LIBRARY_PATH": os.path.dirname(srv)})
for _ in range(400):
    try: urllib.request.urlopen("http://127.0.0.1:8088/health", timeout=3); break
    except Exception: time.sleep(2)
    if p_.poll() is not None: print(open("/tmp/srv.log").read()[-1500:]); sys.exit(1)
def ask(b64, text, m, probs=False):
    body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}, {"type": "text", "text": text}]}], "temperature": 0, "max_tokens": m, "cache_prompt": True, **({"logprobs": True, "top_logprobs": 12} if probs else {})}
    r = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8088/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=900).read())["choices"][0]
    if not probs: return r["message"]["content"].strip()
    y = z = 0.
    for t in r["logprobs"]["content"][0]["top_logprobs"]:
        w = t["token"].strip().lower(); v = math.exp(t["logprob"])
        if w.startswith("yes"): y += v
        elif w.startswith("no"): z += v
    return round(y / max(y + z, 1e-6), 2)
H = "This is the front part of a fish that was cut out of a photo and put on a plain grey background. "
Q = {"рот виден": H + "Is the mouth of the fish visible? Answer yes or no.", "морда срезана": H + "Is the tip of the snout with the mouth cut off or missing? Answer yes or no.", "что-то на голове": H + "Is something covering a part of the head: a finger, a hand, a net, a rope, grass or a hook? Answer yes or no.", "чётко": H + "Can you clearly see the eye, the gill cover and the mouth of this fish? Answer yes or no."}
for k, p in L:
    try:
        A.restart_clock(); q = dict(p); q.pop("art", None); c = A.fish_cut(q); w, h = c.size; a = np.asarray(c, np.float32) / 255; m = a[..., 3] > .9; l = a[..., :3] @ S.LUM; det = np.abs(l - S.blur(l, w / 90)); hd = np.zeros_like(m); hd[:, int(w * .78):int(w * .97)] = True; x = c.crop((int(w * .62), 0, w, h)); g = Image.new("RGB", (round(x.size[0] * 1.14), round(x.size[1] * 1.12)), (118, 134, 130)); g.paste(x, (0, round(x.size[1] * .06)), x); f = 896 / max(g.size); g = g.resize((round(g.size[0] * f), round(g.size[1] * f)), Image.LANCZOS); b = io.BytesIO(); g.save(b, "JPEG", quality=93); b = base64.b64encode(b.getvalue()).decode()
        o = {t: ask(b, s, 1, True) for t, s in Q.items()}; o["словами"] = ask(b, H + "Describe the head in two short sentences: the eye, the mouth, the gill cover. Say plainly if any of them is missing, cut off or hidden.", 90).replace("\n", " ")
        print("ГОЛОВА " + json.dumps({"key": k, "f": p["f"][:46], "art": bool(p.get("art")), "до глаза": round(1 - p["eye"][0], 3), "глаз": p["eye"][2], "резкость головы": round(float(det[m & hd].mean()) * 100, 2), "тела": round(float(det[m & ~hd].mean()) * 100, 2), "размер": [w, h], **o}, ensure_ascii=False), flush=True)
    except Exception as e: print("ГОЛОВА " + json.dumps({"key": k, "f": p["f"][:46], "ошибка": repr(e)[:160]}, ensure_ascii=False), flush=True)
p_.terminate()
