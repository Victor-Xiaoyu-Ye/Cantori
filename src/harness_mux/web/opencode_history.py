"""Read local OpenCode session projections without running OpenCode or its migrations."""
from __future__ import annotations

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from ..drivers.opencode import opencode_db, opencode_home, valid_session_id
from ..state import open_shared_read
from . import history
from .adoption import adopt_detached


def roots(args):
    db = opencode_db()
    if os.environ.get("OPENCODE_DB"):
        return [db]
    return [db, opencode_home() / "storage"]


def _object(data):
    if isinstance(data, (str, bytes)) and len(data) <= history._HEAD:
        try:
            obj = json.loads(data)
            if isinstance(obj, dict):
                return obj
        except (ValueError, RecursionError):
            pass
    return {}


def _time(value):
    return value if type(value) is int and 0 < value < 10**14 else 0


def _metadata(sid, title, directory, updated):
    cwd = history._cwd(directory)
    title = " ".join(history.display_text(history._text(title)).split())[:120]
    row = dict(source="opencode", nativeId=sid, title=title or sid, cwd=cwd, updated=_time(updated))
    if not history._exists(cwd):
        row["missingCwd"] = True
    return row


def _message(role, data, parts, created):
    if (role not in ("user", "assistant") or data.get("summary") is True
            or data.get("error") or data.get("synthetic")):
        return None
    blocks = []
    for part in parts:
        if (isinstance(part, dict) and part.get("type") == "text"
                and not part.get("synthetic") and not part.get("ignored")):
            text = history._text(part.get("text"))
            if text and not (role == "user" and text.startswith(history._INJECTED)):
                blocks.append(text)
    if not blocks:
        return None
    msg = {"role": role, "text": "\n".join(blocks)}
    if _time(created):
        msg["time"] = created
    return msg


