"""Headless Google Gemini CLI. Antigravity is a separate executable and store."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from ..config import ConfigUsageError
from .base import DriverCapabilities
from .detached import DetachedCliDriver


def gemini_home() -> Path:
    """Match Gemini CLI's runtime directory, including its macOS sandbox."""
    home = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()).absolute()
    if os.environ.get("SANDBOX") == "sandbox-exec":
        home /= ".cache"
    return home / ".gemini"


def valid_session_id(value) -> bool:
    # --resume also accepts indexes and "latest". Never use those for delivery.
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", value, re.I))


class GeminiCliDriver(DetachedCliDriver):
    name = "gemini-cli"
    binary_name = "gemini"
    env_binary_var = "HMUX_GEMINI_CLI_BINARY"
    install_hint = "Install @google/gemini-cli or set HMUX_GEMINI_CLI_BINARY to the gemini executable."
    prompt_delivery = "stdin"
    capabilities = DriverCapabilities(harness=name, transport="detached-cli")

    def candidate_binary_paths(self):
        home = Path.home()
        if os.name == "nt":
            appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
            return [home / ".local/bin/gemini.exe", appdata / "npm/gemini.cmd"]
        return [home / ".local/bin/gemini", home / ".npm-global/bin/gemini",
                Path("/opt/homebrew/bin/gemini"), Path("/usr/local/bin/gemini")]

    def native_storage_root(self):
        return str(gemini_home().resolve())

    def validate_session(self, session):
        if session.get("nativeStorageRoot") != self.native_storage_root():
            raise ConfigUsageError("Gemini CLI profile changed. Restore the original Gemini CLI home.")
        sid = session.get("nativeSessionId")
        if sid is None and not session.get("turnCount") and not session.get("geminiImported"):
            return
        if not valid_session_id(sid) or session.get("nativeSessionIdSource") == "fallback":
            raise ConfigUsageError("An exact Gemini CLI session UUID is required for follow-up.")
        if session.get("geminiImported"):
            from ..web.gemini_history import validate_resume
            if not validate_resume(sid, session.get("cwd")):
                raise ConfigUsageError("The original Gemini CLI session or project is unavailable.")

    def build_env_overrides(self, *, session):
        env = {"NO_BROWSER": "true"}
        if os.environ.get("GEMINI_CLI_HOME"):
            env["GEMINI_CLI_HOME"] = str(Path(os.environ["GEMINI_CLI_HOME"]).absolute())
        return env

    def build_cli_args(self, *, session, is_first_turn, model=None, **_):
        # Piped stdin/stdout select headless mode. --prompt would append its
        # value to stdin and also expose it in the process list.
        args = ["--output-format", "stream-json"]
        if not is_first_turn:
            sid = session.get("nativeSessionId")
            if not valid_session_id(sid):
                raise ConfigUsageError("Expected a full Gemini CLI session UUID.")
            args.extend(["--resume", sid])
        if model:
            args.append(f"--model={model}")
        return args

    @staticmethod
    def parse_frame(raw_line):
        try:
            event = json.loads(raw_line)
        except (ValueError, RecursionError):
            return None
        if not isinstance(event, dict):
            return None
        kind = event.get("type")
        if kind == "init":
            sid = event.get("session_id")
            if not valid_session_id(sid):
                return {"kind": "turn_failed", "error": "Gemini CLI did not report a valid session UUID."}
            return {"kind": "system_event", "nativeSessionId": sid, "summary": "Gemini CLI session initialized"}
        if kind == "message" and event.get("role") == "assistant":
            content = event.get("content")
            if isinstance(content, str) and content:
                return {"kind": "assistant_delta" if event.get("delta") else "assistant_message", "text": content}
        if kind in ("tool_use", "tool_result"):
            return {"kind": "tool_event", "summary": "Gemini CLI tool activity"}
        if kind == "error" and event.get("severity") == "warning":
            return {"kind": "system_event", "severity": "warning", "summary": "Gemini CLI warning"}
        if kind == "result" and event.get("status") == "success":
            return {"kind": "turn_completed"}
        if kind in ("error", "result"):
            error = event.get("error")
            detail = error.get("message") if isinstance(error, dict) else event.get("message")
            return {"kind": "turn_failed", "error": detail[:500] if isinstance(detail, str) else "Gemini CLI failed"}
        return None
