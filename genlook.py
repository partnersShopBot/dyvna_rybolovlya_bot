#!/usr/bin/env python3
"""Оценка результатов gen.py: вид (BioCLIP) и зрячая модель (Qwen3-VL-8B). Наружу — числа и слова."""
import base64, io, json, math, os, re, subprocess, sys, time, urllib.request, torch, open_clip
from PIL import Image
from qa1_common import LAT, OTHER
key = sys.argv[1]; J = json.load(open("o/jobs.json")); G = (118, 134, 130)
def on_grey(c, square=False):
    s = (max(c.size),) * 2 if square else c.size; p = int(.04 * max(c.size)); g = Image.new("RGB", (s[0] + 2 * p, s[1] + 2 * p), G); g.paste(c, ((g.size[0] - c.size[0]) // 2, (g.size[1] - c.size[1]) // 2), c); return g
m, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip-2"); tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip-2"); m.eval(); names = list(LAT.values()) + OTHER; R = {}
with torch.no_grad():
    T = torch.stack([(lambda f: (f / f.norm(dim=-1, keepdim=True)).mean(0))(m.encode_text(tok([f"a photo of {n}.", f"a photo of the fish {n}", n]))) for n in names]); T /= T.norm(dim=-1, keepdim=True)
    for i, t in J:
        c = Image.open(f"o/{i}_{t}.png"); f = m.encode_image(torch.stack([pre(on_grey(c, True)), pre(on_grey(c)), pre(on_grey(c.transpose(Image.FLIP_LEFT_RIGHT), True))])); f /= f.norm(dim=-1, keepdim=True); f = f.mean(0); f /= f.norm(); p = (100 * f[None] @ T.T).softmax(-1)[0]; k = p.topk(3); a = p[names.index(LAT[key])]
        R[(i, t)] = dict(sp=round(float(a), 3), rank=int((p > a).sum()) + 1, top=[f"{names[j]} {v:.2f}" for v, j in zip(k.values.tolist(), k.indices.tolist())])
del m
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
Q = {"photo": "Does this fish look like a real photograph and not like a painting or a drawing? Answer yes or no.", "whole": "Is the whole fish visible, with its head and its complete tail fin, nothing cut off? Answer yes or no.", "up": "Is the back of the fish on the upper side of the picture? Answer yes or no.",
     "odd": "Is there anything wrong with the anatomy of this fish: extra or missing fins, two heads, deformed mouth, wrong eye? Answer yes or no.", "nice": "Would this cut-out look natural if it were placed in an underwater scene as a swimming fish? Answer yes or no."}
for i, t in J:
    c = Image.open(f"o/{i}_{t}.png"); g = on_grey(c); g.thumbnail((896, 896)); b = io.BytesIO(); g.save(b, "JPEG", quality=92); b = base64.b64encode(b.getvalue()).decode(); o = {k: ask(b, q, 1, True) for k, q in Q.items()}
    o["text"] = ask(b, "Describe this fish cut out on a plain grey background in three short sentences: the likely species; its body shape, fins and barbels (count them); everything that looks strange, painted or wrong. If nothing is wrong, say so.", 130)
    print("ОЦЕНКА " + json.dumps({"key": key, "i": i, "t": t, **R[(i, t)], **o}, ensure_ascii=False), flush=True)
p.terminate()
