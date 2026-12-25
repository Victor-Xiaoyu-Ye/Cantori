"""Offline runtime assembly tests using tiny, non-executable archive fixtures."""
from hashlib import sha256
import importlib.util
from io import BytesIO
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest


@pytest.fixture
def runtime():
    path = Path(__file__).resolve().parents[1] / "desktop" / "runtime.py"
    spec = importlib.util.spec_from_file_location("runtime_builder", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def archive(path, *names):
    with tarfile.open(path, "w:gz") as tar:
        for name in names:
            entry = tarfile.TarInfo("python/" + name)
            entry.size = 4
            tar.addfile(entry, BytesIO(b"test"))


@pytest.mark.parametrize("target", ["win-x64", "mac-arm64", "mac-x64"])
def test_runtime_layout_is_isolated_and_relocatable(runtime, tmp_path, target, monkeypatch):
    win = target == "win-x64"
    stdlib = "Lib" if win else "lib/python3.12"
    package = tmp_path / "fixture.tar.gz"
    archive(package, "python.exe", "python312.dll", "vcruntime140.dll", "DLLs/_ssl.pyd", "bin/python3.12",
            "include/Python.h", "bin/pip", f"{stdlib}/encodings/__init__.py", f"{stdlib}/LICENSE.txt",
            f"{stdlib}/ensurepip/__init__.py", f"{stdlib}/site-packages/pip/__init__.py",
            f"{stdlib}/__pycache__/example.pyc", f"{stdlib}/lib-dynload/_struct.so")
    wheel = tmp_path / "sample.whl"
    with ZipFile(wheel, "w") as z:
        z.writestr("example/__init__.py", "")
        z.writestr("example.dist-info/licenses/LICENSE", "fixture license")
    monkeypatch.setattr(runtime, "interpreter", lambda *_: package)
    monkeypatch.setattr(runtime, "collect_wheels", lambda *_: [wheel])
    out = tmp_path / "output folder"
    runtime.build(target, out, offline=True)
    folder = out / target / "runtime"
    module = folder / stdlib / "site-packages"
    assert (module / "harness_mux/cli.py").is_file()
    assert (module / "harness_mux/web/index.html").is_file()
    assert (module / "example.dist-info/licenses/LICENSE").is_file()
    assert (folder / stdlib / "LICENSE.txt").is_file() and (folder / "LICENSE-harness-mux.txt").is_file()
    assert not (folder / "include").exists() and not (module / "pip").exists()
    assert not (folder / stdlib / "ensurepip").exists() and not list(folder.rglob("*.pyc"))
    exe = folder / ("python.exe" if win else "bin/python3")
    assert exe.is_file() and not exe.is_symlink()
    pth = folder / ("python312._pth" if win else "bin/python3._pth")
    paths = pth.read_text().splitlines()
    assert "import site" not in paths and all(p and not Path(p).is_absolute() for p in paths)
    actual = {(pth.parent / p).resolve() for p in paths}
    assert module in actual and folder / stdlib in actual
    assert all(p.is_relative_to(folder) for p in actual)
    if win:
        assert (folder / "python312.dll").is_file() and folder / "DLLs" in actual
        assert (folder / "DLLs/_ssl.pyd").is_file() and (folder / "vcruntime140.dll").is_file()
    else:
        assert folder / stdlib / "lib-dynload" in actual

    original_rename = Path.rename

    def fail_replacement(source, dest):
        if source.name == "runtime" and dest == folder:
            raise PermissionError("busy runtime")
        return original_rename(source, dest)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", fail_replacement)
        with pytest.raises(PermissionError, match="busy runtime"):
            runtime.build(target, out, offline=True)
    assert exe.is_file()

    # A failed refresh must leave the last working tree in place.
    with ZipFile(wheel, "w") as z:
        z.writestr("sample.data/scripts/wrapper", "no host wrappers in the target")
    with pytest.raises(ValueError, match="installer"):
        runtime.build(target, out, offline=True)
    assert (module / "example/__init__.py").is_file()


def test_pinned_downloads_verify_cache_and_reject_traversal(runtime, tmp_path):
    path = tmp_path / "payload"
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="SHA-256"):
        runtime.verify(path, sha256(b"expected").hexdigest())
    with pytest.raises(FileNotFoundError):
        runtime.interpreter("mac-arm64", tmp_path, offline=True)
    archive(path, "lib/python3.12/../../../outside")
    with pytest.raises(ValueError, match="Unsafe"):
        runtime.unpack_python(path, tmp_path / "runtime", windows=False)
    assert not (tmp_path / "outside").exists()


def test_wheel_download_pins_target_and_excludes_development_dependencies(runtime, tmp_path, monkeypatch):
    def fake_pip(command, **kwargs):
        assert command[:6] == [sys.executable, "-I", "-B", "-m", "pip", "--isolated"]
        assert "--only-binary=:all:" in command and "--require-hashes" in command
        assert "--no-index" in command and "win_amd64" in command
        assert "--abi=cp312" in command and "--python-version=3.12" in command
        lock = Path(command[command.index("-r") + 1]).read_text()
        assert "pytest" not in lock and "zstandard==" in lock and "h11==" in lock
        assert all(len(line.split("--hash=sha256:")[-1]) == 64 for line in lock.splitlines())
        assert runtime.WHEELS["psutil==7.2.2"][2] in lock

    monkeypatch.setattr(runtime.subprocess, "run", fake_pip)
    with pytest.raises(ValueError, match="Expected one wheel"):
        list(runtime.collect_wheels("win-x64", tmp_path / "wheelhouse", tmp_path, True))
