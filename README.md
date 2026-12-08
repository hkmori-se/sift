<p align="center"><img src="docs/screenshots/banner.png" alt="Sift — many Telegram messages in, one short digest out"></p>

<p align="center">
  <b>Your Telegram chats, sifted.</b><br>
  Sift reads the channels and groups you choose — private ones too — and sends you one short digest of what actually mattered.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#first-run">First run</a> ·
  <a href="#security--privacy">Security</a> ·
  <a href="README.ru.md">Русская версия</a>
</p>

<p align="center">
  <img alt="Runs on your computer" src="https://img.shields.io/badge/runs%20on-your%20computer-1c2430">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-1c2430">
  <img alt="27 languages" src="https://img.shields.io/badge/languages-27-c98a12">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-1c2430">
</p>

You follow forty channels, three work groups and a city chat. By evening there are 900 unread messages, and maybe ten of them matter. Sift reads them for you, drops the noise — ads, "ok", "+", the same news reposted five times — and sends one compact message with the essentials and links to the originals. Every 30 minutes, every few hours, once a day or once a week: you decide.

![The digest editor: chats on the left, a live preview of the digest on the right](docs/screenshots/editor.png)

## Not a bot — your own Telegram app

Bots can't get into private channels and need an admin to add them. Sift signs in **the way Telegram Desktop does**, as you, on your own computer:

- it reads **private channels and groups** you are in — nobody has to add anything;
- your messages, keys and sign-in **never leave your computer** (only the text you choose to send to an AI);
- signing in takes one **QR code scan** with your phone.

| Sign in with a QR code | Digests can stay out of Telegram |
|---|---|
| ![QR sign-in](docs/screenshots/qr.png) | ![Delivery options](docs/screenshots/delivery.png) |

## What it does

