#!/usr/bin/env python3
"""«Дивна риболовля» — автопостинг в Telegram-канал.

Один запуск = максимум один пост. Расписание задаёт GitHub Actions (cron),
а здесь — «ворота»: пост выходит только в окне 17:00–20:00 по Киеву и только один раз в сутки (первый запуск в окне публикует,
остальные видят, что пост уже вышел). Если до 20:00 поста нет — запустите вручную: Actions → Автопост → Run workflow (с галочкой).

Картинка к посту о рыбе собирается так: рыба вырезается с настоящего фото (список снимков — fish.json), воду вокруг неё рисует модель, всё соединяет scene.py.
Картинку к остальным постам (снасти, погода, водоём) рисует модель целиком; рыб она не рисует.

Нужен Python 3.9+; библиотеки для картинок бот ставит сам. Команды:
  post   [--force] [--dry-run]   опубликовать следующий пост (если сейчас «окно» и оно свободно)
  test   [--fish щука]           прислать в личный чат пробную картинку с этой рыбой (состояние не меняется)
  check                          проверить токены, права и сборку картинок
  whoami                         показать id чатов, которые писали боту
"""
from __future__ import annotations
import argparse, base64, csv, datetime as dt, hashlib, html, http.client as hc, io, json, os, random, re, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request, uuid, zlib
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
                       "@cf/google/gemma-4-26b-a4b-it,"
                       "@cf/ibm-granite/granite-4.0-h-micro,"
                       "@cf/meta/llama-3.3-70b-instruct-fp8-fast,"
                       "@cf/qwen/qwen3.8-27b")          # если Cloudflare отключит первую, бот сам перейдёт к следующей
STYLE = "photorealistic photo, natural light, sharp focus, high detail"
RUBRIC_PROMPTS = {   # запасные описания, если модель-«сценарист» недоступна
    "Риба": "clear lake water seen from below among green aquatic plants, sunlight rays",
    "Водойма": "calm lake at sunrise with mist over the water and reeds, quiet shoreline landscape",
    "Снасті": "close-up of a fishing reel and rod with braided line on a wooden pier, shallow depth of field",
    "Принади": "assortment of fishing lures and baits on a wooden table, macro shot",
    "Хижак": "wobbler lure in clear green water beside sunken branches, dramatic light, sharp detail",
    "Ехолот": "fish finder screen on a boat console with a calm lake in the background",
    "Короп": "carp fishing setup on a lake shore at dawn, rods on a rod pod, morning mist",
    "Зимова": "frosty riverbank at sunrise with a fishing rod leaning on a post, snow and soft light",
    "Нахлист": "fly fishing rod and hand-tied flies on a mountain river bank, shallow depth of field",
    "гумор": "big empty bucket next to rubber boots on a wooden pier, humorous still life, no people",
    "Лайфхаки": "fishing hooks, line, pliers and tools laid out neatly on a workbench, top view",
}
DEFAULT_SCENE = "fishing rod on a quiet lake shore at sunrise, mist over the water"
SYSTEM_PROMPT = (
    "You write prompts for a text-to-image model. The user message has a short fishing fact in Ukrainian "
    "and sometimes 'Hints' with the exact English names of the tackle it mentions. "
    "Reply with ONE English paragraph of at most 45 words and nothing else: one concrete photograph that illustrates the fact. "
    "Rules: describe only what a camera would see (subject, water, light, close-up or wide). "
    "Use the exact English names from the hints. "
    "Do NOT invent places, countries, seasons, species or objects that the fact does not mention. "
    "Do NOT retell the fact or explain mechanisms. "
    "If the fact is abstract, show the typical scene for it: the tackle, or a calm lake or river. "
    "Never put a fish in the picture, even if the fact names one: show the place, the water or the tackle instead. "
    "No people, text, logos or diagrams. No preface, no quotes."
)
FEWSHOT = [
    {"role": "user", "content": "Fact: Туман над водою ховає рибалку від риби, тому на світанку вона підходить до берега."},
    {"role": "assistant", "content": "Thick white fog over a quiet lake at dawn, dark reeds at the shore, a fishing rod resting on a wooden pier, soft cold light."},
    {"role": "user", "content": "Fact: Блешня «in-line» починає обертатися в ту саму мить, коли торкається води.\nHints (use these exact English names): блешня = spoon lure"},
    {"role": "assistant", "content": "A shiny silver spoon lure spinning just below the surface of a calm river, small ripples and droplets around it, soft morning light, close-up."},
]

# Словарь: название в тексте поста -> точное английское название. Бот сам подставляет его модели и проверяет ответ.
NLB, NLA = "(?<![а-яіїєґ])", "(?![а-яіїєґ])"
SPECIES = [  # (как называем по-украински, по-английски, регулярное выражение)
    ("сом", "wels catfish", r"сом(?:а|у|і|ом|ові|ів|и|ам|ами|ик\w*)?"), ("щука", "northern pike", r"щук\w*|щуці"),
    ("окунь", "perch", r"окун\w*"), ("короп", "common carp", r"короп\w*"), ("судак", "zander", r"судак\w*"),
    ("лящ", "bream", r"лящ\w*"), ("плотва", "roach", r"плотв\w*|плотиц\w*|плітк\w*|плітц\w*"), ("сріблястий карась", "silver crucian", r"(?:срібляст|срібн)\w*\s+карас\w*"), ("карась", "crucian carp", r"карас\w*"),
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
# рыбу рисующая модель не рисует, поэтому из описания сцены вычищаются и названия видов, и эти слова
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
    if "silver crucian" in names: found = [f for f in found if f[2] != "crucian carp"]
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
#       part — часть тела рыбы; act — что рыба делает. К темам part и act картинку собирает раздел «рыба с фото» (макет и сцена — FISH_VIEW), первая фраза там не нужна.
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
    ("insect", "thing", r"\bкомах\w*|\bметелик\w*|\bодноден\w*|\bбабк\w*|\bхрущ\w*|\bковалик\w*|\bкапустянк\w*|\bкомар\w*|\bличинк\w*|\bручейник\w*|\bволохокрил\w*|\bмух\w*|\bмуш\w*", "Small winged insect on the water surface, rings spreading around it, macro photo", "insect on the water"),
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
    ("clothes", "thing", r"\bодяг\w*|\bgore-?tex\b|\bтермобіл\w*|\bкуртк\w*|\bчоб(?:оти|іт)\w*|\bчобіт\w*|\bвейдерс\w*|\bзаброд\w*|\bмембран\w+ (?:одяг\w*|ткан\w*|кост\w*)|\bшкарпет\w*|\bрукавич\w*|\bкостюм\w*|\bфліс\w*|\bнеопрен\w*|\bкапелюх\w*|\bкепк\w*", "Fishing jacket and rubber boots drying on a wooden fence by a lake", "jacket and rubber boots"),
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
    "cormorant": ("thing", "Black cormorant with a cord on its neck standing on the bow of a wooden fishing boat at night, orange glow of a fire on the river", "cormorant"),
    "herring": ("thing", "Dense silver school of herring in dark blue sea water at night, tiny air bubbles rising among them", "school of herring"),
    "archerfish": ("thing", "Archerfish with black bars on its silver sides just below the water surface, thin jet of water shooting up at an insect on a green leaf", "archerfish and its water jet"),
    "golomyanka": ("thing", "Small pale translucent fish without scales, with long wide pectoral fins, in deep dark blue lake water", "translucent fish"),
    "electriceel": ("thing", "Electric eel with a long thick dark brown body, flat head and orange throat among sunken roots in brown river water", "electric eel"),
    "shellhook": ("thing", "Tiny ancient crescent-shaped fish hook carved from a sea shell on dark stone, macro museum photo", "shell fish hook"),
    "oldreel": ("thing", "Simple old wooden fishing reel on a bamboo rod lying in a small wooden boat on a misty winter lake, close-up", "old wooden reel"),
    "blacksea": ("env", "Dark blue sea under a cloudy sky seen from a high rocky shore, deep dark water", "dark sea"),
    "bluelake": ("env", "Wide clear blue lake with a sandy shallow shore and pine forest, water turning dark blue in the depth", "clear blue lake"),
    "spiderkite": ("thing", "Kite made of dry palm leaves flying low over turquoise sea near a small wooden canoe", "leaf kite over the sea"),
    "pororoca": ("env", "Long brown tidal wave rolling up a very wide tropical river between green forest banks", "long river wave"),
    "alarm": ("thing", "Old round alarm clock on a bedside table in a dark room, fishing rod leaning on the wall behind it", "alarm clock"),
    "trunk": ("thing", "Open car trunk packed full of fishing rods, bags and buckets, forest road behind", "car trunk full of tackle"),
    "handscale": ("thing", "Small hand fishing scale with a hook hanging above a landing net, close-up", "fishing scale"),
    "tape": ("thing", "Measuring tape lying on wet grass beside a small landing net, close-up", "measuring tape"),
    "sandwich": ("thing", "Homemade sandwich with sausage on a napkin on a tackle box by a lake, close-up", "sandwich"),
    "mosquito": ("thing", "Mosquito sitting on the sleeve of a green jacket, macro photo, lake blurred behind", "mosquito"),
    "duck": ("thing", "Wild duck with ducklings swimming past a fishing float on a calm pond", "ducks and a float"),
    "heron": ("thing", "Grey heron standing motionless in shallow water at a reedy shore", "grey heron"),
    "dog": ("thing", "Dog in a small wooden boat looking at the water with great interest", "dog in a boat"),
    "phone": ("thing", "Smartphone lying on a folding fishing chair by a lake, dark screen, water drops on it", "smartphone"),
    "campfire": ("thing", "Black pot hanging over a small campfire on a river bank at dusk", "pot over a campfire"),
    "fryingpan": ("thing", "Empty clean frying pan on a wooden pier beside a fishing rod, close-up", "empty frying pan"),
    "bucket": ("thing", "Empty plastic bucket on a wooden pier beside a quiet lake", "empty bucket"),
    "backpack": ("thing", "Huge overstuffed fishing backpack with rods tied to it standing on a forest path", "huge backpack"),
    "parcel": ("thing", "Opened cardboard parcel box full of new fishing lures on a kitchen table, close-up", "parcel with lures"),
    "sofa": ("thing", "Fishing rod and landing net leaning on a cosy home sofa, rain on the window behind", "rod by the sofa"),
    "garage": ("thing", "Garage shelves filled from floor to ceiling with fishing tackle, rods and boxes", "shelves full of tackle"),
    "umbrella": ("thing", "Big green fishing umbrella on a rainy river bank with rods in front of it", "fishing umbrella"),
    "hat": ("thing", "Old fishing hat with a few lures pinned to it lying on a wooden pier, close-up", "old fishing hat"),
    "snowman": ("thing", "Small snowman holding a short ice-fishing rod over a hole in the ice", "snowman fishing"),
    "calendar": ("thing", "Wall calendar with weekends circled in red beside a hanging fishing reel, no readable text", "calendar"),
    "bobberbox": ("thing", "Wooden box full of old colourful fishing floats, close-up", "old floats"),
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
    # приманки
    "spinner": ("thing", "Metal spinner lure with one shiny oval blade turning around a thin wire shaft and a small treble hook, moving through clear water, close-up underwater photo", "spinner lure with a turning blade"),
    "bladebait": ("thing", "Flat thin metal fish-shaped blade lure with two treble hooks in dark green water, close-up underwater photo", "flat metal lure"),
    "pilker": ("thing", "Long narrow shiny metal jig lure with a treble hook sinking on its side through deep blue-green water, close-up", "long metal jig lure"),
    "tailspinner": ("thing", "Small heavy metal teardrop-shaped lure with a tiny shiny blade spinning behind its tail in clear water, close-up", "lure with a small tail blade"),
    "swimbait": ("thing", "Large jointed fishing lure made of four hard segments, painted like a real fish, bending in an S-shape in clear water, close-up", "jointed lure"),
    "softcraw": ("thing", "Soft plastic crayfish-shaped fishing lure with wide claws on a jig head standing on a stony river bottom, close-up underwater photo", "soft plastic crayfish lure"),
    "softworm": ("thing", "Soft plastic worm-shaped fishing lure lying next to a live earthworm on dark wet wood, close-up", "plastic worm lure"),
    "mandula": ("thing", "Jointed foam fishing lure made of three bright foam cylinders with treble hooks between them, standing upright on a sandy lake bottom, close-up underwater photo", "jointed foam lure"),
    "froglure": ("thing", "Hollow soft plastic frog-shaped fishing lure with a double hook on green lily pads at the water surface, close-up", "frog-shaped fishing lure"),
    "streamer": ("thing", "Big colourful streamer fly of long shiny synthetic fibres on a large hook, close-up", "streamer fly"),
    "flasher": ("thing", "Shiny metal flasher plate on a line in front of a small lure in dark blue lake water, close-up", "shiny metal plate"),
    "foampiece": ("thing", "Small piece of yellow foam sponge on the shank of a fishing hook, macro photo", "piece of foam on a hook"),
    # крючки, удилища, шнуры
    "feathertreble": ("thing", "Treble fishing hook dressed with red and white feathers at the tail of a painted lure, extreme macro photo", "feathered treble hook"),
    "rustyhook": ("thing", "Rusty brown fishing hook lying next to a clean shiny one on dark slate, extreme macro photo", "rusty hook"),
    "offsethook": ("thing", "Offset fishing hook with a sharp Z-shaped bend near the eye and a wide gap on dark slate, extreme macro photo", "offset hook with a Z-shaped bend"),
    "matchbox": ("thing", "Small fishing hook pressed against the brown striking side of a matchbox on a wooden pier, macro photo", "hook and matchbox"),
    "quivertip": ("thing", "Feeder rod resting on a stand on a river bank, its thin bright quivertip bent slightly towards the water, line tight, close-up", "thin bent quivertip"),
    "pole": ("thing", "Very long thin pole fishing rod stretched over calm canal water from a green bank", "long pole rod"),
    "rodgrip": ("thing", "Black foam handle and cork handle of two fishing rods side by side on a wooden bench, close-up", "rod handles"),
    "kevlar": ("thing", "Thin yellow braided aramid cord leader with a small steel snap on dark wood, extreme close-up", "yellow braided leader"),
    "pinkline": ("thing", "Spool of thin pink fishing line on dark wood, extreme close-up", "pink fishing line"),
    "markerline": ("thing", "Black marker pen colouring the last metre of a bright yellow braided fishing line on a wooden board, extreme close-up", "marker pen and bright line"),
    "lureknocker": ("thing", "Heavy lead weight with steel wire loops on a thick cord beside a crankbait lure on a boat bench, close-up", "lead weight with wire loops"),
    "dragwashers": ("thing", "Stack of round thin drag washers beside the opened spool of a fishing reel on a clean cloth, macro photo", "drag washers"),
    "bulletfeeder": ("thing", "Bullet-shaped fishing feeder with a heavy lead nose and a wire mesh tail on a wooden board, close-up", "bullet-shaped feeder"),
    "flatfeeder": ("thing", "Flat method feeder with a lead base, groundbait pressed on it and a small bait on a short hook link, close-up", "flat method feeder"),
    "markerfloat": ("thing", "Long marker float with bright orange vanes standing on a calm lake surface, close-up", "marker float"),
    "floatpaint": ("thing", "Small brush with bright red nail polish painting the tip of a fishing float, macro photo", "red float tip and brush"),
    # лодки
    "inflatable": ("thing", "Green inflatable rubber fishing boat with oars on a grassy lake shore close to the water", "inflatable boat"),
    "metalboat": ("thing", "Aluminium fishing boat on a calm lake, sun glare on its metal side, side view", "metal boat"),
    "outboard": ("thing", "Outboard motor on the stern of a small fishing boat, calm river behind it, close-up", "outboard motor"),
    "trollingmotor": ("thing", "Electric trolling motor mounted on the bow of a fishing boat, its shaft going down into clear lake water, close-up", "electric bow motor"),
    "downrigger": ("thing", "Downrigger winch with a heavy round lead ball on a steel cable at the side of a fishing boat, close-up", "downrigger with a lead ball"),
    "planer": ("thing", "Small bright orange plastic planer board cutting through lake water on a tight fishing line, spray around it, close-up", "planer board"),
    # насадки
    "hemp": ("thing", "Bowl of dark boiled hemp seeds split open with tiny white sprouts, close-up", "hemp seeds"),
    "makukha": ("thing", "Blocks of pressed sunflower seed cake and a handful of sunflower seeds on a wooden board, close-up", "pressed sunflower cake"),
    "tigernut": ("thing", "Wrinkled brown tiger nuts in a small bowl, one of them on a carp hair rig, close-up", "tiger nuts"),
    "greenmussel": ("thing", "Green-lipped mussels with bright green shell edges beside a small bowl of fine powder on a wooden table, close-up", "green-lipped mussels"),
    # рыбы и другие обитатели, которых нет в списке SPECIES
    "cavefish": ("thing", "Pale pinkish cave fish without eyes swimming close to a rock in dark clear cave water, side view of the whole fish", "pale fish without eyes"),
    "blackfish": ("thing", "Small dark brown Alaska blackfish with rounded fins among moss in a shallow tundra pond, side view of the whole fish, underwater photo", "small dark fish"),
    "stickleback": ("thing", "Three-spined stickleback with a red throat beside its nest of green plant threads on a sandy bottom, side view, underwater macro photo", "stickleback and its nest"),
    "clownfish": ("thing", "Orange clownfish with white bands among the tentacles of a sea anemone, side view, underwater photo", "clownfish"),
    "sunfish": ("thing", "Pumpkinseed sunfish with a short deep body, orange belly and wavy blue lines on the cheek among green water plants, side view of the whole fish", "sunfish"),
    "arcticchar": ("thing", "Arctic char with a dark green back, pale spots and a bright orange-red belly in clear cold lake water, side view of the whole fish, underwater photo", "arctic char"),
    "gurnard": ("thing", "Red gurnard resting on a sandy sea bottom on its finger-like lower fin rays, wide blue-edged pectoral fins spread, side view of the whole fish, underwater photo", "gurnard on its fin rays"),
    "grunion": ("thing", "Many slim silver fish wriggling on wet beach sand at night at the edge of sea waves, moonlight", "silver fish on the beach"),
    "seacatfish": ("thing", "Dark brown sea catfish with thin barbels searching a sandy sea bottom, side view of the whole fish, underwater photo", "sea catfish"),
    "glowingfish": ("thing", "Whole sea fish on a plate in a dark kitchen, faint pale green glow on its skin", "faint glow on the fish"),
    "salmoneggs": ("thing", "Large bright orange salmon eggs among small pebbles on a river bottom, macro underwater photo", "orange salmon eggs"),
    "mayfly": ("thing", "Mayfly sitting on the water surface, macro photo with ripples", "mayfly"),
    "caddis": ("thing", "Caddisfly larva in a small case built of sand grains and tiny twigs on a stony stream bottom, underwater macro photo", "caddis larva in its case"),
    "zebramussel": ("thing", "Cluster of small striped zebra mussels on a stone under water, close-up", "zebra mussels"),
    "pillar": ("act", "Side view of a whole {fish} standing in calm green water behind a concrete bridge pillar on a river bottom, the current swirling around the pillar", "fish beside the bridge pillar"),
    "guard": ("act", "Side view of a whole {fish} guarding its nest of tiny pale eggs on a clear river bottom, fins spread", "fish guarding its nest"),
    "brightbait": ("act", "Side view of a whole {fish} above a dark lake bottom in front of a single small bright pink bait ball hanging in the water", "fish and the bright bait ball"),
    "breadrise": ("act", "Side view of a whole {fish} at the calm water surface opening its mouth at a floating piece of bread crust", "fish taking the bread crust"),
    "surfacefeed": ("act", "Side view of a whole {fish} just under the water surface taking a small insect from above, rings on the water", "fish taking an insect at the surface"),
    # снаряжение
    "waders": ("thing", "Green chest waders hanging on a wooden fence by a mountain river, water drops on the fabric, close-up", "waders"),
    "wadingboots": ("thing", "Wading boots with thick felt soles on wet river stones, close-up", "felt boot soles"),
    "carpmat": ("thing", "Soft padded green carp mat lying on grass at a lake shore, water drops on it, close-up", "padded carp mat"),
    "vaseline": ("thing", "Small open jar of petroleum jelly beside a pair of warm gloves on clear ice, close-up", "open jar and gloves"),
    "claywash": ("thing", "Hands rubbed with wet grey clay over shallow clear water, close-up, face not visible", "clay on hands"),
    "iceclaws": ("thing", "Pair of orange ice safety picks with short metal spikes joined by a cord lying on clear ice, close-up", "ice safety picks"),
    "icechisel": ("thing", "Heavy iron ice chisel with a long wooden handle standing on thin clear ice, fresh chips of ice around its tip, close-up", "ice chisel"),
    "iceskimmer": ("thing", "Metal ice skimmer scoop with holes and a wooden handle lifting ice slush out of a fishing hole, close-up", "ice skimmer"),
    "greenled": ("thing", "Glowing green underwater fishing light hanging in dark night water, cloud of tiny plankton around it", "green underwater light"),
    "stonesplash": ("thing", "Splash and rings from a small stone thrown into a calm lake, pile of pebbles on the shore in front, close-up", "splash and rings on the water"),
    # вода и свет
    "snell": ("env", "Underwater view straight up: one bright round window of sky on the dark mirror-like water surface, shore trees bent around its edge", "bright round window of sky"),
    "holeview": ("env", "Underwater view looking up at one bright round hole in a dark ice ceiling, beam of light falling through it into dark winter water", "bright hole in the ice"),
    "ripples": ("env", "Fine wind ripples covering the whole surface of a lake, low sun glittering on them, close-up at water level", "ripples"),
    # уточнения: предмет, о котором пост, а не похожий на него
    "evagrip": ("thing", "Black foam handle of a spinning rod with a metal reel seat on a wooden bench, close-up", "black foam rod handle"),
    "corkgrip": ("thing", "Cork handle of a fishing rod lying on river stones, cork grain in sharp focus, macro photo", "cork handle"),
    "reelseat": ("thing", "Metal reel seat on the handle of a spinning rod, screw thread and lock ring in sharp focus, macro photo", "reel seat"),
    "blacklure": ("thing", "Black fishing lure hanging on a line against a pale evening sky above a lake, dark outline, close-up", "black lure"),
    "redlure": ("thing", "Bright red fishing lure in dark green water, light from above, close-up underwater photo", "red lure"),
    "darksoft": ("thing", "Dark translucent soft plastic fishing lures on a wet stone in bright sunlight, close-up", "dark soft lures"),
    "winterspoon": ("thing", "Small narrow silver ice-fishing spoon with a tiny hook hanging on a thin line in dark cold water, close-up underwater photo", "small silver spoon"),
    "icebox": ("thing", "Wooden box of an ice angler standing on snow-covered lake ice beside a drilled hole, close-up", "fishing box on the ice"),
    "superglue": ("thing", "Small tube of clear glue beside a tight fishing knot on dark wood, macro photo", "tube of glue and a knot"),
    "lipbalm": ("thing", "Small white lip balm stick beside a fishing rod with ice on its guide rings, close-up", "lip balm stick"),
    "linespray": ("thing", "Small spray bottle beside a fishing reel with braided line on a snowy wooden bench, close-up", "spray bottle"),
    "scentspray": ("thing", "Small spray bottle beside wet shiny soft plastic fishing lures on a boat bench, close-up", "spray bottle and lures"),
    "soap": ("thing", "Bar of soap and a small towel beside a bucket of clean water on a wooden pier by a lake, close-up", "bar of soap"),
    "shrimp": ("thing", "Small pink shrimps and a bowl of fine pink shrimp meal on a wooden board, close-up", "pink shrimps"),
    "leech": ("thing", "Dark brown leech stretched on a wet stone under clear water, macro photo", "leech"),
    "toad": ("thing", "Brown warty toad sitting on wet grass at the edge of a pond at dusk, close-up", "toad"),
    "cirrus": ("env", "Thin white feathery cirrus clouds high in a deep blue sky over a calm lake", "thin feathery clouds"),
    "strider": ("env", "Water strider standing on the smooth surface of a quiet pond, tiny dimples under its legs, macro photo", "water strider"),
    "pellets": ("thing", "Small brown fish pellets of different sizes spilling from a metal scoop onto dark wood, close-up", "brown pellets"),
    "anchor": ("thing", "Small metal anchor and a coil of rope on the bow of a fishing boat, close-up", "anchor and rope"),
    "tyre": ("env", "Old car tyre lying on a flat sandy lake bottom, thin green algae on it, underwater view", "old tyre"),
    # праздники
    "newyear": ("env", "Small fir tree with warm lights on a snowy lake shore at dusk, fishing rod leaning on a wooden bench beside it, frozen lake behind", "small fir tree with lights"),
    "fisherday": ("env", "Bright summer sunrise over a calm lake, two fishing rods on a wooden pier, light mist on the water", "sunrise and fishing rods"),
}
# в этих темах рыбы на картинке нет, даже если она названа в посте: главное там другое
_NO_FISH = {"cirrus", "strider", "pressure", "cold", "chem", "front", "dam", "citylight", "train", "ship", "cows", "powerplant", "gulls", "mirage", "bridge", "magnet", "newyear", "fisherday"}
# вид над водой: рыба появляется, только если о ней сам пост (названа в заголовке); тогда сцена — та же погода, но из-под воды
_ABOVE = {"snow", "frost", "storm", "fog", "rain", "rainbow_oil", "flood", "wind", "eclipse", "calm", "cloud", "moon", "night", "dawn", "heat", "autumn", "spring", "reeds",
          "bloom", "clay", "whirl", "rapids", "current", "angler", "water", "ice_top", "icejam", "spring_ice", "shuga", "reeds_ice", "foam", "dew", "ash", "smoke", "bioglow",
          "beaver", "peat", "dust", "rustwater", "overhang", "cliff", "oxbow", "limestone", "ice_hole", "shade", "ripples"}
