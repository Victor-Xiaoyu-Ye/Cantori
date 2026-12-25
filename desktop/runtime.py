"""Cross-build self-contained hmux runtimes with Python 3.11+ and pip.

    python desktop/runtime.py all --output /path/to/build
    python desktop/runtime.py mac-arm64 --output /path/to/build --offline

No target executables are run. The output layout is <output>/<target>/runtime.
The cache contains verified Astral archives and PyPI wheels only.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
RELEASE = "20261215"
PYTHON = "3.12.16"
# Digests from https://github.com/astral-sh/python-build-standalone/releases/tag/20261215
TARGETS = {
    "mac-arm64": ("aarch64-apple-darwin", "macosx_11_0_arm64",
                  "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"),
    "mac-x64": ("x86_64-apple-darwin", "macosx_11_0_x86_64",
                "c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995"),
    "win-x64": ("x86_64-pc-windows-msvc", "win_amd64",
                "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da"),
}
# PyPI SHA-256 in TARGETS order. Pure-Python wheels have a single digest.
# h11 is the only transitive dependency (wsproto). No dev dependencies.
WHEELS = {
    "h11==0.16.0": ("63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86",),
    "wsproto==1.3.2": ("61eea322cdf56e8cc904bd3ad7573359a242ba65688716b0710a5eb12beab584",),
    "psutil==7.2.2": (
        "1a7b04c10f32cc88ab39cbf606e117fd74721c831c98a27dc04578deb0c16979",
        "ed0cace939114f62738d808fdcecd4c869222507e266e574799e9c0faa17d486",
        "eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988"),
    "pyyaml==6.0.5": (
        "33484b3c959ab405a3b120f664b0d8eb6aeae302b4e3fe3eab0e558d9eac7b5c",
        "0fffddba0026fe4ef2b98b7a6f0066e70b83dff1cf0fb51749d779c139cf6872",
        "f570b8a68c24563f835c398a63114daabc93edac6d96500018bf944ebe6b3e17"),
    "websockets==16.1.1": (
        "01fbdcbac298efe19360b94bc0039c8f746f0220ba570f327577bfee81059175",
        "e047dc87ef7ca50f4d309bf775ad4a71711c58556d75d7bd0604b2317f43e94b",
        "b436f6ec4fc3a6b4237c84d3f83170ed2b40bb584222f0ac47a0c8a5921980c7"),
    "zstandard==0.26.0": (
        "a4de0f29ec49d182e0b86a657a02e8f322c1ef733d259337df7702e934ea5328",
        "eb7f5669f1d076b3d468f57653bf1072ab7641424f6499c9cb1370f0d46b0d56",
        "9e8bab3f46895deceff6f1476d06023c691ba4915d3b40f593a93af30621212a"),
}


def verify(path, expected):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}. Remove that cache entry and retry.")


def interpreter(target, cache, offline):
    triple, _, expected = TARGETS[target]
    name = f"cpython-{PYTHON}+{RELEASE}-{triple}-install_only_stripped.tar.gz"
    path = cache / name
    if not path.exists() and not offline:
        cache.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/"
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / name
            with urllib.request.urlopen(url + name.replace("+", "%2B"), timeout=120) as response:
                with part.open("wb") as dest:
                    shutil.copyfileobj(response, dest)
            verify(part, expected)
            part.replace(path)
    verify(path, expected)
    return path


def collect_wheels(target, folder, scratch, offline):
    platform = TARGETS[target][1]
    deps = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    # Always resolve the target interpreter's dependency set, even on a 3.14+
    # build host. zstandard's marker applies to the embedded 3.12.
    names = {re.match(r"[a-z0-9._-]+", dep.lower()).group() for dep in deps}
    if names | {"h11"} != {spec.split("==")[0] for spec in WHEELS}:
        raise ValueError("pyproject.toml dependencies changed. Update desktop/runtime.py wheel pins.")
    locked = {spec: hashes[0 if len(hashes) == 1 else list(TARGETS).index(target)]
              for spec, hashes in WHEELS.items()}
    requirements = scratch / "requirements.txt"
    requirements.write_text("".join(f"{spec} --hash=sha256:{h}\n" for spec, h in locked.items()), encoding="utf-8")
    constraints = scratch / "constraints.txt"
    constraints.write_text("".join(dep.split(";")[0] + "\n" for dep in deps), encoding="utf-8")
    source = ["--no-index", "--find-links", str(folder)] if offline else ["--index-url", "https://pypi.org/simple"]
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        sys.executable, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
        "download", "--no-cache-dir", "--only-binary=:all:", "--implementation=cp", "--abi=cp312",
        "--python-version=3.12", "--platform", platform, "--require-hashes", "--dest", str(folder),
        "-r", str(requirements), "-c", str(constraints), *source,
    ], check=True, env={**os.environ, "TMPDIR": str(scratch), "PIP_CONFIG_FILE": os.devnull})
    for spec, digest in locked.items():
        candidates = list(folder.glob(spec.replace("==", "-") + "-*.whl"))
        if len(candidates) != 1:
            raise ValueError(f"Expected one wheel for {spec} under {folder}")
        verify(candidates[0], digest)
        yield candidates[0]


def unpack_python(archive, runtime, windows):
    """Keep the executable, stdlib, native extensions and licenses, omitting developer tools."""
    stdlib = "Lib" if windows else "lib/python3.12"
    with tarfile.open(archive, "r|gz") as source:
        for member in source:
            path = PurePosixPath(member.name).relative_to("python")
            if ".." in path.parts:
                raise ValueError(f"Unsafe archive entry {path}")
            if not member.isfile() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if path.is_relative_to(stdlib):
                relative = path.relative_to(stdlib)
                if relative.parts[0] in {"ensurepip", "idlelib", "site-packages", "test", "tkinter", "venv"}:
                    continue
            elif windows:
                if path.parts[0] != "DLLs" and not (len(path.parts) == 1 and (
                        path.name in {"python.exe", "LICENSE.txt"} or path.suffix == ".dll")):
                    continue
            elif str(path) == "bin/python3.12":
                # Standalone macOS executables have libpython statically linked.
                path = PurePosixPath("bin/python3")
            else:
                continue
            if path.name.startswith(("_tkinter.", "_test", "_ctypes_test.", "tk86", "tcl86")):
                continue
            output = runtime / path
            output.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as original, output.open("wb") as dest:
                shutil.copyfileobj(original, dest)
            if path.name == "python3" or path.suffix in (".exe", ".so"):
                output.chmod(0o755)
    # CPython recognizes _pth beside its executable/shared library. These
    # explicit relative paths exclude cwd, user site and PYTHONPATH, even for
    # -m worker subprocesses. Omitting 'import site' prevents external .pth code.
    if windows:
        paths = ".\nDLLs\nLib\nLib/site-packages\n"
        config = runtime / "python312._pth"
    else:
        paths = "../lib/python3.12\n../lib/python3.12/lib-dynload\n../lib/python3.12/site-packages\n"
        config = runtime / "bin/python3._pth"
    config.write_text(paths, encoding="ascii")
    return runtime / stdlib / "site-packages"


def build(target, output, offline=False):
    directory = output / target
    directory.mkdir(parents=True, exist_ok=True)
    archive = interpreter(target, output / "cache", offline)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        scratch = Path(tmp)
        runtime = scratch / "runtime"
        site = unpack_python(archive, runtime, target == "win-x64")
        wheels = output / "wheelhouse" / TARGETS[target][1]
        for wheel in collect_wheels(target, wheels, scratch, offline):
            # All pinned wheels have a flat purelib/platlib layout. Keep their
            # dist-info metadata and licenses without generating host wrappers.
            with ZipFile(wheel) as package:
                if any(".data/" in n for n in package.namelist()):
                    raise ValueError(f"Wheel needs a full installer: {wheel.name}")
                package.extractall(site)
        shutil.copytree(REPO / "src/harness_mux", site / "harness_mux",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        shutil.copyfile(REPO / "LICENSE", runtime / "LICENSE-harness-mux.txt")
        destination = directory / "runtime"
        previous = scratch / "previous"
        if destination.exists():
            if destination.is_symlink() or not (destination / "LICENSE-harness-mux.txt").is_file():
                raise ValueError(f"Refusing to overwrite an unrelated directory: {destination}")
            destination.rename(previous)
        try:
            runtime.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise
    print(f"Built {destination}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=[*TARGETS, "all"])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--offline", action="store_true", help="Only use locally cached, pinned artifacts")
    args = parser.parse_args()
    for target in TARGETS if args.target == "all" else [args.target]:
        build(target, args.output.resolve(), args.offline)


if __name__ == "__main__":
    main()
