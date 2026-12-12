"""Organization metadata. Only a confirmed Codex creation can establish origin."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat
import time
import unicodedata

from .attribution import validate_template
from .config import ConfigUsageError
from .state import FileLock, atomic_json, read_json


VALID_ORIGINS = ("external", "hmux", "unknown")
_THREAD_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_FIELDS = {"origin", "tags", "rawTitle", "clientIds", "manualTakeover", "lastSentAt"}


def normalize_tags(tags):
    if tags is None:
        return []
    if not isinstance(tags, (list, tuple)):
        raise ConfigUsageError("Expected a list of tags")
    for tag in tags:
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,32}", tag):
            raise ConfigUsageError("All tags must match [A-Za-z0-9._-]{1,32}")
    return list(dict.fromkeys(tags))


def _check_text(value):
    if value is not None and (not isinstance(value, str) or any(
            unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in value)):
        raise ConfigUsageError("Expected a printable single line")


def render_native_title(raw_title, prefix_template, *, sender=None, first_tag=None):
    _check_text(raw_title)
    if prefix_template is None:
        return raw_title
    validate_template(prefix_template, title=True)
    if not raw_title or not prefix_template:
        return raw_title
    _check_text(sender)
    _check_text(first_tag)
    values = {"{sender}": sender, "{tag}": first_tag}
    for placeholder, value in values.items():
        if not value:
            token = re.escape(placeholder)
            sep = r"(?: *[·:|/.,_—–-]+ *| +)"
            prefix_template = re.sub(f"{sep}{token}|{token}{sep}|{token}", "", prefix_template)
    # One pass: braces inside a sender are data, never another substitution.
    prefix = re.sub(r"\{(?:sender|tag)\}", lambda m: values[m[0]], prefix_template)
    prefix = re.sub(r"\[ *\]|\( *\)|【 *】|（ *）", "", prefix)
    return raw_title if not prefix.strip() or raw_title.startswith(prefix) else prefix + raw_title


def driver_creation_options(harness, *, external, sender, title, tags, section, settings, fork):
    """Preserve raw title intent when applying the execution node's display prefix."""
    if harness == "codex":
        # CodexDriver infers origin from attribution without adding it to the request digest.
        return dict(title=title, tags=tags, section=section, organization_config=settings)
    native = title
    if external and not fork and settings["enabled"]:
        native = render_native_title(title, settings["nativeTitlePrefix"], sender=sender,
                                     first_tag=tags[0] if tags else None)
    return dict(title=native, raw_title=title, tags=tags, origin="external" if external else "hmux")


def codex_home_key(codex_home):
    real = os.path.normcase(str(Path(codex_home).expanduser().resolve()))
    return hashlib.sha256(real.encode("utf-8")).hexdigest()


def is_thread_id(value):
    return isinstance(value, str) and _THREAD_ID.fullmatch(value) is not None


def _safe(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ConfigUsageError(f"Unsafe organization index link: {path}")
    return path


def _directory(state_dir, codex_home, *, create=False):
    path = _safe(Path(state_dir))
    for part in ("organization", "codex", codex_home_key(codex_home)):
        path = _safe(path / part)
        if create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _load(path):
    _safe(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError("Expected a regular index file")
    record = read_json(path)
    if (not isinstance(record, dict) or record.keys() != _FIELDS
            or record["origin"] not in ("external", "hmux")
            or normalize_tags(record["tags"]) != record["tags"]
            or not isinstance(record["clientIds"], list)
            or not all(isinstance(v, str) and v for v in record["clientIds"])
            or type(record["manualTakeover"]) is not bool
            or (record["lastSentAt"] is not None and type(record["lastSentAt"]) is not int)):
        raise ValueError("Invalid Codex organization record")
    _check_text(record["rawTitle"])
    return record


def _read(path, warnings):
    try:
        return _load(path)
    except (ValueError, OSError, RecursionError) as error:
        if warnings is not None:
            warnings.append(f"Cannot read {path.name}: {error}")
        return None


def read_codex_record(state_dir, codex_home, thread_id, *, warnings=None):
    if not is_thread_id(thread_id):
        return None
    try:
        root = _directory(state_dir, codex_home)
    except (ValueError, OSError) as error:
        if warnings is not None:
            warnings.append(str(error))
        return None
    return _read(root / (thread_id + ".json"), warnings)


def scan_codex_index(state_dir, codex_home, *, warnings=None):
    records = {}
    try:
        for path in _directory(state_dir, codex_home).glob("*.json"):
            if is_thread_id(path.stem):
                record = _read(path, warnings)
                if record is not None:
                    records[path.stem] = record
    except (ValueError, OSError) as error:
        if warnings is not None:
            warnings.append(str(error))
    return records


def matches_org_filter(record, *, tags=None, origin=None):
    if origin is not None and origin not in VALID_ORIGINS:
        raise ConfigUsageError("Expected origin external, hmux or unknown")
    tags = normalize_tags(tags)
    record = record or {}
    return ((origin is None or record.get("origin", "unknown") == origin)
            and all(tag in record.get("tags", ()) for tag in tags))


def candidate_codex_ids(state_dir, codex_home, *, tags=None, origin=None, warnings=None):
    """Return positive candidates, or None when the native catalog is needed."""
    if matches_org_filter(None, tags=tags, origin=origin):
        return None
    return {tid for tid, record in scan_codex_index(state_dir, codex_home, warnings=warnings).items()
            if matches_org_filter(record, tags=tags, origin=origin)}


def _update(state_dir, codex_home, thread_id, change, *, create=False):
    if not is_thread_id(thread_id):
        raise ConfigUsageError("Expected a complete Codex thread UUID")
    root = _directory(state_dir, codex_home, create=create)
    path = _safe(root / (thread_id + ".json"))
    if not create and not path.exists():
        return
    lock = _safe(path.with_suffix(".lock"))
    lock.touch(mode=0o600, exist_ok=True)
    with FileLock(lock, timeout=3):
        current = _load(path)
        if create and current is not None:
            raise ConfigUsageError("Codex thread already has an organization record")
        if create or current is not None:
            atomic_json(path, change(current))


def create_codex_record(state_dir, codex_home, thread_id, *, origin, tags=None, raw_title=None):
    if origin not in ("external", "hmux"):
        raise ConfigUsageError("Expected creation origin external or hmux")
    _check_text(raw_title)
    record = dict(origin=origin, tags=normalize_tags(tags), rawTitle=raw_title,
                  clientIds=[], manualTakeover=False, lastSentAt=None)
    _update(state_dir, codex_home, thread_id, lambda _: record, create=True)


def append_codex_client_id(state_dir, codex_home, thread_id, client_id):
    if not isinstance(client_id, str) or not client_id:
        raise ConfigUsageError("Expected a non-empty client ID")

    def append(record):
        if client_id not in record["clientIds"]:
            record["clientIds"].append(client_id)
            record["lastSentAt"] = int(time.time())
        return record

    _update(state_dir, codex_home, thread_id, append)


def rename_codex_record(state_dir, codex_home, thread_id, title):
    _check_text(title)
    _update(state_dir, codex_home, thread_id, lambda record: dict(record, rawTitle=title))
