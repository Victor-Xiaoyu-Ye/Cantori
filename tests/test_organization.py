from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
import stat

import pytest

from harness_mux import organization as org
from harness_mux.config import ConfigUsageError


TID = "01984de2-8f74-7c91-a3b2-5c5e937cf319"


def test_tags_and_filters():
    assert org.normalize_tags(["B", "b", "B", "_-.1", "a"*32]) == ["B", "b", "_-.1", "a"*32]
    for invalid in ("", "x"*33, "x\n", "a b", "é", "/", 1, None):
        with pytest.raises(ConfigUsageError):
            org.normalize_tags([invalid])
    with pytest.raises(ConfigUsageError):
        org.normalize_tags("abc")
    row = {"origin": "external", "tags": ["A", "b"]}
    assert org.matches_org_filter(row, tags=["b", "A"], origin="external")
    assert not org.matches_org_filter(row, tags=["A", "B"])
    assert not org.matches_org_filter(row, origin="hmux")
    assert org.matches_org_filter(None, origin="unknown")
    assert not org.matches_org_filter(None, origin="unknown", tags=["x"])
    with pytest.raises(ConfigUsageError):
        org.matches_org_filter(row, origin="other")


def test_literal_title():
    render = org.render_native_title
    template = "[{sender}·{tag}] "
    assert render(None, template, sender="AGY") is None
    assert render("", template, sender="AGY") == ""
    assert render("x", "", sender="AGY") == "x"
    assert render("x", template, sender="AGY") == "[AGY] x"
    assert render("x", "[{sender} {tag}] ", sender="AGY") == "[AGY] x"
    assert render("[AGY] x", template, sender="AGY") == "[AGY] x"
    assert render("x", template, sender="{tag}", first_tag="t") == "[{tag}·t] x"
    assert render("x", "[{tag} - {sender}] ", sender="A") == "[A] x"
    assert render("x", template, first_tag="t") == "[t] x"
    assert render("x", template) == "x"
    assert render("x", "  ") == "x"
    for title, prefix, sender in (("x", "{sender!r}", "a"), ("x", "a"*65, "a"),
                                  ("x", "{sender}", "a\n"), ("x\0", "", "a"), ("x", "a\t", "a")):
        with pytest.raises(ConfigUsageError):
            render(title, prefix, sender=sender)


def test_private_index_isolated_and_read_only(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    state = tmp_path / "state"
    args = state, home, TID
    assert org.read_codex_record(*args) is None
    assert org.scan_codex_index(state, home) == {}
    assert org.candidate_codex_ids(state, home, origin="unknown") is None
    org.rename_codex_record(*args, "x")
    org.append_codex_client_id(*args, "m")
    assert not state.exists()
    org.create_codex_record(*args, origin="external", raw_title="x", tags=["T", "T"])
    digest = hashlib.sha256(os.path.normcase(str(home.resolve())).encode()).hexdigest()
    root = state / "organization" / "codex" / digest
    path = root / (TID + ".json")
    assert len(digest) == 64 and path.is_file()
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        for directory in (root, root.parent, root.parent.parent):
            assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        alias = tmp_path / "alias"
        alias.symlink_to(home)
        assert org.codex_home_key(alias) == digest
    assert org.read_codex_record(state, tmp_path / "other", TID) is None
    assert org.read_codex_record(*args) == dict(origin="external", tags=["T"], rawTitle="x", clientIds=[],
                                                 manualTakeover=False, lastSentAt=None)
    with pytest.raises(ConfigUsageError):
        org.create_codex_record(*args, origin="hmux")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda i: org.append_codex_client_id(*args, str(i)), range(8)))
    org.append_codex_client_id(*args, "1")
    org.rename_codex_record(*args, "y")
    before = path.stat().st_mtime_ns
    row = org.read_codex_record(*args)
    assert row["origin"] == "external" and row["rawTitle"] == "y"
    assert sorted(row["clientIds"]) == list("01234567") and type(row["lastSentAt"]) is int
    assert org.candidate_codex_ids(state, home, tags=["T"], origin="external") == {TID}
    assert org.candidate_codex_ids(state, home, origin="hmux") == set()
    assert path.stat().st_mtime_ns == before
    for bad in ("{", "null", '{"origin":"external","tags":[]}'):
        path.write_text(bad)
        warnings = []
        assert not org.scan_codex_index(state, home, warnings=warnings) and warnings
        assert org.read_codex_record(*args) is None
        with pytest.raises(ValueError):
            org.append_codex_client_id(*args, "new")
        assert path.read_text() == bad


@pytest.mark.parametrize("bad", ["../escape", TID + "/file", TID + "\\file", TID + "\n", TID[:8], "last", None])
def test_invalid_thread_id(tmp_path, bad):
    with pytest.raises(ConfigUsageError):
        org.create_codex_record(tmp_path, tmp_path, bad, origin="hmux")
    assert org.read_codex_record(tmp_path, tmp_path, bad) is None
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name == "nt", reason="requires permission to create symlinks")
@pytest.mark.parametrize("link", ["organization", "codex", "home", "json", "lock"])
def test_never_follow_index_links(tmp_path, link):
    root = tmp_path / "organization" / "codex" / org.codex_home_key(tmp_path)
    leaf = {"organization": root.parent.parent, "codex": root.parent, "home": root,
            "json": root / (TID + ".json"), "lock": root / (TID + ".lock")}[link]
    leaf.parent.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "target"
    if leaf.suffix:
        target.write_text("private")
    else:
        target.mkdir()
    leaf.symlink_to(target)
    with pytest.raises(ConfigUsageError):
        org.create_codex_record(tmp_path, tmp_path, TID, origin="external")
    assert org.read_codex_record(tmp_path, tmp_path, TID) is None
    assert org.scan_codex_index(tmp_path, tmp_path) == {}
    if target.is_dir():
        assert not list(target.iterdir())
    else:
        assert target.read_text() == "private"
