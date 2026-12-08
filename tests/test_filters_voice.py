"""Topic filters per chat and voice/video-note transcription."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from sift import engine as engine_mod
from sift import speech, topics
from sift.db import DB
from sift.demo import CHATS, DemoTelegram
from sift.engine import Engine
from sift.settings import Settings

WHEELS = -1009


def make(tmp_path, llm=None):
    s = Settings(tmp_path / "settings.json")
    if llm:
        s.update({"llm": llm})
    db = DB(tmp_path / "d.db")
    tg = DemoTelegram()
    eng = Engine(s, db, tg)
    db.save_chats(asyncio.run(tg.dialogs()))
    asyncio.run(eng.poll(peers=[c[0] for c in CHATS], hours=48, full=True))
    return s, db, tg, eng


def texts(msgs):
    return [m["text"] for m in msgs]


def test_word_filter_only_cars(tmp_path):
    s, db, tg, eng = make(tmp_path)
    db.set_chat_options(WHEELS, {"mode": "only", "topics": ["cars"]})
    msgs = [m for m in db.messages_for([WHEELS], 0) if m["text"]]
    kept, dropped = asyncio.run(eng.apply_filters(msgs, db.chat_options([WHEELS])))
    joined = " ".join(texts(kept))
    assert "Camry" in joined and "Kia EV6" in joined
    assert "Ducati" not in joined and "Harley" not in joined and dropped >= 2


def test_word_filter_except_moto_and_own_words(tmp_path):
    s, db, tg, eng = make(tmp_path)
    db.set_chat_options(WHEELS, {"mode": "except", "topics": ["moto", "tyres, tires"]})
    msgs = [m for m in db.messages_for([WHEELS], 0) if m["text"]]
    kept, _ = asyncio.run(eng.apply_filters(msgs, db.chat_options([WHEELS])))
    joined = " ".join(texts(kept))
    assert "Camry" in joined and "Ducati" not in joined and "tyres" not in joined


def test_ai_filter_by_meaning_is_cached(tmp_path, monkeypatch):
    s, db, tg, eng = make(tmp_path, llm={"provider": "custom", "base_url": "http://127.0.0.1:1/v1", "model": "m"})
    db.set_chat_options(WHEELS, {"mode": "only", "topics": ["cars"]})
    msgs = [m for m in db.messages_for([WHEELS], 0) if m["text"]]
    calls = []

    async def fake_complete(cfg, prompt, max_tokens=4000):
        calls.append(prompt)
        assert "Topics: Cars" in prompt
        lines = [ln for ln in prompt.splitlines() if ln.startswith("[")]
        hits = [int(ln[1:ln.index("]")]) for ln in lines if any(w in ln for w in ("Camry", "Kia", "tyres"))]
        return json.dumps({"match": hits})
    monkeypatch.setattr(engine_mod.llm, "complete", fake_complete)
    kept, _ = asyncio.run(eng.apply_filters(msgs, db.chat_options([WHEELS])))
    joined = " ".join(texts(kept))
    # by meaning: winter tyres count as cars here, though no car word is in the text
    assert "tyres" in joined and "Ducati" not in joined
    asyncio.run(eng.apply_filters(msgs, db.chat_options([WHEELS])))
    assert len(calls) == 1  # the second build asks nothing: answers are saved


def test_ai_filter_falls_back_to_words(tmp_path, monkeypatch):
    s, db, tg, eng = make(tmp_path, llm={"provider": "custom", "base_url": "http://127.0.0.1:1/v1", "model": "m"})
    db.set_chat_options(WHEELS, {"mode": "only", "topics": ["cars"]})

    async def broken(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(engine_mod.llm, "complete", broken)
    msgs = [m for m in db.messages_for([WHEELS], 0) if m["text"]]
    kept, _ = asyncio.run(eng.apply_filters(msgs, db.chat_options([WHEELS])))
    assert "Camry" in " ".join(texts(kept)) and "Ducati" not in " ".join(texts(kept))


def test_voice_with_premium_and_only_where_enabled(tmp_path):
    s, db, tg, eng = make(tmp_path)
    team = -1004
    msgs = db.messages_for([team, WHEELS], 0)
    assert any(m["kind"] == "voice" for m in msgs)
    stats = asyncio.run(eng.transcribe(msgs, db.chat_options([team, WHEELS])))
    assert stats["waiting"] == 0  # nothing is on yet
    db.set_chat_options(team, voice=True)
    stats = asyncio.run(eng.transcribe(msgs, db.chat_options([team, WHEELS])))
    assert stats["way"] == "telegram" and stats["done"] == 2
    again = db.messages_for([team], 0)
    assert any("staging is green" in m["text"] and m["transcribed"] for m in again)
    # fetched again: the transcription stays
    asyncio.run(eng.poll(peers=[team], hours=48, full=True))
    assert any("staging is green" in m["text"] for m in db.messages_for([team], 0))
    # the Camry voice note in Wheels Daily stays untouched
    assert all(not m["text"] for m in db.messages_for([WHEELS], 0) if m["kind"] == "voice")


def test_voice_without_premium_or_service(tmp_path):
    s, db, tg, eng = make(tmp_path)
    tg.me.premium = False
    db.set_chat_options(-1004, voice=True)
    stats = asyncio.run(eng.transcribe(db.messages_for([-1004], 0), db.chat_options([-1004])))
    assert stats["way"] == "none" and stats["waiting"] == 2 and stats["done"] == 0
    assert speech.plan({"mode": "auto", "provider": "openai", "api_key": ""}, False) == "none"
    assert speech.plan({"mode": "auto", "provider": "openai", "api_key": "k"}, False) == "service"
    assert speech.plan({"mode": "auto", "provider": "openai", "api_key": "k"}, True) == "telegram"
    assert speech.plan({"mode": "service", "provider": "openai", "api_key": "k"}, True) == "service"
    assert speech.plan({"mode": "telegram"}, False) == "none" and speech.plan({"mode": "off"}, True) == "none"


def test_speech_service_upload_and_key_rules():
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, dict(self.headers), body))
            res = b'{"text": "hello from the voice note"}'
            self.send_response(200); self.send_header("Content-Length", str(len(res))); self.end_headers()
            self.wfile.write(res)
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cfg = {"provider": "custom", "base_url": f"http://127.0.0.1:{srv.server_address[1]}/v1", "model": "whisper-1", "api_key": ""}
    text = speech.transcribe_with_service(cfg, b"OggS-fake", "voice.ogg")
    srv.shutdown()
    path, headers, body = seen[0]
    assert text == "hello from the voice note" and path == "/v1/audio/transcriptions"
    assert b'name="model"\r\n\r\nwhisper-1' in body and b'filename="voice.ogg"' in body and b"OggS-fake" in body
    assert "Authorization" not in headers
    import pytest
    with pytest.raises(speech.SpeechError):  # a key never goes over plain http to the internet
        speech.transcribe_with_service({"provider": "custom", "base_url": "http://speech.example.com/v1",
                                        "api_key": "sk-1"}, b"x", "voice.ogg")
    with pytest.raises(speech.SpeechError):
        speech.transcribe_with_service({"provider": "openai", "api_key": ""}, b"x", "voice.ogg")


def test_voice_items_are_marked_in_the_digest(tmp_path):
    s, db, tg, eng = make(tmp_path)
    db.set_chat_options(-1004, voice=True)
    did = db.create_digest({"name": "Team", "min_length": 10})
    db.set_sources(did, [{"peer_id": -1004, "weight": 1}])
    d = db.digest(did)
    res = asyncio.run(eng.build(d, manual=True))
    assert "🎤" in res["html"] and "staging is green" in res["html"]
    assert res["voice"]["done"] == 2


def test_clean_filter():
    assert topics.clean_filter({"mode": "only", "topics": []}) == {"mode": "", "topics": []}
    assert topics.clean_filter({"mode": "evil", "topics": ["cars"]}) == {"mode": "", "topics": ["cars"]}
    f = topics.clean_filter({"mode": "except", "topics": ["x" * 500, 5, "cars", "cars"]})
    assert f["mode"] == "except" and f["topics"] == ["x" * 80, "cars"]


def test_titles_without_ai_are_not_cut_mid_text():
    from sift.render import simple_digest
    long = ("Ui-ux-pro-max-skill — навык искусственного интеллекта, который обеспечивает интеллектуальную "
            "поддержку при проектировании интерфейсов для разных платформ и устройств. GitHub")
    plain = "слово " * 40
    r = simple_digest([{"text": long, "source_title": "x"}, {"text": plain, "source_title": "x"}],
                      {"top_n": 5, "detail": "normal"})
    a, b = r["groups"][0]["items"]
    assert a["title"] == "Ui-ux-pro-max-skill" and a["summary"].startswith("навык") and "…" not in a["summary"]
    # a long sentence without a separator: cut between words, and the rest continues below
    assert b["title"].endswith("слово…") and b["summary"].startswith("…слово")
    short = simple_digest([{"text": long, "source_title": "x"}], {"top_n": 5, "detail": "brief"})
    assert short["groups"][0]["items"][0]["title"].endswith("устройств.")


def test_total_count_adds_one_line_items(tmp_path, monkeypatch):
    s, db, tg, eng = make(tmp_path)
    did = db.create_digest({"name": "All", "min_length": 10, "top_n": 3, "total_n": 9})
    db.set_sources(did, [{"peer_id": c[0], "weight": 1} for c in CHATS])
    res = asyncio.run(eng.build(db.digest(did), manual=True))
    html = res["html"]
    quote = html[html.index("<blockquote>"):html.index("</blockquote>")]
    assert quote.count("\n") + 1 == 6 and "(6)" in html  # 9 - 3 one-line items

    # with AI: the messages the AI used do not come again in the one-line list
    s.update({"llm": {"provider": "custom", "base_url": "http://127.0.0.1:1/v1", "model": "m"}})
    seen = {}

    async def fake(cfg, prompt, max_tokens=4000):
        seen["max_tokens"] = max_tokens
        return json.dumps({"overview": "", "groups": [{"name": "", "items": [{"title": "T", "summary": "S", "ids": [1, 2]}]}]})
    monkeypatch.setattr(engine_mod.llm, "complete", fake)
    res = asyncio.run(eng.build(db.digest(did), manual=True))
    assert res["used_llm"] and "(6)" in res["html"]


def test_split_keeps_quotes_closed():
    from sift.render import split_message
    text = "<b>head</b>\n<blockquote>" + "\n".join("· line number %d with some words" % i for i in range(400)) + "</blockquote>"
    parts = split_message(text)
    assert len(parts) > 2
    for p in parts:
        assert len(p) <= 4096 and p.count("<blockquote>") == p.count("</blockquote>")
