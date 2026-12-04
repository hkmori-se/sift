"""In-app updates from GitHub Releases.

How it works:
  * check: GET api.github.com/repos/<repo>/releases/latest and compare the tag with __version__;
  * install, git checkout: `git pull --ff-only`;
  * install, downloaded ZIP: download the release archive, verify it, install new requirements,
    back up the current code to .update-backup/ and copy the new files over — the data/ folder,
    .venv/ and .git/ are never touched;
  * restart the program in place; the panel reloads by itself.
"""
import asyncio
import http.client
import io
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import UPDATE_REPO, __version__

log = logging.getLogger("sift.update")
ROOT = Path(__file__).resolve().parent.parent
KEEP = {"data", "data-demo", ".venv", "venv", ".git", ".update-backup"}  # never overwritten
MAX_DOWNLOAD = 60 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
MAX_FILE = 50 * 1024 * 1024
KEEP_FOLDED = {k.casefold() for k in KEEP}  # macOS and Windows ignore letter case in names
CHECK_EVERY = 12 * 3600


class UpdateError(Exception):
    """message is an English template; params fill it in (the panel translates)."""

    def __init__(self, message: str, **params):
        super().__init__(message.format(**params) if params else message)
        self.template, self.params = message, params


def parse_version(v: str) -> tuple:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def _get(url: str, accept: str = "application/vnd.github+json", limit: int = 2 * 1024 * 1024) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": f"sift/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("No releases found in {repo}", repo=url.split("/repos/")[-1].split("/releases")[0]) from None
        if e.code == 403:
            raise UpdateError("GitHub limit reached, try again in an hour") from None
        raise UpdateError("GitHub answered {code}", code=e.code) from None
    except urllib.error.URLError as e:
        raise UpdateError("No connection to GitHub: {e}", e=str(e.reason)) from None
    except (OSError, http.client.HTTPException) as e:  # timeouts and dropped connections
        raise UpdateError("No connection to GitHub: {e}", e=str(e) or type(e).__name__) from None
    if len(data) > limit:
        raise UpdateError("The download is too large")
    return data


_GITHUB_URL = re.compile(r"github\.com[:/]+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/*$")


