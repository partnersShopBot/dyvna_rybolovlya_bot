#!/usr/bin/env python3
"""Готовые картинки настоящих постов — тем же кодом, что в боте. В Telegram ничего не уходит. posts.py 17 21 q12 …"""
import io, os, sys, time
import autopost as A
from PIL import Image
os.makedirs("look", exist_ok=True); PLAN = A.load_plan("plan_uk.csv"); Q = A.load_quiz("quiz_uk.csv")
for a in sys.argv[1:]:
    if a[0] == "q": q = next(q for q in Q if str(q["id"]) == a[1:]); plan, text = A.quiz_fish(q), q["question"]
    else: r = next(r for r in PLAN if str(r["n"]) == a); plan, text = A.fish_plan(r["text"]), r["text"]
    A.restart_clock(); A.TAKEN.clear(); pr = []; t = time.time(); n0 = len(A.SPENT)
    try:
        got = A.fish_any(plan, text, pr)
        if not got: print("НЕТ КАРТИНКИ", a, pr); continue
        im = Image.open(io.BytesIO(got[0])).convert("RGB"); im.save(f"look/post_{a}.jpg", quality=90); print("ПОСТ", a, "|", text[:70].replace("\n", " "), "|", got[2], "|", got[1][:260], "|", im.size, round(time.time() - t), "с", pr, A.IMG_NOTES[-2:], flush=True)
        A.USED_FISH += [A.photo_id(p) for p in A.TAKEN]
    except Exception as e: print("СБОЙ", a, repr(e)[:300], flush=True)
print("нейроны", round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())))
