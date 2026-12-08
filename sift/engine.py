"""Engine: collecting messages, building digests, schedule, delivery."""
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import json
import re

from . import llm, speech, topics
from .db import DB
from .ranking import score_messages
from .render import empty_text, meta_for, render, simple_digest, split_message
from .schedule import due_slots, interval_of, zone
from .settings import Settings

log = logging.getLogger("sift.engine")


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


class Engine:
    """tg: object with fetch(peer_id, since_dt, limit), send(dest, html, silent, pin), is_ready().
    See telegram.py; tests and --demo use demo.DemoTelegram."""

    def __init__(self, settings: Settings, db: DB, tg):
        self.settings = settings
        self.db = db
        self.tg = tg
        self.poll_lock = asyncio.Lock()
        self.send_lock = asyncio.Lock()
        self.status = {"last_poll": None, "last_poll_count": 0, "polling": False,
                       "last_error": None}
        self._wake = asyncio.Event()
        self.chat_delay = getattr(tg, "chat_delay", 0.8)  # pause between chats — be gentle with Telegram limits

    # ---------------------------------------------------------------- collecting
    def _max_period_hours(self) -> int:
        hours = [-(-self._window(d)[1] // 3600) + 1 for d in self.db.digests() if d["enabled"]]
        return max(hours or [24])

    async def poll(self, peers: list[int] | None = None, hours: int | None = None,
                   full: bool = False) -> int:
        if not self.tg.is_ready():
            return 0
        async with self.poll_lock:
            self.status["polling"] = True
            try:
                peers = peers if peers is not None else self.db.tracked_peers()
                now = datetime.now(timezone.utc)
                hours = hours or self._max_period_hours()
                window_start = now - timedelta(hours=hours)
                total = 0
                limit = int(self.settings["collect"]["max_per_chat"])
                for peer in peers:
                    first = not self.db.has_messages(peer)
                    # a regular poll refreshes the last day (new messages + views/reactions)
                    since = window_start if (full or first) else max(window_start,
                                                                     now - timedelta(hours=24))
                    try:
                        msgs = await self.tg.fetch(peer, since, limit)
                        self.db.upsert_messages(msgs)
                        total += len(msgs)
                    except Exception as e:  # one broken chat must not stop the others
                        log.warning("Chat %s: %s", peer, e)
                        self.status["last_error"] = f"Chat {peer}: {e}"
                    await asyncio.sleep(self.chat_delay)
                keep_h = max(int(self.settings["collect"]["retention_days"]) * 24, hours + 24)
                self.db.cleanup(int(time.time()) - keep_h * 3600)
                self.status.update(last_poll=int(time.time()), last_poll_count=total)
                return total
            finally:
                self.status["polling"] = False

    # ---------------------------------------------------------------- building
    def _window(self, d: dict, manual: bool = False) -> tuple[int, int]:
        """(since_ts, seconds) of messages to include.
        manual=True (preview / send now): at least one full step back, so a digest sent a
        minute ago by the schedule does not make the preview empty."""
        now = int(time.time())
        if d.get("schedule_mode", "interval") == "interval":
            step = now - interval_of(d) * 60
            since = d.get("last_sent_ts") or step  # everything since the previous digest
        else:
            step = now - int(d["period_hours"]) * 3600
            since = d["last_sent_ts"] if (d.get("period_mode") == "since_last" and d.get("last_sent_ts")) else step
        if manual:
            since = min(since, step)
        since = max(int(since), now - 31 * 86400)
        return since, max(60, now - since)

    @property
    def lang(self) -> str:
        return self.settings["general"].get("language") or "en"

    def tz_name(self) -> str:
        return self.settings["general"].get("timezone") or "UTC"

    async def build(self, d: dict, manual: bool = False) -> dict:
        """Build a digest without sending it."""
        since, seconds = self._window(d, manual)
        peers = [s["peer_id"] for s in d["sources"]]
        if not d.get("include_groups", True):
            peers = [s["peer_id"] for s in d["sources"] if s.get("kind") == "channel"]
        weights = {s["peer_id"]: float(s.get("weight", 1)) for s in d["sources"]}
        msgs = self.db.messages_for(peers, since)
        opts = self.db.chat_options(peers)
        voice = await self.transcribe(msgs, opts)
        msgs = [m for m in msgs if (m.get("text") or "").strip()]   # voice messages without text yet
        msgs, filtered = await self.apply_filters(msgs, opts)
        tz = zone(d.get("timezone") or self.tz_name())
        meta = meta_for(msgs, datetime.now(tz), seconds, self.lang)
        scored = score_messages(msgs, d, weights)
        llm_cfg = self.settings["llm"]
        result = {"meta": meta, "used_llm": False, "llm_error": None, "empty": not scored,
                  "voice": voice, "filtered": filtered}
        if not scored:
            result["html"] = empty_text(d, meta)
            result["parts"] = [result["html"]]
            return result
        top_n = int(d.get("top_n") or 10)
        n_cand = min(300, max(int(llm_cfg.get("max_candidates", 60)), top_n + top_n // 2))
        candidates = [m for _, m in scored[:n_cand]]
        data = None
        if llm_cfg.get("provider", "none") != "none":
            try:
                raw = await llm.complete(llm_cfg, llm.build_prompt(candidates, d, self.lang),
                                         max_tokens=min(8000, max(4000, 1000 + 90 * top_n)))
                data = llm.parse_json(raw)
                result["used_llm"] = True
            except Exception as e:
                log.warning("AI failed (%s) — building a simple digest", e)
                result["llm_error"] = str(e)
        if data is None:
            data = simple_digest(candidates, d, self.lang)
        more = int(d.get("total_n") or 0) - top_n
        if more > 0 and isinstance(data, dict):
            used = set()
            for g in data.get("groups") or []:
                for it in (g.get("items") or []) if isinstance(g, dict) else []:
                    used |= {n for n in (it.get("ids") or []) if isinstance(n, int)} if isinstance(it, dict) else set()
            used_keys = {(candidates[n - 1]["peer_id"], candidates[n - 1]["msg_id"]) for n in used if 1 <= n <= len(candidates)}
            data["more"] = [m for _, m in scored if (m["peer_id"], m["msg_id"]) not in used_keys][:more]
        try:
            result["html"] = render(data, candidates, d, meta)
        except Exception as e:  # never lose a digest because of an odd AI answer
            log.warning("Could not render the AI answer (%s) — building a simple digest", e)
            result["llm_error"] = result["llm_error"] or str(e)
            result["html"] = render(simple_digest(candidates, d, self.lang), candidates, d, meta)
        result["parts"] = split_message(result["html"])
        return result

    # ------------------------------------------------------------- voice messages and video notes
    def _premium(self) -> bool:
        me = getattr(self.tg, "me", None)
        return bool(getattr(me, "premium", False) if not isinstance(me, dict) else me.get("premium"))

    async def transcribe(self, msgs: list[dict], opts: dict) -> dict:
        """Turn the voice messages and video notes that could make it into a digest into text.
        Only chats where it is on; the most noticed first; each message once (saved)."""
        cfg = self.settings["speech"]
        todo = [m for m in msgs if m.get("kind") in ("voice", "round") and not m.get("transcribed")
                and opts.get(m["peer_id"], {}).get("voice")]
        stats = {"waiting": len(todo), "done": 0, "skipped_long": 0, "way": "none", "error": None, "error_params": {}}
        if not todo:
            return stats
        way = speech.plan(cfg, self._premium())
        stats["way"] = way
        if way == "none":
            return stats
        limit = int(cfg.get("max_minutes", 5)) * 60
        long = [m for m in todo if (m.get("duration") or 0) > limit]
        stats["skipped_long"] = len(long)
        stats["waiting"] -= len(long)
        todo = [m for m in todo if m not in long]
        todo.sort(key=lambda m: (m.get("views") or 0) + 20 * (m.get("reactions") or 0) + 5 * (m.get("replies") or 0),
                  reverse=True)
        failures = 0
        for m in todo[: int(cfg.get("max_per_digest", 20))]:
            try:
                if way == "telegram":
                    from .telegram import NeedPremium
                    try:
                        text = await self.tg.transcribe(m["peer_id"], m["msg_id"])
                    except NeedPremium:
                        if cfg.get("mode") == "auto" and speech.service_ready(cfg):
                            way = stats["way"] = "service"   # Premium ended: use the service for the rest
                        else:
                            stats["error"] = "Telegram Premium is needed to transcribe voice messages"
                            break
                if way == "service":
                    audio, name = await self.tg.download_audio(m["peer_id"], m["msg_id"])
                    text = await asyncio.to_thread(speech.transcribe_with_service, cfg, audio, name)
            except Exception as e:
                failures += 1
                stats["error"] = getattr(e, "template", None) or str(e)
                stats["error_params"] = {k: str(v) for k, v in (getattr(e, "params", None) or {}).items()}
                log.warning("Transcription failed (%s)", e)
                if failures >= 3:
                    break
                continue
            text = (text or "").strip() or "…"
            self.db.set_transcript(m["peer_id"], m["msg_id"], text)
            m["text"], m["transcribed"] = text, 1
            stats["done"] += 1
            stats["waiting"] -= 1
        return stats

    # ------------------------------------------------------------- topic filters
    async def apply_filters(self, msgs: list[dict], opts: dict) -> tuple[list[dict], int]:
        """Each chat's "only these topics" / "everything except these". With an AI: by meaning
        (answers are saved, so every message is asked about once). Without: by words."""
        flts = {p: o["filter"] for p, o in opts.items() if o["filter"].get("mode")}
        if not flts:
            return msgs, 0
        keep: dict[tuple[int, int], bool] = {}
        use_ai = self.settings["llm"].get("provider", "none") != "none"
        for peer, flt in flts.items():
            mine = [m for m in msgs if m["peer_id"] == peer]
            if not mine:
                continue
            decided = None
            if use_ai:
                try:
                    decided = await self._classify(mine, flt)
                except Exception as e:
                    log.warning("AI topic filter failed (%s) — filtering by words", e)
            for m in mine:
                k = (m["peer_id"], m["msg_id"])
                keep[k] = decided[k] if decided is not None and k in decided else topics.keep_by_words(m["text"], flt)
        out = [m for m in msgs if keep.get((m["peer_id"], m["msg_id"]), True)]
        return out, len(msgs) - len(out)

    async def _classify(self, msgs: list[dict], flt: dict) -> dict[tuple[int, int], bool]:
        fp = topics.fingerprint(flt)
        keys = [(m["peer_id"], m["msg_id"]) for m in msgs]
        decided = self.db.topic_cache(fp, keys)
        todo = [m for m in msgs if (m["peer_id"], m["msg_id"]) not in decided]
        names = "; ".join(topics.describe(t) for t in flt["topics"])
        for i in range(0, len(todo), 60):
            part = todo[i:i + 60]
            lines = "\n".join(f"[{n}] {_one_line(m['text'])[:400]}" for n, m in enumerate(part, 1))
            prompt = ("You sort Telegram messages by topic. Topics: " + names + ".\n"
                      "For every message decide whether it is mainly about at least one of these topics "
                      "(judge by meaning, in any language: brands, models and slang count). "
                      'Reply with JSON only: {"match": [numbers of the matching messages]}.\n\n' + lines)
            raw = await llm.complete(self.settings["llm"], prompt, max_tokens=800)
            m = re.search(r"\{.*\}", raw, re.S)
            try:
                data = json.loads(m.group(0)) if m else {}
            except ValueError:
                raise llm.LLMError("The model did not return JSON") from None
            hits = {n for n in data.get("match", []) if isinstance(n, int)} if isinstance(data, dict) else set()
            fresh = {}
            for n, msg in enumerate(part, 1):
                hit = n in hits
                fresh[(msg["peer_id"], msg["msg_id"])] = hit if flt["mode"] == "only" else not hit
            self.db.save_topic_cache(fp, fresh)
            decided.update(fresh)
        return decided

    async def run_digest(self, digest_id: int, trigger: str = "manual", slot: str | None = None,
                         send: bool = True) -> dict:
        d = self.db.digest(digest_id)
        if not d:
            raise KeyError(f"No digest {digest_id}")
        peers = [s["peer_id"] for s in d["sources"]]
        manual = trigger in ("manual", "preview", "command")
        _, seconds = self._window(d, manual)
        await self.poll(peers, hours=max(1, -(-seconds // 3600)), full=True)  # fresh data first
        result = await self.build(d, manual)
        if not send:
            return result
        where = d.get("deliver_to") or "telegram"
        to_panel = where in ("panel", "both")
        # a /now command typed in Telegram is answered in Telegram even for panel-only digests
        to_telegram = where in ("telegram", "both") or trigger == "command"
        channel = "both" if to_panel and to_telegram else "panel" if to_panel else "telegram"
        async with self.send_lock:
            delivered, error = False, None
            if result["empty"] and d.get("skip_if_empty") and trigger != "manual":
                error = "Skipped: nothing new"
            elif not to_telegram:
                delivered = True  # it lives in the panel's history
            else:
                try:
                    for i, part in enumerate(result["parts"]):
                        await self.tg.send(d["destination"], part, silent=d.get("silent", False),
                                           pin=d.get("pin", False) and i == 0)
                    delivered = True
                except Exception as e:
                    error = str(e)
                    log.error("Sending “%s”: %s", d["name"], e)
            now = int(time.time())
            if delivered:
                self.db.mark_sent(digest_id, slot, now)
            elif slot:
                self.db.mark_slot(digest_id, slot)
            self.db.add_history(digest_id=digest_id, name=d["name"], ts=now, html=result["html"],
                                messages=result["meta"]["total"],
                                sources=result["meta"]["sources"], trigger=trigger,
                                delivered=int(delivered), error=error or result.get("llm_error"),
                                channel=channel, read=0 if (to_panel and delivered) else 1)
        result.update(delivered=delivered, error=error, channel=channel)
        return result

    # ---------------------------------------------------------------- loops
    def wake(self):
        self._wake.set()

    async def collect_loop(self):
        while True:
            try:
                if self.tg.is_ready():
                    await self.poll()
            except Exception as e:
                log.exception("Collecting")
                self.status["last_error"] = str(e)
            try:
                minutes = max(1, int(self.settings["collect"]["poll_minutes"]))
            except (TypeError, ValueError):
                minutes = 10
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=minutes * 60)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()

    async def schedule_tick(self, now_utc: datetime | None = None):
        if not self.tg.is_ready():
            return
        now_utc = now_utc or datetime.now(timezone.utc)
        g = self.settings["general"]
        for d in self.db.digests():
            for slot in due_slots(d, now_utc, self.tz_name(), int(g["grace_minutes"])):
                self.db.mark_slot(d["id"], slot)  # mark first so it is never sent twice
                await self.run_digest(d["id"], trigger="schedule", slot=slot)
        for o in self.db.due_one_offs(int(now_utc.timestamp())):
            self.db.finish_one_off(o["id"])
            if self.db.digest(o["digest_id"]):
                await self.run_digest(o["digest_id"], trigger="date")

    async def schedule_loop(self):
        while True:
            try:
                await self.schedule_tick()
            except Exception as e:
                log.exception("Schedule")
                self.status["last_error"] = str(e)
            await asyncio.sleep(20)
