import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from harness_mux import cleanup, cli, observe, organization, rpc, sections
from harness_mux.cli import status_code
from harness_mux.config import ConfigUsageError
from harness_mux.rpc import _recovery_fields
from harness_mux.state import read_json
from harness_mux.transport import RpcError, TransportError


def uid(n):
    return str(UUID(int=n))


DEFAULT = {"id": uid(900), "name": "Agent Tasks"}
PIN = {"id": sections.PINNED_SECTION_ID}
OTHER = {"id": uid(901), "name": "Private"}


def turn(client="sent", *, tid="turn", status="completed"):
    message = dict(type="userMessage", content="PRIVATE PROMPT")
    if client is not None:
        message["clientId"] = client
    return dict(id=tid, items=[message], status=status)


class Server:
    def __init__(self, root):
        self.state, self.home = root / "state", root / "home"
        self.resolved = dict(codexHome=self.home, effectiveStateDir=self.state, effectiveNodeId="local",
                             organization=dict(codexSection="Agent Tasks"))
        self.rows, self.metadata, self.turns, self.queue = {}, {}, {}, {}
        self.archived, self.loaded = set(), set()
        self.sections = [DEFAULT, OTHER]
        self.calls, self.writes = [], []
        self.hook = None

    def add(self, n, *, origin="external", tags=("a", "b"), archived=False, **fields):
        tid = uid(n)
        row = dict(id=tid, modelProvider="p", ephemeral=False, section=None, name="PRIVATE TITLE",
                   parentThreadId=None, status=dict(type="idle"), updatedAt=12)
        row.update(fields)
        self.rows[tid] = row
        self.turns[tid] = [turn()]
        if archived:
            self.archived.add(tid)
        if origin:
            organization.create_codex_record(self.state, self.home, tid, origin=origin, tags=tags)
            organization.append_codex_client_id(self.state, self.home, tid, "sent")
        return tid

    @asynccontextmanager
    async def connect(self, resolved, *, app_socket, warnings):
        yield [(SimpleNamespace(provider="p"), self)]

    async def request(self, method, params):
        self.calls.append(method)
        tid = params.get("threadId")
        if self.hook:
            self.hook(method, tid)
        if method == "thread/read":
            assert params["includeTurns"] is False
            return {"thread": deepcopy(self.metadata.get(tid) or self.rows[tid])}
        if method == "thread/list":
            assert params["useStateDbOnly"] and "subAgent" in params["sourceKinds"]
            data = [v for k, v in self.rows.items() if (k in self.archived) == params["archived"]]
        elif method == "thread/loaded/list":
            data = sorted(self.loaded)
        elif method == "threadSection/list":
            data = self.sections
        elif method == "thread/queue/list":
            data = self.queue.get(tid, [])
        elif method == "thread/turns/list":
            assert params["itemsView"] == "full" and params["sortDirection"] == "desc"
            data = self.turns[tid]
        else:
            assert method in ("thread/archive", "thread/unarchive")
            assert params == {"threadId": tid}
            self.writes.append((method, tid))
            if method == "thread/archive":
                assert tid not in self.archived
                self.archived.add(tid)
                self.loaded.discard(tid)
                self.rows[tid]["status"] = {"type": "notLoaded"}
                return {}
            self.archived.remove(tid)
            return {"thread": self.rows[tid]}
        start = int(params.get("cursor") or 0)
        end = start + min(params["limit"], 2)
        return dict(data=deepcopy(data[start:end]), nextCursor=str(end) if end < len(data) else None)

    async def apply(self, batch="batch", tags=None):
        return await cleanup.apply_cleanup(self.resolved, batch_request_id=batch, tags=tags)

    async def undo(self, path):
        return await cleanup.unarchive_from_manifest(self.resolved, path, request_id="restore")


@pytest.fixture
def server(tmp_path, monkeypatch):
    s = Server(tmp_path)
    monkeypatch.setattr(observe, "open_existing", s.connect)
    yield s
    assert "thread/delete" not in s.calls


@pytest.mark.parametrize("windows", [False, True])
async def test_unsupported_no_files(tmp_path, monkeypatch, windows):
    if windows:
        monkeypatch.setattr(observe.sys, "platform", "win32")
    else:
        monkeypatch.setenv("HMUX_FORCE_PROXY", "1")
    result = await cleanup.preview_cleanup(Server(tmp_path).resolved)
    assert result["status"] == "unsupported" and result["partial"] and "proxyUnsupported" in result["warnings"]
    assert not list(tmp_path.iterdir())


