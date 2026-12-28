#!/usr/bin/env python3
"""Проверка на Cloudflare, как у бота: старый точный рисунок → фото рыбы (FLUX.2 klein 4B, ≈111 нейронов). Без Telegram. Наружу — числа. gen5.py <вид> <сколько> <предел нейронов>"""
import io, json, os, sys, time
import autopost as A
T0 = time.time(); WAIT = 80; key, N, CAP = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); os.makedirs("o", exist_ok=True); say = lambda *a: print(*a, flush=True); scene, model = A.fish_tools(); from PIL import Image
spent = lambda: round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())); P = json.load(open("final5.json"))[key]; jobs = []; en = {"barbel": "common barbel", "volga_pikeperch": "volga pikeperch", "crucian": "crucian carp"}.get(key, key)
cuts = {}; DEV = len(sys.argv) > 4 and sys.argv[4] == "dev"; A.ART_CHAIN = (("@cf/black-forest-labs/flux-2-dev" if DEV else A.ART_CHAIN[0][0], 1),); fc = A.fish_cut
if len(sys.argv) > 5: A.ART_SIZE = tuple(map(int, sys.argv[5].split("x"))); say("размер", A.ART_SIZE)
SEED = [0]; ip0 = A.image_params
def seeded(m, prompt, size=None): d = ip0(m, prompt, size); d.update(seed=SEED[0]) if "flux-2" in m and SEED[0] else None; return d
A.image_params = seeded                                                                  # номер зерна: проверенный рисунок бот сможет повторить точно
if DEV:                                                                                  # основная модель по тому же образцу: 1024×512, 16 шагов ≈ 1 500 нейронов
    A.ART_SIZE = (1024, 512); ip = A.image_params
    def dev(m, prompt, size=None): d = ip(m, prompt, size); d.update(steps=16) if "flux-2-dev" in m else None; return d
    A.image_params = dev
for n in range(N):
    if spent() + (1520 if DEV else 115) > CAP: say("предел"); break
    SEED[0] = 7001 + n; p = P[n % len(P)]; raw = dict(p); art = raw.pop("art"); A.restart_clock(); A.FAILED.clear()
    if p["f"] not in cuts: cuts[p["f"]] = fc(raw)
    got = []; op = A.paint; A.paint = lambda *a, **k: got.append(op(*a, **k)) or got[-1]
    while True:                                                                          # лимит ещё занят: отказ ничего не стоит, ждём и пробуем снова
        A.restart_clock(); A.FAILED.clear(); new = A.revive(cuts[p["f"]], art)
        if got or time.time() - T0 > WAIT * 60: break
        say("жду лимит", time.strftime("%H:%M:%S", time.gmtime())); time.sleep(120)
    A.paint = op
    if not got: say("НЕ НАРИСОВАНО", key, n); continue
    say("время", time.strftime("%H:%M:%S", time.gmtime()))
    mark = Image.open(io.BytesIO(got[-1])).convert("RGB").resize((6, 4), Image.BOX).tobytes(); say("ОТПЕЧАТОК", key, SEED[0], p["f"][:20], mark.hex())
    c, q = scene.cut_fish(Image.open(io.BytesIO(got[-1])).convert("RGB"), model(""), "R", 0); c.save(f"o/x{n}.png"); jobs.append(f"x{n}"); say("НАРИСОВАНО", key, n, "зерно", SEED[0], "|", p["f"][:44], "| взята" if new.size == c.size else "| не взята", c.size, "длина к высоте", round(c.size[0] / c.size[1], 2), "| нейронов", spent())
    if False:                                                     # то же зерно ещё раз: совпадёт ли рисунок
        import numpy as np; one = got[-1]; got2 = []; op = A.paint; A.paint = lambda *a, **k: got2.append(op(*a, **k)) or got2[-1]; A.restart_clock(); A.revive(cuts[p["f"]], art); A.paint = op
        if got2: x, y = (np.asarray(Image.open(io.BytesIO(b)).convert("RGB")).astype(float) for b in (one, got2[-1])); say("ПОВТОР ЗЕРНА", key, SEED[0], "байт в байт" if one == got2[-1] else "байты разные", "| средняя разница", round(float(abs(x - y).mean()), 2), "| худшая точка", float(abs(x - y).max()), "| нейронов", spent())
    if n < 3:
        A.fish_cut = lambda q, c=c: c; A.photo_queue = lambda *a, **k: [raw]; keep = {k: os.environ.pop(k, None) for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN")}      # готовая картинка в простой воде: лимит не тратится
        for l in ("whole", "rise"):
            A.restart_clock(); b, d = A.fish_picture((en, l, "open", "x")); open(f"o/x{n}{l}_scene.jpg", "wb").write(b)
        os.environ.update({k: v for k, v in keep.items() if v}); A.fish_cut = fc
json.dump(jobs, open("o/jobs.json", "w")); say("нейронов всего", spent())
