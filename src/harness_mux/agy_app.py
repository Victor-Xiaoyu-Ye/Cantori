"""Opt-in local Antigravity App sidecar. Only the App process invokes agentapi."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
import uuid

from .config import ConfigUsageError
from .state import FileLock, atomic_json, build_hmux_subprocess_argv, key, read_json


def add_parser(commands):
    app = commands.add_parser("agy-app", help="Local Antigravity App sidecar and diagnostics")
    actions = app.add_subparsers(dest="app_action", required=True)
    actions.add_parser("doctor", help="Check local App project binding and sidecar lock")
    setup = actions.add_parser("setup", help="Preview App registration. Enable the sidecar in the App")
    setup.add_argument("--apply", action="store_true", help="Back up and register the sidecar and Stop observer")
    recover = actions.add_parser("recover", help="Read a native request receipt without resending")
    recover.add_argument("--request-id", required=True)
    for name in ("serve", "observe-stop", "create", "send", "status", "read", "wait"):
        p = actions.add_parser(name)
        if name in ("serve", "observe-stop"):
            continue
        p.add_argument("--project", help="Expected App project ID (defaults to the configured project)")
        if name != "create":
            p.add_argument("--conversation", required=True, type=uuid.UUID)
        if name in ("create", "send"):
            p.add_argument("--message")
            p.add_argument("--message-file")
            p.add_argument("--request-id", required=True)
            p.add_argument("--model", help="Requested model or tier (App may fall back)")
        if name == "create":
            p.add_argument("--title")
        if name == "send":
            p.add_argument("--after", required=True, help="Request ID of the expected previous turn")
        if name == "wait":
            p.add_argument("--timeout", type=int, default=300)


def _data():
    return Path.home() / ".gemini" / "antigravity" / "sidecar_data" / "hmux" / "data"


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _api(*argv):
    # The App puts its own executable on the sidecar PATH. Never fall back to agy.
    binary = shutil.which("agentapi")
    if not binary or "antigravity-cli" in Path(binary).resolve().parts:
        raise ValueError("App agentapi missing from the sidecar PATH")
    try:
        result = subprocess.run([binary, *argv], stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=15, check=False)
        obj = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise ValueError("agentapi unavailable or response unreadable") from None
    if result.returncode or not isinstance(obj, dict) or obj.get("error"):
        raise ValueError("agentapi rejected the call or could not reach the App")
    body = obj.get("response", obj)
    # The App returns a command-specific envelope inside response.
    envelope = {"new-conversation": "newConversation", "send-message": "sendMessage",
                "get-conversation-metadata": "conversationMetadata"}[argv[0]]
    if isinstance(body, dict) and not body.get("error"):
        body = body.get(envelope, body)
    if not isinstance(body, dict) or body.get("error") or body.get("success") is False:
        raise ValueError("Unexpected agentapi response")
    return body


def _native_id(body):
    return body.get("conversationId") or body.get("conversation_id") or body.get("recipientId")


def _session(root, cid, project):
    record = read_json(root / (cid + ".json"))
    if not record or record["project"] != project:
        raise ConfigUsageError("No hmux App conversation in this project")
    return record


def _transcript(cid):
    return Path.home() / ".gemini" / "antigravity" / "brain" / cid / ".system_generated/logs/transcript.jsonl"


def _input_hash(content):
    if content.startswith("<USER_REQUEST>\n"):
        content = content.split("\n</USER_REQUEST>", 1)[0].removeprefix("<USER_REQUEST>\n")
    return _digest(content.strip())


def _final_answer(step):
    return (step.get("type") == "PLANNER_RESPONSE" and step.get("status") == "DONE"
            and not step.get("tool_calls") and isinstance(step.get("content"), str)
            and bool(step["content"].strip()))


def _snapshot_reply(data, record):
    """Only a final answer at the end of the exact sequence of owned inputs qualifies."""
    inputs = []
    last = {}
    previous_answer = False
    for line in data.splitlines():
        previous_answer = previous_answer or _final_answer(last)
        last = json.loads(line)
        if last["type"] == "USER_INPUT":
            inputs.append(_input_hash(last["content"]))
            previous_answer = False
    if inputs != record["inputs"][:len(inputs)]:
        return "diverged", None
    if inputs != record["inputs"]:
        return "pending", None
    return ("continuation" if previous_answer else "aligned"), last if _final_answer(last) else None


def _observe(root, cid, record, *, foreground=False):
    """The submitted turn owns its first Stop. Sending requires the latest Stop."""
    out = {"conversationId": cid, "project": record["project"], "status": "pending",
           "requestedModel": record["requestedModel"], "requestId": record["requestId"]}
    if record.get("uncertain"):
        return {**out, "status": "delivery_unknown", "error": "Check the App before continuing"}
    stop = read_json(root / (cid + ".stop"), {})
    if stop.get("requestId") != record["requestId"]:
        stop = {}
    if foreground and "foreground" in stop:
        stop = stop["foreground"]
    try:
        with _transcript(cid).open("rb") as stream:
            data = stream.read(stop["size"] if foreground and stop else -1)
        state, answer = _snapshot_reply(data, record)
    except (FileNotFoundError, ValueError, KeyError, TypeError, AttributeError):
        return out
    if state == "diverged":
        return {**out, "status": "failed", "error": "App input history diverged"}
    if state == "pending" or not stop or stop["size"] != len(data):
        return out
    # v1.1.0 only stored size and only accepted fully idle Stops.
    if "sha256" in stop and stop["sha256"] != hashlib.sha256(data).hexdigest():
        return out
    if not foreground and _transcript(cid).stat().st_size != len(data):
        return out
    out.update(terminationReason=stop["reason"], fullyIdle=stop.get("fullyIdle", True),
               continuation=state == "continuation")
    if stop["reason"] != "NO_TOOL_CALL":
        out["status"] = "failed"
    elif answer:
        out.update(status="completed", reply=answer["content"], observedModel=answer.get("model"))
    return out


def observation_summary(session):
    """Expose current native evidence without session bindings or message text."""
    unknown = {"status": "unconfirmed"}
    try:
        cid = str(uuid.UUID(session["nativeSessionId"]))
        root = _data()
        record = _session(root, cid, session["appProject"])
        if record["requestId"] != session.get("appRequest"):
            return unknown
        result = _observe(root, cid, record)
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return unknown
    return {k: result[k] for k in (
        "status", "fullyIdle", "continuation", "terminationReason", "error"
    ) if k in result}


def _stop(root, event):
    if (event.get("hookEventName") != "Stop" or type(event.get("fullyIdle")) is not bool
            or event.get("continuationActive")):
        return
    cid = str(uuid.UUID(event["conversationId"]))
    # App hooks may identify the full log. Only read the public transcript.
    transcript = _transcript(cid)
    if Path(event["transcriptPath"]).expanduser() not in (transcript, transcript.with_name("transcript_full.jsonl")):
        return
    record = read_json(root / (cid + ".json"))
    if (not record or record.get("uncertain")
            or _input_hash(event["lastUserInput"]) != record["inputs"][-1]):
        return
    data = transcript.read_bytes()
    state, answer = _snapshot_reply(data, record)
    reason = "ERROR" if event.get("error") else event["terminationReason"]
    if state not in ("aligned", "continuation") or (reason == "NO_TOOL_CALL" and not answer):
        return
    # Native async completions can append SYSTEM_MESSAGE and a second reply before
    # the detached worker wakes up. Keep the first boundary without storing text.
    path = root / (cid + ".stop")
    previous = read_json(path, {})
    stop = {"requestId": record["requestId"], "reason": reason, "fullyIdle": event["fullyIdle"],
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if previous.get("requestId") == record["requestId"]:
        if previous["size"] > len(data) or previous["reason"] != "NO_TOOL_CALL":
            return
        if previous["size"] == len(data) and reason == "NO_TOOL_CALL":
            return
        if "sha256" in previous and hashlib.sha256(data[:previous["size"]]).hexdigest() != previous["sha256"]:
            return
        stop["foreground"] = previous.get("foreground", previous)
    elif state == "continuation":
        # A late wake must not stand in for a missing foreground Stop.
        return
    atomic_json(path, stop)


def _metadata(cid, project):
    body = _api("get-conversation-metadata", cid)
    meta = body.get("metadata", body)
    if not isinstance(meta, dict) or not meta:
        raise ValueError("Missing conversation metadata")
    if _native_id(meta) not in (None, cid) or (meta.get("projectId") or meta.get("project_id")) not in (None, project):
        raise ValueError("App metadata disagrees with the conversation or project")
    return meta.get("status") or meta.get("state")


def _dispatch(root, project, req):
    if req["project"] != project:
        raise ConfigUsageError("Project does not match the active App sidecar")
    cid = str(uuid.UUID(req["conversationId"])) if req.get("conversationId") else None
    if req["action"] == "status":
        record = _session(root, cid, project)
        status = _metadata(cid, project)
        out = _observe(root, cid, record)
        out.pop("reply", None)
        return {**out, "nativeStatus": status}
    if req["action"] not in ("create", "send") or bool(cid) != (req["action"] == "send"):
        raise ConfigUsageError("Invalid App operation")
    rid = req["requestId"]
    receipt = root / ("request-" + key(rid) + ".json")
    fingerprint = _digest(json.dumps(req, sort_keys=True))
    old = read_json(receipt)
    if old:
        if old["fingerprint"] != fingerprint:
            raise ConfigUsageError("Request ID reused with different input")
        return old["result"]
    inputs = []
    if cid:
        record = _session(root, cid, project)
        if req.get("after") != record["requestId"]:
            raise ValueError("Previous request ID changed")
        status = _metadata(cid, project)
        if status is not None and status not in ("IDLE", "idle", "COMPLETED", "completed"):
            raise ValueError("App is busy or its state is unknown")
        observed = _observe(root, cid, record)
        if observed["status"] != "completed":
            detail = observed.get("error") or observed.get("terminationReason") or "awaiting current Stop"
            raise ValueError(f"Previous App turn unconfirmed or changed: {detail}")
        inputs = record["inputs"]
        argv = ["send-message", "--as-user"]
    else:
        argv = ["new-conversation"]
        if req.get("title"):
            argv.append("--title=" + req["title"])
    if req.get("model"):
        argv.append("--model=" + req["model"])
    argv.extend(["--", *([cid] if cid else []), req["message"]])
    # Persist before dispatch. Never automatically repeat an ambiguous write.
    unknown = {"status": "delivery_unknown", "requestId": rid, "recoveryHint": "Inspect the App before retrying"}
    atomic_json(receipt, {"fingerprint": fingerprint, "result": unknown})
    if cid:
        atomic_json(root / (cid + ".json"), {**record, "uncertain": True})
    try:
        response = _api(*argv)
        if (response.get("projectId") or response.get("project_id")) not in (None, project):
            return unknown
        if not cid:
            cid = str(uuid.UUID(str(_native_id(response))))
            if (root / (cid + ".json")).exists():
                return unknown
        elif _native_id(response) != cid:
            return unknown
    except (ValueError, OSError):
        return unknown
    out = {"status": "accepted", "conversationId": cid, "project": project,
           "requestId": rid, "requestedModel": req.get("model")}
    atomic_json(root / (cid + ".json"), {**out, "inputs": inputs + [_digest(req["message"].strip())]})
    atomic_json(receipt, {"fingerprint": fingerprint, "result": out})
    return out


def _serve(root):
    data = os.getenv("ANTIGRAVITY_EXECUTABLE_DATA_DIR")
    project = os.getenv("ANTIGRAVITY_PROJECT_ID")
    if not data or Path(data).resolve() != root.resolve() or not project:
        raise ConfigUsageError("Launch from the App sidecar named hmux with projectId configured")
    with FileLock(root / "serve.lock", timeout=0):
        while True:
            try:
                (root / "in.json").replace(root / "active.json")
            except FileNotFoundError:
                time.sleep(0.25)
                continue
            packet = read_json(root / "active.json")
            (root / "active.json").unlink()
            if packet["expires"] < time.time():
                continue
            try:
                result = _dispatch(root, project, packet["request"])
            except (OSError, ValueError, KeyError, TypeError) as error:
                result = {"status": "failed", "error": str(error)}
            atomic_json(root / "out.json", {"nonce": packet["nonce"], "result": result})


def _exchange(root, req):
    if not root.is_dir():
        raise ConfigUsageError("Enable the hmux App sidecar first")
    with FileLock(root / "client.lock"):
        nonce = uuid.uuid4().hex
        path = root / "in.json"
        atomic_json(path, {"nonce": nonce, "request": req, "expires": time.time() + 5})
        try:
            deadline = time.monotonic() + 37
            while time.monotonic() < deadline:
                response = read_json(root / "out.json")
                if response and response["nonce"] == nonce:
                    return response["result"]
                time.sleep(0.1)
        finally:
            path.unlink(missing_ok=True)
        if req["action"] == "status":
            return {"status": "timeout"}
        return {"status": "delivery_unknown", "recoveryHint": "Check sidecar and reuse the same request ID"}


def run(args, message):
    root = _data()
    action = args.app_action
    if action == "setup":
        return setup(args.apply)
    if action == "doctor":
        return doctor()
    if action == "serve":
        return _serve(root)
    if action == "observe-stop":
        try:
            _stop(root, json.load(sys.stdin))
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            pass  # Observation is optional and must never hold a conversation open.
        return {"decision": "allow"}
    if action == "recover":
        receipt = read_json(root / ("request-" + key(args.request_id) + ".json"), {})
        ack = receipt.get("result", {})
        if ack.get("requestId") != args.request_id:
            raise ConfigUsageError("No matching App receipt. Inspect the App before retrying")
        if ack.get("status") != "accepted":
            return ack
        cid = str(uuid.UUID(ack["conversationId"]))
        record = _session(root, cid, ack["project"])
        if record["requestId"] != args.request_id:
            return {"status": "superseded", "conversationId": cid}
        return _observe(root, cid, record, foreground=True)
    args.project = args.project or project_id()
    cid = str(args.conversation) if action != "create" else None
    if action in ("read", "wait"):
        if getattr(args, "timeout", 0) < 0:
            raise ConfigUsageError("Timeout must be nonnegative")
        record = _session(root, cid, args.project)
        deadline = time.monotonic() + getattr(args, "timeout", 0)
        while True:
            result = _observe(root, cid, record)
            if action == "read" or result["status"] != "pending":
                return result
            if time.monotonic() >= deadline:
                return {**result, "status": "timeout"}
            time.sleep(1)
    req = {"action": action, "project": args.project, "conversationId": cid}
    if action in ("create", "send"):
        if not message or not message.strip() or not args.request_id.strip():
            raise ConfigUsageError("A nonblank message and request ID are required")
        req.update(message=message, model=args.model, requestId=args.request_id, title=getattr(args, "title", None))
        if cid:
            req["after"] = args.after
    return _exchange(root, req)


def setup(apply):
    """Only own the hmux command and observer. The App owns enablement and project selection."""
    from .harnesses.setup import BACKUP_DIR, _restore, _snapshot, _validate_path

    home = (Path.home() / ".gemini/config").resolve()
    manifest = home / "sidecars/hmux/sidecar.json"
    hooks = home / "hooks.json"
    for path in (manifest, hooks):
        _validate_path(home, path)
        if path.is_symlink():
            raise ConfigUsageError(f"Refusing to replace a linked file: {path}")
    sidecar = read_json(manifest, {})
    handlers = read_json(hooks, {})
    if not isinstance(sidecar, dict) or not isinstance(handlers, dict):
        raise ConfigUsageError("Expected JSON objects for App sidecar and hooks")
    if sidecar and (sidecar.get("args", [])[-2:] != ["agy-app", "serve"] or "builtin" in sidecar):
        raise ConfigUsageError("The hmux sidecar name is already in use")
    old = handlers.get("hmux-observe", {})
    events = old.get("Stop", []) if isinstance(old, dict) else []
    if old and (len(events) != 1 or "agy-app observe-stop" not in events[0].get("command", "")):
        raise ConfigUsageError("The hmux-observe name is already in use")
    argv = build_hmux_subprocess_argv(["agy-app", "serve"])
    observer = [*argv[:-1], "observe-stop"]
    command = subprocess.list2cmdline(observer) if os.name == "nt" else shlex.join(observer)
    entry = events[0] if events else {"type": "command", "timeout": 5}
    proposed = {
        hooks: {**handlers, "hmux-observe": {**old, "Stop": [{**entry, "command": command}]}},
        manifest: {"restart_policy": "on-failure", **sidecar, "command": argv[0], "args": argv[1:]},
    }
    original = {manifest: sidecar, hooks: handlers}
    changes = [p for p in proposed if proposed[p] != original[p]]
    result = {"changes": [str(p) for p in changes], "applied": False,
              "next": "Enable hmux in the App and run hmux agy-app doctor"}
    if not apply or not changes:
        return result
    with FileLock(_data() / "client.lock", timeout=0):
        if any(read_json(p, {}) != original[p] for p in changes):
            raise ConfigUsageError("App configuration changed during setup. Run setup again")
        backup, record = _snapshot(home, home / BACKUP_DIR, "agy-app", changes)
        try:
            for path in changes:
                atomic_json(path, proposed[path])
        except OSError:
            _restore(home, backup, record)
            raise
    return {**result, "applied": True, "backup": str(backup)}


def project_id():
    settings = read_json(Path.home() / ".gemini/config/config.json", {})
    entry = settings.get("sidecars", {}).get("hmux", {})
    project = entry.get("projectId")
    if entry.get("enabled") is not True or not isinstance(project, str) or not project.strip():
        raise ConfigUsageError("Enable the hmux App sidecar and bind a project. Run hmux agy-app doctor")
    return project


def doctor():
    root = _data()
    try:
        project_id()
        configured = True
    except (ValueError, OSError, AttributeError):
        configured = False
    running = False
    if (root / "serve.lock").is_file():
        try:
            with FileLock(root / "serve.lock", timeout=0, create=False):
                pass
        except TimeoutError:
            running = True
        except OSError:
            pass
    try:
        observer = read_json(Path.home() / ".gemini/config/hooks.json", {}).get("hmux-observe", {})
        observer_configured = observer.get("enabled", True) and any(
            "agy-app observe-stop" in entry.get("command", "") for entry in observer.get("Stop", []))
    except (ValueError, OSError, AttributeError, TypeError):
        observer_configured = False
    return {"configured": configured, "sidecarRunning": running, "globalObserverConfigured": observer_configured,
            "available": configured and running, "dataDirectory": str(root)}


def run_turn(session, request_id, model, message, accepted):
    """One native turn under the usual detached runner's exclusive session lock."""
    root = _data()
    project = session["appProject"]
    cid = session.get("nativeSessionId")
    req = {"action": "send" if cid else "create", "conversationId": cid,
           "project": project, "message": message, "model": model, "requestId": request_id,
           "title": None if cid else session.get("title")}
    if cid:
        req["after"] = session["appRequest"]
    ack = _exchange(root, req)
    if ack.get("status") == "failed":
        raise ValueError(ack.get("error") or "App refused delivery")
    if ack.get("status") != "accepted":
        return {"status": "delivery_unknown", "error": "Inspect hmux agy-app recover --request-id before retrying"}
    native = str(uuid.UUID(ack["conversationId"]))
    if ack.get("requestId") != request_id or ack.get("project") != project or cid and cid != native:
        raise ValueError("App acknowledgement mismatch")
    accepted(native)
    record = _session(root, native, project)
    if record["requestId"] != request_id:
        raise ValueError("App conversation advanced during delivery")
    deadline = time.monotonic() + 3600
    previous = None
    while True:
        # Check file signatures while waiting. Never repeatedly rescan a long unchanged history.
        signature = []
        for path in (_transcript(native), root / (native + ".stop")):
            try:
                signature.append(path.stat().st_mtime_ns)
            except FileNotFoundError:
                signature.append(None)
        if previous != signature:
            result = _observe(root, native, record, foreground=True)
            if result["status"] != "pending":
                return result
            previous = signature
        if time.monotonic() >= deadline:
            raise ValueError("App completion unconfirmed. Inspect the App and observer before sending again")
        time.sleep(0.5)
