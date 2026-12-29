"""Meeting recovery uses a read-only overlay check or an explicit message-free Codex fork."""
from contextlib import asynccontextmanager, redirect_stderr, redirect_stdout
import io
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cantori import cli
from cantori.web.actions import Workspace


PARENT = "11111111-1111-1111-1111-111111111111"
CHILD = "22222222-2222-2222-2222-222222222222"
BRANCH = dict(action="branch", harness="codex", session=PARENT, request="reconnect-123")
RECEIPT = dict(requestId=BRANCH["request"], created=True, firstTurnRequested=False,
               implicitPrompt=False, threadId=CHILD, provider="original")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    state = tmp_path / "state"
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "home"), "--config-file", str(tmp_path / "config.json"),
        "--state-dir", str(state), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected subprocess"))
    return Workspace(args, state / "web")


def test_message_free_branch_through_cli_and_codex_receipts(workspace, tmp_path, monkeypatch):
    """Use real parsing, native fork checks and replay, with only the RPC endpoint simulated."""
    calls = []
    parent = dict(id=PARENT, modelProvider="original", model="example")

    async def request(method, params):
        calls.append(method)
        assert params["threadId"] == PARENT
        if method == "thread/read":
            return {"thread": parent}
        assert method == "thread/fork"
        assert params["modelProvider"] == "original"
        return {"thread": dict(parent, id=CHILD, forkedFromId=PARENT)}

    @asynccontextmanager
    async def connect():
        yield SimpleNamespace(request=request)

    endpoint = SimpleNamespace(provider="original", rpc=connect)
    runtime = SimpleNamespace(home=tmp_path / "home", state=workspace.directory.parent,
                              endpoint=AsyncMock(return_value=endpoint))
    monkeypatch.setattr(cli, "Runtime", lambda *args, **kw: runtime)
    monkeypatch.setattr(cli.Tasks, "catalogs", AsyncMock(return_value=[endpoint]))

    def invoke(argv, **kwargs):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = cli.main(argv[argv.index("--node=local"):])
        return subprocess.CompletedProcess(argv, code, out.getvalue().encode(), err.getvalue().encode())

    monkeypatch.setattr(subprocess, "run", invoke)
    expected = {"sessionId": CHILD, "provider": "original"}
    assert workspace.dispatch(BRANCH) == expected
    assert workspace.dispatch(BRANCH) == expected
    assert calls.count("thread/fork") == 1
    parent["turns"] = [{"id": "current", "status": "inProgress"}]
    with pytest.raises(RuntimeError, match="completed turn boundary"):
        workspace.dispatch(dict(BRANCH, request="another"))
    assert calls.count("thread/fork") == 1


def test_branch_forks_once_without_provider_override_or_message(workspace, monkeypatch):
    calls = []

    def invoke(argv, **kwargs):
        calls.append(argv)
        assert "--node=local" in argv and kwargs["input"] == b""
        assert argv[argv.index("fork"):] == [
            "fork", "--harness=codex", "--session=" + PARENT, "--request-id=reconnect-123"]
        return subprocess.CompletedProcess(argv, 0, json.dumps({**RECEIPT, "extra": "private"}).encode(), b"")

    monkeypatch.setattr(subprocess, "run", invoke)
    result = workspace.dispatch(dict(BRANCH, provider="other", node="remote", cwd="/", binary="other"))
    assert result == {"sessionId": CHILD, "provider": "original"}
    assert len(calls) == 1
    for bad in [dict(harness="claude"), dict(harness="pi"), dict(session=PARENT[:8]),
                dict(session="last"), dict(session="other:codex:" + PARENT), dict(request=""),
                dict(message="do not send")]:
        with pytest.raises(ValueError):
            workspace.dispatch({**BRANCH, **bad})
    assert len(calls) == 1


def test_branch_rejects_unverified_receipts_and_does_not_retry(workspace, monkeypatch):
    for fields in [
        dict(created=False), dict(requestId="stale"), dict(sourceThreadId=CHILD),
        dict(threadId=PARENT), dict(threadId=CHILD[:7]), dict(sessionId=PARENT), dict(childId=PARENT),
        dict(blocked=True), dict(partial=True), dict(status="delivery_unknown"), dict(provider=""),
        dict(firstTurnRequested=True), dict(implicitPrompt=True), dict(turnId="turn-1"),
        dict(accepted=True), dict(ephemeral=True),
    ]:
        monkeypatch.setattr(workspace, "cli", lambda *a: {**RECEIPT, **fields})
        with pytest.raises((RuntimeError, ValueError)):
            workspace.dispatch(BRANCH)

    calls = []

    def ambiguous(*args):
        calls.append(args)
        raise RuntimeError("CLI timeout")

    monkeypatch.setattr(workspace, "cli", ambiguous)
    with pytest.raises(RuntimeError, match="CLI timeout"):
        workspace.dispatch(BRANCH)
    assert len(calls) == 1


def test_early_agy_interrupt_is_detected_without_writes(workspace):
    store = workspace.progress.store
    check = dict(action="session.check", harness="agy", session="s")
    assert workspace.dispatch(check) == {}
    store.create_session("agy", session_id="s", extra={"turnCount": 1, "status": "interrupted"})
    path = store.meta_path("agy", "s")
    before = path.read_bytes(), path.stat().st_mtime_ns
    assert workspace.dispatch(check) == {"recovery": "fresh"}
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    base = dict(backend="cli", turnCount=1, status="interrupted", activeTurnId=None, nativeSessionId=None)
    for fields in [
        dict(status="starting"), dict(status="running"), dict(activeTurnId="turn-1"),
        dict(turnCount=0), dict(nativeSessionId="real"), dict(backend="app"),
    ]:
        store.update_session("agy", "s", {**base, **fields})
        assert workspace.dispatch(check) == {}
    for bad in [dict(harness="codex"), dict(session="last"), dict(session="../s"), dict(session="pi:s")]:
        with pytest.raises(ValueError):
            workspace.dispatch({**check, **bad})
