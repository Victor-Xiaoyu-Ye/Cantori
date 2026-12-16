import concurrent.futures
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from harness_mux import agy_app as app, cli


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("HMUX_NODE", raising=False)
    root = app._data()
    root.mkdir(parents=True)
    return root


def request(cid=None, rid="first"):
    return dict(action="send" if cid else "create", conversationId=cid, message="Hello",
                project="example", requestId=rid, model="pro", after="first")


def append(cid, prompt, reply):
    log = app._transcript(cid)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as stream:
        for row in [
            dict(type="USER_INPUT", content=f"<USER_REQUEST>\n{prompt}\n</USER_REQUEST>\n<context>"),
            dict(type="SYSTEM_MESSAGE", content="hidden"),
            dict(type="PLANNER_RESPONSE", model="flash", content=reply, status="DONE"),
        ]:
            stream.write(json.dumps(row) + "\n")
    return dict(hookEventName="Stop", fullyIdle=True, conversationId=cid, lastUserInput=prompt,
                transcriptPath=str(log), terminationReason="NO_TOOL_CALL")


def test_refuse_unknown_conversation_and_project(home, monkeypatch):
    monkeypatch.setattr(app, "_api", lambda *args: pytest.fail("unexpected call"))
    with pytest.raises(ValueError, match="Project"):
        app._dispatch(home, "different", request())
    with pytest.raises(ValueError, match="No hmux"):
        app._dispatch(home, "example", request(str(uuid.uuid4())))


def test_unknown_writes_are_not_retried(home, monkeypatch):
    calls = []

    def missing(*args):
        calls.append(args)
        raise ValueError("no response")

    monkeypatch.setattr(app, "_api", missing)
    for _ in range(2):
        assert app._dispatch(home, "example", request())["status"] == "delivery_unknown"
    assert len(calls) == 1
    with pytest.raises(ValueError, match="reused"):
        app._dispatch(home, "example", {**request(), "message": "different"})


def test_busy_and_diverged_history(home, monkeypatch):
    cid = str(uuid.uuid4())
    monkeypatch.setattr(app, "_api", lambda *a: {"conversationId": cid, "status": "IDLE"})
    app._dispatch(home, "example", request())
    event = append(cid, "Hello", "done")
    record = app._session(home, cid, "example")
    for bad in ({"fullyIdle": False}, {"lastUserInput": "other"}, {"transcriptPath": "elsewhere"}):
        app._stop(home, {**event, **bad})
        assert app._observe(home, cid, record)["status"] == "pending"
    app._stop(home, event)
    assert app._observe(home, cid, record)["status"] == "completed"
    monkeypatch.setattr(app, "_api", lambda *a: {"status": "RUNNING"})
    with pytest.raises(ValueError, match="busy"):
        app._dispatch(home, "example", request(cid, "next"))
    append(cid, "user interleaved", "not for us")
    result = app._observe(home, cid, record)
    assert result["status"] == "failed" and "reply" not in result
    monkeypatch.setattr(app, "_api", lambda *a: {"status": "IDLE"})
    with pytest.raises(ValueError, match="changed"):
        app._dispatch(home, "example", request(cid, "next"))


def test_agentapi_json_error_even_with_zero_exit(monkeypatch):
    monkeypatch.setattr(app.shutil, "which", lambda _: "agentapi")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        [], 0, b'{"response": {}, "error": "sensitive error"}'))
    with pytest.raises(ValueError, match="rejected") as exc:
        app._api("new-conversation", "hello")
    assert "sensitive" not in str(exc.value)


def test_app_native_response_envelopes(home, monkeypatch):
    cid = str(uuid.uuid4())
    replies = {
        "new-conversation": {"newConversation": {"conversationId": cid, "prompt": "Hello"}},
        "get-conversation-metadata": {"conversationMetadata": {"metadata": {"projectId": "example"}}},
        "send-message": {"sendMessage": {"recipientId": cid, "content": "again"}},
    }
    monkeypatch.setattr(app.shutil, "which", lambda _: "agentapi")

    def invoke(args, **kwargs):
        body = json.dumps({"response": replies[args[1]]}).encode()
        return subprocess.CompletedProcess(args, 0, body)

    monkeypatch.setattr(subprocess, "run", invoke)
    assert app._dispatch(home, "example", request())["conversationId"] == cid
    app._stop(home, append(cid, "Hello", "done"))
    follow = dict(request(cid, "second"), message="again")
    replies["get-conversation-metadata"]["conversationMetadata"]["metadata"]["projectId"] = "other"
    with pytest.raises(ValueError, match="disagrees"):
        app._dispatch(home, "example", follow)
    replies["get-conversation-metadata"]["conversationMetadata"]["metadata"]["projectId"] = "example"
    assert app._dispatch(home, "example", follow)["status"] == "accepted"
    app._stop(home, append(cid, "again", "received"))
    replies["send-message"]["sendMessage"]["recipientId"] = str(uuid.uuid4())
    third = dict(request(cid, "third"), after="second")
    assert app._dispatch(home, "example", third)["status"] == "delivery_unknown"


