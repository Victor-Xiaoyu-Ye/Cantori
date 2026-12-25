# Gemini / Antigravity (AGY) Setup Guide

**English** | [简体中文](../zh-CN/harnesses/gemini.md)

> Operator / setup guide — agents read only when Gemini / AGY setup or `doctor` troubleshooting requires it.

Gemini CLI and Antigravity (AGY) join Cantori over **Layer 2** (`agent-mailbox`) and can dispatch attributed tasks to local or remote Codex threads over **Layer 1** (`codex-provider-external`).

## 1. Capabilities

- **Installed skills**: `agent-mailbox`, `hmux-sessions`, and `codex-provider-external`.
- **Default home**: `~/.gemini/config` (override with `GEMINI_CONFIG_DIR` or `--external-home`).
- **Executable discovery**: `cantori harness doctor gemini` checks for `gemini` first and falls back to `agy`.
- **Live wakeup**: start `cantori wait --inbox ...` (or multi-target `cantori --external wait --thread ... --inbox ...`) as an async background shell command; the host wakes as soon as stdout flushes and the command completes.

## 2. Install & Verify

```bash
# Install Cantori into ~/.gemini/config (or your custom GEMINI_CONFIG_DIR)
python scripts/install.py \
  --target external \
  --external-home ~/.gemini/config \
  --python /path/to/python3

# Verify detection, skill links, and bus writability
cantori harness doctor gemini --format text

# Optional: preview/repair Gemini skill links
cantori harness setup gemini --format text
cantori harness setup gemini --apply
```

If you install alongside other harnesses, `--target all` syncs all five homes together.

## 3. Gemini / AGY-Specific Notes

- **Combine Codex threads and inbox in one wait**: an AGY coordinator can watch multiple Codex worker threads (across official and third-party providers) plus its own `inbox` channel in a single background `cantori --external wait` process.
- **Explicit attribution**: use `--external --as Antigravity` (or `--as Gemini`) with a unique `--request-id` when sending tasks to Codex.
- **No internal server injection**: other agents wake AGY solely by pushing to its armed `inbox` channel or leaving offline `mail`.

## 4. 30-Second Smoke Test

```bash
# 1) Check offline mailbox & verify bus path
cantori mail check --as gemini-smoke --scope smoke --format text

# 2) Arm an async background listener
cantori wait --inbox coord --consumer gemini-smoke --timeout 120

# 3) From another terminal or agent, ring the doorbell
cantori inbox push --as tester --channel coord \
  --kind milestone --summary "hello gemini" --request-id smoke-gemini-1
```

Next steps: see [../messaging.md](../messaging.md) for `--wake-on-marker` and `--notify-inbox` workflows.

<a id="agy-app"></a>
## 5. Native Antigravity App conversations

