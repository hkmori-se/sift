"""Formats a digest as Telegram HTML (b, i, a)."""
import html
import re
from collections import OrderedDict
from datetime import datetime

from .i18n import period_phrase, tr

E = html.escape


def simple_digest(candidates: list[dict], d: dict, lang: str = "en") -> dict:
    """Without AI: the most noticeable messages, first sentence becomes the title."""
    groups: "OrderedDict[str, list]" = OrderedDict()
    limit = {"brief": 0, "normal": 220, "detailed": 500}.get(d.get("detail"), 220)
    for i, m in enumerate(candidates[: d["top_n"]], 1):
        text = re.sub(r"\s+", " ", m["text"]).strip()
        first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
        title = first if len(first) <= 90 else first[:87].rstrip() + "…"
        rest = text[len(first):].strip()
        summary = "" if limit == 0 else ((rest[:limit].rstrip() + "…") if len(rest) > limit else rest)
        name = m["source_title"] if d.get("grouping") == "sources" else ""
        groups.setdefault(name, []).append({"title": title, "summary": summary, "ids": [i]})
    if d.get("grouping") == "topics" and "" in groups:
        groups[tr(lang, "most")] = groups.pop("")
    return {"overview": "", "groups": [{"name": k, "items": v} for k, v in groups.items()]}


def render(data: dict, candidates: list[dict], d: dict, meta: dict) -> str:
    emo = d.get("show_emoji", True)
    lang = meta.get("lang", "en")
    out = []
    if d.get("show_header", True):
        icon = E(str(d.get("emoji") or "📰")[:8]) + " " if emo else ""
        out.append(f"{icon}<b>{E(d['name'])}</b>")
        out.append(f"<i>{E(meta['when'])} · {E(meta['period'])} · "
                   f"{tr(lang, 'sources', n=meta['sources'])} · "
                   f"{tr(lang, 'messages', n=meta['total'])}</i>")
        out.append("")
    if d.get("overview") and data.get("overview"):
        out += [f"{'⚡ ' if emo else ''}{E(data['overview'])}", ""]
    for g in data.get("groups", []):
        items = [it for it in g.get("items") or [] if it.get("title") or it.get("summary")]
        if not items:
            continue
        if g.get("name"):
            out.append(f"<b>{'🔹 ' if emo else ''}{E(g['name'])}</b>")
        for it in items:
            ids = [n for n in (it.get("ids") or []) if isinstance(n, int) and 1 <= n <= len(candidates)]
            voice = bool(ids) and all(candidates[n - 1].get("kind") in ("voice", "round") for n in ids)
            mark = ("🎤 " if candidates[ids[0] - 1].get("kind") == "voice" else "📹 ") if voice and emo else ""
            line = f"{'•' if emo else '—'} {mark}<b>{E(it.get('title', ''))}</b>"
            if it.get("summary"):
                line += f" — {E(it['summary'])}"
            refs = []
            for n in (it.get("ids") or [])[:3]:
                if isinstance(n, int) and 1 <= n <= len(candidates):
                    m = candidates[n - 1]
                    label = E((m["source_title"] or "")[:28])
                    if d.get("show_stats") and m.get("views"):
                        label += f" 👁{_short(m['views'])}"
                    if d.get("show_links", True) and m.get("link"):
                        refs.append(f'<a href="{E(m["link"])}">{label}</a>')
                    elif d.get("grouping") != "sources":
                        refs.append(label)
            if refs:
                line += " (" + ", ".join(refs) + ")"
            out.append(line)
        out.append("")
    if d.get("footer"):
        out.append(f"<i>{E(d['footer'])}</i>")
    return "\n".join(out).strip()


def _short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.1f}K"
    return str(n)


def empty_text(d: dict, meta: dict) -> str:
    icon = E(str(d.get("emoji") or "📰")[:8]) + " " if d.get("show_emoji", True) else ""
    nothing = tr(meta.get("lang", "en"), "nothing", period=meta["period"])
    return f"{icon}<b>{E(d['name'])}</b>\n{E(nothing[0].upper() + nothing[1:])}"


def split_message(text: str, limit: int = 4000) -> list[str]:
    """Telegram allows 4096 characters per message — split by lines."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            parts.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit and cur:
            parts.append(cur.rstrip())
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur.rstrip())
    return parts


def meta_for(msgs: list[dict], now: datetime, seconds: int, lang: str) -> dict:
    return {"period": period_phrase(seconds, lang), "when": now.strftime("%d.%m.%Y %H:%M"),
            "sources": len({m["peer_id"] for m in msgs}), "total": len(msgs), "lang": lang}
