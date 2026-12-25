# CLI Usage & Topic Index

**English** | [简体中文](zh-CN/usage.md)

Install the Cantori Python package from this fork and run `cantori` to open the local workspace. The examples below use the compatible `hmux` entry point. Global options precede the command:

```text
hmux [-V|--version] [--config-file PATH] [--home PATH] [--state-dir PATH] [--bus-dir PATH] [--node NAME] [--binary PATH] [--app-socket PATH] [--external] [--as NAME | --sender NAME] COMMAND
```

Set `HMUX_NODE=<name>` to target a default remote SSH node (`--node local` overrides back to local; local-only commands `config`, `tunnel`, `node`, `harness`, and `gc` ignore `HMUX_NODE`). Command results are JSON by default (pass `--format text|quiet` where supported); pass `--request-id` for idempotent writes and inspect state before retrying.

## Local meeting room

Start `hmux web` in a trusted project directory. This opens a browser and keeps the server in the foreground until you press Ctrl+C. Use `hmux web --no-open` to open the printed link yourself, or `--port 8765` to select a loopback port. The page includes a static demo and a quick start guide.

Install and sign in to the [drivers](drivers.md) you want to use. By default, hmux runs the native CLIs in the background. You can leave their other windows closed. No ACP setup is required.

### Bring in existing conversations

1. On first launch, choose any combination of **Codex**, **Claude Code**, **Antigravity**, **DSH**, **Pi**, **OpenCode** and **Gemini CLI**, then click **Choose conversations**. You can skip this step and reopen **Import history** from the sidebar at any time.
2. Search by title or project directory. Click a title to preview recent messages, then check the conversations you want to bring in. **Import selected** adds a separate entry for each conversation. Importing the same conversation again keeps its existing entry.
3. To work across conversations, select **2–8** and click **Import as team**. For example, invite a Codex implementation thread and a Claude Code review thread into a roundtable. Check each participant's working directory before sending.

- **Continue the original conversation** to keep its native context. Your next message goes to that same session.
- **Start a new chat with an excerpt** when the original session is unavailable or you want a fresh start. Only the text you send carries over to the new chat. Review the draft and remove anything you don't want to share with the recipients.

Discovery, previews and imports run locally without calling a model or changing the original conversations. hmux saves references, titles and directory information. It reads recent excerpts on demand, so keep the original files. The picker lists up to 250 recent conversations per source and shows up to 12 recent messages per preview. Some entries have no readable transcript.

