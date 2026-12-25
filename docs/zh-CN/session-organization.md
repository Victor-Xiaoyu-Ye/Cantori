# 会话组织与外部归属

[English](../session-organization.md) | **简体中文**

## 标题、标签与来源速查

```sh
cantori --external --as Claude create --title "检查接口重试次数上限" --tag api --tag audit --message "检查重试上限"
cantori list --harness all --origin external --tag api --tag audit --limit 10
cantori snapshot --origin hmux --tag api
cantori ui --origin unknown
cantori search "重试" --harness all --tag api
cantori rename --thread THREAD_UUID --title "接口重试上限"
cantori rename --session pi:SESSION_ID --title "重试测试"
```

- 新会话建议传 10–20 字的 `--title`。在 `create` 和支持分叉的 `fork` 上可重复传 `--tag`。标签区分大小写，须匹配 ASCII `[A-Za-z0-9._-]{1,32}`，按首现顺序去重。分叉有独立的来源和标签，不继承父会话。
- `--origin` 可选 `external`（以 `--external` 创建）、`hmux`（其他 Cantori 创建）或 `unknown`（来源不明）。向已有线程发消息不会改变其来源。`list`、`snapshot`、`ui`、`search` 均先匹配来源和**全部**指定标签，再应用数量限制。
- `rename` 仅接受完整 ID，修改 Codex 原生名称或[其他驱动的覆盖层](drivers.md)标题，保留标签、来源和分区，不追加自动前缀。

## 执行节点配置

```sh
cantori config set organization.enabled true
cantori config set organization.codexSection "Agent Tasks"
cantori config set organization.nativeTitlePrefix '[{sender}/{tag}] '
cantori config set attribution.messagePrefix none
cantori config show
cantori config unset organization.nativeTitlePrefix
```

每次只修改一个点号键，不与具名配置选项混用。命令行显式选项优先。

| 键 | 默认值 | 作用 |
| --- | --- | --- |
| `organization.enabled` | `false` | 仅对新建的 `--external create` 启用自动归区和标题格式化。关闭仍保留索引和显式选项。 |
| `organization.codexSection` | `"Agent Tasks"` | Codex 精确分区名或 `id:UUID`。设为 `""` 或 `null` 可跳过自动移动。 |
| `organization.nativeTitlePrefix` | `""` | 单行，最多 64 字符，支持静态文本、`{sender}` 和 `{tag}`（首个标签）。仅在提供标题时生效。缺标签时省去相邻分隔符，已有相同前缀时不叠加。 |
| `attribution.messagePrefix` | `none` | 默认原样透传正文。`minimal` 在正文前加 `[From NAME]` 和一个空行。自定义单行模板最多 64 字符，必须恰含一个 `{sender}`，禁止其他花括号。 |

外部写入须显式传全局 `--as NAME` 或 `--sender NAME`，身份单独记录。`create`、`fork`、`resume`、`send`、`queue update` 带外部消息时可单次覆盖正文前缀。

```sh
cantori --external --as Claude send --thread THREAD_UUID --message-prefix minimal --message "检查超时处理"
```

## 单节点 Codex 分区

```sh
cantori section list
cantori section create --name Reviews
cantori section move --thread THREAD_UUID --section Reviews
cantori create --title "检查超时处理" --section Reviews
cantori fork --thread THREAD_UUID --tag audit --section none
```

`section list` 返回 ID、名称与置顶标记。建区时复用精确同名的唯一区。`create` 或 `fork` 归区时可按名称创建缺失分区，重名请用 `id:UUID`。分叉仅在显式指定时移动。`--section none` 只跳过归区，不移出已有分区。

`section move` 只能把确认持久化且未分区的线程移入已有自定义区。禁止移出或移入 Pinned。创建返回 `sectionMoveWarning` 或 `renameWarning` 时先核对已记录的线程，不要重建或重发首条消息。

## 预览、归档与撤销

```sh
cantori cleanup --tag audit --format text
cantori cleanup --tag audit --apply --request-id audit-1
cantori unarchive --manifest /absolute/path/from/result.json
```

默认只读预览，先核查 `candidates`、`skippedByReason` 与告警。执行时需要可达的 Codex 端点，会重新扫描并在归档前逐条复核。

- 仅处理已建索引、来源为 `external`、匹配全部指定标签的持久线程。必须未分区或位于配置指定区，跳过 Pinned。线程须空闲、末轮已完成、无活跃回合、队列为空。
- `userMessage.clientId` 缺失或未记录即视为人工接管，执行时检测到会持久标记 `manualTakeover`。有活跃或未归档子线程则跳过。子树覆盖不明时仅跳过受影响的树，记录 `treeCoverageUnknown`。
- 保存返回的 `manifest` 和 `batchRequestId`。退出 `7` 表示投递结果未知，重试前先在执行节点核查批次。撤销须在原节点和原 Codex home 使用原清单，仅恢复有确证的归档，不带单线程选择器或 `--provider`，不改变分区。

## 升级与降级

**0.8–0.10.2 的 wheel 用户直接用 pip 升级会绕过安装器护栏。** 请先升至 `0.10.3`。跨主版本升级和降级前都应排空写请求，核实未决或结果不明的外部投递。

1. 在各节点核对旧安装和命令。新版的主命令与 Python 模块都叫 `cantori`，旧命令 `hmux` 仍可用。更旧的脚本请将 `cpr` 命令和 `codex_provider_runtime` 模块分别换成 `cantori`，将 `CPR_*` 改为 `HMUX_*`，将 `--remote-cpr` 改为 `--remote-command`。先备份再移开冲突的 `tool-sources/codex-provider-runtime` 和相关技能链接。
2. 若仅有 `~/.config/cpr/config.json`，复制到 `~/.config/hmux/config.json`（参见[各平台路径](ops-and-config.md)）。保留 `nodes.NAME.remoteCommand`。若仅有 `remoteCpr` 则改名，若值冲突则先消解。同值时读取告警，下次写配置自动清除旧键。
3. 从[发布页](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest)获取 Cantori 安装包。若在旧版 tool-sources 上安装，解压后在包内运行 `python scripts/install.py --target codex --accept-breaking`，将 `codex` 换成实际宿主。若已安装 Cantori CLI，请先用 `cantori upgrade --dry-run` 预览，再按[升级指南](ops-and-config.md#显式升级cantori-upgrade)操作。覆盖 0.x 时必须显式提供 `--accept-breaking`，`--force` 无法替代。

保留原有状态与总线目录，包括已有数据的 `$CODEX_HOME/provider-runtime`。降级时排空写请求后恢复旧安装和配置。0.10.x 会忽略独立的 Codex 组织索引。外部回执不保证跨主版本重放，1.0 外部重试遇到无版本标记的旧回执会退出 `2`，请先核查原任务。
