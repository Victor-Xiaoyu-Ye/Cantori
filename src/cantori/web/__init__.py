"""Opt-in, foreground loopback UI. No public listener or persistent server."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
from pathlib import Path
import secrets
import threading
import webbrowser

from ..config import ConfigUsageError, resolve_state_dir
from .actions import Workspace


ASSETS = {
    "/": ("index.html", "text/html"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
    "/welcome.css": ("welcome.css", "text/css"),
    **{f"/{k}.svg": (f"{k}.svg", "image/svg+xml") for k in (
        "codex", "claude", "agy", "dsh", "pi", "cursor", "opencode", "copilot", "gemini-cli", "qwen", "droid")},
    **{f"/{name}.css": (f"{name}.css", "text/css") for name in ("reply", "rich", "media", "reading")},
    "/style.css": ("style.css", "text/css"),
    **{f"/{name}.js": (f"{name}.js", "text/javascript") for name in (
        "reading", "recovery", "citations", "live", "media", "rich", "math-engine", "diagram-engine",
        "reply", "highlight", "markdown-it", "lowlight",
        "app", "views", "ui", "welcome", "flow", "context", "updates", "theme")},
}
MAX_BODY = 8 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass  # Never log URLs, headers or agent content.

    def respond(self, status, data, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-DNS-Prefetch-Control", "off")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in ASSETS:
            return self.respond(404, {})
        name, mime = ASSETS[self.path]
        self.respond(200, files(__package__).joinpath(name).read_bytes(), mime)

    def do_POST(self):
        auth = self.headers.get("Authorization", "")
        if (self.path != "/api" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get_content_type() != "application/json"
                or not auth.isascii() or not secrets.compare_digest(auth, "Bearer " + self.server.token)):
            return self.respond(403, {"error": "Open the private URL printed by cantori web."})
        length = self.headers.get("Content-Length", "")
        if (not length.isascii() or not length.isdecimal() or len(length) > 8
                or not 0 < int(length) <= MAX_BODY or "Transfer-Encoding" in self.headers):
            return self.respond(413, {"error": "Invalid request size (8 MiB maximum)."})
        if not self.server.slots.acquire(blocking=False):
            return self.respond(503, {"error": "Too many simultaneous requests."})
        try:
            payload = json.loads(self.rfile.read(int(length)))
            if not isinstance(payload, dict):
                raise ValueError("Expected an object")
            result = self.server.workspace.dispatch(payload)
        except (ValueError, RecursionError, TypeError) as exc:
            return self.respond(400, {"error": str(exc)})
        except (RuntimeError, OSError) as exc:
            return self.respond(409, {"error": str(exc)})
        finally:
            self.server.slots.release()
        self.respond(200, result)


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, args):
        if args.node not in (None, "local") or not 0 <= args.port <= 65535:
            raise ConfigUsageError("web requires a local node and a port between 0 and 65535")
        resolved = resolve_state_dir(home=args.home, state_dir=args.state_dir, bus_dir=args.bus_dir,
                                     config_path=args.config_file)
        self.workspace = Workspace(args, Path(resolved["effectiveStateDir"]) / "web")
        self.slots = threading.BoundedSemaphore(12)
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", args.port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"


def serve(args):
    with Server(args) as server:
        url = f"http://{server.host}/#{server.token}"
        print(f"Private meeting room (do not share this link): {url}\nCtrl+C to stop.", flush=True)
        if not args.no_open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        server.serve_forever()
    return 0
