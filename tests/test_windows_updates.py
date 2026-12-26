"""Exercise the Windows release binaries without running an installer or opening a window."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

import pytest


WINDOWS = Path(__file__).resolve().parents[1] / "desktop" / "windows"


def test_windows_release_format(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(WINDOWS.parent))
    import sparkle

    exe = tmp_path / "Cantori-win-x64-setup.exe"
    exe.write_bytes(b"test file")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    assert sparkle.windows_manifest(exe, "1.2.3") == f"Cantori win-x64 1.2.3 9 {digest}\n".encode("ascii")
    assert sparkle.PUBLIC_KEY in (WINDOWS / "UpdatePackage.cs").read_text(encoding="utf-8")
    url = f"{sparkle.RELEASES}/latest/download/{sparkle.WINDOWS_FEED}"
    assert url in (WINDOWS / "WindowsUpdates.cs").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true",
                    reason="Windows CI only. The build downloads pinned NuGet packages.")
def test_signed_windows_update(tmp_path, monkeypatch):
    dotnet = shutil.which("dotnet")
    if not dotnet or "Microsoft.NETCore.App 8." not in subprocess.check_output(
            [dotnet, "--list-runtimes"], text=True):
        pytest.skip("Roslyn requires .NET 8")

    monkeypatch.syspath_prepend(str(WINDOWS.parent))
    import sparkle

    def run(*args):
        subprocess.run(args, cwd=tmp_path, check=True, timeout=300)

    work, shell = tmp_path / "build", tmp_path / "shell"
    build = (sys.executable, WINDOWS / "build.py", "--work-dir", work, "--version", "2.4.6")
    run(*build, "--output", shell)
    # Only the embedded runtime is a placeholder. Compile the real launcher and setup.
    (shell / "runtime").mkdir()
    (shell / "runtime/python.exe").write_bytes(b"fixture")
    (shell / "server.py").write_bytes(b"")
    archive = tmp_path / "payload.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as payload:
        for file in shell.rglob("*"):
            if file.is_file():
                payload.write(file, file.relative_to(shell))
    run(*build, "--output", tmp_path, "--installer-zip", archive)
    installer = tmp_path / "Cantori-win-x64-setup.exe"

    # Compile a separate console probe. Only this copy trusts the ephemeral test key.
    source = (WINDOWS / "UpdatePackage.cs").read_text(encoding="utf-8")
    pin = f'const string PublicKey = "{sparkle.PUBLIC_KEY}";'
    assert source.count(pin) == 1
    verifier = tmp_path / "UpdatePackage.cs"
    verifier.write_text(source.replace(pin, "static string PublicKey => Probe.PublicKey;"), encoding="utf-8")
    probe = tmp_path / "Probe.cs"
    probe.write_text(PROBE, encoding="utf-8")
    compiler, = (work / "tools").glob("microsoft.net.compilers.toolset.*/tasks/netcore/bincore/csc.dll")
    refs, = (work / "tools").glob("microsoft.netframework.referenceassemblies.net48.*/build/.NETFramework/v4.8")
    run(dotnet, compiler, "-noconfig", "-nostdlib+", "-target:exe", "-platform:x64",
        "-out:shell/Probe.exe", "-r:shell/BouncyCastle.Cryptography.dll",
        *(f"-r:{refs / lib}.dll" for lib in ("mscorlib", "System", "System.Core")), verifier, probe)
    stage = tmp_path / "test installation"
    stage.mkdir()
    run(shell / "Probe.exe", installer, stage, hashlib.sha256(installer.read_bytes()).hexdigest())
    with ZipFile(archive) as payload:
        for name in payload.namelist():
            assert (stage / name).read_bytes() == payload.read(name)
    assert (stage / ".hmux-install").is_file()


PROBE = r"""
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Crypto.Signers;
using Org.BouncyCastle.Security;

static class Probe {
    static readonly Ed25519PrivateKeyParameters Key = new Ed25519PrivateKeyParameters(new SecureRandom());
    public static string PublicKey => Convert.ToBase64String(Key.GeneratePublicKey().GetEncoded());

    static void Reject(Action action) {
        try { action(); } catch (InvalidDataException) { return; }
        throw new Exception("Accepted a damaged update");
    }

    static int Main(string[] args) {
        try {
            var exe = File.ReadAllBytes(args[0]);
            string line = $"Cantori win-x64 2.4.6 {exe.Length} {args[2]}\n";
            var signer = new Ed25519Signer();
            signer.Init(true, Key);
            signer.BlockUpdate(Encoding.ASCII.GetBytes(line), 0, line.Length);
            var feed = Encoding.ASCII.GetBytes(line + Convert.ToBase64String(signer.GenerateSignature()) + "\n");
            var update = UpdatePackage.Parse(feed, "2.4.5.0");
            if (update?.Version != "2.4.6" || UpdatePackage.Parse(feed, "2.4.6") != null ||
                UpdatePackage.Parse(feed, "2.4.7") != null) throw new Exception("Incorrect version selection");
            update.Verify(new MemoryStream(exe));
            feed[line.Length - 2] = (byte)(line[line.Length - 2] == '0' ? '1' : '0');
            Reject(() => UpdatePackage.Parse(feed, "2.4.5"));
            var damaged = (byte[])exe.Clone();
            damaged[0] ^= 1;
            Reject(() => update.Verify(new MemoryStream(damaged)));

            // Use only extraction. Main and Install touch the actual user profile.
            var setup = Assembly.Load(exe).GetType("Setup", true);
            var extract = setup.GetMethod("Extract", BindingFlags.NonPublic | BindingFlags.Static);
            extract.Invoke(null, new object[] { args[1], new HashSet<string>(StringComparer.OrdinalIgnoreCase) });
            return 0;
        } catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }
}
"""
