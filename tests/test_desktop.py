"""No test here needs a live release, model, code signing identity or OS GUI."""
from __future__ import annotations

from email.message import Message
import hashlib
from io import BytesIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
import urllib.request
from urllib.response import addinfourl

import pytest

from cantori import __version__, cli
from cantori.web import desktop as d
from cantori.web.actions import Workspace


BODY = b"fixture installer"
DIGEST = hashlib.sha256(BODY).hexdigest()
INSTALLERS = {
    "mac-arm64": "Cantori-mac-arm64.dmg",
    "mac-x64": "Cantori-mac-x64.dmg",
    "win-x64": "Cantori-win-x64-setup.exe",
}


def release(version="2.11.0", target="win-x64", **fields):
    item = dict(name=d.INSTALLERS[target], state="uploaded", size=len(BODY),
                digest="sha256:" + DIGEST, browser_download_url="https://example.invalid/other-app")
    return dict(tag_name="v" + version, assets=[item], **fields)


@pytest.mark.parametrize("target", list(d.INSTALLERS))
def test_highest_stable_native_package(target):
    rows = [release("2.30.0", target, prerelease=True), release("2.12.0", target, draft=True),
            release("2.9.0", target), release("2.11.0", target), release("2.11.0-beta", target),
            dict(tag_name="v3.0.0", assets=[]), {"tag_name": "v3.0.0/../pkg"}, None]
    winner = d.latest(rows, target, "2.8.0")
    assert winner.version == "2.11.0"
    assert winner.url == f"{d.RELEASES}/download/v2.11.0/{d.INSTALLERS[target]}"
    assert d.latest(rows, target, "2.11.0") is None
    assert d.latest(rows, target, "3.0.0") is None


@pytest.mark.parametrize("target,name", INSTALLERS.items())
def test_cantori_updates_use_new_assets_in_renamed_fork(target, name):
    entry = release("1.4.0", target)
    legacy = dict(entry["assets"][0], name=name.replace("Cantori-", "Harness-Mux-"))
    assert d.latest([dict(entry, assets=[legacy])], target, "1.3.2") is None
    entry["assets"].insert(0, legacy)
    update = d.latest([entry], target, "1.3.2")
    assert update.name == name
    assert d.API == "https://api.github.com/repos/Victor-Xiaoyu-Ye/Cantori/releases?per_page=30"
    assert update.url == f"https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/download/v1.4.0/{name}"


