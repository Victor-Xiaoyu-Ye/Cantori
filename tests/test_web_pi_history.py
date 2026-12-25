"""Local Pi history and follow-up via a fixture executable. No real agent calls."""
import json
from pathlib import Path
import time
from types import SimpleNamespace
import uuid

import pytest

from harness_mux import cli
from harness_mux.config import ConfigUsageError
from harness_mux.drivers import pi
from harness_mux.drivers.pi import PiDriver
from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.web import pi_history
from harness_mux.web.actions import Workspace


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for key in ("HMUX_NODE", "PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR", "HMUX_PI_BINARY"):
        monkeypatch.delenv(key, raising=False)
    binary = tmp_path / "mock_pi.py"
    binary.write_text(
        'from pathlib import Path\n'
        'import json, os, sys\n'
        'path = Path(sys.argv[sys.argv.index("--session") + 1])\n'
        'assert path.is_absolute() and path.is_file()\n'
        'header = json.loads(path.read_bytes().splitlines()[0])\n'
        'assert Path.cwd() == Path(header["cwd"])\n'
        'print(json.dumps(header))\n'
        'answer = json.dumps([str(path), os.environ["PI_CODING_AGENT_DIR"], sys.stdin.read()])\n'
        'print(json.dumps({"type":"agent_end", "messages":[{"role":"assistant","content":answer}]}))\n',
        encoding="utf-8")
    cfg = tmp_path / "hmux.json"
    cfg.write_text(json.dumps({"drivers": {"pi": {"binary": str(binary)}}}))
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(cfg),
        "--state-dir", str(tmp_path / "state"), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    return Workspace(args, Path(args.state_dir) / "web")


def message(key, parent, role, text):
    return dict(type="message", id=key, parentId=parent, timestamp="2026-01-01T00:00:00Z",
                message=dict(role=role, content=text))


def write(path, cid, cwd, *rows):
    header = dict(type="session", version=3, id=cid, cwd=str(cwd), timestamp="2025-12-31T23:59:10Z")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in (header, *rows)), encoding="utf-8")


def test_windows_binary_fallback_stays_in_user_profile(workspace, tmp_path, monkeypatch):
    driver = PiDriver(SessionOverlayStore(workspace.directory.parent))
    monkeypatch.setattr(pi, "os", SimpleNamespace(name="nt", environ={}))
    candidates = driver.candidate_binary_paths()
    assert all(path.is_absolute() for path in candidates)
    assert tmp_path / "AppData/Roaming/npm/pi.cmd" in candidates


def test_default_pi_history_follows_active_branch_and_context_edits(workspace, tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "cli", lambda *_a, **_kw: pytest.fail("History must be local"))
    cid = str(uuid.uuid4())
    root = tmp_path / ".pi/agent/sessions"
    assert pi_history.roots(workspace.args) == [root]
    path = root / "--workspace--" / ("2025-12-31T23-59-10Z_" + cid + ".jsonl")
    write(path, cid, tmp_path,
          message("a", None, "user", "private deleted"),
          message("b", "a", "assistant", "private old branch"),
          message("c", "a", "user", [{"type": "text", "text": "Hello"}, {"type": "image", "data": "private"}]),
          message("d", "c", "toolResult", "private"),
          message("e", "d", "assistant", [{"type": "thinking", "thinking": "private"},
                                            {"type": "text", "text": "private replaced"}]),
          dict(type="context_edit", id="f", parentId="e", targetId="a", replacement=None),
          dict(type="context_edit", id="g", parentId="f", targetId="e", replacement={"content": "你好"}),
          dict(type="session_info", id="h", parentId="g", name="Test branch"))
    with path.open("ab") as stream:
        stream.write(b'{"unfinished"')
    original = path.read_bytes()
    row, = workspace.dispatch(dict(action="native.list", source="pi"))
    assert row["nativeId"] == cid and row["title"] == "Test branch" and row["cwd"] == str(tmp_path)
    assert "messages" not in row and "path" not in row and row["updated"] > 0
    details = workspace.dispatch(dict(row, action="native.preview"))
    assert details["messages"] == [{"role": "user", "text": "Hello", "time": 1767225600000},
                                   {"role": "assistant", "text": "你好", "time": 1767225600000}]
    assert not details["truncated"] and path.read_bytes() == original
    assert not workspace.directory.parent.exists()


