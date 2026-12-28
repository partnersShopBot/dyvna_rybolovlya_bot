#!/usr/bin/env python3
"""Спина вверху или внизу: одни и те же вопросы про вырезку и про неё же вверх ногами. Наружу — числа."""
import json, os
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
os.environ["FISH_FILE"] = "rare.json"
import autopost as A
os.makedirs("o", exist_ok=True); A.fish_tools(); D = json.load(open("rare.json")); base = json.load(open("fish.json"))
W = [(k, p) for k, ps in D.items() for p in ps] + [("eel", p) for p in base["eel"][:1]] + [("burbot", p) for p in base["burbot"][:2]] + [("gudgeon", p) for p in base["gudgeon"][:1]]; J = []
for n, (k, p) in enumerate(W): A.restart_clock(); A.fish_cut(p).save(f"o/{n}_cut.png"); J.append((n, k, p["f"]))
json.dump(J, open("o/jobs.json", "w"), ensure_ascii=False); print("готово", len(J))
