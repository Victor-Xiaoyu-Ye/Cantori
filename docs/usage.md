<a id="cli-usage--topic-index"></a>
# Cantori user guide

**English** | [简体中文](zh-CN/usage.md)

[Get the desktop app](https://victor-xiaoyu-ye.github.io/Cantori/en/) or run `cantori` in a trusted project directory after installing the Python package. To send messages, install and sign in to the [agent CLIs](drivers.md) you want to use. Cantori runs them in the background. You can keep their windows closed and skip ACP setup.

Want a tour first? Choose **Skip for now** on first launch and open the **Demo** meeting. It makes no model calls.

## Local meeting room

1. **Find a conversation.** On first launch, pick your history sources and click **Choose conversations**. Search by project directory or title. Click a title to preview recent messages. You can return via **Import history** at any time.
2. **Choose who answers.** Pick one thread and click **Import selected** to continue it. For a team, try a Codex thread and a Claude Code thread from the same project. Select **2–8 conversations** and click **Import as team**.
3. **Check the working directories and ask a question.** Choose **Parallel** for independent answers or **Roundtable** to let later speakers see excerpts of earlier replies. Try “What might this change break? Suggest one regression test each. Leave the files untouched.”

> Previews and imports stay on this device and make no model calls. Sending a message can change files and incur charges. Codex runs with full access and no approval prompts.

[Find missing conversations](#bring-in-existing-conversations) · [Discover by project](#continue-by-project) · [Follow up and summarize](#run-a-meeting) · [CLI reference](#common-cli-tasks)

### Bring in existing conversations

Cantori can read conversations created before you installed it. Use the computer and account that hold your history. Keep the original project folders and files available. Check the actual scan locations under **Import history → More agents and sources**.

- **Continue the original conversation** to keep each participant's own context. Your next message goes to the corresponding native thread.
- **Start a new chat with an excerpt** to share only the text you send. Review the draft and remove anything private. If the original conversation is unavailable, Cantori explains why and lets you decide what to do next.
- **Import selected** adds an individual entry for each checked conversation. Reimporting a thread keeps its existing entry. Cantori saves references, titles and directories, then reads excerpts on demand.

<details>
<summary>History locations and resume requirements for seven native tools and optional ACP profiles</summary>

The picker lists up to 250 recent conversations per source and shows up to 12 recent messages per preview. Some entries have no readable transcript.

| Source | Local history and requirements for resuming |
| --- | --- |
| Codex | `~/.codex/sessions` (`CODEX_HOME` or `cantori --home PATH web` changes the home directory). The original project directory must exist. |
| Claude Code | `~/.claude/projects` (or the `projects` directory under `CLAUDE_CONFIG_DIR`). The original project directory must exist. |
| Antigravity CLI | `~/.gemini/antigravity-cli`. The `agy` CLI resumes the conversation. Check the directory carefully when the original path is missing, as Cantori then uses its launch directory. |
| Antigravity App | `~/.gemini/antigravity`. You can preview local transcripts with the App closed. To continue the original session, run the [App sidecar](harnesses/gemini.md#5-native-antigravity-app-conversations) in the original project and check it with `cantori agy-app doctor`. |
| DSH | Uses `~/.dsh/sessions` or `sessions` under `DSH_HOME`. Supports plain and Zstandard-compressed JSONL files and native session IDs. Custom presets are preview only. Custom SQLite backends are unsupported. |
| Pi | Defaults to `~/.pi/agent/sessions`. Honors `PI_CODING_AGENT_DIR`, `PI_CODING_AGENT_SESSION_DIR` and the user’s `sessionDir` setting. Previews the active branch and verifies the original file, ID, project and creation time before resuming. |
| OpenCode | Reads native sessions in `~/.local/share/opencode/opencode.db`. Honors `XDG_DATA_HOME` and, with a compatible CLI, `OPENCODE_DB`. Resumes via `opencode run --session ses_…`. If you only have legacy `storage` JSON archives, preview or share excerpts here and restore the thread in OpenCode first. |
| Gemini CLI | Reads `~/.gemini/tmp/*/chats/session-*` (JSONL or legacy JSON up to 8 MiB). `GEMINI_CLI_HOME` overrides the user home. Uses `projects.json`, `.project_root` or the project hash to verify the folder. If the mapping is missing, click **Locate original project** after import and verify the full path. Resumes via `gemini --resume UUID`. |
| Optional ACP | Under **More agents and sources**, include existing Cantori ACP sessions. Previews show stored answer excerpts. Resuming depends on the adapter. Native OpenCode and Gemini CLI history works with this option off. |

</details>

### Continue by project

- Choose a project and use **Latest per agent** to replace the current selection with the latest resumable chat from each native tool in that directory. The default is your launch directory. ACP profiles are never automatically selected.
- Opt in while importing or select native tools to watch under **Import history → More agents and sources**. The sidebar suggests chats with a matching project directory on launch and when you return to the window. Refresh manually at any time. Suggestions are linked only when opened.
- The launch directory determines which meeting reopens. A different set of CLI data directories gets separate source preferences and last-room pointers. Older unscoped rooms remain available in the same state directory. Reopening never resends messages. Refresh the original thread to see work added in the CLI.
- Discovery uses the account and computer running Cantori. Windows, WSL, containers and remote hosts can have different homes. Run Cantori where the history resides. Check paths under **More agents and sources**, then restart after changing environment variables. Use `cantori harness doctor --format text` for missing executables.

### Run a meeting

1. Check **Local environment**. Detection only checks for installed executables, so verify your sign-in separately.
2. Check the working directory and invite up to eight participants. Click a name to edit its role, model settings or speaking order. You can invite the same driver twice. Open **More tools → Sessions** to see up to 100 recent local sessions. Reusing an existing session retains its context and directory. A fork starts when you send the first message.
3. **Parallel** asks each participant independently. **Roundtable** sends each participant up to 3,000 characters of each earlier successful reply in that round. Each agent keeps its own session across rounds. Use **@** to address one participant. **Summarize** sends excerpts of the latest 16 questions and successful replies, including directed exchanges, to your chosen participant.
4. Use Enter to send and Shift+Enter for a newline. Handle approval and input requests in the original client.
5. Use **Stop** to interrupt the current turns and skip remaining speakers. Closing the tab stops future submissions but leaves accepted tasks running. Reopen a meeting to refresh pending replies. If delivery is uncertain, inspect the session and request ID before resending. Codex lookups check the eight most recent turns for the matching ID.

### Local server and storage

When you start `cantori web` in a terminal, press Ctrl+C to stop the foreground server. Use `cantori web --no-open` to open the printed link yourself or `cantori web --port 8765` to choose a loopback port.

The server binds only to `127.0.0.1`. Keep the launch URL private. Its token grants local operations for the lifetime of the process. Do not forward the port. The UI forces local routing even when `HMUX_NODE` is set. Open **More tools** to find **Quick start**, **Messages** for local mail and inbox operations, and **CLI reference** for installed commands. Use the CLI for remote execution, tunnel changes and administrative tasks.

History includes prompts, roles, session IDs and replies in plain text under `<stateDir>/web`. An individual save is limited to 8 MiB. Export Markdown before deleting a meeting or starting a new one at the limit. Deleting a meeting leaves the original CLI sessions intact.

Use `cantori config show --format text` to locate the [state directory](ops-and-config.md). New installations use a `cantori` directory. Upgrades reuse the only populated default. If you see a conflict, check each path before selecting one.

<a id="v100-quick-reference"></a>
## Common CLI tasks

With the Python package installed, run `cantori --help` to list commands or `cantori create --help` for one command. Existing scripts can keep using `hmux` subcommands. Both entry points use the same `HMUX_*` environment variables, [configuration and state directories](ops-and-config.md).

<details>
<summary>Global options, remote nodes and output formats</summary>

Put global options before the subcommand. You can also launch the workspace with `python -m cantori.cli web`.

```text
cantori [-V|--version] [--config-file PATH] [--home PATH] [--state-dir PATH] [--bus-dir PATH] [--node NAME] [--binary PATH] [--app-socket PATH] [--external] [--as NAME | --sender NAME] COMMAND
```

Set `HMUX_NODE=<name>` to target a default remote SSH node (`--node local` overrides back to local; local-only commands `config`, `tunnel`, `node`, `harness`, and `gc` ignore `HMUX_NODE`). Command results are JSON by default (pass `--format text|quiet` where supported); pass `--request-id` for idempotent writes and inspect state before retrying.

</details>

| After `cantori` | Guide |
| --- | --- |
| `create --tag T`, `list --origin external`, `rename`, `section`, `cleanup`, `unarchive --manifest PATH` | [Organization and message prefixes](session-organization.md) |
| `snapshot`, `ui`, `snapshot --events --format jsonl` | [Read-only observation](snapshot-ui.md) |
| `search TERM`, `search TERM --occurrences T`, `fork --thread T --last-turn U` | [Search and inclusive forks](history-search.md) |
| `send --mode queue`, `queue list/check/update/delete/reorder`, `send --mode start --service-tier-for-turn fast` | [Codex queue and delivery](codex-queue.md) |
| `create --harness acp --agent PROFILE`, `send --session acp:ID` | [ACP v1 recovery, settings and MCP](acp-v1.md) |
| `handoff prepare`, `handoff verify` (local only) | [Send references via mail or inbox](handoff.md) |

Exit `7` means `delivery_unknown`. Keep the request ID and inspect the receipt. For Codex sends use `cantori queue check --thread T --request-id R`. See [remote capabilities](multi-node.md#v100).

## Focused Task References

| If you need... | Read |
| --- | --- |
| Codex threads (`doctor`, `server`, `models`, `read --last`, `archive/unarchive/compact`, `create/fork/resume`, `send --mode`, `--service-tier fast`, `--effort persistent`, `--reply-to`, `--external`) | [codex-threads.md](codex-threads.md) |
| Non-Codex & ACP drivers (`--harness claude\|pi\|agy\|dsh\|opencode\|gemini-cli\|acp`, `--ephemeral`, `watch`) | [drivers.md](drivers.md) |
| Offline pull-only mailbox (`mail send/check/list/read/ack`) | [mail.md](mail.md) |
| Online doorbells (`inbox`) & single/multi-target `wait` (leases, markers, exit codes `0`–`130`) | [inbox-wait.md](inbox-wait.md) |
| Multi-node SSH routing (`node add/inventory`, shared-FS `busDir`) | [multi-node.md](multi-node.md) |
| Reverse SSH tunnels (`tunnel setup/up/down/autostart`) | [tunnel.md](tunnel.md) |
| Persistent config, 1.0 migration, `gc`, `cantori upgrade`, `codex-delegation` | [ops-and-config.md](ops-and-config.md) |
| Windows Codex Desktop coexistence & Win32 ACLs | [windows.md](windows.md) |
| Per-harness setup (`codex`, `claude`, `gemini`, `dsh`, `pi`) | [harnesses/README.md](harnesses/README.md) |

## Quick Anchor Index (Legacy Links)

### Inspect and connect
See [codex-threads.md#inspect--connect](codex-threads.md#inspect--connect).

### Create, fork and resume
See [codex-threads.md#create-fork--resume](codex-threads.md#create-fork--resume).

### Send, wait and interrupt
See [codex-threads.md#send-interrupt--single-thread-wait](codex-threads.md#send-interrupt--single-thread-wait) and [inbox-wait.md#canonical-wait-exit-codes](inbox-wait.md#canonical-wait-exit-codes).

### CLI Ergonomics & Read-Only `watch` (`v0.9.0+`)
See [drivers.md#everyday-usage--cli-ergonomics](drivers.md#everyday-usage--cli-ergonomics) and [drivers.md#read-only-live-stream-cantori-watch-vs-cantori-wait](drivers.md#read-only-live-stream-cantori-watch-vs-cantori-wait).

### Multi-target wait and structured inboxes
See [inbox-wait.md](inbox-wait.md).

### Inbox commands
See [inbox-wait.md#common-path-inbox-push---wait---inbox---ack](inbox-wait.md#common-path-inbox-push---wait---inbox---ack).

### Offline pull-only mail, custom state directory, and state GC
See [mail.md](mail.md) and [ops-and-config.md](ops-and-config.md).

### Persistent configuration
See [ops-and-config.md#persistent-configuration--directory-resolution](ops-and-config.md#persistent-configuration--directory-resolution).

### Reply delivery
See [codex-threads.md#reply-delivery---reply-to--reply](codex-threads.md#reply-delivery---reply-to--reply).

### External agents
See [codex-threads.md#external-agents---external](codex-threads.md#external-agents---external).

<a id="upgrading-hmux-upgrade"></a>
### Upgrading (`cantori upgrade`)
See [ops-and-config.md#explicit-upgrading-cantori-upgrade](ops-and-config.md#explicit-upgrading-cantori-upgrade).

### Native delegation
See [ops-and-config.md#native-codex-subagent-delegation](ops-and-config.md#native-codex-subagent-delegation).
