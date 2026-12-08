"""Global program settings (data/settings.json), edited from the web panel."""
import copy
import json
import os
import re
import threading
from pathlib import Path

DATA_DIR = Path(os.getenv("SIFT_DATA", Path.cwd() / "data"))

DEFAULTS = {
    "telegram": {
        "api_id": "",
        "api_hash": "",
        # where commands are accepted from: "me" = Saved Messages; "@username" = your main account
        "command_chat": "me",
        "commands_enabled": True,
    },
    "llm": {
        "provider": "none",   # none | anthropic | openai | openrouter | ollama | custom
        "api_key": "",
        "model": "",
        "base_url": "",
        "temperature": 0.3,
        "max_candidates": 60,
    },
    "speech": {                # voice messages and video notes → text
        "mode": "auto",       # auto: Telegram Premium if you have it, otherwise the service below
                              # telegram: only Telegram Premium | service: only the service | off
        "provider": "openai", # openai | custom (any OpenAI-compatible /audio/transcriptions)
        "api_key": "",
        "model": "",
        "base_url": "",
        "max_minutes": 5,     # longer recordings are skipped
        "max_per_digest": 20, # at most this many new transcriptions while building one digest
    },
    "collect": {
        "poll_minutes": 10,
        "retention_days": 14,
        "max_per_chat": 3000,
        "mark_as_read": False,
    },
    "general": {
        "language": "en",
        "timezone": "",             # empty = set from the browser on first visit
        "grace_minutes": 90,
    },
    "appearance": {
        "theme": "system",          # system | light | dark
        "accent": "#c98a12",
        "background": "",           # file name in data/, e.g. background.jpg
        "background_version": 0,
        "bg_dim": 0.45,             # 0…0.9 — darkens/lightens the picture for readability
        "bg_blur": 0,               # px
        "glass": 0.85,              # opacity of panels over the picture
        "font": "default",          # one of FONTS, or "custom"
        "font_custom": "",          # name of a font installed on this computer
        "font_size": 15,            # px, main text; everything else scales with it
    },
    "ui": {
        "security_notice_seen": False,
    },
    "updates": {
        "repo": "",                 # empty = UPDATE_REPO from sift/__init__.py
        "auto_check": True,
    },
    "web": {
        "host": "127.0.0.1",
        "port": 8765,
        "password": "",
        "open_browser": True,
    },
}

SPEECH_MODES = ("auto", "telegram", "service", "off")
SPEECH_PROVIDERS = {
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "gpt-transcribe", "needs_key": True},
    "custom": {"label": "Other OpenAI-compatible service", "base_url": "", "model": "whisper-1", "needs_key": False},
}

PROVIDERS = {
    "none": {"label": "No AI (pick by popularity)", "base_url": "", "model": "", "needs_key": False},
    "anthropic": {"label": "Anthropic Claude", "base_url": "https://api.anthropic.com",
                  "model": "claude-sonnet-5-5", "needs_key": True},
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "",
               "needs_key": True},
    "openrouter": {"label": "OpenRouter (hundreds of models)", "base_url": "https://openrouter.ai/api/v1",
                   "model": "", "needs_key": True},
    "ollama": {"label": "Ollama (local, free)", "base_url": "http://localhost:11434/v1",
               "model": "", "needs_key": False},
    "custom": {"label": "Other OpenAI-compatible API", "base_url": "", "model": "",
               "needs_key": False},
}
LOCAL_PROVIDERS = ("none", "ollama")


# numbers are kept inside these limits (min, max); anything else is clamped or refused
RANGES = {
    ("llm", "temperature"): (0.0, 2.0), ("llm", "max_candidates"): (5, 500),
    ("collect", "poll_minutes"): (1, 720),
    ("speech", "max_minutes"): (1, 30), ("speech", "max_per_digest"): (0, 200), ("collect", "retention_days"): (1, 3650),
    ("collect", "max_per_chat"): (10, 20000), ("general", "grace_minutes"): (0, 1440),
    ("appearance", "bg_dim"): (0.0, 0.95), ("appearance", "bg_blur"): (0, 40),
    ("appearance", "glass"): (0.3, 1.0), ("appearance", "font_size"): (12, 20), ("appearance", "background_version"): (0, 10 ** 12),
}
MAX_TEXT = 4096
FONTS = ("default", "system", "serif", "readable", "rounded", "mono", "custom")


