"""Optional import of existing hmux ACP sessions. Never launch an adapter to discover it."""
from __future__ import annotations

import json
from pathlib import Path
import re

from ..config import resolve_state_dir
from ..drivers.acp_profiles import probe_acp_profiles
from ..drivers.base import ACTIVE_SESSION_STATUSES
from ..drivers.store import SessionOverlayStore, validate_session_id
from ..state import open_shared_read
from . import history


def _config(args):
    return resolve_state_dir(home=args.home, state_dir=args.state_dir, bus_dir=args.bus_dir,
                             config_path=args.config_file)


def roots(args):
    return [SessionOverlayStore(_config(args)["effectiveStateDir"]).harness_dir("acp")]


def _record(folder, installed, *, include_messages=False):
    sid = folder.name
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", sid) or sid == "last":
        return None
    validate_session_id(sid)
    path = folder / "session.json"
    if not history._stat(folder, directory=True) or not (info := history._stat(path)):
        return None
    if info.st_size > history._INDEX:
        return None
    with open_shared_read(path) as stream:
        row = json.loads(stream.read(history._INDEX))
    if (not isinstance(row, dict) or row.get("sessionId") != sid or row.get("harness") != "acp"
            or row.get("ephemeral") or row.get("archived") or not history._text(row.get("nativeSessionId"))):
        return None
    agent = history._text(row.get("acpAgent"))
    if not agent:
        return None
    cwd = history._text(row.get("cwd"))
    title = history.display_text(history._text(row.get("title")) or agent)[:120]
    item = dict(source="acp", agent=agent, nativeId=sid, title=title, cwd=cwd,
                updated=info.st_mtime_ns // 1_000_000, resumeAvailable=True)
    if not Path(cwd).is_absolute() or not Path(cwd).is_dir():
        item["missingCwd"] = True
    recovery = row.get("acpRecovery")
    if agent not in installed:
        item.update(resumeAvailable=False, reason="profile")
    elif (row.get("singleTurnOnly") or not isinstance(recovery, dict)
          or recovery.get("method") not in ("session/load", "session/resume")):
        item.update(resumeAvailable=False, reason="singleTurn")
    elif row.get("status") in ACTIVE_SESSION_STATUSES:
        item.update(resumeAvailable=False, reason="busy")
    if include_messages:
        # Only completed response text is part of the public transcript.
        events = folder / "events.jsonl"
        messages = []
        if meta := history._stat(events):
            with open_shared_read(events) as stream:
                data = history._tail(stream, meta.st_size, history._TAIL)
            for event in history._records(data):
                if event.get("kind") == "turn_completed" and (text := history._text(event.get("text"))):
                    messages.append({"role": "assistant", "text": text})
        item.update(history.bounded_messages(messages, truncated=True))
    return item


def _find(args, target=None):
    config = _config(args)
    folder = SessionOverlayStore(config["effectiveStateDir"]).harness_dir("acp")
    if not history._stat(folder, directory=True):
        return
    profiles = probe_acp_profiles(config.get("drivers", {}).get("acp"))
    installed = {profile["name"] for profile in profiles if profile["installed"]}
    for path in folder.iterdir():
        if target is not None and path.name != target:
            continue
        try:
            if item := _record(path, installed, include_messages=target is not None):
                yield item
        except (ValueError, OSError, RecursionError):
            continue


def scan(args):
    return sorted(_find(args), key=lambda r: r["updated"], reverse=True)[:history._MAX_ROWS]


def preview(native_id, args):
    row = next(_find(args, native_id), None)
    if not row:
        raise ValueError("Local hmux session no longer available")
    return row


def adopt(workspace, record):
    if not record.get("resumeAvailable") or record.get("missingCwd"):
        raise ValueError("This ACP session cannot be resumed. Check its profile and original directory.")
    return {"harness": "acp", "agent": record["agent"], "session": record["nativeId"], "cwd": record["cwd"]}
