"""Web panel: a small asyncio HTTP server (no dependencies) + JSON API.
Error messages are English templates with params; the panel translates them."""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .. import __version__, llm
from ..db import DIGEST_DEFAULTS
from ..i18n import LANGUAGES
from ..schedule import (MAX_INTERVAL, MIN_INTERVAL, next_run, parse_hhmm, slots_on, upcoming,
                        valid_tz, zone)
from ..speech import plan as speech_plan, service_ready
from ..topics import CATALOG as TOPICS, clean_filter
from ..settings import LOCAL_PROVIDERS, PROVIDERS, SPEECH_MODES, SPEECH_PROVIDERS, clean_patch
from ..updater import clean_repo

log = logging.getLogger("sift.web")
STATIC = Path(__file__).parent / "static"
MAX_BODY = 2 * 1024 * 1024
MAX_IMAGE = 15 * 1024 * 1024
REASONS = {200: "OK", 302: "Found", 400: "Bad Request", 429: "Too Many Requests", 401: "Unauthorized", 403: "Forbidden",
           404: "Not Found", 413: "Too Large", 500: "Internal Server Error"}
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
        ".ico": "image/x-icon", ".json": "application/json"}
# no scripts except the panel's own files — even if some text slipped through unescaped,
# it could not run; nothing can be loaded from or sent to other sites
CSP = ("Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")
IMAGE_MAGIC = ((b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"))


class HTTPError(Exception):
    def __init__(self, status: int, message: str, **params):
        super().__init__(message)
        self.status, self.message, self.params = status, message, params

    def body(self) -> dict:
        text = self.message.format(**self.params) if self.params else self.message
        return {"error": text, "template": self.message, "params": self.params}


class Request:
    def __init__(self, method, path, query, headers, body: bytes):
        self.method, self.path, self.query, self.headers, self.body = method, path, query, headers, body
        self.peer = ""

    def json(self) -> dict:
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise HTTPError(400, "Invalid JSON") from None
        if not isinstance(data, dict):
            raise HTTPError(400, "Invalid JSON")
        return data

    def cookie(self, name: str) -> str | None:
        for part in self.headers.get("cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None


def _fail(e: Exception, status: int = 400) -> HTTPError:
    """Turn TelegramError/LLMError/other into an HTTPError keeping translatable templates."""
    if hasattr(e, "template"):
        return HTTPError(status, e.template, **e.params)
    return HTTPError(status, "{e}", e=str(e))


class WebServer:
    def __init__(self, app):
        self.app = app
        self.server = None
        self.bound_host = "127.0.0.1"
        self.routes = []
        self._login_failures = {}  # client (group) → (failures in a row, blocked until)
        self._recent_fails = []    # times of all wrong guesses in the last minute
        self._codes = {}
        self._register()

    # ================================================================ HTTP
    async def start(self, host: str | None = None):
        w = self.app.settings["web"]
        for attempt in range(15):
            try:
                self.server = await asyncio.start_server(self._handle, host or w["host"], int(w["port"]))
                self.bound_host = host or w["host"]
                return
            except OSError:
                if attempt == 14:
                    raise
                await asyncio.sleep(1)

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()

    async def _handle(self, reader, writer):
        try:
            req = await self._read(reader)
            if req is None:
                writer.close()
                return
            peer = writer.get_extra_info("peername")
            req.peer = str(peer[0]) if peer else ""
            status, headers, body = await self._dispatch(req)
        except HTTPError as e:
            status, headers, body = e.status, {"Content-Type": "application/json; charset=utf-8"}, \
                self._json_bytes(e.body())
        except Exception as e:
            log.exception("Request failed")
            status, headers = 500, {"Content-Type": "application/json; charset=utf-8"}
            body = self._json_bytes({"error": str(e), "template": "{e}", "params": {"e": str(e)}})
        try:
            head = [f"HTTP/1.1 {status} {REASONS.get(status, 'OK')}",
                    f"Content-Length: {len(body)}", "Connection: close",
                    "X-Content-Type-Options: nosniff", "Referrer-Policy: no-referrer",
                    "X-Frame-Options: DENY", CSP, "Cross-Origin-Opener-Policy: same-origin",
                    "Cross-Origin-Resource-Policy: same-origin"]
            headers.setdefault("Cache-Control", "no-store")
            head += [f"{k}: {v}" for k, v in headers.items()]
            writer.write(("\r\n".join(head) + "\r\n\r\n").encode() + body)
            await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()

    async def _read(self, reader) -> Request | None:
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=30)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, asyncio.LimitOverrunError):
            return None
        lines = raw.decode("latin-1").split("\r\n")
        try:
            method, target, _ = lines[0].split(" ", 2)
        except ValueError:
            raise HTTPError(400, "Bad request") from None
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        url = urlsplit(target)
        try:
            length = int(headers.get("content-length") or 0)
        except ValueError:
            raise HTTPError(400, "Bad request") from None
        if length < 0:
            raise HTTPError(400, "Bad request")
        limit = MAX_IMAGE if url.path == "/api/appearance/background" else MAX_BODY
        if length > limit:
            raise HTTPError(413, "File is too large (max {mb} MB)", mb=limit // 1024 // 1024)
        body = await asyncio.wait_for(reader.readexactly(length), timeout=120) if length else b""
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        return Request(method.upper(), url.path, query, headers, body)

    @staticmethod
    def _json_bytes(data) -> bytes:
        return json.dumps(data, ensure_ascii=False, default=str).encode()

    # ================================================================ security
    def _host_ok(self, req: Request) -> bool:
        """DNS-rebinding protection: only expected host names."""
        host = req.headers.get("host", "").rsplit(":", 1)[0].strip("[]").lower()
        bound = str(self.bound_host).lower()
        if bound in ("0.0.0.0", "::"):
            return True  # network access chosen deliberately at start (password required)
        return host in ("localhost", "127.0.0.1", "::1", bound)

    def _secret(self) -> str:
        secret = self.app.db.meta_get("web_secret")
        if not secret:
            secret = self.rotate_sessions()
        return secret

    def rotate_sessions(self) -> str:
        """New signing secret: every existing panel cookie stops working."""
        secret = secrets.token_hex(32)
        self.app.db.meta_set("web_secret", secret)
        return secret

    SESSION_DAYS = 30

    def new_session(self) -> str:
        """A signed panel session: "<expiry>.<random>.<signature>". The browser keeps it in its
        storage for this exact address and port and sends it in a header — no cookie, so it is
        never sent to other programs on other ports of this computer."""
        payload = f"{int(time.time()) + self.SESSION_DAYS * 86400}.{secrets.token_hex(8)}"
        sig = hmac.new(self._secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    def _session_ok(self, token: str) -> bool:
        try:
            expiry, rnd, sig = token.split(".")
            if int(expiry) < time.time():
                return False
        except ValueError:
            return False
        want = hmac.new(self._secret().encode(), f"{expiry}.{rnd}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig.encode(), want.encode())

    @staticmethod
    def _client_group(peer: str) -> str:
        """Who is guessing: every loopback address counts as one (a local program can use any
        127.x.x.x), IPv6 addresses by their /64 network."""
        import ipaddress
        try:
            ip = ipaddress.ip_address(peer.split("%")[0])
        except ValueError:
            return peer
        if ip.is_loopback or (ip.version == 6 and ip.ipv4_mapped and ip.ipv4_mapped.is_loopback):
            return "loopback"
        if ip.version == 6:
            return str(ipaddress.ip_network(f"{ip}/64", strict=False))
        return str(ip)

    def issue_code(self) -> str:
        """A one-time sign-in code, valid for two minutes. The shortcut puts it into a private
        file (data/open.html) that the browser opens — the access key itself never appears in
        a command line or in the browser."""
        now = time.time()
        self._codes = {c: t for c, t in self._codes.items() if t > now}
        while len(self._codes) >= 20:
            self._codes.pop(next(iter(self._codes)))
        code = secrets.token_urlsafe(24)
        self._codes[code] = now + 120
        return code

    def _authed(self, req: Request) -> bool:
        """Every request needs proof that it comes from this user: a panel session (from a
        one-time code or the panel password) or the access key itself (the launcher)."""
        session = req.headers.get("x-sift-session", "")
        if session and self._session_ok(session):
            return True
        key = req.headers.get("x-sift-key", "")
        return bool(key) and hmac.compare_digest(key.encode(), self.app.access_key.encode())

    # ================================================================ routing
    def route(self, method, pattern):
        def deco(fn):
            self.routes.append((method, re.compile(f"^{pattern}$"), fn))
            return fn
        return deco

    async def _dispatch(self, req: Request):
        if not self._host_ok(req):
            raise HTTPError(403, "Unexpected Host header")
        if req.path.startswith("/media/"):
            return self._media(req)
        if not req.path.startswith("/api/"):
            return self._static(req.path)
        # a custom header stops other websites from calling the panel from your browser
        if req.headers.get("x-sift") != "1":
            raise HTTPError(403, "Missing X-Sift header")
        if req.path not in ("/api/login", "/api/hello", "/api/session") and not self._authed(req):
            if self.app.settings["web"]["password"]:
                raise HTTPError(401, "Panel password required")
            raise HTTPError(401, "Open Sift with its shortcut")
        for method, rx, fn in self.routes:
            m = rx.match(req.path)
            if m and method == req.method:
                result = await fn(req, *m.groups())
                extra = {}
                if isinstance(result, tuple):
                    result, extra = result
                return 200, {"Content-Type": "application/json; charset=utf-8", **extra}, \
                    self._json_bytes(result if result is not None else {"ok": True})
        raise HTTPError(404, "Not found")

    def _static(self, path: str):
        if path in ("/", ""):
            path = "/index.html"
        file = (STATIC / path.lstrip("/")).resolve()
        if STATIC.resolve() not in file.parents or not file.is_file():
            file = STATIC / "index.html"  # SPA
        return 200, {"Content-Type": MIME.get(file.suffix, "application/octet-stream")}, \
            file.read_bytes()

    def _media(self, req: Request):
        if not self._authed(req):
            raise HTTPError(401, "Open Sift with its shortcut")
        name = req.path.rsplit("/", 1)[-1]
        if name == "background":
            fname = self.app.settings["appearance"].get("background")
            file = self.app.data_dir / fname if fname else None
        elif name == "avatar":
            file = self.app.data_dir / "avatar.jpg"
        else:
            raise HTTPError(404, "Not found")
        if not file or not file.is_file():
            raise HTTPError(404, "Not found")
        return 200, {"Content-Type": MIME.get(file.suffix.lower(), "application/octet-stream"),
                     "Cache-Control": "private, max-age=3600"}, file.read_bytes()

    # ================================================================ API
    def _register(self):
        app = self.app
        r = self.route

        def digest_or_404(did):
            d = app.db.digest(int(did))
            if not d:
                raise HTTPError(404, "Digest not found")
            return d

        def tz_name():
            return app.settings["general"].get("timezone") or "UTC"

        def with_next(d):
            nr = next_run(d, datetime.now(timezone.utc), tz_name())
            d["next_run"] = nr.isoformat() if nr else None
            return d

        def need_tg():
            if not app.tg.is_ready():
                raise HTTPError(400, "Sign in to Telegram first")

        # ---------------- panel login
        @r("POST", "/api/login")
        async def login(req):
            pw = str(app.settings["web"]["password"] or "")
            given = req.json().get("password", "")
            now = time.time()
            who = self._client_group(req.peer)
            self._recent_fails = [t for t in self._recent_fails if t > now - 60]
            if len(self._recent_fails) >= 30:  # many wrong guesses from everywhere: everyone waits
                raise HTTPError(429, "Too many attempts, wait {s} s", s=int(self._recent_fails[0] + 60 - now) + 1)
            fails, until = self._login_failures.get(who, (0, 0.0))
            if until > now:  # still waiting after wrong guesses from this address: answer at once
                raise HTTPError(429, "Too many attempts, wait {s} s", s=int(until - now) + 1)
            if not pw or not isinstance(given, str) or not hmac.compare_digest(given.encode(), pw.encode()):
                fails += 1
                # a few free tries, then 2, 4, 8 … up to 300 s — per address, so a stranger
                # on the network cannot lock you out of your own panel
                wait = 0 if fails < 3 else min(300, 2 ** (fails - 2))
                self._login_failures.pop(who, None)
                self._login_failures[who] = (fails, now + wait)
                while len(self._login_failures) > 1000:  # forget the oldest, never the blocked ones first
                    self._login_failures.pop(next(iter(self._login_failures)))
                self._recent_fails.append(now)
                log.warning("Wrong panel password from %s (%d in a row)", who or "?", fails)
                raise HTTPError(401, "Wrong password" if pw else "Open Sift with its shortcut")
            self._login_failures.pop(who, None)
            return {"ok": True, "session": self.new_session()}

        @r("POST", "/api/session")
        async def session(req):
            """Trade a one-time code (from data/open.html) for a panel session."""
            code = str(req.json().get("code", ""))
            expiry = self._codes.pop(code, 0) if code else 0
            if expiry < time.time():
                raise HTTPError(401, "Open Sift with its shortcut")
            return {"session": self.new_session()}

        @r("POST", "/api/onetime")
        async def onetime(req):
            return {"code": self.issue_code()}

        @r("POST", "/api/sessions/end")
        async def end_sessions(req):
            """Sign out of the panel everywhere; this window gets a new session."""
            self.rotate_sessions()
            return {"session": self.new_session()}

        @r("GET", "/api/hello")
        async def hello(req):
            """Lets the launcher check that the program on this port really is this Sift:
            only the owner of the access key can answer the nonce."""
            nonce = str(req.query.get("n", ""))[:128]
            proof = hmac.new(app.access_key.encode(), nonce.encode(), hashlib.sha256).hexdigest()
            return {"version": __version__, "proof": proof}

        # ---------------- general state
        @r("GET", "/api/state")
        async def state(req):
            return {
                "version": __version__, "telegram": app.tg.info(), "stats": app.db.stats(),
                "engine": app.engine.status, "settings": app.settings.public(),
                "providers": PROVIDERS, "languages": LANGUAGES, "panel_url": app.panel_url(),
                "network_blocked": app.network_blocked, "update": app.updater.info(),
                "speech": self._speech_status(), "speech_providers": SPEECH_PROVIDERS,
                "topics": [{"id": k, "label": v["label"]} for k, v in TOPICS.items()],
                "server_time": datetime.now(timezone.utc).isoformat(),
            }

        @r("POST", "/api/poll")
        async def poll_now(req):
            return {"collected": await app.engine.poll(full=True)}

        # ---------------- Telegram sign-in
        @r("POST", "/api/telegram/api")
        async def tg_api(req):
            b = req.json()
            api_id, api_hash = str(b.get("api_id", "")).strip(), str(b.get("api_hash", "")).strip()
            if not api_id.isdigit() or not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
                raise HTTPError(400, "API ID is a number, API Hash is 32 characters (0-9, a-f)")
            app.settings.update({"telegram": {"api_id": api_id, "api_hash": api_hash}})
            await app.tg.start()
            return app.tg.info()

        async def tg_call(coro):
            try:
                await coro
            except Exception as e:
                raise _fail(e) from None
            return app.tg.info()

        @r("POST", "/api/telegram/code")
        async def tg_code(req):
            return await tg_call(app.tg.send_code(req.json().get("phone", "")))

        @r("POST", "/api/telegram/signin")
        async def tg_signin(req):
            return await tg_call(app.tg.sign_in_code(req.json().get("code", "")))

        @r("POST", "/api/telegram/password")
        async def tg_password(req):
            return await tg_call(app.tg.sign_in_password(req.json().get("password", "")))

        @r("POST", "/api/telegram/qr")
        async def tg_qr_start(req):
            try:
                await app.tg.qr_start()
            except Exception as e:
                raise _fail(e) from None
            return {**app.tg.qr, "state": app.tg.state}

        @r("GET", "/api/telegram/qr")
        async def tg_qr(req):
            return {**app.tg.qr, "state": app.tg.state}

        @r("DELETE", "/api/telegram/qr")
        async def tg_qr_stop(req):
            app.tg.qr_cancel()
            return {**app.tg.qr, "state": app.tg.state}

        @r("POST", "/api/telegram/logout")
        async def tg_logout(req):
            return await tg_call(app.tg.logout())

        @r("POST", "/api/telegram/check")
        async def tg_check(req):
            try:
                name = await app.tg.check_destination(req.json().get("destination", "me"))
            except Exception as e:
                raise _fail(e) from None
            return {"name": name}

        # ---------------- chats
        @r("GET", "/api/chats")
        async def chats(req):
            return app.db.chats()

        @r("PUT", r"/api/chats/(-?\d+)/options")
        async def chat_options(req, peer):
            """A chat's topic filter and whether its voice messages are transcribed."""
            b = req.json()
            flt = clean_filter(b["filter"]) if "filter" in b else None
            voice = b.get("voice")
            if voice is not None and not isinstance(voice, bool):
                raise HTTPError(400, "Invalid value")
            if not app.db.set_chat_options(int(peer), flt, voice):
                raise HTTPError(404, "Not found")
            return app.db.chat_options([int(peer)])[int(peer)]

        @r("POST", "/api/chats/refresh")
        async def chats_refresh(req):
            need_tg()
            try:
                await app.refresh_chats()
            except Exception as e:
                raise _fail(e) from None
            return app.db.chats()

        # ---------------- digests
        @r("GET", "/api/digest-defaults")
        async def defaults(req):
            return DIGEST_DEFAULTS

        @r("GET", "/api/digests")
        async def digests(req):
            return [with_next(d) for d in app.db.digests()]

        @r("POST", "/api/digests")
        async def create(req):
            body = req.json()
            cfg = self._validate(body)
            if not cfg.get("start"):
                now = datetime.now(zone(cfg.get("timezone") or tz_name()))
                cfg["start"] = now.strftime("%Y-%m-%dT") + body.get("start_time", "21:00")
            did = app.db.create_digest(cfg)
            if "sources" in body:
                app.db.set_sources(did, self._sources(body["sources"]))
            app.engine.wake()
            return with_next(app.db.digest(did))

        @r("GET", r"/api/digests/(\d+)")
        async def get_one(req, did):
            return with_next(digest_or_404(did))

        @r("PUT", r"/api/digests/(\d+)")
        async def update(req, did):
            digest_or_404(did)
            body = req.json()
            patch = self._validate(body)
            if "sources" in body:
                patch["sources"] = self._sources(body["sources"])
            app.db.update_digest(int(did), patch)
            app.engine.wake()
            return with_next(app.db.digest(int(did)))

        @r("DELETE", r"/api/digests/(\d+)")
        async def delete(req, did):
            digest_or_404(did)
            app.db.delete_digest(int(did))

        @r("POST", r"/api/digests/(\d+)/duplicate")
        async def duplicate(req, did):
            digest_or_404(did)
            return with_next(app.db.digest(app.db.duplicate_digest(int(did))))

        @r("POST", r"/api/digests/(\d+)/preview")
        async def preview(req, did):
            digest_or_404(did)
            need_tg()
            res = await app.engine.run_digest(int(did), trigger="preview", send=False)
            return {k: res.get(k) for k in ("html", "meta", "used_llm", "llm_error", "empty", "voice", "filtered")}

        @r("POST", r"/api/digests/(\d+)/send")
        async def send(req, did):
            digest_or_404(did)
            need_tg()
            res = await app.engine.run_digest(int(did), trigger="manual")
            return {k: res.get(k) for k in ("html", "meta", "used_llm", "llm_error", "delivered",
                                             "error", "channel")}

        @r("POST", "/api/schedule/preview")
        async def schedule_preview(req):
            """Upcoming deliveries for an unsaved schedule — the editor shows them live."""
            cfg = {**DIGEST_DEFAULTS, **self._validate(req.json()), "enabled": True}
            now = datetime.now(timezone.utc)
            tz = zone(cfg.get("timezone") or tz_name())
            return {"upcoming": [t.isoformat() for t in upcoming(cfg, now, tz_name(), 6)],
                    "today": slots_on(cfg, now.astimezone(tz).date(), tz_name())}

        @r("GET", "/api/today")
        async def today(req):
            now = datetime.now(timezone.utc)
            day = now.astimezone(zone(tz_name())).date()
            return [{"id": d["id"], "name": d["name"], "enabled": d["enabled"],
                     "times": slots_on(d, day, tz_name())} for d in app.db.digests()]

        @r("GET", r"/api/digests/(\d+)/dates")
        async def dates(req, did):
            return app.db.one_offs(int(did))

        @r("POST", r"/api/digests/(\d+)/dates")
        async def add_date(req, did):
            d = digest_or_404(did)
            try:
                local = datetime.fromisoformat(req.json().get("at", ""))
            except ValueError:
                raise HTTPError(400, "Invalid date") from None
            if local.tzinfo is None:
                local = local.replace(tzinfo=zone(d.get("timezone") or tz_name()))
            if local.timestamp() < time.time():
                raise HTTPError(400, "This date is in the past")
            app.db.add_one_off(int(did), int(local.timestamp()))
            return app.db.one_offs(int(did))

        @r("DELETE", r"/api/dates/(\d+)")
        async def del_date(req, oid):
            app.db.delete_one_off(int(oid))

        # ---------------- history
        @r("GET", "/api/history")
        async def history(req):
            did = req.query.get("digest")
            limit = req.query.get("limit", "50")
            return app.db.history(int(did) if did and did.isdigit() else None,
                                  max(1, min(1000, int(limit))) if limit.isdigit() else 50)

        @r("POST", r"/api/history/(\d+)/read")
        async def read_history(req, hid):
            app.db.mark_read(int(hid))
            return {"unread": app.db.unread_count()}

        @r("POST", "/api/history/read")
        async def read_all_history(req):
            app.db.mark_read()
            return {"unread": 0}

        @r("DELETE", r"/api/history/(\d+)")
        async def del_history(req, hid):
            app.db.delete_history(int(hid))

        @r("DELETE", "/api/history")
        async def clear_history(req):
            app.db.delete_history()

        # ---------------- settings
        @r("PUT", "/api/settings")
        async def put_settings(req):
            raw = req.json()
            raw_clear = {sec: {k: v for k, v in vals.items() if k.startswith("clear_")}
                         for sec, vals in raw.items() if isinstance(vals, dict)}
            try:
                patch = clean_patch(raw)
            except ValueError:
                raise HTTPError(400, "Invalid value") from None
            for sec, flags in raw_clear.items():
                if sec in patch and flags:
                    patch[sec].update({k: bool(v) for k, v in flags.items()})
            for sec, key in (("llm", "api_key"), ("speech", "api_key"), ("telegram", "api_hash"), ("web", "password")):
                # empty field = keep; the panel sends clear_<key> to remove
                if sec in patch:
                    clear = patch[sec].pop(f"clear_{key}", False)
                    if not patch[sec].get(key):
                        patch[sec].pop(key, None)
                    if clear:
                        patch[sec][key] = ""
            g = patch.get("general", {})
            if g.get("timezone") and not valid_tz(g["timezone"]):
                raise HTTPError(400, "Unknown time zone")
            if "language" in g and g["language"] not in LANGUAGES:
                raise HTTPError(400, "Unknown language")
            a = patch.get("appearance", {})
            if "theme" in a and a["theme"] not in ("system", "light", "dark"):
                raise HTTPError(400, "Invalid value")
            if "accent" in a and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(a["accent"])):
                raise HTTPError(400, "Invalid value")
            for k, lo, hi in (("bg_dim", 0, 0.95), ("bg_blur", 0, 40), ("glass", 0.3, 1)):
                if k in a:
                    a[k] = max(lo, min(hi, float(a[k])))
            a.pop("background", None)  # set only through the upload endpoint
            upd = patch.get("updates", {})
            if "repo" in upd:
                try:
                    upd["repo"] = clean_repo(str(upd["repo"]))
                except ValueError:
                    raise HTTPError(400, "Repository must look like owner/name") from None
            if "repo" in upd and upd["repo"] != app.settings["updates"].get("repo"):
                app.updater.state.update(available=False, latest=None, error=None, checked_at=None)
            llm_patch = patch.get("llm", {})
            if "provider" in llm_patch and llm_patch["provider"] not in PROVIDERS:
                raise HTTPError(400, "Invalid value")
            saved_llm = app.settings["llm"]
            moved = any(k in llm_patch and (llm_patch[k] or "") != (saved_llm.get(k) or "")
                        for k in ("provider", "base_url"))
            if moved and not llm_patch.get("api_key"):
                # a saved key never follows the AI to a new service or address
                llm_patch["api_key"] = ""
            sp = patch.get("speech", {})
            if ("mode" in sp and sp["mode"] not in SPEECH_MODES) or \
                    ("provider" in sp and sp["provider"] not in SPEECH_PROVIDERS):
                raise HTTPError(400, "Invalid value")
            saved_sp = app.settings["speech"]
            if any(k in sp and (sp[k] or "") != (saved_sp.get(k) or "") for k in ("provider", "base_url")) \
                    and not sp.get("api_key"):
                sp["api_key"] = ""  # the same rule for the speech service key
            web = patch.get("web", {})
            if "host" in web and not re.fullmatch(r"[A-Za-z0-9.:-]{1,253}", web["host"]):
                raise HTTPError(400, "Invalid value")
            new_pw = web.get("password", app.settings["web"]["password"])
            new_host = web.get("host", app.settings["web"]["host"])
            loopback = ("127.0.0.1", "localhost", "::1")
            if web.get("password") and len(web["password"]) < 8:
                raise HTTPError(400, "The panel password needs at least 8 characters")
            # the panel must never be reachable from the network without a password — neither
            # after the next start nor right now (the socket stays as it was bound until restart)
            if not new_pw and (new_host not in loopback or self.bound_host not in loopback):
                raise HTTPError(400, "Network access requires a panel password")
            pw_changed = "password" in web and web["password"] != app.settings["web"]["password"]
            old_tg = dict(app.settings["telegram"])
            app.settings.update(patch)
            if pw_changed:  # old sessions end; this browser gets a fresh one
                self.rotate_sessions()
            if app.tg.is_ready() and old_tg != app.settings["telegram"] and \
                    hasattr(app.tg, "_install_command_handler"):
                app.tg._install_command_handler()
            app.engine.wake()
            if pw_changed:  # everybody else is signed out; this window stays in
                return {**app.settings.public(), "session": self.new_session()}
            return app.settings.public()

        @r("POST", "/api/llm/test")
        async def llm_test(req):
            saved = app.settings["llm"]
            try:
                override = clean_patch({"llm": req.json()})["llm"]
            except ValueError:
                raise HTTPError(400, "Invalid value") from None
            cfg = {**saved, **override}
            if not override.get("api_key"):
                # the saved key is only used for the saved service and address — never sent
                # to an address typed into the request
                same = cfg.get("provider") == saved.get("provider") and \
                    (cfg.get("base_url") or "") == (saved.get("base_url") or "")
                cfg["api_key"] = saved.get("api_key", "") if same else ""
            try:
                answer = await llm.test_connection(cfg)
            except Exception as e:
                raise _fail(e) from None
            return {"answer": answer}

        # ---------------- appearance
        @r("POST", "/api/appearance/background")
        async def upload_bg(req):
            data = req.body
            ext = next((e for magic, e in IMAGE_MAGIC if data.startswith(magic)), None)
            if not ext and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                ext = ".webp"
            if not ext:
                raise HTTPError(400, "Unsupported image — use JPG, PNG, WebP or GIF")
            for old in app.data_dir.glob("background.*"):
                old.unlink(missing_ok=True)
            target = app.data_dir / f"background{ext}"
            target.write_bytes(data)
            app.protect(target)
            app.settings.update({"appearance": {"background": f"background{ext}",
                                                "background_version": int(time.time())}})
            return app.settings.public()

        @r("DELETE", "/api/appearance/background")
        async def delete_bg(req):
            for old in app.data_dir.glob("background.*"):
                old.unlink(missing_ok=True)
            app.settings.update({"appearance": {"background": ""}})
            return app.settings.public()

        # ---------------- stop the program (there is no terminal when started from a shortcut)
        @r("POST", "/api/shutdown")
        async def shutdown(req):
            asyncio.get_running_loop().call_later(0.5, lambda: asyncio.ensure_future(app.shutdown()))
            return {"ok": True}

        # ---------------- updates
        @r("GET", "/api/update")
        async def update_info(req):
            return app.updater.info()

        @r("POST", "/api/update/check")
        async def update_check(req):
            return await app.updater.check()

        @r("POST", "/api/update/install")
        async def update_install(req):
            try:
                return await app.updater.install()
            except Exception as e:
                raise _fail(e) from None

        # ---------------- security overview
        @r("GET", "/api/security")
        async def security(req):
            def file_info(path: Path | None, kind: str):
                if path is None:
                    return {"kind": kind, "exists": False}
                info = {"kind": kind, "path": str(path), "exists": path.exists()}
                if info["exists"]:
                    st = path.stat()
                    info.update(size=st.st_size, mtime=int(st.st_mtime))
                    closed = lambda mode: not (mode & (stat.S_IRWXG | stat.S_IRWXO))  # noqa: E731
                    info["private"] = (bool(getattr(app, "windows_private", False))
                                       if sys.platform == "win32"
                                       else closed(st.st_mode) or closed(path.parent.stat().st_mode))
                return info

            session = app.tg.session_file() if hasattr(app.tg, "session_file") else None
            w, l_cfg = app.settings["web"], app.settings["llm"]
            bg = app.settings["appearance"].get("background")
            return {
                "data_dir": str(app.data_dir.resolve()),
                "platform": sys.platform,
                "files": [file_info(session, "session"),
                          file_info(app.settings.path, "settings"),
                          file_info(app.data_dir / "digest.db", "database"),
                          file_info(app.data_dir / "sift.log", "log"),
                          file_info(app.data_dir / "avatar.jpg", "avatar"),
                          file_info(app.data_dir / bg if bg else None, "background")],
                "secrets": {"api_hash": bool(app.settings["telegram"]["api_hash"]),
                            "llm_key": bool(l_cfg["api_key"]),
                            "panel_password": bool(w["password"])},
                "panel": {"host": w["host"], "port": w["port"],
                          "local_only": w["host"] in ("127.0.0.1", "localhost", "::1"),
                          "password": bool(w["password"]), "blocked": app.network_blocked},
                "llm": {"provider": l_cfg["provider"],
                        "label": PROVIDERS.get(l_cfg["provider"], {}).get("label", ""),
                        "cloud": l_cfg["provider"] not in LOCAL_PROVIDERS},
                "messages": app.db.message_info(),
                "updates": {"repo": app.updater.repo,
                            "auto_check": app.settings["updates"].get("auto_check", True)},
                "telegram": app.tg.info(),
            }

        @r("POST", "/api/security/clear-messages")
        async def clear_messages(req):
            return {"deleted": app.db.clear_messages()}

        @r("POST", "/api/security/fix-permissions")
        async def fix_permissions(req):
            app.protect_all()
            return {"ok": True}

    # ================================================================ input validation
    def _speech_status(self) -> dict:
        cfg = self.app.settings["speech"]
        me = (self.app.tg.info() or {}).get("me") or {}
        premium = bool(me.get("premium"))
        return {"premium": premium, "service_ready": service_ready(cfg), "way": speech_plan(cfg, premium)}

    @staticmethod
    def _sources(raw) -> list[dict]:
        if not isinstance(raw, list) or len(raw) > 5000:
            raise HTTPError(400, "Invalid value")
        out = []
        for s in raw:
            try:
                out.append({"peer_id": int(s["peer_id"]), "weight": max(0.0, min(10.0, float(s.get("weight", 1))))})
            except (TypeError, ValueError, KeyError, AttributeError):
                raise HTTPError(400, "Invalid value") from None
        return out

    @staticmethod
    def _validate(body: dict) -> dict:
        cfg = {k: v for k, v in body.items() if k in DIGEST_DEFAULTS}
        for k, v in list(cfg.items()):  # each value must have the type of its default
            default = DIGEST_DEFAULTS[k]
            if isinstance(default, bool):
                ok = isinstance(v, bool)
            elif isinstance(default, (int, float)):
                ok = isinstance(v, (int, float)) and not isinstance(v, bool) or \
                    (isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()) is not None)
            elif isinstance(default, list):
                ok = isinstance(v, (list, str))
                if isinstance(v, list):  # lists of words, times, days: plain values only
                    ok = len(v) <= 500 and all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in v)
                    if ok and all(isinstance(x, str) for x in default or [""]):
                        cfg[k] = [str(x)[:200] for x in v]
            elif isinstance(default, str):
                ok = isinstance(v, (str, int)) and len(str(v)) <= 4000
                cfg[k] = str(v) if ok else v
            else:
                ok = True
            if not ok:
                raise HTTPError(400, "Invalid value")
        if "emoji" in cfg:
            cfg["emoji"] = cfg["emoji"].strip()[:8] or "📰"
        if "footer" in cfg:
            cfg["footer"] = cfg["footer"][:200]
        if "name" in cfg:
            cfg["name"] = str(cfg["name"]).strip()[:80] or "Digest"
        if "schedule_mode" in cfg and cfg["schedule_mode"] not in ("interval", "times"):
            raise HTTPError(400, "Invalid value")
        if "interval_minutes" in cfg:
            cfg["interval_minutes"] = max(MIN_INTERVAL, min(MAX_INTERVAL, int(cfg["interval_minutes"])))
        if cfg.get("start"):
            try:
                cfg["start"] = datetime.fromisoformat(str(cfg["start"])).strftime("%Y-%m-%dT%H:%M")
            except ValueError:
                raise HTTPError(400, "Invalid date") from None
        for k in ("quiet_from", "quiet_to"):
            if k in cfg:
                cfg[k] = parse_hhmm(cfg[k]) or DIGEST_DEFAULTS[k]
        if "times" in cfg:
            times = sorted({t for t in (parse_hhmm(x) for x in cfg["times"]) if t})
            if not times:
                raise HTTPError(400, "Add at least one delivery time")
            cfg["times"] = times
        if "days" in cfg:
            cfg["days"] = sorted({int(x) for x in cfg["days"] if 0 <= int(x) <= 6})
        if "period_hours" in cfg:
            cfg["period_hours"] = max(1, min(24 * 62, int(cfg["period_hours"])))
        if "top_n" in cfg:
            cfg["top_n"] = max(1, min(100, int(cfg["top_n"])))
        if "total_n" in cfg:
            cfg["total_n"] = max(0, min(800, int(cfg["total_n"])))
        if "min_length" in cfg:
            cfg["min_length"] = max(0, min(1000, int(cfg["min_length"])))
        for key in ("keywords", "blacklist"):
            if key in cfg:
                val = cfg[key]
                if isinstance(val, str):
                    val = val.split(",")
                cfg[key] = [s.strip() for s in val if str(s).strip()][:100]
        if cfg.get("timezone") and not valid_tz(cfg["timezone"]):
            raise HTTPError(400, "Unknown time zone")
        for key, allowed in (("detail", ("brief", "normal", "detailed")),
                             ("grouping", ("topics", "sources", "flat")),
                             ("tone", ("neutral", "friendly", "business")),
                             ("period_mode", ("window", "since_last")),
                             ("deliver_to", ("telegram", "panel", "both"))):
            if key in cfg and cfg[key] not in allowed:
                raise HTTPError(400, "Invalid value")
        return cfg
