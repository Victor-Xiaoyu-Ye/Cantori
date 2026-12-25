"""Offline Gemini CLI history tests. No Gemini installation or hmux sessions required."""
from hashlib import sha256
import json
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from harness_mux.drivers.store import SessionOverlayStore
from harness_mux.web import gemini_history as gemini


FIRST = "3ac5c108-9807-4708-a36e-0f76b675c231"
SECOND = "3ac5c108-3420-4993-80d3-2f4c3997768e"  # same filename prefix
THIRD = "fbbf14b8-fdaf-436d-a331-081bd843fdbc"
START = "2026-02-03T15:25:03.100Z"


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("SANDBOX", raising=False)
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path / "账户 A"))
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "多语言 项目"
    project.mkdir()
    return tmp_path / "账户 A" / ".gemini", project


def digest(project):
    return sha256(str(project).encode("utf-8")).hexdigest()


def write(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return path


def message(key, text, kind="user", **extra):
    return dict(id=key, type=kind, timestamp=START, content=text, **extra)


def session(home, project, *changes, sid=FIRST, folder="studio", suffix="jsonl", number="01", **extra):
    name = f"session-2026-02-03T15-{number}-{sid[:8]}.{suffix}"
    path = home / "tmp" / folder / "chats" / name
    meta = dict(sessionId=sid, projectHash=digest(project), startTime=START, **extra)
    if suffix == "json":
        return write(path, dict(meta, messages=list(changes)))
    return write(path, meta, *changes)


def test_gemini_native_projects_index_and_legacy_json(profile, monkeypatch):
    home, project = profile
    assert gemini.roots(None) == [home / "tmp"] and not home.exists()
    write(home / "projects.json", {"projects": {str(project): "studio"}})
    path = session(home, project, message("u", "hidden context", displayContent=[{"text": "审查编辑器"}]),
                   message("t", "diagnostic", "info"),
                   message("a", [{"text": "OK"}, {"thought": True, "text": "thinking"},
                                 {"functionResponse": {"result": "tool"}}], "gemini",
                           toolCalls=[{"name": "test", "args": {"input": "hidden"}}]),
                   suffix="json", summary="Aurora 设计评审")
    before = path.read_bytes()
    row, = gemini.scan(None)
    assert (row["source"], row["nativeId"], row["title"], row["cwd"]) == (
        "gemini-cli", FIRST, "Aurora 设计评审", str(project))
    assert "messages" not in row
    result = gemini.preview(FIRST, None)
    assert [m["text"] for m in result["messages"]] == ["审查编辑器", "OK"]
    assert all(isinstance(m["time"], int) for m in result["messages"])
    assert gemini.resolve_project(result, str(project)) == project
    assert gemini.validate_resume(FIRST, str(project))
    assert not gemini.validate_resume(FIRST, str(project.parent))
    assert path.read_bytes() == before and not (path.parent.parent / ".project_root").exists()
    monkeypatch.setenv("SANDBOX", "sandbox-exec")
    assert gemini.roots(None) == [home.parent / ".cache" / ".gemini" / "tmp"]
    assert not gemini.scan(None)


@pytest.mark.parametrize("base", ["history", "tmp"])
def test_marker_and_jsonl_lifecycle(profile, base):
    home, project = profile
    parent = home / base / "studio"
    parent.mkdir(parents=True)
    (parent / ".project_root").write_text(str(project) + "\n", encoding="utf-8")
    path = session(home, project,
                   message("command", "/help"), message("internal", "<session_context>ignore"),
                   message("u", "Question"), message("a", "discard", "gemini"),
                   {"$rewindTo": "a"}, message("a2", "stale", "gemini"),
                   message("u2", "discard"), message("u3", "Follow-up"),
                   {"$patch": {"updates": [{"id": "a2", "content": ["Correct", {"text": " answer"}]}],
                               "removeIds": ["u2"], "orderIds": ["a2", "u3"]}},
                   {"$set": {"summary": "Review", "lastUpdated": "2026-02-03T15:33:03Z"}})
    with path.open("ab") as stream:
        stream.write(b'{"partial":')
    result = gemini.preview(FIRST, None)
    assert result["title"] == "Review" and result["cwd"] == str(project)
    assert [m["text"] for m in result["messages"]] == ["Question", "Correct answer", "Follow-up"]
    assert not result["truncated"]


def test_full_session_id_and_cross_project_ambiguity(profile):
    home, project = profile
    session(home, project, message("u", "one"))
    session(home, project, message("u", "two"), sid=SECOND, number="02")
    session(home, project, message("u", "agent"), sid=THIRD, kind="subagent")
    session(home, project, message("u", "startup"), sid=THIRD, number="03",
            subagentMetadata={"parentSessionId": FIRST})
    session(home, project, message("u", "wrong filename"), sid=THIRD, number="04").rename(
        home / "tmp/studio/chats/session-2026-02-03T15-04-bad0cafe.jsonl")
    assert {r["nativeId"] for r in gemini.scan(None)} == {FIRST, SECOND}
    assert gemini.preview(SECOND, None)["title"] == "two"
    for key in (FIRST[:8], "latest", "../" + FIRST, THIRD, None):
        with pytest.raises(ValueError):
            gemini.preview(key, None)
    session(home, project.parent, message("u", "another project"), folder="other")
    assert [r["nativeId"] for r in gemini.scan(None)] == [SECOND]
    with pytest.raises(ValueError):
        gemini.preview(FIRST, None)


def test_legacy_hash_requires_proof_and_revalidates_before_adoption(profile, tmp_path):
    home, project = profile
    path = session(home, project, message("u", "old question"), folder=digest(project), suffix="json")
    row, = gemini.scan(None)
    assert row.get("needsProject") and not row.get("missingCwd")
    assert gemini.preview(FIRST, None)["needsProject"]
    for candidate in ("", "relative", str(tmp_path), str(path), str(project / "missing")):
        with pytest.raises(ValueError):
            gemini.resolve_project(row, candidate)
    assert gemini.resolve_project(row, str(project)) == project
    state = tmp_path / "isolated"
    workspace = SimpleNamespace(directory=state / "web", args=None)
    workspace.directory.mkdir(parents=True)
    with pytest.raises(ValueError):
        gemini.adopt(workspace, dict(row, cwd=str(project)))
    result = gemini.adopt(workspace, row, cwd=str(project))
    assert result["harness"] == "gemini-cli" and result["cwd"] == str(project)
    item = SessionOverlayStore(state).read_session("gemini-cli", result["session"])
    assert item["geminiImported"] and item["nativeSessionId"] == FIRST
    assert item["nativeStorageRoot"] == str(home.resolve()) and item["turnCount"] == 0
    assert gemini.adopt(workspace, row, cwd=str(project)) == result
    path.unlink()
    assert not gemini.validate_resume(FIRST, str(project))
    with pytest.raises(ValueError):
        gemini.adopt(workspace, row, cwd=str(project))


def test_marker_conflicts_and_changed_identity_do_not_resume(profile):
    home, project = profile
    write(home / "projects.json", {"projects": {str(project): "studio"}})
    session(home, project, message("u", "Question"))
    marker = home / "tmp/studio/.project_root"
    marker.write_text(str(project.parent), encoding="utf-8")
    result = gemini.preview(FIRST, None)
    assert result["resumeAvailable"] is False and result["missingCwd"] and not result.get("needsProject")
    assert not gemini.validate_resume(FIRST, str(project))
    with pytest.raises(ValueError):
        gemini.resolve_project(result, str(project))
    session(home, project, message("u", "Question"), {"$set": {"sessionId": SECOND}})
    assert gemini.scan(None) == []


def test_newer_migrated_log_wins_and_replacements_are_visible(profile):
    home, project = profile
    session(home, project, message("u", "archive"), suffix="json")
    session(home, project, message("u", "old"), {"$set": {
        "messages": [message("n", "New"), message("a", "API_KEY=hidden", "gemini")],
        "lastUpdated": "2026-02-03T18:00:00Z"}}, directories=[str(project.parent), str(project)],
        folder="studio")
    write(home / "projects.json", {"projects": {str(project): "studio"}})
    row, = gemini.scan(None)
    assert row["title"] == "New"
    assert [m["text"] for m in gemini.preview(FIRST, None)["messages"]] == ["New", "[redacted]"]


def test_symlinked_and_nested_sessions_ignored(profile):
    home, project = profile
    original = session(home, project, message("u", "hidden"), folder="tmp")
    nested = original.parent / "subagent" / original.name
    nested.parent.mkdir()
    original.rename(nested)
    try:
        original.symlink_to(nested)
    except OSError:
        pytest.skip("links unavailable")
    assert gemini.scan(None) == []


def test_large_logs_keep_title_and_limit_preview(profile):
    home, project = profile
    session(home, project, message("u", "Original prompt"),
            *(message(str(i), "x" * 3000, "gemini") for i in range(100)),
            message("latest", "Last message"), folder="project", directories=[str(project.parent), str(project)])
    row, = gemini.scan(None)
    result = gemini.preview(FIRST, None)
    assert row["title"] == result["title"] == "Original prompt"
    assert result["cwd"] == str(project)
    assert result["truncated"] and len(result["messages"]) <= 60
    assert sum(len(msg["text"]) for msg in result["messages"]) <= 48_000
    assert result["messages"][-1]["text"] == "Last message"


def test_unregistered_slug_must_match_native_destination(profile):
    home, project = profile
    session(home, project, message("u", "Question"), folder="different-project")
    row, = gemini.scan(None)
    assert row.get("needsProject")
    with pytest.raises(ValueError):
        gemini.resolve_project(row, str(project))
    assert not gemini.validate_resume(FIRST, str(project))


def test_gemini_project_confirmation_and_bind_via_api(profile, tmp_path, monkeypatch):
    from harness_mux import cli
    from harness_mux.web.actions import Workspace
    home, project = profile
    session(home, project, message("u", "Check this change"), folder=digest(project))
    state = tmp_path / "state"
    monkeypatch.delenv("HMUX_GEMINI_CLI_BINARY", raising=False)
    monkeypatch.delenv("HMUX_NODE", raising=False)
    binary = tmp_path / "mock_gemini.py"
    binary.write_text(
        'import json, os, sys\n'
        'sid = sys.argv[sys.argv.index("--resume") + 1]\n'
        'print(json.dumps(dict(type="init", session_id=sid)))\n'
        'reply = json.dumps(dict(sid=sid, prompt=sys.stdin.read(), cwd=os.getcwd()))\n'
        'print(json.dumps(dict(type="message", role="assistant", content=reply)))\n'
        'print(json.dumps(dict(type="result", status="success")))\n',
        encoding="utf-8",
    )
    write(tmp_path / "hmux.json", {"drivers": {"gemini-cli": {"binary": str(binary)}}})
    args = cli.parser().parse_args([
        "--home", str(tmp_path / "codex"), "--config-file", str(tmp_path / "hmux.json"),
        "--state-dir", str(state), "--bus-dir", str(tmp_path / "bus"), "web", "--no-open",
    ])
    api = Workspace(args, state / "web").dispatch
    ref = {"source": "gemini-cli", "nativeId": FIRST}
    assert api(dict(ref, action="native.preview"))["needsProject"]
    assert not (state / "sessions").exists()
    with pytest.raises(ValueError):
        api(dict(ref, action="native.project", project=str(tmp_path)))
    assert api(dict(ref, action="native.project", project=str(project))) == {"cwd": str(project)}
    assert not (state / "sessions").exists()
    binding = api(dict(ref, action="native.bind", project=str(project)))
    assert binding["harness"] == "gemini-cli" and binding["cwd"] == str(project)
    receipt = api(dict(binding, action="send", request="mock-gemini-resume", message="继续"))
    for _ in range(50):
        result = api(dict(binding, action="read", turn=receipt["turnId"]))
        if result["status"] not in ("running", "unavailable"):
            break
        time.sleep(.1)
    assert result["status"] == "completed", result
    assert json.loads(result["text"]) == {"sid": FIRST, "prompt": "继续", "cwd": str(project)}