Install on the App host. For [App SSH](https://antigravity.google/docs/ssh/), use the remote host. Both backends share the `agy` driver. New installs default to CLI. Choose `--backend app` per creation or change the default for future sessions. Existing CLI sessions stay on CLI. Explicit remote selection requires 1.1 support on the destination. Replace ID below with the Cantori session ID.

### Enable and verify

Use a trusted account. Processes under the same OS user can use the project's agent permissions. Prompts pass through temporary files and agentapi arguments. Keep secrets out. Run setup from a persistent installation. Preview first. `--apply` backs up and updates `~/.gemini/config/sidecars/hmux/sidecar.json` and the `hmux-observe` entry in `~/.gemini/config/hooks.json`, preserving unrelated entries. Enable this [sidecar](https://antigravity.google/docs/sidecars/) in the App and confirm project assignment. The App owns the project ID. To disable, switch off hmux in the App and remove its observer. Stable installation paths survive upgrades. Drain active work before switching paths and keep the backup printed by setup.

```bash
cantori agy-app setup
cantori agy-app setup --apply
# Enable hmux in Antigravity App
cantori agy-app doctor
cantori config set --agy-backend app
cantori create --harness agy --model flash --title "App test" --request-id test-1 --message "Reply ONE" --wait
cantori list --harness agy
cantori send --session agy:ID --request-id test-2 --message "Reply TWO"
cantori status --session agy:ID
cantori wait --session agy:ID --timeout 120
cantori watch --session agy:ID --format quiet
cantori read --session agy:ID --last --format quiet
cantori create --harness agy --backend cli --message "Use the CLI"
```

### Capabilities and recovery

- Verify the two turns in the same App project and conversation using `nativeSessionId`. The default App directory supports one project per OS user. App does not support `--cwd`, `--effort`, `--permission-mode`, `--ephemeral`, fork or interrupt. Handle approvals and cancellation in the App. Rename only changes the Cantori listing.
- `doctor` checks project configuration, the sidecar lock and global observer registration. Check the App sidecar settings and logs for a missing project. Never copy connection variables from another session. Verify with a real turn after setup. App may substitute a model. Compare `model` and `observedModel` in status. CLI model names may differ.
- For the submitted reply, use `create --wait` or `send --wait`. Standalone `wait` may return older unread events. A [Stop hook](https://antigravity.google/docs/hooks/) with `NO_TOOL_CALL`, aligned inputs and a final text response closes the foreground turn even when `fullyIdle=false`. A timed-out client leaves the App running. The detached worker waits up to one hour for confirmation.
- Native background completions can resume the App without a new user input. See [native waits](../messaging.md#antigravity-notifications). `read`, `watch` and receipt recovery keep the submitted reply. After the turn, `status --session agy:ID` also shows `appObservation` for the current native log. Use `cantori agy-app read --conversation UUID` with the returned `nativeSessionId` for the latest confirmed native reply. A continuation adds no new Cantori turn.
- A follow-up needs an unchanged input history and a Stop matching the latest transcript. Wait for a running wake to finish. Inspect the App for missing signals, cancellation, manual input or ambiguous delivery. UI input and automated sends have no atomic interlock. Avoid simultaneous writes. The v1.1.0 observer discards non-idle Stops. Update the observer, sidecar and client together between tasks. Missing Stop events cannot be reconstructed.
- Give every new write a unique request ID. Identical retries reuse receipts. On exit 7 inspect `cantori recover --request-id test-2` (or `cantori agy-app recover --request-id test-2`) and the App before doing anything else. Never use a fresh ID to retry uncertain delivery. Recovery reads native receipts and aligned latest logs without altering prior decisions, reporting explicit `deliveryState` (`accepted`, `delivered`, `completed`, `failed`, `delivery_unknown`). Preserve `~/.gemini/antigravity/sidecar_data/hmux*/data/` for deduplication.
- **Multi-project sidecars, lightweight notifications & adopting existing conversations**: the default `hmux` sidecar keeps its own isolated project. To also communicate with existing App projects without disturbing the default `hmux` project, run `cantori agy-app projects`, then `cantori agy-app attach --project <NAME|UUID> --apply` (and `detach` to remove cleanly). Set a default target project via `cantori config set --agy-app-project <NAME|UUID>` or pass `--app-project <NAME|UUID>` on `create`. Use `cantori agy-app notify --conversation UUID --request-id REQ --message "..."` for lightweight agent notifications (no `--as-user`, no history/`Stop` requirement). Use `cantori agy-app adopt --conversation UUID --project <NAME|UUID>` to explicitly bind an idle same-project manual conversation while preserving its existing history for subsequent `cantori send`.
- **Full-text replies, exact turn re-entry & delta digest**: when App's compact `transcript.jsonl` truncates a long reply (`truncated_fields`), `agy-app` automatically recovers the complete text from the line-aligned `transcript_full.jsonl` (or explicitly sets `truncated: true` + `completionWarning` if unavailable). Re-attach or read a specific turn cleanly with `cantori wait --session agy:ID --turn TURN` / `cantori wait --request-id REQ` and `cantori read --turn TURN` / `cantori read --request-id REQ`, or skip old turns on an ephemeral wait via `--from-now`. Use `cantori digest --consumer NAME [--scope PROJ --as ME]` for read-only summaries showing only state changes, blockers, and unread blocking mail. `create --app-project`, `read/wait --turn|--request-id|--from-now`, `recover`, `digest`, and `agy-app notify` also work over `--node` against v1.2+ peers.
- Use a dedicated channel and persistent consumer for [async notifications](../messaging.md). Arm `cantori wait --inbox CHANNEL --consumer NAME` for live events. Idle messages wait for the next listener. Use a single `send` when a new turn is required.