async def test_read_only_first_reason_and_full_history(server, monkeypatch):
    s = server
    safe = s.add(1, section=DEFAULT)
    s.add(2, origin="hmux", tags=[], section=PIN)
    s.add(3, tags=["a"], section=PIN)
    s.add(4, section=PIN)
    s.add(5, section=OTHER)
    s.add(6, ephemeral=True)
    s.add(7, status={"type": "active"})
    s.add(8, status={"type": "idle", "activeFlags": ["waitingOnApproval"]})
    s.add(9, status={"type": "systemError"})
    s.turns[s.add(10)] = []
    s.turns[s.add(11)] = [turn(status="interrupted")]
    s.turns[s.add(12)] = [turn(), turn(status="inProgress", tid="old")]
    s.queue[s.add(13)] = [{"id": "q"}]
    s.turns[s.add(14)] = [turn(), turn(tid="t2"), turn(None, tid="t1")]
    s.turns[s.add(15)] = [turn("different")]
    s.metadata[s.add(16)] = dict(s.rows[safe], id=uid(16), modelProvider="q")
    s.metadata[s.add(17)] = s.rows[safe]
    del s.rows[s.add(18)]["section"]
    s.add(19, archived=True)
    s.loaded.add(safe)

    def snapshot():
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in s.state.rglob("*")}

    before = snapshot()
    def no_write(*args, **kwargs):
        pytest.fail("preview attempted a write or lock")
    monkeypatch.setattr(cleanup, "atomic_json", no_write)
    monkeypatch.setattr(cleanup, "locked", no_write)
    monkeypatch.setattr(organization, "_update", no_write)
    result = await cleanup.preview_cleanup(s.resolved, tags=["b", "a"])
    assert result["dryRun"] and snapshot() == before and not s.writes
    assert result["candidates"] == [dict(threadId=safe, provider="p", sectionId=DEFAULT["id"],
                                         title="PRIVATE TITLE", updatedAt=12, tags=["a", "b"], turnId="turn")]
    assert result["skippedByReason"] == dict(
        notExternal=1, tagMismatch=1, pinned=1, otherSection=1, notPersistent=1, notIdle=3, emptyThread=1,
        notCompleted=1, activeTurn=1, queued=1, manualTakeover=2, providerMismatch=1, verificationFailed=1,
        sectionUnknown=1, notLive=1)


async def test_live_not_loaded_completed_thread_is_eligible_and_reversible(server):
    cold = server.add(31, section=DEFAULT, status={"type": "notLoaded"})
    preview = await cleanup.preview_cleanup(server.resolved, tags=["a"])
    assert [c["threadId"] for c in preview["candidates"]] == [cold]
    assert not preview["skippedByReason"]
    applied = await cleanup.apply_cleanup(server.resolved, batch_request_id="cold-batch", tags=["a"])
    assert [e["state"] for e in applied["entries"]] == ["archived"]
    restored = await cleanup.unarchive_from_manifest(server.resolved, applied["manifest"], request_id="cold-undo")
    assert [e["state"] for e in restored["entries"]] == ["restored"]


@pytest.mark.parametrize("target,expected", [(None, 1), ("", 1), ("Agent Tasks", 1), ("id:" + DEFAULT["id"], 2)])
async def test_sections_never_create_or_guess(server, target, expected):
    server.add(1)
    server.add(2, section=DEFAULT)
    server.sections.append(dict(DEFAULT, id=uid(999)))
    server.resolved["organization"]["codexSection"] = target
    result = await cleanup.preview_cleanup(server.resolved)
    assert len(result["candidates"]) == expected
    if target == "Agent Tasks":
        assert result["skippedByReason"] == {"ambiguousSection": 1}


async def test_tree_across_domains_isolated_coverage(server):
    s = server
    safe = s.add(1)
    s.add(11, origin=None, forkedFromId=safe)
    s.add(12, origin=None, parentThreadId=safe, archived=True, status=dict(type="notLoaded"))
    root = s.add(2)
    mid = s.add(13, origin=None, parentThreadId=root, archived=True)
    s.add(14, origin=None, parentThreadId=mid, modelProvider="other")
    loaded = s.add(15, origin=None, parentThreadId=s.add(3))
    s.loaded.add(loaded)
    s.metadata[loaded] = s.rows.pop(loaded)
    s.add(16, origin=None, parentThreadId=s.add(4), archived=True, status=dict(type="active"))
    s.turns[s.add(5)][0]["items"].append(dict(type="collabAgentToolCall", tool="spawnAgent",
                                              receiverThreadIds=[uid(1234)]))
    del s.rows[s.add(6)]["parentThreadId"]
    result = await cleanup.preview_cleanup(s.resolved)
    assert result["partial"] and [row["threadId"] for row in result["candidates"]] == [safe]
    assert result["skippedByReason"] == dict(activeChildTree=3, treeCoverageUnknown=2)
    await s.apply()
    assert s.writes == [("thread/archive", safe)]


