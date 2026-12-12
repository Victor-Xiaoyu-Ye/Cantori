"""Organization filters are applied at the source, before result limits."""
import argparse
from contextlib import asynccontextmanager
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from harness_mux import history_search as search
from harness_mux import observe, organization, snapshot, ui
from harness_mux.config import ConfigUsageError
from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.nodes import NodeRegistry, NodeSpec
from harness_mux.transport import RpcError


def sid(i):
    return str(UUID(int=i))


@pytest.fixture
def paths(tmp_path):
    return {k: str(tmp_path / k) for k in ("home", "stateDir", "busDir", "configFile")}


def mark(paths, i, origin="external", tags=("A", "B")):
    organization.create_codex_record(paths["stateDir"], paths["home"], sid(i), origin=origin,
                                     tags=tags, raw_title="SECRET raw title")


def thread(i, **fields):
    return dict(dict(id=sid(i), name="Topic", modelProvider="p", updatedAt=i), **fields)


class Catalog:
    server_user_agent = "codex_cli_rs/0.178.0"

    def __init__(self, rows, mode="supported"):
        self.rows = rows
        self.mode = mode
        self.calls = []
        self.loaded = {}
        self.initial = {}

    async def request(self, method, params):
        self.calls.append((method, params))
        if method == "thread/loaded/list":
            rows = list(self.loaded)
        elif method == "thread/read":
            assert params["includeTurns"] is False
            return {"thread": {**self.loaded, **self.initial}[params["threadId"]]}
        elif method == "thread/turns/list":
            return {"data": []}
        elif method == "thread/list":
            assert params["useStateDbOnly"] is True
            rows = self.rows
            batch = params.get("includedThreadIds")
            if batch:
                assert len(batch) <= 100
                if self.mode == "reject":
                    raise RpcError(method, {"code": -32602})
                if self.mode == "supported":
                    rows = [r for r in rows if r["id"] in batch]
        elif method == "thread/search":
            assert "includedThreadIds" not in params
            rows = [dict(thread=r, snippet="Topic") for r in self.rows]
        elif method == "thread/searchOccurrences":
            rows = [dict(snippet="Topic", snippetMatchRange=dict(start=0, end=5),
                         itemId="item", turnId="turn", turnCursor="here")]
        else:
            pytest.fail(method)
        start = int(params.get("cursor") or 0)
        end = start + params["limit"]
        return dict(data=rows[start:end], nextCursor=str(end) if end < len(rows) else None)

    @asynccontextmanager
    async def open(self, *args, **kwargs):
        yield [(SimpleNamespace(provider="p"), self)]


async def query(kind, catalog, paths, **kwargs):
    if kind == "snapshot":
        result = await snapshot.handle_rpc("snapshot.get", dict(paths, harness="codex", **kwargs))
        return result["sessions"]
    result = await search.handle_rpc(search.SEARCH, dict(paths, scope=kind, query="topic", **kwargs),
                                     connection=catalog, node_id="lab", initial_ids=catalog.initial,
                                     sessions_root=Path(paths["home"]) / "sessions")
    assert result["available"], result
    return result["items"]


@pytest.mark.parametrize("kind", ["snapshot", "title", "text"])
@pytest.mark.parametrize("mode", ["ignore", "reject"])
async def test_201st_match_and_id_fallback(kind, mode, paths, monkeypatch):
    mark(paths, 1, tags=["A"])
    mark(paths, 2, origin="hmux")
    mark(paths, 201)
    catalog = Catalog([thread(i, updatedAt=202 - i) for i in range(1, 202)], mode)
    monkeypatch.setattr(observe, "open_existing", catalog.open)
    rows = await query(kind, catalog, paths, limit=1, tags=["A", "B", "A"], origin="external")
    assert [row["sessionId"] for row in rows] == [sid(201)]
    calls = [args for op, args in catalog.calls if op in ("thread/list", "thread/search")]
    if kind != "text":
        assert calls.pop(0)["includedThreadIds"] == [sid(201)]
    assert [args["cursor"] for args in calls] == [None, "100", "200"]
    assert all("includedThreadIds" not in args for args in calls)