# Другие варианты картинки для каждой частой темы, чтобы в ленте не повторялось одно и то же. Строка — вариант первой фразы;
# пара (фраза, что должно быть видно) — если главное в кадре называется иначе. Какой вариант брать, решает vary().
ALT_LEADS = {
    # снасти и приманки
    "rod": ("Two spinning rods leaning on a big driftwood log on a river bank, close-up of the cork handles and rod blanks", "Fishing rod resting on a metal rod holder above calm water, thin rod tip in sharp focus", "Bundle of slim carbon fishing rods on a wet wooden pier, water drops on the dark blanks, close-up"),
    "rodgrip": ("Two fishing rod handles on wet grass, one of pale cork and one of black foam, close-up",),
    "evagrip": (("Black foam grip of a fishing rod lying on river stones, water drops on the smooth foam, macro photo", "black foam grip"),),
    "corkgrip": ("Pale cork handle of a fishing rod and a few round cork rings on a wooden workbench, close-up",),
    "blacklure": (("Black crankbait lure near the water surface seen from below against a dim night sky, close-up underwater photo", "dark outline of the lure"),),
    "redlure": ("Three bright red fishing lures of different shapes on a wet dark stone, close-up",),
    "winterspoon": ("Small silver ice-fishing spoon with a tiny hook lying on snow beside a hole, close-up",),
    "cirrus": ("Long wispy strands of white cloud high in the blue sky, their reflection in a quiet river",),
    "strider": ("Several water striders on a calm river surface among floating leaves, close-up",),
    "pellets": ("Handful of brown fishing pellets above a bucket, close-up, face not visible", "Wet brown pellets slowly crumbling on a lake bottom, fine particles around them, close-up underwater photo"),
    "anchor": (("Anchor rope going down from the bow of a small boat into dark river water, close-up", "anchor rope"),),
    "soap": ("Bar of soap in a tin dish beside a bucket of water on river grass, close-up",),
    "fruit": (("Halved ripe strawberries and pineapple pieces beside a jar of round carp baits on a wooden pier, close-up", "strawberries and pineapple"),),
    "mirage": ("Hot summer reservoir, far shore and trees hanging in shimmering air above the water line",),
    "quivertip": (("Row of thin feeder rod tips with bright orange and green ends on a wooden board, close-up", "bright rod tips"), ("Bright white quivertip of a feeder rod against dark river water, macro photo", "bright quivertip")),
    "softlure": ("Row of colourful soft plastic fishing lures laid out on wet dark stones, close-up", "Soft plastic fish-shaped lure on a jig head lying on a sandy river bottom, close-up underwater photo", "Soft plastic lure with a thin curly tail on a jig head hanging above the water, water drops on it, close-up"),
    "aroma": (("Drop of liquid fishing bait flavour falling from a pipette onto round bait balls, macro photo", "falling drop of liquid"), ("Open jar of glossy liquid bait dip with fishing baits in it on a wet wooden pier, close-up", "jar of liquid bait dip"), ("Row of small brown bottles with fishing bait liquids on a shelf in a fishing hut, close-up", "small bottles of bait liquid")),
    "sonar": ("Fish finder screen mounted at the bow of a small boat at dawn, coloured bands of the lake bottom on the display", "Close-up of a fish finder display with a sharp drop of the bottom line, water drops on the screen", "Fish finder on a boat console at dusk, bright arches on the screen, dark water behind"),
    "reel": ("Spinning fishing reel on a rod lying on wet river stones, close-up of the spool and bail", "Opened spinning reel with metal gears and bearings on a wooden workbench, close-up", "Black spinning reel on a wooden boat bench, handle and spool in sharp focus, close-up"),
    "wobbler": ("Several painted crankbait lures with clear plastic lips in a row on a wooden pier, close-up", "Slim minnow crankbait lure hanging on a line above the water surface, water drops falling from it, close-up", "Round-bodied crankbait with a long clear lip diving to a stony bottom, close-up underwater photo"),
    "groundbait": ("Hands in rubber gloves squeezing a ball of moist crumbly groundbait over a bucket, close-up, face not visible", "Cloud of groundbait crumbs spreading and sinking in green water, close-up underwater photo", "Round sieve with fine moist groundbait falling into a bucket on a river bank, close-up"),
    "hook": ("Several sharp steel fishing hooks of different sizes on dark slate, extreme macro photo", "Single fishing hook with a water drop hanging from its point, extreme macro photo, blurred green background", "Dark matt carp hook on a wet stone, point in sharp focus, extreme macro photo"),
    "offsethook": ("Two offset worm hooks of different sizes on wet dark wood, extreme macro photo",),
    "boat": ("Wooden rowing boat tied to a small pier on a misty lake", "Fishing boat with an outboard motor moored at a reedy shore", "Small fishing boat anchored on a quiet lake at sunrise, side view"),
    "inflatable": ("Grey inflatable boat pulled up on a reedy shore, water drops on its round side tube, close-up",),
    "metalboat": ("Bow of an aluminium fishing boat above clear lake water, small waves at the metal side, close-up",),
    "outboard": ("Black outboard motor tilted up out of the water on a small boat, water drops on the propeller, close-up", "Outboard motor pushing a small fishing boat, white foam behind the stern"),
    "trollingmotor": ("Small electric boat motor holding a fishing boat in place on a calm lake, close-up of the motor head",),
    "braid": ("Loose coils of green braided fishing line on wet dark wood, woven texture in extreme close-up", "Braided fishing line running through a rod guide with tiny water drops on it, macro photo", "Two spools of braided fishing line, yellow and dark green, on a boat bench, close-up"),
    "spoon": ("Three metal spoon lures of different colours on a mossy stone, close-up", "Silver spoon lure flashing in a sunbeam in green water, close-up underwater photo"),
    "spinner": ("Three spinner lures with silver and brass oval blades on a wet dark stone, close-up", "Spinner lure with a silver blade hanging on a line above the water, water drops on the metal, close-up"),
    "lure": (("Several colourful fishing lures hanging in a row above a wooden boat bench, close-up", "fishing lures"), "Silver fishing lure on a line in dark green water, light from above, close-up"),
    "rig": ("Fishing rig with a hook, a swivel and a sinker lying on wet river pebbles, close-up", "Fishing rig hanging in clear water near the bottom, hook and sinker visible, underwater photo", ("Several ready fishing rigs wound on foam holders in an open box, close-up", "fishing rigs")),
    "guides": ("Row of rod guide rings along a rod blank seen from the handle to the tip, macro photo", "Thin fishing line and water drops in a ceramic rod guide ring, extreme close-up"),
    "line": ("Clear monofilament fishing line stretched tight with water drops along it, macro photo", "Two spools of clear monofilament fishing line on a wooden boat bench, close-up"),
    "boilie": ("Round carp boilies of different colours scattered on wet grass by a lake, close-up", "Single round boilie on a carp hair rig lying on a lake bottom, close-up underwater photo"),
    "sinker": ("Heavy metal fishing sinker lying on a sandy river bottom in a light cloud of silt, underwater photo", "Handful of round and pear-shaped fishing sinkers in an open metal box, close-up"),
    "leader": ("Coiled steel wire leader with a snap on a wooden board, extreme close-up", "Thin steel wire leader in front of a metal lure in clear water, close-up"),
    "fluoro": ("Almost invisible fluorocarbon fishing line under water with a small bright hook at its end, close-up", "Transparent fluorocarbon line coiled on a dark stone, macro photo"),
    "knot": ("Wet neat fishing knot being pulled tight, extreme macro photo", "Tight fishing knot joining two lines on a dark background, extreme macro photo"),
    "baitcaster": ("Low-profile baitcasting reel lying on a wet boat deck, close-up", "Baitcasting reel with braided line and drops of water, side close-up"),
    "drag": ("Hand turning the drag knob of a spinning reel, extreme close-up, face not visible",),
    "dragwashers": ("Opened front drag of a fishing reel, thin round washers laid out in a row on dark wood, macro photo", "Round dark carbon drag washers on a fingertip above an opened reel spool, macro photo"),
    "feederbasket": ("Open wire feeder basket packed with moist groundbait lying on a wet towel beside a feeder rod, close-up", "Wire feeder basket sinking in green water, crumbs of groundbait falling out of it, close-up underwater photo"),
    "bulletfeeder": ("Three bullet-shaped feeders with heavy metal noses on wet river stones, close-up",),
    "flatfeeder": ("Flat method feeder lying on a river bottom, groundbait crumbling around a small bait, close-up underwater photo",),
    "topwater": ("Red-and-white popper lure lying on calm water at sunrise, rings around it, close-up", "Popper lure throwing drops of water from its cupped face, close-up at water level"),
    "fly": (("Row of small hand-tied fishing flies in an open wooden box, close-up", "artificial flies"), ("Tiny dry fly standing on the water surface, macro photo", "dry fly")),
    "streamer": ("Pike streamer fly of white and green fibres moving in clear water, close-up underwater photo",),
    "flyline": (("Loop of bright fly line unrolling in the air above a mountain river", "loop of fly line"), ("Coils of yellow fly line on the surface of a clear stream, close-up", "yellow fly line")),
    "hooklength": (("Several ready hook links with small hooks wound on a foam holder, close-up", "hook links"), "Small hook on a thin transparent leader hanging in clear water, close-up"),
    "shockleader": ("Thick transparent leader and thin green braid side by side on a wooden board, extreme close-up", ("Long neat knot between a thick leader and a thin braided line passing a rod guide, macro photo", "knot and thick leader")),
    "tungstenjig": (("Three tiny tungsten ice jigs of different colours on a piece of ice, macro photo", "tiny jigs"), "Tiny golden ice-fishing jig hanging on a thin line in dark water, macro photo"),
    "float": (("Three colourful fishing floats on a wet wooden board, close-up", "fishing floats"), ("Thin orange float tip standing in dark calm water, macro photo", "float tip")),
    "balancer": ("Ice-fishing balancer lure lying on snow beside a hole, close-up",),
    "splitring": ("Several small steel split rings on dark slate, extreme macro photo",),
    "propeller": ("Stainless steel boat propeller above the water, drops falling from its blades, close-up", "Small boat propeller turning in clear green water, close-up"),
    "battery": ("Two marine batteries with thick red and black cables in a boat hatch, close-up", ("Fuse box and cables under the console of a fishing boat, close-up", "boat wiring")),
    "net": ("Landing net leaning on a wooden pier, water drops on the mesh, close-up", "Empty landing net held over calm lake water, close-up"),
    # насадки и прикормки
    "grain": (("Steaming pot of boiled wheat and corn for fishing bait on a river bank, close-up", "boiled grain"), ("Handful of boiled hemp seeds and peas above a bucket, close-up", "boiled seeds")),
    "hemp": ("Handful of dark shiny hemp seeds above a bucket of groundbait, close-up", "Pan of roasted hemp seeds on a wooden table, thin smoke above it, close-up"),
    "bloodworm": ("Pinch of bright red bloodworm larvae on wet newspaper, macro photo", ("Red bloodworm larva wriggling on dark lake mud, macro underwater photo", "red bloodworm")),
    "sweet": (("Jar of thick dark beet molasses with a wooden spoon beside groundbait, close-up", "dark molasses"), "Thick syrup dripping from a spoon onto corn bait, macro photo"),
    "protein": (("Bowl of brown fish meal with eggs and a wooden spoon for making carp baits, close-up", "bowl of fish meal"), ("Hands rolling small round dough balls for carp bait on a wooden board, close-up, face not visible", "round dough balls")),
    "corn": (("Open can of sweet corn beside a fishing hook on a wooden pier, close-up", "sweet corn"), ("Swollen fermented corn kernels in a jar of cloudy water, close-up", "corn in a jar")),
    "pva": (("Water-soluble mesh stick with pellets beside a carp rig on wet grass, close-up", "mesh bait stick"), ("Small transparent dissolving bag with bait crumbs sinking in green water, close-up underwater photo", "dissolving bait bag")),
    "spice": (("Cloves of garlic and red chilli peppers beside a bowl of round carp baits, close-up", "garlic and chilli"), ("Small heaps of ground spices on a wooden board beside groundbait, close-up", "ground spices")),
    "salt": (("Hand throwing coarse salt into a bucket of boiled corn, close-up, face not visible", "coarse salt"), ("Large grey salt crystals on dark wood, macro photo", "salt crystals")),
    "oil": (("Drops of golden fish oil floating on water, macro photo", "drops of oil"), "Golden oil soaking into brown fishing pellets, close-up"),
    "dye": (("Fluorescent pink and yellow carp baits glowing on a dark lake bottom, close-up underwater photo", "fluorescent baits"), ("Cloud of bright yellow dye spreading around a round bait in clear water, close-up", "cloud of colour")),
    "worm": ("Open tin can with earthworms and dark soil on a wooden pier, close-up",),
    "mollusc": (("Large freshwater mussel half buried in river sand, close-up underwater photo", "mussel"), ("Pond snails on green water plants, close-up underwater photo", "snails")),
    "greenmussel": ("Open green-lipped mussel shells and round carp baits on a wooden board, close-up",),
    "crayfish": ("Crayfish hiding under a stone, claws forward, underwater close-up",),
    "insect": (("Green beetle that has fallen from a branch floating on calm river water, macro photo", "beetle on the water"), ("Caddisfly resting on a wet stone by a stream, macro photo", "caddisfly")),
    "mayfly": (("Cloud of mayflies above a river at sunset, close-up", "mayflies"), "Mayfly with long tail threads on a reed stem above the water, macro photo"),
    # лёд и зима
    "ice": ("Underwater view of a lake under thick ice, pale blue light coming through cracks and air bubbles frozen in the ice", "Dark winter water under a solid white ice ceiling, faint light from one side, underwater view", "Underwater view of a frozen river, lower side of thick ice above and a sandy bottom in dim blue light", "Underwater view along the lower side of clear ice with frozen leaves and white bubbles in it, green dim water below", "Reeds standing in dark winter water under a sheet of ice, dim daylight through the ice, underwater view"),
    "ice_hole": ("Fresh round fishing hole in clear ice, slush beside it, dark water inside, view from above", ("Row of drilled holes in the snow-covered ice of a lake on a frosty morning", "ice holes")),
    "ice_top": ("Smooth dark ice of a frozen lake with a long crack and a little snow, view from above", "Clear lake ice with white air bubbles and thin cracks, close-up from above"),
    "spring_ice": (("Rotten grey spring ice breaking away from a lake shore, open water beside it", "breaking spring ice"),),
    "snow": ("Heavy snowfall over a dark river, white banks and bare trees",),
    "frost": ("Frozen grass and thin ice along a river bank on a frosty dawn, steam over the water",),
    # погода и небо
    "wind": (("Wind-driven ripples and foam lines on a grey lake, reeds bending to one side", "ripples on the water"), ("Rough water hitting a stony lake shore on a windy day, spray in the air", "rough water and spray"), "Short steep waves on a wide reservoir under fast clouds, white crests"),
    "ripples": ("Light breeze ripples running over a dark lake surface, view from the shore",),
    "rain": ("Rain falling on a river, circles from drops all over the water, wet reeds in front", "Rain falling on a lake, wet wooden pier in the foreground, grey sky"),
    "storm": (("Black storm clouds rolling over a wide river, first gusts of wind on the water", "storm clouds"), "Distant lightning behind a dark forest lake at dusk"),
    "cloud": (("Grey overcast sky above a wide calm river", "overcast sky"), ("Shadow of a large cloud moving over a bright lake", "cloud shadow on the water")),
    "fog": ("River bank disappearing in white morning fog, still water in front", ("Thin mist curling over dark lake water at sunrise", "mist over the water")),
    "moon": ("Full moon rising over a dark forest lake, silver light on small waves", ("Half moon above a quiet river at night, thin mist over the water", "moon")),
    "night": (("Dark lake at night under a starry sky, black shore line", "starry night sky"), "Fishing pier at night, black water, stars above the forest"),
    "heat": ("Dry cracked shore of a shallow lake under a hot white sun", "Hot air shimmering over a glittering summer lake at noon under a blazing sun, yellow dry grass on the shore"),
    "pressure": ("Old brass barometer lying on a fishing box by a lake, needle in sharp focus, grey clouds above",),
    "cold": ("Small thermometer hanging on a string in clear lake water, close-up",),
    "magnet": ("Compass lying on a boat bench, needle in sharp focus, lake behind, close-up", ("Night sky with green aurora over a dark sea", "green aurora")),
    "autumn": (("Misty autumn lake with orange and red trees reflected in the water", "autumn trees"), "Golden autumn leaves drifting past a wooden pier on a slow river"),
    "spring": (("Spring river with yellow willow catkins above the water", "willow catkins"), ("Last snow on a river bank, dark open water and first green grass", "last snow and green grass")),
    "calm": (("Glass-smooth evening lake reflecting trees and sky, one small ring on the water", "smooth water"), ("Water strider standing on the smooth surface of a quiet pond, close-up", "smooth water surface")),
    "light": ("Underwater view of a lake near the surface, shafts of sunlight slanting down through green water", ("Net of sunlight patterns moving over a sandy lake bottom, underwater view", "sunlight patterns")),
    "snell": ("Underwater view upwards from the bottom of a lake: round bright circle of sky on the surface, everything around it dark green",),
    "shade": (("Shade of a big willow on a sunny river surface, sharp border between light and shadow", "border of shadow"),),
    "holeview": ("Round shining ice hole seen from below in dark water, thin rays of light around it",),
    # водоём и дно
    "current": ("Fast smooth river current bending around a lone boulder", "Wide river from a low bank, stream lines and small eddies on the surface", "Clear river current pulling long green water plants, view from the bank"),
    "weeds": ("Long ribbon-like water plants waving in the current, sun rays from above, underwater view", ("Edge of a thick underwater weed bed next to open clear water, underwater view", "weed bed"), ("Round lily leaves on the water surface seen from below, stems going down into green water, underwater view", "lily leaves and stems")),
    "deep": (("Steep underwater drop-off, stones on the edge and dark blue depth below", "steep drop-off"), ("Dark river hole seen from its edge, dim greenish light from above, underwater view", "dark river hole")),
    "mud": ("Dark silty lake bottom with old leaves and thin trails on the mud, underwater view", ("Cloud of fine silt rising from a muddy river bottom, underwater view", "cloud of silt")),
    "thermo": (("Underwater view of a lake: sunlit green water above, a hazy boundary and cold dark blue water below", "boundary between green and dark blue water"), "Side view of deep lake water where warm light water sharply turns into dark cold water, two layers, underwater photo"),
    "rocks": ("Round boulders covered with short green algae in a clear river, underwater view", ("Stony river bottom with one big rock breaking the current, underwater view", "big rock")),
    "turbid": (("Cloudy yellow-brown river water after rain, thin light from above, underwater view", "cloudy brown water"), ("Clouds of clay drifting through greenish river water, underwater view, low visibility", "clouds of clay")),
    "whirl": (("Two river currents meeting behind a headland, slow eddies turning on the surface", "eddies"), ("Eddy behind a big rock in a river, foam circling on the water", "eddy")),
    "snag": (("Fallen tree with bare branches lying on a river bottom, greenish water, underwater view", "sunken tree"), ("Tangle of old roots and logs on a dark lake bottom, underwater view", "sunken logs")),
    "rapids": (("Shallow stony river riffle with sparkling broken water", "sparkling riffle"), ("Small waterfall falling into a deep green river pool, foam below", "waterfall")),
    "dam": (("Open gates of a river dam, foaming water below, spray in the air", "dam gates"), "Long concrete dam seen from the river below, white water at its foot"),
    "spring_water": ("Cold spring bubbling up through white sand on a river bottom, underwater view", "Clear spring water welling up between stones under water and moving grains of sand, close-up"),
    "bloom": (("Thick green algae film on lake water near the shore, close-up", "green algae film"), ("Green lake water with streaks of algae along a reedy shore, view from above", "green algae")),
    "shallow": ("Warm clear shallow water over pale sand with small shells, underwater view", "Shallow bay of a lake, sunlit bottom with short grass, underwater view"),
    "bubbles": ("Chain of silver air bubbles rising from a dark lake bottom, underwater view", "Fine air bubbles spreading below a rippled water surface, underwater view looking up"),
    "sand": (("Low sand ridges made by the current on a river bottom, underwater view", "sand ridges"), ("Pale sandy bottom with sun patterns and a few shells, underwater view", "sandy bottom")),
    "peat": ("Dark brown bog lake with floating moss along its edge and thin pines behind", ("Glass of tea-coloured lake water held above a dark forest lake, close-up", "tea-coloured water")),
    "bridge": ("River swirling around a wide concrete bridge pier, view from the bank", ("Old stone bridge pillars in a calm river, their shadows on the water", "bridge pillars")),
    "plankton": (("Several transparent water fleas in green water, macro photo", "water fleas"), ("Tiny zooplankton drifting in a beam of light in dark water, macro underwater photo", "plankton in the light")),
    "clear": ("Clear lake water with every stone visible on the bottom, underwater view", ("Transparent blue-green river water over pale stones, underwater view", "transparent water")),
    "flood": (("Flooded river meadow in spring, trees standing in brown water", "flooded meadow"), ("Swollen brown river carrying branches past flooded bushes", "swollen river")),
    "halocline": (("River water mixing with salty sea water, blurred shimmering streaks, underwater view", "shimmering streaks"),),
    "clay": ("High yellow clay river bank with fresh slides above brown water",),
    "overhang": ("Willow branches touching the surface of a calm river, view from the water",),
    "reeds": ("Edge of a reed bed and open water in evening light",),
    "front": (("Two rivers joining: clear green water beside muddy brown water, sharp border, view from a high bank", "border between clear and muddy water"),),
    "lamp": (("Beam of a headlamp falling on dark lake water and reeds at night", "beam of light"), ("Fishing lantern glowing on a pebble shore at night", "lantern")),
    "clothes": (("Warm fishing jacket with drops of water rolling off the fabric, macro photo", "wet jacket fabric"), ("Rubber boots standing on a wet wooden pier by a lake, close-up", "rubber boots")),
    "dawn": (("Red sun rising behind a misty river, black reeds in front", "rising sun"),),
    "frog": ("Two green frogs on a mossy log at the edge of a pond, close-up",),
    "ash": (("Grey ash and burnt pine needles floating on lake water, close-up", "grey ash on the water"),),
    "gulls": ("Flock of seagulls circling low over a wide river, one bird touching the water",),
    "glowstick": (("Tiny green light of a glow stick on a rod tip against a dark night lake", "green light on the rod tip"),),
    "sponge": ("Bright green freshwater sponge on a stone under water, tiny pores visible, macro photo",),
    "tuna": ("Several tuna speeding through sunlit blue sea water, side view",),
    "shark": ("Shark swimming slowly above a sandy sea bottom, side view of the whole body, blue light from above",),
    "bioglow": ("Small waves glowing blue on a dark sea shore at night",),
    "livebait": ("Several small silver fish in a clear glass jar on a wooden pier, close-up",),
    "icetent": ("Winter fishing tent glowing from inside at dusk on a frozen lake", "Orange cube-shaped winter tent on lake ice, snow drifts around it, sunny frosty day"),
    "maggot": ("Handful of white maggots with sawdust above an open bait box, macro photo",),
    "snakehead": ("Snakehead fish with a long dark spotted body among green water plants, wide flat head, side view of the whole fish, underwater photo",),
    "tenkara": ("Slim telescopic fishing rod with a thin line tied straight to its tip, no reel, stones of a mountain stream behind, close-up",),
    "kwok": ("Carved curved wooden stick lying on the edge of a boat above dark river water, close-up",),
    "glasses": ("Polarized sunglasses lying on a tackle box, lake reflected in the lenses, close-up",),
    "foamfish": ("Three foam-rubber fish-shaped lures of different colours on a wooden board, close-up",),
    "dew": ("Spider web with dew drops between reeds at sunrise, close-up",),
    "rainbow_oil": (("Rainbow oil film spreading on dark river water beside reeds, close-up", "oil film on the water"),),
    "pole": ("Several long pole rods lying on rollers on a canal bank, close-up of their thin tips",),
    "zebramussel": ("Zebra mussels covering a sunken branch in clear lake water, close-up underwater photo", "Old metal anchor overgrown with small striped zebra mussels on a lake bottom, close-up underwater photo"),
    "flounder": ("Flounder half hidden in sand, two raised eyes and the outline of its flat body visible, underwater photo",),
    "beaver": (("Beaver lodge of sticks on a quiet forest pond, gnawed tree trunk in front", "beaver lodge"), "Fresh beaver dam with water running over the branches, green forest behind"),
    "oxbow": (("Old river bend cut off from the river, green duckweed and lilies on still water", "lilies on still water"),),
    "tipup": ("Row of ice-fishing tip-ups with red flags on a snowy lake, one flag raised",),
    "citylight": ("Orange street lamps reflected in a dark city river, bridge with lights behind",),
    "waders": ("Fishing waders and wading boots on river stones after fishing, water drops on the fabric, close-up",),
    # рыба: {fish} — вид из поста
    "fishany": ("Side view of a whole {fish} above a stony bottom in clear water", "Side view of a whole {fish} near green water plants in soft daylight", "Side view of a whole {fish} in quiet river water, sunlight from above on its back"),
    "strike": ("Side view of a whole {fish} attacking near the water surface, swirling water around it", "Side view of a whole {fish} speeding out of green water plants with its mouth open", "Side view of a whole {fish} chasing prey above a stony bottom, swirl of water behind its tail"),
    "school": (("Several {fish} swimming in one direction over a sandy bottom, side view, the nearest fish whole and large in the frame", "the nearest fish and its school"), "Several {fish} below the water surface in sunlight, side view, the nearest fish whole and sharp, the others behind it"),
    "eye": ("Extreme close-up of the eye and cheek of a {fish}, side view", "Side view of the head of a {fish} in dim greenish water, light reflecting in its eye"),
    "scales": ("Close side view of the middle of the body of a {fish}, skin pattern and scales in very sharp detail", "Side view of a whole {fish} in a sunbeam, light shining on its scales"),
    "nose": ("Close side view of the head of a {fish} just above a sandy bottom, small cloud of silt near its nostrils", "Close side view of the head of a {fish} near a small piece of bait on the bottom, nostrils clearly visible"),
    "mouth": ("Close side view of the head of a {fish} sucking in a small piece of food, mouth wide open", "Close view of the head of a {fish} with its mouth open, lips and jaws in sharp focus"),
    "gills": ("Close side view of the head of a {fish}, gill cover open wide, red gill filaments in sharp focus", "Extreme close-up of the gill cover of a {fish}, thin red edge of the gills visible"),
    "fins": (("Side view of a whole {fish} holding still in the current, every fin clearly visible", "every fin"), "Side view of a whole {fish} turning in clear water, tail and fins spread"),
    "lateral": ("Close side view of the middle of the body of a {fish}, the dotted lateral line in very sharp focus", "Side view of a whole {fish} in clear current, its lateral line visible from the gill cover to the tail"),
    "ears": (("Side view of a whole {fish} in dark water, rings of sound waves on the water surface above it", "rings on the water"), "Side view of a whole {fish} near the bottom, circular ripples spreading through the water from one side"),
    "bladder": (("Side view of a whole {fish} standing still halfway between the bottom and the surface, sunlight from above", "fish standing still above the bottom"), ("Side view of a whole {fish} floating motionless beside a steep underwater slope", "motionless fish")),
    "feed": ("Side view of a whole {fish} picking food from a sandy bottom, head down", "Side view of a whole {fish} searching for food among stones and weeds on the bottom, head down"),
    "sleep": ("Side view of a whole {fish} lying still beside a sunken branch on the bottom, dim light", "Side view of a whole {fish} resting motionless in a quiet hollow of the lake bottom, dark cold water"),
    "fight": ("A hooked {fish} turning at the water surface near a boat, splashes, tight fishing line", "A {fish} pulled up to the water surface on a tight fishing line, head above the water, drops flying"),
    "jump": ("A {fish} leaping above a calm river, water drops around it, splash below",),
    "migrate": ("Side view of a whole {fish} swimming upstream over a stony river bed in fast clear water",),
    "electro": ("Side view of a whole {fish} at the dark river bottom at night, faint blue glowing lines around its head",),
    "whiskers": ("Extreme close-up of the barbels at the mouth of a {fish}, side view",),
    "pillar": ("Side view of a whole {fish} resting at the foot of a stone bridge pier in dark green river water, soft light from above",),
    "guard": ("Side view of a whole {fish} hovering just above a shallow pit with tiny pale eggs on a clear stony bottom",),
    "brightbait": ("Side view of a whole {fish} swimming up to a small bright yellow bait ball just above a sandy bottom in clear water",),
    "breadrise": ("Side view of a whole {fish} rising through green water to a bread crust floating on the surface, rings on the water",),
    "surfacefeed": ("Side view of a whole {fish} rising to an insect on the water surface under hanging branches, rings on the water",),
    "spawn": ("Ribbons and clusters of small fish eggs on flooded grass stems in clear shallow water, close-up underwater photo", "Small round pale yellow fish eggs on willow roots under water, macro photo"),
    "fry": ("Cloud of tiny transparent fish fry near green reeds under the water surface, underwater photo", "Dozens of tiny fish fry above a sandy bottom in warm shallow water, close-up underwater photo"),
    # шутки
    "angler": (("Folding chair, bucket and two fishing rods on a quiet lake shore in the morning", "fishing rods on the shore"), ("Fishing rod on a forked stick above a calm pond, float on the water", "fishing rod and float"), "Old wooden pier with a fishing bag and a rod, evening light on the lake"),
    "phone": ("Smartphone in a wet plastic bag on a boat bench, close-up", "Smartphone lying on grass beside a fishing reel, dark screen, morning dew, close-up"),
    "calendar": ("Desk calendar and a small fishing float on a kitchen table, no readable text, close-up",),
    "tea": (("Open thermos and two enamel mugs on a tree stump by a river, steam rising", "thermos and steaming mugs"), ("Hands holding a hot mug of tea above a misty lake, close-up, face not visible", "hot mug of tea")),
    "box": ("Small transparent tackle box with colourful lures in rows, close-up", "Old wooden fishing box with a strap on a river bank, close-up"),
    "bucket": ("White plastic bucket with clear water on grass by a pond, no fish inside, close-up",),
    "chair": ("Folding chair with a warm blanket on a misty river bank at dawn",),
    "cat": ("Ginger cat waiting on a wooden pier beside a fishing rod",),
    "garage": (("Garage wall covered with hanging fishing rods and landing nets", "wall of fishing rods"),),
    "hat": ("Straw fishing hat hanging on a reed-covered fence by a lake, close-up",),
    "parcel": ("Pile of small cardboard parcels on a doorstep, fishing lure sticking out of one of them, close-up",),
    "water": (("Slow river with green banks under a high summer sky, wide view", "slow river"),),
    # праздники
    "newyear": (("Two fishing rods decorated with a string of warm lights beside a frozen lake at night, snow falling", "string of warm lights"), ("Steaming mugs and tangerines on a small table by a snowy frozen lake at dusk, tiny fir branch with lights", "fir branch with lights"), ("Fir branch with small glass balls and an old fishing float on fresh snow, macro photo", "fir branch and float"), ("Snow-covered wooden pier on a frozen lake at blue dusk, warm lantern and a small fir tree", "warm lantern and fir tree")),
    "fisherday": (("Fishing rods, straw hat and a wicker basket on a green river bank on a sunny summer morning", "fishing rods and a straw hat"), ("Wooden boat with two fishing rods among water lilies on a quiet summer lake", "boat with fishing rods"), ("Red and white float on golden evening water, reeds and low summer sun", "float on golden water"), ("Bouquet of field flowers beside a fishing reel on a wooden pier, summer lake behind, close-up", "field flowers and a reel")),
    "dough": ("Ball of soft bread dough bait on a wet cloth beside a fishing hook, close-up",),
    "spinnerbait": ("Spinnerbait with two shiny blades and a white skirt lying on a wet boat deck, close-up",),
    "bite_alarm": ("Two electronic bite alarms with blue lights holding carp rods by a lake at dusk, close-up",),
    "archerfish": ("Silver archerfish with black bars spitting a thin jet of water at a fly on a twig, side view at the water surface",),
    "electriceel": ("Long dark brown electric eel with a flat head and orange throat resting on a muddy river bottom, side view underwater",),
    "alarm": ("Old alarm clock standing on a tackle box beside a thermos before dawn, close-up",),
    "trunk": ("Fishing rods, a folding chair and buckets stacked in an open car trunk at a lake shore at dawn",),
    "handscale": ("Digital hand fishing scale with a metal hook lying on a wooden pier beside a landing net, close-up",),
    "tape": ("Yellow measuring tape stretched across a wooden pier next to a fishing rod, close-up",),
    "sandwich": ("Thick sandwich with ham and cucumber on a wooden pier beside a thermos, close-up",),
    "mosquito": ("Mosquito on the brim of a fishing hat at dusk, macro photo, lake blurred behind",),
    "duck": ("Pair of wild ducks on a quiet lake near green reeds, a red fishing float beside them",),
    "heron": ("Grey heron walking slowly through shallow river water in morning mist",),
    "dog": (("Small dog sitting on a wooden pier beside a fishing rod, looking at the float", "dog beside a fishing rod"),),
    "campfire": ("Fish soup steaming in a black pot over a campfire by a lake at night",),
    "fryingpan": ("Clean empty frying pan lying on the grass beside a landing net by a river, close-up",),
    "backpack": ("Overstuffed green fishing backpack with a folding chair strapped to it standing on a river bank",),
    "sofa": ("Fishing rod lying across a home sofa next to a warm blanket, snow outside the window",),
    "umbrella": ("Large green fishing umbrella and an empty folding chair under it on a lake shore in heavy rain",),
    "snowman": (("Snowman with a bucket on its head standing beside an ice-fishing hole on a frozen lake", "snowman beside the ice hole"),),
    "auger": ("Ice auger drilling into thick clear ice, spiral of white ice chips around the blades, close-up, face not visible",),
    "shuga": ("Round pieces of slush ice floating along a snowy river bank on a frosty morning",),
    "icerod": ("Small ice-fishing rod with a reel lying on the snow beside a fishing hole, close-up",),
    "reeds_ice": ("Dry reed stems standing through thin clear ice near a snowy shore, close-up",),
    "foam": ("White foam gathered in long lines along a windy lake shore",),
    "claybait": (("Hands pressing grey clay and groundbait into a ball above a bucket, close-up, face not visible", "clay ball"),),
    "undercut": ("Dark hollow under an overhanging river bank, tree roots and grass hanging into slow water, view from the water",),
    "cliff": ("Steep grey rock wall going straight down into calm deep river water",),
    "baitboat": ("Small remote-controlled bait boat dropping bait from its open hopper on a lake, close-up",),
    "ants": ("Line of black ants walking along a wooden board beside a few grains of groundbait, macro photo",),
    "train": ("Train passing along a river bank at sunset, its reflection trembling in the water",),
    "ship": (("Loaded river barge passing close to the shore, long white wave behind it", "river barge"),),
    "cows": ("Several cows drinking at the edge of a quiet river, hoof prints in the mud",),
    "boot": ("Old rubber boot full of water lying on a river shore, fishing line caught on it, close-up",),
    "branch": ("Long wet snag with green algae pulled to the shore on a fishing line, close-up",),
    "picnic": (("Folding table with grilled meat and a loudspeaker on a lake shore in summer", "picnic table with a loudspeaker"),),
    "lureintree": ("Bright fishing lure caught in the leaves of a willow above a river, line hanging down, close-up",),
    "swimbait": ("Jointed hard fishing lure with four segments, painted like a real fish, lying on a wet wooden pier, close-up",),
    "softcraw": ("Two soft plastic crayfish-shaped fishing lures with big claws on a wet stone, close-up",),
    "mandula": ("Colourful jointed foam fishing lure of three cylinders with treble hooks lying on a wet stone, close-up",),
    "rustyhook": ("Old rusty treble fishing hook on a wooden board, orange rust stains around it, extreme macro photo",),
    "kevlar": ("Several thin yellow aramid cord leaders coiled on a wet stone, small steel snaps on their ends, macro photo",),
    "pinkline": ("Fishing reel spool filled with thin pink line on a wooden pier, close-up",),
    "markerline": ("Fingers colouring the end of a bright green braided fishing line with a black marker pen, macro photo, face not visible",),
    "lureknocker": ("Round lead weight with steel wire loops hanging on a thick cord above river water, close-up",),
    "markerfloat": ("Tall marker float with an orange top lying beside a rod and a spool of braided line on wet grass, close-up",),
    "downrigger": ("Round lead downrigger ball hanging on a steel cable above the water beside a fishing boat, close-up",),
    "makukha": ("Cubes of pressed sunflower seed cake tied to a carp rig on a wet wooden board, close-up", "Round pressed sunflower seed cake broken in half beside a bucket on a lake shore, close-up"),
    "salmoneggs": ("Orange salmon eggs with light shining through them between wet stones in shallow clear water, macro photo",),
    "caddis": ("Caddisfly larva in a case of small twigs crawling on a mossy stone in a stream, underwater macro photo",),
    "wadingboots": ("Pair of wading boots with grey felt soles drying on a wooden fence by a river, soles in sharp focus, close-up",),
    "carpmat": ("Unfolded padded carp mat with raised sides beside a landing net at a lake, close-up",),
    "iceclaws": ("Ice safety picks with orange handles hanging on a cord over the collar of a winter jacket, close-up, face not visible",),
    "icechisel": ("Iron ice chisel lying on snow-covered ice beside a freshly cut hole, close-up",),
    "iceskimmer": ("Metal ice skimmer full of wet ice pieces lying beside a round fishing hole in the snow, close-up",),
    "reelseat": ("Foot of a spinning reel clamped in the metal reel seat of a rod, lock ring in sharp focus, close-up",),
    "darksoft": ("Brown and green translucent soft plastic fishing lures spread on a wooden board, light shining through them, close-up",),
    "superglue": ("Drop of clear glue hanging from a small tube above a tight fishing knot, macro photo",),
}
_LIGHT = ("warm low evening light", "soft light of an overcast day", "fresh early morning light", "clear bright daylight")
_LIT = re.compile(r"night|dark|dim|sun|dawn|light|glow|moon|sunrise|morning|evening|underwater|\bwater,|bottom, under", re.I)

