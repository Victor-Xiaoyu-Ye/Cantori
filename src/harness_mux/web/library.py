"""Index selected conversations by reference. Transcript text stays in the native store."""
from __future__ import annotations

from collections import defaultdict
import json
import os
from pathlib import Path
import re
import uuid

from ..state import FileLock, atomic_json, read_json

NAMES = {"codex": "Codex", "claude": "Claude Code", "agy": "Antigravity",
         "dsh": "DSH", "pi": "Pi", "opencode": "OpenCode", "gemini-cli": "Gemini CLI", "acp": "ACP"}


def adapter(source):
    # A fixed dispatch table, never a user-supplied module or executable.
    from . import acp_history, antigravity, dsh_history, gemini_history, opencode_history, pi_history
    return {"agy": antigravity, "dsh": dsh_history, "pi": pi_history, "opencode": opencode_history,
            "gemini-cli": gemini_history, "acp": acp_history}[source]


def roots(source, args):
    if source in ("codex", "claude"):
        from . import history
        return history.roots(source, args)
    return adapter(source).roots(args)


def _key(paths):
    canonical = [os.path.normcase(os.path.abspath(p)) for p in paths]
    return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(canonical)).hex


def profile(paths):
    # Keep selected sources and last-room pointers separate when a user switches CLI homes.
    # Preserve the profile key used before OpenCode and Gemini CLI were added.
    # A nonstandard root, however, must never reuse another account's rooms.
    home = Path.home()
    prior = ("codex", "claude", "agy", "dsh", "pi")
    identity = [home, *(p for s in prior for p in paths[s])]
    data = home / ".local" / "share" / "opencode"
    for source, defaults in (("opencode", [data / "opencode.db", data / "storage"]),
                             ("gemini-cli", [home / ".gemini" / "tmp"])):
        if _key(paths[source]) != _key(defaults):
            identity.append(home / f"{source}-{_key(paths[source])}")
    return _key(identity)


def locations(args):
    paths = {}
    for source in NAMES:
        try:
            paths[source] = [str(path) for path in roots(source, args)]
        except (OSError, ValueError, RuntimeError):
            # One malformed home must not prevent other drivers from loading.
            # The source-specific list action reports the error in the picker.
            paths[source] = []
    return paths


