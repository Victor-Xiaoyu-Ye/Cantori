# 本地多 Agent 消息协作总览（`mail` / `inbox` / `wait`）

[English](../messaging.md) | **简体中文**

`harness-mux` 的第 2 层是一套对等、基于本地/共享文件系统的通用协作总线，供 Codex、Claude Code、Gemini/AGY、Pi、DSH 与 Shell 脚本平等使用，**完全不依赖 Codex 二进制**，所有写入严格收敛在 `busDir` 内。

| 原语 | 投递模型 | 是否打断接收方 | 详细参考 |
| --- | --- | --- | --- |
| **`hmux mail`** | 纯拉取、按 scope 持久化邮箱 | 永不打断（零干扰） | [mail.md](mail.md) |
| **`hmux inbox` + `wait --inbox`** | 接收方主动挂载的持久门铃通道 | 仅在接收方挂载 `wait` 时唤醒 | [inbox-wait.md](inbox-wait.md) |

> 实时唤醒完全由接收方自己挂载的后台 `hmux wait --inbox` 进程完成，`hmux` 绝不向 Claude、Gemini/AGY、Pi 或 DSH 内部服务注入消息。

<p align="center">
  <img src="../../assets/diagrams/zh-CN/wakeup-and-messaging.png" alt="底层通信流程：实时门铃唤醒与零打扰离线邮箱" width="100%" />
</p>

## Antigravity 会话通知

在 CLI 和 App 中，后台等待命令能接收事件。先在接收端运行 `hmux wait --inbox CHANNEL --consumer NAME`，发送端用 `mail send --notify-inbox CHANNEL` 或 `inbox push`。同一事件使用同一请求 ID，接收者复用同一 consumer。未监听时事件会积压到下一次等待，普通邮件只入邮箱。需要在空闲会话启动新轮时用 `hmux send --session agy:ID`。对同一任务只选一种触发方式。

## 内置 4 个核心 Skill 分工

| Skill | 安装端 | 定位与核心能力 |
| --- | --- | --- |
| **`agent-mailbox`** | 全平台（Codex、Claude、AGY、Pi、DSH、external） | **Layer 2 通用消息总线**：离线 `mail` + 在线门铃 `inbox`/`wait --inbox`（零 Codex 依赖、`busDir` 沙箱隔离） |
| **`hmux-sessions`** | 全平台（Codex、Claude、AGY、Pi、DSH、external） | **Layer 1 多驱动与 ACP 会话**：`--harness claude\|pi\|agy\|dsh\|acp`、`--ephemeral`、只读 `watch`、跨节点 `--node` |
| **`codex-provider-external`** | 外部宿主（Claude、AGY、Pi、DSH、external） | **Layer 1 外部直驱 Codex**：带 `--external --as <身份>` 查询、创建、分叉、发送与监听 Codex 线程 |
| **`codex-provider-tasks`** | 仅 Codex | **Layer 1 Codex 多 Provider 编排**：隔离额外 Provider、单任务模型/上下文窗口覆盖、`--reply-to` |

## 对等身份、Scope 与总线目录

详见 [mail.md](mail.md#身份scope-与单表存储) 与 [ops-and-config.md](ops-and-config.md#持久化配置与目录解析)。

## 离线拉取式邮件（`hmux mail`）

完整 `mail send|check|list|read|ack`、单表存储、`--broadcast`、`--notify-inbox` 与 64 KiB 护栏见 [mail.md](mail.md)。

### 发送邮件
详见 [mail.md](mail.md#发送邮件)。

### 查收、列表、阅读与确认
详见 [mail.md](mail.md#查收列表阅读与确认)。

## 实时唤醒通道（`hmux inbox` + `wait --inbox`）

完整 `inbox push|list|ack`、单/多目标 `wait`、`--consumer` 租约、`--wake-on-marker`、`--doorbell` 与标准退出码表见 [inbox-wait.md](inbox-wait.md)。

## Pi 与 DSH 专项说明

宿主专属安装与配置（`pi-async@0.5.4`、DSH `--add-dir` / `DEEPSEEK_API_KEY`、`hmux harness doctor/setup`）见 [harnesses/README.md](harnesses/README.md)（[Pi 指南](harnesses/pi.md) · [DSH 指南](harnesses/dsh.md)）。

## 状态清理（`hmux gc`）

`busDir` 配置（[usage.md#持久化配置](usage.md#持久化配置)）、`hmux gc --bus-only` 与版本回滚注意见 [ops-and-config.md](ops-and-config.md)。
