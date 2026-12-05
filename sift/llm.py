"""AI providers: Anthropic Claude and any OpenAI-compatible API (OpenAI, OpenRouter, Ollama…).
No SDKs — standard library only, to keep installation simple."""
import asyncio
import json
import re
import http.client
import ssl
import urllib.error
import urllib.parse
import urllib.request

from .i18n import AI_LANGUAGE
from .settings import PROVIDERS

DETAIL = {
    "brief": "Each item is one short sentence.",
    "normal": "Each item is 1–2 sentences; keep key facts, names and numbers.",
    "detailed": "Each item is 3–4 sentences: what happened, details, why it matters.",
}
GROUPING = {
    "topics": "Group the items by topic (2–6 topics) with short topic names.",
    "sources": "Group the items by source: the group name is the channel/chat title.",
    "flat": "Do not group: return a single group with an empty name.",
}
TONE = {
    "neutral": "Neutral, informative tone.",
    "friendly": "Friendly, lively tone, but no filler.",
    "business": "Dry business tone, like a report to a manager.",
}

PROMPT = """You are writing a digest for a busy person from the messages of their Telegram channels and chats.
Below are numbered candidate messages (sorted by popularity, but judge by meaning).

Rules:
1. Pick at most {top_n} of the most important and interesting events. Merge messages about the same thing into one item and list all their numbers.
2. Drop ads, giveaways, small talk, greetings, duplicates and service messages.
3. {grouping}
4. Each item has a short title (up to 8 words) and a summary. {detail}
5. {overview}
6. {tone}
7. Write everything (titles, summaries, group names, overview) in {language}, translating if needed.{keywords}{custom}

Reply with valid JSON ONLY, no explanations and no markdown, in this format:
{{"overview": "...", "groups": [{{"name": "...", "items": [{{"title": "...", "summary": "...", "ids": [1, 4]}}]}}]}}

Messages:
{messages}"""


def build_prompt(candidates: list[dict], d: dict, ui_lang: str = "en") -> str:
    lines = []
    for i, m in enumerate(candidates, 1):
        text = re.sub(r"\s+", " ", m["text"])[:900]
        stats = f"views {m.get('views') or 0}, reactions {m.get('reactions') or 0}, replies {m.get('replies') or 0}"
        author = f", {m['author']}" if m.get("author") else ""
        spoken = {"voice": "; transcribed voice message", "round": "; transcribed video message"}.get(m.get("kind"), "")
        lines.append(f"[{i}] ({m['source_title']}{author}; {stats}{spoken}) {text}")
    kw = f"\n8. Topics that matter most: {', '.join(d['keywords'])}." if d.get("keywords") else ""
    custom = f"\nExtra wishes from the user: {d['custom_prompt']}" if d.get("custom_prompt") else ""
    language = d.get("language") or AI_LANGUAGE.get(ui_lang, "English")
    return PROMPT.format(
        top_n=d["top_n"], grouping=GROUPING.get(d["grouping"], GROUPING["topics"]),
        detail=DETAIL.get(d["detail"], DETAIL["normal"]),
        overview=("The overview field: 1–2 sentences with the main point of the period."
                  if d.get("overview") else "Leave the overview field as an empty string."),
        tone=TONE.get(d.get("tone"), TONE["neutral"]), language=language,
        keywords=kw, custom=custom, messages="\n".join(lines))


class LLMError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the API key to another address — refuse instead."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener():
    return urllib.request.build_opener(_NoRedirect(),
                                       urllib.request.HTTPSHandler(context=ssl.create_default_context()))


def _local_host(host: str) -> bool:
    import ipaddress
    host = host.strip("[]").lower()
    if host == "localhost" or host.endswith((".local", ".lan", ".home.arpa")) or "." not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False