def reference(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a conversation reference")
    source, native = data.get("source"), data.get("nativeId")
    if (not isinstance(source, str) or source not in NAMES or not isinstance(native, str)
            or not native or len(native) > 256 or any(c in native for c in "/\\\0")):
        raise ValueError("Invalid native conversation")
    return source, native


def scan(source, args):
    if source not in NAMES:
        raise ValueError("Unknown history source")
    if source in ("codex", "claude"):
        from . import history
        return history.scan(source, args)
    return adapter(source).scan(args)


def preview(ref, args):
    source, native = reference(ref)
    if source in ("codex", "claude"):
        from . import history
        record = history.preview(source, native, args)
    else:
        record = adapter(source).preview(native, args)
    if not record or reference(record) != (source, native):
        raise ValueError("Conversation no longer available")
    return record


def project(ref, args, cwd):
    """Verify an unmapped Gemini project against the original conversation hash."""
    record = preview(ref, args)
    if record["source"] != "gemini-cli" or not record.get("needsProject"):
        raise ValueError("This conversation does not require a project")
    return {"cwd": str(adapter("gemini-cli").resolve_project(record, cwd))}


def bind(workspace, ref, *, project=None):
    """Resolve again at send time. Never trust client-supplied metadata."""
    record = preview(ref, workspace.args)
    if record["source"] in ("codex", "claude"):
        from . import adoption
        return adoption.adopt(workspace, record)
    if record["source"] == "gemini-cli" and record.get("needsProject"):
        return adapter("gemini-cli").adopt(workspace, record, cwd=project)
    return adapter(record["source"]).adopt(workspace, record)


def room_id(source, native, scope=""):
    return uuid.uuid5(uuid.NAMESPACE_URL, f"hmux:local:{source}:{native}{scope}").hex


def link(workspace, selections):
    limit = 250 * len(NAMES)
    if not isinstance(selections, list) or not 1 <= len(selections) <= limit:
        raise ValueError(f"Choose 1–{limit} conversations")
    groups = defaultdict(set)
    totals = defaultdict(int)
    for item in selections:
        source, native = reference(item)
        groups[source].add(native)
        totals[source] += 1
        if totals[source] > 250:
            raise ValueError("Choose up to 250 conversations per source")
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
            # Reuse unscoped rooms created by the original importer on upgrade.
            key = room_id(source, native)
            previous = read_json(workspace.directory / (key + ".json"))
            if not previous or previous.get("profile", workspace.profile) != workspace.profile:
                key = room_id(source, native, ":" + workspace.profile)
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
            if source == "acp":
                person.update(agent=row["agent"], name=row["agent"])
            room = dict(id=key, title=title, members=[person], messages=[], mode="parallel",
                        cwd=cwd if cwd and not row.get("missingCwd") else str(Path.cwd()))
            if row.get("projectName"):
                room["projectName"] = row["projectName"]
            if row.get("cwdFallback") or not cwd or row.get("missingCwd"):
                room["unassigned"] = True
            atomic_json(path, dict(id=key, revision=1, title=title, origin=ref, room=room,
                                   profile=workspace.profile,
                                   updated=row.get("updated") or 0))
    return rooms


def summary(record):
    row = {k: record[k] for k in ("id", "title", "updated", "origin") if k in record}
    room = record.get("room", {})
    row["cwd"] = room.get("cwd")
    for key in ("projectName", "unassigned"):
        if key in room:
            row[key] = room[key]
    members = room.get("members")
    if not isinstance(members, list):
        members = []  # Older records can have missing or malformed members.
    row["agents"] = [m.get("harness") for m in members if isinstance(m, dict)]
    return row


def _preferences(workspace):
    return workspace.directory / "preferences" / workspace.profile


def _read_preference(workspace, name):
    # A damaged preference should not prevent the rest of the workspace loading.
    try:
        record = read_json(_preferences(workspace) / name, {})
    except (OSError, ValueError, RecursionError):
        return {}
    return record if isinstance(record, dict) else {}


def welcomed(workspace):
    return _read_preference(workspace, "welcome.json").get("done") is True


def finish_welcome(workspace):
    atomic_json(_preferences(workspace) / "welcome.json", {"done": True})
    return {}


_THEMES = ("system", "light", "dark")


def set_theme(workspace, theme):
    if theme not in _THEMES:
        raise ValueError("Choose system, light or dark")
    atomic_json(_preferences(workspace) / "theme.json", {"theme": theme})
    return theme


def preferences(workspace):
    choices = _read_preference(workspace, "sources.json").get("sources", [])
    theme = _read_preference(workspace, "theme.json").get("theme")
    # No transcripts or draft content. The key is always the server's launch directory.
    last = _read_preference(workspace, _key([Path.cwd()]) + ".json").get("id")
    return {"lastRoom": last, "theme": theme if theme in _THEMES else "system",
            "followed": [s for s in NAMES if isinstance(choices, list) and s != "acp" and s in choices]}


def follow(workspace, sources):
    if not isinstance(sources, list) or any(not isinstance(s, str) or s not in NAMES or s == 'acp' for s in sources):
        raise ValueError("Choose valid history sources")
    choices = [s for s in NAMES if s in sources]
    atomic_json(_preferences(workspace) / "sources.json", {"sources": choices})
    return choices


def remember(workspace, key):
    if not isinstance(key, str) or (key and not re.fullmatch(r"[a-f0-9]{32}", key)):
        raise ValueError("Invalid meeting ID")
    if key:
        record = read_json(workspace.directory / (key + ".json"))
        if not record or record.get("profile", workspace.profile) != workspace.profile:
            raise ValueError("Meeting unavailable")
    atomic_json(_preferences(workspace) / (_key([Path.cwd()]) + ".json"), {"id": key})
    return {}
