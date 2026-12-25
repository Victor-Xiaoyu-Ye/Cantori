"""Tests for explicit `cantori upgrade` (SHA-256 verification, safe extraction, offline & remote push)."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import unittest
import venv
from unittest.mock import AsyncMock, MagicMock, patch
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cantori import upgrade as upg
from cantori.cli import main as cli_main
from cantori.nodes import NodeSpec


def _make_fake_bundle_source(base_dir: Path, version: str = "9.9.9") -> Path:
    """Create a minimal installable cantori source tree matching scripts/install.py FILES."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("hmux_inst_test", ROOT / "scripts/install.py")
    inst = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inst)

    src = base_dir / f"cantori-v{version}"
    src.mkdir(parents=True, exist_ok=True)
    for rel in inst.FILES:
        dst = src / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel.startswith("scripts/"):
            shutil.copy2(ROOT / rel, dst)
        else:
            dst.write_text("fixture\n", encoding="utf-8")
    (src / "pyproject.toml").write_text(
        f'[project]\nname = "cantori"\nversion = "{version}"\n'
        'dependencies = ["websockets>=14,<17", "wsproto>=1.2,<2", "psutil>=6,<8", "PyYAML>=6,<7"]\n',
        encoding="utf-8",
    )
    shutil.copytree(ROOT / "src/cantori", src / "src/cantori")
    (src / "src/cantori/__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    for skill in inst.ALL_SKILLS:
        sdir = src / "skills" / skill
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(f"# {skill}\n", encoding="utf-8")
    return src


def _pack_tar_gz(src_dir: Path, out_path: Path) -> str:
    with tarfile.open(out_path, "w:gz") as tf:
        tf.add(src_dir, arcname=src_dir.name)
    return upg.sha256_file(out_path)


def _pack_zip(src_dir: Path, out_path: Path) -> str:
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(src_dir.rglob("*")):
            if path.is_file():
                zf.write(path, arcname=str(Path(src_dir.name) / path.relative_to(src_dir)))
    return upg.sha256_file(out_path)


def _make_fake_wheel(out_path: Path, version: str = "9.9.9", name: str = "cantori") -> str:
    with zipfile.ZipFile(out_path, "w") as zf:
        zf.writestr(
            f"cantori-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\n",
        )
        zf.writestr("cantori/__init__.py", f'__version__ = "{version}"\n')
    return upg.sha256_file(out_path)


class TestVersionAndChecksums:
    def test_version_normalization_and_compare(self):
        assert upg.normalize_version("0.8.1") == ("0.8.1", "v0.8.1")
        assert upg.normalize_version("v0.8.1-rc.1") == ("0.8.1-rc.1", "v0.8.1-rc.1")
        assert upg.compare_versions("0.8.0", "0.8.1") == -1
        assert upg.compare_versions("0.8.1", "0.10.0") == -1
        assert upg.compare_versions("0.8.1-rc.1", "0.8.1") == -1
        assert upg.compare_versions("0.8.1", "0.8.1") == 0
        assert upg.compare_versions("0.9.0", "0.8.1") == 1
        with pytest.raises(upg.UpgradeUsageError):
            upg.normalize_version("not-a-version")
        with pytest.raises(upg.UpgradeUsageError):
            upg.validate_repo("bad repo/name/extra")
        with pytest.raises(upg.UpgradeUsageError):
            upg.validate_sha256("short")

    def test_parse_sha256sums_strict(self):
        h1 = "a" * 64
        h2 = "b" * 64
        parsed = upg.parse_sha256sums(f"{h1}  cantori-v0.8.1-bundle.tar.gz\n{h2} *cantori-0.8.1-py3-none-any.whl\n")
        assert parsed == {
            "cantori-v0.8.1-bundle.tar.gz": h1,
            "cantori-0.8.1-py3-none-any.whl": h2,
        }
        with pytest.raises(upg.UpgradeError, match="Malformed"):
            upg.parse_sha256sums("not-a-valid-line\n")
        with pytest.raises(upg.UpgradeError, match="Conflicting"):
            upg.parse_sha256sums(f"{h1}  dup.tar.gz\n{h2}  dup.tar.gz\n")
        with pytest.raises(upg.UpgradeError, match="no checksum"):
            upg.parse_sha256sums("# comment only\n")


class TestSafeExtraction:
    def test_rejects_tar_traversal_and_symlinks(self, tmp_path):
        bad_trav = tmp_path / "trav.tar.gz"
        with tarfile.open(bad_trav, "w:gz") as tf:
            info = tarfile.TarInfo("../escape.txt")
            data = b"pwn"
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        with pytest.raises(upg.UpgradeError, match="traversal"):
            upg.safe_extract_archive(bad_trav, tmp_path / "out1")

        bad_sym = tmp_path / "sym.tar.gz"
        with tarfile.open(bad_sym, "w:gz") as tf:
            info = tarfile.TarInfo("cantori-v1.0.0/link")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            tf.addfile(info)
        with pytest.raises(upg.UpgradeError, match="link"):
            upg.safe_extract_archive(bad_sym, tmp_path / "out2")

    def test_rejects_zip_traversal_and_symlinks(self, tmp_path):
        bad_zip = tmp_path / "trav.zip"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("../../escape.txt", "pwn")
        with pytest.raises(upg.UpgradeError, match="traversal"):
            upg.safe_extract_archive(bad_zip, tmp_path / "out1")

        sym_zip = tmp_path / "sym.zip"
        with zipfile.ZipFile(sym_zip, "w") as zf:
            zi = zipfile.ZipInfo("cantori-v1.0.0/link")
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, "/etc/passwd")
        with pytest.raises(upg.UpgradeError, match="symlink"):
            upg.safe_extract_archive(sym_zip, tmp_path / "out2")