def pick_of(text, k, salt=""): return zlib.crc32((salt + (text or "")).encode("utf-8")) % k
RECENT_POSTS = 20    # на сколько последних постов смотреть, чтобы картинки не повторялись
RECENT = []      # промпты последних постов, от старых к новым (заполняет do_post): одинаковые картинки не должны идти близко друг к другу
def last_seen(fragment):
    """Место последней картинки с этой фразой среди недавних; -1 — недавно не было."""
    return max((i for i, p in enumerate(RECENT) if fragment in p), default=-1)
def views(key, lead, word):
    """Все варианты картинки для темы: [(первая фраза, что должно быть видно), …]."""
    return [(lead, word)] + [v if isinstance(v, tuple) else (v, word) for v in ALT_LEADS.get(key, ())]
def vary(key, lead, word, text):
    """Вариант картинки зависит от текста поста (при повторном запуске — тот же). Если такая же картинка недавно выходила, берётся следующий, а если выходили все — самый давний."""
    vs = views(key, lead, word); k = pick_of(text, len(vs)); vs = vs[k:] + vs[:k]
    return vs[0] if not RECENT or len(vs) == 1 else min(vs, key=lambda v: last_seen(v[0]))
def setting(kind, lead, text):
    """Короткая добавка: свет для снимков предметов. Только если первая фраза сама его не задаёт."""
    if kind == "thing" and not _LIT.search(lead): return f" Light: {_LIGHT[pick_of(text, 4, 'l')]}."
    return ""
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
    if SCENE_OF.get(text) in _BY_KEY: k, kind, lead, word = _BY_KEY[SCENE_OF[text]]; return (k, kind, *vary(k, lead, word, text), True)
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
    return (r[0], r[1], *vary(r[0], r[2], r[3], text), inhead)

