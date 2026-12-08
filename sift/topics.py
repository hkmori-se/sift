"""Topic filters for chats: "only these topics" or "everything except these".

With an AI connected, messages are classified by meaning (engine.Engine._classify).
Without AI, these word lists are used: a message matches a topic when it contains a word that
starts with one of the stems below (so "автомобиля", "автомобили" match "автомобил"). The lists
cover the most common words in several languages; people add their own words for the rest.
"""
import hashlib
import json
import re

# id → English label (translated in the panel) and word stems by language
CATALOG: dict[str, dict] = {
    "cars": {"label": "Cars", "words": [
        "car", "cars", "sedan", "suv", "hatchback", "crossover", "pickup", "minivan", "toyota", "bmw",
        "mercedes", "audi", "volkswagen", "vw ", "tesla", "lada", "kia", "hyundai", "skoda", "renault",
        "автомоб", "машин", "авто ", "авто,", "седан", "кроссовер", "внедорож", "хэтчбек", "автосалон",
        "автомобіл", "автівк", "auto ", "autos", "fahrzeug", "pkw", "wagen", "voiture", "coche", "samochód",
        "samochod", "automobil", "carro ", "macchina", "otomobil", "araba"]},
    "moto": {"label": "Motorcycles", "words": [
        "motorcycl", "motorbike", "bike ", "scooter", "ducati", "harley", "kawasaki", "yamaha r", "enduro",
        "мотоцикл", "мото ", "мото,", "байк", "скутер", "мопед", "эндуро", "мотоцикл", "motorrad",
        "moto ", "motocykl", "motocicl", "motosiklet"]},
    "clothes": {"label": "Clothes and shoes", "words": [
        "cloth", "dress", "jacket", "jeans", "shirt", "sneaker", "shoes", "boots", "fashion", "outfit",
        "одежд", "плать", "куртк", "джинс", "футболк", "кроссовк", "обув", "ботинк", "пальто", "мода",
        "одяг", "сукн", "взутт", "kleid", "jacke", "schuhe", "kleidung", "vêtement", "robe", "chaussure",
        "ropa", "zapatos", "ubrani", "buty", "abbigliament", "scarpe", "roupa", "sapato", "giysi", "ayakkabı"]},
    "food": {"label": "Food and groceries", "words": [
        "food", "grocer", "recipe", "restaurant", "cafe", "dinner", "lunch", "breakfast", "pizza", "coffee",
        "еда", "еды", "продукт", "рецепт", "ресторан", "кафе", "ужин", "обед", "завтрак", "пицц", "кофе",
        "їж", "продукт", "lebensmittel", "rezept", "essen", "nourriture", "recette", "comida", "receta",
        "jedzeni", "przepis", "cibo", "ricett", "comida", "yemek", "tarif"]},
    "electronics": {"label": "Electronics and gadgets", "words": [
        "smartphone", "phone", "iphone", "android", "laptop", "tablet", "gadget", "headphone", "gpu",
        "processor", "console", "playstation", "xbox", "смартфон", "телефон", "айфон", "ноутбук", "планшет",
        "гаджет", "наушник", "видеокарт", "процессор", "приставк", "навушник", "handy", "notebook",
        "téléphone", "ordinateur", "móvil", "portátil", "telefon", "laptop", "cellulare", "celular",
        "bilgisayar"]},
    "realty": {"label": "Real estate", "words": [
        "apartment", "flat ", "rent", "mortgage", "real estate", "house for", "квартир", "аренд", "ипотек",
        "недвижим", "новостройк", "жк ", "нерухом", "оренд", "wohnung", "miete", "immobil", "appartement",
        "loyer", "alquiler", "piso ", "mieszkani", "affitto", "aluguel", "kiralık", "konut"]},
    "jobs": {"label": "Jobs and careers", "words": [
        "vacanc", "hiring", "job ", "jobs", "salary", "resume", "career", "recruit", "ваканс", "работа",
        "зарплат", "резюме", "собеседован", "найм", "робота", "stelle", "gehalt", "emploi", "salaire",
        "empleo", "trabajo", "praca", "wynagrodzen", "lavoro", "stipendio", "emprego", "iş ilanı", "maaş"]},
    "crypto": {"label": "Crypto", "words": [
        "crypto", "bitcoin", "btc", "ethereum", "eth ", "blockchain", "token", "nft", "binance", "airdrop",
        "крипт", "биткоин", "биткойн", "эфир", "блокчейн", "токен", "біткоїн", "kryptow", "cripto"]},
    "finance": {"label": "Money and markets", "words": [
        "stock", "shares", "market", "exchange rate", "dollar", "euro", "inflation", "interest rate", "invest",
        "акци", "биржа", "курс ", "доллар", "евро", "инфляц", "ставк", "инвест", "біржа", "долар",
        "aktie", "börse", "zins", "bourse", "action", "bolsa", "acciones", "giełd", "borsa", "ações"]},
    "sport": {"label": "Sports", "words": [
        "football", "soccer", "match", "goal", "hockey", "basketball", "tennis", "olympic", "championship",
        "league", "футбол", "матч", "гол ", "хоккей", "баскетбол", "теннис", "чемпионат", "олимпи", "лига",
        "спорт", "fußball", "spiel", "fútbol", "partido", "piłk", "calcio", "partita", "futebol", "futbol", "maç"]},
    "politics": {"label": "Politics", "words": [
        "election", "president", "parliament", "minister", "government", "senate", "politic", "выбор",
        "президент", "парламент", "министр", "правительств", "госдум", "депутат", "полити", "уряд",
        "верховн", "wahl", "regierung", "élection", "gouvernement", "elecci", "gobierno", "wybor", "rząd",
        "elezion", "governo", "eleição", "seçim", "hükümet"]},
    "games": {"label": "Games", "words": [
        "game", "games", "gaming", "steam", "nintendo", "esport", "игр", "геймер", "киберспорт", "гра ", "ігр",
        "spiel", "jeu ", "jeux", "juego", "gra ", "gry", "gioco", "jogo", "oyun"]},
    "travel": {"label": "Travel", "words": [
        "travel", "flight", "airline", "hotel", "tour", "visa", "vacation", "trip", "путешеств", "перелет",
        "авиа", "отел", "тур ", "виза", "отпуск", "подорож", "reise", "flug", "voyage", "vol ", "viaje",
        "vuelo", "podróż", "lot ", "viaggi", "volo", "viagem", "seyahat", "uçuş"]},
    "ads": {"label": "Ads and promotions", "words": [
        "#ad", "#реклама", "promo code", "promocode", "discount", "giveaway", "sponsored", "промокод",
        "скидк", "розыгрыш", "реклама", "конкурс", "знижк", "розіграш", "rabatt", "gewinnspiel", "réduction",
        "descuento", "sorteo", "zniżk", "sconto", "desconto", "indirim", "çekiliş"]},
}


