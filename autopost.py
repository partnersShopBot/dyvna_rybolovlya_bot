#!/usr/bin/env python3
"""«Дивна риболовля» — автопостинг в Telegram-канал.

Один запуск = максимум один пост. Расписание задаёт GitHub Actions (cron),
а здесь — «ворота»: пост выходит только в окне 17:00–20:00 по Киеву и только один раз в сутки (первый запуск в окне публикует,
остальные видят, что пост уже вышел). Если до 20:00 поста нет — запустите вручную: Actions → Автопост → Run workflow (с галочкой). Для поста бесплатная модель Cloudflare пишет описание сцены,
вторая модель рисует фото, бот публикует фото с текстом поста в подписи.

Только стандартная библиотека Python 3.9+. Команды:
  post   [--force] [--dry-run]   опубликовать следующий пост (если сейчас «окно» и оно свободно)
  test   [--count 5]             прислать N тестовых фото с промптами в личный чат (состояние не меняется)
  check                          проверить токены и права
  whoami                         показать id чатов, которые писали боту
"""
from __future__ import annotations
import argparse, base64, csv, datetime as dt, json, os, re, sys, time, urllib.error, urllib.request, uuid, zlib
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    try: KYIV = ZoneInfo("Europe/Kyiv")
    except Exception: KYIV = ZoneInfo("Europe/Kiev")
except Exception:                       # крайний случай: нет базы часовых поясов
    KYIV = dt.timezone(dt.timedelta(hours=2))

HERE = Path(__file__).resolve().parent
UA = "divna-rybolovlya-autopost/1.0"
WINDOW = (17, 20)                 # окно публикации по Киеву: с 17:00 до 20:00 (20:00 не включая)
DEFAULT_TEXT_MODELS = ("@cf/meta/llama-3.1-8b-instruct-fp8-fast,"
                       "@cf/meta/llama-3.2-3b-instruct,"
                       "@cf/google/gemma-4-26b-a4b-it")
STYLE = "photorealistic photo, natural light, sharp focus, high detail"
RUBRIC_PROMPTS = {   # запасные описания, если модель-«сценарист» недоступна
    "Риба": "underwater close-up of a freshwater fish among aquatic plants, sunlight rays in clear water",
    "Водойма": "calm lake at sunrise with mist over the water and reeds, quiet shoreline landscape",
    "Снасті": "close-up of a fishing reel and rod with braided line on a wooden pier, shallow depth of field",
    "Принади": "assortment of fishing lures and baits on a wooden table, macro shot",
    "Хижак": "pike striking a lure underwater, dramatic light, sharp detail",
    "Ехолот": "fish finder screen on a boat console with a calm lake in the background",
    "Короп": "carp fishing setup on a lake shore at dawn, rods on a rod pod, morning mist",
    "Зимова": "frosty riverbank at sunrise with a fishing rod leaning on a post, snow and soft light",
    "Нахлист": "fly fishing rod and hand-tied flies on a mountain river bank, shallow depth of field",
    "гумор": "tiny fish in a big empty bucket next to rubber boots on a wooden pier, humorous still life, no people",
    "Лайфхаки": "fishing hooks, line, pliers and tools laid out neatly on a workbench, top view",
}
DEFAULT_SCENE = "fishing rod on a quiet lake shore at sunrise, mist over the water"
SYSTEM_PROMPT = (
    "You write prompts for a text-to-image model. The user message has a short fishing fact in Ukrainian "
    "and sometimes 'Hints' with the exact English names of fish and tackle it mentions. "
    "Reply with ONE English paragraph of at most 45 words and nothing else: one concrete photograph that illustrates the fact. "
    "Rules: describe only what a camera would see (subject, water, light, close-up or wide). "
    "Use the exact English names from the hints. "
    "Do NOT invent places, countries, seasons, species or objects that the fact does not mention. "
    "Do NOT retell the fact or explain mechanisms. "
    "If the fact is abstract, show the typical scene for it: the fish, the lure, or a calm lake or river. "
    "If a fish is named, show exactly ONE fish of that species, whole, side view, alone: no other fish, no school of fish, no other animals. "
    "No people, text, logos or diagrams. No preface, no quotes."
)
FEWSHOT = [
    {"role": "user", "content": "Fact: Щука стоїть у засідці біля очерету й різко атакує здобич.\nHints (use these exact English names): щука = northern pike"},
    {"role": "assistant", "content": "A single northern pike motionless among green reeds in clear shallow water, side view of the whole fish, sunlight streaming through the water, underwater photo."},
    {"role": "user", "content": "Fact: Блешня «in-line» починає обертатися в ту саму мить, коли торкається води.\nHints (use these exact English names): блешня = spoon lure"},
    {"role": "assistant", "content": "A shiny silver spoon lure spinning just below the surface of a calm river, small ripples and droplets around it, soft morning light, close-up."},
]

