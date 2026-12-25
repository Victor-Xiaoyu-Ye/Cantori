# Session organization and external attribution

**English** | [简体中文](zh-CN/session-organization.md)

## Start with a title and tags

```sh
cantori --external --as Claude create --title "Review retries" --tag api --tag audit --message "Check retry limits"
cantori list --harness all --origin external --tag api --tag audit --limit 10
cantori snapshot --origin hmux --tag api
cantori ui --origin unknown
cantori search "retry" --harness all --tag api
cantori rename --thread THREAD_UUID --title "Retry limits"
cantori rename --session pi:SESSION_ID --title "Retry tests"
```

- Prefer a short `--title` (10–20 characters). On `create` and supported `fork` operations, repeat `--tag` for case-sensitive ASCII tags matching `[A-Za-z0-9._-]{1,32}`. Duplicates keep their first position. A fork gets its own origin and tags.
- `--origin` selects sessions created with `--external` (`external`), other Cantori creations (`hmux`), or sessions without known provenance (`unknown`). Sending to a thread does not claim it. `list`, `snapshot`, `ui` and `search` require **all** supplied tags before applying the limit.
- `rename` requires a full ID. It changes the Codex native name or the [driver overlay](drivers.md) title, preserving tags, origin and section. No automatic prefix is applied.

## Execution-node settings

```sh
cantori config set organization.enabled true
cantori config set organization.codexSection "Agent Tasks"
cantori config set organization.nativeTitlePrefix '[{sender}/{tag}] '
cantori config set attribution.messagePrefix none
cantori config show
cantori config unset organization.nativeTitlePrefix
```

Use one dotted key per edit, separately from named options. Explicit command options take precedence.

| Key | Default | Effect |
| --- | --- | --- |
| `organization.enabled` | `false` | Enable automatic section placement and title formatting only for new `--external create` sessions. Indexing and explicit options work independently. |
| `organization.codexSection` | `"Agent Tasks"` | Exact Codex section name or `id:UUID`. Set `""` or `null` to skip automatic moves. |
| `organization.nativeTitlePrefix` | `""` | Single line up to 64 characters. Literal text, `{sender}` and `{tag}` (first tag) are allowed. Requires an explicit title. Missing tags drop adjacent separators and matching prefixes are never doubled. |
| `attribution.messagePrefix` | `none` | Pass the body unchanged. `minimal` prepends `[From NAME]` and a blank line. A custom single line up to 64 characters must contain exactly one `{sender}` and no other braces. |

External writes require explicit global `--as NAME` or `--sender NAME`. Identity is recorded separately. Override the prefix for one external message on `create`, `fork`, `resume`, `send` or `queue update`.

```sh
cantori --external --as Claude send --thread THREAD_UUID --message-prefix minimal --message "Check timeout handling"
```

## Codex sections on one node

```sh
cantori section list
cantori section create --name Reviews
cantori section move --thread THREAD_UUID --section Reviews
cantori create --title "Review timeouts" --section Reviews
cantori fork --thread THREAD_UUID --tag audit --section none
```

`section list` returns IDs, names and Pinned status. Creation reuses a unique exact name. Placement on `create` or `fork` can create a missing named section. Use `id:UUID` for duplicates. A fork moves only on explicit request. `--section none` skips placement and never detaches a thread.

`section move` requires an existing custom section and a verified persistent, unassigned thread. Pinned is protected as both source and destination. If creation reports `sectionMoveWarning` or `renameWarning`, inspect the recorded thread before taking action. Do not recreate it or repeat the first message.

## Preview, archive and restore

```sh
cantori cleanup --tag audit --format text
cantori cleanup --tag audit --apply --request-id audit-1
cantori unarchive --manifest /absolute/path/from/result.json
```

Preview is read-only. Check `candidates`, `skippedByReason` and warnings. Apply scans again and rechecks each thread before archiving. It needs a reachable Codex endpoint.

- Only indexed `external` threads matching every requested tag qualify. They must be persistent, unassigned or in the configured section, never Pinned. An idle thread needs a completed latest turn, no active turns and an empty queue.
- A missing or unrecognized `userMessage.clientId` counts as manual takeover. Apply persists `manualTakeover` when detected. Active or unarchived descendants block cleanup. Uncertain coverage skips that tree with `treeCoverageUnknown`.
- Keep the returned `manifest` and `batchRequestId`. Exit `7` means delivery is uncertain. Inspect the batch on the execution node before retrying. Restore on that same node and Codex home using the original manifest. Only verified archives can be undone. Omit single-thread selectors and `--provider`. Restore leaves sections alone.

## Upgrade and rollback

**Direct pip upgrades from 0.8–0.10.2 wheels bypass the installer guard.** Upgrade to `0.10.3` first. Drain writes and resolve pending or uncertain external deliveries before crossing the major boundary in either direction.

1. Check the installed version and scripts on each node. Cantori uses `cantori` for both the command and the Python package. The `hmux` command remains available. In older scripts, replace the `cpr` command and `codex_provider_runtime` module with `cantori`, `CPR_*` with `HMUX_*` and `--remote-cpr` with `--remote-command`. Back up and move aside conflicting `tool-sources/codex-provider-runtime` trees and their skill links.
2. If only `~/.config/cpr/config.json` exists, copy it to `~/.config/hmux/config.json` (see [platform paths](ops-and-config.md)). Keep `nodes.NAME.remoteCommand`. Rename a lone `remoteCpr` or resolve conflicting values before continuing. Equal duplicates warn on read and disappear on the next config write.
3. Get a Cantori bundle from the [releases page](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest). To replace an older tool-sources installation, extract the bundle and run `python scripts/install.py --target codex --accept-breaking` inside it, substituting your actual host for `codex`. With the Cantori CLI already installed, preview changes with `cantori upgrade --dry-run` and follow the [upgrade guide](ops-and-config.md#explicit-upgrading-cantori-upgrade). Replacing 0.x requires `--accept-breaking`. The `--force` option cannot substitute for consent.

Keep the existing state and bus directories, including populated `$CODEX_HOME/provider-runtime`. To roll back, restore the previous installation and configuration after draining writes. 0.10.x ignores the separate Codex organization index. External receipts cannot safely be replayed across major versions. A 1.0 external retry against an unversioned receipt exits `2`. Check the original task first.
