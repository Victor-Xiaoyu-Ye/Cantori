---
name: agent-mailbox
description: Symmetric peer messaging between Codex, Claude Code, Gemini/AGY, Pi, DeepSeek/DSH, and scripts via offline pull-only `mail` and receiver-armed `inbox` doorbells (`wait --inbox`). Do NOT use for Codex App Server threads (use the installed `codex-provider-*` skill) or launching non-Codex/ACP CLI sessions (use `hmux-sessions`).
---

Invoke `cantori` from the wheel environment. For tool-sources, resolve skill links and run `python <skill_dir>/../../scripts/run.py`.

## Choose the Right Primitive

| Need | Primitive | Interrupts Receiver? |
| --- | --- | --- |
| Handoffs, broadcasts, async requests | **`cantori mail`** | Never (pull-only, per-reader ack) |
| Blockers and milestones | **`cantori inbox` + `wait --inbox`** | Only when receiver arms background `wait` |

## Guardrails

- AGY App and CLI both require an armed listener for live inbox delivery. Idle events remain queued. To start a turn use one authorized `cantori send --session agy:ID` instead of sending duplicate notifications.

- Identify symmetrically with `--as NAME` (or `HMUX_AGENT`) and isolate projects with `--scope PROJECT` (or `HMUX_SCOPE`).
- Never inject messages into Claude, Gemini/AGY, Pi, or DSH internal servers; never poll in a shell loop (arm `wait --inbox` instead).
- Keep `mail` bodies ≤ 64 KiB (`--ref` for large workspace files); ack mail only after processing; pass `--request-id` for idempotent sends/pushes.

## Antigravity App native waits

When asked to monitor inbox and time independently, start two native async commands with completion notification, `cantori wait --inbox CH --consumer ME --timeout 0` and `sleep 1800 && echo REVIEW_TICK`. Remember task IDs and end the foreground turn. Handle all completions in each wake, including immediate results. Re-arm only finished tasks once. Never duplicate an active waiter or timer, or re-arm after cancellation. For inactivity only, use one wait with `--timeout 1800` (exit 5). See [notifications](../../docs/messaging.md#antigravity-notifications).

## Fast-Path Commands

```bash
cantori mail check --as ME --scope PROJ --format text  # Use send output for replies (checkCommand, ack as replyAddress)
cantori mail read --id m-1 --scope PROJ --format md && cantori mail ack --as ME --scope PROJ --id m-1
cantori mail send --as ME --scope PROJ --to PEER --new --subject "Topic" --body-file - --request-id REQ1
cantori inbox push --as ME --channel CH --kind milestone --summary "Done" --request-id EV1  # doorbell (<=16 KiB)
cantori wait --inbox CH --consumer ME --timeout 3600  # arm background wakeup (0=events, 5=timeout, 130=interrupted)
```

## Read ONLY When Needed

| Condition | Reference |
| --- | --- |
| Local `handoff prepare` / `verify` via mail or inbox | [handoff.md](../../docs/handoff.md) |
| Broadcasts, replies, `--notify-inbox`, bulk ack | [mail.md](../../docs/mail.md) |
| Multi-target waits, leases, markers, doorbells, exit codes | [inbox-wait.md](../../docs/inbox-wait.md) |
| Cross-machine `--node NAME` bus routing or `<node>:<channel>` waiting | [multi-node.md](../../docs/multi-node.md) |
| Pi (`pi-async`), DSH (`--add-dir` / sandbox), or host setup failures | [harnesses/README.md](../../docs/harnesses/README.md) |
| `busDir` / `config set` / `gc --bus-only` / upgrade maintenance | [ops-and-config.md](../../docs/ops-and-config.md) |