@pytest.mark.parametrize("prefix", ["Harness-Mux", "Cantori"])
def test_previous_clients_follow_repository_and_asset_redirects(monkeypatch, tmp_path, prefix):
    # Simulate both generations of pre-rename clients. Only replace the HTTPS
    # transport so urllib still follows every hop through _ReleaseRedirect.
    old_repo = "Victor-Xiaoyu-Ye/harness-mux"
    old_api = f"https://api.github.com/repos/{old_repo}/releases?per_page=30"
    old_releases = f"https://github.com/{old_repo}/releases"
    api = "https://api.github.com/repositories/123/releases?per_page=30"
    name = f"{prefix}-mac-arm64.dmg"
    suffix = f"/download/v999.0.0/{name}"
    package = d.RELEASES + suffix
    asset = "https://release-assets.githubusercontent.com/github-production-release-asset/123/file"
    entry = release("999.0.0", "mac-arm64")
    entry["assets"].append(dict(entry["assets"][0], name="Harness-Mux-mac-arm64.dmg"))
    replies = {
        old_api: (301, api, b""),
        api: (200, None, json.dumps([entry]).encode()),
        old_releases + suffix: (301, package, b""),
        package: (302, asset, b""),
        asset: (200, None, BODY),
    }
    seen = []

    def serve(handler, request):
        seen.append(request.full_url)
        code, location, data = replies[request.full_url]
        headers = Message()
        if location:
            headers["Location"] = location
        reply = addinfourl(BytesIO(data), headers, request.full_url, code)
        reply.msg = "Fixture"
        return reply

    monkeypatch.setattr(d, "API", old_api)
    monkeypatch.setattr(d, "RELEASES", old_releases)
    monkeypatch.setitem(d.INSTALLERS, "mac-arm64", name)
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", serve)
    monkeypatch.setattr(d, "_internet_origin", lambda path, url: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    app = d.Desktop(None)
    app.target = "mac-arm64"
    update = app.dispatch(dict(action="desktop.check"))
    assert update["sha256"] == DIGEST
    result = app.dispatch(dict(action="desktop.download", version=update["version"]))
    saved = Path(result["path"])
    assert saved.name == name and saved.read_bytes() == BODY
    assert seen == list(replies)


def test_full_build_copies_finished_installers_and_hashes_both_names(tmp_path, monkeypatch, capsys):
    # Exercise only packaging of the release files, without downloading runtimes.
    directory = Path(__file__).resolve().parents[1] / "desktop"
    monkeypatch.syspath_prepend(str(directory))
    build = runpy.run_path(str(directory / "build.py"))
    assert build["APP"] == "Cantori"
    assert build["WIN_SETUP"] == INSTALLERS["win-x64"]
    installers = [tmp_path / name for name in INSTALLERS.values()]
    for path in installers:
        path.write_bytes(BODY + path.name.encode("ascii"))

    build["finish"](tmp_path, installers[:1], all_targets=False)
    assert set(tmp_path.iterdir()) == set(installers)
    capsys.readouterr()
    build["finish"](tmp_path, installers, all_targets=True)
    manifest = tmp_path / "Desktop-SHA256SUMS.txt"
    lines = manifest.read_text(encoding="ascii").splitlines()
    assert lines == capsys.readouterr().out.splitlines()
    assert len(lines) == 6
    expected = {manifest}
    for path in installers:
        legacy = path.with_name(path.name.replace("Cantori-", "Harness-Mux-"))
        expected.update([path, legacy])
        assert legacy.read_bytes() == path.read_bytes()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert f"{digest}  {path.name}" in lines
        assert f"{digest}  {legacy.name}" in lines
    assert set(tmp_path.iterdir()) == expected


@pytest.mark.parametrize("change", [{"digest": None}, {"digest": "sha256:ab"}, {"size": 0},
                                    {"size": 10**10}, {"state": "starter"}])
def test_invalid_download_metadata(change):
    entry = release()
    entry["assets"][0].update(change)
    with pytest.raises(ValueError):
        d.latest([entry], "win-x64", "0.9.0")


@pytest.mark.parametrize("data", [b"x" * len(BODY), BODY[:-1], BODY + b"more"])
def test_bad_download_is_never_saved(monkeypatch, tmp_path, data):
    monkeypatch.setattr(d, "_open", lambda url: BytesIO(data))
    update = d.latest([release()], "win-x64", "0.9.0")
    with pytest.raises(ValueError):
        d.download(update, tmp_path, lambda n: None)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(sys.platform != "darwin", reason="requires macOS extended attributes")
def test_mac_download_retains_quarantine_after_rename(monkeypatch, tmp_path):
    monkeypatch.setattr(d, "_open", lambda url: BytesIO(BODY))
    update = d.latest([release(target="mac-arm64")], "mac-arm64", "0.9.0")
    path = d.download(update, tmp_path / "用户 下载", lambda n: None)
    assert path.read_bytes() == BODY
    marker = subprocess.check_output(["/usr/bin/xattr", "-p", "com.apple.quarantine", str(path)])
    assert marker.startswith(b"0081;") and b";Cantori;" in marker


def test_marker_failure_removes_partial_download(monkeypatch, tmp_path):
    def cannot_mark(path, url):
        raise OSError("cannot write origin")

    monkeypatch.setattr(d, "_open", lambda url: BytesIO(BODY))
    monkeypatch.setattr(d, "_internet_origin", cannot_mark)
    update = d.latest([release()], "win-x64", "0.9.0")
    with pytest.raises(OSError):
        d.download(update, tmp_path, lambda n: None)
    assert list(tmp_path.iterdir()) == []


def test_release_origin_is_pinned():
    redirect = d._ReleaseRedirect()
    for bad in ("http://github.com/proj", "https://github.com.example.com/",
                "https://someuser@github.com/", "https://victor-xiaoyu-ye.github.io/Cantori/",
                "file:///local/file"):
        with pytest.raises(ValueError):
            redirect.redirect_request(None, None, 302, "Location", {}, bad)


def test_browser_has_no_desktop_actions(tmp_path, monkeypatch):
    args = cli.parser().parse_args(["--state-dir", str(tmp_path), "web", "--no-open"])
    workspace = Workspace(args, tmp_path / "web")
    monkeypatch.setattr(workspace, "cli", lambda *args: {"drivers": {}})
    assert "desktop" not in workspace.dispatch({"action": "init"})
    with pytest.raises(ValueError, match="Unknown action"):
        workspace.dispatch({"action": "desktop.check"})


def test_no_startup_check_and_no_browser_control_over_destinations(tmp_path, monkeypatch):
    app = d.Desktop(SimpleNamespace(dispatch=lambda payload: {"test": True}))
    app.target = "mac-x64"
    api = app.dispatch
    opened, marked, urls = [], [], []
    entry = release("999.1.0", app.target)

    def fake(url):
        urls.append(url)
        return BytesIO(json.dumps([entry]).encode() if url == d.API else BODY)

    monkeypatch.setattr(d, "_open", fake)
    monkeypatch.setattr(d, "_internet_origin", lambda path, url: marked.append((path, url)))
    monkeypatch.setattr(d.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert api(dict(action="init"))["desktop"] == {"target": "mac-x64", "version": __version__}
    assert not urls
    with pytest.raises(RuntimeError):
        api(dict(action="desktop.download", version="999.1.0"))
    info = api(dict(action="desktop.check", repo="elsewhere", target="win-x64"))
    assert info == {"version": "999.1.0", "size": len(BODY), "sha256": DIGEST}
    with pytest.raises(RuntimeError):
        api(dict(action="desktop.download", version="1.0.0"))
    result = api(dict(action="desktop.download", version="999.1.0", url="http://elsewhere", path="../outside"))
    saved = Path(result["path"])
    assert saved.read_bytes() == BODY
    assert saved.parent.name.startswith("Cantori 999.1.0 ")
    assert saved.name == d.INSTALLERS["mac-x64"] and saved.parent.parent == tmp_path / "Downloads"
    assert urls == [d.API, f"{d.RELEASES}/download/v999.1.0/{saved.name}"]
    assert marked == [(saved.with_name(saved.name + ".part"), urls[-1])]
    assert api(dict(action="desktop.progress"))["received"] == len(BODY)
    assert opened == []
    api(dict(action="desktop.releases", url="https://example.invalid"))
    assert opened == [d.RELEASES]
