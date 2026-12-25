"""Local web UI boundaries and real subprocess dispatch, with no model or browser required."""
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import threading
import time

import pytest

from harness_mux import cli
from harness_mux.config import ConfigUsageError
from harness_mux.web import ASSETS, Server
from harness_mux.web.actions import Workspace, turn_summary


@pytest.fixture
def args(tmp_path, monkeypatch):
    monkeypatch.setenv("HMUX_NODE", "unrelated-remote")
    return cli.parser().parse_args([
        "--home", str(tmp_path / "home"), "--config-file", str(tmp_path / "config.json"),
        "--state-dir", str(tmp_path / "state"), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])


def test_loopback_and_request_boundaries(args):
    with Server(args) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(path, body=None, **headers):
            conn = HTTPConnection(*server.server_address, timeout=10)
            try:
                conn.request("POST" if body else "GET", path, body, headers)
                response = conn.getresponse()
                assert response.getheader("Access-Control-Allow-Origin") is None
                assert "frame-ancestors 'none'" in response.getheader("Content-Security-Policy")
                return response.status, response.read()
            finally:
                conn.close()

        try:
            assert server.server_address[0] == "127.0.0.1"
            for path in ASSETS:
                status, content = request(path)
                assert status == 200 and content and server.token.encode() not in content
            assert request("/../cli.py")[0] == 404
            assert request("/", Host="invalid.example")[0] == 404
            body = '{"action":"history"}'
            valid = {"Origin": "http://" + server.host, "Authorization": "Bearer " + server.token,
                     "Content-Type": "application/json"}
            for key, value in (("Origin", "null"), ("Origin", "https://example.org"), ("Host", "localhost"),
                               ("Authorization", "Bearer wrong"), ("Content-Type", "text/plain")):
                assert request("/api", body, **{**valid, key: value})[0] == 403
            assert request("/api", body)[0] == 403
            assert request("/api", body, **valid, **{"Content-Length": "9000000"})[0] == 413
            assert request("/api", "[]", **valid)[0] == 400
            assert request("/api", body, **valid) == (200, b"[]")
        finally:
            server.shutdown()
            thread.join(5)


def test_web_does_not_route_to_remote(args):
    args.node = "remote"
    with pytest.raises(ConfigUsageError):
        Server(args)


def test_private_history_checks_revisions_and_ids(tmp_path, args):
    dispatch = Workspace(args, tmp_path / "web").dispatch
    key = "a" * 32
    room = {"title": "讨论", "messages": [{"text": "private"}]}
    payload = dict(action="save", id=key, room=room, revision=0)
    assert dispatch(payload)["revision"] == 1
    assert "private" not in str(dispatch({"action": "history"}))
    assert dispatch(dict(action="load", id=key))["room"] == room
    with pytest.raises(RuntimeError):
        dispatch(payload)
    with pytest.raises(RuntimeError):
        dispatch(dict(action="delete", id=key, revision=0))
    with pytest.raises(ValueError):
        dispatch(dict(payload, id="../escape"))
    dispatch(dict(action="delete", id=key, revision=1))
    assert not dispatch({"action": "history"})


def test_only_named_actions_and_stdin_prompts(args, tmp_path, monkeypatch):
    workspace = Workspace(args, tmp_path)
    calls = []

    def invoke(argv, **kwargs):
        calls.append((argv, kwargs))
        if "interrupt" in argv:
            return subprocess.CompletedProcess(argv, 4, b'{"interrupted":true,"status":"interrupted"}', b"")
        return subprocess.CompletedProcess(argv, 0, b'{"turnId":"t","threadId":"c"}', b"")

    monkeypatch.setattr(subprocess, "run", invoke)
    msg = "中文\n--external $(echo hello)"
    payload = dict(action="create", harness="codex", cwd=str(tmp_path), title="--help", message=msg,
                   request="req", binary="untrusted", node="remote")
    for unsafe in [dict(action="upgrade"), dict(harness="unknown"), dict(action="send", session="other:pi:s"),
                   dict(action="read", session="last"), dict(action="interrupt", session="abc")]:
        with pytest.raises(ValueError):
            workspace.dispatch({**payload, **unsafe})
    with pytest.raises(ValueError):
        workspace.dispatch(dict(action="report", report="tunnel up"))
    assert not calls
    assert workspace.dispatch(payload) == {"turnId": "t", "threadId": "c"}
    argv, options = calls[0]
    assert "--title=--help" in argv and "--node=local" in argv and "--message-file=-" in argv
    assert msg not in argv and "untrusted" not in argv and not options.get("shell")
    assert options["input"] == msg.encode()
    assert workspace.dispatch(dict(payload, action="interrupt", session="abc", turn="t")) == {}
    assert calls[-1][0][-1] == "--turn=t"