# More word stems for Swedish, Danish, Norwegian, Finnish, Romanian, Hungarian, Greek, Bulgarian,
# Slovak and Croatian (added in 1.3). Kept apart so the lists above stay readable.
MORE_WORDS: dict[str, list[str]] = {
    "cars": ["bilar", "bilen", "personbil", "elbil", "biler", "bilen", "autot", "auton", "henkilöauto", "mașin",
             "autoturism", "autó", "személyautó", "αυτοκίνητ", "кола ", "коли ", "автомобил", "osobné auto",
             "automobil", "auta ", "autom"],
    "moto": ["motorcykel", "motorcykl", "motorsykkel", "moottoripyör", "motocicl", "motor ", "motorkerékpár",
             "μοτοσικλέτ", "мотоциклет", "motork", "motocikl"],
    "clothes": ["kläder", "skor", "tøj", "sko ", "klær", "vaatte", "kenk", "haine", "îmbrăcăminte", "pantofi",
                "ruha", "cipő", "ρούχ", "παπούτσ", "дрехи", "обувки", "oblečeni", "obuv", "odjeć", "cipel"],
    "food": ["mat ", "recept", "restaurang", "mad ", "opskrift", "oppskrift", "ruoka", "resepti", "ravintol",
             "mâncare", "rețet", "étel", "étterem", "φαγητ", "συνταγ", "εστιατόρ", "храна", "рецепт", "ресторант",
             "jedlo", "hrana", "restoran"],
    "electronics": ["mobil", "dator", "computer", "puhelin", "tietokone", "telefon", "laptop", "számítógép",
                    "κινητ", "υπολογιστ", "телефон", "лаптоп", "počítač", "računal", "mobitel"],
    "realty": ["bostad", "lägenhet", "bolig", "lejlighed", "leilighet", "asunto", "kiinteistö", "imobil",
               "apartament", "lakás", "ingatlan", "ακίνητ", "διαμέρισμ", "имот", "апартамент", "byt ", "nehnuteľn",
               "nekretnin"],
    "jobs": ["jobb", "lediga tjänst", "stilling", "ledig stilling", "työpaik", "rekry", "loc de muncă", "angajăm",
             "állás", "munkahely", "θέση εργασίας", "εργασία", "работа", "свободна позиция", "pracovná ponuka",
             "posao", "zapošljav"],
    "crypto": ["krypto", "kryptovalut", "kryptovaluutt", "criptomonede", "kriptovaluta", "κρυπτονόμισμ",
               "криптовалут", "kryptomen", "kriptovalut"],
    "finance": ["börs", "aktie", "ränta", "valuta", "pörssi", "osake", "korko", "bursa", "acțiun", "dobând",
                "tőzsde", "részvény", "kamat", "χρηματιστήρι", "μετοχ", "επιτόκι", "борса", "акции", "лихв", "burza",
                "akcie", "úrok", "dionic", "kamat"],
    "sport": ["fotboll", "ishockey", "fodbold", "jalkapallo", "jääkiekko", "fotbal", "meci", "labdarúgás",
              "mérkőzés", "ποδόσφαιρ", "αγώνα", "футбол", "мачът", "мача ", "futbal", "zápas", "nogomet", "utakmic"],
    "politics": ["regering", "riksdag", "val ", "folketing", "storting", "hallitus", "eduskun", "vaalit", "guvern",
                 "parlament", "alegeri", "kormány", "választás", "κυβέρνησ", "βουλή", "εκλογ", "правителств",
                 "избори", "vláda", "voľby", "vlada", "izbori"],
    "games": ["spel ", "datorspel", "spil ", "pelit", "videopel", "jocuri", "játék", "παιχνίδ", "игри", "hry ",
              "igre", "videoigr"],
    "travel": ["resa", "resor", "semester", "rejse", "ferie", "reise", "matka", "loma", "lentolip", "călători",
               "vacanț", "utazás", "nyaralás", "ταξίδ", "διακοπ", "пътуван", "почивка", "cestovan", "dovolenk",
               "putovanj", "odmor"],
    "ads": ["#reklam", "#annons", "rabattkod", "#mainos", "alennuskoodi", "#reclam", "cod promoțional",
            "#hirdetés", "promókód", "#διαφήμισ", "κωδικός έκπτωσης", "#реклама", "промокод", "#reklama",
            "zľavový kód", "#oglas", "promo kod"],
}
for _id, _words in MORE_WORDS.items():
    CATALOG[_id]["words"] = CATALOG[_id]["words"] + [w for w in _words if w not in CATALOG[_id]["words"]]

