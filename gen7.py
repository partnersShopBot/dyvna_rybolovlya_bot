#!/usr/bin/env python3
"""Чехоня: кодом бота (revive + refine) на Cloudflare по трём точным рисункам. Без Telegram. Наружу — числа. gen7.py <номер рисунка> <поправка высоты|0> <сколько> <предел нейронов>"""
import io, json, os, re, sys, time
import autopost as A
T0 = time.time(); WAIT = 100; i, K, N, CAP = int(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]); os.makedirs("o", exist_ok=True); S, model = A.fish_tools()
from PIL import Image
say = lambda *a: print(*a, flush=True); spent = lambda: round(sum(float(x) for _, x in A.SPENT if str(x).replace(".", "").isdigit())); L = json.load(open("arts4.json"))["sabrefish"]; src = open("cpu_gen.py", encoding="utf-8").read(); PH = re.search(r'PH = "([^"]+)"', src).group(1); F = re.search(r'"sabrefish": \{.*?"f": "([^"]+)"', src, re.S).group(1)
fc = A.fish_cut; raw = dict(L[i]); raw.pop("art"); lin = dict(L[3]); lin.pop("art"); A.restart_clock(); cut = fc(raw); ref3 = fc(lin); art = {"name": "sabrefish (Pelecus cultratus)", "marks": F + PH, "fit": .6, **({"k": K} if K else {})}; J = []; A.ART_CHAIN = ((A.ART_CHAIN[0][0], 1),); seen = {}; rf = S.refine
def spy(new, ref, k, head): seen["raw"] = new; return rf(new, ref, k, head)
S.refine = spy; A.photo_queue = lambda *a, **k: [raw]
def scenes(t, c, ls):
    keep = {k: os.environ.pop(k, None) for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN")}; A.fish_cut = lambda q: c
    for l in ls: A.restart_clock(); A.FAILED.clear(); b, d = A.fish_picture(("sabrefish", l, "open", "x")); open(f"o/{t}{l}_scene.jpg", "wb").write(b)
    os.environ.update({k: v for k, v in keep.items() if v}); A.fish_cut = fc
for n in range(N):
    if spent() + 118 > CAP: say("предел"); break
    seen.clear(); got = []; op = A.paint; A.paint = lambda *a, **k: got.append(op(*a, **k)) or got[-1]
    while time.time() - T0 < WAIT * 60:
        A.restart_clock(); A.FAILED.clear(); c = A.revive(cut, art, raw.get("eye"))
        if got: break
        say("жду лимит", time.strftime("%H:%M:%S", time.gmtime())); time.sleep(120)
    A.paint = op
    if not got: say("НЕ НАРИСОВАНО", i, n); break
    say("НАРИСОВАНО рисунок", i, n, time.strftime("%H:%M:%S", time.gmtime()), "взята" if seen else "НЕ ВЗЯТА", c.size, "нейронов", spent())
    if not seen: q = S.cut_fish(Image.open(io.BytesIO(got[-1])).convert("RGB"), model(""), "R", 0)[0]; seen["raw"] = q; c = rf(q, cut if not K else cut.resize((cut.size[0], round(cut.size[1] * K)), Image.LANCZOS), .6, raw["eye"][0] - .1)
    seen["raw"].save(f"o/x{n}.png"); c.save(f"o/z{n}.png"); J += [f"x{n}", f"z{n}"]; scenes(f"z{n}", c, ("whole", "rise"))
    if i != 3: l = rf(seen["raw"], ref3, .6, lin["eye"][0] - .1); l.save(f"o/l{n}.png"); J.append(f"l{n}"); scenes(f"l{n}", l, ("whole",))
json.dump(J, open("o/jobs.json", "w")); say("нейронов всего", spent())
