# CLI 使用索引

[English](../usage.md) | **简体中文**

使用已安装的 `hmux` 命令。全局选项放在子命令之前：

```text
hmux [-V|--version] [--config-file PATH] [--home PATH] [--state-dir PATH] [--bus-dir PATH] [--node NAME] [--binary PATH] [--app-socket PATH] [--external] [--as NAME | --sender NAME] COMMAND
```

可设置 `HMUX_NODE=<节点名>` 作为默认远端节点（`--node local` 强制回到本机；`config` / `tunnel` / `node` / `harness` / `gc` 等本机命令忽略 `HMUX_NODE`）。默认输出 JSON（常用命令支持 `--format text|quiet`）；写入请带 `--request-id` 并先读后试。

## 本地会议室

在可信项目的目录运行 `hmux web`，浏览器将自动打开。按 Ctrl+C 停止前台服务。使用 `hmux web --no-open` 可手动打开终端中的链接，使用 `--port 8765` 可指定本机端口。界面内有静态示例和快速上手教程。

![在会议室中选择参会成员](../../assets/diagrams/zh-CN/web-room.png)

1. 打开「本机环境」检查可执行文件。检测到程序不代表已登录，请先配置并登录需要使用的 [驱动](drivers.md)。
2. 确认工作目录，最多邀请 8 位成员。点击成员可以设置角色、模型和发言顺序，同一款 Agent 可以邀请多次。「本机会话」显示最近 100 条会话。复用会话会保留原上下文和目录，选择「以分支加入」会在第一次发言时创建分支。
3. 「并行讨论」让各位成员独立作答。「圆桌讨论」按顺序传递本轮前面成员成功回复的前 3,000 个字符。每位成员在多轮讨论中沿用自己的会话。用 **@** 单独追问。「总结会议」会把最近 16 条提问和成功回复的节选交给选定成员，包括单独追问的内容。
4. 按 Enter 发送，Shift+Enter 换行。发送前请检查权限。多位 Agent 可能同时改动文件并产生费用。Codex 拥有完整访问权限，无需逐次审批。需要授权或补充输入时，请回到原客户端处理。
5. 点击停止按钮可以中断当前回合，并跳过尚未发言的成员。关闭页面会停止后续发言，已接收的任务继续运行。重新打开会议可以刷新未完成的回复。如果发送结果不确定，请先根据会话与请求 ID 核实。查找 Codex 回合时会在最近 8 轮中匹配对应 ID。

服务只监听 `127.0.0.1`。启动链接包含本次进程有效的操作令牌，请勿分享链接或转发端口。界面始终使用本机路由，即使设置了 `HMUX_NODE` 也是如此。「协作消息」支持本机邮件和通知操作。跨机执行、变更隧道及管理操作请使用 CLI，具体参数可在「命令参考」中查阅。

会议记录以明文保存在 `<stateDir>/web`，包括提问、角色、会话 ID 和回复。单次保存上限为 8 MiB。删除记录或达到上限需要另开会议时，请先导出 Markdown。删除会议不会删除原 CLI 会话。

## v1.0.0 命令速查

| `hmux` 子命令 | 专题 |
| --- | --- |
| `create --tag T`、`list --origin external`、`rename`、`section`、`cleanup`、`unarchive --manifest PATH` | [会话组织与正文前缀](session-organization.md) |
| `snapshot`、`ui`、`snapshot --events --format jsonl` | [只读观察](snapshot-ui.md) |
| `search TERM`、`search TERM --occurrences T`、`fork --thread T --last-turn U` | [搜索与保留指定回合的分叉](history-search.md) |
| `send --mode queue`、`queue list/check/update/delete/reorder`、`send --mode start --service-tier-for-turn fast` | [Codex 队列与投递核验](codex-queue.md) |
| `create --harness acp --agent PROFILE`、`send --session acp:ID` | [ACP v1 会话恢复、选项与 MCP](acp-v1.md) |
| `handoff prepare`、`handoff verify`（仅本机） | [通过 mail 或 inbox 交接文件引用](handoff.md) |

退出码 `7` 表示 `delivery_unknown`。保留请求 ID，先核对回执。Codex 发送可用 `hmux queue check --thread T --request-id R` 核验。另见[远端能力表](multi-node.md#v100)。

## 按场景直达参考卡片

| 需要做什么 | 阅读文档 |
| --- | --- |
| Codex 线程（`doctor`、`server`、`models`、`read --last`、`archive/unarchive/compact`、`create/fork/resume`、`send --mode`、`--service-tier fast`、`--effort persistent`、`--reply-to`、`--external`） | [codex-threads.md](codex-threads.md) |
| 非 Codex 与 ACP 驱动（`--harness claude\|pi\|agy\|dsh\|acp`、`--ephemeral`、只读 `watch`） | [drivers.md](drivers.md) |
| 离线拉取式邮箱（`mail send/check/list/read/ack`） | [mail.md](mail.md) |
| 在线门铃（`inbox`）与单/多目标 `wait`（游标租约、标记、退出码 `0`–`130`） | [inbox-wait.md](inbox-wait.md) |
| 多节点 SSH 路由（`node add/inventory`、共享文件系统 `busDir`） | [multi-node.md](multi-node.md) |
| 反向 SSH 隧道（`tunnel setup/up/down/autostart`） | [tunnel.md](tunnel.md) |
| 持久化配置、1.0 迁移、`gc`、`hmux upgrade`、`codex-delegation` | [ops-and-config.md](ops-and-config.md) |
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
详见 [drivers.md](drivers.md#日常用法与顺手快捷键) 与 [drivers.md](drivers.md#只读实时流hmux-watch-vs-hmux-wait)。

### 多目标等待与结构化收件箱
详见 [inbox-wait.md](inbox-wait.md)。

### 持久化配置
详见 [ops-and-config.md](ops-and-config.md#持久化配置与目录解析)。

### 回复投递与外部 Agent
详见 [codex-threads.md](codex-threads.md#回传投递--reply-to-与-reply) 与 [codex-threads.md](codex-threads.md#外部-agent-调用--external)。

### 显式升级（`hmux upgrade`）
详见 [ops-and-config.md](ops-and-config.md#显式升级hmux-upgrade)。

### 原生子代理分工
详见 [ops-and-config.md](ops-and-config.md#原生-codex-子代理分工)。
