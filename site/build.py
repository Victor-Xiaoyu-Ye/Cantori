"""Build both static pages. Run python3 site/build.py and publish dist/site/."""
import json
import shutil
from html import escape
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "dist/site"
SITE = "https://victor-xiaoyu-ye.github.io/Cantori/"
REPO = "https://github.com/Victor-Xiaoyu-Ye/Cantori"
AGENTS = "Codex, Claude Code, OpenCode, Gemini CLI, Antigravity, DSH, Pi"


def page(zh):
    def tr(cn, en):
        return cn if zh else en

    lang = tr("zh-CN", "en")
    dest = OUT if zh else OUT / "en"
    dest.mkdir(parents=True, exist_ok=True)
    url = SITE + tr("", "en/")
    title = tr("Cantori 和鸣 · 多 Agent 协作桌面应用，下载 macOS 和 Windows 版",
               "Cantori · A desktop workspace for coding agents on macOS and Windows")
    description = tr(
        f"在 Cantori 和鸣接着聊，邀请多个编程助手一起讨论。接入 {AGENTS} 的本地历史，通过原生 CLI 继续工作。下载 Mac 和 Windows 版。",
        f"Bring local conversations from {AGENTS} into one meeting. Continue with your installed CLIs. Download Cantori for Mac and Windows.")
    license_note = tr(
        "禁止商用。第 4 条限制 Anthropic 及其代理使用，个人非商业项目仍可接入 Claude Code。",
        "Noncommercial use only. Section 4 restricts Anthropic and its agents. Personal noncommercial use of Claude Code is allowed.")
    schema = {
        "@context": "https://schema.org", "@type": "SoftwareApplication",
        "name": "Cantori", "alternateName": "和鸣", "url": url, "inLanguage": lang,
        "description": description, "operatingSystem": ["macOS", "Windows"],
        "applicationCategory": "DeveloperApplication", "screenshot": url + "room.png",
        "license": REPO + "/blob/main/LICENSE", "downloadUrl": REPO + "/releases/latest",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD",
                   "description": license_note},
    }
    html = Template((HERE / "page.html").read_text(encoding="utf-8")).substitute(
        lang=lang, base=tr("./", "../"), site=SITE, repo=REPO, url=url,
        schema=json.dumps(schema, ensure_ascii=False), title=escape(title),
        description=escape(description), agents=AGENTS,
        nav=tr("导航", "Navigation"), guide=tr("使用指南", "Guide"),
        docs=tr("README.zh-CN.md", "README.md"),
        other=tr("en/", "../"), otherlang=tr("en", "zh-CN"), switch=tr("EN", "中文"),
        first=tr("让编程助手", "Your agents,"),
        second=tr("坐到一张桌前。", "one meeting."),
        pitch=tr("选中 Codex、Claude Code 等工具的旧对话。每位助手都带着自己的上下文，接着聊。", "Pick up your old chats in Codex, Claude Code, and more. Each agent joins with its own context."),
        download=tr("下载 Cantori", "Download Cantori"), latest=tr("最新版本", "Latest release"),
        license=tr("非商业许可 1.1", "Noncommercial license 1.1"), license_note=escape(license_note),
        warning=tr("Mac 版未经 Apple 公证，Windows 版未签名。", "Mac builds are not notarized. Windows builds are unsigned."),
        hash=tr("核对 SHA-256", "Verify SHA-256"),
        preview=tr("应用预览", "App preview"),
        room=tr("一起讨论", "Meet"), history=tr("接入历史", "Connect"),
        roomalt=tr("在同一场会议中邀请七位编程助手评审项目", "Seven coding agents reviewing one project in Cantori"),
        historyalt=tr("首次打开时选择要接入的本地对话来源", "Select local conversation sources on first launch"),
        hint=tr("先安装并登录想用的 CLI。也可以打开示例会议，先试试看。", "Sign in to your CLIs first, or explore the demo meeting without an account."),
        notes=tr("发布记录", "Release notes"), source=tr("源代码", "Source"),
        license_label=tr("许可协议", "License"), footer=tr("页脚", "Footer"),
    )
    (dest / "index.html").write_text(html, encoding="utf-8")
    for key in ("room", "history"):
        shutil.copyfile(ROOT / "assets/diagrams" / lang / f"web-{key}.png", dest / (key + ".png"))


def main():
    page(True)
    page(False)
    for asset in ("constellation.svg", "mark.svg", "style.css", "main.js"):
        shutil.copyfile(HERE / asset, OUT / asset)
    shutil.copyfile(ROOT / "LICENSE", OUT / "LICENSE.txt")
    (OUT / ".nojekyll").touch()
    urls = "\n".join(f"  <url><loc>{SITE}{suffix}</loc></url>" for suffix in ("", "en/"))
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + urls + "\n</urlset>\n", encoding="utf-8")


if __name__ == "__main__":
    main()
