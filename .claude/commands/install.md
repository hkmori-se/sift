---
description: Install and start Sift on this computer
---

Install and start Sift for the user. Explain briefly, step by step, in the user's language.

1. Detect the OS (`uname -s`, or the `OS` environment variable on Windows).
2. Check for Python 3.10+. If it is missing, suggest the install command for this OS and run it only after the user agrees:
   - macOS: `brew install python` (no brew — https://www.python.org/downloads/)
   - Debian/Ubuntu: `sudo apt install -y python3 python3-venv`
   - Fedora: `sudo dnf install -y python3`
   - Arch: `sudo pacman -S python`
   - Windows: `winget install -e --id Python.Python.3.12`
3. Run the installer from the project root:
   - macOS/Linux: `./install.sh`
   - Windows: `powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1`
   If it fails, read the error, fix the cause (e.g. missing `python3-venv`) and retry.
4. Ask whether Sift should start together with the system.
   - Yes: `./install.sh --autostart` or `install.ps1 -Autostart` — it starts working in the background right away.
   - No: start it with the launcher, which returns immediately: `.venv/bin/python -I sift/launch.py` (Windows: `.venv\Scripts\pythonw.exe -I sift\launch.py`).
   Tell the user that from now on they open Sift with the "Sift" shortcut on the desktop / in the apps menu.
5. Check the panel answers: `curl -s -H "X-Sift: 1" http://127.0.0.1:8765/api/state` (on Windows — `Invoke-WebRequest`).
6. Tell the user to:
   - open http://localhost:8765 and pick their language in the bottom-left corner;
   - click the account card in the bottom-left corner, enter the API ID and API Hash from https://my.telegram.org/apps, then scan the QR code with Telegram on the phone (Settings → Devices → Link Desktop Device) or use the phone number and code;
   - on "Digests" pick a template, tick chats and set the schedule;
   - optionally connect an AI in "Settings" (Claude, OpenAI, OpenRouter or free local Ollama);
   - read the "Security" and "How it works" pages.

Important: never ask the user to send a login code, password, API hash or AI keys in the chat — they type them into the panel themselves.
