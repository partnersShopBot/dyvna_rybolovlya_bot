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
import argparse, base64, csv, datetime as dt, hashlib, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request, uuid, zlib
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
    ("лящ", "bream", r"лящ\w*"), ("плотва", "roach", r"плотв\w*|плотиц\w*|плітк\w*|плітц\w*"), ("карась", "crucian carp", r"карас\w*"),
    ("райдужна форель", "rainbow trout", r"райдужн\w*\s+форел\w*"), ("струмкова форель", "brown trout", r"(?:струмков\w*|озерн\w*)\s+форел\w*|кумж\w*"),
    ("форель", "trout", r"форел\w*"), ("лосось", "salmon", r"лосос\w*"), ("харіус", "grayling", r"харіус\w*"),
    ("налим", "burbot", r"налим\w*|минь|мин(?:я|ю|ем)"), ("лин", "tench", r"лин(?:а|у|ом|ів|и|ам|ами|ові)?"),
    ("жерех", "asp", r"жерех\w*"), ("голавль", "chub", r"голавл\w*|головень|головн(?:я|ю|ем|ів|ям|ями)"), ("йорж", "ruffe", r"йорж\w*"),
    ("вугор", "eel", r"вугор\w*|вугр\w*"), ("осетер", "sturgeon", r"осетр\w*|осетер\w*"), ("верховодка", "bleak", r"уклей\w*|уклій\w*|верховодк\w*"),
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
    "bream": ("a deep flat body about two and a half times as long as it is deep, a humped back rising behind a small head, a small dark eye, a short blunt snout with a small downturned mouth, a dark olive-brown back and dull golden-bronze sides with small neat scales, one short pointed triangular dorsal fin just behind the middle of the back, a very long anal fin, a deeply forked tail and dark grey-brown fins", r"humped back|bronze"),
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
    "bream": "freshwater bronze bream", "white bream": "freshwater silver bream", "blue bream": "freshwater blue bream",   # просто «bream» — это и морской лещ (дорада)
    "roach": "roach fish", "asp": "asp fish", "ide": "ide fish",   # иначе это ещё и таракан, змея и просто непонятное слово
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

