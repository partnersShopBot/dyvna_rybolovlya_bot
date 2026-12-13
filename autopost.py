#!/usr/bin/env python3
"""«Дивна риболовля» — автопостинг в Telegram-канал.

Один запуск = максимум один пост. Расписание задаёт GitHub Actions (cron),
а здесь — «ворота»: пост выходит только в окнах 11:00–15:00 и 19:00–23:00 по Киеву,
и только один раз на окно. Если в посте названа рыба, бот берёт НАСТОЯЩЕЕ фото этой рыбы
из Wikimedia Commons и iNaturalist (вид подтверждён сообществом), но только такое, которое можно публиковать
без подписи (CC0 / общественное достояние). Если такого фото нет, рисуется спокойный пейзаж без рыбы. Остальные посты: бесплатная модель Cloudflare
пишет описание сцены, вторая рисует картинку (рыбы в картинках не рисуем). Под фото идёт только текст поста.

Только стандартная библиотека Python 3.9+. Команды:
  post   [--force] [--dry-run]   опубликовать следующий пост (если сейчас «окно» и оно свободно)
  test   [--count 5]             прислать N пробных постов (3 из них про рыбу) в личный чат
  check                          проверить токены и права
  whoami                         показать id чатов, которые писали боту
"""
from __future__ import annotations
import argparse, base64, csv, datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request, uuid
from collections import Counter
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    try: KYIV = ZoneInfo("Europe/Kyiv")
    except Exception: KYIV = ZoneInfo("Europe/Kiev")
except Exception:                       # крайний случай: нет базы часовых поясов
    KYIV = dt.timezone(dt.timedelta(hours=2))

HERE = Path(__file__).resolve().parent
UA = "divna-rybolovlya-autopost/1.0"
DEFAULT_PHOTO_MODE = "real"       # "real" — настоящие фото рыб без подписи, если есть; "off" — всегда пейзаж
SLOTS = [("am", 11, 15), ("pm", 19, 23)]          # (ключ, с часа, до часа не включая) по Киеву
DEFAULT_TEXT_MODELS = ("@cf/meta/llama-3.1-8b-instruct-fp8-fast,"
                       "@cf/meta/llama-3.2-3b-instruct,"
                       "@cf/google/gemma-4-26b-a4b-it")
STYLE = "photorealistic photo, natural light, sharp focus, high detail"
RUBRIC_PROMPTS = {   # запасные описания, если модель-«сценарист» недоступна
    "Риба": "clear freshwater stream with sunlight rays through the water and green aquatic plants, serene nature scene",
    "Водойма": "calm lake at sunrise with mist over the water and reeds, quiet shoreline landscape",
    "Снасті": "close-up of a fishing reel and rod with braided line on a wooden pier, shallow depth of field",
    "Принади": "assortment of fishing lures and baits on a wooden table, macro shot",
    "Хижак": "dark river pool beside a fallen tree at dusk, still water, moody golden light",
    "Ехолот": "fish finder screen on a boat console with a calm lake in the background",
    "Короп": "long-distance fishing setup on a lake shore at dawn, rods on a rod pod, morning mist",
    "Зимова": "frosty riverbank at sunrise with a fishing rod leaning on a post, snow and soft light",
    "Нахлист": "fly fishing rod and hand-tied flies on a mountain river bank, shallow depth of field",
    "гумор": "an empty bucket next to rubber boots on a wooden pier by a calm lake, humorous still life",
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
    "If the fact is abstract, show the typical scene for it: the lure, the tackle, or a calm lake or river. "
    "NEVER show any fish, animals or people: only water, landscape, weather, light and tackle. "
    "No text, logos or diagrams. No preface, no quotes."
)
FEWSHOT = [
    {"role": "user", "content": "Fact: Влітку біля очерету вода прогрівається швидше, і хижаки йдуть у засідку в тінь."},
    {"role": "assistant", "content": "A quiet lake shore with green reeds and clear shallow water, shade under overhanging branches, sunlight on the surface, early morning, wide shot."},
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
    ("жерех", "asp", r"жерех\w*"), ("голавль", "chub", r"голавл\w*"), ("йорж", "ruffe", r"йорж\w*"),
    ("вугор", "eel", r"вугор\w*"), ("осетер", "sturgeon", r"осетр\w*|осетер\w*"), ("верховодка", "bleak", r"уклей\w*|верховодк\w*"),
    ("товстолоб", "silver carp", r"товстолоб\w*"),
]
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

