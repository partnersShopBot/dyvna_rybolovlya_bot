#!/usr/bin/env python3
"""«Глаза» 2: зрячая модель 8B описывает каждую вырезку свободными словами и отвечает на вопросы да/нет с вероятностью. vlm2.py <вид> <папка>:<круг> …"""
import base64, io, json, math, os, re, subprocess, sys, time, urllib.request
from PIL import Image
key = sys.argv[1]; N = int(os.environ.get("VLM_N", "26"))
src = open("vlm.py", encoding="utf-8").read(); exec(compile(src[src.index("def fetch_server"):src.index("srv = subprocess")], "v", "exec"))
work = []
for a in sys.argv[2:]:
    d, r = a.split(":")
    work += [(d, r, int(f[:-4])) for f in sorted(os.listdir(d)) if f.endswith(".png")][:N]
if not work: print("ГЛАЗА2", key, "смотреть нечего"); sys.exit(0)
srv = subprocess.check_output("find /tmp/ll -name llama-server -type f | head -1", shell=True, text=True).strip(); os.chmod(srv, 0o755)
p = subprocess.Popen([srv, "-hf", "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M", "-t", "4", "-c", "4096", "-np", "1", "--port", "8088", "--no-webui"], stdout=open("/tmp/srv.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "LD_LIBRARY_PATH": os.path.dirname(srv)})
for _ in range(400):
    try: urllib.request.urlopen("http://127.0.0.1:8088/health", timeout=3); break
    except Exception: time.sleep(2)
    if p.poll() is not None: print(open("/tmp/srv.log").read()[-1500:]); sys.exit(1)
YN = {"whole": "Is the whole fish visible, with its head and its complete tail fin, nothing cut off? Answer yes or no.",
      "up": "Is the back of the fish (with the dorsal fin) on the upper side of the picture and the belly on the lower side? Answer yes or no.",
      "extra": "Is anything else attached to the fish or left in the picture: a hand, a line, a hook, a ruler, grass, ice, a piece of background? Answer yes or no.",
      "hurt": "Does the fish have blood, wounds, slime or torn fins? Answer yes or no.",
      "fake": "Is this a drawing, a toy, a lure or a stuffed museum fish and not a photo of a real fish? Answer yes or no.",
      "nice": "Would this cut-out look natural if it were placed in an underwater scene as a swimming fish? Answer yes or no."}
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
t0 = time.time()
for d, r, i in work:
    if time.time() - t0 > 4200: print("время вышло"); break
    c = Image.open(f"{d}/{i:03d}.png"); pad = int(.05 * c.size[0]); g = Image.new("RGB", (c.size[0] + 2 * pad, c.size[1] + 2 * pad), (118, 134, 130)); g.paste(c, (pad, pad), c); g.thumbnail((896, 896)); b = io.BytesIO(); g.save(b, "JPEG", quality=92); b = base64.b64encode(b.getvalue()).decode()
    try:
        def enc(im): z = io.BytesIO(); im.save(z, "JPEG", quality=92); return base64.b64encode(z.getvalue()).decode()
        HQ = "Is the head of the fish on the left side of the picture? Answer yes or no."; m_ = g.transpose(Image.FLIP_LEFT_RIGHT); p1, p2 = ask(b, HQ, 1, True), ask(enc(m_), HQ, 1, True); print("ГОЛОВА " + json.dumps({"key": key, "r": r, "i": i, "left": p1, "left_m": p2}), flush=True)
        if p1 > p2: b = enc(m_)                                                    # дальше смотрим рыбу головой вправо
        o = {k: ask(b, q, 1, True) for k, q in YN.items()}
        o["text"] = ask(b, "This is a photo of a fish cut out on a plain grey background. In two short sentences: name the likely species with its colours and markings, then name everything strange or wrong with the picture (missing parts, leftovers of the background, objects, blood, strange pose, bad light). If nothing is wrong, say so.", 110)
        print("ГЛАЗА2 " + json.dumps({"key": key, "r": r, "i": i, **o}, ensure_ascii=False), flush=True)
    except Exception as e: print("ГЛАЗА2 ошибка", key, r, i, type(e).__name__, str(e)[:120], flush=True)
p.terminate()
