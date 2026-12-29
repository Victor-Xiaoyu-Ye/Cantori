"""Small allowlist over the installed CLI. Browser data never selects an executable or flag."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

from . import library
from .live import TERMINAL, TurnProgress
from .. import __version__
from ..drivers.base import TERMINAL_SESSION_STATUSES
from ..drivers.watch import extract_quiet_text
from ..organization import is_thread_id
from ..state import FileLock, atomic_json, build_hmux_subprocess_argv, read_json


def field(data, key, limit=256, *, optional=False):
    value = data.get(key, "")
    if (not isinstance(value, str) or "\0" in value or len(value) > limit
            or (not optional and not value.strip())):
        raise ValueError(f"Invalid {key}")
    return value


def pick(data, keys):
    return {k: data[k] for k in keys.split() if k in data}


def turn_summary(result, target):
    """Match the submitted turn even if another client has since used this session."""
    if "thread" in result:
        turns = result["thread"].get("turns") or []
        turn = next((t for t in reversed(turns) if not target or t["id"] == target), {})
        if not turn:
            return {"status": "unavailable" if target else "idle", "text": ""}
        return {"turn": turn["id"], "status": turn.get("status") or "unknown",
                "text": extract_quiet_text({"turn": turn}), "error": turn.get("error")}

    session = result["session"]
    tid = target or session.get("activeTurnId") or session.get("lastTurnId")
    events = [e for e in result["events"] if e.get("turnId") == tid]
    terminal = next((e for e in reversed(events) if e["kind"] in TERMINAL), None)
    status = "unavailable" if tid else "idle"
    if tid and tid == session.get("activeTurnId"):
        status = "running"
    if terminal:
        status = terminal.get("status") or terminal["kind"].removeprefix("turn_")
    # A newer active turn should not hide the final answer for this one.
    window = {"events": events, "session": {"lastTurnId": tid, "harness": session["harness"]}}
    text = extract_quiet_text(window, last=status == "completed")
    if status == "completed" and session["harness"] == "acp" and terminal.get("stopReason") != "end_turn":
        status = "incomplete"
    return {"turn": tid, "status": status, "text": text,
            "error": (terminal or {}).get("error"), "gaps": bool(result.get("gaps"))}


def command_help():
    """Generate a searchable reference from the same parser as the terminal."""
    from ..cli import parser

    output = {}

    def visit(p, name):
        children = next((a.choices for a in p._actions if isinstance(a, argparse._SubParsersAction)), {})
        if not children:
            output[name] = p.format_help()
        for key, child in children.items():
            if not key.startswith("_") and key != "rpc":
                visit(child, f"{name} {key}")

    visit(parser(branded=True), "cantori")
    return output


class Workspace:
    def __init__(self, args, directory):
        self.args = args
        self.sources = library.locations(args)
        self.profile = library.profile(self.sources)
        self.directory = directory
        self.progress = TurnProgress(directory.parent)
        self.options = ["--node=local"]
        for key in ("home", "config_file", "state_dir", "bus_dir", "binary", "app_socket", "as_agent", "sender"):
            value = getattr(args, key)
            if value is not None:
                flag = "as" if key == "as_agent" else key.replace("_", "-")
                self.options.append(f"--{flag}={value}")
        if args.external:
            self.options.append("--external")

    def cli(self, *argv, body="", text=False):
        command = build_hmux_subprocess_argv([*self.options, *argv])
        # Portable installs use -I, which ignores PYTHONIOENCODING on Windows.
        command[1:1] = ["-X", "utf8", "-P"]
        try:
            process = subprocess.run(command,
                                     input=body.encode(), capture_output=True, timeout=90,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                     env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except subprocess.TimeoutExpired:
            raise RuntimeError("CLI timeout. Check the session before resending.") from None
        if process.returncode == 4 and argv[0] == "interrupt" and process.stdout:
            # Detached drivers report a successful interruption with exit code 4.
            interrupted = json.loads(process.stdout)
            if interrupted.get("interrupted") is True:
                return interrupted
        if process.returncode:
            try:
                info = json.loads(process.stderr or process.stdout)
            except ValueError:
                info = {}
            reason = info.get("error") or info.get("status") or f"Cantori exited with {process.returncode}"
            raise RuntimeError(str(reason)[:1500])
        return process.stdout.decode() if text else json.loads(process.stdout)

    def history(self, op, data):
        if op == "history":
            rows = []
            for path in self.directory.glob("*.json"):
                record = read_json(path)
                if record and record.get("profile", self.profile) == self.profile:
                    rows.append(library.summary(record))
            return sorted(rows, key=lambda row: row["updated"], reverse=True)
        key = field(data, "id")
        if not re.fullmatch("[a-f0-9]{32}", key):
            raise ValueError("Invalid meeting ID")
        path = self.directory / (key + ".json")
        with FileLock(self.directory / "rooms.lock"):
            record = read_json(path)
            if record and record.get("profile", self.profile) != self.profile:
                raise ValueError("Meeting unavailable for this profile")
            if op == "load" and record:
                return record
            if data.get("revision") != (record or {}).get("revision", 0):
                raise RuntimeError("Meeting changed in another tab. Reopen it before continuing.")
            if op == "delete" and record:
                path.unlink()
                return {}
            if op != "save" or not isinstance(data.get("room"), dict):
                raise ValueError("Meeting unavailable")
            if not isinstance(data["room"].get("members", []), list):
                raise ValueError("Expected a list of meeting members")
            record = dict(pick(record or {}, "origin"), id=key, profile=self.profile, revision=data["revision"] + 1,
                          updated=int(time.time() * 1000),
                          title=field(data["room"], "title"), room=data["room"])
            atomic_json(path, record)
            return {**library.summary(record), "revision": record["revision"]}

    def dispatch(self, data):
        op = field(data, "action")
        if op == "branch":
            return self.branch(data)
        if op == "session.check":
            return self.check_session(data)
        if op == "progress":
            return self.progress.poll(data.get("tickets"))
        if op == "media.preview":
            from . import media
            return media.preview(self, data)
        if op in {"history", "load", "save", "delete"}:
            return self.history(op, data)
        if op == "workspace.focus":
            return library.remember(self, data.get("id"))
        if op == "workspace.follow":
            return library.follow(self, data.get("sources"))
        if op == "workspace.theme":
            return library.set_theme(self, data.get("theme"))
        if op == "welcome.done":
            return library.finish_welcome(self)
        if op == "native.list":
            return library.scan(field(data, "source"), self.args)
        if op == "native.preview":
            return library.preview(data, self.args)
        if op == "native.link":
            rooms = library.link(self, data.get("selections"))
            library.finish_welcome(self)
            return rooms
        if op == "native.project":
            return library.project(data, self.args, field(data, "project", 4096))
        if op == "native.bind":
            return library.bind(self, data, project=field(data, "project", 4096, optional=True) or None)
        if op == "commands":
            return command_help()
        if op == "report":
            reports = {"snapshot": ["snapshot"], "harnesses": ["harness", "doctor"],
                       "nodes": ["node", "list"], "tunnels": ["tunnel", "list"], "models": ["models"]}
            report = field(data, "report")
            if report not in reports:
                raise ValueError("Unknown report")
            return self.cli(*reports[report], "--format=text", text=True)
        if op == "init":
            drivers = self.cli("harness", "doctor")["drivers"]
            if cli := drivers.get("agy", {}).get("backends", {}).get("cli"):
                drivers["agy"]["installed"] = cli["installed"]
            return {"version": __version__, "cwd": str(Path.cwd()), "welcomed": library.welcomed(self),
                    "sources": self.sources, "windows": os.name == "nt",
                    **library.preferences(self),
                    "profiles": [pick(p, "name installed") for p in drivers.get("acp", {}).get("profiles", [])],
                    "drivers": {k: pick(v, "installed installedProfiles capabilities") for k, v in drivers.items()}}
        if op == "sessions":
            result = self.cli("list", "--harness=all", "--limit=100")
            return {"sessions": [pick(row, "sessionId harness title name status provider model cwd updatedAt")
                                 for row in result.get("sessions", [])],
                    "warnings": result.get("harnessWarnings", {})}
        if op in {"mail.list", "mail.read", "mail.send", "mail.ack", "inbox.list", "inbox.push", "inbox.ack"}:
            return self.bus(op, data)
        if op not in {"create", "read", "send", "fork", "interrupt"}:
            raise ValueError("Unknown action")
        harness = field(data, "harness")
        if harness not in library.NAMES:
            raise ValueError("Unknown harness")
        args = [op, f"--harness={harness}"]
        if op != "create":
            sid = field(data, "session")
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", sid) or sid == "last":
                raise ValueError("Expected a local session ID")
            args.append(f"--session={sid}")
            if harness == "codex":
                if op == "send":
                    args.append("--mode=start")  # Do not steer a turn running in another client.
                if provider := field(data, "provider", optional=True):
                    args.append(f"--provider={provider}")
        if op == "read":
            turn = field(data, "turn", optional=True)
            if not turn:
                args.append("--last")
            else:
                args.append("--limit=8" if harness == "codex" else f"--turn={turn}")
            return turn_summary(self.cli(*args), turn)
        args.append("--request-id=" + field(data, "request"))
        if op == "interrupt":
            result = self.cli(*args, "--turn=" + field(data, "turn"))
            if result.get("interrupted") is False:
                raise RuntimeError("Turn no longer active. Refresh before interrupting.")
            return {}
        if op == "create":
            cwd = Path(field(data, "cwd", 4096)).expanduser().resolve()
            if not cwd.is_dir():
                raise ValueError("Working directory does not exist")
            if harness != "agy" or data.get("backend", "cli") != "app":
                args.append(f"--cwd={cwd}")
            args.append("--title=" + field(data, "title"))
            for flag in ("model", "effort", "provider", "permission-mode", "agent", "backend"):
                if value := field(data, flag, optional=True):
                    args.append(f"--{flag}={value}")
        result = self.cli(*args, "--message-file=-", body=field(data, "message", 100_000))
        receipt = pick(result, "sessionId threadId turnId status")
        if ticket := self.progress.open(harness, result, data["request"]):
            receipt["progress"] = ticket
        return receipt

    def branch(self, data):
        """Fork an idle Codex thread without sending a prompt or changing its provider."""
        parent = field(data, "session")
        request = field(data, "request")
        if field(data, "harness") != "codex" or not is_thread_id(parent) or "message" in data:
            raise ValueError("Expected a full Codex thread ID and no message")
        # Other drivers can send an implicit prompt on fork. For Codex, omit
        # --provider (destination override) and leave the first turn to send.
        result = self.cli("fork", "--harness=codex", f"--session={parent}", f"--request-id={request}")
        child = result.get("threadId") if isinstance(result, dict) else None
        if (not is_thread_id(child) or child == parent
                or result.get("requestId") != request or result.get("created") is not True
                or result.get("status") not in (None, "completed")
                or result.get("blocked") or result.get("partial") or result.get("ephemeral")
                or result.get("turnId") or result.get("accepted")
                or result.get("firstTurnRequested") is not False or result.get("implicitPrompt") is not False
                or result.get("sourceThreadId", parent) != parent
                or result.get("childId", child) != child or result.get("sessionId", child) != child):
            raise RuntimeError("Unconfirmed Codex branch. Check the thread list before retrying.")
        return {"sessionId": child, "provider": field(result, "provider")}

    def check_session(self, data):
        """Identify an interrupted first CLI turn without reconciling or writing state."""
        sid = field(data, "session")
        if field(data, "harness") != "agy" or sid in ("last", "latest"):
            raise ValueError("Expected a local Antigravity session ID")
        session = self.progress.store.read_session("agy", sid)
        if (session and session.get("harness") == "agy" and session.get("sessionId") == sid
                and session.get("backend", "cli") == "cli"
                and isinstance(session.get("status"), str) and session["status"] in TERMINAL_SESSION_STATUSES
                and not session.get("activeTurnId")
                and type(session.get("turnCount")) is int and session["turnCount"] > 0
                and not session.get("nativeSessionId")):
            return {"recovery": "fresh"}
        return {}

    def bus(self, op, data):
        bus, command = op.split(".")
        scope = field(data, "scope")
        actor = field(data, "actor")
        body = ""
        args = [bus, command, ("--scope=" if bus == "mail" else "--channel=") + scope]
        if command != "read":
            args.append(("--consumer=" if bus == "inbox" and command != "push" else "--as=") + actor)
        if op == "mail.list":
            args.append("--all")
        if op in {"mail.ack", "mail.read", "inbox.ack"}:
            args.append(("--id=" if bus == "mail" else "--seq=") + field(data, "id"))
        if command in {"send", "push"}:
            args.append("--request-id=" + field(data, "request"))
            if bus == "mail":
                args.extend(["--to=" + field(data, "to"), "--subject=" + field(data, "subject"),
                             "--new", "--body-file=-"])
                body = field(data, "body", 65536)
            else:
                args.extend(["--kind=" + field(data, "kind"), "--summary=" + field(data, "body", 1024)])
        result = self.cli(*args, body=body)
        return pick(result, "messages message cursorSeq")
