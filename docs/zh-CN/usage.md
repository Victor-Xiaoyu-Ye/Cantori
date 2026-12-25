<a id="cli-使用索引"></a>
# Cantori · 和鸣使用指南

[English](../usage.md) | **简体中文**

[下载桌面版](https://victor-xiaoyu-ye.github.io/Cantori/)，或安装 Python 包后在可信项目的目录运行 `cantori`。要和 Agent 对话，请先安装并登录相应的 [CLI](drivers.md)。Cantori 会在后台调用它们，无需逐一打开窗口或配置 ACP。

想先看看效果？首次启动时选「跳过，直接开始」，再打开标有「示例」的会议。示例不会调用模型。

## 本地会议室

1. **找到对话。** 首次打开时选择历史来源，点「选择对话」。按项目目录或标题搜索，点标题预览最近的消息。以后随时可以从「接入历史」返回。
2. **决定谁来回答。** 选一条对话，点「导入所选」即可续聊。也可以选中同一项目的 Codex 和 Claude Code 对话，点「导入并编排」，让 **2–8 条对话**一起参与讨论。
3. **核对目录，发出第一个问题。** 选「并行讨论」让每位成员独立回答，或选「圆桌讨论」让后面的成员看到前面成员的回复节选。可以先问「这次修改最容易引发什么回归？各提一条测试建议，先不要改文件。」

> 预览和导入都在本机完成，不调用模型。发送消息后，Agent 可能修改文件并产生费用。Codex 拥有完整访问权限，无需逐次审批。

[找不到对话](#接入已有对话) · [按项目自动发现](#按项目继续) · [追问、总结与停止](#开会与协作) · [常用命令](#常用命令速查)

### 接入已有对话

即使从未用过 Cantori，也能接入原生对话。请使用保存原始记录的电脑和系统账户，保留原项目和历史文件。可从「接入历史」→「更多 Agent 与历史来源」核对实际扫描目录。

- **继续原会话**时，每位成员保留自己的上下文。你发送的消息也会进入对应的原会话。
- **用节选新建对话**时，先编辑草稿，删去不想共享的内容。只有实际发送的文字会带入新对话。原会话暂时无法继续时，Cantori 会说明原因，由你决定下一步。
- 勾选多条对话并点「导入所选」会分别保存每条记录。重复导入会保留已有条目。Cantori 只保存会话引用、标题和目录等信息，查看时再读取节选。

<details>
<summary>查看七种工具的历史目录、续聊条件和可选 ACP 来源</summary>

每个来源最多列出最近 250 条对话，每次预览最多展示最近 12 条消息。部分记录可能没有可读正文。

| 来源 | 本机记录位置与续聊条件 |
| --- | --- |
| Codex | 默认在 `~/.codex/sessions`，可通过 `CODEX_HOME` 或 `cantori --home PATH web` 指定主目录。原项目目录必须存在。 |
| Claude Code | 默认在 `~/.claude/projects`，设置 `CLAUDE_CONFIG_DIR` 后改为读取该目录下的 `projects`。原项目目录必须存在。 |
| Antigravity CLI | 位于 `~/.gemini/antigravity-cli`，通过 `agy` 命令行续聊。缺少原目录信息时，Cantori 会使用启动时的目录，请仔细核对。 |
| Antigravity App | 位于 `~/.gemini/antigravity`，关闭 App 也可预览本机记录。要在原会话续聊，需在原项目中运行 [App sidecar](harnesses/gemini.md#5-antigravity-app-原生会话)，可用 `cantori agy-app doctor` 检查。 |
| DSH | 扫描 `~/.dsh/sessions` 或 `DSH_HOME` 下的 `sessions`。支持默认 JSONL 和 Zstandard 压缩文件，续聊使用原生会话 ID。自定义预设可预览，不直接交给 headless 驱动。自定义 SQLite 后端暂不支持。 |
| Pi | 默认目录为 `~/.pi/agent/sessions`。支持 `PI_CODING_AGENT_DIR`、`PI_CODING_AGENT_SESSION_DIR` 和用户设置中的 `sessionDir`。预览当前分支，续聊时核对原文件、会话 ID、项目和创建时间。 |
| OpenCode | 直接读取 `~/.local/share/opencode/opencode.db` 中的原生会话，支持 `XDG_DATA_HOME` 和新版 CLI 的 `OPENCODE_DB`。续聊使用 `opencode run --session ses_…`。只有旧版 `storage` JSON 存档时可预览和分享节选，请先用 OpenCode 恢复原会话。 |
| Gemini CLI | 扫描 `~/.gemini/tmp/*/chats/session-*`，支持 JSONL 和不超过 8 MiB 的旧版 JSON。`GEMINI_CLI_HOME` 替换用户主目录。通过 `projects.json`、`.project_root` 或项目指纹确认原路径。若缺少映射，导入后点「确认原项目」，输入完整路径并验证。续聊使用 `gemini --resume UUID`。 |
| 可选 ACP | 「更多 Agent 与历史来源」可勾选已有 Cantori ACP 会话。仅展示已保存的回复节选，能否续聊取决于工具。OpenCode 和 Gemini CLI 的原生历史无需此选项。 |

</details>

### 按项目继续

- 在选择页指定项目，点「项目内各选最新」，用该目录下各原生工具最新的可续聊对话替换当前勾选。未指定项目时使用启动目录。不自动邀请 ACP 工具。
- 可在导入时勾选自动发现，或从「接入历史」→「更多 Agent 与历史来源」选择要关注的原生工具。启动和切回窗口时会检查这些工具，侧栏只推荐与启动目录匹配的记录。点击刷新图标可立即更新。未打开的推荐不会写入会议库。
- 启动目录决定上次会议的位置，切换工具的用户数据目录会切换工作区配置。每种配置单独记录来源偏好和上次打开的会议。以前版本未标记配置的会议仍在原状态目录中可用。重新打开不会重发消息。切回原 CLI 产生的新消息，可在「原对话」中刷新查看。
- 扫描发生在运行 Cantori 的电脑和系统账户下。Windows、WSL、容器与远程主机的用户目录可能不同。请在保存历史的环境中运行 Cantori。可在「更多 Agent 与历史来源」中核对实际扫描位置，调整环境变量后重启。找不到可执行文件时使用 `cantori harness doctor --format text` 检查。

### 开会与协作

1. 打开「本机环境」检查可执行文件，登录状态需另行确认。
2. 确认工作目录，最多邀请 8 位成员。点击成员可以设置角色、模型和发言顺序，同一款 Agent 可以邀请多次。在「更多工具」→「本机会话」可查看最近 100 条会话。复用会话会保留原上下文和目录，选择「以分支加入」会在第一次发言时创建分支。
3. 「并行讨论」让各位成员独立作答。「圆桌讨论」按顺序传递本轮前面成员成功回复的前 3,000 个字符。每位成员在多轮讨论中沿用自己的会话。用 **@** 单独追问。「总结会议」会把最近 16 条提问和成功回复的节选交给选定成员，包括单独追问的内容。
4. 按 Enter 发送，Shift+Enter 换行。需要授权或补充输入时，请回到原客户端处理。
5. 点击停止按钮可以中断当前回合，并跳过尚未发言的成员。关闭页面会停止后续发言，已接收的任务继续运行。重新打开会议可以刷新未完成的回复。如果发送结果不确定，请先根据会话与请求 ID 核实。查找 Codex 回合时会在最近 8 轮中匹配对应 ID。

### 本地服务与记录

从终端启动 `cantori web` 时，按 Ctrl+C 可以结束前台服务。使用 `cantori web --no-open` 可以手动打开终端中的链接，使用 `cantori web --port 8765` 可以指定本机端口。

服务只监听 `127.0.0.1`。启动链接包含本次进程有效的操作令牌，请勿分享链接或转发端口。界面始终使用本机路由，即使设置了 `HMUX_NODE` 也是如此。「更多工具」里有「快速上手」「协作消息」和「命令参考」。用「协作消息」处理本机邮件和通知。跨机执行、变更隧道及管理操作请使用 CLI。

会议记录以明文保存在 `<stateDir>/web`，包括提问、角色、会话 ID 和回复。单次保存上限为 8 MiB。删除记录或达到上限需要另开会议时，请先导出 Markdown。删除会议不会删除原 CLI 会话。

用 `cantori config show --format text` 可查看当前[状态目录](ops-and-config.md)。新版默认使用 `cantori` 目录，升级时会沿用唯一已有数据的旧目录。若提示多个目录都有数据，请先核对路径再选择。

<a id="v100-命令速查"></a>
## 常用命令速查

安装 Python 包后，运行 `cantori --help` 查看所有命令，`cantori create --help` 查看单个命令的用法。原有脚本中的 `hmux` 子命令仍可使用。两种命令沿用相同的 `HMUX_*` 环境变量、[配置及状态目录](ops-and-config.md)。

<details>
<summary>全局选项、远端节点和输出格式</summary>

全局选项放在子命令之前。也可以通过 `python -m cantori.cli web` 启动本地工作区。

```text
cantori [-V|--version] [--config-file PATH] [--home PATH] [--state-dir PATH] [--bus-dir PATH] [--node NAME] [--binary PATH] [--app-socket PATH] [--external] [--as NAME | --sender NAME] COMMAND
```

可设置 `HMUX_NODE=<节点名>` 作为默认远端节点（`--node local` 强制回到本机；`config` / `tunnel` / `node` / `harness` / `gc` 等本机命令忽略 `HMUX_NODE`）。默认输出 JSON（常用命令支持 `--format text|quiet`）；写入请带 `--request-id` 并先读后试。

</details>

| `cantori` 子命令 | 专题 |
| --- | --- |
| `create --tag T`、`list --origin external`、`rename`、`section`、`cleanup`、`unarchive --manifest PATH` | [会话组织与正文前缀](session-organization.md) |
| `snapshot`、`ui`、`snapshot --events --format jsonl` | [只读观察](snapshot-ui.md) |
| `search TERM`、`search TERM --occurrences T`、`fork --thread T --last-turn U` | [搜索与保留指定回合的分叉](history-search.md) |
| `send --mode queue`、`queue list/check/update/delete/reorder`、`send --mode start --service-tier-for-turn fast` | [Codex 队列与投递核验](codex-queue.md) |
| `create --harness acp --agent PROFILE`、`send --session acp:ID` | [ACP v1 会话恢复、选项与 MCP](acp-v1.md) |
| `handoff prepare`、`handoff verify`（仅本机） | [通过 mail 或 inbox 交接文件引用](handoff.md) |

退出码 `7` 表示 `delivery_unknown`。保留请求 ID，先核对回执。Codex 发送可用 `cantori queue check --thread T --request-id R` 核验。另见[远端能力表](multi-node.md#v100)。

## 按场景直达参考卡片

| 需要做什么 | 阅读文档 |
| --- | --- |
| Codex 线程（`doctor`、`server`、`models`、`read --last`、`archive/unarchive/compact`、`create/fork/resume`、`send --mode`、`--service-tier fast`、`--effort persistent`、`--reply-to`、`--external`） | [codex-threads.md](codex-threads.md) |
| 非 Codex 与 ACP 驱动（`--harness claude\|pi\|agy\|dsh\|opencode\|gemini-cli\|acp`、`--ephemeral`、只读 `watch`） | [drivers.md](drivers.md) |
| 离线拉取式邮箱（`mail send/check/list/read/ack`） | [mail.md](mail.md) |
| 在线门铃（`inbox`）与单/多目标 `wait`（游标租约、标记、退出码 `0`–`130`） | [inbox-wait.md](inbox-wait.md) |
| 多节点 SSH 路由（`node add/inventory`、共享文件系统 `busDir`） | [multi-node.md](multi-node.md) |
| 反向 SSH 隧道（`tunnel setup/up/down/autostart`） | [tunnel.md](tunnel.md) |
| 持久化配置、1.0 迁移、`gc`、`cantori upgrade`、`codex-delegation` | [ops-and-config.md](ops-and-config.md) |
| Windows Codex Desktop 共存与 Win32 ACL | [windows.md](windows.md) |
| 各 Harness 单独配置（`codex`、`claude`、`gemini`、`dsh`、`pi`） | [harnesses/README.md](harnesses/README.md) |

## 旧版章节锚点跳转

### 检查与连接
详见 [codex-threads.md](codex-threads.md#检查与连接)。

### 默认 Provider 路由模式（`defaultProviderMode`）
详见 [codex-threads.md](codex-threads.md#默认-provider-路由模式defaultprovidermode)。

### 创建、分叉与恢复
详见 [codex-threads.md](codex-threads.md#创建分叉与恢复)。

### 发送、等待与中断
详见 [codex-threads.md](codex-threads.md#发送中断与单线程-wait) 与 [inbox-wait.md](inbox-wait.md#标准-wait-退出码表)。

### 顺手 CLI 优化与只读 `watch`（`v0.9.0+`）
详见 [drivers.md](drivers.md#日常用法与顺手快捷键) 与 [drivers.md](drivers.md#只读实时流cantori-watch-vs-cantori-wait)。

### 多目标等待与结构化收件箱
详见 [inbox-wait.md](inbox-wait.md)。

### 持久化配置
详见 [ops-and-config.md](ops-and-config.md#持久化配置与目录解析)。

### 回复投递与外部 Agent
详见 [codex-threads.md](codex-threads.md#回传投递--reply-to-与-reply) 与 [codex-threads.md](codex-threads.md#外部-agent-调用--external)。

<a id="显式升级hmux-upgrade"></a>
### 显式升级（`cantori upgrade`）
详见 [ops-and-config.md](ops-and-config.md#显式升级cantori-upgrade)。

### 原生子代理分工
详见 [ops-and-config.md](ops-and-config.md#原生-codex-子代理分工)。
