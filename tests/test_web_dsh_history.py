"""Disposable DeepSeek Harness logs with no access to a real DSH profile."""
import json
from types import SimpleNamespace

import pytest

from harness_mux import cli
from harness_mux.drivers.dsh import DshDriver
from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.web import dsh_history as dsh, history


SID = "session-a1eb1b39-9d6e-4212-a32e-f04ff4d80452"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "profile"))
    return tmp_path / "profile" / "sessions"


def write(root, cwd, *, sid=SID, version=4, compressed=False, extra=None, prompt="Question"):
    suffix = f".v{version}" if version else ""
    path = root / "--project--" / sid / f"session{suffix}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = dict(type="session", id=sid, version=version, createdAt=1000, cwd=str(cwd),
                  delegationDepth=0, isSeeded=False)
    header.update(extra or {})
    user = dict(role="user", source={"kind": "user"}, content=[{"type": "text", "text": prompt}])
    events = [
        ("user/message", dict(user, source={"kind": "reminder"})),
        ("user/message", user),
        ("tool/result", {"message": {"content": "hidden"}}),
        ("assistant/message", {"stream": ["hidden"], "message": {"role": "assistant", "content": [
            {"type": "reasoning", "text": "hidden"}, {"type": "tool-call", "text": "hidden"},
            {"type": "text", "text": "Answer API_KEY=hidden"},
        ]}}),
        ("session/title", {"title": "Design password=hidden"}),
    ]
    rows = [header] + [dict(type=t, data=d, time=2000 + i, seq=i) for i, (t, d) in enumerate(events)]
    parts = [(json.dumps(row) + "\n").encode() for row in rows]
    if compressed:
        try:
            from compression import zstd
        except ImportError:
            import zstandard as zstd
        path = path.with_suffix(".jsonl.zstd")
        parts = [zstd.compress(part) for part in parts]
    path.write_bytes(b"".join(parts))
    return path


@pytest.mark.parametrize("compressed", [False, True])
def test_default_store_uses_latest_generation_and_only_visible_text(root, tmp_path, compressed):
    path = write(root, tmp_path, compressed=compressed)
    write(root, tmp_path, version=0, compressed=compressed, prompt="stale")
    write(root, tmp_path, sid="child", extra={"origin": "subagent"})
    write(root, tmp_path, sid="other", extra={"id": SID})
    before = path.read_bytes()
    assert dsh.roots(None) == [root]
    record, = dsh.scan(None)
    assert record["nativeId"] == SID and record["source"] == "dsh"
    assert record["title"] == "Design [redacted]" and "messages" not in record
    preview = dsh.preview(SID, None)
    assert not preview["truncated"]
    assert preview["messages"] == [{"role": "user", "text": "Question", "time": 2001},
                                   {"role": "assistant", "text": "Answer [redacted]", "time": 2003}]
    assert path.read_bytes() == before


def test_dsh_limits_decoded_output_and_ignores_unreadable_sessions(root, tmp_path, monkeypatch):
    write(root, tmp_path, compressed=True, prompt="x" * 100_000)
    write(root, tmp_path, compressed=True, sid="broken").write_bytes(b"not zstd")
    write(root, tmp_path, sid="bad-header").write_bytes(b"not json")
    monkeypatch.setattr(history, "_TAIL", 2048)
    assert [row["nativeId"] for row in dsh.scan(None)] == [SID]
    preview = dsh.preview(SID, None)
    assert preview["truncated"] and not preview["messages"]
    for bad in ("../outside", SID + "/x", SID[:8], None, "last", "--help", "broken"):
        with pytest.raises(ValueError):
            dsh.preview(bad, None)


def test_dsh_rejects_links_and_ambiguous_native_ids(root, tmp_path):
    file = write(root, tmp_path)
    mixed = write(root, tmp_path, sid="mixed")
    with mixed.open("ab") as stream:
        stream.write(file.read_bytes())
    duplicate = root / "--another--" / SID / file.name
    duplicate.parent.mkdir(parents=True)
    duplicate.write_bytes(file.read_bytes())
    assert not dsh.scan(None)
    duplicate.unlink()
    hidden = write(tmp_path / "other", tmp_path, sid="private")
    try:
        (root / "--linked-project--").symlink_to(hidden.parent.parent, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not available")
    assert [row["nativeId"] for row in dsh.scan(None)] == [SID]


def test_dsh_adoption_requires_original_directory_and_headless_compatible_preset(root, tmp_path):
    write(root, tmp_path / "gone")
    write(root, tmp_path, sid="custom", extra={"agentPreset": "coding"})
    assert dsh.preview(SID, None)["missingCwd"]
    assert not dsh.preview("custom", None)["resumeAvailable"]
    for sid in (SID, "custom"):
        with pytest.raises(ValueError):
            dsh.adopt(None, dsh.preview(sid, None))


def test_dsh_resume_uses_native_session_id_and_profile(root, tmp_path, capsys):
    write(root, tmp_path)
    binary = tmp_path / "fake_dsh.py"
    binary.write_text(
        'import json, sys\n'
        'sid = sys.argv[sys.argv.index("--session-id") + 1]\n'
        'print(json.dumps({"type":"session", "sessionId":sid}))\n'
        'print(json.dumps({"type":"final", "text":json.dumps([sys.argv[1:], sys.stdin.read()])}))\n',
        encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"drivers": {"dsh": {"binary": str(binary)}}}), encoding="utf-8")
    state = tmp_path / "state"
    workspace = SimpleNamespace(directory=state / "web")
    record = dsh.preview(SID, None)
    target = dsh.adopt(workspace, record)
    assert dsh.adopt(workspace, record) == target
    store = SessionOverlayStore(state)
    existing, = store.list_sessions("dsh")
    assert existing["sessionId"] == target["session"] and existing["turnCount"] == 0
    assert existing["nativeStorageRoot"] == DshDriver(store).native_storage_root() == str(root.parent.resolve())
    assert cli.main([
        "--home", str(tmp_path / "home"), "--state-dir", str(state), "--config-file", str(config),
        "--bus-dir", str(tmp_path / "bus"), "--node=local", "send", "--harness=dsh",
        "--session=" + target["session"], "--wait", "--timeout=15", "--message", "继续",
    ]) == 0
    result = json.loads(capsys.readouterr().out)
    argv, message = json.loads(result["lastAssistantPreview"])
    assert argv == ["--profile", "headless", "--json", "--session-id", SID, "-"]
    assert message == "继续"
