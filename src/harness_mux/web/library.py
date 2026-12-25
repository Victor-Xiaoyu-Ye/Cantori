"""Index selected conversations by reference. Transcript text stays in the native store."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import uuid

from ..state import FileLock, atomic_json, read_json

NAMES = {"codex": "Codex", "claude": "Claude Code", "agy": "Antigravity"}


def reference(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a conversation reference")
    source, native = data.get("source"), data.get("nativeId")
    if (not isinstance(source, str) or source not in NAMES or not isinstance(native, str)
            or not native or len(native) > 256 or any(c in native for c in "/\\\0")):
        raise ValueError("Invalid native conversation")
    return source, native


def scan(source, args):
    if source == "agy":
        from . import antigravity
        return antigravity.scan(args)
    if source not in ("claude", "codex"):
        raise ValueError("Unknown history source")
    from . import history
    return history.scan(source, args)


def preview(ref, args):
    source, native = reference(ref)
    if source == "agy":
        from . import antigravity
        record = antigravity.preview(native, args)
    else:
        from . import history
        record = history.preview(source, native, args)
    if not record or reference(record) != (source, native):
        raise ValueError("Conversation no longer available")
    return record


def bind(workspace, ref):
    """Resolve again against the local store at send time. No client-supplied paths."""
    record = preview(ref, workspace.args)
    if record["source"] == "agy":
        from . import antigravity
        return antigravity.adopt(workspace, record)
    from . import adoption
    return adoption.adopt(workspace, record)


def room_id(source, native):
    return uuid.uuid5(uuid.NAMESPACE_URL, f"hmux:local:{source}:{native}").hex


def link(workspace, selections):
    if not isinstance(selections, list) or not 1 <= len(selections) <= 1000:
        raise ValueError("Choose 1–1000 conversations")
    groups = defaultdict(set)
    for item in selections:
        source, native = reference(item)
        groups[source].add(native)
    records = {}
    for source, ids in groups.items():
        for row in scan(source, workspace.args):
            if row.get("source") == source and row["nativeId"] in ids:
                records[(source, row["nativeId"])] = row
    if len(records) != sum(map(len, groups.values())):
        raise ValueError("Some conversations changed. Refresh the list and select them again.")
    # Repeated imports preserve the original room, its local title and subsequent turns.
    rooms = []
    with FileLock(workspace.directory / "rooms.lock"):
        for source, native in dict.fromkeys(map(reference, selections)):
            key = room_id(source, native)
            rooms.append(key)
            path = workspace.directory / (key + ".json")
            if path.exists():
                continue
            row = records[source, native]
            title = (row.get("title") or NAMES[source]).strip()[:180] or NAMES[source]
            cwd = row.get("cwd") or ""
            ref = {"source": source, "nativeId": native}
            person = dict(key=uuid.uuid4().hex, name=NAMES[source], harness=source, role="",
                          cwd=cwd, origin=ref, originTitle=title)
            room = dict(id=key, title=title, members=[person], messages=[], mode="parallel",
                        cwd=cwd if cwd and not row.get("missingCwd") else str(Path.cwd()))
            atomic_json(path, dict(id=key, revision=1, title=title, origin=ref, room=room,
                                   updated=row.get("updated") or 0))
    return rooms


def summary(record):
    row = {k: record[k] for k in ("id", "title", "updated", "origin") if k in record}
    room = record.get("room", {})
    row["cwd"] = room.get("cwd")
    members = room.get("members")
    if not isinstance(members, list):
        members = []  # Older records can have missing or malformed members.
    row["agents"] = [m.get("harness") for m in members if isinstance(m, dict)]
    return row


def welcome_path(workspace):
    return workspace.directory / "preferences" / "welcome.json"


def welcomed(workspace):
    return bool(read_json(welcome_path(workspace), {}).get("done"))


def finish_welcome(workspace):
    atomic_json(welcome_path(workspace), {"done": True})
    return {}
