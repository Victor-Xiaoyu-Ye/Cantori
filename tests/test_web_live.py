"""Progress through the local web API with synthetic logs and a mock CLI."""
import json
import time

import pytest

from cantori import cli
from cantori.drivers.store import SessionOverlayStore
from cantori.web.actions import Workspace
from cantori.web.live import TurnProgress


@pytest.fixture
def workspace(tmp_path):
    state = tmp_path / "state"
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "home"), "--config-file", str(tmp_path / "config.json"),
        "--state-dir", str(state), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    return Workspace(args, state / "web")


def start(progress, harness, sid="s", tid="t"):
    progress.store.create_session(harness, session_id=sid, extra={"status": "starting", "activeTurnId": tid})
    return progress.open(harness, {"sessionId": sid, "turnId": tid}, "req")


def test_batched_progress_filters_and_rotates(tmp_path):
    progress = TurnProgress(tmp_path)
    store = progress.store
    first = start(progress, "pi")
    second = start(progress, "dsh")
    for kind, turn, text in [
        ("tool_event", "t", "hidden command"), ("system_event", "t", "hidden context"),
        ("assistant_delta", "old", "unrelated"), ("assistant_delta", "t", "| A"),
        ("assistant_delta", "t", " | B |"),
    ]:
        store.append_event("pi", "s", dict(kind=kind, turnId=turn, text=text, payload={"secret": 1}))
    store.append_event("dsh", "s", dict(kind="assistant_message", turnId="t", text="另一个回答"))
    assert progress.poll([first, second]) == {
        first: {"append": "| A | B |"}, second: {"replace": "另一个回答"},
    }
    store.max_events_bytes = 1  # Rotate between polls and inside a batch.
    store.append_event("pi", "s", dict(kind="assistant_delta", turnId="t", text="\n|---|---|"))
    assert progress.poll([first]) == {first: {"append": "\n|---|---|"}}
    store.append_event("pi", "s", dict(kind="assistant_delta", turnId="t", text="draft"))
    store.append_event("pi", "s", dict(kind="assistant_message", turnId="t", text="whole"))
    assert progress.poll([first]) == {first: {"replace": "whole"}}
    store.append_event("pi", "s", dict(kind="turn_interrupted", turnId="t", text="must use read"))
    store.update_session("dsh", "s", {"activeTurnId": "other"})
    assert progress.poll([first, second]) == {first: {"read": True}, second: {"read": True}}
    assert not progress.cursors


def test_progress_gaps_expiry_and_opaque_tickets(tmp_path):
    progress = TurnProgress(tmp_path)
    result = {"sessionId": "s", "turnId": "t"}
    assert progress.open("codex", result, "req") is None
    assert progress.open("agy", {**result, "backend": "app"}, "req") is None
    ticket = start(progress, "pi")
    for invalid in [None, [], [ticket] * 2, [{"path": "/tmp"}], ["../s"], ["0" * 32] * 9]:
        with pytest.raises(ValueError):
            progress.poll(invalid)
    assert TurnProgress(tmp_path).poll([ticket]) == {ticket: {"read": True}}
    store = progress.store
    store.append_event("pi", "s", dict(kind="assistant_delta", turnId="t", text="lost"))
    store.events_path("pi", "s").unlink()
    store.append_event("pi", "s", dict(kind="assistant_delta", turnId="t", text="tail"))
    assert progress.poll([ticket]) == {ticket: {"read": True}}
    assert progress.poll([ticket]) == {ticket: {"read": True}}


def test_progress_stays_on_accepted_turn(workspace, monkeypatch):
    store = SessionOverlayStore(workspace.directory.parent)
    store.create_session("pi", session_id="s", extra={"status": "starting", "activeTurnId": "t"})
    store.append_event("pi", "s", dict(kind="assistant_delta", turnId="t", text="before request"))
    store.begin_receipt("r", harness="pi", session_id="s", op="send", fingerprint_payload={},
                        extra={"preSeq": 1})
    calls = []

    def submit(*args, **kwargs):
        calls.append(args[0])
        return {"sessionId": "s", "turnId": "t", "status": "starting", "secret": "private"}

    monkeypatch.setattr(workspace, "cli", submit)
    receipt = workspace.dispatch(dict(action="send", session="s", harness="pi", message="hi", request="r"))
    ticket = receipt["progress"]
    assert "secret" not in receipt
    store.append_event("pi", "s", dict(kind="assistant_delta", turnId="t", text="new"))
    assert workspace.dispatch(dict(action="progress", tickets=[ticket], harness="other", session="other",
                                   turn="other", request="spoof")) == {ticket: {"append": "new"}}
    assert calls == ["send"]


def test_mock_detached_cli_shows_an_answer_before_completion(workspace, tmp_path):
    binary = tmp_path / "mock_claude.py"
    binary.write_text(
        'import json, sys, time, pathlib\n'
        'sys.stdin.read()\n'
        'print(json.dumps({"type":"assistant","session_id":"fixture","message":{"content":['
        '{"type":"thinking","thinking":"private"},{"type":"text","text":"partial"}]}}), flush=True)\n'
        'for _ in range(200):\n'
        '    if pathlib.Path("finish").exists(): break\n'
        '    time.sleep(.05)\n'
        'print(json.dumps({"type":"result","session_id":"fixture","result":"final"}))\n',
        encoding="utf-8")
    (tmp_path / "config.json").write_text(json.dumps({"drivers": {"claude": {"binary": str(binary)}}}))
    dispatch = workspace.dispatch
    receipt = dispatch(dict(action="create", harness="claude", title="Fixture", cwd=str(tmp_path),
                            message="hi", request="go"))
    ticket = receipt["progress"]

    def next_change():
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            updates = dispatch(dict(action="progress", tickets=[ticket]))
            if ticket in updates:
                return updates[ticket]
        pytest.fail("No progress before deadline")

    try:
        assert next_change() == {"replace": "partial"}
    finally:
        (tmp_path / "finish").touch()
    assert next_change() == {"read": True}
    answer = dispatch(dict(action="read", harness="claude", session=receipt["sessionId"], turn=receipt["turnId"]))
    assert (answer["status"], answer["text"]) == ("completed", "final")
