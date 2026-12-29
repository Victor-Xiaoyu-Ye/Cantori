"""Read-only, on-demand previews. A reply cannot grant itself a project root."""
from __future__ import annotations

import base64
import http.client
import ipaddress
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import time
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from ..drivers.store import SessionOverlayStore
from . import history, library

_SLOTS = BoundedSemaphore(2)
_IMAGE_MAX = 5 * 1024 * 1024
_TEXT_MAX = 512 * 1024
_IMAGES = {"png", "jpg", "jpeg", "gif", "webp"}
_TEXT = set(("c cc cpp h hpp cs go java kt kts swift m mm rs rb php lua py pyi js jsx ts tsx mjs cjs "
             "mts cts dart r scala sh ps1 bash zsh bat sql html htm css scss sass less vue svelte xml "
             "astro json jsonc jsonl toml yaml yml ini md markdown mdx rst txt csv tsv tex graphql "
             "proto diff patch cfg conf gradle cmake dockerfile log").split())
_BAD_CHARS = re.compile(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def _project(workspace, data):
    # The room and its members are browser-writable. Only the native transcript,
    # local session store or launch directory can establish file authority.
    ref, session, harness = data.get("origin"), data.get("session"), data.get("harness")
    if ref is None and session is not None and harness == "codex":
        ref = {"source": "codex", "nativeId": session}
    if ref is not None:
        record = library.preview(ref, workspace.args)
        if record.get("needsProject"):
            # An unmapped Gemini project must match the native session hash.
            candidate = data.get("cwd")
            if not isinstance(candidate, str) or candidate.startswith(("//", "\\")):
                raise ValueError
            record = library.project(ref, workspace.args, candidate)
        if record.get("missingCwd") or record.get("cwdFallback"):
            raise ValueError
    elif session is not None:
        if not isinstance(session, str) or not isinstance(harness, str) or harness not in library.NAMES:
            raise ValueError
        record = SessionOverlayStore(workspace.directory.parent).read_session(harness, session)
        if not record or record.get("sessionId") != session or record.get("harness") != harness:
            raise ValueError
    else:
        if data.get("cwd") and data["cwd"] != str(Path.cwd()):
            raise ValueError
        record = {"cwd": str(Path.cwd())}
    cwd = record.get("cwd")
    if not isinstance(cwd, str) or not cwd or cwd.startswith(("//", "\\")):
        raise ValueError
    directory = Path(cwd)
    if not directory.is_absolute() or directory.is_symlink():
        raise ValueError
    root = directory.resolve(strict=True)
    if root == root.parent or Path.home().resolve().is_relative_to(root) or not root.is_dir():
        raise ValueError
    return root


def _open_file(root, relative):
    if os.name == "nt":
        # Reject junctions and device names before opening. Check the actual
        # handle as well in case a parent changed between lookup and open.
        import ctypes
        import msvcrt
        from ctypes import wintypes

        path = root
        for part in relative.parts:
            path /= part
            if part.endswith((" ", ".")) or (os.path.isreserved(part) if hasattr(os.path, "isreserved")
                                             else Path(part).is_reserved()):
                raise ValueError
            if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError
        stream = path.open("rb")
        try:
            final = ctypes.WinDLL("kernel32").GetFinalPathNameByHandleW
            final.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
            final.restype = wintypes.DWORD
            buffer = ctypes.create_unicode_buffer(32768)
            n = final(msvcrt.get_osfhandle(stream.fileno()), buffer, len(buffer), 0)
            if not 0 < n < len(buffer) or Path(buffer.value.removeprefix("\\\\?\\")) != path:
                raise ValueError
            return stream
        except BaseException:
            stream.close()
            raise
    # Pin each parent before descending. A symlink swap cannot escape the root.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    directory = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in relative.parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.fdopen(os.open(relative.name, flags, dir_fd=directory), "rb")
    finally:
        os.close(directory)


def _local(workspace, data):
    target = data.get("path")
    if (not isinstance(target, str) or not 0 < len(target) <= 4096
            or target.startswith(("//", "\\")) or _BAD_CHARS.search(target)):
        raise ValueError
    root = _project(workspace, data)
    path = Path(target)
    relative = path.relative_to(root) if path.is_absolute() else path
    if (relative.anchor or not relative.parts or len(relative.parts) > 96
            or any(p.startswith((".", "~")) or ":" in p or "\\" in p for p in relative.parts)):
        raise ValueError
    ext = relative.suffix[1:].lower()
    image = ext in _IMAGES
    if not image and (data.get("image") or (
            ext not in _TEXT and relative.name.lower() not in {"readme", "license", "makefile", "dockerfile"})):
        raise ValueError
    limit = _IMAGE_MAX if image else _TEXT_MAX
    with _open_file(root, relative) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError
    if image:
        return _image(content)
    if b"\x00" in content:
        raise ValueError
    return {"text": history.display_text(content.decode("utf-8-sig")), "path": str(relative)}


def _dimension(data, mime):
    if mime == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if mime == "image/gif" and data.startswith((b"GIF87a", b"GIF89a")):
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if mime == "image/webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        if data[12:16] == b"VP8X":
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if data[12:16] == b"VP8L" and data[20:21] == b"\x2f":
            bits = int.from_bytes(data[21:25], "little")
            return 1 + (bits & 16383), 1 + ((bits >> 14) & 16383)
        if data[12:16] == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
            return int.from_bytes(data[26:28], "little") & 16383, int.from_bytes(data[28:30], "little") & 16383
    if mime == "image/jpeg" and data.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 9 <= min(len(data), 512 * 1024) and data[pos] == 255:
            marker = data[pos+1]
            if marker in (192, 193, 194):
                return int.from_bytes(data[pos+7:pos+9], "big"), int.from_bytes(data[pos+5:pos+7], "big")
            length = int.from_bytes(data[pos+2:pos+4], "big")
            if length < 2 or marker in (217, 218):
                break
            pos += length + 2
    raise ValueError


def _image(content, mime=None):
    if not 24 <= len(content) <= _IMAGE_MAX:
        raise ValueError
    if mime is None:
        mime = {137: "image/png", 255: "image/jpeg", 71: "image/gif", 82: "image/webp"}.get(content[0])
    width, height = _dimension(content, mime)
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 16_000_000):
        raise ValueError
    return {"mime": mime, "base64": base64.b64encode(content).decode("ascii")}


