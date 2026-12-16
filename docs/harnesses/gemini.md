# Gemini / Antigravity (AGY) Setup Guide

**English** | [简体中文](../zh-CN/harnesses/gemini.md)

> Operator / setup guide — agents read only when Gemini / AGY setup or `doctor` troubleshooting requires it.

Gemini CLI and Antigravity (AGY) join `harness-mux` over **Layer 2** (`agent-mailbox`) and can dispatch attributed tasks to local or remote Codex threads over **Layer 1** (`codex-provider-external`).

## 1. Capabilities

- **Installed skills**: `agent-mailbox`, `hmux-sessions`, and `codex-provider-external`.
- **Default home**: `~/.gemini/config` (override with `GEMINI_CONFIG_DIR` or `--external-home`).
- **Executable discovery**: `hmux harness doctor gemini` checks for `gemini` first and falls back to `agy`.
- **Live wakeup**: start `hmux wait --inbox ...` (or multi-target `hmux --external wait --thread ... --inbox ...`) as an async background shell command; the host wakes as soon as stdout flushes and the command completes.

## 2. Install & Verify

```bash
# Install harness-mux into ~/.gemini/config (or your custom GEMINI_CONFIG_DIR)
python scripts/install.py \
  --target external \
  --external-home ~/.gemini/config \
  --python /path/to/python3

# Verify detection, skill links, and bus writability
hmux harness doctor gemini --format text

# Optional: preview/repair Gemini skill links
hmux harness setup gemini --format text
hmux harness setup gemini --apply
```

If you install alongside other harnesses, `--target all --external-home ~/.gemini/config` syncs all five homes together.

## 3. Gemini / AGY-Specific Notes

- **Combine Codex threads and inbox in one wait**: an AGY coordinator can watch multiple Codex worker threads (across official and third-party providers) plus its own `inbox` channel in a single background `hmux --external wait` process.
- **Explicit attribution**: use `--external --as Antigravity` (or `--as Gemini`) with a unique `--request-id` when sending tasks to Codex.
- **No internal server injection**: other agents wake AGY solely by pushing to its armed `inbox` channel or leaving offline `mail`.

## 4. 30-Second Smoke Test

```bash
# 1) Check offline mailbox & verify bus path
hmux mail check --as gemini-smoke --scope smoke --format text

# 2) Arm an async background listener
hmux wait --inbox coord --consumer gemini-smoke --timeout 120

# 3) From another terminal or agent, ring the doorbell
hmux inbox push --as tester --channel coord \
  --kind milestone --summary "hello gemini" --request-id smoke-gemini-1
```

Next steps: see [../messaging.md](../messaging.md) for `--wake-on-marker` and `--notify-inbox` workflows.

<a id="agy-app"></a>
## 5. Experimental Antigravity App sidecar

Use `hmux agy-app` on the App host, including the remote host when using [App SSH](https://antigravity.google/docs/ssh/). This opt-in integration uses the App's [Sidecar](https://antigravity.google/docs/sidecars/) and an observational [Stop hook](https://antigravity.google/docs/hooks/). The existing `--harness agy` CLI remains separate. This preview uses the default App data location, one project per host user, and local files only. The App manages the sidecar process. No private RPC endpoint, server restart or CLI credential export is needed.

**Before enabling**, use an isolated trusted project. Anyone running as the same OS user can issue requests to the enabled sidecar with the project's agent permissions. Keep the directory private. Agent prompts pass through local files and agentapi arguments. Do not submit secrets. Use the same build in all three places. Replace `/absolute/path/hmux` with the executable in a dedicated installation, or use the checkout's Python and prepend the absolute `scripts/run.py` path to the arguments.

1. Create `~/.gemini/config/sidecars/hmux/sidecar.json` on the App host.

```json
{"command":"/absolute/path/hmux","args":["agy-app","serve"],"restart_policy":"on-failure"}
```

2. Merge this entry into `~/.gemini/config/config.json`. Use a real project ID. The sidecar checks `ANTIGRAVITY_EXECUTABLE_DATA_DIR` and requires the App to supply `ANTIGRAVITY_PROJECT_ID`. If either is missing, inspect the sidecar logs. Do not copy connection environment from other sessions.

```json
{"sidecars":{"hmux":{"enabled":true,"projectId":"PROJECT_ID"}}}
```

After startup, read the effective project ID from the hmux sidecar entry in config.json. The App can create a dedicated hmux project with the same workspace folders. Use that ID for all commands below.

3. Merge this observer into the project's `.agents/hooks.json`. It records an idle event for owned App conversations and allows termination immediately. Without a matching event, readback can remain pending and follow-ups are refused.

```json
{"hmux-observe":{"Stop":[{"type":"command","command":"/absolute/path/hmux agy-app observe-stop","timeout":5}]}}
```

4. Run on the same host. Check the selected project in the App and confirm both messages and replies appear together under the returned ID.

```bash
hmux agy-app create --project PROJECT_ID --title "App check" --model flash --message "Reply only ONE" --request-id demo-1
hmux agy-app status --project PROJECT_ID --conversation UUID
hmux agy-app wait --project PROJECT_ID --conversation UUID --timeout 120
hmux agy-app send --project PROJECT_ID --conversation UUID --after demo-1 --model flash --message "Reply only TWO" --request-id demo-2
hmux agy-app wait --project PROJECT_ID --conversation UUID --timeout 120
hmux agy-app read --project PROJECT_ID --conversation UUID
```

`accepted` acknowledges dispatch. Check `observedModel` separately because App model selection can fall back. `read` returns the latest observed planner response, which can be intermediate until `completed`. Completion requires aligned user prompts, a fully idle `NO_TOOL_CALL` event and matching transcript size. `status` also queries native metadata. App responses can wrap results in `newConversation`, `sendMessage` and `conversationMetadata`. The Stop event can reference `transcript_full.jsonl`. Readback uses only `transcript.jsonl`. Confirm visibility separately in the App.

Use a unique request ID per write. Identical retries return the recorded receipt. Exit 5 means wait timeout. Exit 7 means delivery is uncertain. Inspect the App before further action. Never retry an uncertain write with a fresh ID. The sidecar keeps receipts and prompt hashes under `~/.gemini/antigravity/sidecar_data/hmux/data/`. Keep those files for deduplication. Manual turns can invalidate the input history. Avoid typing during automated sends because the App offers no atomic exclusion with the UI. To disable, turn off this sidecar and remove only the observer entry.