# Если вид в посте не назван, рыба выбирается по смыслу поста и чередуется, чтобы на всех картинках не была одна и та же.
_ANY_HUNTER = ("northern pike", "perch", "zander")
_ANY_PEACE = ("roach", "crucian carp", "common carp", "bream", "perch")
_ANY_BY_KEY = {"strike": _ANY_HUNTER, "whiskers": ("common carp", "wels catfish"), "electro": ("wels catfish", "sturgeon"), "ears": ("roach", "crucian carp", "common carp", "bream"),
               "migrate": ("roach", "bream", "asp"), "jump": ("common carp", "asp"), "school": ("roach", "bream", "perch")}
def fish_for(text, key=None):
    """Рыба для картинки: первая названная в посте; если вид не назван — подходящая по смыслу (хищник или мирная), каждый раз реальный вид."""
    sp = find_terms(SPECIES, text, 1)
    if sp: return sp, True
    t = text or ""; hunter = re.search(r"\bхижак|\bхижа\b|\bхижі|\bприманк|\bблешн|\bвоблер|\bпоппер|\bджиг|\bвертушк|\bтвістер|\bспінінг|\bбалансир|\bжерлиц|\bсилікон", t, re.I); carp = re.search(r"\bкороп|\bкарпф?іш|\bбойл", t, re.I)
    pool = _ANY_HUNTER if hunter else ("common carp",) if carp else _ANY_BY_KEY.get(key, _ANY_PEACE)
    en = pool[pick_of(t, len(pool), "f")]
    return [(en, en)], False

def compose(text, scene, rubric=""):
    """Описание картинки без рыбы: 1) главное поста, 2) сцена «сценариста», 3) напоминание о главном."""
    ms = main_scene(text); rest = scrub_fish(scene or "")
    if not ms: return (rest + ("" if "photo" in rest.lower() else f", {STYLE}")) if len(rest) > 25 else rubric_prompt(rubric)
    key, kind, lead, word, _ = ms
    if "{fish}" in lead: return fish_look(text, key if key in FISH_VIEW else "fishany", "")[3]      # пост о рыбе, а снимка нет: только вода
    return lead + "." + (f" Scene: {rest}." if rest else "") + setting(kind, lead, text) + f" Most important: {word} clearly visible in the picture."

def scrub_fish(p):
    """Убирает из описания сцены названия всех рыб и «стаи рыб»: рыбу модель не рисует."""
    if not p: return ""
    scene = p; names = {e for _, e, _ in SPECIES} | set(OTHER_FISH); ADJ = r"(?:(?:small|large|big|huge|young|little|european|northern|common|striped|silver|golden)\s+){0,2}"
    for w in sorted(names, key=len, reverse=True):
        W = re.escape(w)
        scene = re.sub(r"\b(?:an?\s+|the\s+)?" + ADJ + W + r"-(?:like|shaped)(?:\s+fish(?:es)?)?", " ", scene, flags=re.I)        # «pike-like fish»
        scene = re.sub(r"(?:\s*,|\s+and|\s+with|\s+or)\s+(?:an?\s+|the\s+|two\s+|several\s+)?" + ADJ + W + r"(?:es|s)?\b", " ", scene, flags=re.I)   # «… and a perch»
        scene = re.sub(r"\b(?:an?\s+|the\s+)?" + ADJ + W + r"(?:es|s)?\b(?:\s+(?:and|with)\b)?", " ", scene, flags=re.I)
    scene = re.sub(r"\b(?:with\s+|and\s+)?(?:a\s+)?(?:school|shoal|group|swarm)\s+of\s+(?:small\s+|tiny\s+)?fish(?:es)?\b", " ", scene, flags=re.I)
    scene = re.sub(r"\b(?:with\s+|and\s+)?(?:an?\s+|the\s+)?(?:single|one|other|small|tiny|baitfish|little|big|large)\s+fish(?:es)?(?:\s+(?:nearby|around|in the distance|in the background))?\b", " ", scene, flags=re.I)
    scene = re.sub(r"\b(?:an?\s+|the\s+)?fish(?:es)?\b(?!\s*(?:finder|scale|net|-))", " ", scene, flags=re.I)                 # просто «a fish»; эхолот (fish finder) остаётся
    scene = re.sub(r"\s+([,.])", r"\1", re.sub(r"\s{2,}", " ", scene)).strip(" ,.")
    return re.sub(r"(?:,\s*){2,}", ", ", scene)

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

class Unsure(ApiError):
    """Запрос в Telegram ушёл целиком, а ответа нет: сообщение, скорее всего, вышло. Повторять нельзя, иначе подписчики увидят один пост дважды."""

# Запуск в GitHub ограничен 10 минутами, поэтому на описание и картинку есть общий срок (секунды от начала); остаток — на отправку в Telegram.
_T0 = [time.monotonic()]
BUDGET_TEXT, BUDGET_MAIN, BUDGET_ALL, BUDGET_SEND = 100, 300, 430, 540
def restart_clock(): _T0[0] = time.monotonic()
def time_left(budget): return _T0[0] + budget - time.monotonic()

def http(method, url, headers=None, data=None, timeout=120, tries=4, budget=None, once=False):
    """once — если запрос ушёл, а ответ потерялся, не повторять (Unsure). Не соединились или прислали код ошибки — повторяем как обычно."""
    delay = 2; limit = timeout
    for attempt in range(1, tries + 1):
        if budget is not None:
            timeout = min(limit, time_left(budget))
            if timeout < 5: raise ApiError(0, "не хватило времени на ответ")
        req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": UA, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            status = e.code
            try: body = e.read()
            except Exception: body = b""
            retry_after = None
            try: retry_after = json.loads(body).get("parameters", {}).get("retry_after")
            except Exception: pass
            if retry_after is None and e.headers.get("Retry-After", "").isdigit(): retry_after = int(e.headers["Retry-After"])
            if (status == 429 or status >= 500) and attempt < tries:
                sleep(min(retry_after or delay, 60)); delay *= 2; continue
            raise ApiError(status, body.decode("utf-8", "replace")[:600])
        except (OSError, hc.HTTPException) as e:                       # URLError — не удалось соединиться или отправить; остальное — ответ не дошёл
            if once and not isinstance(e, urllib.error.URLError): raise Unsure(0, f"ответ не пришёл ({type(e).__name__})")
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
    send = method.startswith("send"); to_channel = send and str((fields or {}).get("chat_id")) == env("CHANNEL_ID")
    _, raw, _ = http("POST", url, {"Content-Type": ct}, body, timeout=60, tries=tries, budget=BUDGET_SEND if to_channel else None, once=send)
    try: j = json.loads(raw)
    except ValueError: raise (Unsure if send else ApiError)(200, "непонятный ответ Telegram")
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
1477 1489 1493 1494 1496 1498 1501 1508 1510 1517 1527 1543 1547 1548 1559 1569 1574 1582 1592 1595 1599 1608 1613 1625 1641 1651 1657 1659 1663 1674 1680 2050 2116 2118 2140 2141 2142 2150 2160
2166 2167 2182 2199 2217 2241 2247 2248 2257 2260 2262 2280 2281 2286 2297 2300 2302 2306 2313 2317 2329 2346 2367 2370 2378 2395 2408 2411 2435
496 1193 1529 1572 1593 1601 2362 2416"""),
    "весна": ((301, 531), """49 105 114 169 194 334 345 403 408 409 425 432 480 499 565 591 616 696 751 780 828 829 930 933 949 960 1188 1194 1251 1310 1451 1491 1539 1544 1576 1597 1620 1638 1647 1676 1728 1732 1766 1851 1876
1922 1936 1966 1980 2003 2007 2024 2100 2132 2138 2165 2397"""),
    "лето": ((515, 915), """221 257 312 314 318 320 329 377 380 382 384 393 404 413 417 420 439 444 449 457 469 471 483 488 503 513 520 530 534 544 548 553 562 574 580 628 656 734 771 844 878 975 991 1015 1044 1051 1052 1055 1071
1089 1091 1102 1107 1123 1127 1142 1170 1183 1187 1202 1215 1219 1223 1238 1255 1260 1274 1282 1294 1295 1298 1307 1309 1323 1344 1472 1491 1549 1656 1751 1762 1776 1784 1790 1792 1793 1800 1808 1809
1813 1827 1828 1837 1856 1871 1879 1889 1896 1905 1911 1917 1932 1941 1947 1950 1952 1992 2000 2012 2039 2044
24 38 175 286 341 666 746 782 831 843 1103 1252 1375 1434 1513 1555 1586 1764 1847 2126 2209 2268 2285 2323 2333"""),
    "последний лёд": ((220, 331), ""), "первый лёд": ((1115, 1220), ""),
    "тепло": ((415, 1015), """16 29 41 56 57 128 145 161 163 190 272 287 289 440 519 560 568 629 634 665 673 911 916 986 994 1084 1131 1176 1245 1395 1467 1824 1840 1888 2004 2076 2161 2174 2184 2334 2348 2401"""),
    "осень": ((901, 1130), """37 109 232 300 356 390 470 500 527 528 572 596 682 776 825 937 998 1016 1027 1047 1062 1152 1180 1213 1270 1322 1386 1416 1438 1442 1463 1477 1561 1616 1643 1753 1760 1796 1884 1891 1899 1904 1920
