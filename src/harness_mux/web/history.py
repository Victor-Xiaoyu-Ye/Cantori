"""Read-only, local Codex and Claude Code history for the meeting picker.

Native indexes are title hints only. A transcript under the configured home
is required, including on preview. Never accept a file path from the browser.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat

from ..harnesses.base import home_path
from ..state import open_shared_read


_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.I)
_MAX_ROWS = 250
_HEAD = 128 * 1024
_TAIL = 8 * 1024 * 1024
_INDEX = 4 * 1024 * 1024
_MAX_MESSAGES = 60
_MAX_TEXT = 8_000
_MAX_CHARS = 48_000
_INJECTED = (
    "<environment_context", "<user_instructions", "# AGENTS.md instructions",
    "<turn_aborted", "<subagent_notification", "<system-reminder", "<task-notification",
    "<local-command-", "<command-name>", "<ide_opened_file", "<ide_selection",
)
_CREDENTIAL = re.compile(
    r"\b(?:sk-|github_pat_|gh[pousr]_)[A-Za-z0-9_-]{16,}"
    r"|\bBearer[ \t]+[\w.~+/=-]+"
    r"""|(?:api[_-]?key|token|password|client[_-]?secret)["']?[ \t]*[:=][ \t]*"""
    r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)""",
    re.I,
)


def display_text(text):
    """Best effort for common credentials pasted directly into a conversation."""
    if "-----BEGIN " in text and "PRIVATE KEY-----" in text:
        return "[redacted]"
    return _CREDENTIAL.sub("[redacted]", text)


def _root(source, args):
    if source == "codex":
        home = getattr(args, "home", None) or home_path("CODEX_HOME", ".codex")
        return Path(home).expanduser().absolute() / "sessions"
    if source == "claude":
        return home_path("CLAUDE_CONFIG_DIR", ".claude") / "projects"
    raise ValueError("Unknown history source")


def _stat(path, *, directory=False):
    """Ignore links, Windows junctions, pipes and other special files."""
    try:
        info = path.lstat()
    except OSError:
        return None
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return None
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    return info if expected(info.st_mode) else None


def _candidates(root, source, target):
    if not _stat(root, directory=True):
        return
    # Codex stores sessions under YYYY/MM/DD. Claude's project directories
    # contain one transcript per session; nested subagents must stay excluded.
    for folder, dirs, files in os.walk(root):
        parent = Path(folder)
        depth = len(parent.relative_to(root).parts)
        max_depth = 1 if source == "claude" else 3
        dirs[:] = [d for d in dirs if depth < max_depth and (source == "claude" or d.isdigit())
                   and _stat(parent / d, directory=True)]
        for name in files:
            if not name.endswith(".jsonl"):
                continue
            stem = name[:-6]
            native_id = stem[-36:].lower() if source == "codex" and stem.startswith("rollout-") else stem.lower()
            if (target and target != native_id) or not _ID.fullmatch(native_id):
                continue
            path = parent / name
            if info := _stat(path):
                yield info.st_mtime_ns, native_id, path


def _records(data):
    # Native writers may have a partial final line, or we may be looking at a
    # bounded suffix. A broken record should not hide the rest of a session.
    for line in data.splitlines():
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(value, dict):
            yield value


def _tail(stream, size, limit):
    if size > limit:
        stream.seek(size - limit - 1)
        stream.readline(limit + 1)  # discard only the partial first record
    else:
        stream.seek(0)
    return stream.read(limit)


def _titles(path, source):
    info = _stat(path)
    if not info:
        return {}
    try:
        with open_shared_read(path) as stream:
            if source == "codex":
                return {r["id"]: r["thread_name"] for r in _records(_tail(stream, info.st_size, _INDEX))
                        if isinstance(r.get("id"), str) and isinstance(r.get("thread_name"), str)}
            if info.st_size > _INDEX:
                return {}
            index = json.loads(stream.read(_INDEX))
            entries = index.get("entries") if isinstance(index, dict) else None
            if isinstance(entries, list):
                return {r["sessionId"]: r.get("summary") or r.get("firstPrompt") for r in entries
                        if isinstance(r, dict) and isinstance(r.get("sessionId"), str) and not r.get("isSidechain")}
    except (ValueError, RecursionError, OSError):
        pass
    return {}


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _message(record, source, native_id):
    """Allowlist visible text. Do not expose tool results, reasoning or metadata."""
    kind = record.get("type")
    body = record.get("payload" if source == "codex" else "message")
    if not isinstance(body, dict):
        return None
    role, content = body.get("role", kind), body.get("content")
    if source == "claude":
        if (record.get("sessionId", native_id) != native_id or record.get("isSidechain")
                or record.get("isMeta") or record.get("isCompactSummary") or kind != role):
            return None
    elif kind == "event_msg":
        # Older rollouts also emit a second copy of messages as events.
        subtype = body.get("type")
        if subtype not in ("user_message", "agent_message"):
            return None
        role = "user" if subtype == "user_message" else "assistant"
        content = body.get("message")
    elif kind != "response_item" or body.get("type") != "message":
        return None
    if role not in ("user", "assistant") or body.get("phase") not in (None, "final_answer"):
        return None
    if isinstance(content, list):
        blocks = (_text(b.get("text")) for b in content if isinstance(b, dict)
                  and b.get("type") in ("text", "input_text", "output_text"))
        content = "\n".join(b for b in blocks if role != "user" or not b.startswith(_INJECTED))
    text = _text(content)
    if not text or (role == "user" and text.startswith(_INJECTED)):
        return None
    message = {"role": role, "text": text}
    timestamp = _text(record.get("timestamp"))
    if timestamp:
        try:
            parsed = datetime.fromisoformat(timestamp)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            message["time"] = int(parsed.timestamp() * 1000)
        except (OSError, OverflowError, ValueError):
            pass
    return message


def _metadata(source, native_id, records, title):
    cwd = provider = prompt = ""
    title = _text(title)
    if title.startswith(_INJECTED):
        title = ""
    found = False
    for row in records:
        if source == "codex" and not found:
            if row.get("type") != "session_meta":
                continue
            meta = row.get("payload")
            if not isinstance(meta, dict) or meta.get("id") != native_id:
                return None
            # A child rollout may contain copies of its parent's metadata.
            # Only its own first session_meta describes the owning thread.
            origin = meta.get("source")
            if (meta.get("parent_thread_id") or meta.get("agent_path") or origin == "subagent"
                    or (isinstance(origin, dict) and "subagent" in origin)):
                return None
            found = True
            cwd = _text(meta.get("cwd"))
            provider = _text(meta.get("model_provider"))
            if title:
                break
        elif source == "claude":
            if row.get("sessionId", native_id) != native_id or row.get("isSidechain"):
                continue
            if row.get("type") == "custom-title" and _text(row.get("customTitle")):
                title = row["customTitle"]
            if row.get("type") not in ("user", "assistant") or not isinstance(row.get("message"), dict):
                continue
            found = True
            cwd = cwd or _text(row.get("cwd"))
        if not (prompt or title) and (msg := _message(row, source, native_id)) and msg["role"] == "user":
            prompt = msg["text"]
            if source == "codex":
                break
    if not found:
        return None
    title = " ".join(display_text(_text(title) or prompt).split())[:120] or native_id[:8]
    result = {"source": source, "nativeId": native_id, "cwd": cwd, "title": title}
    try:
        if not cwd or not Path(cwd).is_absolute() or not Path(cwd).is_dir():
            result["missingCwd"] = True
    except (OSError, ValueError):
        result["missingCwd"] = True
    if provider:
        result["provider"] = provider
    return result


def _messages(source, native_id, records):
    previous = None
    previous_kind = None
    for record in records:
        msg = _message(record, source, native_id)
        if not msg:
            continue
        kind = record.get("type")
        if (source == "codex" and previous and previous_kind != kind
                and msg["role"] == previous["role"] and msg["text"] == previous["text"]):
            previous = None  # the next identical prompt may be a legitimate repeat
            continue
        previous, previous_kind = msg, kind
        yield msg


def bounded_messages(messages, truncated=False):
    """Bound the number and size of visible messages for all history sources."""
    recent = deque()
    total = 0
    for msg in messages:
        text = display_text(msg["text"])
        if len(text) > _MAX_TEXT:
            truncated = True
        msg = dict(msg, text=text[:_MAX_TEXT])
        recent.append(msg)
        total += len(msg["text"])
        while len(recent) > _MAX_MESSAGES or total > _MAX_CHARS:
            truncated = True
            total -= len(recent.popleft()["text"])
    return {"messages": list(recent), "truncated": truncated}


def _find(source, args, target=None):
    root = _root(source, args)
    titles = _titles(root.parent / "session_index.jsonl", source) if source == "codex" else {}
    seen, projects = set(), {}
    for modified, native_id, path in sorted(_candidates(root, source, target), reverse=True):
        if native_id in seen:
            continue
        if source == "claude":
            if path.parent not in projects:
                projects[path.parent] = _titles(path.parent / "sessions-index.json", source)
            titles = projects[path.parent]
        try:
            with open_shared_read(path) as stream:
                size = os.fstat(stream.fileno()).st_size
                header = stream.read(_HEAD)
                if source == "codex" and size > _HEAD and b"\n" not in header:
                    # The first session_meta can include lengthy base instructions.
                    header += stream.readline(1024 * 1024)
                if source == "claude" and size > _HEAD:
                    # Recent custom titles and compacted session metadata can be at EOF.
                    header += b"\n" + _tail(stream, size, min(size - _HEAD, 16 * 1024))
                row = _metadata(source, native_id, _records(header), titles.get(native_id))
                if not row:
                    continue
                if target:
                    events = _records(_tail(stream, size, _TAIL))
                    row.update(bounded_messages(_messages(source, native_id, events), size > _TAIL))
        except OSError:
            continue  # Rotated, removed or unreadable while browsing.
        seen.add(native_id)
        yield {**row, "updated": modified // 1_000_000}
        if len(seen) == _MAX_ROWS:
            return


def scan(source, args):
    """Return recent local titles, never full transcripts or index-only entries."""
    return list(_find(source, args))


def preview(source, native_id, args):
    """Revalidate the selected ID against the current native files."""
    if not isinstance(native_id, str) or not _ID.fullmatch(native_id):
        raise ValueError("Invalid native session ID")
    result = next(_find(source, args, native_id.lower()), None)
    if result is None:
        raise ValueError("Conversation not found in local history")
    return result