class TestOfflineAndGitHubUpgrade:
    @pytest.mark.parametrize("extension", ["tar.gz", "zip"])
    def test_cantori_release_uses_canonical_repository_and_artifacts(self, monkeypatch, extension):
        base = "https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/download/v1.5.0"
        bundle = f"cantori-v1.5.0-bundle.{extension}"
        wheel = "cantori-1.5.0-py3-none-any.whl"
        names = [bundle, wheel, "SHA256SUMS.txt", "Desktop-SHA256SUMS.txt", "cantori-1.5.0.tar.gz"]
        raw = {"tag_name": "v1.5.0", "assets": [
            {"name": name, "browser_download_url": f"{base}/{name}"} for name in names
        ]}

        def get(request, *, timeout):
            assert request.full_url == "https://api.github.com/repos/Victor-Xiaoyu-Ye/Cantori/releases/latest"
            return io.BytesIO(json.dumps(raw).encode())

        monkeypatch.setattr(upg, "_open_https", get)
        metadata = upg.fetch_release_metadata()
        selected = upg._select_release_assets(metadata, need_bundle=True, need_wheel=True)
        assert selected["bundle"]["name"] == bundle
        assert selected["wheel"]["name"] == wheel
        assert selected["checksums"]["name"] == "SHA256SUMS.txt"
        del metadata["assets"][wheel]
        metadata["assets"]["cantori-0.9.2-py3-none-any.whl"] = {"name": "wrong-version"}
        with pytest.raises(upg.UpgradeError, match="cantori-1.5.0"):
            upg._select_release_assets(metadata, need_bundle=False, need_wheel=True)
        del metadata["assets"]["SHA256SUMS.txt"]
        with pytest.raises(upg.UpgradeError, match="SHA256SUMS.txt"):
            upg._select_release_assets(metadata, need_bundle=True, need_wheel=False)

    def test_previous_wheel_probe_and_new_distribution_precedence(self, tmp_path):
        env = tmp_path / "venv"
        venv.EnvBuilder(with_pip=False).create(env)
        python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        site = Path(subprocess.check_output(
            [python, "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], text=True,
        ).strip())
        for name, version in (("harness-mux", "1.3.2"), ("cantori", "1.5.0")):
            module = name.replace("-", "_")
            dist = site / f"{module}-{version}.dist-info"
            dist.mkdir()
            (dist / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n", encoding="utf-8")
            if name == "harness-mux":
                marker = dist / "direct_url.json"
                marker.write_text('{"dir_info":{"editable":true}}', encoding="utf-8")
                assert upg._probe_wheel_python(python) == (False, None)
                marker.unlink()
            (site / f"{module}.py").write_text("raise ImportError", encoding="utf-8")
            assert upg._probe_wheel_python(python) == (True, version)

    @pytest.mark.skipif(os.name == "nt", reason="POSIX launcher scripts")
    def test_prefer_cantori_shim_unless_hmux_explicit(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setenv("PATH", str(tmp_path))
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda _: (True, "1.4.0"))
        for name, module in (("hmux", "harness_mux"), ("cantori", "cantori")):
            script = tmp_path / name
            script.write_text(f"#!/opt/{name}/python\nfrom {module}.cli import main\n", encoding="utf-8")
            script.chmod(0o755)
            assert upg._detect_shim_wheel_python() == (str(script), f"/opt/{name}/python")
        assert upg._detect_shim_wheel_python(["hmux"]) == (str(tmp_path / "hmux"), "/opt/hmux/python")

    def test_offline_bundle_check_dry_run_apply_and_backup(self, tmp_path, monkeypatch):
        src = _make_fake_bundle_source(tmp_path / "build", version="1.0.1")
        bundle = tmp_path / "cantori-v1.0.1-bundle.tar.gz"
        digest = _pack_tar_gz(src, bundle)
        (tmp_path / "SHA256SUMS.txt").write_text(f"{digest}  {bundle.name}\n", encoding="utf-8")

        homes = {
            "codex": tmp_path / "home_codex",
            "claude": tmp_path / "home_claude",
            "gemini": tmp_path / "home_gemini",
            "pi": tmp_path / "home_pi",
            "dsh": tmp_path / "home_dsh",
        }
        # Pre-seed codex & gemini tool-sources so auto-detection picks only those two!
        for k in ("codex", "gemini"):
            existing = homes[k] / "tool-sources" / "cantori"
            existing.mkdir(parents=True)
            (existing / "MARKER.txt").write_text("old-version\n", encoding="utf-8")

        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: (None, None))
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (False, None))

        # 1. --check
        chk = upg.run_local_upgrade(check_only=True, from_file=bundle, home_overrides=homes)
        assert chk["status"] == "update_available"
        assert chk["targetVersion"] == "1.0.1"
        assert chk["checksum"]["verified"] is True
        assert chk["detectedInstallation"]["toolSourcesTargets"] == ["codex", "gemini"]

        # 2. --dry-run
        dry = upg.run_local_upgrade(dry_run=True, from_file=bundle, skip_deps=True, home_overrides=homes)
        assert dry["status"] == "dry_run"
        assert dry["mode"] == "tool-sources"
        assert dry["targets"] == ["codex", "gemini"]
        assert (homes["codex"] / "tool-sources" / "cantori" / "MARKER.txt").is_file()

        # 3. Apply upgrade
        res = upg.run_local_upgrade(from_file=bundle, skip_deps=True, home_overrides=homes, accept_breaking=True)
        assert res["status"] == "upgraded"
        assert res["newVersion"] == "1.0.1"
        assert res["mode"] == "tool-sources"
        installed = res["toolSources"]["installed"]
        assert len(installed) == 2
        for item in installed:
            assert item["backup"] is not None
            assert Path(item["backup"]).is_dir()
            meta = json.loads((Path(item["path"]) / "BUILD_META.json").read_text(encoding="utf-8"))
            assert meta["version"] == "1.0.1"
        # Uninstalled homes were not created!
        assert not (homes["claude"] / "tool-sources" / "cantori").exists()
        assert not (homes["pi"] / "tool-sources" / "cantori").exists()

    def test_offline_zip_checksum_mismatch_aborts(self, tmp_path, monkeypatch):
        src = _make_fake_bundle_source(tmp_path / "build", version="9.9.9")
        bundle = tmp_path / "cantori-v9.9.9-bundle.zip"
        _pack_zip(src, bundle)
        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: (None, None))
        with pytest.raises(upg.UpgradeError, match="SHA-256 verification failed"):
            upg.run_local_upgrade(
                from_file=bundle,
                expected_sha256="0" * 64,
                mode="tool-sources",
                target="both",
                skip_deps=True,
            )

    def test_up_to_date_and_downgrade_guards(self, tmp_path, monkeypatch):
        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: (None, None))
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (False, None))
        homes = {k: tmp_path / k for k in ("codex", "claude", "gemini", "pi", "dsh")}
        ts = homes["codex"] / "tool-sources" / "cantori"
        ts.mkdir(parents=True)
        (ts / "BUILD_META.json").write_text(json.dumps({"version": upg.__version__}), encoding="utf-8")

        same_src = _make_fake_bundle_source(tmp_path / "same", version=upg.__version__)
        same_res = upg.run_local_upgrade(from_file=same_src, home_overrides=homes, skip_deps=True)
        assert same_res["status"] == "up_to_date"

        old_src = _make_fake_bundle_source(tmp_path / "old", version="0.1.0")
        with pytest.raises(upg.UpgradeUsageError, match="downgrade"):
            upg.run_local_upgrade(from_file=old_src, home_overrides=homes, skip_deps=True)

        with pytest.raises(upg.UpgradeUsageError, match="directory"):
            upg.run_local_upgrade(from_file=same_src, expected_sha256="a" * 64, home_overrides=homes, skip_deps=True)

    def test_github_release_both_mode_verifies_sha256_and_upgrades_both(self, tmp_path, monkeypatch):
        src = _make_fake_bundle_source(tmp_path / "build", version="0.10.9")
        bundle = tmp_path / "cantori-v0.10.9-bundle.tar.gz"
        b_sha = _pack_tar_gz(src, bundle)
        wheel = tmp_path / "cantori-0.10.9-py3-none-any.whl"
        w_sha = _make_fake_wheel(wheel, version="0.10.9")
        sums_bytes = f"{b_sha}  {bundle.name}\n{w_sha}  {wheel.name}\n".encode("utf-8")

        fake_release = {
            "repo": "Victor-Xiaoyu-Ye/Cantori",
            "tag": "v0.10.9",
            "version": "0.10.9",
            "name": "v0.10.9",
            "url": "https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/tag/v0.10.9",
            "publishedAt": "2026-12-09T00:00:00Z",
            "prerelease": False,
            "assets": {
                "SHA256SUMS.txt": {"name": "SHA256SUMS.txt", "url": "https://example.invalid/SHA256SUMS.txt", "size": len(sums_bytes)},
                bundle.name: {"name": bundle.name, "url": f"https://example.invalid/{bundle.name}", "size": bundle.stat().st_size},
                wheel.name: {"name": wheel.name, "url": f"https://example.invalid/{wheel.name}", "size": wheel.stat().st_size},
            },
        }
        url_map = {
            "https://example.invalid/SHA256SUMS.txt": sums_bytes,
            f"https://example.invalid/{bundle.name}": bundle.read_bytes(),
            f"https://example.invalid/{wheel.name}": wheel.read_bytes(),
        }

        class _FakeResp:
            def __init__(self, data: bytes):
                self._buf = io.BytesIO(data)
            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        homes = {k: tmp_path / k for k in ("codex", "claude", "gemini", "pi", "dsh")}
        (homes["codex"] / "tool-sources" / "cantori").mkdir(parents=True)
        (homes["claude"] / "tool-sources" / "cantori").mkdir(parents=True)

        monkeypatch.setattr(upg, "fetch_release_metadata", lambda **kw: fake_release)
        monkeypatch.setattr(upg, "_open_https", lambda req, timeout=60: _FakeResp(url_map[req.full_url]))
        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: ("/fake/hmux", "/fake/venv/bin/python"))
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (True, "0.8.0"))

        wheel_calls = []
        def _fake_wheel_upgrade(path, *, wheel_python, expected_version, skip_deps, force=False):
            wheel_calls.append((path.name, wheel_python, expected_version, skip_deps, force))
            return {
                "python": wheel_python,
                "artifact": path.name,
                "verifiedVersion": expected_version,
                "websocketsVersion": "16.0",
                "dependencies": "enforced",
            }
        monkeypatch.setattr(upg, "_run_wheel_upgrade", _fake_wheel_upgrade)

        res = upg.run_local_upgrade(skip_deps=True, home_overrides=homes)
        assert res["status"] == "upgraded"
        assert res["mode"] == "both"
        assert res["verifiedSha256"][bundle.name] == b_sha
        assert res["verifiedSha256"][wheel.name] == w_sha
        assert len(res["toolSources"]["installed"]) == 2
        assert wheel_calls == [(wheel.name, "/fake/venv/bin/python", "0.10.9", True, False)]

    def test_run_py_fast_path_skips_psutil_import(self, tmp_path):
        """Windows DLL-lock guard: `scripts/run.py upgrade` must not import psutil."""
        src = _make_fake_bundle_source(tmp_path / "build", version="9.9.9")
        bundle = tmp_path / "cantori-v9.9.9-bundle.tar.gz"
        _pack_tar_gz(src, bundle)
        code = (
            "import sys, runpy\n"
            f"sys.argv = ['run.py', 'upgrade', '--check', '--from-file', {str(bundle)!r}]\n"
            "try:\n"
            f"    runpy.run_path({str(ROOT / 'scripts/run.py')!r}, run_name='__main__')\n"
            "except SystemExit as e:\n"
            "    assert e.code == 0, e.code\n"
            "assert 'psutil' not in sys.modules, 'psutil must not be imported during local upgrade!'\n"
        )
        proc = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        parsed = json.loads(proc.stdout)
        assert parsed["status"] == "update_available"
        assert parsed["targetVersion"] == "9.9.9"


