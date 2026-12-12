"""Private session organization, lookup, and detached driver routing."""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

from harness_mux.attribution import Attribution
from harness_mux.config import ConfigUsageError
from harness_mux.drivers import DriverRegistry, SessionOverlayStore, UnsupportedCapabilityError, resolve_driver_route
from harness_mux.drivers import detached


def test_public_session_isolates_private_fields_and_adapter_arguments():
    org = {"origin": "external", "tags": ["A"], "rawTitle": "PRIVATE", "clientIds": ["PRIVATE"], "lastSentAt": 8}
    record = {"organization": org, "acpAgent": "custom", "acpCommand": ["adapter", "--key=PRIVATE"],
              "acpEnv": {"KEY": "PRIVATE"}, "acpCredentials": "PRIVATE", "rawTitle": "PRIVATE",
              "clientIds": ["PRIVATE"], "lastSentAt": 8}
    public = SessionOverlayStore.public_session(record)
    assert public == {"origin": "external", "tags": ["A"], "acpAgent": "custom", "acpCommand": ["adapter"]}
    public["tags"].append("B")
    assert record["organization"]["tags"] == ["A"] and len(record["acpCommand"]) == 2
    builtin = SessionOverlayStore.public_session({**record, "acpAgent": "cursor", "acpCommand": ["cursor-agent", "acp"]})
    assert builtin["acpCommand"] == ["cursor-agent", "acp"] and "PRIVATE" not in json.dumps(builtin)
    assert SessionOverlayStore.public_session({}) == {"origin": "unknown", "tags": []}


async def test_filter_before_projection_and_limit(tmp_path, monkeypatch):
    registry = DriverRegistry(tmp_path)
    store = registry.store
    for i, (origin, tags) in enumerate([("external", ["A", "b", "c"]), ("external", ["a", "b"]),
                                        ("external", ["A"]), ("hmux", ["A", "b"])]):
        store.create_session("pi", session_id=str(i), extra={
            "organization": {"origin": origin, "tags": tags}, "updatedAt": i,
        })
    store.create_session("pi", session_id="old")
    assert [r["sessionId"] for r in store.list_sessions(origin="unknown")] == ["old"]
    project = Mock(wraps=store.public_session)
    monkeypatch.setattr(store, "public_session", project)
    filters = dict(tags=["b", "A"], origin="external", limit=1)
    assert [r["sessionId"] for r in store.list_sessions("pi", **filters)] == ["0"]
    assert project.call_count == 1
    monkeypatch.setattr(registry.get("codex"), "probe", lambda: {"installed": False})
    for harness in ("pi", "all"):
        result = await registry.list_all_sessions(harness=harness, **filters)
        assert [r["sessionId"] for r in result["sessions"]] == ["0"]
        assert "organization" not in result["sessions"][0]


@pytest.mark.parametrize("tags", [[""], ["bad tag"], ["中文"], ["a" * 33], ["a\n"], [None], "x"])
async def test_invalid_tags_before_reservation(tmp_path, tags):
    reg = DriverRegistry(tmp_path)
    with pytest.raises(ConfigUsageError, match="tags"):
        await reg.get("pi").create(tags=tags, request_id="create")
    assert not reg.store.receipt_path("create").exists()
    with pytest.raises(ConfigUsageError, match="tags"):
        await reg.list_all_sessions(tags=tags)


def test_exact_title_and_raw_title_share_one_candidate_set(tmp_path):
    store = SessionOverlayStore(tmp_path)
    org = {"origin": "external", "tags": ["a"], "rawTitle": "task", "clientIds": ["r"], "lastSentAt": 1}
    store.create_session("pi", session_id="one", title="[sender] task", extra={"organization": org})
    for name in ("[sender] task", "task"):
        assert store.find_session(name=name)["sessionId"] == "one"
    store.create_session("pi", session_id="two", title="task")
    with pytest.raises(ConfigUsageError, match="Multiple"):
        store.find_session(name="task")
    renamed = store.rename_session("pi", "one", "new")
    assert renamed["organization"] == {**org, "rawTitle": "new"}
    assert store.find_session(name="new")["sessionId"] == "one"
    assert store.find_session(name="task")["sessionId"] == "two"
    assert "organization" not in store.rename_session("pi", "two", "legacy")


