import json
import os
import socket

from sift import launch


def test_port_from_settings(tmp_path):
    assert launch.panel_port(tmp_path) == 8765
    (tmp_path / "settings.json").write_text(json.dumps({"web": {"port": 9123}}))
    assert launch.panel_port(tmp_path) == 9123


def test_not_running_on_free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    assert launch.is_running(port) is False


def test_launcher_uses_only_stdlib():
    # shortcuts run it with `python -I`, where the sift package is not importable
    src = (launch.ROOT / "sift" / "launch.py").read_text("utf-8")
    assert "from ." not in src and "import sift" not in src and "from sift" not in src


def test_installed_version_matches_package():
    import sift
    assert launch.installed_version() == sift.__version__


def test_outdated_copy_is_stopped():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    stopped = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"version": "0.9.0"}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            assert self.path == "/api/shutdown" and self.headers["X-Sift"] == "1"
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"{}")
            stopped.append(True)
            threading.Thread(target=srv.shutdown).start()

    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever); t.start()
    assert launch.running_version(port) == "0.9.0"
    assert launch.stop_old(port) is True
    t.join(5); srv.server_close()
    assert stopped and launch.running_version(port) is None


def test_launcher_trusts_only_the_real_sift(tmp_path):
    """Something else on the port (another user's program) is never treated as Sift; the real
    one proves it knows data/panel.key."""
    import asyncio
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from sift.app import App
    from sift.demo import DemoTelegram

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"version": "1.0.2", "proof": "made-up"}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    assert launch.identify(srv.server_address[1], "secret-key")[0] == "foreign"
    srv.shutdown()

    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    app = App(tmp_path, tg=DemoTelegram())
    app.settings.update({"web": {"port": port}})
    done = threading.Event()

    def serve():
        async def main():
            await app.web.start()
            while not done.is_set():
                await asyncio.sleep(0.05)
            await app.web.stop()
        asyncio.run(main())
    th = threading.Thread(target=serve, daemon=True); th.start()
    for _ in range(100):
        if launch.is_running(port):
            break
        import time; time.sleep(0.05)
    who, version = launch.identify(port, launch.read_key(tmp_path))
    assert who == "ours" and version
    assert launch.identify(port, "wrong-key")[0] == "foreign"
    done.set(); th.join(5)


def test_launcher_never_sends_the_key_to_an_unproven_program(tmp_path, monkeypatch):
    """A program posing as an old Sift (404 on /api/hello) gets a shutdown request, never the key."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    seen = []

    class Squatter(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            code, body = (404, b"{}") if self.path.startswith("/api/hello") else (200, b'{"version": "1.0.2"}')
            self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            seen.append(dict(self.headers))
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"{}")

    srv = HTTPServer(("127.0.0.1", 0), Squatter)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    (tmp_path / "panel.key").write_text("SECRET-KEY-123")
    (tmp_path / "settings.json").write_text(json.dumps({"web": {"port": port}}))
    monkeypatch.setenv("SIFT_DATA", str(tmp_path))
    monkeypatch.setattr(launch, "tell", lambda msg: None)
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: seen.append({"opened": url}))
    monkeypatch.setattr(launch.time, "sleep", lambda s: None)
    assert launch.main() == 1
    srv.shutdown()
    assert not any("SECRET-KEY-123" in str(h) for h in seen)
    assert not any("opened" in h for h in seen)


def test_open_page_is_private_and_holds_no_key(tmp_path):
    page = launch.write_open_page(tmp_path, 8765, "one-time-code")
    text = page.read_text()
    assert "#code=one-time-code" in text and "127.0.0.1:8765" in text
    if os.name == "posix":
        assert (page.stat().st_mode & 0o777) == 0o600