FISH_WORDS = re.compile(r"\b(?:fish|fishes|catfish|pike|carp|perch|zander|bream|roach|trout|salmon|grayling|burbot|tench|asp|chub|ruffe|eel|sturgeon|bleak)\b")

def reject_reason(p, text):
    if len(p) < 20: return "пустой ответ"
    if CYR.search(p): return "не английский"
    low = p.lower()
    if FISH_WORDS.search(re.sub(r"fish (?:finder|hook)s?", "", low)): return "рыба в кадре"
    for en, ua in FORBIDDEN.items():
        if re.search(r"\b" + en, low) and not re.search(ua, text, re.I): return f"выдумка: {en}"
    return None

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
        photo = {"photo": ("fish.jpg", img, "image/jpeg")}
        try:
            if len(text) <= 1024:
                tg("sendPhoto", {"chat_id": chat, "caption": text}, photo, tries=3)
            else:
                tg("sendPhoto", {"chat_id": chat}, photo, tries=3)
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
    hints = [f"{u} = {e}" for u, e in find_terms(TACKLE, text, 2)]
    user = f"Fact: {text}" + (f"\nHints (use these exact English names): {'; '.join(hints)}" if hints else "")
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + FEWSHOT + [{"role": "user", "content": user}]
    errs = []
    for m in text_models():
        try:
            res = cf_run(m, {"messages": msgs, "max_tokens": 140, "temperature": 0.4})
            p = clean_prompt(_llm_text(res))
            bad = reject_reason(p, text)
            if bad: errs.append(f"{m}: {bad}"); continue
            if "photo" not in p.lower(): p = p.rstrip(". ") + ", " + STYLE
            return p[:1500], m
        except Exception as e:
            errs.append(f"{m}: {e}")
    return None, "; ".join(errs)

def template_prompt(text, rubric):
    """Запасной промпт без модели: снасть из текста, иначе сцена по рубрике. Возвращает (prompt, вид)."""
    tk = find_terms(TACKLE, text, 1)
    if tk: return f"a {tk[0][1]} on a wooden pier beside calm water, close-up, {STYLE}", "template"
    return rubric_prompt(rubric), "rubric"

def rubric_prompt(rubric):
    for key, scene in RUBRIC_PROMPTS.items():
        if key.lower() in (rubric or "").lower(): return f"{scene}, {STYLE}"
    return f"{DEFAULT_SCENE}, {STYLE}"

