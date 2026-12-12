"""Reversible Codex cleanup. The batch manifest is independent of send receipts."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat

from . import codex_queue, observe, organization, sections
from .codex_queue import nonempty
from .config import ConfigUsageError, resolve_state_dir
from .organization import is_thread_id
from .runtime import RuntimeFailure
from .state import atomic_json, locked, read_json
from .tasks import SOURCE_KINDS, TERMINAL, _pages
from .transport import RpcError, TransportError


_READ_ERRORS = (RpcError, RuntimeFailure, TransportError, OSError)
_IDENTITY = ("threadId", "provider", "sectionId", "turnId")


def _stationary(row, *, archived=False):
    status = row.get("status")
    return (isinstance(status, dict) and not status.get("activeFlags") and not row.get("activeFlags")
            and (status.get("type") == "idle" or (archived and status.get("type") == "notLoaded")))


def _in_domain(row, resolved, *, archived):
    if row.get("archived", archived) is not archived:
        return False
    path = row.get("path")
    if path is None:
        return True
    root = Path(resolved["codexHome"]) / ("archived_sessions" if archived else "sessions")
    return isinstance(path, str) and ".." not in Path(path).parts and Path(path).is_relative_to(root)


async def _metadata(conn, tid):
    reply = await conn.request("thread/read", {"threadId": tid, "includeTurns": False})
    row = reply.get("thread") if isinstance(reply, dict) else None
    if not isinstance(row, dict) or row.get("id") != tid:
        raise RuntimeFailure("Cannot verify exact thread identity")
    return row


class _Catalog:
    """Shared native catalog, with loaded ownership and child edges across providers."""

    def __init__(self, pairs):
        self.pairs = pairs
        self.live = {}
        self.archived = {}
        self.owners = {}
        self.children = defaultdict(set)
        self.unknown = set()

    def _edge(self, row):
        tid, parent = row["id"], row.get("parentThreadId")
        if is_thread_id(parent):
            self.children[parent].add(tid)
        elif parent is not None or "parentThreadId" not in row:
            self.unknown.add(tid)

    async def collect(self, warnings):
        for archived, domain in ((False, self.live), (True, self.archived)):
            params = dict(archived=archived, modelProviders=[], sourceKinds=SOURCE_KINDS,
                          sortKey="updated_at", useStateDbOnly=True)
            async for rows, _ in _pages(self.pairs[0][1], "thread/list", params):
                for row in rows:
                    tid = row["id"]
                    if tid in domain or tid in self.live:
                        self.unknown.add(tid)
                    domain[tid] = row
                    self._edge(row)
        for ep, conn in self.pairs:
            async for ids, _ in _pages(conn, "thread/loaded/list", {}):
                for tid in ids:
                    if tid in self.owners:
                        self.unknown.add(tid)
                    self.owners[tid] = (ep, conn)
                    if tid in self.live and "parentThreadId" in self.live[tid]:
                        continue
                    # Loaded-only children may not have a rollout yet. A failed
                    # lookup taints that branch, never an unrelated root.
                    try:
                        row = await _metadata(conn, tid)
                    except _READ_ERRORS:
                        self.unknown.add(tid)
                        warnings.append(f"loadedThreadUnavailable:{tid}")
                        continue
                    self._edge(row)
                    if tid in self.archived:
                        self.archived[tid] = row
                    else:
                        self.live[tid] = row
        return self

    def connection(self, tid, provider):
        if tid in self.owners:
            ep, conn = self.owners[tid]
            return conn if ep.provider == provider else None
        return next((conn for ep, conn in self.pairs if ep.provider == provider), None)

    def tree_reason(self, root, spawned):
        seen = {root}
        pending = list(self.children[root] | spawned)
        uncertain = root in self.unknown
        while pending:
            tid = pending.pop()
            if tid in seen:
                uncertain = True
                continue
            seen.add(tid)
            if tid in self.live:
                return "activeChildTree"
            row = self.archived.get(tid)
            if row is None or tid in self.unknown:
                uncertain = True
            elif not _stationary(row, archived=True):
                status = row.get("status")
                if isinstance(status, dict) and (status.get("type") == "active" or status.get("activeFlags")):
                    return "activeChildTree"
                uncertain = True
            pending.extend(self.children[tid])
        return "treeCoverageUnknown" if uncertain else None


def _source_reason(record, tags):
    if not record or record["origin"] != "external":
        return "notExternal"
    if record["manualTakeover"]:
        return "manualTakeover"
    if not organization.matches_org_filter(record, tags=tags):
        return "tagMismatch"


def _target(resolved):
    return resolved.get("organization", {}).get("codexSection", "Agent Tasks")


def _live_reason(resolved, row, provider):
    if row.get("modelProvider") != provider:
        return "providerMismatch"
    if row.get("ephemeral") is not False:
        return "notPersistent"
    if not _in_domain(row, resolved, archived=False):
        return "notLive"
    if "section" not in row:
        return "sectionUnknown"
    section = row["section"]
    if section is not None:
        if not isinstance(section, dict) or not is_thread_id(section.get("id")):
            return "sectionUnknown"
        if section["id"] == sections.PINNED_SECTION_ID:
            return "pinned"
        if not _target(resolved):
            return "otherSection"


async def _check(resolved, catalog, tid, record, warnings, *, apply):
    row = catalog.live.get(tid)
    if not row or tid in catalog.archived:
        return None, "notLive"
    provider = row.get("modelProvider")
    conn = catalog.connection(tid, provider)
    if not nonempty(provider) or conn is None:
        return None, "providerMismatch"
    current = await _metadata(conn, tid)
    reason = _live_reason(resolved, current, provider)
    if reason:
        return None, reason
    sid = (current["section"] or {}).get("id")
    if sid:
        try:
            target = await sections.resolve_or_create_section(conn, _target(resolved), allow_create=False)
        except (sections.SectionError, ConfigUsageError) as error:
            reason = getattr(error, "code", "invalidSection")
            warnings.append(reason)
            return None, reason
        if target["id"] != sid:
            return None, "otherSection"
    if not _stationary(current):
        return None, "notIdle"

    latest = None
    clients = set(record["clientIds"])
    spawned = set()
    params = dict(threadId=tid, itemsView="full", sortDirection="desc")
    async for turns, _ in _pages(conn, "thread/turns/list", params):
        for turn in turns:
            if (turn.get("threadId", tid) != tid or not nonempty(turn.get("status"))
                    or turn["status"] not in TERMINAL):
                return None, "activeTurn"
            if latest is None:
                if turn["status"] != "completed":
                    return None, "notCompleted"
                latest = turn["id"]
            if turn.get("itemsView", "full") != "full" or not isinstance(turn.get("items"), list):
                return None, "historyUnknown"
            for item in turn["items"]:
                if (not isinstance(item, dict) or not nonempty(item.get("type"))
                        or item.get("threadId", tid) != tid):
                    return None, "historyUnknown"
                if item["type"] == "userMessage":
                    client = item.get("clientId")
                    if not nonempty(client) or client not in clients:
                        if apply:
                            organization._update(resolved["effectiveStateDir"], resolved["codexHome"], tid,
                                                 lambda old: dict(old, manualTakeover=True))
                        return None, "manualTakeover"
                elif item["type"] == "collabAgentToolCall" and item.get("tool") == "spawnAgent":
                    receivers = item.get("receiverThreadIds")
                    if not isinstance(receivers, list) or not all(map(is_thread_id, receivers)):
                        catalog.unknown.add(tid)
                    else:
                        spawned.update(receivers)
    if latest is None:
        return None, "emptyThread"
    reason = catalog.tree_reason(tid, spawned)
    if reason:
        return None, reason
    return dict(threadId=tid, provider=provider, sectionId=sid, turnId=latest, tags=record["tags"],
                title=current.get("name") or record["rawTitle"] or "", updatedAt=current.get("updatedAt")), None


async def _queue_empty(conn, tid):
    page, = await codex_queue.pages(conn, tid, limit=1)
    # These connections belong to this scan. Also reject changes received before pagination began.
    return not page["data"] and page["nextCursor"] is None and not codex_queue._change_count(conn, tid)


async def _scan(resolved, pairs, tags, warnings, *, apply):
    records = organization.scan_codex_index(resolved["effectiveStateDir"], resolved["codexHome"], warnings=warnings)
    catalog = await _Catalog(pairs).collect(warnings)
    candidates, skipped = [], Counter()
    for tid, record in sorted(records.items()):
        reason = _source_reason(record, tags)
        if not reason:
            try:
                candidate, reason = await _check(resolved, catalog, tid, record, warnings, apply=apply)
                if not reason and not await _queue_empty(catalog.connection(tid, candidate["provider"]), tid):
                    reason = "queued"
            except _READ_ERRORS as error:
                warnings.append(f"{tid}:{type(error).__name__}")
                reason = "verificationFailed"
        if reason:
            skipped[reason] += 1
        else:
            candidates.append(candidate)
    return dict(candidates=candidates, skippedByReason=dict(skipped), warnings=warnings,
                partial=bool(warnings or skipped["treeCoverageUnknown"]))


async def preview_cleanup(resolved, *, tags=None, app_socket=None):
    """Only discover existing endpoints. Even an empty index cannot mask an unavailable probe."""
    tags = organization.normalize_tags(tags)
    warnings = []
    try:
        async with observe.open_existing(resolved, app_socket=app_socket, warnings=warnings) as pairs:
            if pairs:
                return dict(dryRun=True, **await _scan(resolved, pairs, tags, warnings, apply=False))
    except (*_READ_ERRORS, observe.Unsupported) as error:
        warnings.append(type(error).__name__)
    return dict(dryRun=True, status="unsupported", partial=True, warnings=warnings or ["noEndpoint"],
                candidates=[], skippedByReason={})


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _root(resolved):
    root = organization._safe(Path(resolved["effectiveStateDir"]).absolute())
    for part in ("organization", "cleanup", organization.codex_home_key(resolved["codexHome"])):
        root = organization._safe(root / part)
    return root


def _filename(batch):
    if not nonempty(batch) or not batch.isprintable():
        raise ConfigUsageError("Expected a non-empty batch request ID")
    return hashlib.sha256(batch.encode()).hexdigest() + ".json"


def _path(root, manifest):
    path = Path(manifest).absolute()
    if (".." in path.parts or path.parent != root or not re.fullmatch(r"[a-f0-9]{64}\.json", path.name)
            or organization._safe(path).resolve().parent != root.resolve()):
        raise ConfigUsageError("Expected a cleanup manifest in this Codex home's cleanup directory")
    return path


def _request_ids(manifest):
    # Bind every ID to the entire ordered, immutable plan. Progress updates
    # never change the request IDs, even when a batch is resumed after GC.
    identities = [[entry[k] for k in _IDENTITY] for entry in manifest["entries"]]
    plan = _digest(dict(manifest, entries=identities))
    return [_digest([plan, entry[0]]) for entry in identities]


def _plan(root, node, batch, digest, candidates):
    entries = [{k: row[k] for k in _IDENTITY} for row in candidates]
    manifest = dict(v=1, node=node, homeKey=root.name, batchRequestId=batch, filterDigest=digest, entries=entries)
    for entry, request_id in zip(entries, _request_ids(manifest)):
        entry.update(archiveRequestId=request_id, state="planned")
    return manifest


def _proof_key(root, *, create=False):
    path = organization._safe(root / "archive.key")
    if create and not path.exists():
        atomic_json(path, secrets.token_hex(32))
    invalid = ConfigUsageError("Missing or invalid cleanup confirmation key")
    try:
        info = path.stat()
        owner_ok = True if os.name == "nt" else (info.st_uid == os.getuid() and (info.st_mode & 0o077) == 0)
        key = read_json(path) if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and owner_ok else None
    except (OSError, ValueError) as error:
        raise invalid from error
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        raise invalid
    return bytes.fromhex(key)


def _proof(key, entry):
    # archiveRequestId binds the batch, home, node and every thread/turn in the plan.
    # An attempt can be reconciled, but cannot serve as an archive acknowledgement.
    data = json.dumps([entry["archiveRequestId"], entry["state"], entry.get("reason")]).encode()
    return hmac.digest(key, data, "sha256").hex()


def _transition(entry, key, state, reason=None):
    entry["state"] = state
    if reason is not None:
        entry["reason"] = reason
    if state in ("skipped", "failed"):
        entry.pop("proof", None)
    else:
        entry["proof"] = _proof(key, entry)


def _load(path, node, key):
    invalid = ConfigUsageError("Invalid or altered cleanup manifest")
    try:
        info = organization._safe(path).stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise invalid
        manifest = read_json(path)
        if (not isinstance(manifest, dict)
                or manifest.keys() != {"v", "node", "homeKey", "batchRequestId", "filterDigest", "entries"}
                or type(manifest["v"]) is not int or manifest["v"] != 1 or manifest["node"] != node
                or manifest["homeKey"] != path.parent.name or _filename(manifest["batchRequestId"]) != path.name
                or not re.fullmatch(r"[a-f0-9]{64}", manifest["filterDigest"])
                or not isinstance(manifest["entries"], list)):
            raise invalid
        seen = set()
        for entry, request_id in zip(manifest["entries"], _request_ids(manifest)):
            tid = entry["threadId"]
            sid = entry["sectionId"]
            if (entry.keys() - {"reason", "proof"} != {*_IDENTITY, "archiveRequestId", "state"}
                    or not is_thread_id(tid) or tid in seen or not nonempty(entry["provider"])
                    or (sid is not None and (not is_thread_id(sid) or sid == sections.PINNED_SECTION_ID))
                    or not nonempty(entry["turnId"]) or entry["archiveRequestId"] != request_id
                    or entry["state"] not in ("planned", "attempting", "archived", "skipped", "failed",
                                              "unknown", "restoring", "restored")
                    or ("reason" in entry and not nonempty(entry["reason"]))):
                raise invalid
            confirmed = entry["state"] in ("archived", "restoring", "restored")
            if confirmed != (entry.get("reason") in ("acknowledged", "confirmedArchived")):
                raise invalid
            if confirmed or entry["state"] in ("attempting", "unknown"):
                proof = entry.get("proof")
                if not isinstance(proof, str) or not hmac.compare_digest(proof, _proof(key, entry)):
                    raise invalid
            elif "proof" in entry:
                raise invalid
            seen.add(tid)
    except ConfigUsageError:
        raise
    except (KeyError, TypeError, OSError, ValueError, RecursionError) as error:
        raise invalid from error
    return manifest


def _report(path, manifest, *, request_id=None, unknown=None, **fields):
    batch = manifest["batchRequestId"]
    result = dict(manifest=str(path), batchRequestId=batch, requestId=request_id or batch,
                  node=manifest["node"], entries=manifest["entries"], **fields)
    if unknown is None:
        unknown = next((e for e in manifest["entries"] if e["state"] in ("attempting", "unknown", "restoring")), None)
    if unknown:
        result.update(status="delivery_unknown", threadId=unknown["threadId"], retryable=False,
                      recoveryHint="Check the thread in both catalogs and reconcile this manifest before retrying.")
    else:
        status = batch_status(result)
        if status == "incomplete":
            result["partial"] = True
        elif status == "failed":
            result["status"] = status
    return result


def _confirmed(resolved, catalog, entry):
    tid = entry["threadId"]
    row = catalog.archived.get(tid)
    return (row is not None and tid not in catalog.live and tid not in catalog.unknown
            and row.get("modelProvider") == entry["provider"] and row.get("ephemeral") is False
            and _stationary(row, archived=True) and _in_domain(row, resolved, archived=True))


async def _same_turn(conn, entry):
    tid = entry["threadId"]
    page = await conn.request("thread/turns/list", {
        "threadId": tid, "itemsView": "full", "sortDirection": "desc", "cursor": None, "limit": 1,
    })
    head = page.get("data") if isinstance(page, dict) else None
    if (not isinstance(head, list) or len(head) != 1 or not isinstance(head[0], dict)
            or head[0].get("threadId", tid) != tid or not nonempty(head[0].get("id"))):
        raise RuntimeFailure("Cannot verify latest Codex turn")
    return head[0]["id"] == entry["turnId"] and head[0].get("status") == "completed"


async def _recheck(resolved, catalog, entry, tags, warnings):
    tid = entry["threadId"]
    record = organization.read_codex_record(resolved["effectiveStateDir"], resolved["codexHome"], tid,
                                             warnings=warnings)
    reason = _source_reason(record, tags)
    if reason:
        return reason
    current, reason = await _check(resolved, catalog, tid, record, warnings, apply=True)
    if reason:
        return reason
    if any(current[k] != entry[k] for k in _IDENTITY):
        return "changed"
    # Paging a long history can race a new turn or a move in the App.
    conn = catalog.connection(tid, entry["provider"])
    if not await _same_turn(conn, entry):
        return "changed"
    row = await _metadata(conn, tid)
    reason = _live_reason(resolved, row, entry["provider"])
    if reason:
        return reason
    if not _stationary(row) or (row["section"] or {}).get("id") != entry["sectionId"]:
        return "changed"


async def apply_cleanup(resolved, *, batch_request_id, tags=None, app_socket=None):
    """Persist intent before sending, and never re-send an uncertain archive."""
    batch = batch_request_id
    tags = organization.normalize_tags(tags)
    root, node = _root(resolved), resolved["effectiveNodeId"]
    path = _path(root, root / _filename(batch))
    digest = _digest(dict(tags=sorted(tags), codexSection=_target(resolved)))
    warnings = []
    async with locked(organization._safe(root / "cleanup.lock")):
        existing = path.exists()
        key = _proof_key(root, create=not existing)
        manifest = _load(path, node, key) if existing else None
        summary = dict(dryRun=False, warnings=warnings, reusedBatch=manifest is not None)
        if manifest:
            if manifest["filterDigest"] != digest:
                raise ConfigUsageError("Batch request ID conflicts with existing cleanup filters")
            if not any(e["state"] in ("planned", "attempting", "unknown") for e in manifest["entries"]):
                return _report(path, manifest, **summary)

        async with observe.open_existing(resolved, app_socket=app_socket, warnings=warnings) as pairs:
            if not pairs and manifest:
                for entry in manifest["entries"]:
                    if entry["state"] in ("attempting", "unknown"):
                        _transition(entry, key, "unknown")
                        atomic_json(path, manifest)
                        return _report(path, manifest, unknown=entry, **summary)
            if not pairs:
                raise RuntimeFailure("No reachable Codex endpoint for cleanup")
            if manifest is None:
                scan = await _scan(resolved, pairs, tags, warnings, apply=True)
                summary.update(skippedByReason=scan["skippedByReason"], partial=scan["partial"])
                manifest = _plan(root, node, batch, digest, scan["candidates"])
                atomic_json(path, manifest)
            for entry in manifest["entries"]:
                state = entry["state"]
                if state not in ("planned", "attempting", "unknown"):
                    continue
                tid = entry["threadId"]
                try:
                    catalog = await _Catalog(pairs).collect(warnings)
                    if state != "planned":
                        conn = catalog.connection(tid, entry["provider"])
                        if conn is None or not _confirmed(resolved, catalog, entry):
                            _transition(entry, key, "unknown")
                        elif not await _same_turn(conn, entry):
                            _transition(entry, key, "skipped", "turnChanged")
                        else:
                            _transition(entry, key, "archived", "confirmedArchived")
                    else:
                        reason = await _recheck(resolved, catalog, entry, tags, warnings)
                        if reason:
                            _transition(entry, key, "skipped", reason)
                except (RpcError, RuntimeFailure):
                    if state == "planned":
                        _transition(entry, key, "skipped", "verificationFailed")
                    else:
                        _transition(entry, key, "unknown")
                except (TransportError, OSError):
                    if state != "planned":
                        _transition(entry, key, "unknown")
                        atomic_json(path, manifest)
                    return _report(path, manifest, unknown=entry, **summary)

                if entry["state"] == "planned":
                    conn = catalog.connection(tid, entry["provider"])
                    try:
                        if not await _queue_empty(conn, tid):
                            _transition(entry, key, "skipped", "queued")
                    except _READ_ERRORS:
                        _transition(entry, key, "skipped", "verificationFailed")
                    if entry["state"] == "planned":
                        _transition(entry, key, "attempting")
                        atomic_json(path, manifest)
                if state == "planned" and entry["state"] == "attempting":
                    try:
                        if await conn.request("thread/archive", {"threadId": tid}) != {}:
                            raise TransportError("Malformed archive acknowledgement")
                        _transition(entry, key, "archived", "acknowledged")
                    except RpcError:
                        _transition(entry, key, "failed", "archiveRejected")
                    except (TransportError, OSError):
                        _transition(entry, key, "unknown")
                try:
                    atomic_json(path, manifest)
                except OSError:
                    # The durable attempting record is enough to reconcile on replay.
                    return _report(path, manifest, unknown=entry, **summary)
                if entry["state"] == "unknown":
                    return _report(path, manifest, unknown=entry, **summary)
            return _report(path, manifest, **summary)


async def unarchive_from_manifest(resolved, manifest_path, *, app_socket=None, request_id=None):
    """Restore only confirmed entries. Never move a thread between sections."""
    root, node = _root(resolved), resolved["effectiveNodeId"]
    path = _path(root, manifest_path)
    async with locked(organization._safe(root / "cleanup.lock")):
        key = _proof_key(root)
        manifest = _load(path, node, key)
        entries = manifest["entries"]
        pending = [e for e in entries if e["state"] in ("archived", "restoring")]
        if not pending:
            result = _report(path, manifest, request_id=request_id)
            if result.get("status") == "delivery_unknown" or any(
                    e["state"] == "restored" or e.get("reason") == "turnChanged" for e in entries):
                return result
            raise ConfigUsageError("No confirmed archived entries in cleanup manifest")
        warnings, rejected = [], []
        async with observe.open_existing(resolved, app_socket=app_socket, warnings=warnings) as pairs:
            if not pairs:
                raise RuntimeFailure("No reachable Codex endpoint for unarchive")
            # Once undo starts, replay must not start any remaining archives.
            for entry in entries:
                if entry["state"] == "planned":
                    _transition(entry, key, "skipped", "undoRequested")
            for entry in pending:
                tid, provider = entry["threadId"], entry["provider"]
                catalog = await _Catalog(pairs).collect(warnings)
                if tid in catalog.live and tid not in catalog.archived:
                    if catalog.live[tid].get("modelProvider") != provider:
                        raise ConfigUsageError("Restored thread provider mismatch")
                    _transition(entry, key, "restored")
                    atomic_json(path, manifest)
                    continue
                conn = catalog.connection(tid, provider)
                if conn is None or not _confirmed(resolved, catalog, entry):
                    raise ConfigUsageError("Cannot confirm archived thread identity and status")
                row = await _metadata(conn, tid)
                if (row.get("modelProvider") != provider or row.get("ephemeral") is not False
                        or not _stationary(row, archived=True) or not _in_domain(row, resolved, archived=True)):
                    raise ConfigUsageError("Archived thread changed during verification")
                if not await _same_turn(conn, entry):
                    _transition(entry, key, "skipped", "turnChanged")
                    atomic_json(path, manifest)
                    continue
                if entry["state"] == "restoring":
                    return _report(path, manifest, request_id=request_id, unknown=entry)
                _transition(entry, key, "restoring")
                atomic_json(path, manifest)
                try:
                    response = await conn.request("thread/unarchive", {"threadId": tid})
                    restored = response.get("thread") if isinstance(response, dict) else None
                    if (not isinstance(restored, dict) or restored.get("id") != tid
                            or restored.get("modelProvider") != provider):
                        raise TransportError("Malformed unarchive acknowledgement")
                    _transition(entry, key, "restored")
                    atomic_json(path, manifest)
                except RpcError:
                    _transition(entry, key, "archived")
                    atomic_json(path, manifest)
                    rejected.append(tid)
                except (TransportError, OSError):
                    return _report(path, manifest, request_id=request_id, unknown=entry)
        return _report(path, manifest, request_id=request_id, warnings=warnings, unarchiveRejected=rejected)


async def handle_rpc(op, args, *, request_id):
    resolved = resolve_state_dir(home=args.get("home"), state_dir=args.get("stateDir"),
                                 bus_dir=args.get("busDir"), config_path=args.get("configFile"), inspect_config=True)
    socket = args.get("appSocket")
    if op == "unarchive.manifest":
        return await unarchive_from_manifest(resolved, args["manifest"], request_id=request_id, app_socket=socket)
    if args.get("apply"):
        return await apply_cleanup(resolved, batch_request_id=request_id, tags=args.get("tags"), app_socket=socket)
    return await preview_cleanup(resolved, tags=args.get("tags"), app_socket=socket)


def batch_status(result):
    states = {entry["state"] for entry in result.get("entries", [])}
    status = result.get("status")
    if status in ("unknown", "delivery_unknown") or states & {"unknown", "delivery_unknown", "attempting", "restoring"}:
        return "delivery_unknown"
    rejected = result.get("unarchiveRejected")
    if (result.get("partial") or status in ("partial", "incomplete") or states & {"skipped", "planned"}
            or ("failed" in states and len(states) > 1) or (rejected and "restored" in states)):
        return "incomplete"
    if status == "failed" or "failed" in states or rejected:
        return "failed"
    return "completed"


def format_text(result):
    if result["dryRun"]:
        rows = result["candidates"]
        lines = [f"Cleanup preview ({len(rows)} candidates)"]
        lines.extend(f"{r['threadId']}  {r['provider']}  {r['title']}" for r in rows)
    else:
        lines = [f"Batch {result['batchRequestId']}", f"Manifest {result['manifest']}"]
        lines.extend(f"{e['threadId']}  {e['state']}  {e.get('reason', '')}".rstrip() for e in result["entries"])
    lines.extend(f"Skipped {reason}  {count}" for reason, count in result.get("skippedByReason", {}).items())
    lines.extend(f"Warning  {warning}" for warning in result.get("warnings", []))
    return "\n".join("".join(c if c.isprintable() else " " for c in line) for line in lines)
