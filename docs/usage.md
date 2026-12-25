# CLI Usage & Topic Index

**English** | [简体中文](zh-CN/usage.md)

Use the installed `hmux` entry point. Global options precede the command:

```text
hmux [-V|--version] [--config-file PATH] [--home PATH] [--state-dir PATH] [--bus-dir PATH] [--node NAME] [--binary PATH] [--app-socket PATH] [--external] [--as NAME | --sender NAME] COMMAND
```

Set `HMUX_NODE=<name>` to target a default remote SSH node (`--node local` overrides back to local; local-only commands `config`, `tunnel`, `node`, `harness`, and `gc` ignore `HMUX_NODE`). Command results are JSON by default (pass `--format text|quiet` where supported); pass `--request-id` for idempotent writes and inspect state before retrying.

## Local meeting room

Start `hmux web` in a trusted project directory. This opens a browser and keeps the server in the foreground until you press Ctrl+C. Use `hmux web --no-open` to open the printed link yourself, or `--port 8765` to select a loopback port. The page includes a static demo and a quick start guide.

![Choosing participants in the meeting room](../assets/diagrams/en/web-room.png)

1. Check **Local environment**. Detection only checks for installed executables. Configure and sign in to the [drivers](drivers.md) you intend to use.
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
| Non-Codex & ACP drivers (`--harness claude\|pi\|agy\|dsh\|acp`, `--ephemeral`, `watch`) | [drivers.md](drivers.md) |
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
