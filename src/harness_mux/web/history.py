"""Read-only, local Codex and Claude Code history for the meeting picker.

Indexes can supply titles and project directories, never transcript locations.
Require the native transcript under the configured home, including on preview.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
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


def roots(source, args) -> list[Path]:
    """Show exactly the active CLI profile, even before it has any sessions."""
    if source == "codex":
        home = getattr(args, "home", None) or home_path("CODEX_HOME", ".codex")
        return [Path(home).expanduser().absolute() / "sessions"]
    if source == "claude":
        return [home_path("CLAUDE_CONFIG_DIR", ".claude") / "projects"]
    raise ValueError("Unknown history source")


def _stat(path, *, directory=False):
    """Ignore links, Windows junctions, pipes and other special files."""
    try:
        info = path.lstat()
    except (OSError, ValueError):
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
    for line in BytesIO(data):
        if not line.strip():
            continue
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


def _text(value):
    # JSON permits escaped, unpaired surrogates. Never propagate those to a
    # saved UTF-8 room or a subprocess command line.
    return re.sub(r"[\ud800-\udfff]", "\ufffd", value.strip()) if isinstance(value, str) else ""


def _cwd(value):
    # Do not normalize, strip spaces, expand '~', or decode project slugs.
    if (isinstance(value, str) and len(value) <= 32767 and not re.search(r"[\x00\ud800-\udfff]", value)
            and (PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute())):
        return value
    return ""


def _exists(cwd):
    try:
        return bool(cwd) and Path(cwd).is_absolute() and Path(cwd).is_dir()
    except (ValueError, OSError):
        return False


def _id(value):
    return value.lower() if isinstance(value, str) and _ID.fullmatch(value) else ""


def _index(path, source):
    """Read bounded hints keyed by native ID, scoped to this profile/project."""
    info = _stat(path)
    if not info:
        return {}
    hints = {}
    try:
        with open_shared_read(path) as stream:
            if source == "codex":
                for entry in _records(_tail(stream, info.st_size, _INDEX)):
                    key = _id(entry.get("id"))
                    if key:
                        title, cwd = hints.get(key, ("", ""))
                        hints[key] = (_text(entry.get("thread_name")) or title, _cwd(entry.get("cwd")) or cwd)
                return hints
            if info.st_size > _INDEX:
                return {}
            index = json.loads(stream.read(_INDEX))
            entries = index.get("entries") if isinstance(index, dict) else None
            if isinstance(entries, list):
                for entry in entries:
                    if not isinstance(entry, dict) or entry.get("isSidechain"):
                        continue
                    key = _id(entry.get("sessionId"))
                    if not key:
                        continue
                    full = entry.get("fullPath")
                    if full and Path(_cwd(full)) != path.parent / (key + ".jsonl"):
                        continue  # stale copy or an entry for a different project
                    title = _text(entry.get("summary")) or _text(entry.get("firstPrompt"))
                    hints[key] = (title, _cwd(entry.get("projectPath")) or _cwd(index.get("originalPath")))
    except (ValueError, RecursionError, OSError):
        pass
    return hints


def _claude_projects(root):
    """Use only unambiguous, ID-specific project paths from Claude's history."""
    path = root.parent / "history.jsonl"
    projects = {}
    try:
        if info := _stat(path):
            with open_shared_read(path) as stream:
                for entry in _records(_tail(stream, info.st_size, _INDEX)):
                    key = _id(entry.get("sessionId"))
                    cwd = _cwd(entry.get("project"))
                    if key and cwd and not entry.get("isSidechain"):
                        if projects.setdefault(key, cwd) != cwd:
                            projects[key] = ""  # conflicting records
    except OSError:
        pass
    return projects


def _owned(records, source, native_id, *, partial=False):
    """Handle mixed transcripts identically during discovery and preview."""
    verified = partial  # A tail may begin after the already verified header.
    for row in records:
        if source == "claude":
            if row.get("isSidechain") or _id(row.get("sessionId")) != native_id:
                continue
        elif row.get("type") == "session_meta":
            # Child rollouts can contain a copy of their parent's metadata.
            # Never switch owners, including when processing a bounded tail.
            meta = row.get("payload")
            if not isinstance(meta, dict) or _id(meta.get("id")) != native_id:
                return
            origin = meta.get("source")
            if (meta.get("parent_thread_id") or meta.get("agent_path") or origin == "subagent"
                    or (isinstance(origin, dict) and "subagent" in origin)):
                return
            verified = True
        elif not verified:
            continue
        elif isinstance(body := row.get("payload"), dict):
            if any(field in body and _id(body[field]) != native_id for field in ("session_id", "thread_id")):
                continue
        yield row