# Словарь: название в тексте поста -> точное английское название. Бот сам подставляет его модели и проверяет ответ.
NLB, NLA = "(?<![а-яіїєґ])", "(?![а-яіїєґ])"
SPECIES = [  # (как называем по-украински, по-английски, регулярное выражение)
    ("сом", "wels catfish", r"сом(?:а|у|і|ом|ові|ів|и|ам|ами|ик\w*)?"), ("щука", "northern pike", r"щук\w*"),
    ("окунь", "perch", r"окун\w*"), ("короп", "common carp", r"короп\w*"), ("судак", "zander", r"судак\w*"),
    ("лящ", "bream", r"лящ\w*"), ("плотва", "roach", r"плотв\w*"), ("карась", "crucian carp", r"карас\w*"),
    ("райдужна форель", "rainbow trout", r"райдужн\w*\s+форел\w*"), ("струмкова форель", "brown trout", r"(?:струмков\w*|озерн\w*)\s+форел\w*|кумж\w*"),
    ("форель", "trout", r"форел\w*"), ("лосось", "salmon", r"лосос\w*"), ("харіус", "grayling", r"харіус\w*"),
    ("налим", "burbot", r"налим\w*|минь|мин(?:я|ю|ем)"), ("лин", "tench", r"лин(?:а|у|ом|ів|и|ам|ами|ові)?"),
    ("жерех", "asp", r"жерех\w*"), ("голавль", "chub", r"голавл\w*|головень|головн(?:я|ю|ем|ів|ям|ями)"), ("йорж", "ruffe", r"йорж\w*"),
    ("вугор", "eel", r"вугор\w*"), ("осетер", "sturgeon", r"осетр\w*|осетер\w*"), ("верховодка", "bleak", r"уклей\w*|уклій\w*|верховодк\w*"),
    ("товстолоб", "silver carp", r"товстолоб\w*"),
    ("сазан", "wild carp", r"сазан\w*"), ("білий амур", "grass carp", r"(?:білий|білого|білому|білим|білі|білих|білими)\s+амур\w*"),
    ("густера", "white bream", r"густер\w*"), ("бичок", "round goby", r"бич(?:ок|к\w*)"), ("чехонь", "sabrefish", r"чехон\w*"),
    ("язь", "ide", r"(?<!м['’ʼ`])яз(?:ь|я|ю|ем|і|ів|ям|ями)"), ("марена", "common barbel", r"марен\w*"), ("пічкур", "gudgeon", r"пічкур\w*"),
    ("берш", "volga pikeperch", r"берш\w*"), ("в'юн", "weatherfish", r"в['’ʼ`]?юн\w*"), ("краснопірка", "rudd", r"краснопір\w*"),
    ("підлящик", "blue bream", r"підлящик\w*"), ("стерлядь", "sterlet", r"стерляд\w*"), ("гірчак", "bitterling", r"гірчак\w*"),
    ("рибець", "vimba", r"рибец\w*|рибц\w*"),
]
LOOK = {  # внешность рыбы для рисующей модели: 4–6 спокойных проверенных примет (FishBase, Wikipedia, рыбоохранные службы), без преувеличений и без названий других рыб
    "wels catfish": ("a long body with slimy scaleless dark green-brown mottled skin and a pale yellowish-white belly, a broad flat head with very small eyes and a wide mouth, two long barbels on the upper jaw and four shorter barbels on the lower jaw, a small dorsal fin set far forward and a long anal fin that reaches the tail", r"barbel"),
    "northern pike": ("a long slim olive-green body with rows of pale yellow spots, a whitish belly, a long flat duck-bill snout with sharp teeth, and one dorsal fin set far back near the tail", r"duck"),
    "perch": ("a greenish-gold body with five to eight wide dark vertical bars, a white belly, a tall spiny front dorsal fin and a soft rear dorsal fin, and orange-red pelvic and anal fins", r"bars"),
    "zander": ("a long slim grey-green body with faint dark vertical bands, a white belly, large glassy eyes, a pointed head with two fang-like front teeth, two dorsal fins with rows of black spots, and pale pelvic and anal fins", r"glassy|fang"),
    "common carp": ("a large thick golden-olive body with big scales, thick lips with two pairs of barbels, one long dorsal fin, and yellowish-orange lower fins", r"barbel"),
    "bream": ("a tall flat silvery-bronze body with a high back, a small mouth pointing slightly down, a long anal fin, a forked tail and grey fins", r"high back|bronze"),
    "roach": ("a silvery body with a bluish back and a white belly, a red eye, red-orange fins, and a dorsal fin above the pelvic fins", r"red eye"),
    "crucian carp": ("a deep oval golden-bronze body with a greenish back and regular large scales, a small head with a small eye and a small mouth with thin lips, one long low dorsal fin that runs along most of the back, dull reddish fins and a slightly notched tail", r"long low dorsal"),
    "trout": ("a slim streamlined body with many small dark spots, a pale belly, a small adipose fin near the tail and a nearly square tail", r"adipose"),
    "rainbow trout": ("a slim silvery body with a pink-red stripe along the side, small black spots on the back, sides and tail, and a small adipose fin", r"pink"),
    "brown trout": ("a slim golden-brown body with black spots and red spots with pale rings, a cream belly, and a small adipose fin", r"red spots"),
    "salmon": ("a streamlined silver body with a blue-grey back, a few small black spots above the side line, a small pointed head, a small adipose fin and a slightly forked tail", r"silver"),
    "grayling": ("a slim silvery-grey body with small black spots, a small head with a small mouth, and a large tall dorsal fin with rows of dark spots and a reddish edge", r"tall dorsal"),
    "burbot": ("a long body tapering to the tail, olive-brown skin with dark marbled blotches, a flat head with a wide mouth, one barbel under the chin, a long second dorsal fin and a rounded tail", r"barbel|marbled"),
    "tench": ("a dark olive-brown back and brownish-bronze sides, skin covered with very fine tiny scales like a fine-grained texture under a layer of slime, a small bright orange-red eye, an elongated thickset body with a deep thick tail stalk, a small triangular head with a blunt snout and a small mouth with fleshy lips and one tiny barbel at each corner, thick fleshy opaque dark fins with rounded edges and no visible spiky rays, a short high rounded dorsal fin in the middle of the back, large rounded pelvic fins, and a broad tail fin with an almost straight edge", r"orange-red eye|olive-brown"),
    "asp": ("a long silvery body with a dark green-blue back, a pointed head with a large mouth and a jutting lower jaw, and grey fins", r"lower jaw"),
    "chub": ("a thick round body with a broad blunt head, large silvery-brass scales with dark edges, a dark tail and orange-red lower fins", r"dark edges"),
    "ruffe": ("a small olive-brown body with dark spots, a yellowish belly, large glassy eyes, a small downturned mouth, and one long spiny dorsal fin with rows of black spots", r"spiny"),
    "eel": ("a long thin rounded body with smooth slimy skin, a dark olive-brown back and a yellowish belly, a small head with small eyes, and one long fin running around the tail", r"long thin"),
    "sturgeon": ("a long grey body without scales but with rows of bony plates along the back and sides, a pointed snout with four barbels underneath, a mouth on the underside of the head, and a tail with a longer upper lobe", r"plates"),
    "bleak": ("a small slim flat silver body, a pointed head, a large eye, a small upturned mouth, pale fins and a forked tail", r"upturned"),
    "silver carp": ("a deep silver body with tiny scales, a large head with eyes set low, an upturned mouth, and a white belly", r"eyes set low"),
    "wild carp": ("a long muscular golden body with large regular scales, a brownish-green back, thick lips with two pairs of barbels, one long dorsal fin and reddish lower fins", r"barbel"),
    "grass carp": ("a long thick olive-silver body with large dark-edged scales, a broad blunt head, a terminal mouth, a short dorsal fin and grey fins", r"dark-edged"),
    "white bream": ("a deep flat shiny silver body, a large eye, orange-red bases of the pectoral and pelvic fins, grey dorsal and tail fins and a forked tail", r"orange-red bases"),
    "round goby": ("a small brownish-grey body with dark blotches, a large head, eyes set high on top of the head, a black spot on the first dorsal fin, and pelvic fins joined into a round disc on the belly", r"black spot"),
    "sabrefish": ("a long slim flat silver body with a straight back and a curved belly, an upturned mouth, long pointed pectoral fins and pale fins", r"upturned"),
    "ide": ("a thick silvery body with a greyish-olive back, a small head, yellow eyes, reddish lower fins and a forked tail", r"yellow eyes"),
    "common barbel": ("a long slim bronze-brown body with a pale belly, a long snout with thick lips and four barbels, a mouth on the underside, and orange-tinged fins", r"four barbels"),
    "gudgeon": ("a small long round body, brownish above and silvery on the sides with a row of dark spots, one barbel at each corner of the mouth, and spotted fins", r"barbel"),
    "volga pikeperch": ("a small slim silvery-grey body with clear dark vertical bars, large glassy eyes, two dorsal fins with dark spots, and pale fins", r"glassy"),
    "weatherfish": ("a long thin rounded brown body with dark and yellowish stripes along it, small eyes, short barbels around the mouth and a rounded tail", r"stripes"),
    "rudd": ("a deep golden-green body, a yellow-orange eye, an upturned mouth, a dorsal fin set behind the pelvic fins, and red lower fins and tail", r"upturned"),
    "blue bream": ("a slim flat pale silver body, a small eye, a small upturned mouth, a long anal fin and pale fins", r"upturned"),
    "sterlet": ("a small slim grey body with rows of whitish bony plates, a long narrow pointed snout with fringed barbels underneath, a whitish belly and a tail with a longer upper lobe", r"plates"),
    "bitterling": ("a tiny deep silver body with a grey-green back, a thin green-blue stripe along the rear half of the side, and pale orange fins", r"stripe"),
    "vimba": ("a slim silver body with a dark blue-grey back, a rounded snout above a small mouth on the underside, a long anal fin and reddish bases of the lower fins", r"snout"),
}
LATIN = {  # научные названия: помогают рисующей модели не путать виды
    "wels catfish": "Silurus glanis", "northern pike": "Esox lucius", "perch": "Perca fluviatilis", "common carp": "Cyprinus carpio",
    "zander": "Sander lucioperca", "bream": "Abramis brama", "roach": "Rutilus rutilus", "crucian carp": "Carassius carassius",
    "rainbow trout": "Oncorhynchus mykiss", "brown trout": "Salmo trutta", "salmon": "Salmo salar",
    "grayling": "Thymallus thymallus", "burbot": "Lota lota", "tench": "Tinca tinca", "asp": "Leuciscus aspius", "chub": "Squalius cephalus",
    "ruffe": "Gymnocephalus cernua", "eel": "Anguilla anguilla", "sturgeon": "Acipenser", "bleak": "Alburnus alburnus",
    "silver carp": "Hypophthalmichthys molitrix", "wild carp": "Cyprinus carpio", "grass carp": "Ctenopharyngodon idella",
    "white bream": "Blicca bjoerkna", "round goby": "Neogobius melanostomus", "sabrefish": "Pelecus cultratus", "ide": "Leuciscus idus",
    "common barbel": "Barbus barbus", "gudgeon": "Gobio gobio", "volga pikeperch": "Sander volgensis", "weatherfish": "Misgurnus fossilis",
    "rudd": "Scardinius erythrophthalmus", "blue bream": "Ballerus ballerus", "sterlet": "Acipenser ruthenus", "bitterling": "Rhodeus amarus",
    "vimba": "Vimba vimba",
}
DRAW_NAME = {  # как называть рыбу в промпте, если английское название сбивает рисующую модель
    "crucian carp": "crucian",   # «carp» тянет к коропу
}
NO_GENERIC = {"tench"}          # для этих видов не добавлять общую фразу про пропорции: приметы идут сразу за названием
# слова, которые в сцене означают ДРУГУЮ рыбу: если на картинке должна быть одна рыба, они вычищаются
OTHER_FISH = ["pike", "catfish", "carp", "trout", "salmon", "bass", "perch", "eel", "sturgeon", "herring", "shark", "goldfish", "koi",
              "minnow", "bream", "roach", "zander", "walleye", "tuna", "cod", "barracuda", "snake"]