@pytest.mark.parametrize("kind", ["snapshot", "title", "text"])
async def test_unknown_is_native_complement(kind, paths, monkeypatch):
    for i in range(1, 201):
        mark(paths, i, origin="hmux" if i % 2 else "external")
    catalog = Catalog([thread(i) for i in range(1, 202)])
    monkeypatch.setattr(observe, "open_existing", catalog.open)
    rows = await query(kind, catalog, paths, limit=1, origin="unknown")
    assert [row["sessionId"] for row in rows] == [sid(201)]
    assert all("includedThreadIds" not in args for _, args in catalog.calls)
    assert not await query(kind, catalog, paths, tags=["A"], origin="unknown")


@pytest.mark.parametrize("kind", ["snapshot", "title"])
async def test_positive_batches_sort_and_supplement(kind, paths, monkeypatch):
    for i in range(1, 204):
        mark(paths, i)
    catalog = Catalog([thread(i) for i in range(1, 202)])
    catalog.loaded = {sid(999): thread(999), sid(202): thread(202), sid(201): thread(201, name="changed")}
    catalog.initial = {sid(203): thread(203, path=str(Path(paths["home"]) / "sessions" / "empty"))}
    initial = Path(paths["stateDir"]) / "initial"
    initial.mkdir()
    for i in range(203, 210):
        (initial / f"{i}.json").write_text(json.dumps(dict(threadId=sid(i))))
    monkeypatch.setattr(observe, "open_existing", catalog.open)
    rows = await query(kind, catalog, paths, limit=4, tags=["B"])
    expected = [203, 202, 201, 200] if kind == "snapshot" else [203, 202, 200, 199]
    assert [r["sessionId"] for r in rows] == list(map(sid, expected))
    assert [len(a["includedThreadIds"]) for op, a in catalog.calls if op == "thread/list"] == [100, 100, 3]
    assert {a["threadId"] for op, a in catalog.calls if op == "thread/read"} == {sid(i) for i in (201, 202, 203)}
    if kind == "snapshot":
        assert "SECRET" not in json.dumps(rows)
        assert all(r["rawNameKey"] == ui.key("SECRET raw title") and r["origin"] == "external"
                   and r["tags"] == ["A", "B"] for r in rows)


async def test_no_unfiltered_index_scan_and_name_matching(paths, monkeypatch):
    mark(paths, 1)
    catalog = Catalog([thread(1)])
    monkeypatch.setattr(observe, "open_existing", catalog.open)
    monkeypatch.setattr(organization, "scan_codex_index", lambda *a, **kw: pytest.fail("unfiltered scan"))
    for kind in ("snapshot", "title", "text"):
        row, = await query(kind, catalog, paths)
        if kind == "snapshot":
            assert ui._select({"a": row}, None, "SECRET raw title") == "a"
            assert ui._select({"a": dict(row, rawNameKey=row["nameKey"])}, None, "Topic") == "a"


@pytest.mark.parametrize("kind", ["title", "text"])
async def test_cursor_replays_displaced_results_and_binds_org(kind, paths):
    for i in range(1, 4):
        mark(paths, i)
    catalog = Catalog([thread(3), thread(2), thread(1)])
    args = dict(paths, query="topic", scope=kind, tags=["A"], origin="external", limit=1)
    local = dict(connection=catalog, node_id="lab")
    for i in (3, 2, 1):
        result = await search.handle_rpc(search.SEARCH, args, **local)
        assert [r["sessionId"] for r in result["items"]] == [sid(i)]
        args["cursor"] = result["nextCursor"]
        if i > 1:
            assert args["cursor"]
            for patch in (dict(tags=["B"]), dict(origin="hmux")):
                with pytest.raises(ConfigUsageError, match="cursor"):
                    await search.handle_rpc(search.SEARCH, dict(args, **patch), **local)
    assert not args["cursor"]


