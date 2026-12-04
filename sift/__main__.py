"""python -m sift [--data DIR] [--port 8765] [--host 127.0.0.1] [--no-browser] [--demo]"""
import argparse
import asyncio
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def main():
    p = argparse.ArgumentParser(prog="sift", description="Digests of your Telegram channels and chats")
    p.add_argument("--data", help="folder for settings, database and session (default ./data)")
    p.add_argument("--port", type=int, help="web panel port (default 8765)")
    p.add_argument("--host", help="panel address; 0.0.0.0 = network access (requires a panel password)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--demo", action="store_true",
                   help="demo mode with made-up chats — try the panel without Telegram")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    if os.name == "posix":
        os.umask(0o077)  # every file Sift creates (database journals, logs, avatar) is yours only

    if a.data:
        os.environ["SIFT_DATA"] = str(Path(a.data).resolve())
    data_dir = Path(a.data or (None if a.demo else os.environ.get("SIFT_DATA"))
                    or Path.cwd() / ("data-demo" if a.demo else "data"))
    os.environ["SIFT_DATA"] = str(data_dir.resolve())
    data_dir.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    file_log = RotatingFileHandler(data_dir / "sift.log", maxBytes=1_000_000, backupCount=2,
                                   encoding="utf-8")
    file_log.setFormatter(logging.Formatter(fmt))
    handlers = [file_log]
    if sys.stderr is not None:  # pythonw on Windows has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format=fmt,
                        datefmt="%H:%M:%S", handlers=handlers)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    from .app import App  # after SIFT_DATA is set

    if a.demo:
        from .demo import DemoTelegram
        import json
        lang = "en"
        try:
            lang = json.loads((data_dir / "settings.json").read_text("utf-8"))["general"]["language"]
        except (OSError, KeyError, ValueError):
            pass
        app = App(data_dir, tg=DemoTelegram(lang))
    else:
        app = App(data_dir)
    if a.port:
        app.settings.update({"web": {"port": a.port}})
    if a.host:
        app.settings.update({"web": {"host": a.host}})

    async def runner():
        if a.demo:
            await seed_demo(app)
        await app.run(open_browser=False if a.no_browser else None)

    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        print("\nStopped.")
    except OSError as e:
        print(f"\nCould not start the panel: {e}\n"
              f"The program may already be running or the port is busy — try --port 8766")


async def seed_demo(app):
    await app.refresh_chats()
    if app.db.digests():
        return
    did = app.db.create_digest({"name": "Evening summary", "emoji": "🌙", "start": "2026-01-01T21:00"})
    app.db.set_sources(did, [{"peer_id": p, "weight": 2 if p == -1004 else 1}
                             for p in (-1001, -1002, -1003, -1004, -1006, -1008)])
    did2 = app.db.create_digest({"name": "Every 3 hours", "emoji": "⏱", "interval_minutes": 180,
                                 "start": "2026-01-01T09:00", "quiet_enabled": True,
                                 "detail": "brief", "top_n": 6})
    app.db.set_sources(did2, [{"peer_id": -1001, "weight": 1}, {"peer_id": -1008, "weight": 1}])


if __name__ == "__main__":
    main()
