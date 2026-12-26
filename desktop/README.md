# Cantori desktop

[Download the app](https://victor-xiaoyu-ye.github.io/Cantori/en/) · [使用说明](../README.zh-CN.md#下载桌面版) · [Meeting guide](../docs/usage.md)

## Run the desktop app

- On macOS 13 or later, use the DMG matching the chip listed in About This Mac. Drag **Cantori.app** to Applications or another writable local folder. The Cantori menu includes **Check for Updates**. The File menu includes **New Meeting** and **Search Meetings**.
- On Windows 10 or 11 x64, install Microsoft .NET Framework 4.8 and the [Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) if missing. Run the installer as the current user. It creates a Cantori shortcut in the Start menu. On a first install, choose **Browse** to change the location. Updates and reinstalls use the registered directory. Remove it from Windows Installed apps.
- Both builds include an isolated Python interpreter and the Cantori CLI. Install and sign in to the agents separately. Open **Local environment** to check discovery. For tools in nonstandard locations, use the [driver binary settings](../docs/drivers.md). A desktop launch does not source your interactive shell configuration.
- Choose a working folder for new meetings. A linked conversation keeps its native folder. To open a particular project on launch, pass `--project PATH` to the Mac app or `--cwd PATH` to the Windows executable. On Windows, holding Shift during launch also opens the folder chooser.

The application starts its own loopback server on a random port. A private URL travels over the child's output pipe. Closing the window closes the input pipe and stops that server. Existing agent turns can continue independently. Finish active work before updating. History uses the same per-user state and CLI data directories as `cantori web`. Keep those directories outside the application bundle.

## Upgrade from Harness Mux 1.3.x to Cantori 1.4.x

The desktop app has a new name. The `hmux` command and your existing meetings and agent history stay in place. If you use **Check for Updates** in 1.3.x, the downloaded installer still has the `Harness-Mux-` prefix. It contains the same Cantori release as the matching `Cantori-` download. You only need one installer.

- **Mac** — Finish active turns and quit Harness Mux. Open the DMG, then drag **Cantori.app** to Applications. Finder keeps the old app because the filename changed. Open **Cantori.app** directly from Applications and check your meetings before removing the old **Harness Mux.app**. Replace any old Dock shortcut. Both versions use the same bundle ID, `com.victorxiaoyuye.harnessmux`. Keep the existing user state and agent data directories.
- **Windows** — Finish active turns and close Harness Mux. Run the installer under the same Windows account without uninstalling 1.3.x first. The installer upgrades in place and replaces the standard shortcut with **Cantori**.

## Updates

### Mac

Upgrading from 1.4.3 or earlier requires one last manual replacement. Launch the installed app outside the mounted disk image. On the second launch, [Sparkle](https://sparkle-project.org/documentation/customization/) asks whether it may check for updates and download them automatically. You can change both choices in the Cantori menu. If both are on, a verified update installs when you quit normally. The next launch uses the new version. macOS may ask for authorization. You can also use **Check for Updates** from the menu, welcome page or sidebar to install and restart sooner. Finish active work first.

Sparkle checks the signed feed for the installed Mac build on GitHub Releases. The app requires its own bundle identifier, a signed feed and a signed DMG before extraction. A failed signature check leaves the existing app in place. These update signatures do not confer Apple notarization. If installation fails, use the matching [manual download](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest). The app does not send chat text, project paths or session IDs to the update service.

### Windows

Run the installer once if upgrading from 1.4.4 or earlier. In the installed app, open **Check for updates → Update preferences**. Choose manual checks, notifications or automatic downloads with installation on quit. Cantori asks on the second launch if you have not chosen. To install sooner, finish your discussion, send or clear your draft, then choose **Install and restart**. Windows may ask for confirmation.

The native updater verifies an Ed25519 signature on the Windows manifest and checks the installer size and SHA-256 before staging and again before launching. It keeps the Windows Internet zone marker. The installer itself lacks an Authenticode publisher signature. See [Windows installation](windows/README.md) for prerequisites and limitations.

### Earlier versions and portable copies

Choose **Check for updates** on the welcome page or sidebar. This manual updater queries the 30 latest GitHub releases, skips drafts and prereleases, and checks the file size and GitHub SHA-256 digest. Choose **Download update**, then **Show installer**. Finish active work and quit before installing. The Windows installer does not have a publisher signature.

## Build from source

Use a clean checkout and Python 3.12 with pip. To build all targets on an Apple Silicon Mac, install the Xcode Command Line Tools and Rosetta for the Intel smoke test. The build fetches pinned CPython archives and wheels, the .NET compiler and WebView2 libraries. SHA-256 pins are in [runtime.py](runtime.py) and [windows/build.py](windows/build.py). No code signing credentials are needed for the local builds.

```sh
python3 -m pip install -e ".[test]"
python3 -m pytest -q tests/
python3 desktop/build.py all
```

Alternatively select `mac-arm64`, `mac-x64` or `win-x64`. The Windows build also works with a .NET 8 runtime on PATH. The Mac build uses Swift, codesign and hdiutil. Its ad hoc signature is suitable for local checks. The build runs an isolated launch test on each Mac app before creating the disk images. Use `--skip-smoke` only when the target processor cannot be emulated, then launch the resulting app on a matching host. Build caches live under `build/desktop`. Final files land in `dist/desktop`. The Windows installer embeds a verified archive, a per-user uninstaller and a file manifest for upgrades.

## Publish the next version

1. Update `pyproject.toml` and `src/cantori/__init__.py` together. Run the tests. For an official release, use a clean output folder and run `python3 desktop/build.py all --sign-updates` on the release Mac. Regular builds do not access the Keychain.
2. The build verifies the pinned Sparkle archive, copies the installers under their legacy names, and writes six hashes to `Desktop-SHA256SUMS.txt`. Release builds also sign both final DMGs, their feeds and the Windows manifest using the dedicated `com.victorxiaoyuye.cantori.updates` Keychain account. It must match the public key in [sparkle.py](sparkle.py) and [UpdatePackage.cs](windows/UpdatePackage.cs). Keep the private key and a secure backup outside the repository. Losing this key would require users to install a new trust anchor manually.
3. Create a **draft** release at the tested commit using a stable numeric tag such as `v1.4.6`. Upload all ten desktop files, including `appcast-arm64.xml`, `appcast-x64.xml` and `update-win-x64.txt`. Keep all three feeds available on every latest release. Their URLs follow the latest stable release, while each enclosure pins its own version. A modified installer requires fresh signatures, feeds, copies and checksums.
4. Verify uploaded sizes and hashes before publishing. Test **Check for Updates** and an install on quit on an isolated older installation. Check both architectures, Windows automatic and manual installation, project selection and history.

| Platform | Cantori installer | Identical copy for 1.3.x |
| --- | --- | --- |
| macOS Apple Silicon | `Cantori-mac-arm64.dmg` | `Harness-Mux-mac-arm64.dmg` |
| macOS Intel | `Cantori-mac-x64.dmg` | `Harness-Mux-mac-x64.dmg` |
| Windows x64 | `Cantori-win-x64-setup.exe` | `Harness-Mux-win-x64-setup.exe` |

Older installations rely on [GitHub’s repository redirects](https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository). Leave the former repository name unused to keep those redirects working. If an older app cannot check for updates, download the matching installer from [Cantori Releases](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest).

For a separate fork, change `REPOSITORY` in [the desktop updater](../src/cantori/web/desktop.py), the bundle ID in the shell and [Sparkle configuration](sparkle.py), the release URLs and the README links. Generate your own dedicated key with Sparkle’s `bin/generate_keys --account <account>`, then set your public key and account before distributing the first build. Update the public key and release URLs in both Windows updater sources too. The standalone browser UI does not register desktop update actions.
