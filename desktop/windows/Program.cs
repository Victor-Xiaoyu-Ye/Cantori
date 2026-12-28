using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Win32;

internal sealed class MainWindow : Form
{
    const string Title = "Cantori";
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
    readonly string directory;
    readonly WebView2 browser = new WebView2 { Dock = DockStyle.Fill };
    Process server;
    bool closing;
    bool normalQuit;
    WindowsUpdates updates;
    string origin;

    static string T(string en, string zh) =>
        CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? zh : en;

    [STAThread]
    static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        string folder = Home;
        if (args.Length == 2 && args[0] == "--cwd")
            folder = args[1];
        if ((ModifierKeys & Keys.Shift) != 0)
            folder = ChooseDirectory(null, folder);
        if (folder == null)
            return;
        if (!Directory.Exists(folder))
        {
            MessageBox.Show(T("The project folder is unavailable.", "项目文件夹不可用。"), Title);
            return;
        }
        var window = new MainWindow(Path.GetFullPath(folder));
        using (window)
        {
            try { Application.Run(window); }
            finally { window.StopServer(); }
        }
        window.updates?.Finish(window.normalQuit);
    }

    MainWindow(string folder)
    {
        directory = folder;
        Text = Title;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        MinimumSize = new Size(760, 480);
        Size = new Size(1320, 860);
        if (Width > Screen.PrimaryScreen.WorkingArea.Width || Height > Screen.PrimaryScreen.WorkingArea.Height)
            WindowState = FormWindowState.Maximized;
        Controls.Add(new Label {
            Text = T("Starting Cantori…", "正在启动 Cantori…"),
            TextAlign = ContentAlignment.MiddleCenter, Dock = DockStyle.Fill,
            Font = SystemFonts.MessageBoxFont
        });
        FormClosed += (_, e) => {
            normalQuit = !closing && e.CloseReason == CloseReason.UserClosing;
            closing = true;
        };
        Shown += Start;
    }

    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        ApplySystemColors();
    }

    protected override void WndProc(ref Message m)
    {
        const int WM_SETTINGCHANGE = 0x001A, WM_THEMECHANGED = 0x031A, WM_SYSCOLORCHANGE = 0x0015;
        base.WndProc(ref m);
        if (!closing && IsHandleCreated &&
            (m.Msg == WM_SETTINGCHANGE || m.Msg == WM_THEMECHANGED || m.Msg == WM_SYSCOLORCHANGE))
            ApplySystemColors();
    }

    void ApplySystemColors()
    {
        const string personalize = @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize";
        bool contrast = SystemInformation.HighContrast;
        bool dark = false;
        try { dark = !contrast && Equals(Registry.GetValue(personalize, "AppsUseLightTheme", 1), 0); }
        catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException ||
                                   ex is System.Security.SecurityException) { }
        BackColor = contrast ? SystemColors.Window : dark ? Color.FromArgb(27, 27, 29) : Color.FromArgb(252, 252, 251);
        ForeColor = contrast ? SystemColors.WindowText : dark ? Color.FromArgb(237, 237, 236) : Color.FromArgb(33, 33, 35);
        // WebView2's default Auto profile already tracks prefers-color-scheme in the page.
        browser.DefaultBackgroundColor = BackColor;
        const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;
        int enabled = dark ? 1 : 0;
        DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref enabled, sizeof(int));
    }

    async void Start(object sender, EventArgs args)
    {
        try
        {
            CoreWebView2Environment.SetLoaderDllFolderPath(Root);
            // Keep the original profile and local settings across the Cantori rename.
            string profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                          "Harness Mux", "WebView2");
            var environment = await CoreWebView2Environment.CreateAsync(null, profile);
            if (closing) return;
            string url = await StartServer();
            if (closing) return;
            Controls.Add(browser);
            await browser.EnsureCoreWebView2Async(environment);
            if (closing) return;
            var core = browser.CoreWebView2;
            ConfigureBrowser(core, environment);
            if (WindowsUpdates.Installed())
            {
                updates = new WindowsUpdates(json => {
                    if (closing || IsDisposed) return;
                    try { if (Local(core.Source, true)) core.PostWebMessageAsJson(json); }
                    catch (InvalidOperationException) { } // WebView may be reloading or closing.
                });
                core.Settings.IsWebMessageEnabled = true;
                core.WebMessageReceived += (_, e) => {
                    if (closing || !Local(e.Source, true) || !Local(core.Source, true)) return;
                    string command;
                    try { command = e.TryGetWebMessageAsString(); }
                    catch (ArgumentException) { return; }
                    BeginInvoke(new Action(() => {
                        if (!closing && Local(core.Source, true)) updates.Command(command, Close);
                    }));
                };
                await core.AddScriptToExecuteOnDocumentCreatedAsync("window.cantoriWindowsUpdates = true");
                if (closing) return;
                updates.Start(() => MessageBox.Show(this,
                    T("Automatically check for updates and download them from GitHub? Verified updates install when you quit. You can change this in Check for updates.",
                      "允许从 GitHub 自动检查并下载更新吗？通过校验的更新会在退出时安装。可在「检查更新」里更改。"),
                    Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes);
            }
            if (closing) return;
            browser.BringToFront();
            core.Navigate(url);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            Fail(T("Install Microsoft Edge WebView2 Runtime, then reopen Cantori.",
                   "请安装 Microsoft Edge WebView2 运行时，然后重新打开 Cantori。"));
        }
        catch (Exception)
        {
            // Exceptions from the browser or child can include the private startup URL.
            Fail(T("Startup failed. Check the installation, project folder and Microsoft Edge WebView2 Runtime.",
                   "启动失败。请检查安装文件、项目文件夹和 Microsoft Edge WebView2 运行时。"));
        }
    }

    async Task<string> StartServer()
    {
        server = Process.Start(new ProcessStartInfo {
            FileName = Path.Combine(Root, "runtime", "python.exe"),
            Arguments = "-I -B -X utf8 \"" + Path.Combine(Root, "server.py") + "\"",
            WorkingDirectory = directory, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
        });
        // Keep stdin open for the window's lifetime. Drain both output streams without logging.
        _ = server.StandardError.BaseStream.CopyToAsync(Stream.Null);
        var first = server.StandardOutput.ReadLineAsync();
        if (await Task.WhenAny(first, Task.Delay(30000)) != first)
            throw new TimeoutException();
        string url = await first;
        _ = server.StandardOutput.BaseStream.CopyToAsync(Stream.Null);
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri) || uri.Scheme != "http" ||
            uri.Host != "127.0.0.1" || uri.Port <= 0 || uri.UserInfo.Length != 0 ||
            uri.AbsolutePath != "/" || uri.Query.Length != 0 || uri.Fragment.Length < 2)
            throw new InvalidDataException();
        origin = uri.GetLeftPart(UriPartial.Authority);
        server.SynchronizingObject = this;
        server.Exited += (_, e) => Fail(T("The local service stopped. Reopen Cantori to restart.",
                                          "本地服务已停止。请重新打开 Cantori。"));
        server.EnableRaisingEvents = true;
        return url;
    }

    void StopServer()
    {
        if (server == null) return;
        using (server)
        {
            server.EnableRaisingEvents = false;
            try { server.StandardInput.Close(); } catch (IOException) { }
            try
            {
                if (!server.WaitForExit(5000))
                    server.Kill();
            }
            catch (InvalidOperationException) { } // Already exited.
        }
    }

    void Fail(string message)
    {
        if (closing || IsDisposed) return;
        closing = true;
        MessageBox.Show(this, message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
        Close();
    }

    bool Local(string url, bool document = false)
    {
        return Uri.TryCreate(url, UriKind.Absolute, out var uri) && uri.UserInfo.Length == 0 &&
               uri.GetLeftPart(UriPartial.Authority) == origin &&
               (!document || (uri.AbsolutePath == "/" && uri.Query.Length == 0));
    }

    void ConfigureBrowser(CoreWebView2 core, CoreWebView2Environment environment)
    {
        browser.AllowExternalDrop = false;
        core.Settings.AreHostObjectsAllowed = false;
        core.Settings.IsWebMessageEnabled = false;
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.AreDefaultContextMenusEnabled = false;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.AreDefaultScriptDialogsEnabled = false;
        core.NavigationStarting += (_, e) => e.Cancel = !Local(e.Uri, true);
        core.FrameNavigationStarting += (_, e) => e.Cancel = true;
        core.NewWindowRequested += OpenReplyLink;
        core.LaunchingExternalUriScheme += (_, e) => e.Cancel = true;
        core.DownloadStarting += SaveMarkdown;
        core.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
        core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
        core.WebResourceRequested += (_, e) =>
        {
            if (!Local(e.Request.Uri) && !LocalBlob(e.Request.Uri))
                e.Response = environment.CreateWebResourceResponse(null, 403, "Forbidden", "");
        };
        core.ScriptDialogOpening += ScriptDialog;
    }

    void OpenReplyLink(object sender, CoreWebView2NewWindowRequestedEventArgs e)
    {
        // Never create a second WebView. Only hand a clicked web link from
        // our local document to the system browser, without a command line.
        e.Handled = true;
        if (closing || !e.IsUserInitiated || !Local(browser.CoreWebView2.Source, true)) return;
        try
        {
            if (!Local(e.OriginalSourceFrameInfo?.Source, true)) return;
        }
        catch (NotImplementedException) { return; } // Older runtimes cannot verify the source.
        var target = e.Uri;
        if (String.IsNullOrEmpty(target) || target.Length > 8192 ||
            !Uri.TryCreate(target, UriKind.Absolute, out var uri) ||
            (uri.Scheme != "https" && uri.Scheme != "http") || uri.Host.Length == 0 ||
            uri.UserInfo.Length != 0 || Local(target)) return;
        BeginInvoke(new Action(() =>
        {
            if (closing || !Local(browser.CoreWebView2.Source, true)) return;
            try
            {
                using (Process.Start(new ProcessStartInfo {
                    FileName = uri.AbsoluteUri, UseShellExecute = true, WorkingDirectory = Environment.SystemDirectory
                })) { }
            }
            catch (System.ComponentModel.Win32Exception)
            {
                MessageBox.Show(this, T("Could not open the browser.", "无法打开浏览器。"), Title);
            }
        }));
    }

    bool LocalBlob(string url) => url != null && url.StartsWith("blob:", StringComparison.Ordinal)
                                 && Local(url.Substring(5));

    void SaveMarkdown(object sender, CoreWebView2DownloadStartingEventArgs e)
    {
        e.Handled = true;
        var download = e.DownloadOperation;
        if (closing || !Local(browser.CoreWebView2.Source, true) || !LocalBlob(download.Uri) ||
            !String.Equals(download.MimeType, "text/markdown", StringComparison.OrdinalIgnoreCase) ||
            !String.Equals(Path.GetExtension(e.ResultFilePath), ".md", StringComparison.OrdinalIgnoreCase))
        {
            e.Cancel = true;
            return;
        }
        var deferral = e.GetDeferral();
        BeginInvoke(new Action(() =>
        {
            try
            {
                using (var picker = new SaveFileDialog {
                    Title = T("Export Markdown", "导出 Markdown"),
                    FileName = Path.GetFileName(e.ResultFilePath),
                    Filter = "Markdown (*.md)|*.md", DefaultExt = "md",
                    RestoreDirectory = true, OverwritePrompt = true
                })
                {
                    if (closing || picker.ShowDialog(this) != DialogResult.OK ||
                        !String.Equals(Path.GetExtension(picker.FileName), ".md", StringComparison.OrdinalIgnoreCase))
                        e.Cancel = true;
                    else
                        e.ResultFilePath = picker.FileName;
                }
            }
            finally { deferral.Complete(); }
        }));
    }

    void ScriptDialog(object sender, CoreWebView2ScriptDialogOpeningEventArgs e)
    {
        if (closing || !Local(e.Uri, true) || !Local(browser.CoreWebView2.Source, true)) return;
        // Return from the WebView2 callback before entering a modal WinForms message loop.
        var deferral = e.GetDeferral();
        BeginInvoke(new Action(() =>
        {
            try
            {
                if (closing) return;
                if (e.Kind == CoreWebView2ScriptDialogKind.Prompt)
                {
                    if (e.Message != "cantori:choose-directory") return;
                    string folder = ChooseDirectory(this, e.DefaultText);
                    if (folder == null) return; // Dismissed prompt returns null.
                    e.ResultText = folder;
                }
                else
                {
                    var buttons = e.Kind == CoreWebView2ScriptDialogKind.Alert
                        ? MessageBoxButtons.OK : MessageBoxButtons.OKCancel;
                    if (MessageBox.Show(this, e.Message, Title, buttons) != DialogResult.OK) return;
                }
                e.Accept();
            }
            finally { deferral.Complete(); }
        }));
    }

    static string ChooseDirectory(IWin32Window owner, string current)
    {
        using (var picker = new FolderBrowserDialog {
            Description = T("Choose a project folder", "选择项目文件夹"),
            SelectedPath = Directory.Exists(current) ? current : Home
        })
            return picker.ShowDialog(owner) == DialogResult.OK ? picker.SelectedPath : null;
    }
}