TACKLE = [
    ("блешня", "spoon lure", r"блешн\w*"), ("воблер", "minnow crankbait", r"воблер\w*"),
    ("балансир", "ice-fishing balancer lure", r"балансир\w*"), ("мормишка", "ice-fishing jig", r"мормишк\w*"),
    ("джиг", "jig head with a soft plastic lure", r"джиг\w*|силікон\w*"), ("поплавок", "fishing float", r"поплав\w*"),
    ("фідер", "feeder rod with a feeder basket", r"фідер\w*"), ("котушка", "fishing reel", r"котушк\w*"),
    ("волосінь", "monofilament fishing line", r"волосін\w*"), ("шнур", "braided fishing line", r"шнур\w*"),
    ("гачок", "fishing hook", r"гачк\w*|гачок"), ("прикормка", "groundbait", r"прикорм\w*"),
    ("спінінг", "spinning rod", r"спінінг\w*"), ("ехолот", "fish finder", r"ехолот\w*"),
]
FORBIDDEN = {  # слово в английском промпте -> корень в украинском тексте, без которого оно считается выдумкой
    "shark": "акул", "hammerhead": "молот", "whale": "кит", "dolphin": "дельфін", "caribbean": "кариб", "tropical": "тропіч",
    "coral": "корал", "crocodile": "крокодил", "alligator": "алігатор", "octopus": "восьминіг", "squid": "кальмар",
    "jellyfish": "медуз", "ocean": "океан",
}

