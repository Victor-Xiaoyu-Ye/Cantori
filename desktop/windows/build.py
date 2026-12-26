"""Cross-compile the Cantori Windows x64 shell or its per-user installer with Roslyn."""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NUGET = "https://api.nuget.org/v3-flatcontainer"
DOTNET = "https://builds.dotnet.microsoft.com/dotnet/Runtime/8.0.34"
MAC_ARM = "dotnet-runtime-8.0.34-osx-arm64.tar.gz"
MAC_DIGEST = "000fdfe324acbc9175577fbf2b8f57f6e38334546dacdd3ceaf41e94caf1de9c"
RUNTIME_FILES = (
    "Cantori.exe", "Cantori.exe.config", "Uninstall.exe", "WebView2Loader.dll",
    "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll",
    "BouncyCastle.Cryptography.dll", "BouncyCastle-LICENSE.md",
    "server.py", "runtime/python.exe",
)


def fetch(work: Path, url: str, digest: str) -> Path:
    dest = work / "packages" / url.rsplit("/", 1)[-1]
    dest.parent.mkdir(exist_ok=True)
    if not dest.is_file():
        tmp = dest.with_suffix(".partial")
        print(f"Fetching {dest.name}", flush=True)
        with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as out:
            shutil.copyfileobj(response, out)
        tmp.replace(dest)
    with dest.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != digest:
            raise SystemExit(f"SHA-256 mismatch for {dest}. Remove the cached file and retry.")
    return dest


def package(work: Path, name: str, version: str, digest: str) -> Path:
    filename = f"{name}.{version}.nupkg"
    archive = fetch(work, f"{NUGET}/{name}/{version}/{filename}", digest)
    folder = work / "tools" / archive.stem
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(folder)
    return folder


def dotnet_path(work: Path) -> Path:
    local = work / "dotnet" / ("dotnet.exe" if os.name == "nt" else "dotnet")
    if local.is_file():
        return local
    system = shutil.which("dotnet")
    if system:
        return Path(system)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit("Install .NET Runtime 8 or newer to run the cross-compiler.")
    archive = fetch(work, f"{DOTNET}/{MAC_ARM}", MAC_DIGEST)
    with tarfile.open(archive) as tf:
        tf.extractall(local.parent, filter="data")
    return local