class TestRemotePushUpgrade:
    def test_remote_check_and_push_upgrade(self, tmp_path, monkeypatch):
        import asyncio

        src = _make_fake_bundle_source(tmp_path / "build", version="9.9.9")
        bundle = tmp_path / "cantori-v9.9.9-bundle.tar.gz"
        b_sha = _pack_tar_gz(src, bundle)

        spec = NodeSpec(name="mac-local", transport="ssh", target="mac-local", remote_os="posix")
        fake_ping = {"version": "0.8.0", "os": "darwin", "node": "KangpingdeMacBook-Neo"}

        async def _run():
            with patch("cantori.rpc.SshTransport.call", new=AsyncMock(return_value=fake_ping)):
                chk = await upg.run_remote_push_upgrade(spec, check_only=True, from_file=bundle)
                assert chk["status"] == "update_available"
                assert chk["node"] == "mac-local"
                assert chk["currentVersion"] == "0.8.0"
                assert chk["targetVersion"] == "9.9.9"

                fake_proc = MagicMock(
                    returncode=0,
                    stdout=json.dumps({"ok": True, "result": {"status": "upgraded", "newVersion": "9.9.9"}}).encode("utf-8"),
                    stderr=b"",
                )
                captured = {}
                def _fake_run(argv, input=None, capture_output=True, timeout=120):
                    captured["argv"] = argv
                    captured["wire"] = json.loads(input.decode("utf-8"))
                    return fake_proc

                monkeypatch.setattr(upg.subprocess, "run", _fake_run)
                pushed = await upg.run_remote_push_upgrade(spec, from_file=bundle, skip_deps=True, accept_breaking=True)
                assert pushed["status"] == "upgraded"
                assert pushed["node"] == "mac-local"
                assert pushed["bundleSha256"] == b_sha
                assert captured["wire"]["bundle"]["sha256"] == b_sha
                assert captured["wire"]["skipDeps"] is True
                assert captured["wire"]["acceptBreaking"] is True
                assert captured["wire"]["extraShimPaths"] == ["hmux"]

        asyncio.run(_run())

    def test_cli_rejects_node_all_for_upgrade(self, capsys):
        rc = cli_main(["--node", "all", "upgrade", "--check"])
        assert rc == 2
        err = json.loads(capsys.readouterr().err)
        assert "--node all" in err["error"]


