using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

// The same source builds the installer (ZIP as a managed resource) and Uninstall.exe.
internal static class Setup
{
    const string Product = "Cantori";
    const string App = Product + ".exe";
    const string Legacy = "Harness Mux";
    const string LegacyApp = Legacy + ".exe";
    const string Uninstaller = "Uninstall.exe";
    // Keep a single installation identity across the desktop rename, even on fresh installs.
    const string Manifest = ".hmux-install";
    const string RegistryPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\HarnessMux";
    static readonly string Root = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", Legacy);
    static readonly string Menu = Environment.GetFolderPath(
        Environment.SpecialFolder.Programs, Environment.SpecialFolderOption.DoNotVerify);
    static readonly string Shortcut = Path.Combine(Menu, Product + ".lnk");
    static readonly string LegacyShortcut = Path.Combine(Menu, Legacy + ".lnk");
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
                if (!Path.IsPathRooted(Root) || !Path.IsPathRooted(Menu))
                    throw new IOException(T("Windows could not locate your app folders.", "Windows 无法定位当前用户的应用目录。"));
#if UNINSTALL
                if (!Paths.Equals(Application.ExecutablePath, InstalledUninstaller))
                {
                    MessageBox.Show(T("This copy is portable. Delete its folder to remove it.",
                                      "这是便携版，删除程序文件夹即可卸载。"), Product);
                    return 0;
                }
                if (!Confirm(T("Remove Cantori? Your projects and conversation history will be kept.",
                               "卸载 Cantori？项目和对话记录将保留。"))) return 0;
                Uninstall();
#else
                if (!Confirm(T("Install Cantori for this user? Close Cantori or Harness Mux first.\n\n" +
                               "Cantori keeps the Harness Mux folder name to upgrade in place.",
                               "为当前用户安装 Cantori？请先退出 Cantori 或旧版 Harness Mux。\n\n" +
                               "为原位升级并避免重复安装，Cantori 沿用 Harness Mux 文件夹。") +
                             "\n\n" + Root)) return 0;
                Install();
                if (Confirm(T("Cantori is installed. The Harness Mux folder name is kept for compatible upgrades." +
                              "\n\nOpen Cantori now?", "Cantori 安装完成。为兼容旧版升级，安装目录仍名为 Harness Mux。" +
                              "\n\n现在打开 Cantori？")))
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
    static HashSet<string> CheckInstallation()
    {
        string manifest = Path.Combine(Root, Manifest);
        if ((File.GetAttributes(Root) & FileAttributes.ReparsePoint) != 0 ||
            !File.Exists(manifest) || (File.GetAttributes(manifest) & FileAttributes.ReparsePoint) != 0)
            throw UnexpectedFiles();
        var files = new HashSet<string>(File.ReadAllLines(manifest), Paths);
        if (files.Contains(App) == files.Contains(LegacyApp) || !files.Contains(Uninstaller) ||
            !files.Contains("server.py") || !files.Contains(@"runtime\python.exe")) throw UnexpectedFiles();
        files.Add(Manifest);
        Visit(Root, Root, files, false);
        // A worker can continue after the main window closes. Do not move a live runtime.
        foreach (string image in new[] { InstalledApp, Path.Combine(Root, LegacyApp), Path.Combine(Root, @"runtime\python.exe") })
        {
            if (!File.Exists(image)) continue;
            try { using (File.Open(image, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { } }
            catch (IOException)
            {
                throw new IOException(T("Close Cantori or Harness Mux and wait for running tasks to finish.",
                                        "请退出 Cantori 或旧版 Harness Mux 并等待运行中的任务结束。"));
            }
        }
        return files;
    }

    // Check actual files again at deletion time. Never use an unchecked path from the manifest.
    static void Visit(string root, string path, HashSet<string> files, bool remove)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw UnexpectedFiles();
        foreach (var file in Directory.GetFiles(path))
        {
            string relative = file.Substring(root.Length + 1);
            if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0 ||
                (!files.Contains(relative) && !IsRuntimeCache(relative, files))) throw UnexpectedFiles();
            if (remove && !Paths.Equals(file, InstalledUninstaller) && !Paths.Equals(file, Path.Combine(Root, Manifest)))
                File.Delete(file);
        }
        foreach (var sub in Directory.GetDirectories(path))
        {
            string prefix = sub.Substring(root.Length + 1) + Path.DirectorySeparatorChar;
            if (!files.Any(f => f.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) &&
                !(prefix.StartsWith(@"runtime\", StringComparison.OrdinalIgnoreCase) &&
                  Paths.Equals(Path.GetFileName(sub), "__pycache__"))) throw UnexpectedFiles();
            Visit(root, sub, files, remove);
        }
        if (remove && !Paths.Equals(path, Root)) Directory.Delete(path);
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

    static dynamic OpenShortcut(string path)
    {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
        return shell.CreateShortcut(path);
    }

    static bool OwnShortcut(string path, string target)
    {
        if (!File.Exists(path) || (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return false;
        dynamic link = OpenShortcut(path);
        return Paths.Equals((string)link.TargetPath, target) && String.IsNullOrEmpty((string)link.Arguments);
    }

    static readonly string[] Fields = {
        "DisplayName", "DisplayVersion", "InstallLocation", "DisplayIcon", "UninstallString", "NoModify", "NoRepair"
    };

    // Restore the exact previous entry on rollback, including the old executable name.
    static Dictionary<string, (object value, RegistryValueKind kind)> ReadRegistration()
    {
        using (var key = Registry.CurrentUser.OpenSubKey(RegistryPath))
        {
            if (key == null) return null;
            if (!Paths.Equals(key.GetValue("InstallLocation") as string, Root) ||
                !Paths.Equals(key.GetValue("UninstallString") as string, "\"" + InstalledUninstaller + "\""))
                throw new IOException(T("Another application owns the uninstall entry. No files were changed.",
                                        "现有卸载项属于其他程序，安装文件未更改。"));
            var previous = new Dictionary<string, (object, RegistryValueKind)>();
            foreach (string field in Fields)
            {
                object value = key.GetValue(field, null, RegistryValueOptions.DoNotExpandEnvironmentNames);
                if (value != null) previous.Add(field, (value, key.GetValueKind(field)));
            }
            return previous;
        }
    }

    static void RestoreRegistration(Dictionary<string, (object value, RegistryValueKind kind)> previous)
    {
        using (var key = Registry.CurrentUser.OpenSubKey(RegistryPath, true))
        {
            if (key == null) return;
            foreach (string field in Fields)
            {
                if (previous != null && previous.TryGetValue(field, out var old))
                    key.SetValue(field, old.value, old.kind);
                else
                    key.DeleteValue(field, false);
            }
            if (key.ValueCount != 0 || key.SubKeyCount != 0) return;
        }
        Registry.CurrentUser.DeleteSubKey(RegistryPath, false);
    }

#if UNINSTALL
    static void Uninstall()
    {
        var files = CheckInstallation();
        bool registered = ReadRegistration() != null;
        bool linked = OwnShortcut(Shortcut, InstalledApp);
        Visit(Root, Root, files, true);
        if (linked) File.Delete(Shortcut);
        if (registered) RestoreRegistration(null);
        File.Delete(Path.Combine(Root, Manifest));

        // Windows locks the running image. The helper removes only that one file and
        // the empty install directory after this process exits. No recursive shell delete.
        var cleanup = new ProcessStartInfo {
            FileName = Path.Combine(Environment.SystemDirectory, "cmd.exe"),
            Arguments = "/d /v:off /c ping.exe -n 3 127.0.0.1 >nul & " +
                        "if not exist \"%HMUX_REMOVE_DIR%\\.hmux-install\" del /q \"%HMUX_REMOVE_EXE%\" & " +
                        "rd \"%HMUX_REMOVE_DIR%\"",
            WorkingDirectory = Environment.SystemDirectory, UseShellExecute = false, CreateNoWindow = true
        };
        cleanup.EnvironmentVariables["HMUX_REMOVE_EXE"] = InstalledUninstaller;
        cleanup.EnvironmentVariables["HMUX_REMOVE_DIR"] = Root;
        Process.Start(cleanup);
    }
#else
    static void Install()
    {
        var previous = ReadRegistration();
        bool keepLink = OwnShortcut(Shortcut, InstalledApp);
        if (File.Exists(Shortcut) && !keepLink)
            throw new IOException(T("A different shortcut already uses this name. Rename it before installing.",
                                    "已有其他快捷方式使用此名称。请重命名后再安装。") + "\n\n" + Shortcut);

        string id = Guid.NewGuid().ToString("N");
        string stage = Root + ".stage-" + id;
        string backup = stage + ".old";
        string oldLink = LegacyShortcut + "." + id + ".bak";
        var staged = new HashSet<string>(Paths);
        HashSet<string> installed = null;
        var undo = new Stack<Action>();
        Directory.CreateDirectory(stage);
        try
        {
            undo.Push(() => { if (Directory.Exists(stage)) Visit(stage, stage, staged, true); });
            Extract(stage, staged);
            if (Directory.Exists(Root)) installed = CheckInstallation();
            bool moveLink = (installed != null || previous != null) &&
                            OwnShortcut(LegacyShortcut, Path.Combine(Root, LegacyApp));
            if (moveLink)
            {
                File.Move(LegacyShortcut, oldLink);
                undo.Push(() => File.Move(oldLink, LegacyShortcut));
            }
            if (installed != null)
            {
                Directory.Move(Root, backup);
                undo.Push(() => Directory.Move(backup, Root));
            }
            Directory.Move(stage, Root);
            undo.Push(() => Directory.Move(Root, stage));
            if (!keepLink)
            {
                CreateShortcut();
                undo.Push(() => { if (OwnShortcut(Shortcut, InstalledApp)) File.Delete(Shortcut); });
            }
            undo.Push(() => RestoreRegistration(previous));
            Register();
            if (moveLink) File.Delete(oldLink);
        }
        catch (Exception failed)
        {
            // An inaccessible registry value must not prevent restoring the files and shortcuts.
            var errors = new List<Exception> { failed };
            foreach (var restore in undo)
            {
                try { restore(); } catch (Exception ex) { errors.Add(ex); }
            }
            if (errors.Count > 1)
                throw new AggregateException(T("Setup could not fully restore the previous installation.",
                                               "安装未能完整恢复旧版。") + "\n" + backup, errors);
            throw;
        }
        if (installed != null)
        {
            try { Visit(backup, backup, installed, true); }
            catch (Exception)
            {
                MessageBox.Show(T("Cantori is installed. Some old files remain in the backup folder.",
                                  "Cantori 安装完成。备份目录中仍有旧文件。") + "\n" + backup, Product);
            }
        }
    }

    static void Extract(string stage, HashSet<string> files)
    {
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
        if (!files.Contains(App) || files.Contains(LegacyApp) || !files.Contains(Uninstaller) ||
            !files.Contains(@"runtime\python.exe") || !files.Contains("server.py"))
            throw new InvalidDataException();
        files.Add(Manifest);
        File.WriteAllLines(Path.Combine(stage, Manifest), files);
    }

    static void CreateShortcut()
    {
        Directory.CreateDirectory(Menu);
        string temp = Path.Combine(Menu, Guid.NewGuid().ToString("N") + ".lnk");
        try
        {
            dynamic link = OpenShortcut(temp);
            link.TargetPath = InstalledApp;
            link.WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            link.IconLocation = InstalledApp + ",0";
            link.Save();
            File.Move(temp, Shortcut);
        }
        finally { File.Delete(temp); }
    }

    static void Register()
    {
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
