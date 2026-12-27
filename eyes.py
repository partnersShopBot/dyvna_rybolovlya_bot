#!/usr/bin/env python3
"""Последний взгляд: рыба, вырезанная кодом бота. Где голова (снимок и зеркало), спина ли вверху (снимок и вверх ногами), естественно ли выглядит готовая картинка. Только числа."""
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
ALL = [(e, p["f"]) for e, ps in json.load(open("fish.json", encoding="utf-8")).items() for p in ps]; bad = 0
HL, UP = "Is the head of the fish on the left side of the picture? Answer yes or no.", "Is the fish upside down, with its belly at the top? Answer yes or no."
SIDE, ABOVE = "Is this fish photographed from the side, so that we see its whole flank, one eye and its belly line? Answer yes or no.", "Is this fish photographed from above, so that we look down on its back? Answer yes or no."
FAKE, HURT = "Is this a drawing, a toy, a lure or a stuffed museum fish and not a photo of a real fish? Answer yes or no.", "Does the fish have blood, wounds or torn fins? Answer yes or no."
NAT, ODD = "Does this look like a real underwater photo of a whole live fish? Answer yes or no.", "Does the fish have something wrong: a missing head or tail, a hand, a hook, a line, wounds, or a piece of another background around it? Answer yes or no."
for f in sorted(glob.glob("out/*.png")):
    n = int(f[4:-4]); c = Image.open(f).convert("RGBA"); p = int(.06 * c.size[0]); g = Image.new("RGB", (c.size[0] + 2 * p, c.size[1] + 2 * p), (118, 134, 130)); g.paste(c, (p, p), c); full = Image.open(f"out/{n:03d}.jpg")
    try:
        o = {"head": ask(enc(g), HL, 1, True), "head_m": ask(enc(g.transpose(Image.FLIP_LEFT_RIGHT)), HL, 1, True), "side": ask(enc(g), SIDE, 1, True), "above": ask(enc(g), ABOVE, 1, True), "odd": ask(enc(g), ODD, 1, True), "fake": ask(enc(g), FAKE, 1, True), "hurt": ask(enc(g), HURT, 1, True), "nat": ask(enc(full), NAT, 1, True)}
        ok = o["head"] < .4 < .6 < o["head_m"] and o["side"] > .5 > o["above"] and o["odd"] < .5; bad += not ok; print("ВЗГЛЯД" + ("✓ " if ok else "✗ ") + json.dumps({"n": n, "en": ALL[n][0], "f": ALL[n][1], **o}, ensure_ascii=False), flush=True)
    except Exception as x: print("ВЗГЛЯД ошибка", n, str(x)[:200], flush=True)
print("ВЗГЛЯД ИТОГ", len(glob.glob("out/*.png")), "сомнительных", bad); p_ = globals().get("p")
