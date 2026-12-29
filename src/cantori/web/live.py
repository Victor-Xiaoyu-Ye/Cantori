"""Read-only progress from the same local driver log as 'cantori watch'."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import secrets
import threading
import time

from ..drivers.base import ACTIVE_SESSION_STATUSES
from ..drivers.runner import inspect_session_liveness
from ..drivers.store import SessionOverlayStore


TERMINAL = frozenset({
    "turn_completed", "turn_failed", "turn_interrupted", "waiting_for_input",
    "permission_denied", "delivery_unknown",
})


@dataclass
class _Cursor:
    harness: str
    session: str
    turn: str
    request: str
    seq: int = 0
    segment: str | None = None
    offset: int = 0
    generation: int | None = None
    checked: float = field(default_factory=time.monotonic)

    def advance(self, store):
        # Sleeping agents can be quiet for minutes. Probe process liveness
        # periodically, never on every frame and never by starting a CLI.
        now = time.monotonic()
        if now - self.checked >= 5:
            session = inspect_session_liveness(store, self.harness, self.session)
            self.checked = now
        else:
            session = store.read_session(self.harness, self.session)
        if (not session or session.get("backend") == "app"
                or session.get("activeTurnId") != self.turn
                or session.get("status") not in ACTIVE_SESSION_STATUSES):
            return {"read": True}
        if self.request:
            receipt = store.read_receipt(self.request) or {}
            if receipt.get("harness") == self.harness and receipt.get("sessionId") == self.session:
                self.seq = int(receipt.get("preSeq") or 0)
            self.request = ""
        if session.get("lastSeq") == self.seq:
            return {}

        events, _, _, gaps, self.segment, self.offset, self.generation = store.read_events_incremental(
            self.harness, self.session, after_seq=self.seq, start_segment=self.segment,
            start_offset=self.offset, start_generation=self.generation, max_events=256,
        )
        if gaps:
            return {"read": True}
        parts = []
        action = "append"
        for event in events:
            self.seq = event["seq"]
            if (event.get("turnId") != self.turn or event.get("sessionId") != self.session
                    or event.get("harness") != self.harness):
                continue
            kind = event.get("kind")
            if kind in TERMINAL:
                # The CLI owns final text, stop reasons, interruptions and errors.
                return {"read": True}
            text = event.get("text")
            if not isinstance(text, str) or not text:
                continue
            if kind == "assistant_message" and text.strip():
                parts = [text]
                action = "replace"
            elif kind == "assistant_delta":
                parts.append(text)
        return {action: "".join(parts)} if parts else {}


class TurnProgress:
    """Bounded, in-memory tickets. Only a successful submission can open a cursor."""

    def __init__(self, state_dir):
        self.store = SessionOverlayStore(state_dir)
        self.cursors = {}
        self.lock = threading.Lock()

    def open(self, harness, result, request):
        # Codex is owned by the native app server. Keep its phase-aware CLI read.
        if (harness == "codex" or result.get("backend") == "app"
                or not result.get("sessionId") or not result.get("turnId")):
            return None
        ticket = secrets.token_hex(16)
        with self.lock:
            if len(self.cursors) >= 64:
                del self.cursors[next(iter(self.cursors))]
            self.cursors[ticket] = _Cursor(harness, result["sessionId"], result["turnId"], request)
        return ticket

    def poll(self, tickets):
        if (not isinstance(tickets, list) or not 1 <= len(tickets) <= 8
                or any(not isinstance(t, str) or not re.fullmatch("[0-9a-f]{32}", t) for t in tickets)
                or len(set(tickets)) != len(tickets)):
            raise ValueError("Invalid progress tickets")
        # One short, authenticated request for the entire room leaves browser
        # connections available for interrupt, persistence and other actions.
        deadline = time.monotonic() + 0.25
        while True:
            updates = {}
            for ticket in tickets:
                with self.lock:
                    cursor = self.cursors.get(ticket)
                    try:
                        change = cursor.advance(self.store) if cursor else {"read": True}
                    except (OSError, ValueError, TypeError, RuntimeError, KeyError):
                        change = {"read": True}
                    if change.get("read"):
                        self.cursors.pop(ticket, None)
                if change:
                    updates[ticket] = change
            remaining = deadline - time.monotonic()
            if updates or remaining <= 0:
                return updates
            time.sleep(min(0.06, remaining))
