"""Read Gemini CLI's native session files. Discovery never initializes its registry."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re

from ..drivers.gemini_cli import gemini_home, valid_session_id
from ..state import open_shared_read
from . import history
from .adoption import adopt_detached


_SOURCE = "gemini-cli"
_HASH = re.compile(r"[a-f0-9]{64}")
_HIDDEN = history._INJECTED + ("/", "?", "<session_context>", "<hook_context>")


def roots(args):
    return [gemini_home() / "tmp"]


def _children(path):
    if history._stat(path, directory=True):
        try:
            yield from path.iterdir()
        except OSError:
            pass


def _owners(root):
    """Gemini's ProjectRegistry maps absolute paths to slugs, also mirrored on disk."""
    owners = defaultdict(set)
    index = root.parent / "projects.json"
    if (info := history._stat(index)) and info.st_size <= history._INDEX:
        try:
            with open_shared_read(index) as stream:
                data = json.loads(stream.read(history._INDEX))
            if isinstance(data, dict) and isinstance(data.get("projects"), dict):
                for cwd, slug in data["projects"].items():
                    if isinstance(slug, str):
                        owners[slug].add(history._cwd(cwd))
        except (ValueError, OSError, RecursionError):
            pass
    for base in (root, root.parent / "history"):
        for folder in _children(base):
            if not history._stat(folder, directory=True):
                continue
            marker = folder / ".project_root"
            try:
                if history._stat(marker):
                    with open_shared_read(marker) as stream:
                        owners[folder.name].add(history._cwd(stream.read(32768).decode().strip()))
                elif marker.exists() or marker.is_symlink():
                    owners[folder.name].add("")
            except (OSError, ValueError):
                owners[folder.name].add("")
    slugs = defaultdict(set)
    for slug, paths in owners.items():
        for path in paths:
            if path:
                slugs[Path(path)].add(slug)
    return owners, slugs


def _matches(cwd, digest):
    return hashlib.sha256(cwd.encode("utf-8")).hexdigest() == digest


def _project(meta, slug, registry, supplied):
    """Match explicit metadata, never reconstruct a path from its folder name."""
    unavailable = {"cwd": "", "missingCwd": True, "resumeAvailable": False, "reason": "project"}
    digest = history._text(meta.get("projectHash"))
    if not _HASH.fullmatch(digest) or (_HASH.fullmatch(slug) and slug != digest):
        return unavailable
    owners, slugs = registry
    declared = owners.get(slug, set())
    if "" in declared or len({os.path.normcase(p) for p in declared}) > 1:
        return unavailable
    directories = meta.get("directories")
    candidates = list(declared)
    # ProjectRegistry stores lowercase paths on Windows. Resolve the original
    # casing when possible before comparing the case-sensitive project hash.
    if os.name == "nt":
        candidates.extend(str(Path(p).resolve()) for p in declared if history._exists(p))
    if isinstance(directories, list):
        candidates.extend(history._cwd(p) for p in directories[:64])
    candidates.append(str(Path.cwd()))
    if supplied is not None:
        explicit = history._cwd(str(supplied) if isinstance(supplied, Path) else supplied)
        candidates = [str(Path(explicit))] if explicit else []
    for cwd in candidates:
        if not cwd or not _matches(cwd, digest):
            continue
        if declared and not any(Path(cwd) == Path(p) for p in declared):
            return unavailable
        if slugs.get(Path(cwd), set()) - {slug}:
            return unavailable  # another project slug would receive --resume
        if not declared and slug != digest:
            # Without a registry or marker, the CLI will claim the first free
            # slug. Never bind to an arbitrary folder just because its ID fits.
            base = re.sub("[^a-z0-9]+", "-", Path(cwd).name.lower()).strip("-") or "project"
            expected, n = base, 0
            while expected in owners:
                n += 1
                expected = f"{base}-{n}"
            if slug != expected:
                return unavailable
        if not history._exists(cwd):
            return {**unavailable, "cwd": cwd}
        real = Path(cwd).resolve()
        if real != Path(cwd):
            return unavailable  # detached workers use the resolved path
        return {"cwd": cwd}
    if declared and os.name != "nt":
        return unavailable
    return {"cwd": "", "needsProject": True}


