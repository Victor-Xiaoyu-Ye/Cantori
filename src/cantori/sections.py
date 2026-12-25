"""Codex app-server section operations. Never detach or replace an existing section."""
from __future__ import annotations

from pathlib import Path

from .config import ConfigUsageError
from .organization import is_thread_id
from .runtime import RuntimeFailure
from .state import key, locked
from .transport import RpcError, TransportError


PINNED_SECTION_ID = "01984de2-8f74-7c91-a3b2-5c5e937cf318"


class SectionError(RuntimeFailure):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _section(row):
    if (not isinstance(row, dict) or not is_thread_id(row.get("id"))
            or not isinstance(row.get("name"), str) or not row["name"].strip()):
        raise SectionError("invalidSection", "Invalid Codex section identity")
    return dict(id=row["id"], name=row["name"].strip(), pinned=row["id"] == PINNED_SECTION_ID)


async def list_sections(conn):
    rows, seen, cursor = [], set(), None
    while True:
        page = await conn.request("threadSection/list", {"cursor": cursor, "limit": 100})
        if not isinstance(page, dict) or not isinstance(page.get("data"), list):
            raise SectionError("invalidPage", "Invalid threadSection/list response")
        rows.extend(_section(row) for row in page["data"])
        cursor = page.get("nextCursor")
        if cursor is None:
            return rows
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise SectionError("invalidCursor", "Invalid or repeated threadSection/list cursor")
        seen.add(cursor)


def _custom(section):
    if section["pinned"] or section["name"].casefold() == "pinned":
        raise SectionError("pinned", "Pinned cannot be a destination")
    return section


def validate_target(target, *, name_only=False):
    if not isinstance(target, str) or not target.strip() or not target.isprintable():
        raise ConfigUsageError("Expected a section name or id:<UUID>")
    target = target.strip()
    by_id = target.startswith("id:")
    value = target[3:].lower() if by_id else target
    if name_only and by_id:
        raise ConfigUsageError("Section creation requires a name")
    if by_id and not is_thread_id(value):
        raise ConfigUsageError("Expected id:<UUID>")
    if value.casefold() in ("pinned", PINNED_SECTION_ID):
        raise ConfigUsageError("Pinned cannot be a destination")
    return target


async def resolve_or_create_section(conn, target, *, allow_create=False, lock_dir=None):
    target = validate_target(target)
    by_id = target.startswith("id:")
    value = target[3:].lower() if by_id else target

    async def lookup():
        matches = [row for row in await list_sections(conn) if row["id" if by_id else "name"] == value]
        if len(matches) > 1:
            raise SectionError("ambiguousSection", f"Ambiguous section {target!r}. Specify id:<UUID>.")
        if matches:
            return _custom(matches[0])
        if by_id or not allow_create:
            raise SectionError("missingSection", f"Section {target!r} does not exist")

    existing = await lookup()
    if existing:
        return existing
    if lock_dir is None:
        raise ConfigUsageError("Section creation requires the runtime lock directory")
    async with locked(Path(lock_dir) / "thread-section-create.lock", timeout=5):
        existing = await lookup()
        if existing:
            return existing
        response = await conn.request("threadSection/create", {"name": value})
        created = _custom(_section(response.get("section") if isinstance(response, dict) else None))
        if created["name"] != value:
            raise SectionError("wrongSection", "threadSection/create returned a different section name")
        return created


def section_lock_dir(runtime):
    return getattr(runtime, "run", None) or runtime.state / "locks"


async def move_thread_to_section(conn, thread_id, section_id, *, lock_dir, expected_provider=None):
    if not is_thread_id(section_id) or section_id == PINNED_SECTION_ID:
        raise ConfigUsageError("Expected a custom section UUID. Pinned is not allowed.")

    async def read():
        response = await conn.request("thread/read", {"threadId": thread_id, "includeTurns": False})
        row = response.get("thread") if isinstance(response, dict) else None
        if not isinstance(row, dict) or row.get("id") != thread_id or row.get("ephemeral") is not False:
            raise SectionError("notPersistent", "Cannot verify persistent Codex thread identity")
        if expected_provider is not None and row.get("modelProvider") != expected_provider:
            raise SectionError("providerMismatch", "Codex thread provider mismatch")
        return row

    async with locked(Path(lock_dir) / f"thread-section-{key(thread_id)}.lock", timeout=5):
        before = await read()
        if "section" not in before or before["section"] is not None:
            raise SectionError("alreadyAssigned", "Cannot move a Pinned, assigned or unverified thread")
        params = {"threadId": thread_id, "sectionId": section_id}
        if await conn.request("thread/section/move", params) != {}:
            raise SectionError("invalidMoveReply", "Unexpected thread/section/move response. Check the thread.")
        section = (await read()).get("section")
        if not isinstance(section, dict) or section.get("id") != section_id:
            raise SectionError("moveUnconfirmed", "Cannot confirm the new Codex thread section")
        return params


async def organize_created_thread(conn, thread_id, target, *, provider, lock_dir):
    stage = "resolve"
    try:
        section = await resolve_or_create_section(conn, target, allow_create=True, lock_dir=lock_dir)
        stage = "move"
        await move_thread_to_section(conn, thread_id, section["id"], lock_dir=lock_dir, expected_provider=provider)
        return {"sectionId": section["id"]}
    except (ConfigUsageError, RuntimeFailure, RpcError, TransportError, OSError) as error:
        return {"sectionMoveWarning": {"stage": stage, "code": getattr(error, "code", type(error).__name__),
                                       "retryable": False}}


async def list_existing(resolved, app_socket):
    from . import observe

    async with observe.open_existing(resolved, app_socket=app_socket) as connections:
        if not connections:
            raise RuntimeFailure("No reachable Codex endpoint for section list")
        return {"sections": await list_sections(connections[0][1])}


async def mutate_section(tasks, op, params, request_id):
    async def operation():
        if op == "section.create":
            endpoint = await tasks.runtime.endpoint()
            async with endpoint.rpc() as conn:
                section = await resolve_or_create_section(
                    conn, params["name"], allow_create=True, lock_dir=section_lock_dir(tasks.runtime))
                return {"section": section}
        thread = params["thread"]
        row = await tasks.resolve(thread=thread)
        if row["id"] != thread:
            raise ConfigUsageError("Cannot confirm exact Codex thread ID")
        async with tasks.connection(row) as (_, conn):
            section = await resolve_or_create_section(conn, params["section"])
            return await move_thread_to_section(
                conn, thread, section["id"], lock_dir=section_lock_dir(tasks.runtime),
                expected_provider=row["modelProvider"])

    return await tasks.mutate(request_id, {"op": op, **params}, operation)
