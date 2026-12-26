"""Exercise detached workers with isolated native CLI fixtures, no model calls."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time

import pytest

from cantori import cli
from cantori.config import ConfigUsageError
from cantori.drivers.gemini_cli import GeminiCliDriver, gemini_home
from cantori.drivers.opencode import OpenCodeDriver, opencode_db, opencode_home
from cantori.drivers.registry import DriverRegistry
from cantori.drivers.runner import write_private_temp_file
from cantori.web.actions import Workspace


GEMINI_ID = "67fee8ee-dafa-4cc8-8f8a-c62646bfe8bc"
OPENCODE_ID = "ses_123456789abcABCdef01234567"


def test_private_worker_file_preserves_bytes(tmp_path):
    data = "第一行\nsecond\r\nthird\n".encode("utf-8")
    assert write_private_temp_file(tmp_path / "input.tmp", data).read_bytes() == data

# Generate the same distinct wire formats as gemini --output-format stream-json
# and opencode run --format json. Capture argv separately from the stdin prompt.
_MOCK = r'''
import json, os, sqlite3, sys
from pathlib import Path

args = sys.argv[1:]
message = sys.stdin.buffer.read().decode()
assert message and message not in " ".join(args)
gemini = args[:2] == ["--output-format", "stream-json"]
assert gemini or args[:3] == ["run", "--format", "json"]
assert os.environ.get("NO_BROWSER") == "true" if gemini else "--attach" not in args
flag = "--resume" if gemini else "--session"
resume = args[args.index(flag) + 1] if flag in args else None
sid = GEMINI_ID if gemini else OPENCODE_ID
if resume:
    assert resume == sid
if not gemini:
    file = Path(os.environ["OPENCODE_DB"])
    assert file.is_absolute()
    if not resume:
        file.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(file) as db:
            db.execute("CREATE TABLE session(id TEXT PRIMARY KEY, directory TEXT, title TEXT, time_updated INTEGER)")
            db.execute("INSERT INTO session VALUES (?, ?, 'Fixture', 1000)", (sid, str(Path.cwd())))
with Path("calls.jsonl").open("a", encoding="utf-8") as output:
    print(json.dumps([args, message]), file=output)

def emit(kind, **fields):
    print(json.dumps(dict(type=kind, **fields)), flush=True)

if message == "mismatch":
    sid = "c754d856-57ba-495e-9be1-e337574d142d" if gemini else "ses_different"
print("banner must not appear as the answer")
emit("unknown", session_id="foreign", text="private")
if gemini:
    if message != "no-id":
        emit("init", session_id=sid, model="fixture")
    emit("message", role="user", content="private")
    emit("tool_use", tool_name="fixture", parameters={"text":"private"})
    emit("tool_result", status="success", output="private")
    emit("message", role="assistant", content="Hello", delta=True)
    emit("message", role="assistant", content=" ", delta=True)
    emit("message", role="assistant", content="世界", delta=True)
    if message == "error":
        emit("error", severity="error", message="fixture rejected")
    if message != "partial":
        emit("result", status="success")
else:
    def part(kind, **fields):
        emit(kind, sessionID=sid, part=dict(sessionID=sid, **fields))
    part("step_start", type="step-start")
    part("reasoning", text="private")
    part("tool_use", state={"output":"private"})
    part("step_finish", type="step-finish", reason="tool-calls")
    if message == "partial":
        sys.exit(0)
    part("step_start", type="step-start")
    part("text", type="text", text="Hello 世界")
    if message == "error":
        emit("error", sessionID=sid, error={"name":"APIError","data":{"message":"fixture rejected"}})
    part("step_finish", type="step-finish", reason="stop")
'''


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path / "google profile"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("OPENCODE_DB", "custom/profile.db")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "pi"))
    monkeypatch.delenv("HMUX_NODE", raising=False)
    monkeypatch.delenv("SANDBOX", raising=False)
    executable = tmp_path / "fixture.py"
    executable.write_text(f"GEMINI_ID = {GEMINI_ID!r}\nOPENCODE_ID = {OPENCODE_ID!r}\n" + _MOCK, encoding="utf-8")
    return DriverRegistry(tmp_path / "state", drivers_config={
        key: {"binary": str(executable)} for key in ("gemini-cli", "opencode")
    })


@pytest.mark.parametrize("name", ["opencode", "gemini-cli"])
def test_web_round_trip_through_real_hmux_cli(registry, tmp_path, name):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"drivers": registry.drivers_config}))
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(config),
        "--state-dir", str(registry.state_dir), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    dispatch = Workspace(args, registry.state_dir / "web").dispatch
    payload = dict(harness=name, cwd=str(tmp_path), title="Test")
    for op in ("create", "send"):
        receipt = dispatch(dict(payload, action=op, message="new " + op, request=name + op))
        payload["session"] = receipt["sessionId"]
        for _ in range(30):
            result = dispatch(dict(payload, action="read", turn=receipt["turnId"]))
            if result["status"] == "completed":
                break
            time.sleep(.1)
        assert result["text"] == "Hello 世界"


@pytest.mark.parametrize("name, sid, flag", [("opencode", OPENCODE_ID, "--session"),
                                             ("gemini-cli", GEMINI_ID, "--resume")])
async def test_native_detached_turns_are_piped_and_use_an_exact_session(registry, tmp_path, name, sid, flag):
    driver = registry.get(name)
    project = tmp_path / "project"
    project.mkdir()
    prompt = "用户输入\n--help $(do not run)"
    first = await driver.create(cwd=str(project), message=prompt, model="fixture/model", wait=True, timeout=15)
    second = await driver.send(first["sessionId"], "new message", wait=True, timeout=15)
    for result in (first, second):
        assert result["status"] == "completed" and result["nativeSessionId"] == sid
        assert result["lastAssistantPreview"] == "Hello 世界"
        assert "private" not in str(result["events"])
    calls = [json.loads(row) for row in (project / "calls.jsonl").read_text().splitlines()]
    assert [message for _, message in calls] == [prompt, "new message"]
    assert flag not in calls[0][0]
    assert calls[1][0][calls[1][0].index(flag) + 1] == sid
    assert all("--model=fixture/model" in args for args, _ in calls)
    if name == "opencode":
        with sqlite3.connect(opencode_db()) as db:
            db.execute("DELETE FROM session")
        with pytest.raises(ConfigUsageError, match="unavailable"):
            await driver.send(first["sessionId"], "must not create replacement")
        assert len((project / "calls.jsonl").read_text().splitlines()) == 2


@pytest.mark.parametrize("name", ["opencode", "gemini-cli"])
async def test_worker_rejects_missing_terminal_errors_and_wrong_id(registry, tmp_path, name):
    driver = registry.get(name)
    first = await driver.create(cwd=str(tmp_path), message="initial", wait=True, timeout=15)
    assert first["status"] == "completed"
    attempts = [("partial", "completion"), ("error", "fixture rejected"), ("mismatch", "different native")]
    if name == "gemini-cli":
        attempts.append(("no-id", "native session ID"))
    for prompt, reason in attempts:
        result = await driver.send(first["sessionId"], prompt, wait=True, timeout=15)
        assert result["status"] == "failed" and reason in result["error"]
        assert result["nativeSessionId"] == first["nativeSessionId"]


def test_profile_paths_and_alias_safety(registry, tmp_path, monkeypatch):
    assert registry.get("gemini").name == "agy"
    assert registry.get("gemini-cli").binary_name == "gemini"
    assert gemini_home() == tmp_path / "google profile/.gemini"
    assert opencode_home() == tmp_path / "data/opencode"
    assert opencode_db() == tmp_path / "data/opencode/custom/profile.db"
    for name in ("gemini-cli", "opencode"):
        driver = registry.get(name)
        session = dict(nativeStorageRoot=driver.native_storage_root(), cwd=str(tmp_path), turnCount=1)
        for bad in (None, "last", "latest", "1", "../file", "--help", "ses_"):
            with pytest.raises(ConfigUsageError):
                driver.validate_session(dict(session, nativeSessionId=bad))
    old = registry.get("gemini-cli").native_storage_root()
    with pytest.raises(ConfigUsageError, match="unavailable"):
        registry.get("gemini-cli").validate_session(dict(
            nativeStorageRoot=old, cwd=str(tmp_path), nativeSessionId=GEMINI_ID, geminiImported=True))
    monkeypatch.setenv("SANDBOX", "sandbox-exec")
    assert gemini_home() == tmp_path / "google profile/.cache/.gemini"
    with pytest.raises(ConfigUsageError, match="profile"):
        registry.get("gemini-cli").validate_session(dict(nativeStorageRoot=old, nativeSessionId=GEMINI_ID))
    old = registry.get("opencode").native_storage_root()
    monkeypatch.setenv("OPENCODE_DB", str(tmp_path / "other.db"))
    assert opencode_db() == tmp_path / "other.db"
    with pytest.raises(ConfigUsageError, match="database"):
        registry.get("opencode").validate_session(dict(nativeStorageRoot=old, nativeSessionId=OPENCODE_ID))
    monkeypatch.setenv("OPENCODE_DB", ":memory:")
    with pytest.raises(ConfigUsageError, match="persistent"):
        registry.get("opencode").native_storage_root()


def test_parse_errors_and_non_answer_frames():
    for driver in (GeminiCliDriver, OpenCodeDriver):
        assert driver.parse_frame("not JSON") is None
        assert driver.parse_frame("[]") is None
    assert GeminiCliDriver.parse_frame('{"type":"message","role":"user","content":"hidden"}') is None
    assert GeminiCliDriver.parse_frame('{"type":"init","session_id":"latest"}')["kind"] == "turn_failed"
    assert GeminiCliDriver.parse_frame('{"type":"result","status":"error"}')["kind"] == "turn_failed"
    assert GeminiCliDriver.parse_frame('{"type":"error","severity":"warning"}')["severity"] == "warning"
    assert OpenCodeDriver.parse_frame(json.dumps(dict(type="text", sessionID=OPENCODE_ID,
        part=dict(type="text", sessionID="ses_other", text="hidden"))))["kind"] == "turn_failed"
