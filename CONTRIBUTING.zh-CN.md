# 参与贡献（Cantori）

Cantori 的反馈和代码请提交到[本仓库](https://github.com/Victor-Xiaoyu-Ye/harness-mux)。底层引擎问题可在 [Harness Mux 上游](https://github.com/xukp20/harness-mux) 跟踪。贡献代码或文档时请遵守以下原则。

1. **零常驻转发守护进程**：保持单机零守护进程，外部智能体的唤醒由接收方启动的等待进程负责。
2. 保持单机默认流程可用。保留既有业务目录和跨版本安装锁路径，以隔离安装验证升级护栏。
3. **三端跨平台兼容**：保持 Linux / macOS / Windows（Python 3.11+）一致可用，避免写死 POSIX 专属路径或依赖本地代码页。
4. **安全优先**：不绕过 SSH 主机密钥校验，不向远端 shell 拼接用户正文，不在代码或文档中暴露私有凭据。

## 本地开发与测试

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
hmux --help
python -m pytest -q tests/
```

运行 `HMUX_TEST_BINARY=/path/to/codex python -m pytest -q tests/` 可一并验证隔离的原生 Codex 和字节代理。

- 从仓库外验证干净 wheel 安装只提供 `cantori` 和 `hmux` 两个入口，并确认原有 `hmux` 命令仍可用。
- 修改安装器或文档时，确认 `tests/test_install.py` 通过，并避免将私有路径和凭据写入受版本控制的文件。
- 保持 `skills/*/SKILL.md` 简明。详细配置、排障和协议说明放在 `docs/`，供智能体按需查阅。
