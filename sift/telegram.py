"""Telegram as a user account (MTProto, like a regular client — not a bot).
Sign-in happens in the web panel: a QR code scanned in the Telegram app, or phone → code;
then the cloud password if two-step verification is on."""
import asyncio
import logging
import os
import re
from datetime import datetime
from pathlib import Path

from . import __version__

log = logging.getLogger("sift.telegram")

try:
    from telethon import TelegramClient, events, utils
    from telethon.errors import (FloodWaitError, PhoneCodeExpiredError, PhoneCodeInvalidError,
                                 PhoneNumberInvalidError, SessionPasswordNeededError)
    from telethon.tl import functions
    from telethon.tl.types import Channel
except ImportError:  # lets tests and the panel run without telethon
    TelegramClient = None


def _system_name() -> str:
    """What Telegram shows next to the session in Settings → Devices, e.g. "Linux" or "Windows 11"."""
    import platform
    name = {"Darwin": "macOS"}.get(platform.system(), platform.system()) or "Desktop"
    if name == "Windows" and platform.release():
        name += " " + platform.release()
    return name


class NeedPremium(Exception):
    """Telegram's own transcription needs Premium (or the weekly free tries are used up)."""


class TelegramError(Exception):
    """message is an English template; params fill it in (the panel translates)."""

    def __init__(self, message: str, **params):
        super().__init__(message.format(**params) if params else message)
        self.template, self.params = message, params


