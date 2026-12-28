#!/usr/bin/env python3
"""Марена и берш: как их рисует бот по описанию (основная модель) и по старым точным рисункам (дешёвая). Без Telegram. Наружу — только числа и слова. gen4.py <вид> <что проверять: слова,рисунки> <предел нейронов>"""
import io, json, os, sys, time
import autopost as A
key, what, CAP = sys.argv[1], sys.argv[2].split(","), int(sys.argv[3]); en = {"barbel": "common barbel", "volga_pikeperch": "volga pikeperch"}[key]; os.makedirs("o", exist_ok=True); say = lambda *a: print(*a, flush=True); jobs = []
spent = lambda: round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())); scene, model = A.fish_tools(); from PIL import Image
P = {int(r["n"]): r["text"] for r in A.load_plan("plan_uk.csv")}; ip = A.image_params
def cheap(m, prompt, size=None):
    d = ip(m, prompt, size)
    if "flux-2-dev" in m: d.update(width=1024, height=512, steps=16)                       # тот же запрос, но кадр вдвое меньше: ≈ 1 200 нейронов вместо 3 300
    return d
A.image_params = cheap
def cut_of(b, name):
    im = Image.open(io.BytesIO(b)).convert("RGB"); im.save(f"o/{name}_full.png")
    try: c, q = scene.cut_fish(im, model(""), "R", 0); c.save(f"o/{name}.png"); jobs.append(name); say("  вырезка", name, im.size, c.size, q); return c
    except Exception as e: say("  вырезка не вышла", name, str(e)[:200])
if "слова" in what:
    for n in {"barbel": (365,), "volga_pikeperch": (1300,)}[key]:
        if spent() + 1250 > CAP: say("предел"); break
        A.restart_clock(); A.FAILED.clear(); got = []; gi, se = A.gen_image, A.see
        A.gen_image = lambda p: got.append((p, gi(p))) or got[-1][1]; A.see = lambda im, q: (say("  бот спросил:", q, "->", (r := se(im, q))), "yes")[1]      # вторую попытку не делаем, ответ только записываем
        try: A.fish_words(A.fish_plan(P[n]), P[n])
        except Exception as e: say("НЕ НАРИСОВАЛА", key, n, str(e)[:300])
        A.gen_image, A.see = gi, se
        for p, b in got: say("ПО ОПИСАНИЮ", key, n, "|", p[:420], "| нейронов", spent()); cut_of(b, f"w{n}")
if "рисунки" in what:
    for i, p in enumerate(json.load(open("arts4.json"))[key]):
        if spent() + 125 > CAP: say("предел"); break
        A.restart_clock(); A.FAILED.clear(); raw = dict(p); art = raw.pop("art")
        try: cut = A.fish_cut(raw)
        except Exception as e: say("РИСУНОК✗", key, i, p["f"][:60], str(e)[:200]); continue
        cut.save(f"o/p{i}.png"); jobs.append(f"p{i}"); got = []; op = A.paint; A.paint = lambda *a, **k: got.append(op(*a, **k)) or got[-1]; ch = A.ART_CHAIN; A.ART_CHAIN = ((ch[0][0], 1),)
        new = A.revive(cut, art); A.paint, A.ART_CHAIN = op, ch; say("ПО РИСУНКУ", key, i, p["f"][:60], "| взята новая" if new is not cut else "| не взята", "| нейронов", spent())
        for b in got: c = cut_of(b, f"a{i}"); c and say("  силуэт", round(A.mask_like(cut, c), 2))
json.dump(jobs, open("o/jobs.json", "w")); say("нейронов всего", spent())
