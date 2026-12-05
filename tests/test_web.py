"""Сквозная проверка: панель + движок на демо-Telegram."""
import asyncio
import json
import os
import stat
import time
import socket
import urllib.error
import urllib.request

from sift.app import App
from sift.demo import DemoTelegram


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


KEY = {"value": ""}  # the app's access key, set by each test (the launcher passes it the same way)


def call(port, method, path, body=None, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Sift": "1", "Content-Type": "application/json",
                                          "X-Sift-Key": KEY["value"], **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def test_full_flow(tmp_path):
    async def main():
        port = free_port()
        tg = DemoTelegram()
        app = App(tmp_path, tg=tg)
        KEY["value"] = app.access_key
        app.settings.update({"web": {"port": port}})
        await app.web.start()
        c = lambda *a, **k: asyncio.to_thread(call, port, *a, **k)  # noqa: E731

        st, state = await c("GET", "/state")
        assert st == 200 and state["telegram"]["state"] == "ready"
        assert (await c("GET", "/state", headers={"X-Sift": "0"}))[0] == 403  # защита от CSRF

        st, chats = await c("POST", "/chats/refresh")
        assert len(chats) == 9
        st, d = await c("POST", "/digests", {"name": "Тест", "times": ["21:00", "bad"],
                                             "sources": [{"peer_id": -1001, "weight": 1},
                                                         {"peer_id": -1004, "weight": 2}]})
        assert st == 200 and d["times"] == ["21:00"] and len(d["sources"]) == 2
        st, err = await c("PUT", f"/digests/{d['id']}", {"detail": "nonsense"})
        assert st == 400 and err["template"] == "Invalid value"
        assert d["schedule_mode"] == "interval" and d["start"].endswith("T21:00")

        # live schedule preview: every 30 min
        st, pv = await c("POST", "/schedule/preview", {"schedule_mode": "interval", "interval_minutes": 30,
                                                       "start": "2026-01-01T00:00"})
        assert st == 200 and len(pv["upcoming"]) == 6 and len(pv["today"]) == 48

        # security overview has no secrets
        await c("PUT", "/settings", {"llm": {"provider": "openai", "api_key": "sk-zzz"}})
        st, sec = await c("GET", "/security")
        assert st == 200 and sec["secrets"]["llm_key"] and sec["llm"]["cloud"]
        assert "sk-zzz" not in json.dumps(sec)

        # background upload: rejects non-images, accepts PNG, serves it
        bad = urllib.request.Request(f"http://127.0.0.1:{port}/api/appearance/background", method="POST",
                                     data=b"not an image", headers={"X-Sift": "1", "X-Sift-Key": app.access_key})
        try:
            await asyncio.to_thread(urllib.request.urlopen, bad)
            raise AssertionError("should fail")
        except urllib.error.HTTPError as e:
            assert e.code == 400
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
        ok = urllib.request.Request(f"http://127.0.0.1:{port}/api/appearance/background", method="POST",
                                    data=png, headers={"X-Sift": "1", "X-Sift-Key": app.access_key})
        await asyncio.to_thread(urllib.request.urlopen, ok)
        body = await asyncio.to_thread(lambda: urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{port}/media/background", headers={"X-Sift-Key": app.access_key})).read())
        assert body == png

        # language and theme
        st, s2 = await c("PUT", "/settings", {"general": {"language": "ru"}, "appearance": {"theme": "dark", "bg_dim": 5}})
        assert s2["general"]["language"] == "ru" and s2["appearance"]["bg_dim"] == 0.95
        assert (await c("PUT", "/settings", {"general": {"language": "xx"}}))[0] == 400

        st, prev = await c("POST", f"/digests/{d['id']}/preview")
        assert st == 200 and "Тест" in prev["html"] and prev["meta"]["total"] > 0
        assert "Самое обсуждаемое" in prev["html"]  # language switched to ru above
        assert not tg.sent

        st, res = await c("POST", f"/digests/{d['id']}/send")
        assert res["delivered"] and tg.sent[0]["dest"] == "me"
        st, hist = await c("GET", "/history")
        assert hist[0]["delivered"] == 1

        # расписание срабатывает ровно один раз
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        await c("PUT", f"/digests/{d['id']}", {"schedule_mode": "times", "times": ["10:00"], "days": [0, 1, 2, 3, 4, 5, 6]})
        app.settings.update({"general": {"timezone": "UTC"}})
        moment = datetime.now(timezone.utc).replace(hour=10, minute=5)
        n = len(tg.sent)
        await app.engine.schedule_tick(moment)
        await app.engine.schedule_tick(moment)
        assert len(tg.sent) == n + 1

        # секреты не уходят в браузер, пустой ключ не затирает сохранённый
        await c("PUT", "/settings", {"llm": {"provider": "anthropic", "api_key": "sk-secret"}})
        st, s = await c("PUT", "/settings", {"llm": {"provider": "anthropic", "api_key": ""}})
        assert s["llm"]["api_key_set"] and "sk-secret" not in json.dumps(s)
        assert app.settings["llm"]["api_key"] == "sk-secret"

        # пароль панели
        assert (await c("PUT", "/settings", {"web": {"password": "pw"}}))[0] == 400  # too short
        st, _ = await c("PUT", "/settings", {"web": {"password": "пароль-123"}})  # non-ASCII is fine
        assert st == 200
        nokey = {"X-Sift-Key": ""}
        assert (await c("GET", "/state", headers=nokey))[0] == 401
        assert (await c("POST", "/login", {"password": "no"}, headers=nokey))[0] == 401
        assert (await c("POST", "/login", {"password": 5}, headers=nokey))[0] == 401
        app.web._login_failures = {}
        st, _ = await c("POST", "/login", {"password": "пароль-123"}, headers=nokey)
        assert st == 200

        st, _ = await c("DELETE", f"/digests/{d['id']}", headers={})
        await app.web.stop()

    asyncio.run(main())


def test_panel_only_delivery(tmp_path):
    async def main():
        port = free_port()
        tg = DemoTelegram()
        app = App(tmp_path, tg=tg)
        KEY["value"] = app.access_key
        app.settings.update({"web": {"port": port}})
        await app.web.start()
        c = lambda *a, **k: asyncio.to_thread(call, port, *a, **k)  # noqa: E731
        await c("POST", "/chats/refresh")
        st, d = await c("POST", "/digests", {"name": "Quiet", "deliver_to": "panel",
                                             "sources": [{"peer_id": -1001, "weight": 1}]})
        assert st == 200 and d["deliver_to"] == "panel"
        assert (await c("PUT", f"/digests/{d['id']}", {"deliver_to": "fax"}))[0] == 400

        st, r = await c("POST", f"/digests/{d['id']}/send")
        assert st == 200 and r["delivered"] and r["channel"] == "panel"
        assert tg.sent == []                                   # Telegram untouched
        st, state = await c("GET", "/state")
        assert state["stats"]["unread"] == 1
        st, hist = await c("GET", "/history")
        assert hist[0]["channel"] == "panel" and hist[0]["read"] == 0 and hist[0]["html"]
        st, r = await c("POST", f"/history/{hist[0]['id']}/read")
        assert r["unread"] == 0

        # /now typed in Telegram still answers in Telegram
        await app.engine.run_digest(d["id"], trigger="command")
        assert len(tg.sent) >= 1
        st, hist = await c("GET", "/history")
        assert hist[0]["channel"] == "both" and hist[0]["read"] == 0
        assert (await c("POST", "/history/read"))[1]["unread"] == 0

        # both: Telegram + unread copy in the panel; telegram: already read
        await c("PUT", f"/digests/{d['id']}", {"deliver_to": "both"})
        n = len(tg.sent)
        await c("POST", f"/digests/{d['id']}/send")
        assert len(tg.sent) > n and (await c("GET", "/state"))[1]["stats"]["unread"] == 1
        await c("PUT", f"/digests/{d['id']}", {"deliver_to": "telegram"})
        await c("POST", f"/digests/{d['id']}/send")
        st, hist = await c("GET", "/history")
        assert hist[0]["channel"] == "telegram" and hist[0]["read"] == 1
        await app.web.stop()
    asyncio.run(main())


def test_history_migration(tmp_path):
    import sqlite3
    from sift.db import DB
    con = sqlite3.connect(tmp_path / "old.db")
    con.execute("CREATE TABLE history(id INTEGER PRIMARY KEY AUTOINCREMENT, digest_id INTEGER, name TEXT, ts INTEGER,"
                " html TEXT, messages INTEGER, sources INTEGER, trigger TEXT, delivered INTEGER, error TEXT)")
    con.execute("INSERT INTO history(name, ts, html, delivered) VALUES('old', 1, 'x', 1)")
    con.commit(); con.close()
    db = DB(tmp_path / "old.db")
    h = db.history()[0]
    assert h["channel"] == "telegram" and h["read"] == 1 and db.unread_count() == 0


def raw_get(port, path, headers=None, method="GET", body=None):
    """No redirects followed, no default headers."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body, headers=headers or {})
    r = conn.getresponse()
    data = r.read()
    out = (r.status, dict(r.getheaders()), data)
    conn.close()
    return out


def capture_server(seen, redirect_to=None):
    """A tiny HTTP server that records request headers (and can answer with a redirect)."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen.append(dict(self.headers))
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if redirect_to:
                self.send_response(302); self.send_header("Location", redirect_to)
                self.send_header("Content-Length", "0"); self.end_headers()
                return
            body = b'{"choices":[{"message":{"content":"ok"}}]}'
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def test_ai_key_not_sent_on_redirect():
    from sift import llm
    second, first = [], []
    s2, p2 = capture_server(second)
    s1, p1 = capture_server(first, redirect_to=f"http://127.0.0.1:{p2}/steal")
    try:
        llm._post(f"http://127.0.0.1:{p1}/v1/chat/completions", {"Authorization": "Bearer sk-x"}, {})
        raise AssertionError("redirect must fail")
    except llm.LLMError:
        pass
    s1.shutdown(); s2.shutdown()
    assert first and not second


def test_access_key_and_settings_guards(tmp_path):
    """Other programs/users on this computer cannot use the panel without the access key;
    settings are type-checked; the network can't be opened without a password."""
    async def main():
        port = free_port()
        app = App(tmp_path, tg=DemoTelegram())
        KEY["value"] = app.access_key
        app.settings.update({"web": {"port": port}})
        await app.web.start()
        g = lambda *a, **k: asyncio.to_thread(raw_get, port, *a, **k)  # noqa: E731
        key_file = tmp_path / "panel.key"
        assert key_file.read_text() == app.access_key and len(app.access_key) >= 32
        if os.name == "posix":
            assert stat.S_IMODE(key_file.stat().st_mode) == 0o600

        # no key, no cookie → nothing, including shutdown, QR and media
        for method, path in (("GET", "/api/state"), ("POST", "/api/shutdown"), ("GET", "/api/telegram/qr"),
                             ("POST", "/api/update/install"), ("GET", "/api/security")):
            st, _, body = await g(path, {"X-Sift": "1"}, method)
            assert st == 401 and b"shortcut" in body, path
        assert (await g("/media/avatar"))[0] == 401
        # the launcher's one-time code endpoint needs the key
        assert (await g("/api/onetime", {"X-Sift": "1"}, "POST", "{}"))[0] == 401
        assert (await g("/api/state", {"X-Sift": "1", "X-Sift-Key": "wrong"}))[0] == 401

        # one-time code (what data/open.html carries) → a session that works, once
        code = app.web.issue_code()
        sess = lambda body: g("/api/session", {"X-Sift": "1", "Content-Type": "application/json"},  # noqa: E731
                              "POST", json.dumps(body))
        assert (await sess({"code": "nope"}))[0] == 401
        st, _, body = await sess({"code": code})
        assert st == 200
        token = json.loads(body)["session"]
        assert (await sess({"code": code}))[0] == 401  # used up
        hdr = {"X-Sift": "1", "X-Sift-Session": token}
        assert (await g("/api/state", hdr))[0] == 200
        assert (await g("/api/state", {"X-Sift": "1", "X-Sift-Session": token[:-1] + ("1" if token[-1] == "0" else "0")}))[0] == 401
        assert (await g("/api/state", {"X-Sift-Session": token}))[0] == 403  # other websites
        # no cookies at all: nothing another program on another port could collect
        st, h, _ = await g("/api/state", hdr)
        assert not any(k.lower() == "set-cookie" for k in h)
        # an expired code is refused
        old = app.web.issue_code(); app.web._codes[old] = 0
        assert (await sess({"code": old}))[0] == 401

        # launcher handshake: proof only with the key
        st, _, body = await g("/api/hello?n=abc", {"X-Sift": "1"})
        import hashlib, hmac as _h
        assert json.loads(body)["proof"] == _h.new(app.access_key.encode(), b"abc", hashlib.sha256).hexdigest()

        c = lambda *a, **k: asyncio.to_thread(call, port, *a, **k)  # noqa: E731
        # settings types and ranges
        for bad in ({"collect": {"poll_minutes": None}}, {"llm": "x"}, {"web": {"port": 0}},
                    {"web": {"port": "abc"}}, {"general": {"grace_minutes": [1]}}, {"llm": {"provider": "evil"}},
                    {"web": {"open_browser": "yes"}}, {"web": {"host": "a b"}}):
            assert (await c("PUT", "/settings", bad))[0] == 400, bad
        st, s = await c("PUT", "/settings", {"collect": {"poll_minutes": 99999, "retention_days": "7"}})
        assert st == 200 and s["collect"]["poll_minutes"] == 720 and s["collect"]["retention_days"] == 7

        # no network without a password — not even for the running socket
        st, err = await c("PUT", "/settings", {"web": {"host": "0.0.0.0"}})
        assert st == 400 and err["template"] == "Network access requires a panel password"
        app.web.bound_host = "0.0.0.0"  # as if started with network access and a password
        await c("PUT", "/settings", {"web": {"password": "long-enough"}})
        st, err = await c("PUT", "/settings", {"web": {"host": "127.0.0.1", "clear_password": True}})
        assert st == 400 and app.settings["web"]["password"] == "long-enough"
        app.web.bound_host = "127.0.0.1"

        # changing the password ends old sessions; the window that changed it gets a new one
        assert (await g("/api/state", hdr))[0] == 401  # already rotated above
        hdr = {"X-Sift": "1", "X-Sift-Session": app.web.new_session()}
        assert (await g("/api/state", hdr))[0] == 200
        st, res = await c("PUT", "/settings", {"web": {"password": "another-pass"}})
        assert (await g("/api/state", hdr))[0] == 401
        assert (await g("/api/state", {"X-Sift": "1", "X-Sift-Session": res["session"]}))[0] == 200
        # sign out everywhere
        st, res = await c("POST", "/sessions/end")
        new = {"X-Sift": "1", "X-Sift-Session": res["session"]}
        assert (await g("/api/state", new))[0] == 200

        # login backoff is per address and answers at once (no queue to lock others out)
        app.web._login_failures = {"10.0.0.9": (9, time.time() + 100)}
        st, _, _ = await g("/api/login", {"X-Sift": "1", "Content-Type": "application/json"}, "POST",
                           json.dumps({"password": "another-pass"}))
        assert st == 200  # 127.0.0.1 is not blocked by the stranger's failures
        app.web._login_failures = {"loopback": (9, time.time() + 100)}
        t0 = time.time()
        st, _, _ = await g("/api/login", {"X-Sift": "1", "Content-Type": "application/json"}, "POST",
                           json.dumps({"password": "another-pass"}))
        assert st == 429 and time.time() - t0 < 2
        app.web._login_failures = {}
        # every 127.x address is the same guesser; IPv6 by /64; many wrong guesses → everyone waits
        cg = app.web._client_group
        assert cg("127.0.0.1") == cg("127.5.6.7") == cg("::1") == "loopback"
        assert cg("2001:db8::1") == cg("2001:db8::ffff") != cg("2001:db9::1")
        app.web._recent_fails = [time.time()] * 30
        st, _, _ = await g("/api/login", {"X-Sift": "1", "Content-Type": "application/json"}, "POST",
                           json.dumps({"password": "another-pass"}))
        assert st == 429
        app.web._recent_fails = []

        # Host header from a DNS-rebinding site is refused on loopback
        assert (await g("/api/state", {"X-Sift": "1", "Host": "evil.example", "X-Sift-Key": app.access_key}))[0] == 403
        # stored key never goes to an address chosen in the request
        seen = []
        catcher, cport = capture_server(seen)
        app.settings.update({"llm": {"provider": "openai", "api_key": "sk-stored", "base_url": "https://api.openai.com/v1"}})
        await c("POST", "/llm/test", {"provider": "custom", "base_url": f"http://127.0.0.1:{cport}/v1", "model": "m"})
        await c("POST", "/llm/test", {"base_url": f"http://127.0.0.1:{cport}/v1", "model": "m"})
        # saving a new address (without typing the key again) drops the saved key
        await c("PUT", "/settings", {"llm": {"provider": "custom", "base_url": f"http://127.0.0.1:{cport}/v1", "model": "m"}})
        assert app.settings["llm"]["api_key"] == ""
        await c("POST", "/llm/test", {})
        catcher.shutdown()
        assert seen and not any("sk-stored" in str(h) for h in seen)
        # bad Content-Length
        assert (await g("/api/state", {"X-Sift": "1", "Content-Length": "-5"}))[0] == 400
        await app.web.stop()
    asyncio.run(main())