async def test_occurrences_check_membership_before_native_read(paths):
    mark(paths, 1)
    catalog = Catalog([])
    args = dict(paths, query="topic", threadId=sid(1))
    for filters in ({"origin": "unknown"}, {"origin": "hmux"}, {"tags": ["A", "b"]}):
        result = await search.handle_rpc(search.OCCURRENCES, dict(args, **filters), connection=catalog)
        assert not result["items"] and not catalog.calls
    result = await search.handle_rpc(search.OCCURRENCES, dict(args, tags=["A"]), connection=catalog)
    assert result["items"][0]["snippet"] == "Topic"
    assert [op for op, _ in catalog.calls] == ["thread/searchOccurrences"]


async def test_overlay_filters_before_public_projection_and_events(paths, monkeypatch):
    store = SessionOverlayStore(paths["stateDir"])
    for i in range(1, 202):
        folder = store.harness_dir("pi") / sid(i)
        folder.mkdir(parents=True)
        org = dict(origin="external", tags=["A", "B"] if i == 201 else ["A"],
                   rawTitle="SECRET raw", sender="SECRET sender")
        row = dict(harness="pi", sessionId=sid(i), title="Topic", updatedAt=300-i, organization=org)
        (folder / "session.json").write_text(json.dumps(row))
    original = SessionOverlayStore.public_session

    def project(row):
        assert row["sessionId"] == sid(201)
        return original(row)

    def events(harness, session, **kwargs):
        assert session == sid(201)
        return [dict(kind="user_message", text="Topic", seq=1)], 1, None, [], None, None, None

    monkeypatch.setattr(SessionOverlayStore, "public_session", staticmethod(project))
    monkeypatch.setattr(store, "read_events_incremental", events)
    args = dict(paths, harness="pi", tags=["A", "B"], origin="external", limit=1)
    result = await snapshot.handle_rpc("snapshot.get", args)
    row, = result["sessions"]
    assert row["rawNameKey"] == ui.key("SECRET raw") and "SECRET" not in json.dumps(result)
    for scope in ("title", "text"):
        result = await search.handle_rpc(search.SEARCH, dict(args, scope=scope, query="topic"),
                                         store=store, node_id="lab")
        assert [r["sessionId"] for r in result["items"]] == [sid(201)]


@pytest.mark.parametrize("fields", [dict(tags="x"), dict(tags=[1]), dict(tags=["bad!"]), dict(origin="all")])
def test_invalid_filters(fields):
    with pytest.raises(ConfigUsageError):
        snapshot.validate("snapshot.get", fields)
    with pytest.raises(ConfigUsageError):
        search._options(search.SEARCH, dict(query="q", **fields))
    with pytest.raises(ConfigUsageError):
        search._options(search.OCCURRENCES, dict(query="q", threadId=sid(1), **fields))


@pytest.mark.parametrize("cap", [None, 1, True])
async def test_filtered_remote_strict_or_unsupported(monkeypatch, cap):
    registry = NodeRegistry(local_node_id="here", local_bus=None, shared_bus=False, nodes={"lab": NodeSpec("lab")})
    calls = []

    async def exchange(spec, envelope):
        calls.append(envelope)
        if envelope["op"] == "ping":
            return dict(node="lab", capabilities=dict(readOnlySnapshotV1=True, historySearchV1=True,
                                                       sessionOrgFiltersV1=cap))
        assert envelope["op"] == "v1.strict" and envelope["args"]["requires"] == ["sessionOrgFiltersV1"]
        args = envelope["args"]["args"]
        assert args["tags"] == ["A", "B"] and args["origin"] == "external"
        return dict(reportedNode="lab", items=[], available=True, coverage={}, nextCursor=None,
                    warnings=[], partial=False)

    monkeypatch.setattr(observe, "_exchange", exchange)
    parser = argparse.ArgumentParser()
    search.add_parser(parser.add_subparsers())
    options = parser.parse_args(["search", "q", "--tag", "A", "--tag", "B", "--tag", "A", "--origin", "external"])
    result = await search.run(options, registry=registry, node_arg="lab")
    request = observe.remote(registry.get("lab"), "snapshot.get", dict(tags=["A", "B"], origin="external"))
    if cap is True:
        await request
        assert [c["args"]["op"] for c in calls if c["op"] != "ping"] == ["history.search", "snapshot.get"]
        assert not result["partial"]
    else:
        with pytest.raises(observe.Unsupported):
            await request
        assert [c["op"] for c in calls] == ["ping", "ping"]
        assert not result["items"] and result["partial"] and result["warnings"]["lab"] == ["unsupported"]


