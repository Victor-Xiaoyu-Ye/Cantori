# Harness 接入配置指南

[English](../../harnesses/README.md) | **简体中文**

要在 Cantori 里接入对话或组队，请先看[本地会议室](../usage.md#本地会议室)。使用原生 CLI 对话无需给每个工具安装技能。

本页介绍如何让各工具直接调用 Cantori 的技能、收发消息、接收唤醒通知，或在外部工具中操作 Codex 线程。仅在需要这些功能时，才为相应工具配置宿主目录。

## 已支持 Harness 一览

| Harness | 默认目录 / 覆盖变量 | 离线邮件与实时门铃 | 异步唤醒机制 | 详细指南 |
| --- | --- | --- | --- | --- |
| **Codex** | `~/.codex`（`CODEX_HOME`） | 支持（`agent-mailbox`） | 原生后台 Shell + 第 1 层 RPC | [codex.md](codex.md) |
| **Claude Code** | `~/.claude`（`CLAUDE_CONFIG_DIR`） | 支持（`agent-mailbox`） | 内置后台 Bash 工具 | [claude.md](claude.md) |
| **Gemini / AGY** | `~/.gemini/config`（`GEMINI_CONFIG_DIR`） | 支持（`agent-mailbox`） | 内置异步后台命令 | [gemini.md](gemini.md) |
| **DSH** | `~/.dsh`（`DSH_HOME`） | 支持（`agent-mailbox`） | 内置 `bash(run_in_background=true)` + `--add-dir` | [dsh.md](dsh.md) |
| **Pi** | `~/.pi/agent`（`PI_CODING_AGENT_DIR`） | 支持（`agent-mailbox`） | 可选 `npm:pi-async@0.5.4` 扩展 | [pi.md](pi.md) |
| **Shell / CI 脚本** | 任意目录 | 支持（`cantori mail` / `inbox`） | 阻塞式 `cantori wait --inbox` | [../messaging.md](../messaging.md) |

## 通用安装与诊断

### 1. 安装运行时与技能

在 Release 离线包或克隆后的仓库根目录中执行：

```bash
# 一次性同步安装到全部 5 个支持的 harness
python scripts/install.py \
  --target all \
  --python /path/to/python3

# 或仅安装到单个 harness（codex | claude | pi | dsh | external）
python scripts/install.py --target dsh --python /path/to/python3
```

如需将总线目录独立放在各 Agent 目录之外，可额外追加 `--state-dir /path/to/shared-bus`。

### 2. 检查已安装的 Harness（严格只读）

```bash
# 列出所有内置 harness 适配器及检测状态
cantori harness list --format text

# 诊断全部 harness（或指定单个：codex | claude | gemini | dsh | pi）
cantori harness doctor --format text
cantori harness doctor dsh --format text
```

`cantori harness list` 与 `cantori harness doctor` **100% 只读**：仅检查可执行路径、技能软链、静态配置文件与总线目录可写性，不会启动任何 harness 子进程或改动宿主机配置。

### 3. 带备份与回滚的安全引导配置

```bash
# 1) 预览拟议变更（默认干跑，不落盘）
cantori harness setup <name> --format text

# 2) 交互确认后执行（脚本中可加 --yes）
cantori harness setup <name> --apply

# 3) 随时预览并回滚到最近一次备份
cantori harness setup <name> --revert --format text
cantori harness setup <name> --revert --apply
```

`cantori harness setup` 的安全保障：
- **预览优先**：未显式传入 `--apply` 并确认（或提供 `--yes`）前绝不写入磁盘。
- **备份与回滚**：每次写入前都会把受影响路径快照保存至 `<home>/.hmux-backups/<name>-<UTC时间戳>-<id>/manifest.json`（由 `<home>/.hmux-backups/setup.lock` 串行保护）。
- **零静默宿主修改**：若目标 harness 目录尚未安装本地自包含的 `tool-sources/cantori`（旧安装为 `tool-sources/harness-mux`），`setup` 会直接打印安装提示，绝不跨无关目录乱建链接。

## 接入新的 Harness 适配器

所有 harness 均以轻量、自包含的适配器注册在 `src/cantori/harnesses/` 下：

1. 在 `src/cantori/harnesses/<name>.py` 中实现适配器（提供检测、只读诊断与配置计划）；
2. 在 `src/cantori/harnesses/registry.py` 中注册；
3. 在 `src/cantori/presence.py` 中补充基于环境变量的会话识别（严禁错误继承其他 harness 的会话 ID）；
4. 在 `tests/test_harnesses.py` 中补齐静态诊断、预览/应用/回滚与沙盒隔离测试。

详见 [../architecture.md](../architecture.md)（第 1 层 / 第 2 层边界）与 [../messaging.md](../messaging.md)（完整 `mail` / `inbox` 命令参考）。
