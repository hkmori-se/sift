"""Demo mode: made-up channels and messages instead of real Telegram.
python -m sift --demo — try the panel without connecting anything."""
import random
import time
from datetime import datetime

# peer_id, username, kind, members
CHATS = [
    (-1001, "tech_today", "channel", 182000),
    (-1002, "city_news", "channel", 64000),
    (-1003, "markets_money", "channel", 91000),
    (-1004, None, "group", 14),
    (-1005, "py_chat", "group", 8200),
    (-1006, "it_jobs", "channel", 45000),
    (-1007, None, "channel", 1200),
    (-1008, "science_simple", "channel", 230000),
    (-1009, "wheels_daily", "channel", 57000),
]

TITLES = {
    "en": ["Tech Today", "City News", "Markets & Money", "Project North team", "Python developers",
           "IT Jobs", "Private investors club", "Science made simple", "Wheels Daily"],
    "ru": ["Технологии сегодня", "Городские новости", "Рынки и деньги", "Команда проекта «Север»",
           "Python-разработчики", "Вакансии в IT", "Закрытый клуб инвесторов", "Наука простым языком",
           "Колёса каждый день"],
}

TEXTS = {
    "en": [
        ["A major mobile OS update is out: new gestures, a battery saver mode and redesigned notifications. It rolls out in waves over the week.",
         "A Berlin startup raised €40M to build compact batteries for drones. Mass production is promised for 2027.",
         "A popular messenger now transcribes voice messages for all users for free.",
         "Survey: 63% of companies already use AI assistants in customer support, but only a third are happy with answer quality."],
        ["The river bridge closes for repairs from Monday — detour via North Highway, works last until the end of February.",
         "A Christmas market opens downtown this weekend: 120 stalls, an ice rink and concerts every evening from 5 pm.",
         "Public transport fares rise by 6% on average from January 1. The monthly pass goes up to €58."],
        ["The central bank kept its key rate unchanged. Analysts expect a cut no earlier than spring.",
         "Gold hit an all-time high as the dollar weakened, up 3.4% over the week.",
         "A large carmaker reported a 12% drop in sales and announced a cost-cutting programme."],
        ["Folks, the release call moves to Friday 3 pm, same link. Anna, please prepare the demo.",
         "Staging deploy is done, found an SSO login bug — Igor is fixing it, patch by tonight.",
         "The client approved the phase-two mockups, front-end deadline is December 15.",
         "ok", "+", "thanks!"],
        ["Has anyone moved to the new version of the async framework? Rumour says middleware compatibility breaks.",
         "A new Python table library is out — 3x faster at reading large CSV files.",
         "Sharing a write-up: how we cut test time from 40 to 6 minutes by parallelising and removing extra fixtures."],
        ["Hiring a senior Python developer for fintech, remote, €6–8k. Stack: FastAPI, PostgreSQL, Kafka.",
         "#ad Programming courses 70% off today only! Promo code WINTER.",
         "Junior frontend at an agency, Berlin office, React + TypeScript, no commercial experience required."],
        ["Earnings review: a portfolio company grew revenue 28% year over year, margins up for the third quarter in a row.",
         "Reminder: private club meeting on Thursday at 7 pm, topic — bonds in 2027."],
        ["Astronomers found a planet in the habitable zone of the nearest star — about 1.3 Earth masses.",
         "Why do we want to sleep more in winter? Short daylight lowers serotonin — explained simply.",
         "Scientists grew heart tissue in the lab that has been beating on its own for 100 days."],
        ["The new Toyota Camry hybrid gets 20% more range and a redesigned interior — prices from €39,900.",
         "Ducati unveiled the Panigale V4 R: 218 hp and a new electronic suspension.",
         "Test drive: the Kia EV6 crossover charged from 10 to 80% in 18 minutes on a fast charger.",
         "Harley-Davidson recalls 12,000 bikes over a brake hose problem.",
         "Winter tyres: we compared six popular sets on ice — the cheapest stopped 4 metres later.",
         "Yamaha's new scooter for the city weighs only 98 kg and costs under €3,000."],
    ],
    "ru": [
        ["Вышло крупное обновление мобильной ОС: новые жесты, режим экономии батареи и переработанные уведомления. Обновление приходит волнами в течение недели.",
         "Стартап из Берлина привлёк 40 млн евро на разработку компактных аккумуляторов для дронов. Серийное производство обещают в 2027 году.",
         "Популярный мессенджер добавил расшифровку голосовых сообщений для всех пользователей бесплатно.",
         "Исследование: 63% компаний уже используют ИИ-ассистентов в поддержке клиентов, но только треть довольна качеством ответов."],
        ["С понедельника закрывают на ремонт мост через реку — объезд по Северному шоссе, ремонт продлится до конца февраля.",
         "В выходные в центре пройдёт рождественская ярмарка: 120 лавок, каток и концерты каждый вечер с 17:00.",
         "Тарифы на общественный транспорт с 1 января вырастут в среднем на 6%. Месячный проездной подорожает до 58 евро."],
        ["Центробанк сохранил ключевую ставку на прежнем уровне. Аналитики ждут снижения не раньше весны.",
         "Золото обновило исторический максимум на фоне ослабления доллара. За неделю рост составил 3,4%.",
         "Крупный автопроизводитель отчитался о падении продаж на 12% и объявил программу сокращения расходов."],
        ["Коллеги, созвон по релизу переносим на пятницу 15:00, ссылка та же. Анна, подготовь, пожалуйста, демо.",
         "Деплой на стейдж прошёл, нашли баг с авторизацией через SSO — Игорь уже чинит, к вечеру будет фикс.",
         "Клиент согласовал макеты второго этапа, дедлайн по вёрстке — 15 декабря.",
         "ок", "+", "спасибо!"],
        ["Кто-нибудь переходил на новую версию асинхронного фреймворка? Говорят, ломается обратная совместимость в middleware.",
         "Вышел релиз Python-библиотеки для работы с таблицами — в 3 раза быстрее на чтении больших CSV.",
         "Делюсь статьёй: как мы ускорили тесты с 40 до 6 минут, распараллелив их и убрав лишние фикстуры."],
        ["Ищем senior Python-разработчика в финтех, удалёнка, 6–8 тыс. евро. Стек: FastAPI, PostgreSQL, Kafka.",
         "#реклама Курсы программирования со скидкой 70% только сегодня! Промокод WINTER.",
         "Junior frontend в агентство, офис в Берлине, React + TypeScript, можно без опыта коммерческой разработки."],
        ["Разбор отчётности: у компании из портфеля выручка +28% год к году, маржа растёт третий квартал подряд.",
         "Напоминаю: закрытая встреча клуба в четверг в 19:00, тема — облигации в 2027 году."],
        ["Астрономы обнаружили у ближайшей звезды планету в зоне обитаемости — масса около 1,3 земной.",
         "Почему зимой хочется спать больше? Короткий световой день снижает выработку серотонина — объясняем простым языком.",
         "Учёные вырастили в лаборатории ткань сердца, которая сокращается самостоятельно уже 100 дней."],
        ["Новая Toyota Camry гибрид проезжает на 20% больше и получила новый салон — цены от 3,9 млн ₽.",
         "Ducati показала Panigale V4 R: 218 л. с. и новая электронная подвеска.",
         "Тест-драйв: кроссовер Kia EV6 зарядился с 10 до 80% за 18 минут на быстрой станции.",
         "Harley-Davidson отзывает 12 000 мотоциклов из-за тормозного шланга.",
         "Зимние шины: сравнили шесть популярных комплектов на льду — самые дешёвые тормозили на 4 метра дольше.",
         "Новый городской скутер Yamaha весит всего 98 кг и стоит меньше 300 тысяч."],
    ],
}


