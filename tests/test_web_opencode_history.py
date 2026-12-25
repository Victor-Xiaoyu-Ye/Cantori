"""OpenCode discovery and continuation use only isolated, synthetic local stores."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.web import opencode_history as oc


SID = "ses_4f2a1cb1B1JIQTHtH8Q6fsBGva"


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data #1"))
    monkeypatch.delenv("OPENCODE_DB", raising=False)
    folder = tmp_path / "data #1" / "opencode"
    folder.mkdir(parents=True)
    return folder


def session(db, cwd, table="session_v2"):
    db.execute(f"CREATE TABLE {table}(id TEXT PRIMARY KEY, title TEXT, directory TEXT, time_updated INTEGER, "
               "parent_id TEXT, time_archived INTEGER, time_busy INTEGER, time_idle INTEGER)")
    db.executemany(f"INSERT INTO {table} VALUES (?,?,?,?,?,?,?,?)", [
        (SID, "Review token=hidden", str(cwd), 3500, None, None, 1000, 2000),
        (SID + "child", "hidden", str(cwd), 3600, SID, None, None, None),
        (SID + "archived", "hidden", str(cwd), 3800, None, 3700, None, None),
        ("../escape", "hidden", str(cwd), 3900, None, None, None, None),
    ])
    db.commit()


@pytest.mark.parametrize("split", [False, True])
def test_current_projection_and_inline_assistant_content(profile, tmp_path, split):
    path = profile / "opencode.db"
    with closing(sqlite3.connect(path)) as db:
        session(db, tmp_path)
        # Some migrated databases still have their old session tables.
        session(db, tmp_path / "old", "session")
        db.execute("CREATE TABLE session_message(id TEXT, session_id TEXT, type TEXT, seq INTEGER, "
                   "time_created INTEGER, data TEXT)")
        content = [dict(type="reasoning", text="hidden"), dict(type="text", text="答复 password=hidden")]
        for index, (kind, data) in enumerate([
            ("user", dict(text="你好", files=[{"data": "hidden"}])),
            ("synthetic", dict(text="hidden")),
            ("assistant", dict(content=[] if split else content, time={"completed": 3000})),
        ]):
            db.execute("INSERT INTO session_message VALUES(?,?,?,?,?,?)",
                       (f"msg_{index}", SID, kind, index, 1000 + index, json.dumps(data)))
        if split:
            db.execute("CREATE TABLE session_part(message_id TEXT, session_id TEXT, ordinal INTEGER, type TEXT, data TEXT)")
            for i, item in enumerate(content):
                db.execute("INSERT INTO session_part VALUES('msg_2',?,?,?,?)",
                           (SID, i, item["type"], json.dumps(item)))
            db.execute("INSERT INTO session_part VALUES('msg_2','ses_other',3,'text',?)",
                       (json.dumps(dict(type="text", text="hidden")),))
        db.commit()
    before = path.read_bytes()
    assert oc.roots(None) == [path, profile / "storage"]
    assert oc.scan(None) == [dict(source="opencode", nativeId=SID, title="Review [redacted]",
                                  cwd=str(tmp_path), updated=3500)]
    result = oc.preview(SID, None)
    assert result["messages"] == [{"role": "user", "text": "你好", "time": 1000},
                                   {"role": "assistant", "text": "答复 [redacted]", "time": 1002}]
    assert "hidden" not in str(result)
    assert path.read_bytes() == before and list(profile.iterdir()) == [path]


def test_v1_database_orders_text_and_uses_only_explicit_profile(profile, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENCODE_DB", "custom.db")
    custom = profile / "custom.db"
    assert oc.roots(None) == [custom]
    assert not oc.scan(None) and not custom.exists()
    with closing(sqlite3.connect(custom)) as db:
        session(db, tmp_path, "session")
        db.execute("CREATE TABLE message(id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
        db.execute("CREATE TABLE part(id TEXT, message_id TEXT, session_id TEXT, data TEXT)")
        db.execute("INSERT INTO message VALUES('msg_0',?,1000,?)", (SID, json.dumps(dict(role="user"))))
        for i, part in reversed(list(enumerate([
            dict(type="text", text="first"), dict(type="text", text="hidden", synthetic=True),
            dict(type="tool", text="hidden"), dict(type="text", ignored=True, text="hidden"),
            dict(type="text", text="second"),
        ]))):
            db.execute("INSERT INTO part VALUES(?,'msg_0',?,?)", (f"prt_{i}", SID, json.dumps(part)))
        db.commit()
    assert oc.preview(SID, None)["messages"] == [{"role": "user", "text": "first\nsecond", "time": 1000}]
    monkeypatch.setenv("OPENCODE_DB", ":memory:")
    assert not oc.scan(None) and not oc.validate_resume(SID, str(tmp_path))


def test_busy_and_deleted_sessions_fail_closed_even_for_existing_bindings(profile, tmp_path):
    workspace = SimpleNamespace(args=None, directory=tmp_path / "state" / "web")
    path = profile / "opencode.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        session(db, tmp_path)
        record, = oc.scan(None)  # Includes changes that are still in the live WAL.
        target = oc.adopt(workspace, dict(record, cwd="untrusted"))
        assert target == oc.adopt(workspace, record)
        store = SessionOverlayStore(workspace.directory.parent)
        row, = store.list_sessions("opencode")
        assert row["sessionId"] == target["session"] and row["turnCount"] == 0
        assert row["nativeStorageRoot"] == str(path.resolve()) and row["nativeSessionId"] == SID
        assert oc.validate_resume(SID, str(tmp_path))
        assert not oc.validate_resume(SID, str(profile))
        db.execute("UPDATE session_v2 SET time_busy=4500 WHERE id=?", (SID,))
        db.commit()
        assert not oc.validate_resume(SID, str(tmp_path))
        with pytest.raises(RuntimeError, match="busy"):
            oc.adopt(workspace, record)
        db.execute("DELETE FROM session_v2 WHERE id=?", (SID,))
        db.commit()
        assert not oc.validate_resume(SID, str(tmp_path))
        with pytest.raises(ValueError):
            oc.adopt(workspace, record)
    assert not oc.scan(None)
    assert list(profile.iterdir()) == [path]  # No new WAL or SHM files on a closed database.


def test_legacy_store_is_preview_only_and_no_fallback_after_migration(profile, tmp_path):
    storage = profile / "storage"

    def write(name, **data):
        path = storage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    write(f"session/global/{SID}.json", id=SID, title="Earlier", time={"updated": 3000}, directory=str(tmp_path))
    write(f"message/{SID}/msg_1.json", id="msg_1", sessionID=SID, role="assistant", time={"created": 2000})
    for i, (owner, kind, text) in enumerate([
        (SID, "text", "answer"), (SID, "tool", "hidden"), ("ses_other", "text", "hidden"),
    ]):
        write(f"part/msg_1/prt_{i}.json", sessionID=owner, messageID="msg_1", type=kind, text=text)
    record, = oc.scan(None)
    assert record["resumeAvailable"] is False and record["reason"] == "legacy"
    assert oc.preview(SID, None)["messages"] == [{"role": "assistant", "text": "answer", "time": 2000}]
    assert not oc.validate_resume(SID, str(tmp_path))
    with pytest.raises(ValueError, match="legacy"):
        oc.adopt(SimpleNamespace(args=None), record)
    with closing(sqlite3.connect(profile / "opencode.db")) as db:
        session(db, tmp_path)
        db.execute("DELETE FROM session_v2")
        db.commit()
    assert oc.scan(None) == []


def test_rejects_untrusted_ids_and_linked_or_unavailable_stores(profile, tmp_path):
    for key in ("last", SID[:8], "", None, "../opencode.db", "ses_../bad", "ses_\0"):
        with pytest.raises(ValueError):
            oc.preview(key, None)
    external = tmp_path / "outside.db"
    with closing(sqlite3.connect(external)) as db:
        session(db, tmp_path / "missing")
    try:
        (profile / "opencode.db").symlink_to(external)
    except OSError:
        pytest.skip("links not available")
    assert not oc.scan(None) and not oc.validate_resume(SID, str(tmp_path))


def test_same_session_id_in_separate_databases_keeps_independent_bindings(profile, tmp_path, monkeypatch):
    workspace = SimpleNamespace(args=None, directory=tmp_path / "state" / "web")
    targets = []
    for name in ("first.db", "second.db"):
        monkeypatch.setenv("OPENCODE_DB", name)
        with closing(sqlite3.connect(profile / name)) as db:
            session(db, tmp_path)
        targets.append(oc.adopt(workspace, {"nativeId": SID}))
    assert targets[0]["session"] != targets[1]["session"]
    monkeypatch.setenv("OPENCODE_DB", "first.db")
    assert oc.adopt(workspace, {"nativeId": SID}) == targets[0]
