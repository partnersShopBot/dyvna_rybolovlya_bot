#!/usr/bin/env python3
"""«Глаза»: зрячая модель описывает картинки словами. vlm.py cuts <вид> — вырезки; vlm.py scenes <папка> — пустые сцены; vlm.py final <папка> — готовые картинки."""
import base64, glob, io, json, os, re, subprocess, sys, time, urllib.request
from PIL import Image
mode, arg = sys.argv[1], sys.argv[2]; D = sys.argv[3] if len(sys.argv) > 3 else "cuts"; TAG = sys.argv[4] if len(sys.argv) > 4 else ""; N = int(os.environ.get("VLM_N", "16"))
def fetch_server():
    """Готовая сборка llama.cpp: берём из свежих выпусков первую подходящую для обычного Linux x64."""
    H = {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "User-Agent": "divna"}; seen = []
    rel = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=12", headers=H), timeout=60).read())
    for r in rel:
        for a in r["assets"]:
            n = a["name"]; seen.append(n)
            if re.search(r"(ubuntu|linux)", n) and re.search(r"(x64|x86_64|amd64)", n) and not re.search(r"vulkan|sycl|rocm|cuda|cann|openvino|hip|arm|s390|kleidi|opencl|webgpu|noavx", n) and re.search(r"\.(zip|tar\.gz|tgz|tar\.xz|tar\.zst)$", n):
                f = "/tmp/ll/" + n; os.makedirs("/tmp/ll", exist_ok=True); open(f, "wb").write(urllib.request.urlopen(urllib.request.Request(a["browser_download_url"], headers={"User-Agent": "divna"}), timeout=300).read())
                subprocess.run(["unzip", "-oq", f, "-d", "/tmp/ll"] if n.endswith(".zip") else ["tar", "xf", f, "-C", "/tmp/ll"], check=True); print("сборка", n); return
    print("подходящей сборки нет:", seen[:40]); sys.exit(1)
fetch_server()
srv = subprocess.check_output("find /tmp/ll -name llama-server -type f | head -1", shell=True, text=True).strip(); os.chmod(srv, 0o755)
p = subprocess.Popen([srv, "-hf", "Qwen/Qwen3-VL-4B-Instruct-GGUF:Q8_0", "-t", "4", "-c", "6144", "--port", "8088", "--no-webui"], stdout=open("/tmp/srv.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "LD_LIBRARY_PATH": os.path.dirname(srv)})
for _ in range(300):
    try: urllib.request.urlopen("http://127.0.0.1:8088/health", timeout=3); break
    except Exception: time.sleep(2)
    if p.poll() is not None: print(open("/tmp/srv.log").read()[-1500:]); sys.exit(1)
B, S, I = {"type": "boolean"}, {"type": "string", "maxLength": 160}, {"type": "integer"}
CUT = ("This is a photo of one fish cut out and pasted on a plain grey background. Check it strictly.", {"species": S, "whole_fish_with_tail": B, "missing_or_cut_parts": S, "foreign_objects": S, "looks": {"type": "string", "enum": ["live", "dead", "stuffed", "toy", "drawing"]}, "view": {"type": "string", "enum": ["side", "top", "front", "bottom"]}, "back_is_up": B, "head_points": {"type": "string", "enum": ["left", "right"]}, "blood_or_wounds": B, "colours": S, "quality_1_to_10": I})
SCENE = ("This picture should be an empty underwater background without any fish.", {"description": S, "any_fish_or_animal": B, "any_person_or_text": B, "underwater": B, "photorealistic": B, "open_space_in_the_middle": B, "defects": S, "quality_1_to_10": I})
FINAL = ("Look at this picture for a fishing channel and check it strictly.", {"description": S, "species": S, "number_of_big_fish": I, "looks_like_real_photo": B, "fish_looks_pasted": B, "defects": S, "quality_1_to_10": I})
def ask(im, q):
    im = im.convert("RGB"); im.thumbnail((896, 896)); b = io.BytesIO(); im.save(b, "JPEG", quality=90); text, props = q
    body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()}}, {"type": "text", "text": text + " Answer in English as JSON."}]}], "temperature": 0, "max_tokens": 420, "response_format": {"type": "json_schema", "json_schema": {"name": "a", "schema": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}}}
    r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8088/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=900); return json.loads(json.loads(r.read())["choices"][0]["message"]["content"])
if mode == "cuts":
    for i in (json.load(open(D + "/ok.json"))[:N] if os.path.exists(D + "/ok.json") else []):
        c = Image.open(f"{D}/{i:03d}.png"); pad = int(.05 * c.size[0]); g = Image.new("RGB", (c.size[0] + 2 * pad, c.size[1] + 2 * pad), (118, 134, 130)); g.paste(c, (pad, pad), c)
        try: print("ГЛАЗА " + json.dumps({"key": arg, "tag": TAG, "i": i, **ask(g, CUT)}, ensure_ascii=False), flush=True)
        except Exception as e: print("ГЛАЗА ошибка", arg, i, type(e).__name__, str(e)[:120], flush=True)
else:
    for f in sorted(glob.glob(arg + "/*.jpg")):
        try: print("ГЛАЗА " + json.dumps({"file": os.path.basename(f), **ask(Image.open(f), SCENE if mode == "scenes" else FINAL)}, ensure_ascii=False), flush=True)
        except Exception as e: print("ГЛАЗА ошибка", f, type(e).__name__, str(e)[:120], flush=True)
p.terminate()