MAX_TOPICS = 20


def clean_filter(raw) -> dict:
    """{"mode": "only"|"except"|"", "topics": [...]}: catalog ids or the user's own words."""
    if not isinstance(raw, dict):
        return {"mode": "", "topics": []}
    mode = raw.get("mode") if raw.get("mode") in ("only", "except") else ""
    topics = []
    for t in raw.get("topics") or []:
        if not isinstance(t, str):
            continue
        t = t.strip()[:80]
        if t and t not in topics:
            topics.append(t)
    return {"mode": mode if topics else "", "topics": topics[:MAX_TOPICS]}


def describe(topic: str) -> str:
    """What the AI is told about a topic (English label for catalog ids, the user's words as they are)."""
    return CATALOG[topic]["label"] if topic in CATALOG else topic


def fingerprint(flt: dict) -> str:
    return hashlib.sha1(json.dumps(flt, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _stems(topic: str) -> list[str]:
    if topic in CATALOG:
        return [w.lower() for w in CATALOG[topic]["words"]]
    # the user's own topic: each comma-separated part is a word to look for
    return [w.strip().lower() for w in topic.split(",") if w.strip()]


def matches_words(text: str, topics: list[str]) -> bool:
    """Without AI: does the text contain a word that starts with one of the topics' stems?"""
    low = " " + (text or "").lower() + " "
    for topic in topics:
        for stem in _stems(topic):
            if not stem:
                continue
            if not re.match(r"\w", stem):        # "#ad"
                if stem in low:
                    return True
            else:
                # short Latin words ("car", "btc", "game") only as whole words: "car" must not
                # catch "career"; longer stems and other alphabets also catch word endings
                whole = stem.isascii() and len(stem.strip()) <= 4
                if re.search(r"(?<!\w)" + re.escape(stem) + (r"(?!\w)" if whole else ""), low):
                    return True
    return False


def keep_by_words(text: str, flt: dict) -> bool:
    if not flt.get("mode"):
        return True
    hit = matches_words(text, flt["topics"])
    return hit if flt["mode"] == "only" else not hit
