"""Every UI string and every server error must have a translation in each locale file."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "sift"
STATIC = ROOT / "web" / "static"
STR = r'"((?:[^"\\]|\\.)*)"'


def ui_strings() -> set[str]:
    js = (STATIC / "app.js").read_text("utf-8")
    keys = {json.loads(f'"{m}"') for m in re.findall(r"\bt\(\s*" + STR, js)}
    # server-side templates are translated in the browser too
    for f, pattern in ((ROOT / "web" / "server.py", r"HTTPError\(\d+,\s*" + STR),
                       (ROOT / "telegram.py", r"TelegramError\(\s*" + STR),
                       (ROOT / "telegram.py", r"error=" + STR),
                       (ROOT / "llm.py", r'LLMError\(\s*' + STR),
                       (ROOT / "speech.py", r'SpeechError\(\s*' + STR),
                       (ROOT / "engine.py", r'stats\["error"\] = ' + STR),
                       (ROOT / "updater.py", r'UpdateError\(\s*' + STR),
                       (ROOT / "updater.py", r'return "off",\s*' + STR),
                       (ROOT / "updater.py", r'error=' + STR)):
        keys |= {json.loads(f'"{m}"') for m in re.findall(pattern, f.read_text("utf-8"))}
    for f in ("settings.py", "topics.py"):
        keys |= {json.loads(f'"{m}"') for m in re.findall(r'"label":\s*' + STR, (ROOT / f).read_text("utf-8"))}
    return {k for k in keys if "{e}" != k and not k.startswith("{")} - {"Anthropic Claude", "OpenAI"}


def locale_keys(name: str) -> set[str]:
    src = (STATIC / "i18n" / name).read_text("utf-8")
    body = src.split("strings:", 1)[1].split("help:", 1)[0]
    return {json.loads(f'"{m}"') for m in re.findall(STR + r"\s*:", body)}


def test_every_language_covers_everything():
    from sift.i18n import LANGUAGES
    need = ui_strings()
    for lang in LANGUAGES:
        if lang == "en":
            continue
        missing = sorted(need - locale_keys(f"{lang}.js"))
        assert not missing, f"Add to i18n/{lang}.js:\n" + "\n".join(missing)


def test_placeholders_kept():
    from sift.i18n import LANGUAGES
    for lang in LANGUAGES:
        if lang == "en":
            continue
        src = (STATIC / "i18n" / f"{lang}.js").read_text("utf-8")
        body = src.split("strings:", 1)[1].split("help:", 1)[0]
        for k, v in re.findall(STR + r"\s*:\s*" + STR, body):
            k, v = json.loads(f'"{k}"'), json.loads(f'"{v}"')
            assert sorted(re.findall(r"\{\w+\}", k)) == sorted(re.findall(r"\{\w+\}", v)), (lang, k)


def test_index_loads_every_language():
    from sift.i18n import LANGUAGES
    html = (STATIC / "index.html").read_text("utf-8")
    for lang in LANGUAGES:
        assert f'/i18n/{lang}.js' in html


def test_server_languages_match_locales():
    from sift.i18n import LANGUAGES, TEXTS
    for lang in LANGUAGES:
        assert (STATIC / "i18n" / f"{lang}.js").exists()
        assert set(TEXTS[lang]) == set(TEXTS["en"])
