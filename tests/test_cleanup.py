import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from harness_mux import cleanup, observe, organization, sections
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
    s.add(9, status={"type": "notLoaded"})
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
        if data["entries"][0]["state"] == "planned":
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
    with pytest.raises(ConfigUsageError):
        await s.undo(path)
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
