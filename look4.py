#!/usr/bin/env python3
"""Оценка рисунков марены и берша: вид (BioCLIP по названию и по сходству с настоящими снимками) и зрячая модель. Наружу — числа и слова."""
import base64, glob, io, json, math, os, re, subprocess, sys, time, urllib.request, torch, open_clip, numpy as np
from PIL import Image
from qa1_common import LAT, OTHER
key = sys.argv[1]; J = json.load(open("o/jobs.json")); G = (118, 134, 130)
def on_grey(c, square=False):
    s = (max(c.size),) * 2 if square else c.size; p = int(.04 * max(c.size)); g = Image.new("RGB", (s[0] + 2 * p, s[1] + 2 * p), G); g.paste(c, ((g.size[0] - c.size[0]) // 2, (g.size[1] - c.size[1]) // 2), c); return g
m, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip-2"); tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip-2"); m.eval(); names = list(LAT.values()) + OTHER; R = {}
Z = np.load(glob.glob("proto/**/proto.npz", recursive=True)[0]); PN = [str(x) for x in Z["n"]]; PV = Z["v"]; K = sorted(set(PN)); C = {k: (lambda v: v / np.linalg.norm(v))(PV[[i for i, x in enumerate(PN) if x == k]].mean(0)) for k in K}
def emb(c):
    f = m.encode_image(torch.stack([pre(on_grey(c, True)), pre(on_grey(c)), pre(on_grey(c.transpose(Image.FLIP_LEFT_RIGHT), True))])); f /= f.norm(dim=-1, keepdim=True); f = f.mean(0); return f / f.norm()
with torch.no_grad():
    T = torch.stack([(lambda f: (f / f.norm(dim=-1, keepdim=True)).mean(0))(m.encode_text(tok([f"a photo of {n}.", f"a photo of the fish {n}", n]))) for n in names]); T /= T.norm(dim=-1, keepdim=True)
    for t in J:
        for kind, c in (("вырезка", Image.open(f"o/{t}.png").convert("RGBA")),) + ((("кадр", Image.open(f"o/{t}_full.png").convert("RGBA")),) if os.path.exists(f"o/{t}_full.png") else ()):
            f = emb(c); p = (100 * f[None] @ T.T).softmax(-1)[0]; k = p.topk(3); a = p[names.index(LAT[key])]; s = {x: float(f.numpy() @ v) for x, v in C.items()}; r = sorted(s, key=s.get, reverse=True)
            R[(t, kind)] = 1; print("ВИД", key, t, kind, "| по названию", round(float(a), 3), "№", int((p > a).sum()) + 1, [f"{names[j]} {v:.2f}" for v, j in zip(k.values.tolist(), k.indices.tolist())], "| по снимкам №", r.index(key) + 1 if key in r else "-", [(x, round(s[x], 3)) for x in r[:4]], flush=True)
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
Q = {"photo": "Does this fish look like a real photograph and not like a painting or a drawing? Answer yes or no.", "odd": "Is there anything wrong with the anatomy of this fish: extra or missing fins, two heads, deformed mouth, wrong eye? Answer yes or no.", "natural": "Does this look like a natural living fish, not deformed and not painted? Answer yes or no.",
     "усы": "Does this fish have thin whisker-like barbels at its mouth? Answer yes or no.", "рот снизу": "Is the mouth of this fish on the underside of its head? Answer yes or no.", "два спинных": "Does this fish have two separate dorsal fins on its back, one behind the other? Answer yes or no.", "полосы": "Does this fish have dark vertical bars on its sides? Answer yes or no.", "сухая": "Does this fish look dead, dried or wrinkled? Answer yes or no.", "рот вверх": "Does the mouth of this fish point upwards? Answer yes or no."}
for t in J:
    c = Image.open(f"o/{t}.png").convert("RGBA"); g = on_grey(c); g.thumbnail((896, 896)); b = io.BytesIO(); g.save(b, "JPEG", quality=92); b = base64.b64encode(b.getvalue()).decode(); o = {k: ask(b, q, 1, True) for k, q in Q.items()}
    o["словами"] = ask(b, "Describe this fish in three short sentences: body shape and colours; head, mouth and barbels (count them); all fins (count the dorsal fins). Then say what looks strange or wrong, if anything.", 150).replace("\n", " "); print("ОЦЕНКА " + json.dumps({"key": key, "t": t, **o}, ensure_ascii=False), flush=True)
    if t[0] == "w": z = Image.open(f"o/{t}_full.png").convert("RGB"); z.thumbnail((896, 896)); b = io.BytesIO(); z.save(b, "JPEG", quality=92); print("КАДР", t, ask(base64.b64encode(b.getvalue()).decode(), "Describe this underwater picture in three short sentences: what fish it is, how it looks, what is around it. Does anything look strange or unnatural?", 130).replace("\n", " "), flush=True)
for f in sorted(glob.glob("o/*_scene.jpg")):
    b = base64.b64encode(open(f, "rb").read()).decode(); print("НА КАРТИНКЕ", key, os.path.basename(f)[:-10], json.dumps({"естественно": ask(b, "Does the fish in this picture look like a natural living fish, not deformed and not painted? Answer yes or no.", 1, True), "как фото": ask(b, "Does this look like a real underwater photograph and not like a painting? Answer yes or no.", 1, True), "рисованная": ask(b, "Does the fish in this picture look drawn or painted? Answer yes or no.", 1, True), "что не так": ask(b, "Is there anything clearly wrong with the fish in this picture? Answer yes or no.", 1, True), "мёртвая": ask(b, "Does the fish in this picture look dead or dried? Answer yes or no.", 1, True)}, ensure_ascii=False), flush=True)
p.terminate()
