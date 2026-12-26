using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Security.Principal;
using System.Text;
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
    const string RegistryPath = InstallLocation.RegistryPath;
    static string Root;
    static readonly string Menu = Environment.GetFolderPath(
        Environment.SpecialFolder.Programs, Environment.SpecialFolderOption.DoNotVerify);
    static readonly string Shortcut = Path.Combine(Menu, Product + ".lnk");
    static readonly string LegacyShortcut = Path.Combine(Menu, Legacy + ".lnk");
    static string InstalledApp => Path.Combine(Root, App);
    static string InstalledUninstaller => Path.Combine(Root, Uninstaller);
    static readonly StringComparer Paths = StringComparer.OrdinalIgnoreCase;

    static string T(string en, string zh) =>
        CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? zh : en;

    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        using (var gate = new Mutex(true, @"Local\HarnessMux.Install", out var acquired))
        {
            if (!acquired)
            {
#if !UNINSTALL
                if (args.Length != 0)
                    MessageBox.Show(T("Another setup is running. Reopen Cantori and try again later.",
                                      "另一个安装程序正在运行。请稍后重新打开 Cantori 再试。"), Product);
#endif
                return 1;
            }
            try
            {
                if (!Path.IsPathRooted(Menu))
                    throw new IOException(T("Windows could not locate your app folders.", "Windows 无法定位当前用户的应用目录。"));
                Root = InstallLocation.RegisteredRoot();
#if UNINSTALL
                if (Root == null || !Paths.Equals(Application.ExecutablePath, InstalledUninstaller))
                {
                    MessageBox.Show(T("This copy is portable. Delete its folder to remove it.",
                                      "这是便携版，删除程序文件夹即可卸载。"), Product);
                    return 0;
                }
                InstallLocation.CheckDisk(Root, mustExist: true);
                if (!Confirm(T("Remove Cantori? Your projects and conversation history will be kept.",
                               "卸载 Cantori？项目和对话记录将保留。"))) return 0;
                Uninstall();
#else
                if (args.Length != 0)
                {
                    if (Root == null) throw InvalidUpdate();
                    InstallLocation.CheckDisk(Root, mustExist: true);
                    PrepareUpdate(args);
                    Install(updating: true);
                    if (args.Length == 3) Restart();
                    return 0;
                }
                // Recover a standard installation if only its registry entry was lost.
                if (Root == null)
                    Root = new[] { InstallLocation.LegacyRoot, InstallLocation.Default }
                        .FirstOrDefault(path => File.Exists(Path.Combine(path, Manifest)));
                if (Root == null)
                {
                    Root = ChooseFolder();
                    if (Root == null) return 0;
                }
                else if (!Confirm(T("Update Cantori in its current folder? Close Cantori or Harness Mux first.",
                                    "在原目录更新 Cantori？请先退出 Cantori 或旧版 Harness Mux。") +
                                  "\n\n" + Root)) return 0;
                Install();
                if (Confirm(T("Cantori is installed. Open it now?", "安装完成。现在打开 Cantori？")))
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
    static HashSet<string> CheckInstallation(bool requireComplete = false)
    {
        string manifest = Path.Combine(Root, Manifest);
        if ((File.GetAttributes(Root) & FileAttributes.ReparsePoint) != 0 ||
            !File.Exists(manifest) || (File.GetAttributes(manifest) & FileAttributes.ReparsePoint) != 0)
            throw UnexpectedFiles();
        var files = new HashSet<string>(File.ReadAllLines(manifest), Paths);
        if (files.Contains(App) == files.Contains(LegacyApp) || !files.Contains(Uninstaller) ||
            !files.Contains("server.py") || !files.Contains(@"runtime\python.exe")) throw UnexpectedFiles();
        files.Add(Manifest);
        var missing = requireComplete ? new HashSet<string>(files, Paths) : null;
        Visit(Root, Root, files, false, missing);
        if (missing != null && missing.Count != 0)
            throw new IOException(T("Some Cantori files are missing. Run the latest installer to repair the app.",
                                    "Cantori 的部分文件缺失。请运行最新安装程序修复应用。"));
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
    static void Visit(string root, string path, HashSet<string> files, bool remove, HashSet<string> missing = null)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw UnexpectedFiles();
        foreach (var file in Directory.GetFiles(path))
        {
            string relative = file.Substring(root.Length + 1);
            if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0 ||
                (!files.Contains(relative) && !IsRuntimeCache(relative, files))) throw UnexpectedFiles();
            missing?.Remove(relative);
            if (remove && !Paths.Equals(file, InstalledUninstaller) && !Paths.Equals(file, Path.Combine(Root, Manifest)))
                File.Delete(file);
        }
        foreach (var sub in Directory.GetDirectories(path))
        {
            string prefix = sub.Substring(root.Length + 1) + Path.DirectorySeparatorChar;
            if (!files.Any(f => f.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) &&
                !(prefix.StartsWith(@"runtime\", StringComparison.OrdinalIgnoreCase) &&
                  Paths.Equals(Path.GetFileName(sub), "__pycache__"))) throw UnexpectedFiles();
            Visit(root, sub, files, remove, missing);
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

    // Use the Unicode shell API for both creation and ownership checks.
    // Methods follow the native IShellLinkW vtable order.
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLink { }

    [ComImport, Guid("000214F9-0000-0000-C000-000000000046")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellLinkW
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int capacity, IntPtr data, uint flags);
        void GetIDList(out IntPtr list);
        void SetIDList(IntPtr list);
        void GetDescription(IntPtr text, int capacity);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetWorkingDirectory(IntPtr path, int capacity);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string path);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder args, int capacity);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string args);
        void GetHotkey(out ushort key);
        void SetHotkey(ushort key);
        void GetShowCmd(out int command);
        void SetShowCmd(int command);
        void GetIconLocation(IntPtr path, int capacity, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
    }

    static bool OwnShortcut(string path, string target)
    {
        if (!File.Exists(path) || (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return false;
        var link = (IShellLinkW)new ShellLink();
        try
        {
            ((IPersistFile)link).Load(path, 0);
            var file = new StringBuilder(260);
            var args = new StringBuilder(1024);
            link.GetPath(file, file.Capacity, IntPtr.Zero, 0);
            link.GetArguments(args, args.Capacity);
            return Paths.Equals(file.ToString(), target) && args.Length == 0;
        }
        catch (COMException) { return false; }
        finally { Marshal.FinalReleaseComObject(link); }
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
    static void CheckNewFolder(string path)
    {
        InstallLocation.CheckDisk(path, mustExist: false);
        if (Directory.Exists(path) && Directory.EnumerateFileSystemEntries(path).Any())
            throw new IOException(T("This folder is not empty. Choose another location for Cantori.",
                                    "此文件夹非空。请为 Cantori 选择其他位置。") + "\n\n" + path);
    }

    static string ChooseFolder()
    {
        using (var dialog = new Form {
            Text = T("Install Cantori", "安装 Cantori"), Font = SystemFonts.MessageBoxFont,
            AutoScaleMode = AutoScaleMode.Font, FormBorderStyle = FormBorderStyle.FixedDialog,
            MaximizeBox = false, MinimizeBox = false, StartPosition = FormStartPosition.CenterScreen,
            AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Padding = new Padding(16)
        })
        using (var picker = new FolderBrowserDialog {
            Description = T("Choose where to put the Cantori folder", "选择用于存放 Cantori 文件夹的位置"),
            ShowNewFolderButton = true
        })
        {
            var layout = new TableLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 4 };
            var title = new Label { Text = T("Install location", "安装位置"), AutoSize = true };
            var path = new TextBox { Text = InstallLocation.Default, ReadOnly = true, Width = 365,
                Anchor = AnchorStyles.Left | AnchorStyles.Right, AccessibleName = title.Text };
            var browse = new Button { Text = T("Browse…", "浏览…"), AutoSize = true };
            var hint = new Label { AutoSize = true, MaximumSize = new Size(450, 0), Text =
                T("Choose a local drive. Future updates will use this folder.",
                  "请选择本机磁盘。以后的更新会自动安装到此目录。") };
            var actions = new FlowLayoutPanel { AutoSize = true, Anchor = AnchorStyles.Right,
                WrapContents = false, Margin = new Padding(0, 18, 0, 0) };
            var install = new Button { Text = T("Install", "安装"), AutoSize = true };
            var cancel = new Button { Text = T("Cancel", "取消"), AutoSize = true, DialogResult = DialogResult.Cancel };
            actions.Controls.AddRange(new Control[] { install, cancel });
            layout.Controls.Add(title, 0, 0);
            layout.Controls.Add(path, 0, 1);
            layout.Controls.Add(browse, 1, 1);
            layout.Controls.Add(hint, 0, 2);
            layout.Controls.Add(actions, 0, 3);
            foreach (var control in new Control[] { title, hint, actions }) layout.SetColumnSpan(control, 2);
            dialog.Controls.Add(layout);
            dialog.AcceptButton = install;
            dialog.CancelButton = cancel;
            void CheckSelection(string parent)
            {
                try
                {
                    string target = parent == null ? path.Text : InstallLocation.FromParent(parent);
                    CheckNewFolder(target);
                    path.Text = target;
                    path.SelectionStart = target.Length;
                    path.ScrollToCaret();
                    if (parent == null) dialog.DialogResult = DialogResult.OK;
                }
                catch (Exception error)
                {
                    MessageBox.Show(dialog, error.Message, Product, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
            browse.Click += (_, e) => {
                picker.SelectedPath = Path.GetDirectoryName(path.Text);
                if (picker.ShowDialog(dialog) == DialogResult.OK) CheckSelection(picker.SelectedPath);
            };
            install.Click += (_, e) => CheckSelection(null);
            return dialog.ShowDialog() == DialogResult.OK ? path.Text : null;
        }
    }

    static IOException InvalidUpdate() => new IOException(
        T("Cannot apply this update. Use the latest installer to update Cantori manually.",
          "无法应用此更新。请使用最新的安装程序手动更新 Cantori。"));

    static void RequireLocalPath(string path)
    {
        if (!Path.IsPathRooted(path) || path.StartsWith(@"\\", StringComparison.Ordinal))
            throw InvalidUpdate();
        for (string p = path; !String.IsNullOrEmpty(p); p = Path.GetDirectoryName(p))
            if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0) throw InvalidUpdate();
    }

    // The installed app verifies the package before handing off. Neither an install
    // location nor a command to run may be supplied on the command line.
    static void PrepareUpdate(string[] args)
    {
        if ((args.Length != 2 && args.Length != 3) || args[0] != "--update" ||
            (args.Length == 3 && args[2] != "--restart") ||
            !Int32.TryParse(args[1], NumberStyles.None, CultureInfo.InvariantCulture, out int pid) || pid <= 0)
            throw InvalidUpdate();

        using (var identity = WindowsIdentity.GetCurrent())
            if (new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator))
                throw InvalidUpdate();
        string exe = Application.ExecutablePath;
        string folder = Path.GetFileName(Path.GetDirectoryName(exe));
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (!Guid.TryParseExact(folder, "N", out var id) ||
            !Paths.Equals(exe, Path.Combine(local, Legacy, "Updates", id.ToString("N"), "Cantori-win-x64-setup.exe")))
            throw InvalidUpdate();
        RequireLocalPath(exe);
        RequireLocalPath(InstalledApp);
        RequireLocalPath(Menu);

        // The parent can exit before setup starts. Never wait on an unrelated
        // process if Windows has already reused the PID, and never terminate it.
        Process host;
        try { host = Process.GetProcessById(pid); }
        catch (ArgumentException) { return; }
        using (host)
        {
            try
            {
                if (host.HasExited) return;
                if (!Paths.Equals(host.MainModule.FileName, InstalledApp)) throw InvalidUpdate();
                if (!host.WaitForExit(30000))
                    throw new IOException(T("Cantori is still running. Close it and try again.",
                                            "Cantori 仍在运行。请退出后重试。"));
            }
            catch (Exception ex) when ((ex is InvalidOperationException || ex is System.ComponentModel.Win32Exception)
                                       && host.HasExited) { }
        }
    }

    static Version AppVersion(string path)
    {
        var info = FileVersionInfo.GetVersionInfo(path);
        if (info.ProductName != Product) throw InvalidUpdate();
        return new Version(info.FileMajorPart, info.FileMinorPart, info.FileBuildPart, info.FilePrivatePart);
    }

    static void Restart()
    {
        RequireLocalPath(InstalledApp);
        if (AppVersion(InstalledApp) != Assembly.GetExecutingAssembly().GetName().Version)
            throw InvalidUpdate();
        using (Process.Start(new ProcessStartInfo {
            FileName = InstalledApp, WorkingDirectory = Environment.SystemDirectory, UseShellExecute = false
        })) { }
    }

    static void Install(bool updating = false)
    {
        InstallLocation.CheckDisk(Root, mustExist: updating);
        var previous = ReadRegistration();
        bool fresh = previous == null && !updating &&
            !((Paths.Equals(Root, InstallLocation.LegacyRoot) || Paths.Equals(Root, InstallLocation.Default))
              && File.Exists(Path.Combine(Root, Manifest)));
        if (fresh) CheckNewFolder(Root);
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
            InstallLocation.CheckDisk(Root, mustExist: updating);
            if (fresh)
            {
                CheckNewFolder(Root);
                // An existing empty folder participates in the same rollback as an upgrade.
                if (Directory.Exists(Root)) installed = new HashSet<string>(Paths);
            }
            else if (updating || Directory.Exists(Root)) installed = CheckInstallation(requireComplete: updating);
            if (updating)
            {
                var target = Assembly.GetExecutingAssembly().GetName().Version;
                var current = AppVersion(InstalledApp);
                if (previous == null || !installed.Contains(App) ||
                    !previous.TryGetValue("DisplayName", out var name) || (name.value as string) != Product ||
                    !previous.TryGetValue("DisplayIcon", out var icon) || !Paths.Equals(icon.value as string, InstalledApp) ||
                    !previous.TryGetValue("DisplayVersion", out var version) || (version.value as string) != current.ToString(3) ||
                    current >= target || AppVersion(Path.Combine(stage, App)) != target)
                    throw InvalidUpdate();
            }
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
            var link = (IShellLinkW)new ShellLink();
            try
            {
                link.SetPath(InstalledApp);
                link.SetWorkingDirectory(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile));
                link.SetIconLocation(InstalledApp, 0);
                ((IPersistFile)link).Save(temp, true);
            }
            finally { Marshal.FinalReleaseComObject(link); }
            if (!OwnShortcut(temp, InstalledApp))
                throw new IOException(T("Could not verify the Cantori shortcut.", "无法确认 Cantori 快捷方式的目标。"));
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
