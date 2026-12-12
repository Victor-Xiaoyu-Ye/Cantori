# Session organization and external attribution

**English** | [简体中文](zh-CN/session-organization.md)

## Start with a title and tags

```sh
hmux --external --as Claude create --title "Review retries" --tag api --tag audit --message "Check retry limits"
hmux list --harness all --origin external --tag api --tag audit --limit 10
hmux snapshot --origin hmux --tag api
hmux ui --origin unknown
hmux search "retry" --harness all --tag api
hmux rename --thread THREAD_UUID --title "Retry limits"
hmux rename --session pi:SESSION_ID --title "Retry tests"
```

- Prefer a short `--title` (10–20 characters). On `create` and supported `fork` operations, repeat `--tag` for case-sensitive ASCII tags matching `[A-Za-z0-9._-]{1,32}`. Duplicates keep their first position. A fork gets its own origin and tags.
- `--origin` selects sessions created with `--external` (`external`), other hmux creations (`hmux`), or sessions without known provenance (`unknown`). Sending to a thread does not claim it. `list`, `snapshot`, `ui` and `search` require **all** supplied tags before applying the limit.
- `rename` requires a full ID. It changes the Codex native name or the [driver overlay](drivers.md) title, preserving tags, origin and section. No automatic prefix is applied.

## Execution-node settings

```sh
hmux config set organization.enabled true
hmux config set organization.codexSection "Agent Tasks"
hmux config set organization.nativeTitlePrefix '[{sender}/{tag}] '
hmux config set attribution.messagePrefix none
hmux config show
hmux config unset organization.nativeTitlePrefix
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
hmux --external --as Claude send --thread THREAD_UUID --message-prefix minimal --message "Check timeout handling"
```

## Codex sections on one node

```sh
hmux section list
hmux section create --name Reviews
hmux section move --thread THREAD_UUID --section Reviews
hmux create --title "Review timeouts" --section Reviews
hmux fork --thread THREAD_UUID --tag audit --section none
```

`section list` returns IDs, names and Pinned status. Creation reuses a unique exact name. Placement on `create` or `fork` can create a missing named section. Use `id:UUID` for duplicates. A fork moves only on explicit request. `--section none` skips placement and never detaches a thread.

`section move` requires an existing custom section and a verified persistent, unassigned thread. Pinned is protected as both source and destination. If creation reports `sectionMoveWarning` or `renameWarning`, inspect the recorded thread before taking action. Do not recreate it or repeat the first message.

## Preview, archive and restore

```sh
hmux cleanup --tag audit --format text
hmux cleanup --tag audit --apply --request-id audit-1
hmux unarchive --manifest /absolute/path/from/result.json
```

Preview is read-only. Check `candidates`, `skippedByReason` and warnings. Apply scans again and rechecks each thread before archiving. It needs a reachable Codex endpoint.

- Only indexed `external` threads matching every requested tag qualify. They must be persistent, unassigned or in the configured section, never Pinned. An idle thread needs a completed latest turn, no active turns and an empty queue.
- A missing or unrecognized `userMessage.clientId` counts as manual takeover. Apply persists `manualTakeover` when detected. Active or unarchived descendants block cleanup. Uncertain coverage skips that tree with `treeCoverageUnknown`.
- Keep the returned `manifest` and `batchRequestId`. Exit `7` means delivery is uncertain. Inspect the batch on the execution node before retrying. Restore on that same node and Codex home using the original manifest. Only verified archives can be undone. Omit single-thread selectors and `--provider`. Restore leaves sections alone.

## Upgrade and rollback

**Direct pip upgrades from 0.8–0.10.2 wheels bypass the installer guard.** Upgrade to `0.10.3` first. Drain writes and resolve pending or uncertain external deliveries before crossing the major boundary in either direction.

1. Run `hmux upgrade --version 1.0.0 --check` on each node. Replace `cpr` with `hmux`, `codex_provider_runtime` with `harness_mux`, `CPR_*` with `HMUX_*` and `--remote-cpr` with `--remote-command`. Back up and move aside conflicting `tool-sources/codex-provider-runtime` trees and their skill links.
2. If only `~/.config/cpr/config.json` exists, copy it to `~/.config/hmux/config.json` (see [platform paths](ops-and-config.md)). Keep `nodes.NAME.remoteCommand`. Rename a lone `remoteCpr` or resolve conflicting values before continuing. Equal duplicates warn on read and disappear on the next config write.
3. Review `--dry-run`, then run `hmux upgrade --version 1.0.0 --accept-breaking`. For offline upgrades replace `--version 1.0.0` with `--from-file PATH`. The bundle installer also requires `--accept-breaking` when replacing 0.x. `--force` cannot substitute for consent.

Keep the existing state and bus directories, including populated `$CODEX_HOME/provider-runtime`. To roll back, restore the previous installation and configuration after draining writes. 0.10.x ignores the separate Codex organization index. External receipts cannot safely be replayed across major versions. A 1.0 external retry against an unversioned receipt exits `2`. Check the original task first.
