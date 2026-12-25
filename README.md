<div align="center">

# Harness Mux · GUI + CLI

**Continue your Codex, Claude Code, Antigravity, DSH, Pi, OpenCode and Gemini CLI conversations together in one local workspace.**

This fork adds Windows and macOS desktop apps and a browser GUI to <a href="https://github.com/xukp20/harness-mux">xukp20/harness-mux</a> and keeps the original <code>hmux</code> CLI.

<p>
  <strong>English</strong> | <a href="README.zh-CN.md">简体中文</a>
</p>

<p>
  <img src="https://img.shields.io/badge/version-1.3.2-blue?style=flat-square" alt="Version 1.3.2" />
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/harnesses-Codex%20%7C%20Claude%20%7C%20Antigravity%20%7C%20DSH%20%7C%20Pi%20%7C%20OpenCode%20%7C%20Gemini%20CLI%20%7C%20ACP-0f766e?style=flat-square" alt="Codex, Claude, Antigravity, DSH, Pi, OpenCode, Gemini CLI, ACP" />
  <img src="https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-1f2937?style=flat-square" alt="Linux, macOS, Windows" />
  <img src="https://img.shields.io/badge/license-MIT-64748b?style=flat-square" alt="MIT License" />
</p>

<p>
  <a href="#desktop-downloads">Desktop downloads</a> · <a href="#web-gui">Browser version</a> ·
  <a href="#your-first-meeting">First Meeting</a> ·
  <a href="#what-it-does">What It Does</a> ·
  <a href="#supported-harnesses">Harnesses</a> ·
  <a href="#quick-start">CLI Examples</a> ·
  <a href="#install">Install</a> ·
  <a href="#documentation">Docs</a>
</p>

</div>

## Desktop downloads

[Windows x64 installer](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest/download/Harness-Mux-win-x64-setup.exe) · [Mac Apple Silicon](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest/download/Harness-Mux-mac-arm64.dmg) · [Mac Intel](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest/download/Harness-Mux-mac-x64.dmg)

The desktop app bundles Python and hmux. Install and sign in to the agent CLIs you use, then open Harness Mux and choose **Import as team** to continue existing conversations. Use the folder picker to select a project for a new meeting. Linked threads keep their original directories.

- **Windows 10 22H2 / 11 x64**. Run the per-user installer and open Harness Mux from Start. Requires .NET Framework 4.8 and [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). This build was cross-compiled and has not been run on a Windows machine.
- **macOS 13 or later**. Check the chip in About This Mac. Open the corresponding DMG and drag Harness Mux into Applications.
- **Code signing**. The Mac app is ad hoc signed and lacks Apple notarization. The Windows installer has no publisher signature. Your OS may warn or block installation. Check the [release page](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest) and SHA-256 checksums. On managed devices, the browser version below is also available.
- **Appearance**. Desktop and browser windows follow the system theme by default. Open the appearance menu at the top right to choose **Use system setting**, **Light** or **Dark**. The app remembers your choice for this local profile.
- **Updates**. Select **Check for updates** on the welcome page or sidebar. The app checks this fork’s stable releases on demand, downloads the matching package and verifies its SHA-256. Select **Show installer**, finish your work and quit the app. Run the installer on Windows or replace the app on Mac. Meetings and CLI history live outside the app directory and survive upgrades.
- **Mac v1.3.0 users**. Download the DMG above once to upgrade. Version 1.3.1 fixes in-app downloads on macOS.