def _time(value):
    try:
        dt = datetime.fromisoformat(history._text(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except (ValueError, OSError, OverflowError):
        return 0


def _message(row):
    kind = row.get("type")
    if kind not in ("user", "gemini"):
        return None
    content = row.get("displayContent") if kind == "user" else None
    if content is None:
        content = row.get("content")
    parts = content if isinstance(content, list) else [content]
    chunks = []
    for part in parts:
        if isinstance(part, str):
            chunks.append(part)
        elif isinstance(part, dict) and not part.get("thought") and isinstance(part.get("text"), str):
            chunks.append(part["text"])
    text = history._text("".join(chunks))
    if not text or (kind == "user" and text.startswith(_HIDDEN)):
        return None
    message = {"role": "user" if kind == "user" else "assistant", "text": text}
    if timestamp := _time(row.get("timestamp")):
        message["time"] = timestamp
    return message


def _replay(meta, records):
    """Replay JSONL edits and inclusive tail removals before exposing any text."""
    messages = {}

    def replace(rows):
        messages.clear()
        if isinstance(rows, list):
            for i, row in enumerate(rows):
                if isinstance(row, dict):
                    key = row.get("id")
                    messages[key if isinstance(key, str) else i] = row

    replace(meta.pop("messages", None))
    for row in records:
        if isinstance(key := row.get("$rewindTo"), str):
            while messages:
                if messages.popitem()[0] == key:
                    break
        elif isinstance(patch := row.get("$patch"), dict):
            updates = patch.get("updates")
            for edit in [patch, *(updates if isinstance(updates, list) else [])]:
                if isinstance(edit, dict) and isinstance(key := edit.get("id"), str) and key in messages:
                    if "content" in edit:
                        messages[key]["content"] = edit["content"]
                        messages[key].pop("displayContent", None)
            for op in ("removeIds", "orderIds"):
                if isinstance(keys := patch.get(op), list):
                    for key in keys:
                        if isinstance(key, str) and key in messages:
                            item = messages.pop(key)
                            if op == "orderIds":
                                messages[key] = item
        elif isinstance(key := row.get("id"), str):
            messages[key] = row
        else:
            change = row.get("$set", row)
            if not isinstance(change, dict):
                continue
            if any(k in change and change[k] != meta.get(k) for k in ("sessionId", "projectHash")):
                raise ValueError("Mixed Gemini CLI sessions")
            if "messages" in change:
                replace(change["messages"])
            for k in ("summary", "lastUpdated", "kind", "directories", "subagentMetadata"):
                if k in change:
                    meta[k] = change[k]
    return (msg for row in messages.values() if (msg := _message(row)))


def _read(path, previewing):
    with open_shared_read(path) as stream:
        size = os.fstat(stream.fileno()).st_size
        partial = False
        records = ()
        if path.suffix == ".json":
            if size > history._TAIL:
                return None
            meta = json.loads(stream.read(history._TAIL))
        else:
            meta = json.loads(stream.readline(history._HEAD))
            limit = history._TAIL if previewing else history._HEAD
            partial = size - stream.tell() > limit
            if partial:
                # A scan needs the original prompt as well as recent summary
                # changes. A bounded preview only shows the latest messages.
                prefix = b"" if previewing else stream.read(limit // 2)
                prefix = prefix[:prefix.rfind(b"\n") + 1]
                data = prefix + history._tail(stream, size, limit - len(prefix))
            else:
                data = stream.read(limit)
            records = history._records(data)
        if not isinstance(meta, dict) or not valid_session_id(meta.get("sessionId")):
            return None
        sid = meta["sessionId"]
        if not path.stem.endswith("-" + sid[:8]) or meta.get("kind") == "subagent":
            return None
        visible = _replay(meta, records)
        if meta.get("kind") == "subagent" or meta.get("subagentMetadata"):
            return None
        first = None

        def messages():
            nonlocal first
            for msg in visible:
                if not first or (first["role"] != "user" and msg["role"] == "user"):
                    first = msg
                yield msg

        if previewing:
            preview = history.bounded_messages(messages(), truncated=partial)
        else:
            for msg in messages():
                if msg["role"] == "user":
                    break
        if not first:
            return None
        title = history._text(meta.get("summary")) or first["text"]
        row = dict(source=_SOURCE, nativeId=sid, title=" ".join(history.display_text(title).split())[:120])
        if previewing:
            row.update(preview)
        return row, meta


def _find(target=None, supplied=None):
    root, = roots(None)
    registry = _owners(root)
    found, ambiguous = {}, set()
    for project in _children(root):
        if not history._stat(project, directory=True):
            continue
        for path in _children(project / "chats"):
            if (not path.name.startswith("session-") or path.suffix not in (".json", ".jsonl")
                    or (target and not path.stem.endswith("-" + target[:8])) or not (info := history._stat(path))):
                continue
            try:
                if not (item := _read(path, target is not None)):
                    continue
                row, meta = item
                sid = row["nativeId"]
                if target and sid != target:
                    continue
                # The CLI resolves a full UUID after filtering by its first eight
                # characters. Legacy JSON and migrated JSONL can coexist.
                rank = _time(meta.get("lastUpdated")) or _time(meta.get("startTime"))
                if sid in found:
                    _, slug, old_rank = found[sid]
                    if project.name != slug or old_rank == rank:
                        ambiguous.add(sid)
                    if rank <= old_rank:
                        continue
                row.update(_project(meta, project.name, registry, supplied))
                row["updated"] = rank or info.st_mtime_ns // 1_000_000
                found[sid] = row, project.name, rank
            except (OSError, ValueError, RuntimeError):
                continue
    return [row for sid, (row, _, _) in found.items() if sid not in ambiguous]


def scan(args):
    return sorted(_find(), key=lambda row: row["updated"], reverse=True)[:history._MAX_ROWS]


def preview(native_id, args):
    if not valid_session_id(native_id) or not (rows := _find(native_id)):
        raise ValueError("Gemini CLI session unavailable or ambiguous. Refresh the library.")
    return rows[0]


def resolve_project(record, cwd):
    """The browser supplies only a candidate. Re-read the native owner and hash."""
    sid = record.get("nativeId")
    if record.get("source") == _SOURCE and valid_session_id(sid):
        rows = _find(sid, supplied=cwd)
        if rows and rows[0]["cwd"] and not rows[0].get("missingCwd"):
            return Path(rows[0]["cwd"])
    raise ValueError("Select the original project directory for this Gemini CLI session.")


def validate_resume(native_id, cwd):
    try:
        return resolve_project({"source": _SOURCE, "nativeId": native_id}, cwd) == Path(cwd)
    except (ValueError, OSError, TypeError):
        return False


def adopt(workspace, record, *, cwd=None):
    if record.get("source") != _SOURCE:
        raise ValueError("Invalid Gemini CLI session")
    row = preview(record.get("nativeId"), workspace.args)
    project = resolve_project(row, cwd)
    return adopt_detached(workspace, harness=_SOURCE, native_id=row["nativeId"], cwd=project,
                          root=gemini_home(), title=row["title"], extra={"geminiImported": True})
