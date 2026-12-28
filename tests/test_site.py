"""Check the actual pages served by GitHub Pages, without a browser or network."""
import json
import runpy
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def find(self, tag_name, **attrs):
        return [a for tag, a in self.tags if tag == tag_name and attrs.items() <= a.items()]


def test_static_site_discovery(tmp_path):
    build = runpy.run_path(str(Path(__file__).resolve().parents[1] / "site/build.py"))
    build["main"](tmp_path)
    base = "https://victor-xiaoyu-ye.github.io/Cantori/"
    sitemap = ElementTree.parse(tmp_path / "sitemap.xml")
    locations = sitemap.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
    paths = ("", "guide/", "en/", "en/guide/")
    assert sorted(loc.text for loc in locations) == sorted(base + p for p in paths)
    assert (tmp_path / ".nojekyll").exists()

    for path in paths:
        content = (tmp_path / path / "index.html").read_text(encoding="utf-8")
        page = Page(content)
        url = base + path
        en = path.startswith("en/")
        suffix = path.removeprefix("en/")
        assert page.find("html", lang="en" if en else "zh-CN")
        trackers = [a for a in page.find("script") if a.get("src", "").endswith("visits.js")]
        assert len(trackers) == 1 and "defer" in trackers[0]
        assert urljoin(url, trackers[0]["src"]) == base + "visits.js"
        assert len(page.find("h1")) == 1
        assert "noindex" not in content.lower()
        assert page.find("meta", name="description")[0]["content"]
        assert [a["href"] for a in page.find("link", rel="canonical")] == [url]
        alternate = {a["hreflang"]: a["href"] for a in page.find("link", rel="alternate")}
        assert alternate == {"zh-CN": base + suffix, "en": base + "en/" + suffix,
                             "x-default": base + suffix}
        links = {urljoin(url, a["href"]).split("#")[0] for a in page.find("a")}
        assert alternate["zh-CN" if en else "en"] in links
        home = base + ("en/" if en else "")
        assert (home if suffix else home + "guide/") in links
        data = json.loads(content.split('<script type="application/ld+json">')[1].split("</script>")[0])
        assert data["url"] == url
        assert data["@type"] == ("TechArticle" if suffix else "SoftwareApplication")
        assert data["image"] == home + "room.png"
        for tag, attr in page.tags:
            src = attr.get("src") or (attr.get("href") if tag == "link" else None)
            if src and attr.get("rel") not in ("canonical", "alternate"):
                asset = urljoin(url, src)
                assert asset.startswith(base)
                assert (tmp_path / asset.removeprefix(base)).is_file()
