#!/usr/bin/env python3
"""Временная проверка: список моделей Cloudflare и пробные пустые сцены (без рыбы)."""
import base64, json, os, sys, time, urllib.request, urllib.error, uuid
ACC, TOK = os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"]; BASE = f"https://api.cloudflare.com/client/v4/accounts/{ACC}/ai"
os.makedirs("out", exist_ok=True)
def call(method, url, body=None, ct="application/json"):
    r = urllib.request.Request(url, data=body, method=method, headers={"Authorization": f"Bearer {TOK}", "Content-Type": ct, "User-Agent": "divna/1.0"})
    try:
        with urllib.request.urlopen(r, timeout=150) as x: return x.status, x.read(), {k.lower(): v for k, v in x.headers.items()}
    except urllib.error.HTTPError as e: return e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}
def models():
    rows = []
    for p in (1, 2, 3):
        s, b, _ = call("GET", f"{BASE}/models/search?per_page=100&page={p}")
        if s != 200: print("models", s, b[:300]); break
        r = json.loads(b).get("result") or []; rows += r
        if len(r) < 100: break
    json.dump(rows, open("out/models.json", "w"), ensure_ascii=False)
    for m in rows:
        t = (m.get("task") or {}).get("name", "")
        if "Image" in t or "image" in t: print(m["name"], "|", t, "|", json.dumps({p["property_id"]: p["value"] for p in m.get("properties", [])})[:400])
    print("всего моделей:", len(rows))
def form(fields):
    b = uuid.uuid4().hex; o = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()) + f"--{b}--\r\n".encode()
    return o, f"multipart/form-data; boundary={b}"
def draw(model, prompt, name, **kw):
    t = time.time()
    if "flux-2" in model: body, ct = form({"prompt": prompt, "width": kw.get("w", 1024), "height": kw.get("h", 1024), **({"steps": kw["steps"]} if "steps" in kw and "klein" not in model else {})})
    elif "flux-1" in model: body, ct = json.dumps({"prompt": prompt, "steps": kw.get("steps", 8)}).encode(), "application/json"
    else: body, ct = json.dumps({"prompt": prompt, "width": kw.get("w", 1024), "height": kw.get("h", 1024), "num_steps": kw.get("steps", 20)}).encode(), "application/json"
    s, b, h = call("POST", f"{BASE}/run/{model}", body, ct)
    if s != 200: print(name, s, b[:300]); return
    if not h.get("content-type", "").startswith("image/"):
        j = json.loads(b); r = j.get("result", j); b = base64.b64decode(r.get("image") or "") if isinstance(r, dict) else b""
    open(f"out/{name}.jpg", "wb").write(b); print(name, "ок", len(b), "байт", round(time.time() - t, 1), "с", {k: v for k, v in h.items() if "neuron" in k or "cost" in k or "usage" in k})
job = json.load(open("job.json"))
if job.get("models"): models()
for j in job.get("draw", []): draw(**j)
