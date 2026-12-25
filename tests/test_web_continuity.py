"""Portable profile, project and optional ACP history behavior."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from harness_mux import cli
from harness_mux.web.actions import Workspace
from harness_mux.web import acp_history, library


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    for name in ("CLAUDE_CONFIG_DIR", "DSH_HOME", "PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR"):
        monkeypatch.setenv(name, str(tmp_path / name / "测试 用户"))
    state = tmp_path / "data"
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(tmp_path / "config.json"),
        "--state-dir", str(state), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])

    def doctor_only(self, *argv, **kwargs):
        assert argv == ("harness", "doctor")
        return {"drivers":{"acp":{"profiles":[{"name":"custom","installed":True,
                                               "env":{"UNKNOWN":"secret"},"command":["secret"]}]}}}

    monkeypatch.setattr(Workspace, "cli", doctor_only)
    return Workspace(args, state / "web")


def test_discovery_is_opt_in_and_profile_scoped(workspace, monkeypatch, tmp_path):
    api = workspace.dispatch
    initial = api({"action": "init"})
    assert initial["followed"] == [] and initial["lastRoom"] is None
    assert initial["profiles"] == [{"name":"custom","installed":True}]
    assert set(initial["sources"]) == {"pi", "dsh", "agy", "codex", "claude", "opencode", "gemini-cli", "acp"}
    assert initial["sources"]["pi"] == [str(tmp_path / "PI_CODING_AGENT_SESSION_DIR" / "测试 用户")]
    assert initial["sources"]["dsh"] == [str(tmp_path / "DSH_HOME" / "测试 用户" / "sessions")]
    assert initial["sources"]["claude"] == [str(tmp_path / "CLAUDE_CONFIG_DIR" / "测试 用户" / "projects")]
    assert not workspace.directory.exists()
    api(dict(action="workspace.follow", sources=["pi", "pi", "dsh"]))
    api({"action":"welcome.done"})
    reopened = Workspace(workspace.args, workspace.directory)
    assert set(reopened.dispatch({"action":"init"})["followed"]) == {"pi","dsh"}
    assert not reopened.dispatch({"action":"history"})
    for invalid in [None,"codex",["other"],[{}]]:
        with pytest.raises(ValueError):
            api(dict(action="workspace.follow", sources=invalid))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "different"))
    info = Workspace(workspace.args, workspace.directory).dispatch({"action":"init"})
    assert not info["followed"] and not info["welcomed"]
    assert api(dict(action="workspace.follow", sources=[])) == []


def test_theme_follows_profile_across_restarts_and_folders(workspace, tmp_path, monkeypatch):
    api = workspace.dispatch
    assert api({"action": "init"})["theme"] == "system"
    assert api({"action": "workspace.theme", "theme": "dark"}) == "dark"
    monkeypatch.chdir(tmp_path)
    reopened = Workspace(workspace.args, workspace.directory)
    assert reopened.dispatch({"action": "init"})["theme"] == "dark"
    with monkeypatch.context() as other:
        other.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "other"))
        second = Workspace(workspace.args, workspace.directory).dispatch
        assert second({"action": "init"})["theme"] == "system"
        assert second({"action": "workspace.theme", "theme": "light"}) == "light"
        assert second({"action": "init"})["theme"] == "light"
    assert Workspace(workspace.args, workspace.directory).dispatch({"action": "init"})["theme"] == "dark"
    assert api({"action": "workspace.theme", "theme": "system"}) == "system"
    assert reopened.dispatch({"action": "init"})["theme"] == "system"


def test_invalid_theme_never_replaces_saved_choice(workspace):
    api = workspace.dispatch
    api({"action": "workspace.theme", "theme": "light"})
    for value in (None, True, 1, [], {}, "", "Dark", "dark ", "auto", "../system"):
        with pytest.raises(ValueError):
            api({"action": "workspace.theme", "theme": value})
    with pytest.raises(ValueError):
        api({"action": "workspace.theme"})
    assert api({"action": "init"})["theme"] == "light"


def test_damaged_theme_defaults_without_losing_other_preferences(workspace):
    api = workspace.dispatch
    api({"action": "workspace.follow", "sources": ["claude"]})
    api({"action": "welcome.done"})
    path = workspace.directory / "preferences" / workspace.profile / "theme.json"
    for payload in (b"{", b"\xff", b"null", b"[]", b"{}", b'{"theme": []}', b'{"theme": "unknown"}'):
        path.write_bytes(payload)
        info = api({"action": "init"})
        assert info["theme"] == "system" and info["followed"] == ["claude"] and info["welcomed"]
    api({"action": "workspace.theme", "theme": "dark"})
    assert api({"action": "init"})["theme"] == "dark"


def test_last_room_follows_launch_folder_not_port(workspace, tmp_path, monkeypatch):
    api = workspace.dispatch
    rooms = {}
    for name, key in (("project A","a"*32),("项目乙","b"*32)):
        project = tmp_path / name
        project.mkdir()
        monkeypatch.chdir(project)
        assert api({"action":"init"})["lastRoom"] is None
        api(dict(action="save", id=key, revision=0,
                 room={"title":name,"messages":[{"text":"draft"}],"members":[],"mode":"round"}))
        api(dict(action="workspace.focus", id=key))
        rooms[project] = key
    for project, key in rooms.items():
        monkeypatch.chdir(project)
        fresh = Workspace(workspace.args, workspace.directory).dispatch
        assert fresh({"action":"init"})["lastRoom"] == key
        assert fresh(dict(action="load", id=key))["room"]["mode"] == "round"
        assert "draft" not in str(fresh({"action":"init"}))
    for key in (None, "../bad", "0"*32, "example", [], "../../profile"):
        with pytest.raises(ValueError):
            api(dict(action="workspace.focus", id=key))
    api(dict(action="workspace.focus", id=""))
    assert not api({"action":"init"})["lastRoom"]


def test_identical_ids_in_distinct_profiles_do_not_reuse_rooms(workspace, tmp_path, monkeypatch):
    ref = dict(source="codex", nativeId="00000000-0000-4000-8000-000000000000")
    monkeypatch.setattr(library, "scan", lambda source,args:[dict(ref, title="local", cwd=str(tmp_path))])
    action = dict(action="native.link", selections=[ref])
    first, = workspace.dispatch(action)
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "account B"))
    other = Workspace(workspace.args, workspace.directory)
    assert not other.dispatch({"action":"history"})
    for op in ("load","delete","workspace.focus","save"):
        with pytest.raises(ValueError):
            other.dispatch(dict(action=op, id=first, revision=1, room={"title":"test"}))
    second, = other.dispatch(action)
    assert first != second
    assert workspace.dispatch(action) == [first]


def test_optional_profile_reuses_only_registered_hmux_sessions(workspace, tmp_path):
    Path(workspace.args.config_file).write_text(json.dumps(
        {"drivers":{"acp":{"profiles":{"custom":{"command":[sys.executable]}}}}}), encoding="utf-8")
    directory, = acp_history.roots(workspace.args)
    path = directory / "local-123"
    path.mkdir(parents=True)
    meta = {"sessionId":path.name, "acpAgent":"custom", "nativeSessionId":"upstream-xyz",
            "harness":"acp", "cwd":str(tmp_path), "title":"Project", "status":"completed",
            "acpRecovery":{"method":"session/load"}, "acpCommand":["secret"]}
    def save(**updates):
        (path/"session.json").write_text(json.dumps({**meta,**updates}), encoding="utf-8")
    save()
    events = [{"kind":"tool","text":"secret"},{"kind":"turn_completed","text":"shared response"}]
    (path/"events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    api = workspace.dispatch
    ref = {"source":"acp","nativeId":path.name}
    rows = api(dict(action="native.list", source="acp"))
    assert len(rows) == 1 and rows[0]["resumeAvailable"]
    assert "secret" not in str(rows) and "shared response" not in str(rows)
    preview = api(dict(ref, action="native.preview"))
    assert preview["messages"] == [{"role":"assistant","text":"shared response"}]
    assert "secret" not in str(preview)
    room, = api(dict(action="native.link",selections=[ref]))
    assert api(dict(action="load",id=room))["room"]["members"][0]["agent"] == "custom"
    assert api(dict(ref,action="native.bind",agent="other")) == {
        "harness":"acp", "agent":"custom","session":path.name,"cwd":str(tmp_path)}
    for updates in ({"singleTurnOnly":True},{"acpAgent":"not-registered"},{"status":"running"}):
        save(**updates)
        assert not api(dict(ref,action="native.preview"))["resumeAvailable"]
        with pytest.raises(ValueError):
            api(dict(ref, action="native.bind"))
    for updates in ({"ephemeral":True},{"nativeSessionId":None},{"harness":"pi"}):
        save(**updates)
        assert api(dict(action="native.list",source="acp")) == []


def test_native_profile_upgrade_and_cli_home_overrides(workspace, monkeypatch, tmp_path):
    for key in ("GEMINI_CLI_HOME", "XDG_DATA_HOME", "OPENCODE_DB", "SANDBOX"):
        monkeypatch.delenv(key, raising=False)
    current = Workspace(workspace.args, workspace.directory)
    before = ("codex", "claude", "agy", "dsh", "pi")
    assert current.profile == library._key([Path.home(), *(p for s in before for p in current.sources[s])])
    current.dispatch(dict(action="workspace.follow", sources=["opencode", "gemini-cli"]))
    for key in ("GEMINI_CLI_HOME", "XDG_DATA_HOME", "OPENCODE_DB"):
        monkeypatch.setenv(key, str(tmp_path / "second"))
        other = Workspace(workspace.args, workspace.directory)
        assert other.profile != current.profile
        assert not other.dispatch(dict(action="init"))["followed"]
        monkeypatch.chdir(tmp_path)
        assert Workspace(workspace.args, workspace.directory).profile == other.profile
        monkeypatch.delenv(key)
    assert Workspace(workspace.args, workspace.directory).dispatch(dict(action="init"))["followed"] == [
        "opencode", "gemini-cli"
    ]


@pytest.mark.parametrize("name", ["opencode", "gemini-cli"])
def test_native_cli_only_doctor(workspace, monkeypatch, tmp_path, name):
    from harness_mux.harnesses import commands
    binary = tmp_path / "custom-cli"
    binary.touch()
    monkeypatch.setenv("HMUX_" + name.upper().replace("-", "_") + "_BINARY", str(binary))
    args = cli.parser().parse_args([
        "--state-dir", str(tmp_path / "state"), "--config-file", workspace.args.config_file,
        "--bus-dir", str(tmp_path / "bus"), "harness", "doctor", name, "--format", "text",
    ])
    result = commands.run(args)
    assert list(result["drivers"]) == [name]
    assert result["drivers"][name]["installed"]
    assert f"{name}  installed=True" in commands.format_text(result)
    assert "transport=detached-cli" in commands.format_text(result)