@pytest.mark.parametrize("client", [None, "app"])
async def test_persist_takeover_without_receipts(server, client):
    tid = server.add(1)
    server.turns[tid] = [turn(client)]
    assert (await server.apply())["skippedByReason"] == dict(manualTakeover=1)
    assert organization.read_codex_record(server.state, server.home, tid)["manualTakeover"] is True
    server.turns[tid] = [turn()]
    server.calls.clear()
    assert (await server.apply("second"))["skippedByReason"] == dict(manualTakeover=1)
    assert "thread/read" not in server.calls and not server.writes


async def test_manifest_precedes_archive_replay_restore_and_no_receipts(server, monkeypatch):
    s = server
    ids = [s.add(1), s.add(2, section=DEFAULT)]
    root = s.state / "organization" / "cleanup" / organization.codex_home_key(s.home)
    path = root / (hashlib.sha256(b"batch").hexdigest() + ".json")
    states = []
    def write(target, data):
        if target.name == "archive.key":
            return atomic(target, data)
        assert target == path
        states.append([e["state"] for e in data["entries"]])
        atomic(target, data)
    atomic = cleanup.atomic_json
    monkeypatch.setattr(cleanup, "atomic_json", write)

    def check(method, tid):
        if method == "thread/archive":
            assert read_json(path)["entries"][ids.index(tid)]["state"] == "attempting"
    s.hook = check
    result = await s.apply(tags=["b", "a"])
    assert states == [["planned", "planned"], ["attempting", "planned"], ["archived", "planned"],
                      ["archived", "attempting"], ["archived", "archived"]]
    assert result["manifest"] == str(path) and "PRIVATE" not in path.read_text()
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
    assert not (s.state / "receipts").exists()
    s.add(3)
    s.calls.clear()
    assert (await s.apply(tags=["a", "b", "a"]))["reusedBatch"]
    with pytest.raises(ConfigUsageError, match="conflict"):
        await s.apply(tags=["a"])
    assert not s.calls
    assert [e["state"] for e in (await s.undo(path))["entries"]] == ["restored"] * 2
    await s.undo(path)
    await s.apply(tags=["a", "b"])
    assert s.writes == [(method, tid) for method in ("thread/archive", "thread/unarchive") for tid in ids]


async def test_same_home_concurrent_apply(server):
    tid = server.add(1)
    results = await asyncio.gather(server.apply(), server.apply())
    assert sorted(r["reusedBatch"] for r in results) == [False, True]
    assert server.writes == [("thread/archive", tid)]


async def test_invalid_batch_or_write_failure_never_archives(server, monkeypatch):
    server.add(1)
    for batch in ("", "  ", None):
        with pytest.raises(ConfigUsageError):
            await server.apply(batch)

    def fail(path, data):
        raise OSError("disk full")
    monkeypatch.setattr(cleanup, "atomic_json", fail)
    with pytest.raises(OSError, match="disk full"):
        await server.apply()
    assert not server.writes


@pytest.mark.parametrize("change,reason", [("turn", "changed"), ("manual", "manualTakeover"), ("queue", "queued"),
                                            ("pin", "pinned"), ("busy", "notIdle"), ("child", "activeChildTree")])
async def test_revalidate_after_planning(server, monkeypatch, change, reason):
    s = server
    tid = s.add(1)
    atomic = cleanup.atomic_json

    def write(path, data):
        atomic(path, data)
        if path.name != "archive.key" and data["entries"][0]["state"] == "planned":
            if change == "turn":
                s.turns[tid] = [turn(tid="different")]
            elif change == "manual":
                s.turns[tid] = [turn(None)]
            elif change == "queue":
                s.queue[tid] = [dict(id="queued")]
            elif change == "pin":
                s.rows[tid]["section"] = PIN
            elif change == "busy":
                s.rows[tid]["status"] = dict(type="active")
            else:
                s.add(2, origin=None, parentThreadId=tid)

    monkeypatch.setattr(cleanup, "atomic_json", write)
    entry = (await s.apply())["entries"][0]
    assert entry["state"] == "skipped" and entry["reason"] == reason and not s.writes