def test_pi_local_settings_and_session_dir_precedence(workspace, tmp_path, monkeypatch):
    agent = tmp_path / "custom profile"
    agent.mkdir()
    custom = tmp_path / "sessions here"
    override = tmp_path / "override"
    (agent / "settings.json").write_text(json.dumps({"sessionDir": str(custom)}))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent))
    assert pi_history.roots(None) == [custom]
    write(custom / "saved.jsonl", "short-id", tmp_path,
          dict(type="message", message={"role": "user", "content": "first line"}))
    assert pi_history.scan(None)[0]["title"] == "first line"
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(override))
    assert pi_history.roots(None) == [override] and not pi_history.scan(None)
    with pytest.raises(ValueError):
        pi_history.preview("short-id", None)
    write(override / "saved.jsonl", "another", tmp_path / "missing", message("a", None, "user", "a" * 12000))
    row = pi_history.preview("another", None)
    assert row["truncated"] and row["missingCwd"]
    with pytest.raises(ValueError, match="directory"):
        workspace.dispatch(dict(row, action="native.bind", cwd=str(tmp_path)))


def test_pi_resume_exact_file_custom_profile_and_verify_before_every_send(workspace, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "profile")
    project = tmp_path / "project"
    project.mkdir()
    root = tmp_path / "profile"
    path = root / "sessions/--project--/thread.jsonl"
    write(path, "pi-id", project, message("a", None, "user", "history"))
    ref = dict(source="pi", nativeId="pi-id")
    binding = workspace.dispatch(dict(ref, action="native.bind", piSessionFile="elsewhere", cwd="/untrusted"))
    assert binding == workspace.dispatch(dict(ref, action="native.bind"))
    store = SessionOverlayStore(workspace.directory.parent)
    session = store.read_session("pi", binding["session"])
    assert session["nativeSessionId"] == "pi-id" and session["piSessionFile"] == str(path)
    assert session["nativeStorageRoot"] == str(root.resolve())
    receipt = workspace.dispatch(dict(binding, action="send", request="pi-followup", message="new prompt"))
    for _ in range(30):
        summary = workspace.dispatch(dict(binding, action="read", turn=receipt["turnId"]))
        if summary["status"] == "completed":
            break
        time.sleep(0.1)
    assert json.loads(summary["text"]) == [str(path), str(root), "new prompt"]
    # Even an already-bound conversation must not reopen a replacement file.
    write(path, "other-id", project, message("a", None, "user", "replacement"))
    with pytest.raises(RuntimeError, match="Pi session changed"):
        workspace.dispatch(dict(binding, action="send", request="pi-replaced", message="blocked"))
    path.unlink()
    with pytest.raises(ConfigUsageError):
        PiDriver(store).build_env_overrides(session=session)


def test_pi_rejects_ambiguous_ids_corruption_and_symlinks(workspace, tmp_path):
    root, = pi_history.roots(None)
    first = root / "--one--" / "one.jsonl"
    second = root / "--two--" / "two.jsonl"
    write(first, "shared", tmp_path, message("a", None, "user", "one"))
    write(second, "shared", tmp_path, message("b", None, "user", "two"))
    write(root / "bad.jsonl", "cycle", tmp_path, message("a", "a", "user", "hidden"))
    write(root / "invalid.jsonl", "../escape", tmp_path, message("b", None, "user", "hidden"))
    (root / "broken.jsonl").write_text('{"unfinished":')
    assert not pi_history.scan(workspace.args)
    for key in ("shared", "cycle", "bad", "../escape", "missing", None):
        with pytest.raises(ValueError):
            pi_history.preview(key, workspace.args)
    second.unlink()
    assert pi_history.scan(None)[0]["title"] == "one"
    moved = tmp_path / "outside.jsonl"
    first.rename(moved)
    try:
        first.symlink_to(moved)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert not pi_history.scan(None)


def test_pi_upgrades_only_matching_unbound_overlay(workspace, tmp_path):
    store = SessionOverlayStore(workspace.directory.parent)
    driver = PiDriver(store)
    assert driver.native_storage_root() == str((tmp_path / ".pi").resolve())
    root, = pi_history.roots(None)
    file = root / "session.jsonl"
    write(file, "known", tmp_path, message("a", None, "user", "hello"))
    old = store.create_session("pi", native_session_id="known", cwd=str(tmp_path),
                               native_storage_root=driver.native_storage_root())
    assert driver.build_cli_args(session=old, is_first_turn=False)[-2:] == ["--session", "known"]
    ref = dict(source="pi", nativeId="known", action="native.bind")
    assert workspace.dispatch(ref)["session"] == old["sessionId"]
    updated = store.read_session("pi", old["sessionId"])
    assert driver.build_cli_args(session=updated, is_first_turn=False)[-2:] == ["--session", str(file)]
    file.rename(root / "another-file.jsonl")
    with pytest.raises(ValueError, match="changed"):
        workspace.dispatch(ref)
