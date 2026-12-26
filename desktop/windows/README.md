# Cantori for Windows

Run `python desktop/build.py win-x64` from the checkout root to create
`dist/desktop/Cantori-win-x64-setup.exe`. The build needs Python 3.11+
and .NET Runtime 8 or newer. On Apple Silicon, the script can download an
isolated build runtime if `dotnet` is missing. The compiler, .NET Framework
reference assemblies, Bouncy Castle and WebView2 SDK are fetched from NuGet and checked
against pinned SHA-256 hashes.

The target is Windows 10 22H2 or Windows 11 x64 with .NET Framework 4.8
and the [Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/).
Python is bundled. Cantori uses the same `hmux` CLI and local agent logins as
Harness Mux.

## Choose an install location

On first installation, accept `%LOCALAPPDATA%\Programs\Cantori` or click **Browse** to choose a writable folder on a local fixed drive. Selecting `D:\Tools` installs the app in `D:\Tools\Cantori`. An empty folder already named Cantori is used directly. Check the final path and click **Install**. Canceling leaves the app uninstalled.

Manual and automatic upgrades keep the same installation directory. Moving the program files by hand breaks shortcuts and automatic updates. To change the location, uninstall Cantori through Windows Settings, then reinstall it at the new location. Leave your project and agent history folders in place.

## Upgrading from Harness Mux

Close the app, let running tasks finish and run the installer as the same
Windows user. No prior uninstall is needed. Open **Cantori** from the Start
menu. The installer replaces the standard Harness Mux shortcut and updates
the existing Windows uninstall entry.

Upgrades from the original installer keep `%LOCALAPPDATA%\Programs\Harness Mux\Cantori.exe`
and the same uninstall entry. The WebView2 profile stays in
`%LOCALAPPDATA%\Harness Mux\WebView2` to retain local settings.

Keep projects outside the installation directory. Setup stops if it finds
unrecognized files there or a Cantori shortcut that belongs to another app.
Move conflicting files aside and retry. If you pinned the old executable
directly, pin Cantori from the Start menu after upgrading.

## Updates

Windows 1.4.5 and later support automatic updates for the current user's installed copy. Choose **Check for updates → Update preferences**. With automatic checks enabled, Cantori checks on launch and once a day while open. Notifications leave downloading up to you. Automatic downloads schedule installation when you quit, with **Skip this time** available. Finish running tasks before quitting. **Install and restart** also reopens the app. Portable copies use manual downloads.

The signed manifest at `releases/latest/download/update-win-x64.txt` contains one ASCII line with the app, platform, version, length and SHA-256, then the Base64 Ed25519 signature over the first line including its LF. The native launcher pins the public key and constructs a versioned GitHub URL. The web view cannot provide a URL, file path or executable. Temporary files stay under `%LOCALAPPDATA%\Harness Mux\Updates`. OS security checks and Windows confirmation prompts still apply.

Setup waits for the old window to exit and checks the installed version and registration. It uses the existing staged installation and rollback path. Automatic replacement stops for an elevated process, active workers, an unrecognized installation or unexpected files. If needed, finish work, close other windows and run the current installer manually. No background service or scheduled task is installed.

## Windows smoke check

1. Under a standard user account, cancel setup once. Try a non-empty destination and confirm that it is rejected. Install under a custom folder with spaces and non-ASCII characters. Check the Start menu shortcut.
2. Hold Shift at launch to choose the initial directory, or run
   `Cantori.exe --cwd "C:\Projects\Example"`. Check that selecting and
   canceling a project directory in the app both work.
3. Export a meeting to Markdown. Check that canceling the Save As dialog
   creates no file and saving writes a readable `.md` file.
4. Close the window. Confirm the bundled server process exits. Reinstall the
   package and check that there is still one shortcut and one uninstall entry.
5. Repeat from a Harness Mux 1.3.x installation. Check the original settings,
   the new shortcut target, and the single Cantori entry in Windows Settings.
6. Test manual checks, notifications, skipping and installing a signed update on quit. Test **Install and restart** with and without an unsent draft. Confirm the new version reopens with history intact.
7. Remove Cantori through **Settings → Apps**. Projects and agent histories
   should remain available.
