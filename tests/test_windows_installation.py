"""Exercise the real Windows path rules without running Setup or touching HKCU."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


SOURCE = Path(__file__).resolve().parents[1] / "desktop/windows/InstallLocation.cs"


def compile_windows_probe(build, sources, *, references=(), extra=()):
    """Compile a local console probe against the installed .NET Framework."""
    if sys.platform != "win32":
        pytest.skip("Requires Windows path semantics and .NET Framework")
    # Use the runner's installed SDK. The inbox Framework csc predates modern C#.
    dotnet = shutil.which("dotnet")
    sdks = subprocess.check_output([dotnet, "--list-sdks"], text=True).splitlines() if dotnet else []
    if not sdks:
        if os.getenv("GITHUB_ACTIONS") == "true":
            pytest.fail("The Windows CI runner needs a .NET SDK")
        pytest.skip("Install a .NET SDK to compile the Windows path probe")
    version, _, directory = sdks[-1].partition(" [")
    csc = Path(directory.removesuffix("]")) / version / "Roslyn/bincore/csc.dll"
    refs = (Path(os.environ["ProgramFiles(x86)"]) /
            "Reference Assemblies/Microsoft/Framework/.NETFramework/v4.8")
    if not refs.is_dir():
        refs = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
    exe = build / "Probe.exe"
    subprocess.run([
        dotnet, csc, "-nologo", "-noconfig", "-nostdlib+", "-target:exe", "-platform:x64",
        "-codepage:65001", f"-out:{exe}",
        *(f"-r:{refs / lib}.dll" for lib in ("mscorlib", "System", "System.Core", *references)),
        *extra, *sources,
    ], cwd=build, check=True, timeout=60)
    return exe


@pytest.fixture(scope="module")
def location_probe(tmp_path_factory):
    build = tmp_path_factory.mktemp("location-probe")
    probe = build / "Probe.cs"
    probe.write_text(PROBE, encoding="utf-8")
    return compile_windows_probe(build, [SOURCE, probe])


@pytest.mark.parametrize("scenario", ["first-install", "upgrade", "invalid-paths"])
def test_windows_install_location(location_probe, scenario, tmp_path):
    # No test loads Setup, changes registration, or creates a real shortcut.
    tmp_path = tmp_path.resolve()
    parent = tmp_path / "应用程序 & Tools"
    parent.mkdir()
    marker = parent / "project.txt"
    marker.write_bytes(b"keep")
    subprocess.run([location_probe, scenario, tmp_path, parent], cwd=tmp_path, check=True, timeout=20)
    assert set(tmp_path.rglob("*")) == {parent, marker}
    assert marker.read_bytes() == b"keep"


def test_windows_install_disk_guards(location_probe, tmp_path):
    # A junction to another folder in this test tree requires no admin rights.
    tmp_path = tmp_path.resolve()
    target = tmp_path / "target"
    (target / "Cantori").mkdir(parents=True)
    (tmp_path / "file").write_bytes(b"keep")
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    subprocess.run([cmd, "/d", "/c", "mklink", "/J", "junction", "target"],
                   cwd=tmp_path, check=True, timeout=20)
    try:
        subprocess.run([location_probe, "disk", tmp_path, target], cwd=tmp_path, check=True, timeout=20)
    finally:
        (tmp_path / "junction").rmdir()
    assert not list((target / "Cantori").iterdir())
    assert (tmp_path / "file").read_bytes() == b"keep"


PROBE = r"""
using System;
using System.IO;

static class Probe
{
    static void Expect(string expected, string actual)
    {
        if (!String.Equals(expected, actual, StringComparison.OrdinalIgnoreCase))
            throw new Exception("Expected " + expected + ", got " + actual);
    }

    static void Reject(string value, Action action)
    {
        try { action(); }
        catch (ArgumentException) { return; }
        catch (IOException) { return; }
        catch (NotSupportedException) { return; }
        catch (InvalidOperationException) { return; }
        throw new Exception("Accepted unsafe install location or registration: " + value);
    }

    static string Uninstaller(string root) => "\"" + Path.Combine(root, "Uninstall.exe") + "\"";

    static void Main(string[] args)
    {
        string local = args[1], parent = args[2];
        string drive = Path.GetPathRoot(local);
        string standard = Path.Combine(local, "Programs", "Cantori");
        string custom = Path.Combine(parent, "Cantori");
        string legacy = Path.Combine(local, "Programs", "Harness Mux");
        switch (args[0])
        {
            case "first-install":
                Expect(standard, InstallLocation.DefaultRoot(local));
                Expect(custom, InstallLocation.FromParent(parent));
                Expect(custom, InstallLocation.FromParent(parent + "\\"));
                Expect(custom, InstallLocation.FromParent(custom));
                Expect(custom, InstallLocation.FromParent(Path.Combine(parent, "cAnToRi")));
                Expect(drive + "Cantori", InstallLocation.FromParent(drive));
                break;

            case "upgrade":
                foreach (string root in new[] { standard, custom, legacy })
                {
                    string uninstall = Uninstaller(root);
                    Expect(root, InstallLocation.ValidateRoot(root, legacy));
                    Expect(root, InstallLocation.FromRegistration(root, uninstall, legacy));
                    foreach (string other in new[] { standard, custom, legacy })
                        if (other != root)
                            Reject(other, () => InstallLocation.FromRegistration(root, Uninstaller(other), legacy));
                    foreach (string bad in new[] { "", uninstall.Trim('"'), uninstall + " /S",
                                                  uninstall.Replace("Uninstall.exe", "Cantori.exe") })
                        Reject(bad, () => InstallLocation.FromRegistration(root, bad, legacy));
                }
                break;

            case "invalid-paths":
                foreach (string path in new[] {
                    "", ".", "Cantori", "C:", @"tools\Cantori", @"\tools\Cantori", @"C:tools\Cantori",
                    @"\\localhost\share\Cantori", @"\\?\C:\Tools\Cantori", @"\\.\C:\Tools\Cantori",
                    @"C:\Tools\..\Cantori", @"C:\.\Cantori", @"C:\Tools.\Cantori", @"C:\Tools \Cantori",
                    @"C:\Tools:stream\Cantori", @"C:\bad|path\Cantori", @"C:\foo*\Cantori",
                    @"C:\NUL\Cantori", @"C:\con.txt\Cantori", @"C:\COM1\Cantori", @"C:\lpt9.log\Cantori"
                })
                {
                    Reject(path, () => InstallLocation.FromParent(path));
                    Reject(path, () => InstallLocation.ValidateRoot(path, legacy));
                }
                foreach (string path in new[] {
                    drive, parent, custom + ".old", custom + ":other", Path.Combine(parent, "Harness Mux"),
                    Path.Combine(legacy, "runtime"), Path.Combine(custom, "runtime")
                })
                {
                    Reject(path, () => InstallLocation.ValidateRoot(path, legacy));
                    Reject(path, () => InstallLocation.FromRegistration(path, Uninstaller(path), legacy));
                }
                break;

            case "disk":
                InstallLocation.CheckDisk(custom, true);
                InstallLocation.CheckDisk(standard, false);
                Reject(standard, () => InstallLocation.CheckDisk(standard, true));
                foreach (string dir in new[] { "junction", "file" })
                {
                    string path = Path.Combine(local, dir, "Cantori");
                    Reject(path, () => InstallLocation.CheckDisk(path, false));
                    Reject(path, () => InstallLocation.CheckDisk(path, true));
                }
                break;

            default: throw new Exception("Unknown location scenario.");
        }
    }
}
"""
