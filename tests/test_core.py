import asyncio
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sift.db import DB
from sift.ranking import score_messages
from sift.render import render, simple_digest, split_message
from sift.schedule import due_slots, next_run, slots_on, upcoming
from sift import llm

BER = ZoneInfo("Europe/Berlin")


def utc(*a):
    return datetime(*a, tzinfo=BER).astimezone(timezone.utc)


def test_due_slots_multiple_times_and_grace():
    d = {"enabled": True, "schedule_mode": "times", "times": ["09:00", "21:00"], "days": [3], "last_slots": []}
    assert due_slots(d, utc(2026, 12, 3, 21, 10), "Europe/Berlin") == ["2026-12-03 21:00"]
    assert due_slots(d, utc(2026, 12, 3, 8, 59), "Europe/Berlin") == []
    assert due_slots(d, utc(2026, 12, 3, 23, 0), "Europe/Berlin") == []      # окно 90 мин прошло
    d["last_slots"] = ["2026-12-03 21:00"]
    assert due_slots(d, utc(2026, 12, 3, 21, 30), "Europe/Berlin") == []
    assert due_slots({**d, "enabled": False, "last_slots": []}, utc(2026, 12, 3, 21, 1), "Europe/Berlin") == []


def test_due_slot_across_midnight():
    d = {"enabled": True, "schedule_mode": "times", "times": ["23:50"], "days": [3], "last_slots": []}
    assert due_slots(d, utc(2026, 12, 4, 0, 30), "Europe/Berlin") == ["2026-12-03 23:50"]


def test_next_run():
    d = {"enabled": True, "schedule_mode": "times", "times": ["08:30"], "days": [0, 1, 2, 3, 4]}
    nr = next_run(d, utc(2026, 12, 4, 9, 0), "Europe/Berlin")  # пятница после 8:30
    assert nr.weekday() == 0 and nr.hour == 8


def test_interval_every_30_minutes_with_quiet_hours():
    d = {"enabled": True, "schedule_mode": "interval", "interval_minutes": 30,
         "start": "2026-12-01T09:00", "quiet_enabled": True, "quiet_from": "23:00",
         "quiet_to": "08:00", "days": list(range(7)), "last_slots": []}
    assert due_slots(d, utc(2026, 12, 3, 14, 31), "Europe/Berlin") == ["2026-12-03 14:30"]
    assert due_slots(d, utc(2026, 12, 3, 14, 58), "Europe/Berlin") == ["2026-12-03 14:30"]
    assert due_slots(d, utc(2026, 12, 3, 23, 5), "Europe/Berlin") == []      # quiet hours
    nxt = upcoming(d, utc(2026, 12, 3, 22, 40), "Europe/Berlin", 2)
    assert nxt[0].strftime("%H:%M") == "08:00" and nxt[0].day == 4
    assert len(slots_on(d, date(2026, 12, 3), "Europe/Berlin")) == 30  # 08:00…22:30


def test_interval_two_weeks_and_dst():
    d = {"enabled": True, "schedule_mode": "interval", "interval_minutes": 14 * 1440,
         "start": "2026-03-01T21:00", "days": [0], "last_slots": []}   # days ignored ≥ 1 day
    nxt = upcoming(d, utc(2026, 3, 2, 12, 0), "Europe/Berlin", 2)
    assert [t.strftime("%Y-%m-%d %H:%M") for t in nxt] == ["2026-03-15 21:00", "2026-03-29 21:00"]
    # 29 March is after the DST switch — still 21:00 local
    assert due_slots(d, utc(2026, 3, 29, 21, 10), "Europe/Berlin") == ["2026-03-29 21:00"]
    assert due_slots(d, utc(2026, 3, 22, 21, 10), "Europe/Berlin") == []


def test_interval_before_start():
    d = {"enabled": True, "schedule_mode": "interval", "interval_minutes": 1440,
         "start": "2026-12-10T08:00", "last_slots": []}
    assert due_slots(d, utc(2026, 12, 3, 8, 10), "Europe/Berlin") == []
    assert upcoming(d, utc(2026, 12, 3, 8, 10), "Europe/Berlin", 1)[0].day == 10


def msg(peer, i, text, **kw):
    base = dict(peer_id=peer, msg_id=i, text=text, ts=0, views=100, reactions=1, replies=0,
                forwards=0, link=f"https://t.me/x/{i}", source_title=f"Канал {peer}", author="")
    base.update(kw)
    return base


def test_ranking_filters_and_weights():
    msgs = [msg(1, 1, "Обычная новость про погоду и транспорт в городе сегодня"),
            msg(1, 2, "Очень популярная новость про выборы и бюджет города", views=5000, reactions=90),
            msg(1, 3, "#реклама Купите курс со скидкой прямо сейчас, промокод"),
            msg(1, 4, "ок"),
            msg(2, 5, "Сообщение из важного рабочего чата про дедлайн релиза")]
    d = {"keywords": [], "blacklist": ["погод"], "min_length": 20, "skip_ads": True}
    scored = score_messages(msgs, d, {2: 3.0})
    ids = [m["msg_id"] for _, m in scored]
    assert 1 not in ids and 3 not in ids and 4 not in ids
    assert ids[0] in (2, 5)
    d["keywords"] = ["дедлайн"]
    assert score_messages(msgs, d, {})[0][1]["msg_id"] == 5


