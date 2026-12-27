#!/usr/bin/env python3
"""Проверка «рыба по точному рисунку»: рисунок -> вырезка -> модель -> вырезка. Наружу — только числа и слова. gen.py <вид> <сколько образцов> <сколько раз>"""
import base64, io, json, os, sys, time
import autopost as A
key = sys.argv[1]; NA, NT = int(sys.argv[2]), int(sys.argv[3]); ARTS = json.load(open("arts.json"))[key][:NA]; os.makedirs("o", exist_ok=True); A.restart_clock() if hasattr(A, "restart_clock") else None
scene, model = A.fish_tools(); from PIL import Image
say = lambda *a: print(*a, flush=True); spent = lambda: round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())); jobs = []
for i, p in enumerate(ARTS):
    A.restart_clock()
    try: q = dict(p); art = q.pop("art"); cut = A.fish_cut(q)
    except Exception as e: say("РИСУНОК✗", key, i, p["f"][:60], str(e)[:200]); continue
    cut.save(f"o/{i}_a.png"); jobs.append((i, "a", p)); say("РИСУНОК✓", key, i, p["f"][:70], cut.size)
    for t in range(NT):
        A.restart_clock(); A.FAILED.clear(); s0 = spent(); t0 = time.time(); grab = []; op = A.paint
        def paint(*a, **k): b = op(*a, **k); grab.append(b); return b
        A.paint = paint; new = A.revive(cut, art); A.paint = op
        say("ПО ОБРАЗЦУ", key, i, t, "попыток", len(grab), "| взят рисунок" if new is cut else "| взята новая", new.size, "силуэт", round(A.mask_like(cut, new), 2), "нейронов", spent() - s0, round(time.time() - t0), "с")
        new.save(f"o/{i}_{t}.png"); jobs.append((i, str(t), p))
json.dump([(i, t) for i, t, _ in jobs], open("o/jobs.json", "w")); say("нейронов всего", spent())
