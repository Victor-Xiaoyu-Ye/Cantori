"""Read the default DeepSeek Harness JSONL store without invoking DSH or migrating files."""
from __future__ import annotations

from collections import deque
from io import BytesIO
import json
from pathlib import Path
import re

from ..drivers.dsh import dsh_home
from ..state import open_shared_read
from . import history
from .adoption import adopt_detached


# dsh-session-persistence-jsonl keeps previous generations next to the active log.
_LOG = re.compile(r"session(?:\.v([1-9][0-9]{0,15}))?\.jsonl(?:\.zstd)?")
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,254}")


def roots(args):
    return [dsh_home() / "sessions"]


def _valid(value):
    return (isinstance(value, str) and _ID.fullmatch(value) and ".." not in value
            and value.lower() not in ("last", "latest"))


def _children(path):
    if history._stat(path, directory=True):
        try:
            yield from path.iterdir()
        except OSError:
            pass


def _logs(root, target):
    # Native headless lookup takes a global ID. Never guess between duplicates.
    candidates = {}
    for project in _children(root):
        for folder in _children(project):
            sid = folder.name
            if (target and sid != target) or not _valid(sid):
                continue
            files = []
            for path in _children(folder):
                match = _LOG.fullmatch(path.name)
                if match and (info := history._stat(path)):
                    files.append((int(match[1] or 0), info.st_mtime_ns, path))
            if files:
                latest = max(files)
                ambiguous = sid in candidates or sum(v == latest[0] for v, _, _ in files) != 1
                candidates[sid] = None if ambiguous else latest
    return sorted((item for item in candidates.values() if item), key=lambda item: item[1], reverse=True)


def _decompress(data, limit):
    # One frame per append. Bound compressed input, decoded bytes AND decoder
    # window independently, even if the file advertises a huge content size.
    try:
        from compression import zstd
    except ImportError:  # Python 3.11–3.13
        import zstandard
        try:
            decoder = zstandard.ZstdDecompressor(max_window_size=1 << 24)
            with decoder.stream_reader(data, read_across_frames=True) as reader:
                return reader.read(limit)
        except zstandard.ZstdError as exc:
            raise ValueError("Invalid DSH compressed session") from exc
    try:
        options = {zstd.DecompressionParameter.window_log_max: 24}
        with zstd.ZstdFile(BytesIO(data), options=options) as reader:
            return reader.read(limit)
    except zstd.ZstdError as exc:
        raise ValueError("Invalid DSH compressed session") from exc


def _message(event):
    data = event.get("data")
    if not isinstance(data, dict):
        return None
    if event.get("type") == "user/message":
        message, role = data, "user"
        source = data.get("source")
        if not isinstance(source, dict) or source.get("kind") != "user":
            return None  # Exclude injected context, notifications and compaction.
    elif event.get("type") == "assistant/message":
        message, role = data.get("message"), "assistant"
    else:
        return None
    if not isinstance(message, dict) or message.get("role") != role:
        return None
    content = message.get("content")
    if not isinstance(content, list):
        return None
    text = "\n".join(history._text(b.get("text")) for b in content
                     if isinstance(b, dict) and b.get("type") == "text").strip()
    if not text:
        return None
    result = {"role": role, "text": text}
    if isinstance(event.get("time"), int) and 0 < event["time"] < 10**14:
        result["time"] = event["time"]
    return result


def _read(path, version, previewing):
    limit = history._TAIL if previewing else history._HEAD
    with open_shared_read(path) as stream:
        data = stream.read(limit + 1)
    truncated = len(data) > limit
    if path.suffix == ".zstd":
        data = _decompress(data, limit + 1)
    truncated |= len(data) > limit
    first, _, body = data[:limit].partition(b"\n")
    header = json.loads(first)
    sid = path.parent.name
    if (not isinstance(header, dict) or header.get("type") != "session" or header.get("id") != sid
            or header.get("version") != version or header.get("origin") == "subagent"
            or header.get("delegationDepth")):
        return None
    cwd = history._cwd(header.get("cwd"))
    result = {"source": "dsh", "nativeId": sid, "cwd": cwd}
    if not history._exists(cwd):
        result["missingCwd"] = True
    if header.get("agentPreset"):
        # The headless profile cannot recreate a custom preset's tools.
        result.update(resumeAvailable=False, reason="preset")
    title = prompt = ""
    messages = deque(maxlen=history._MAX_MESSAGES + 1)
    for event in history._records(body):
        if event.get("type") == "session":
            raise ValueError("Mixed DSH session file")
        if event.get("type") == "session/title" and isinstance(event.get("data"), dict):
            title = history._text(event["data"].get("title")) or title
        elif previewing or (not prompt and event.get("type") == "user/message"):
            if msg := _message(event):
                if not prompt and msg["role"] == "user":
                    prompt = msg["text"]
                if previewing:
                    messages.append(msg)
    if previewing:
        result.update(history.bounded_messages(messages, truncated))
    result["title"] = " ".join(history.display_text(title or prompt).split())[:120] or sid
    return result


def _find(args, target=None):
    root, = roots(args)
    for version, updated, path in _logs(root, target)[:history._MAX_ROWS]:
        try:
            row = _read(path, version, target is not None)
        except (OSError, ValueError, RecursionError, EOFError):
            continue
        if row:
            yield {**row, "updated": updated // 1_000_000}


def scan(args):
    return list(_find(args))


def preview(native_id, args):
    if not _valid(native_id):
        raise ValueError("Invalid DSH session ID")
    result = next(_find(args, native_id), None)
    if not result:
        raise ValueError("DSH conversation no longer available")
    return result


def adopt(workspace, record):
    if record.get("source") != "dsh" or not _valid(record.get("nativeId")):
        raise ValueError("Invalid DSH conversation")
    if record.get("resumeAvailable") is False:
        raise ValueError("DSH headless cannot resume a session with a custom agent preset")
    if not history._exists(record.get("cwd")):
        raise ValueError("Restore the original DSH project directory before resuming.")
    return adopt_detached(workspace, harness="dsh", native_id=record["nativeId"],
                          root=dsh_home(), cwd=record["cwd"], title=record["title"])