@pytest.mark.parametrize("lost", [TransportError("lost"), TimeoutError("timeout")])
async def test_lost_ack_stops_and_reconciles_only_existing_batch(server, lost):
    s = server
    first, second = s.add(1), s.add(2)
    def drop(method, tid):
        if method == "thread/archive":
            raise lost
    s.hook = drop
    result = await s.apply()
    path = result["manifest"]
    assert status_code(result) == 7
    fields = _recovery_fields(result, "batch")
    assert fields["manifest"] == path and fields["requestId"] == fields["batchRequestId"] == "batch"
    assert fields["retryable"] is False and fields["recoveryHint"]
    assert [e["state"] for e in read_json(Path(path))["entries"]] == ["unknown", "planned"]
    undo = await s.undo(path)
    assert status_code(undo) == 7 and undo["manifest"] == path and undo["requestId"] == "restore"
    assert "thread/unarchive" not in s.calls
    s.hook = None
    s.add(3)
    assert status_code(await s.apply()) == 7
    assert s.calls.count("thread/archive") == 1
    s.archived.add(first)
    assert [e["state"] for e in (await s.apply())["entries"]] == ["archived", "archived"]
    assert s.writes == [("thread/archive", second)]
    await s.undo(path)
    assert s.writes[1:] == [("thread/unarchive", first), ("thread/unarchive", second)]


@pytest.mark.parametrize("confirmed", [False, True])
async def test_crash_left_attempting_never_resends(server, confirmed):
    tid = server.add(1)
    def crash(method, thread):
        if method == "thread/archive":
            raise InterruptedErrorForTest
    class InterruptedErrorForTest(Exception):
        pass
    server.hook = crash
    with pytest.raises(InterruptedErrorForTest):
        await server.apply()
    path, = server.state.glob("organization/cleanup/*/*.json")
    assert read_json(path)["entries"][0]["state"] == "attempting"
    if confirmed:
        server.archived.add(tid)
    server.hook = None
    result = await server.apply()
    assert result["entries"][0]["state"] == ("archived" if confirmed else "unknown")
    assert server.calls.count("thread/archive") == 1


async def test_mixed_batch_restores_only_successes(server):
    bad, good = server.add(1), server.add(2)
    def reject(method, tid):
        if method == "thread/archive" and tid == bad:
            raise RpcError(method, {"code": -1, "message": "SECRET"})
    server.hook = reject
    result = await server.apply()
    assert [e["state"] for e in result["entries"]] == ["failed", "archived"]
    assert "SECRET" not in Path(result["manifest"]).read_text()
    server.archived.add(bad)
    await server.undo(result["manifest"])
    assert server.writes == [("thread/archive", good), ("thread/unarchive", good)]


async def test_restore_lost_ack_reconciles_without_resend(server):
    tid = server.add(1)
    path = (await server.apply())["manifest"]

    def drop(method, thread):
        if method == "thread/unarchive":
            server.archived.remove(tid)
            raise TransportError("lost")
    server.hook = drop
    result = await server.undo(path)
    assert status_code(result) == 7 and result["requestId"] == "restore"
    assert (await server.undo(path))["entries"][0]["state"] == "restored"
    assert server.calls.count("thread/unarchive") == 1


@pytest.mark.parametrize("edit", [
    lambda m: m.update(v=True), lambda m: m.update(v=2), lambda m: m.update(node="other"),
    lambda m: m.update(homeKey="x"), lambda m: m.update(batchRequestId="other"),
    lambda m: m.update(filterDigest="a" * 64), lambda m: m["entries"].append(m["entries"][0]),
    lambda m: m["entries"][0].update(threadId=uid(7)), lambda m: m["entries"][0].update(provider="other"),
    lambda m: m["entries"][0].update(turnId="different"), lambda m: m["entries"][0].update(sectionId=uid(3)),
    lambda m: m["entries"][0].update(archiveRequestId="a" * 64), lambda m: m["entries"][0].pop("reason"),
    lambda m: m["entries"][0].update(state="planned"), lambda m: m["entries"][0].update(state="unknown"),
    lambda m: m["entries"][0].update(state="failed"), lambda m: m["entries"][0].update(state="skipped"),
])
async def test_invalid_manifest_never_restores(server, edit):
    server.add(1)
    path = Path((await server.apply())["manifest"])
    m = read_json(path)
    edit(m)
    path.write_text(json.dumps(m))
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert "thread/unarchive" not in server.calls