class TestAuditRegressions:
    def test_https_redirect_handler_blocks_http_and_strips_auth_cross_origin(self):
        from urllib.request import Request

        handler = upg._SafeHttpsRedirectHandler()
        orig = Request(
            "https://api.github.com/repos/Victor-Xiaoyu-Ye/Cantori/releases/latest",
            headers={"Authorization": "Bearer secret-token", "Accept": "application/json"},
        )
        # Cross-origin HTTPS redirect strips Authorization
        redirected = handler.redirect_request(
            orig, None, 302, "Found", {}, "https://objects.githubusercontent.com/asset.tar.gz"
        )
        assert redirected is not None
        assert redirected.get_header("Authorization") is None
        assert all(k.lower() != "authorization" for k in redirected.headers)
        assert all(k.lower() != "authorization" for k in redirected.unredirected_hdrs)

        # Same-origin HTTPS redirect keeps Authorization
        same_origin = handler.redirect_request(
            orig, None, 302, "Found", {}, "https://api.github.com/repositories/123/releases/latest"
        )
        assert same_origin is not None
        assert same_origin.get_header("Authorization") == "Bearer secret-token"

        # Downgrade redirect to HTTP is blocked
        with pytest.raises(upg.UpgradeError, match="non-HTTPS"):
            handler.redirect_request(orig, None, 302, "Found", {}, "http://objects.githubusercontent.com/asset.tar.gz")

    def test_pep440_and_semver_prerelease_equivalence(self):
        assert upg.compare_versions("0.8.1-rc.1", "0.8.1rc1") == 0
        assert upg.compare_versions("v0.8.1-rc.1", "0.8.1rc1") == 0
        assert upg.compare_versions("0.8.1rc1", "0.8.1") == -1
        assert upg.compare_versions("0.8.1a1", "0.8.1-beta.1") == -1

    def test_dual_install_target_version_skew_and_downgrade_guard(self, tmp_path, monkeypatch):
        monkeypatch.setattr(upg, "__version__", "1.0.0")
        src = _make_fake_bundle_source(tmp_path / "build", version=upg.__version__)
        bundle = tmp_path / f"cantori-v{upg.__version__}-bundle.tar.gz"
        digest = _pack_tar_gz(src, bundle)
        (tmp_path / "SHA256SUMS.txt").write_text(f"{digest}  {bundle.name}\n", encoding="utf-8")

        homes = {k: tmp_path / k for k in ("codex", "claude", "gemini", "pi", "dsh")}
        ts = homes["codex"] / "tool-sources" / "cantori"
        ts.mkdir(parents=True)
        # tool-sources is OLDER (0.8.0) even though launcher/wheel is already at current __version__!
        (ts / "BUILD_META.json").write_text(json.dumps({"version": "0.8.0"}), encoding="utf-8")

        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: ("/fake/hmux", "/fake/venv/python"))
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (True, upg.__version__))

        # Should NOT return up_to_date; must upgrade stale tool-sources while skipping already-current wheel!
        res = upg.run_local_upgrade(from_file=bundle, skip_deps=True, home_overrides=homes, accept_breaking=True)
        assert res["status"] == "upgraded"
        assert res["previousVersion"] == "0.8.0"
        assert res["toolSources"] is not None
        assert res["wheel"] is None
        meta = json.loads((ts / "BUILD_META.json").read_text(encoding="utf-8"))
        assert meta["version"] == upg.__version__

        # Now wheel is newer (9.0.0) while tool-sources is current: upgrading to 0.9.0 must refuse downgrade!
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (True, "9.0.0"))
        mid_src = _make_fake_bundle_source(tmp_path / "mid", version="0.9.0")
        with pytest.raises(upg.UpgradeUsageError, match="Refusing to downgrade"):
            upg.run_local_upgrade(from_file=mid_src, skip_deps=True, home_overrides=homes)

    def test_sibling_sums_missing_entry_errors_and_unverified_sibling_wheel_ignored(self, tmp_path, monkeypatch):
        src = _make_fake_bundle_source(tmp_path / "build", version="9.9.9")
        bundle = tmp_path / "cantori-v9.9.9-bundle.tar.gz"
        _pack_tar_gz(src, bundle)
        # Sibling SHA256SUMS.txt exists but lacks bundle.name -> must fail instead of falling back!
        (tmp_path / "SHA256SUMS.txt").write_text(f"{'a' * 64}  other-file.tar.gz\n", encoding="utf-8")
        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: (None, None))
        with pytest.raises(upg.UpgradeError, match="does not contain an entry"):
            upg.run_local_upgrade(from_file=bundle, mode="tool-sources", target="codex", skip_deps=True)

    def test_build_install_argv_preserves_claude_config_dir_and_custom_gemini_home(self, tmp_path, monkeypatch):
        custom_claude = tmp_path / "my-claude"
        custom_gemini = tmp_path / "my-gemini"
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom_claude))
        argv = upg._build_install_argv(
            ROOT / "scripts/install.py",
            ROOT,
            ["codex", "claude", "gemini", "pi", "dsh"],
            python_exe=sys.executable,
            skip_deps=True,
            home_overrides={"gemini": custom_gemini},
        )
        assert "--claude-home" in argv
        assert argv[argv.index("--claude-home") + 1] == str(custom_claude.resolve())
        # Must NOT use `--target all` when gemini home differs from default adapter home!
        assert "--target" in argv and argv[argv.index("--target") + 1] == "both"
        assert str(custom_gemini.resolve()) in argv

    def test_run_py_fast_path_handles_leading_global_flags(self, tmp_path):
        src = _make_fake_bundle_source(tmp_path / "build", version="9.9.9")
        bundle = tmp_path / "cantori-v9.9.9-bundle.tar.gz"
        _pack_tar_gz(src, bundle)
        code = (
            "import sys, runpy\n"
            f"sys.argv = ['run.py', '--config-file', '/tmp/nonexistent.json', '--node', 'local', 'upgrade', '--check', '--from-file', {str(bundle)!r}]\n"
            "try:\n"
            f"    runpy.run_path({str(ROOT / 'scripts/run.py')!r}, run_name='__main__')\n"
            "except SystemExit as e:\n"
            "    assert e.code == 0, e.code\n"
            "assert 'psutil' not in sys.modules, 'psutil must not be imported on local upgrade with leading flags!'\n"
        )
        proc = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert json.loads(proc.stdout)["targetVersion"] == "9.9.9"

    def test_infer_remote_python_command_env_shebang_and_windows_quoted_path(self):
        # Windows quoted python path with spaces
        win_spec = NodeSpec(
            name="win",
            transport="ssh",
            target="win",
            remote_os="windows",
            remote_command='"C:\\Program Files\\Python 311\\python.exe" "C:\\Users\\a\\run.py"',
        )
        cmd, shims = upg._infer_remote_python_command(win_spec, "windows")
        assert cmd.startswith('"C:\\Program Files\\Python 311\\python.exe" -I -B -c ')
        assert shims == []

        # POSIX custom launcher path passed as extra_shim and inspected before PATH hmux; handles `env` shebang
        posix_spec = NodeSpec(
            name="mac",
            transport="ssh",
            target="mac",
            remote_os="posix",
            remote_command="/opt/hmux-venv/bin/hmux",
        )
        cmd_p, shims_p = upg._infer_remote_python_command(posix_spec, "posix")
        assert shims_p == ["/opt/hmux-venv/bin/hmux"]
        assert "/opt/hmux-venv/bin/hmux" in cmd_p
        assert "env)" in cmd_p

    def test_remote_push_rejects_mismatched_bundle_version_and_handles_timeout(self, tmp_path, monkeypatch):
        import asyncio

        # Bundle internally claims 0.1.0 while GitHub release tag says v9.9.9 -> must reject before SSH!
        bad_src = _make_fake_bundle_source(tmp_path / "bad", version="0.1.0")
        bad_bundle = tmp_path / "cantori-v9.9.9-bundle.tar.gz"
        b_sha = _pack_tar_gz(bad_src, bad_bundle)
        sums_bytes = f"{b_sha}  {bad_bundle.name}\n".encode("utf-8")

        fake_release = {
            "repo": "Victor-Xiaoyu-Ye/Cantori",
            "tag": "v9.9.9",
            "version": "9.9.9",
            "name": "v9.9.9",
            "url": "https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/tag/v9.9.9",
            "publishedAt": "2026-12-09T00:00:00Z",
            "prerelease": False,
            "assets": {
                "SHA256SUMS.txt": {"name": "SHA256SUMS.txt", "url": "https://example.invalid/SHA256SUMS.txt", "size": len(sums_bytes)},
                bad_bundle.name: {"name": bad_bundle.name, "url": f"https://example.invalid/{bad_bundle.name}", "size": bad_bundle.stat().st_size},
            },
        }
        url_map = {
            "https://example.invalid/SHA256SUMS.txt": sums_bytes,
            f"https://example.invalid/{bad_bundle.name}": bad_bundle.read_bytes(),
        }

        class _FakeResp:
            def __init__(self, data: bytes):
                self._buf = io.BytesIO(data)
            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        spec = NodeSpec(name="mac-local", transport="ssh", target="mac-local", remote_os="posix")
        fake_ping = {"version": "0.8.0", "os": "darwin", "node": "KangpingdeMacBook-Neo"}

        monkeypatch.setattr(upg, "fetch_release_metadata", lambda **kw: fake_release)
        monkeypatch.setattr(upg, "_open_https", lambda req, timeout=60: _FakeResp(url_map[req.full_url]))

        async def _check_mismatch():
            with patch("cantori.rpc.SshTransport.call", new=AsyncMock(return_value=fake_ping)):
                with pytest.raises(upg.UpgradeError, match="Bundle version mismatch"):
                    await upg.run_remote_push_upgrade(spec, accept_breaking=True)

        asyncio.run(_check_mismatch())

        # TimeoutExpired on SSH push -> structured UpgradeError noting unknown remote state
        good_src = _make_fake_bundle_source(tmp_path / "good", version="9.9.9")
        good_bundle = tmp_path / "cantori-v9.9.9-good.tar.gz"
        _pack_tar_gz(good_src, good_bundle)

        def _timeout_run(*a, **kw):
            raise subprocess.TimeoutExpired(cmd=["ssh"], timeout=120)

        monkeypatch.setattr(upg.subprocess, "run", _timeout_run)

        async def _check_timeout():
            with patch("cantori.rpc.SshTransport.call", new=AsyncMock(return_value=fake_ping)):
                with pytest.raises(upg.UpgradeError, match="outcome is unknown"):
                    await upg.run_remote_push_upgrade(spec, from_file=good_bundle, accept_breaking=True)

        asyncio.run(_check_timeout())

    @pytest.mark.parametrize("launcher", ["cantori", "hmux"])
    def test_windows_exe_lock_detects_pip_stripped_argv(self, tmp_path, monkeypatch, launcher):
        fake_py = tmp_path / "python.exe"
        fake_py.write_text("", encoding="utf-8")
        fake_exe = tmp_path / (launcher + ".exe")
        fake_exe.write_text("", encoding="utf-8")

        monkeypatch.setattr(upg.sys, "platform", "win32")
        monkeypatch.setattr(upg.sys, "executable", str(fake_py))
        # Simulate pip console_script stripping `.exe` from sys.argv[0]
        monkeypatch.setattr(upg.sys, "argv", [str(tmp_path / launcher), "upgrade"])
        monkeypatch.setattr(upg.sys, "orig_argv", [str(fake_exe), "upgrade"], raising=False)
        with pytest.raises(upg.UpgradeError, match="locks the executable"):
            upg._check_windows_wheel_exe_lock(str(fake_py))

    def test_windows_venv_exe_and_posix_pip_sh_shim_detection(self, tmp_path, monkeypatch):
        win_venv = NodeSpec(
            name="win",
            transport="ssh",
            target="win",
            remote_os="windows",
            remote_command=r"C:\my venv\Scripts\hmux.exe",
        )
        cmd, shims = upg._infer_remote_python_command(win_venv, "windows")
        assert r'if exist "C:\my venv\Scripts\python.exe"' in cmd
        assert shims == [r"C:\my venv\Scripts\hmux.exe"]

        # POSIX pip `#!/bin/sh` + `'''exec'` launcher with space in venv path (POSIX-only branch)
        if upg.os.name != "nt":
            shim_file = tmp_path / "hmux"
            shim_file.write_text(
                "#!/bin/sh\n"
                "'''exec' '/opt/my venv/bin/python3.12' \"$0\" \"$@\"\n"
                "' '''\n"
                "from cantori.cli import main\n",
                encoding="utf-8",
            )
            monkeypatch.setattr(upg, "_probe_wheel_python", lambda p: (str(p) == "/opt/my venv/bin/python3.12", "0.8.0"))
            shim_str, py_str, ver = upg._inspect_shim_file(shim_file)
            assert shim_str == str(shim_file)
            assert py_str == "/opt/my venv/bin/python3.12"
            assert ver == "0.8.0"

    def test_remote_push_rejects_pre_081_bundle_and_preserves_unverified_checksum_status(self, tmp_path, monkeypatch):
        import asyncio

        spec = NodeSpec(name="mac-local", transport="ssh", target="mac-local", remote_os="posix")
        fake_ping = {"version": "0.8.1", "os": "darwin", "node": "KangpingdeMacBook-Neo"}

        # Pre-0.8.1 bundle without src/cantori/upgrade.py -> rejected cleanly before SSH
        old_src = _make_fake_bundle_source(tmp_path / "old080", version="0.8.0")
        (old_src / "src/cantori/upgrade.py").unlink()
        old_bundle = tmp_path / "cantori-v0.8.0-bundle.tar.gz"
        _pack_tar_gz(old_src, old_bundle)

        async def _check_pre081():
            with patch("cantori.rpc.SshTransport.call", new=AsyncMock(return_value=fake_ping)):
                with pytest.raises(upg.UpgradeError, match=">= 0.8.1"):
                    await upg.run_remote_push_upgrade(spec, from_file=old_bundle, force=True)

        asyncio.run(_check_pre081())

        # Unverified local bundle push preserves checksum.verified == False + note
        new_src = _make_fake_bundle_source(tmp_path / "new999", version="9.9.9")
        new_bundle = tmp_path / "cantori-v9.9.9-bundle.tar.gz"
        _pack_tar_gz(new_src, new_bundle)
        fake_proc = MagicMock(
            returncode=0,
            stdout=json.dumps({"ok": True, "result": {"status": "upgraded", "newVersion": "9.9.9"}}).encode("utf-8"),
            stderr=b"",
        )
        monkeypatch.setattr(upg.subprocess, "run", lambda *a, **kw: fake_proc)

        async def _check_unverified():
            with patch("cantori.rpc.SshTransport.call", new=AsyncMock(return_value=fake_ping)):
                res = await upg.run_remote_push_upgrade(spec, from_file=new_bundle, skip_deps=True, accept_breaking=True)
                assert res["checksum"]["verified"] is False
                assert res["transferSha256"]["bundle"] == res["bundleSha256"]
                assert any("without external SHA-256 verification" in n for n in res["notes"])

        asyncio.run(_check_unverified())

    def test_v082_three_skill_to_v100_four_skill_upgrade_links_hmux_sessions(self, tmp_path, monkeypatch):
        """Regression: upgrading a v0.8.2 host (3 skills, no hmux-sessions) to v1.0.0 adds hmux-sessions cleanly."""
        from cantori.harnesses.base import create_skill_link

        codex_home = tmp_path / "codex"
        claude_home = tmp_path / "claude"
        # Seed v0.8.2 tool-sources install with ONLY the old 3-skill layout
        old_dest_codex = codex_home / "tool-sources" / "harness-mux"
        old_dest_claude = claude_home / "tool-sources" / "harness-mux"
        for home, dest, old_skills in (
            (codex_home, old_dest_codex, ("agent-mailbox", "codex-provider-tasks")),
            (claude_home, old_dest_claude, ("agent-mailbox", "codex-provider-external")),
        ):
            (dest / "src" / "harness_mux").mkdir(parents=True)
            (dest / "src" / "harness_mux" / "__init__.py").write_text('__version__ = "0.8.2"\n', encoding="utf-8")
            (home / "skills").mkdir(parents=True)
            for s in old_skills:
                sdir = dest / "skills" / s
                sdir.mkdir(parents=True)
                (sdir / "SKILL.md").write_text(f"# {s}\n", encoding="utf-8")
                create_skill_link(home / "skills" / s, sdir)

        assert not (codex_home / "skills" / "hmux-sessions").exists()
        assert not (claude_home / "skills" / "hmux-sessions").exists()

        # Pack a v1.0.0 bundle containing the new 4-skill layout
        new_src = _make_fake_bundle_source(tmp_path / "src100", version="1.0.0")
        bundle = tmp_path / "cantori-v1.0.0-bundle.tar.gz"
        _pack_tar_gz(new_src, bundle)

        homes = {
            "codex": codex_home,
            "claude": claude_home,
            "gemini": tmp_path / "unused-gemini",
            "pi": tmp_path / "unused-pi",
            "dsh": tmp_path / "unused-dsh",
        }
        res = upg.run_local_upgrade(
            from_file=bundle,
            mode="tool-sources",
            skip_deps=True,
            accept_breaking=True,
            home_overrides=homes,
        )
        assert res["status"] == "upgraded"
        assert (codex_home / "skills" / "hmux-sessions" / "SKILL.md").is_file()
        assert (claude_home / "skills" / "hmux-sessions" / "SKILL.md").is_file()
        for old in (old_dest_codex, old_dest_claude):
            assert (old / "src/cantori/__init__.py").is_file()
            assert not (old.parent / "cantori").exists()
            assert (old.parents[1] / "skills/agent-mailbox").resolve() == old / "skills/agent-mailbox"
        assert not (codex_home / "skills" / "codex-provider-external").exists()
        assert not (claude_home / "skills" / "codex-provider-tasks").exists()


