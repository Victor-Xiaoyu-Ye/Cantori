# Operations, Configuration, GC & Upgrading

**English** | [简体中文](zh-CN/ops-and-config.md)

> Operator / setup guide — agents read only when setup, `doctor`, configuration, cleanup, or upgrade troubleshooting requires it.

## Persistent Configuration & Directory Resolution

```bash
cantori config show --format text
cantori config set --state-dir /path/to/state
cantori config set --bus-dir ~/.local/share/agent-bus
cantori config set --socket-dir /tmp/hmux-sock
cantori config set --doorbell-mode poll
cantori config set --default-provider-mode app-only
cantori config set --driver-binary claude=/abs/path/to/claude
cantori config set --driver-permission-mode claude=accept-edits
cantori config set --driver-log-retention-days claude=14
cantori config unset --bus-dir
cantori config unset --driver claude
```

- **Config file**: `~/.config/hmux/config.json` (`$XDG_CONFIG_HOME/hmux/config.json` on POSIX, `%APPDATA%\hmux\config.json` on Windows). Override with `--config-file <FILE>` or `HMUX_CONFIG_FILE`.
- If only the legacy config exists, follow the migration prompt to copy it to the primary path. Replace retired `CPR_*` settings with `HMUX_*`. A checked legacy variable alone exits `2`. When both are set, Cantori warns and uses the new one.
- Use `cantori config set organization.enabled true` on the execution node. See [all four dotted keys](session-organization.md#execution-node-settings) for placement, titles and optional external message prefixes.
- **State directory** takes its value from the first available option in this order. Check `--state-dir`, `HMUX_STATE_DIR`, an explicit `--home` (which selects `<home>/provider-runtime`), then the configured `stateDir`. Otherwise Cantori checks the defaults.
  - A new installation uses `$XDG_STATE_HOME/cantori` on macOS and Linux, falling back to `~/.local/share/cantori`. Windows uses `%LOCALAPPDATA%\cantori`.
  - Cantori also checks the sibling `harness-mux` directory and `$CODEX_HOME/provider-runtime`. If exactly one directory contains data, Cantori reuses it in place. If several contain data, Cantori lists the conflicting paths. Check them and select one with `cantori --state-dir /absolute/path web` or save your choice with `cantori config set --state-dir /absolute/path`.
- **Bus directory**: `--bus-dir` -> `HMUX_BUS_DIR` -> configured `busDir` (when neither `--home` nor `--state-dir` was passed) -> effective state directory. Setting a separate `busDir` allows sandboxed agents to write only to that directory for Layer 2 messaging.

## Installed Skill Invocation (Tool-Sources vs. Wheel)

New installs use `tool-sources/cantori`. Upgrades update an existing `tool-sources/harness-mux` tree in place. The config file location, `HMUX_*` variables and the `hmux-sessions` skill name stay the same.

- **Tool-sources install** (`scripts/install.py`): each host links `<home>/skills/<name>` -> `<home>/tool-sources/cantori/skills/<name>`. Resolving the skill directory itself (following symlinks or Windows junctions) and ascending two levels reaches `RUNTIME_ROOT/scripts/run.py` and `docs/`.
- **Wheel install** (`python -m pip install ./cantori-1.4.3-py3-none-any.whl`): places docs and skill manifests under `<prefix>/share/cantori/` (which has no `src/` or `runtime-deps/`). Always invoke the owning environment's `cantori` entry point on `PATH`.

<a id="state-hygiene-hmux-gc"></a>
## State Hygiene (`cantori gc`)

```bash
# Preview reclaimable files and bytes (zero writes)
cantori gc --dry-run --format text

# Prune expired bus records only (safe inside messaging-only sandboxes)
cantori gc --bus-only

# Remove completed receipts, finished watches, and rotated driver logs older than 14 days
cantori gc --max-age-days 14 --format text

# Also trim old inbox events older than 7 days (high-watermark lastSeq is preserved)
cantori gc --max-age-days 14 --trim-inbox-days 7 --format text
```

- Inbox push receipts and inbox-only `wait --peek` tokens live under `<busDir>/receipts/` and `<busDir>/commits/`. Task/driver receipts, task wait tokens, and watcher logs live in node-local `stateDir`. Full `gc` preserves mail, cursors, pending/active/`delivery_unknown` receipts, active locks, sessions with deferred receipts, and live watches.
- **Release rollback hygiene**: when `stateDir` and `busDir` are identical, old and new releases share the same POSIX receipt lock protocol; keep receipts through any rollback window. With a separate `busDir`, pause inbox writers and let in-flight pushes settle before switching between pre-`0.6` and `0.6+` releases.

<a id="explicit-upgrading-hmux-upgrade"></a>
## Explicit Upgrading (`cantori upgrade`)

**From 0.x, first install 0.10.3 and [review the migration checklist](session-organization.md#upgrade-and-rollback).** Drain writes before upgrading or downgrading. Review each node with `--check`. Cross-major installs require `--accept-breaking`, including offline upgrades. Keep the matching wheel and `SHA256SUMS.txt` beside the bundle for dual installs. Supply dependencies locally when offline.

Use these commands for the CLI. Desktop installers are available on the [releases page](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest). For an offline CLI upgrade, use either `cantori-v1.4.3-bundle.tar.gz` or `cantori-v1.4.3-bundle.zip`.

```bash
# Check latest GitHub Release vs local version (read-only)
cantori upgrade --check --format text

# Preview planned changes without writing
cantori upgrade --dry-run --format text

# Download, verify SHA256SUMS.txt, and upgrade auto-detected tool-sources and/or wheel
cantori upgrade --format text
cantori upgrade --version 1.4.3 --accept-breaking --format text

# Offline / air-gapped upgrade from a locally transferred bundle or wheel
cantori upgrade --from-file ./cantori-v1.4.3-bundle.tar.gz --format text

# Check or push-upgrade a registered remote SSH node from this machine
cantori --node mac-local upgrade --check --format text
cantori --node win-y9000p upgrade --version 1.4.3 --accept-breaking --format text
```

- Upgrades preserve `.before-*` rollback copies created by `scripts/install.py` and never restart running `app-server` or reverse tunnel processes.
- **Custom `--external-home` installs**: `cantori upgrade --target auto` scans the 5 standard adapter homes (`codex`, `claude`, `gemini`, `pi`, `dsh`). If you originally installed into a custom directory via `--external-home <dir>`, re-run the incoming bundle's `python scripts/install.py --target external --external-home <dir>` so new skills (such as `hmux-sessions` in `v0.9.0`) are linked there as well.
- **Wheel-only upgrades**: upgrading only the Python wheel updates `share/cantori/skills/` without creating new host symlinks. On external hosts (`claude`, `gemini`, `pi`, `dsh`), run `cantori harness setup <host> --apply` (or upgrade the host's tool-sources tree) to link new skills. **Codex** strictly requires a self-contained `tool-sources/cantori` tree (`cantori harness setup codex` preview exits `0` reporting the missing tree as a conflict, and `--apply` exits `2` on a wheel-only install), so install or upgrade Codex via `scripts/install.py --target codex` or `cantori upgrade --mode tool-sources --target codex`.

## Native Codex Subagent Delegation

For native Codex subagent assignment prompts (`$CODEX_HOME/codex-delegation/division.md`), use the standalone companion repository: [xukp20/codex-delegation](https://github.com/xukp20/codex-delegation).
