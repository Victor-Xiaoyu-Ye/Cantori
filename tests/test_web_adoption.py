"""Native continuation uses the original thread and the ordinary hmux send path."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from unittest.mock import Mock

import pytest

from harness_mux import cli
from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.web.actions import Workspace
from harness_mux.web.adoption import adopt


NATIVE_ID = "0194b57c-7cbb-7220-a0b6-edeaa09729a6"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("HMUX_CLAUDE_BINARY", raising=False)
    state = tmp_path / "state"
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(tmp_path / "config.json"),
        "--state-dir", str(state), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    return Workspace(args, state / "web")


def test_claude_link_and_resume_via_detached_cli(workspace, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    transcript = tmp_path / "claude" / "projects" / "project" / (NATIVE_ID + ".jsonl")
    transcript.parent.mkdir(parents=True)
    row = {"type": "user", "sessionId": NATIVE_ID, "cwd": str(project),
           "message": {"role": "user", "content": "earlier conversation"}}
    original = json.dumps(row) + "\n"
    transcript.write_text(original, encoding="utf-8")
    binary = tmp_path / "mock_claude.py"
    binary.write_text(
        'import json, os, sys\n'
        'native = sys.argv[sys.argv.index("--resume") + 1]\n'
        'result = {"argv": sys.argv, "cwd": os.getcwd(), "prompt": sys.stdin.read()}\n'
        'print(json.dumps({"type": "result", "session_id": native, "is_error": False, '
        '"result": json.dumps(result)}))\n', encoding="utf-8")
    Path(workspace.args.config_file).write_text(json.dumps({"drivers": {"claude": {"binary": str(binary)}}}))
    api = workspace.dispatch
    store = SessionOverlayStore(workspace.directory.parent)
    ref = {"source": "claude", "nativeId": NATIVE_ID}
    api({"action": "native.link", "selections": [ref]})
    assert store.list_sessions("claude") == []

    target = api(dict(ref, action="native.bind", cwd=str(tmp_path)))
    sid = target["session"]
    assert target == {"harness": "claude", "session": sid, "cwd": str(project.resolve())}
    session = store.read_session("claude", sid)
    assert session["turnCount"] == 0 and session["nativeSessionId"] == NATIVE_ID
    assert session["nativeStorageRoot"] == str((tmp_path / "claude").resolve())
    assert session["organization"]["origin"] == "external"
    receipt = api(dict(target, action="send", request="web-resume", message="继续"))
    for _ in range(50):
        summary = api(dict(target, action="read", turn=receipt["turnId"]))
        if summary["status"] not in ("running", "unavailable"):
            break
        time.sleep(.1)
    assert summary["status"] == "completed", summary
    run = json.loads(summary["text"])
    argv = run["argv"]
    assert argv[argv.index("--resume") + 1] == NATIVE_ID
    assert "--fork-session" not in argv and "--name" not in argv
    assert run["prompt"] == "继续" and Path(run["cwd"]) == project.resolve()
    assert api(dict(ref, action="native.bind")) == target
    assert transcript.read_text(encoding="utf-8") == original


def test_concurrent_link_reuses_one_mapping_and_refuses_conflicts(workspace, tmp_path):
    record = dict(source="claude", nativeId=NATIVE_ID, cwd=str(tmp_path), title="Project")
    store = SessionOverlayStore(workspace.directory.parent)
    with ThreadPoolExecutor(max_workers=4) as pool:
        targets = list(pool.map(lambda _: adopt(workspace, record), range(8)))
    assert len({row["session"] for row in targets}) == 1
    session, = store.list_sessions("claude")
    sid = session["sessionId"]
    assert adopt(workspace, dict(record, title="Changed")) == targets[0]
    assert store.read_session("claude", sid)["title"] == "Project"
    with pytest.raises(ValueError, match="profile or project"):
        adopt(workspace, dict(record, cwd=str(tmp_path.parent)))
    store.update_session("claude", sid, {"status": "starting", "activeTurnId": "busy"})
    with pytest.raises(RuntimeError, match="busy"):
        adopt(workspace, record)
    store.create_session("claude", native_session_id=NATIVE_ID, cwd=str(tmp_path))
    with pytest.raises(ValueError, match="Multiple"):
        adopt(workspace, record)


def test_codex_reuses_thread_and_provider_without_loading_it(workspace, tmp_path, monkeypatch):
    run = Mock(return_value={"threadId": NATIVE_ID, "turnId": "turn"})
    monkeypatch.setattr(workspace, "cli", run)
    record = dict(source="codex", nativeId=NATIVE_ID, cwd=str(tmp_path), provider="fixture-a")
    target = adopt(workspace, record)
    assert target == {
        "harness": "codex", "session": NATIVE_ID, "cwd": str(tmp_path.resolve()), "provider": "fixture-a",
    }
    assert not workspace.directory.exists()
    for change in (dict(nativeId="last"), dict(nativeId=NATIVE_ID[:8]), dict(source="other"),
                   dict(cwd=""), dict(cwd=str(tmp_path / "gone"))):
        with pytest.raises(ValueError):
            adopt(workspace, {**record, **change})
    run.assert_not_called()

    workspace.dispatch(dict(target, action="send", request="web-resume", message="continue"))
    argv = run.call_args.args
    assert argv[0] == "send" and "--mode=start" in argv
    assert f"--session={NATIVE_ID}" in argv and "--provider=fixture-a" in argv
    assert run.call_args.kwargs["body"] == "continue"