# ───────────── главное в картинке: то, о чём пост ─────────────
# Рисующая модель слушает начало промпта, поэтому предмет поста (лёд, поводок, катушка, жабры, гроза…) ставится ПЕРВОЙ фразой.
# Тема берётся из первого предложения поста (это его заголовок), и только если там её нет — из остального текста.
# Виды: env — место и погода; thing — предмет крупным планом (рыба не рисуется, если её нет в заголовке);
#       part — часть тела рыбы; act — что рыба делает. {fish} заменяется на рыбу из поста.
TOPICS = (
    # лёд и зима
    ("ice_hole", "env", r"\bлун(?:к\w*|ок)\b|\bополон\w*|\bрятувал(?:к\w*|ок)\b|\bльодобур\w*|\bпешн\w*", "A round hole drilled through thick white ice on a frozen lake, dark water inside the hole, ice shavings around it", "ice hole"),
    ("ice", "env", r"(?<!як по )(?<!шматочок )(?<!кристали )(?<!кристалів )(?<!кристалами )(?<!для )(?:\bлід\b|\bльод(?!овик|обур)\w*|\bкриг\w*|підльод\w*|підлідн\w*|льодостав\w*|першолід\w*|\bшуг[аиоу]\b)", "Underwater view looking up at a thick solid sheet of white winter ice covering the entire water surface, dim cold light through the ice, dark winter water", "ice"),
    ("snow", "env", r"(?<![\"«])\bсніг(?:у|ом|и|ів)?\b(?![\"»])|снігопад\w*|сніготанен\w*|заметіл\w*|хуртовин\w*", "Winter lake shore covered with white snow, snowflakes falling over dark water", "snow"),
    ("frost", "env", r"\bмороз\w*|заморозк\w*|паморозь|\bіне[йю]\w*", "Frosty winter morning, white hoarfrost on reeds at the edge of cold water", "frost"),
    # погода
    ("storm", "env", r"\bгроз(?:а|и|у|ою|і|ов\w+)\b|(?<!-)\bблискавк\w*|\bблискавок\b|\bгрому\b|\bгрім\b", "Dark thunderstorm sky with a bright lightning bolt over a lake", "lightning"),
    ("fog", "env", r"\bтуман\w*", "Thick white fog lying over the water of a lake at dawn", "fog"),
    ("rain", "env", r"\bдощ(?!ов\w+ черв)(?!овик)\w*|\bзлив(?:а|и|у|ою|і)\b|\bград(?:у|ом)?\b", "Heavy rain, many raindrops splashing on the water surface under a grey sky", "rain"),
    ("rainbow_oil", "env", r"нафт\w*|забруднен\w*|пестицид\w*|добрив\w*", "Polluted river water with a dirty film and foam on the surface near the bank", "polluted water"),
    ("flood", "env", r"\bповін\w*|паводк\w*|паводок\w*|\bрозлив\w*", "Spring flood, high muddy river water covering meadow grass and bushes", "flood water"),
    ("wind", "env", r"\bвіт(?:ер|р(?:у|ом|і|и|ів|ами|ах))\b|\bвітр(?:ян|ов)\w*|\bшторм\w*|\bштормов\w*|\bбриз\w*|\bсейш\w*", "Strong wind on a lake, choppy waves with white crests rolling to the shore, bent reeds", "waves"),
    ("eclipse", "env", r"\bзатемненн\w+ сонця|\bсонячн\w+ затемненн\w*", "Solar eclipse over a dark lake, black sun disk with a bright ring reflected in the water", "solar eclipse"),
    ("whiskers", "part", r"\bвус(?:а|и|ів|ами|ах|ик\w*)\b", "Close side view of the head of a {fish}, barbels near its mouth touching the bottom", "barbels"),
    ("calm", "env", r"\bштил\w*|безвітр\w*|поверхнев\w+ (?:плівк\w*|натяг\w*)", "Perfectly calm mirror-like water surface of a lake, close-up at water level", "calm mirror surface"),
    ("cloud", "env", r"\bхмар(?!к[аиоу] прикорм)(?!у прикорм)\w*|похмур\w*", "Heavy grey clouds over a dark quiet lake", "clouds"),
    ("moon", "env", r"\bмісячн\w+ (?:світл\w*|освітл\w*|фаз\w*|ноч\w*|ніч|цикл\w*|календар\w*)|\bповн\w+ місяц\w*|\bфаз\w+ місяц\w*|повнолун\w*|\bмолодик\w*|гравітац\w+ місяц\w*", "Night lake under a big bright full moon, moonlight path on the water", "full moon"),
    ("night", "env", r"\bвночі\b|\bніч\b|\bночі\b|\bночами\b|\bнічн\w+|опівноч\w*|\bсутінк\w*|\bсутінк(?:ах|ів)\b", "Night at the lake, deep darkness, faint moonlight on black water", "night darkness"),
    ("dawn", "env", r"\bсвітан\w*|\bсвітанок\w*|\bсхід сонця|\bзорі\b|\bзаход\w* сонця|\bзахід сонця", "Orange dawn sky over a calm lake, low sun reflected in the water", "dawn light"),
    ("heat", "env", r"\bспек(?:а|и|у|ою|і)\b|\bспекотн\w+", "Blazing midday summer sun over warm shallow lake water, strong glare", "blazing sun"),
    ("pressure", "env", r"атмосферн\w+ (?:тиск\w*|фронт\w*)|\bбарометр\w*|\bбаричн\w*|падінн\w+ тиску|тиск падає", "Close-up of a round brass barometer on a wooden pier, dark weather front over the lake behind it", "barometer"),
    ("autumn", "env", r"\bосін(?:ь|н\w+)\b|\bвосени\b|опал\w+ лист\w*|листопад\w*|гнитт\w+ лист\w*", "Autumn river, yellow fallen leaves floating on dark cool water", "autumn leaves"),
    ("spring", "env", r"\bвесн(?:а|и|у|ою|ян\w+)\b|\bнавесні\b", "Early spring river bank, fresh green buds on willow branches above clear cold water", "spring"),
    # водоём
    ("weeds", "env", r"\bводорост\w*|\bряск\w*|\bлататт\w*|\bзарост(?:і|ей|ях|ям|ями)\b|\bрдест\w*|\bкушир\w*|\bелоде\w*|макрофіт\w*|\bводн\w+ рослин\w*|підводн\w+ рослин\w*|рослинн\w*|\bглечик\w+ жовт\w*", "Dense green underwater water plants filling the picture, sunlight between the leaves", "water plants"),
    ("reeds", "env", r"\bочерет\w*|\bкомиш\w*|\bрогіз|\bрогоз\w*|\bосок\w*", "Tall green reeds standing in shallow lake water", "reeds"),
    ("bloom", "env", r"цвітінн\w+ (?:води|водой\w*)|\bцвіл\w+ вод\w*|\bцвіте\b|фітопланктон\w*|ціанобактер\w*", "Green blooming lake water full of tiny algae, thick green surface", "green blooming water"),
    ("snag", "env", r"\bкоряг\w*|\bкоряж\w*|\bзатоплен\w+ (?:дерев\w*|кущ\w*|ліс\w*|пн\w*|колод\w*)|\bтопляк\w*|\bпн[іиь]\w*\b|бобр\w*", "Sunken tree trunks and tangled branches on a river bottom, underwater view", "sunken trees"),
    ("rocks", "env", r"\bкамін(?:ь|н\w*)|\bкамен\w*|\bвалун\w*|\bгальк\w*|\bгравій\w*|\bкам'ян\w*|\bбров[ок]\w*", "Large boulders and gravel on a river bottom, underwater view", "boulders"),
    ("mud", "env", r"\bмул(?:у|ом|і|ист\w*)?\b|\bнамул\w*|\bзамул\w*|сірковод\w*|\bметан\w*|\bторф\w*|донн\w+ відклад\w*", "Soft dark mud on a lake bottom with small gas bubbles rising, underwater view", "dark mud"),
    ("sand", "env", r"\bпіс(?:ок|ку|ком|ку)\b|\bпіщан\w*|\bкос[аиу] річк\w*", "Rippled clean sand on a river bottom, underwater view", "sand"),
    ("clay", "env", r"\bглин(?:а|и|у|ою|ян\w+|ист\w+)\b|обвал\w* берег\w*", "Steep clay river bank crumbling into the water", "clay bank"),
    ("turbid", "env", r"\bкаламут\w*|\bмутн\w*|завис\w+ част\w*|\bзавис(?:ь|і)\b", "Muddy brown turbid water with floating particles, underwater view, low visibility", "muddy water"),
    ("clear", "env", r"\bпрозор\w+ вод\w*|прозор\w+ води|\bпрозорість вод\w*|\bпрозорост\w+ вод\w*", "Crystal clear underwater view of a lake, sun rays going down to the bottom", "clear water"),
    ("whirl", "env", r"\bвир(?:и|у|ів|ом)?\b|\bводоверт\w*|\bзворотн\w+ теч\w*|\bтурбулент\w*|\bзавихр\w*|\bвихор\w*|\bвихр\w*|\bвихров\w*", "Swirling whirlpool and eddies on the surface of a river", "whirlpool"),
    ("rapids", "env", r"\bперекат\w*|\bпоріг\b|\bпорог(?:и|ів|ах|ами)\b|\bводоспад\w*|\bдамб\w*|\bгребл\w*|\bшлюз\w*|\bгес\b|\bаерац\w*", "Fast white water rushing over stones, foam and splashes", "white water"),
    ("current", "env", r"\bтеч(?:ія|ії|ію|ією|ій)\b|\bрічков\w+ пот\w*|\bструм(?:ен|ін)\w*|\bпоток\w* вод\w*|\bрусл\w*|\bрічк\w*|\bрік\b|\bрічок\b", "Strong current of a wide river, flowing water with stream lines on the surface", "flowing river"),
    ("spring_water", "env", r"\bджерел(?:о|а|ьн\w+|ах|ами)?\b(?! (?:білк|енерг|вуглев|живлен|світл|струм|звук|запах|аміно|протеїн|корму|їжі|інформ|поживн))", "Underground spring on a lake bottom, clear cold water lifting grains of sand, underwater view", "spring"),
    ("thermo", "env", r"\bтермоклін\w*|\bстратифікац\w*|\bгіполімн\w*|\bепілімн\w*|\bметалімн\w*|\bтемператур\w+ (?:шар\w*|стриб\w*|бар'єр\w*)", "Underwater view of a lake with two distinct layers: warm light green water above, dark cold blue water below", "two water layers"),
    ("deep", "env", r"\bям(?:а|и|у|ою|і|ах|ами)?\b|\bглибок\w+ (?:зон\w*|вод\w*|місц\w*|кар'єр\w*)|\bглибин\w*|\bзвал\w*|\bкар'єр\w*|\bкаскад\w*|\bпрірв\w*|гідростатич\w*", "Underwater slope falling into a deep dark pit, light fading into black depth", "deep pit"),
    ("shallow", "env", r"\bмілин\w*|\bмілковод\w*|\bмілк\w+ (?:зон\w*|вод\w*)", "Sunlit shallow water over a sandy bottom near the shore, underwater view", "shallow water"),
    ("bubbles", "env", r"\bбульбашк\w*|\bкисн(?:ю|ем|ев\w+|і)\b|\bкисень\b|\bозон\w*|\bгазообмін\w*|\bкавітац\w*", "Many small bright air bubbles rising through clear water, underwater view", "air bubbles"),
    ("light", "env", r"\bсонячн\w+ (?:світл\w*|пром\w*|день|дні|дн\w*)|\bпромен(?:і|ів|ями|ях)\b|\bпромін\w*|\bультрафіолет\w*|\bуф-\w*|\bспектр\w*|\bпоглинанн\w+ світл\w*|\bзаломл\w*|\bрефракц\w*|\bснелл\w*|\bсвітл(?:о|а|ом|ов\w+)\b", "Underwater view looking up at the surface, bright sun rays breaking through the water", "sun rays"),
    ("shade", "env", r"\bтін(?:ь|і|ей|ях|ями|ню)\b", "Dark shadow of a fallen tree on sunlit shallow water", "shadow"),
    ("bridge", "env", r"\bмост(?:и|у|ом|ів|ах|ов\w+)\b|\bміст\b|\bпал(?:і|ь|ями)\b|\bпірс\w*", "Concrete bridge pillars standing in river water", "bridge pillars"),
    ("plankton", "env", r"\b(?:зоо)?планктон\w*|\bдафні\w*|\bциклоп\w*|\bрачк\w*", "Cloud of tiny zooplankton crustaceans in green water, macro underwater photo", "plankton"),
    # еда рыбы и насадки
    ("bloodworm", "thing", r"\bмотил\w*|\bхірономід\w*", "Macro photo of a heap of bright red bloodworm larvae on a wet hand-sized dish", "red bloodworms"),
    ("maggot", "thing", r"\bопариш\w*", "Macro photo of white maggots in a small bait box", "maggots"),
    ("worm", "thing", r"\bчерв['’]?як\w*|\bвиповз(?:ок|к\w*)|\bгно[йю]\w* черв\w*", "Macro photo of an earthworm on dark wet soil", "earthworm"),
    ("mollusc", "thing", r"\bмушл\w*|\bмолюск\w*|\bперлівниц\w*|\bбеззубк\w*|\bдрейсен\w*|\bравлик\w*", "Freshwater mussels and snails on a lake bottom, close-up", "mussels"),
    ("crayfish", "thing", r"\bрак(?:и|а|ів|ами|ом)?\b|\bракоподібн\w*|\bлиняння рак\w*", "Freshwater crayfish with claws on a stony bottom, close-up", "crayfish"),
    ("frog", "thing", r"\bжаб\w*", "Green frog among lily pads at the water surface, close-up", "frog"),
    ("insect", "thing", r"\bкомах\w*|\bметелик\w*|\bодноден\w*|\bбабк\w*|\bхрущ\w*|\bковалик\w*|\bкапустянк\w*|\bкомар\w*|\bличинк\w*|\bручейник\w*|\bволохокрил\w*|\bмух\w*|\bмуш\w*", "Mayfly sitting on the water surface, macro photo with ripples", "mayfly"),
    ("corn", "thing", r"\bкукурудз\w*", "Close-up of yellow sweet corn kernels on a fishing hook", "corn kernels"),
    ("boilie", "thing", r"\bбойл\w*|\bпоп-?ап\w*|\bдамбел\w*|\bпелетс\w*|\bпелет\w*", "Close-up of round brown carp boilies and pellets in a wooden bowl", "boilies"),
    ("grain", "thing", r"\bгорох\w*|\bперлов\w*|\bпшениц\w*|\bконопл\w*|\bячм\w*|\bзерн\w*|\bнут\b|\bтигров\w+ горіх\w*|\bпшон\w*|\bбоби\b|\bмакух\w*|\bжмих\w*", "Close-up of boiled wheat, peas and hemp seeds for fishing bait in a wooden bowl", "grain bait"),
    ("dough", "thing", r"\bтіст(?:о|а|ом)\b|\bхліб\w*|\bманк\w*|\bмамалиг\w*|\bсухар\w*|\bпаніров\w*|\bборошн\w*", "Close-up of soft dough bait and bread crumbs on a wooden board", "dough bait"),
    ("salt", "thing", r"\bсіль\b|\bсолі\b(?! (?:у|в) тіл)|\bсіллю\b|\bсолон\w*", "Close-up of coarse white salt crystals next to a bowl of fishing groundbait on a wooden table", "salt"),
    ("spice", "thing", r"\bчасник\w*|\bспеці[яїйю]\w*|\bаніс\w*|\bкоріандр\w*|\bкмин\w*|\bкориц\w*|\bперц\w*|\bперець\b|\bкапсаїцин\w*|\bкуркум\w*|\bваніл\w*|\bгвоздик\w*|\bкава у прикорм\w*", "Close-up of garlic, spices and seeds beside a bowl of fishing groundbait on a wooden table", "spices"),
    ("oil", "thing", r"\bолі(?:я|ї|ю|єю|й|ями)\b|\bжир(?:и|ів|у|ами|ов\w+)\b(?! плав| риб| відкл| запас)|\bліпід\w*", "Close-up of golden oil pouring from a glass bottle into fishing groundbait", "golden oil"),
    ("sweet", "thing", r"\bмеляс\w*|\bпаток\w*|\bцук(?:ор|р\w+)\b|\bглюкоз\w*|\bфруктоз\w*|\bмед(?:у|ом)?\b|\bсироп\w*|\bпідсолоджув\w*", "Close-up of dark thick molasses syrup pouring into fishing groundbait", "syrup"),
    ("dye", "thing", r"\bбарвник\w*|\bфлуоресцент\w*|\bфлюоресцент\w*|\bколір (?:бойл\w*|насадк\w*|прикорм\w*)", "Close-up of bright red, yellow and pink carp baits in small jars", "bright coloured baits"),
    ("protein", "thing", r"\bрибн\w+ борошн\w*|\bпротеїн\w*|\bбілк(?:а|и|у|ом|ів|ов\w+)\b|\bказеїн\w*|\bкров['’]ян\w+ борошн\w*", "Close-up of brown fish meal powder and fresh dough for carp boilies on a wooden table", "fish meal powder"),
    ("aroma", "thing", r"\bароматиз\w*|\bаромат\w*|\bатрактант\w*|\bатрактив\w*|\bамінокисл\w*|\bбетаїн\w*|\bефірн\w+|(?<!молочної )(?<!молочною )(?<!молочна )\bкислот(?!н)\w*|\bфермент\w*|\bензим\w*|\bпідсилювач\w* смак\w*|\bекстракт\w*|\bгліцерин\w*|\bглутамат\w*|\bгутамат\w*|\bприлип(?:к\w*|ок)\b|\bліквід\w*|\bдип(?:и|у|ів|ами)?\b", "Small glass bottles of liquid fishing bait flavour beside a bowl of bait balls on a wooden table, close-up", "bait flavour bottles"),
    ("groundbait", "thing", r"\bприкорм\w*|\bпідгодов\w*|\bпідгодівл\w*|\bпринад\w*|\bкормов\w+ пляма|\bпва\b|\bpva\b", "Bucket of moist crumbly groundbait with pressed bait balls on a river bank, close-up", "groundbait"),
    ("livebait", "thing", r"\bжив(?:ець|ц\w+)\b|\bкружк\w*|\bжерлиц\w*", "Small live bait fish in a clear water bucket, close-up", "bait fish"),
    # снасти
    ("leader", "thing", r"\bповід(?:ець|к\w*|ц\w*|ков\w*)|\bповодо?к\w*|\bшок-?лідер\w*|\bлідер(?:а|и|ів|ом)?\b|\bлідкор\w*|\bструн(?:а|и|і|у|ою|ний|ні|них)\b", "Extreme close-up of a thin steel wire fishing leader with a swivel and a snap", "wire leader"),
    ("fluoro", "thing", r"\bфлюорокарбон\w*|\bфторокарбон\w*", "Extreme close-up of a spool of transparent fluorocarbon fishing line", "transparent line"),
    ("knot", "thing", r"\bвуз(?:ол|л\w*)\b", "Extreme macro photo of a tight fishing knot tied on a line at a metal ring", "knot"),
    ("line", "thing", r"\bволосін\w*|\bжилк\w*|\bмонофіл\w*|\bнейлон\w*|\bліск\w*", "Extreme close-up of a spool of clear monofilament fishing line", "fishing line"),
    ("braid", "thing", r"\bшнур\w*|\bплетін\w*|\bплетен\w*|\bполіетилен\w*|\bpe\b|\bdyneema\b", "Extreme close-up of green braided fishing line on a reel spool", "braided line"),
    ("hook", "thing", r"\bгач(?:ок|к\w*)|\bтрійник\w*|\bжал(?:о|а|ом)\b|\bборідк\w*|\bофсет\w*|\bдвійник\w*|\bцівк\w*", "Extreme macro photo of a sharp steel fishing hook", "fishing hook"),
    ("sinker", "thing", r"\bвантаж\w*|\bгрузил\w*|\bсвинц\w*|\bсвинец\w*|\bвольфрам\w*|\bчебурашк\w*|\bогрузк\w*", "Close-up of metal fishing sinkers of different shapes on dark wood", "sinkers"),
    ("feederbasket", "thing", r"\bфідерн\w+ годівниц\w*|\bгодівниц\w*|\bкормуш(?:к\w*|ок)\b|\bметод-?фідер\w*|\bметод\b", "Close-up of a wire feeder basket filled with groundbait, hanging on a line", "feeder basket"),
    ("rig", "thing", r"\bмонтаж\w*|\bоснастк\w*|\bоснащенн\w*|\bриг(?:у|и|ом|ів)?\b|\brig\b|\bкарабін\w*|\bвертлюг\w*|\bвертлюж\w*|\bзастібк\w*|\bстопор\w*|\bдроп-?шот\w*|\bкаролін\w*|\bтехас\w*", "Close-up of a neat fishing rig on a wooden board: hook, line, swivel and sinker", "fishing rig"),
    ("float", "thing", r"\bпоплав(?:ок|ц\w*|к\w*|ков\w*)|\bваглер\w*|\bантен(?:а|и|у|ою)\b", "Close-up of a red-tipped fishing float standing in calm water with ripples", "fishing float"),
    ("spoon", "thing", r"\bблеш\w*|\bвертуш(?:к\w*|ок)\b|\bблешень\b|\bколивал(?:к\w*|ок)\b|\bколебалк\w*|\bпелюстк\w*|\bкастмайстер\w*|\bпількер\w*", "Shiny metal spoon lure moving through clear water, close-up underwater photo", "spoon lure"),
    ("spinnerbait", "thing", r"\bспіннербейт\w*|\bбаззбейт\w*|\bбазбейт\w*|\bчаттербейт\w*", "Spinnerbait lure with shiny blades and a silicone skirt in clear water, close-up", "spinnerbait"),
    ("topwater", "thing", r"\bпоппер\w*|\bпопер\w*|\bволкер\w*|\bстікбейт\w*|\bповерхнев\w+ (?:приман\w*|воблер\w*)|walking the dog", "Topwater popper lure splashing on the water surface, close-up", "popper lure"),
    ("wobbler", "thing", r"\bвоблер\w*|\bкренк\w*|\bмінноу\w*|\bджерк\w*|\bсвімбейт\w*|\bглайдер\w*|\bраттлін\w*|\bвіб(?:и|а|ів|ами)\b|\bтвіч\w*", "Painted minnow crankbait lure swimming in clear water, close-up underwater photo", "crankbait lure"),
    ("balancer", "thing", r"\bбалансир\w*", "Ice-fishing balancer jig lure shaped like a small fish hanging on a line in dark water, close-up", "balancer lure"),
    ("tungstenjig", "thing", r"\bмормишк\w*", "Tiny shiny tungsten ice-fishing jig with a small hook on a fingertip, macro photo", "tiny jig"),
    ("softlure", "thing", r"\bсилікон(?!ов\w+ (?:мастил|змаз|стопор))\w*|\bмандул\w*|\bтвістер\w*|\bвіброхв\w*|\bджиг\w*|\bслаг\w*|\bпоролон\w*|\bедибл\w*|\bїстівн\w+ гум\w*", "Soft plastic paddle-tail lure on a jig head, close-up", "soft lure"),
    ("fly", "thing", r"\bнахлист\w*|\bстример\w*|\bштучн\w+ мух\w*", "Close-up of a hand-tied artificial fishing fly", "artificial fly"),
    ("lure", "thing", r"\bприман\w*|\bпровод(?:к\w*|ок)\b", "Fishing lure moving through clear green water, close-up underwater photo", "fishing lure"),
    ("drag", "thing", r"\bфрикці\w*|\bгальм\w*", "Extreme close-up of the front drag knob and spool of a metal fishing reel", "reel drag knob"),
    ("reel", "thing", r"\bкотуш\w*|\bнескінченн\w+ гвинт\w*|\bшпул\w*|\bпідшипник\w*|\bмультиплік\w*|\bбайтран+ер\w*|\bбейтран+ер\w*|\bпередавальн\w+ числ\w*|\bротор\w*|\bмастил\w*|\bлісоуклад\w*|\bредуктор\w*|\bшестерн\w*|\bшестерен\w*|\bролик\w*", "Close-up of a shiny spinning fishing reel, metal details in sharp focus", "fishing reel"),
    ("guides", "thing", r"\bкілець\w*|\bкільц\w*|\bтюльпан\w*|\bpitch\b|\btorzite\b", "Extreme close-up of ceramic guide rings on a fishing rod with a line passing through", "rod guide rings"),
    ("rod", "thing", r"\bвуди?л\w*|\bвудк\w*|\bспінінг\w*|\bбланк\w*|\bкарбон(?:у|ом|і)?\b|\bвуглецев\w+ волок\w*|\bграфіт\w*|\bфідер\w*|\bквівертип\w*|\bвершинк\w*|\bкастинг\w*|\bматчев\w*|\bбольон\w*|\bмахов\w*|\bкомел\w*|\bкомл\w*|\bмодул\w+ пруж\w*|\bстрій\b|\bручк\w+ вуд\w*|\bпробк\w*", "Fishing rod bending over a wooden pier by the water, close-up of the carbon rod blank", "fishing rod"),
    ("bite_alarm", "thing", r"\bсигналізатор\w*|\bсвінгер\w*|\bрод-?под\w*|\bбубонц\w*|\bдзвіноч\w*", "Electronic bite alarm with a glowing light under a carp rod on a rod pod, close-up", "bite alarm"),
    ("net", "thing", r"\bпідсак\w*|\bпідсач\w*|\bсадок\b|\bсадк(?:у|а|ом|ів|и)\b|\bкукан\w*|\bліпгрип\w*|\bкарпов\w+ мат\w*", "Wet landing net lying on green grass by the water, close-up", "landing net"),
    ("sonar", "thing", r"\bехолот\w*|\bсонар\w*|\bдатчик\w*|\bтрансд\w*|\bп'єзо\w*|\bsidescan\w*|\bdownscan\w*|\bstructure\w*|\blivescope\w*|\bchirp\b|\bgps\w*|\bcht\b|\bкартплот\w*|\bгідролокат\w*|\bультразвук\w*|\bскануван\w*(?! сом)|\bкгц\b|\bекран\w* (?:ехолот\w*|сонар\w*|картплот\w*|структур\w*)|\bactive\b|\bactivetarget\b|\bgenesis\b|\bпікс\w*|\bнавігац\w*|\bвейпоінт\w*|\bкарт(?:а|и|у|ою|ограф\w*)? глибин\w*", "Fish finder screen glowing on a boat console, colourful sonar picture of the bottom, lake behind", "fish finder screen"),
    ("glasses", "thing", r"\bполяриз\w*|\bполяро\w*|\bокуляр\w*|\bлінз\w*|\bбінокл\w*", "Polarized fishing sunglasses held above the water, clear view of the bottom through the lens", "polarized glasses"),
    ("camera", "thing", r"\bкамер(?:а|и|у|ою)\b(?! зр)", "Small underwater fishing camera with lights in dark green water, close-up", "underwater camera"),
    ("lamp", "thing", r"\bліхтар\w*", "Glowing headlamp on a wooden pier at night beside a lake", "headlamp"),
    ("battery", "thing", r"\bакумулятор\w*|\bбатаре\w*|\bзапобіжник\w*|\bпроводк[аиу] живленн\w*|\bелектрожив\w*|\bлітієв\w*", "Marine battery with cables inside a fishing boat, close-up", "boat battery"),
    ("boat", "thing", r"\bчов(?:ен|н\w*)\b|\bкатер\w*|\bмотор\w*|\bякір\w*|\bякор\w*|\bгвинт\w*|\bкорпус\w+ човн\w*|\bвесл\w*|\bтролінг\w*|\bсплав(?:ом|у)\b", "Small fishing boat on a calm river, side view", "fishing boat"),
    ("clothes", "thing", r"\bодяг\w*|\bgore-?tex\b|\bтермобіл\w*|\bкуртк\w*|\bчоб(?:оти|іт)\w*|\bчобіт\w*|\bвейдерс\w*|\bзаброд\w*|\bмембран\w+ (?:одяг\w*|ткан\w*|кост\w*)|\bшкарпет\w*|\bрукавич\w*|\bкостюм\w*|\bфліс\w*|\bнеопрен\w*|\bкапелюх\w*|\bкепк\w*", "Fishing jacket and rubber boots drying on a wooden fence by a lake", "fishing clothes"),
    ("knife", "thing", r"\bнож(?:а|ем|ів)\b(?! льодо)|\bфілейн\w*|\bфіле\b|\bфілетув\w*", "Fishing knife on a wooden board by the water, close-up", "knife"),
    ("soup", "thing", r"\bюшк\w*|\bвух[аи]\b|\bказан\w*|\bвогнищ\w*|\bбагатт\w*|\bкотелок\w*|\bкопчен\w*|\bкоптил\w*|\bсмажен\w*|\bкухн\w*|\bм'ясо рибу?\b", "Pot of fish soup steaming over a campfire on a river bank", "campfire pot"),
    ("tea", "thing", r"\bтермос(?:а|у|ом|и|ів|і)?\b|\bча(?:й|ю|єм)\b|\bкав(?:а|и|у|ою)\b(?! з молоком)", "Steaming cup of tea from a thermos on a wooden pier at dawn", "steaming cup"),
    ("tent", "thing", r"\bнамет\w*|\bспальн\w*|\bкарпов\w+ ліжк\w*|\bрозкладачк\w*|\bкріс(?:ло|ла|лі)\b|\bстільч\w*", "Green fishing tent and a folding chair on a lake shore", "fishing tent"),
    ("box", "thing", r"\bящик\w*|\bкоробк\w*|\bкоробоч\w*|\bрюкзак\w*|\bбагажник\w*|\bорганайзер\w*", "Open tackle box full of lures and hooks, close-up", "tackle box"),
    ("magnet", "thing", r"\bмагнітн\w+ (?:пол\w*|бур\w*)|\bмагніторец\w*|\bгеомагніт\w*", "Compass on a wet wooden pier above dark lake water, green aurora light in the sky", "compass"),
    ("electro", "act", r"\bелектро(?!жив|двиг|мотор)\w*|\bелектрич\w+ (?:пол\w*|імпульс\w*|розряд\w*|сигнал\w*)|\bампул\w*|\bлоренц\w*", "Side view of a whole {fish} in dark water, faint glowing electric field lines around its head", "glowing field"),
    # рыба: части тела
    ("lateral", "part", r"\bбічн\w+ ліні\w*|\bбокова ліні\w*|\bневромаст\w*|\bнейромаст\w*", "Side view of a whole {fish}, the lateral line along the middle of its flank clearly visible", "lateral line"),
    ("eye", "part", r"\bок(?:о|а|ом)\b|\bочі\b|\bоч(?:ей|има|ах)\b|\bзір\b|\bзор(?:у|ов\w+|ом)\b|\bзіниц\w*|\bсітківк\w*|\bтапетум\w*|\bкришталик\w*|\bколбоч\w*|\bпаличк\w*|\bбачить\b|\bбачать\b|\bкольоросприй\w*|\bкольоров\w+ зір", "Close side view of the head of a {fish}, its eye in very sharp focus", "eye"),
    ("gills", "part", r"\bзябр\w*|\bзябер\w*|\bдиханн\w*|\bдихає\b|\bдихати\b", "Close side view of the head of a {fish}, gill cover slightly open, red gills visible", "gills"),
    ("nose", "part", r"\bнюх\w*|\bніздр\w*|\bзапах\w*|\bнюхов\w*|\bферомон\w*|\bхеморецеп\w*|\bсмаков\w*|\bрецептор\w*|\bсмак(?:у|ом)?\b", "Close side view of the head of a {fish} near the bottom, nostrils in sharp focus", "nostrils"),
    ("mouth", "part", r"\bпащ\w*|\bщелеп\w*|\bзуб(?:и|ів|ами|ах)?\b|\bглотков\w*|\bрот(?:а|у|ом|ова|ов\w+)?\b|\bгуб(?:и|ами|и)\b|\bязик\w*", "Close side view of the head of a {fish} with its mouth open", "open mouth"),
    ("scales", "part", r"\bлуск\w*|\bшкір\w*|\bслиз\w*|\bзабарвл\w*|\bпігмент\w*|\bмеланоф\w*|\bхроматоф\w*|\bкамуфляж\w*|\bепідерм\w*|\bгуанін\w*", "Side view of a whole {fish}, scales and skin pattern in very sharp detail", "scales"),
    ("fins", "part", r"\bплавц\w*|\bплавець\b|\bхвіст\b|\bхвост\w*", "Side view of a whole {fish} with all fins spread wide", "spread fins"),
    ("ears", "part", r"\bслух\w*|\bотоліт\w*|\bчу(?:є|ють|ти)\b|\bвеберів\w*|\bакустич\w*|\bзвук\w*|\bшум\w*|\bвібрац\w*|\bінфразвук\w*|\bрезонанс\w*|\bгідроакуст\w*|\bкрок(?:и|ів)\b", "Side view of a whole {fish} in dark water, circular sound ripples spreading through the water towards it", "ripples"),
    ("bladder", "part", r"\bплавальн\w+ міхур\w*|\bміхур\w*", "Side view of a whole {fish} hanging motionless in midwater", "fish hanging in midwater"),
    ("spawn", "act", r"\bнерест\w*|\bікр(?:а|и|у|ою|инк\w*|инок)\b|\bікрян\w*|\bмолок(?:и|а)\b(?= )", "Clusters of small round translucent fish eggs stuck to green water plants in shallow water, close-up underwater photo", "fish eggs"),
    ("fry", "act", r"\bмал(?:ьок|ьк\w*|еч\w*)\b", "Shoal of tiny fish fry in sunlit shallow water, underwater photo", "tiny fish fry"),
    ("school", "act", r"\bзгра(?:я|ї|ю|єю|йн\w+|ями|ях)\b|\bкотел\b|\bкот(?:ла|лу|ли|лом)\b", "Several {fish} swimming side by side in green river water, side view, the nearest fish whole and large in the frame, more of the school behind them", "the nearest fish and its school"),
    ("sleep", "act", r"\bсон\b|\bспить\b|\bсплять\b|\bсну\b|\bанабіоз\w*|\bсплячк\w*|\bзаціпен\w*|\bметаболізм\w*|\bзимівл\w*|\bзимувал\w*", "Side view of a whole {fish} resting motionless at the bottom in dim cold water", "resting fish"),
    ("jump", "act", r"\bстриб(?:ає|ати|ають|ок риб\w*|ки риб\w*|нув\w*)\b|\bсвічк\w*|\bвистриб\w*", "A {fish} jumping out of the water with a big splash", "jump and splash"),
    ("fight", "act", r"\bвиважув\w*|\bвиваж\w*|\bсход(?:и|у|ів)\b|\bопір риби|\bтрофе\w*|\bривок\w*|\bривк\w*", "A hooked {fish} fighting at the water surface, splashes, tight fishing line", "splashes and tight line"),
    ("strike", "act", r"\bатак\w*|\bполю\w*|\bзасід\w*|\bкидок\w*|\bкидк\w*|\bхижак\w*|\bздобич\w*|\bкусь\w*|\bпокльовк\w*|\bклювання\b|\bклює\b|\bклю(?:ють|вати)\b|\bпідсік\w*|\bпідсіч\w*", "Side view of a whole {fish} rushing forward to attack, water swirling behind its tail", "attacking fish"),
    ("feed", "act", r"\bжив(?:лення|иться|ляться)\b|\bхарчув\w*|\bхарчов\w*|\bїсть\b|\bїдять\b|\bтравлен\w*|\bперетрав\w*|\bшлун\w*|\bкишк\w*|\bкишеч\w*|\bкорм(?:у|ом|и)?\b|\bбентос\w*|\bвсмокт\w*|\bгодує?\w*\b", "Side view of a whole {fish} feeding on the bottom, head down, small cloud of silt", "feeding fish"),
    ("migrate", "act", r"\bміграц\w*|\bмігру\w*|\bвирій\b", "Side view of a whole {fish} swimming in the strong current of a clear river", "swimming fish"),
    ("angler", "env", r"\bрибал\w*|\bрибол\w*|\bберег(?:а|у|ом|и|ів|ов\w+)?\b|\bвудіння\b|\bдружин\w*|\bкум\b|\bдід\b", "Quiet lake shore at sunrise with a fishing rod on a wooden pier", "fishing rod on the pier"),
    ("cold", "env", r"\bхолодн\w+ вод\w*|\bтемператур\w*|\bпрогрі\w*|\bохолодж\w*|\bтепл\w+ вод\w*", "Glass thermometer dipped into lake water by a wooden pier, close-up", "water thermometer"),
    ("chem", "env", r"\bph\b|\bлужн\w*|\bкислотн\w*|\bжорсткіст\w+ вод\w*|\bрозчинен\w*|\bмінерал\w*|\bкальці\w*|\bфосфор\w*|\bазот\w*|\bнітрат\w*", "Glass jar of lake water held up to the light on a wooden pier, close-up", "jar of water"),
    ("fishany", "act", r"\bриб\w*", "Side view of a whole {fish} in clear green water", "fish"),
    ("water", "env", r"\bвод(?:а|и|у|ою|і|н\w+|ойм\w*|осхов\w*)\b|\bозер\w*|\bстав(?:ок|к\w*|у|и|ів)\b|\bводой\w*|\bлиман\w*", "Wide view of a lake with reeds and a forest on the far shore, natural light", "lake"),
)
# темы, которые ставятся только вручную — в столбце scene файла plan_uk.csv
TOPICS_EXTRA = {
    "auger": ("thing", "Hand ice auger with sharp steel blades standing on a frozen lake, ice shavings around it, close-up", "ice auger"),
    "ice_top": ("env", "Frozen lake surface seen from above, thick clear ice with long white cracks", "cracked ice"),
    "icejam": ("env", "Ice jam on a river: piled broken ice floes blocking the flow between the banks", "ice floes"),
    "spring_ice": ("env", "Melting ice edge on a lake in early spring, dark open water beside thin broken ice", "melting ice edge"),
    "shuga": ("env", "Slush ice drifting on a dark open river in hard frost, steam over the water", "slush ice"),
    "icerod": ("thing", "Short ice-fishing rod with a thin flexible nod tip over a hole in the ice, close-up", "ice-fishing rod"),
    "icetent": ("thing", "Cube-shaped winter fishing tent standing on a snowy frozen lake", "winter tent"),
    "tipup": ("thing", "Ice-fishing tip-up with a small red flag standing over a hole in the ice, close-up", "tip-up with a red flag"),
    "reeds_ice": ("env", "Dry yellow reeds frozen into the ice of a winter lake", "reeds in ice"),
    "citylight": ("env", "City embankment at night, bright street lights reflected in dark river water", "city lights"),
    "foam": ("env", "Long strips of white foam floating on dark lake water", "white foam"),
    "glowstick": ("thing", "Fishing float with a glowing green light stick on black night water, close-up", "glowing green light"),
    "dew": ("env", "Large dew drops on green grass at the edge of a lake, close-up, soft light", "dew drops"),
    "ash": ("env", "Lake shore after a forest fire, burnt black trees, grey ash floating on the water", "ash on the water"),
    "smoke": ("env", "Thick grey smoke haze over a lake, dim red sun", "smoke haze"),
    "bioglow": ("env", "Blue glowing sparks of light in black night water", "glowing water"),
    "beaver": ("env", "Beaver dam of branches and mud across a small forest river", "beaver dam"),
    "sponge": ("env", "Green freshwater sponge growing on a sunken branch, underwater close-up", "green sponge"),
    "peat": ("env", "Forest peat lake with dark brown water like strong tea, mossy shore", "dark brown water"),
    "dust": ("env", "Yellow dust haze over a wide lake, strong wind, dim sun", "dust haze"),
    "claybait": ("thing", "Balls of grey fishing clay mixed with groundbait beside a bucket on a river bank, close-up", "clay balls"),
    "front": ("env", "Place where a brown muddy river meets clear dark blue water, sharp line between the two colours, view from above", "line between muddy and clear water"),
    "dam": ("env", "Concrete hydroelectric dam with powerful white water pouring from its gates", "dam"),
    "undercut": ("env", "Undercut river bank with bare tree roots hanging into the water, underwater view", "hanging tree roots"),
    "halocline": ("env", "Underwater view of a shimmering blurry boundary between two layers of water, clear above and hazy below", "shimmering boundary"),
    "rustwater": ("env", "Rusty orange stream flowing into a clear river", "rusty orange water"),
    "overhang": ("env", "Green tree branches hanging low over quiet river water, deep shade below them", "overhanging branches"),
    "cliff": ("env", "High rocky cliff casting a shadow on a deep river", "rocky cliff"),
    "oxbow": ("env", "Quiet narrow oxbow lake overgrown with water lilies, trees around", "oxbow lake"),
    "propeller": ("thing", "Boat motor propeller spinning underwater in a cloud of bubbles, close-up", "propeller"),
    "mirage": ("env", "Mirage over a wide reservoir, the far shore seems to float above the water", "mirage"),
    "crust": ("thing", "Bread crust floating on the calm surface of a pond, close-up at water level", "bread crust"),
    "foamballs": ("thing", "Small bright foam balls on a fishing hook, macro photo", "foam balls"),
    "fruit": ("thing", "Pineapple slices, strawberries and plums beside round carp baits on a wooden table, close-up", "fruit"),
    "baitboat": ("thing", "Small radio-controlled bait boat on the calm water of a lake", "bait boat"),
    "pva": ("thing", "Small mesh bag filled with bait pellets tied next to a fishing hook, close-up", "mesh bait bag"),
    "ants": ("thing", "Black ants crawling on the grass near a bucket of groundbait, macro photo", "ants"),
    "shockleader": ("thing", "Thick fishing leader joined to a thin braided line with a neat knot, extreme close-up on dark wood", "thick leader and thin line"),
    "hooklength": ("thing", "Small fishing hook tied to a thin transparent leader, coiled on dark wood, close-up", "hook on a thin leader"),
    "flyline": ("thing", "Fly fishing reel with bright orange fly line on river stones, close-up", "orange fly line"),
    "train": ("env", "Freight train crossing an iron bridge over a river, ripples on the water", "train"),
    "ship": ("env", "Big river cargo ship making long waves that roll to the shore", "cargo ship"),
    "foamfish": ("thing", "Yellow foam-rubber fish-shaped lure with a double hook, close-up", "foam lure"),
    "baitcaster": ("thing", "Low-profile baitcasting reel on a fishing rod, extreme close-up of the metal spool", "baitcasting reel"),
    "tenkara": ("thing", "Long thin fishing rod without a reel over a mountain stream", "long thin rod"),
    "splitring": ("thing", "Extreme macro photo of a small steel split ring joining a hook to a lure", "steel split ring"),
    "cat": ("thing", "Grey cat sitting on a lake shore and looking into a fisherman's bucket", "cat"),
    "sunkenboat": ("env", "Old sunken wooden boat on a lake bottom, underwater view", "sunken boat"),
    "kwok": ("thing", "Curved wooden stick hitting the river surface beside a boat, splash, close-up", "wooden stick and splash"),
    "nettle": ("thing", "Fresh green nettle leaves growing at the edge of a river, close-up", "green leaves"),
    "gulls": ("env", "White seagulls diving to the water, splashes on the surface of a wide lake", "seagulls"),
    "flounder": ("thing", "Flounder lying flat on a sandy bottom, both eyes on the upper side of its body, underwater photo", "flat fish"),
    "tuna": ("thing", "Bluefin tuna swimming fast in open blue water, side view of the whole fish", "tuna"),
    "shark": ("thing", "Shark gliding in deep blue water, side view of the whole body", "shark"),
    "snakehead": ("thing", "Snakehead fish with a long dark spotted body at the surface of a weedy pond, side view of the whole fish", "snakehead"),
    "cows": ("env", "Cows standing in shallow river water at a village watering place, summer", "cows"),
    "chair": ("thing", "Empty folding chair on a quiet lake shore beside a fishing rod", "folding chair"),
    "powerplant": ("env", "Power plant chimneys beside a river, steam rising from warm water in cold air", "power plant"),
    "limestone": ("env", "Clear river flowing past white limestone cliffs", "white limestone"),
    "boot": ("thing", "Old wet boot hanging on a fishing hook above the water", "old boot"),
    "branch": ("thing", "Huge wet tree branch hooked on a fishing line at the water surface", "wet branch"),
    "picnic": ("thing", "Smoking barbecue grill and a loudspeaker on a lake shore", "barbecue"),
    "lureintree": ("thing", "Fishing lure hanging tangled on a high tree branch above the water", "lure in a tree"),
}
# здесь рыба рядом выглядела бы нелепо или закрыла бы главное
_NO_FISH = {"pressure", "cold", "chem", "front", "dam", "citylight", "train", "ship", "cows", "powerplant", "gulls", "mirage", "bridge", "magnet"}
# вид над водой: рыбу рисуем в нижней половине кадра и только если о ней сам пост (названа в заголовке)
_ABOVE = {"snow", "frost", "storm", "fog", "rain", "rainbow_oil", "flood", "wind", "eclipse", "calm", "cloud", "moon", "night", "dawn", "heat", "autumn", "spring", "reeds",
          "bloom", "clay", "whirl", "rapids", "current", "angler", "water", "ice_top", "icejam", "spring_ice", "shuga", "reeds_ice", "foam", "dew", "ash", "smoke", "bioglow",
          "beaver", "peat", "dust", "rustwater", "overhang", "cliff", "oxbow", "limestone", "ice_hole", "shade"}