def test_render_escapes_and_links():
    cands = [msg(1, 1, "Новость <script>alert(1)</script>. Детали тут.")]
    d = {"name": "Тест & ко", "top_n": 5, "detail": "normal", "grouping": "topics",
         "show_links": True, "show_emoji": True, "show_header": True, "overview": True, "emoji": "📰"}
    html = render(simple_digest(cands, d, "ru"), cands, d,
                  {"when": "01.01", "period": "за сутки", "sources": 1, "total": 1, "lang": "ru"})
    assert "Самое обсуждаемое" in html and "1 ист." in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert 'href="https://t.me/x/1"' in html and "Тест &amp; ко" in html


def test_split_long():
    parts = split_message("\n".join(["строка " * 50] * 40), 4000)
    assert len(parts) > 1 and all(len(p) <= 4000 for p in parts)


def test_llm_parse_json_variants():
    raw = '```json\n{"overview": "x", "topics": [{"name": "a", "items": [{"title": "t", "ids": [1]}]}]}\n```'
    assert llm.parse_json(raw)["groups"][0]["name"] == "a"


def test_odd_ai_answers_are_cleaned():
    """Whatever the model returns (or a channel post talks it into), the digest still renders."""
    from sift.render import render
    data = llm.parse_json('{"overview": {"x": 1}, "groups": ["x", {"name": 5, "items": [{"title": ["a"], '
                          '"summary": "<b>s</b>", "ids": [1, "2", true, 99]}, 7]}]}')
    assert data == {"overview": "", "groups": [{"name": "5", "items": [
        {"title": "", "summary": "<b>s</b>", "ids": [1, 99]}]}]}
    cand = [{"source_title": "Chat", "link": "https://t.me/c/1", "views": 0}]
    html = render(data, cand, {"name": "D", "emoji": "<img src=x onerror=alert(1)>"},
                  {"when": "", "period": "", "sources": 1, "total": 1, "lang": "en"})
    assert "<img" not in html and "&lt;b&gt;s" in html and html.count("<a ") == 1


def test_db_digests(tmp_path):
    db = DB(tmp_path / "t.db")
    did = db.create_digest({"name": "A", "times": ["10:00"]})
    db.set_sources(did, [{"peer_id": -5, "weight": 2}])
    db.update_digest(did, {"top_n": 3})
    d = db.digest(did)
    assert d["top_n"] == 3 and d["sources"][0]["weight"] == 2 and d["times"] == ["10:00"]
    assert db.tracked_peers() == [-5]
    db.update_digest(did, {"enabled": False})
    assert db.tracked_peers() == []
    copy = db.duplicate_digest(did)
    assert db.digest(copy)["name"].startswith("A")


def test_period_phrases():
    from sift.i18n import period_phrase
    assert period_phrase(1800, "en") == "in the last 30 min"
    assert period_phrase(86400, "ru") == "за сутки"
    assert period_phrase(14 * 86400, "en") == "in the last 2 weeks"
    assert period_phrase(3 * 3600, "ru") == "за 3 ч"


def test_prompt_language():
    d = {"top_n": 5, "grouping": "topics", "detail": "normal", "overview": True, "language": ""}
    assert "in Russian" in llm.build_prompt([msg(1, 1, "text")], d, "ru")
    assert "in Deutsch" in llm.build_prompt([msg(1, 1, "text")], {**d, "language": "Deutsch"}, "en")


def test_bad_settings_file_does_not_stop_the_program(tmp_path):
    import json as _j
    from sift.settings import Settings
    (tmp_path / "settings.json").write_text(_j.dumps({"web": {"port": "abc", "open_browser": "x"},
                                                      "collect": {"poll_minutes": None}, "llm": "oops",
                                                      "appearance": {"accent": "red;}"}}))
    s = Settings(tmp_path / "settings.json")
    assert s["web"]["port"] == 8765 and s["web"]["open_browser"] is True
    assert s["collect"]["poll_minutes"] >= 1 and isinstance(s["llm"], dict)
    assert s["appearance"]["accent"].startswith("#")


def test_ai_key_needs_https_for_remote_hosts():
    import pytest as _p
    with _p.raises(llm.LLMError):
        llm._post("http://api.example.com/v1/chat", {"Authorization": "Bearer sk-1"}, {})
    assert llm._local_host("127.0.0.1") and llm._local_host("192.168.1.5") and llm._local_host("box.local")
    assert not llm._local_host("api.example.com")


def test_windows_data_folder_stays_readable(tmp_path):
    """On Windows the data folder is closed to other users, but its files must stay readable
    and writable for you (a stripped access list would lock you out of your own sign-in)."""
    import os as _os
    import pytest as _p
    if _os.name != "nt":
        _p.skip("Windows only")
    from sift.app import App
    from sift.demo import DemoTelegram
    (tmp_path / "telegram.session").write_text("x")
    app = App(tmp_path, tg=DemoTelegram())
    assert app.windows_private is True
    for f in ("telegram.session", "panel.key", "settings.json"):
        p = tmp_path / f
        p.write_text(p.read_text() + "")