def repo_from_git(root: Path) -> str:
    """owner/name of the GitHub repository this folder was cloned from ("" if none).
    Reads .git/config directly, so git itself is not needed."""
    try:
        text = (root / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == '[remote "origin"]' and line.startswith("url"):
            m = _GITHUB_URL.search(line.split("=", 1)[-1].strip())
            return m.group(1) if m else ""
    return ""


def clean_repo(value: str) -> str:
    """Accept owner/name or any GitHub link into the repository; raises ValueError otherwise."""
    v = (value or "").strip()
    if not v:
        return ""
    m = re.search(r"github\.com[:/]+([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", v)
    if m:
        owner, name = m.groups()
    elif re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?", v):
        owner, name = v.strip("/").split("/")
    else:
        raise ValueError(value)
    name = name.removesuffix(".git")
    if not name or owner in (".", "..") or name in (".", ".."):
        raise ValueError(value)
    return f"{owner}/{name}"


def apply_zip(archive: bytes, root: Path, python: str | None = None) -> list[str]:
    """Replace the program files in `root` with the ones from a GitHub source archive.
    Returns the list of updated paths. Raises UpdateError and leaves root untouched on errors."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(archive))
    except zipfile.BadZipFile:
        raise UpdateError("The downloaded file is damaged") from None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        total = 0
        for member in zf.infolist():  # refuse paths that escape the folder and zip bombs
            target = (tmp / member.filename).resolve()
            if tmp.resolve() not in target.parents and target != tmp.resolve():
                raise UpdateError("The downloaded file is damaged")
            total += member.file_size
            if member.file_size > MAX_FILE or total > MAX_UNPACKED:
                raise UpdateError("The download is too large")
        zf.extractall(tmp)
        tops = [p for p in tmp.iterdir() if p.is_dir()]
        src = tops[0] if len(tops) == 1 and not (tmp / "sift").exists() else tmp
        if not (src / "sift" / "__init__.py").exists():
            raise UpdateError("This release does not look like Sift")

        # 1. dependencies first: if they fail, nothing has been replaced yet
        new_req, old_req = src / "requirements.txt", root / "requirements.txt"
        if new_req.exists() and (not old_req.exists() or new_req.read_bytes() != old_req.read_bytes()):
            res = subprocess.run([python or sys.executable, "-m", "pip", "install", "-q", "-r", str(new_req)],
                                 capture_output=True, text=True, timeout=600)
            if res.returncode != 0:
                raise UpdateError("Could not install dependencies: {e}", e=(res.stderr or res.stdout)[-300:])

        # 2. back up the current code
        backup = root / ".update-backup"
        shutil.rmtree(backup, ignore_errors=True)
        backup.mkdir()
        for item in root.iterdir():
            if item.name.casefold() in KEEP_FOLDED or item.name == "__pycache__":
                continue
            dst = backup / item.name
            if item.is_dir():
                shutil.copytree(item, dst, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(item, dst)

        # 3. copy the new files over; on any error put the backup back
        changed = []
        try:
            for path in src.rglob("*"):
                rel = path.relative_to(src)
                if rel.parts[0].casefold() in KEEP_FOLDED or "__pycache__" in rel.parts \
                        or path.is_dir() or path.is_symlink():
                    continue
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                if target.suffix == ".sh":
                    target.chmod(0o755)
                changed.append(str(rel))
        except OSError as e:
            for item in backup.iterdir():
                dst = root / item.name
                if item.is_dir():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dst)
            raise UpdateError("Could not install the update: {e}", e=str(e)) from None
        return changed


class Updater:
    def __init__(self, app, root: Path = ROOT):
        self.app = app
        self.root = root
        self.state = {"current": __version__, "latest": None, "available": False, "notes": "",
                      "url": "", "published": None, "checked_at": None, "error": None,
                      "error_params": {}, "installing": False}
        self._zip_url = None
        self._tag = None

    @property
    def repo(self) -> str:
        return self.repo_source()[0]

    def repo_source(self) -> tuple[str, str]:
        """(owner/name, where it came from): settings | built-in | git | none."""
        own = (self.app.settings["updates"].get("repo") or "").strip().strip("/")
        if own:
            return own, "settings"
        if UPDATE_REPO.strip():
            return UPDATE_REPO.strip().strip("/"), "built-in"
        found = repo_from_git(self.root)
        return (found, "git") if found else ("", "none")

    def mode(self) -> tuple[str, str]:
        """(mode, reason): git | zip | off."""
        if not self.repo:
            return "off", "No update source is set"
        if not ((self.root / "sift" / "__init__.py").exists() and (self.root / "install.sh").exists()):
            return "off", "Installed as a package — update with pip"
        if Path("/.dockerenv").exists():
            return "off", "Running in Docker — rebuild the image to update"
        # git pull only when this folder is a clone of the very repository the updates come from
        if (self.root / ".git").exists() and shutil.which("git") and \
                repo_from_git(self.root).lower() == self.repo.lower():
            return "git", ""
        if not os.access(self.root, os.W_OK):
            return "off", "No permission to write to the program folder"
        return "zip", ""

    def info(self) -> dict:
        mode, reason = self.mode()
        repo, source = self.repo_source()
        return {**self.state, "repo": repo, "repo_source": source, "mode": mode, "reason": reason,
                "auto_check": self.app.settings["updates"].get("auto_check", True)}

    async def check(self) -> dict:
        if self.mode()[0] == "off" and not self.repo:
            return self.info()
        self.state.update(error=None, error_params={})
        try:
            raw = await asyncio.to_thread(_get, f"https://api.github.com/repos/{self.repo}/releases/latest")
            rel = json.loads(raw)
            tag = rel.get("tag_name") or ""
            if not re.fullmatch(r"v?\d+(\.\d+){0,3}", tag):
                raise ValueError(tag)
            self.state.update(latest=tag.lstrip("vV"), notes=(rel.get("body") or "")[:5000],
                              url=rel.get("html_url") or "", published=rel.get("published_at"),
                              available=parse_version(tag) > parse_version(__version__))
            self._tag = tag
            zip_url = str(rel.get("zipball_url") or "")
            # the archive must come from the same repository on GitHub's own API
            self._zip_url = zip_url if zip_url.lower().startswith(
                f"https://api.github.com/repos/{self.repo.lower()}/zipball/") else None
        except UpdateError as e:
            self.state.update(error=e.template, error_params=e.params)
        except (ValueError, KeyError):
            self.state.update(error="GitHub sent an unexpected answer", error_params={})
        self.state["checked_at"] = int(time.time())
        return self.info()

    async def install(self) -> dict:
        mode, reason = self.mode()
        if mode == "off":
            raise UpdateError(reason)
        if self.state["installing"]:
            raise UpdateError("The update is already being installed")
        if not self.state["available"]:
            await self.check()
            if not self.state["available"]:
                raise UpdateError("You already have the latest version")
        self.state["installing"] = True
        try:
            if mode == "git":
                # exactly the released tag, fast-forward only — never unreleased commits
                for cmd in (["fetch", "--no-tags", "origin", f"refs/tags/{self._tag}:refs/tags/{self._tag}"],
                            ["merge", "--ff-only", f"refs/tags/{self._tag}"]):
                    res = await asyncio.to_thread(subprocess.run, ["git", "-C", str(self.root), *cmd],
                                                  capture_output=True, text=True, timeout=180)
                    if res.returncode != 0:
                        raise UpdateError("git pull failed: {e}", e=(res.stderr or res.stdout).strip()[-300:])
                req = self.root / "requirements.txt"
                res = await asyncio.to_thread(subprocess.run, [sys.executable, "-m", "pip", "install", "-q", "-r", str(req)],
                                              capture_output=True, text=True, timeout=600)
                if res.returncode != 0:
                    raise UpdateError("Could not install dependencies: {e}", e=(res.stderr or res.stdout)[-300:])
            else:
                if not self._zip_url:
                    raise UpdateError("GitHub sent an unexpected answer")
                archive = await asyncio.to_thread(_get, self._zip_url, "application/vnd.github+json", MAX_DOWNLOAD)
                changed = await asyncio.to_thread(apply_zip, archive, self.root)
                log.info("Updated %d files to %s", len(changed), self.state["latest"])
        except Exception:
            self.state["installing"] = False
            raise
        log.info("Update installed, restarting")
        asyncio.get_running_loop().call_later(1.0, lambda: asyncio.ensure_future(self.restart()))
        return self.info()

    async def restart(self):
        """Start the new version in place of this process."""
        try:
            await self.app.tg.stop()
        except Exception:
            pass
        await self.app.web.stop()
        args = [sys.executable, "-m", "sift", *sys.argv[1:]]
        if "--no-browser" not in args:
            args.append("--no-browser")  # the open panel tab reloads by itself
        logging.shutdown()
        if os.name == "nt":
            subprocess.Popen(args, cwd=os.getcwd(), close_fds=True,
                             creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            os._exit(0)
        os.execv(sys.executable, args)

    async def loop(self):
        await asyncio.sleep(15)
        while True:
            try:
                if self.app.settings["updates"].get("auto_check", True) and self.mode()[0] != "off":
                    await self.check()
                    if self.state["available"]:
                        log.info("Update available: %s", self.state["latest"])
            except Exception:  # an update check must never stop the program
                log.exception("Update check")
            await asyncio.sleep(CHECK_EVERY)