def _post(url: str, headers: dict, body: dict, timeout: int = 180) -> dict:
    if not url.lower().startswith(("https://", "http://")):
        raise LLMError("API address is not set")
    has_key = any(v for k, v in headers.items() if k.lower() in ("authorization", "x-api-key")
                  and v.strip() not in ("", "Bearer"))
    if has_key and url.lower().startswith("http://") and \
            not _local_host(urllib.parse.urlsplit(url).hostname or ""):
        raise LLMError("To send the API key, the address must start with https://")
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with _opener().open(req, timeout=timeout) as r:
            return json.loads(r.read(20 * 1024 * 1024).decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        raise LLMError(f"HTTP {e.code}: {detail}") from None
    except urllib.error.URLError as e:
        raise LLMError(f"No connection: {e.reason}") from None
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise LLMError(f"No connection: {e}") from None


def _complete_sync(cfg: dict, prompt: str, max_tokens: int = 4000) -> str:
    provider = cfg.get("provider", "none")
    if provider == "none":
        raise LLMError("No AI provider selected")
    preset = PROVIDERS.get(provider, PROVIDERS["custom"])
    base = (cfg.get("base_url") or preset["base_url"]).rstrip("/")
    model = cfg.get("model") or preset["model"]
    key = cfg.get("api_key", "")
    if not base:
        raise LLMError("API address is not set")
    if not model:
        raise LLMError("Model is not set")
    if preset["needs_key"] and not key:
        raise LLMError("API key is not set")
    temp = float(cfg.get("temperature", 0.3))

    if provider == "anthropic":
        data = _post(f"{base}/v1/messages",
                     {"x-api-key": key, "anthropic-version": "2023-06-01"},
                     {"model": model, "max_tokens": max_tokens, "temperature": temp,
                      "messages": [{"role": "user", "content": prompt}]})
        return "".join(b.get("text", "") for b in data.get("content", []))

    headers = {"Authorization": f"Bearer {key}"} if key else {}
    if provider == "openrouter":
        headers.update({"HTTP-Referer": "https://github.com/", "X-Title": "Sift"})
    data = _post(f"{base}/chat/completions", headers,
                 {"model": model, "max_tokens": max_tokens, "temperature": temp,
                  "messages": [{"role": "user", "content": prompt}]})
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError):
        raise LLMError(f"Unexpected API response: {str(data)[:300]}") from None


async def complete(cfg: dict, prompt: str, max_tokens: int = 4000) -> str:
    return await asyncio.to_thread(_complete_sync, cfg, prompt, max_tokens)


def parse_json(raw: str) -> dict:
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise LLMError("The model did not return JSON")
    try:
        data = json.loads(m.group(0))
    except ValueError:
        raise LLMError("The model did not return JSON") from None
    if not isinstance(data, dict):
        raise LLMError("The model did not return JSON")
    if "groups" not in data and "topics" in data:   # tolerate model creativity
        data["groups"] = data.pop("topics")
    if not isinstance(data.get("groups"), list):
        raise LLMError("No groups in the model response")
    return clean_result(data)


def _text(v, limit: int) -> str:
    return v.strip()[:limit] if isinstance(v, str) else (str(v)[:limit] if isinstance(v, (int, float)) else "")


def clean_result(data: dict) -> dict:
    """Keep only the expected shape with plain text and integer ids — whatever a model (or a
    prompt injection in a channel post) returns, the digest still renders."""
    groups = []
    for g in data.get("groups") or []:
        if not isinstance(g, dict):
            continue
        items = []
        for it in g.get("items") or []:
            if not isinstance(it, dict):
                continue
            ids = [n for n in (it.get("ids") or []) if isinstance(n, int) and not isinstance(n, bool)][:5] \
                if isinstance(it.get("ids"), list) else []
            item = {"title": _text(it.get("title"), 300), "summary": _text(it.get("summary"), 2000), "ids": ids}
            if item["title"] or item["summary"]:
                items.append(item)
        if items:
            groups.append({"name": _text(g.get("name"), 200), "items": items[:50]})
    return {"overview": _text(data.get("overview"), 2000), "groups": groups[:30]}


async def test_connection(cfg: dict) -> str:
    text = await complete(cfg, "Reply with one word: working", max_tokens=20)
    return text.strip()[:100] or "(empty)"
