"""What the desktop shortcut runs: `python -I <folder>/sift/launch.py` — works from any current folder.
Standard library only: with -I the sift package is not importable here, and it does not need to be.

If Sift is already running, it just opens the panel in the browser — unless the running copy is an
older version than the files in this folder (the files were updated over it): then it stops the old
copy first. Otherwise it starts Sift in the background (no terminal window), waits until the panel
answers and then opens it.

The panel is opened with the access key from data/panel.key, and only after the program on the port
has proved it knows that key — so another program that took the port cannot pose as Sift."""
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def panel_port(data_dir: Path) -> int:
    try:
        return int(json.loads((data_dir / "settings.json").read_text("utf-8"))["web"]["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return 8765


def running_version(port: int) -> str | None:
    """Version of the Sift answering on the port; "" if it is ours but hidden behind a panel
    password; None if nothing (or something else) answers."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", headers={"X-Sift": "1"})
    try:
        with _NO_PROXY.open(req, timeout=2) as r:
            v = json.loads(r.read() or b"{}").get("version")
            return str(v) if v else None
    except urllib.error.HTTPError as e:
        return "" if e.code == 401 else None
    except (OSError, ValueError, AttributeError):
        return None


def is_running(port: int) -> bool:
    return running_version(port) is not None


def installed_version() -> str:
    try:
        m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "sift" / "__init__.py").read_text("utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def read_key(data_dir: Path) -> str:
    try:
        return (data_dir / "panel.key").read_text("utf-8").strip()
    except OSError:
        return ""


def identify(port: int, key: str) -> tuple[str | None, str]:
    """(who, version). who: "ours" — this Sift proved it knows the access key; "old" — an older
    Sift without the check; "foreign" — something else answers on the port; None — nothing."""
    if running_version(port) is None:
        return None, ""
    nonce = secrets.token_hex(16)
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/hello?n={nonce}", headers={"X-Sift": "1"})
    try:
        with _NO_PROXY.open(req, timeout=2) as r:
            data = json.loads(r.read() or b"{}")
            proof, version = str(data.get("proof", "")), str(data.get("version", ""))
    except urllib.error.HTTPError as e:
        return ("old" if e.code == 404 else "foreign"), ""
    except (OSError, ValueError, AttributeError):
        return "foreign", ""
    want = hmac.new(key.encode(), nonce.encode(), hashlib.sha256).hexdigest()
    if key and hmac.compare_digest(proof.encode(), want.encode()):
        return "ours", version
    return "foreign", ""


def write_open_page(data_dir: Path, port: int, code: str) -> Path:
    """A small private page (0600) that sends the browser to the panel with a one-time code.
    The browser is started with the path of this file, so no secret is ever visible in the
    list of running programs."""
    url = f"http://127.0.0.1:{int(port)}/#code={code}"
    page = (f'<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="refresh" content="0;url={url}"><title>Sift</title>'
            f'<p style="font:16px sans-serif">Opening Sift…</p>')
    path = data_dir / "open.html"
    try:
        path.unlink()
    except OSError:
        pass
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(page)
    return path


def one_time_code(port: int, key: str) -> str:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/onetime", data=b"{}", method="POST",
                                 headers={"X-Sift": "1", "X-Sift-Key": key, "Content-Type": "application/json"})
    with _NO_PROXY.open(req, timeout=5) as r:
        return str(json.loads(r.read())["code"])


def stop_old(port: int, key: str = "") -> bool:
    """Ask the running copy to quit and wait until the port is free."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"{}", method="POST",
                                 headers={"X-Sift": "1", "Content-Type": "application/json",
                                          "X-Sift-Key": key})
    try:
        _NO_PROXY.open(req, timeout=3).close()
    except (OSError, ValueError):
        return False
    for _ in range(40):  # up to 20 s
        time.sleep(0.5)
        if not is_running(port):
            return True
    return False


def start_background():
    python = Path(sys.executable)
    devnull = subprocess.DEVNULL
    if os.name == "nt":
        pythonw = python.with_name("pythonw.exe")
        exe = str(pythonw if pythonw.exists() else python)
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([exe, "-m", "sift", "--no-browser"], cwd=ROOT, creationflags=flags,
                         stdin=devnull, stdout=devnull, stderr=devnull, close_fds=True)
    else:
        subprocess.Popen([str(python), "-m", "sift", "--no-browser"], cwd=ROOT, start_new_session=True,
                         stdin=devnull, stdout=devnull, stderr=devnull)


def tell(message: str):
    """Show a message even without a terminal (shortcut launch)."""
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("Sift", message)
        root.destroy()
    except Exception:
        print(message, file=sys.stderr)


def main():
    os.chdir(ROOT)
    data_dir = Path(os.getenv("SIFT_DATA") or ROOT / "data")
    port = panel_port(data_dir)
    who, version = identify(port, read_key(data_dir))
    files = installed_version()
    if who == "old" or (who == "ours" and files and version != files):
        # the files were updated while the old version kept running. The key only goes to a
        # program that has proved it already knows it (an old Sift needs no key to stop)
        stop_old(port, read_key(data_dir) if who == "ours" else "")
        who, version = identify(port, read_key(data_dir))
    if who in ("foreign", "old"):
        tell(f"Another program is using port {port}, so Sift cannot open its panel.\n\n"
             f"Close that program, or set another port in {data_dir / 'settings.json'} (web → port).")
        return 1
    if who is None:
        start_background()
        for _ in range(80):  # up to 40 s
            time.sleep(0.5)
            who, version = identify(port, read_key(data_dir))
            if who:
                break
        if who != "ours":
            tell(f"Sift could not start.\n\nDetails are in {data_dir / 'sift.log'}\n"
                 f"Or run start.sh / start.bat in {ROOT} to see the error.")
            return 1
    try:
        page = write_open_page(data_dir, port, one_time_code(port, read_key(data_dir)))
    except (OSError, ValueError, KeyError):
        tell(f"Sift is running, but its panel could not be opened.\n\nDetails are in {data_dir / 'sift.log'}")
        return 1
    webbrowser.open(page.as_uri())
    return 0

if __name__ == "__main__":
    sys.exit(main())