def test_exact_turn_only_and_acp_terminal_semantics():
    def turn(tid):
        return {"id": tid, "status": "completed", "items": [{"type": "agentMessage", "text": tid}]}

    native = {"thread": {"turns": [turn("a"), turn("b")]}}
    assert turn_summary(native, "a")["text"] == "a"
    assert turn_summary(native, "")["text"] == "b"
    assert turn_summary(native, "z")["status"] == "unavailable"
    events = [{"turnId": "a", "kind": "assistant_delta", "text": "full reply"},
              {"turnId": "a", "kind": "turn_completed", "text": "reply", "stopReason": "end_turn"},
              {"turnId": "b", "kind": "assistant_message", "text": "other"}]
    driver = {"session": {"harness": "acp", "activeTurnId": "b"}, "events": events}
    assert turn_summary(driver, "a")["text"] == "full reply"
    assert turn_summary(driver, "b")["status"] == "running"
    assert turn_summary(driver, "z")["text"] == ""
    events[1]["stopReason"] = "refusal"
    assert turn_summary(driver, "a")["status"] == "incomplete"


def test_meeting_with_detached_cli_and_mail(tmp_path, args):
    binary = tmp_path / "mock_claude.py"
    binary.write_text(
        'import json, sys\n'
        'print(json.dumps({"type":"result", "session_id":"fixture", "is_error":False, '
        '"result":"mock: " + sys.stdin.read()}))\n', encoding="utf-8")
    Path(args.config_file).write_text(json.dumps({"drivers": {"claude": {"binary": str(binary)}}}))
    dispatch = Workspace(args, tmp_path / "web").dispatch
    assert dispatch({"action": "init"})["drivers"]["claude"]["installed"]
    assert dispatch({"action": "report", "report": "nodes"})
    commands = dispatch({"action": "commands"})
    assert "hmux create" in commands and "hmux rpc" not in commands
    payload = dict(harness="claude", title="Web", cwd=str(tmp_path))
    for op in ("create", "send"):
        receipt = dispatch(dict(payload, action=op, request="web-" + op, message="讨论 " + op))
        payload["session"] = receipt["sessionId"]
        for _ in range(30):
            summary = dispatch(dict(payload, action="read", turn=receipt["turnId"]))
            if summary["status"] == "completed":
                break
            time.sleep(.1)
        assert summary["text"] == "mock: 讨论 " + op
    dispatch(dict(action="mail.send", scope="web", actor="host", to="lead", subject="Notes",
                  body="纪要", request="web-mail"))
    reader = dict(scope="web", actor="lead")
    message = dispatch(dict(reader, action="mail.list"))["messages"][0]
    assert dispatch(dict(reader, action="mail.read", id=message["id"]))["message"]["body"] == "纪要"
    dispatch(dict(reader, action="mail.ack", id=message["id"]))
    assert dispatch(dict(reader, action="mail.list"))["messages"][0]["acked"]
    dispatch(dict(reader, action="inbox.push", kind="milestone", body="Ready", request="web-inbox"))
    event = dispatch(dict(reader, action="inbox.list"))["messages"][0]
    dispatch(dict(reader, action="inbox.ack", id=str(event["seq"])))
    assert dispatch(dict(reader, action="inbox.list"))["cursorSeq"] == event["seq"]
