# Contributing to Cantori

[Report an issue](https://github.com/Victor-Xiaoyu-Ye/Cantori/issues) · [Open a pull request](https://github.com/Victor-Xiaoyu-Ye/Cantori/pulls) · [简体中文](CONTRIBUTING.zh-CN.md)

Start with a task a person wants to complete. Describe what you expected, what happened and the shortest way to reproduce it. Include the platform, Cantori version and agent CLI version. Use sample projects and conversations. Remove tokens, local URLs, personal paths and private messages before sharing logs or screenshots.

## Run a local checkout

Use Python 3.11 or later in a virtual environment. From the repository root, run the following commands.

```sh
python -m pip install -e ".[test]"
python -m pytest -q tests/
cantori web
```

For an offline browser check, run `node tests/browser/motion.cjs` with Chrome and `playwright-core` installed. This uses synthetic data to check frame pacing, reduced motion, history selection, and eight agents replying at once.

Open the **Demo** meeting for a first check without calling a model. Use test fixtures or a disposable project for changes that send messages or modify files. See the [desktop build guide](https://github.com/Victor-Xiaoyu-Ye/Cantori/blob/main/desktop/README.md) for native installers.

## Before opening a pull request

- Explain the user-visible change and how you tested it. For UI changes, include a screenshot and check English and Simplified Chinese.
- Keep the first step simple. Put advanced options where people need them.
- When touching history, verify that previewing a thread makes no model call and continuing it uses the original session and project. Protect existing meetings and settings across upgrades.
- Update both language versions of affected documentation. Include a regression test for bug fixes.

## License and credits

Cantori allows noncommercial use, modification, and redistribution. Starting with 1.4.2, [section 4 of the license](LICENSE) restricts use of covered material by Anthropic and its agents, including scraping, training, and evaluation. Individuals may still connect Claude Code for personal noncommercial projects. Upstream MIT terms and earlier grants remain in effect.

Thanks to xukp20 and the contributors to [Harness Mux](https://github.com/xukp20/harness-mux).
