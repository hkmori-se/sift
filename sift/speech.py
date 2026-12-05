"""Voice messages and video notes → text.

Two ways, chosen automatically ("auto") or by the user:
- Telegram's own transcription — unlimited with Telegram Premium. Without Premium Telegram
  allows only a couple per week, too few for digests.
- A speech service with an OpenAI-compatible /audio/transcriptions endpoint: OpenAI, or the
  user's own server (private, free). Voice messages are ogg, video notes mp4 — both accepted as is.
"""
import json
import logging
import secrets
import urllib.error
import urllib.parse
import urllib.request

from .llm import _local_host, _opener
from .settings import SPEECH_PROVIDERS

log = logging.getLogger("sift.speech")


class SpeechError(Exception):
    """message is an English template; params fill it in (the panel translates)."""

    def __init__(self, message: str, **params):
        super().__init__(message.format(**params) if params else message)
        self.template, self.params = message, params


def service_ready(cfg: dict) -> bool:
    p = SPEECH_PROVIDERS.get(cfg.get("provider"), {})
    url = cfg.get("base_url") or p.get("base_url")
    return bool(url) and (bool(cfg.get("api_key")) or not p.get("needs_key"))


def plan(cfg: dict, premium: bool) -> str:
    """Which way will be used now: "telegram", "service" or "none"."""
    mode = cfg.get("mode", "auto")
    if mode == "off":
        return "none"
    if mode == "telegram":
        return "telegram" if premium else "none"
    if mode == "service":
        return "service" if service_ready(cfg) else "none"
    if premium:
        return "telegram"
    return "service" if service_ready(cfg) else "none"


def transcribe_with_service(cfg: dict, audio: bytes, filename: str, timeout: int = 180) -> str:
    p = SPEECH_PROVIDERS.get(cfg.get("provider"), SPEECH_PROVIDERS["custom"])
    base = (cfg.get("base_url") or p["base_url"]).rstrip("/")
    model = cfg.get("model") or p["model"]
    key = cfg.get("api_key") or ""
    if not base.lower().startswith(("https://", "http://")):
        raise SpeechError("Speech service address is not set")
    if p.get("needs_key") and not key:
        raise SpeechError("Speech service key is not set")
    if key and base.lower().startswith("http://") and not _local_host(urllib.parse.urlsplit(base).hostname or ""):
        raise SpeechError("To send the API key, the address must start with https://")
    boundary = "----sift" + secrets.token_hex(12)
    ctype = "audio/ogg" if filename.endswith(".ogg") else "video/mp4"
    body = b"".join([
        f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{model}\r\n'.encode(),
        f'--{boundary}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\njson\r\n'.encode(),
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f'Content-Type: {ctype}\r\n\r\n'.encode(), audio, f"\r\n--{boundary}--\r\n".encode()])
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(f"{base}/audio/transcriptions", data=body, method="POST", headers=headers)
    try:
        with _opener().open(req, timeout=timeout) as r:
            data = json.loads(r.read(5 * 1024 * 1024).decode())
    except urllib.error.HTTPError as e:
        detail = e.read(2000).decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("error", {}).get("message", detail)
        except (ValueError, AttributeError):
            pass
        raise SpeechError("Speech service error {code}: {e}", code=e.code, e=str(detail)[:200]) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SpeechError("No connection to the speech service: {e}", e=str(getattr(e, "reason", e))) from None
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str):
        raise SpeechError("The speech service sent an unexpected answer")
    return text.strip()
