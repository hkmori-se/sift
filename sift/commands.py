"""Quick commands inside Telegram (in Saved Messages, or a DM to the collector account).
Full configuration lives in the web panel; these are for quick actions from the phone."""
from datetime import datetime, timezone

from .i18n import tr
from .schedule import next_run, zone


def make_handler(app):
    async def handle(event):
        text = event.raw_text.strip()
        cmd, _, arg = text.partition(" ")
        cmd = cmd.lower().split("@")[0]
        arg = arg.strip()
        lang = app.engine.lang
        reply = lambda t: app.tg.send_plain(event.chat_id, t)  # noqa: E731
        digests = app.db.digests()
        tz_name = app.engine.tz_name()

        def pick(a):
            if a.isdigit():
                return [d for d in digests if d["id"] == int(a)]
            if a.lower() in ("all", "все"):
                return digests
            return [d for d in digests if d["name"].lower() == a.lower()]

        if cmd in ("/help", "/start", "/digest"):
            await reply(tr(lang, "help"))
        elif cmd == "/list":
            if not digests:
                return await reply(tr(lang, "no_digests"))
            now = datetime.now(timezone.utc)
            lines = []
            for d in digests:
                nr = next_run(d, now, tz_name)
                state = "✅" if d["enabled"] else "⏸"
                when = nr.strftime("%d.%m %H:%M") if nr else "—"
                lines.append(f"{state} {d['id']}. {d['name']} — {tr(lang, 'next')}: {when}, "
                             f"{tr(lang, 'sources_short')}: {len(d['sources'])}")
            await reply("\n".join(lines))
        elif cmd == "/now":
            target = pick(arg) if arg else digests[:1]
            if not target:
                return await reply(tr(lang, "not_found"))
            await reply(tr(lang, "building", name=target[0]["name"]))
            res = await app.engine.run_digest(target[0]["id"], trigger="command")
            if not res.get("delivered"):
                await reply(tr(lang, "not_sent", error=res.get("error")))
        elif cmd in ("/pause", "/resume"):
            target = pick(arg or "all")
            for d in target:
                app.db.update_digest(d["id"], {"enabled": cmd == "/resume"})
            names = ", ".join(d["name"] for d in target) or tr(lang, "nothing_word")
            await reply(tr(lang, "enabled" if cmd == "/resume" else "paused") + names)
        elif cmd == "/status":
            st, s = app.db.stats(), app.engine.status
            last = (datetime.fromtimestamp(s["last_poll"], zone(tz_name)).strftime("%H:%M")
                    if s["last_poll"] else tr(lang, "never"))
            await reply(tr(lang, "status", tracked=st["tracked"], m24=st["messages_24h"],
                           last=last, sent=st["sent_total"]))
        elif cmd == "/panel":
            await reply(tr(lang, "panel", url=app.panel_url()))
        # other "/…" messages are ignored — they may be your own notes

    return handle