| Source | Local history and requirements for resuming |
| --- | --- |
| Codex | `~/.codex/sessions` (`CODEX_HOME` or `hmux --home PATH web` changes the home directory). The original project directory must exist. |
| Claude Code | `~/.claude/projects` (or the `projects` directory under `CLAUDE_CONFIG_DIR`). The original project directory must exist. |
| Antigravity CLI | `~/.gemini/antigravity-cli`. The `agy` CLI resumes the conversation. Check the directory carefully when the original path is missing, as hmux then uses its launch directory. |
| Antigravity App | `~/.gemini/antigravity`. You can preview local transcripts with the App closed. To continue the original session, run the [App sidecar](harnesses/gemini.md#5-native-antigravity-app-conversations) in the original project and check it with `hmux agy-app doctor`. |
| DSH | Uses `~/.dsh/sessions` or `sessions` under `DSH_HOME`. Supports plain and Zstandard-compressed JSONL files and native session IDs. Custom presets are preview only. Custom SQLite backends are unsupported. |
| Pi | Defaults to `~/.pi/agent/sessions`. Honors `PI_CODING_AGENT_DIR`, `PI_CODING_AGENT_SESSION_DIR` and the user’s `sessionDir` setting. Previews the active branch and verifies the original file, ID, project and creation time before resuming. |
| OpenCode | Reads native sessions in `~/.local/share/opencode/opencode.db`. Honors `XDG_DATA_HOME` and, with a compatible CLI, `OPENCODE_DB`. Resumes via `opencode run --session ses_…`. If you only have legacy `storage` JSON archives, preview or share excerpts here and restore the thread in OpenCode first. |
| Gemini CLI | Reads `~/.gemini/tmp/*/chats/session-*` (JSONL or legacy JSON up to 8 MiB). `GEMINI_CLI_HOME` overrides the user home. Uses `projects.json`, `.project_root` or the project hash to verify the folder. If the mapping is missing, click **Locate original project** after import and verify the full path. Resumes via `gemini --resume UUID`. |
| Optional ACP | Under **More agents and sources**, include existing hmux ACP sessions. Previews show stored answer excerpts. Resuming depends on the adapter. Native OpenCode and Gemini CLI history works with this option off. |

No previous hmux usage is required. Start with the original account and device and keep the project and local history available. If a thread cannot resume, hmux explains why and never silently switches to ACP or creates an empty session.

### Continue by project

- Choose a project and use **Latest per agent** to replace the current selection with the latest resumable chat from each native tool in that directory. The default is your launch directory. ACP profiles are never automatically selected.
- Opt in while importing or select native tools to watch under **Import history → More agents and sources**. The sidebar suggests chats with a matching project directory on launch and when you return to the window. Refresh manually at any time. Suggestions are linked only when opened.
- The launch directory determines which meeting reopens. A different set of CLI data directories gets separate source preferences and last-room pointers. Older unscoped rooms remain available in the same state directory. Reopening never resends messages. Refresh the original thread to see work added in the CLI.
- Discovery uses the account and computer running hmux. Windows, WSL, containers and remote hosts can have different homes. Run hmux where the history resides. Check paths under **More agents and sources**, then restart after changing environment variables. Use `hmux harness doctor --format text` for missing executables.

### Run a meeting

![Choosing participants in the meeting room](../assets/diagrams/en/web-room.png)

1. Check **Local environment**. Detection only checks for installed executables, so verify your sign-in separately.
2. Check the working directory and invite up to eight participants. Click a name to edit its role, model settings or speaking order. You can invite the same driver twice. **Sessions** shows up to 100 recent local sessions. Reusing an existing session retains its context and directory. A fork starts when you send the first message.
3. **Parallel** asks each participant independently. **Roundtable** sends each participant up to 3,000 characters of each earlier successful reply in that round. Each agent keeps its own session across rounds. Use **@** to address one participant. **Summarize** sends excerpts of the latest 16 questions and successful replies, including directed exchanges, to your chosen participant.
4. Use Enter to send and Shift+Enter for a newline. Review permissions before sending. Agents can edit files concurrently and incur charges. Codex runs with full access without approval prompts. Handle approval and input requests in the original client.
5. Use **Stop** to interrupt the current turns and skip remaining speakers. Closing the tab stops future submissions but leaves accepted tasks running. Reopen a meeting to refresh pending replies. If delivery is uncertain, inspect the session and request ID before resending. Codex lookups check the eight most recent turns for the matching ID.

The server binds only to `127.0.0.1`. Keep the launch URL private. Its token grants local operations for the lifetime of the process. Do not forward the port. The UI forces local routing even when `HMUX_NODE` is set. **Messages** supports local mail and inbox operations. Use the CLI for remote execution, tunnel changes and administrative tasks. **CLI reference** lists the installed commands.

History includes prompts, roles, session IDs and replies in plain text under `<stateDir>/web`. An individual save is limited to 8 MiB. Export Markdown before deleting a meeting or starting a new one at the limit. Deleting a meeting leaves the original CLI sessions intact.

## v1.0.0 quick reference

| After `hmux` | Guide |
| --- | --- |
| `create --tag T`, `list --origin external`, `rename`, `section`, `cleanup`, `unarchive --manifest PATH` | [Organization and message prefixes](session-organization.md) |
| `snapshot`, `ui`, `snapshot --events --format jsonl` | [Read-only observation](snapshot-ui.md) |
| `search TERM`, `search TERM --occurrences T`, `fork --thread T --last-turn U` | [Search and inclusive forks](history-search.md) |
| `send --mode queue`, `queue list/check/update/delete/reorder`, `send --mode start --service-tier-for-turn fast` | [Codex queue and delivery](codex-queue.md) |
| `create --harness acp --agent PROFILE`, `send --session acp:ID` | [ACP v1 recovery, settings and MCP](acp-v1.md) |
| `handoff prepare`, `handoff verify` (local only) | [Send references via mail or inbox](handoff.md) |

Exit `7` means `delivery_unknown`. Keep the request ID and inspect the receipt. For Codex sends use `hmux queue check --thread T --request-id R`. See [remote capabilities](multi-node.md#v100).

## Focused Task References

| If you need... | Read |
| --- | --- |
| Codex threads (`doctor`, `server`, `models`, `read --last`, `archive/unarchive/compact`, `create/fork/resume`, `send --mode`, `--service-tier fast`, `--effort persistent`, `--reply-to`, `--external`) | [codex-threads.md](codex-threads.md) |
| Non-Codex & ACP drivers (`--harness claude\|pi\|agy\|dsh\|opencode\|gemini-cli\|acp`, `--ephemeral`, `watch`) | [drivers.md](drivers.md) |
| Offline pull-only mailbox (`mail send/check/list/read/ack`) | [mail.md](mail.md) |
| Online doorbells (`inbox`) & single/multi-target `wait` (leases, markers, exit codes `0`–`130`) | [inbox-wait.md](inbox-wait.md) |
| Multi-node SSH routing (`node add/inventory`, shared-FS `busDir`) | [multi-node.md](multi-node.md) |
| Reverse SSH tunnels (`tunnel setup/up/down/autostart`) | [tunnel.md](tunnel.md) |
| Persistent config, 1.0 migration, `gc`, `hmux upgrade`, `codex-delegation` | [ops-and-config.md](ops-and-config.md) |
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
See [drivers.md#everyday-usage--cli-ergonomics](drivers.md#everyday-usage--cli-ergonomics) and [drivers.md#read-only-live-stream-hmux-watch-vs-hmux-wait](drivers.md#read-only-live-stream-hmux-watch-vs-hmux-wait).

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

### Upgrading (`hmux upgrade`)
See [ops-and-config.md#explicit-upgrading-hmux-upgrade](ops-and-config.md#explicit-upgrading-hmux-upgrade).

### Native delegation
See [ops-and-config.md#native-codex-subagent-delegation](ops-and-config.md#native-codex-subagent-delegation).