async def test_manifest_path_confinement(server, tmp_path):
    server.add(1)
    path = Path((await server.apply())["manifest"])
    for bad in (tmp_path / path.name, path.parent / ".." / path.parent.name / path.name):
        with pytest.raises(ConfigUsageError):
            await server.undo(bad)
    with pytest.raises(ConfigUsageError):
        await cleanup.unarchive_from_manifest(dict(server.resolved, codexHome=tmp_path / "other"), path)
    assert "thread/unarchive" not in server.calls


@pytest.mark.skipif(os.name == "nt", reason="Requires symlink creation privileges")
@pytest.mark.parametrize("directory", [True, False])
async def test_symlink_manifest_or_parent(server, tmp_path, directory):
    server.add(1)
    path = Path((await server.apply())["manifest"])
    target = path.parent if directory else path
    target.rename(tmp_path / "outside")
    target.symlink_to(tmp_path / "outside", target_is_directory=directory)
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert "thread/unarchive" not in server.calls


@pytest.mark.parametrize("change", ["busy", "provider", "missing"])
async def test_restore_requires_current_archived_domain_and_identity(server, change):
    tid = server.add(1)
    path = (await server.apply())["manifest"]
    if change == "busy":
        server.rows[tid]["status"] = dict(type="active")
    elif change == "provider":
        server.rows[tid]["modelProvider"] = "other"
    else:
        del server.rows[tid]
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert "thread/unarchive" not in server.calls


@pytest.mark.parametrize("change", ["pin", "turn"])
async def test_app_changes_during_final_history_scan(server, change):
    tid = server.add(1)
    server.turns[tid].extend([turn(tid="second"), turn(tid="first")])

    def race(method, thread):
        if method == "thread/turns/list" and server.calls.count(method) == 4:
            if change == "pin":
                server.rows[thread]["section"] = PIN
            else:
                server.turns[thread].insert(0, turn(tid="new"))

    server.hook = race
    assert (await server.apply())["entries"][0]["state"] == "skipped"
    assert not server.writes


async def test_partial_undo_cancels_unstarted_entries(server):
    first, second, third = server.add(1), server.add(2), server.add(3)

    def lose_second(method, tid):
        if method == "thread/archive" and tid == second:
            raise TransportError("timeout")

    server.hook = lose_second
    result = await server.apply()
    assert status_code(result) == 7
    undo = await server.undo(result["manifest"])
    assert status_code(undo) == 7
    assert [e["state"] for e in undo["entries"]] == ["restored", "unknown", "skipped"]
    server.archived.add(second)
    await server.apply()
    assert server.writes == [("thread/archive", first), ("thread/unarchive", first)]
    assert third not in server.archived


async def test_archived_catalog_races_live_read(server):
    tid = server.add(1)
    path = (await server.apply())["manifest"]
    server.metadata[tid] = dict(server.rows[tid], path=str(server.home / "sessions" / "thread.jsonl"))
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert "thread/unarchive" not in server.calls


async def test_replay_after_disconnect_keeps_recovery_fields(server, monkeypatch):
    server.add(1)

    def disconnect(method, tid):
        if method == "thread/archive":
            raise TransportError("lost")

    server.hook = disconnect
    result = await server.apply()

    @asynccontextmanager
    async def offline(*args, **kwargs):
        yield []

    monkeypatch.setattr(observe, "open_existing", offline)
    replay = await server.apply()
    assert status_code(replay) == 7 and replay["manifest"] == result["manifest"]
    assert replay["requestId"] == replay["batchRequestId"] == "batch"


@pytest.fixture
def batch_cli(server, monkeypatch, tmp_path):
    for name, path in (("CODEX_HOME", server.home), ("HMUX_STATE_DIR", server.state),
                       ("HMUX_BUS_DIR", tmp_path / "bus"), ("HMUX_CONFIG_FILE", tmp_path / "config.json")):
        monkeypatch.setenv(name, str(path))
    monkeypatch.setenv("HMUX_NODE", "local")
    monkeypatch.setenv("HMUX_NODE_ID", "there")
    registry = rpc.NodeRegistry(local_node_id="here", local_bus=None, shared_bus=False,
                                nodes={"lab": rpc.NodeSpec("lab", target="lab")})
    monkeypatch.setattr(rpc.NodeRegistry, "load", lambda **kw: registry)
    for module in (cli, rpc):
        monkeypatch.setattr(module, "Runtime", lambda *a, **kw: pytest.fail("constructed Runtime"))
    return server


