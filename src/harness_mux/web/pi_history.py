"""Read Pi's active JSONL branch without launching Pi or replaying an old prompt."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re

from ..drivers.base import ACTIVE_SESSION_STATUSES
from ..drivers.pi import PiDriver, pi_header, pi_session_dir
from ..drivers.store import SessionOverlayStore
from ..state import open_shared_read
from . import history
from .adoption import adopt_detached


# Pi mints UUIDs by default and also accepts user-defined session IDs.
_ID = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,126}[A-Za-z0-9])?")


def roots(args):
    return [pi_session_dir()]


def _files(args, target=None):
    """Index by the header's full ID, ignoring ambiguous copies and links."""
    root, = roots(args)
    if not history._stat(root, directory=True):
        return
    candidates = {}
    for folder, dirs, files in os.walk(root):
        parent = Path(folder)
        # Explicit session directories store files directly. Pi's default
        # layout adds one encoded --project-directory-- below sessions/.
        dirs[:] = [d for d in dirs if parent == root and d.startswith("--") and d.endswith("--")
                   and history._stat(parent / d, directory=True)]
        for name in files:
            if not name.endswith(".jsonl") or name.startswith("."):
                continue
            path = parent / name
            if not (info := history._stat(path)):
                continue
            try:
                with open_shared_read(path) as stream:
                    header = pi_header(stream)
            except (OSError, ValueError, RecursionError):
                continue
            key = header.get("id")
            if (not isinstance(key, str) or not _ID.fullmatch(key) or ".." in key
                    or (target is not None and target != key)):
                continue
            candidates[key] = None if key in candidates else (info.st_mtime_ns, path, key)
    yield from sorted((item for item in candidates.values() if item), reverse=True)


def _branch(rows):
    """Version 1 has linear messages. Modern Pi appends tree nodes and
    resumes the last leaf, whose ancestors need not be consecutive.
    """
    if any(r.get("type") == "session" for r in rows):
        raise ValueError("Mixed Pi sessions")
    if not any("parentId" in r for r in rows):
        return rows
    index = {}
    for row in rows:
        key = row.get("id")
        if not isinstance(key, str) or key in index:
            raise ValueError("Invalid Pi branch")
        index[key] = row
    path = []
    node = rows[-1]
    while node:
        path.append(node)
        if len(path) > len(index):
            raise ValueError("Invalid Pi branch")
        parent = node.get("parentId")
        node = index.get(parent) if isinstance(parent, str) else None
    return reversed(path)


def _messages(branch):
    edits = {r["targetId"]: r.get("replacement") for r in branch
             if r.get("type") == "context_edit" and isinstance(r.get("targetId"), str)}
    for row in branch:
        body = row.get("message")
        if row.get("type") != "message" or not isinstance(body, dict):
            continue
        role = body.get("role")
        if role not in ("user", "assistant") or body.get("stopReason") in ("aborted", "error", "toolUse"):
            continue
        key = row.get("id")
        visible = edits.get(key, body) if isinstance(key, str) else body
        # Context edits can remove earlier content entirely. Never include
        # tool calls/results, extension metadata, attachments or thinking.
        content = visible.get("content") if isinstance(visible, dict) else None
        if isinstance(content, list):
            content = "\n".join(history._text(b.get("text")) for b in content
                                if isinstance(b, dict) and b.get("type") == "text")
        text = history._text(content)
        if not text or (role == "user" and text.startswith(history._INJECTED)):
            continue
        message = {"role": role, "text": text}
        try:
            timestamp = datetime.fromisoformat(history._text(row.get("timestamp")))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            message["time"] = int(timestamp.timestamp() * 1000)
        except (ValueError, OSError, OverflowError):
            pass
        yield message


def _find(args, target=None):
    limit = history._TAIL if target else history._HEAD
    count = 0
    for modified, path, key in _files(args, target):
        try:
            with open_shared_read(path) as stream:
                header = pi_header(stream)
                if header.get("id") != key:
                    continue
                size = os.fstat(stream.fileno()).st_size
                partial = size - stream.tell() > limit
                data = history._tail(stream, size, limit) if partial else stream.read(limit)
            branch = list(_branch(list(history._records(data))))
        except (OSError, ValueError, RecursionError):
            continue
        title = next((history._text(row.get("name")) for row in reversed(branch)
                      if row.get("type") == "session_info"), "")
        messages = _messages(branch)
        if target:
            preview = history.bounded_messages(messages, truncated=partial)
            messages = preview["messages"]
        if not title:
            title = next((m["text"] for m in messages if m["role"] == "user"), "")
        cwd = history._cwd(header.get("cwd"))
        row = dict(source="pi", nativeId=key, updated=modified // 1_000_000, cwd=cwd,
                   title=" ".join(history.display_text(title).split())[:120] or key[:8])
        if not history._exists(cwd):
            row["missingCwd"] = True
        if target:
            row.update(preview)
        yield row, path, header.get("timestamp")
        count += 1
        if count == history._MAX_ROWS:
            break


def scan(args):
    return [row for row, _, _ in _find(args)]


def _resolve(native_id, args):
    if not isinstance(native_id, str) or not _ID.fullmatch(native_id) or ".." in native_id:
        raise ValueError("Invalid Pi conversation ID")
    match = next(_find(args, native_id), None)
    if not match:
        raise ValueError("Pi conversation unavailable or ambiguous. Refresh the library.")
    return match


def preview(native_id, args):
    return _resolve(native_id, args)[0]


def adopt(workspace, record):
    # Never accept a session filename or working directory from the client.
    row, path, started = _resolve(record["nativeId"], workspace.args)
    if row.get("missingCwd"):
        raise ValueError("Restore the original Pi project directory before resuming.")
    store = SessionOverlayStore(workspace.directory.parent)
    driver = PiDriver(store)
    binding = {"piSessionFile": str(path), "piStartedAt": started}
    result = adopt_detached(workspace, harness="pi", native_id=row["nativeId"],
                            root=driver.native_storage_root(), cwd=row["cwd"], title=row["title"], extra=binding)
    # Older hmux-created sessions have an ID but no verified file binding.
    sid = result["session"]
    with store.lock_session("pi", sid):
        session = store.read_session("pi", sid)
        if (not session or session.get("nativeSessionId") != row["nativeId"] or session.get("ephemeral")
                or session.get("status") in ACTIVE_SESSION_STATUSES
                or any(k in session and session[k] != v for k, v in binding.items())):
            raise ValueError("Pi conversation changed. Refresh the library.")
        if "piSessionFile" not in session:
            store.update_session("pi", sid, {**binding, "nativeStorageRoot": driver.native_storage_root()},
                                 _locked=True)
    return result
