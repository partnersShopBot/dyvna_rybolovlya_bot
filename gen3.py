#!/usr/bin/env python3
"""Проверка «другая рыба того же вида по настоящему фото» основной моделью. Наружу — только числа и слова. gen3.py <вид> <номер снимка> <сколько раз>"""
import io, json, os, sys, time
import autopost as A
key, idx, NT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); en = {"barbel": "common barbel", "volga_pikeperch": "volga pikeperch"}.get(key, key.replace("_", " ")); os.makedirs("o", exist_ok=True); say = lambda *a: print(*a, flush=True)
p = [q for q in json.load(open("fish.json"))[en] if not q.get("art")][idx]; name, look = A.FISH_LOOK[en]; art = {"name": name, "marks": look, "twin": 1}; scene, model = A.fish_tools(); from PIL import Image; import numpy as np
spent = lambda: round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())); A.restart_clock() if hasattr(A, "restart_clock") else None
def same(a, b):
    """Насколько рисунок рыбы повторяет фото: корреляция яркости и цвета внутри общего силуэта (1 — та же картинка)."""
    x, y = (np.asarray(c.convert("RGBA").resize((400, 160), Image.BILINEAR), dtype=float) for c in (a, b)); m = (x[..., 3] > 127) & (y[..., 3] > 127); f = lambda z: (z[..., :3] @ [.2126, .7152, .0722])[m]; u, v = f(x), f(y); return round(float(np.corrcoef(u, v)[0, 1]), 2)
cut = A.fish_cut(p); cut.save("o/0_a.png"); jobs = [(0, "a")]; say("ФОТО", key, p["f"][:60], cut.size)
for t in range(NT):
    A.restart_clock(); A.FAILED.clear(); s0 = spent(); t0 = time.time(); grab = []; op = A.paint
    def paint(*a, **k): b = op(*a, **k); grab.append(b); return b
    A.paint = paint; new = A.revive(cut, art); A.paint = op; ok = new is not cut; say("ДРУГАЯ РЫБА", key, t, "взята" if ok else "не взята", "вызовов", len(grab), "нейронов", spent() - s0, round(time.time() - t0), "с")
    for j, b in enumerate(grab):
        im = Image.open(io.BytesIO(b)).convert("RGB"); c, q = scene.cut_fish(im, model(""), "R", 0); say("  вырезка", im.size, c.size, q, "силуэт", round(A.mask_like(cut, c), 2), "рисунок рыбы повторяет фото на", same(cut, c)); c.save(f"o/0_{t}{j}.png"); jobs.append((0, f"{t}{j}"))
        W_ = c.size[0] + 80; H_ = max(round(W_ * .75), c.size[1] + 40); g = Image.new("RGB", (W_, H_), (118, 134, 130)); g.paste(c, (40, (H_ - c.size[1]) // 2), c)
        for q in ("Is this fish a zander (pikeperch) or a walleye?", "Is this fish a perch, a bass, a trout or a pike?", "Does this fish have two separate dorsal fins, one behind the other?", "Does this fish look natural, with a normal head, one tail and normal fins?"): say("  вопрос боту:", q, "->", A.see(g, q))
json.dump(jobs, open("o/jobs.json", "w")); say("нейронов всего", spent())