- **Several digests**, each with its own chats, schedule and style — quick news every few hours, a calm weekly review of work chats.
- **Any rhythm**: every 30 min, 3 h, day, week or two weeks, or exact times like 08:30 and 21:00 on weekdays. Quiet hours, one-off dates, and nothing is lost or repeated between digests.
- **Smart selection**: popularity relative to each chat (a small chat isn't drowned out by a huge channel), chat priorities, keywords, exclusions, ad and duplicate filtering.
- **As long as you like**: for example 700 messages, of which the first 100 get a summary and the rest come one line each.
- **Your font and text size** in the panel: a few ready-made fonts or any font installed on your computer.
- **Topic filters per chat**: “only cars” or “everything except ads” — pick from a list of topics or write your own. With AI they work by meaning, without AI by words.
- **Voice messages and video notes as text**, chat by chat: free with Telegram Premium, otherwise through a speech service such as OpenAI.
- **Any AI, or none**: Anthropic Claude, OpenAI, OpenRouter, Ollama (free, runs locally) or any OpenAI-compatible API. Without AI you still get the most popular messages.
- **Your style**: brief or detailed, by topic or by chat, neutral or friendly tone, any output language, your own instructions.
- **Delivered where you want**: Saved Messages, another chat or channel — or **only in the Sift panel**, so Telegram stays clean.
- **27 interface languages**: English, Русский, Українська, Deutsch, Polski, Français, Español, Italiano, Português, Nederlands, Türkçe, Čeština, Bahasa Indonesia, 日本語, 简体中文, 한국어, हिन्दी, Svenska, Dansk, Norsk, Suomi, Română, Magyar, Ελληνικά, Български, Slovenčina, Hrvatski.
- **Made to feel like yours**: light or dark theme, accent colour, your own background picture, your Telegram avatar in the corner.
- **Updates in one click** from the panel, and a built-in guide.

| Schedule | Dark theme with your own background |
|---|---|
| ![Schedule editor](docs/screenshots/schedule.png) | ![Dark theme](docs/screenshots/dark.png) |

| History of every digest | On a phone |
|---|---|
| ![History](docs/screenshots/history.png) | <img src="docs/screenshots/mobile.png" width="260" alt="Phone layout"> |

## Built to keep your account safe

Your Telegram account is the most valuable thing Sift touches, so the program is built around protecting it. Before release it went through a dedicated security review, and every issue found has a test.

- Everything runs **on your computer**. There is no Sift server and no telemetry.
- The panel opens **only through the Sift shortcut**: other people, programs and websites can't use it, even on a shared computer.
- The **Security page** shows every stored file, checks permissions and explains what to do if something leaks.

![Security page](docs/screenshots/security.png)

---
## Install

### Option 1 — with Claude Code (easiest)

If you have [Claude Code](https://claude.com/claude-code):

```bash
git clone https://github.com/hkmori-se/sift.git
cd sift
claude
```

then type `/install`. Claude Code checks Python, installs everything, starts the program and tells you what to do next. `/update` updates it later.

### Option 2 — installer

Download the project (**Code → Download ZIP**) and unpack it, or `git clone` it.

**Windows:** double-click `install.bat`. If Python is missing, the installer offers to install it.

**macOS / Linux:**
```bash
./install.sh
```

The installer puts a **Sift** shortcut on your desktop and in the apps menu (Start menu, Launchpad, your Linux launcher). Double-click it: Sift starts quietly in the background — no terminal window — and opens its panel in your browser, already signed in. Clicking it again just opens the panel. To stop Sift, use the power button in the bottom-left corner of the panel.

Installer options: `--autostart` (start with the system), `--no-shortcut`, `--uninstall` (removes shortcuts and autostart, keeps your data). On Windows: `install.bat -Autostart`, `-NoShortcut`, `-Uninstall`. `./start.sh` / `start.bat` still work if you prefer a terminal.

### Option 3 — manually

Python 3.10+ is required.
```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m sift
```

### Just look first

```bash
./start.sh --demo        # Windows: start.bat --demo
```
Opens the panel with made-up channels — try every setting without connecting anything. (The screenshots above were taken this way.)

---

## First run

1. Pick your **language** in the bottom-left corner.
2. **App keys.** Open [my.telegram.org/apps](https://my.telegram.org/apps), sign in, create an app (any name, platform Desktop) and copy `api_id` and `api_hash` into the panel (click the account card in the bottom-left corner). It's free — Telegram gives these keys to anyone building their own client.
3. **Sign in** by scanning the QR code with Telegram on your phone (Settings → Devices → Link Desktop Device), or with your phone number and the code from Telegram; then your cloud password, if enabled.
4. **Create a digest** from a template on the *Digests* page, tick chats, set the schedule.
5. **Optional:** connect an AI in *Settings* and press *Test connection*.
6. Press **Build preview**, then **Send now**.

### Which account?

| | Main account | Separate account (e.g. a virtual number) |
|---|---|---|
| Private chats | available right away | must join again, sometimes wait for approval |
| Where digests go | Saved Messages | your DM — set your @username in *Delivery* |
| Commands | in Saved Messages | to the collector account; set your @username in *Settings* |

Telegram is stricter with brand-new accounts on virtual numbers — let such an account "settle" for a few days before joining dozens of chats.

---

## Keep it running

Digests arrive only while the program runs. If the computer was asleep, a missed delivery is sent as soon as it wakes up (within 90 minutes by default).

- **Autostart:** `./install.sh --autostart` or `install.bat -Autostart` — starts with your system and runs in the background. Undo with `--no-autostart` / `-NoAutostart`.
- **24/7 on a server (VPS):**
  ```bash
  docker build -t sift .
  docker run -d --name sift --restart unless-stopped -p 8765:8765 \
    -v sift-data:/data -e WEB_PASSWORD=choose-a-password sift
  ```
  Network access to the panel always requires a password (8+ characters). Better: keep the port closed and use an SSH tunnel: `ssh -L 8765:localhost:8765 your-server`.
  The image runs as an ordinary user. A data volume made by an image older than 1.1 (which ran as root) needs its owner changed once: `docker run --rm -v sift-data:/data alpine chown -R 1000:1000 /data`.

## Updates

When a new version comes out, a card **"Update available"** appears in the bottom-left corner of the panel. Click *Install*: the program downloads the release from GitHub, keeps your `data/` folder untouched, saves the current version to `.update-backup/` and restarts by itself — the page reloads on the new version. Settings → *Updates* lets you check manually or turn automatic checks off (they only ask GitHub for the latest version number).

Installed with `git clone`? The same button runs `git pull` for you. In Docker, rebuild the image instead.

Options: `python -m sift --help` (`--port`, `--host`, `--data`, `--no-browser`, `--demo`). The log is in `data/sift.log`.

## Security & privacy

- Everything lives in the `data/` folder, closed to other users of the computer: settings, the message database and **the Telegram sign-in file**. That file is full access to your account — never share it. It's excluded from git.
- **Never give anyone** your login codes, cloud password, API hash or AI keys. Telegram never asks for codes.
- The session shows up in Telegram → Settings → Devices as "Sift"; you can end it there at any time.
- The panel is local-only by default and protected against requests from other websites; network access requires a password (8+ characters).
- Even on this computer the panel needs a secret key from `data/panel.key`. The shortcut passes it to the browser, so other users and programs on a shared computer cannot use your panel.
- AI keys are only sent to the provider you saved, never to an address typed into a request, and never along a redirect.
- In-app updates install code from the GitHub repository set in the program. Releases are not signed, so their safety rests on that GitHub account: if you publish Sift, protect the account with two-factor authentication.
- Only the text of selected messages is sent to the AI you choose. For sensitive chats use Ollama (local) or no AI.
- Please use it for your own chats and respect the [Telegram API Terms](https://core.telegram.org/api/terms).

The *Security* page in the panel shows every stored file, checks permissions and explains what to do if something leaks.

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m sift --demo --port 8799
```
See [CLAUDE.md](CLAUDE.md) for the layout and conventions. The only runtime dependency is Telethon; the web panel and AI clients use the Python standard library, and the UI is plain JS without a build step.

**Publishing a version** (for the repository owner):
1. Nothing to set up: on the first push to GitHub the *setup* workflow writes your repository into `UPDATE_REPO` (`sift/__init__.py`) and into the install links in the READMEs, then commits it — run `git pull` once afterwards. Copies cloned with git find the repository by themselves too.
2. Bump `__version__` there and `version` in `pyproject.toml`, commit.
3. `git tag v1.1.0 && git push && git push --tags` — the *release* workflow runs the tests and publishes a GitHub Release. Users see the update in their panel within 12 hours (or right away with *Check now*).

**Add or improve a language:** language files live in `sift/web/static/i18n/` (one per language) plus short server texts in `sift/i18n.py`. Copy an existing file, translate it, add it to `index.html` and `sift/i18n.py` — `tests/test_i18n.py` checks that nothing is missing. Translations other than English and Russian were made with AI help; corrections from native speakers are very welcome.

## Roadmap

- Discord, Slack and RSS as sources
- Digest by e-mail
- Right-to-left languages (Arabic, Persian) and more interface languages (pull requests welcome)

## License

MIT
