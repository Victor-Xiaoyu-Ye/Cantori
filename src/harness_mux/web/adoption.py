"""Resolve a selected history entry to a native continuation on its first send."""
from __future__ import annotations

from pathlib import Path

from ..drivers.base import ACTIVE_SESSION_STATUSES
from ..drivers.detached import creation_organization
from ..drivers.runner import inspect_session_liveness
from ..drivers.store import SessionOverlayStore
from ..harnesses.base import home_path
from ..organization import is_thread_id
from ..state import FileLock


def adopt(workspace, record):
    """Accept only server-resolved metadata. Never start a new conversation or replay text."""
    source = record.get("source")
    native_id = record.get("nativeId")
    if source not in ("codex", "claude") or not is_thread_id(native_id):
        raise ValueError("A full native conversation ID is required")
    cwd = Path(record.get("cwd") or "")
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError("The original project directory is unavailable. Restore it before resuming.")
    cwd = cwd.resolve()
    if source == "codex":
        # Codex owns the thread. The regular send path resolves its server and
        # checks the recorded provider against the authoritative thread metadata.
        result = {"harness": source, "session": native_id, "cwd": str(cwd)}
        if provider := record.get("provider"):
            result["provider"] = provider
        return result

    root = home_path("CLAUDE_CONFIG_DIR", ".claude")
    return adopt_detached(workspace, harness=source, native_id=native_id, root=root,
                          cwd=cwd, title=record.get("title"))


def adopt_detached(workspace, *, harness, native_id, root, cwd, title, extra=None):
    """Bind a trusted native history item to a single detached CLI session."""
    store = SessionOverlayStore(workspace.directory.parent)
    from .library import NAMES
    label = "Claude" if harness == "claude" else NAMES[harness]
    root, cwd = Path(root).resolve(), Path(cwd).resolve()
    # Serialize lookup + creation across browser tabs and web servers. Keep this
    # separate from the worker's nonblocking native-session lock so a repeated
    # lookup cannot cause a concurrently starting turn to fail.
    with FileLock(workspace.directory / f"{harness}-adoption.lock"):
        matches = [row for row in store.list_sessions(harness)
                   if row.get("nativeSessionId") == native_id and row.get("backend", "cli") == "cli"]
        # A copied OpenCode database or Gemini home can contain the same ID
        # as the original. Keep a separate overlay per verified storage root.
        if harness in {"opencode", "gemini-cli"}:
            matches = [row for row in matches if row.get("nativeStorageRoot")
                       and Path(row["nativeStorageRoot"]).resolve() == root]
        if len(matches) > 1:
            raise ValueError(f"Multiple {label} sessions match. Select the exact one from Sessions.")
        if matches:
            session = inspect_session_liveness(store, harness, matches[0]["sessionId"])
            if (not session or session.get("nativeSessionId") != native_id or session.get("ephemeral")
                    or session.get("backend", "cli") != "cli"):
                raise ValueError(f"{label} session is no longer available for follow-up")
            if session.get("status") in ACTIVE_SESSION_STATUSES:
                raise RuntimeError(f"This {label} session is busy. Wait for the current turn to finish.")
            storage = session.get("nativeStorageRoot")
            if (storage and Path(storage).resolve() != root) or Path(session["cwd"]).resolve() != cwd:
                raise ValueError(f"The {label} session belongs to a different profile or project")
        else:
            title = title or f"{label} {native_id[:8]}"
            organization, _ = creation_organization(title, None, "external", [], None)
            # The native ID makes the first hmux turn use --resume even
            # with turnCount=0. Keep all earlier messages in the native store.
            session = store.create_session(
                harness, native_session_id=native_id, native_storage_root=str(root),
                title=title, cwd=str(cwd),
                extra={**(extra or {}), "nativeSessionIdSource": "native", "organization": organization},
            )
    return {"harness": harness, "session": session["sessionId"], "cwd": str(cwd)}
