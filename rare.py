#!/usr/bin/env python3
"""Редкие рыбы по настоящему снимку: вырезает и ставит в воду сам бот (простая вода, лимит Cloudflare не тратится). Наружу — числа и слова."""
import io, json, os, sys, time
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
os.environ["FISH_FILE"] = "rare.json"
import autopost as A
os.makedirs("o", exist_ok=True); scene, model = A.fish_tools(); jobs = []; n = 0
from PIL import Image
for k, ps in json.load(open("rare.json")).items():
    for i, p in enumerate(ps):
        A.restart_clock()
        try: c = A.fish_cut(p)
        except Exception as e: print("ФОТО✗", k, p["f"][:80], str(e)[:300], flush=True); continue
        q = A._FISH.get("last") or {}; print("СНИМОК✓", json.dumps({"n": n, "en": k, "f": p["f"], "c": p.get("c"), "size": c.size, "a": q.get("area"), "share": q.get("share"), "edge": q.get("edge")}, ensure_ascii=False), flush=True); c.save(f"o/{n}_cut.png"); jobs.append((n, k, "вырезка", p["f"])); n += 1
        A.photo_queue = lambda en, art=False, p=p: [p]
        for l in ("whole", "whole", "rise", "flank", "feed", "head", "big"):
            A.restart_clock(); A.FAILED.clear()
            try: b, d = A.fish_picture((k, l, "open", "x"))
            except Exception as e: print("КАРТИНКА✗", k, l, str(e)[:200], flush=True); continue
            open(f"o/{n}.jpg", "wb").write(b); jobs.append((n, k, l, p["f"])); n += 1
json.dump(jobs, open("o/jobs.json", "w"), ensure_ascii=False)
