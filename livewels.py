#!/usr/bin/env python3
"""Одна настоящая картинка для поста о соме тем же кодом, что в боте (без Telegram, одна попытка). Наружу — слова и числа."""
import io, json, os, sys, time
import autopost as A
from subprocess import run
r = next(r for r in A.load_plan("plan_uk.csv") if str(r["n"]) == sys.argv[1]); op = A.gen_image; n = [0]
def once(p):
    if n[0]: raise A.ApiError(0, "в проверке — одна попытка")
    n[0] += 1; return op(p)
A.gen_image = once; A.restart_clock(); A.fish_tools(); t = time.time(); img, p, src, prob = A.make_visual(r["text"], r["rubric"])
from PIL import Image
im = Image.open(io.BytesIO(img)); os.makedirs("o", exist_ok=True); im.convert("RGBA").save("o/0_w.png"); json.dump([(0, "w")], open("o/jobs.json", "w"))
print("СОМ", src, im.size, round(time.time() - t), "с |", p[:200], "| сбои:", prob, "| нейронов", A.SPENT)
print("   ответ зрячей модели на проверку:", A.see(im, A.WORDS_OK["wels catfish"]))