SCENE_OF = {}   # текст поста -> тема из столбца scene (заполняет load_plan); она важнее автоматического определения
_TOPICS = [(k, kind, re.compile(rx, re.I), lead, word) for k, kind, rx, lead, word in TOPICS]
_BY_KEY = {**{t[0]: (t[0], t[1], t[3], t[4]) for t in TOPICS}, **{k: (k,) + v for k, v in TOPICS_EXTRA.items()}}
_WEAK = {"angler", "cold", "chem", "fishany", "water", "lure", "strike", "feed", "light", "current", "ears"}   # общие слова: уступают конкретным
_WEAK_BODY = {"aroma", "salt", "oil", "sweet", "protein", "boat", "knife", "mud", "groundbait", "autumn", "spring", "night", "heat", "wind", "rain", "clothes", "tea", "box"}
_ICE_BODY = re.compile(r"під (?:\w+ )?(?:льодом|кригою)|під лід|з льоду\b|на льоду\b|\bлунк\w*|льодостав\w*", re.I)
_ICE_OUT = re.compile(r"на кілометри під льодом|після танення льоду|(?:^|\W)як по льоду", re.I)

def headline(text):
    """Первое предложение поста: в нём названа тема."""
    t = (text or "").strip(); m = re.match(r"(.{12,}?[.!?:])(?:\s|$)", t, re.S)
    return (m.group(1) if m else t)[:170]