@pytest.fixture
def upgrade_env(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith(("HMUX_", "CPR_")):
            monkeypatch.delenv(key)
    for key in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "APPDATA", "XDG_STATE_HOME", "LOCALAPPDATA", "PATH"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda extra_shim_paths=None: (None, None))
    monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (False, None))
    dest = tmp_path / "codex/tool-sources/cantori"
    dest.mkdir(parents=True)
    (dest / "BUILD_META.json").write_text('{"version":"0.10.2"}', encoding="utf-8")
    return dest


def _source(tmp_path, version="1.0.0"):
    src = tmp_path / "offline source"
    (src / "scripts").mkdir(parents=True)
    (src / "scripts/install.py").touch()
    (src / "pyproject.toml").write_text(f'[project]\nname="cantori"\nversion="{version}"\n', encoding="utf-8")
    return src


class TestBreakingUpgrade:
    @pytest.mark.parametrize("node", ["local", "mac"])
    def test_cli_preserves_upgrade_context(self, upgrade_env, tmp_path, monkeypatch, capsys, node):
        config = tmp_path / "selected config.json"
        config.write_text(json.dumps({"nodes": {"mac": {"target": "other", "remoteCommand": "hmux"}}}))
        state = tmp_path / "selected state"
        (state / "receipts").mkdir(parents=True)
        (state / "receipts/task.json").write_text('{"state":"pending","external":true}')
        monkeypatch.setenv("HMUX_STATE_DIR", str(tmp_path / "wrong-state"))
        monkeypatch.setenv("HMUX_CONFIG_FILE", str(tmp_path / "wrong.json"))
        monkeypatch.setenv("HMUX_NODE", "mac")
        flags = ["--config-file", str(config), "--state-dir", str(state), "--node", node]
        with patch.object(upg, "fetch_release_metadata", return_value={
            "version": "1.0.0", "repo": upg.DEFAULT_REPO, "assets": {},
        }), patch("cantori.rpc.SshTransport.call", return_value={"version": "0.10.3"}) as ping:
            assert cli_main([*flags, "upgrade", "--check"]) == 0
            report = json.loads(capsys.readouterr().out)["breaking"]
            if node == "local":
                assert "nodes.mac.remoteCpr" not in report["findings"]
                assert report["inFlightExternalReceipts"] == 1
                ping.assert_not_awaited()
            else:
                ping.assert_awaited_once()
            assert cli_main([*flags, "upgrade"]) == 2
            error = json.loads(capsys.readouterr().err)["error"]
            retry = ["cantori", *flags, "upgrade", "--version", "1.0.0", "--accept-breaking"]
            assert error.endswith(subprocess.list2cmdline(retry) if os.name == "nt" else shlex.join(retry))

    @pytest.mark.parametrize("force", [False, True])
    @pytest.mark.parametrize("accept", [False, True])
    def test_force_and_accept_are_independent(self, upgrade_env, tmp_path, monkeypatch, force, accept):
        src = _source(tmp_path, "v1.0.0rc1")
        kwargs = dict(from_file=src, mode="tool-sources", target="codex", force=force, accept_breaking=accept)
        with patch.object(upg.subprocess, "run", return_value=MagicMock(returncode=0, stdout="{}")) as run:
            if not accept:
                with pytest.raises(upg.UpgradeUsageError, match="--accept-breaking"):
                    upg.run_local_upgrade(**kwargs)
                run.assert_not_called()
            else:
                assert upg.run_local_upgrade(**kwargs)["status"] == "upgraded"
                assert "--accept-breaking" in run.call_args.args[0]
            run.reset_mock()
            monkeypatch.setattr(upg, "__version__", "1.0.0rc1")
            (upgrade_env / "BUILD_META.json").write_text('{"version":"1.0.0rc1"}', encoding="utf-8")
            assert upg.run_local_upgrade(**kwargs)["status"] == ("upgraded" if force else "up_to_date")
            assert run.call_count == int(force)
            (upgrade_env / "BUILD_META.json").write_text('{"version":"1.0.0"}', encoding="utf-8")
            if force:
                assert upg.run_local_upgrade(**kwargs)["status"] == "upgraded"
            else:
                with pytest.raises(upg.UpgradeUsageError, match="--force"):
                    upg.run_local_upgrade(**kwargs)

    @pytest.mark.parametrize("accept", [False, True])
    def test_same_major_installer(self, upgrade_env, tmp_path, accept):
        with patch.object(upg.subprocess, "run", return_value=MagicMock(returncode=0, stdout="{}")) as run:
            result = upg.run_local_upgrade(from_file=_source(tmp_path, "0.10.3"), target="codex",
                                           mode="tool-sources", accept_breaking=accept)
        assert result["status"] == "upgraded"
        assert "--accept-breaking" not in run.call_args.args[0]

    @pytest.mark.parametrize("main, prefix", [(cli_main, ["upgrade"]), (upg.main, [])])
    def test_local_entry_points(self, upgrade_env, tmp_path, main, prefix, capsys):
        argv = [*prefix, "--from-file", str(_source(tmp_path)), "--mode", "tool-sources", "--target", "codex"]
        assert main(argv) == 2
        assert "--accept-breaking" in json.loads(capsys.readouterr().err)["error"]
        for flag in ("--dry-run", "--check"):
            assert main([*argv, flag, "--accept-breaking"]) == 0
            assert json.loads(capsys.readouterr().out)["breaking"]["accepted"] is True

    def test_empty_findings_block_before_download_or_install(self, upgrade_env, monkeypatch):
        monkeypatch.setattr(upg, "__version__", "0.10.3")
        release = {"repo": "example/hmux", "version": "1.0.0", "tag": "v1.0.0", "assets": {}}
        monkeypatch.setattr(upg, "fetch_release_metadata", lambda **kw: release)
        kwargs = dict(repo=release["repo"], mode="both", target="codex", skip_deps=True, force=True)
        with patch.object(upg, "download_bytes") as sums, patch.object(upg, "download_and_verify") as download, \
                patch.object(upg, "_run_tool_sources_install") as install, patch.object(upg, "_run_wheel_upgrade") as pip:
            chk = upg.run_local_upgrade(check_only=True, **kwargs)
            assert chk["breaking"] == {
                "required": True, "accepted": False, "findings": [], "inFlightExternalReceipts": 0,
                "targets": {"launcher": upg.__version__, "tool-sources:codex": "0.10.2"},
            }
            with pytest.raises(upg.UpgradeUsageError) as error:
                upg.run_local_upgrade(**kwargs)
            assert ("cantori upgrade --version 1.0.0 --repo example/hmux --mode both --target codex "
                    "--skip-deps --force --accept-breaking") in str(error.value)
            for mock in (sums, download, install, pip):
                mock.assert_not_called()

    def test_local_findings_read_only(self, upgrade_env, tmp_path, monkeypatch):
        monkeypatch.setenv("CPR_SECRET", "never-echo-this")
        (tmp_path / "cpr").mkdir()
        (tmp_path / "cpr/config.json").write_text("{}", encoding="utf-8")
        (tmp_path / "hmux").mkdir()
        (tmp_path / "hmux/config.json").write_text(json.dumps({
            "nodes": {"mac": {"remoteCpr": "never-echo-this"}}, "stateDir": str(tmp_path / "state"),
        }), encoding="utf-8")
        (tmp_path / "bin").mkdir()
        (tmp_path / "bin/cpr").write_text("#!/bin/sh", encoding="utf-8")
        if os.name != "nt":
            (tmp_path / ".local/bin").mkdir(parents=True)
            (tmp_path / ".local/bin/cpr").symlink_to(tmp_path / "bin/cpr")
        receipts = tmp_path / "state/receipts"
        receipts.mkdir(parents=True)
        for i, (state, external) in enumerate([("pending", True), ("uncertain", True), ("succeeded", True),
                                               ("failed", True), ("pending", False), ("uncertain", None)]):
            record = {"state": state}
            if external is not None:
                record["external"] = external
            (receipts / f"{i}.json").write_text(json.dumps(record), encoding="utf-8")
        src = _source(tmp_path)
        kwargs = dict(from_file=src, target="codex", mode="tool-sources")
        before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")}
        for option in ("check_only", "dry_run"):
            result = upg.run_local_upgrade(**kwargs, **{option: True})
            report = result["breaking"]
            assert report["required"] and not report["accepted"]
            assert report["inFlightExternalReceipts"] == 2
            assert "never-echo-this" not in json.dumps(result)
            assert "CPR_SECRET" in report["findings"]
            assert "nodes.mac.remoteCpr" in report["findings"]
            assert "cpr script" in report["findings"]
            if os.name != "nt":
                assert "cpr symlink" in report["findings"]
            assert "without external attribution" in str(result["notes"])
        with pytest.raises(upg.UpgradeUsageError) as error:
            upg.run_local_upgrade(**kwargs)
        for phrase in ("cpr/config.json", "remoteCpr", "CPR_SECRET", "--external receipts: 2", "--accept-breaking"):
            assert phrase in str(error.value)
        assert "never-echo-this" not in str(error.value)
        assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")} == before

    @pytest.mark.parametrize("ext", [".tar.gz", ".zip", ".whl"])
    def test_offline_version_comes_from_metadata_before_staging(self, upgrade_env, tmp_path, monkeypatch, ext):
        monkeypatch.setattr(upg, "__version__", "0.10.3")
        artifact = tmp_path / ("cantori-0.10.3" + ext)
        if ext == ".whl":
            _make_fake_wheel(artifact, version="1.0.0rc1")
        else:
            (_pack_zip if ext == ".zip" else _pack_tar_gz)(_source(tmp_path, "1.0.0rc1"), artifact)
        with patch.object(upg, "safe_extract_archive") as extract, patch.object(upg.tempfile, "TemporaryDirectory") as tmp:
            with pytest.raises(upg.UpgradeUsageError, match="1.0.0rc1"):
                upg.run_local_upgrade(from_file=artifact, target="codex")
            assert upg.run_local_upgrade(from_file=artifact, check_only=True)["breaking"]["required"]
            extract.assert_not_called()
            tmp.assert_not_called()

    def test_mismatched_sibling_metadata(self, upgrade_env, tmp_path):
        bundle = tmp_path / "bundle.zip"
        wheel = tmp_path / "cantori-0.10.3-py3-none-any.whl"
        b_sha = _pack_zip(_source(tmp_path, "0.10.3"), bundle)
        w_sha = _make_fake_wheel(wheel, "1.0.0")
        (tmp_path / "SHA256SUMS.txt").write_text(f"{b_sha}  {bundle.name}\n{w_sha}  {wheel.name}\n", encoding="utf-8")
        with pytest.raises(upg.UpgradeError, match="Sibling wheel version mismatch"):
            upg.run_local_upgrade(from_file=bundle, mode="both")

    def test_wheel_without_path_shim_and_pip_flags(self, upgrade_env, tmp_path, monkeypatch):
        monkeypatch.setattr(upg, "__version__", "1.0.0")
        wheel = tmp_path / "cantori-1.0.0-py3-none-any.whl"
        _make_fake_wheel(wheel, "1.0.0")
        with patch.object(upg, "_probe_wheel_python", return_value=(True, "0.10.2")), \
                patch.object(upg, "_run_wheel_upgrade") as pip:
            with pytest.raises(upg.UpgradeUsageError, match="wheel"):
                upg.run_local_upgrade(from_file=wheel)
            pip.assert_not_called()
            upg.run_local_upgrade(from_file=wheel, accept_breaking=True)
            assert "accept_breaking" not in pip.call_args.kwargs
            assert pip.call_args.kwargs["force"] is False

    def test_selected_targets_and_unknown_versions(self, upgrade_env, tmp_path, monkeypatch):
        monkeypatch.setattr(upg, "__version__", "1.0.0")
        monkeypatch.setattr(upg, "_detect_shim_wheel_python", lambda **kw: ("hmux", "/venv/python"))
        monkeypatch.setattr(upg, "_probe_wheel_python", lambda py: (True, None))
        kwargs = dict(from_file=_source(tmp_path, "1.0.1"), dry_run=True, target="codex")

        def affected(mode):
            return upg.run_local_upgrade(**kwargs, mode=mode)["breaking"]["targets"]

        assert affected("both") == {"tool-sources:codex": "0.10.2", "wheel": None}
        assert affected("wheel") == {"wheel": None}
        meta = upgrade_env / "BUILD_META.json"
        meta.write_text("invalid", encoding="utf-8")
        assert affected("tool-sources") == {"tool-sources:codex": None}
        meta.unlink()
        assert not affected("tool-sources")
        upgrade_env.rmdir()
        assert not affected("tool-sources")


