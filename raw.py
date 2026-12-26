import base64, io, json
import autopost as A
scene, _ = A.fish_tools(); import numpy as np; p = A.photo_queue("northern pike")[0]; c = A.fish_cut(p); rng = np.random.default_rng(1)
im = scene.build(scene.water(A.SCENE_SIZE, rng), [c], "whole", rng, tuple(p["eye"][:2]), bottom=False).resize((768, 576)); b = io.BytesIO(); im.save(b, "JPEG", quality=88); u = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode(); print("снимок", p["f"])
acc, tok = A.env("CF_ACCOUNT_ID"), A.env("CF_API_TOKEN")
def go(model, body):
    try: st, raw, h = A.http("POST", f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}", {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, json.dumps(body).encode(), timeout=90, tries=1); print("ОТВЕТ", model.split("/")[-1], [k for k in body if k != "image"], st, h.get("Content-Type") or h.get("content-type"), [f"{k}: {v}" for k, v in h.items() if "neuron" in k.lower()], raw[:1200].decode("utf-8", "replace"))
    except Exception as e: print("ОШИБКА", model.split("/")[-1], [k for k in body if k != "image"], str(e)[:500])
Q = "Is there any fish, animal or person in this picture? Answer with one word: yes or no."
M = "@cf/moondream/moondream3.1-9B-A2B"
go(M, {"image": u, "question": Q})
go(M, {"task": "query", "image": u, "question": Q, "reasoning": False})
go(M, {"task": "caption", "image": u, "caption_length": "normal"})
L = "@cf/meta/llama-3.2-11b-vision-instruct"
go(L, {"messages": [{"role": "user", "content": [{"type": "text", "text": Q}, {"type": "image_url", "image_url": {"url": u}}]}], "max_tokens": 10, "temperature": 0})
go("@cf/google/gemma-3-12b-it", {"messages": [{"role": "user", "content": [{"type": "text", "text": Q}, {"type": "image_url", "image_url": {"url": u}}]}], "max_tokens": 10, "temperature": 0})
go("@cf/llava-hf/llava-1.5-7b-hf", {"image": list(b.getvalue()), "prompt": Q, "max_tokens": 10})
