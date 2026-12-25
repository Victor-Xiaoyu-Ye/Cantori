# 参与贡献 · Cantori

[反馈问题](https://github.com/Victor-Xiaoyu-Ye/Cantori/issues) · [提交改动](https://github.com/Victor-Xiaoyu-Ye/Cantori/pulls) · [English](CONTRIBUTING.md)

先说说你想完成什么、期待什么结果、实际发生了什么，再附上最短的复现步骤。请注明操作系统、Cantori 版本和相关 Agent CLI 的版本。尽量使用示例项目和对话。分享日志或截图前，请移除令牌、本地访问链接、个人路径和私密消息。

## 在本机运行

使用 Python 3.11 或更高版本，激活虚拟环境后，在仓库根目录运行以下命令。

```sh
python -m pip install -e ".[test]"
python -m pytest -q tests/
cantori web
```

先打开「示例」会议检查界面，这一步不会调用模型。涉及发送消息或修改文件的改动，请使用测试数据或临时项目验证。构建原生安装包请查看[桌面版构建指南](https://github.com/Victor-Xiaoyu-Ye/Cantori/blob/main/desktop/README.md)。

## 提交前检查

- 说明用户能看到的变化和验证方法。界面改动请附截图，并检查简体中文和英文显示。
- 让第一次操作尽可能简单。用户走到需要高级选项的那一步时，再展示相应的控件。
- 改动历史功能时，确认预览不会调用模型，续聊会沿用原会话和项目目录。升级后应能继续使用已有会议和设置。
- 同步更新相关文档的中英文版本。修复问题时补充回归测试。

## 许可与致谢

Cantori 的源码可查看。自 1.4.1 起，Cantori 新增且有权许可的改动仅供非商业使用，可查看、修改和再分发，详见 [LICENSE](LICENSE)。上游代码与既有 MIT 版本保留原许可。

感谢 xukp20 及 [Harness Mux](https://github.com/xukp20/harness-mux) 的贡献者。
