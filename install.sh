#!/usr/bin/env bash
# Install Sift on macOS / Linux.
#   ./install.sh                — install and create shortcuts (desktop + apps menu)
#   ./install.sh --autostart    — also start Sift together with the system
#   ./install.sh --no-autostart — remove autostart
#   ./install.sh --no-shortcut  — install without shortcuts
#   ./install.sh --uninstall    — remove shortcuts and autostart (your data stays in ./data)
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
AUTOSTART=""; SHORTCUT=1; UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --autostart) AUTOSTART="on" ;;
    --no-autostart) AUTOSTART="off" ;;
    --no-shortcut) SHORTCUT=0 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
  esac
done

say() { printf "\033[1m%s\033[0m\n" "$*"; }
fail() { printf "\033[31m%s\033[0m\n" "$*" >&2; exit 1; }
OS="$(uname -s)"
ICONS="$ROOT/sift/web/static/icons"

# the folder path goes into shortcuts and service files: refuse characters that would break them
case "$ROOT" in
  *[\"\$\`\\%\&\<\>]*) fail "Move Sift to a folder whose path has no \" \$ \` \\ % & < > characters (now: $ROOT)" ;;
esac

desktop_dir() {
  local d
  d="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
  [ -n "$d" ] && [ "$d" != "$HOME" ] || d="$HOME/Desktop"
  printf "%s" "$d"
}

# ---------- shortcuts
shortcuts_linux() {
  local apps="$HOME/.local/share/applications" desk
  desk="$(desktop_dir)"
  if [ "$1" = "off" ]; then
    rm -f "$apps/sift.desktop" "$desk/sift.desktop"
    return
  fi
  mkdir -p "$apps"
  cat > "$apps/sift.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Sift
GenericName=Telegram digest
Comment=Short digests of your Telegram channels and chats
Exec="$ROOT/.venv/bin/python" -I "$ROOT/sift/launch.py"
Path=$ROOT
Icon=$ICONS/icon-256.png
Terminal=false
Categories=Network;Chat;News;
Keywords=telegram;digest;summary;news;
StartupNotify=false
EOF
  chmod +x "$apps/sift.desktop"
  command -v update-desktop-database >/dev/null && update-desktop-database "$apps" 2>/dev/null || true
  if [ -d "$desk" ]; then
    cp "$apps/sift.desktop" "$desk/sift.desktop"
    chmod +x "$desk/sift.desktop"
    # GNOME/Nautilus: allow launching without the "untrusted launcher" warning
    command -v gio >/dev/null && gio set "$desk/sift.desktop" metadata::trusted true 2>/dev/null || true
    say "Shortcut on the desktop and in the apps menu: Sift"
  else
    say "Shortcut in the apps menu: Sift (search for it in your launcher)"
  fi
}

shortcuts_mac() {
  local app_dirs=("$HOME/Applications" "$HOME/Desktop")
  if [ "$1" = "off" ]; then
    for d in "${app_dirs[@]}"; do rm -rf "$d/Sift.app"; done
    return
  fi
  for d in "${app_dirs[@]}"; do
    local app="$d/Sift.app"
    mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
    cp "$ICONS/icon.icns" "$app/Contents/Resources/Sift.icns"
    cat > "$app/Contents/MacOS/Sift" <<EOF
#!/bin/bash
exec "$ROOT/.venv/bin/python" -I "$ROOT/sift/launch.py"
EOF
    chmod +x "$app/Contents/MacOS/Sift"
    cat > "$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Sift</string>
  <key>CFBundleDisplayName</key><string>Sift</string>
  <key>CFBundleIdentifier</key><string>app.sift.launcher</string>
  <key>CFBundleExecutable</key><string>Sift</string>
  <key>CFBundleIconFile</key><string>Sift</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
EOF
    touch "$app"
  done
  say "Sift app on the desktop and in ~/Applications (Launchpad / Spotlight: “Sift”)"
}

shortcuts() { case "$OS" in Darwin) shortcuts_mac "$1" ;; Linux) shortcuts_linux "$1" ;; esac; }