2046 2113 2135 2139 2188 2222 2257 2265 2311 2359
887 1601 1964 2307"""),
}
SEASONS_HUMOR = {   # шутки с сезоном: выходят по пятницам в свою пору
    "лето": """2438 2440 2446 2467 2520 2548 2574 2585 2606 2625 2632 2649 2700 2725 2783 2784""",
    "зима": """2442 2443 2453 2466 2474 2483 2493 2499 2505 2508 2510 2516 2518 2529 2547 2552 2561 2568 2569 2581 2582 2584 2608 2614 2635 2637 2677 2679 2680 2687 2690 2691 2698 2701 2718 2726 2733 2749 2760 2761 2776 2778 2785 2803 2806""",
    "тепло": """2455 2459 2539 2558 2605 2642 2666 2695 2710 2716 2756 2764 2765 2772 2788 2802""",
    "весна": """2469 2521 2535 2617 2627 2633 2661 2663 2668 2715 2720 2774 2811""",
    "осень": """2486 2554 2563 2588 2611 2624 2660 2681 2702 2721 2723 2750""",
    "последний лёд": """2609 2692""",
    "первый лёд": """2658""",
}
for _k, _ns in SEASONS_HUMOR.items(): SEASONS[_k] = (SEASONS[_k][0], SEASONS[_k][1] + " " + _ns)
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
# Праздничные посты стоят в самом конце плана (рубрика «🎉 Свято») и выходят только в свой день — дату из столбца date. На порядок остальных постов не влияют:
# обычный пост просто выходит на следующий день. Викторина в праздник не выходит.
def is_holiday(row): return "Свято" in row["rubric"]
def holiday_for(plan, day): return next((r for r in plan if is_holiday(r) and r["date"] == day.isoformat()), None)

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
        inseason = lambda r: is_humor(r) and in_season(r["n"], day)
        special = lambda r: inseason(r) and r["n"] in _SEASON_OF                          # зимняя шутка зимой, летняя летом — через пятницу
        for fits in ((special, inseason, is_humor) if day.toordinal() // 7 % 2 else (inseason, is_humor)):
            got = from_held(fits)
            if got: return got
            row = next((r for r in plan[i:] if fits(r) and r["n"] not in used), None)
            if row: return res(row, i, held, used + [row["n"]])
    ready = lambda r: not is_humor(r) and in_season(r["n"], day)
    many = sum(1 for n in held if n in _SEASON_OF and ready(by[n])) > 25     # накопилось много отложенных к этому сезону — выпускаем чаще, чтобы они не остались на конец плана
    if day.toordinal() % (2 if many else 3) == 0:                      # отложенные к сезону — не чаще раза в два-три дня, чтобы не шли подряд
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
    "зима": "icebox winterspoon iceclaws icechisel iceskimmer holeview vaseline ice ice_hole ice_top auger icerod icetent tipup balancer tungstenjig reeds_ice shuga snow frost",
    "погода": "cirrus storm fog rain wind ripples cloud moon eclipse pressure heat dew mirage dust smoke",
    "приманки": "blacklure redlure darksoft scentspray spinner bladebait pilker tailspinner swimbait softcraw softworm mandula froglure flasher foampiece spiderkite wobbler softlure spoon topwater spinnerbait lure foamfish",
    "насадка": "tigernut bloodworm maggot worm corn boilie dough foamballs crust livebait pva",
    "прикормка": "pellets shrimp hemp makukha greenmussel groundbait grain salt spice oil sweet dye protein aroma claybait fruit baitboat",
    "снасті": "evagrip corkgrip reelseat superglue lipbalm linespray feathertreble rustyhook offsethook matchbox pole rodgrip kevlar pinkline markerline lureknocker dragwashers markerfloat floatpaint downrigger planer shellhook oldreel leader fluoro knot line braid hook sinker rig float drag reel baitcaster guides rod bite_alarm splitring shockleader hooklength",
    "спорядження": "waders wadingboots carpmat claywash greenled clothes lamp glowstick tent net glasses camera box tea soup knife",
    "ехолот": "sonar",
    "човен": "anchor inflatable metalboat outboard trollingmotor boat propeller battery",
    "фідер": "quivertip feederbasket bulletfeeder flatfeeder",
    "нахлист": "streamer fly flyline tenkara",
    "риба": "soap leech cavefish blackfish stickleback clownfish sunfish arcticchar gurnard grunion seacatfish glowingfish salmoneggs herring archerfish golomyanka electriceel magnet flounder tuna shark snakehead",
    "хижак": "toad cormorant frog kwok gulls",
}
_SCENE_TAG = {k: tag for tag, ks in _TAG_SCENES.items() for k in ks.split()}
# только рыбы, о которых в плане много постов: тег с одним постом бесполезен
_FISH_TAG = {"сом": "сом", "щука": "щука", "окунь": "окунь", "короп": "короп", "судак": "судак", "лящ": "лящ", "плотва": "плотва", "карась": "карась", "сріблястий карась": "карась", "форель": "форель",
             "райдужна форель": "форель", "струмкова форель": "форель", "лосось": "лосось", "налим": "минь", "лин": "лин", "жерех": "жерех", "голавль": "головень",
             "вугор": "вугор", "товстолоб": "товстолобик", "сазан": "сазан", "білий амур": "амур"}
_PREDATORS = {"сом", "щука", "окунь", "судак", "жерех", "минь"}
# рыба в заголовке названа не как тема: семейство карповых, «форелевый пелетс», «не лише окуня», солнечный окунь и т. п.
_FISH_PASSING = re.compile(r"коропових|коропові риби|коропоподібн\w*|форелев\w+|не лише окуня|сонячний окунь|місцевого окуня|ні лящ|ні дрібна плотва|рекордного сома", re.I)
_TAG_BY_RUBRIC = (("гумор", "гумор"), ("Лайфхаки", "лайфхаки"), ("Свято", "свято"))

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
    if key == "pellets" and re.search(r"свердл", h, re.I): first = "насадка"
    if not first:
        if kind in ("part", "act"): first = "хижак" if fish in _PREDATORS or key == "strike" or re.search(r"хижак", h, re.I) else "риба"
        else: first = "водойма"
    return "#" + first + (f" #{fish}" if fish else "")

# ───────────── вопрос подписчикам по средам ─────────────
# Раз в неделю под обычным постом появляется вопрос по его теме, чтобы людям было о чём написать в комментариях. К шуткам и праздникам вопрос не добавляется.
# Если к каналу не подключена группа с комментариями, бот это видит и вопроса не пишет. Из подходящих вопросов берётся тот, который не звучал дольше всех.
ASK_WEEKDAY = 2                     # 2 — среда
ASK_TAILS = ("Пишіть у коментарях.", "Розкажіть у коментарях.", "Чекаємо на вашу відповідь у коментарях.")
ASK = {   # хештег поста -> вопросы
    "зима": ("Що ви завжди берете з собою на лід, крім снастей?", "Що п'єте на морозі: чай, каву чи узвар?", "Мормишка, балансир чи жерлиці: з чого починаєте зимову риболовлю?", "Яка риба у вас головна взимку?", "Як ви рятуєте руки від холоду на риболовлі?", "Зимова риболовля для вас — задоволення чи випробування?", "Який мороз для вас уже привід лишитися вдома?", "Що ви робите, коли взимку цілий день немає клювання?"),
    "погода": ("Ви дивитеся на барометр перед виїздом чи їдете за будь-якої погоди?", "За якої погоди у вас був найкращий улов?", "Дощ на риболовлі: лишаєтеся чи змотуєте вудки?", "Чи вірите ви прогнозам клювання?", "Який вітер для вас найнеприємніший: північний, східний чи просто в обличчя?", "Яку риболовлю вам найбільше зіпсувала негода?", "За якою прикметою ви вгадуєте, що завтра клюватиме?"),
    "приманки": ("Яка приманка ловить у вас найчастіше?", "Скільки приманок ви берете на риболовлю, а скільки справді виймаєте з коробки?", "Яку втрачену приманку вам досі шкода?", "Який колір приманки найкраще працює на вашій водоймі?", "Воблер, блешня чи силікон: що ставите першим?", "Яка приманка лежить у вас роками, а викинути шкода?", "Яка найдешевша приманка принесла вам найкращу рибу?", "Що ви міняєте спершу, коли не клює: приманку, колір чи місце?"),
    "насадка": ("На що у вас клює краще: на черв'яка, кукурудзу чи опариша?", "Яка найдивніша насадка, на яку ви ловили?", "Яка насадка виручає вас, коли все інше мовчить?", "Ви копаєте черв'яків самі чи купуєте?", "Де ви зберігаєте живу насадку, щоб удома не сварилися?", "Насадка з магазину чи домашня: якій довіряєте більше?"),
    "прикормка": ("Ви готуєте прикормку самі чи купуєте готову?", "Який секретний інгредієнт ви додаєте в прикормку? Можна пошепки.", "Скільки прикормки ви берете на день риболовлі?", "Чи бувало, що без прикормки клювало краще?", "Який запах прикормки працює у вас найкраще?", "Солодка чи пряна: яка прикормка краще йде на вашій водоймі?", "Ви зважуєте прикормку чи кладете на око?", "Що з кухні ви хоч раз потай віднесли рибі?"),
    "снасті": ("Яка снасть служить вам найдовше?", "Що ламалося у вас просто посеред риболовлі?", "На чому ви точно не економите, коли збираєте снасть?", "Скільки у вас вудок? Чесна відповідь лишиться між нами.", "Шнур чи волосінь: що зараз на вашій котушці?", "Який вузол ви в'яжете із заплющеними очима?", "Яку снасть ви купили, а вона жодного разу не знадобилася?", "Хто навчив вас в'язати перший гачок?", "Чи справді дорога снасть ловить краще? Що скажете?", "Котушка чи вудилище: на чому новачкові краще не економити?", "Ви ремонтуєте снасті самі чи несете майстрові?", "Яку снасть ви б подарували другові, який лише починає?", "Як часто ви міняєте шнур або волосінь?", "Чи є у вас вудка, яку ви нікому не даєте потримати?"),
    "спорядження": ("Без якої речі ви не поїдете на риболовлю?", "Що ви найчастіше забуваєте вдома?", "Яка дрібниця в рюкзаку виручала вас не раз?", "Що зі спорядження ви порадили б новачкові купити першим?", "Рюкзак, ящик чи повний багажник: як ви возите своє добро?", "Який подарунок рибалці був би справді корисним?"),
    "ехолот": ("Ви користуєтеся ехолотом чи шукаєте рибу за прикметами?", "Чи допоміг вам ехолот знайти рибу, яка справді клюнула?", "Ехолот — це чесно щодо риби чи ні? Яка ваша думка?", "Як ви вивчаєте дно на новій водоймі?", "Що найдивніше ви бачили на екрані ехолота?", "Що новачкові потрібніше: ехолот чи хороша вудка?"),
    "човен": ("Ви ловите з берега чи з човна?", "Весла чи мотор: що вам ближче?", "Яке правило безпеки на воді ви ніколи не порушуєте?", "Як звуть ваш човен? Якщо ніяк, саме час вигадати ім'я.", "Що ви завжди перевіряєте перед тим, як відчалити?", "З ким вам найкраще в одному човні?"),
    "фідер": ("Фідер чи поплавок: що обираєте для спокійного дня?", "Скільки грамів важить годівниця, яку ви ставите найчастіше?", "Ви стежите за вершинкою чи чекаєте на дзвіночок?", "Яка риба найчастіше клює у вас на фідер?", "Скільки часу ви даєте рибі, щоб вона знайшла корм?", "Що у вашій фідерній оснастці ви придумали самі?"),
    "нахлист": ("Чи пробували ви ловити нахлистом? Які враження?", "Чи в'яжете ви мушки самі?", "Нахлист для вас — спорт, мистецтво чи загадка?", "На яку річку ви поїхали б із нахлистовою вудкою?", "Що складніше: навчитися закидати чи вибирати мушку?"),
    "риба": ("Який факт про риб здивував вас найбільше?", "Яку рибу ви мрієте впіймати?", "Чи траплялася вам риба, яку ви не змогли впізнати?", "Ви частіше відпускаєте рибу чи забираєте на юшку?", "Яка риба, на вашу думку, найрозумніша?", "Про яку рибу вам хотілося б читати частіше?", "Який ваш особистий рекорд?", "Чи здавалося вам колись, що риба хитріша за вас?", "Яка риба найчастіше трапляється вам на гачок?", "З якої риби почалася ваша риболовля?", "Яку рибу ви вважаєте найсмачнішою?", "Яка риба найкраще бореться на гачку?", "Чи зникла з ваших водойм якась риба, яку ви пам'ятаєте з дитинства?", "Що ви кажете вдома, коли риби немає?"),
    "хижак": ("Якого хижака ви ловите найчастіше?", "Щука, судак чи окунь: чия атака вам подобається більше?", "О котрій годині хижак клює у вас найкраще?", "Який ваш найбільший хижак?", "Що ви робите, коли хижак іде за приманкою, але не бере?", "Спінінг чи живець: що вам цікавіше?", "Чи відпускаєте ви великих хижаків?", "Який хижак на вашій водоймі трапляється найрідше?", "Що вам більше до душі: один великий хижак чи десять середніх?", "Ви ловите хижака з берега, у забродах чи з човна?", "Яка атака хижака запам'яталася вам назавжди?"),
    "водойма": ("Річка, озеро чи ставок: де вам ловиться найкраще?", "Як ви шукаєте рибу на незнайомій водоймі?", "Чи помічали ви щось подібне на своїй водоймі?", "Яке місце на вашій водоймі найрибніше? Точних координат не просимо.", "Як змінилася ваша улюблена водойма за останні роки?", "О котрій годині ви зазвичай уже на березі?", "Яку водойму свого дитинства ви згадуєте найчастіше?", "Що ви робите насамперед, коли приходите на берег?", "Що для вас головне біля води: тиша, краєвид чи клювання?", "Чи є у вас місце, куди ви нікого не водите?", "Як далеко від дому ваша улюблена водойма?", "Кого, крім риби, ви найчастіше зустрічаєте біля води?", "Платний ставок чи дика водойма: що обираєте?", "Яка пора року найкраща для риболовлі на вашій водоймі?"),
    "лайфхаки": ("Який рибальський лайфхак ви використовуєте щоразу?", "Чи пробували ви такий спосіб? Як вийшло?", "Яка саморобка живе у вашій коробці зі снастями?", "Яку пораду старшого рибалки ви згадуєте досі?", "Яка звичайна домашня річ виручала вас на риболовлі?"),
    "щука": ("Скільки важила ваша найбільша щука?", "На що щука найкраще бере на вашій водоймі?", "Чи зривалася у вас щука біля самого берега?"),
    "окунь": ("Який ваш найбільший окунь?", "На що окунь бере у вас найчастіше?", "Чи бувало, що весь день рятував лише окунь?"),
    "короп": ("Скільки важив ваш найбільший короп?", "Бойли, кукурудза чи макуха: на що ви ловите коропа?", "Упіймали великого коропа. Відпустите чи заберете додому?"),
    "судак": ("Де ви шукаєте судака: на ямі чи на брівці?", "Який ваш найбільший судак?", "Коли судак клює у вас краще: удень чи вночі?"),
    "лящ": ("На що лящ клює у вас найкраще?", "Який ваш найбільший лящ?", "Чи впізнаєте ви ляща ще до того, як він з'явиться на поверхні?"),
    "плотва": ("Плотва для вас — бажаний улов чи дрібниця?", "На яку насадку плотва клює у вас найкраще?", "Якою була ваша найбільша плотва?"),
    "карась": ("Чи справді карась — найпримхливіша риба? Що скажете?", "На що карась клює у вас найкраще?", "Чи пам'ятаєте ви свого першого карася?"),
    "сом": ("Чи доводилося вам ловити сома?", "Який найбільший сом траплявся у ваших краях?", "Чи чули ви вночі, як б'є сом? На що це схоже?"),
    "форель": ("Чи ловили ви форель у гірській річці?", "Гірська річка чи ставок: де ви ловили б форель?"),
    "лосось": ("Чи хотіли б ви колись поїхати по лосося?",),
    "минь": ("Чи ходите ви на миня в найгіршу погоду?", "Чи траплявся вам минь?"),
    "лин": ("Чи ловили ви лина на світанку?", "Лин на вашій водоймі — рідкісний гість чи звична риба?"),
    "жерех": ("Чи бачили ви, як жерех б'є малька?", "На що ви ловите жереха?"),
    "головень": ("Чи вдавалося вам підійти до головня непомітно?", "На що бере головень на вашій річці?"),
    "вугор": ("Чи траплявся вам вугор?",),
    "товстолобик": ("Чи ловили ви товстолобика? На що?", "Якого найбільшого товстолобика ви бачили?"),
    "сазан": ("Чи водиться сазан у ваших краях?", "Чи відчували ви на гачку різницю між сазаном і ставковим коропом?"),
    "амур": ("На що ви ловите білого амура?", "Чи пробували ви ловити амура на огірок або очерет?"),
}
def ask_id(q): return zlib.crc32(q.encode("utf-8"))
def weekly_question(rubric, tags, st, day):
    """Вопрос к посту или пустая строка: сначала вопросы о рыбе из хештега, потом по теме."""
    if day.weekday() != ASK_WEEKDAY or "гумор" in rubric or "Свято" in rubric: return ""
    qs = [q for t in reversed(tags.split()) for q in ASK.get(t.lstrip("#"), ())]
    asked = {n: i for i, n in enumerate(st.get("asked", []))}
    return min(qs, key=lambda q: asked.get(ask_id(q), -1)) if qs else ""
def has_comments(chat):
    """Подключена ли к каналу группа обсуждения. Не удалось узнать — считаем, что нет."""
    try: return bool(tg("getChat", {"chat_id": chat}, tries=2).get("linked_chat_id"))
    except Exception as e: say("не удалось узнать про комментарии:", e); return False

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
QUIZ_WARM = {1}                     # вопросы про тёплую пору к постам без сезона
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
    None — нечего спрашивать (в этот день выходит обычный пост)."""
    if day.weekday() != QUIZ_WEEKDAY: return None
    out_now = ({r["n"] for r in plan[:st.get("next_index", 0)]} - set(st.get("held", []))) | set(st.get("used", []))
    done = set(st.get("quiz_used", []))
    ready = [q for q in quiz if q["id"] not in done and q["post"] in out_now]
    good = [q for q in ready if in_season(q["post"], day) and (q["id"] not in QUIZ_WARM or 415 <= day.month * 100 + day.day <= 1015)]             # не по сезону вопрос не выходит: дождётся своей поры
    week = {e.get("n") for e in st.get("log", [])[-6:]}                 # шесть постов после прошлой викторины
    return next((q for q in good if q["post"] in week), None) or (good[0] if good else None)

def quiz_fish(q):
    """Рыба для викторины: (вид, макет, сцена, описание) или None. Столбец image — рыба («щука»), тема («weeds») или тема с рыбой («scales:короп»)."""
    key, _, fish = q["image"].partition(":"); t = q["question"]; sp = find_terms(SPECIES, fish or t, 1)
    if key not in _BY_KEY: return fish_plan(t, "fishany", (find_terms(SPECIES, key, 1) or [("плотва", "roach")])[0][1])                # просто рыба
    kind = _BY_KEY[key][1]
    if key not in FISH_VIEW or kind == "thing" or (kind == "env" and not (sp and key not in _NO_FISH and key not in _ABOVE)): return None
    return fish_plan(t, key, (sp or fish_for(t, key)[0])[0][1])
def quiz_prompt(q):
    """Описание картинки к вопросу: у рыбных вопросов — сцена, в которую встанет рыба, у остальных — сама картинка."""
    p = quiz_fish(q)
    if p: return p[3]
    key = q["image"].partition(":")[0]; _, kind, lead, word = _BY_KEY[key]; lead, word = vary(key, lead, word, q["question"])
    return lead + "." + setting(kind, lead, q["question"]) + f" Most important: {word} clearly visible in the picture. {STYLE}"

def quiz_image(q):
    """(картинка|None, описание, проблемы). Без картинки викторина не выходит, поэтому попыток две."""
    problems = []; FAILED.clear(); TAKEN.clear(); plan = quiz_fish(q); p = quiz_prompt(q)[:1900]
    if plan:
        got = fish_any(plan, q["question"], problems)
        if got: return got[0], got[1], problems + take_notes()
        p = plan[3]                                                     # не ответила ни одна модель: последняя попытка — просто вода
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
DEAD = set()     # модели, которые Cloudflare отключил насовсем (ответ 410 / код 5028)
SPENT = []       # (модель, сколько нейронов списано) — Cloudflare сообщает это в каждом ответе
def cf_run(model, payload, tries=3, files=None, budget=BUDGET_ALL):
    acc, tok = env("CF_ACCOUNT_ID"), env("CF_API_TOKEN")
    if not acc or not tok: raise ApiError(0, "не заданы CF_ACCOUNT_ID / CF_API_TOKEN")
    url = f"{env('CF_API_BASE', 'https://api.cloudflare.com/client/v4')}/accounts/{acc}/ai/run/{model}"
    if "flux-2" in model: body, ct = multipart(payload, files or {}); timeout, tries = 150, 2      # FLUX.2 принимает только форму (multipart), не JSON
    else: body, ct, timeout = json.dumps(payload).encode(), "application/json", 90
    try: _, raw, h = http("POST", url, {"Authorization": f"Bearer {tok}", "Content-Type": ct}, body, timeout=timeout, tries=tries, budget=budget); SPENT.append((model, next((v for k, v in h.items() if k.lower() == "cf-ai-neurons"), "?")))
    except ApiError as e:
        if e.status == 410 or "5028" in str(e): DEAD.add(model)
        raise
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
    ms = main_scene(text)
    if ms: user += f"\nMain visual (describe exactly this, start with it): {ms[2]}"
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + FEWSHOT + [{"role": "user", "content": user}]
    errs = []
    for m in text_models():
        try:
            res = cf_run(m, {"messages": msgs, "max_tokens": 140, "temperature": 0.4}, tries=2, budget=BUDGET_TEXT)
            p = clean_prompt(_llm_text(res))
            bad = reject_reason(p, text)
            if bad: errs.append(f"{m}: {bad}"); continue
            if "photo" not in p.lower(): p = p.rstrip(". ") + ", " + STYLE
            return p[:1500], m
        except Exception as e:
            errs.append(f"{m}: {e}")
    return None, "; ".join(errs)

def rubric_prompt(rubric):
    for key, scene in RUBRIC_PROMPTS.items():
        if key.lower() in (rubric or "").lower(): return f"{scene}, {STYLE}"
    return f"{DEFAULT_SCENE}, {STYLE}"

DEFAULT_IMAGE_MODEL = "@cf/black-forest-labs/flux-2-dev"   # снасти, погода, водоём: одна картинка ≈ 3 300 из 10 000 бесплатных нейронов в сутки
BACKUP_IMAGE_MODEL = "@cf/leonardo/lucid-origin"           # запасная, если основная не ответила: ≈ 2 800
IMAGE_CHAIN = (DEFAULT_IMAGE_MODEL, BACKUP_IMAGE_MODEL, "@cf/black-forest-labs/flux-2-klein-9b", "@cf/black-forest-labs/flux-1-schnell")   # по очереди, пока одна не ответит
MODEL_NAMES = {DEFAULT_IMAGE_MODEL: "FLUX.2 Dev", BACKUP_IMAGE_MODEL: "Lucid Origin", IMAGE_CHAIN[2]: "FLUX.2 Klein", IMAGE_CHAIN[3]: "FLUX.1 Schnell", "@cf/black-forest-labs/flux-2-klein-4b": "FLUX.2 Klein 4B"}
IMG_SIZE = 1024
IMG_NOTES = []   # почему рисовала запасная модель: попадёт в сообщение владельцу

def image_model(): return env("CF_IMAGE_MODEL", DEFAULT_IMAGE_MODEL)

def image_params(model, prompt, size=None):
    """Параметры рисующей модели: у FLUX.2 размер и steps, у FLUX.1 только steps ≤ 8, у Leonardo (Lucid Origin, Phoenix) — размер и num_steps."""
    W, H = size or (IMG_SIZE, IMG_SIZE)
    if "flux-2" in model:
        p = {"prompt": prompt[:3000], "width": W, "height": H}
        if "klein" not in model: p["steps"] = int(env("IMAGE_STEPS", "22"))     # 22 шага: картинка, тест и запасная модель вместе укладываются в суточный лимит
        return p
    if "flux" in model: return {"prompt": prompt[:2000], "steps": int(env("IMAGE_STEPS", "8"))}
    n = int(env("IMAGE_STEPS", "20"))
    p = {"prompt": prompt[:2000], "width": W, "height": H, "num_steps": n}
    if "lucid" in model: p["steps"] = n                  # в схеме Lucid Origin есть оба поля; шлём оба с одним значением
    return p

