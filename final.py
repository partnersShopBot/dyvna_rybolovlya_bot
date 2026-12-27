#!/usr/bin/env python3
"""Проверка на настоящем GitHub: тот же код, что в боте. Каждый снимок из fish.json скачивается, вырезается и ставится в простую воду. Наружу — числа.
final.py cuts N из M | live"""
import io, json, os, sys, time, resource
import autopost as A
t0 = time.time(); scene, model = A.fish_tools(); print("Python", sys.version.split()[0], "| библиотеки и модель готовы за", round(time.time() - t0, 1), "с", flush=True)
import numpy as np, PIL, onnxruntime
print("numpy", np.__version__, "Pillow", PIL.__version__, "onnxruntime", onnxruntime.__version__, "ядер", os.cpu_count())
from PIL import Image
ALL = [(e, p) for e, ps in A.fish_list().items() for p in ps]
if sys.argv[1] == "cuts":
    n, m = int(sys.argv[2]), int(sys.argv[3]); os.makedirs("out", exist_ok=True); bad = 0
    for i, (e, p) in list(enumerate(ALL))[n::m]:
        A.restart_clock(); t = time.time()
        try: c = A.fish_cut(p)
        except Exception as x: bad += 1; print("СНИМОК✗", json.dumps({"n": i, "en": e, "f": p["f"], "why": str(x)[:300]}, ensure_ascii=False), flush=True); continue
        q = A._FISH.get("last") or {}; rng = np.random.default_rng(i); lay = ("whole", "big", "rise", "whole")[i % 4]
        img = scene.build(scene.water(A.SCENE_SIZE, rng), [c], lay, rng, tuple((p.get("eye") or (.93, .42))[:2]), bottom=False); img.save(f"out/{i:03d}.jpg", quality=92); c.save(f"out/{i:03d}.png")
        print("СНИМОК✓", json.dumps({"n": i, "en": e, "f": p["f"], "c": p.get("c"), "size": c.size, "a": q.get("area"), "share": q.get("share"), "edge": q.get("edge"), "lay": lay, "s": round(time.time() - t, 1)}, ensure_ascii=False), flush=True)
    print("ИТОГ", "снимков", len(ALL[n::m]), "не прошли", bad, "память, МБ", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
else:
    PLAN = A.load_plan("plan_uk.csv"); Q = A.load_quiz("quiz_uk.csv"); import base64
    def look(img):
        im = Image.open(io.BytesIO(img)); b = io.BytesIO(); im.resize((896, 672)).save(b, "JPEG", quality=90); u = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
        q = "Describe this picture in three short sentences: what fish is in it (the most likely species), what is around it, and does anything look strange, unnatural or pasted?"
        return A._llm_text(A.cf_run(A.LOOK_MODELS[0], {"messages": [{"role": "user", "content": [{"type": "text", "text": q}, {"type": "image_url", "image_url": {"url": u}}]}], "temperature": 0, "max_tokens": 160, "chat_template_kwargs": {"enable_thinking": False}}, tries=1))
    jobs = [("викторина 7", A.quiz_fish(next(q for q in Q if str(q["id"]) == "7")))] if not os.getenv("NOQUIZ") else []
    for n in sys.argv[2:]: r = next(r for r in PLAN if str(r["n"]) == n); jobs.append((f"пост №{n} {A.headline(r['text'])[:60]}", A.fish_plan(r["text"])))
    for name, plan in jobs:
        A.restart_clock(); A.SPENT.clear(); A.TAKEN.clear(); t = time.time()
        try: img, d = A.fish_picture(plan)
        except Exception as x: print("ЖИВАЯ ПРОВЕРКА✗", name, str(x)[:400]); continue
        a = np.asarray(Image.open(io.BytesIO(img)).convert("L"), np.float32); print("ЖИВАЯ ПРОВЕРКА✓", name, "|", d[:260], "|", Image.open(io.BytesIO(img)).size, len(img) // 1024, "КБ, яркость", round(float(a.mean())), "разброс", round(float(a.std())), "|", round(time.time() - t, 1), "с | нейроны", A.SPENT, "| замечания", A.take_notes(), flush=True)
        try: print("   👁", look(img).replace("\n", " "), "| подпись:", A.fish_credit()[0].strip(), flush=True)
        except Exception as x: print("   👁 не ответила", str(x)[:200])
