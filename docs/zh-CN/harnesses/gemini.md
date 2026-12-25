# Gemini / Antigravity (AGY) 配置指南

[English](../../harnesses/gemini.md) | **简体中文**

> 运维与安装指南 —— Agent 仅在 Gemini / AGY 安装或 `doctor` 排障时按需阅读。

Gemini CLI 与 Antigravity（AGY）通过 **第 2 层**（`agent-mailbox`）加入 Cantori，并可通过 **第 1 层**（`codex-provider-external`）向本地或远端 Codex 线程派发带显式归属的任务。

## 1. 能力说明

- **安装的技能**：`agent-mailbox`、`hmux-sessions` 与 `codex-provider-external`。
- **默认目录**：`~/.gemini/config`（可通过 `GEMINI_CONFIG_DIR` 或 `--external-home` 覆盖）。
- **可执行文件发现**：`cantori harness doctor gemini` 优先检测 `gemini`，不存在时自动回退检测 `agy`。
- **实时唤醒**：以异步后台命令运行 `cantori wait --inbox ...`（或多目标 `cantori --external wait --thread ... --inbox ...`）；stdout 刷新退出后宿主立即自动唤醒。

## 2. 安装与验证

```bash
# 安装 Cantori 到 ~/.gemini/config（或自定义 GEMINI_CONFIG_DIR）
python scripts/install.py \
  --target external \
  --external-home ~/.gemini/config \
  --python /path/to/python3

# 检查可执行文件、技能软链与总线可写性
cantori harness doctor gemini --format text

# 可选：预览或修复 Gemini 技能软链
cantori harness setup gemini --format text
cantori harness setup gemini --apply
```

若同时使用多个 harness，执行 `--target all` 可一次性同步全部 5 个目录。

## 3. Gemini / AGY 专项说明

- **单进程混合监听 Codex 线程与收件箱**：AGY 主控可以在同一个后台 `cantori --external wait` 进程里同时监听多个 Codex 工作线程（跨官方与第三方 provider）以及自己的 `inbox` 通道。
- **显式归属**：向 Codex 发送任务时使用 `--external --as Antigravity`（或 `--as Gemini`）加唯一 `--request-id`。
- **无内部服务注入**：其他 Agent 仅通过推送到已布防的 `inbox` 通道或发送离线 `mail` 与 AGY 协作。

## 4. 30 秒冒烟测试

```bash
# 1) 检查离线邮箱并确认总线路径
cantori mail check --as gemini-smoke --scope smoke --format text

# 2) 挂载异步后台监听
cantori wait --inbox coord --consumer gemini-smoke --timeout 120

# 3) 从另一终端或 Agent 按响门铃
cantori inbox push --as tester --channel coord \
  --kind milestone --summary "hello gemini" --request-id smoke-gemini-1
```

更多用法参见 [../messaging.md](../messaging.md)（`--wake-on-marker` 与 `--notify-inbox` 工作流）。

<a id="agy-app"></a>
## 5. Antigravity App 原生会话

