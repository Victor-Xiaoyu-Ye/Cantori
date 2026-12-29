# Cantori

Bring your coding agents into one meeting and pick up where each conversation left off.

**[Download Cantori for macOS or Windows](https://victor-xiaoyu-ye.github.io/Cantori/en/)** · [First code review](https://victor-xiaoyu-ye.github.io/Cantori/en/guide/) · [简体中文](README.zh-CN.md)

For a first review, select a **Codex** chat and a **Claude Code** chat from the same project. Click **Import as team** and ask “What could this change break? Suggest one regression test. Leave the files untouched.”

![A Cantori design review with the original Codex conversation and seven participants](assets/diagrams/en/web-room.png)

> Cantori previews and imports history locally without calling a model. Sending a message can incur charges or change files. Codex runs with full access and no approval prompts.

<a name="desktop-downloads"></a>
<details>
<summary><strong>Install or update the desktop app</strong></summary>

**Cantori 1.5.1** · [Mac Apple Silicon](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/Cantori-mac-arm64.dmg) · [Mac Intel](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/Cantori-mac-x64.dmg) · [Windows x64](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/Cantori-win-x64-setup.exe)

- **macOS 13 or later** — Drag Cantori from the DMG into Applications or another writable local folder. Launch the installed copy.
- **Windows 10 22H2 or 11** — On first install, choose **Browse** to change the location, then **Install**. Updates keep that location. Open Cantori from Start. Requires .NET Framework 4.8 and [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/). The Windows build was cross-compiled and the full UI has not been tested on Windows.

Python is bundled. Install and sign in to the agent CLIs you want to use. To explore without an account, choose **Skip for now** and open the **Demo** meeting. Select part of a reply to quote it or ask another agent for a review. You can edit the draft before sending. Press **⌘F** or **Ctrl+F** to find a message in the meeting.

Tables, code, math and supported Mermaid diagrams render locally. Hover over a table to copy it into a spreadsheet. Copying a reply or exporting a meeting keeps the original Markdown. External images load only after confirmation.

The Mac app lacks Apple notarization and the Windows installer has no Authenticode publisher signature. Check the [release checksums](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest) before installing.

**Mac** · Coming from 1.4.3 or earlier? Replace Cantori in Applications once. Open the installed app, then enable **Check for Updates Automatically** and **Download and Install on Quit** in the Cantori menu. Once a signed update is ready, quit normally and reopen to use it. **Check for Updates** also lets you install and restart right away.

**Windows** · From 1.4.4 or earlier, quit and run the new installer once. In the installed app, choose **Check for updates → Update preferences → Download and install on quit**. Once verified, an update installs when you quit. You can also choose **Install and restart**.

</details>

<details>
<summary><strong>Which conversations can I resume?</strong></summary>

Open **Import history** to search by project and preview recent messages. Choose **Import selected** to continue one thread, or select **2–8** and choose **Import as team**. Cantori saves references, so keep the original files, account and project folders available.

| Source | What you need to resume |
| --- | --- |
| Codex, Claude Code | The original session and project directory. |
| Antigravity | The CLI uses `agy`. App history can be previewed offline. Resuming an App thread requires the original project's [sidecar](docs/harnesses/gemini.md). |
| DSH | Standard local session files. Custom presets support preview only. |
| Pi | The original session file and its project. Preview follows the active branch. |
| OpenCode | A native database session. Restore legacy JSON archives in OpenCode first. |
| Gemini CLI | The original project. Use **Locate original project** if only a folder hash was saved. |

Cantori runs the seven native CLIs on demand. You can keep their windows closed. No ACP setup is required. [History locations and troubleshooting](docs/usage.md)

</details>

<details>
<summary><strong>Compare answers and export a decision</strong></summary>

Each participant keeps its own conversation. **Parallel** asks everyone independently. **Roundtable** gives later speakers excerpts of earlier answers from the same round. Use **Share excerpt** to add a specific passage from an old conversation to your draft.

Use `@` to follow up with one agent. **Summarize** sends recent excerpts, including directed replies, to the participant you choose. Select **Export Markdown** to save the discussion.

Check recipients and working folders before sending. Meetings are stored locally in plain text. Use **Stop** to interrupt a task. Closing the window can leave accepted work running.

</details>

<details>
<summary><strong>Run in a browser or use the CLI</strong></summary>

In a trusted project directory, run Cantori from the main branch with [uv](https://docs.astral.sh/uv/).

```sh
uvx --python 3.12 --from "https://github.com/Victor-Xiaoyu-Ye/Cantori/archive/refs/heads/main.zip" cantori web
```

For a reusable CLI, run these commands in a Python 3.11+ virtual environment.

```sh
python -m pip install "https://github.com/Victor-Xiaoyu-Ye/Cantori/archive/refs/heads/main.zip"
cantori harness doctor --format text
cantori web
```

Keep the local URL private. Press Ctrl+C in the terminal to stop the server. Existing scripts can still use `hmux`. For your first CLI migration, use the installation command above. For subsequent releases, run `cantori upgrade`.

</details>

[User guide](docs/usage.md) · [Report an issue](https://github.com/Victor-Xiaoyu-Ye/Cantori/issues) · [Contribute](CONTRIBUTING.md)

Cantori allows noncommercial use, modification, and redistribution. Starting with 1.4.2, [section 4 of the license](LICENSE) restricts use of covered material by Anthropic and its agents, including scraping, training, and evaluation. Individuals may still connect Claude Code for personal noncommercial projects. Upstream MIT terms and earlier grants remain in effect.

Thanks to xukp20 and the contributors to [Harness Mux](https://github.com/xukp20/harness-mux).