def find_terms(table, text, limit=2):
    found = []
    for ua, en, rx in table:
        m = re.search(NLB + "(?:" + rx + ")" + NLA, text, re.I)
        if m: found.append((m.start(), ua, en))
    names = {e for _, _, e in found}
    if names & {"rainbow trout", "brown trout"}: found = [f for f in found if f[2] != "trout"]
    return [(u, e) for _, u, e in sorted(found)][:limit]

def reject_reason(p, text):
    if len(p) < 20: return "пустой ответ"
    if CYR.search(p): return "не английский"
    low = p.lower()
    for en, ua in FORBIDDEN.items():
        if re.search(r"\b" + en, low) and not re.search(ua, text, re.I): return f"выдумка: {en}"
    return None

def enforce_species(p, species):
    """На картинке ровно одна рыба — первая из поста. Её название, латинское название и проверенные приметы ставятся В НАЧАЛО промпта
    (рисующая модель сильнее слушает начало), а названия других рыб и «стаи рыб» из сцены вычищаются, чтобы не получался гибрид."""
    if not species: return p
    en = species[0][1]; look = LOOK.get(en); lat = LATIN.get(en)
    dn = DRAW_NAME.get(en, en); short = dn.split(",")[0]
    lead = f"A single {short}" + (f" ({lat})" if lat else "") + (dn[len(short):] if dn != short else "") + ("" if en in NO_GENERIC else ", realistic natural proportions and normal-sized fins") + ", the only fish in the picture, side view of the whole fish."
    if look: lead += f" The {short} has {look[0]}."
    if p.startswith(lead): return p
    scene = re.sub(re.escape(en), short, p, flags=re.I) if short != en else p
    others = {e for _, e, _ in SPECIES if e != en and e.lower() not in en.lower() and en.lower() not in e.lower()}
    others |= {w for w in OTHER_FISH if w not in en.lower()}
    ADJ = r"(?:(?:small|large|big|huge|young|little|european|northern|common|striped|silver|golden)\s+){0,2}"
    for w in sorted(others, key=len, reverse=True):
        W = re.escape(w)
        scene = re.sub(r"\b(?:an?\s+|the\s+)?" + ADJ + W + r"-(?:like|shaped)(?:\s+fish(?:es)?)?", " ", scene, flags=re.I)        # «pike-like fish»
        scene = re.sub(r"(?:\s*,|\s+and|\s+with|\s+or)\s+(?:an?\s+|the\s+|two\s+|several\s+)?" + ADJ + W + r"(?:es|s)?\b", " ", scene, flags=re.I)   # «… and a perch»
        scene = re.sub(r"\b(?:an?\s+|the\s+)?" + ADJ + W + r"(?:es|s)?\b(?:\s+(?:and|with)\b)?", " ", scene, flags=re.I)
    scene = re.sub(r"\b(?:with\s+|and\s+)?(?:a\s+)?(?:school|shoal|group|swarm)\s+of\s+(?:small\s+|tiny\s+)?fish(?:es)?\b", " ", scene, flags=re.I)
    scene = re.sub(r"\b(?:with\s+|and\s+)?(?:other|small|tiny|baitfish|little)\s+fish(?:es)?(?:\s+(?:nearby|around|in the distance|in the background))?\b", " ", scene, flags=re.I)
    scene = re.sub(r"\s+([,.])", r"\1", re.sub(r"\s{2,}", " ", scene)).strip(" ,.")
    scene = re.sub(r"(?:,\s*){2,}", ", ", scene)
    return lead + (" Scene: " + scene + "." if scene else "")