def test_app_stop_full_log_path_uses_public_transcript(home, monkeypatch):
    cid = str(uuid.uuid4())
    monkeypatch.setattr(app, "_api", lambda *args: {"conversationId": cid})
    app._dispatch(home, "example", request())
    event = append(cid, "Hello", "done")
    event["transcriptPath"] = str(home / "transcript_full.jsonl")
    app._stop(home, event)
    assert not (home / (cid + ".stop")).exists()
    event["transcriptPath"] = str(app._transcript(cid).with_name("transcript_full.jsonl"))
    app._stop(home, event)
    assert app._observe(home, cid, app._session(home, cid, "example"))["status"] == "completed"


@pytest.mark.skipif(os.name == "nt", reason="POSIX executable fixture")
def test_sidecar_two_turns_and_concurrent_send(home, monkeypatch, capsys):
    cid = str(uuid.uuid4())
    fake = home / "agentapi"
    fake.write_text(f"""#!/usr/bin/env python3
import json, sys
with open("calls", "a") as f:
    print(json.dumps(sys.argv[1:]), file=f)
print(json.dumps({{"response": {{"conversation_id": "{cid}", "project_id": "example", "status": "IDLE"}}}}))
""")
    fake.chmod(0o700)
    env = dict(os.environ, ANTIGRAVITY_EXECUTABLE_DATA_DIR=str(home),
               ANTIGRAVITY_PROJECT_ID="example", PATH=str(home) + os.pathsep + os.environ["PATH"],
               PYTHONPATH=str(Path(app.__file__).resolve().parents[1]))
    server = subprocess.Popen([sys.executable, "-m", "harness_mux.cli", "agy-app", "serve"], cwd=home, env=env)

    def call(*args, code=0):
        assert cli.main(["agy-app", *args]) == code
        return json.loads(capsys.readouterr().out)

    def stop(event):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(event)))
        assert call("observe-stop") == {"decision": "allow"}

    try:
        create = ["create", "--project", "example", "--title", "test", "--model", "pro",
                  "--message", "Hello", "--request-id", "first"]
        target = ["--project", "example", "--conversation", cid]
        assert call(*create) == call(*create)
        event = append(cid, "Hello", "reply one")
        assert call("wait", *target, "--timeout", "0", code=5)["status"] == "timeout"
        stop(event)
        assert call("status", *target)["nativeStatus"] == "IDLE"
        first = call("wait", *target)
        assert first["reply"] == "reply one" and first["observedModel"] == "flash"
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(app._exchange, home, request(cid, rid)) for rid in ("second", "racing")]
            assert sorted(f.result()["status"] for f in futures) == ["accepted", "failed"]
        assert "reply" not in call("read", *target)
        stop(append(cid, "Hello", "reply two"))
        second = call("read", *target)
        assert second["reply"] == "reply two"
        rejected = call("send", *target, "--after", "first", "--request-id", "third",
                        "--message", "stale", code=3)
        assert "changed" in rejected["error"]
        calls = [json.loads(line) for line in (home / "calls").read_text().splitlines()]
        assert [a for a in calls if a[0] != "get-conversation-metadata"] == [
            ["new-conversation", "--title=test", "--model=pro", "--", "Hello"],
            ["send-message", "--as-user", "--model=pro", "--", cid, "Hello"],
        ]
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_cli_binary_not_used(monkeypatch):
    monkeypatch.setattr(app.shutil, "which", lambda _: ".gemini/antigravity-cli/bin/agentapi")
    with pytest.raises(ValueError, match="sidecar PATH"):
        app._api("new-conversation", "test")


def test_metadata_mismatch_and_lost_send(home, monkeypatch):
    cid = str(uuid.uuid4())
    monkeypatch.setattr(app, "_api", lambda *a: {"conversationId": cid, "status": "IDLE"})
    app._dispatch(home, "example", request())
    app._stop(home, append(cid, "Hello", "done"))
    monkeypatch.setattr(app, "_api", lambda *a: {"projectId": "different"})
    with pytest.raises(ValueError, match="disagrees"):
        app._dispatch(home, "example", request(cid, "second"))

    def lost(action, *args):
        if action == "get-conversation-metadata":
            return {"status": "IDLE"}
        raise ValueError("lost response")

    monkeypatch.setattr(app, "_api", lost)
    assert app._dispatch(home, "example", request(cid, "second"))["status"] == "delivery_unknown"
    with pytest.raises(ValueError, match="unconfirmed"):
        app._dispatch(home, "example", request(cid, "another"))


def test_hook_ignores_unowned_session(home, monkeypatch, capsys):
    other = str(uuid.uuid4())
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(append(other, "Hello", "done"))))
    assert cli.main(["agy-app", "observe-stop"]) == 0
    assert json.loads(capsys.readouterr().out) == {"decision": "allow"}
    assert not list(home.iterdir())
