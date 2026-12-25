# Cantori desktop

[Download the app](https://victor-xiaoyu-ye.github.io/Cantori/en/) · [使用说明](../README.zh-CN.md#下载桌面版) · [Meeting guide](../docs/usage.md)

## Run the desktop app

- On macOS 13 or later, use the DMG matching the chip listed in About This Mac. Drag **Cantori.app** to Applications. The Cantori menu includes **Check for Updates**. The File menu includes **New Meeting** and **Search Meetings**.
- On Windows 10 or 11 x64, install Microsoft .NET Framework 4.8 and the [Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) if missing. Run the installer as the current user. It creates a Cantori shortcut in the Start menu. For upgrade compatibility, even a new installation uses `%LOCALAPPDATA%\Programs\Harness Mux\Cantori.exe`. Remove it from Windows Installed apps.
- Both builds include an isolated Python interpreter and the Cantori CLI. Install and sign in to the agents separately. Open **Local environment** to check discovery. For tools in nonstandard locations, use the [driver binary settings](../docs/drivers.md). A desktop launch does not source your interactive shell configuration.
- Choose a working folder for new meetings. A linked conversation keeps its native folder. To open a particular project on launch, pass `--project PATH` to the Mac app or `--cwd PATH` to the Windows executable. On Windows, holding Shift during launch also opens the folder chooser.

The application starts its own loopback server on a random port. A private URL travels over the child's output pipe. Closing the window closes the input pipe and stops that server. Existing agent turns can continue independently. Finish active work before updating. History uses the same per-user state and CLI data directories as `cantori web`. Keep those directories outside the application bundle.

## Upgrade from Harness Mux 1.3.x to Cantori 1.4.1

The desktop app has a new name. The `hmux` command and your existing meetings and agent history stay in place. If you use **Check for Updates** in 1.3.x, the downloaded installer still has the `Harness-Mux-` prefix. It contains the same Cantori release as the matching `Cantori-` download. You only need one installer.

- **Mac** — Finish active turns and quit Harness Mux. Open the DMG, then drag **Cantori.app** to Applications. Finder keeps the old app because the filename changed. Open **Cantori.app** directly from Applications and check your meetings before removing the old **Harness Mux.app**. Replace any old Dock shortcut. Both versions use the same bundle ID, `com.victorxiaoyuye.harnessmux`. Keep the existing user state and agent data directories.
- **Windows** — Finish active turns and close Harness Mux. Run the installer under the same Windows account without uninstalling 1.3.x first. The installer upgrades in place and replaces the standard shortcut with **Cantori**.

## Updates

Choose **Check for updates** on the welcome page or sidebar. Network access for updates is manual. The app queries the 30 latest [GitHub releases of Victor-Xiaoyu-Ye/Cantori](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases). It skips drafts, prereleases, older versions and releases without a matching installer. A stable tag has the form `vMAJOR.MINOR.PATCH`. The app does not send chat text, project paths or session IDs to the update service.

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

1. Update the version in `pyproject.toml` and `src/cantori/__init__.py` together. Run the tests and build all targets with `python3 desktop/build.py all`. The build copies the three finished installers under their legacy names and writes all six hashes to `Desktop-SHA256SUMS.txt`. A single-target build produces only the Cantori installer.
2. If you sign or notarize binaries after packaging, refresh the legacy copies and regenerate the checksums after the last change. Test installation, first launch, project selection, conversation import, updating an existing installation and uninstall on both operating systems.
3. Create a new **draft** GitHub release in the fork for the tested commit with a matching numeric tag, for example `v1.4.1`. Upload all seven files in the release set, including the checksum file. Keep the names below unchanged so both generations of the updater can find their packages.
4. Verify the uploaded asset sizes and hashes, publish as a stable release, then try **Check for Updates** from the previous version.

| Platform | Cantori installer | Identical copy for 1.3.x |
| --- | --- | --- |
| macOS Apple Silicon | `Cantori-mac-arm64.dmg` | `Harness-Mux-mac-arm64.dmg` |
| macOS Intel | `Cantori-mac-x64.dmg` | `Harness-Mux-mac-x64.dmg` |
| Windows x64 | `Cantori-win-x64-setup.exe` | `Harness-Mux-win-x64-setup.exe` |

Older installations rely on [GitHub’s repository redirects](https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository). Leave the former repository name unused to keep those redirects working. If an older app cannot check for updates, download the matching installer from [Cantori Releases](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest).

If you distribute a separate fork, change `REPOSITORY` in [the desktop updater](../src/cantori/web/desktop.py) and the README download links before building. The standalone browser UI does not register desktop update actions.
