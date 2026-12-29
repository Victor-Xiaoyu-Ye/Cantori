"""Project-scoped read-only media. Network fixtures never leave this process."""
import base64
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

from cantori.web import media
from cantori.web.actions import Workspace

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    (root / "ui.py").write_text("x = 1\npassword = 'hidden'\n", encoding="utf-8")
    (root / "image.png").write_bytes(base64.b64decode(PNG))
    monkeypatch.chdir(root)
    return root


def preview(**data):
    workspace = SimpleNamespace(directory=Path.cwd() / "web", args=None)
    return Workspace.dispatch(workspace, {"action": "media.preview", **data})


def test_project_preview_is_bounded_and_read_only(project, monkeypatch):
    assert preview(path="ui.py") == {"path": "ui.py", "text": "x = 1\n[redacted]\n"}
    assert preview(path=str(project / "image.png"), image=True) == {"mime": "image/png", "base64": PNG}
    for name, body in ((".env.py", b"abc"), ("huge.txt", b"x" * (media._TEXT_MAX + 1)),
                       ("polyglot.png", b"<svg>" * 100), ("binary.ts", b"a\0b"),
                       ("too-big.png", base64.b64decode(PNG)[:16] + b"\xff" * 32)):
        (project / name).write_bytes(body)
        with pytest.raises(ValueError):
            preview(path=name)
    with pytest.raises(ValueError):
        preview(path="ui.py", image=True)
    monkeypatch.setattr(Path, "home", lambda: project)
    with pytest.raises(ValueError):
        preview(path="ui.py")


def test_reject_untrusted_or_ambiguous_roots(project, monkeypatch):
    outside = project.parent / "secret.txt"
    outside.write_text("no")
    for target in ("../secret.txt", str(outside), "//host/share/r.txt", "ui.py:stream.txt",
                   "file:///ui.py", "bad\0.txt", "x/../ui.py", ".git/config.json"):
        with pytest.raises(ValueError, match="Preview unavailable"):
            preview(path=target)
    with pytest.raises(ValueError):
        preview(path="secret.txt", cwd=str(project.parent))
    with pytest.raises(ValueError):
        preview(path="ui.py", session="unknown", harness="claude")
    monkeypatch.setattr(media.library, "preview", lambda *a: {"cwd": str(project)})
    assert preview(path="ui.py", origin={"source": "codex", "nativeId": "demo"})["path"] == "ui.py"
    with pytest.raises(ValueError):
        preview(path=str(outside), origin={"cwd": str(project.parent)})
    try:
        (project / "link").symlink_to(project.parent, target_is_directory=True)
        (project / "link.txt").symlink_to(outside)
    except OSError:
        pytest.skip("No symbolic link support")
    for name in ("link/secret.txt", "link.txt"):
        with pytest.raises(ValueError):
            preview(path=name)


def test_unmapped_gemini_requires_native_project_check(project, monkeypatch):
    ref = {"source": "gemini-cli", "nativeId": "demo"}
    monkeypatch.setattr(media.library, "preview", lambda *a: {**ref, "needsProject": True})

    def verify(origin, args, candidate):
        if origin != ref or candidate != str(project):
            raise ValueError
        return {"cwd": candidate}

    monkeypatch.setattr(media.library, "project", verify)
    with pytest.raises(ValueError):
        preview(path="ui.py", origin=ref, cwd=str(project.parent))
    assert preview(path="ui.py", origin=ref, cwd=str(project))["path"] == "ui.py"


def test_remote_preview_requires_explicit_public_destination(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Unapproved network access")

    monkeypatch.setattr(media.socket, "getaddrinfo", fail)
    for url in ("http://example.org/", "https://example.org:444/", "https://a@example.org/",
                "https://example.org/\n", "https://127.0.0.1/", "https://localhost/"):
        with pytest.raises(ValueError):
            preview(url=url, allowHost="example.org")
    with pytest.raises(ValueError):
        preview(url="https://example.org/img.png")
    monkeypatch.setattr(media.socket, "socket", fail)
    for ip in ("0.0.0.0", "10.0.0.1", "100.64.0.1", "127.0.0.1", "169.254.169.254", "224.0.0.1"):
        records = [(None, None, None, None, (addr, 443)) for addr in ("1.1.1.1", ip)]
        monkeypatch.setattr(media.socket, "getaddrinfo", lambda *args: records)
        with pytest.raises(ValueError):
            preview(url="https://example.org/img.png", allowHost="example.org")


def test_remote_bytes_pinned_to_public_ip_without_redirects(monkeypatch):
    log = []

    class Socket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def connect(self, addr): log.append(addr)
        def settimeout(self, timeout): assert 0 < timeout <= 6

    class TLS:
        def wrap_socket(self, sock, server_hostname):
            log.append(server_hostname)
            return sock

    class Connection:
        status = 200
        headers = Message()
        headers["Content-Type"] = "image/png"
        size = 0

        def __init__(self, host, **kw):
            self.body = base64.b64decode(PNG)
            self.sock = None

        def request(self, method, target, headers):
            assert isinstance(self.sock, Socket)
            assert method == "GET" and set(headers) == {"Accept"}
            log.append(target)

        def getresponse(self): return self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def close(self): pass

        def getheader(self, key, default):
            return self.size if key == "Content-Length" else default

        def read1(self, n):
            out, self.body = self.body[:n], self.body[n:]
            return out

    def dns(host, port, *args):
        log.append((host, port))
        return [(None, None, None, None, ("1.1.1.1", 443))]

    monkeypatch.setattr(media.socket, "getaddrinfo", dns)
    monkeypatch.setattr(media.socket, "socket", lambda *a: Socket())
    monkeypatch.setattr(media.ssl, "create_default_context", TLS)
    monkeypatch.setattr(media.http.client, "HTTPSConnection", Connection)
    request = dict(url="https://example.org/pic.png?id=7#ignored", allowHost="example.org")
    assert preview(**request)["base64"] == PNG
    assert log == [("example.org.", 443), ("1.1.1.1", 443), "example.org", "/pic.png?id=7"]
    for Connection.status, Connection.size in ((302, 0), (200, media._IMAGE_MAX+1)):
        with pytest.raises(ValueError):
            preview(**request)
    Connection.size = 0
    Connection.headers.replace_header("Content-Type", "image/svg+xml")
    with pytest.raises(ValueError):
        preview(**request)