[Desktop build and release guide](https://github.com/Victor-Xiaoyu-Ye/harness-mux/blob/main/desktop/README.md)

## Web GUI

With [uv](https://docs.astral.sh/uv/) installed, open a terminal in a trusted project directory and run this command to launch the GUI from this fork. The first run downloads the project, its dependencies and Python 3.12 if needed.

```bash
uvx --python 3.12 --from "https://github.com/Victor-Xiaoyu-Ye/harness-mux/archive/refs/heads/main.zip" hmux web
```

<details>
<summary>Install with Python 3.11+ and pip instead</summary>

Create a separate environment once. On macOS or Linux, use a Python 3.11+ installation.

```bash
python3 -m venv "$HOME/.venvs/hmux-gui"
source "$HOME/.venvs/hmux-gui/bin/activate"
python -m pip install "https://github.com/Victor-Xiaoyu-Ye/harness-mux/archive/refs/heads/main.zip"
hmux web
```

On Windows, use Command Prompt (`cmd.exe`).

```bat
py -3 -m venv "%USERPROFILE%\.venvs\hmux-gui"
call "%USERPROFILE%\.venvs\hmux-gui\Scripts\activate.bat"
python -m pip install "https://github.com/Victor-Xiaoyu-Ye/harness-mux/archive/refs/heads/main.zip"
hmux web
```

For subsequent launches, repeat the activation line in your project directory and run `hmux web`. If `web` is missing, check that you activated this environment. The upstream v1.2.0 release predates the GUI.

</details>

To update a previously cached install, replace `uvx` with `uvx --refresh` in the command above. The browser opens automatically. Keep the terminal running and the launch URL private. **Try the Demo** under **Recent meetings** without calling a model. Press Ctrl+C in the terminal to stop the server.

### Bring your conversations into hmux

![First launch with seven local history sources](assets/diagrams/en/web-history.png)

1. **Choose sources** on first launch, or use **Import history** in the sidebar at any time. Search by title or project, preview a thread and tick the conversations you want. Choose a project and use **Latest per agent** to select the most recent resumable thread for each available native tool. You can skip this step.
2. **Import selected** to keep each thread in the sidebar. To work with them together, select **2–8** and click **Import as team**. Each member keeps its original context. Click an agent in the diagram for a direct question, or the center for everyone.
3. **Check the working directories and recipients** before sending. For example, ask Codex to review the implementation, Claude Code to check edge cases and Antigravity to look for performance risks. Use **Share excerpt** to include specific earlier messages in the team draft.

**Pick up where you left off.** Enable discovery to see unlinked chats from your launch directory when you open or return to the app. A chat is linked when you click it. Restarting in that directory reopens the last meeting, its team and discussion mode. Under **Import history → More agents and sources**, check the paths or change which native tools to watch.

**First time using hmux?** Select OpenCode and Gemini CLI in **Import history**, choose a conversation from each in the same project and click **Import as team**. hmux runs `opencode` and `gemini` in the background with each thread’s original ID and working directory. All seven native tools work without ACP. If Gemini CLI saved only a project hash, use **Locate original project** after import. Restore JSON-only OpenCode archives in OpenCode first. [History paths and limits](docs/usage.md)

**More agents** are available under **Invite agent → More agents · optional ACP**. Choose Cursor, GitHub Copilot, Qwen Code, Factory Droid or a custom profile. Existing hmux ACP sessions retain their original connection and rely on adapter support for resuming.

Discovery and import run locally without model calls. The workspace saves references, titles and project information. Keep the original files for previews and native continuation. For **Antigravity App**, resuming the actual thread requires the original project's [sidecar](docs/harnesses/gemini.md#5-native-antigravity-app-conversations). Offline, review an excerpt and start a new CLI chat or add it to your meeting draft. **Antigravity CLI** can resume directly with `agy`.

![A team built from seven conversations with example data](assets/diagrams/en/web-room.png)

### Your first meeting

**By default, you only need the meeting room open.** Once you have configured the CLIs you want to use, hmux runs their native drivers on demand and reuses the session for follow-ups. No extra terminal windows or ACP setup are required. New meetings preselect only native drivers. You can explicitly invite an ACP agent or import its session.

1. **Choose participants.** Check **Local environment** and sign in to the [agent CLIs](docs/harnesses/README.md) you want to use. Click **Invite agent** or reuse a session from **Sessions**. You can invite the same driver twice and assign different roles, such as reviewer and tester.
2. **Choose a discussion mode.** Use **Parallel** for independent answers. In **Roundtable**, later speakers receive excerpts of earlier replies from the same round. Click a participant to change the model, role or speaking order.
3. **Check the project folder** and try this prompt. “Review the current changes. Identify the biggest regression risk and propose one test to catch it. Leave files unchanged.”
4. **Follow up with @** or select **Summarize** and choose who will write the notes. Use the download button to export Markdown.

> Live agents use their CLI permissions and may edit files or incur charges. Codex has full access without approval prompts. Meeting history is saved locally in plain text. See the [meeting guide](docs/usage.md#local-meeting-room) for sharing, storage and interruption details.

---

## New in v1.2.0

- **Multi-project Antigravity App sidecars & notifications**: keep the default `hmux` project isolated and attach existing App projects with `hmux agy-app attach --project <NAME> --apply`, create with `--app-project`, wake same-project conversations via `hmux agy-app notify`, or adopt idle manual conversations via `hmux agy-app adopt`. See [Antigravity App guide](docs/harnesses/gemini.md#agy-app).
- **Full-text replies, exact turn re-entry & delta summaries**: automatic `transcript_full.jsonl` recovery eliminates `<truncated ... bytes>` in App replies; non-Codex `wait`/`read` support `--turn`, `--request-id`, and `--from-now`; new `hmux recover --request-id` and `hmux digest --consumer` provide 4-state reconciliation and delta-only progress/blocker summaries locally or over `--node`.

## What It Does

<p align="center">
  <img src="assets/diagrams/en/overview-architecture.png" alt="Harness Mux architecture overview" width="100%" />
</p>

`harness-mux` connects multiple AI coding agents on one machine or across Linux / macOS / Windows hosts — **without patching host agents or running any public relay daemon**:

1. **Equal Layer 1 Multi-Harness Drivers + Universal ACP (`--harness`)**: Drive 7 native harnesses (`codex`, `claude`, `pi`, `agy`, `dsh`, `opencode`, `gemini-cli`) plus any [Agent Client Protocol (ACP)](https://agentclientprotocol.com) CLI (`--harness acp --agent <profile>`) locally or over SSH through one CLI (`create`, `send`, `list --harness all`, `read`, `status`, `watch`, `interrupt`, `fork`, `wait`). Non-Codex harnesses require **zero `codex` binary**; Codex keeps its native `app-server` SSOT and lets your official subscription Codex App coexist with isolated third-party provider servers.
2. **Zero-Intrusion Layer 2 Collaboration Bus (`mail` + `inbox`)**: Connect any combination of agents via **pull-only offline `mail`** (never interrupts; constant 4 files per scope) or **receiver-armed live `inbox` doorbells** (POSIX `AF_UNIX` datagram with automatic polling fallback; single-directory `busDir` isolation for sandboxes; never injects into external agent servers).
3. **Zero-Daemon Cross-OS Multi-Node & Reverse Tunnels (`hmux node` / `hmux tunnel`)**: Route across Linux, macOS, and Windows over your existing OpenSSH config (`~/.ssh/config`, keys, `ProxyJump`). NAT-bound laptops and desktops can expose loopback-only reverse tunnels on demand via `hmux tunnel up` (with optional user-level login auto-start via `hmux tunnel autostart`).
4. **Safe by Default & Resilient Across CLI Updates**: Read-only diagnostics (`doctor`, `harness doctor`), preview-first mutations (`--dry-run` + deterministic `planHash`), exclusive consumer wait leases, and shallow generic JSON/text fallback (`schemaFallback`) so upstream CLI format changes never silently drop output.

---

## Supported Harnesses

| Harness | Layer 1 Driver (`--harness`) | Layer 2 Bus (`mail` / `inbox`) | Verified CLI / Profiles | Setup Guide |
| --- | --- | --- | --- | --- |
| **Codex** | Native `app-server` SSOT + multi-provider isolation | Full (`agent-mailbox`) | `0.162.0` – `0.174.0` (earlier Win/Linux/macOS checks)<br>`0.177.3` (local Linux schema checks and isolated tests) | [docs/harnesses/codex.md](docs/harnesses/codex.md) |
| **Claude Code** | Native detached CLI (`stream-json`, `fork`, `--permission-mode`) | Full (`agent-mailbox`) | `2.1.337` – `2.1.339` (Win/Linux/macOS) | [docs/harnesses/claude.md](docs/harnesses/claude.md) |
| **Antigravity / AGY** | App sidecar or detached CLI (`agy` `stream-json`, `--effort`, `--permission-mode`) | Full (`agent-mailbox`) | `agy 1.5.26` (Win/Linux/macOS) | [docs/harnesses/gemini.md](docs/harnesses/gemini.md) |
| **DSH** | Native detached CLI (`--profile headless --json`, `--permission-mode`) | Full (`agent-mailbox`) | `0.2.2-rc.5` (Win/Linux/macOS) | [docs/harnesses/dsh.md](docs/harnesses/dsh.md) |
| **Pi** | Native detached CLI (`--mode json`, `--provider`, `--effort`, `fork`) | Full (`agent-mailbox`) | `0.73.0`, `1.8.0` (Win/Linux/macOS) | [docs/harnesses/pi.md](docs/harnesses/pi.md) |
| **OpenCode** | Native `opencode run --format json --session` | `hmux` CLI | `1.19.6` (macOS, local mock model) | [Native drivers](docs/drivers.md) |
| **Gemini CLI** | Native `gemini --output-format stream-json --resume` | `hmux` CLI | `0.74.1` (macOS, local mock model) | [Native drivers](docs/drivers.md) |
| **ACP (Universal)** | Pure-stdlib ACP JSON-RPC 2.0 over stdio (`--harness acp --agent <profile>`) | Full (`hmux` CLI) | Built-in: `cursor`, `opencode`, `copilot`, `gemini-cli`, `qwen`, `droid` + custom `config.json` | [docs/drivers.md](docs/drivers.md) |
| **Shell / CI** | — | Full (`hmux` CLI) | Any POSIX / PowerShell | [docs/harnesses/README.md](docs/harnesses/README.md) |

> `hmux harness doctor --format text` checks all seven native drivers and optional ACP profiles. OpenCode and Gemini CLI use their own signed-in tools without `hmux harness setup`. Choose `--harness gemini-cli` for Google Gemini CLI. The older `--harness gemini` alias still selects Antigravity (`agy`).

---

## Quick Start

Use [`hmux web`](#web-gui) for local meetings, `hmux ui` for the read-only terminal view, and the CLI examples below for local and remote workflows.

### 1. Drive Any Harness Locally or Remotely (Layer 1)

```bash
# Launch a detached Claude or Pi session (no codex binary needed)
hmux create --harness claude --cwd /abs/repo --permission-mode accept-edits \
  --message "Audit the auth changes and end with READY." --consumer lead --wait

# Follow up idempotently and wake on a marker (line or substring)
hmux send --session <SESSION_ID> --message "Add unit tests." --request-id req-2 --consumer lead
hmux wait --session claude:<SESSION_ID> --wake-on-marker READY --marker-match substring --consumer lead

# List sessions across all harnesses, watch live (read-only), or drive ACP agents
hmux list --harness all --limit 10 --format text
hmux watch --session last --format text
hmux create --harness acp --agent cursor --cwd /abs/repo --message "Review diff" --wait --format quiet
git diff | hmux send --session last --message-file - --message "Check edge cases" --wait --format quiet
hmux create --harness claude --ephemeral --wait --format quiet --message "Summarize README.md"
hmux --node mac-mini create --harness pi --provider openai --model gpt-5 --message "Run checks" --wait
```

### 2. Peer Messaging: Offline Mail & Live Doorbells (Layer 2)

```bash
# Offline pull-only mail (zero interruption; --new required for unseen recipients)
hmux mail send --as worker-a --scope myproj --to lead --new --subject "Stage 1 ready" --body "See report.md"
hmux mail check --as lead --scope myproj --format text
hmux mail read --id m-1 --scope myproj --format md
hmux mail ack --as lead --scope myproj --id m-1

# Online receiver-armed doorbell (zero CPU polling on POSIX, auto fallback on Windows/sandboxes)
hmux wait --inbox coord --inbox-kind blocked --inbox-kind milestone --consumer lead --timeout 3600
hmux inbox push --as worker-a --channel coord --kind milestone --summary "Tests green" --request-id ev-1
```

### 3. On-Demand Reverse SSH Tunnel (NAT Workstations)

```bash
# Preview adaptive setup, then start a loopback-only reverse tunnel to a bridge host
hmux tunnel setup <bridge> --name win-laptop --remote-port 22345 --dry-run --format text
hmux tunnel up win-laptop --register-as win-laptop --remote-os windows --reconnect
hmux tunnel status win-laptop
hmux tunnel down win-laptop
```

### 4. Multi-Provider Codex Isolation

```bash
# Keep official Codex App untouched while running an isolated third-party provider thread
hmux create --provider my-provider --title "Deep Audit" --cwd /abs/repo --model gpt-6.2-sol --effort high
hmux send --thread <WORK_THREAD> --message "Verify edge cases" --reply-to <OFFICIAL_LEAD_THREAD>
hmux models --provider my-provider --format text
hmux read --thread <WORK_THREAD> --last --format quiet
```

Codex rejects `--permission-mode` with exit `2`. Tasks use full access with no approval prompts. See [Codex threads](docs/codex-threads.md) for archive, restore and potentially billable asynchronous compaction.

---

## Install

**Looking for the GUI?** Use the [GUI installation instructions](#web-gui) above. The packages below are upstream CLI releases.

### Option 1: Portable Release Bundle (Recommended, Installs Skills and Dependencies)

Download `harness-mux-v1.2.0-bundle.tar.gz` (or `.zip`) from [GitHub Releases](https://github.com/xukp20/harness-mux/releases), extract it, and run:

```bash
python scripts/install.py --target all --external-home ~/.gemini/config
```

### Option 2: CLI Wheel Only

```bash
python -m pip install harness_mux-1.2.0-py3-none-any.whl
hmux doctor
```

### Explicit One-Line Upgrade (No Silent Auto-Updates)

```bash
hmux upgrade --check --format text          # Read-only check against latest GitHub Release
hmux upgrade --format text                  # Download, verify SHA256SUMS.txt, upgrade tool-sources & wheel
hmux upgrade --from-file ./bundle.tar.gz    # Offline upgrade for air-gapped hosts
hmux --node mac-local upgrade --format text # Push verified bundle over SSH to a registered node
```

> **Upgrading from 0.x? Install 0.10.3 first.** Drain pending writes and [migrate launchers and settings](docs/session-organization.md#upgrade-and-rollback) before running `hmux upgrade --version 1.0.0 --accept-breaking`. Direct pip wheel installs bypass the guard.

---

## Documentation

| Guide | What It Covers |
| --- | --- |
| [Web GUI](docs/usage.md#local-meeting-room) | Import local conversations, assign roles, run discussions and export notes |
| [Session organization](docs/session-organization.md) | Tags, origins, titles, message prefixes, Codex sections and reversible archives |
| [Multi-Harness Drivers](docs/drivers.md) | Layer 1 `--harness codex\|claude\|pi\|agy\|dsh\|acp`, ACP profiles & invariants, capability matrix, `watch` vs `wait`, `schemaFallback` |
| [Codex Layer 1 Threads](docs/codex-threads.md) | Codex `doctor`, `server`, `create/fork/resume`, `send --mode`, `--reply-to`, `defaultProviderMode`, `--external` attribution |
| [Offline Mail](docs/mail.md) | Layer 2 pull-only `hmux mail` (`send/check/list/read/ack`), `--scope`, `--broadcast`, `--notify-inbox`, 64 KiB cap |
| [Online Wakeups & `wait`](docs/inbox-wait.md) | `hmux inbox`, single & multi-target `wait`, `--consumer` leases, `--wake-on-marker`, `--doorbell`, exit codes (`0`–`130`) |
| [Messaging & 4-Skill Overview](docs/messaging.md) | Layer 2 overview, Mail vs Inbox comparison, 4 orthogonal skills (`agent-mailbox`, `hmux-sessions`, `codex-provider-external`, `codex-provider-tasks`) |
| [Multi-Node & Cross-OS](docs/multi-node.md) | Zero-daemon SSH JSON-RPC, 4-layer model (`node` / `provider` / `harness` / `session`), optional shared `busDir` |
| [Reverse SSH Tunnels](docs/tunnel.md) | `hmux tunnel setup / up / down / status / list`, bridge loopback checks, ephemeral registration, user-level `tunnel autostart` |
| [Ops, Config, GC & Upgrade](docs/ops-and-config.md) | Persistent `config`, 1.0 migration, `hmux gc`, explicit `hmux upgrade`, standalone `codex-delegation` |
| [CLI Topic Index](docs/usage.md) | Global flags summary and quick links to all focused task references |
| [Architecture & Safety](docs/architecture.md) | Storage layout, multi-provider Codex isolation, doorbell internals, safety boundaries |
| [Windows Platform Guide](docs/windows.md) | Codex Desktop `stdio://` coexistence, Win32 ACL socket security, PowerShell / OpenSSH tips |
| [Per-Harness Setup](docs/harnesses/README.md) | Dedicated guides for [Codex](docs/harnesses/codex.md), [Claude Code](docs/harnesses/claude.md), [Gemini/AGY](docs/harnesses/gemini.md), [DSH](docs/harnesses/dsh.md), [Pi](docs/harnesses/pi.md) |

Additional references: [CHANGELOG.md](CHANGELOG.md) · [CONTRIBUTING.md](CONTRIBUTING.md)

---

## Related Projects & Acknowledgments

- **[Agent Client Protocol (ACP)](https://agentclientprotocol.com)** — open JSON-RPC protocol for driving coding agents over stdio, supported directly by `hmux --harness acp --agent <profile>`.
- **[`openclaw/acpx`](https://github.com/openclaw/acpx)** — headless ACP CLI client whose ergonomics (`--format quiet`, stdin piping, read-only session streaming, ACP lifecycle edge cases) inspired several CLI improvements in `v0.9.0`.
- **[`xukp20/codex-delegation`](https://github.com/xukp20/codex-delegation)** — companion repository for native Codex subagent delegation prompts.

---

## Validation, Compatibility & License

- **Run tests**: `pytest -v` (or `HMUX_TEST_BINARY=/path/to/codex pytest -v` for live native Codex App Server tests).
- **Requirements**: Python `3.11+` on Linux, macOS, and Windows.
- **Feedback & Community**: Report issues on [GitHub Issues](https://github.com/xukp20/harness-mux/issues). Thanks to the [LINUX DO](https://linux.do/) community for feedback and discussion.

<p align="center">
  Released under the <a href="LICENSE">MIT License</a>.
</p>
