"""Local Antigravity imports. All native stores and executables here are fixtures."""
import json
from pathlib import Path
import subprocess
import time
import uuid

import pytest

from harness_mux import agy_app, cli
from harness_mux.drivers.agy import AgyDriver
from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.web import antigravity
from harness_mux.web.actions import Workspace


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("HMUX_NODE", raising=False)
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(tmp_path / "hmux.json"),
        "--state-dir", str(tmp_path / "state"), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    return Workspace(args, Path(args.state_dir) / "web")


def transcript(cid, *rows, backend="app"):
    root = Path.home() / ".gemini" / ("antigravity" if backend == "app" else "antigravity-cli")
    path = root / "brain" / cid / ".system_generated/logs/transcript.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return path


def test_app_preview_is_local_and_filters_hidden_steps(workspace, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Reading the local library must never launch a process or contact the App")

    monkeypatch.setattr(subprocess, "run", unexpected)
    monkeypatch.setattr(agy_app, "_exchange", unexpected)
    cid = str(uuid.uuid4())
    prompt = {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-01-01T00:00:00Z",
              "content": "<USER_REQUEST>\n问题\u2028二\n</USER_REQUEST>\n<ADDITIONAL_METADATA>private"}
    reply = dict(type="PLANNER_RESPONSE", step_index=3, status="DONE", content="short",
                 truncated_fields=["content"], thinking="private")
    log = transcript(cid, prompt, dict(type="TOOL_RESULT", content="private"),
                     dict(reply, step_index=2, content="private", tool_calls=[{}]), reply,
                     dict(reply, step_index=4, content="private", status="ERROR"))
    log.with_name("transcript_full.jsonl").write_text(
        json.dumps(dict(reply, content="Complete reply", truncated_fields=[])) + "\n", encoding="utf-8")
    with log.open("ab") as stream:
        stream.write(b'{"partial"')
    transcript(str(uuid.uuid4()), reply)  # Internal agent with no user input.
    root = Path.home() / ".gemini"
    annotations = root / "antigravity" / "annotations"
    annotations.mkdir()
    (annotations / (cid + ".pbtxt")).write_text('archived: true\ntitle: "A title"\n', encoding="utf-8")
    (root / "config").mkdir()
    (root / "config/config.json").write_bytes(b"{broken")
    before = {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}
    listing = workspace.dispatch(dict(action="native.list", source="agy"))
    assert len(listing) == 1
    row = listing[0]
    assert row["title"] == "A title" and row["nativeId"] == "app:" + cid
    assert row["cwd"] == "" and row["backend"] == "app" and row["updated"] > 0
    assert not row["resumeAvailable"] and row["reason"] == "sidecar" and "messages" not in row
    preview = workspace.dispatch(dict(row, action="native.preview"))
    assert preview["messages"] == [{"role": "user", "text": "问题\u2028二", "time": 1767225600000},
                                   {"role": "assistant", "text": "Complete reply"}]
    assert not preview["truncated"] and "private" not in str(preview)
    with pytest.raises(ValueError, match="sidecar"):
        workspace.dispatch(dict(row, action="native.bind", backend="cli", resumeAvailable=True))
    assert not workspace.directory.parent.exists()
    assert before == {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}


def test_app_adopts_only_on_explicit_binding_and_reuses_session(workspace, monkeypatch):
    cid, project = str(uuid.uuid4()), str(uuid.uuid4())
    transcript(cid, dict(type="USER_INPUT", content="First prompt"))
    config = Path.home() / ".gemini" / "config"
    config.mkdir()
    settings = {"sidecars": {"hmux-dev": {"enabled": True, "projectId": project}}}
    (config / "config.json").write_text(json.dumps(settings))
    hooks = config / "hooks.json"
    hooks.write_text('{"hmux-observe":{"Stop":[{"command":"hmux agy-app observe-stop"}]}}')
    monkeypatch.setattr(agy_app, "_sidecar_running", lambda path: path == agy_app._data("hmux-dev"))
    calls = []

    def fake_api(*args):
        assert args == ("get-conversation-metadata", cid)
        return {"conversationId": cid, "projectId": project, "status": "IDLE"}

    def exchange(root, req, **kwargs):
        assert root == agy_app._data("hmux-dev")
        calls.append(req["action"])
        return agy_app._dispatch(root, project, req)

    def command(*args):
        parsed = cli.parser().parse_args([*workspace.options, *args])
        return agy_app.run(parsed, None)

    monkeypatch.setattr(agy_app, "_api", fake_api)
    monkeypatch.setattr(agy_app, "_exchange", exchange)
    monkeypatch.setattr(workspace, "cli", command)
    ref = dict(source="agy", nativeId="app:" + cid)
    workspace.dispatch(dict(action="native.link", selections=[ref]))
    assert not calls
    bound = workspace.dispatch(dict(ref, action="native.bind", project="untrusted", title="untrusted"))
    assert bound == workspace.dispatch(dict(ref, action="native.bind"))
    assert calls == ["probe", "adopt"]
    session = SessionOverlayStore(workspace.directory.parent).read_session("agy", bound["session"])
    assert session["backend"] == "app" and session["nativeSessionId"] == cid and session["appProject"] == project
    hooks.write_text("{}")
    assert not antigravity.scan(workspace.args)[0]["resumeAvailable"]
    hooks.write_text('{"hmux-observe":{"Stop":[{"command":"hmux agy-app observe-stop"}]}}')
    settings["sidecars"]["hmux-dev"]["projectId"] = str(uuid.uuid4())
    (config / "config.json").write_text(json.dumps(settings))
    with pytest.raises(ValueError, match="sidecar"):
        workspace.dispatch(dict(ref, action="native.bind"))
    assert calls == ["probe", "adopt"]


def test_native_cli_resume_uses_original_id_and_only_new_message(workspace, tmp_path):
    binary = tmp_path / "mock_agy.py"
    binary.write_text(
        'import json, sys\n'
        'args = sys.argv[1:]\n'
        'cid = args[args.index("--resume") + 1]\n'
        'response = cid + " " + args[args.index("-p") + 1]\n'
        'print(json.dumps({"event":"init","conversation_id":cid}))\n'
        'print(json.dumps({"event":"result","result":{"conversation_id":cid,"status":"SUCCESS",'
        '"response":response}}))\n', encoding="utf-8")
    Path(workspace.args.config_file).write_text(json.dumps({"drivers": {"agy": {"binary": str(binary)}}}))
    cid = str(uuid.uuid4())
    transcript(cid, dict(type="USER_INPUT", content="App"), backend="app")
    transcript(cid, dict(type="USER_INPUT", content="CLI", cwd=str(tmp_path)), backend="cli")
    db = tmp_path / ".gemini" / "antigravity-cli" / "conversations" / (cid + ".db")
    db.parent.mkdir()
    db.write_bytes(b"opaque")
    ref = dict(source="agy", nativeId="cli:" + cid)
    bound = workspace.dispatch(dict(ref, action="native.bind", cwd="/elsewhere", backend="app"))
    assert bound == workspace.dispatch(dict(ref, action="native.bind"))
    assert Path(bound["cwd"]) == tmp_path.resolve()
    listing = workspace.dispatch(dict(action="native.list", source="agy"))
    assert sorted((r["backend"], r["title"]) for r in listing) == [("app", "App"), ("cli", "CLI")]
    result = workspace.dispatch(dict(bound, action="send", request="test-resume", message="follow up"))
    for _ in range(30):
        summary = workspace.dispatch(dict(bound, action="read", turn=result["turnId"]))
        if summary["status"] == "completed":
            break
        time.sleep(0.1)
    assert summary["text"] == cid + " follow up"


def test_overlay_fallback_and_missing_cli(workspace, tmp_path, monkeypatch):
    monkeypatch.setattr(AgyDriver, "resolve_binary", lambda self: (None, []))
    store = SessionOverlayStore(workspace.directory.parent)
    session = store.create_session("agy", native_session_id="agy-native-99", title="CLI", cwd=str(tmp_path))
    store.create_session("agy", native_session_id="private", ephemeral=True)
    broken = store.meta_path("agy", "broken")
    broken.parent.mkdir()
    broken.write_bytes(b"{")
    store.events_path("agy", session["sessionId"]).write_text(
        '{"kind":"system_event","text":"private"}\n{"kind":"turn_completed","text":"reply","ts":123.5}\n')
    db = tmp_path / ".gemini" / "antigravity-cli" / "conversations" / (str(uuid.uuid4()) + ".db")
    db.parent.mkdir(parents=True)
    db.write_bytes(b"private")
    rows = antigravity.scan(workspace.args)
    assert len(rows) == 2
    for row in rows:
        assert row["reason"] == "cli" and not row["resumeAvailable"]
        preview = antigravity.preview(row["nativeId"], workspace.args)
        assert preview["truncated"] and "private" not in str(preview["messages"])
        expected = [{"role": "assistant", "text": "reply", "time": 123500}] if row["title"] == "CLI" else []
        assert preview["messages"] == expected
        with pytest.raises(ValueError, match="Install"):
            workspace.dispatch(dict(row, action="native.bind", resumeAvailable=True))


def test_malformed_ids_and_symlinked_transcript_fail_closed(workspace, tmp_path):
    cid = str(uuid.uuid4())
    log = transcript(cid, dict(type="USER_INPUT", content="hello"))
    for bad in ("", cid, "app:../bad", "cli:last", "cli:--help", "other:" + cid, "cli:a:b", None):
        with pytest.raises(ValueError):
            antigravity.preview(bad, workspace.args)
    destination = tmp_path / "outside"
    log.rename(destination)
    try:
        log.symlink_to(destination)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert not antigravity.scan(workspace.args)
    with pytest.raises(ValueError):
        workspace.dispatch(dict(action="native.bind", source="agy", nativeId="app:" + cid))


def test_roots_follow_the_driver_home_and_ignore_unrelated_install_settings(workspace, tmp_path, monkeypatch):
    other = tmp_path / "another-user"
    monkeypatch.setenv("GEMINI_CONFIG_DIR", str(other / "config"))
    monkeypatch.setenv("AGY_HOME", str(other))
    home = tmp_path / ".gemini"
    assert antigravity.roots(workspace.args) == [home / "antigravity", home / "antigravity-cli"]
    cid = str(uuid.uuid4())
    transcript(cid, dict(type="USER_INPUT", content="Local"), backend="cli")
    store = SessionOverlayStore(workspace.directory.parent)
    store.create_session("agy", native_session_id=cid, native_storage_root=str(other), cwd=str(other))
    store.create_session("agy", native_session_id="elsewhere", native_storage_root=str(other))
    rows = antigravity.scan(workspace.args)
    assert len(rows) == 1 and rows[0]["title"] == "Local" and rows[0]["cwdFallback"]
    assert rows[0]["reason"] == "profile" and not rows[0]["resumeAvailable"]
    with pytest.raises(ValueError, match="profile"):
        workspace.dispatch(dict(rows[0], action="native.bind", resumeAvailable=True))


def test_cli_marks_fallback_directory_even_after_binding(workspace, monkeypatch):
    monkeypatch.setattr(AgyDriver, "resolve_binary", lambda self: ("mock", []))
    cid = str(uuid.uuid4())
    transcript(cid, dict(type="USER_INPUT", content="No working directory"), backend="cli")
    row, = antigravity.scan(workspace.args)
    assert row["cwdFallback"] and Path(row["cwd"]) == Path.cwd()
    workspace.dispatch(dict(row, action="native.bind"))
    assert antigravity.preview(row["nativeId"], workspace.args)["cwdFallback"]


def test_app_uses_only_confirmed_project_and_one_local_directory(workspace, tmp_path):
    cid, other, pid = (str(uuid.uuid4()) for _ in range(3))
    project = tmp_path / "测试 project"
    project.mkdir()
    for key in (cid, other):
        transcript(key, dict(type="USER_INPUT", content="App", cwd=str(tmp_path), projectId=pid))
    folder = tmp_path / ".gemini" / "config" / "projects"
    folder.mkdir(parents=True)
    descriptor = folder / (pid + ".json")

    def configure(*uris):
        resources = [{"folderUri": uri} for uri in uris]
        descriptor.write_text(json.dumps(dict(id=pid, name="Example", projectResources={"resources": resources})))

    configure(project.as_uri())
    root = agy_app._data("hmux-dev")
    root.mkdir(parents=True)
    (root / (cid + ".json")).write_text(json.dumps(dict(conversationId=cid, project=pid, requestId="secret")))
    rows = {r["nativeId"]: r for r in antigravity.scan(workspace.args)}
    row = rows["app:" + cid]
    assert row["projectId"] == pid and row["projectName"] == "Example" and row["cwd"] == str(project)
    assert not row["resumeAvailable"] and "secret" not in str(row)
    assert "projectId" not in rows["app:" + other] and not rows["app:" + other]["cwd"]
    for folders in ((project.as_uri(), tmp_path.as_uri()), ("file://host/share",), ("https://host",)):
        configure(*folders)
        assert antigravity.preview("app:" + cid, workspace.args)["cwd"] == ""
    store = SessionOverlayStore(workspace.directory.parent)
    store.create_session("agy", native_session_id=cid, cwd=str(tmp_path),
                         extra={"backend": "app", "appProject": str(uuid.uuid4())})
    row = antigravity.preview("app:" + cid, workspace.args)
    assert "projectId" not in row and not row["cwd"] and not row["resumeAvailable"]