def _message(record, source):
    """Allowlist visible text. Do not expose tool results, reasoning or metadata."""
    kind = record.get("type")
    body = record.get("payload" if source == "codex" else "message")
    if not isinstance(body, dict):
        return None
    role, content = body.get("role", kind), body.get("content")
    if source == "claude":
        if record.get("isMeta") or record.get("isCompactSummary") or kind != role:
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


def _metadata(source, native_id, records, hint):
    cwd = provider = prompt = context = ""
    title, indexed_cwd = hint
    if title.startswith(_INJECTED):
        title = ""
    found = False
    for row in _owned(records, source, native_id):
        if source == "codex":
            meta = row.get("payload")
            if not found:
                if row.get("type") != "session_meta":
                    continue
                found = True
                cwd = _cwd(meta.get("cwd"))
                provider = _text(meta.get("model_provider"))
                if title and _exists(cwd):
                    break
            elif row.get("type") == "turn_context" and isinstance(meta, dict):
                context = _cwd(meta.get("cwd")) or context
        else:
            if row.get("type") == "custom-title":
                title = _text(row.get("customTitle")) or title
            if row.get("type") not in ("user", "assistant") or not isinstance(row.get("message"), dict):
                if not context:
                    context = _cwd(row.get("cwd"))
                continue
            found = True
            if row.get("cwd") != cwd and not _exists(cwd):
                cwd = _cwd(row.get("cwd")) or cwd
        if not (prompt or title) and (msg := _message(row, source)) and msg["role"] == "user":
            prompt = msg["text"]
            if source == "codex" and _exists(cwd):
                break
    if not found:
        return None
    title = " ".join(display_text(title or prompt).split())[:120] or native_id[:8]
    cwd = next((p for p in (cwd, context, indexed_cwd) if _exists(p)), cwd or context or indexed_cwd)
    result = {"source": source, "nativeId": native_id, "cwd": cwd, "title": title}
    if not _exists(cwd):
        result["missingCwd"] = True
    if provider:
        result["provider"] = provider
    return result


def _messages(source, native_id, records, *, partial=False):
    previous = None
    previous_kind = None
    for record in _owned(records, source, native_id, partial=partial):
        msg = _message(record, source)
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


def _sample(stream, size, source):
    """Read complete header records plus recent context/title changes."""
    header = stream.read(_HEAD)
    # Session metadata may include megabytes of instructions. Don't trust a
    # fragment, or accidentally attribute a later session_meta to this file.
    if size > len(header) and b"\n" not in header:
        header += stream.readline(max(0, _TAIL - len(header)))
    if len(header) >= size:
        return header
    end = header.rfind(b"\n") + 1
    if not end and source == "codex":
        return b""  # owner metadata exceeds the bound
    return header[:end] + _tail(stream, size, min(size - end, _HEAD))


def _find(source, args, target=None):
    root, = roots(source, args)
    index = lru_cache(maxsize=4)(_index)  # bounded, refreshed on every scan
    projects = None
    seen = set()
    for modified, native_id, path in sorted(_candidates(root, source, target), reverse=True):
        if native_id in seen:
            continue
        index_path = root.parent / "session_index.jsonl" if source == "codex" else path.parent / "sessions-index.json"
        hints = index(index_path, source)
        try:
            with open_shared_read(path) as stream:
                size = os.fstat(stream.fileno()).st_size
                header = _sample(stream, size, source)
                row = _metadata(source, native_id, _records(header), hints.get(native_id, ("", "")))
                if not row:
                    continue
                if source == "claude" and row.get("missingCwd"):
                    if projects is None:
                        projects = _claude_projects(root)
                    cwd = projects.get(native_id)
                    if _exists(cwd):
                        row["cwd"] = cwd
                        del row["missingCwd"]
                if target:
                    events = _records(_tail(stream, size, _TAIL))
                    partial = size > _TAIL
                    row.update(bounded_messages(_messages(source, native_id, events, partial=partial), partial))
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
