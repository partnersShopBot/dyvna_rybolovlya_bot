#!/usr/bin/env python3
"""Что в scene.vary портит естественность: тон, пятна света или форма. Наружу — числа."""
import json, os, sys
import autopost as A
part, parts = int(sys.argv[1]), int(sys.argv[2]); os.makedirs("o", exist_ok=True); scene, model = A.fish_tools(); import numpy as np
D = json.load(open("fish.json")); first = [(k, p) for k, v in D.items() for p in v if p["f"].startswith(("Tinca tinca on linen", "iNat 680716824", "Hrouzek obecný (Sázava) 07", "Sander lucioperca 1", "iNat 149127299", "Sander"))]; rest = [(k, p) for k, v in D.items() for p in v if not p.get("art") and (k, p) not in first]
W = first[part::parts] + rest[part::parts][:7]; jobs = []; rng = np.random.default_rng(500 + part)
S = {"все": dict(), "тон": dict(spots=0, shape=0), "пятна": dict(tone=0, shape=0), "форма": dict(tone=0, spots=0), "слабее": dict(tone=.65, spots=.5, shape=.8)}
for n, (k, p) in enumerate(W):
    A.restart_clock()
    try: cut = A.fish_cut(p)
    except Exception as e: print("ФОТО✗", k, p["f"][:60], str(e)[:160], flush=True); continue
    cut.save(f"o/{n}_a.png"); e0 = tuple((p.get("eye") or (.93, .42))[:2]); T = ["a"]
    for s, a in S.items():
        for j in range(3 if (k, p) in first else 1 if s in ("все", "слабее") else 0): c, e = scene.vary(cut, e0, rng, **a); c.save(f"o/{n}_{s}{j}.png"); T.append(f"{s}{j}")
    jobs.append((n, k, p["f"], T)); print("ФОТО✓", k, p["f"][:60], cut.size, flush=True)
json.dump(jobs, open("o/jobs.json", "w"), ensure_ascii=False)
