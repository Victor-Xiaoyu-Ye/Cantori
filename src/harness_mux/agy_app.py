"""Opt-in local Antigravity App sidecar. Only the App process invokes agentapi."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

from .config import ConfigUsageError
from .state import FileLock, atomic_json, key, read_json


def add_parser(commands):
    app = commands.add_parser("agy-app", help="Experimental local Antigravity App sidecar")
    actions = app.add_subparsers(dest="app_action", required=True)
    for name in ("serve", "observe-stop", "create", "send", "status", "read", "wait"):
        p = actions.add_parser(name)
        if name in ("serve", "observe-stop"):
            continue
        p.add_argument("--project", required=True, help="Expected App project ID")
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
    if not isinstance(body, dict) or body.get("error"):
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


def _observe(root, cid, record):
    """Match the whole sequence of user inputs before returning any assistant text."""
    inputs, reply, model = [], None, None
    out = {"conversationId": cid, "project": record["project"], "status": "pending",
           "requestedModel": record["requestedModel"], "requestId": record["requestId"]}
    if record.get("uncertain"):
        return {**out, "status": "delivery_unknown", "error": "Check the App before continuing"}
    try:
        with _transcript(cid).open(encoding="utf-8") as stream:
            for line in stream:
                step = json.loads(line)
                if step["type"] == "USER_INPUT":
                    inputs.append(_input_hash(step["content"]))
                    reply = model = None
                elif step["type"] == "PLANNER_RESPONSE" and step.get("status") == "DONE":
                    reply, model = step.get("content"), step.get("model")
    except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return out
    if inputs != record["inputs"][:len(inputs)]:
        return {**out, "status": "failed", "error": "App input history diverged"}
    if inputs != record["inputs"]:
        return out
    if isinstance(reply, str) and reply:
        out.update(reply=reply, observedModel=model)
    stop = read_json(root / (cid + ".stop"))
    if stop and stop["requestId"] == record["requestId"] and stop["size"] == _transcript(cid).stat().st_size:
        out["terminationReason"] = stop["reason"]
        if stop["reason"] != "NO_TOOL_CALL":
            out["status"] = "failed"
        elif out.get("reply"):
            out["status"] = "completed"
    return out


def _stop(root, event):
    if event.get("hookEventName") != "Stop" or event.get("fullyIdle") is not True:
        return
    cid = str(uuid.UUID(event["conversationId"]))
    # App hooks may identify the full log. Only read the public transcript.
    transcript = _transcript(cid)
    if Path(event["transcriptPath"]).expanduser() not in (transcript, transcript.with_name("transcript_full.jsonl")):
        return
    record = read_json(root / (cid + ".json"))
    if not record or _input_hash(event["lastUserInput"]) != record["inputs"][-1]:
        return
    atomic_json(root / (cid + ".stop"), {"requestId": record["requestId"], "reason": event["terminationReason"],
                                      "size": transcript.stat().st_size})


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
        if _observe(root, cid, record)["status"] != "completed":
            raise ValueError("Previous App turn is unconfirmed or the conversation changed")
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
        elif _native_id(response) not in (None, cid):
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
    if action == "serve":
        return _serve(root)
    if action == "observe-stop":
        try:
            _stop(root, json.load(sys.stdin))
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            pass  # Observation is optional and must never hold a conversation open.
        return {"decision": "allow"}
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
