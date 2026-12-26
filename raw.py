import base64, io, json
import autopost as A
scene, _ = A.fish_tools(); import numpy as np; p = A.photo_queue("northern pike")[0]; c = A.fish_cut(p); rng = np.random.default_rng(1)
W = scene.water(A.SCENE_SIZE, rng); F = scene.build(W, [c], "whole", rng, tuple(p["eye"][:2]), bottom=False); S = scene.build(W, [c.resize((c.size[0] // 5, c.size[1] // 5))], "whole", rng, tuple(p["eye"][:2]), bottom=False)
def url(im): b = io.BytesIO(); im.resize((768, 576)).save(b, "JPEG", quality=88); return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
acc, tok = A.env("CF_ACCOUNT_ID"), A.env("CF_API_TOKEN")
Q = "Is there any fish, animal or person in this picture? Answer with one word: yes or no."
def go(model, im, extra, tag):
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": Q}, {"type": "image_url", "image_url": {"url": url(im)}}]}], "temperature": 0, **extra}
    try: st, raw, h = A.http("POST", f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}", {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, json.dumps(body).encode(), timeout=90, tries=1); print("ОТВЕТ", tag, model.split("/")[-1], extra, [f"{v}" for k, v in h.items() if "neuron" in k.lower()], raw[:700].decode("utf-8", "replace"), flush=True)
    except Exception as e: print("ОШИБКА", tag, model.split("/")[-1], extra, str(e)[:400], flush=True)
for m, ex in (("@cf/google/gemma-4-26b-a4b-it", {"max_tokens": 300}), ("@cf/google/gemma-4-26b-a4b-it", {"max_tokens": 20, "chat_template_kwargs": {"enable_thinking": False}}), ("@cf/meta/llama-4-scout-17b-16e-instruct", {"max_tokens": 10}), ("@cf/mistralai/mistral-small-3.1-24b-instruct", {"max_tokens": 10})):
    for tag, im in (("ВОДА", W), ("РЫБА", F)): go(m, im, ex, tag)
