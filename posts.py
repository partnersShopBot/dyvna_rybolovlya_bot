#!/usr/bin/env python3
"""Готовые картинки настоящих постов — тем же кодом, что в боте. В Telegram ничего не уходит. posts.json: [["номер поста или qНомер", "начало имени снимка или пусто"], …]"""
import io, json, os, time
import autopost as A
from PIL import Image
os.makedirs("look", exist_ok=True); PLAN = A.load_plan("plan_uk.csv"); Q = A.load_quiz("quiz_uk.csv")
for a, want in json.load(open("posts.json", encoding="utf-8")):
    if a[0] == "q": q = next(q for q in Q if str(q["id"]) == a[1:]); plan, text = A.quiz_fish(q), q["question"]
    else: r = next(r for r in PLAN if str(r["n"]) == a); plan, text = A.fish_plan(r["text"]), r["text"]
    A.restart_clock(); A.TAKEN.clear(); pr = []; t = time.time(); allp = A.fish_photos(plan[0]) + A.fish_photos(plan[0], True); A.USED_FISH[:] = [A.photo_id(p) for p in allp if want and not p["f"].startswith(want)] + ([A.photo_id(A.BY_WORDS)] if want else [])
    try:
        got = A.fish_any(plan, text, pr)
        if not got: print("НЕТ КАРТИНКИ", a, pr); continue
        im = Image.open(io.BytesIO(got[0])).convert("RGB"); im.save(f"look/post_{a}.jpg", quality=90); print("ПОСТ", a, "|", text[:70].replace("\n", " "), "|", got[2], "|", got[1][:200], "|", im.size, round(time.time() - t), "с", pr, A.IMG_NOTES[-2:], flush=True)
    except Exception as e: print("СБОЙ", a, repr(e)[:300], flush=True)
print("нейроны", round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())))