def test_cli_cleanup_preview_apply_and_restore(batch_cli, capsys):
    s = batch_cli
    tid = s.add(1)
    s.add(2, tags=["a"])
    args = ["cleanup", "--tag", "b", "--tag", "a"]
    assert cli.main(args) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["dryRun"] and [row["threadId"] for row in preview["candidates"]] == [tid]
    assert cli.main([*args, "--format", "text"]) == 0
    assert tid in capsys.readouterr().out and not s.writes
    assert not (s.state / "organization/cleanup").exists()
    assert cli.main([*args, "--apply", "--request-id", "batch"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert not report["dryRun"] and report["batchRequestId"] == "batch"
    assert cli.main(["unarchive", "--manifest", report["manifest"], "--request-id", "undo"]) == 0
    assert json.loads(capsys.readouterr().out)["requestId"] == "undo"
    assert s.writes == [("thread/archive", tid), ("thread/unarchive", tid)]


def test_batch_target_exclusions(batch_cli):
    undo = ["unarchive", "--manifest", "/target/manifest"]
    for target in ("--thread", "--name", "--session"):
        with pytest.raises(SystemExit) as error:
            cli.parser().parse_args([*undo, target, "T"])
        assert error.value.code == 2
    for args in (["--node", "all", "cleanup"], ["--node", "all", *undo],
                 [*undo, "--provider", "p"], [*undo, "--harness", "pi"], ["cleanup", "--tag", "!"]):
        assert cli.main(args) == 2
    assert not batch_cli.calls


def test_remote_preview_read_only_exchange(batch_cli, monkeypatch, capsys):
    tid = batch_cli.add(1)

    async def exchange(spec, envelope):
        assert spec.name == "lab" and envelope["op"] == "cleanup"
        assert envelope["args"] == {"apply": False, "tags": ["a"]}
        return await rpc.dispatch_rpc_request(envelope)

    monkeypatch.setattr(observe, "_exchange", exchange)
    assert cli.main(["--node", "lab", "cleanup", "--tag", "a"]) == 0
    assert json.loads(capsys.readouterr().out)["candidates"][0]["threadId"] == tid
    assert not batch_cli.writes


def test_remote_preview_unsupported_op_exits_2(batch_cli, monkeypatch, capsys):
    async def exchange(spec, envelope):
        raise observe.Unsupported("Unsupported RPC op: cleanup")

    monkeypatch.setattr(observe, "_exchange", exchange)
    assert cli.main(["--node", "lab", "cleanup", "--tag", "a"]) == 2
    err = json.loads(capsys.readouterr().err)
    assert err["errorType"] == "ConfigUsageError"
    assert "Unsupported RPC op: cleanup" in err["error"]


@pytest.mark.parametrize("restore", [False, True])
def test_remote_batch_unknown_through_stdio(batch_cli, monkeypatch, capsys, restore):
    s = batch_cli
    s.add(1)
    node = ["--node", "lab"]
    args = ["cleanup", "--apply", "--request-id", "batch"]
    if restore:
        assert cli.main(args) == 0
        path = json.loads(capsys.readouterr().out)["manifest"]
        args = ["unarchive", "--manifest", path, "--request-id", "undo"]

    def lose_ack(method, tid):
        if method in ("thread/archive", "thread/unarchive"):
            raise TransportError("lost")

    s.hook = lose_ack
    caps = rpc.ping_capabilities()
    cap = "codexUnarchive" if restore else "codexArchive"
    calls = []

    async def call(self, op, params, **kw):
        calls.append(op)
        if op == "ping":
            return {"capabilities": caps}
        assert op == "v1.strict" and kw["mutating"]
        assert params["requires"] == sorted([cap, rpc.ORGANIZATION, rpc.SECTIONS])
        assert params["op"] == ("unarchive.manifest" if restore else "cleanup")
        assert params["args"] == ({"manifest": path} if restore else {"apply": True})
        env = self._build_envelope(op, params, request_id=kw["request_id"])
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(env).encode() + b"\n")))
        assert await rpc.run_rpc_stdio() == 7
        return self._parse_response(capsys.readouterr().out.encode(), b"", 7, mutating=True,
                                    request_id=kw["request_id"])

    monkeypatch.setattr(rpc.SshTransport, "call", call)
    for feature in (cap, rpc.ORGANIZATION, rpc.SECTIONS):
        caps[feature] = False
        assert cli.main(node + args) == 2
        assert calls.pop() == "ping" and not calls
        caps[feature] = True
    capsys.readouterr()
    assert cli.main(node + args) == 7
    result = json.loads(capsys.readouterr().err)
    assert calls == ["ping", "v1.strict"]
    assert result["requestId"] == ("undo" if restore else "batch")
    assert result["batchRequestId"] == "batch" and result["recoveryHint"]
    assert result["status"] == "delivery_unknown" and Path(result["manifest"]).is_file()


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("outcome,code", [("failed", 3), ("partial", 4), ("unknown", 7)])
def test_batch_exit_priority(batch_cli, capsys, restore, outcome, code):
    s = batch_cli
    first = s.add(1)
    s.add(2)
    args = ["cleanup", "--apply"]
    if restore:
        assert cli.main(args) == 0
        args = ["unarchive", "--manifest", json.loads(capsys.readouterr().out)["manifest"]]

    def reject(method, tid):
        if method in ("thread/archive", "thread/unarchive"):
            if tid == first or outcome == "failed":
                raise RpcError(method, {"code": -1})
            if outcome == "unknown":
                raise TransportError("lost")

    s.hook = reject
    assert cli.main(args) == code


