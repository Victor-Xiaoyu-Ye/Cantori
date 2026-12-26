using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

// Owned by the WinForms UI thread. The webview can request actions but never
// supplies a URL, filename, hash, command line or executable to the host.
internal sealed class WindowsUpdates
{
    const string Feed = "https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/update-win-x64.txt";
    const string Settings = @"HKEY_CURRENT_USER\Software\Cantori\Updates";
    static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    static readonly string Cache = Path.Combine(Local, "Harness Mux", "Updates");
    static readonly HttpClient Client = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    });
    readonly CancellationTokenSource lifetime = new CancellationTokenSource();
    readonly System.Windows.Forms.Timer daily = new System.Windows.Forms.Timer { Interval = 86400000 };
    readonly Action<string> send;
    string state = "idle", mode = "manual", folder;
    UpdatePackage package;
    long received;
    bool scheduled, restart, stopped;

    public static bool Installed()
    {
        try
        {
            string root = InstallLocation.RegisteredRoot();
            if (root == null || !string.Equals(Application.ExecutablePath,
                Path.Combine(root, "Cantori.exe"), StringComparison.OrdinalIgnoreCase)) return false;
            InstallLocation.CheckDisk(root, mustExist: true);
            Regular(Application.ExecutablePath);
            Regular(Path.Combine(root, ".hmux-install"));
            Regular(Path.Combine(root, "Uninstall.exe"));
            return true;
        }
        catch (Exception) { return false; }
    }

    public WindowsUpdates(Action<string> send)
    {
        this.send = send;
        daily.Tick += (_, e) => BackgroundCheck();
    }

    public void Start(Func<bool> ask)
    {
        try
        {
            // A staged path from a previous launch is never trusted for execution.
            string last = Registry.GetValue(Settings, "LastFolder", "") as string;
            if (Guid.TryParseExact(last, "N", out var old))
            {
                string path = Path.Combine(Cache, old.ToString("N"));
                // Another window may still own a ready installer from this build.
                if (Directory.GetLastWriteTimeUtc(path) < DateTime.UtcNow.AddDays(-1) ||
                    !Equals(Registry.GetValue(Settings, "LastBuild", null), Application.ProductVersion))
                    Clean(path);
            }
            string value = Registry.GetValue(Settings, "Mode", null) as string;
            if (value == "ask") value = ask() ? "auto" : "manual";
            if (value == "auto" || value == "notify") mode = value;
            Registry.SetValue(Settings, "Mode", value == null ? "ask" : mode);
        }
        catch (Exception) { mode = "manual"; } // No unattended install if preferences are unavailable.
        daily.Start();
        BackgroundCheck();
    }

    void BackgroundCheck()
    {
        if (mode != "manual" && state != "ready" && !Working) _ = Check();
    }

    bool Working => state == "checking" || state == "downloading";

    void Show(string next, string error = null)
    {
        if (stopped) return;
        state = next;
        send(new JavaScriptSerializer().Serialize(new {
            type = "cantoriUpdate", state, mode, scheduled, received, error,
            version = package?.Version, size = package?.Size
        }));
    }

    public void Command(string action, Action close)
    {
        if (stopped) return;
        switch (action)
        {
            case "check":
                if (!Working && state != "ready") { _ = Check(); return; }
                break;
            case "manual":
            case "notify":
            case "auto":
                try { Registry.SetValue(Settings, "Mode", action); }
                catch (Exception) { Show(state, "settings"); return; }
                mode = action;
                scheduled = state == "ready" && mode == "auto";
                if (state == "available" && mode == "auto") { _ = Download(); return; }
                break;
            case "download":
                if (state == "available") { _ = Download(); return; }
                break;
            case "later":
                if (state == "ready") scheduled = true;
                break;
            case "unschedule":
                scheduled = false;
                break;
            case "restart":
                if (state != "ready") return;
                restart = true;
                close();
                return;
            default: return;
        }
        Show(state);
    }

    async Task Check()
    {
        package = null;
        received = 0;
        Show("checking");
        try
        {
            using (var raw = new MemoryStream())
            {
                await Fetch(Feed, raw, 256, null, lifetime.Token);
                if (stopped) return;
                package = UpdatePackage.Parse(raw.ToArray(), Application.ProductVersion);
            }
            if (package != null && mode == "auto") await Download();
            else Show(package == null ? "current" : "available");
        }
        catch (InvalidDataException) { Show("failed", "verify"); }
        catch (Exception) { Show("failed", "network"); }
    }

    static bool Trusted(Uri uri) =>
        uri.Scheme == Uri.UriSchemeHttps && uri.IsDefaultPort && uri.UserInfo.Length == 0 &&
        (uri.Host == "github.com" || uri.Host == "release-assets.githubusercontent.com" ||
         uri.Host == "objects.githubusercontent.com" || uri.Host == "github-releases.githubusercontent.com");

    static async Task Fetch(string address, Stream output, long limit, Action<long> progress, CancellationToken cancel)
    {
        var url = new Uri(address);
        using (var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancel))
        {
            deadline.CancelAfter(TimeSpan.FromMinutes(5));
            var token = deadline.Token;
            for (int i = 0; i < 6 && Trusted(url); i++)
            {
                using (var request = new HttpRequestMessage(HttpMethod.Get, url))
                {
                    request.Headers.UserAgent.ParseAdd("Cantori-Desktop/" + Application.ProductVersion);
                    using (var response = await Client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, token))
                    {
                        int status = (int)response.StatusCode;
                        if (status >= 300 && status < 400 && response.Headers.Location != null)
                        {
                            url = new Uri(url, response.Headers.Location);
                            continue;
                        }
                        if (status != 200) throw new HttpRequestException();
                        if (response.Content.Headers.ContentLength > limit) throw new InvalidDataException();
                        using (var input = await response.Content.ReadAsStreamAsync())
                        using (token.Register(() => input.Dispose()))
                        {
                            var buffer = new byte[65536];
                            long total = 0;
                            int count;
                            var timer = Stopwatch.StartNew();
                            while ((count = await input.ReadAsync(buffer, 0, buffer.Length, token)) != 0)
                            {
                                total += count;
                                if (total > limit) throw new InvalidDataException();
                                await output.WriteAsync(buffer, 0, count, token);
                                if (timer.ElapsedMilliseconds > 150)
                                {
                                    progress?.Invoke(total);
                                    timer.Restart();
                                }
                            }
                            return;
                        }
                    }
                }
            }
        }
        throw new InvalidDataException();
    }

    static void Regular(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw new IOException();
    }

    static void CheckFolder(string path)
    {
        Regular(Path.GetDirectoryName(Cache));
        Regular(Cache);
        Regular(path);
    }

    static void Clean(string path)
    {
        if (path == null) return;
        try
        {
            CheckFolder(path);
            foreach (string name in new[] { UpdatePackage.FileName, "download.part" })
            {
                string file = Path.Combine(path, name);
                if (!File.Exists(file)) continue;
                Regular(file);
                File.Delete(file);
            }
            Directory.Delete(path, false);
        }
        catch (Exception) { } // Never recursively delete a cache directory.
    }

    // .NET Framework's FileStream(path, ...) rejects NTFS alternate stream names.
    [DllImport("kernel32.dll", EntryPoint = "CreateFileW", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFile(string name, uint access, uint share, IntPtr security,
                                            uint creation, uint flags, IntPtr template);

    static void MarkDownloaded(string path, string origin)
    {
        using (var handle = CreateFile(path + ":Zone.Identifier", 0x40000000, 0, IntPtr.Zero, 2, 0, IntPtr.Zero))
        {
            if (handle.IsInvalid) throw new IOException();
            byte[] marker = Encoding.ASCII.GetBytes("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=" + origin + "\r\n");
            using (var file = new FileStream(handle, FileAccess.Write)) file.Write(marker, 0, marker.Length);
        }
    }

    async Task Download()
    {
        received = 0;
        Show("downloading");
        try
        {
            string id = Guid.NewGuid().ToString("N");
            folder = Path.Combine(Cache, id);
            Directory.CreateDirectory(Path.GetDirectoryName(Cache));
            Regular(Path.GetDirectoryName(Cache));
            Directory.CreateDirectory(Cache);
            Regular(Cache);
            Directory.CreateDirectory(folder);
            CheckFolder(folder);
            Registry.SetValue(Settings, "LastBuild", Application.ProductVersion);
            Registry.SetValue(Settings, "LastFolder", id);
            string part = Path.Combine(folder, "download.part");
            using (var file = new FileStream(part, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 65536, true))
            {
                await Fetch(package.Url, file, package.Size, total => {
                    received = total;
                    Show("downloading");
                }, lifetime.Token);
                lifetime.Token.ThrowIfCancellationRequested();
                package.Verify(file);
            }
            MarkDownloaded(part, package.Url);
            File.Move(part, Path.Combine(folder, UpdatePackage.FileName));
            received = package.Size;
            scheduled = mode == "auto";
            Show("ready");
        }
        catch (InvalidDataException) { Clean(folder); Show("failed", "verify"); }
        catch (Exception) { Clean(folder); Show("failed", "download"); }
    }

    // Only after the server has exited and the WebView has released its DLLs.
    public void Finish(bool normalQuit)
    {
        stopped = true;
        daily.Dispose();
        lifetime.Cancel();
        if (!normalQuit || state != "ready" || !(restart || scheduled))
        {
            Clean(folder);
            return;
        }
        try
        {
            CheckFolder(folder);
            string exe = Path.Combine(folder, UpdatePackage.FileName);
            Regular(exe);
            // Pin the exact file against edits or replacement through ShellExecute.
            using (var file = File.Open(exe, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var current = Process.GetCurrentProcess())
            {
                package.Verify(file);
                using (Process.Start(new ProcessStartInfo {
                    FileName = exe, WorkingDirectory = folder, UseShellExecute = true,
                    Arguments = "--update " + current.Id + (restart ? " --restart" : "")
                })) { }
            }
        }
        catch (Exception)
        {
            Clean(folder);
            string message = System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh"
                ? "更新未启动。请重新打开 Cantori 再试，或从发布页手动安装。"
                : "The update did not start. Reopen Cantori to retry or install from the release page.";
            MessageBox.Show(message, "Cantori", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }
}
