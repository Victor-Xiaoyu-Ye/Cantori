"""Build native installers, including an isolated Python runtime, from this checkout."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
from zipfile import ZipFile, ZIP_DEFLATED

import runtime
import sparkle


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
APP = "Cantori"
WIN_SETUP = f"{APP}-win-x64-setup.exe"


def run(*args, **kwargs):
    subprocess.run(list(map(str, args)), check=True, **kwargs)


def payload(dest, interpreter):
    shutil.copyfile(HERE / "server.py", dest / "server.py")
    shutil.copytree(interpreter, dest / "runtime")


def windows(work, output, scratch, interpreter):
    directory = scratch / APP
    compile_app = [sys.executable, "-B", HERE / "windows/build.py", "--version", VERSION,
                   "--work-dir", work / "win-desktop"]
    run(*compile_app, "--output", directory)
    payload(directory, interpreter)
    archive = scratch / "payload.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=9) as package:
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                package.write(path, path.relative_to(directory))
    run(*compile_app, "--output", scratch, "--installer-zip", archive)
    with (scratch / WIN_SETUP).open("rb") as f:
        if f.read(2) != b"MZ" or (scratch / WIN_SETUP).stat().st_size <= archive.stat().st_size:
            raise RuntimeError("Incomplete Windows installer")
    shutil.copyfile(scratch / WIN_SETUP, output / WIN_SETUP)
    return output / WIN_SETUP


def macos(target, shell, output, scratch, interpreter, smoke):
    root = scratch / target
    app = root / (APP + ".app")
    resources = app / "Contents/Resources"
    shutil.copytree(shell, app, symlinks=True)
    sparkle.configure(app, target)
    payload(resources, interpreter)
    (root / "Applications").symlink_to("/Applications", target_is_directory=True)
    # The Python executable and extensions are code, not writable application data.
    for item in (resources / "runtime").rglob("*"):
        if item.name == "python3" or item.suffix in (".so", ".dylib"):
            run("codesign", "--force", "--timestamp=none", "--sign", "-", item,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    run("codesign", "--force", "--timestamp=none", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    if smoke:
        run(app / "Contents/MacOS" / APP, "--smoke-test", timeout=75)
        run("codesign", "--verify", "--deep", "--strict", app)
    dmg = scratch / f"{APP}-{target}.dmg"
    run("hdiutil", "create", "-quiet", "-volname", APP, "-fs", "HFS+", "-format", "UDZO",
        "-srcfolder", root, dmg)
    run("hdiutil", "verify", "-quiet", dmg)
    shutil.copyfile(dmg, output / dmg.name)
    return output / dmg.name


def finish(output, artifacts, *, all_targets):
    files = list(artifacts)
    if all_targets:
        # The 1.3.x updater looks for the original names. Reuse the finished
        # packages so both sets of downloads contain the exact same binaries.
        for path in artifacts:
            legacy = path.with_name(path.name.replace(f"{APP}-", "Harness-Mux-", 1))
            shutil.copyfile(path, legacy)
            files.append(legacy)
    checksums = []
    for path in files:
        with path.open("rb") as f:
            checksums.append(f"{file_digest(f, 'sha256').hexdigest()}  {path.name}\n")
    manifest = "".join(checksums)
    if all_targets:
        (output / "Desktop-SHA256SUMS.txt").write_text(manifest, encoding="ascii")
    print(manifest, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=[*runtime.TARGETS, "all"])
    parser.add_argument("--work", type=Path, default=ROOT / "build/desktop")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/desktop")
    parser.add_argument("--skip-smoke", action="store_true",
                        help="For a Mac without emulation of the other processor architecture")
    parser.add_argument("--offline-runtime", action="store_true", help="Use cached CPython, wheels and Sparkle")
    parser.add_argument("--sign-updates", action="store_true",
                        help="Release only: sign and verify Mac and Windows feeds with the Cantori Keychain key")
    args = parser.parse_args()
    if args.sign_updates and args.target != "all":
        parser.error("--sign-updates requires all targets")
    work = args.work.resolve()
    output = args.output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    if f'__version__ = "{VERSION}"' not in (ROOT / "src/cantori/__init__.py").read_text(encoding="utf-8"):
        parser.error("Package and CLI versions differ")
    artifacts = []
    with tempfile.TemporaryDirectory(dir=work) as stage:
        scratch = Path(stage)
        shell = scratch / (APP + ".app")
        for target in runtime.TARGETS if args.target == "all" else [args.target]:
            runtime.build(target, work / "desktop-runtime", args.offline_runtime)
            interpreter = work / "desktop-runtime" / target / "runtime"
            if target == "win-x64":
                artifacts.append(windows(work, output, scratch, interpreter))
            else:
                if sys.platform != "darwin":
                    parser.error("DMG creation requires macOS")
                if not shell.exists():
                    framework = sparkle.prepare(work, scratch, args.offline_runtime)
                    run("bash", HERE / "macos/build.sh", shell, VERSION,
                        env={**os.environ, "TMPDIR": stage, "CANTORI_SPARKLE": str(framework)})
                artifacts.append(macos(target, shell, output, scratch, interpreter, not args.skip_smoke))
        if args.sign_updates:
            sparkle.sign(framework, output, VERSION)
    finish(output, artifacts, all_targets=args.target == "all")


if __name__ == "__main__":
    main()
