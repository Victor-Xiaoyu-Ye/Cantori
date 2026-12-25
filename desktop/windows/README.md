# Harness Mux for Windows

Run `python desktop/build.py win-x64` from the checkout root to create
`dist/desktop/Harness-Mux-win-x64-setup.exe`. The build needs Python 3.11+
and .NET Runtime 8 or newer. On Apple Silicon, the script can download an
isolated build runtime if `dotnet` is missing. The compiler, .NET Framework
reference assemblies and WebView2 SDK are fetched from NuGet and checked
against pinned SHA-256 hashes.

The target is Windows 10 22H2 or Windows 11 x64 with .NET Framework 4.8
and the [Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/).
Python is bundled. Each agent still uses its own locally installed CLI and login.

The installer writes to `%LOCALAPPDATA%\Programs\Harness Mux` and creates a
Start menu shortcut and a per-user uninstall entry. Close the app and let
running tasks finish before upgrading. Keep projects outside the installation
directory. Upgrades and removal stop if they find unrecognized files there.
The WebView2 profile lives separately in `%LOCALAPPDATA%\Harness Mux\WebView2`.

## Windows smoke check

1. Run the setup EXE with a standard user account. Open the Start menu shortcut.
2. Hold Shift at launch to choose the initial directory, or run
   `"Harness Mux.exe" --cwd "C:\Projects\Example"`. Check that selecting and
   canceling a project directory in the app both work.
3. Export a meeting to Markdown. Check that canceling the Save As dialog
   creates no file and saving writes a readable `.md` file.
4. Close the window. Confirm the bundled server process exits. Reinstall the
   package and check that there is still one shortcut and one uninstall entry.
5. Remove Harness Mux through **Settings → Apps**. Projects and agent histories
   should remain available.
