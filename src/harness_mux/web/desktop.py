"""Opt-in desktop releases. Only the packaged entry point registers these actions."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from urllib.parse import urlsplit
import webbrowser

from .. import __version__


REPOSITORY = "Victor-Xiaoyu-Ye/harness-mux"
RELEASES = f"https://github.com/{REPOSITORY}/releases"
API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
INSTALLERS = {
    "mac-arm64": "Harness-Mux-mac-arm64.dmg",
    "mac-x64": "Harness-Mux-mac-x64.dmg",
    "win-x64": "Harness-Mux-win-x64-setup.exe",
}
_MAX = 512 * 1024 * 1024
_HOSTS = {"api.github.com", "github.com", "release-assets.githubusercontent.com",
          "objects.githubusercontent.com", "github-releases.githubusercontent.com"}


class _ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if parsed.scheme != "https" or parsed.netloc not in _HOSTS:
            raise ValueError("Unexpected release redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Harness-Mux-Desktop/" + __version__})
    return urllib.request.build_opener(_ReleaseRedirect).open(request, timeout=25)


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    size: int
    sha256: str

    @property
    def url(self):
        # Derive from constants and a validated numeric version. Never download
        # a URL or a file name supplied by the browser or release description.
        return f"{RELEASES}/download/v{self.version}/{self.name}"


def latest(releases, target, current):
    if not isinstance(releases, list):
        raise ValueError("Invalid releases response")
    number = lambda v: tuple(map(int, v.split(".")))
    best = number(current)
    result = None
    name = INSTALLERS[target]
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        tag = str(release.get("tag_name"))
        if not re.fullmatch(r"v\d{1,6}\.\d{1,6}\.\d{1,6}", tag, re.ASCII) or number(tag[1:]) <= best:
            continue
        assets = release.get("assets")
        if not isinstance(assets, list):
            continue
        matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
        if not matches:
            continue  # CLI-only release, or a different platform.
        pkg = matches[0]
        length, digest = pkg.get("size"), str(pkg.get("digest"))
        if (len(matches) != 1 or pkg.get("state") != "uploaded" or type(length) is not int
                or not 0 < length <= _MAX or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)):
            raise ValueError("Installer missing a verifiable GitHub digest")
        result = Release(tag[1:], name, length, digest[7:])
        best = number(result.version)
    return result


def _internet_origin(path, url):
    # Preserve the OS's normal checks for downloaded files. Installation always
    # requires the user to open the verified package outside the running app.
    if sys.platform == "darwin":
        # CPython only exposes os.setxattr on Linux. Use Darwin's six-argument
        # setxattr directly so the packaged app needs no developer tools.
        import ctypes

        marker = f"0081;{int(time.time()):x};Harness Mux;".encode("ascii")
        write_attr = ctypes.CDLL(None, use_errno=True).setxattr
        write_attr.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                               ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int)
        write_attr.restype = ctypes.c_int
        if write_attr(os.fsencode(path), b"com.apple.quarantine", marker, len(marker), 0, 0):
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), path)
    elif os.name == "nt":
        Path(str(path) + ":Zone.Identifier").write_bytes(
            f"[ZoneTransfer]\r\nZoneId=3\r\nHostUrl={url}\r\n".encode("ascii")
        )


def download(release, destination, progress):
    destination.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="Harness Mux " + release.version + " ", dir=destination))
    final = folder / release.name
    temp = folder / (release.name + ".part")
    try:
        digest = hashlib.sha256()
        total = 0
        with _open(release.url) as response, temp.open("xb") as output:
            while block := response.read(256 * 1024):
                total += len(block)
                if total > release.size:
                    raise ValueError("Unexpected package size")
                digest.update(block)
                output.write(block)
                progress(total)
        if total != release.size or digest.hexdigest() != release.sha256:
            raise ValueError("Package verification failed")
        _internet_origin(temp, release.url)
        temp.rename(final)
        return final
    except Exception:
        temp.unlink(missing_ok=True)
        folder.rmdir()
        raise


class Desktop:
    """Wrap the regular workspace without adding update actions to hmux web."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.target = ("win-x64" if os.name == "nt" else
                       "mac-arm64" if platform.machine().lower() == "arm64" else "mac-x64")
        self.lock = threading.Lock()
        self.release = None
        self.path = None
        self.received = 0

    def dispatch(self, data):
        op = data.get("action")
        if op == "init":
            return {**self.workspace.dispatch(data),
                    "desktop": {"target": self.target, "version": __version__}}
        if not isinstance(op, str) or not op.startswith("desktop."):
            return self.workspace.dispatch(data)
        if op == "desktop.releases":
            if not webbrowser.open(RELEASES):
                raise RuntimeError("Open " + RELEASES)
            return {}
        if op == "desktop.progress":
            return {"received": self.received}
        if not self.lock.acquire(blocking=False):
            raise RuntimeError("Update already in progress")
        try:
            if op == "desktop.check":
                self.release = None
                self.received = 0
                with _open(API) as reply:
                    body = reply.read(2_000_001)
                if len(body) > 2_000_000:
                    raise ValueError("Invalid release metadata")
                self.release = latest(json.loads(body), self.target, __version__)
                if self.release:
                    return {"version": self.release.version, "size": self.release.size,
                            "sha256": self.release.sha256}
                return {}
            if op == "desktop.download":
                if self.release is None or data.get("version") != self.release.version:
                    raise ValueError("Check for updates before downloading")
                self.received = 0
                self.path = download(self.release, Path.home() / "Downloads",
                                     lambda done: setattr(self, "received", done))
                return {"path": str(self.path)}
            if op == "desktop.reveal" and self.path and self.path.is_file():
                if os.name == "nt":
                    os.startfile(str(self.path.parent))
                else:
                    subprocess.Popen(["/usr/bin/open", "-R", str(self.path)], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {}
            raise ValueError("Unknown desktop action")
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            # Never echo signed redirect URLs, response bodies or proxy details.
            raise RuntimeError("Cannot check or verify this release.") from None
        finally:
            self.lock.release()