@contextmanager
def _reader(path):
    # A live WAL must remain visible. Opening a WAL-mode database without
    # existing sidecars can create them even in read-only mode.
    wal, shm = (Path(str(path) + suffix) for suffix in ("-wal", "-shm"))
    for sidecar in (wal, shm):
        if os.path.lexists(sidecar) and not history._stat(sidecar):
            raise ValueError("Unsafe OpenCode database sidecar")
    active = history._stat(wal)
    uri = path.absolute().as_uri() + "?mode=ro"
    if not active or not active.st_size:
        uri += "&immutable=1"
    elif not history._stat(shm):
        raise ValueError("OpenCode database is not ready. Reopen OpenCode and try again.")
    with closing(sqlite3.connect(uri, uri=True, timeout=.25)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        deadline = time.monotonic() + 3
        db.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        db.execute("BEGIN")
        yield db


def _columns(db, name):
    # All table and column names used here are constants, never input from a client.
    return {row["name"] for row in db.execute(f"PRAGMA table_info({name})")}


def _sqlite_messages(db, sid, v2):
    # V1 separates every part. V2 keeps the original user text on the message
    # and assistant text in session_part or, on earlier builds, inline content.
    table, parts = ("session_message", "session_part") if v2 else ("message", "part")
    columns = _columns(db, table)
    if not columns:
        return history.bounded_messages([], truncated=True)
    kind = "type" if v2 else "NULL"
    created = "time_created" if "time_created" in columns else "0"
    order = "seq" if v2 and "seq" in columns else "time_created" if "time_created" in columns else "id"
    where = "AND type IN ('user','assistant')" if v2 else ""
    rows = db.execute(
        f"SELECT id, {kind}, {created}, substr(data, 1, ?) FROM {table} WHERE session_id=? {where} "
        f"ORDER BY {order} DESC, id DESC LIMIT ?", (history._HEAD + 1, sid, history._MAX_MESSAGES + 1),
    ).fetchall()
    truncated = len(rows) > history._MAX_MESSAGES
    has_parts = bool(_columns(db, parts))
    messages = []
    remaining = history._TAIL
    for mid, role, timestamp, raw in rows[:history._MAX_MESSAGES]:
        data = _object(raw)
        role = role if v2 else data.get("role")
        if not data or role not in ("user", "assistant"):
            continue
        blocks = []
        if v2 and role == "user":
            blocks.append({"type": "text", "text": data.get("text")})
        elif has_parts:
            clause = "AND type='text' ORDER BY ordinal" if v2 else "ORDER BY id"
            for (part,) in db.execute(
                f"SELECT substr(data, 1, ?) FROM {parts} WHERE session_id=? AND message_id=? {clause} LIMIT 128",
                (history._HEAD + 1, sid, mid),
            ):
                remaining -= len(part or "")
                if remaining < 0:
                    truncated = True
                    break
                blocks.append(_object(part))
        if v2 and role == "assistant" and isinstance(data.get("content"), list):
            blocks.extend(data["content"])
        if msg := _message(role, data, blocks, timestamp):
            messages.append(msg)
        if remaining < 0:
            break
    return history.bounded_messages(reversed(messages), truncated)


def _sqlite(db, target, previewing):
    # A migrated database can retain the old tables. Match only the active schema.
    v2 = bool(_columns(db, "session_v2"))
    table = "session_v2" if v2 else "session"
    columns = _columns(db, table)
    if not {"id", "directory", "title", "time_updated"} <= columns:
        return []
    keys = ["id", "directory", "title", "time_updated"]
    keys.extend(k for k in ("time_busy", "time_idle", "time_compacting", "time_suspended") if k in columns)
    clauses = [f"{k} IS NULL" for k in ("parent_id", "time_archived") if k in columns]
    if target:
        clauses.append("id=? COLLATE BINARY")
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    rows = []
    for item in db.execute(
        f"SELECT {', '.join(keys)} FROM {table} {where} ORDER BY time_updated DESC LIMIT ?",
        (target, 2) if target else (history._MAX_ROWS,),
    ):
        entry = dict(item)
        if not valid_session_id(entry["id"]):
            continue
        row = _metadata(entry["id"], entry["title"], entry["directory"], entry["time_updated"])
        if (entry.get("time_compacting") or entry.get("time_suspended")
                or _time(entry.get("time_busy")) > _time(entry.get("time_idle"))):
            row.update(resumeAvailable=False, reason="busy")
        if previewing:
            row.update(_sqlite_messages(db, entry["id"], v2))
        rows.append(row)
    return rows


def _children(folder):
    if history._stat(folder, directory=True):
        try:
            yield from folder.iterdir()
        except OSError:
            pass


def _json(path):
    info = history._stat(path)
    if info and info.st_size <= history._HEAD:
        try:
            with open_shared_read(path) as stream:
                return _object(stream.read(history._HEAD + 1))
        except OSError:
            pass
    return {}


def _legacy_messages(root, sid):
    messages = []
    files = sorted((p for p in _children(root / "message" / sid)
                    if re.fullmatch(r"msg_[a-zA-Z0-9_-]+\.json", p.name)), reverse=True)
    for path in reversed(files[:history._MAX_MESSAGES]):
        item = _json(path)
        if item.get("sessionID") != sid or item.get("id") != path.stem:
            continue
        parts = []
        for part_path in sorted(_children(root / "part" / path.stem))[:128]:
            if part_path.suffix != ".json":
                continue
            part = _json(part_path)
            if part.get("sessionID") == sid and part.get("messageID") == path.stem:
                parts.append(part)
        times = item.get("time")
        created = times.get("created") if isinstance(times, dict) else None
        if msg := _message(item.get("role"), item, parts, created):
            messages.append(msg)
    return history.bounded_messages(messages, len(files) > history._MAX_MESSAGES)


def _legacy(root, target, previewing):
    if not history._stat(root, directory=True):
        return []
    rows = {}
    for project in _children(root / "session"):
        for path in _children(project):
            sid = path.stem
            if path.suffix != ".json" or not valid_session_id(sid) or (target and target != sid):
                continue
            item = _json(path)
            times = item.get("time")
            if (item.get("id") != sid or item.get("parentID")
                    or not isinstance(times, dict) or times.get("archived")):
                continue
            row = _metadata(sid, item.get("title"), item.get("directory"), times.get("updated"))
            # A modern CLI creates a new thread for an unknown --session ID.
            # Never claim a JSON-only archive is resumable through the active database.
            row.update(resumeAvailable=False, reason="legacy")
            if previewing and all(history._stat(root / name, directory=True) for name in ("message", "part")):
                row.update(_legacy_messages(root, sid))
            elif previewing:
                row.update(messages=[], truncated=True)
            rows[sid] = None if sid in rows else row
    return sorted(filter(None, rows.values()), key=lambda r: r["updated"], reverse=True)[:history._MAX_ROWS]


def _find(args, target=None, *, previewing=False):
    db, *old = roots(args)
    if db == Path(":memory:"):
        return []
    if not os.path.lexists(db):
        return _legacy(old[0], target, previewing) if old else []
    if not history._stat(db):
        return []
    try:
        with _reader(db) as conn:
            return _sqlite(conn, target, previewing)
    except sqlite3.Error as exc:
        raise ValueError("Cannot read the local OpenCode database. Retry after OpenCode finishes writing.") from exc


def scan(args):
    return _find(args)


def _resolve(native_id, args, *, previewing=False):
    if not valid_session_id(native_id):
        raise ValueError("Invalid OpenCode session ID")
    matches = _find(args, native_id, previewing=previewing)
    if len(matches) != 1:
        raise ValueError("OpenCode conversation unavailable or ambiguous. Refresh the library.")
    return matches[0]


def preview(native_id, args):
    return _resolve(native_id, args, previewing=True)


def validate_resume(native_id, cwd):
    """Recheck before every send because OpenCode can create a missing --session."""
    try:
        current = _resolve(native_id, None)
        return (not current.get("missingCwd") and current.get("resumeAvailable", True)
                and history._exists(cwd) and Path(current["cwd"]).resolve() == Path(cwd).resolve())
    except (ValueError, RuntimeError, OSError):
        return False


def adopt(workspace, record):
    row = _resolve(record.get("nativeId"), workspace.args)
    if row.get("reason") == "busy":
        raise RuntimeError("This OpenCode session is busy. Wait for the current turn to finish.")
    if row.get("resumeAvailable") is False:
        raise ValueError("Open this legacy conversation in OpenCode before resuming it here.")
    if row.get("missingCwd"):
        raise ValueError("Restore the original OpenCode project directory before resuming.")
    return adopt_detached(workspace, harness="opencode", native_id=row["nativeId"], root=opencode_db(),
                          cwd=row["cwd"], title=row["title"], extra={"opencodeImported": True})
