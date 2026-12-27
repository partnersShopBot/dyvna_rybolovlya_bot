#!/usr/bin/env python3
"""Снимок, который уже выходил, бот меняет (scene.vary). Проверка: вид рыбы остаётся тем же, вырезка выглядит естественно. Наружу — числа и слова. varycheck.py <какая часть> <сколько частей>"""
import json, os, sys, time
import autopost as A
part, parts = int(sys.argv[1]), int(sys.argv[2]); os.makedirs("o", exist_ok=True); scene, model = A.fish_tools(); import numpy as np
D = json.load(open("fish.json")); few = [(k, p) for k, v in D.items() for p in v if not p.get("art") and sum(not q.get("art") for q in v) < 5]; many = [(k, p) for k, v in D.items() for p in [q for q in v if not q.get("art")][:2] if sum(not q.get("art") for q in v) >= 5]
W = (few + many)[part::parts]; jobs = []; rng = np.random.default_rng(100 + part); print("всего", len(few) + len(many), "здесь", len(W), flush=True)
for n, (k, p) in enumerate(W):
    A.restart_clock() if hasattr(A, "restart_clock") else None
    try: cut = A.fish_cut(p)
    except Exception as e: print("ФОТО✗", k, p["f"][:60], str(e)[:160], flush=True); continue
    cut.save(f"o/{n}_a.png"); t0 = time.time(); e0 = tuple((p.get("eye") or (.93, .42))[:2])
    for j in range(4): c, e = scene.vary(cut, e0, rng); c.save(f"o/{n}_{j}.png")
    jobs.append((n, k, p["f"])); print("ФОТО✓", k, p["f"][:60], cut.size, "на вариант", round((time.time() - t0) / 4, 2), "с", flush=True)
json.dump(jobs, open("o/jobs.json", "w"), ensure_ascii=False)