def main_scene(text):
    """(ключ, вид, первая фраза, что должно быть видно, тема из заголовка?) — главное в посте; None, если ничего не нашлось."""
    text = text or ""; h = headline(text)
    if SCENE_OF.get(text) in _BY_KEY: return _BY_KEY[SCENE_OF[text]] + (True,)
    def pick(s, by_count):
        best = None
        for i, (k, kind, rx, lead, word) in enumerate(_TOPICS):
            ms = list(rx.finditer(s))
            if not ms: continue
            weak = k in _WEAK or (by_count and k in _WEAK_BODY); last = k in ("fishany", "water", "angler")
            score = (last, weak, -len(ms) if by_count else 0, ms[0].start(), i)
            if best is None or score < best[0]: best = (score, (k, kind, lead, word))
        return best
    a = pick(h, False)
    if a and not a[0][0]: res, inhead = a, True                 # в заголовке есть конкретная тема
    else:
        b = pick(text, True)
        res, inhead = (b, False) if b else (a, True)
    if not res: return None
    r = res[1]
    if r[0] not in ("ice", "ice_hole") and _ICE_BODY.search(text) and not _ICE_OUT.search(text) and r[1] != "thing":
        t = next(x for x in _TOPICS if x[0] == "ice"); r = (t[0], t[1], t[3], t[4])   # дело происходит подо льдом — без льда картинка неверна
    return r + (inhead,)