@pytest.mark.parametrize("harness", ["claude", "pi", "agy", "dsh", "acp"])
async def test_rename_is_overlay_only_and_idempotent(tmp_path, harness, monkeypatch):
    registry = DriverRegistry(tmp_path)
    driver = registry.get(harness)
    assert resolve_driver_route("rename", harness) == ("driver.rename", False, harness)
    assert resolve_driver_route("rename", "codex") == ("rename", True, "codex")
    assert driver.capabilities.supports_rename
    assert driver.capabilities.supports_fork == (harness in ("claude", "pi"))
    monkeypatch.setattr(driver, "require_binary", lambda: pytest.fail("native launch"))
    registry.store.create_session(harness, session_id="session-full", title="original")
    for invalid in ("last", "session", "original"):
        with pytest.raises(ConfigUsageError):
            await driver.rename(invalid, "new", request_id="r")
    first = await registry.rename(harness, "session-full", "new", request_id="r")
    await driver.rename("session-full", "newer")
    assert await driver.rename("session-full", "new", request_id="r") == {**first, "idempotent": True}
    assert (await driver.status("session-full"))["title"] == "newer"
    with pytest.raises(ConfigUsageError, match="different payload"):
        await driver.rename("session-full", "conflict", request_id="r")
    if harness in ("agy", "dsh", "acp"):
        with pytest.raises(UnsupportedCapabilityError):
            await driver.fork("session-full")


@pytest.mark.parametrize("harness", ["claude", "pi", "agy", "dsh"])
async def test_deferred_title_and_fork_isolation(tmp_path, harness, monkeypatch):
    reg = DriverRegistry(tmp_path)
    driver = reg.get(harness)
    monkeypatch.setattr(driver, "require_binary", lambda: "binary")
    spawn = Mock(return_value={"accepted": True})
    monkeypatch.setattr(detached, "spawn_detached_turn", spawn)
    title = '[Alice] 中文 "x" & y'
    options = dict(request_id="c", raw_title="raw", tags=["One", "two", "One"],
                   attribution=Attribution("Alice", None, None, "none"))
    created = await driver.create(title=title, **options)
    sid = created["sessionId"]
    assert (await driver.create(title="[changed] raw", **options))["idempotent"]
    with pytest.raises(ConfigUsageError, match="different payload"):
        await driver.create(title=title, **{**options, "tags": ["changed"]})
    spawn.assert_not_called()
    session = reg.store.read_session(harness, sid)
    assert session["organization"] == {"origin": "external", "tags": ["One", "two"], "rawTitle": "raw",
                                       "clientIds": [], "lastSentAt": None}
    await driver.send(sid, "hi", actor="Bob")
    args = spawn.call_args.kwargs["cli_args"]
    if harness in ("agy", "dsh"):
        assert args == driver.build_cli_args(session={}, is_first_turn=True)
        assert spawn.call_args.kwargs["cwd"] == session["cwd"]
        return
    assert "-p" in args and "--resume" not in args and "--session" not in args
    assert args.count("--name") == 1 and args[args.index("--name") + 1] == title
    assert "--name" not in driver.build_cli_args(session={}, is_first_turn=True)
    reg.store.update_session(harness, sid, {"nativeSessionId": "native", "turnCount": 1})
    await driver.send(sid, "again")
    assert "--name" not in spawn.call_args.kwargs["cli_args"]
    fork = await driver.fork(sid)
    child = reg.store.read_session(harness, fork["sessionId"])
    assert child["title"] == title + " (fork)"
    assert child["organization"]["rawTitle"] is None
    assert child["organization"]["tags"] == [] and child["organization"]["origin"] == "hmux"
    assert "--name" not in spawn.call_args.kwargs["cli_args"]
    await driver.fork(sid, title="new branch")
    args = spawn.call_args.kwargs["cli_args"]
    if harness == "claude":
        assert "--resume" in args and "--fork-session" in args and "--name" not in args
    else:
        assert "--fork" in args and args[args.index("--name") + 1] == "new branch"


@pytest.mark.parametrize("harness", ["claude", "acp"])
async def test_legacy_external_send_rejected_before_liveness(tmp_path, monkeypatch, harness):
    from harness_mux.drivers import acp

    registry = DriverRegistry(tmp_path)
    store = registry.store
    store.create_session(harness, session_id="s")
    store.begin_receipt("old", harness=harness, op="send", fingerprint_payload={}, session_id="s")
    before = store.receipt_path("old").read_bytes()
    monkeypatch.setattr(acp if harness == "acp" else detached, "reconcile_session_liveness",
                        lambda *args: pytest.fail("unexpected liveness reconciliation"))
    with pytest.raises(ConfigUsageError, match="legacy"):
        await registry.get(harness).send("s", "body", request_id="old",
                                        attribution=Attribution("Alice", None, None, "none"))
    assert store.receipt_path("old").read_bytes() == before
