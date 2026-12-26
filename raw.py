import base64, io, json
import autopost as A
scene, _ = A.fish_tools(); import numpy as np; p = A.photo_queue("northern pike")[0]; c = A.fish_cut(p); rng = np.random.default_rng(1)
im = scene.build(scene.water(A.SCENE_SIZE, rng), [c], "whole", rng, tuple(p["eye"][:2]), bottom=False).resize((768, 576)); b = io.BytesIO(); im.save(b, "JPEG", quality=88); u = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode(); print("снимок", p["f"])
for body in ({"task": "query", "question": "Is there any fish, animal or person in this picture? Answer with one word: yes or no.", "reasoning": False, "temperature": 0, "max_tokens": 8, "image": u},
             {"task": "query", "question": "Describe this picture in three sentences: what fish is in it, what is around it, and does anything look strange or unnatural?", "reasoning": False, "temperature": 0, "max_tokens": 160, "image": u},
             {"task": "detect", "target": "fish", "image": u}):
    try: r = A.cf_run(A.LOOK_MODEL, body, tries=1); print("ОТВЕТ", type(r).__name__, json.dumps(r, ensure_ascii=False)[:900], A.SPENT[-1])
    except Exception as e: print("ОШИБКА", str(e)[:400])