def gen_image(prompt):
    model = env("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    res = cf_run(model, {"prompt": prompt[:2000], "steps": int(env("IMAGE_STEPS", "8"))})
    if isinstance(res, dict): res = res.get("image") or res.get("images", [None])[0]
    img = res if isinstance(res, (bytes, bytearray)) else base64.b64decode(res or "")
    if len(img) < 1000 or not (img[:3] == b"\xff\xd8\xff" or img[:8] == b"\x89PNG\r\n\x1a\n" or img[:4] == b"RIFF"):
        raise ApiError(200, "модель вернула не изображение")
    return bytes(img)

# ───────────────────────── настоящие фото (Wikipedia / Wikimedia Commons) ─────────────────────────
WIKI_TITLES = {  # вид (как в SPECIES) -> статья английской Википедии, из которой берём фото
    "wels catfish": "Wels catfish", "northern pike": "Northern pike", "perch": "European perch", "common carp": "Common carp",
    "zander": "Zander", "bream": "Common bream", "roach": "Common roach", "crucian carp": "Crucian carp",
    "trout": "Brown trout", "rainbow trout": "Rainbow trout", "brown trout": "Brown trout", "salmon": "Atlantic salmon",
    "grayling": "European grayling", "burbot": "Burbot", "tench": "Tench", "asp": "Asp (fish)", "chub": "European chub",
    "ruffe": "Ruffe", "eel": "European eel", "sturgeon": "Sturgeon", "bleak": "Common bleak", "silver carp": "Silver carp",
}
WIKI_KEYS = {  # по этим словам (в имени файла / категориях / описании) отличаем фото именно этой рыбы от соседних на странице
    "wels catfish": r"silurus|wels", "northern pike": r"esox lucius|pike", "perch": r"perca fluviatilis|perch",
    "common carp": r"cyprinus carpio|common carp|mirror carp|\bcarp\b", "zander": r"sander lucioperca|zander|pike-?perch|lucioperca",
    "bream": r"abramis brama|bream", "roach": r"rutilus rutilus|roach", "crucian carp": r"carassius carassius|crucian",
    "trout": r"salmo trutta|brown trout|sea trout", "brown trout": r"salmo trutta|brown trout|sea trout",
    "rainbow trout": r"oncorhynchus mykiss|rainbow trout", "salmon": r"salmo salar|salmon", "grayling": r"thymallus|grayling",
    "burbot": r"lota lota|burbot", "tench": r"tinca tinca|tench", "asp": r"aspius|\basp\b", "chub": r"squalius cephalus|leuciscus cephalus|chub",
    "ruffe": r"gymnocephalus|ruffe", "eel": r"anguilla anguilla|european eel|\beel\b", "sturgeon": r"acipenser|sturgeon|sterlet|beluga",
    "bleak": r"alburnus alburnus|bleak", "silver carp": r"hypophthalmichthys molitrix|silver carp",
}
# Берём только фото, которые можно публиковать БЕЗ подписи (CC0 / общественное достояние).
# Не берём: карты, рисунки, скелеты, блюда, людей (права на изображение), аквариумных и декоративных рыб (кои, золотая рыбка)
PHOTO_BAD_NAME = re.compile(r"map|range|distribut|icon|logo|flag|symbol|status|iucn|diagram|cladogram|taxobox|skelet|skull|\beggs?\b|larva|fillet|"
                            r"cook|dish|recipe|food|plate|drawing|illustr|engrav|stamp|coin|painting|print|sketch|cartoon|fossil|specimen|"
                            r"goldfish|\bkoi\b|nishikigoi|ornamental", re.I)
PHOTO_BAD_CAT = re.compile(r"drawing|illustration|painting|engraving|lithograph|\bstamps?\b|\bcoins?\b|maps? of|distribution|range map|locator|skelet|skull|"
                           r"fossil|\beggs?\b|larva|fillet|cook|\bdish(?:es)?\b|\bfood\b|recipe|cuisine|\bplates?\b|\bbones?\b|anatom|diagram|"
                           r"\blogos?\b|\bicons?\b|taxiderm|museum|angler|fisherm|\bpeople\b|\bhumans?\b|\bchild(?:ren)?\b|\bboys?\b|\bgirls?\b|"
                           r"\bmen\b|\bwomen\b|market|restaurant|sushi|smoked|fried|grilled|\bdried\b|heraldry|\bflags?\b|coat of arms|sculpture|statue|"
                           r"monument|\btoys?\b|goldfish|\bkoi\b|nishikigoi|ornamental|fish in art", re.I)
LICENSE_OK = re.compile(r"^(?:cc0(?:[ -].*)?|public domain.*|pd[ -].*)$", re.I)      # только то, что можно без подписи автора
PHOTO_QUALITY = re.compile(r"quality images|featured pictures|valued images", re.I)

def wiki_ua():
    repo = env("GITHUB_REPOSITORY")
    return f"DivnaRybolovlyaBot/1.0 ({'https://github.com/' + repo if repo else 'Telegram fishing channel'}; fishing facts channel, 2 posts/day)"

def wiki_get(params):
    url = env("WIKI_API_BASE", "https://en.wikipedia.org/w/api.php") + "?" + urllib.parse.urlencode({"format": "json", "formatversion": "2", **params})
    _, raw, _ = http("GET", url, {"User-Agent": wiki_ua(), "Accept": "application/json"}, tries=3)
    return json.loads(raw)

def blocklist():
    """Файлы, которые владелец канала запретил (photo_blocklist.txt: по одному «File:Имя.jpg» в строке, # — комментарий)."""
    p = Path(env("PHOTO_BLOCKLIST", str(HERE / "photo_blocklist.txt")))
    out = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line: continue
            if line.lower().startswith("inat:"): out.add("inat:" + line[5:].strip())
            else: out.add(("File:" + re.sub(r"^(?:file|файл):", "", line, flags=re.I).strip()).replace("_", " ").lower())
    return out

def _meta(ii, key):
    return html.unescape(re.sub(r"<[^>]+>", "", str((ii.get("extmetadata") or {}).get(key, {}).get("value", "")))).strip()

def _no(why, reason):
    if why is not None: why.append(reason)
    return None

def check_photo(ii, title, en, is_lead, why=None):
    """Возвращает описание фото или None, если оно не подходит (лицензия, размер, тип, не та рыба, люди, рисунки…). Причина — в why."""
    if ii.get("mime") != "image/jpeg": return _no(why, "не JPEG")
    w, h = ii.get("width") or 0, ii.get("height") or 0
    if w < (640 if is_lead else 1000) or h < 400 or not (0.6 <= w / h <= 2.4): return _no(why, "размер")
    lic = _meta(ii, "LicenseShortName")
    if not LICENSE_OK.match(lic) or re.search(r"\b(?:nc|nd)\b", lic, re.I): return _no(why, "лицензия")
    if _meta(ii, "NonFree").lower() in ("true", "1", "yes"): return _no(why, "лицензия")
    cats = _meta(ii, "Categories")
    if PHOTO_BAD_CAT.search(cats.replace("|", " | ")): return _no(why, "категории (люди/рисунки/блюда…)")
    hay = " ".join([title, cats, _meta(ii, "ObjectName"), _meta(ii, "ImageDescription")]).lower()
    if PHOTO_BAD_NAME.search(title): return _no(why, "имя файла")
    if not is_lead and not re.search(WIKI_KEYS.get(en, r"$^"), hay): return _no(why, "не та рыба")
    artist = re.sub(r"\s+", " ", _meta(ii, "Artist")).strip()
    if re.match(r"^(?:unknown|anonymous|own work)$", artist, re.I): artist = ""
    return {"title": title, "url": ii.get("thumburl") or ii.get("url"), "page": ii.get("descriptionurl") or ii.get("descriptionshorturl") or "",
            "artist": artist[:70], "license": lic, "license_url": _meta(ii, "LicenseUrl"),
            "src": "wiki", "score": (2 if PHOTO_QUALITY.search(cats) else 0) + (1 if is_lead else 0) + (w >= 1600) * 0.5, "lead": is_lead}

def photo_pool(en):
    """(подходящие свободные фото из статьи Википедии про этот вид, счётчик причин отсева). Бросает ApiError при сбое сети."""
    j = wiki_get({"action": "query", "titles": WIKI_TITLES[en], "redirects": "1", "prop": "pageimages|images", "piprop": "name", "imlimit": "max"})
    pg = ((j.get("query") or {}).get("pages") or [{}])[0]
    if pg.get("missing") or not pg: return [], {"статья не найдена": 1}
    block = blocklist(); why = []
    lead = ("File:" + pg["pageimage"].replace("_", " ")) if pg.get("pageimage") else None
    titles = []
    for t in ([lead] if lead else []) + [i["title"].replace("_", " ") for i in pg.get("images", [])]:
        if t in titles: continue
        if not re.search(r"\.jpe?g$", t, re.I): why.append("не JPEG")
        elif PHOTO_BAD_NAME.search(t): why.append("имя файла")
        elif t.lower() in block: why.append("в photo_blocklist.txt")
        else: titles.append(t)
    titles = titles[:30]
    if not titles: return [], dict(Counter(why))
    j = wiki_get({"action": "query", "titles": "|".join(titles), "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1280",
                  "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|Categories|NonFree|ImageDescription|ObjectName"})
    info = {}
    for p in (j.get("query") or {}).get("pages", []):
        ii = (p.get("imageinfo") or [None])[0]
        if ii: info[p["title"].replace("_", " ")] = ii
    pool = [c for t in titles if t in info for c in [check_photo(info[t], t, en, t == lead, why)] if c and c["url"]]
    pool.sort(key=lambda c: -c["score"])        # sort стабилен: при равенстве остаётся порядок статьи
    return pool[:8], dict(Counter(why))

INAT_NAMES = {  # научные названия для iNaturalist
    "wels catfish": "Silurus glanis", "northern pike": "Esox lucius", "perch": "Perca fluviatilis", "common carp": "Cyprinus carpio",
    "zander": "Sander lucioperca", "bream": "Abramis brama", "roach": "Rutilus rutilus", "crucian carp": "Carassius carassius",
    "trout": "Salmo trutta", "brown trout": "Salmo trutta", "rainbow trout": "Oncorhynchus mykiss", "salmon": "Salmo salar",
    "grayling": "Thymallus thymallus", "burbot": "Lota lota", "tench": "Tinca tinca", "asp": "Aspius aspius", "chub": "Squalius cephalus",
    "ruffe": "Gymnocephalus cernua", "eel": "Anguilla anguilla", "sturgeon": "Acipenser", "bleak": "Alburnus alburnus",
    "silver carp": "Hypophthalmichthys molitrix",
}
INAT_BAD = re.compile(r"\bdead\b|market|\bcook|fillet|fried|grill|smoked|sushi|restaurant|aquarium|\btank\b|taxiderm|skelet|skull|bones?\b|fossil|stuffed|"
                      r"mount(?:ed)?\b|drawing|\blure\b|\bplate\b|dish\b|\bfood\b|caught in a net|\bnet\b|roadkill|carcass", re.I)

def inat_pool(en):
    """(фото с iNaturalist, счётчик причин отсева). Только «исследовательский» уровень (вид подтвердило сообщество), только CC0 — подпись не нужна."""
    sci = INAT_NAMES.get(en)
    if not sci: return [], {}
    q = {"taxon_name": sci, "quality_grade": "research", "photo_license": "cc0", "photos": "true", "captive": "false",
         "order_by": "votes", "order": "desc", "per_page": "40"}
    _, raw, _ = http("GET", env("INAT_API_BASE", "https://api.inaturalist.org/v1") + "/observations?" + urllib.parse.urlencode(q),
                     {"User-Agent": wiki_ua(), "Accept": "application/json"}, tries=3)
    block, why, pool = blocklist(), [], []
    for o in json.loads(raw).get("results", []):
        ph = (o.get("photos") or [None])[0]
        if not ph or not ph.get("url"): why.append("нет фото"); continue
        if (ph.get("license_code") or "").lower() != "cc0": why.append("лицензия"); continue
        if (o.get("taxon") or {}).get("name", "").split()[:1] != sci.split()[:1]: why.append("не та рыба"); continue
        dead = any(((a.get("controlled_value") or {}).get("label") or "").lower() == "dead" for a in (o.get("annotations") or []))
        if dead or INAT_BAD.search(" ".join([o.get("description") or "", " ".join(o.get("tags") or [])])): why.append("мёртвая рыба или блюдо"); continue
        d = ph.get("original_dimensions") or {}; w, h = d.get("width") or 0, d.get("height") or 0
        if w and h and (w < 800 or h < 500 or not (0.6 <= w / h <= 2.4)): why.append("размер"); continue
        if f"inat:{o.get('id')}" in block: why.append("в photo_blocklist.txt"); continue
        url = re.sub(r"/(?:square|small|medium|thumb)\.", "/large.", ph["url"])
        if not re.search(r"\.jpe?g$", url, re.I) or not url.startswith("http"): why.append("не JPEG"); continue
        pool.append({"title": f"iNaturalist {o.get('id')}", "url": url, "page": f"https://www.inaturalist.org/observations/{o.get('id')}",
                     "license": "CC0", "src": "inat", "score": o.get("faves_count") or 0})
    return pool[:15], dict(Counter(why))

def all_photos(en):
    """Фото без подписи из всех источников: сначала Wikimedia Commons, потом iNaturalist. Бросает ApiError, если упали ВСЕ источники."""
    pool, why, errs = [], {}, []
    for name, fn in (("Wikimedia", photo_pool), ("iNaturalist", inat_pool)):
        try:
            p, w = fn(en); pool += p
            for k, v in w.items(): why[f"{name}: {k}"] = v
        except Exception as e: errs.append(f"{name}: {e}"); say("источник фото недоступен:", errs[-1])
    if not pool and errs: raise ApiError(0, "; ".join(errs))
    return pool, why

def wiki_photo(en, n):
    """(jpeg, пояснение) или (None, причина). Бросает ApiError при сбое сети/скачивания. Фото чередуются по номеру поста."""
    if en not in WIKI_TITLES: return None, "для этого вида нет статьи"
    pool, why = all_photos(en)
    if not pool: return None, f"фото без подписи для «{WIKI_TITLES[en]}» нет" + (f" (отсеяно: {', '.join(f'{k} — {v}' for k, v in why.items())})" if why else "")
    start, last = (n - 1) % len(pool), None
    for k in range(min(3, len(pool))):
        c = pool[(start + k) % len(pool)]
        try: _, img, _ = http("GET", c["url"], {"User-Agent": wiki_ua()}, tries=3)
        except ApiError as e: last = e; continue
        if img[:3] == b"\xff\xd8\xff" and 10_000 <= len(img) <= 9_500_000:
            return img, f"{c['page'] or c['title']} · {c['license']} · фото {(start + k) % len(pool) + 1} из {len(pool)}"
    raise ApiError(0, f"не удалось скачать фото: {last or 'файл не JPEG или неподходящего размера'}")

HABITAT = {  # где живёт рыба -> какой пейзаж рисуем, если настоящего фото без подписи нет
    "wels catfish": "river", "northern pike": "lake", "perch": "lake", "common carp": "pond", "zander": "river", "bream": "pond",
    "roach": "river", "crucian carp": "pond", "trout": "mountain", "rainbow trout": "mountain", "brown trout": "mountain",
    "salmon": "mountain", "grayling": "mountain", "burbot": "river", "tench": "pond", "asp": "river", "chub": "river",
    "ruffe": "river", "eel": "river", "sturgeon": "river", "bleak": "river", "silver carp": "pond",
}
SCENES = {
    "river": ["a wide calm lowland river at dawn, mist over the water, green banks and willow trees",
              "a deep dark river pool at dusk beside a fallen tree, still water, moody golden light",
              "a quiet river bend at sunset, warm light on the water, reeds along the bank"],
    "lake": ["a calm lake at sunrise, mist over the water, green reeds along the shore",
             "a quiet forest lake in the early morning, mirror-like water, pine trees on the bank",
             "a reed-lined lake shore at golden hour, still water and soft light"],
    "pond": ["a quiet pond at sunrise with water lilies and thick green reeds, soft mist",
             "a still pond in the evening, calm water, a wooden fishing pier and tall grass",
             "a small overgrown pond in summer light, green shore and floating leaves"],
    "mountain": ["a fast clear mountain river over smooth stones, morning light, green forest slopes",
                 "a clear shallow stream with riffles between mossy rocks, sunbeams through the trees",
                 "a cold clear river in a pine valley at sunrise, mist over the water"],
}
def scene_prompt(en, n):
    scenes = SCENES[HABITAT.get(en, "lake")]
    return f"{scenes[(n - 1) % len(scenes)]}, an empty peaceful nature scene, landscape photo, {STYLE}"

def make_visual(text, rubric, n=0):
    """(фото|None, пояснение/промпт, источник, список проблем). Рыб нейросетью не рисуем."""
    problems = []
    sp = find_terms(SPECIES, text, 1)
    if sp:
        en = sp[0][1]; why = "режим PHOTO_MODE=off"
        if env("PHOTO_MODE", DEFAULT_PHOTO_MODE) != "off":
            try:
                img, note = wiki_photo(en, n)
                if img: return img, note, "photo:" + WIKI_TITLES[en], problems
                why = note; say("фото без подписи не найдено:", note)
            except Exception as e:
                why = f"сбой: {e}"; problems.append(f"настоящее фото: {e}")
        p = scene_prompt(en, n)
        try: return gen_image(p), p + f"\n(настоящего фото без подписи не было: {why})", "scene", problems
        except Exception as e: problems.append(f"фото-модель: {e}")
        return None, p, "scene", problems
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

def slot_for(now, force=False):
    """Ключ слота и признак «в окне». При force: текущий слот, иначе ближайший сегодняшний, иначе None."""
    for key, h0, h1 in SLOTS:
        if h0 <= now.hour < h1: return f"{now:%Y-%m-%d}-{key}", True
    if force:
        for key, h0, h1 in SLOTS:
            if now.hour < h0: return f"{now:%Y-%m-%d}-{key}", False
    return None, False

# ───────────────────────── команды ─────────────────────────
def cmd_post(a):
    plan = load_plan(a.plan); st = load_state(a.state); now = kyiv_now()
    slot, in_window = slot_for(now, a.force)
    say(f"Киев сейчас: {now:%Y-%m-%d %H:%M}; слот: {slot or '—'}; следующий пост: №{st['next_index'] + 1} из {len(plan)}")
    if not a.force:
        if not slot: say("Сейчас вне окон публикации (11:00–15:00 и 19:00–23:00 по Киеву). Ничего не делаю."); return 0
        if slot in st["posted_slots"]: say(f"Слот {slot} уже опубликован. Ничего не делаю."); return 0
    if st["next_index"] >= len(plan):
        alert("🏁 План постов закончился — публиковать больше нечего."); return 0
    row = plan[st["next_index"]]
    if a.dry_run:
        say(f"[dry-run] пост №{row['n']} · {row['rubric']}\n{row['text']}\nзапасной промпт: {rubric_prompt(row['rubric'])}"); return 0
    chat = env("CHANNEL_ID")
    if not chat: raise ApiError(0, "не задан CHANNEL_ID")
    img, prompt, src, problems = make_visual(row["text"], row["rubric"], row["n"])
    say(f"{'фото' if src.startswith('photo:') else 'промпт'} ({src}): {prompt}")
    for p in problems: say("  проблема:", p)
    with_photo = send_post(chat, row["text"], img)          # если упадёт — исключение, состояние не меняется
    st["next_index"] += 1
    if slot: st["posted_slots"].append(slot)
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
    window = plan[st["next_index"]: st["next_index"] + 200]
    picked, seen_sp, seen_r = [], set(), set()
    for row in window:                                  # сначала посты про РАЗНЫХ рыб: на них видно настоящие фото
        sp = find_terms(SPECIES, row["text"], 1)
        if sp and sp[0][1] not in seen_sp and len(picked) < max(1, (a.count * 3 + 4) // 5):
            seen_sp.add(sp[0][1]); seen_r.add(row["rubric"]); picked.append(row)
    for row in window:                                  # остальные — разные рубрики (рисованные сцены)
        if len(picked) >= a.count: break
        if row["rubric"] not in seen_r and row not in picked: seen_r.add(row["rubric"]); picked.append(row)
    picked.sort(key=lambda r: r["n"]); ok = 0
    for row in picked:
        img, prompt, src, problems = make_visual(row["text"], row["rubric"], row["n"])
        if img: ok += 1
        cap = f"🧪 ТЕСТ · пост №{row['n']} · {row['rubric']}\n\n{row['text']}" + ("" if img else "\n\n❌ фото не получилось")
        send_post(admin, cap, img)
        if src.startswith("photo:"): info = f"📷 настоящее фото без подписи ({src[6:]}):\n{prompt}"
        elif src == "scene": info = f"🌅 фото рыбы без подписи не нашлось, нарисован пейзаж:\n{prompt}"
        else: info = f"🎨 рисунок нейросети, промпт ({src}):\n{prompt}"
        if problems: info += "\n\nпроблемы:\n" + "\n".join(problems)
        tg("sendMessage", {"chat_id": admin, "text": info[:4000], "disable_web_page_preview": True})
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
    if env("PHOTO_MODE", DEFAULT_PHOTO_MODE) != "off":
        try:
            have, none, seen = [], [], set()
            for ua, en, _ in SPECIES:
                if WIKI_TITLES[en] in seen: continue
                seen.add(WIKI_TITLES[en]); pool, _ = all_photos(en)
                if pool: have.append(f"{ua} ({sum(c['src'] == 'wiki' for c in pool)}+{sum(c['src'] == 'inat' for c in pool)})")
                else: none.append(ua)
            line(True, f"Фото без подписи (Wikimedia + iNaturalist) есть у {len(have)} из {len(seen)} видов рыб: " + (", ".join(have) or "—"))
            if none: say("   Нет фото без подписи (для них будет пейзаж): " + ", ".join(none))
        except Exception as e: line(False, f"источники фото недоступны: {e}")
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
