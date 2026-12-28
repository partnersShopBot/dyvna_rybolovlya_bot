#!/usr/bin/env python3
"""Последняя проверка того, что лежит в main: пост о чехони (№32, 18.01.2027) целиком, как его соберёт бот, — рисунок, поправка, новая сцена. Без Telegram. Наружу — числа."""
import json, os, sys
os.makedirs("o", exist_ok=True); out = os.path.abspath("o"); sys.path.insert(0, os.path.abspath("bot")); os.chdir("bot"); import autopost as A
r = next(x for x in A.load_plan("plan_uk.csv") if x["n"] == 32); print("ПОСТ", r["n"], r["text"][:90]); fc = A.fish_cut; keep = []
A.fish_cut = lambda p: keep.append(fc(p)) or keep[-1]; A.restart_clock(); img, p, src, bad = A.make_visual(r["text"], r["rubric"]); print("ИСТОЧНИК", src, "|", p[:200], "| замечания", bad)
open(f"{out}/post_scene.jpg", "wb").write(img); keep[0].save(f"{out}/x0.png"); json.dump(["x0"], open(f"{out}/jobs.json", "w")); print("РАЗМЕР", keep[0].size, len(img), "нейроны", A.SPENT)
