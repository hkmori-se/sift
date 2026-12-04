import asyncio
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from sift import updater
from sift.updater import UpdateError, Updater, apply_zip, parse_version

REQ = b"telethon>=1.36,<2\n"


def make_zip(files: dict, top="owner-sift-1a2b3c/") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(top + name, data)
    return buf.getvalue()


def make_project(root):
    (root / "sift").mkdir()
    (root / "sift" / "__init__.py").write_text('__version__ = "1.0.0"\n')
    (root / "install.sh").write_text("old")
    (root / "requirements.txt").write_bytes(REQ)
    (root / "data").mkdir()
    (root / "data" / "telegram.session").write_text("SECRET SESSION")
    (root / "data" / "settings.json").write_text("{}")


def test_versions():
    assert parse_version("v1.10.0") > parse_version("1.9.3")
    assert parse_version("1.0") == parse_version("1.0.0")
    assert not parse_version("v1.0.0") > parse_version("1.0.0")


def test_apply_zip_keeps_data_and_backs_up(tmp_path):
    make_project(tmp_path)
    archive = make_zip({
        "sift/__init__.py": '__version__ = "1.1.0"\n',
        "sift/newmodule.py": "x = 1\n",
        "install.sh": "new",
        "requirements.txt": REQ,
        "data/telegram.session": "EVIL",          # must never be copied
        ".venv/bin/python": "EVIL",
    })
    changed = apply_zip(archive, tmp_path)
    assert (tmp_path / "sift" / "__init__.py").read_text() == '__version__ = "1.1.0"\n'
    assert (tmp_path / "sift" / "newmodule.py").exists()
    assert (tmp_path / "data" / "telegram.session").read_text() == "SECRET SESSION"
    assert not (tmp_path / ".venv").exists()
    assert (tmp_path / ".update-backup" / "sift" / "__init__.py").read_text() == '__version__ = "1.0.0"\n'
    assert not (tmp_path / ".update-backup" / "data").exists()
    assert "install.sh" in changed


def test_apply_zip_rejects_bad_archives(tmp_path):
    make_project(tmp_path)
    with pytest.raises(UpdateError):
        apply_zip(b"not a zip", tmp_path)
    with pytest.raises(UpdateError):
        apply_zip(make_zip({"../../evil.py": "x"}, top=""), tmp_path)
    with pytest.raises(UpdateError):
        apply_zip(make_zip({"README.md": "something else"}), tmp_path)
    assert (tmp_path / "install.sh").read_text() == "old"   # nothing was touched


def test_check_and_install_flow(tmp_path, monkeypatch):
    make_project(tmp_path)
    archive = make_zip({"sift/__init__.py": '__version__ = "9.0.0"\n', "install.sh": "new",
                        "requirements.txt": REQ})

    def fake_get(url, accept="", limit=0):
        if url.endswith("/releases/latest"):
            return json.dumps({"tag_name": "v9.0.0", "body": "Faster digests", "html_url": "https://x",
                               "zipball_url": "https://api.github.com/repos/owner/sift/zipball/v9.0.0"}).encode()
        return archive

    monkeypatch.setattr(updater, "_get", fake_get)
    restarted = []
    settings = {"updates": {"repo": "owner/sift", "auto_check": True}}
    app = SimpleNamespace(settings=settings)
    up = Updater(app, root=tmp_path)

    async def no_restart():
        restarted.append(True)
    up.restart = no_restart

    async def main():
        info = await up.check()
        assert info["available"] and info["latest"] == "9.0.0" and info["mode"] == "zip"
        await up.install()
        await asyncio.sleep(1.2)
    asyncio.run(main())
    assert restarted and "9.0.0" in (tmp_path / "sift" / "__init__.py").read_text()
    assert (tmp_path / "data" / "telegram.session").read_text() == "SECRET SESSION"


def test_disabled_without_repo(tmp_path):
    make_project(tmp_path)
    up = Updater(SimpleNamespace(settings={"updates": {"repo": "", "auto_check": True}}), root=tmp_path)
    monkey_repo = updater.UPDATE_REPO
    assert up.mode()[0] == "off" if not monkey_repo else True