def image_cost(model):
    """Примерная цена одной картинки в «нейронах» Cloudflare (по прайсу; 0 — неизвестная модель)."""
    tiles = (IMG_SIZE // 512) ** 2
    if "flux-2-dev" in model: return round(37.5 * tiles * int(env("IMAGE_STEPS", "22")))
    if "flux-2-klein-9b" in model: return 1364
    if "flux-2-klein-4b" in model: return 105
    if "flux" in model: return 327                                     # измерено: 8 шагов
    if "lucid" in model: return 636 * tiles + 12 * int(env("IMAGE_STEPS", "20"))
    if "phoenix" in model: return 530 * tiles + 10 * int(env("IMAGE_STEPS", "20"))
    return 0

def model_name(m): return MODEL_NAMES.get(m, m.rsplit("/", 1)[-1])

def why(e):
    if "daily free allocation" in str(e): return "закончился бесплатный лимит Cloudflare (10 000 нейронов за сутки); он освобождается примерно через сутки после траты"
    return str(e)[:300]

def take_notes():
    out = IMG_NOTES[:]; IMG_NOTES.clear(); return out

FAILED = set()   # модели, которые на этом посте уже не ответили: второй раз их не ждём
TOLD = set()     # отключённые модели, о которых владельцу уже написано

def gen_image(prompt):
    """Рисует основная модель; не ответила — следующая из IMAGE_CHAIN."""
    main = image_model(); last = None; reason = ""
    for m in [main] + [x for x in IMAGE_CHAIN if x != main]:
        if m in FAILED: continue
        try: img = paint(m, prompt, None, BUDGET_MAIN if m == main else BUDGET_ALL)
        except Exception as e:
            last = e; st_ = getattr(e, "status", 0)
            if m == main: reason = why(e)
            if st_ != 400: FAILED.add(m)                               # 400 — не понравился текст запроса: с другим текстом модель ещё пригодится
            if "daily free allocation" in str(e):                      # лимит общий на все модели, но на самую дешёвую (≈ 100 нейронов) остатка может хватить
                if m == SCENE_MODEL or SCENE_MODEL in FAILED: break
                try: img = paint(SCENE_MODEL, prompt, None, BUDGET_ALL)
                except Exception: FAILED.add(SCENE_MODEL); break
                IMG_NOTES.append(f"на {model_name(main)} бесплатного лимита не хватило, рисовала самая дешёвая модель {model_name(SCENE_MODEL)}"); return img
            continue
        if m != main and reason and not (main in DEAD and main in TOLD):
            IMG_NOTES.append(f"{model_name(main)} не ответила, рисовала запасная модель {model_name(m)}. Причина: {reason}")
        return img
    if reason and not IMG_NOTES: IMG_NOTES.append(f"{model_name(main)} не ответила, запасные тоже. Причина: {reason}")
    raise last or ApiError(0, "ни одна рисующая модель не ответила")

def paint(model, prompt, files, budget, size=None):
    res = cf_run(model, image_params(model, prompt, size), files=files, budget=budget)
    if isinstance(res, dict): res = res.get("image") or res.get("images", [None])[0]
    img = res if isinstance(res, (bytes, bytearray)) else base64.b64decode(res or "")
    if len(img) < 1000 or not (img[:3] == b"\xff\xd8\xff" or img[:8] == b"\x89PNG\r\n\x1a\n" or img[:4] == b"RIFF"):
        raise ApiError(200, "модель вернула не изображение")
    return bytes(img)

# ───────────── рыба с фото в нарисованной сцене ─────────────
# Модель рыб не рисует: форму вида она путает. Рыба вырезается с настоящего фото (список — fish.json, снимки с Wikimedia Commons), а воду вокруг неё модель
# каждый раз рисует новую. Меняются сцена, фото, размер, поворот и сторона, поэтому одинаковых картинок нет. Сборка картинки — в scene.py.
FISH_FILE = "fish.json"
FISH_LIBS = ("pillow==13.0.0", "numpy==2.5.3", "onnxruntime==1.29.0")
REMBG = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
CUT_MODELS = {   # чем вырезается рыба: адреса (первый основной, дальше запасные) и контрольная сумма файла; для трудных снимков (m = b) — модель посильнее и помедленнее
    "": ((REMBG + "isnet-general-use.onnx", "https://huggingface.co/tomjackson2023/rembg/resolve/main/isnet-general-use.onnx", "https://huggingface.co/fofr/comfyui/resolve/main/rembg/isnet-general-use.onnx"), "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"),
    "b": ((REMBG + "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",), "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333")}
SCENE_SIZE = (1152, 864)
SCENE_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"      # сцена без рыбы: ≈ 100–160 нейронов вместо 3 300
SCENE_CHAIN = (SCENE_MODEL, "@cf/black-forest-labs/flux-1-schnell", "@cf/black-forest-labs/flux-2-klein-9b", DEFAULT_IMAGE_MODEL, BACKUP_IMAGE_MODEL)
SCENE_HEAD = "Underwater photograph of an empty place. "
SCENE_TAIL = " The middle of the frame is wide open empty water. Nothing alive in the frame, no people, no text, only what is described. Realistic photo taken by a diver, natural colours, soft haze in the distance."
WATER = {   # сцены: что нарисовать вокруг рыбы. Рыбы, люди и животные здесь не называются вовсе
    "open": ("Clear green lake water fading into soft haze, thin sun rays falling from the surface, a few drifting specks", "Deep blue-green lake water, light coming from above, darker water below",
             "Amber river water in soft daylight, a blurred stony bottom far below", "Calm olive-green water, bright surface above, pale haze all around"),
    "gravel": ("River bed of rounded pebbles and gravel along the lower edge of the frame, clear greenish water above it, thin sun rays", "Flat gravel bottom of a shallow river along the lower edge, dancing light net on the stones, clear water above"),
    "sand": ("Rippled clean sand along the lower edge of the frame, clear pale green water above it, soft light", "Light sandy lake bottom along the lower edge, sun spots on the sand, transparent water above"),
    "mud": ("Soft dark mud with old leaves along the lower edge of the frame, dim greenish water above it", "Silty lake bottom along the lower edge with a few thin plant stems, warm brownish-green water above"),
    "rocks": ("Large mossy boulders and gravel on a river bottom along the lower edge and at the left side, clear cold water", "Big dark stones scattered on the bottom along the lower edge, blue-green water above, soft light"),
    "weeds": ("Tall green water plants at the left and right sides, sunlight between the leaves, a muddy bottom below", "Dense soft waterweed along the lower edge and at one side, bright green water above it, sun rays",
              "Long ribbon-like water plants bending in clear water at both sides of the frame"),
    "snag": ("Sunken tree trunk with tangled branches in the background on a dark river bottom, murky olive-green water in front of it", "Old roots and drowned branches at the right side, a dark bottom along the lower edge, dim green light"),
    "deep": ("Dark deep river pit, faint light from above, black-blue depth, dim large stones along the lower edge", "Underwater slope falling into a deep dark pit at one side, light fading into blackness"),
    "dark": ("Very dark calm water, only a faint cold glow from the surface far above", "Almost black night water with a weak bluish light from above"),
    "surface": ("Just below the calm surface of a lake, silver ripples seen from below in the upper part, clear green water", "Under the shining water surface at sunset, golden ripples above, warm amber water"),
    "burst": ("Clear green water with a trail of small bright air bubbles and swirling currents, broken sun rays", "Under the lake surface where the water has just been stirred up: many small bubbles, rough ripples above, silver light"),
    "current": ("Strong current of a clear river seen underwater, streaks of tiny bubbles flying sideways, gravel along the lower edge", "Fast greenish river water with bent water plants all pointing one way, blurred stones below"),
    "rapids": ("Under fast white water of a mountain river: clouds of white bubbles in the upper part, clean wet stones along the lower edge, cold clear blue-green water",),
    "clear": ("Crystal clear lake water with very far visibility, sun rays reaching the pale bottom along the lower edge",),
    "turbid": ("Muddy brown river water with many floating specks and low visibility, weak yellowish light from above",),
    "bloom": ("Thick green summer water full of tiny algae specks, bright green glow from the surface",),
    "plankton": ("Green water filled with a cloud of tiny pale plankton specks, soft light from above",),
    "bubbles": ("Many small bright air bubbles rising from a dark soft bottom through clear water",),
    "undercut": ("Under a washed-out river bank: bare tree roots hanging into the water from the upper left corner, dark hollow behind them, a clay bottom",),
    "springs": ("Underground spring on a lake bottom along the lower edge, clear cold water lifting grains of light sand",),
    "shade": ("Dark shadow of a fallen tree across sunlit shallow water, bright water at one side and deep shade at the other, sandy bottom below",),
    "shallow": ("Sunlit shallow water over a sandy bottom near the shore, bright light net on the sand, thin green plants at one side",),
    "layers": ("Lake water with two clearly different layers: warm bright green water above, dark cold blue water below, a shimmering blurry boundary between them",),
    "reeds": ("Underwater wall of reed stems at the left side, green light between them, a muddy bottom below",),
    "lilies": ("Under water lilies of a quiet old river arm: round dark leaves on the surface above, long stems going down, sun beams between them",),
    "clay": ("Steep clay river bank going down into brownish water at the left side, lumps of clay along the lower edge",),
    "peat": ("Dark brown water of a forest peat lake like strong tea, reddish light from above, sunken twigs along the lower edge",),
    "autumn": ("Cool dark autumn water, yellow and red fallen leaves drifting near the surface and lying on the bottom along the lower edge",),
    "spring": ("Clear cold early spring water, flooded willow twigs with small green buds at one side, pale light",),
    "warm": ("Warm shallow lake water at midday, blazing sun seen through the surface, bright light net on the bottom",),
    "grey": ("Grey-green lake water under a cloudy sky, dim even light without sun rays, a few stones along the lower edge",),
    "rain": ("Seen from below: the lake surface in the upper part covered with hundreds of small rings and pits from heavy rain, grey-green water under it",),
    "waves": ("Under the rough surface of a windy lake, foam and bubbles pushed down by the waves in the upper part, greenish water under it",),
    "mist": ("Pale milky morning light coming through a perfectly calm surface, soft silvery green water",),
    "night": ("Night water lit by weak moonlight from above, dark blue shades, faint stones along the lower edge", "Dark night lake under the surface, a silvery patch of moonlight on the ripples above"),
    "frost": ("Cold clear winter water near the shore, thin transparent ice with white cracks above, dry reed stems at one side",),
    "ice": ("Under a thick solid sheet of white winter ice that covers the whole upper part of the frame, pale blue-green light coming through it, dark cold water below", "Looking along the rough underside of lake ice with trapped white air bubbles, dim blue-green winter water below"),
    "icehole": ("Under thick lake ice with one round bright drilled hole in the upper part, a beam of daylight falling through it into dark water",),
    "whirl": ("Swirling water of a river eddy: spiral streaks of tiny bubbles and leaves, green light from above, stones along the lower edge",),
    "branches": ("Under a beaver dam: a dark wall of tangled branches and mud at one side, brownish-green water, weak light from above",),
    "overhang": ("Quiet river under hanging tree branches: dark leaf shadows on the surface above, deep green shade, small light spots",),
    "dirty": ("Murky grey-brown water with a dull film and foam on the surface above, weak yellowish light",),
    "pillar": ("Large rough concrete bridge pillar standing on a stony river bottom at the right side of the frame, calm green water behind it",),
    "nest": ("Clean round hollow in the sand among bare roots along the lower edge, covered with a layer of tiny pale eggs, clear quiet water above",),
    "insect": ("Just under a calm river surface: one small dark insect floating on top in the upper part, thin rings around it, clear greenish water below",),
    "bread": ("Just under a calm pond surface: one floating piece of white bread seen from below in the upper part, soft rings around it, green water below",),
    "pinkbait": ("Dark lake bottom along the lower edge with one small bright pink bait ball lying on it, calm green water above",),
    "boat": ("Old sunken wooden boat covered with green algae on a lake bottom in the background, dim green water in front of it",),
}
ABOVE = {"splash": ("Photograph taken at the level of a quiet lake at dawn: one big burst of white water and flying drops rises from the surface in the lower half of the frame, forest on the far shore, clear pale sky in the upper half. Nobody in the frame, no animals, no text. Realistic photo, fast shutter speed.",
                    "Photograph of a wide calm river in evening light: a high splash of water with many bright drops in the lower half of the frame, rings around it, blurred green shore behind, empty sky above. Nobody in the frame, no animals, no text. Realistic photo, fast shutter speed.")}
GROUND = {"gravel", "sand", "mud", "rocks", "weeds", "snag", "current", "rapids", "clear", "bubbles", "springs", "shade", "shallow", "clay", "peat", "autumn", "grey", "night", "whirl", "pillar", "nest", "pinkbait", "boat", "reeds"}   # у этих сцен внизу видно дно
FISH_VIEW = {   # тема поста -> (макеты, сцены); макеты описаны в scene.py
    "fishany": ("whole whole big rise", "open gravel weeds sand snag rocks"), "strike": ("rise whole", "burst weeds surface"), "school": ("school", "open current clear"), "sleep": ("bottom", "deep snag mud rocks"),
    "fight": ("fight", "surface burst open"), "feed": ("feed", "mud sand gravel"), "migrate": ("whole school", "current gravel"), "electro": ("whole", "dark deep"), "jump": ("air", "splash"), "pillar": ("whole", "pillar"),
    "guard": ("bottom", "nest"), "surfacefeed": ("rise", "insect"), "brightbait": ("whole", "pinkbait"), "breadrise": ("rise", "bread"),
    "eye": ("head", "open deep clear weeds"), "nose": ("head head feed", "open gravel mud"), "mouth": ("head", "open weeds surface"), "gills": ("head", "open clear"), "whiskers": ("head", "mud gravel open"),
    "scales": ("flank flank whole", "open gravel clear"), "lateral": ("flank whole", "open current"), "fins": ("big", "open gravel clear"), "bladder": ("whole", "open deep layers"), "ears": ("whole", "dark open"),
    "ice": ("whole", "ice"), "ice_hole": ("rise whole", "icehole"), "holeview": ("whole rise", "icehole"), "ice_top": ("whole", "ice"), "spring_ice": ("whole", "frost"), "reeds_ice": ("whole", "frost"), "frost": ("whole", "frost"), "snow": ("whole", "frost ice"),
    "weeds": ("whole", "weeds"), "current": ("whole", "current"), "mud": ("feed whole", "mud"), "rocks": ("whole", "rocks"), "night": ("whole", "night"), "moon": ("whole rise", "night"), "deep": ("whole", "deep"), "clear": ("whole", "clear"), "turbid": ("whole", "turbid"),
    "rapids": ("whole", "rapids"), "sand": ("whole feed", "sand"), "plankton": ("whole rise", "plankton"), "shade": ("whole", "shade"), "rain": ("whole", "rain"), "storm": ("whole", "rain grey"), "snag": ("whole", "snag"), "bubbles": ("whole feed", "bubbles"),
    "undercut": ("whole", "undercut"), "autumn": ("whole", "autumn"), "spring_water": ("whole", "springs"), "spring": ("whole", "spring"), "whirl": ("whole", "whirl"), "heat": ("whole", "warm"), "cloud": ("whole", "grey"), "shallow": ("whole", "shallow"),
    "halocline": ("whole", "layers"), "thermo": ("whole", "layers"), "reeds": ("whole", "reeds"), "clay": ("whole", "clay"), "wind": ("whole", "waves"), "bloom": ("rise whole", "bloom"), "fog": ("whole", "mist"), "calm": ("rise whole", "surface mist"), "dew": ("whole", "mist"),
    "peat": ("whole", "peat"), "beaver": ("whole", "branches"), "overhang": ("rise whole", "overhang"), "oxbow": ("whole", "lilies"), "rainbow_oil": ("whole", "dirty"), "sunkenboat": ("whole", "boat"), "dawn": ("whole", "mist surface"), "flood": ("whole", "turbid shallow"), "light": ("whole", "surface open"),
    "sunfish": ("whole big", "weeds shallow"),
}
FISH_KIN = {"wild carp": ("common carp",), "blue bream": ("bream",), "trout": ("brown trout", "rainbow trout"), "brown trout": ("brown trout",), "sturgeon": ("sturgeon", "sterlet"), "sterlet": ("sterlet",), "any crucian": ("crucian carp", "silver crucian")}   # чьи фото подходят, если у вида своих нет (підлящик — молодой лящ)
ON_BOTTOM = {"wels catfish", "burbot", "eel", "ruffe", "gudgeon", "round goby", "weatherfish", "sturgeon", "sterlet", "common barbel"}   # эти рыбы держатся у самого дна
FISH_WORDS = {"northern pike": "щука pike", "perch": "окунь perch", "common carp": "короп карп carp", "wild carp": "сазан", "zander": "судак zander", "bream": "лящ лещ bream", "roach": "плотва плітка roach", "any crucian": "карась crucian", "asp": "жерех asp", "chub": "головень голавль chub",
              "trout": "форель trout", "burbot": "минь налим burbot", "tench": "лин линь tench", "wels catfish": "сом catfish", "silver carp": "товстолоб товстолобик", "grass carp": "амур", "eel": "вугор", "salmon": "лосось"}
USED_FISH = []      # какие снимки уже выходили, от старых к новым (хранится в state.json, ключ fish): берётся тот, который не выходил дольше всех
TAKEN = []          # снимок, который попал на текущую картинку
_FISH = {}
FREE_LIC = re.compile(r"\s*(public domain|cc0|pd)", re.I)   # свободные снимки: автора указывать не нужно. Другие бот не берёт, поэтому строк с авторами в постах не бывает

def fish_list():
    """Снимки по видам: {вид: [{f — имя файла на Commons или номер фото на iNaturalist, u — адрес, h — где голова, t — наклон, c — какую часть снимка брать, m — чем вырезать, eye, a — доля рыбы на снимке, by — автор, lic — лицензия}, …]}."""
    if "list" not in _FISH:
        try: d = json.loads(Path(env("FISH_FILE", str(HERE / FISH_FILE))).read_text(encoding="utf-8")); d = {k: [p for p in v if FREE_LIC.match(p.get("lic") or "")] for k, v in d.items()}; _FISH["list"] = {k: v for k, v in d.items() if v}
        except Exception as e: say("список фото рыб не прочитан:", e); _FISH["list"] = {}
    return _FISH["list"]

def fish_photos(en, art=False):
    """Снимки вида; art=True — рисунки-образцы, по которым модель рисует рыбу, когда свободных снимков нет."""
    d = {k: [p for p in v if bool(p.get("art")) == art] for k, v in fish_list().items()}; return [p for k in (en,) + (() if d.get(en) else FISH_KIN.get(en, ())) for p in d.get(k, [])]

def photo_id(p): return zlib.crc32((p["f"] + str(p.get("c") or "")).encode("utf-8"))                    # на одном снимке бывает две рыбы

def photo_queue(en, art=False):
    """Снимки вида (или рисунки-образцы): сначала те, которые не выходили дольше всех."""
    last = {n: i for i, n in enumerate(USED_FISH)}; ps = fish_photos(en, art); random.shuffle(ps)
    return sorted(ps, key=lambda p: last.get(photo_id(p), -1))

def fish_libs():
    """Ставит библиотеки для картинок. Связь у машины GitHub иногда рвётся посреди скачивания (так было 29.12.2026), поэтому попыток до трёх."""
    last = "не хватило времени"
    for more in (("--resume-retries", "5"), (), ()):                                                    # докачка есть не в каждой версии pip, поэтому дальше — без неё
        t = min(110, time_left(BUDGET_MAIN) - 45)
        if t < 15: break
        try: r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-input", "--break-system-packages", "--retries", "5", "--timeout", "20", *more, *FISH_LIBS], capture_output=True, text=True, timeout=t)
        except subprocess.TimeoutExpired: last = "скачивание зависло"; continue
        if not r.returncode: return
        last = (r.stderr or r.stdout).strip()[-300:]; say("библиотеки не установились, пробую ещё раз:", last[-160:].replace("\n", " ")); sleep(3)
    raise ApiError(0, "библиотеки не установились: " + last)

def fish_tools():
    """(scene.py, модель вырезки по пометке снимка). Чего не хватает — ставится и скачивается само; с собой в репозитории возить не нужно."""
    if "tools" in _FISH: return _FISH["tools"]
    if "broken" in _FISH: raise _FISH["broken"]                                                          # уже не вышло: второй раз время не тратим
    try: import numpy, PIL, onnxruntime                                                                 # noqa: F401
    except ImportError:
        say("ставлю библиотеки для картинок:", *FISH_LIBS)
        try: fish_libs()
        except ApiError as e: _FISH["broken"] = e; raise
        import importlib, site; importlib.invalidate_caches(); p = site.getusersitepackages(); sys.path.append(p) if p not in sys.path else None
    import onnxruntime as ort
    sys.path.insert(0, str(HERE)) if str(HERE) not in sys.path else None
    import scene
    def model(kind=""):
        if kind in _FISH: return _FISH[kind]
        urls, sha = CUT_MODELS[kind]; f = Path(env("CUT_MODEL_FILE", os.path.join(tempfile.gettempdir(), urls[0].split("/")[-1]))); sha = env("CUT_MODEL_SHA", sha); urls = (env("CUT_MODEL_URL"),) if env("CUT_MODEL_URL") else urls; errs = []
        if not (f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == sha):
            for url in urls:
                try: _, raw, _ = http("GET", url, timeout=120, tries=2, budget=BUDGET_MAIN)
                except Exception as e: errs.append(str(e)[:120]); continue
                if hashlib.sha256(raw).hexdigest() == sha: f.write_bytes(raw); break
                errs.append("файл скачался с ошибкой")
            else: raise ApiError(0, "модель вырезки не скачалась: " + "; ".join(errs))
        o = ort.SessionOptions(); o.enable_cpu_mem_arena = False; o.enable_mem_pattern = False
        m = ort.InferenceSession(str(f), o, providers=["CPUExecutionProvider"]); m.kind = "birefnet" if kind == "b" else "isnet"; _FISH[kind] = m; return m
    _FISH["tools"] = (scene, model); return _FISH["tools"]

def fish_cut(p):
    """Вырезка рыбы со снимка p. Проверяет, что рыба одна, целая и занимает на снимке столько же места, сколько при отборе."""
    scene, model = fish_tools()                                                                        # сначала библиотеки, потом PIL: на GitHub их заранее нет
    from PIL import Image, ImageOps
    ua = {"User-Agent": f"{UA} (+https://github.com/{env('GITHUB_REPOSITORY', 'github')}; one fish photo per day for a Telegram fishing channel)"}; raw = None; errs = []
    spare = f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(p['f'])}?width=1920" if "wikimedia.org" in p["u"] else p["u"].replace("/original.", "/large.")
    for url in (p["u"], spare):
        url = url.replace("https://upload.wikimedia.org", env("REF_BASE2", "https://upload.wikimedia.org")).replace("https://commons.wikimedia.org", env("REF_BASE", "https://commons.wikimedia.org")).replace("https://inaturalist-open-data.s3.amazonaws.com", env("REF_BASE3", "https://inaturalist-open-data.s3.amazonaws.com"))
        try: _, raw, _ = http("GET", url, ua, timeout=40, tries=2, budget=BUDGET_MAIN); im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB"); break
        except Exception as e: errs.append(str(e)[:120]); raw = None
    if not raw: raise ApiError(0, "фото не скачалось: " + "; ".join(errs))
    if p.get("c"): im = im.crop(tuple(round(v * im.size[i % 2]) for i, v in enumerate(p["c"])))          # на снимке не одна рыба — берём только нужную
    cut, q = scene.cut_fish(im, model(p.get("m", "")), p["h"], p.get("t", 0), bool(p.get("z")), p.get("x") or (), p.get("p") or ()); a = p.get("a", q["area"]); _FISH["last"] = q
    if q["share"] < p.get("s", .97) or q["edge"] > p.get("e", .012) or abs(q["area"] - a) > .12 * a + .01 or cut.size[0] < 600: raise ApiError(200, f"вырезка не прошла проверку: {q}, было {a}")
    if p.get("q"): cut = scene.tone(cut, p["q"])
    return revive(cut, p["art"], p.get("eye")) if p.get("art") else cut

