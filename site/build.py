"""Build the localized site. Run python3 site/build.py and publish dist/site/."""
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


def render(name, **values):
    return Template((HERE / name).read_text(encoding="utf-8")).substitute(values)


def build_locale(zh, out):
    def tr(cn, en):
        return cn if zh else en

    lang = tr("zh-CN", "en")
    prefix = tr("", "en/")
    home_url = SITE + prefix
    guide = tr("使用指南", "Guide")
    license_note = tr(
        "禁止商用。第 4 条限制 Anthropic 及其代理使用，个人非商业项目仍可接入 Claude Code。",
        "Noncommercial use only. Section 4 restricts Anthropic and its agents. Personal noncommercial use of Claude Code is allowed.")
    roomalt = tr("在同一场会议中邀请七位编程助手评审项目", "Seven coding agents reviewing one project in Cantori")
    urls = []

    def write(path, title, description, content, schema):
        dest = out / prefix / path
        dest.mkdir(parents=True, exist_ok=True)
        base = "../" * (prefix + path).count("/") or "./"
        url = home_url + path
        schema.update({"@context": "https://schema.org", "url": url, "inLanguage": lang,
                       "description": description, "image": home_url + "room.png"})
        html = render(
            "page.html", lang=lang, base=base, repo=REPO, url=url, home_url=home_url,
            cn_url=SITE + path, en_url=SITE + "en/" + path,
            schema=json.dumps(schema, ensure_ascii=False), title=escape(title),
            description=escape(description), content=content.rstrip(), roomalt=roomalt,
            script="" if path else f'  <script defer src="{base}main.js"></script>',
            home="../" if path else "./", nav=tr("导航", "Navigation"),
            nav_href="../#download" if path else "guide/",
            nav_text=tr("下载", "Download") if path else guide,
            other=base + tr("en/", "") + path, otherlang=tr("en", "zh-CN"), switch=tr("EN", "中文"),
            notes=tr("发布记录", "Release notes"), source=tr("源代码", "Source"),
            license_note=escape(license_note), license_label=tr("许可协议", "License"),
            footer=tr("页脚", "Footer"),
        )
        (dest / "index.html").write_text(html, encoding="utf-8")
        urls.append(url)

    home = render(
        "home.html", base=tr("./", "../"), repo=REPO, agents=AGENTS, guide=guide,
        product=tr("Cantori 和鸣 · 多 Agent 协作", "Cantori · AI coding workspace"),
        first=tr("让 AI 编程助手", "Your agents,"),
        second=tr("坐到一张桌前。", "one meeting."),
        pitch=tr("让 Codex 和 Claude Code 带着各自的历史对话，继续讨论方案、评审代码。",
                 "Bring Codex and Claude Code into the same discussion. Each agent picks up its own chat to review your plans and code."),
        download=tr("下载 Cantori", "Download Cantori"), latest=tr("最新版本", "Latest release"),
        license=tr("非商业许可 1.1", "Noncommercial license 1.1"), license_note=escape(license_note),
        warning=tr("Mac 版未经 Apple 公证，Windows 版未签名。", "Mac builds are not notarized. Windows builds are unsigned."),
        hash=tr("核对 SHA-256", "Verify SHA-256"),
        preview=tr("应用预览", "App preview"),
        room=tr("一起讨论", "Meet"), history=tr("接入历史", "Connect"), roomalt=roomalt,
        historyalt=tr("首次打开时选择要接入的本地对话来源", "Select local conversation sources on first launch"),
        hint=tr("先安装并登录想用的 CLI。也可以打开示例会议，先试试看。", "Sign in to your CLIs first, or explore the demo meeting without an account."),
    )
    write(
        "", tr("Cantori 和鸣下载 | Codex、Claude Code 多 Agent 协作桌面应用",
               "Cantori | Multi-agent code reviews with Codex and Claude Code"),
        tr("下载适用于 macOS 和 Windows 的 Cantori 和鸣。接入 Codex、Claude Code、OpenCode 和 Gemini CLI 等工具的本地对话，让多个 AI 编程助手并行评审或轮流讨论。",
           "Download Cantori for macOS and Windows. Resume local Codex, Claude Code, OpenCode and Gemini CLI conversations together. Compare independent reviews or run a roundtable."),
        home, {
            "@type": "SoftwareApplication", "name": "Cantori", "alternateName": "和鸣",
            "operatingSystem": ["macOS", "Windows"], "applicationCategory": "DeveloperApplication",
            "screenshot": home_url + "room.png", "license": REPO + "/blob/main/LICENSE",
            "downloadUrl": REPO + "/releases/latest",
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD",
                       "description": license_note},
        },
    )
    for key in ("room", "history"):
        shutil.copyfile(ROOT / "assets/diagrams" / lang / f"web-{key}.png", out / prefix / (key + ".png"))

    title = tr("用 Codex 和 Claude Code 一起评审代码 | Cantori 和鸣使用指南",
               "Review code with Codex and Claude Code | Cantori guide")
    write(
        "guide/", title,
        tr("从两条旧对话开始，使用 Cantori 导入本地历史，让 AI 编程助手独立评审、交叉讨论并导出 Markdown 会议记录。了解七种来源和续聊条件。",
           "Start a Cantori meeting from two local conversations. Compare reviews, ask agents to check each other’s work and export the discussion to Markdown."),
        render(f"guide.{lang}.html", repo=REPO),
        {"@type": "TechArticle", "headline": title, "about": {"@type": "SoftwareApplication",
         "name": "Cantori", "url": home_url}},
    )
    return urls


def main(out=OUT):
    urls = build_locale(True, out) + build_locale(False, out)
    for asset in ("constellation.svg", "mark.svg", "style.css", "main.js", "visits.js"):
        shutil.copyfile(HERE / asset, out / asset)
    shutil.copyfile(ROOT / "LICENSE", out / "LICENSE.txt")
    (out / ".nojekyll").touch()
    entries = "\n".join(f"  <url><loc>{url}</loc></url>" for url in urls)
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + entries + "\n</urlset>\n", encoding="utf-8")


if __name__ == "__main__":
    main()
