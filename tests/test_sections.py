import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from harness_mux import sections
from harness_mux.config import ConfigUsageError
from harness_mux.runtime import RuntimeFailure
from harness_mux.transport import TransportError


SID = "01984de2-8f74-7c91-a3b2-5c5e937cf319"
OTHER = "01984de2-8f74-7c91-a3b2-5c5e937cf320"
PIN = sections.PINNED_SECTION_ID
CUSTOM = {"id": SID, "name": "Agent Tasks"}
ROW = dict(id="t", ephemeral=False, section=None, modelProvider="p")


async def test_pages_and_loop():
    conn = SimpleNamespace(request=AsyncMock(side_effect=[
        dict(data=[dict(id=PIN, name="Pinned")], nextCursor="2"), dict(data=[CUSTOM]),
        dict(data=[], nextCursor="2"), dict(data=[], nextCursor="2")]))
    assert await sections.list_sections(conn) == [dict(id=PIN, name="Pinned", pinned=True),
                                                  dict(CUSTOM, pinned=False)]
    assert [c.args for c in conn.request.await_args_list] == [
        ("threadSection/list", {"cursor": cursor, "limit": 100}) for cursor in [None, "2"]]
    with pytest.raises(RuntimeFailure, match="cursor"):
        await sections.list_sections(conn)


async def test_create_locked_recheck(tmp_path):
    data, calls = [], []

    async def request(method, params):
        calls.append(method)
        if method == "threadSection/list":
            return {"data": data.copy()}
        assert method == "threadSection/create" and params == {"name": CUSTOM["name"]}
        await asyncio.sleep(0)
        data.append(CUSTOM)
        return {"section": CUSTOM}

    conn = SimpleNamespace(request=request)
    results = await asyncio.gather(*(sections.resolve_or_create_section(
        conn, " Agent Tasks ", allow_create=True, lock_dir=tmp_path) for _ in range(2)))
    assert results == [dict(CUSTOM, pinned=False)] * 2
    assert calls.count("threadSection/create") == 1 and calls.count("threadSection/list") >= 3
    assert (await sections.resolve_or_create_section(conn, "id:" + SID))["id"] == SID


@pytest.mark.parametrize("target,rows", [
    ("Agent Tasks", [CUSTOM, dict(CUSTOM, id=OTHER)]), ("id:" + OTHER, [CUSTOM]),
    ("id:invalid", []), ("Pinned", []), ("id:" + PIN, []),
    ("id:" + SID, [dict(CUSTOM, name="Pinned")]), ("Agent Tasks", [dict(CUSTOM, id=PIN)]),
])
async def test_conflicts_and_pinned_never_create(tmp_path, target, rows):
    conn = SimpleNamespace(request=AsyncMock(return_value={"data": rows}))
    with pytest.raises((RuntimeFailure, ConfigUsageError)):
        await sections.resolve_or_create_section(conn, target, allow_create=True, lock_dir=tmp_path)
    assert all(c.args[0] == "threadSection/list" for c in conn.request.await_args_list)


@pytest.mark.parametrize("created", [None, {}, dict(CUSTOM, id=PIN), dict(CUSTOM, name="Wrong")])
async def test_verify_created_section(tmp_path, created):
    conn = SimpleNamespace(request=AsyncMock(side_effect=[dict(data=[]), dict(data=[]), dict(section=created)]))
    with pytest.raises(RuntimeFailure):
        await sections.resolve_or_create_section(conn, "Agent Tasks", allow_create=True, lock_dir=tmp_path)


@pytest.mark.parametrize("changes", [dict(section={"id": PIN}), dict(section=CUSTOM), dict(section={}),
                                     dict(ephemeral=True), dict(ephemeral=0), dict(modelProvider="other"),
                                     dict(id="wrong"), None])
async def test_move_only_verified_unassigned_threads(changes):
    row = dict(ROW, **(changes or {}))
    if changes is None:
        del row["section"]
    conn = SimpleNamespace(request=AsyncMock(return_value={"thread": row}))
    with pytest.raises(RuntimeFailure):
        await sections.move_thread_to_section(conn, "t", SID, expected_provider="p")
    assert conn.request.await_count == 1
    for target in (PIN, None, ""):
        with pytest.raises(ConfigUsageError):
            await sections.move_thread_to_section(conn, "t", target)
    assert conn.request.await_count == 1


@pytest.mark.parametrize("reply,section", [({}, CUSTOM), ({}, None), ({"ok": True}, CUSTOM)])
async def test_move_and_verify(reply, section):
    conn = SimpleNamespace(request=AsyncMock(side_effect=[
        dict(thread=ROW), reply, dict(thread=dict(ROW, section=section))]))
    move = sections.move_thread_to_section(conn, "t", SID, expected_provider="p")
    params = dict(threadId="t", sectionId=SID)
    if reply or not section:
        with pytest.raises(RuntimeFailure):
            await move
    else:
        assert await move == params
        read = ("thread/read", dict(threadId="t", includeTurns=False))
        assert [c.args for c in conn.request.await_args_list] == [read, ("thread/section/move", params), read]


async def test_lost_move_reply_is_warning_only_on_create(tmp_path):
    conn = SimpleNamespace(request=AsyncMock(side_effect=[dict(data=[CUSTOM]), dict(thread=ROW),
                                                          TransportError("lost")]))
    result = await sections.organize_created_thread(conn, "t", "Agent Tasks", provider="p", lock_dir=tmp_path)
    assert result == {"sectionMoveWarning": {"stage": "move", "code": "TransportError", "retryable": False}}
    assert conn.request.await_count == 3
