"""Offline fixtures for native history discovery. No installed CLIs or real profiles."""
import json
import os
from types import SimpleNamespace

import pytest

from harness_mux.web import history


A = "00000000-0000-4000-8000-000000000001"
B = "00000000-0000-4000-8000-000000000002"
C = "00000000-0000-4000-8000-000000000003"


def write(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def rollout(home, sid):
    return home / "sessions" / "2026" / "02" / "03" / f"rollout-2026-02-03T15-25-03-{sid}.jsonl"


def meta(sid, **extra):
    return {"type": "session_meta", "payload": {"id": sid, "cwd": "/project", "model_provider": "local",
                                                "base_instructions": "private", **extra}}


def message(role, text, **extra):
    kind = "input_text" if role == "user" else "output_text"
    return {"type": "response_item", "timestamp": "2026-02-03T15:25:03Z",
            "payload": {"type": "message", "role": role, "content": [{"type": kind, "text": text}], **extra}}


def claude(role, content, **extra):
    return {"type": role, "sessionId": A, "cwd": "/项目", "message": {"role": role, "content": content}, **extra}


def test_codex_uses_only_owner_and_visible_text(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    write(tmp_path / "session_index.jsonl", {"id": A, "thread_name": "old title"},
          {"id": C, "thread_name": "stale"}, {"id": A, "thread_name": "讨论"})
    path = write(rollout(tmp_path, A), meta(A, cwd=str(tmp_path)), message("developer", "private"),
                 message("user", "<environment_context>private</environment_context>"),
                 message("user", "question"),
                 {"type": "event_msg", "payload": {"type": "user_message", "message": "question"}},
                 {"type": "response_item", "payload": {"type": "function_call_output", "output": "private"}},
                 message("assistant", "private", phase="commentary"),
                 message("assistant", "answer", phase="final_answer"))
    # An inherited parent session_meta in a child's rollout must not admit it.
    write(rollout(tmp_path, B), meta(B, source={"subagent": {}}), meta(A), message("user", "private"))
    with path.open("ab") as stream:
        stream.write(b'{"type":')
    before = path.read_bytes()
    rows = history.scan("codex", None)
    assert rows == [{"nativeId": A, "source": "codex", "title": "讨论", "cwd": str(tmp_path), "provider": "local",
                     "updated": path.stat().st_mtime_ns // 1_000_000}]
    result = history.preview("codex", A, None)
    assert [m["text"] for m in result["messages"]] == ["question", "answer"]
    assert isinstance(result["messages"][0]["time"], int)
    assert "private" not in str(result["messages"]) and not result["truncated"]
    assert path.read_bytes() == before
    with pytest.raises(ValueError):
        history.preview("codex", B, None)


def test_codex_home_override_and_legacy_events(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "unused"))
    args = SimpleNamespace(home=tmp_path)
    write(rollout(tmp_path, A), meta(A), {"type": "event_msg", "payload": {"type": "user_message", "message": "Hi"}},
          {"type": "event_msg", "payload": {"type": "agent_message", "message": "Hello"}})
    write(rollout(tmp_path, B), meta(C))  # metadata belongs to another session
    assert not history.scan("codex", None)
    assert not (tmp_path / "unused").exists()
    assert [r["title"] for r in history.scan("codex", args)] == ["Hi"]
    assert history.preview("codex", A, args)["messages"][-1] == {"role": "assistant", "text": "Hello"}


def test_claude_custom_name_sidechains_and_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    project = tmp_path / "projects" / "-project"
    write(project / "sessions-index.json", {"entries": [{"sessionId": A, "summary": "outdated"},
                                                         {"sessionId": C, "fullPath": "private"}]})
    write(project / (A + ".jsonl"), claude("user", "private", isMeta=True), claude("user", "你好"),
          claude("user", "private", isSidechain=True), claude("user", "private", sessionId=B),
          claude("user", [{"type": "tool_result", "content": "private"}]),
          claude("assistant", [{"type": "thinking", "thinking": "private"},
                               {"type": "tool_use", "input": "private"}, {"type": "text", "text": "答复"}]),
          {"type": "custom-title", "sessionId": A, "customTitle": "会议"})
    write(project / (B + ".jsonl"), claude("assistant", "private", sessionId=B, isSidechain=True))
    write(project / A / "subagents" / (C + ".jsonl"), claude("user", "private", sessionId=C))
    rows = history.scan("claude", None)
    assert [r["title"] for r in rows] == ["会议"]
    assert rows[0]["cwd"] == "/项目"
    result = history.preview("claude", A, None)
    assert result["messages"] == [{"role": "user", "text": "你好"}, {"role": "assistant", "text": "答复"}]
    assert "private" not in str(result)


def test_duplicates_and_bounded_previews(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    projects = tmp_path / "projects"
    old = write(projects / "-old" / (A + ".jsonl"), claude("user", "previous"))
    os.utime(old, (10, 10))
    write(projects / "-recent" / (A + ".jsonl"), claude("user", "recent"),
          *(claude("assistant", "a" * 10_000) for _ in range(70)), claude("user", "last"))
    assert [r["title"] for r in history.scan("claude", None)] == ["recent"]
    result = history.preview("claude", A, None)
    assert result["truncated"] and len(result["messages"]) <= 60
    assert sum(len(m["text"]) for m in result["messages"]) <= 48_000
    assert result["messages"][-1]["text"] == "last"
    monkeypatch.setattr(history, "_TAIL", 4096)
    suffix = history.preview("claude", A, None)
    assert suffix["truncated"] and [m["text"] for m in suffix["messages"]] == ["last"]


def test_index_titles_and_preview_mask_recognizable_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    project = tmp_path / "projects" / "-project"
    write(project / "sessions-index.json", {"entries": [{"sessionId": A, "summary": "Review API_KEY=private"}]})
    path = write(project / (A + ".jsonl"), claude("user", "Authorization: Bearer private"),
                 claude("assistant", 'Here is an example {"password":"private value"}'))
    assert history.scan("claude", None)[0]["title"] == "Review [redacted]"
    assert "private" not in str(history.preview("claude", A, None))
    assert "private" in path.read_text(encoding="utf-8")


def test_native_paths_are_never_supplied_by_browser_or_indexes(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    secret = write(tmp_path / "elsewhere" / (A + ".jsonl"), claude("user", "private"))
    folder = tmp_path / "projects" / "-project"
    write(folder / "sessions-index.json", {"entries": [{"sessionId": A, "fullPath": str(secret)}]})
    for value in (str(secret), "../elsewhere", A + ".jsonl", None, A):
        with pytest.raises(ValueError):
            history.preview("claude", value, None)
    with pytest.raises(ValueError):
        history.scan("other", None)
    try:
        (folder / (A + ".jsonl")).symlink_to(secret)
        (folder.parent / "-link").symlink_to(secret.parent, target_is_directory=True)
    except OSError:
        pytest.skip("links unavailable")
    assert history.scan("claude", None) == []


def test_roots_follow_only_current_profile_without_creating_it(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    assert history.roots("codex", None) == [tmp_path / ".codex" / "sessions"]
    assert history.roots("claude", None) == [tmp_path / ".claude" / "projects"]
    write(rollout(tmp_path / ".codex", A), meta(A))
    write(tmp_path / ".claude" / "projects" / "old" / (A + ".jsonl"), claude("user", "other profile"))
    monkeypatch.setenv("CODEX_HOME", "~/开发者 α")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/另一个账户")
    args = SimpleNamespace(home=tmp_path / "环境 B")
    assert history.roots("codex", None) == [tmp_path / "开发者 α" / "sessions"]
    assert history.roots("codex", args) == [args.home / "sessions"]
    assert history.roots("claude", args) == [tmp_path / "另一个账户" / "projects"]
    assert history.scan("codex", args) == history.scan("claude", args) == []
    assert not args.home.exists() and not (tmp_path / "另一个账户").exists()


def test_codex_index_and_turn_context_recover_only_original_project(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    project = tmp_path / "库 📁"
    project.mkdir()
    write(tmp_path / "session_index.jsonl", {"id": A, "thread_name": "标题", "cwd": str(project)},
          {"id": B, "thread_name": "后续上下文"}, {"id": C, "thread_name": "移动过的项目", "cwd": str(tmp_path)})
    write(rollout(tmp_path, A), meta(A, cwd=None), message("user", "问题"))
    write(rollout(tmp_path, B), meta(B, cwd=str(tmp_path / "gone")), message("user", "问题"),
          {"type": "turn_context", "payload": {"cwd": str(project)}})
    # A valid original cwd wins over a stale title index.
    write(rollout(tmp_path, C), meta(C, cwd=str(project)), message("user", "问题"))
    rows = history.scan("codex", None)
    assert len(rows) == 3
    for row in rows:
        assert row["cwd"] == str(project) and not row.get("missingCwd")
        item = history.preview("codex", row["nativeId"], None)
        assert all(item[k] == v for k, v in row.items())
        assert [m["text"] for m in item["messages"]] == ["问题"]


def test_claude_index_requires_matching_project_and_session(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    folder = tmp_path / "projects" / "-not-a-reversible-path"
    root = tmp_path / "项目一"
    child = root / "subproject"
    child.mkdir(parents=True)
    for sid in (A, B, C):
        write(folder / (sid + ".jsonl"), claude("user", "hi", sessionId=sid, cwd=""))
    write(folder / "sessions-index.json", {"originalPath": str(root), "entries": [
        {"sessionId": A, "fullPath": str(folder / (A + ".jsonl")), "projectPath": str(child)},
        {"sessionId": B, "summary": "项目名称"},
        {"sessionId": C, "fullPath": str(folder / (A + ".jsonl")), "projectPath": str(child)},
    ]})
    rows = {r["nativeId"]: r for r in history.scan("claude", None)}
    assert rows[A]["cwd"] == str(child)
    assert rows[B]["cwd"] == str(root) and rows[B]["title"] == "项目名称"
    assert rows[C]["cwd"] == "" and rows[C]["missingCwd"]
    assert history.preview("claude", C, None)["messages"] == [{"role": "user", "text": "hi"}]


def test_claude_history_project_fallback_ignores_conflicting_and_sidechain_entries(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    folder = tmp_path / "projects" / "directory"
    for sid in (A, B, C):
        write(folder / (sid + ".jsonl"), claude("user", "hi", sessionId=sid, cwd=None))
    (folder / "sessions-index.json").write_bytes(b"{broken index")
    write(tmp_path / "history.jsonl", {"sessionId": A, "project": str(folder), "display": "ignored"},
          {"sessionId": B, "project": str(folder)}, {"sessionId": B, "project": str(tmp_path)},
          {"sessionId": C, "project": str(folder), "isSidechain": True})
    rows = {r["nativeId"]: r for r in history.scan("claude", None)}
    assert rows[A]["cwd"] == str(folder) and rows[A]["title"] == "hi"
    assert all(rows[key]["missingCwd"] and not rows[key]["cwd"] for key in (B, C))
    assert history.preview("claude", A, None)["cwd"] == str(folder)


def test_codex_large_metadata_and_sparse_transcript_preserve_ownership(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    path = write(rollout(tmp_path, A), meta(A, cwd=None, base_instructions="x" * (2 * 1024 * 1024)))
    with path.open("ab") as stream:
        stream.truncate(64 * 1024 * 1024)
        stream.write(b"\n\xffmalformed\n")
        for row in ({"type": "turn_context", "payload": {"cwd": str(tmp_path)}}, message("user", "你好🌍"),
                    meta(B, cwd=str(tmp_path.parent)), message("assistant", "another conversation")):
            stream.write(json.dumps(row, ensure_ascii=False).encode() + b"\r\n")
    result = history.preview("codex", A, None)
    assert result["title"] == "你好🌍" and result["cwd"] == str(tmp_path)
    assert [m["text"] for m in result["messages"]] == ["你好🌍"] and result["truncated"]


def test_malformed_native_fields_do_not_break_other_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    folder = tmp_path / "projects" / "例"
    path = write(folder / (A + ".jsonl"), claude("user", "文字\ud800", cwd="a\0b"),
                 claude("assistant", "答复", cwd=["bad"]))
    with path.open("ab") as stream:
        stream.write(b"[" * 5000 + b"\n\xff\xfe\n{partial")
    write(folder / (B + ".jsonl"), claude("user", "hello", sessionId=B, cwd=str(tmp_path)))
    assert len(history.scan("claude", None)) == 2
    item = history.preview("claude", A, None)
    assert item["missingCwd"] and item["cwd"] == ""
    assert item["title"] == "文字\ufffd"
    json.dumps(item, ensure_ascii=False).encode("utf-8")
    assert history.preview("claude", B, None)["cwd"] == str(tmp_path)


def test_mixed_owners_cannot_supply_cwd_or_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    write(rollout(tmp_path, A), message("user", "before metadata"), meta(A, cwd=None),
          {"type": "turn_context", "payload": {"thread_id": B, "cwd": str(tmp_path)}},
          message("user", "wrong session", session_id=B), message("user", "matching session"),
          meta(B, cwd=str(tmp_path)), message("assistant", "after owner change"))
    anonymous = claude("user", "anonymous", cwd=str(tmp_path))
    del anonymous["sessionId"]
    write(tmp_path / "projects" / "folder" / (A + ".jsonl"), anonymous,
          claude("user", "wrong session", sessionId=B, cwd=str(tmp_path)),
          claude("user", "matching session", cwd="../"))
    for source in ("codex", "claude"):
        item = history.preview(source, A, None)
        assert item["missingCwd"] and item["cwd"] == ""
        assert item["title"] == "matching session"
        assert [m["text"] for m in item["messages"]] == ["matching session"]