@pytest.mark.parametrize("argv,op", [
    (["snapshot"], "snapshot.get"), (["ui"], "snapshot.get"),
    (["search", "topic"], "history.search"),
    (["search", "topic", "--occurrences", sid(1)], "history.occurrences"),
])
def test_filtered_cli_through_remote_receiver(paths, monkeypatch, capsys, argv, op):
    from harness_mux import cli, rpc

    mark(paths, 1)
    catalog = Catalog([thread(1), thread(2)])
    monkeypatch.setattr(observe, "open_existing", catalog.open)
    monkeypatch.setenv("HMUX_NODE_ID", "there")
    spec = NodeSpec("lab", codex_home=paths["home"], state_dir=paths["stateDir"],
                    bus_dir=paths["busDir"], config_file=paths["configFile"])
    registry = NodeRegistry(local_node_id="here", local_bus=None, shared_bus=False, nodes={"lab": spec})
    monkeypatch.setattr(NodeRegistry, "load", lambda **kw: registry)
    caps = rpc.ping_capabilities()
    calls = []

    async def exchange(spec, envelope):
        calls.append(envelope)
        if envelope["op"] == "ping":
            return dict(node="there", capabilities=caps)
        return await rpc.dispatch_rpc_request(envelope)

    monkeypatch.setattr(observe, "_exchange", exchange)
    base = ["--node", "lab", *argv, "--harness", "codex"]
    filters = ["--tag", "A", "--tag", "B", "--origin", "external"]
    assert cli.main(base + filters) == 0
    output = capsys.readouterr().out
    if argv[0] != "ui":
        assert sid(1) in output and sid(2) not in output
    ping, request = calls
    assert ping["op"] == "ping" and request["op"] == "v1.strict"
    payload = request["args"]
    assert payload["op"] == op and payload["requires"] == ["sessionOrgFiltersV1"]
    assert payload["args"]["tags"] == ["A", "B"] and payload["args"]["origin"] == "external"
    calls.clear()
    del caps["sessionOrgFiltersV1"]
    assert cli.main(base + filters) == (4 if argv[0] == "search" else 2)
    assert [c["op"] for c in calls] == ["ping"]
    calls.clear()
    assert cli.main(base) == 0
    assert [c["op"] for c in calls] == ["ping", op]
    assert not {"origin", "tags"}.intersection(calls[-1]["args"])


@pytest.mark.parametrize("limit", [1, 100])
async def test_filtered_snapshot_cursor_never_skips_unreturned_matches(paths, monkeypatch, limit):
    catalog = Catalog([thread(i, updatedAt=102 - i) for i in range(1, 102)])
    monkeypatch.setattr(observe, "open_existing", catalog.open)
    args = dict(paths, harness="codex", origin="unknown", limit=limit)
    result = await snapshot.handle_rpc("snapshot.get", args)
    assert [row["sessionId"] for row in result["sessions"]] == [sid(i) for i in range(1, limit + 1)]
    assert result["nextCursor"] == (None if limit == 1 else "100")
    assert result["truncated"] is True and "truncated" in result["warnings"]
    assert snapshot._project(result, {"origin": "unknown"})["truncated"] is True
    if result["nextCursor"]:
        last = await snapshot.handle_rpc("snapshot.get", dict(args, cursor=result["nextCursor"]))
        assert [row["sessionId"] for row in last["sessions"]] == [sid(101)]