# ───────────────────────── утилиты ─────────────────────────
def say(*a): print(*a, flush=True)
def sleep(s):
    if not os.environ.get("NO_SLEEP"): time.sleep(s)

def load_env_file():
    p = HERE / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def env(name, default=""):
    v = os.environ.get(name, "")
    return v.strip() if v and v.strip() else default

def mask(s: str) -> str:
    s = str(s)
    for k in ("BOT_TOKEN", "CF_API_TOKEN"):
        v = os.environ.get(k, "").strip()
        if v: s = s.replace(v, "***")
    return s

class ApiError(Exception):
    def __init__(self, status, msg): super().__init__(mask(msg)); self.status = status; self.msg = mask(msg)
    def __str__(self): return f"[{self.status}] {self.msg}"

def http(method, url, headers=None, data=None, timeout=120, tries=4):
    delay = 2
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": UA, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            body = e.read(); status = e.code
            retry_after = None
            try: retry_after = json.loads(body).get("parameters", {}).get("retry_after")
            except Exception: pass
            if retry_after is None and e.headers.get("Retry-After", "").isdigit(): retry_after = int(e.headers["Retry-After"])
            if (status == 429 or status >= 500) and attempt < tries:
                sleep(min(retry_after or delay, 60)); delay *= 2; continue
            raise ApiError(status, body.decode("utf-8", "replace")[:600])
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if attempt < tries: sleep(delay); delay *= 2; continue
            raise ApiError(0, f"сеть: {e}")

# ───────────────────────── Telegram ─────────────────────────
def multipart(fields, files):
    b = uuid.uuid4().hex; out = []
    for k, v in fields.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    for k, (fn, data, ct) in files.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: {ct}\r\n\r\n'.encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"

def tg(method, fields=None, files=None, tries=4):
    token = env("BOT_TOKEN")
    if not token: raise ApiError(0, "не задан BOT_TOKEN")
    url = f"{env('TELEGRAM_API_BASE', 'https://api.telegram.org')}/bot{token}/{method}"
    if files: body, ct = multipart(fields or {}, files)
    else: body, ct = json.dumps(fields or {}).encode(), "application/json"
    _, raw, _ = http("POST", url, {"Content-Type": ct}, body, tries=tries)
    j = json.loads(raw)
    if not j.get("ok"): raise ApiError(j.get("error_code", 0), j.get("description", "ошибка Telegram"))
    return j["result"]

def alert(msg):
    """Сообщение владельцу в личный чат. Никогда не бросает исключений."""
    chat = env("ADMIN_CHAT_ID")
    say("ALERT:", mask(msg))
    if not chat or not env("BOT_TOKEN"): return
    try: tg("sendMessage", {"chat_id": chat, "text": mask(msg)[:4000]}, tries=2)
    except Exception as e: say("не удалось отправить алерт:", mask(e))

def send_post(chat, text, img):
    """Возвращает True, если вышло с фото; False — если пришлось текстом."""
    if img:
        try:
            if len(text) <= 1024:
                tg("sendPhoto", {"chat_id": chat, "caption": text}, {"photo": ("fish.jpg", img, "image/jpeg")}, tries=3)
            else:
                tg("sendPhoto", {"chat_id": chat}, {"photo": ("fish.jpg", img, "image/jpeg")}, tries=3)
                tg("sendMessage", {"chat_id": chat, "text": text, "disable_web_page_preview": True})
            return True
        except ApiError as e:
            if e.status != 400: raise
            say("sendPhoto отклонён (400), публикую текстом:", e)
    tg("sendMessage", {"chat_id": chat, "text": text, "disable_web_page_preview": True})
    return False

