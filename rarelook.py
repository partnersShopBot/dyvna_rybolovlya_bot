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
CUT = {"head_left": "Is the head of the fish on the left side of the picture? Answer yes or no.", "side": "Is this fish photographed from the side? Answer yes or no.", "above": "Is this fish photographed from above, so that we look down on its back? Answer yes or no.", "upside": "Is the fish upside down, with its belly at the top? Answer yes or no.", "odd": "Is there anything wrong with the anatomy of this fish: extra or missing fins, two heads, deformed mouth, wrong eye? Answer yes or no.", "fake": "Is this a drawing, a toy, a lure or a stuffed museum fish and not a photo of a real fish? Answer yes or no.", "photo": "Does this fish look like a real photograph and not like a painting or a drawing? Answer yes or no.", "nice": "Would this cut-out look natural if it were placed in an underwater scene as a swimming fish? Answer yes or no."}
PIC = {"fish": "Is a fish clearly visible in this underwater picture? Answer yes or no.", "natural": "Does the fish in this picture look like a natural living fish, not deformed and not painted? Answer yes or no.", "eye": "Is an eye of a fish visible in this picture? Answer yes or no.", "wrong": "Is there anything clearly wrong in this picture: a fish cut in the middle by a hard line, a fish upside down, two heads, a piece of another photo? Answer yes or no."}
for n, k, l, f_ in J:
    if l == "вырезка":
        c = Image.open(f"o/{n}_cut.png").convert("RGBA"); q = int(.06 * c.size[0]); g = Image.new("RGB", (c.size[0] + 2 * q, c.size[1] + 2 * q), (118, 134, 130)); g.paste(c, (q, q), c); b = enc(g, 896); m = enc(g.transpose(Image.FLIP_LEFT_RIGHT), 896)
        print("ВЫРЕЗКА", k, "|", f_[:70], "|", json.dumps({**{x: ask(b, y, 1, True) for x, y in CUT.items()}, "head_left_зеркало": ask(m, CUT["head_left"], 1, True)}, ensure_ascii=False)); print("   словами:", ask(b, "Describe this fish in three short sentences: body shape and colour, mouth and barbels, fins and tail. Then say if anything looks strange or unnatural.", 130).replace("\n", " "), flush=True)
    else:
        b = enc(Image.open(f"o/{n}.jpg"), 896); print("ГОТОВО", k, "|", l, "|", json.dumps({x: ask(b, y, 1, True) for x, y in PIC.items()}), flush=True)
        if l in ("whole", "head"): print("   словами:", ask(b, "Describe the fish in this picture in two short sentences. Does anything look strange, unnatural or pasted?", 90).replace("\n", " "), flush=True)
p.terminate()
