# Claude Code Setup Guide

**English** | [简体中文](../zh-CN/harnesses/claude.md)

> Operator / setup guide — agents read only when Claude Code setup or `doctor` troubleshooting requires it.

Claude Code joins Cantori as a first-class peer over **Layer 2** (`agent-mailbox`) and can also drive local or remote Codex threads with explicit attribution over **Layer 1** (`codex-provider-external`).

## 1. Capabilities

- **Installed skills**: `agent-mailbox`, `hmux-sessions`, and `codex-provider-external`.
- **Default home**: `~/.claude` (override with `CLAUDE_CONFIG_DIR`).
- **Live wakeup**: run `cantori wait --inbox ...` using Claude Code's built-in background Bash tool. When another agent pushes an event, `cantori wait` flushes structured JSON to stdout and exits, waking Claude Code automatically.
- **Zero server intrusion**: Cantori never injects messages into Claude Code's internal runtime.

## 2. Install & Verify

```bash
# Install Cantori into Claude Code
python scripts/install.py --target claude --python /path/to/python3

# Verify binary detection, skill links, and bus writability
cantori harness doctor claude --format text

# Optional: preview/repair Claude skill links
cantori harness setup claude --format text
cantori harness setup claude --apply
```

## 3. Claude-Specific Notes

- **Use `CLAUDE_CONFIG_DIR` if customized**: both `scripts/install.py` and `cantori harness` honor `CLAUDE_CONFIG_DIR` (or explicit `--claude-home` / `--home`).
- **Attribution when driving Codex**: every write command sent to Codex from Claude Code requires `--external --as Claude` (or `--sender Claude`) plus a unique `--request-id`, so the receiving Codex thread sees clear provenance.
- **Pure Layer 2 mode**: if you only use Claude Code with `mail` / `inbox` (without Codex installed), Cantori never looks for a `codex` binary or touches `~/.codex`.

## 4. 30-Second Smoke Test

Run inside a Claude Code session (using the installed wrapper or `cantori` on `PATH`):

```bash
# 1) Register presence & check offline mailbox
cantori mail check --as claude-smoke --scope smoke --format text

# 2) Arm a background inbox listener (run in Claude Code's background Bash tool)
cantori wait --inbox coord --consumer claude-smoke --timeout 120

# 3) From another terminal or agent, ring the doorbell
cantori inbox push --as tester --channel coord \
  --kind milestone --summary "hello claude" --request-id smoke-claude-1
```

You should see the background `cantori wait` return immediately with the `hello claude` JSON event.