def clean_patch(patch) -> dict:
    """Check a settings change from the panel: known sections and keys only, each value of the
    same type as its default and inside its range. Raises ValueError on a bad value."""
    if not isinstance(patch, dict):
        raise ValueError("settings")
    out = {}
    for sec, values in patch.items():
        if sec not in DEFAULTS:
            continue
        if not isinstance(values, dict):
            raise ValueError(sec)
        clean = {}
        for key, val in values.items():
            if key not in DEFAULTS[sec]:
                continue
            default = DEFAULTS[sec][key]
            if isinstance(default, bool):
                if not isinstance(val, bool):
                    raise ValueError(key)
            elif isinstance(default, (int, float)):
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    try:
                        val = float(str(val).strip())
                    except ValueError:
                        raise ValueError(key) from None
                if val != val or val in (float("inf"), float("-inf")):
                    raise ValueError(key)
                lo, hi = RANGES.get((sec, key), (None, None))
                if (sec, key) == ("web", "port"):
                    if not 1024 <= val <= 65535:
                        raise ValueError(key)
                elif lo is not None:
                    val = max(lo, min(hi, val))
                val = int(round(val)) if isinstance(default, int) else float(val)
            elif isinstance(default, str):
                if val is None:
                    val = ""
                if not isinstance(val, (str, int)) or len(str(val)) > MAX_TEXT:
                    raise ValueError(key)
                val = str(val).strip() if key not in ("password", "api_key", "api_hash") else str(val)
            if (sec, key) == ("appearance", "accent") and val and not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
                raise ValueError(key)
            if (sec, key) == ("appearance", "font") and val not in FONTS:
                raise ValueError(key)
            if (sec, key) == ("appearance", "font_custom") and not re.fullmatch(r"[\w .\-]{0,48}", val):
                raise ValueError(key)
            clean[key] = val
        out[sec] = clean
    return out


def sanitize(data: dict) -> dict:
    """Settings read from disk or the environment: any value of the wrong type or out of range
    (an old version, a hand edit) goes back to its default instead of stopping the program."""
    out = copy.deepcopy(data)
    for sec, values in DEFAULTS.items():
        if not isinstance(out.get(sec), dict):
            out[sec] = copy.deepcopy(values)
            continue
        for key, default in values.items():
            if key not in out[sec]:
                continue
            try:
                out[sec][key] = clean_patch({sec: {key: out[sec][key]}})[sec][key]
            except ValueError:
                out[sec][key] = copy.deepcopy(default)
    if out["llm"].get("provider") not in PROVIDERS:
        out["llm"]["provider"] = DEFAULTS["llm"]["provider"]
    if out["speech"].get("mode") not in SPEECH_MODES:
        out["speech"]["mode"] = "auto"
    if out["speech"].get("provider") not in SPEECH_PROVIDERS:
        out["speech"]["provider"] = "openai"
    return out


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif k in out:
            out[k] = v
    return out


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or DATA_DIR / "settings.json")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        if self.path.exists():
            try:
                self.data = _merge(DEFAULTS, json.loads(self.path.read_text("utf-8")))
            except (json.JSONDecodeError, OSError):
                pass
        # environment variables are handy on servers / Docker
        env = {"TG_API_ID": ("telegram", "api_id"), "TG_API_HASH": ("telegram", "api_hash"),
               "LLM_PROVIDER": ("llm", "provider"), "LLM_API_KEY": ("llm", "api_key"),
               "LLM_MODEL": ("llm", "model"), "WEB_PORT": ("web", "port"),
               "WEB_HOST": ("web", "host"), "WEB_PASSWORD": ("web", "password"),
               "TZ_NAME": ("general", "timezone"), "UI_LANGUAGE": ("general", "language")}
        for var, (sec, key) in env.items():
            if os.getenv(var):
                self.data[sec][key] = os.getenv(var)
        self.data = sanitize(self.data)
        self.save()

    def __getitem__(self, section: str) -> dict:
        return self.data[section]

    def update(self, patch: dict) -> None:
        with self._lock:
            self.data = _merge(self.data, patch)
            self.save()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # private from the start
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.data, ensure_ascii=False, indent=2))
        tmp.replace(self.path)
        try:
            os.chmod(self.path, 0o600)  # contains keys
        except OSError:
            pass

    def public(self) -> dict:
        """Without secrets — safe to send to the browser."""
        d = copy.deepcopy(self.data)
        d["llm"]["api_key_set"] = bool(d["llm"].pop("api_key"))
        d["speech"]["api_key_set"] = bool(d["speech"].pop("api_key"))
        d["telegram"]["api_hash_set"] = bool(d["telegram"].pop("api_hash"))
        d["web"]["password_set"] = bool(d["web"].pop("password"))
        return d