# Свободного фото вида нет — рыбу рисует модель, но не по словам, а по точному цветному рисунку этого вида из старых определителей (общественное достояние).
# Форма нарисованной рыбы сверяется с образцом: тело, плавники и усы должны остаться на своих местах. Не вышло за три попытки — на картинке сам рисунок.
ART_CHAIN = (("@cf/black-forest-labs/flux-2-klein-4b", 3),)
ART_SIZE = (1024, 768)
ART_LEAD = ("Turn the painted fish in the attached picture into a real photograph of the same live {name}, seen from the side in the water. Keep exactly the same body outline, proportions, head, mouth, eye and colours, "
            "and the same number, shape, size and position of all fins{marks}. Real wet living fish, fine natural skin detail, soft daylight from above. No paper, no ink lines, no brush strokes, no text. "
            "Only this one whole fish in plain empty hazy green water.")
def mask_like(a, b):
    """Насколько совпадают силуэты двух вырезок (0–1): обе растянуты на одну рамку."""
    from PIL import Image; import numpy as np
    x, y = (np.asarray(c.getchannel("A").resize((400, 160), Image.BILINEAR)) > 127 for c in (a, b)); k = (a.size[0] / a.size[1]) / (b.size[0] / b.size[1])
    return float((x & y).sum() / max(1, (x | y).sum())) * min(k, 1 / k)
def revive(cut, art, eye=None):
    """Рисунок рыбы -> та же рыба как на фотографии. art: {name — как назвать рыбу модели, marks — что обязательно сохранить, k — поправка высоты тела, fit — доля деталей рисунка, которую надо вернуть: модель уводит этот вид в похожий,
    bw — рисунок чёрно-белый: сам по себе на картинку он не годится, ask — вопрос зрячей модели: та ли рыба вышла}. Один образец точнее трёх: проверено 27.12.2026."""
    from PIL import Image
    scene, model = fish_tools()
    if art.get("k"): cut = cut.resize((cut.size[0], round(cut.size[1] * art["k"])), Image.LANCZOS)            # на некоторых старых рисунках рыба заметно выше настоящей: k возвращает верные пропорции (по 11 настоящим снимкам)
    w, h = cut.size; W, H = 508, 380; k = min(.9 * W / w, .84 * H / h); small = cut.resize((round(w * k), round(h * k)), Image.LANCZOS)      # модель принимает образец меньше 512×512
    bg = Image.new("RGB", (W, H), (104, 128, 118)); bg.paste(small, ((W - small.size[0]) // 2, (H - small.size[1]) // 2), small); b = io.BytesIO(); bg.save(b, "JPEG", quality=95); files = {"input_image_0": ("fish.jpg", b.getvalue(), "image/jpeg")}
    prompt = ART_LEAD.format(name=art["name"], marks=", " + art["marks"] if art.get("marks") else ""); best = None; spare = (0, None); limit = .55 if art.get("fit") else .8
    try: cutter = model("b")                                                                            # точная модель вырезки: обычная оставляла воду в петле хвоста сома
    except Exception as e: say("точная модель вырезки не загрузилась, беру обычную:", why(e)); cutter = model("")
    def done(c):
        try: c = scene.trim(c, cut)                                                                    # лишний плавничок у хвоста — приписка модели
        except Exception as e: say("лишний плавничок проверить не удалось:", str(e)[:200])
        try: return scene.refine(c, cut, art["fit"], (eye or (.945,))[0] - .1) if art.get("fit") else c
        except Exception as e: say("поправка по рисунку не вышла, рыба остаётся как нарисована:", str(e)[:200]); return c
    def last():
        if best is None and spare[1] is not None: say(f"форма совпала не полностью, беру самую похожую попытку ({spare[0]:.2f})")
        if best is not None or spare[1] is not None: return done(best if best is not None else spare[1])
        if art.get("bw"): raise ApiError(0, "модель рыбу не нарисовала, а чёрно-белый рисунок сам по себе не годится")
        return cut
    for m, tries in ART_CHAIN:
        for _ in range(tries):
            if m in FAILED: break
            try: im = Image.open(io.BytesIO(paint(m, prompt, files, BUDGET_MAIN, ART_SIZE))).convert("RGB"); new, q = scene.cut_fish(im, cutter, "R", 0); like = mask_like(cut, new)
            except Exception as e:
                say("рыбу по образцу модель не нарисовала:", why(e))
                if "daily free allocation" in str(e): return last()
                if getattr(e, "status", 0) not in (0, 200, 400): FAILED.add(m)
                continue
            say(f"рыба по образцу: силуэт совпал на {like:.2f}, {q}")
            if q["share"] < .97 or q["edge"] > .012 or new.size[0] < 600: continue
            if like < limit:
                if art.get("bw") and like > max(.45, spare[0]): spare = (like, new)
                continue
            if art.get("ask") and see(im, art["ask"]).startswith("no"): say("нарисована не та рыба, пробую ещё раз"); continue
            if see(im, "Is this a drawing or a painting and not a photo?").startswith("yes"): best = new if best is None else best; continue
            return done(new)
    return last()

def fish_plan(text, key=None, fish=None):
    """(вид рыбы, макет, сцена, описание сцены) для поста или вопроса; None — рыба на картинке не нужна. key и fish — для викторины (там они заданы явно)."""
    if key is None:
        ms = main_scene(text); sp, named = fish_for(text, ms[0] if ms else None); en = sp[0][1]
        if not ms: return fish_look(text, "fishany", en) if named else None
        key, kind = ms[0], ms[1]
        if key == "sunfish": return fish_look(text, key, "pumpkinseed")
        if kind == "thing" or key not in FISH_VIEW: return None
        if kind == "env" and not (named and (key not in _ABOVE or find_terms(SPECIES, headline(text), 1)) and key not in _NO_FISH): return None
    else: en = fish or fish_for(text, key)[0][0][1]
    return fish_look(text, key, en)

def fish_look(text, key, en):
    """Макет и сцена для темы: зависят от текста, но недавние сцены не повторяются."""
    if en == "crucian carp" and not re.search(r"золот", text, re.I): en = "any crucian"                # просто «карась» — и золотой, и серебристый
    lay, water = (x.split() for x in FISH_VIEW[key]); layout = lay[pick_of(text, len(lay), "m")]
    vs = [(w, v) for w in water for v in ({**WATER, **ABOVE})[w]]; k = pick_of(text, len(vs), "s"); vs = vs[k:] + vs[:k]; w, v = min(vs, key=lambda x: last_seen(x[1][:80]))
    return en, layout, w, v if w in ABOVE else SCENE_HEAD + v + "." + SCENE_TAIL

LOOK_MODELS = ("@cf/google/gemma-4-26b-a4b-it", "@cf/meta/llama-4-scout-17b-16e-instruct", "@cf/mistralai/mistral-small-3.1-24b-instruct")   # зрячие модели, по очереди: ≈ 3, 26 и 20 нейронов за вопрос
def see(im, question):
    """Ответ зрячей модели на вопрос о картинке («yes»/«no»); пустая строка — ни одна не ответила."""
    b = io.BytesIO(); im.convert("RGB").resize((768, 576)).save(b, "JPEG", quality=88)
    msg = [{"role": "user", "content": [{"type": "text", "text": question + " Answer with one word: yes or no."}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()}}]}]
    for m in LOOK_MODELS:
        if "eye:" + m in FAILED: continue
        try:
            t = _llm_text(cf_run(m, {"messages": msg, "temperature": 0, "max_tokens": 20, **({"chat_template_kwargs": {"enable_thinking": False}} if "gemma" in m else {})}, tries=1, budget=BUDGET_MAIN)).strip().lower()
            if t[:2] in ("ye", "no"): return t
            say(f"зрячая модель {model_name(m)} ответила непонятно:", t[:80])
        except Exception as e: say(f"зрячая модель {model_name(m)} не ответила:", str(e)[:160])
        FAILED.add("eye:" + m)
    return ""
def scene_guests(im):
    """Есть ли в пустой сцене рыба, человек или животное. Никто не ответил — считаем, что нет: картинка важнее проверки."""
    return see(im, "Is there any fish, animal or person in this picture?").startswith("yes")

def draw_scene(prompt):
    """Пустая сцена 4:3: дешёвая модель; не ответила — следующая. Если в сцену попала рыба или человек, сцена рисуется заново (не больше трёх раз)."""
    from PIL import Image
    last = None; W, H = SCENE_SIZE
    for m in SCENE_CHAIN:
        if m in FAILED: continue
        for _ in range(3 if m == SCENE_CHAIN[0] else 1):
            try: im = Image.open(io.BytesIO(paint(m, prompt, None, BUDGET_ALL, SCENE_SIZE))).convert("RGB")
            except Exception as e:
                last = e
                if getattr(e, "status", 0) != 400: FAILED.add(m)
                break
            w, h = im.size; k = max(W / w, H / h)
            if (w, h) != (W, H): im = im.resize((max(W, round(w * k)), max(H, round(h * k))), Image.LANCZOS); x, y = (im.size[0] - W) // 2, (im.size[1] - H) // 2; im = im.crop((x, y, x + W, y + H))
            if not scene_guests(im): return fish_tools()[0].no_porthole(im)
            last = ApiError(200, "в пустую сцену попадало что-то живое"); say("в пустой сцене что-то живое, рисую заново")
        if "daily free allocation" in str(last) or "живое" in str(last): break
    raise last or ApiError(0, "ни одна модель не нарисовала сцену")

def fish_picture(plan, art=False):
    """(картинка, описание для журнала). Рыба с фото (art — нарисованная по точному рисунку вида) в новой сцене; снимок, который не скачался или не прошёл проверку, заменяется следующим.
    Если модели не нарисовали сцену (кончился лимит, сбой), фоном становится простая вода из scene.py: картинка у поста о рыбе есть всегда."""
    en, layout, water, prompt = plan; queue = photo_queue(en, art); cuts = []; used = []; errs = []
    if not queue: raise ApiError(0, f"нет фото рыбы: {en}")
    if art and layout == "school": queue = (queue * 3)[:3]                                              # каждый раз рыба рисуется заново, поэтому стая и по одному образцу получится разной
    scene, _ = fish_tools(); need = min(3, len(queue)) if layout == "school" else 1
    for p in queue[:need + 3]:
        try: cuts.append(fish_cut(p)); used.append(p)
        except Exception as e: errs.append(f"{p['f'][:50]}: {str(e)[:160]}")
        if len(cuts) == need: break
    if errs: IMG_NOTES.append(FISH_NOTES[0] + ": " + "; ".join(errs))
    if not cuts: raise ApiError(0, "ни один снимок рыбы не подошёл")
    import numpy as np
    rng = np.random.default_rng(); low = en in ON_BOTTOM and water in GROUND
    try: bg = draw_scene(prompt)
    except Exception as e:
        say("сцену модель не нарисовала, беру простую воду:", why(e)); bg = scene.water(SCENE_SIZE, rng); prompt = "простая вода без модели"; low = False; layout = {"feed": "whole", "bottom": "whole", "air": "rise"}.get(layout, layout)
    if used[0].get("w") and layout in ("head", "flank"): layout = "whole"                                # эта рыба свёрнута кольцом: крупно в кадр отдельно попал бы её хвост
    eyes = [tuple((p.get("eye") or (.93, .42))[:2]) for p in used]
    for i, p in enumerate(used):
        if not art and photo_id(p) in USED_FISH: cuts[i], eyes[i] = scene.vary(cuts[i], eyes[i], rng); say("снимок уже выходил — рыба в другом повороте и тоне:", p["f"][:60])
    if layout == "school": cuts += [scene.vary(c, (.93, .42), rng)[0] for c in cuts[:3] for _ in range(2)]                    # в стае рыбы похожи, но не одинаковы
    eye = eyes[0]; img = scene.build(bg, cuts, layout, rng, eye, bottom=low)
    if see(img, "Is a fish clearly visible in this picture?").startswith("no"):                          # рыба потерялась в темноте или мути — нужна сцена посветлее
        say("рыбу плохо видно, беру светлую сцену"); prompt = SCENE_HEAD + random.choice(WATER["open"]) + "." + SCENE_TAIL
        try: bg = draw_scene(prompt)
        except Exception: bg = scene.water(SCENE_SIZE, rng); prompt = "простая вода без модели"
        layout = "whole"; img = scene.build(bg, cuts, layout, rng, eye, bottom=False)
    img = scene.jpeg(img); TAKEN[:] = used; return img, f"рыба {'по рисунку' if art else 'с фото'}: {en}, {used[0]['f']}; макет {layout}; сцена: {prompt}"

FISH_LOOK = {   # как назвать рыбу рисующей модели и 4–6 проверенных примет вида (FishBase, Wikipedia, рыбоохранные службы); нужны, только когда свободного фото нет
    "wels catfish": ("wels catfish (Silurus glanis)", "a long body with slimy scaleless dark green-brown mottled skin and a pale yellowish-white belly, a broad flat head with very small eyes and a wide mouth, two long barbels on the upper jaw and four shorter barbels on the lower jaw, a small dorsal fin set far forward and a long anal fin that reaches the tail"),
    "northern pike": ("northern pike (Esox lucius)", "a long slim olive-green body with rows of pale yellow spots, a whitish belly, a long flat duck-bill snout with sharp teeth, and one dorsal fin set far back near the tail"),
    "perch": ("perch (Perca fluviatilis)", "a greenish-gold body with five to eight wide dark vertical bars, a white belly, a tall spiny front dorsal fin and a soft rear dorsal fin, and orange-red pelvic and anal fins"),
    "zander": ("zander (Sander lucioperca)", "a long slim grey-green body with faint dark vertical bands, a white belly, large glassy eyes, a pointed head with two fang-like front teeth, two dorsal fins with rows of black spots, and pale pelvic and anal fins"),
    "common carp": ("common carp (Cyprinus carpio)", "a large thick golden-olive body with big scales, thick lips with two pairs of barbels, one long dorsal fin, and yellowish-orange lower fins"),
    "bream": ("freshwater bronze bream (Abramis brama)", "a deep flat body about two and a half times as long as it is deep, a humped back rising behind a small head, a small dark eye, a short blunt snout with a small downturned mouth, a dark olive-brown back and dull golden-bronze sides with small neat scales, one short pointed triangular dorsal fin just behind the middle of the back, a very long anal fin, a deeply forked tail and dark grey-brown fins"),
    "roach": ("roach fish (Rutilus rutilus)", "a silvery body with a bluish back and a white belly, a red eye, red-orange fins, and a dorsal fin above the pelvic fins"),
    "crucian carp": ("crucian (Carassius carassius)", "a deep oval golden-bronze body with a greenish back and regular large scales, a small head with a small eye and a small mouth with thin lips, one long low dorsal fin that runs along most of the back, dull reddish fins and a slightly notched tail"),
    "silver crucian": ("silver crucian (Carassius gibelio)", "a deep silver-grey body with a darker olive-grey back and large neat scales, a small head with a small mouth and no barbels, one long dorsal fin with a straight edge that runs along most of the back, grey fins and a slightly forked tail"),
    "trout": ("trout", "a slim streamlined body with many small dark spots, a pale belly, a small adipose fin near the tail and a nearly square tail"),
    "rainbow trout": ("rainbow trout (Oncorhynchus mykiss)", "a slim silvery body with a pink-red stripe along the side, small black spots on the back, sides and tail, and a small adipose fin"),
    "brown trout": ("brown trout (Salmo trutta)", "a slim golden-brown body with black spots and red spots with pale rings, a cream belly, and a small adipose fin"),
    "salmon": ("salmon (Salmo salar)", "a streamlined silver body with a blue-grey back, a few small black spots above the side line, a small pointed head, a small adipose fin and a slightly forked tail"),
    "grayling": ("grayling (Thymallus thymallus)", "a slim silvery-grey body with small black spots, a small head with a small mouth, and a large tall dorsal fin with rows of dark spots and a reddish edge"),
    "burbot": ("burbot (Lota lota)", "a long body tapering to the tail, olive-brown skin with dark marbled blotches, a flat head with a wide mouth, one barbel under the chin, a long second dorsal fin and a rounded tail"),
    "tench": ("tench (Tinca tinca)", "a dark olive-brown back and brownish-bronze sides, skin covered with very fine tiny scales like a fine-grained texture under a layer of slime, a small bright orange-red eye, an elongated thickset body with a deep thick tail stalk, a small triangular head with a blunt snout and a small mouth with fleshy lips and one tiny barbel at each corner, thick fleshy opaque dark fins with rounded edges and no visible spiky rays, a short high rounded dorsal fin in the middle of the back, large rounded pelvic fins, and a broad tail fin with an almost straight edge"),
    "asp": ("asp fish (Leuciscus aspius)", "a long silvery body with a dark green-blue back, a pointed head with a large mouth and a jutting lower jaw, and grey fins"),
    "chub": ("chub (Squalius cephalus)", "a thick round body with a broad blunt head, large silvery-brass scales with dark edges, a dark tail and orange-red lower fins"),
    "ruffe": ("ruffe (Gymnocephalus cernua)", "a small olive-brown body with dark spots, a yellowish belly, large glassy eyes, a small downturned mouth, and one long spiny dorsal fin with rows of black spots"),
    "eel": ("eel (Anguilla anguilla)", "a long thin rounded body with smooth slimy skin, a dark olive-brown back and a yellowish belly, a small head with small eyes, and one long fin running around the tail"),
    "sturgeon": ("sturgeon (Acipenser)", "a long grey body without scales but with rows of bony plates along the back and sides, a pointed snout with four barbels underneath, a mouth on the underside of the head, and a tail with a longer upper lobe"),
    "bleak": ("bleak (Alburnus alburnus)", "a small slim flat silver body, a pointed head, a large eye, a small upturned mouth, pale fins and a forked tail"),
    "silver carp": ("silver carp (Hypophthalmichthys molitrix)", "a deep silver body with tiny scales, a large head with eyes set low, an upturned mouth, and a white belly"),
    "wild carp": ("wild carp (Cyprinus carpio)", "a long muscular golden body with large regular scales, a brownish-green back, thick lips with two pairs of barbels, one long dorsal fin and reddish lower fins"),
    "grass carp": ("grass carp (Ctenopharyngodon idella)", "a long thick olive-silver body with large dark-edged scales, a broad blunt head, a terminal mouth, a short dorsal fin and grey fins"),
    "white bream": ("freshwater silver bream (Blicca bjoerkna)", "a deep flat shiny silver body, a large eye, orange-red bases of the pectoral and pelvic fins, grey dorsal and tail fins and a forked tail"),
    "round goby": ("round goby (Neogobius melanostomus)", "a small brownish-grey body with dark blotches, a large head, eyes set high on top of the head, a black spot on the first dorsal fin, and pelvic fins joined into a round disc on the belly"),
    "sabrefish": ("sabrefish (Pelecus cultratus)", "a long slim flat silver body with a straight back and a curved belly, an upturned mouth, long pointed pectoral fins and pale fins"),
    "ide": ("ide fish (Leuciscus idus)", "a thick silvery body with a greyish-olive back, a small head, yellow eyes, reddish lower fins and a forked tail"),
    "common barbel": ("common barbel (Barbus barbus)", "a long slim bronze-brown body with a pale belly, a long snout with thick lips and four barbels, a mouth on the underside, and orange-tinged fins"),
    "gudgeon": ("gudgeon (Gobio gobio)", "a small long round body, brownish above and silvery on the sides with a row of dark spots, one barbel at each corner of the mouth, and spotted fins"),
    "volga pikeperch": ("volga pikeperch (Sander volgensis)", "a small slim silvery-grey body with clear dark vertical bars, large glassy eyes, two dorsal fins with dark spots, and pale fins"),
    "weatherfish": ("weatherfish (Misgurnus fossilis)", "a long thin rounded brown body with dark and yellowish stripes along it, small eyes, short barbels around the mouth and a rounded tail"),
    "rudd": ("rudd (Scardinius erythrophthalmus)", "a deep golden-green body, a yellow-orange eye, an upturned mouth, a dorsal fin set behind the pelvic fins, and red lower fins and tail"),
    "blue bream": ("freshwater blue bream (Ballerus ballerus)", "a slim flat pale silver body, a small eye, a small upturned mouth, a long anal fin and pale fins"),
    "sterlet": ("sterlet (Acipenser ruthenus)", "a small slim grey body with rows of whitish bony plates, a long narrow pointed snout with fringed barbels underneath, a whitish belly and a tail with a longer upper lobe"),
    "bitterling": ("bitterling (Rhodeus amarus)", "a tiny deep silver body with a grey-green back, a thin green-blue stripe along the rear half of the side, and pale orange fins"),
    "vimba": ("vimba (Vimba vimba)", "a slim silver body with a dark blue-grey back, a rounded snout above a small mouth on the underside, a long anal fin and reddish bases of the lower fins"),
    "pumpkinseed": ("pumpkinseed sunfish (Lepomis gibbosus)", "a small deep round body, olive-green with orange and blue spots, wavy blue lines on the cheek, a black ear flap with a red spot and one long dorsal fin with a spiny front part"),
    "minnow": ("common minnow (Phoxinus phoxinus)", "a tiny slim rounded body, olive-brown above with a row of dark blotches along the side, a blunt snout and pale fins"),
}
FISH_LOOK["any crucian"] = FISH_LOOK["silver crucian"]