# ───────────────────────── Cloudflare Workers AI ─────────────────────────
def cf_run(model, payload, tries=3):
    acc, tok = env("CF_ACCOUNT_ID"), env("CF_API_TOKEN")
    if not acc or not tok: raise ApiError(0, "не заданы CF_ACCOUNT_ID / CF_API_TOKEN")
    url = f"{env('CF_API_BASE', 'https://api.cloudflare.com/client/v4')}/accounts/{acc}/ai/run/{model}"
    _, raw, h = http("POST", url, {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                     json.dumps(payload).encode(), timeout=180, tries=tries)
    if (h.get("Content-Type") or h.get("content-type") or "").startswith("image/"): return raw
    j = json.loads(raw)
    if isinstance(j, dict) and j.get("success") is False: raise ApiError(200, json.dumps(j.get("errors"), ensure_ascii=False)[:400])
    return j.get("result", j) if isinstance(j, dict) else j

def text_models(): return [m.strip() for m in env("CF_TEXT_MODELS", DEFAULT_TEXT_MODELS).split(",") if m.strip()]

def _llm_text(res):
    if isinstance(res, dict):
        if isinstance(res.get("response"), str): return res["response"]
        ch = res.get("choices")
        if ch: return (ch[0].get("message") or {}).get("content") or ch[0].get("text") or ""
    return res if isinstance(res, str) else ""

CYR = re.compile("[А-Яа-яІіЇїЄєҐґЁёЪъЫы]")
def clean_prompt(s):
    s = (s or "").strip().replace("\n", " ")
    s = re.sub(r"^(here is|here's|prompt|image prompt)[^:]{0,40}:\s*", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip().strip('"“”«»\'`')
    return s

def llm_prompt(text):
    """Английский промпт из украинского текста поста. Возвращает (prompt, model) или (None, ошибки)."""
    sp, tk = find_terms(SPECIES, text, 1), find_terms(TACKLE, text, 2)   # на картинке одна рыба: первая названная в посте
    hints = [f"{u} = {e}" + (f" ({LOOK[e][0]})" if e in LOOK else "") for u, e in (sp + tk)][:3]
    user = f"Fact: {text}" + (f"\nHints (use these exact English names): {'; '.join(hints)}" if hints else "")
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + FEWSHOT + [{"role": "user", "content": user}]
    errs = []
    for m in text_models():
        try:
            res = cf_run(m, {"messages": msgs, "max_tokens": 140, "temperature": 0.4})
            p = clean_prompt(_llm_text(res))
            bad = reject_reason(p, text)
            if bad: errs.append(f"{m}: {bad}"); continue
            p = enforce_species(p, sp)
            if "photo" not in p.lower(): p = p.rstrip(". ") + ", " + STYLE
            return p[:1500], m
        except Exception as e:
            errs.append(f"{m}: {e}")
    return None, "; ".join(errs)

# Сом: если сцену придумывает «сценарист», рисующая модель часто рисует его спереди и сверху — с чешуёй и лишними усами. Для постов, где из рыб
# назван только сом, берём два промпта, проверенных вручную (вид сбоку, рыба целиком, засада на дне). Какой из двух — зависит от текста поста
# (одинаково при каждом запуске). Посты, где сом назван вместе с другой рыбой, идут обычным путём.
CATFISH_PROMPTS = (
    "A huge wels catfish lying motionless in ambush on the river bottom beside a sunken log, side view of the whole fish. "
    "Eel-like long body, smooth scaleless mottled dark skin, wide flat head, tiny eyes, two long whisker-like barbels, a very long anal fin, small dorsal fin. "
    "Murky green water with small roach fish in the distance, photorealistic underwater photo, natural light, sharp focus, high detail",
    "A huge wels catfish lying motionless in ambush on the river bottom, side view of the whole fish, eel-like long body, smooth scaleless mottled skin, "
    "wide flat head, two long whisker-like barbels, a very long anal fin. "
    "Murky green water, photorealistic underwater photo, natural light, sharp focus, high detail",
)

def catfish_prompt(text):
    """Готовый промпт, если из рыб в посте назван только сом; иначе None. CATFISH_FIXED=0 отключает (для тестов и отладки)."""
    if env("CATFISH_FIXED", "1") == "0": return None
    sp = find_terms(SPECIES, text, 2)
    if len(sp) == 1 and sp[0][1] == "wels catfish":
        return CATFISH_PROMPTS[zlib.crc32(text.encode("utf-8")) % len(CATFISH_PROMPTS)]
    return None

def template_prompt(text, rubric):
    """Запасной промпт без модели: из найденных в тексте рыбы/снасти, иначе по рубрике. Возвращает (prompt, вид)."""
    sp, tk = find_terms(SPECIES, text, 1), find_terms(TACKLE, text, 1)
    if sp:
        return enforce_species(f"in clear freshwater, underwater photo, {STYLE}", sp), "template"
    if tk: return f"a {tk[0][1]} on a wooden pier beside calm water, close-up, {STYLE}", "template"
    return rubric_prompt(rubric), "rubric"

def rubric_prompt(rubric):
    for key, scene in RUBRIC_PROMPTS.items():
        if key.lower() in (rubric or "").lower(): return f"{scene}, {STYLE}"
    return f"{DEFAULT_SCENE}, {STYLE}"

DEFAULT_IMAGE_MODEL = "@cf/leonardo/lucid-origin"   # FLUX schnell рыб рисует плохо; Lucid Origin сильнее, но дороже (≈2,8 тыс. нейронов за картинку)
IMG_SIZE = 1024

def image_model(): return env("CF_IMAGE_MODEL", DEFAULT_IMAGE_MODEL)

def image_params(model, prompt):
    """Параметры рисующей модели: у FLUX свои (steps ≤ 8), у Leonardo (Lucid Origin, Phoenix) — размер и num_steps."""
    if "flux" in model: return {"prompt": prompt[:2000], "steps": int(env("IMAGE_STEPS", "8"))}
    n = int(env("IMAGE_STEPS", "20"))
    p = {"prompt": prompt[:2000], "width": IMG_SIZE, "height": IMG_SIZE, "num_steps": n}
    if "lucid" in model: p["steps"] = n                  # в схеме Lucid Origin есть оба поля; шлём оба с одним значением
    return p

def image_cost(model):
    """Примерная цена одной картинки в «нейронах» Cloudflare (по прайсу; 0 — неизвестная модель)."""
    tiles = (IMG_SIZE // 512) ** 2
    if "flux" in model: return round(4.8 * tiles + 9.6 * int(env("IMAGE_STEPS", "8")))
    if "lucid" in model: return 636 * tiles + 12 * int(env("IMAGE_STEPS", "20"))
    if "phoenix" in model: return 530 * tiles + 10 * int(env("IMAGE_STEPS", "20"))
    return 0

def gen_image(prompt):
    model = image_model()
    res = cf_run(model, image_params(model, prompt))
    if isinstance(res, dict): res = res.get("image") or res.get("images", [None])[0]
    img = res if isinstance(res, (bytes, bytearray)) else base64.b64decode(res or "")
    if len(img) < 1000 or not (img[:3] == b"\xff\xd8\xff" or img[:8] == b"\x89PNG\r\n\x1a\n" or img[:4] == b"RIFF"):
        raise ApiError(200, "модель вернула не изображение")
    return bytes(img)

def make_visual(text, rubric):
    """(фото|None, использованный промпт, источник промпта, список проблем)"""
    problems = []
    p = catfish_prompt(text)
    if p: src = "catfish"
    else:
        p, info = llm_prompt(text)
        if p: src = "llm:" + info
        else:
            problems.append("промпт-модель: " + info); p, kind = template_prompt(text, rubric); src = kind
    try: return gen_image(p), p, src, problems
    except Exception as e: problems.append(f"фото-модель: {e}")
    if src.startswith("llm:"):
        p2, kind = template_prompt(text, rubric)
        try: return gen_image(p2), p2, kind + "(after-fail)", problems
        except Exception as e: problems.append(f"фото-модель (запасной промпт): {e}")
    return None, p, src, problems

# ───────────────────────── план и состояние ─────────────────────────
def load_plan(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f); next(r)
        return [dict(n=int(x[0]), date=x[1], time=x[2], rubric=x[3], text=x[4]) for x in r if x]

def load_state(path):
    p = Path(path)
    if p.exists(): return json.loads(p.read_text(encoding="utf-8"))
    return {"next_index": 0, "posted_slots": [], "log": []}

def save_state(path, st):
    st["posted_slots"] = st["posted_slots"][-12:]; st["log"] = st["log"][-40:]
    tmp = Path(str(path) + ".tmp"); tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8"); tmp.replace(path)

def kyiv_now():
    fake = env("FAKE_NOW")
    return dt.datetime.fromisoformat(fake).replace(tzinfo=KYIV) if fake else dt.datetime.now(KYIV)

def posted_dates(st):
    """Даты «вечеров», за которые пост уже вышел (ключи вида 2026-12-14-pm; старые вида 2026-12-13-am читаются так же)."""
    out = set()
    for k in st.get("posted_slots", []):
        try: out.add(dt.date.fromisoformat(str(k)[:10]))
        except ValueError: pass
    return out

def slot_for(now, posted, force=False):
    """(ключ дня, статус). Статус: ok — пора публиковать, done — за этот день уже вышло, outside — сейчас вне окна 17:00–20:00.
    force публикует сразу, а день занимает так: если вчерашний пост не вышел, force считается им (сегодняшний при этом не пропадёт),
    иначе — сегодняшним."""
    d = now.date()
    if force:
        d = (now - dt.timedelta(hours=WINDOW[0])).date()
        while d in posted: d += dt.timedelta(days=1)
        return f"{d}-pm", "ok"
    if not (WINDOW[0] <= now.hour < WINDOW[1]): return f"{d}-pm", "outside"
    if d in posted: return f"{d}-pm", "done"
    return f"{d}-pm", "ok"

# ───────────────────────── команды ─────────────────────────
def cmd_post(a):
    plan = load_plan(a.plan); st = load_state(a.state); now = kyiv_now()
    slot, status = slot_for(now, posted_dates(st), a.force)
    say(f"Киев сейчас: {now:%Y-%m-%d %H:%M}; день: {slot[:10]}; следующий пост: №{st['next_index'] + 1} из {len(plan)}")
    if not a.force:
        if status == "outside": say(f"Сейчас вне окна публикации ({WINDOW[0]}:00–{WINDOW[1]}:00 по Киеву). Ничего не делаю."); return 0
        if status == "done": say(f"Пост за {slot[:10]} уже опубликован. Ничего не делаю."); return 0
    if st["next_index"] >= len(plan):
        alert("🏁 План постов закончился — публиковать больше нечего."); return 0
    row = plan[st["next_index"]]
    if a.dry_run:
        say(f"[dry-run] пост №{row['n']} · {row['rubric']}\n{row['text']}\nзапасной промпт: {rubric_prompt(row['rubric'])}"); return 0
    chat = env("CHANNEL_ID")
    if not chat: raise ApiError(0, "не задан CHANNEL_ID")
    img, prompt, src, problems = make_visual(row["text"], row["rubric"])
    say(f"промпт ({src}): {prompt}")
    for p in problems: say("  проблема:", p)
    with_photo = send_post(chat, row["text"], img)          # если упадёт — исключение, состояние не меняется
    st["next_index"] += 1
    st["posted_slots"].append(slot)
    st["log"].append({"n": row["n"], "slot": slot, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                      "photo": with_photo, "prompt_src": src, "prompt": prompt})
    save_state(a.state, st)
    say(f"✅ пост №{row['n']} опубликован {'с фото' if with_photo else 'ТЕКСТОМ (без фото)'}")
    if not with_photo or problems:
        alert(f"⚠️ Пост №{row['n']} вышел {'без фото' if not with_photo else 'с фото, но были сбои'}.\n" + "\n".join(problems)[:3000])
    return 0

def cmd_test(a):
    plan = load_plan(a.plan); st = load_state(a.state); admin = env("ADMIN_CHAT_ID")
    if not admin: raise ApiError(0, "не задан ADMIN_CHAT_ID (ваш личный чат)")
    cost = image_cost(image_model()); count = a.count
    if cost: count = max(1, min(a.count, 6000 // cost))           # тест тратит не больше ~6 000 из 10 000 бесплатных нейронов в сутки
    if count < a.count:
        tg("sendMessage", {"chat_id": admin, "text": f"ℹ️ Одна картинка ≈ {cost} нейронов, а бесплатный лимит Cloudflare — 10 000 в сутки. Присылаю пробных постов: {count} вместо {a.count}, чтобы не выбить лимит."})
    window = plan[st["next_index"]: st["next_index"] + 400]
    n_fish = count if count <= 2 else 3
    picked, species = [], set()
    for row in window:                       # сначала посты про рыб (про разные виды): рыбу нейросети рисовать труднее всего
        if len(picked) >= n_fish: break
        sp = find_terms(SPECIES, row["text"], 1)
        if sp and sp[0][1] not in species: species.add(sp[0][1]); picked.append(row)
    seen = {r["rubric"] for r in picked}
    for row in window[:60]:                  # остальные — из разных рубрик, чтобы увидеть разброс
        if len(picked) >= count: break
        if row["rubric"] not in seen: seen.add(row["rubric"]); picked.append(row)
    picked.sort(key=lambda r: int(r["n"]))
    ok = 0
    for row in picked:
        img, prompt, src, problems = make_visual(row["text"], row["rubric"])
        if img: ok += 1
        cap = f"🧪 ТЕСТ · пост №{row['n']} · {row['rubric']}\n\n{row['text']}"
        if img and len(cap) <= 1024: tg("sendPhoto", {"chat_id": admin, "caption": cap}, {"photo": ("t.jpg", img, "image/jpeg")}, tries=3)
        else: tg("sendMessage", {"chat_id": admin, "text": cap[:4000] + ("" if img else "\n\n❌ фото не получилось")})
        info = f"промпт ({src}):\n{prompt}" + ("\n\nпроблемы:\n" + "\n".join(problems) if problems else "")
        tg("sendMessage", {"chat_id": admin, "text": info[:4000]})
    tg("sendMessage", {"chat_id": admin, "text": f"🧪 Тест окончен: фото получилось {ok} из {len(picked)}. Состояние плана не менялось."})
    say(f"тест: фото {ok}/{len(picked)}"); return 0 if ok else 1

def cmd_check(a):
    bad = 0
    def line(ok, msg):
        nonlocal bad; bad += (not ok); say(("✅ " if ok else "❌ ") + msg)
    for k in ("BOT_TOKEN", "CHANNEL_ID", "ADMIN_CHAT_ID", "CF_ACCOUNT_ID", "CF_API_TOKEN"):
        line(bool(env(k)), f"секрет {k} " + ("задан" if env(k) else "НЕ ЗАДАН"))
    me = None
    try: me = tg("getMe"); line(True, f"бот найден: @{me.get('username')}")
    except Exception as e: line(False, f"Telegram не принял BOT_TOKEN: {e}")
    if me and env("CHANNEL_ID"):
        try:
            ch = tg("getChat", {"chat_id": env("CHANNEL_ID")}); line(True, f"канал найден: «{ch.get('title')}» ({ch.get('type')})")
            m = tg("getChatMember", {"chat_id": env("CHANNEL_ID"), "user_id": me["id"]})
            line(m.get("status") in ("administrator", "creator") and m.get("can_post_messages", True),
                 f"права бота в канале: {m.get('status')}, публикация сообщений: {m.get('can_post_messages')}")
        except Exception as e: line(False, f"канал/права: {e}")
    if me and env("ADMIN_CHAT_ID"):
        try: tg("sendMessage", {"chat_id": env("ADMIN_CHAT_ID"), "text": "✅ Проверка связи: бот может писать вам в личку."}); line(True, "бот пишет в ваш личный чат (проверьте Telegram)")
        except Exception as e: line(False, f"личный чат (нажмите Start у бота): {e}")
    if env("CF_ACCOUNT_ID") and env("CF_API_TOKEN"):
        p, info = llm_prompt("Сом годинами стоїть у засідці біля колоди в глибокій ямі.")
        line(bool(p), "Cloudflare: модель-«сценарист» " + (f"работает ({info})" if p else f"не ответила: {info}"))
    say("\nИтог: " + ("всё в порядке 🎉" if not bad else f"проблем: {bad} — см. строки с ❌")); return 1 if bad else 0

def cmd_whoami(a):
    ups = tg("getUpdates", {"limit": 100, "timeout": 0}); seen = {}
    for u in ups:
        for k in ("message", "channel_post", "edited_message", "my_chat_member"):
            c = (u.get(k) or {}).get("chat")
            if c: seen[c["id"]] = c
    if not seen: say("Обновлений нет. Откройте вашего бота в Telegram, нажмите Start, напишите ему любое слово и запустите проверку снова.")
    for cid, c in seen.items():
        say(f"chat id: {cid}  тип: {c.get('type')}  {c.get('title') or ''} {('@' + c['username']) if c.get('username') else ''} {c.get('first_name') or ''}".rstrip())
    return 0

def main():
    load_env_file()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", default=str(HERE / "plan_uk.csv")); ap.add_argument("--state", default=str(HERE / "state.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("post"); p.add_argument("--force", action="store_true"); p.add_argument("--dry-run", action="store_true")
    t = sub.add_parser("test"); t.add_argument("--count", type=int, default=5)
    sub.add_parser("check"); sub.add_parser("whoami")
    a = ap.parse_args()
    try: return {"post": cmd_post, "test": cmd_test, "check": cmd_check, "whoami": cmd_whoami}[a.cmd](a)
    except Exception as e:
        say("❌ ошибка:", mask(e))
        if a.cmd == "post" and not getattr(a, "dry_run", False): alert(f"❌ Автопостинг упал: {mask(e)}\nСостояние не менялось — следующий запуск попробует снова.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