@pytest.mark.parametrize("op,params", [
    ("cleanup", {"apply": True}), ("unarchive.manifest", {"manifest": "/target/path"}),
    ("snapshot.get", {"tags": ["a"]}), ("history.search", {"origin": "external"}),
    ("history.occurrences", {"tags": ["a"]}),
])
async def test_receiver_rejects_missing_or_wrong_requirements(batch_cli, op, params):
    bare = dict(protoVersion=1, requestId="id", op=op, args=params)
    strict = dict(bare, op="v1.strict", args=dict(op=op, args=params, requires=[rpc.ORGANIZATION]))
    for env in (bare, strict):
        with pytest.raises(ConfigUsageError, match="v1.strict"):
            await rpc.dispatch_rpc_request(env)
    assert not batch_cli.calls


def test_remote_manifest_is_an_opaque_target_path(batch_cli, monkeypatch):
    path = r"C:\remote home\cleanup\only-on-target.json"
    calls = []

    async def call(self, op, params, **kwargs):
        calls.append(op)
        if op == "ping":
            return {"capabilities": rpc.ping_capabilities()}
        assert params["op"] == "unarchive.manifest" and params["args"] == {"manifest": path}
        assert kwargs["mutating"] and kwargs["request_id"]
        return dict(manifest=path, batchRequestId="batch", requestId=kwargs["request_id"], entries=[])

    monkeypatch.setattr(rpc.SshTransport, "call", call)
    assert cli.main(["--node", "lab", "unarchive", "--manifest", path]) == 0
    assert calls == ["ping", "v1.strict"] and not batch_cli.calls


async def test_invalid_batch_write_never_reaches_catalog(batch_cli):
    for op, params in (("cleanup", {"apply": True}), ("unarchive.manifest", {"manifest": "remote"})):
        features = rpc.organization_requirements(op, params)
        wire, args = rpc.strict_request(op, params, features)
        with pytest.raises(ConfigUsageError, match="requestId"):
            await rpc.dispatch_rpc_request(dict(protoVersion=1, op=wire, args=args))
    for params in ({"apply": 1}, {"apply": "false"}, {"harness": "pi"}):
        with pytest.raises(ConfigUsageError):
            await rpc.dispatch_rpc_request(dict(protoVersion=1, op="cleanup", args=params))
    assert not batch_cli.calls


@pytest.mark.parametrize("args,known", [
    (["cleanup", "--apply"], {"batchRequestId": "R"}),
    (["unarchive", "--manifest", "/remote/plan"], {"manifest": "/remote/plan"}),
])
def test_batch_disconnect_retains_known_identity(batch_cli, monkeypatch, capsys, args, known):
    async def call(self, op, params, **kwargs):
        if op == "ping":
            return {"capabilities": rpc.ping_capabilities()}
        raise rpc.DeliveryUnknownError("disconnected", node="lab", request_id="R")

    monkeypatch.setattr(rpc.SshTransport, "call", call)
    assert cli.main(["--node", "lab", *args, "--request-id", "R"]) == 7
    result = json.loads(capsys.readouterr().err)
    assert known.items() <= result.items() and result["requestId"] == "R"
    assert result["recoveryHint"] and not result["retryable"]


@pytest.mark.parametrize("client", [None, "unrecognized"])
async def test_manual_takeover_persisted_even_when_queued(server, client):
    tid = server.add(1)
    server.turns[tid] = [turn(client)]
    server.queue[tid] = [{"id": "pending"}]
    before = organization.read_codex_record(server.state, server.home, tid)
    preview = await cleanup.preview_cleanup(server.resolved)
    assert not preview["candidates"]
    assert organization.read_codex_record(server.state, server.home, tid) == before
    await server.apply()
    assert organization.read_codex_record(server.state, server.home, tid)["manualTakeover"] is True
    assert not server.writes


