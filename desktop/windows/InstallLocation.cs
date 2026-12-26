using System;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;
using Microsoft.Win32;

// Shared by setup, the installed app and the uninstaller. Never take an
// automatic update destination from command-line arguments or the web view.
internal static class InstallLocation
{
    internal const string RegistryPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\HarnessMux";
    static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    internal static readonly string LegacyRoot = Path.Combine(Local, "Programs", "Harness Mux");
    internal static readonly string Default = DefaultRoot(Local);
    static readonly StringComparer Paths = StringComparer.OrdinalIgnoreCase;

    internal static string DefaultRoot(string local) => Path.Combine(local, "Programs", "Cantori");

    static IOException Invalid() => new IOException(
        CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh"
            ? "安装位置无效。请选择本机磁盘上的独立目录，避开链接和应用数据目录。"
            : "Invalid install location. Choose a dedicated folder on a local drive, outside links and app data folders.");

    static void ValidatePath(string path)
    {
        if (String.IsNullOrEmpty(path) || !Regex.IsMatch(path, @"^[a-zA-Z]:\\") ||
            !Paths.Equals(Path.GetFullPath(path), path)) throw Invalid();
        foreach (string part in path.Substring(3).Split('\\'))
        {
            if (part.Length == 0 || part.EndsWith(".") || part.EndsWith(" ") ||
                part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                Regex.IsMatch(part.Split('.')[0].TrimEnd(),
                    @"^(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])$",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                throw Invalid();
        }
    }

    internal static string FromParent(string parent)
    {
        if (String.IsNullOrEmpty(parent) || !Regex.IsMatch(parent, @"^[a-zA-Z]:\\")) throw Invalid();
        var path = parent.TrimEnd('\\');
        if (!Paths.Equals(Path.GetFileName(path), "Cantori"))
            path += @"\Cantori";
        return ValidateRoot(path, null);
    }

    internal static string ValidateRoot(string path, string legacyRoot)
    {
        ValidatePath(path);
        if (!Paths.Equals(path, legacyRoot) && !Paths.Equals(Path.GetFileName(path), "Cantori"))
            throw Invalid();
        return path;
    }

    internal static string FromRegistration(string root, string uninstall, string legacyRoot)
    {
        ValidateRoot(root, legacyRoot);
        if (!Paths.Equals(uninstall, "\"" + Path.Combine(root, "Uninstall.exe") + "\""))
            throw Invalid();
        return root;
    }

    internal static string RegisteredRoot()
    {
        using (var key = Registry.CurrentUser.OpenSubKey(RegistryPath))
        {
            if (key == null) return null;
            string Read(string field) => key.GetValue(field, null, RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
            return FromRegistration(Read("InstallLocation"), Read("UninstallString"), LegacyRoot);
        }
    }

    // Check existing ancestors before staging a sibling directory. Some of the
    // default path (e.g. Local\Programs) may not exist on a new account yet.
    internal static void CheckDisk(string root, bool mustExist)
    {
        ValidateRoot(root, LegacyRoot);
        if (new DriveInfo(Path.GetPathRoot(root)).DriveType != DriveType.Fixed) throw Invalid();
        foreach (string name in new[] { "cantori", "harness-mux", "Harness Mux" })
        {
            string data = Path.Combine(Local, name);
            if (Paths.Equals(root, data) || root.StartsWith(data + "\\", StringComparison.OrdinalIgnoreCase))
                throw Invalid();
        }
        // Walk from the volume down, without following a junction into a project.
        string current = Path.GetPathRoot(root);
        foreach (string part in root.Substring(current.Length).Split('\\'))
        {
            current = Path.Combine(current, part);
            FileAttributes attributes;
            try { attributes = File.GetAttributes(current); }
            catch (FileNotFoundException) when (!mustExist) { return; }
            catch (DirectoryNotFoundException) when (!mustExist) { return; }
            if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                throw Invalid();
        }
    }
}