class _Me:
    first_name, last_name, username, phone, id = "Demo", "User", "demo_user", "", 1
    premium = True


# voice messages and video notes in the demo: chat index → [(kind, seconds, transcript by language)]
VOICES = {
    3: [("voice", 48, {"en": "Quick update on the release: Igor fixed the login bug, staging is green, and I'll send the demo "
                             "build to the client tomorrow morning. Please check your parts tonight.",
                       "ru": "Коротко по релизу: Игорь починил баг со входом, стейджинг зелёный, завтра утром отправлю "
                             "клиенту демо-сборку. Проверьте, пожалуйста, свои части сегодня вечером."}),
        ("round", 21, {"en": "Showing the new dashboard — the charts load twice as fast now.",
                       "ru": "Показываю новый дашборд — графики теперь грузятся вдвое быстрее."})],
    8: [("voice", 95, {"en": "I drove the new Camry for a week: real fuel use in the city is about five litres, "
                             "the ride is soft, but the infotainment still lags.",
                       "ru": "Неделю ездил на новой Camry: реальный расход по городу около пяти литров, подвеска мягкая, "
                             "но мультимедиа всё ещё подтормаживает."})],
}


class DemoTelegram:
    chat_delay = 0

    def __init__(self, lang: str = "en"):
        self.lang = lang if lang in TEXTS else "en"
        self.me = _Me()
        self.state = "ready"
        self.sent = []
        self.qr = {"active": False, "svg": "", "expires": 0, "version": 0, "error": None, "error_params": {}}

    def is_ready(self):
        return True

    def info(self):
        return {"state": "ready", "error": None, "library": True, "demo": True,
                "me": {"name": "Demo User", "username": "demo_user", "phone": "", "id": 1,
                       "avatar": False, "premium": True}}

    async def start(self):
        pass

    async def dialogs(self):
        return [{"peer_id": p, "title": TITLES[self.lang][i], "username": u, "kind": k, "members": n}
                for i, (p, u, k, n) in enumerate(CHATS)]

    async def fetch(self, peer_id, since: datetime, limit=3000):
        idx = next((i for i, c in enumerate(CHATS) if c[0] == peer_id), None)
        if idx is None:
            return []
        _, user, kind, members = CHATS[idx]
        rnd = random.Random(peer_id)
        now = int(time.time())
        out = []
        for i, text in enumerate(TEXTS[self.lang][idx]):
            ts = now - rnd.randint(600, 20 * 3600)
            if ts < since.timestamp():
                continue
            group = kind == "group"
            out.append({
                "peer_id": peer_id, "msg_id": i + 1, "author": "Anna" if group else "",
                "text": text, "ts": ts,
                "views": 0 if group else int(members * rnd.uniform(0.05, 0.4)),
                "reactions": rnd.randint(0, 40) * (3 if i == 0 else 1),
                "replies": rnd.randint(0, 15) if group else 0,
                "forwards": rnd.randint(0, 50), "has_media": 0,
                "link": f"https://t.me/{user}/{i + 1}" if user else "",
            })
        for j, (kind, seconds, _) in enumerate(VOICES.get(idx, [])):
            ts = now - rnd.randint(600, 12 * 3600)
            if ts < since.timestamp():
                continue
            out.append({"peer_id": peer_id, "msg_id": 100 + j, "author": "Igor" if kind == "voice" else "Anna",
                        "text": "", "ts": ts, "views": int(members * 0.3) if user else 0,
                        "reactions": 30 + j, "replies": 4, "forwards": 0, "has_media": 1, "kind": kind,
                        "duration": seconds, "link": f"https://t.me/{user}/{100 + j}" if user else ""})
        return out

    async def transcribe(self, peer_id, msg_id):
        idx = next(i for i, c in enumerate(CHATS) if c[0] == peer_id)
        return VOICES[idx][msg_id - 100][2][self.lang]

    async def download_audio(self, peer_id, msg_id):
        raise RuntimeError("Demo mode: no audio files")

    async def send(self, dest, html_text, silent=False, pin=False):
        self.sent.append({"dest": dest, "html": html_text})

    async def send_plain(self, peer, text):
        self.sent.append({"dest": peer, "text": text})

    async def check_destination(self, dest):
        return "Saved Messages" if dest in ("", "me") else dest

    async def send_code(self, *_):
        raise RuntimeError("Demo mode: no sign-in needed")

    sign_in_code = sign_in_password = qr_start = send_code

    def qr_cancel(self):
        pass

    async def logout(self):
        pass

    def session_file(self):
        return None
