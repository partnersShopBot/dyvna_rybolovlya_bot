import time, urllib.request
UA = "DyvnaRybolovlyaBot/1.0 (https://github.com/partnersShopBot/dyvna_rybolovlya_bot)"
def get(url, tries=5):
    for i in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=90).read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 404): return None
            time.sleep(min(60, int(e.headers.get("Retry-After") or 0) or 4 * (i + 1)))
        except Exception: time.sleep(3 * (i + 1))
LAT = {'wels_catfish': 'Silurus glanis', 'northern_pike': 'Esox lucius', 'perch': 'Perca fluviatilis', 'common_carp': 'Cyprinus carpio', 'zander': 'Sander lucioperca', 'bream': 'Abramis brama', 'roach': 'Rutilus rutilus', 'silver_crucian': 'Carassius gibelio', 'crucian': 'Carassius carassius', 'rainbow_trout': 'Oncorhynchus mykiss', 'brown_trout': 'Salmo trutta', 'salmon': 'Salmo salar', 'grayling': 'Thymallus thymallus', 'burbot': 'Lota lota', 'tench': 'Tinca tinca', 'asp': 'Leuciscus aspius', 'chub': 'Squalius cephalus', 'ruffe': 'Gymnocephalus cernua', 'eel': 'Anguilla anguilla', 'sturgeon': 'Acipenser gueldenstaedtii', 'sterlet': 'Acipenser ruthenus', 'bleak': 'Alburnus alburnus', 'silver_carp': 'Hypophthalmichthys molitrix', 'bighead': 'Hypophthalmichthys nobilis', 'grass_carp': 'Ctenopharyngodon idella', 'white_bream': 'Blicca bjoerkna', 'round_goby': 'Neogobius melanostomus', 'sabrefish': 'Pelecus cultratus', 'ide': 'Leuciscus idus', 'barbel': 'Barbus barbus', 'gudgeon': 'Gobio gobio', 'volga_pikeperch': 'Sander volgensis', 'weatherfish': 'Misgurnus fossilis', 'rudd': 'Scardinius erythrophthalmus', 'blue_bream': 'Ballerus ballerus', 'bitterling': 'Rhodeus amarus', 'vimba': 'Vimba vimba', 'minnow': 'Phoxinus phoxinus', 'pumpkinseed': 'Lepomis gibbosus'}
OTHER = ['Carassius auratus', 'Acipenser stellatus', 'Acipenser baerii', 'Huso huso', 'Micropterus salmoides', 'Perca flavescens', 'Sander vitreus', 'Esox masquinongy', 'Salvelinus fontinalis', 'Pseudorasbora parva', 'Chondrostoma nasus', 'Hucho hucho', 'Coregonus lavaretus', 'Ameiurus nebulosus']
