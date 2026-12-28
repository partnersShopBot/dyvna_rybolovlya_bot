#!/usr/bin/env python3
"""Для сравнения: те же вопросы про настоящие снимки. Наружу — числа."""
import json, os, sys
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
os.makedirs("o", exist_ok=True); A.fish_tools(); D = json.load(open("proto.json")); n = 0; J = []; key = sys.argv[1]; fc = A.fish_cut
for p in D[key][:int(sys.argv[2])]:
    A.restart_clock()
    try: c = fc(p)
    except Exception as e: print("не вырезалось", str(e)[:120]); continue
    k = 700 / c.size[0]; c = c.resize((700, round(c.size[1] * k))) if k < 1 else c; c.save(f"o/r{n}.png"); J.append(f"r{n}"); A.fish_cut = lambda q, c=c: c; A.photo_queue = lambda *a, **k: [p]
    for l in ("whole", "rise"):
        A.restart_clock(); b, d = A.fish_picture(({"barbel": "common barbel"}.get(key, key), l, "open", "x")); open(f"o/r{n}{l}_scene.jpg", "wb").write(b)
    n += 1
json.dump(J, open("o/jobs.json", "w")); print("настоящих", n)