def fish_for(text):
    """Рыба для картинки: первая названная в посте; если вид не назван — щука для постов о хищниках, иначе плотва (реальный вид вместо выдуманного)."""
    sp = find_terms(SPECIES, text, 1)
    if sp: return sp, True
    return ([("щука", "northern pike")] if re.search(r"\bхижак|\bхижа\b|\bхижі", text or "", re.I) else [("плотва", "roach")]), False

def compose(text, scene, rubric="", base=None):
    """Промпт для любого поста: 1) главное поста, 2) рыба с проверенными приметами (если она нужна), 3) сцена «сценариста», 4) напоминание о главном."""
    ms = main_scene(text); sp, named = fish_for(text); en = sp[0][1]
    if not ms:
        if named: return enforce_species(scene or f"in clear freshwater, underwater photo, {STYLE}", sp)
        return scene or rubric_prompt(rubric)
    key, kind, lead, word, _ = ms
    short = DRAW_NAME.get(en, en).split(",")[0]; lat = LATIN.get(en); look = LOOK.get(en)
    one = f" The {short} has {look[0]}." if look else ""
    tail = f" Most important: {word} clearly visible in the picture."
    head = find_terms(SPECIES, headline(text), 1)
    if kind == "thing":
        rest = scrub_fish(scene or "")
        m = head and re.search(NLB + "(?:" + next(rx for _, e, rx in SPECIES if e == head[0][1]) + ")", headline(text), re.I)
        rx = next((x[2] for x in TOPICS if x[0] == key), None); t = rx and re.search(rx, headline(text), re.I)
        if m and t and m.start() < t.start(): out = lead + ". " + enforce_species("", head)       # «Короп і кукурудза…»: рыба названа раньше предмета
        else: out = lead + "."
    elif kind == "env":
        fish = named and key not in _NO_FISH and (key not in _ABOVE or bool(head))
        rest = scrub_fish(scene or "", en if fish else None, short); out = lead + "."
        if key in _NO_FISH: base = None
        if fish or base:
            if key in _ABOVE: out = lead + ", in the upper half of the picture. In the lower half, under the water:"
            if not base: out += " " + enforce_species("", sp)
    else:
        rest = scrub_fish(scene or "", en, short)
        out = lead.replace("{fish}", short + (f" ({lat})" if lat else "")) + "."
        if "{fish}" in lead: out += ("" if key == "school" else f" Only one fish in the picture, realistic natural proportions.") + one
    if base: out += " " + base
    return out + (f" Scene: {rest}." if rest and not base else "") + tail

def scrub_fish(p, en=None, short=None):
    """Убирает из сцены названия всех рыб, кроме en, и «стаи рыб»."""
    if not p: return ""
    scene = re.sub(r"\b(?:freshwater\s+)?" + re.escape(en) + r"(?:\s+fish)?\b", short, p, flags=re.I) if en and short and short != en else p
    en = en or ""
    others = {e for _, e, _ in SPECIES if e != en and not (en and (e.lower() in en.lower() or en.lower() in e.lower()))}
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
    return scene

def enforce_species(p, species):
    """На картинке ровно одна рыба — первая из поста. Её название, латинское название и проверенные приметы ставятся В НАЧАЛО промпта
    (рисующая модель сильнее слушает начало), а названия других рыб и «стаи рыб» из сцены вычищаются, чтобы не получался гибрид."""
    if not species: return p
    en = species[0][1]; look = LOOK.get(en); lat = LATIN.get(en)
    dn = DRAW_NAME.get(en, en); short = dn.split(",")[0]
    lead = f"A single {short}" + (f" ({lat})" if lat else "") + (dn[len(short):] if dn != short else "") + ("" if en in NO_GENERIC else ", realistic natural proportions and normal-sized fins") + ", the only fish in the picture, side view of the whole fish."
    if look: lead += f" The {short} has {look[0]}."
    if p.startswith(lead): return p
    scene = scrub_fish(p, en, short)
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

# ───────────── порядок выхода: сезон и юмор по пятницам ─────────────
# Номера постов, которые уместны только в своё время года (просмотрены вручную). Пост может быть в двух сезонах; остальные выходят когда угодно.
SEASONS = {   # (первый день, последний день) в виде месяц*100+день
    "зима": ((1115, 315), """11 17 31 34 47 48 50 51 62 66 67 83 96 99 114 115 121 122 131 132 138 148 156 164 168 191 197 206 207 210 211 213 216 438 600 658 669 674 675 676 685 689 690 699 703 707 723 735 739 742
756 763 781 788 797 799 803 805 818 821 823 825 830 835 854 857 861 870 880 884 895 903 904 917 919 921 925 935 937 946 952 1342 1390 1396 1398 1399 1407 1411 1412 1420 1429 1445 1457 1460 1461 1474
1477 1489 1493 1494 1496 1498 1501 1508 1510 1517 1527 1543 1547 1548 1559 1569 1574 1582 1592 1595 1599 1608 1613 1625 1641 1651 1657 1659 1663 1674 1680 1703 2050 2116 2118 2140 2141 2142 2150 2160
2166 2167 2182 2199 2217 2241 2247 2248 2257 2260 2262 2280 2281 2286 2297 2300 2302 2306 2313 2317 2329 2346 2367 2370 2378 2395 2408 2411 2435"""),
    "весна": ((301, 531), """49 105 114 169 194 334 345 403 408 409 425 432 480 499 565 591 616 696 751 780 828 829 930 933 949 960 1188 1194 1251 1310 1451 1491 1539 1544 1576 1597 1620 1638 1647 1676 1728 1732 1766 1851 1876
1922 1936 1966 1980 2003 2007 2024 2100 2132 2138 2165 2397"""),
    "лето": ((515, 915), """221 257 312 314 318 320 329 377 380 382 384 393 404 413 417 420 439 444 449 457 469 471 483 488 503 513 520 530 534 544 548 553 562 574 580 628 656 734 771 844 878 975 991 1015 1044 1051 1052 1055 1071
1089 1091 1102 1107 1123 1127 1142 1170 1183 1187 1202 1215 1219 1223 1238 1255 1260 1274 1282 1294 1295 1298 1307 1309 1323 1344 1472 1491 1549 1656 1751 1762 1776 1784 1790 1792 1793 1800 1808 1809
1813 1827 1828 1837 1856 1871 1879 1889 1896 1905 1911 1917 1932 1941 1947 1950 1952 1992 2000 2012 2039 2044"""),
    "осень": ((901, 1130), """37 109 232 300 356 390 470 500 527 528 572 596 682 776 825 937 998 1016 1027 1047 1062 1152 1180 1213 1270 1322 1386 1416 1438 1442 1463 1477 1561 1616 1643 1753 1760 1796 1884 1891 1899 1904 1920
2046 2113 2135 2139 2188 2222 2257 2265 2311 2359"""),
}
_SEASON_OF = {}
for _w, _ns in SEASONS.values():
    for _n in _ns.split(): _SEASON_OF.setdefault(int(_n), []).append(_w)