CATFISH_PROMPTS = (
    "A huge wels catfish lying motionless in ambush on the river bottom beside a sunken log, side view of the whole fish. "
    "Eel-like long body, smooth scaleless mottled dark skin, wide flat head, tiny eyes, two long whisker-like barbels, a very long anal fin, small dorsal fin. "
    "Murky green water with small roach fish in the distance, photorealistic underwater photo, natural light, sharp focus, high detail",
    "A huge wels catfish lying motionless in ambush on the river bottom, side view of the whole fish, eel-like long body, smooth scaleless mottled skin, "
    "wide flat head, two long whisker-like barbels, a very long anal fin. "
    "Murky green water, photorealistic underwater photo, natural light, sharp focus, high detail",
    "A huge wels catfish resting in a deep river hole among large dark stones, side view of the whole fish. "          # описание сома то же, меняется только место
    "Eel-like long body, smooth scaleless mottled dark skin, wide flat head, tiny eyes, two long whisker-like barbels, a very long anal fin, small dorsal fin. "
    "Dim greenish water, photorealistic underwater photo, natural light, sharp focus, high detail",
    "A huge wels catfish lying under an overhanging river bank with tree roots, side view of the whole fish. "
    "Eel-like long body, smooth scaleless mottled dark skin, wide flat head, tiny eyes, two long whisker-like barbels, a very long anal fin, small dorsal fin. "
    "Murky brown-green water, photorealistic underwater photo, natural light, sharp focus, high detail",
)

WORDS_OK = {"wels catfish": "Does this picture show one large catfish with a wide flat head, long whiskers and smooth skin without scales?"}
def fish_words(plan, text):
    """Рыба по описанию: сом — по четырём описаниям, проверенным вручную, остальные — по приметам вида. Рисует основная модель."""
    from_list = plan[0] == "wels catfish"
    if from_list: k = pick_of(text, len(CATFISH_PROMPTS)); p = min(CATFISH_PROMPTS[k:] + CATFISH_PROMPTS[:k], key=lambda x: last_seen(x[:120]))      # чередуются
    else:
        name, look = FISH_LOOK[plan[0]]; place = plan[3].replace(SCENE_HEAD, "").replace(SCENE_TAIL, "").split("Nobody in the frame")[0].strip(" .")
        p = (f"A single {name}, realistic natural proportions and normal-sized fins, the only fish in the picture, side view of the whole fish. The fish has {look}. Place: {place}. "
             "Photorealistic underwater photo, natural light, sharp focus, high detail. No people, no text")
    q = WORDS_OK.get(plan[0], "Does this picture show one whole fish that looks natural, with a normal head, one tail and normal fins?"); first = None
    for _ in range(2):
        try: img = gen_image(p)
        except Exception:
            if first: break
            raise
        first = first or img
        try: from PIL import Image; bad = see(Image.open(io.BytesIO(img)), q).startswith("no")
        except Exception as e: bad = False; say("проверить картинку не удалось:", str(e)[:120])
        if not bad: first = img; break
        say("рыба вышла неудачно, рисую ещё раз")
    if from_list: TAKEN[:] = [BY_WORDS]
    return first, p

FEW_PHOTOS = 4
def art_turn(photos, arts):
    """Свободных фото вида мало — через раз рыбу рисует модель по точному рисунку, чтобы одни и те же фото не мелькали."""
    if not arts or not 0 < len(photos) < FEW_PHOTOS: return False
    mine = {photo_id(p): bool(p.get("art")) for p in photos + arts}; return next((not mine[i] for i in reversed(USED_FISH) if i in mine), False)

BY_WORDS = {"f": "сом по описанию"}      # отметка в state.json: этого сома нарисовали по описанию
def fish_ways(en):
    """Чем показать рыбу, по порядку: fish — настоящее фото, fish-art — точный рисунок вида, оживлённый моделью, fish-words — описание вида словами."""
    photos, arts = fish_photos(en), fish_photos(en, True); ways = ["fish"] * bool(photos) + ["fish-art"] * bool(arts) + ["fish-words"]; last = {n: i for i, n in enumerate(USED_FISH)}
    if art_turn(photos, arts): return ["fish-art", "fish", "fish-words"]
    if en == "wels catfish" and arts and not photos and last.get(photo_id(BY_WORDS), -1) < min(last.get(photo_id(p), -1) for p in arts): return ["fish-words", "fish-art"]      # свободных фото сома нет: старые рисунки и проверенное описание чередуются
    return ways

def fish_any(plan, text, problems):
    """Картинка с рыбой есть у каждого поста о рыбе: (картинка, описание, источник) или None, если не ответила ни одна модель."""
    way = {"fish": lambda: fish_picture(plan), "fish-art": lambda: fish_picture(plan, True), "fish-words": lambda: fish_words(plan, text)}
    for src in fish_ways(plan[0]):
        try:
            if src != "fish-words": fish_tools()                                                         # рыбу по описанию модель рисует целиком сама: библиотеки для неё не нужны
            img, p = way[src](); return img, p, src
        except Exception as e: TAKEN.clear(); problems.append(f"{FISH_NOTES[1] if src == 'fish' else 'рыба по описанию' if src == 'fish-words' else 'рыба по рисунку'}: {why(e)}")
    return None

FISH_NOTES = ("не подошли снимки рыбы", "рыба с фото")
def note_fish(st):
    """Запоминает снимки с этой картинки, чтобы они вернулись нескоро."""
    if TAKEN: st["fish"] = (st.get("fish", []) + [photo_id(p) for p in TAKEN])[-600:]

def make_visual(text, rubric):
    """(фото|None, использованное описание, его источник, список проблем)"""
    problems = []; FAILED.clear(); TAKEN.clear(); plan = fish_plan(text)
    if plan:
        got = fish_any(plan, text, problems)
        if got: return (*got, problems + take_notes())
        p, src = plan[3], "water"                                      # не ответила ни одна модель: последняя попытка — просто вода
    else:
        ms = main_scene(text); raw, info = llm_prompt(text)
        if raw: src = "llm:" + info
        else: problems.append("промпт-модель: " + info); src = "template" if ms else "rubric"
        p = compose(text, raw or "", rubric)
    if "photo" not in p.lower(): p = p.rstrip(". ") + ", " + STYLE
    p = p[:1900]
    try: img = gen_image(p); return img, p, src, problems + take_notes()
    except Exception as e: problems.append(f"фото-модель: {e}")
    if src.startswith("llm:"):
        p2 = compose(text, "", rubric)
        try: img = gen_image(p2); return img, p2, "template(after-fail)", problems + take_notes()
        except Exception as e: problems.append(f"фото-модель (запасное описание): {e}")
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

def git(cwd, *args):
    r = subprocess.run(["git", "-c", "user.name=autopost-bot", "-c", "user.email=autopost-bot@users.noreply.github.com", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    if r.returncode: say("git", args[0] + ":", mask((r.stderr or r.stdout).strip()[-300:]))
    return r.returncode == 0

def push_state(path, msg):
    """Сохраняет state.json в репозиторий. True — отметка точно в GitHub. На своём компьютере (не в GitHub Actions) ничего не отправляет."""
    if env("GITHUB_ACTIONS") != "true": return True
    p = Path(path).resolve(); d = str(p.parent)
    try:
        git(d, "add", "--", p.name)
        if subprocess.run(["git", "diff", "--cached", "--quiet", "--", p.name], cwd=d, timeout=60).returncode: git(d, "commit", "-q", "-m", msg, "--", p.name)
        for i in range(4):
            if git(d, "push", "-q"): return True
            sleep(4 * (i + 1))
            if not git(d, "pull", "--rebase", "-q"): git(d, "rebase", "--abort")
    except Exception as e: say("не удалось сохранить отметку:", mask(e))
    return False

class NotSaved(Exception): pass
UNSURE_NOTE = "Telegram не подтвердил отправку {}. Обычно сообщение при этом выходит, поэтому второй раз бот его не шлёт. Загляните в канал: если поста нет, запустите Actions → Автопост → Run workflow → галочка «Опубликовать… сейчас»."

def publish(path, new, action):
    """Сначала отметка «за сегодня вышло» попадает в GitHub, потом публикация. Не сохранилась отметка — поста нет (иначе он вышел бы ещё раз на
    следующем запуске). Не вышел пост — отметка возвращается назад."""
    p = Path(path); old = p.read_text(encoding="utf-8") if p.exists() else None
    def back():
        if old is None: p.unlink(missing_ok=True)
        else: p.write_text(old, encoding="utf-8")
    save_state(path, new)
    if not push_state(path, f"state: {new['posted_slots'][-1]}"): back(); raise NotSaved("GitHub не принял отметку о публикации")
    try: ok = action()
    except Exception:
        back()
        if not push_state(path, "state: публикация не удалась, отметка снята"):
            alert("⚠️ Пост не вышел, а отметка о нём осталась в GitHub. Запустите вручную: Actions → Автопост → Run workflow → галочка «Опубликовать… сейчас».")
        raise
    if ok is False:                                                    # Telegram не принял (для викторины): день свободен
        back(); push_state(path, "state: отметка снята")
    return ok

def tell_dead(st):
    """Один раз пишет владельцу о моделях, которые Cloudflare отключил."""
    new = sorted(DEAD - set(st.get("dead_told", [])))
    if not new: return
    st["dead_told"] = sorted(set(st.get("dead_told", [])) | set(new))
    alert("ℹ️ Cloudflare отключил модель: " + ", ".join(new) + ". Бот сам перешёл на запасную, посты выходят. Когда будет удобно, попросите Claude заменить её в autopost.py.")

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
    new = json.loads(json.dumps(st)); new.setdefault("quiz_used", []).append(q["id"]); new.setdefault("posted_slots", []).append(slot); note_fish(new)
    new.setdefault("log", []).append({"quiz": q["id"], "n": q["post"], "slot": slot, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "photo": True, "prompt_src": "quiz-fish" if TAKEN else "quiz", "prompt": prompt})
    notes = []
    def send():
        try: done, more = send_quiz(chat, q, img, quiz_tags(q, plan))
        except Unsure as e: done, more = True, [UNSURE_NOTE.format(e)]
        notes.extend(more); return done
    ok = publish(a.state, new, send)
    for n in notes: say("  замечание:", n)
    if not ok:
        alert(f"⚠️ Telegram не принял викторину №{q['id']}. Сегодня выходит обычный пост, а эта викторина больше не предлагается.\n" + "\n".join(notes)[:3000])
        st.setdefault("quiz_used", []).append(q["id"]); return None
    st.clear(); st.update(new); tell_dead(st); save_state(a.state, st); say(f"✅ викторина №{q['id']} опубликована")
    if notes: alert((f"⚠️ Викторина №{q['id']}. " if notes[-1].startswith(UNSURE_NOTE[:20]) else f"⚠️ Викторина №{q['id']} вышла, но картинка ушла отдельным сообщением.\n") + "\n".join(notes)[:3000])
    return 0

def cmd_post(a):
    try: return do_post(a)
    except NotSaved as e:
        say("❌", e, "— пост не публикую, чтобы он не вышел дважды. Попробую на следующем запуске.")
        if a.force or kyiv_now().hour >= WINDOW[1] - 1: alert(f"❌ {e}, поэтому пост пока не вышел (иначе он мог бы выйти дважды). Проверьте в GitHub: Settings → Actions → General → Workflow permissions → Read and write permissions.")
        return 1

def do_post(a):
    full = load_plan(a.plan); plan = [r for r in full if not is_holiday(r)]; st = load_state(a.state); now = kyiv_now(); TOLD.update(st.get("dead_told", []))
    RECENT[:] = [e["prompt"] for e in st.get("log", [])[-RECENT_POSTS:] if e.get("prompt")]; USED_FISH[:] = st.get("fish", [])
    slot, status = slot_for(now, posted_dates(st), a.force); day = dt.date.fromisoformat(slot[:10])
    row, moved = pick_post(plan, st, day); holiday = holiday_for(full, day)
    if holiday: row, moved = holiday, {}                               # очередь обычных постов не сдвигается
    say(f"Киев сейчас: {now:%Y-%m-%d %H:%M}; день: {slot[:10]}; следующий пост: №{row['n'] if row else '—'}; пройдено строк плана: {st['next_index']} из {len(plan)}")
    if not a.force:
        if status == "outside" and now.hour == WINDOW[1] and st.get("posted_slots") and now.date() not in posted_dates(st) and st.get("warned") != str(now.date()):
            alert("⚠️ Сегодня пост не вышел. Чтобы опубликовать его сейчас: Actions → Автопост → Run workflow → галочка «Опубликовать… сейчас» → Run.")
            if not a.dry_run: st["warned"] = str(now.date()); save_state(a.state, st)
            return 0
        if status == "outside": say(f"Сейчас вне окна публикации ({WINDOW[0]}:00–{WINDOW[1]}:00 по Киеву). Ничего не делаю."); return 0
        if status == "done": say(f"Пост за {slot[:10]} уже опубликован. Ничего не делаю."); return 0
    quiz = None if holiday else pick_quiz(load_quiz(a.quiz), plan, st, day)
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
    say(f"картинка ({src}): {prompt}"); say("потрачено нейронов:", ", ".join(f"{model_name(m)} {n}" for m, n in SPENT) or "0")
    for p in problems: say("  проблема:", p)
    tags = post_tags(row["text"], row["rubric"]); say("хештеги:", tags)
    ask = weekly_question(row["rubric"], tags, st, day)
    if ask and not has_comments(chat): say("комментарии к каналу не подключены, вопрос подписчикам не добавляю"); ask = ""
    if ask: st["asked"] = (st.get("asked", []) + [ask_id(ask)])[-300:]; say("вопрос подписчикам:", ask)
    tail = (f"\n\n💬 {ask} {ASK_TAILS[pick_of(ask, len(ASK_TAILS))]}" if ask else "") + "\n\n" + tags
    st.update(moved); st.setdefault("posted_slots", []).append(slot); note_fish(st)
    st.setdefault("log", []).append({"n": row["n"], "slot": slot, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                      "photo": bool(img), "prompt_src": src, "prompt": prompt})
    with_photo = [False]
    def send():
        try: with_photo[0] = send_post(chat, row["text"] + tail, img, bold_title(row["text"], row["rubric"]) + html.escape(tail, quote=False))
        except Unsure as e: with_photo[0] = bool(img); problems.append(UNSURE_NOTE.format(e))
        return True
    publish(a.state, st, send); with_photo = with_photo[0]              # не вышло — исключение, отметка снимается
    quiet = [p for p in problems if p.startswith(FISH_NOTES)]           # о сбое со снимком рыбы пишу владельцу не чаще раза в неделю: посты выходят и так
    if quiet and st.get("ref_told") and (day - dt.date.fromisoformat(st["ref_told"])).days < 7: problems = [p for p in problems if p not in quiet]
    elif quiet: st["ref_told"] = str(day)
    st["log"][-1]["photo"] = with_photo; tell_dead(st); save_state(a.state, st)
    say(f"✅ пост №{row['n']} опубликован {'с фото' if with_photo else 'ТЕКСТОМ (без фото)'}")
    if not with_photo or problems:
        alert(f"⚠️ Пост №{row['n']} вышел {'без фото' if not with_photo else 'с фото, но были сбои'}.\n" + "\n".join(problems)[:3000])
    return 0

def test_post_for(plan, word):
    """Пост для проверки рыбы: первый пост о ней, где она видна целиком."""
    w = word.strip().lower(); en = next((e for e, words in FISH_WORDS.items() if w in words.split()), None) or next((e for u, e, _ in SPECIES if u == w), None)
    if not en: raise ApiError(0, f"не знаю рыбу «{word}». Можно: " + ", ".join(sorted(v.split()[0] for v in FISH_WORDS.values())))
    for r in plan:
        p = fish_plan(r["text"])
        if p and p[0] == en and p[1] in ("whole", "big", "rise", "bottom"): return r
    raise ApiError(0, f"в плане нет поста, где «{word}» видно целиком")
def test_send(admin, row, img, prompt, src, problems):
    """Пробный пост в личку: картинка с текстом, как в канале, и отдельно — как она сделана."""
    tags = post_tags(row["text"], row["rubric"]); head = f"🧪 ТЕСТ · пост №{row['n']} · {row['rubric']}\n\n"
    text = head + row["text"] + "\n\n" + tags
    if img: send_post(admin, text, img, html.escape(head, quote=False) + bold_title(row["text"], row["rubric"]) + "\n\n" + html.escape(tags, quote=False))
    else: tg("sendMessage", {"chat_id": admin, "text": text[:3800] + "\n\n❌ картинка не получилась"})
    tg("sendMessage", {"chat_id": admin, "text": (f"Как сделана картинка ({src}):\n{prompt}" + ("\n\nсбои:\n" + "\n".join(problems) if problems else ""))[:4000]})
def spent_text(): n = sum(float(x) for _, x in SPENT if re.fullmatch(r"[\d.]+", x)); return f"Потрачено {round(n)} из 10 000 бесплатных нейронов Cloudflare за сутки." if SPENT else "Лимит Cloudflare не потрачен."

def cmd_test(a):
    full = load_plan(a.plan); plan = [r for r in full if not is_holiday(r)]; st = load_state(a.state); admin = env("ADMIN_CHAT_ID"); USED_FISH[:] = st.get("fish", [])
    if not admin: raise ApiError(0, "не задан ADMIN_CHAT_ID (ваш личный чат)")
    if a.n: rows = [r for r in full if int(r["n"]) == a.n]
    elif a.fish: rows = [test_post_for(plan, a.fish)]
    else:                                                               # разные рыбы и одна картинка не о рыбе
        rows = []; seen = set()
        for r in plan[st["next_index"]: st["next_index"] + 400]:
            p = fish_plan(r["text"]); k = p[0] if p else None
            if k not in seen: seen.add(k); rows.append(r)
            if len(rows) >= max(1, a.count): break
    if not rows: raise ApiError(0, f"в плане нет поста №{a.n}")
    good = 0
    for row in rows:
        restart_clock(); img, prompt, src, problems = make_visual(row["text"], row["rubric"]); good += bool(img); test_send(admin, row, img, prompt, src, problems)
    tg("sendMessage", {"chat_id": admin, "text": f"🧪 Тест окончен: картинок {good} из {len(rows)}. В канал ничего не ушло. {spent_text()}"})
    say(f"тест: картинок {good} из {len(rows)}; {spent_text()}"); return 0 if good else 1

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
        p, info = llm_prompt("Плетений шнур не тягнеться, тому дотик риби одразу видно на вершинці.")
        line(bool(p), "Cloudflare: модель-«сценарист» " + (f"работает ({info})" if p else f"не ответила: {info}"))
    if me and env("CHANNEL_ID"):
        say("✅ комментарии к каналу подключены: по средам бот добавляет к посту вопрос" if has_comments(env("CHANNEL_ID")) else "ℹ️ группа с комментариями к каналу не подключена: вопросов подписчикам не будет")
    ps = {k: g for k in fish_list() if (g := [p for p in fish_list()[k] if not p.get("art")])}; say(f"ℹ️ снимков рыб: {sum(map(len, ps.values()))}, видов: {len(ps)}; рисунков-образцов: {sum(bool(p.get('art')) for v in fish_list().values() for p in v)}")
    try: cut = fish_cut(photo_queue(next(iter(ps)))[0]); line(True, f"рыба вырезается с фото: {cut.size[0]}×{cut.size[1]}")
    except Exception as e: line(False, f"рыба с фото не вырезается: {str(e)[:400]}")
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
    t = sub.add_parser("test"); t.add_argument("--count", type=int, default=3); t.add_argument("--n", type=int, default=0); t.add_argument("--fish", default="")
    sub.add_parser("check"); sub.add_parser("whoami")
    a = ap.parse_args()
    try: return {"post": cmd_post, "test": cmd_test, "check": cmd_check, "whoami": cmd_whoami}[a.cmd](a)
    except Exception as e:
        say("❌ ошибка:", mask(e))
        if a.cmd == "post" and not getattr(a, "dry_run", False): alert(f"❌ Автопостинг упал: {mask(e)}\nСостояние не менялось — следующий запуск попробует снова.")
        if a.cmd == "test": alert(f"❌ Тест не получился: {mask(e)}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