在 App 所在的主机上安装 Cantori。使用 [App SSH](https://antigravity.google/docs/ssh/) 时在远端操作。沿用同一个 `agy` 驱动。新安装默认 CLI，`--backend app` 仅指定本次创建，切换默认值只影响新会话。旧版会话继续调用 CLI。明确远程选择后端要求目标节点也支持 1.1。后续命令用返回的 Cantori 会话 ID 替换 ID。

### 启用和验证

仅在可信的用户环境启用。此系统用户下的进程可以使用项目的代理权限。提示词经过本地临时文件和 agentapi 参数，请勿包含秘密。使用长期保留的安装运行 setup。它先预览，`--apply` 会备份并更新默认目录中的 `~/.gemini/config/sidecars/hmux/sidecar.json` 和 `hooks.json` 的 `hmux-observe` 项。保留其他条目。只在 App 中启用该 [Sidecar](https://antigravity.google/docs/sidecars/)，确认项目分配完成。项目 ID 由 App 管理。禁用时先在 App 关闭 hmux，再移除观察器。升级安装路径不变时无需重写设置。切换路径前先等在途任务结束，并保留 setup 输出的备份。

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

### 支持范围与恢复

- 在 App 检查两轮是否显示在同一项目和会话下。使用 `nativeSessionId` 对照。当前使用默认 App 目录，一个系统用户绑定一个项目。App 不接受 `--cwd`、`--effort`、`--permission-mode`、`--ephemeral`、分叉或中断。权限请求和中断请在 App 处理。重命名只更新 Cantori 列表。
- `doctor` 检查项目配置、Sidecar 进程锁和用户级观察器。缺项目时查看 App 的 Sidecar 设置及日志，勿从别的会话复制连接环境。诊断通过后仍需用一条真实会话核验。App 可回落模型，对照 `status` 中的 `model` 与 `observedModel`。CLI 接受的名字可能不同。
- 等本次回复用 `create --wait` 或 `send --wait`。单独的 `wait` 可能先收到历史未读事件。当前台 [Stop 钩子](https://antigravity.google/docs/hooks/) 报告 `NO_TOOL_CALL`，输入历史一致且日志末尾是完整文字回复时，即使 `fullyIdle=false` 仍能确认前台结束。客户端等待超时不会终止 App，后台观察最多一小时。
- [原生任务](../messaging.md#antigravity-会话通知)完成可自动唤醒 App。无需新用户输入，也不增加 Cantori 轮次。`read`、`watch` 和请求恢复保留前台原回复。前台结束后，`status --session agy:ID` 的 `appObservation` 反映当前原生日志。用结果里的 `nativeSessionId` 执行 `cantori agy-app read --conversation UUID` 查看最新确认回复。
- 续发要求输入历史一致且最新日志有对应的 Stop。自动唤醒正在处理时等它结束。缺信号、取消、人工插话或投递不明确时先查 App。界面输入与自动发送没有原子互斥，请勿同时写入。v1.1.0 观察器会丢弃非空闲 Stop。应在空闲时同步升级观察器、Sidecar 与客户端，丢失的 Stop 无法事后补签。
- 每次新写入用唯一请求 ID。重复同一请求复用收据。退出 7 时先查 `cantori recover --request-id test-2`（或 `cantori agy-app recover --request-id test-2`）和 App，勿换 ID 重发。恢复只读原生收据与相符日志，不改写既有判定，并明确报告 `deliveryState`（`accepted` / `delivered` / `completed` / `failed` / `delivery_unknown`）。保留 `~/.gemini/antigravity/sidecar_data/hmux*/data/` 供去重。
- **多项目挂载、轻通知与接管已有会话**：默认 `hmux` sidecar 保持独立项目；如需同时打通 `dev` 等已有 App 项目且不影响原 `hmux` 项目，先运行 `cantori agy-app projects` 查看，再运行 `cantori agy-app attach --project <名称或UUID> --apply` 挂载独立轻量 sidecar（可随时 `detach` 卸载）。可用 `cantori config set --agy-app-project <名称或UUID>` 设默认新建项目，或在 `create` 时传 `--app-project`。向同项目已有会话发轻通知（不带 `--as-user`、不校验历史与 `Stop`）用 `cantori agy-app notify --conversation UUID --request-id REQ --message "..."`；需保留完整历史并开放 `--as-user` 续轮时，由用户显式执行 `cantori agy-app adopt --conversation UUID --project <名称或UUID>`。
- **全文回读、按轮次精准等待/读取与变更汇总**：当 App 精简日志 `transcript.jsonl` 截断超长答复时，`agy-app` 自动按行号从 `transcript_full.jsonl` 回读全文（无法恢复时显式返回 `truncated: true` 与 `completionWarning`）。支持 `cantori wait --session agy:ID --turn TURN`、`cantori wait --request-id REQ`、`cantori wait --from-now` 及 `cantori read --turn TURN` / `--request-id REQ` 精准接入指定轮次；使用 `cantori digest --consumer NAME [--scope PROJ --as ME]` 仅汇总自上次查看以来的状态变化、阻塞与未读紧急邮件。上述 `create --app-project`、`read/wait --turn|--request-id|--from-now`、`recover`、`digest` 及 `agy-app notify` 均支持经 `--node` 跨节点调用（对端需 v1.2+）。
- [异步通知](../messaging.md) 使用独立通道和持久 consumer。在线运行 `cantori wait --inbox CHANNEL --consumer NAME` 才能接到实时事件。空闲时消息保留至下一次等待。需要启动新轮时使用一次 `send`。
