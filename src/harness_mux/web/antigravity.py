"""Local Antigravity history. Only an explicit follow-up can contact an App sidecar."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .. import agy_app
from ..config import resolve_state_dir
from ..drivers.agy import AgyDriver
from ..drivers.base import ACTIVE_SESSION_STATUSES
from ..drivers.store import SessionOverlayStore, validate_session_id
from ..state import FileLock, open_shared_read
from . import history
from .adoption import adopt_detached


_CLI_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
_ROOTS = {"app": "antigravity", "cli": "antigravity-cli"}


def roots(args):
    """App then CLI. Both hmux drivers use the OS user's home. GEMINI_CONFIG_DIR
    only changes the Gemini skill install target, never either native store.
    """
    return [Path.home() / ".gemini" / folder for folder in _ROOTS.values()]


def _valid(backend, cid):
    return (backend in ("app", "cli") and isinstance(cid, str) and ".." not in cid
            and cid.lower() not in ("last", "latest")
            and (history._ID if backend == "app" else _CLI_ID).fullmatch(cid))


def _ref(native_id):
    backend, _, cid = native_id.partition(":") if isinstance(native_id, str) else ("", "", "")
    if not _valid(backend, cid):
        raise ValueError("Invalid Antigravity conversation ID")
    return backend, cid


def _children(path):
    if history._stat(path, directory=True):
        try:
            yield from path.iterdir()
        except OSError:
            pass


def _read(path, *, tail=False):
    info = history._stat(path)
    if info:
        try:
            with open_shared_read(path) as stream:
                if tail:
                    return history._tail(stream, info.st_size, history._TAIL)
                return stream.read(history._HEAD)
        except OSError:
            pass
    return b""


def _annotation(root, cid):
    folder = root / "annotations"
    if history._stat(folder, directory=True):
        data = _read(folder / (cid + ".pbtxt"))
        title = re.search(rb'(?m)^title:\s*("(?:[^"\\]|\\.)*")', data)
        if title:
            try:
                return history._text(json.loads(title[1]))
            except ValueError:
                pass
    return ""


def _prompt(step):
    if step.get("type") != "USER_INPUT":
        return ""
    text = history._text(step.get("content"))
    # Input logs can append internal context, open files and workspace metadata.
    text = text.partition("<ADDITIONAL_METADATA>")[0]
    if text.startswith("<USER_REQUEST>"):
        text = text.removeprefix("<USER_REQUEST>").partition("</USER_REQUEST>")[0]
    return text.strip()


def _transcript(path):
    data = _read(path, tail=True)
    # Handle incomplete writes and log rotation. Never pair a compact message
    # with a full-size version from a different step.
    info = history._stat(path)
    truncated = not info or info.st_size > len(data)
    full = None if path.name == "transcript.jsonl" else {}
    messages = []
    for step in history._records(data):
        prompt = _prompt(step)
        if not prompt and not agy_app._final_answer(step):
            continue
        if agy_app._is_truncated_step(step):
            if full is None:
                data_full = _read(path.with_name("transcript_full.jsonl"), tail=True)
                full = {s["step_index"]: s for s in history._records(data_full)
                        if isinstance(s.get("step_index"), int) and (_prompt(s) or agy_app._final_answer(s))}
            index = step.get("step_index")
            original = full.get(index) if isinstance(index, int) else None
            if (original and original.get("created_at") == step.get("created_at")
                    and (_prompt(original) if prompt else agy_app._final_answer(original))):
                step = original
            truncated |= agy_app._is_truncated_step(step)
        msg = {"role": "user" if prompt else "assistant",
               "text": _prompt(step) if prompt else step["content"].strip()}
        try:
            msg["time"] = int(datetime.fromisoformat(history._text(step.get("created_at"))).timestamp() * 1000)
        except (OSError, OverflowError, ValueError):
            pass
        messages.append(msg)
    return history.bounded_messages(messages, truncated)


def _overlays(store):
    """A broken overlay must not hide native histories or other sessions."""
    for folder in _children(store.harness_dir("agy")):
        if not history._stat(folder, directory=True):
            continue
        try:
            validate_session_id(folder.name)
            row = json.loads(_read(folder / "session.json"))
            if (not isinstance(row, dict) or row.get("sessionId") != folder.name
                    or row.get("harness") != "agy" or row.get("ephemeral")):
                continue
            backend, cid = row.get("backend", "cli"), row.get("nativeSessionId")
            if _valid(backend, cid):
                yield (backend, cid), row
        except (ValueError, RecursionError):
            continue


def _event_messages(store, session):
    # hmux stores final replies, not original user prompts. Include timestamps
    # so the UI can distinguish these from turns sent after linking.
    if session:
        data = _read(store.events_path("agy", session["sessionId"]), tail=True)
        for event in history._records(data):
            if event.get("kind") != "turn_completed" or not (text := history._text(event.get("text"))):
                continue
            msg = {"role": "assistant", "text": text}
            ts = event.get("ts")
            if isinstance(ts, (int, float)) and 0 < ts < 10**11:
                msg["time"] = int(ts * 1000)
            yield msg


def _native(root, backend, target):
    """Skip internal agent logs with no real user input."""
    seen = set()
    for folder in _children(root / "brain"):
        cid = folder.name
        if (target and target != (backend, cid)) or not _valid(backend, cid):
            continue
        generated = folder / ".system_generated"
        logs = generated / "logs"
        if not all(history._stat(p, directory=True) for p in (folder, generated, logs)):
            continue
        for filename in ("transcript.jsonl", "transcript_full.jsonl"):
            path = logs / filename
            if not (info := history._stat(path)):
                continue
            seen.add(cid)
            first = next((s for s in history._records(_read(path)) if _prompt(s)), None)
            if first:
                yield cid, path, info, _annotation(root, cid) or _prompt(first), history._cwd(first.get("cwd"))
                break
    # Some CLI versions retain only a native data file. Do not open that
    # database or attempt to use the App's unrelated conversation database.
    if backend == "cli":
        for path in _children(root / "conversations"):
            cid = path.stem
            if (cid not in seen and (not target or target == (backend, cid)) and path.suffix in (".db", ".pb")
                    and history._ID.fullmatch(cid) and (info := history._stat(path))):
                yield cid, None, info, _annotation(root, cid), ""


def _ready_projects():
    # doctor inspects local manifests and lock files only. Both delivery and
    # the Stop observer must work for a follow-up to finish.
    try:
        status = agy_app.doctor()
        if status["globalObserverConfigured"]:
            return {s["projectId"]: Path(s["dataDirectory"]) for s in status["sidecars"]
                    if s["enabled"] and s["running"]}
    except (OSError, ValueError, RecursionError, TypeError):
        pass
    return {}


def _project_folder(project):
    # Use only an unambiguous local file URI. Never mount network paths or
    # turn arbitrary contents of a tool call / prompt into a project folder.
    folders = project["folders"]
    if len(folders) != 1:
        return ""
    try:
        uri = urlsplit(folders[0])
        if uri.scheme != "file" or uri.netloc.lower() not in ("", "localhost") or uri.query or uri.fragment:
            return ""
        path = url2pathname(uri.path)
        if path.replace("\\", "/").startswith("//") or "\0" in path or not history._exists(path):
            return ""
        return str(Path(path))
    except (ValueError, OSError):
        return ""


def _app_metadata(root, entries, overlays, ready):
    """Link only a recorded conversation/project pair. A single running
    sidecar or a single registered project does not establish ownership.
    """
    owners = {cid: set() for backend, cid in entries if backend == "app"}
    if not owners:
        return {}
    for cid, ids in owners.items():
        if pid := history._text(overlays.get(("app", cid), {}).get("appProject")):
            ids.add(pid)
    for folder in _children(root / "sidecar_data"):
        data = folder / "data"
        if (folder.name != "hmux" and not folder.name.startswith("hmux-") and data not in ready.values()
                or not history._stat(folder, directory=True)):
            continue
        for path in _children(data):
            if path.suffix != ".json" or path.stem not in owners:
                continue
            try:
                session = json.loads(_read(path))
            except (ValueError, RecursionError):
                continue
            if (isinstance(session, dict) and session.get("conversationId") == path.stem
                    and (pid := history._text(session.get("project")))):
                owners[path.stem].add(pid)
    if not any(owners.values()):
        return {}
    projects = {}
    try:
        for item in agy_app._read_project_files():
            pid = item["projectId"]
            projects[pid] = item if pid not in projects else None
    except (OSError, ValueError, RecursionError, TypeError):
        pass
    metadata = {}
    for cid, ids in owners.items():
        if len(ids) > 1:
            metadata[cid] = {"resumeAvailable": False, "reason": "project"}
        elif ids:
            pid, = ids
            if not _CLI_ID.fullmatch(pid) or ".." in pid:
                metadata[cid] = {"resumeAvailable": False, "reason": "project"}
                continue
            metadata[cid] = {"projectId": pid}
            if project := projects.get(pid):
                metadata[cid].update(projectName=history.display_text(project["name"])[:120],
                                     cwd=_project_folder(project))
    return metadata


def _same_store(storage, expected):
    try:
        return (isinstance(storage, str) and Path(storage).is_absolute()
                and Path(storage).resolve() == expected.resolve())
    except (ValueError, OSError, RuntimeError):
        return False


def _local_overlay(backend, storage, app_root, cli_root):
    if not storage:  # Legacy overlays lack a profile, require native evidence for continuation.
        return True
    if backend == "cli":
        return _same_store(storage, cli_root)
    if not isinstance(storage, str):
        return False
    sidecar = Path(storage).parent.name
    return bool(sidecar and sidecar != ".." and _same_store(storage, app_root / "sidecar_data" / sidecar / "data"))


def _find(args, target=None):
    config = resolve_state_dir(home=getattr(args, "home", None), state_dir=getattr(args, "state_dir", None),
                               bus_dir=getattr(args, "bus_dir", None), config_path=getattr(args, "config_file", None))
    store = SessionOverlayStore(config["effectiveStateDir"])
    driver = AgyDriver(store, driver_config=config.get("drivers", {}).get("agy"))
    installed = bool(driver.resolve_binary()[0])
    projects = _ready_projects() if not target or target[0] == "app" else {}
    app_root, cli_root = roots(args)
    overlays, conflicts = {}, set()
    for key, session in _overlays(store):
        storage = session.get("nativeStorageRoot")
        if key in overlays or not _local_overlay(key[0], storage, app_root, cli_root):
            conflicts.add(key)
            continue
        overlays[key] = session
    entries = {}
    for backend, root in (("app", app_root), ("cli", cli_root)):
        if (target and target[0] != backend) or not history._stat(root, directory=True):
            continue
        for cid, path, info, title, cwd in _native(root, backend, target):
            entries.setdefault((backend, cid), (path, info.st_mtime_ns // 1_000_000, title, cwd))
    for key, row in overlays.items():
        if not target or key == target:
            if installed and key[0] == "cli" and key not in entries and not row.get("nativeStorageRoot"):
                conflicts.add(key)
            meta = store.meta_path("agy", row["sessionId"])
            if info := history._stat(meta):
                entries.setdefault(key, (None, info.st_mtime_ns // 1_000_000, "", ""))
    app = _app_metadata(app_root, entries, overlays, projects)
    for (backend, cid), (path, updated, title, cwd) in entries.items():
        session = overlays.get((backend, cid), {})
        title = " ".join(history.display_text(title or history._text(session.get("title"))).split())[:120]
        row = dict(source="agy", nativeId=f"{backend}:{cid}", backend=backend, title=title or cid[:8],
                   cwd="", updated=updated, resumeAvailable=True)
        if backend == "cli":
            cwd = history._cwd(session.get("cwd")) or cwd
            row["cwd"] = cwd or str(Path.cwd())
            if not cwd or session.get("cwdFallback"):
                row["cwdFallback"] = True
            if not history._exists(row["cwd"]):
                row["missingCwd"] = True
            if not installed:
                row.update(resumeAvailable=False, reason="cli")
        else:
            row.update(app.get(cid, {}))
            project = row.get("projectId")
            if not projects or project and project not in projects:
                row.update(resumeAvailable=False, reason="sidecar")
            elif not path or path.name != "transcript.jsonl":
                row.update(resumeAvailable=False, reason="transcript")
            elif project and session.get("nativeStorageRoot") and not _same_store(
                    session["nativeStorageRoot"], projects[project]):
                conflicts.add((backend, cid))
        if (backend, cid) in conflicts:
            row.update(resumeAvailable=False, reason="profile")
        if target:
            row.update(_transcript(path) if path else history.bounded_messages(
                _event_messages(store, session), truncated=True))
        yield row


def scan(args):
    return sorted(_find(args), key=lambda row: row["updated"], reverse=True)[:history._MAX_ROWS]


def preview(native_id, args):
    row = next(_find(args, _ref(native_id)), None)
    if not row:
        raise ValueError("Antigravity conversation no longer available")
    return row


def adopt(workspace, record):
    """Bind only a server-resolved preview, preserving the original backend."""
    backend, cid = _ref(record["nativeId"])
    if record.get("reason") in ("profile", "project"):
        raise ValueError("Antigravity history belongs to a different or ambiguous project or profile.")
    if backend == "cli":
        if not record["resumeAvailable"]:
            raise ValueError(AgyDriver.install_hint)
        cwd = Path(record["cwd"])
        if not history._exists(cwd):
            raise ValueError("Restore the original Antigravity CLI project directory before resuming.")
        return adopt_detached(workspace, harness="agy", native_id=cid, cwd=cwd, title=record["title"],
                              root=roots(workspace.args)[1],
                              extra={"backend": "cli", "cwdFallback": bool(record.get("cwdFallback"))})

    if not record["resumeAvailable"]:
        if record.get("reason") == "transcript":
            raise ValueError("The original Antigravity App transcript is unavailable.")
        raise ValueError("Enable the hmux sidecar for this Antigravity App project. "
                         "Check hmux agy-app doctor and hmux agy-app attach --project NAME --apply.")
    store = SessionOverlayStore(workspace.directory.parent)
    with FileLock(workspace.directory / "agy-adoption.lock"):
        # The CLI's App adoption looks up overlay records by native ID alone.
        # Do not let it repurpose an ephemeral or CLI session on a collision.
        matches = [s for s in store.list_sessions("agy") if s.get("nativeSessionId") == cid]
        if len(matches) > 1 or (matches and (matches[0].get("backend") != "app" or matches[0].get("ephemeral"))):
            raise ValueError("Ambiguous Antigravity session. Select the exact session from Sessions.")
        session = store.read_session("agy", matches[0]["sessionId"]) if matches else {}
        if matches and (not session or session.get("nativeSessionId") != cid or session.get("backend") != "app"):
            raise ValueError("Antigravity session changed. Refresh the library.")
        if session.get("status") in ACTIVE_SESSION_STATUSES:
            raise RuntimeError("This Antigravity conversation is busy. Wait for the current turn to finish.")
        project = record.get("projectId")
        if session.get("appProject") and session["appProject"] != project:
            raise ValueError("The Antigravity App project changed. Refresh the library.")
        if session.get("appProject") and session.get("appRequest"):
            sid = session["sessionId"]
        else:
            options = [f"--project={project}"] if project else []
            result = workspace.cli("agy-app", "adopt", f"--conversation={cid}", *options)
            if (result.get("status") != "adopted" or result.get("conversationId") != cid
                    or project and result.get("project") != project):
                raise RuntimeError("Could not adopt this Antigravity App conversation.")
            sid = validate_session_id(result.get("sessionId"))
        return {"harness": "agy", "session": sid, "cwd": record["cwd"]}