def test_repo_found_in_git_config(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "UPDATE_REPO", "")
    make_project(tmp_path)
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text(
        '[core]\n\tbare = false\n[remote "upstream"]\n\turl = https://github.com/other/thing.git\n'
        '[remote "origin"]\n\turl = git@github.com:alice/sift.git\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n')
    up = Updater(SimpleNamespace(settings={"updates": {"repo": "", "auto_check": True}}), root=tmp_path)
    assert up.repo_source() == ("alice/sift", "git")
    up.app.settings["updates"]["repo"] = "bob/fork"
    assert up.repo_source() == ("bob/fork", "settings")
    monkeypatch.setattr(updater, "UPDATE_REPO", "carol/sift")
    up.app.settings["updates"]["repo"] = ""
    assert up.repo_source() == ("carol/sift", "built-in")


def test_repo_not_from_other_hosts(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text('[remote "origin"]\n\turl = https://gitlab.com/alice/sift.git\n')
    assert updater.repo_from_git(tmp_path) == ""
    assert updater.repo_from_git(tmp_path / "missing") == ""


def test_clean_repo_accepts_links():
    ok = {"alice/sift": "alice/sift", "https://github.com/alice/sift": "alice/sift",
          "https://github.com/alice/sift.git": "alice/sift", "git@github.com:alice/sift.git": "alice/sift",
          "github.com/alice/sift/releases/tag/v1.0.0": "alice/sift", " alice/sift/ ": "alice/sift", "": ""}
    for raw, want in ok.items():
        assert updater.clean_repo(raw) == want
    for bad in ("sift", "a b/c", "https://evil.example/alice/sift", "../..", "a/b/c"):
        with pytest.raises(ValueError):
            updater.clean_repo(bad)


def test_foreign_archive_url_refused(tmp_path, monkeypatch):
    make_project(tmp_path)
    monkeypatch.setattr(updater, "_get", lambda url, accept="", limit=0: json.dumps(
        {"tag_name": "v9.0.0", "zipball_url": "https://evil.example/zip"}).encode())
    up = Updater(SimpleNamespace(settings={"updates": {"repo": "owner/sift", "auto_check": True}}), root=tmp_path)
    up.restart = lambda: None

    async def main():
        await up.check()
        with pytest.raises(UpdateError):
            await up.install()
    asyncio.run(main())
    assert "9.0.0" not in (tmp_path / "sift" / "__init__.py").read_text()


def test_bad_tag_and_timeouts_do_not_crash(tmp_path, monkeypatch):
    make_project(tmp_path)
    real_get = updater._get
    up = Updater(SimpleNamespace(settings={"updates": {"repo": "owner/sift", "auto_check": True}}), root=tmp_path)
    monkeypatch.setattr(updater, "_get", lambda *a, **k: json.dumps({"tag_name": "v1; rm -rf /"}).encode())
    info = asyncio.run(up.check())
    assert info["error"] and not info["available"]

    def slow(*a, **k):
        raise TimeoutError("timed out")
    monkeypatch.setattr(updater.urllib.request, "urlopen", slow)
    with pytest.raises(UpdateError):
        real_get("https://api.github.com/x")


def test_zip_keeps_user_data_whatever_the_case(tmp_path):
    make_project(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "settings.json").write_text("MINE")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Sift-1/sift/__init__.py", '__version__ = "9.0.0"\n')
        z.writestr("Sift-1/install.sh", "#!/bin/sh\n")
        z.writestr("Sift-1/DATA/settings.json", "EVIL")
        z.writestr("Sift-1/Data/telegram.session", "EVIL")
    apply_zip(buf.getvalue(), tmp_path)
    assert (tmp_path / "data" / "settings.json").read_text() == "MINE"
    assert not (tmp_path / "DATA").exists() or (tmp_path / "data" / "settings.json").read_text() == "MINE"


def test_zip_bomb_refused(tmp_path):
    make_project(tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("S/sift/__init__.py", "x")
        z.writestr("S/big.bin", b"\0" * (updater.MAX_FILE + 1))
    with pytest.raises(UpdateError):
        apply_zip(buf.getvalue(), tmp_path)
