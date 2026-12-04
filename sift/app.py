"""Wiring: settings + database + Telegram + engine + web panel."""
import asyncio
import logging
import os
import secrets
import webbrowser
from pathlib import Path

from . import __version__
from .commands import make_handler
from .db import DB
from .engine import Engine
from .settings import DATA_DIR, Settings
from .telegram import Telegram
from .updater import Updater
from .web.server import WebServer

log = logging.getLogger("sift")
LOOPBACK = ("127.0.0.1", "localhost", "::1")


class App:
    def __init__(self, data_dir: Path | None = None, tg=None):
        self.data_dir = Path(data_dir or DATA_DIR)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(self.data_dir / "settings.json")
        self.db = DB(self.data_dir / "digest.db")
        self.access_key = self._load_access_key()
        self.protect_all()
        self.tg = tg or Telegram(self.settings, self.data_dir)
        self.engine = Engine(self.settings, self.db, self.tg)
        self.web = WebServer(self)
        self.updater = Updater(self)
        self.network_blocked = False
        if isinstance(self.tg, Telegram):
            self.tg.command_handler = make_handler(self)
            self.tg.on_ready.append(self.refresh_chats)

    @staticmethod
    def protect(path: Path):
        try:
            if path.exists():
                os.chmod(path, 0o700 if path.is_dir() else 0o600)
        except OSError:
            pass

    OWN_FILES = ("settings.json", "settings.tmp", "digest.db", "telegram.session", "sift.log",
                 "avatar.jpg", "panel.key", "launchd.log", "open.html")

    def _own(self, f: Path) -> bool:
        return f.name.startswith(self.OWN_FILES) or f.name.startswith("background.")

    def protect_all(self):
        """Close the data folder and Sift's files in it to other users of this computer.
        A folder that also holds other things (say, --data pointed at the home folder) keeps
        its own permissions; only Sift's files are closed."""
        files = [f for f in self.data_dir.iterdir()]
        if all(self._own(f) for f in files) and self.data_dir.resolve() != Path.home().resolve():
            self.protect(self.data_dir)
        for f in files:
            if f.is_file() and self._own(f):
                self.protect(f)
        self.windows_private = self._protect_windows()

    def _protect_windows(self) -> bool | None:
        """Windows ignores chmod: give the data folder an access list for the current user only.
        Returns True when that worked, False when it failed, None on other systems."""
        if os.name != "nt":
            return None
        import subprocess
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            # the current user's SID (names can be ambiguous, SIDs are not); full paths so that
            # no program of the same name in this folder runs instead
            who = subprocess.run([str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
                                 capture_output=True, text=True, timeout=30, creationflags=flags)
            sid = who.stdout.strip().split(",")[-1].strip('" \r\n')
            if not sid.startswith("S-1-"):
                return False
            icacls = str(system / "icacls.exe")
            # 1. the folder: only you, and everything inside inherits that
            res = subprocess.run([icacls, str(self.data_dir), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F",
                                  "/Q"], capture_output=True, timeout=60, creationflags=flags)
            if res.returncode != 0:
                return False
            # 2. files already inside: back to inherited rights (never strip them — a file
            #    with an empty access list could not be read even by you)
            ok = True
            for f in self.data_dir.iterdir():
                r = subprocess.run([icacls, str(f), "/reset", "/C", "/Q"] + (["/T"] if f.is_dir() else []),
                                   capture_output=True, timeout=60, creationflags=flags)
                ok = ok and r.returncode == 0
            return ok
        except (OSError, subprocess.SubprocessError):
            return False

    def _load_access_key(self) -> str:
        """A random key in data/panel.key (readable only by you). The shortcut uses it to open
        the panel; without it other users and programs on this computer cannot use the panel."""
        path = self.data_dir / "panel.key"
        try:
            key = path.read_text("utf-8").strip()
            if len(key) >= 32:
                return key
        except OSError:
            pass
        key = secrets.token_urlsafe(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key)
        return key

    def panel_url(self) -> str:
        w = self.settings["web"]
        host = "127.0.0.1" if w["host"] in ("127.0.0.1", "localhost", "0.0.0.0", "::", "") else w["host"]
        return f"http://{host}:{w['port']}"

    def open_page(self) -> Path:
        """data/open.html: opens the panel already signed in, with a one-time code."""
        from .launch import write_open_page
        return write_open_page(self.data_dir, self.settings["web"]["port"], self.web.issue_code())

    async def refresh_chats(self):
        chats = await self.tg.dialogs()
        self.db.save_chats(chats)
        self.engine.wake()
        return chats

    def check_network_safety(self):
        """Never expose the panel to the network without a password: whoever opens it
        could read your chats and send messages from your account."""
        w = self.settings["web"]
        if w["host"] not in LOOPBACK and not w["password"]:
            log.error("Network access to the panel needs a password (Settings → Panel or "
                      "WEB_PASSWORD). Starting on 127.0.0.1 only.")
            self.network_blocked = True
            return "127.0.0.1"
        return w["host"]

    async def shutdown(self):
        """Stop cleanly; exit code 0 so autostart services do not restart it."""
        log.info("Stopped from the panel")
        try:
            await self.tg.stop()
        except Exception:
            pass
        await self.web.stop()
        logging.shutdown()
        os._exit(0)

    async def run(self, open_browser: bool | None = None):
        log.info("Sift %s, data: %s", __version__, self.data_dir)
        await self.web.start(self.check_network_safety())
        url = self.panel_url()
        log.info("Control panel: %s", url)
        page = self.open_page()
        print(f"\n  ▶ Control panel: {url}\n    To sign in, open the Sift shortcut or this file: {page}\n"
              f"    (stop: Ctrl+C)\n", flush=True)
        if open_browser if open_browser is not None else self.settings["web"]["open_browser"]:
            try:
                webbrowser.open(page.as_uri())
            except Exception:
                pass
        await self.tg.start()
        await asyncio.gather(self.engine.collect_loop(), self.engine.schedule_loop(),
                             self.updater.loop())
