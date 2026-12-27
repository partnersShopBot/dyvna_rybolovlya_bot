#!/usr/bin/env python3
"""Вид (BioCLIP) и естественность (Qwen3-VL-8B) до и после изменения снимка."""
import base64, io, json, math, os, re, subprocess, sys, time, urllib.request
J = json.load(open("o/jobs.json")); KEY = {v: k for k, v in {"wels_catfish": "wels catfish", "northern_pike": "northern pike", "common_carp": "common carp", "silver_crucian": "silver crucian", "crucian": "crucian carp", "rainbow_trout": "rainbow trout", "brown_trout": "brown trout", "silver_carp": "silver carp", "grass_carp": "grass carp", "white_bream": "white bream", "round_goby": "round goby", "barbel": "common barbel", "volga_pikeperch": "volga pikeperch"}.items()}
src = open("vlm.py", encoding="utf-8").read(); exec(compile(src[src.index("def fetch_server"):src.index("srv = subprocess")], "v", "exec"))
srv = subprocess.check_output("find /tmp/ll -name llama-server -type f | head -1", shell=True, text=True).strip(); os.chmod(srv, 0o755)
p = subprocess.Popen([srv, "-hf", "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M", "-t", "4", "-c", "4096", "-np", "1", "--port", "8088", "--no-webui"], stdout=open("/tmp/srv.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "LD_LIBRARY_PATH": os.path.dirname(srv)})
for _ in range(400):
    try: urllib.request.urlopen("http://127.0.0.1:8088/health", timeout=3); break
    except Exception: time.sleep(2)
    if p.poll() is not None: print(open("/tmp/srv.log").read()[-1500:]); sys.exit(1)
def ask(b64, text):
    body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}, {"type": "text", "text": text}]}], "temperature": 0, "max_tokens": 1, "cache_prompt": True, "logprobs": True, "top_logprobs": 12}
    r = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8088/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=900).read())["choices"][0]; y = n_ = 0.
    for t in r["logprobs"]["content"][0]["top_logprobs"]:
        w = t["token"].strip().lower(); v = math.exp(t["logprob"])
        if w.startswith("yes"): y += v
        elif w.startswith("no"): n_ += v
    return round(y / max(y + n_, 1e-6), 2)
Q = {"fish": "Is a fish clearly visible in this underwater picture? Answer yes or no.", "natural": "Does the fish in this picture look like a natural living fish, not deformed and not painted? Answer yes or no.", "eye": "Is an eye of a fish visible in this picture? Answer yes or no.", "wrong": "Is there anything clearly wrong in this picture: a fish cut in the middle by a hard line, a fish upside down, two heads, a piece of another photo? Answer yes or no."}
t0 = time.time()
for n, k, l, f_ in J:
    b = base64.b64encode(open(f"o/{n}.jpg", "rb").read()).decode(); print("ГОТОВО", k, "|", l, "|", f_[:60], "|", json.dumps({q: ask(b, x) for q, x in Q.items()}), flush=True)
p.terminate()