def in_season(n, day):
    """Уместен ли пост №n в этот день."""
    ws = _SEASON_OF.get(n)
    if not ws: return True
    x = day.month * 100 + day.day
    return any(a <= x <= b if a <= b else (x >= a or x <= b) for a, b in ws)

def is_humor(row): return "гумор" in row["rubric"]

def pick_post(plan, st, day):
    """Какой пост выходит в этот день. Возвращает (пост или None, новые next_index/held/used).
    next_index — до какой строки плана дошли; held — номера отложенных до своего сезона (или до пятницы); used — шутки, вышедшие раньше своей очереди."""
    by = {r["n"]: r for r in plan}; i = st.get("next_index", 0)
    held = [n for n in st.get("held", []) if n in by]; used = [n for n in st.get("used", []) if n in by]
    def res(row, i, held, used): return row, {"next_index": i, "held": held, "used": used}
    def from_held(ok):
        n = next((n for n in held if ok(by[n])), None)
        return None if n is None else res(by[n], i, [x for x in held if x != n], used)
    if day.weekday() == 4:                                             # пятница — шутка, пока они есть
        got = from_held(is_humor)
        if got: return got
        row = next((r for r in plan[i:] if is_humor(r) and r["n"] not in used), None)
        if row: return res(row, i, held, used + [row["n"]])
    ready = lambda r: not is_humor(r) and in_season(r["n"], day)
    if day.toordinal() % 3 == 0:                                       # отложенные к сезону — не чаще раза в три дня, чтобы не шли подряд
        got = from_held(ready)
        if got: return got
    j, h, u = i, list(held), list(used)
    while j < len(plan):
        row = plan[j]; j += 1
        if row["n"] in u: u.remove(row["n"]); continue
        if ready(row): return res(row, j, h, u)
        h.append(row["n"])
    held = h; i = j; used = u                                          # план пройден — остались только отложенные
    return from_held(ready) or from_held(lambda r: True) or res(None, i, held, used)

# ───────────── жирный заголовок ─────────────
def bold_title(text, rubric=""):
    """Текст поста в HTML: короткая первая фраза — жирным. Шутки и посты без заголовка остаются как есть."""
    esc = lambda s: html.escape(s, quote=False)
    h = headline(text); rest = text.strip()[len(h):]
    if "гумор" in (rubric or "") or not text.strip().startswith(h) or not rest.strip() or len(h) > 70 or h.count("(") != h.count(")") or h.count("«") != h.count("»") or h.count('"') % 2: return esc(text)
    return f"<b>{esc(h)}</b>{esc(rest)}"

# ───────────── хештеги: 1–2 в конце поста ─────────────
# Первый — по проверенной теме поста (столбец scene), второй — рыба, если она названа в заголовке. Пишутся всегда одинаково, чтобы по тегу собирались все посты.
_TAG_SCENES = {
    "зима": "ice ice_hole ice_top auger icerod icetent tipup balancer tungstenjig reeds_ice shuga snow frost",
    "погода": "storm fog rain wind cloud moon eclipse pressure heat dew mirage dust smoke",
    "приманки": "wobbler softlure spoon topwater spinnerbait lure foamfish",
    "насадка": "bloodworm maggot worm corn boilie dough foamballs crust livebait pva",
    "прикормка": "groundbait grain salt spice oil sweet dye protein aroma claybait fruit baitboat",
    "снасті": "leader fluoro knot line braid hook sinker rig float drag reel baitcaster guides rod bite_alarm splitring shockleader hooklength",
    "спорядження": "clothes lamp glowstick tent net glasses camera box tea soup knife",
    "ехолот": "sonar",
    "човен": "boat propeller battery",
    "фідер": "feederbasket",
    "нахлист": "fly flyline tenkara",
    "риба": "magnet flounder tuna shark snakehead",
    "хижак": "frog kwok gulls",
}
_SCENE_TAG = {k: tag for tag, ks in _TAG_SCENES.items() for k in ks.split()}
# только рыбы, о которых в плане много постов: тег с одним постом бесполезен
_FISH_TAG = {"сом": "сом", "щука": "щука", "окунь": "окунь", "короп": "короп", "судак": "судак", "лящ": "лящ", "плотва": "плотва", "карась": "карась", "форель": "форель",
             "райдужна форель": "форель", "струмкова форель": "форель", "лосось": "лосось", "налим": "минь", "лин": "лин", "жерех": "жерех", "голавль": "головень",
             "вугор": "вугор", "товстолоб": "товстолобик", "сазан": "сазан", "білий амур": "амур"}
_PREDATORS = {"сом", "щука", "окунь", "судак", "жерех", "минь"}
# рыба в заголовке названа не как тема: семейство карповых, «форелевый пелетс», «не лише окуня», солнечный окунь и т. п.
_FISH_PASSING = re.compile(r"коропових|коропові риби|коропоподібн\w*|форелев\w+|не лише окуня|сонячний окунь|місцевого окуня|ні лящ|рекордного сома", re.I)
_TAG_BY_RUBRIC = (("гумор", "гумор"), ("Лайфхаки", "лайфхаки"))

def post_tags(text, rubric=""):
    """Строка хештегов для поста, например «#хижак #щука»."""
    h = _FISH_PASSING.sub(" ", headline(text)); sp = find_terms(SPECIES, h, 1); fish = _FISH_TAG.get(sp[0][0]) if sp else None
    for part, tag in _TAG_BY_RUBRIC:
        if part in (rubric or ""): return "#" + tag
    ms = main_scene(text); key, kind = (ms[0], ms[1]) if ms else ("", "env")
    first = _SCENE_TAG.get(key)
    if first in (None, "снасті", "прикормка") and re.search(r"\bфідер(?!гам)|\bфлет-", h, re.I): first = "фідер"
    if key != "clothes" and re.search(r"нахлист", h, re.I): first = "нахлист"
    if key == "mollusc" and re.search(r"екстракт", h, re.I): first = "прикормка"
    if not first:
        if kind in ("part", "act"): first = "хижак" if fish in _PREDATORS or key == "strike" or re.search(r"хижак", h, re.I) else "риба"
        else: first = "водойма"
    return "#" + first + (f" #{fish}" if fish else "")

def send_post(chat, text, img, rich=None):
    """Возвращает True, если вышло с фото; False — если пришлось текстом. rich — тот же текст с HTML-разметкой."""
    def send(method, field, extra, files=None):
        if rich:
            try: return tg(method, {"chat_id": chat, field: rich, "parse_mode": "HTML", **extra}, files, tries=3)
            except ApiError as e:
                if e.status != 400: raise
                say(f"{method} с разметкой отклонён (400), отправляю без неё:", e)
        return tg(method, {"chat_id": chat, field: text, **extra}, files, tries=3)
    photo = lambda: {"photo": ("fish.jpg", img, "image/jpeg")}
    if img:
        try:
            if len(text) <= 1024: send("sendPhoto", "caption", {}, photo())
            else:
                tg("sendPhoto", {"chat_id": chat}, photo(), tries=3)
                send("sendMessage", "text", {"disable_web_page_preview": True})
            return True
        except ApiError as e:
            if e.status != 400: raise
            say("sendPhoto отклонён (400), публикую текстом:", e)
    send("sendMessage", "text", {"disable_web_page_preview": True})
    return False

# ───────────── викторина по воскресеньям ─────────────
# Вопросы лежат в quiz_uk.csv рядом с этим файлом; нет файла — нет викторин, по воскресеньям выходят обычные посты.
# post — номер поста с этим фактом: вопрос выходит только после него и только в подходящий сезон.
QUIZ_FILE = "quiz_uk.csv"
QUIZ_WEEKDAY = 6                    # 6 — воскресенье (0 — понедельник)
QUIZ_WAIT_HOUR = 19                 # до 19:00 при сбое картинки ждём следующего запуска, после — выходит обычный пост