class Telegram:
    def __init__(self, settings, data_dir: Path):
        self.settings = settings
        self.data_dir = Path(data_dir)
        self.session_path = str(self.data_dir / "telegram")
        self.avatar_path = self.data_dir / "avatar.jpg"
        self.client = None
        self.state = "no_api"      # no_api | need_login | code_sent | need_password | ready | error
        self.error = None
        self.me = None
        self._phone = None
        self._code_hash = None
        self._qr = None            # telethon QRLogin while the QR code is shown
        self._qr_task = None
        self.qr = {"active": False, "svg": "", "expires": 0, "version": 0, "error": None,
                   "error_params": {}}
        self.on_ready = []         # callbacks after sign-in
        self.command_handler = None

    # ------------------------------------------------------------- connection
    def is_ready(self) -> bool:
        return self.state == "ready"

    def info(self) -> dict:
        me = None
        if self.me:
            me = {"name": " ".join(x for x in (self.me.first_name, self.me.last_name) if x),
                  "username": self.me.username, "phone": self.me.phone, "id": self.me.id,
                  "premium": bool(getattr(self.me, "premium", False))}
        if me:
            me["avatar"] = self.avatar_path.exists()
        return {"state": self.state, "error": self.error, "me": me,
                "library": TelegramClient is not None}

    async def start(self):
        if TelegramClient is None:
            self.state, self.error = "error", "The telethon package is not installed (pip install telethon)"
            return
        tg = self.settings["telegram"]
        if not (str(tg["api_id"]).strip() and tg["api_hash"]):
            self.state = "no_api"
            return
        await self.stop()
        try:
            self.client = TelegramClient(self.session_path, int(tg["api_id"]), tg["api_hash"],
                                         device_model="Sift", system_version=_system_name(),
                                         app_version=__version__)
            await self.client.connect()
            self.protect_session()
            if await self.client.is_user_authorized():
                await self._became_ready()
            else:
                self.state = "need_login"
            self.error = None
        except Exception as e:
            self.state, self.error = "error", str(e)
            log.error("Connecting to Telegram: %s", e)

    async def stop(self):
        self.qr_cancel()
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:
                pass
        self.client = None

    async def _became_ready(self):
        self.me = await self.client.get_me()
        self.state = "ready"
        self.protect_session()
        log.info("Telegram: signed in as %s", utils.get_display_name(self.me))
        await self.refresh_avatar()
        self._install_command_handler()
        for cb in self.on_ready:
            try:
                await cb()
            except Exception:
                log.exception("on_ready")

    # ------------------------------------------------------------- sign-in
    async def send_code(self, phone: str):
        if not self.client:
            raise TelegramError("Enter API ID and API Hash first")
        self.qr_cancel()
        phone = re.sub(r"[^\d+]", "", phone)
        try:
            sent = await self.client.send_code_request(phone)
        except PhoneNumberInvalidError:
            raise TelegramError("Invalid phone number") from None
        except FloodWaitError as e:
            raise TelegramError("Too many attempts, wait {s} s", s=e.seconds) from None
        self._phone, self._code_hash = phone, sent.phone_code_hash
        self.state = "code_sent"

    async def sign_in_code(self, code: str):
        try:
            await self.client.sign_in(self._phone, re.sub(r"\D", "", code),
                                      phone_code_hash=self._code_hash)
        except SessionPasswordNeededError:
            self.state = "need_password"
            return "need_password"
        except PhoneCodeInvalidError:
            raise TelegramError("Wrong code") from None
        except PhoneCodeExpiredError:
            self.state = "need_login"
            raise TelegramError("The code has expired — request a new one") from None
        await self._became_ready()
        return "ready"

    async def sign_in_password(self, password: str):
        try:
            await self.client.sign_in(password=password)
        except Exception as e:
            raise TelegramError("Wrong password: {e}", e=str(e)) from None
        await self._became_ready()
        return "ready"

    # ------------------------------------------------------------- QR sign-in
    async def qr_start(self) -> dict:
        """Show a QR code; the Telegram app on the phone scans it (Settings → Devices)."""
        if not self.client:
            raise TelegramError("Enter API ID and API Hash first")
        if self.state == "ready":
            return self.qr
        self.qr_cancel()
        try:
            self._qr = await self.client.qr_login()
        except FloodWaitError as e:
            raise TelegramError("Too many attempts, wait {s} s", s=e.seconds) from None
        self.state = "need_login"
        self._qr_draw()
        self._qr_task = asyncio.ensure_future(self._qr_wait())
        return self.qr

    def _qr_draw(self):
        from .qr import svg
        self.qr.update(active=True, svg=svg(self._qr.url), error=None, error_params={},
                       expires=int(self._qr.expires.timestamp()), version=self.qr["version"] + 1)

    async def _qr_wait(self):
        try:
            for _ in range(20):  # each code lives ~30 s; stop after ~10 minutes
                try:
                    await self._qr.wait()
                    break
                except asyncio.TimeoutError:
                    await self._qr.recreate()
                    self._qr_draw()
            else:
                self.qr.update(active=False, svg="", error="The QR code has expired — show a new one",
                               error_params={})
                return
        except asyncio.CancelledError:
            raise
        except SessionPasswordNeededError:
            self.qr.update(active=False, svg="")
            self.state = "need_password"
            return
        except Exception as e:
            log.warning("QR sign-in: %s", e)
            self.qr.update(active=False, svg="", error="QR sign-in failed: {e}", error_params={"e": str(e)})
            return
        self.qr.update(active=False, svg="")
        await self._became_ready()

    def qr_cancel(self):
        if self._qr_task and not self._qr_task.done():
            self._qr_task.cancel()
        self._qr_task, self._qr = None, None
        self.qr.update(active=False, svg="", error=None, error_params={})

    async def logout(self):
        if self.client:
            try:
                await self.client.log_out()
            except Exception:
                pass
        self.me, self.state = None, "need_login"
        self.avatar_path.unlink(missing_ok=True)
        await self.start()

    # ------------------------------------------------------------- chats
    async def dialogs(self) -> list[dict]:
        self._need_ready()
        out = []
        async for d in self.client.iter_dialogs():
            if not (d.is_channel or d.is_group):
                continue
            e = d.entity
            out.append({
                "peer_id": d.id, "title": d.name or "(untitled)",
                "username": getattr(e, "username", None),
                "kind": "group" if d.is_group else "channel",
                "members": getattr(e, "participants_count", None),
            })
        return out

    async def fetch(self, peer_id: int, since: datetime, limit: int = 3000) -> list[dict]:
        self._need_ready()
        try:
            entity = await self.client.get_entity(peer_id)
        except ValueError:
            await self.client.get_dialogs()  # refresh the entity cache and retry
            entity = await self.client.get_entity(peer_id)
        out = []
        try:
            async for m in self.client.iter_messages(entity, limit=limit, wait_time=1):
                if m.date < since:
                    break
                text = (m.message or "").strip()
                kind = "voice" if getattr(m, "voice", None) else "round" if getattr(m, "video_note", None) else "text"
                if not text and kind == "text":
                    continue
                duration = 0
                if kind != "text":
                    try:
                        duration = int(m.file.duration or 0)
                    except (AttributeError, TypeError, ValueError):
                        duration = 0
                out.append({
                    "kind": kind, "duration": duration,
                    "peer_id": peer_id, "msg_id": m.id, "author": self._author(m),
                    "text": text, "ts": int(m.date.timestamp()), "views": m.views or 0,
                    "reactions": sum(r.count for r in m.reactions.results) if m.reactions else 0,
                    "replies": m.replies.replies if m.replies else 0,
                    "forwards": m.forwards or 0, "link": self._link(entity, m.id),
                    "has_media": int(m.media is not None),
                })
        except FloodWaitError as e:
            log.warning("Telegram asks to wait %s s", e.seconds)
            await asyncio.sleep(min(e.seconds, 300) + 1)
        if out and self.settings["collect"].get("mark_as_read"):
            await self.client.send_read_acknowledge(entity)
        return out

    # ------------------------------------------------------------- voice messages and video notes
    async def transcribe(self, peer_id: int, msg_id: int) -> str:
        """Telegram's own speech-to-text (unlimited with Telegram Premium). Raises TelegramError
        NeedPremium when the account can't (no Premium and the weekly free tries are used up)."""
        self._need_ready()
        entity = await self.client.get_input_entity(peer_id)
        for _ in range(20):  # the text may arrive in parts ("pending"); asking again returns the rest
            try:
                res = await self.client(functions.messages.TranscribeAudioRequest(peer=entity, msg_id=msg_id))
            except Exception as e:
                name = type(e).__name__
                if "Premium" in name or "PREMIUM" in str(e) or "TRIAL" in str(e).upper():
                    raise NeedPremium() from None
                raise TelegramError("Transcription failed: {e}", e=str(e)) from None
            if getattr(res, "trial_remains_num", None) == 0 and not res.text:
                raise NeedPremium()
            if not getattr(res, "pending", False):
                return (res.text or "").strip()
            await asyncio.sleep(1.5)
        return (res.text or "").strip()

    async def download_audio(self, peer_id: int, msg_id: int, limit: int = 25 * 1024 * 1024) -> tuple[bytes, str]:
        """The sound of a voice message (ogg) or video note (mp4) for a speech service."""
        self._need_ready()
        m = await self.client.get_messages(peer_id, ids=msg_id)
        if m is None or not (getattr(m, "voice", None) or getattr(m, "video_note", None)):
            raise TelegramError("Not found: {e}", e=str(msg_id))
        if (getattr(m.file, "size", 0) or 0) > limit:
            raise TelegramError("The recording is too large")
        data = await self.client.download_media(m, file=bytes)
        return data, ("voice.ogg" if getattr(m, "voice", None) else "round.mp4")

    @staticmethod
    def _link(entity, msg_id: int) -> str:
        if getattr(entity, "username", None):
            return f"https://t.me/{entity.username}/{msg_id}"
        if isinstance(entity, Channel):
            return f"https://t.me/c/{entity.id}/{msg_id}"
        return ""

    @staticmethod
    def _author(m) -> str:
        if m.post_author:
            return m.post_author
        s = m.sender
        if s is None or getattr(s, "broadcast", False):
            return ""
        return utils.get_display_name(s)

    # ------------------------------------------------------------- sending
    @staticmethod
    def parse_destination(dest: str):
        dest = (dest or "me").strip()
        if dest.lower() in ("me", "self", "saved", "избранное", ""):
            return "me"
        m = re.match(r"(?:https?://)?t\.me/([A-Za-z0-9_]{4,})/?$", dest)
        if m:
            return m.group(1)
        if dest.lstrip("-").isdigit():
            return int(dest)
        return dest.lstrip("@")

    async def resolve(self, dest: str):
        return await self.client.get_input_entity(self.parse_destination(dest))

    async def send(self, dest: str, html_text: str, silent: bool = False, pin: bool = False):
        self._need_ready()
        peer = await self.resolve(dest)
        msg = await self.client.send_message(peer, html_text, parse_mode="html",
                                             link_preview=False, silent=silent)
        if pin:
            try:
                await self.client.pin_message(peer, msg, notify=False)
            except Exception as e:
                log.warning("Could not pin: %s", e)
        return msg

    async def send_plain(self, peer, text: str):
        await self.client.send_message(peer, text, parse_mode=None, link_preview=False)

    async def check_destination(self, dest: str) -> str:
        self._need_ready()
        try:
            entity = await self.client.get_entity(self.parse_destination(dest))
        except Exception as e:
            raise TelegramError("Not found: {e}", e=str(e)) from None
        return utils.get_display_name(entity) or "Saved Messages"

    async def refresh_avatar(self):
        try:
            got = await self.client.download_profile_photo("me", file=str(self.avatar_path),
                                                           download_big=False)
            if not got:
                self.avatar_path.unlink(missing_ok=True)
        except Exception as e:
            log.info("Avatar: %s", e)

    def session_file(self) -> Path:
        return Path(self.session_path + ".session")

    def protect_session(self):
        """Only the current OS user may read the sign-in file."""
        try:
            if self.session_file().exists():
                os.chmod(self.session_file(), 0o600)
        except OSError:
            pass

    def _need_ready(self):
        if not self.is_ready():
            raise TelegramError("Telegram is not connected — sign in on the Account page")

    # ------------------------------------------------------------- commands
    def _install_command_handler(self):
        tg = self.settings["telegram"]
        if not self.command_handler or not tg.get("commands_enabled", True):
            return
        chat = self.parse_destination(tg.get("command_chat") or "me")

        async def handler(event):
            if chat == "me":
                if not (event.out and event.chat_id == self.me.id):
                    return
            # another account: only its private chat with you, only messages it wrote itself —
            # never a group or channel where anyone could type commands
            elif event.out or not event.is_private or event.sender_id != event.chat_id:
                return
            try:
                await self.command_handler(event)
            except Exception:
                log.exception("Command")
                await self.send_plain(event.chat_id, "⚠️ Sift: the command failed — details are in the log.")

        if getattr(self, "_handler", None):
            self.client.remove_event_handler(self._handler)
        self._handler = handler
        chats = [self.me.id] if chat == "me" else [chat]
        self.client.add_event_handler(handler, events.NewMessage(chats=chats, pattern=r"^/\w"))
