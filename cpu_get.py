#!/usr/bin/env python3
"""Рисующая модель FLUX.2 klein 4B (Apache 2.0) на процессоре сервера GitHub, без Cloudflare: программа stable-diffusion.cpp и веса из открытых репозиториев. Скачивает в /tmp/sd."""
import json, os, re, stat, subprocess, sys, time, urllib.request, zipfile
D = "/tmp/sd"; os.makedirs(D, exist_ok=True); t0 = time.time(); say = lambda *a: print(*a, f"[{round(time.time() - t0)} с]", flush=True)
def js(u, h={}): return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "fish-check/1.0", **h}), timeout=60).read())
def dl(u, f): subprocess.run(["curl", "-sSfL", "--retry", "4", "-o", f, u], check=True)
h = {"Authorization": "Bearer " + os.environ["GH_TOKEN"]} if os.environ.get("GH_TOKEN") else {}
R = js("https://api.github.com/repos/leejet/stable-diffusion.cpp/releases?per_page=5", h); A = [(r["tag_name"], a) for r in R for a in r["assets"] if re.search(r"linux", a["name"], re.I) and re.search(r"x86_64|x64", a["name"], re.I) and not re.search(r"cuda|vulkan|rocm|sycl|arm|aarch", a["name"], re.I) and a["name"].endswith(".zip")]
say("выпуски", [(t, a["name"], a["size"]) for t, a in A[:4]]); t, a = A[0]; dl(a["browser_download_url"], D + "/sd.zip"); zipfile.ZipFile(D + "/sd.zip").extractall(D + "/bin")
exe = next(os.path.join(r, f) for r, _, fs in os.walk(D + "/bin") for f in fs if f in ("sd-cli", "sd")); os.chmod(exe, 0o755); json.dump({"exe": exe}, open(D + "/exe.json", "w")); say("программа", exe)
def files(repo): return [(x["path"], x.get("size", 0)) for x in js(f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true") if x.get("type") == "file"]
Q = os.environ.get("QUANT", "Q8_0")
for name, repo, rx in (("dit", "leejet/FLUX.2-klein-4B-GGUF", rf"klein-4b.*{Q}\.gguf$"), ("llm", "unsloth/Qwen3-4B-GGUF", r"Qwen3-4B-Q4_K_M\.gguf$"), ("vae", "Comfy-Org/flux2-dev", r"vae/flux2-vae\.safetensors$")):
    F = files(repo); f = [x for x in F if re.search(rx, x[0], re.I)]
    if not f: say("нет файла", repo, rx, [x[0] for x in F][:30]); sys.exit(1)
    dl(f"https://huggingface.co/{repo}/resolve/main/{f[0][0]}", f"{D}/{name}" + os.path.splitext(f[0][0])[1]); say(name, f[0])
print(subprocess.run([exe, "--help"], capture_output=True, text=True).stdout[:200]); say("готово")
