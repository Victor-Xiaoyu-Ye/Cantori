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