class TestRemoteBreakingUpgrade:
    @pytest.mark.parametrize("mode", ["tool-sources", "wheel"])
    async def test_bootstrap_checks_installed_targets_even_when_ping_is_new(self, tmp_path, monkeypatch, mode):
        for name in ("HOME", "USERPROFILE", "APPDATA", "XDG_CONFIG_HOME"):
            monkeypatch.setenv(name, str(tmp_path))
        home = tmp_path / "codex"
        if mode == "tool-sources":
            dest = home / "tool-sources/cantori"
            dest.mkdir(parents=True)
            marker = dest / "BUILD_META.json"
            marker.write_text('{"version":"0.9.1"}', encoding="utf-8")
            python = sys.executable
        else:
            env = tmp_path / "venv"
            venv.EnvBuilder(with_pip=False).create(env)
            python = str(env / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
            site = Path(subprocess.check_output(
                [python, "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], text=True,
            ).strip())
            marker = site / "cantori-0.9.1.dist-info/METADATA"
            marker.parent.mkdir()
            marker.write_text("Metadata-Version: 2.1\nName: cantori\nVersion: 0.9.1\n", encoding="utf-8")
            # Importing the package itself cannot be relied on during a repair upgrade.
            (site / "cantori.py").write_text("raise ImportError", encoding="utf-8")
            assert upg._probe_wheel_python(Path(python)) == (True, "0.9.1")
        original = marker.read_bytes()
        src = _make_fake_bundle_source(tmp_path, version="1.0.1")
        bundle = tmp_path / "bundle.zip"
        _pack_zip(src, bundle)
        spec = NodeSpec(name="peer", target="host", codex_home=str(home), ssh_multiplex=False,
                        remote_command=[python, "-m", "cantori.cli"])
        run = subprocess.run

        def bootstrap(argv, **kwargs):
            proc = run([python, "-I", "-B", "-c", upg._REMOTE_BOOTSTRAP_PY], **kwargs)
            assert proc.returncode == 2, (proc.stdout, proc.stderr)
            return proc

        with patch("cantori.rpc.SshTransport.call", return_value={"version": "1.0.0"}), \
                patch.object(upg.subprocess, "run", side_effect=bootstrap):
            with pytest.raises(upg.UpgradeUsageError, match=r"0.9.1.*--node peer.*--accept-breaking") as error:
                await upg.run_remote_push_upgrade(spec, from_file=bundle, mode=mode, target="codex", skip_deps=True)
        assert "cantori-remote-upgrade-" not in str(error.value)
        assert marker.read_bytes() == original

    async def test_explicit_remote_python_beats_path_wheel(self, tmp_path):
        src = _make_fake_bundle_source(tmp_path, version="1.0.0")
        package = src / "src/cantori"
        with (package / "upgrade.py").open("a") as module:
            module.write("""
_detect_shim_wheel_python = lambda **kw: ("/B/bin/hmux", "/B/bin/python")
_probe_wheel_python = lambda py: (True, "0.10.2" if str(py) == sys.executable else "1.0.0")
_run_wheel_upgrade = lambda path, **kw: {"python": kw["wheel_python"]}
""")
        bundle = tmp_path / "bundle.zip"
        _pack_zip(src, bundle)
        spec = NodeSpec(name="mac", target="mac", ssh_multiplex=False,
                        remote_command=["/A/bin/python", "-m", "cantori.cli"])
        run = subprocess.run

        def bootstrap(argv, **kwargs):
            assert argv[-1].startswith("/A/bin/python -I -B -c ")
            return run([sys.executable, "-I", "-B", "-c", upg._REMOTE_BOOTSTRAP_PY], **kwargs)

        with patch("cantori.rpc.SshTransport.call", return_value={"version": "0.10.2"}), \
                patch.object(upg.subprocess, "run", side_effect=bootstrap):
            result = await upg.run_remote_push_upgrade(spec, from_file=bundle, mode="wheel", accept_breaking=True)
        assert result["remote"]["wheel"]["python"] == sys.executable

    @pytest.mark.parametrize("remote_version", ["v0.10.3", None, "invalid"])
    async def test_ping_only_before_confirmation(self, remote_version):
        spec = NodeSpec(name="mac", target="mac")
        release = {"version": "1.0.0rc1"}
        with patch("cantori.rpc.SshTransport.call", return_value={"version": remote_version}) as ping, \
                patch.object(upg, "fetch_release_metadata", return_value=release), \
                patch.object(upg, "download_bytes") as sums, patch.object(upg, "download_and_verify") as download, \
                patch.object(upg.subprocess, "run") as ssh, patch.object(upg, "_local_findings") as scan:
            for flag in ("check_only", "dry_run"):
                plan = await upg.run_remote_push_upgrade(spec, **{flag: True})
                assert plan["breaking"]["required"]
                assert plan["breaking"]["inFlightExternalReceipts"] is None
                assert "Check configuration" in str(plan["notes"])
            with pytest.raises(upg.UpgradeUsageError, match="cantori --node mac upgrade --version 1.0.0rc1 --force --accept-breaking"):
                await upg.run_remote_push_upgrade(spec, force=True)
            assert ping.await_count == 3
            assert all(call.args == ("ping", {}) for call in ping.await_args_list)
            for mock in (sums, download, ssh, scan):
                mock.assert_not_called()

    @pytest.mark.parametrize("command", ["cpr", ["/old/bin/cpr"], r"C:\old\cpr.exe", None])
    async def test_legacy_launcher_cannot_push_even_with_confirmation(self, command):
        from cantori.rpc import RemoteRpcError

        spec = NodeSpec(name="legacy", target="legacy", remote_command=command,
                        remote_os="windows" if command == r"C:\old\cpr.exe" else "posix")

        async def ping(transport, op, args, **kwargs):
            assert op == "ping"
            if command is None:
                assert transport.spec.remote_command == "hmux"
                raise RemoteRpcError("hmux: command not found")
            return {"version": "0.10.3"}

        with patch("cantori.rpc.SshTransport.call", ping), \
                patch.object(upg, "fetch_release_metadata", return_value={"version": "1.0.0"}), \
                patch.object(upg, "download_and_verify") as download, patch.object(upg.subprocess, "run") as ssh:
            with pytest.raises(upg.UpgradeUsageError, match="upgrade locally"):
                await upg.run_remote_push_upgrade(spec, accept_breaking=True)
            download.assert_not_called()
            ssh.assert_not_called()

    @pytest.mark.parametrize("version", ["0.10.9", "1.0.0"])
    def test_cli_to_bundle_bootstrap(self, tmp_path, version, capsys):
        src = _source(tmp_path, version)
        package = src / "src/cantori"
        package.mkdir(parents=True)
        (package / "__init__.py").touch()
        (package / "upgrade.py").write_text(
            "def run_local_upgrade(**kwargs):\n"
            "    return {'received': kwargs.get('accept_breaking'), 'force': kwargs['force']}\n",
            encoding="utf-8",
        )
        bundle = tmp_path / "bundle.zip"
        _pack_zip(src, bundle)
        spec = NodeSpec(name="mac", target="mac", ssh_multiplex=False)
        run = subprocess.run

        def local_bootstrap(argv, **kwargs):
            return run([sys.executable, "-I", "-B", "-c", upg._REMOTE_BOOTSTRAP_PY], **kwargs)

        with patch("cantori.cli.NodeRegistry.load") as load, \
                patch("cantori.rpc.SshTransport.call", return_value={"version": "0.10.2"}), \
                patch.object(upg.subprocess, "run", side_effect=local_bootstrap) as ssh:
            load.return_value.resolve_layer1.return_value = spec
            args = ["--node", "mac", "upgrade", "--from-file", str(bundle)]
            if version == "1.0.0":
                assert cli_main(args) == 2
                assert "--accept-breaking" in capsys.readouterr().err
                ssh.assert_not_called()
            assert cli_main([*args, "--accept-breaking"]) == 0
            assert json.loads(capsys.readouterr().out)["remote"] == {
                "received": True if version == "1.0.0" else None, "force": False,
            }
