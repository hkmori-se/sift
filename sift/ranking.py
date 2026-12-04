"""Оценка «интересности» сообщений без нейросети."""
import math
import re
import statistics
from collections import defaultdict

AD_MARKERS = (
    "#реклама", "#промо", "реклама.", "erid", "розыгрыш", "giveaway", "промокод", "#ad ",
    "подписывайтесь на", "переходи по ссылке", "скидка до", "#партнер", "партнёрский пост",
)


def normalize(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()[:140]


def is_ad(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in AD_MARKERS)


def score_messages(msgs: list[dict], digest: dict, weights: dict[int, float]) -> list[tuple[float, dict]]:
    """Популярность считается относительно своего же чата — маленькие каналы не теряются.
    weights: peer_id -> множитель приоритета источника (0.5 … 3)."""
    keywords = [k.lower() for k in digest.get("keywords", []) if k]
    blacklist = [k.lower() for k in digest.get("blacklist", []) if k]
    min_len = int(digest.get("min_length", 30))
    skip_ads = digest.get("skip_ads", True)

    by_source = defaultdict(list)
    for m in msgs:
        text = (m.get("text") or "").strip()
        if len(text) < min_len:
            continue
        low = text.lower()
        if blacklist and any(b in low for b in blacklist):
            continue
        if skip_ads and is_ad(text):
            continue
        by_source[m["peer_id"]].append(m)

    seen, scored = set(), []
    for peer_id, group in by_source.items():
        med = {f: (statistics.median([m.get(f) or 0 for m in group]) or 1)
               for f in ("views", "reactions", "replies", "forwards")}
        weight = weights.get(peer_id, 1.0)
        for m in group:
            key = normalize(m["text"])
            if key in seen:
                continue
            seen.add(key)
            s = (1.0 * math.log1p((m.get("views") or 0) / med["views"])
                 + 1.5 * math.log1p((m.get("reactions") or 0) / med["reactions"])
                 + 1.5 * math.log1p((m.get("replies") or 0) / med["replies"])
                 + 1.2 * math.log1p((m.get("forwards") or 0) / med["forwards"])
                 + 0.6 * min(len(m["text"]), 1200) / 1200)
            low = m["text"].lower()
            s += 2.0 * sum(1 for k in keywords if k in low)
            scored.append((s * weight, m))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored
