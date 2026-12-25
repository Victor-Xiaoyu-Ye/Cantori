<div align="center">

# Harness Mux · GUI + CLI

**把 Codex、Claude Code、Antigravity、DSH、Pi、OpenCode 和 Gemini CLI 的旧对话拉进同一场会议，接着上次的工作继续。**

本仓库基于 <a href="https://github.com/xukp20/harness-mux">xukp20/harness-mux</a>，新增 Windows、macOS 桌面应用和浏览器界面，保留原有 <code>hmux</code> 命令行功能。

<p>
  <a href="README.md">English</a> | <strong>简体中文</strong>
</p>

<p>
  <img src="https://img.shields.io/badge/version-1.3.2-blue?style=flat-square" alt="Version 1.3.2" />
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/harnesses-Codex%20%7C%20Claude%20%7C%20Antigravity%20%7C%20DSH%20%7C%20Pi%20%7C%20OpenCode%20%7C%20Gemini%20CLI%20%7C%20ACP-0f766e?style=flat-square" alt="Codex, Claude, Antigravity, DSH, Pi, OpenCode, Gemini CLI, ACP" />
  <img src="https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-1f2937?style=flat-square" alt="Linux, macOS, Windows" />
  <img src="https://img.shields.io/badge/license-MIT-64748b?style=flat-square" alt="MIT License" />
</p>

<p>
  <a href="#下载桌面版">下载桌面版</a> · <a href="#gui-版快速启动">浏览器版</a> ·
  <a href="#开第一场会议">开第一场会议</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#已接入的-harness">支持矩阵</a> ·
  <a href="#快速开始">CLI 示例</a> ·
  <a href="#安装">安装</a> ·
  <a href="#文档地图">文档地图</a>
</p>

</div>

## 下载桌面版

[Windows x64 安装程序](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest/download/Harness-Mux-win-x64-setup.exe) · [Mac Apple Silicon](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest/download/Harness-Mux-mac-arm64.dmg) · [Mac Intel](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest/download/Harness-Mux-mac-x64.dmg)

桌面版内置 Python 和 hmux，双击即可打开独立窗口。只需在本机安装并登录想用的 Agent CLI。首次启动可勾选已有对话，直接「导入并编排」。新会议点击文件夹图标选择项目，已接入的对话沿用原目录。