# ---------- autostart
autostart_linux() {
  local unit="$HOME/.config/systemd/user/sift.service"
  if [ "$1" = "off" ]; then
    systemctl --user disable --now sift.service 2>/dev/null || true
    rm -f "$unit"; systemctl --user daemon-reload 2>/dev/null || true
    say "Autostart removed"; return
  fi
  command -v systemctl >/dev/null || fail "systemd not found — add the Sift shortcut to your autostart manually"
  mkdir -p "$(dirname "$unit")"
  cat > "$unit" <<EOF
[Unit]
Description=Sift — Telegram digests
After=network-online.target

[Service]
WorkingDirectory=$ROOT
ExecStart="$ROOT/.venv/bin/python" -m sift --no-browser
Restart=on-failure
RestartSec=20

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
  systemctl --user enable --now sift.service
  loginctl enable-linger "$USER" 2>/dev/null || echo "To keep it running when you are logged out: sudo loginctl enable-linger $USER"
  say "Autostart enabled (systemctl --user status sift)"
}

autostart_mac() {
  local plist="$HOME/Library/LaunchAgents/app.sift.plist"
  if [ "$1" = "off" ]; then
    launchctl unload "$plist" 2>/dev/null || true
    rm -f "$plist"; say "Autostart removed"; return
  fi
  mkdir -p "$(dirname "$plist")" data
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>app.sift</string>
  <key>ProgramArguments</key><array>
    <string>$ROOT/.venv/bin/python</string><string>-m</string><string>sift</string><string>--no-browser</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>StandardOutPath</key><string>$ROOT/data/launchd.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/launchd.log</string>
</dict></plist>
EOF
  launchctl unload "$plist" 2>/dev/null || true
  launchctl load "$plist"
  say "Autostart enabled — Sift is already running in the background"
}

autostart() { case "$OS" in Darwin) autostart_mac "$1" ;; Linux) autostart_linux "$1" ;; *) echo "Autostart is not supported on this system" ;; esac; }

if [ "$UNINSTALL" = 1 ]; then
  shortcuts off
  autostart off
  say "Shortcuts and autostart removed. Your data is still in $ROOT/data — delete the folder to remove Sift completely."
  exit 0
fi

# ---------- Python 3.10+
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$(command -v "$c")"; break
  fi
done
if [ -z "$PY" ]; then
  say "Python 3.10 or newer is required."
  case "$OS" in
    Darwin) echo "Install it: brew install python   (or download from https://www.python.org/downloads/)" ;;
    Linux)  echo "Install it: sudo apt install python3 python3-venv   (Debian/Ubuntu)"
            echo "        or: sudo dnf install python3                  (Fedora)"
            echo "        or: sudo pacman -S python                     (Arch)" ;;
  esac
  exit 1
fi
say "Python: $("$PY" --version)"

# ---------- environment and dependencies
if [ ! -x .venv/bin/python ]; then
  say "Creating virtual environment .venv"
  "$PY" -m venv .venv || fail "Could not create the environment. On Debian/Ubuntu: sudo apt install python3-venv"
fi
say "Installing dependencies"
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/python -m pip install -r requirements.txt --quiet
chmod +x start.sh 2>/dev/null || true

[ "$SHORTCUT" = 1 ] && shortcuts on
[ -n "$AUTOSTART" ] && autostart "$AUTOSTART"

echo
say "Done!"
if [ "$SHORTCUT" = 1 ]; then
  echo "Open Sift from the shortcut on your desktop or from the apps menu."
else
  echo "Start: ./start.sh   (opens the panel at http://localhost:8765)"
fi
echo "Try without Telegram: ./start.sh --demo"
[ "$AUTOSTART" = "on" ] || echo "Start together with the system: ./install.sh --autostart"
