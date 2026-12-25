# 运维、配置、状态清理与升级指南

[English](../ops-and-config.md) | **简体中文**

> 运维与安装指南 —— Agent 仅在配置、诊断（`doctor`）、清理或升级排障时按需阅读。

## 持久化配置与目录解析

```bash
cantori config show --format text
cantori config set --state-dir /path/to/state
cantori config set --bus-dir ~/.local/share/agent-bus
cantori config set --socket-dir /tmp/hmux-sock
cantori config set --doorbell-mode poll
cantori config set --default-provider-mode app-only
cantori config set --driver-binary claude=/abs/path/to/claude
cantori config set --driver-permission-mode claude=accept-edits
cantori config set --driver-log-retention-days claude=14
cantori config unset --bus-dir
cantori config unset --driver claude
```

- **配置文件**：`~/.config/hmux/config.json`（POSIX 遵循 `XDG_CONFIG_HOME`，Windows 为 `%APPDATA%\hmux\config.json`），可用 `--config-file` 或 `HMUX_CONFIG_FILE` 覆盖。
- 若仅有旧配置，按提示复制到主路径。把旧 `CPR_*` 改为 `HMUX_*`。受检查的旧变量单独存在时退出 `2`，两者共存时告警并使用新变量。
- 在执行节点用 `cantori config set organization.enabled true` 启用自动整理。分区、标题与可选外部正文前缀见[四个点号键](session-organization.md#执行节点配置)。
- **状态目录**按以下顺序确定。`--state-dir` 优先，其次是 `HMUX_STATE_DIR`、显式指定的 `--home` 对应的 `<home>/provider-runtime`、配置项 `stateDir`，最后才检查默认目录。
  - 新安装在 macOS 和 Linux 上使用 `$XDG_STATE_HOME/cantori`，未设置该变量时使用 `~/.local/share/cantori`。Windows 使用 `%LOCALAPPDATA%\cantori`。
  - 升级时还会检查同级的 `harness-mux` 目录和 `$CODEX_HOME/provider-runtime`。如果只有一个目录已有数据，Cantori 会继续使用它。多个目录同时有数据时，Cantori 会列出冲突路径。核对后，用 `cantori --state-dir /完整路径 web` 临时指定，或用 `cantori config set --state-dir /完整路径` 保存选择。
- **总线目录（`busDir`）**：`--bus-dir` -> `HMUX_BUS_DIR` -> 配置 `busDir`（未传 `--home`/`--state-dir` 时）-> 生效的 `stateDir`。单独配置 `busDir` 可让沙盒 Agent 只放行单个目录即可完成第 2 层通信。

## Skill 调用路径说明（tool-sources 与 wheel）

新安装使用 `tool-sources/cantori`。从旧版升级时，已有的 `tool-sources/harness-mux` 会原位更新。配置文件位置、`HMUX_*` 环境变量和 `hmux-sessions` 技能名保持不变。

- **tool-sources 安装**（`scripts/install.py`）：每个宿主将 `<home>/skills/<name>` 链接到 `<home>/tool-sources/cantori/skills/<name>`；解析 Skill 真实目录（跟随符号链接/Windows Junction）后向上两级即为 `RUNTIME_ROOT/scripts/run.py` 与 `docs/`。
- **wheel 安装**（`python -m pip install ./cantori-1.4.2-py3-none-any.whl`）：文档与 Skill 清单位于 `<prefix>/share/cantori/`（不含 `src/` 与 `runtime-deps/`），请直接调用该环境 `PATH` 上的 `cantori`。

<a id="状态清理hmux-gc"></a>
## 状态清理（`cantori gc`）

```bash
# 预览可清理文件与空间（只读不落盘）
cantori gc --dry-run --format text

# 仅清理总线目录过期回执与提交令牌（适合仅放行 busDir 的沙盒）
cantori gc --bus-only

# 清理超过 14 天的已完成回执、已结束监听日志与轮转驱动日志
cantori gc --max-age-days 14 --format text

# 顺带裁剪超过 7 天的旧 inbox 事件（严格保留高水位 lastSeq）
cantori gc --max-age-days 14 --trim-inbox-days 7 --format text
```

- 完整 `gc` 始终保留邮件、游标、未终态/`delivery_unknown` 回执、活跃锁、含延迟回执的会话及活跃监听。
- 若单独分离了 `busDir` 且需在 `0.6` 前后版本间回滚，请先暂停 inbox 写入待在途推送落盘后再切换版本。

<a id="显式升级hmux-upgrade"></a>
## 显式升级（`cantori upgrade`）

**从 0.x 请先安装 0.10.3 并[核对迁移清单](session-organization.md#升级与降级)。** 升降级前排空写入，逐节点用 `--check` 检查。跨主版本安装须加 `--accept-breaking`，离线升级也一样。双安装环境将配套 wheel 和 `SHA256SUMS.txt` 放在 bundle 旁，离线时请准备本地依赖。

以下命令升级 CLI。桌面版可从[发布页](https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/latest)下载新版本。离线升级 CLI 可选 `cantori-v1.4.2-bundle.tar.gz` 或 `cantori-v1.4.2-bundle.zip`。

```bash
# 只读对比最新 GitHub Release 与本地版本
cantori upgrade --check --format text

# 预览升级计划（不修改任何文件）
cantori upgrade --dry-run --format text

# 下载、强制校验 SHA256SUMS.txt 后升级 tool-sources 与 wheel
cantori upgrade --format text
cantori upgrade --version 1.4.2 --accept-breaking --format text

# 内网 / 离线主机从本地包升级
cantori upgrade --from-file ./cantori-v1.4.2-bundle.tar.gz --format text

# 从本机校验后经 SSH 推送升级远端已登记节点
cantori --node mac-local upgrade --check --format text
cantori --node win-y9000p upgrade --version 1.4.2 --accept-breaking --format text
```

- 升级保留 `scripts/install.py` 生成的 `.before-*` 回滚副本，且绝不重启正在运行的 `app-server` 或反向隧道。
- **自定义 `--external-home` 目录**：`cantori upgrade --target auto` 自动扫描 5 个标准宿主目录（`codex`/`claude`/`gemini`/`pi`/`dsh`）；若此前通过 `--external-home <dir>` 安装到了自定义目录，请使用新包重新运行一次 `python scripts/install.py --target external --external-home <dir>` 以补齐新增的 `hmux-sessions` 软链。
- **仅升级 wheel**：只更新 `share/cantori/skills/` 清单而不自动新建宿主软链。外部宿主（`claude`、`gemini`、`pi`、`dsh`）可运行 `cantori harness setup <host> --apply`（或升级该宿主的 tool-sources 副本）补齐新软链；**Codex** 强制要求独立的 `tool-sources/cantori` 源码树（纯 wheel 环境下 `cantori harness setup codex` 预览退出 `0` 并将缺失源码树标为冲突，执行 `--apply` 会退出 `2`），请通过 `scripts/install.py --target codex` 或 `cantori upgrade --mode tool-sources --target codex` 安装或升级。

## 原生 Codex 子代理分工

Codex 原生子代理分工提示词（`$CODEX_HOME/codex-delegation/division.md`）位于独立配套仓：[xukp20/codex-delegation](https://github.com/xukp20/codex-delegation)。
