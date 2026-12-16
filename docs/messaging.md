# Local Multi-Agent Messaging Overview (`mail` / `inbox` / `wait`)

**English** | [简体中文](zh-CN/messaging.md)

Layer 2 of `harness-mux` is a symmetric, file-backed collaboration bus for Codex, Claude Code, Gemini/AGY, Pi, DSH, and shell scripts. It requires **no Codex binary** and writes strictly inside `busDir`.

| Primitive | Delivery Model | Interrupts Receiver? | Reference |
| --- | --- | --- | --- |
| **`hmux mail`** | Pull-only persistent scoped mailbox | Never (0 interruption) | [mail.md](mail.md) |
| **`hmux inbox` + `wait --inbox`** | Receiver-armed wakeup from durable inbox files | Only when receiver arms `wait` | [inbox-wait.md](inbox-wait.md) |

> Online wakeups come strictly from the receiver's own background `hmux wait --inbox` process. `hmux` never injects messages into Claude, Gemini/AGY, Pi, or DSH internal servers.

<p align="center">
  <img src="../assets/diagrams/en/wakeup-and-messaging.png" alt="Messaging Flows: Live Doorbell Wakeups vs Pull-Only Offline Mail" width="100%" />
</p>

## Antigravity notifications

In Antigravity App, ask the agent to launch **two separate native asynchronous commands with completion notifications**, then end its foreground response. Each command runs once. Pick a dedicated channel and stable consumer.

```bash
hmux wait --inbox PROJECT --consumer REVIEWER --timeout 0
sleep 1800 && echo REVIEW_TICK
```

- Record both native task IDs. On completion, match the task ID and process all inbox events by ID or handle one tick. A wake can contain both. Re-arm only the finished task once, then end the response. Process an immediate result inline. Leave the other task running. To stop, cancel the owned native tasks and skip re-arming. Check an uncertain task in the App before starting another.
- Send with `inbox push` or `mail send --notify-inbox PROJECT`. Reuse a request ID on retries. Plain mail stays in the mailbox. Unattended events wait for the next listener. Avoid a second `send` for the same event. A consumed event can be lost to the agent if the task is cancelled after cursor advancement. Use durable mail and acknowledge important work after handling.
- For a reminder **after 30 minutes of silence**, use only `hmux wait --inbox PROJECT --consumer REVIEWER --timeout 1800`. Exit 5 means timeout. A message restarts the interval upon re-arming. A separate timer keeps running across messages. Re-arming adds processing time. Native task delivery depends on the App remaining available. An idle App with no armed task requires an explicit turn. CLI listeners receive events in their terminal, with no promise of native App wakeup.

## The 4 Bundled Skills & Their Roles

| Skill | Installed On | Layer & Core Scope |
| --- | --- | --- |
| **`agent-mailbox`** | All hosts (Codex, Claude, AGY, Pi, DSH, external) | **Layer 2 messaging bus**: offline `mail` + online `inbox`/`wait --inbox` (zero Codex dependency, `busDir`-isolated) |
| **`hmux-sessions`** | All hosts (Codex, Claude, AGY, Pi, DSH, external) | **Layer 1 multi-harness & ACP sessions**: `--harness claude\|pi\|agy\|dsh\|acp`, `--ephemeral`, read-only `watch`, cross-node `--node` |
| **`codex-provider-external`** | External hosts (Claude, AGY, Pi, DSH, external) | **Layer 1 external Codex control**: inspect, create, fork, send, and wait on Codex threads with `--external --as <NAME>` |
| **`codex-provider-tasks`** | Codex only | **Layer 1 Codex multi-provider orchestration**: extra-provider App Servers, per-task model/context overrides, `--reply-to` |

## Symmetric Identity & Scope

See [mail.md#identity-scope--storage](mail.md#identity-scope--storage) and [ops-and-config.md#persistent-configuration--directory-resolution](ops-and-config.md#persistent-configuration--directory-resolution).

## Offline Pull-Only Mail (`hmux mail`)

For full `mail send|check|list|read|ack`, single-table storage, `--broadcast`, `--notify-inbox`, and 64 KiB guardrails, see [mail.md](mail.md).

### Send Mail
See [mail.md#send-mail](mail.md#send-mail).

### Check, List, Read & Ack
See [mail.md#check-list-read--ack](mail.md#check-list-read--ack).

## Online Wake Channels (`hmux inbox` + `wait --inbox`)

For full `inbox push|list|ack`, single- and multi-target `wait`, `--consumer` leases, `--wake-on-marker`, `--doorbell`, and canonical exit codes, see [inbox-wait.md](inbox-wait.md).

## Pi and DSH

For host-specific setup (`pi-async@0.5.4`, DSH `--add-dir` / `DEEPSEEK_API_KEY`, `hmux harness doctor/setup`), see [harnesses/README.md](harnesses/README.md) ([pi.md](harnesses/pi.md) · [dsh.md](harnesses/dsh.md)).

## State Hygiene (`hmux gc`)

For `busDir` configuration ([usage.md#persistent-configuration](usage.md#persistent-configuration)), `hmux gc --bus-only`, and release rollback hygiene, see [ops-and-config.md](ops-and-config.md).