def load_quiz(path):
    """Список вопросов; строки с ошибками пропускаются, чтобы одна опечатка не останавливала бота."""
    p = Path(path)
    if not p.exists(): return []
    out = []
    with open(p, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            try:
                q = {"id": int(r["id"]), "post": int(r["post"]), "image": r["image"].strip(), "question": r["question"].strip(),
                     "options": [r[k].strip() for k in "abcd"], "correct": int(r["correct"]) - 1, "explanation": r["explanation"].strip()}
                if not (0 < len(q["question"]) <= 295 and all(0 < len(o) <= 100 for o in q["options"]) and len(set(q["options"])) == 4
                        and 0 <= q["correct"] <= 3 and len(q["explanation"]) <= 200): raise ValueError("длина текста или варианты ответа не подходят")
                out.append(q)
            except Exception as e: say(f"вопрос пропущен ({(r.get('id') or '?')}): {e}")
    return out

def pick_quiz(quiz, plan, st, day):
    """Вопрос на этот день: ещё не выходил, пост с ответом уже был. Сначала — про пост этой недели, если такой вопрос есть, иначе самый давний.
    Не по сезону — только если других нет. None — нечего спрашивать."""
    if day.weekday() != QUIZ_WEEKDAY: return None
    out_now = ({r["n"] for r in plan[:st.get("next_index", 0)]} - set(st.get("held", []))) | set(st.get("used", []))
    done = set(st.get("quiz_used", []))
    ready = [q for q in quiz if q["id"] not in done and q["post"] in out_now]
    good = [q for q in ready if in_season(q["post"], day)] or ready
    week = {e.get("n") for e in st.get("log", [])[-6:]}                 # шесть постов после прошлой викторины
    return next((q for q in good if q["post"] in week), None) or (good[0] if good else None)

def quiz_prompt(q):
    """Промпт картинки: столбец image — тема («weeds»), рыба («щука») или тема с рыбой («scales:короп»)."""
    key, _, fish = q["image"].partition(":")
    sp = find_terms(SPECIES, fish or q["question"], 1)
    if key not in _BY_KEY:                                             # просто рыба
        sp = find_terms(SPECIES, key, 1) or [("плотва", "roach")]
        if sp[0][1] == "wels catfish": return CATFISH_PROMPTS[q["id"] % len(CATFISH_PROMPTS)]
        return enforce_species("in clear freshwater near the bottom, soft daylight, water plants in the background", sp) + f" Underwater photo, {STYLE}"
    _, kind, lead, word = _BY_KEY[key]
    if kind in ("part", "act"):
        en = (sp or [("плотва", "roach")])[0][1]; short = DRAW_NAME.get(en, en).split(",")[0]; lat = LATIN.get(en)
        p = lead.replace("{fish}", short + (f" ({lat})" if lat else "")) + "."
        if "{fish}" in lead: p += ("" if key == "school" else " Only one fish in the picture, realistic natural proportions.") + (f" The {short} has {LOOK[en][0]}." if en in LOOK else "")
    else:
        p = lead + "."
        if kind == "env" and sp and key not in _NO_FISH and key not in _ABOVE: p += " " + enforce_species("", sp)
    return p + f" Most important: {word} clearly visible in the picture. {STYLE}"

def quiz_image(q):
    """(картинка|None, промпт, проблемы). Без картинки викторина не выходит, поэтому попыток две."""
    p = quiz_prompt(q)[:1900]; problems = []
    for _ in range(2):
        try: img = gen_image(p); return img, p, problems + take_notes()
        except Exception as e: problems.append(f"фото-модель: {e}")
    return None, p, problems + take_notes()

def quiz_tags(q, plan):
    row = next((r for r in plan if r["n"] == q["post"]), None)
    return "#вікторина" + (" " + post_tags(row["text"], row["rubric"]) if row else "")

def send_quiz(chat, q, img, tags):
    """Викторина с картинкой. Возвращает (вышла ли, замечания). Если Telegram не принял картинку внутри викторины — фото и викторина идут двумя сообщениями."""
    notes = []
    base = {"chat_id": chat, "question": "🧠 " + q["question"], "options": json.dumps([{"text": o} for o in q["options"]], ensure_ascii=False),
            "type": "quiz", "correct_option_ids": json.dumps([q["correct"]]), "explanation": q["explanation"]}
    photo = {"photo": ("quiz.jpg", img, "image/jpeg")}
    try:
        tg("sendPoll", {**base, "description": tags, "media": json.dumps({"type": "photo", "media": "attach://photo"})}, photo, tries=3)
        return True, notes
    except ApiError as e:
        if e.status != 400: raise
        notes.append(f"викторина с картинкой внутри отклонена: {e}")
    msg = tg("sendPhoto", {"chat_id": chat, "caption": "🧠 Вікторина\n\n" + tags}, photo, tries=3)
    old = {k: v for k, v in base.items() if k != "correct_option_ids"}; old["correct_option_id"] = str(q["correct"])      # старое имя поля
    for fields in (base, old):
        try: tg("sendPoll", fields, tries=3); return True, notes
        except ApiError as e: notes.append(f"викторина отдельным сообщением: {e}")
    try: tg("deleteMessage", {"chat_id": chat, "message_id": msg.get("message_id")}, tries=2)                              # картинка без вопроса в канале не нужна
    except Exception as e: notes.append(f"картинка без вопроса осталась в канале: {e}")
    return False, notes

# ───────────────────────── Cloudflare Workers AI ─────────────────────────
def cf_run(model, payload, tries=3, files=None):
    acc, tok = env("CF_ACCOUNT_ID"), env("CF_API_TOKEN")
    if not acc or not tok: raise ApiError(0, "не заданы CF_ACCOUNT_ID / CF_API_TOKEN")
    url = f"{env('CF_API_BASE', 'https://api.cloudflare.com/client/v4')}/accounts/{acc}/ai/run/{model}"
    if "flux-2" in model: body, ct = multipart(payload, files or {}); timeout, tries = 150, 2      # FLUX.2 принимает только форму (multipart), не JSON
    else: body, ct, timeout = json.dumps(payload).encode(), "application/json", 180
    _, raw, h = http("POST", url, {"Authorization": f"Bearer {tok}", "Content-Type": ct}, body, timeout=timeout, tries=tries)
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
    ms = main_scene(text)
    if ms: user += f"\nMain visual (describe exactly this, start with it): {ms[2].replace('{fish}', fish_for(text)[0][0][1])}"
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

def rubric_prompt(rubric):
    for key, scene in RUBRIC_PROMPTS.items():
        if key.lower() in (rubric or "").lower(): return f"{scene}, {STYLE}"
    return f"{DEFAULT_SCENE}, {STYLE}"

DEFAULT_IMAGE_MODEL = "@cf/black-forest-labs/flux-2-dev"   # бесплатно в пределах 10 000 нейронов в сутки: одна картинка ≈ 3 300, с образцом рыбы ≈ 3 700
BACKUP_IMAGE_MODEL = "@cf/leonardo/lucid-origin"           # запасная, если основная не ответила: ≈ 2 800
MODEL_NAMES = {DEFAULT_IMAGE_MODEL: "FLUX.2 Dev", BACKUP_IMAGE_MODEL: "Lucid Origin"}
IMG_SIZE = 1024
IMG_NOTES = []   # почему рисовала запасная модель: попадёт в сообщение владельцу

def image_model(): return env("CF_IMAGE_MODEL", DEFAULT_IMAGE_MODEL)

def image_params(model, prompt):
    """Параметры рисующей модели: у FLUX.2 размер и steps, у FLUX.1 только steps ≤ 8, у Leonardo (Lucid Origin, Phoenix) — размер и num_steps."""
    if "flux-2" in model:
        p = {"prompt": prompt[:3000], "width": IMG_SIZE, "height": IMG_SIZE}
        if "klein" not in model: p["steps"] = int(env("IMAGE_STEPS", "22"))     # 22 шага: картинка, тест и запасная модель вместе укладываются в суточный лимит
        return p
    if "flux" in model: return {"prompt": prompt[:2000], "steps": int(env("IMAGE_STEPS", "8"))}
    n = int(env("IMAGE_STEPS", "20"))
    p = {"prompt": prompt[:2000], "width": IMG_SIZE, "height": IMG_SIZE, "num_steps": n}
    if "lucid" in model: p["steps"] = n                  # в схеме Lucid Origin есть оба поля; шлём оба с одним значением
    return p

def image_cost(model):
    """Примерная цена одной картинки в «нейронах» Cloudflare (по прайсу; 0 — неизвестная модель)."""
    tiles = (IMG_SIZE // 512) ** 2
    if "flux-2-dev" in model: return round((37.5 * tiles + 18.75) * int(env("IMAGE_STEPS", "22")))      # вместе с образцом рыбы
    if "flux-2-klein-9b" in model: return 1364
    if "flux-2-klein-4b" in model: return 105
    if "flux" in model: return round(4.8 * tiles + 9.6 * int(env("IMAGE_STEPS", "8")))
    if "lucid" in model: return 636 * tiles + 12 * int(env("IMAGE_STEPS", "20"))
    if "phoenix" in model: return 530 * tiles + 10 * int(env("IMAGE_STEPS", "20"))
    return 0

def model_name(m): return MODEL_NAMES.get(m, m.rsplit("/", 1)[-1])

def why(e):
    if "daily free allocation" in str(e): return "на сегодня закончился бесплатный лимит Cloudflare, он обновится в 02:00–03:00 по Киеву"
    return str(e)[:300]

def take_notes():
    out = REF_NOTES + IMG_NOTES; REF_NOTES.clear(); IMG_NOTES.clear(); return out

# Образцы рыб для FLUX.2: словами точную форму рыбы модель не повторяет, поэтому вместе с описанием ей уходит настоящее фото этого вида.
# Фото только показывается модели, в канал не попадает. Все снимки с Wikimedia Commons, отданы авторами в общественное достояние (public domain).
# Ключ — название рыбы в промпте (как в DRAW_NAME); файлов может быть несколько: второй берётся, если первый не скачался.
REFS = {
    "freshwater bronze bream": ("Carp_bream1.jpg",                       # лящ, океанариум, Санкт-Петербург; автор Микова Наталия
                                "Abramis_brama_Prague_Vltava_1.jpg"),    # лящ, выставка «Под гладью Влтавы», Прага; автор Karelj
}
REF_LEAD = ("Create a new photograph. The attached reference photo shows a real {fish}: every {fish} in the new picture must have exactly the same body outline and body depth, "
            "head, mouth, eyes, scales, colouring and the same number, shape, size and position of fins as the fish in the reference photo. "
            "Do not copy the reference photo itself: new scene, new background and new light, as described next. ")
REF_NOTES = []; _REF_CACHE = {}

def jpeg_size(b):
    """(ширина, высота) JPEG или None."""
    if b[:2] != b"\xff\xd8": return None
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF: return None
        m, n = b[i + 1], int.from_bytes(b[i + 2:i + 4], "big")
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC): return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        i += 2 + n
    return None

def ref_name(prompt):
    """Рыба из промпта, для которой есть образец (если таких несколько — та, что названа первой)."""
    found = [(prompt.find(k), k) for k in REFS if k in prompt]
    return min(found)[1] if found else None

def ref_photo(fish):
    """Образец 500 точек по ширине (Cloudflare принимает только меньше 512×512). Не скачался ни один — ApiError."""
    if fish in _REF_CACHE: return _REF_CACHE[fish]
    ua = {"User-Agent": f"{UA} (+https://github.com/{env('GITHUB_REPOSITORY_OWNER', 'github')}; one fish photo per day for a Telegram fishing channel)"}
    errs = []
    for f in REFS[fish]:
        h = hashlib.md5(f.encode()).hexdigest(); q = urllib.parse.quote(f)
        for url in (f"{env('REF_BASE', 'https://commons.wikimedia.org')}/wiki/Special:FilePath/{q}?width=500",
                    f"{env('REF_BASE2', 'https://upload.wikimedia.org')}/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{q}/500px-{q}"):
            try:
                _, raw, _ = http("GET", url, ua, timeout=40, tries=2); size = jpeg_size(raw)
                if not size or max(size) >= 512 or len(raw) < 1000: raise ApiError(200, f"не подходит: {size}")
                _REF_CACHE[fish] = raw; return raw
            except Exception as e: errs.append(f"{f}: {e}"[:150])
    raise ApiError(0, "образец не скачался: " + "; ".join(errs))

def gen_image(prompt):
    """Рисует основная модель, при сбое — запасная. Если основная на этом посте уже не ответила, второй раз её не ждём."""
    main = image_model()
    if main != BACKUP_IMAGE_MODEL and not IMG_NOTES:
        try: return draw(main, prompt)
        except Exception as e: IMG_NOTES.append(f"{model_name(main)} не ответила, рисовала запасная модель {model_name(BACKUP_IMAGE_MODEL)}. Причина: {why(e)}")
    return draw(BACKUP_IMAGE_MODEL, prompt)

def draw(model, prompt):
    files = None; fish = ref_name(prompt) if "flux-2" in model else None      # образцы понимает только FLUX.2
    if fish:
        try: files = {"input_image_0": ("reference.jpg", ref_photo(fish), "image/jpeg")}; prompt = REF_LEAD.format(fish=fish) + prompt
        except Exception as e: REF_NOTES.append(f"Картинка нарисована без образца рыбы. {str(e)[:400]}")
    res = cf_run(model, image_params(model, prompt), files=files)
    if isinstance(res, dict): res = res.get("image") or res.get("images", [None])[0]
    img = res if isinstance(res, (bytes, bytearray)) else base64.b64decode(res or "")
    if len(img) < 1000 or not (img[:3] == b"\xff\xd8\xff" or img[:8] == b"\x89PNG\r\n\x1a\n" or img[:4] == b"RIFF"):
        raise ApiError(200, "модель вернула не изображение")
    return bytes(img)

def make_visual(text, rubric, gen=None):
    """(фото|None, использованный промпт, источник промпта, список проблем)"""
    problems = []; ms = main_scene(text); gen = gen or gen_image
    cat = catfish_prompt(text)
    if cat and ms:                                             # сом: проверенный промпт + главное поста первой фразой
        if ms[0] in ("strike", "sleep", "fishany"): pass       # засада на дне уже и есть главное
        elif ms[1] in ("env", "part"): cat = compose(text, "", rubric, base=cat)
        else: cat = None                                       # пост о снасти, прыжке, икре — обычный путь
    if cat: p, src = cat, "catfish"
    else:
        raw, info = llm_prompt(text)
        if raw: src = "llm:" + info
        else:
            problems.append("промпт-модель: " + info); src = "template" if ms or find_terms(SPECIES, text, 1) else "rubric"
        p = compose(text, raw or "", rubric)
    if "photo" not in p.lower(): p = p.rstrip(". ") + ", " + STYLE
    p = p[:1900]
    try: img = gen(p); return img, p, src, problems + take_notes()
    except Exception as e: problems.append(f"фото-модель: {e}")
    if src.startswith("llm:"):
        p2 = compose(text, "", rubric)
        try: img = gen(p2); return img, p2, "template(after-fail)", problems + take_notes()
        except Exception as e: problems.append(f"фото-модель (запасной промпт): {e}")
    return None, p, src, problems + take_notes()

# ───────────────────────── план и состояние ─────────────────────────
def load_plan(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f); next(r)
        plan = [dict(n=int(x[0]), date=x[1], time=x[2], rubric=x[3], text=x[4], scene=x[5].strip() if len(x) > 5 else "") for x in r if x]
    SCENE_OF.clear(); SCENE_OF.update({x["text"]: x["scene"] for x in plan if x["scene"]})
    return plan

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
def post_quiz(a, plan, st, slot, now, q):
    """Воскресная викторина. 0 — день закрыт (вышла или ждём следующего запуска), None — пусть выходит обычный пост."""
    chat = env("CHANNEL_ID")
    if not chat: raise ApiError(0, "не задан CHANNEL_ID")
    say(f"воскресенье: викторина №{q['id']} по посту №{q['post']}")
    img, prompt, problems = quiz_image(q); say("промпт викторины:", prompt)
    for p in problems: say("  проблема:", p)
    if not img:
        if not a.force and now.hour < QUIZ_WAIT_HOUR:
            say("Картинки для викторины нет, а без неё она не выходит. Попробую при следующем запуске."); return 0
        alert(f"⚠️ Викторина №{q['id']} отложена на следующее воскресенье: картинка не получилась. Сегодня выходит обычный пост.\n" + "\n".join(problems)[:3000]); return None
    ok, notes = send_quiz(chat, q, img, quiz_tags(q, plan))
    for n in notes: say("  замечание:", n)
    if not ok:
        alert(f"⚠️ Telegram не принял викторину №{q['id']}. Сегодня выходит обычный пост, а эта викторина больше не предлагается.\n" + "\n".join(notes)[:3000])
        st.setdefault("quiz_used", []).append(q["id"]); return None
    st.setdefault("quiz_used", []).append(q["id"]); st["posted_slots"].append(slot)
    st["log"].append({"quiz": q["id"], "n": q["post"], "slot": slot, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "photo": True, "prompt_src": "quiz", "prompt": prompt})
    save_state(a.state, st); say(f"✅ викторина №{q['id']} опубликована")
    if notes: alert(f"⚠️ Викторина №{q['id']} вышла, но картинка ушла отдельным сообщением.\n" + "\n".join(notes)[:3000])
    return 0

def cmd_post(a):
    plan = load_plan(a.plan); st = load_state(a.state); now = kyiv_now()
    slot, status = slot_for(now, posted_dates(st), a.force)
    row, moved = pick_post(plan, st, dt.date.fromisoformat(slot[:10]))
    say(f"Киев сейчас: {now:%Y-%m-%d %H:%M}; день: {slot[:10]}; следующий пост: №{row['n'] if row else '—'}; пройдено строк плана: {st['next_index']} из {len(plan)}")
    if not a.force:
        if status == "outside": say(f"Сейчас вне окна публикации ({WINDOW[0]}:00–{WINDOW[1]}:00 по Киеву). Ничего не делаю."); return 0
        if status == "done": say(f"Пост за {slot[:10]} уже опубликован. Ничего не делаю."); return 0
    quiz = pick_quiz(load_quiz(a.quiz), plan, st, dt.date.fromisoformat(slot[:10]))
    if quiz and a.dry_run:
        say(f"[dry-run] викторина №{quiz['id']} (по посту №{quiz['post']})\n{quiz['question']}\n" + "\n".join(("✔ " if i == quiz["correct"] else "  ") + o for i, o in enumerate(quiz["options"]))
            + f"\n{quiz['explanation']}\n{quiz_tags(quiz, plan)}\nпромпт: {quiz_prompt(quiz)}"); return 0
    if quiz:
        done = post_quiz(a, plan, st, slot, now, quiz)
        if done is not None: return done
    if row is None:
        alert("🏁 План постов закончился — публиковать больше нечего."); return 0
    if a.dry_run:
        say(f"[dry-run] пост №{row['n']} · {row['rubric']}\n{row['text']}\nзапасной промпт: {rubric_prompt(row['rubric'])}"); return 0
    chat = env("CHANNEL_ID")
    if not chat: raise ApiError(0, "не задан CHANNEL_ID")
    img, prompt, src, problems = make_visual(row["text"], row["rubric"])
    say(f"промпт ({src}): {prompt}")
    for p in problems: say("  проблема:", p)
    tags = post_tags(row["text"], row["rubric"]); say("хештеги:", tags)
    with_photo = send_post(chat, row["text"] + "\n\n" + tags, img, bold_title(row["text"], row["rubric"]) + "\n\n" + tags)          # если упадёт — исключение, состояние не меняется
    st.update(moved)
    st["posted_slots"].append(slot)
    st["log"].append({"n": row["n"], "slot": slot, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                      "photo": with_photo, "prompt_src": src, "prompt": prompt})
    save_state(a.state, st)
    say(f"✅ пост №{row['n']} опубликован {'с фото' if with_photo else 'ТЕКСТОМ (без фото)'}")
    if not with_photo or problems:
        alert(f"⚠️ Пост №{row['n']} вышел {'без фото' if not with_photo else 'с фото, но были сбои'}.\n" + "\n".join(problems)[:3000])
    return 0

TEST_POST = 12   # лящ: на этом посте модели рисовали не ту рыбу
def test_picture(admin, plan, n):
    """Картинка к одному посту в личку: сначала образец (если он есть для этой рыбы), потом то, что нарисовала модель."""
    row = next((r for r in plan if int(r["n"]) == n), None); m = image_model()
    if not row: raise ApiError(0, f"в плане нет поста №{n}")
    fish = ref_name(compose(row["text"], "", row["rubric"])); errs = []
    if fish:
        try: ref = ref_photo(fish)
        except Exception as e:                                       # без образца проверять нечего: лимит не тратим
            tg("sendMessage", {"chat_id": admin, "text": f"❌ Тест остановлен, лимит не потрачен. {str(e)[:900]}"}); return 1
        tg("sendPhoto", {"chat_id": admin, "caption": "🧪 1. Образец: настоящее фото, его видит только модель, в канал оно не попадает"}, {"photo": ("ref.jpg", ref, "image/jpeg")}, tries=3)
    def once(p):
        try: return draw(m, p)
        except Exception as e: errs.append(why(e)); return b""
    img, prompt, src, problems = make_visual(row["text"], row["rubric"], once)
    cap = f"🧪 {'2. Новая картинка по образцу' if fish else 'Картинка (образца для этой рыбы нет)'} · пост №{n} · {model_name(m)}"
    if img: tg("sendPhoto", {"chat_id": admin, "caption": cap}, {"photo": ("t.jpg", img, "image/jpeg")}, tries=3)
    else: tg("sendMessage", {"chat_id": admin, "text": f"{cap}\n❌ картинки нет: {errs[0] if errs else 'неизвестная причина'}"[:4000]})
    tg("sendMessage", {"chat_id": admin, "text": (f"промпт ({src}):\n{prompt}" + ("\n\nпроблемы:\n" + "\n".join(problems) if problems else ""))[:4000]})
    tg("sendMessage", {"chat_id": admin, "text": "🧪 Тест окончен, в канал ничего не ушло. Сегодня больше не запускайте: бесплатного лимита может не хватить на картинку к посту."})
    say(f"тест поста №{n}: " + ("картинка есть" if img else "картинки нет")); return 0 if img else 1

def cmd_test(a):
    plan = load_plan(a.plan); st = load_state(a.state); admin = env("ADMIN_CHAT_ID")
    if not admin: raise ApiError(0, "не задан ADMIN_CHAT_ID (ваш личный чат)")
    if a.n or (a.count == 5 and image_model() == DEFAULT_IMAGE_MODEL): return test_picture(admin, plan, a.n or TEST_POST)   # кнопка «Тест» без изменений (5) = картинка к посту TEST_POST
    cost = image_cost(image_model()); count = a.count
    if cost: count = max(1, min(a.count, 6000 // cost))           # тест тратит не больше ~6 000 из 10 000 бесплатных нейронов в сутки
    if count < a.count:
        tg("sendMessage", {"chat_id": admin, "text": f"ℹ️ Одна картинка ≈ {cost} нейронов, а бесплатный лимит Cloudflare — 10 000 в сутки. Присылаю пробных постов: {count} вместо {a.count}, чтобы не выбить лимит."})
    done = set(st.get("quiz_used", [])); quiz = [q for q in load_quiz(a.quiz) if q["id"] not in done]
    if quiz and count > 1: count -= 1                               # одна из картинок — для викторины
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
        cap = f"🧪 ТЕСТ · пост №{row['n']} · {row['rubric']}\n\n{row['text']}\n\n{post_tags(row['text'], row['rubric'])}"
        if img and len(cap) <= 1024: tg("sendPhoto", {"chat_id": admin, "caption": cap}, {"photo": ("t.jpg", img, "image/jpeg")}, tries=3)
        else: tg("sendMessage", {"chat_id": admin, "text": cap[:4000] + ("" if img else "\n\n❌ фото не получилось")})
        info = f"промпт ({src}):\n{prompt}" + ("\n\nпроблемы:\n" + "\n".join(problems) if problems else "")
        tg("sendMessage", {"chat_id": admin, "text": info[:4000]})
    if quiz:                                                        # ближайшая воскресная викторина — посмотреть, как она выглядит
        q = quiz[0]; img, prompt, problems = quiz_image(q)
        if img: sent, notes = send_quiz(admin, q, img, quiz_tags(q, plan)); problems += notes
        else: sent = False
        tg("sendMessage", {"chat_id": admin, "text": (f"{'🧪 ТЕСТ · викторина' if sent else '❌ Викторина не отправилась:'} №{q['id']}\nпромпт:\n{prompt}" + ("\n\nпроблемы:\n" + "\n".join(problems) if problems else ""))[:4000]})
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
    n = len(load_quiz(a.quiz)); say(f"✅ викторины по воскресеньям: вопросов {n}" if n else "ℹ️ викторин нет: файл quiz_uk.csv не найден, по воскресеньям выходят обычные посты")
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
    ap.add_argument("--plan", default=str(HERE / "plan_uk.csv")); ap.add_argument("--state", default=str(HERE / "state.json")); ap.add_argument("--quiz", default=str(HERE / QUIZ_FILE))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("post"); p.add_argument("--force", action="store_true"); p.add_argument("--dry-run", action="store_true")
    t = sub.add_parser("test"); t.add_argument("--count", type=int, default=5); t.add_argument("--n", type=int, default=0)
    sub.add_parser("check"); sub.add_parser("whoami")
    a = ap.parse_args()
    try: return {"post": cmd_post, "test": cmd_test, "check": cmd_check, "whoami": cmd_whoami}[a.cmd](a)
    except Exception as e:
        say("❌ ошибка:", mask(e))
        if a.cmd == "post" and not getattr(a, "dry_run", False): alert(f"❌ Автопостинг упал: {mask(e)}\nСостояние не менялось — следующий запуск попробует снова.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
