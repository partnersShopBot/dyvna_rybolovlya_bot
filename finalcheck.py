#!/usr/bin/env python3
"""Готовые картинки из снимков, которые уже выходили: собирает сам бот (вместо нарисованной сцены — простая вода, лимит Cloudflare не тратится). Наружу — числа. finalcheck.py <часть> <частей>"""
import io, json, os, sys, time
for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
import autopost as A
part, parts = int(sys.argv[1]), int(sys.argv[2]); os.makedirs("o", exist_ok=True); A.fish_tools()
Z = [(k, l) for k in ("zander", "asp", "salmon", "eel", "northern pike", "perch", "common carp", "bream") for l in ("whole", "head", "rise", "school", "flank", "feed")] + [("zander", l) for l in ("whole", "head", "big", "rise", "whole", "head")]; jobs = []
for n, (k, l) in enumerate(Z[part::parts]):
    A.restart_clock(); A.FAILED.clear(); A.USED_FISH[:] = [A.photo_id(p) for v in A.fish_list().values() for p in v]; t0 = time.time()
    try: b, p = A.fish_picture((k, l, "open", "x"))
    except Exception as e: print("КАРТИНКА✗", k, l, str(e)[:200], flush=True); continue
    open(f"o/{n}.jpg", "wb").write(b); jobs.append((n, k, l, p.split(";")[0][:70])); print("КАРТИНКА✓", k, l, p[:80], len(b), round(time.time() - t0, 1), "с", flush=True)
json.dump(jobs, open("o/jobs.json", "w"), ensure_ascii=False)
