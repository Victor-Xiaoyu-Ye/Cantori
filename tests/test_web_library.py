"""First-run preferences and room links, isolated from installed agents and real profiles."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import pytest

from harness_mux import cli
from harness_mux.web import antigravity, history
from harness_mux.web.actions import Workspace


ID = "01943fdc-4273-7895-8735-f68f8cc8f841"
CODEX = {"source": "codex", "nativeId": ID}
CLAUDE = {"source": "claude", "nativeId": ID}
AGY = {"source": "agy", "nativeId": "cli:" + ID}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    state = tmp_path / "state"
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(tmp_path / "config.json"),
        "--state-dir", str(state), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))

    def doctor_only(self, *args, **kwargs):
        assert args == ("harness", "doctor"), "Linking a conversation must not run an agent"
        return {"drivers": {}}

    monkeypatch.setattr(Workspace, "cli", doctor_only)
    return Workspace(args, state / "web")


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    rows = {
        "codex": dict(CODEX, title="设计", provider="test-provider", updated=20),
        "claude": dict(CLAUDE, title="Review", updated=10),
        "agy": dict(AGY, title="发布", updated=30),
    }
    for row in rows.values():
        row.update(cwd=str(tmp_path), messages=[{"text": "private transcript"}], path="private path")
    monkeypatch.setattr(history, "scan", lambda source, args: [rows[source]])
    monkeypatch.setattr(antigravity, "scan", lambda args: [rows["agy"]])
    return rows


def test_welcome_can_be_skipped_and_is_local_to_the_workspace(workspace):
    api = workspace.dispatch
    assert not api({"action": "init"})["welcomed"]
    for _ in range(2):
        api({"action": "welcome.done"})
    reopened = Workspace(workspace.args, workspace.directory)
    assert reopened.dispatch({"action": "init"})["welcomed"]
    assert reopened.dispatch({"action": "history"}) == []
    other = Workspace(workspace.args, workspace.directory.parent / "other")
    assert not other.dispatch({"action": "init"})["welcomed"]


def test_mixed_link_uses_server_metadata_and_only_persists_references(workspace, catalog):
    api = workspace.dispatch
    for source in catalog:
        assert api(dict(action="native.list", source=source)) == [catalog[source]]
    assert not api({"action": "init"})["welcomed"]
    forged = dict(CODEX, cwd="untrusted", title="untrusted", session="untrusted")
    refs = [forged, CLAUDE, CODEX, AGY, AGY]
    keys = api(dict(action="native.link", selections=refs))
    assert len(keys) == len(set(keys)) == 3
    assert api({"action": "init"})["welcomed"]
    assert [r["id"] for r in api({"action": "history"})] == [keys[2], keys[0], keys[1]]
    for key, ref in zip(keys, (CODEX, CLAUDE, AGY)):
        record = api(dict(action="load", id=key))
        native = catalog[ref["source"]]
        assert record["revision"] == 1 and record["origin"] == ref
        assert record["title"] == native["title"] and record["updated"] == native["updated"]
        room = record["room"]
        assert room["cwd"] == native["cwd"] and room["messages"] == []
        member, = room["members"]
        assert member["origin"] == ref and member["harness"] == ref["source"]
        assert "session" not in member
    assert not (workspace.directory.parent / "sessions").exists()
    stored = "".join(path.read_text(encoding="utf-8") for path in workspace.directory.rglob("*.json"))
    assert all(secret not in stored for secret in ("private transcript", "private path", "untrusted"))


def test_repeat_link_preserves_existing_room_and_local_turns(workspace, catalog):
    api = workspace.dispatch
    link = dict(action="native.link", selections=[CODEX])
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(api, [link] * 4))
    key, = results[0]
    assert all(ids == [key] for ids in results)
    record = api(dict(action="load", id=key))
    room = record["room"]
    room.update(title="Local title", messages=[{"text": "local turn"}])
    room["members"][0]["session"] = ID
    save = dict(action="save", id=key, revision=1, room=room, origin=CLAUDE)
    result = api(save)
    assert result["origin"] == CODEX and result["revision"] == 2
    assert result["agents"] == ["codex"] and "local turn" not in str(result)
    with pytest.raises(RuntimeError):
        api(save)
    catalog["codex"]["title"] = "New native title"
    assert api(link) == [key]
    current = api(dict(action="load", id=key))
    assert current["revision"] == 2 and current["room"] == room and current["origin"] == CODEX
    summary, = api({"action": "history"})
    assert summary["title"] == "Local title" and "local turn" not in str(summary)
    api(dict(action="delete", id=key, revision=2))
    assert api({"action": "history"}) == []
    assert api(link) == [key]
    restored = api(dict(action="load", id=key))
    assert restored["title"] == "New native title" and restored["room"]["messages"] == []


def test_invalid_or_stale_selections_do_not_partially_import(workspace, catalog):
    api = workspace.dispatch
    for invalid in (None, {}, [], [CODEX] * 1001, [None], [dict(CODEX, source="other")]):
        with pytest.raises(ValueError):
            api(dict(action="native.link", selections=invalid))
    for native in (None, [], "", "../outside", "a\\b", "\0", "a" * 257, "last", ID[:-1] + "2"):
        with pytest.raises(ValueError):
            api(dict(action="native.link", selections=[CODEX, dict(CLAUDE, nativeId=native)]))
    assert api({"action": "history"}) == []
    assert not api({"action": "init"})["welcomed"]


def test_invalid_members_cannot_overwrite_a_room_or_break_history(workspace, catalog):
    api = workspace.dispatch
    key, = api(dict(action="native.link", selections=[CODEX]))
    original = api(dict(action="load", id=key))
    for members in (None, 1, {}, "codex"):
        with pytest.raises(ValueError, match="members"):
            api(dict(action="save", id=key, revision=1, room={"title": "Broken", "members": members}))
    assert api(dict(action="load", id=key)) == original

    # Older versions could write null members before failing to summarize the room.
    legacy = dict(id="a" * 32, title="Legacy", updated=1, room={"title": "Legacy", "members": None})
    (workspace.directory / (legacy["id"] + ".json")).write_text(json.dumps(legacy), encoding="utf-8")
    current, previous = api({"action": "history"})
    assert current["agents"] == ["codex"] and previous["agents"] == []


def test_bind_rechecks_preview_and_ignores_client_paths(workspace, catalog, monkeypatch):
    api = workspace.dispatch
    monkeypatch.setattr(history, "preview", lambda source, native, args: catalog[source])
    request = dict(CODEX, cwd="/untrusted", provider="untrusted")
    assert api(dict(request, action="native.preview"))["messages"] == [{"text": "private transcript"}]
    assert api(dict(request, action="native.bind")) == {
        "harness": "codex", "session": ID, "cwd": str(Path(catalog["codex"]["cwd"]).resolve()),
        "provider": "test-provider",
    }
    for changed in (catalog["claude"], dict(CODEX, nativeId=ID[:-1] + "2"), None):
        catalog["codex"] = changed
        for action in ("native.preview", "native.bind"):
            with pytest.raises(ValueError):
                api(dict(request, action=action))
