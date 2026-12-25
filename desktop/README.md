# Harness Mux desktop

[Download the app](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest) · [使用说明](../README.zh-CN.md#下载桌面版) · [Meeting guide](../docs/usage.md)

## Run the desktop app

- On macOS 13 or later, use the DMG matching the chip listed in About This Mac. Drag the app to Applications. The Mac menu includes **Check for Updates**, **New Meeting** and **Search Meetings**.
- On Windows 10 or 11 x64, install Microsoft .NET Framework 4.8 and the [Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) if missing. Run the installer as the current user. It installs under `%LOCALAPPDATA%\Programs\Harness Mux` and creates a Start menu shortcut. Remove it from Windows Installed apps.
- Both builds include an isolated Python interpreter and the hmux CLI. Install and sign in to the agents separately. Open **Local environment** to check discovery. For tools in nonstandard locations, use the [driver binary settings](../docs/drivers.md). A desktop launch does not source your interactive shell configuration.
- Choose a working folder for new meetings. A linked conversation keeps its native folder. To open a particular project on launch, pass `--project PATH` to the Mac app or `--cwd PATH` to the Windows executable. On Windows, holding Shift during launch also opens the folder chooser.

The application starts its own loopback server on a random port. A private URL travels over the child's output pipe. Closing the window closes the input pipe and stops that server. Existing agent turns can continue independently. Finish active work before updating. History uses the same per-user state and CLI data directories as `hmux web`. Keep those directories outside the application bundle.

## Updates

Choose **Check for updates** on the welcome page or sidebar. Network access for updates is manual. The app queries the 30 latest GitHub releases of `Victor-Xiaoyu-Ye/harness-mux`. It skips drafts, prereleases, older versions and releases without a matching installer. A stable tag has the form `vMAJOR.MINOR.PATCH`. The app does not send chat text, project paths or session IDs to the update service.

Choose **Download update** to save the file in a new folder under Downloads. The application checks the size and [GitHub asset SHA-256 digest](https://docs.github.com/en/rest/releases/assets) and marks the file as a download. Use **Show installer**, quit the application, then install the new version manually. The app never executes downloaded code automatically. This check trusts the fork and GitHub. It does not establish a publisher identity. These initial packages lack a Windows publisher signature and Apple notarization.

## Build from source

Use a clean checkout and Python 3.12 with pip. To build all targets on an Apple Silicon Mac, install the Xcode Command Line Tools and Rosetta for the Intel smoke test. The build fetches pinned CPython archives and wheels, the .NET compiler and WebView2 libraries. SHA-256 pins are in [runtime.py](runtime.py) and [windows/build.py](windows/build.py). No code signing credentials are needed for the local builds.

```sh
python3 -m pip install -e ".[test]"
python3 -m pytest -q tests/
python3 desktop/build.py all
```

Alternatively select `mac-arm64`, `mac-x64` or `win-x64`. The Windows build also works with a .NET 8 runtime on PATH. The Mac build uses Swift, codesign and hdiutil. Its ad hoc signature is suitable for local checks. The build runs an isolated launch test on each Mac app before creating the disk images. Use `--skip-smoke` only when the target processor cannot be emulated, then launch the resulting app on a matching host. Build caches live under `build/desktop`. Final files land in `dist/desktop`. The Windows installer embeds a verified archive, a per-user uninstaller and a file manifest for upgrades.

## Publish the next version

1. Update the version in `pyproject.toml` and `src/harness_mux/__init__.py` together. Run the tests and rebuild all targets. Test installation, first launch, project selection, conversation import, updating an existing installation and uninstall on both operating systems.
2. Create a new **draft** GitHub release in the fork for the tested commit with a matching numeric tag, for example `v1.3.1`. Attach all three installers and `Desktop-SHA256SUMS.txt`. If signing or notarizing final binaries, regenerate the checksums after the last change.
3. Keep the file names below unchanged. The updater and README links use these names. Verify the uploaded asset sizes and hashes, publish as a stable release, then try **Check for updates** from the previous version.

| Platform | Stable asset name |
| --- | --- |
| macOS Apple Silicon | `Harness-Mux-mac-arm64.dmg` |
| macOS Intel | `Harness-Mux-mac-x64.dmg` |
| Windows x64 | `Harness-Mux-win-x64-setup.exe` |

If you distribute a separate fork, change `REPOSITORY` in [the desktop updater](../src/harness_mux/web/desktop.py) and the README download links before building. The standalone browser UI does not register desktop update actions.
