# Gemini / Antigravity (AGY) 配置指南

[English](../../harnesses/gemini.md) | **简体中文**

> 运维与安装指南 —— Agent 仅在 Gemini / AGY 安装或 `doctor` 排障时按需阅读。

Gemini CLI 与 Antigravity（AGY）通过 **第 2 层**（`agent-mailbox`）加入 `harness-mux`，并可通过 **第 1 层**（`codex-provider-external`）向本地或远端 Codex 线程派发带显式归属的任务。

## 1. 能力说明

- **安装的技能**：`agent-mailbox`、`hmux-sessions` 与 `codex-provider-external`。
- **默认目录**：`~/.gemini/config`（可通过 `GEMINI_CONFIG_DIR` 或 `--external-home` 覆盖）。
- **可执行文件发现**：`hmux harness doctor gemini` 优先检测 `gemini`，不存在时自动回退检测 `agy`。
- **实时唤醒**：以异步后台命令运行 `hmux wait --inbox ...`（或多目标 `hmux --external wait --thread ... --inbox ...`）；stdout 刷新退出后宿主立即自动唤醒。

## 2. 安装与验证

```bash
# 安装 harness-mux 到 ~/.gemini/config（或自定义 GEMINI_CONFIG_DIR）
python scripts/install.py \
  --target external \
  --external-home ~/.gemini/config \
  --python /path/to/python3

# 检查可执行文件、技能软链与总线可写性
hmux harness doctor gemini --format text

# 可选：预览或修复 Gemini 技能软链
hmux harness setup gemini --format text
hmux harness setup gemini --apply
```

若同时使用多个 harness，执行 `--target all --external-home ~/.gemini/config` 可一次性同步全部 5 个目录。

## 3. Gemini / AGY 专项说明

- **单进程混合监听 Codex 线程与收件箱**：AGY 主控可以在同一个后台 `hmux --external wait` 进程里同时监听多个 Codex 工作线程（跨官方与第三方 provider）以及自己的 `inbox` 通道。
- **显式归属**：向 Codex 发送任务时使用 `--external --as Antigravity`（或 `--as Gemini`）加唯一 `--request-id`。
- **无内部服务注入**：其他 Agent 仅通过推送到已布防的 `inbox` 通道或发送离线 `mail` 与 AGY 协作。

## 4. 30 秒冒烟测试

```bash
# 1) 检查离线邮箱并确认总线路径
hmux mail check --as gemini-smoke --scope smoke --format text

# 2) 挂载异步后台监听
hmux wait --inbox coord --consumer gemini-smoke --timeout 120

# 3) 从另一终端或 Agent 按响门铃
hmux inbox push --as tester --channel coord \
  --kind milestone --summary "hello gemini" --request-id smoke-gemini-1
```

更多用法参见 [../messaging.md](../messaging.md)（`--wake-on-marker` 与 `--notify-inbox` 工作流）。

<a id="agy-app"></a>
## 5. Antigravity App 原生会话试验入口

在 App 所在的主机上运行 `hmux agy-app`。使用 [App SSH](https://antigravity.google/docs/ssh/) 时，在远端执行。这个入口通过官方 [Sidecar](https://antigravity.google/docs/sidecars/) 和[只观察结束事件的钩子](https://antigravity.google/docs/hooks/) 工作。原 `--harness agy` 继续调用 CLI。当前使用默认 App 数据目录，一个系统用户绑定一个项目。进程由 App 管理，仅通过本机文件交换请求。无需连接私有 RPC、重启服务或导出凭据。

先用隔离的可信项目。启用后，同一系统用户下的进程能以该项目的权限向 Agent 发任务。请保持目录私有，提示词会经过本地文件及 agentapi 参数，勿包含秘密。下列三处使用同一版本。把 `/absolute/path/hmux` 换成独立安装的可执行文件。也可用源码仓库的 Python 运行，在参数最前面加上 `scripts/run.py` 的绝对路径。

1. 在 App 主机创建 `~/.gemini/config/sidecars/hmux/sidecar.json`。

```json
{"command":"/absolute/path/hmux","args":["agy-app","serve"],"restart_policy":"on-failure"}
```

2. 将以下条目合入 `~/.gemini/config/config.json`，填写实际项目 ID。进程会检查 `ANTIGRAVITY_EXECUTABLE_DATA_DIR` 和 App 提供的 `ANTIGRAVITY_PROJECT_ID`，缺失时请查看 Sidecar 日志。不要从旧会话复制连接环境。

```json
{"sidecars":{"hmux":{"enabled":true,"projectId":"PROJECT_ID"}}}
```

启用后请重新查看 config.json 里 hmux 对应的实际项目 ID。App 可能为 Sidecar 新建一个沿用相同工作目录的 hmux 项目。下列命令使用启用后的 ID。

3. 将观察器合入测试项目的 `.agents/hooks.json`。它只记录 hmux 所建 App 会话的空闲事件，直接允许对话停止。缺少对应事件时，读取可能一直显示等待中，续聊会被拒绝。

```json
{"hmux-observe":{"Stop":[{"type":"command","command":"/absolute/path/hmux agy-app observe-stop","timeout":5}]}}
```

4. 在同一主机依次执行，将 UUID 换成首次返回的会话 ID。在 App 对应项目中确认两轮提问和回复完整显示在同一会话里。

```bash
hmux agy-app create --project PROJECT_ID --title "App check" --model flash --message "仅回答 ONE" --request-id demo-1
hmux agy-app status --project PROJECT_ID --conversation UUID
hmux agy-app wait --project PROJECT_ID --conversation UUID --timeout 120
hmux agy-app send --project PROJECT_ID --conversation UUID --after demo-1 --model flash --message "仅回答 TWO" --request-id demo-2
hmux agy-app wait --project PROJECT_ID --conversation UUID --timeout 120
hmux agy-app read --project PROJECT_ID --conversation UUID
```

`accepted` 只表示已投递。模型可能回落，要单独看 `observedModel`。`read` 返回最近观察到的回复，完成前可能是中间内容。只有输入历史匹配、完全空闲的 `NO_TOOL_CALL` 事件与日志大小对应，才会标为 `completed`。`status` 还会查询原生元数据。App 的响应可能封装在 `newConversation`、`sendMessage` 和 `conversationMetadata` 中。结束事件可能指向 `transcript_full.jsonl`，读回只使用 `transcript.jsonl`。是否在界面可见请在 App 内确认。

每次写入指定唯一请求 ID。同一请求重试返回原收据。退出码 5 表示等待超时，7 表示投递结果未知。先查看 App，切勿换新 ID 重发。收据和提示词摘要保存在 `~/.gemini/antigravity/sidecar_data/hmux/data/`，保留这些文件才能去重。手动插话会影响输入序列校验，App 未提供与界面互斥的原子操作，请避免同时输入。停用时关闭该 Sidecar，并仅移除对应的观察器条目。
