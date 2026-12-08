"""Локальная база SQLite: чаты, дайджесты (профили), собранные сообщения, история."""
import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
    peer_id INTEGER PRIMARY KEY,
    title TEXT, username TEXT, kind TEXT, members INTEGER, updated_ts INTEGER
);
CREATE TABLE IF NOT EXISTS digests(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    config TEXT NOT NULL,
    last_slots TEXT NOT NULL DEFAULT '[]',
    last_sent_ts INTEGER
);
CREATE TABLE IF NOT EXISTS digest_sources(
    digest_id INTEGER NOT NULL, peer_id INTEGER NOT NULL, weight REAL NOT NULL DEFAULT 1,
    PRIMARY KEY(digest_id, peer_id)
);
CREATE TABLE IF NOT EXISTS messages(
    peer_id INTEGER NOT NULL, msg_id INTEGER NOT NULL,
    author TEXT, text TEXT, ts INTEGER NOT NULL,
    views INTEGER DEFAULT 0, reactions INTEGER DEFAULT 0, replies INTEGER DEFAULT 0,
    forwards INTEGER DEFAULT 0, link TEXT, has_media INTEGER DEFAULT 0,
    PRIMARY KEY(peer_id, msg_id)
);
CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages(ts);
CREATE TABLE IF NOT EXISTS history(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_id INTEGER, name TEXT, ts INTEGER, html TEXT,
    messages INTEGER, sources INTEGER, trigger TEXT, delivered INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS one_off(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_id INTEGER NOT NULL, at_ts INTEGER NOT NULL, done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS topic_cache(
    peer_id INTEGER NOT NULL, msg_id INTEGER NOT NULL, fp TEXT NOT NULL, keep INTEGER NOT NULL,
    PRIMARY KEY(peer_id, msg_id, fp)
);
"""

# Все параметры одного дайджеста. Значения по умолчанию — разумная «вечерняя выжимка».
# Every option of one digest. Defaults = a sensible "evening summary".
DIGEST_DEFAULTS = {
    "name": "Digest",
    "enabled": True,
    "emoji": "📰",
    # --- schedule
    "schedule_mode": "interval",    # interval = every N minutes; times = exact clock times
    "interval_minutes": 1440,       # 30 min … 8 weeks
    "start": "",                    # first delivery, local "YYYY-MM-DDTHH:MM"
    "quiet_enabled": False,         # sub-daily intervals: pause at night
    "quiet_from": "23:00",
    "quiet_to": "08:00",
    "times": ["21:00"],
    "days": [0, 1, 2, 3, 4, 5, 6],
    "timezone": "",                 # empty = global setting
    "period_mode": "window",        # times mode: window = last N hours; since_last = since previous digest
    "period_hours": 24,
    "skip_if_empty": False,
    # --- delivery
    "deliver_to": "telegram",       # telegram | panel (only in the Sift panel) | both
    "destination": "me",            # me | @username | t.me/channel | numeric id
    "silent": False,
    "pin": False,
    # --- content
    "top_n": 10,                    # items with a summary
    "total_n": 0,                   # all items; those after top_n come as one line each (0 = only top_n)
    "min_length": 30,
    "keywords": [],
    "blacklist": [],
    "include_groups": True,
    "skip_ads": True,
    # --- AI and style
    "language": "",                 # empty = interface language
    "detail": "normal",             # brief | normal | detailed
    "grouping": "topics",           # topics | sources | flat
    "tone": "neutral",              # neutral | friendly | business
    "overview": True,
    "custom_prompt": "",
    # --- message format
    "show_links": True,
    "show_stats": False,
    "show_emoji": True,
    "show_header": True,
    "footer": "",
}


class DB:
    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(history)")}
        if "channel" not in cols:  # added in 1.0.1: digests shown only in the panel
            self.conn.execute("ALTER TABLE history ADD COLUMN channel TEXT DEFAULT 'telegram'")
        if "read" not in cols:
            self.conn.execute("ALTER TABLE history ADD COLUMN read INTEGER DEFAULT 1")
        # 1.2.0: topic filter and voice transcription per chat; kind of message (text/voice/round)
        chat_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(chats)")}
        if "filter" not in chat_cols:
            self.conn.execute("ALTER TABLE chats ADD COLUMN filter TEXT DEFAULT ''")
        if "voice" not in chat_cols:
            self.conn.execute("ALTER TABLE chats ADD COLUMN voice INTEGER DEFAULT 0")
        msg_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(messages)")}
        for col, ddl in (("kind", "TEXT DEFAULT 'text'"), ("duration", "INTEGER DEFAULT 0"),
                         ("transcribed", "INTEGER DEFAULT 0")):
            if col not in msg_cols:
                self.conn.execute(f"ALTER TABLE messages ADD COLUMN {col} {ddl}")
        self.conn.commit()
        self.lock = threading.RLock()

    def _exec(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    def _all(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def _one(self, sql, params=()):
        with self.lock:
            r = self.conn.execute(sql, params).fetchone()
            return dict(r) if r else None

    # ------------------------------------------------------------- meta
    def meta_get(self, key, default=None):
        r = self._one("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def meta_set(self, key, value):
        self._exec("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET "
                   "value=excluded.value", (key, json.dumps(value, ensure_ascii=False)))

    # ------------------------------------------------------------- чаты
    def save_chats(self, chats: list[dict]) -> None:
        now = int(time.time())
        with self.lock:
            self.conn.executemany(
                "INSERT INTO chats(peer_id,title,username,kind,members,updated_ts) "
                "VALUES(:peer_id,:title,:username,:kind,:members,:ts) "
                "ON CONFLICT(peer_id) DO UPDATE SET title=excluded.title, "
                "username=excluded.username, kind=excluded.kind, members=excluded.members, "
                "updated_ts=excluded.updated_ts",
                [dict(c, ts=now, members=c.get("members")) for c in chats])
            self.conn.commit()

    def chats(self) -> list[dict]:
        rows = self._all("""
            SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.peer_id=c.peer_id) AS stored,
                   (SELECT MAX(ts) FROM messages m WHERE m.peer_id=c.peer_id) AS last_ts
            FROM chats c ORDER BY c.title COLLATE NOCASE""")
        used = {}
        for r in self._all("SELECT peer_id, digest_id FROM digest_sources"):
            used.setdefault(r["peer_id"], []).append(r["digest_id"])
        opts = self.chat_options()
        for r in rows:
            r["digests"] = used.get(r["peer_id"], [])
            o = opts.get(r["peer_id"], {"filter": {"mode": "", "topics": []}, "voice": False})
            r["filter"], r["voice"] = o["filter"], o["voice"]
        voices = {r["peer_id"]: r["n"] for r in self._all(
            "SELECT peer_id, COUNT(*) AS n FROM messages WHERE kind IN ('voice','round') GROUP BY peer_id")}
        for r in rows:
            r["voices"] = voices.get(r["peer_id"], 0)
        return rows

    def chat(self, peer_id: int):
        return self._one("SELECT * FROM chats WHERE peer_id=?", (peer_id,))

    # ------------------------------------------------------------- дайджесты
    @staticmethod
    def _norm_config(cfg: dict) -> dict:
        out = dict(DIGEST_DEFAULTS)
        out.update({k: v for k, v in (cfg or {}).items() if k in DIGEST_DEFAULTS})
        return out

    def _row_to_digest(self, row) -> dict:
        d = self._norm_config(json.loads(row["config"]))
        d["id"] = row["id"]
        d["last_sent_ts"] = row["last_sent_ts"]
        d["last_slots"] = json.loads(row["last_slots"])
        d["sources"] = self._all(
            "SELECT ds.peer_id, ds.weight, c.title, c.kind, c.username FROM digest_sources ds "
            "LEFT JOIN chats c ON c.peer_id=ds.peer_id WHERE ds.digest_id=? "
            "ORDER BY c.title COLLATE NOCASE", (row["id"],))
        return d

    def digests(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM digests ORDER BY id").fetchall()
        return [self._row_to_digest(r) for r in rows]

    def digest(self, digest_id: int):
        with self.lock:
            row = self.conn.execute("SELECT * FROM digests WHERE id=?", (digest_id,)).fetchone()
        return self._row_to_digest(row) if row else None

    def create_digest(self, cfg: dict | None = None) -> int:
        cfg = self._norm_config(cfg)
        cur = self._exec("INSERT INTO digests(config) VALUES(?)",
                         (json.dumps(cfg, ensure_ascii=False),))
        return cur.lastrowid

    def update_digest(self, digest_id: int, patch: dict) -> None:
        d = self.digest(digest_id)
        if not d:
            raise KeyError(digest_id)
        cfg = self._norm_config({**{k: d[k] for k in DIGEST_DEFAULTS}, **patch})
        self._exec("UPDATE digests SET config=? WHERE id=?",
                   (json.dumps(cfg, ensure_ascii=False), digest_id))
        if "sources" in patch:
            self.set_sources(digest_id, patch["sources"])

    def duplicate_digest(self, digest_id: int) -> int:
        d = self.digest(digest_id)
        cfg = {k: d[k] for k in DIGEST_DEFAULTS}
        cfg["name"] = d["name"] + " (2)"
        new_id = self.create_digest(cfg)
        self.set_sources(new_id, d["sources"])
        return new_id

    def delete_digest(self, digest_id: int) -> None:
        with self.lock:
            for t in ("digest_sources", "one_off"):
                self.conn.execute(f"DELETE FROM {t} WHERE digest_id=?", (digest_id,))
            self.conn.execute("DELETE FROM digests WHERE id=?", (digest_id,))
            self.conn.commit()

    def set_sources(self, digest_id: int, sources: list[dict]) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM digest_sources WHERE digest_id=?", (digest_id,))
            self.conn.executemany(
                "INSERT OR REPLACE INTO digest_sources(digest_id, peer_id, weight) VALUES(?,?,?)",
                [(digest_id, int(s["peer_id"]), float(s.get("weight", 1))) for s in sources])
            self.conn.commit()

    def mark_sent(self, digest_id: int, slot: str | None, ts: int) -> None:
        d = self.digest(digest_id)
        slots = d["last_slots"]
        if slot:
            slots = (slots + [slot])[-30:]
        self._exec("UPDATE digests SET last_slots=?, last_sent_ts=? WHERE id=?",
                   (json.dumps(slots), ts, digest_id))

    def mark_slot(self, digest_id: int, slot: str) -> None:
        d = self.digest(digest_id)
        self._exec("UPDATE digests SET last_slots=? WHERE id=?",
                   (json.dumps((d["last_slots"] + [slot])[-30:]), digest_id))

    def tracked_peers(self) -> list[int]:
        return [r["peer_id"] for r in self._all(
            "SELECT DISTINCT ds.peer_id FROM digest_sources ds JOIN digests d ON d.id=ds.digest_id "
            "WHERE json_extract(d.config, '$.enabled')=1")]

    # ------------------------------------------------------------- сообщения
    def upsert_messages(self, msgs: list[dict]) -> None:
        if not msgs:
            return
        with self.lock:
            self.conn.executemany(
                """INSERT INTO messages(peer_id,msg_id,author,text,ts,views,reactions,replies,
                                        forwards,link,has_media,kind,duration)
                   VALUES(:peer_id,:msg_id,:author,:text,:ts,:views,:reactions,:replies,
                          :forwards,:link,:has_media,:kind,:duration)
                   ON CONFLICT(peer_id,msg_id) DO UPDATE SET
                     text=CASE WHEN messages.transcribed=1 THEN messages.text ELSE excluded.text END,
                     views=excluded.views, reactions=excluded.reactions,
                     replies=excluded.replies, forwards=excluded.forwards""",
                [dict({"has_media": 0, "author": "", "kind": "text", "duration": 0}, **m) for m in msgs])
            self.conn.commit()

    # ------------------------------------------------------------- filters and voice per chat
    def chat_options(self, peer_ids: list[int] | None = None) -> dict[int, dict]:
        """peer_id → {"filter": {"mode", "topics"}, "voice": bool}."""
        from .topics import clean_filter
        rows = self._all("SELECT peer_id, filter, voice FROM chats")
        out = {}
        for r in rows:
            if peer_ids is not None and r["peer_id"] not in peer_ids:
                continue
            try:
                flt = clean_filter(json.loads(r["filter"] or "{}"))
            except ValueError:
                flt = clean_filter({})
            out[r["peer_id"]] = {"filter": flt, "voice": bool(r["voice"])}
        return out

    def set_chat_options(self, peer_id: int, flt: dict | None = None, voice: bool | None = None) -> bool:
        if not self._one("SELECT 1 AS x FROM chats WHERE peer_id=?", (peer_id,)):
            return False
        if flt is not None:
            self._exec("UPDATE chats SET filter=? WHERE peer_id=?", (json.dumps(flt, ensure_ascii=False), peer_id))
        if voice is not None:
            self._exec("UPDATE chats SET voice=? WHERE peer_id=?", (int(bool(voice)), peer_id))
        return True

    def topic_cache(self, fp: str, keys: list[tuple[int, int]]) -> dict[tuple[int, int], bool]:
        out = {}
        for i in range(0, len(keys), 400):
            part = keys[i:i + 400]
            q = " OR ".join("(peer_id=? AND msg_id=?)" for _ in part)
            for r in self._all(f"SELECT peer_id, msg_id, keep FROM topic_cache WHERE fp=? AND ({q})",
                               (fp, *[x for k in part for x in k])):
                out[(r["peer_id"], r["msg_id"])] = bool(r["keep"])
        return out

    def save_topic_cache(self, fp: str, decisions: dict[tuple[int, int], bool]) -> None:
        with self.lock:
            self.conn.executemany("INSERT OR REPLACE INTO topic_cache(peer_id,msg_id,fp,keep) VALUES(?,?,?,?)",
                                  [(p, m, fp, int(k)) for (p, m), k in decisions.items()])
            self.conn.commit()

    def set_transcript(self, peer_id: int, msg_id: int, text: str) -> None:
        self._exec("UPDATE messages SET text=?, transcribed=1 WHERE peer_id=? AND msg_id=?", (text, peer_id, msg_id))

    def has_messages(self, peer_id: int) -> bool:
        return self._one("SELECT 1 AS x FROM messages WHERE peer_id=? LIMIT 1", (peer_id,)) is not None

    def messages_for(self, peer_ids: list[int], since_ts: int, until_ts: int | None = None):
        if not peer_ids:
            return []
        until_ts = until_ts or int(time.time()) + 60
        q = ",".join("?" * len(peer_ids))
        return self._all(
            f"""SELECT m.*, COALESCE(c.title, CAST(m.peer_id AS TEXT)) AS source_title,
                       c.kind AS source_kind
                FROM messages m LEFT JOIN chats c ON c.peer_id=m.peer_id
                WHERE m.peer_id IN ({q}) AND m.ts>=? AND m.ts<=? ORDER BY m.ts""",
            (*peer_ids, since_ts, until_ts))

    def cleanup(self, older_than_ts: int) -> int:
        self._exec("DELETE FROM topic_cache WHERE NOT EXISTS (SELECT 1 FROM messages m WHERE "
                   "m.peer_id=topic_cache.peer_id AND m.msg_id=topic_cache.msg_id AND m.ts>=?)", (older_than_ts,))
        return self._exec("DELETE FROM messages WHERE ts<?", (older_than_ts,)).rowcount

    def clear_messages(self) -> int:
        self._exec("DELETE FROM topic_cache")
        return self._exec("DELETE FROM messages").rowcount

    def message_info(self) -> dict:
        r = self._one("SELECT COUNT(*) AS n, MIN(ts) AS oldest, COUNT(DISTINCT peer_id) AS chats "
                      "FROM messages")
        return {"count": r["n"], "oldest_ts": r["oldest"], "chats": r["chats"]}

    def stats(self) -> dict:
        day = int(time.time()) - 86400
        return {
            "messages_total": self._one("SELECT COUNT(*) AS n FROM messages")["n"],
            "messages_24h": self._one("SELECT COUNT(*) AS n FROM messages WHERE ts>=?", (day,))["n"],
            "chats": self._one("SELECT COUNT(*) AS n FROM chats")["n"],
            "tracked": len(self.tracked_peers()),
            "digests": self._one("SELECT COUNT(*) AS n FROM digests")["n"],
            "sent_total": self._one("SELECT COUNT(*) AS n FROM history WHERE delivered=1")["n"],
            "unread": self.unread_count(),
        }

    def unread_count(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM history WHERE read=0")["n"]

    def mark_read(self, history_id: int | None = None) -> None:
        if history_id:
            self._exec("UPDATE history SET read=1 WHERE id=?", (history_id,))
        else:
            self._exec("UPDATE history SET read=1 WHERE read=0")

    # ------------------------------------------------------------- история
    def add_history(self, **kw) -> int:
        cols = ",".join(kw)
        return self._exec(f"INSERT INTO history({cols}) VALUES({','.join('?' * len(kw))})",
                          tuple(kw.values())).lastrowid

    def history(self, digest_id: int | None = None, limit: int = 50) -> list[dict]:
        if digest_id:
            return self._all("SELECT * FROM history WHERE digest_id=? ORDER BY ts DESC, id DESC LIMIT ?",
                             (digest_id, limit))
        return self._all("SELECT * FROM history ORDER BY ts DESC, id DESC LIMIT ?", (limit,))

    def delete_history(self, history_id: int | None = None) -> None:
        if history_id:
            self._exec("DELETE FROM history WHERE id=?", (history_id,))
        else:
            self._exec("DELETE FROM history")

    # ------------------------------------------------------------- разовые даты
    def add_one_off(self, digest_id: int, at_ts: int) -> int:
        return self._exec("INSERT INTO one_off(digest_id, at_ts) VALUES(?,?)",
                          (digest_id, at_ts)).lastrowid

    def one_offs(self, digest_id: int | None = None) -> list[dict]:
        if digest_id:
            return self._all("SELECT * FROM one_off WHERE done=0 AND digest_id=? ORDER BY at_ts",
                             (digest_id,))
        return self._all("SELECT * FROM one_off WHERE done=0 ORDER BY at_ts")

    def due_one_offs(self, now_ts: int) -> list[dict]:
        return self._all("SELECT * FROM one_off WHERE done=0 AND at_ts<=?", (now_ts,))

    def finish_one_off(self, one_off_id: int) -> None:
        self._exec("UPDATE one_off SET done=1 WHERE id=?", (one_off_id,))

    def delete_one_off(self, one_off_id: int) -> None:
        self._exec("DELETE FROM one_off WHERE id=?", (one_off_id,))
