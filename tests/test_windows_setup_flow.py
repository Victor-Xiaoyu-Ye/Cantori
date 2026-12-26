"""Exercise the install transaction in Windows CI without invoking the setup UI."""
from contextlib import suppress
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from zipfile import ZipFile

import pytest

from test_windows_installation import compile_windows_probe


WINDOWS = Path(__file__).resolve().parents[1] / "desktop/windows"


@pytest.mark.skipif(sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true",
                    reason="Disposable Windows CI runner only")
def test_custom_install_and_upgrade(tmp_path):
    import winreg

    # Never compile the production uninstall key or Start menu into the probe.
    key = rf"Software\CantoriSetupTest-{uuid4().hex}"
    real = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\HarnessMux"
    menu = """Environment.GetFolderPath(
        Environment.SpecialFolder.Programs, Environment.SpecialFolderOption.DoNotVerify)"""
    setup = (WINDOWS / "Setup.cs").read_text(encoding="utf-8")
    location = (WINDOWS / "InstallLocation.cs").read_text(encoding="utf-8")
    assert location.count(real) == 1 and real not in setup
    assert setup.count(menu) == 1 and "RegistryPath = InstallLocation.RegistryPath;" in setup
    setup = setup.replace(menu, 'Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "menu")')
    setup = setup.replace("MessageBox.Show(", "Probe.UnexpectedDialog(")
    (tmp_path / "Setup.cs").write_text(setup, encoding="utf-8")
    (tmp_path / "Location.cs").write_text(location.replace(real, key), encoding="utf-8")
    (tmp_path / "Probe.cs").write_text(PROBE, encoding="utf-8")

    parent = tmp_path.resolve() / "开发 & Tools"
    root = parent / "Cantori"
    root.mkdir(parents=True)
    conflict = root / "project.txt"

    def run(mode):
        subprocess.run([tmp_path / "Probe.exe", mode, parent], cwd=tmp_path, check=True, timeout=30)

    try:
        _build(tmp_path, "1.0.0")
        conflict.write_bytes(b"keep")
        run("occupied")
        assert list(root.iterdir()) == [conflict] and conflict.read_bytes() == b"keep"
        conflict.unlink()
        run("new")
        assert (root / "server.py").read_bytes() == b"1.0.0"
        assert (root / ".hmux-install").is_file()

        _build(tmp_path, "1.1.0")
        conflict.write_bytes(b"keep")
        run("conflict")
        assert conflict.read_bytes() == b"keep"
        assert (root / "server.py").read_bytes() == b"1.0.0"
        conflict.unlink()

        run("upgrade")
        assert (root / "server.py").read_bytes() == b"1.1.0"
        assert list(parent.iterdir()) == [root]
        assert (tmp_path / "menu/Cantori.lnk").is_file()
    finally:
        with suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def _build(build, version):
    # The installer compares the extracted app's PE version to its own assembly.
    metadata = build / "Version.cs"
    metadata.write_text(f'''using System.Reflection;
[assembly: AssemblyProduct("Cantori")]
[assembly: AssemblyVersion("{version}.0")]
[assembly: AssemblyFileVersion("{version}.0")]
[assembly: AssemblyInformationalVersion("{version}")]
''', encoding="utf-8")
    app = build / "App.cs"
    app.write_text("class App { static void Main() {} }", encoding="utf-8")
    stub = compile_windows_probe(build, [metadata, app])
    with ZipFile(build / "payload.zip", "w") as payload:
        for name in ("Cantori.exe", "Uninstall.exe", "runtime/python.exe"):
            payload.write(stub, name)
        payload.writestr("server.py", version)
    compile_windows_probe(build, [metadata, "Setup.cs", "Location.cs", "Probe.cs"],
                          references=("System.Drawing", "System.Windows.Forms", "System.IO.Compression", "Microsoft.CSharp"),
                          extra=("-main:Probe", "-resource:payload.zip,HarnessMux.Bundle"))


PROBE = r"""
using System;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

static class Probe
{
    public static DialogResult UnexpectedDialog(params object[] args) =>
        throw new InvalidOperationException("Unexpected setup dialog: " + args[0]);

    [STAThread]
    static void Main(string[] args)
    {
        const BindingFlags flags = BindingFlags.NonPublic | BindingFlags.Static;
        bool update = args[0] == "upgrade" || args[0] == "conflict";
        bool conflict = args[0] == "conflict" || args[0] == "occupied";
        string root = InstallLocation.FromParent(args[1]);
        string registered = InstallLocation.RegisteredRoot();
        if (registered != (update ? root : null)) throw new Exception("Wrong registration");
        typeof(Setup).GetField("Root", flags).SetValue(null, registered ?? root);
        try {
            typeof(Setup).GetMethod("Install", flags).Invoke(null, new object[] { update });
            if (conflict) throw new Exception("Overwrote an unrelated file");
        } catch (TargetInvocationException ex) when (conflict && ex.InnerException is IOException) {
            return;
        }
        if (InstallLocation.RegisteredRoot() != root) throw new Exception("Installation moved");
        var shortcut = typeof(Setup).GetField("Shortcut", flags).GetValue(null);
        if (!(bool)typeof(Setup).GetMethod("OwnShortcut", flags).Invoke(null,
                new object[] {shortcut, Path.Combine(root, "Cantori.exe")}))
            throw new Exception("Incorrect Start menu shortcut");
    }
}
"""