@pytest.mark.parametrize("reason", ["acknowledged", "confirmedArchived"])
@pytest.mark.parametrize("copy_proof", [False, True])
async def test_forged_skipped_archive_cannot_be_restored(server, reason, copy_proof):
    good, skipped = server.add(1), server.add(2)

    def change(method, tid):
        if method == "thread/archive" and tid == good:
            server.queue[skipped] = [{"id": "pending"}]

    server.hook = change
    path = Path((await server.apply())["manifest"])
    manifest = read_json(path)
    confirmed, forged = manifest["entries"]
    assert confirmed["state"] == "archived" and forged["state"] == "skipped"
    server.archived.add(skipped)  # Independently archived later by the user.
    assert "proof" not in forged
    forged.update(state="archived", reason=reason)
    if copy_proof:
        forged["proof"] = confirmed["proof"]
    path.write_text(json.dumps(manifest))
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert "thread/unarchive" not in server.calls


@pytest.mark.parametrize("phase", ["undo", "attempting", "unknown"])
async def test_new_turn_after_manual_rearchive_is_never_undone(server, phase):
    tid = server.add(1)

    def lose(method, thread):
        if method == "thread/archive":
            if phase == "attempting":
                raise InterruptedErrorForTest
            raise TransportError("lost")

    class InterruptedErrorForTest(Exception):
        pass

    if phase != "undo":
        server.hook = lose
    if phase == "attempting":
        with pytest.raises(InterruptedErrorForTest):
            await server.apply()
    else:
        await server.apply()
    server.hook = None
    server.archived.add(tid)
    server.turns[tid].insert(0, turn(None, tid="later"))
    path, = server.state.glob("organization/cleanup/*/*.json")
    result = await server.undo(path) if phase == "undo" else await server.apply()
    assert result["entries"][0]["state"] == "skipped"
    assert read_json(path)["entries"][0]["state"] == "skipped"
    assert status_code(await server.undo(path)) == 4
    assert tid in server.archived and "thread/unarchive" not in server.calls
    assert server.calls.count("thread/archive") == 1


@pytest.mark.parametrize("change", ["queued", "notification", "duringList", "otherThread"])
async def test_final_queue_fence(server, change):
    tid = server.add(1)
    server.notifications = asyncio.Queue()

    def race(method, thread):
        if method == "thread/read" and server.calls.count(method) == 3:
            if change == "queued":
                server.queue[tid] = [{"id": "just-added"}]
            elif change in ("notification", "otherThread"):
                target = tid if change == "notification" else uid(99)
                server.notifications.put_nowait(dict(method="thread/queue/changed", params=dict(threadId=target)))
        if method == "thread/queue/list" and change == "duringList" and server.calls.count("thread/read") >= 3:
            server.notifications.put_nowait(dict(method="thread/queue/changed", params=dict(threadId=tid)))

    server.hook = race
    entry, = (await server.apply())["entries"]
    if change == "otherThread":
        assert server.calls[-2:] == ["thread/queue/list", "thread/archive"]
        assert entry["state"] == "archived"
    else:
        assert entry["state"] == "skipped" and not server.writes
    if change != "queued":
        assert server.notifications.qsize() == 1


async def test_missing_confirmation_key_blocks_restore(server):
    server.add(1)
    path = Path((await server.apply())["manifest"])
    key = path.with_name("archive.key")
    if os.name != "nt":
        assert key.stat().st_mode & 0o777 == 0o600
    key.unlink()
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert not key.exists() and "thread/unarchive" not in server.calls


async def test_uncertain_attempt_proof_cannot_acknowledge_archive(server):
    tid = server.add(1)

    def lose(method, thread):
        if method == "thread/archive":
            raise TransportError("lost")

    server.hook = lose
    path = Path((await server.apply())["manifest"])
    server.archived.add(tid)
    data = read_json(path)
    data["entries"][0].update(state="archived", reason="acknowledged")
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigUsageError):
        await server.undo(path)
    assert "thread/unarchive" not in server.calls


async def test_unverifiable_turn_keeps_attempt_unknown(server):
    tid = server.add(1)

    def lose(method, thread):
        if method == "thread/archive":
            raise TransportError("lost")

    server.hook = lose
    await server.apply()
    server.archived.add(tid)
    server.turns[tid] = []
    replay = await server.apply()
    assert status_code(replay) == 7 and replay["entries"][0]["state"] == "unknown"
    assert status_code(await server.undo(replay["manifest"])) == 7
    assert server.calls.count("thread/archive") == 1 and "thread/unarchive" not in server.calls
