---
description: Update Sift to the latest version
---

Update Sift, keeping the user's data (the `data/` folder is not touched). Reply in the user's language.

1. If this is a git repository: `git pull`. If there are local changes, show them and ask what to do.
2. Update dependencies: `./install.sh` (macOS/Linux) or `powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1` (Windows).
3. Restart the program:
   - autostart on Linux: `systemctl --user restart sift`
   - on macOS: `launchctl unload ~/Library/LaunchAgents/app.sift.plist && launchctl load ~/Library/LaunchAgents/app.sift.plist`
   - otherwise stop the running `python -m sift` process and start `./start.sh` again.
4. Check that http://localhost:8765 opens and briefly tell the user what changed (from `git log` since the previous version).