def check_payload(archive: Path) -> None:
    """Require one complete shell at the ZIP root or in a single wrapper directory."""
    with zipfile.ZipFile(archive) as zf:
        names = [i.filename for i in zf.infolist() if not i.is_dir()]
        prefixes = [n.removesuffix("Cantori.exe") for n in names
                    if n.rsplit("/", 1)[-1] == "Cantori.exe"]
        if len(prefixes) != 1 or prefixes[0].count("/") > 1:
            raise SystemExit("Expected one Cantori.exe at the ZIP root or one level below.")
        prefix = prefixes[0]
        seen = set()
        for name in names:
            if name.removeprefix(prefix).casefold() in {"harness mux.exe", "harness mux.exe.config", ".hmux-install"}:
                raise SystemExit(f"Remove the previous installation file from the bundle: {name!r}")
            if not name.startswith(prefix) or "\\" in name or ":" in name or any(
                part in ("", ".", "..") or part.endswith((".", " ")) for part in name.split("/")
            ):
                raise SystemExit(f"Unexpected path in the bundle: {name!r}")
            key = name.casefold()
            if key in seen:
                raise SystemExit(f"Duplicate Windows path: {name!r}")
            seen.add(key)
        for name in RUNTIME_FILES:
            if prefix + name not in names:
                raise SystemExit(f"Missing {name} in the Windows bundle")
        if damaged := zf.testzip():
            raise SystemExit(f"Corrupt ZIP member: {damaged}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="Output directory")
    parser.add_argument("--icon", type=Path, default=HERE.parent / "assets/app.ico")
    parser.add_argument("--installer-zip", type=Path, help="Build a setup EXE from a complete ZIP")
    args = parser.parse_args()
    version = args.version
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version) or any(
        int(part) > 65534 for part in version.split(".")
    ):
        parser.error("--version must be a numeric major.minor.patch")
    if args.installer_zip:
        check_payload(args.installer_zip)
    work = args.work_dir.resolve()
    output = args.output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    dotnet = dotnet_path(work)
    roslyn = package(work, "microsoft.net.compilers.toolset", "4.12.0",
                     "fe24ef31a6ffcb7c49383d2fd362763dee291ad9b9d98cc0c19ef80203b99ebc")
    framework = package(work, "microsoft.netframework.referenceassemblies.net48", "1.0.3",
                        "8a7e348538e7eb91351696911689f49e3d4f63f8bab517432bbe159b8b1104a2")
    refs = framework / "build/.NETFramework/v4.8"
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
               DOTNET_CLI_HOME=str(work), DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")

    def compile_exe(name: str, source: str, *extra: str) -> None:
        metadata = work / "Version.cs"
        metadata.write_text(
            'using System.Reflection;\n'
            f'[assembly: AssemblyTitle("{name}")]\n'
            '[assembly: AssemblyProduct("Cantori")]\n'
            f'[assembly: AssemblyVersion("{version}.0")]\n'
            f'[assembly: AssemblyFileVersion("{version}.0")]\n'
            f'[assembly: AssemblyInformationalVersion("{version}")]\n',
            encoding="utf-8",
        )
        target = output / f"{name}.exe"
        libraries = ("mscorlib", "System", "System.Core", "System.Drawing", "System.Windows.Forms",
                     "System.IO.Compression", "Microsoft.CSharp")
        subprocess.run([
            dotnet, roslyn / "tasks/netcore/bincore/csc.dll",
            "-nologo", "-noconfig", "-nostdlib+", "-optimize+", "-deterministic+",
            "-target:winexe", "-platform:x64", "-utf8output", "-codepage:65001",
            f"-win32manifest:{HERE / 'app.manifest'}", f"-win32icon:{args.icon.resolve()}",
            f"-out:{target}", *(f"-reference:{refs / lib}.dll" for lib in libraries),
            *extra, metadata, HERE / "InstallLocation.cs", HERE / source,
        ], cwd=work, env=env, check=True)
        print(f"Built {target}")

    if args.installer_zip:
        compile_exe("Cantori-win-x64-setup", "Setup.cs",
                    f"-resource:{args.installer_zip.resolve()},HarnessMux.Bundle")
        return

    web = package(work, "microsoft.web.webview2", "1.0.4443.33",
                  "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b")
    crypto = package(work, "bouncycastle.cryptography", "2.7.0",
                     "f091ffccab4d03993e660bace277659a79dee0972f54d7f1f4bd46d680966241")
    managed = [web / "lib/net462" / f"Microsoft.Web.WebView2.{lib}.dll"
               for lib in ("Core", "WinForms")]
    managed.append(crypto / "lib/net461/BouncyCastle.Cryptography.dll")
    compile_exe("Cantori", "Program.cs", str(HERE / "UpdatePackage.cs"), str(HERE / "WindowsUpdates.cs"),
                *(f"-reference:{refs / lib}.dll" for lib in ("System.Net.Http", "System.Web.Extensions")),
                *(f"-reference:{dll}" for dll in managed))
    compile_exe("Uninstall", "Setup.cs", "-define:UNINSTALL")
    for path in [*managed, web / "runtimes/win-x64/native/WebView2Loader.dll",
                 HERE / "Cantori.exe.config"]:
        shutil.copyfile(path, output / path.name)
    for name in ("LICENSE.txt", "NOTICE.txt"):
        shutil.copyfile(web / name, output / f"WebView2-{name}")
    shutil.copyfile(crypto / "LICENSE.md", output / "BouncyCastle-LICENSE.md")


if __name__ == "__main__":
    main()