- **Windows 10 22H2 / 11 x64** 运行安装程序，安装到当前用户并从开始菜单打开。需要 .NET Framework 4.8 和 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)。本版为跨平台编译，未在 Windows 实机运行。
- **macOS 13 或更高版本** 根据「关于本机」中的芯片选择安装包。打开 DMG，将 Harness Mux 拖入「应用程序」。
- **应用签名** 使用 Mac 本地临时签名，未经 Apple 公证。Windows 安装包没有发布者签名。系统可能提示或阻止打开。请核对[发布页](https://github.com/Victor-Xiaoyu-Ye/harness-mux/releases/latest)及 SHA-256 校验值，受限设备可以使用下方浏览器版。
- **外观** 桌面版和浏览器版默认跟随系统实时切换深浅色。点击右上角的外观图标，可选择「跟随系统」「浅色」或「深色」。重启后会保留当前本机配置的选择。
- **检查更新** 在首次启动页面或侧栏点击「检查更新」。应用按需查询本仓库的稳定版，下载对应安装包并校验 SHA-256。点击「显示安装包」，结束工作后退出应用，再运行 Windows 安装程序或替换 Mac 应用。会议记录和 CLI 历史存放在应用目录之外，升级后会保留。
- **Mac v1.3.0 用户** 请直接使用上方 DMG 链接升级一次。v1.3.1 已修复应用内下载问题。

[桌面版构建和发布说明](https://github.com/Victor-Xiaoyu-Ye/harness-mux/blob/main/desktop/README.md)

## GUI 版快速启动

已安装 [uv](https://docs.astral.sh/uv/) 的用户，在可信项目目录打开终端，复制下面这条命令即可启动本仓库的 GUI 版。首次运行会下载项目和依赖，如有需要还会下载 Python 3.12，请等待浏览器自动打开。

```bash
uvx --python 3.12 --from "https://github.com/Victor-Xiaoyu-Ye/harness-mux/archive/refs/heads/main.zip" hmux web
```

<details>
<summary>没有 uv？展开查看 Python 3.11+ 和 pip 安装步骤</summary>

首次使用时创建独立环境。macOS 或 Linux 用户请先确认 `python3` 版本为 3.11 或更高。

```bash
python3 -m venv "$HOME/.venvs/hmux-gui"
source "$HOME/.venvs/hmux-gui/bin/activate"
python -m pip install "https://github.com/Victor-Xiaoyu-Ye/harness-mux/archive/refs/heads/main.zip"
hmux web
```

Windows 用户请打开命令提示符（`cmd.exe`）。

```bat
py -3 -m venv "%USERPROFILE%\.venvs\hmux-gui"
call "%USERPROFILE%\.venvs\hmux-gui\Scripts\activate.bat"
python -m pip install "https://github.com/Victor-Xiaoyu-Ye/harness-mux/archive/refs/heads/main.zip"
hmux web
```

下次使用时，在项目目录重新执行第二行激活命令，再运行 `hmux web`。如果提示找不到 `web` 子命令，请检查是否激活了这个环境。上游 v1.2.0 发布包尚未包含 GUI。

</details>

如果之前已使用过旧版，可在上面的命令中把 `uvx` 改成 `uvx --refresh` 刷新缓存。请保持终端运行，勿分享启动链接。想先体验界面，可以点击左侧「最近会议」中标有「示例」的会议，全程不会调用模型。退出时在终端按 Ctrl+C。

### 从上次的对话继续

![首次打开时选择七种本机历史来源](assets/diagrams/zh-CN/web-history.png)

1. **选择来源。** 首次打开时，界面会读取当前用户的本地工具配置。勾选来源，按标题或项目搜索，点开预览，再勾选具体对话。选择项目后点「项目内各选最新」，可以一次选中每款可用原生工具的最近一条可续聊记录。也可以先跳过，以后从侧栏的「接入历史」进入。
2. **各自续聊，或一起开会。** 点击「导入所选」，每条对话都会出现在侧栏。选中 **2–8 条**后点击「导入并编排」，即可组成团队。每位成员保留自己的原会话上下文。点右侧图中的成员可以单独追问，点中心回到全员讨论。
3. **核对目录和接收方，再发送。** 例如，让 Codex 检查实现，Claude Code 查找遗漏的边界条件，Antigravity 评估性能风险。需要让其他成员看到某段原文时，点「分享节选」编辑后加入会议草稿。

**下次接着工作。** 勾选自动发现后，从项目目录启动或切回窗口，侧栏的「项目动态」会列出该目录新发现的对话，点开才保存引用。重新启动时会恢复这个目录上次打开的会议、成员和讨论方式。进入「接入历史」→「更多 Agent 与历史来源」可核对扫描目录、开关自动发现。

**第一次用 hmux 也能继续旧对话。** 在「接入历史」中选择 OpenCode 和 Gemini CLI，选中同一项目里的两条对话，点「导入并编排」。hmux 在后台调用 `opencode` 和 `gemini`，沿用各自的原会话 ID 和项目目录。七款原生工具都无需配置 ACP。Gemini CLI 若只留下项目指纹，导入后点「确认原项目」并输入原路径。旧版 OpenCode 如果只剩 JSON 归档，需先在 OpenCode 中恢复。[查看历史位置和限制](docs/zh-CN/usage.md)

**其他工具。** 在「邀请 Agent」中展开「更多 Agent · 可选 ACP」，可以添加 Cursor、GitHub Copilot、Qwen Code、Factory Droid 和自定义配置。已有的 hmux ACP 会话仍沿用原连接，恢复能力取决于对应工具。

扫描与导入都在本机完成，不调用模型。工作区保存引用、标题和项目信息，请保留原始文件，以便预览和续聊。**Antigravity App** 要续接原对话，需要原项目的 [sidecar 服务](docs/zh-CN/harnesses/gemini.md#5-antigravity-app-原生会话)。离线时可以检查节选，带到新 CLI 对话或加入会议草稿。**Antigravity CLI** 可通过 `agy` 直接续聊。

![从七条历史对话组成团队，图中为示例数据](assets/diagrams/zh-CN/web-room.png)

### 开第一场会议

**默认只需打开会议室。** 配置好要用的 CLI 后，hmux 会在你确认发送时按需调用原生驱动，追问沿用原会话。无需为每位成员单独打开终端或配置 ACP。新会议只预选原生驱动，使用 ACP 需要主动邀请或导入已有会话。

1. **邀请成员。** 在「本机环境」查看已检测到的工具，先配置并登录要使用的 [Agent CLI](docs/zh-CN/harnesses/README.md)。点击「邀请 Agent」添加成员，或从「本机会话」选择已有会话。只装了一款 Agent 也可以邀请两次，分别担任代码评审和测试工程师。
2. **选择讨论方式。** 「并行讨论」让成员独立回答。「圆桌讨论」会把本轮前面成员的回复节选传给后面的成员。点击成员可调整模型、角色和发言顺序。
3. **确认工作目录，输入议题。** 试着输入「请审查当前代码改动，指出最可能出现的回归问题，并给出一个能发现它的测试用例。暂时不要改动文件。」
4. **追问并整理结论。** 用 **@** 指定成员回答，或点击「总结会议」选择一位成员整理纪要。点击右上角下载按钮即可导出 Markdown。

> 实际发言会使用各 Agent 的 CLI 权限，可能修改文件并产生费用。Codex 具有完整访问权限，无需逐次审批。会议记录以明文保存在本机。关于内容共享、记录保存和中断任务，详见[会议室使用指南](docs/zh-CN/usage.md#本地会议室)。

---

## v1.2.0 新功能

- **Antigravity App 多项目挂载与会话互通**：保持默认 `hmux` 项目隔离不变，用 `hmux agy-app attach --project <名称> --apply` 按需挂载已有 App 项目；支持 `create --app-project`、`hmux agy-app notify` 轻通知唤醒同项目会话，以及 `hmux agy-app adopt` 接管空闲手工会话并保留历史。详见 [Antigravity App 指南](docs/zh-CN/harnesses/gemini.md#agy-app)。
- **全文回读、按轮次精准等待/回读与增量汇总**：自动从 `transcript_full.jsonl` 恢复被精简日志截断的长答复；非 Codex 驱动支持 `wait`/`read --turn|--request-id` 与 `wait --from-now`；新增四态恢复 `hmux recover --request-id` 与增量进度/阻塞汇总 `hmux digest --consumer`，均支持本机及跨节点 `--node` 调用。

## 核心能力

<p align="center">
  <img src="assets/diagrams/zh-CN/overview-architecture.png" alt="Harness Mux 全景架构图" width="100%" />
</p>

`harness-mux` 将单机或跨 Linux / macOS / Windows 的异构 AI 编码 Agent 串成一个协作网络——**不修改宿主一行代码，也无需部署常驻公网中继守护进程**：

1. **平等的第 1 层多 Harness 调度 + 通用 ACP（`--harness`）**：通过同一套 CLI（`create`、`send`、`list --harness all`、`read`、`status`、`watch`、`interrupt`、`fork`、`wait`）在本地或跨 SSH 驱动 7 款原生工具（`codex`、`claude`、`pi`、`agy`、`dsh`、`opencode`、`gemini-cli`），以及任意兼容 [Agent Client Protocol (ACP)](https://agentclientprotocol.com) 的工具（`--harness acp --agent <profile>`）。非 Codex 驱动**完全不依赖 `codex` 二进制**；Codex 继续直连原生 `app-server` 单一事实源，并允许官方订阅 Codex App 与后台第三方 Provider 隔离共存互通。
2. **零侵入的第 2 层对等协作总线（`mail` + `inbox`）**：任意 Agent 组合皆可使用**离线拉取式邮箱 `mail`**（从不打断，单 scope 恒定 4 文件）或**接收方自声明 `inbox` 门铃唤醒**（POSIX `AF_UNIX` 数据报零轮询，Windows / 沙箱自动平滑降级；单目录 `busDir` 沙箱隔离；绝不向外部 Agent server 反向注入）。
3. **零守护进程跨机互通 + 按需反向隧道（`hmux node` / `hmux tunnel`）**：直接复用现有 OpenSSH 配置（`~/.ssh/config`、密钥、`ProxyJump`）跨三端通信。处于 NAT 后的工作站或笔记本可通过 `hmux tunnel up` 按需建立纯回环反向隧道（还支持免 root/管理员权限的 `hmux tunnel autostart` 登录自动重连）。
4. **默认安全与版本抗漂移**：只读体检（`doctor`、`harness doctor`）、预览审批门禁（`--dry-run` + 确定性 `planHash`）、独占消费租约锁，以及浅层通用 JSON/文本兜底（`schemaFallback`），从容应对上游 CLI 格式升级。

---

## 已接入的 Harness

| Harness | Layer 1 驱动（`--harness`） | Layer 2 总线（`mail` / `inbox`） | 已实测版本 / 内置 Profile | 独立配置手册 |
| --- | --- | --- | --- | --- |
| **Codex** | 原生 `app-server` 单一事实源 + 多 Provider 隔离 | 完整支持（`agent-mailbox`） | `0.162.0` – `0.174.0`（三平台历史验证）<br>`0.177.3`（Linux 本机协议核对与隔离测试） | [docs/zh-CN/harnesses/codex.md](docs/zh-CN/harnesses/codex.md) |
| **Claude Code** | 原生后台 CLI（`stream-json`、`fork`、`--permission-mode`） | 完整支持（`agent-mailbox`） | `2.1.337` – `2.1.339`（Win/Linux/macOS） | [docs/zh-CN/harnesses/claude.md](docs/zh-CN/harnesses/claude.md) |
| **Antigravity / AGY** | App Sidecar 或后台 CLI（`agy` `stream-json`、`--effort`、`--permission-mode`） | 完整支持（`agent-mailbox`） | `agy 1.5.26`（Win/Linux/macOS） | [docs/zh-CN/harnesses/gemini.md](docs/zh-CN/harnesses/gemini.md) |
| **DSH** | 原生后台 CLI（`--profile headless --json`、`--permission-mode`） | 完整支持（`agent-mailbox`） | `0.2.2-rc.5`（Win/Linux/macOS） | [docs/zh-CN/harnesses/dsh.md](docs/zh-CN/harnesses/dsh.md) |
| **Pi** | 原生后台 CLI（`--mode json`、`--provider`、`--effort`、`fork`） | 完整支持（`agent-mailbox`） | `0.73.0`、`1.8.0`（Win/Linux/macOS） | [docs/zh-CN/harnesses/pi.md](docs/zh-CN/harnesses/pi.md) |
| **OpenCode** | 原生 `opencode run --format json --session` | `hmux` CLI | `1.19.6`（macOS，本地模拟模型） | [原生驱动](docs/zh-CN/drivers.md) |
| **Gemini CLI** | 原生 `gemini --output-format stream-json --resume` | `hmux` CLI | `0.74.1`（macOS，本地模拟模型） | [原生驱动](docs/zh-CN/drivers.md) |
| **ACP（通用协议）** | 纯标准库 ACP JSON-RPC 2.0 over stdio（`--harness acp --agent <profile>`） | 完整支持（`hmux` CLI） | 内置 `cursor`、`opencode`、`copilot`、`gemini-cli`、`qwen`、`droid` + 自定义 `config.json` | [docs/zh-CN/drivers.md](docs/zh-CN/drivers.md) |
| **Shell / CI** | — | 完整支持（`hmux` CLI） | 任意 POSIX / PowerShell | [docs/zh-CN/harnesses/README.md](docs/zh-CN/harnesses/README.md) |

> `hmux harness doctor --format text` 检查七个原生驱动和可选的 ACP 配置。OpenCode 和 Gemini CLI 直接使用各自已登录的 CLI，无需运行 `hmux harness setup`。终端中使用 `--harness gemini-cli` 选择 Google Gemini CLI。旧参数 `--harness gemini` 仍指向 Antigravity（`agy`）。

---

## 快速开始

使用 [`hmux web`](#gui-版快速启动) 打开本地会议室，使用 `hmux ui` 打开只读终端面板。下方 CLI 示例涵盖本地和跨机工作流。

### 1. 本地或跨机驱动任意 Harness（Layer 1）

```bash
# 拉起后台 Claude 或 Pi 会话（无需安装 codex）
hmux create --harness claude --cwd /abs/repo --permission-mode accept-edits \
  --message "审查鉴权改动，并在完成后输出 READY。" --consumer lead --wait

# 幂等追问并按文本标记唤醒（支持 line / substring 匹配）
hmux send --session <SESSION_ID> --message "补充单元测试。" --request-id req-2 --consumer lead
hmux wait --session claude:<SESSION_ID> --wake-on-marker READY --marker-match substring --consumer lead

# 统一盘点所有 Harness 会话、只读实时看进度、或直接调用 ACP 生态工具
hmux list --harness all --limit 10 --format text
hmux watch --session last --format text
hmux create --harness acp --agent cursor --cwd /abs/repo --message "审查本次 diff" --wait --format quiet
git diff | hmux send --session last --message-file - --message "检查边界条件" --wait --format quiet
hmux create --harness claude --ephemeral --wait --format quiet --message "总结 README.md"
hmux --node mac-mini create --harness pi --provider openai --model gpt-5 --message "运行检查" --wait
```

### 2. 对等通信：离线邮箱与在线门铃（Layer 2）

```bash
# 离线拉取式邮箱（零打扰；首次写给新收件人需加 --new 防拼写错误）
hmux mail send --as worker-a --scope myproj --to lead --new --subject "阶段 1 就绪" --body "详见 report.md"
hmux mail check --as lead --scope myproj --format text
hmux mail read --id m-1 --scope myproj --format md
hmux mail ack --as lead --scope myproj --id m-1

# 接收方自声明实时门铃（POSIX 零轮询，Windows/沙箱自动降级）
hmux wait --inbox coord --inbox-kind blocked --inbox-kind milestone --consumer lead --timeout 3600
hmux inbox push --as worker-a --channel coord --kind milestone --summary "测试全部通过" --request-id ev-1
```

### 3. 按需回环 SSH 反向隧道（NAT 后工作站）

```bash
# 预览自适应配置，随后向跳板机拉起纯回环反向隧道
hmux tunnel setup <bridge> --name win-laptop --remote-port 22345 --dry-run --format text
hmux tunnel up win-laptop --register-as win-laptop --remote-os windows --reconnect
hmux tunnel status win-laptop
hmux tunnel down win-laptop
```

### 4. Codex 多 Provider 隔离协同

```bash
# 前台保留官方订阅 Codex App，同时后台第三方 Provider 独立跑任务并自动回传
hmux create --provider my-provider --title "深度审查" --cwd /abs/repo --model gpt-6.2-sol --effort high
hmux send --thread <WORK_THREAD> --message "核验边界条件" --reply-to <OFFICIAL_LEAD_THREAD>
hmux models --provider my-provider --format text
hmux read --thread <WORK_THREAD> --last --format quiet
```

若指定 `--permission-mode`，Codex 命令会拒绝执行并退出 `2`。默认任务具有完全访问权限且不请求审批。单线程归档、恢复和可能产生费用的异步压缩见 [Codex 线程操作参考](docs/zh-CN/codex-threads.md)。

---

## 安装

**要使用图形界面，请按上方的 [GUI 版快速启动](#gui-版快速启动) 操作。** 下方列出的是上游 CLI 发布包。

### 方式一：GitHub Release 便携包（推荐，含全部 Skill，安装时拉取依赖）

从 [GitHub Releases](https://github.com/xukp20/harness-mux/releases) 下载 `harness-mux-v1.2.0-bundle.tar.gz`（或 `.zip`），解压后执行：

```bash
python scripts/install.py --target all --external-home ~/.gemini/config
```

### 方式二：仅安装 CLI Wheel

```bash
python -m pip install harness_mux-1.2.0-py3-none-any.whl
hmux doctor
```

### 显式一键升级（绝不做后台静默自更新）

```bash
hmux upgrade --check --format text          # 只读检查最新 GitHub Release（零副作用）
hmux upgrade --format text                  # 强制校验 SHA256SUMS.txt 后自动升级 tool-sources 与 wheel
hmux upgrade --from-file ./bundle.tar.gz    # 内网/离线主机从本地包升级
hmux --node mac-local upgrade --format text # 本机校验后经 SSH 推送升级远端已登记节点
```

> **从 0.x 升级请先安装 0.10.3。** 排空在途写入，按[迁移指南](docs/zh-CN/session-organization.md#升级与降级)更新旧命令和配置，再执行 `hmux upgrade --version 1.0.0 --accept-breaking`。直接用 pip 安装 wheel 会绕过护栏。

---

## 文档地图

| 专题文档 | 核心内容 |
| --- | --- |
| [GUI 版会议室](docs/zh-CN/usage.md#本地会议室) | 导入本地对话、角色分工、讨论模式、指定追问和 Markdown 导出 |
| [会话组织与外部归属](docs/zh-CN/session-organization.md) | 标签、来源、标题、正文前缀、Codex 分区与可撤销归档 |
| [多 Harness 驱动指南](docs/zh-CN/drivers.md) | Layer 1 `--harness codex\|claude\|pi\|agy\|dsh\|acp`、ACP 协议配置与红线、能力矩阵、`watch` 与 `wait`、`schemaFallback` |
| [Codex 第 1 层线程参考](docs/zh-CN/codex-threads.md) | Codex `doctor`、`server`、`create/fork/resume`、`send --mode`、`--reply-to`、`defaultProviderMode`、`--external` 署名 |
| [离线邮箱指南](docs/zh-CN/mail.md) | Layer 2 零打扰拉取式 `hmux mail`（`send/check/list/read/ack`）、`--scope`、`--broadcast`、`--notify-inbox`、64 KiB 护栏 |
| [实时门铃与统一 `wait`](docs/zh-CN/inbox-wait.md) | `hmux inbox`、单/多目标 `wait`、`--consumer` 租约、`--wake-on-marker`、`--doorbell`、标准退出码（`0`–`130`） |
| [消息总线与 4-Skill 总览](docs/zh-CN/messaging.md) | Layer 2 总览、Mail vs Inbox 对比、4 个正交 Skill 分工（`agent-mailbox`、`hmux-sessions`、`codex-provider-external`、`codex-provider-tasks`） |
| [多节点与三端异构指南](docs/zh-CN/multi-node.md) | 零守护进程 SSH JSON-RPC、四层实体模型（`node`/`provider`/`harness`/`session`）、可选共享 `busDir` |
| [按需反向 SSH 隧道指南](docs/zh-CN/tunnel.md) | `hmux tunnel setup / up / down / status / list`、回环核验、桥接临时注册、用户级 `tunnel autostart` |
| [运维、配置、清理与升级](docs/zh-CN/ops-and-config.md) | 持久化 `config`、1.0 迁移、`hmux gc`、显式 `hmux upgrade`、独立 `codex-delegation` |
| [CLI 使用索引](docs/zh-CN/usage.md) | 全局选项速查与各单主题参考卡片直达入口 |
| [架构与安全边界](docs/zh-CN/architecture.md) | 目录布局、Codex 多 Provider 隔离、门铃机制与安全红线 |
| [Windows 平台指南](docs/zh-CN/windows.md) | Codex Desktop `stdio://` 共存、Win32 ACL 私有目录、PowerShell / OpenSSH 排查 |
| [各 Harness 接入指南](docs/zh-CN/harnesses/README.md) | [Codex](docs/zh-CN/harnesses/codex.md)、[Claude Code](docs/zh-CN/harnesses/claude.md)、[Gemini/AGY](docs/zh-CN/harnesses/gemini.md)、[DSH](docs/zh-CN/harnesses/dsh.md)、[Pi](docs/zh-CN/harnesses/pi.md) 独立手册 |

更多参考：[CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md) · [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md)

---

## 参考项目与致谢

- **[Agent Client Protocol (ACP)](https://agentclientprotocol.com)** — 开放的 stdio JSON-RPC Agent 协议标准，现已由 `hmux --harness acp --agent <profile>` 原生支持。
- **[`openclaw/acpx`](https://github.com/openclaw/acpx)** — 无头 ACP CLI 客户端，其在静默输出（`--format quiet`）、标准输入管道拼接、只读会话流以及 ACP 生命周期边界处理方面的设计为 `v0.9.0` 提供了很好的启发。
- **[`xukp20/codex-delegation`](https://github.com/xukp20/codex-delegation)** — Codex 原生子代理分工提示词参考仓。

---

## 验证、兼容性与开源许可

- **运行测试**：`pytest -v`（传入 `HMUX_TEST_BINARY=/path/to/codex pytest -v` 可同时跑原生 Codex App Server 集成测试）。
- **环境要求**：Python `3.11+`，支持 Linux、macOS 与 Windows。
- **社区与反馈**：欢迎在 [GitHub Issues](https://github.com/xukp20/harness-mux/issues) 提建议或反馈问题；感谢 [LINUX DO](https://linux.do/) 社区的交流与支持。

<p align="center">
  基于 <a href="LICENSE">MIT License</a> 开源发布。
</p>
