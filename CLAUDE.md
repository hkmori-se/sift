# Sift — notes for Claude Code

Sift reads the user's Telegram channels and groups **as their own account** (Telethon / MTProto, like a regular client, not a bot) and sends condensed digests on a schedule. Everything is configured in a local web panel at http://localhost:8765. Reply to the user in their language.

## If the user asks to install or run it

Follow `.claude/commands/install.md` (also available as `/install`). In short:

1. Detect the OS.
2. Run the installer: `./install.sh` (macOS/Linux) or `powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1` (Windows). It finds Python 3.10+, creates `.venv` and installs dependencies.
3. If Python is missing, offer the install command (macOS `brew install python`, Debian/Ubuntu `sudo apt install python3 python3-venv`, Fedora `sudo dnf install python3`, Arch `sudo pacman -S python`, Windows `winget install -e --id Python.Python.3.12`). Run `sudo` or system package installs only after the user agrees.
4. The installer creates a "Sift" shortcut (desktop + apps menu) that starts Sift in the background and opens the panel. To start it yourself, run the launcher: `.venv/bin/python -I sift/launch.py` (Windows: `.venv\Scripts\pythonw.exe -I sift\launch.py`) — it returns immediately. `./start.sh --demo` shows the panel without Telegram (blocking; run it in the background).
5. Tell the user to open http://localhost:8765 → the account card in the bottom-left corner, and sign in there.
   **Never ask the user to paste a Telegram login code, the 2FA password, the API hash or AI keys into the chat** — they type them into the panel themselves.
6. Optionally enable autostart: `./install.sh --autostart` / `install.ps1 -Autostart`.

## Layout

```
sift/
  __main__.py   CLI, logging to data/sift.log, --demo
  app.py        wiring: Settings + DB + Telegram + Engine + WebServer; file permissions; network safety
  settings.py   data/settings.json (keys, AI, collecting, panel, language, appearance); provider presets
  db.py         SQLite: chats, digests (JSON config, DIGEST_DEFAULTS), digest_sources (weights), messages, history, one_off
  telegram.py   Telethon: sign-in with code/2FA from the panel, chats, collecting, sending, avatar, commands
  engine.py     polling, building, schedule loop (every 20 s), delivery, history
  schedule.py   "interval" mode (every N minutes from a start, weekdays, quiet hours) and "times" mode; upcoming()
  ranking.py    popularity relative to each chat, ads, blacklist, weights
  llm.py        Anthropic + OpenAI-compatible APIs over urllib (no SDK), English prompt, output language
  render.py     Telegram HTML, split into 4000-char parts
  launch.py     what the shortcut runs: start in the background if needed, open the panel (stdlib only, run with -I)
  updater.py    in-app updates from GitHub Releases (git pull or ZIP; data/ is never touched; self-restart)
  i18n.py       server-side texts (digest labels, Telegram commands)
  commands.py   /list /now /pause /resume /status /panel
  demo.py       made-up chats for --demo and tests
  web/server.py asyncio HTTP server + JSON API; errors are English templates + params
  web/static/   SPA without a build step: app.js, app.css, i18n/en.js, i18n/ru.js
```

## Project rules

- Runtime dependencies: only `telethon` (+ `tzdata` on Windows). Do not add packages without a strong reason — easy installation matters more.
- UI strings are written in English inside `t("…")` in app.js; translations live in `web/static/i18n/<lang>.js` (27 languages: en ru uk de pl fr es it pt nl tr cs id ja zh ko hi sv da nb fi ro hu el bg sk hr). When you add a string, add it to **every** locale file (`tests/test_i18n.py` checks coverage and `{placeholders}`). Each locale also has `amount/every/unitName` for intervals and a `fix()` for singular forms. Server errors are English templates with `{params}` and are translated in the browser; digest labels and Telegram command replies are in `sift/i18n.py`.
- New language: copy `i18n/ru.js`, translate `strings` and `help`, add the `<script>` to index.html and the language to `LANGUAGES`/`TEXTS` in `sift/i18n.py`.
- New digest option: add it to `DIGEST_DEFAULTS` (db.py), validate it in `_validate` (web/server.py), use it (ranking/llm/render/schedule) and expose it in the editor (app.js).
- Panel security: the API requires the `X-Sift: 1` header (cross-site protection) and checks the Host header (DNS rebinding). Secrets (`api_key`, `api_hash`, `password`) are never sent to the browser — see `Settings.public()`. The panel refuses network access without a password (checked at start and on every settings change, against the address actually bound).
- Panel auth: every `/api/*` and `/media/*` request needs a panel session in the `X-Sift-Session` header (signed `expiry.random.hmac`, kept in the browser's localStorage — never a cookie, because cookies on 127.0.0.1 are sent to every port) or the `X-Sift-Key` header (the access key from `data/panel.key`, used by the launcher). Open routes: `/api/login` (password → session; per-address backoff, answers 429 at once), `/api/session` (one-time code → session) and `/api/hello?n=` (HMAC(key, nonce), so the launcher can verify the server before sending it anything). The launcher gets a one-time code from `/api/onetime` and opens the private file `data/open.html`, which redirects to `/#code=…` — no secret ever appears in a command line. Media is fetched with the header and shown as blob URLs. Changing the password or "sign out everywhere" rotates `web_secret`. Responses carry a strict CSP: no inline scripts or `onclick=` attributes in the UI.
- Settings and digest fields are type-checked on the server (`settings.clean_patch`, `WebServer._validate`); add ranges for new numeric settings to `settings.RANGES`.
- `data/` holds the Telegram session — full access to the account. Don't read it without need, never commit it, never log it.

## Releasing a version

1. `UPDATE_REPO` in `sift/__init__.py` is the GitHub repository ("owner/name"). `.github/workflows/setup.yml` fills it in on the first push; git clones also detect it from `.git/config` (`updater.repo_from_git`). Order: settings → UPDATE_REPO → git remote.
2. Bump `__version__` (sift/__init__.py) and `version` (pyproject.toml) to the same value, commit.
3. Push the commit, then create the release: `git tag vX.Y.Z && git push --tags`, or — if pushing tags is not possible from where you work — ask the owner to create it on GitHub (Releases → Draft a new release → tag `vX.Y.Z` on `main` → Publish). `.github/workflows/release.yml` checks that the tag matches `__version__`, runs the tests and creates the GitHub Release; users get "Update available" in the panel.
Never remove files from `KEEP` in updater.py — they hold user data.

Commits: plain messages, no co-author or "generated by" lines (the owner's request).

Icons: `python scripts/make_icons.py` regenerates `sift/web/static/icons/` (svg, png, ico, icns).

## Checks

```
pip install -r requirements-dev.txt
python -m pytest -q
python -m sift --demo --port 8799   # manual UI check
```