def _public_ip(host):
    # Pin a numeric IPv4 address before connecting, deny mixed/private answers.
    # No proxy, redirects, credentials, cookies or access to local WebView data.
    addresses = socket.getaddrinfo(host + ".", 443, socket.AF_INET, socket.SOCK_STREAM)
    if not addresses:
        raise ValueError
    for _, _, _, _, (address, _) in addresses:
        ip = ipaddress.IPv4Address(address)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or address.startswith("192.0.0."):
            raise ValueError
    return addresses[0][4][0]


def _remote(data):
    url = data["url"]
    if (not isinstance(url, str) or len(url) > 8192 or not url.isascii()
            or _BAD_CHARS.search(url) or "\\" in url or " " in url):
        raise ValueError
    parts = urlsplit(url)
    host = parts.hostname
    if (parts.scheme != "https" or not host or parts.netloc != host or data.get("allowHost") != host
            or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)
            or host.endswith((".local", ".localhost", ".home.arpa", ".internal"))):
        raise ValueError
    ip = _public_ip(host)
    context = ssl.create_default_context()
    conn = http.client.HTTPSConnection(host, timeout=6, context=context)
    deadline = time.monotonic() + 12
    try:
        # Keep TLS hostname verification and SNI on the original domain.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(6)
            sock.connect((ip, 443))
            conn.sock = context.wrap_socket(sock, server_hostname=host)
            target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
            conn.request("GET", target, headers={"Accept": "image/png,image/jpeg,image/gif,image/webp"})
            with conn.getresponse() as response:
                if response.status != 200 or response.getheader("Content-Encoding", "identity") != "identity":
                    raise ValueError
                mime = response.headers.get_content_type()
                if mime not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
                    raise ValueError
                if int(response.getheader("Content-Length", "0")) > _IMAGE_MAX:
                    raise ValueError
                result = bytearray()
                while len(result) <= _IMAGE_MAX and time.monotonic() < deadline:
                    chunk = response.read1(min(65536, _IMAGE_MAX + 1 - len(result)))
                    if not chunk:
                        return _image(result, mime)
                    result.extend(chunk)
                raise ValueError
    finally:
        conn.close()


def preview(workspace, data):
    try:
        if "url" not in data:
            return _local(workspace, data)
        if not _SLOTS.acquire(blocking=False):
            raise ValueError
        try:
            return _remote(data)
        finally:
            _SLOTS.release()
    except (OSError, ValueError, RuntimeError, http.client.HTTPException, OverflowError):
        raise ValueError("Preview unavailable") from None
