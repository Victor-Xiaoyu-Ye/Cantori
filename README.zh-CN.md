# Cantori · 和鸣

把不同编程助手的旧对话拉进同一场会议，让每位成员带着自己的上下文继续工作。

**[官网下载 Cantori · macOS 和 Windows](https://victor-xiaoyu-ye.github.io/Cantori/)** · [第一次代码评审](https://victor-xiaoyu-ye.github.io/Cantori/guide/) · [English](README.md)

试着做一次代码评审。从同一项目的 **Codex** 和 **Claude Code** 历史里各选一条对话，点击「导入并编排」，问问它们「这次改动最容易影响哪个功能？请给出一个回归测试，先别改文件。」

![在 Cantori 中查看 Codex 原对话，与七位成员一起评审编辑器设计](assets/diagrams/zh-CN/web-room.png)

> 预览和导入都在本机完成，不调用模型。发送消息可能产生费用或修改文件。Codex 拥有完整访问权限，执行前不会逐次请求批准。

<a name="下载桌面版"></a>
<details>
<summary><strong>安装或更新桌面版</strong></summary>

**Cantori 1.5.0** · [Mac Apple Silicon](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/Cantori-mac-arm64.dmg) · [Mac Intel](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/Cantori-mac-x64.dmg) · [Windows x64](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest/download/Cantori-win-x64-setup.exe)

- **macOS 13 或更高版本**　打开 DMG，把 Cantori 拖入「应用程序」或其他可写的本机文件夹，再从该目录打开。
- **Windows 10 22H2 或 11**　首次安装时可点「浏览」选择位置，确认目录后点「安装」。以后升级沿用原目录。从开始菜单打开 Cantori。需要 .NET Framework 4.8 和 [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)。Windows 版为交叉编译，尚未在 Windows 实机验证完整界面。

桌面版内置 Python。请在本机安装并登录要用的 Agent CLI。没有账号也可以先点「跳过，直接开始」，打开标有「示例」的会议体验界面。选中回复片段即可引用，或邀请另一位成员复核。发送前可以编辑草稿。按 **⌘F** 或 **Ctrl+F** 在会议内查找。

表格、代码、公式和支持的 Mermaid 图表都在本机渲染。悬停在表格上可复制到电子表格。复制整条回复或导出会议时保留 Markdown 原文。外部图片经确认后才会加载。

Mac 版未经 Apple 公证，Windows 安装包没有 Authenticode 发布者签名，系统可能提示确认。安装前请核对[发布页的校验值](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest)。

**Mac** · 从 1.4.3 或更早版本升级时，还需要手动替换一次。从「应用程序」打开新版，在 Cantori 菜单中勾选「自动检查更新」和「自动下载并在退出时安装」。后续更新下载并通过签名校验后，正常退出，再打开就是新版。也可以点「检查更新」立即安装并重启。

**Windows** · 从 1.4.4 或更早版本升级时，退出并手动运行一次新版安装程序。打开「检查更新 → 更新方式」，选择「自动下载并在退出时安装」。以后更新通过校验后，正常退出即可安装，也可以点「安装并重启」。

</details>

<details>
<summary><strong>哪些旧对话可以继续？</strong></summary>

在「接入历史」中按项目搜索，点开标题预览最近的消息。「导入所选」可以单独续聊，选中 **2–8 条**后点击「导入并编排」就能一起讨论。Cantori 保存的是会话引用，请保留原始记录、账号和项目目录。

| 来源 | 续聊条件 |
| --- | --- |
| Codex、Claude Code | 原会话和原项目目录仍可用。 |
| Antigravity | CLI 版使用 `agy`。App 版可以离线预览，续聊需要连接原项目的 [sidecar 服务](docs/zh-CN/harnesses/gemini.md)。 |
| DSH | 支持标准本地会话文件，自定义预设仅供预览。 |
| Pi | 保留原会话文件和项目。预览显示当前分支。 |
| OpenCode | 可直接继续原生数据库中的会话。旧版 JSON 归档需先在 OpenCode 中恢复。 |
| Gemini CLI | 需要原项目。若只保存了目录指纹，导入后点击「确认原项目」。 |

七款原生 CLI 都由 Cantori 按需调用，无需另开窗口或配置 ACP。[查看历史位置与排查方法](docs/zh-CN/usage.md)

</details>

<details>
<summary><strong>让成员交叉评审，导出会议结论</strong></summary>

每位成员保留自己的原会话。「并行讨论」让大家独立回答。「圆桌讨论」按顺序发言，后面的成员会收到本轮前面发言的节选。需要引用某段旧对话时，点击「分享节选」把它放进草稿。

用 `@` 单独追问一位成员。「总结会议」会把近期讨论节选发给你指定的成员，其中也包括定向问答。点击「导出 Markdown」保存讨论记录。

发送前请核对接收方和工作目录。会议记录以明文保存在本机。需要中断任务时请点「停止」，直接关闭窗口后，已接收的任务可能继续运行。

</details>

<details>
<summary><strong>在浏览器中使用，或安装命令行工具</strong></summary>

在可信项目目录打开终端，用 [uv](https://docs.astral.sh/uv/) 从主分支启动浏览器版。

```sh
uvx --python 3.12 --from "https://github.com/Victor-Xiaoyu-Ye/Cantori/archive/refs/heads/main.zip" cantori web
```

经常使用命令行时，可以在 Python 3.11 或更高版本的虚拟环境中安装，检查本机工具后启动工作区。

```sh
python -m pip install "https://github.com/Victor-Xiaoyu-Ye/Cantori/archive/refs/heads/main.zip"
cantori harness doctor --format text
cantori web
```

请勿分享本地访问链接。按 Ctrl+C 停止服务。已有脚本仍可使用 `hmux`。旧版命令行用户首次迁移请用上面的安装命令，此后运行 `cantori upgrade`。

</details>

[使用指南](docs/zh-CN/usage.md) · [反馈问题](https://github.com/Victor-Xiaoyu-Ye/Cantori/issues) · [参与贡献](CONTRIBUTING.zh-CN.md)

Cantori 允许非商业使用、修改和再分发。自 1.4.2 起，[许可第 4 条](LICENSE) 限制 Anthropic 及其代理使用受保护内容，包括抓取、训练和评测。个人仍可在非商业项目中接入 Claude Code。上游 MIT 许可和早期版本已授予的权利不变。

感谢 xukp20 及 [Harness Mux](https://github.com/xukp20/harness-mux) 的贡献者。
