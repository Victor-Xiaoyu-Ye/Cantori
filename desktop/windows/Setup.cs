using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

// The same source builds the installer (ZIP as a managed resource) and Uninstall.exe.
internal static class Setup
{
    const string Product = "Harness Mux";
    const string App = "Harness Mux.exe";
    const string Uninstaller = "Uninstall.exe";
    const string Manifest = ".hmux-install";
    const string RegistryPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\HarnessMux";
    static readonly string Root = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", Product);
    static readonly string Shortcut = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Harness Mux.lnk");
    static readonly string InstalledApp = Path.Combine(Root, App);
    static readonly string InstalledUninstaller = Path.Combine(Root, Uninstaller);
    static readonly StringComparer Paths = StringComparer.OrdinalIgnoreCase;

    static string T(string en, string zh) =>
        CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? zh : en;

    [STAThread]
    static int Main()
    {
        Application.EnableVisualStyles();
        using (var gate = new Mutex(true, @"Local\HarnessMux.Install", out var acquired))
        {
            if (!acquired) return 1;
            try
            {
#if UNINSTALL
                if (!Paths.Equals(Application.ExecutablePath, InstalledUninstaller))
                {
                    MessageBox.Show(T("This copy is portable. Delete its folder to remove it.",
                                      "这是便携版，删除程序文件夹即可卸载。"), Product);
                    return 0;
                }
                if (!Confirm(T("Remove Harness Mux? Your projects and conversation history will be kept.",
                               "卸载 Harness Mux？项目和对话记录将保留。"))) return 0;
                CheckInstallation();
                Uninstall();
#else
                if (!Confirm(T("Install Harness Mux for this user? Close Harness Mux first.",
                               "为当前用户安装 Harness Mux？请先退出运行中的 Harness Mux。") +
                             "\n\n" + Root)) return 0;
                Install();
                if (Confirm(T("Installation complete. Open Harness Mux?", "安装完成。现在打开 Harness Mux？")))
                    Process.Start(InstalledApp);
#endif
                return 0;
            }
            catch (Exception error)
            {
                MessageBox.Show(error.Message, Product, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }
    }

    static bool Confirm(string text) =>
        MessageBox.Show(text, Product, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) == DialogResult.OK;

    // Refuse to replace or remove unrelated files, user projects, or junction targets.
    static void CheckInstallation()
    {
        string manifest = Path.Combine(Root, Manifest);
        if ((File.GetAttributes(Root) & FileAttributes.ReparsePoint) != 0 ||
            !File.Exists(manifest) || (File.GetAttributes(manifest) & FileAttributes.ReparsePoint) != 0)
            throw UnexpectedFiles();
        var files = new HashSet<string>(File.ReadAllLines(manifest), Paths);
        if (!files.Contains(App) || !files.Contains(Uninstaller)) throw UnexpectedFiles();
        files.Add(Manifest);
        CheckDirectory(Root, files);
        // A worker can continue after the main window closes. Do not move a live runtime.
        foreach (string image in new[] { InstalledApp, Path.Combine(Root, @"runtime\python.exe") })
        {
            if (!File.Exists(image)) continue;
            try { using (File.Open(image, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { } }
            catch (IOException)
            {
                throw new IOException(T("Close Harness Mux and wait for running tasks to finish.",
                                        "请退出 Harness Mux 并等待运行中的任务结束。"));
            }
        }
    }

    static void CheckDirectory(string path, HashSet<string> files)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw UnexpectedFiles();
        foreach (var file in Directory.EnumerateFiles(path))
        {
            string relative = file.Substring(Root.Length + 1);
            if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0 ||
                (!files.Contains(relative) && !IsRuntimeCache(relative, files))) throw UnexpectedFiles();
        }
        foreach (var sub in Directory.EnumerateDirectories(path)) CheckDirectory(sub, files);
    }

    // Workers launched with python -m may cache bytecode alongside bundled sources.
    static bool IsRuntimeCache(string relative, HashSet<string> files)
    {
        if (!relative.StartsWith(@"runtime\", StringComparison.OrdinalIgnoreCase) ||
            !relative.EndsWith(".pyc", StringComparison.OrdinalIgnoreCase)) return false;
        string dir = Path.GetDirectoryName(relative);
        string name = Path.GetFileName(relative);
        int tag = name.LastIndexOf(".cpython-", StringComparison.Ordinal);
        return tag > 0 && Paths.Equals(Path.GetFileName(dir), "__pycache__") &&
            files.Contains(Path.Combine(Path.GetDirectoryName(dir), name.Substring(0, tag) + ".py"));
    }

    static IOException UnexpectedFiles() => new IOException(
        T("Unrecognized files found. Move them out of the install folder and retry.",
          "安装目录中有其他文件。请将这些文件移出后重试。") + "\n\n" + Root);

#if UNINSTALL
    static void Uninstall()
    {
        foreach (var file in Directory.GetFiles(Root))
            if (!Paths.Equals(file, InstalledUninstaller) && !Paths.Equals(file, Path.Combine(Root, Manifest)))
                File.Delete(file);
        foreach (var sub in Directory.GetDirectories(Root)) Directory.Delete(sub, true);
        File.Delete(Shortcut);
        Registry.CurrentUser.DeleteSubKeyTree(RegistryPath, false);
        File.Delete(Path.Combine(Root, Manifest));

        // Windows locks the running image. The helper removes only that one file and
        // the empty install directory after this process exits. No recursive shell delete.
        var cleanup = new ProcessStartInfo {
            FileName = Path.Combine(Environment.SystemDirectory, "cmd.exe"),
            Arguments = "/d /v:off /c ping.exe -n 3 127.0.0.1 >nul & " +
                        "del /q \"%HMUX_REMOVE_EXE%\" & rd \"%HMUX_REMOVE_DIR%\"",
            WorkingDirectory = Environment.SystemDirectory, UseShellExecute = false, CreateNoWindow = true
        };
        cleanup.EnvironmentVariables["HMUX_REMOVE_EXE"] = InstalledUninstaller;
        cleanup.EnvironmentVariables["HMUX_REMOVE_DIR"] = Root;
        Process.Start(cleanup);
    }
#else
    static void Install()
    {
        string stage = Root + ".stage-" + Guid.NewGuid().ToString("N");
        string backup = stage + ".old";
        Directory.CreateDirectory(stage);
        try
        {
            Extract(stage);
            if (Directory.Exists(Root))
            {
                CheckInstallation();
                Directory.Move(Root, backup);
            }
            try
            {
                Directory.Move(stage, Root);
                Register();
            }
            catch
            {
                if (!Directory.Exists(stage)) Directory.Move(Root, stage);
                if (Directory.Exists(backup))
                {
                    Directory.Move(backup, Root);
                    Register();
                }
                else
                {
                    File.Delete(Shortcut);
                    Registry.CurrentUser.DeleteSubKeyTree(RegistryPath, false);
                }
                throw;
            }
            if (Directory.Exists(backup)) Directory.Delete(backup, true);
        }
        finally
        {
            if (Directory.Exists(stage)) Directory.Delete(stage, true);
        }
    }

    static void Extract(string stage)
    {
        var files = new HashSet<string>(Paths);
        using (var bundle = Assembly.GetExecutingAssembly().GetManifestResourceStream("HarnessMux.Bundle"))
        using (var zip = new ZipArchive(bundle, ZipArchiveMode.Read))
        {
            string prefix = null;
            foreach (var entry in zip.Entries)
                if (entry.Name == App) prefix = entry.FullName.Substring(0, entry.FullName.Length - App.Length);
            if (prefix == null) throw new InvalidDataException();
            foreach (var entry in zip.Entries)
            {
                if (entry.Name.Length == 0) continue;
                if (!entry.FullName.StartsWith(prefix, StringComparison.Ordinal)) throw new InvalidDataException();
                string relative = entry.FullName.Substring(prefix.Length).Replace('/', '\\');
                string dest = Path.GetFullPath(Path.Combine(stage, relative));
                if (relative.Contains(":") || !dest.StartsWith(stage + "\\", StringComparison.OrdinalIgnoreCase)
                    || !files.Add(relative) || Paths.Equals(relative, Manifest)) throw new InvalidDataException();
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                using (var src = entry.Open())
                using (var dst = new FileStream(dest, FileMode.CreateNew, FileAccess.Write))
                    src.CopyTo(dst);
            }
        }
        if (!files.Contains(App) || !files.Contains(Uninstaller) ||
            !files.Contains(@"runtime\python.exe") || !files.Contains("server.py"))
            throw new InvalidDataException();
        File.WriteAllLines(Path.Combine(stage, Manifest), files);
    }

    static void Register()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(Shortcut));
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
        dynamic link = shell.CreateShortcut(Shortcut);
        link.TargetPath = InstalledApp;
        link.WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        link.IconLocation = InstalledApp + ",0";
        link.Save();
        using (var key = Registry.CurrentUser.CreateSubKey(RegistryPath))
        {
            key.SetValue("DisplayName", Product);
            key.SetValue("DisplayVersion", FileVersionInfo.GetVersionInfo(InstalledApp).ProductVersion);
            key.SetValue("InstallLocation", Root);
            key.SetValue("DisplayIcon", InstalledApp);
            key.SetValue("UninstallString", "\"" + InstalledUninstaller + "\"");
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
    }
#endif
}
