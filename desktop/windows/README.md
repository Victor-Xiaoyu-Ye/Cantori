# Cantori for Windows

Run `python desktop/build.py win-x64` from the checkout root to create
`dist/desktop/Cantori-win-x64-setup.exe`. The build needs Python 3.11+
and .NET Runtime 8 or newer. On Apple Silicon, the script can download an
isolated build runtime if `dotnet` is missing. The compiler, .NET Framework
reference assemblies and WebView2 SDK are fetched from NuGet and checked
against pinned SHA-256 hashes.

The target is Windows 10 22H2 or Windows 11 x64 with .NET Framework 4.8
and the [Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/).
Python is bundled. Cantori uses the same `hmux` CLI and local agent logins as
Harness Mux.

## Upgrading from Harness Mux

Close the app, let running tasks finish and run the installer as the same
Windows user. No prior uninstall is needed. Open **Cantori** from the Start
menu. The installer replaces the standard Harness Mux shortcut and updates
the existing Windows uninstall entry.

The executable lives at `%LOCALAPPDATA%\Programs\Harness Mux\Cantori.exe`,
including on new installations. Keeping the original folder and registry key
allows in-place upgrades. The WebView2 profile stays in
`%LOCALAPPDATA%\Harness Mux\WebView2` to retain local settings.

Keep projects outside the installation directory. Setup stops if it finds
unrecognized files there or a Cantori shortcut that belongs to another app.
Move conflicting files aside and retry. If you pinned the old executable
directly, pin Cantori from the Start menu after upgrading.

## Windows smoke check

1. Run the setup EXE with a standard user account. Open the Start menu shortcut.
2. Hold Shift at launch to choose the initial directory, or run
   `Cantori.exe --cwd "C:\Projects\Example"`. Check that selecting and
   canceling a project directory in the app both work.
3. Export a meeting to Markdown. Check that canceling the Save As dialog
   creates no file and saving writes a readable `.md` file.
4. Close the window. Confirm the bundled server process exits. Reinstall the
   package and check that there is still one shortcut and one uninstall entry.
5. Repeat from a Harness Mux 1.3.x installation. Check the original settings,
   the new shortcut target, and the single Cantori entry in Windows Settings.
6. Remove Cantori through **Settings → Apps**. Projects and agent histories
   should remain available.
