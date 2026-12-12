"""Check the public static site as crawlers receive it, before any JavaScript runs."""

from collections import Counter, defaultdict
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

import pytest

from scripts.seo_data_copiers import COPIERS
from scripts.seo_deadlines import DEADLINES


ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
ORIGIN = "https://vergedocs.com"
PAGES = {
    "/" + file.relative_to(SITE).as_posix().removesuffix("index.html"): file
    for file in sorted(SITE.rglob("index.html"))
}
COPYRIGHT = "© 2026 VergeDocs"


class Page(HTMLParser):
    def __init__(self, file):
        super().__init__()
        self.file = file
        self.html = file.read_text(encoding="utf-8")
        self.canonicals = []
        self.meta = defaultdict(list)
        self.nodes = {}
        self.links = []
        self.ids = set()
        self.in_head = False
        self.script = None
        self.feed(self.html)
        self.close()
        assert self.script is None, file

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        for key, value in attrs:
            assert not key.startswith("on"), (self.file, key)
            assert not re.match(r"\s*javascript:", value or "", re.I), self.file
        if "id" in attr:
            self.ids.add(attr["id"])
        if tag == "head":
            self.in_head = True
        elif tag == "a" and "href" in attr:
            self.links.append(attr["href"])
        elif tag == "link" and attr.get("rel") == "canonical":
            assert self.in_head
            self.canonicals.append(attr["href"])
        elif tag == "meta":
            assert self.in_head, self.file
            self.meta[attr.get("property") or attr.get("name")].append(attr.get("content"))
        elif tag == "script":
            # The only inline data blocks allowed by the site are inert JSON-LD.
            self.script = attr
            if "src" in attr:
                src = attr["src"]
                assert src.startswith("/assets/") and (SITE / urlsplit(src).path[1:]).is_file(), src
            else:
                assert self.in_head and attr.get("type") == "application/ld+json", self.file

    def handle_data(self, data):
        if self.script is None:
            return
        if "src" in self.script:
            assert not data.strip(), self.file
        else:
            node = json.loads(data)
            assert node["@context"] == "https://schema.org"
            assert node["@type"] not in self.nodes, self.file
            self.nodes[node["@type"]] = node

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "script":
            self.script = None

    def one(self, name):
        values = self.meta[name]
        assert len(values) == 1 and values[0].strip(), (self.file, name, values)
        return values[0]


@pytest.fixture(scope="module")
def pages():
    return {path: Page(file) for path, file in PAGES.items()}


def test_discovery_files_cover_the_same_canonical_pages(pages):
    urls = [ORIGIN + path for path in PAGES]
    sitemap = ElementTree.parse(SITE / "sitemap.xml")
    assert Counter(node.text for node in sitemap.findall(".//{*}loc")) == Counter(urls)

    index = (SITE / "llms.txt").read_text(encoding="utf-8")
    assert index.startswith("# VergeDocs\n\n> ")
    assert index.count("©") == 1 and index.rstrip().endswith(COPYRIGHT)
    links = re.findall(r"^- \[[^\]]+\]\(([^)]+)\)", index, re.M)
    assert Counter(links) == Counter([*urls, ORIGIN + "/sitemap.xml"])
    for guide in DEADLINES:
        assert f"[{guide.title}]({ORIGIN}{guide.path}) — {guide.lead}" in index
    for copier in COPIERS:
        assert f"[{copier['model']}]({ORIGIN}/copiers/{copier['slug']}/) — {copier['topic']}" in index
    for path, page in pages.items():
        if "VideoObject" in page.nodes:
            line, = [line for line in index.splitlines() if f"({ORIGIN}{path})" in line]
            for offer in page.nodes["SoftwareApplication"]["offers"]:
                assert f"{offer['name']} ${offer['price']}" in line


def test_crawler_access_and_preview_noindex():
    headers = (SITE / "_headers").read_text(encoding="utf-8")
    for route in ("/api/*", "https://:project.pages.dev/*", "https://:version.:project.pages.dev/*"):
        assert "X-Robots-Tag: noindex" in headers.split("\n" + route + "\n", 1)[1].split("\n\n", 1)[0]
    assert "noindex" not in headers.split("\n/*\n", 1)[1].split("\n\n", 1)[0]

    rules = RobotFileParser()
    rules.parse((SITE / "robots.txt").read_text(encoding="utf-8").splitlines())
    assert rules.site_maps() == [ORIGIN + "/sitemap.xml"]
    for bot in ("Googlebot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Claude-SearchBot"):
        assert rules.can_fetch(bot, ORIGIN + "/llms.txt")
        assert not rules.can_fetch(bot, ORIGIN + "/api/waitlist")
    for bot in ("GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "CCBot"):
        assert not rules.can_fetch(bot, ORIGIN + "/")


@pytest.mark.parametrize("path", PAGES)
def test_published_metadata(path, pages):
    page = pages[path]
    canonical = ORIGIN + path
    assert page.canonicals == [canonical]
    assert "noindex" not in " ".join(page.meta["robots"]).lower()
    title, = re.findall(r"<title>(.*?)</title>", page.html)
    assert page.one("og:title") == page.one("twitter:title") == unescape(title)
    assert page.one("og:description") == page.one("twitter:description") == page.one("description")
    assert page.one("og:url") == canonical
    assert page.one("og:site_name") == "VergeDocs"
    assert page.one("twitter:card") == "summary_large_image"
    image = page.one("og:image")
    assert image == page.one("twitter:image") and image.startswith(ORIGIN + "/assets/")
    assert page.one("og:image:alt") == page.one("twitter:image:alt")
    png = (SITE / image.removeprefix(ORIGIN + "/")).read_bytes()
    assert png.startswith(b"\x89PNG")
    assert int(page.one("og:image:width")) == int.from_bytes(png[16:20], "big")
    assert int(page.one("og:image:height")) == int.from_bytes(png[20:24], "big")

    nodes = page.nodes
    primary, = [nodes[t] for t in ("WebPage", "CollectionPage", "TechArticle", "Article") if t in nodes]
    assert primary["url"] == canonical
    assert primary.get("headline", primary.get("name")) == unescape(title)
    assert primary["description"] == page.one("description")
    article = primary["@type"] in ("Article", "TechArticle")
    assert page.one("og:type") == ("article" if article else "website")
    if article:
        assert primary["mainEntityOfPage"]["@id"] == canonical
        assert primary["image"] == image
        assert primary["author"] == primary["publisher"]
    for node in nodes.values():
        if "publisher" in node:
            publisher = node["publisher"]
            assert publisher["@type"] == "Organization" and publisher["name"] == "VergeDocs"
            assert publisher["@id"] == pages["/"].nodes["Organization"]["@id"] == ORIGIN + "/#organization"
    if article or primary["@type"] == "CollectionPage":
        crumbs = nodes["BreadcrumbList"]["itemListElement"]
        assert [c["position"] for c in crumbs] == list(range(1, len(crumbs) + 1))
        assert crumbs[0]["item"] == ORIGIN + "/" and crumbs[-1]["item"] == canonical
        assert all(c["item"].removeprefix(ORIGIN) in pages for c in crumbs)
    if path.startswith("/tools/"):
        assert primary["mainEntity"]["@id"] == nodes["SoftwareApplication"]["@id"] == canonical + "#software"
    footer, = re.findall(r"<footer\b[^>]*>(.*?)</footer>", page.html, re.S)
    assert unescape(page.html).count("©") == 1 and f"<span>{COPYRIGHT}</span>" in footer
    assert not re.search(r'"@type":\s*"Person"|[a-z]:\\+Users\\|/(?:home|work)/', page.html, re.I)


def test_unique_titles_and_descriptions(pages):
    for name in ("og:title", "description"):
        assert len({page.one(name) for page in pages.values()}) == len(pages)


def test_faq_markup_matches_visible_questions_and_answers(pages):
    def visible(text):
        return " ".join(unescape(re.sub(r"<[^>]+>", "", text)).split())

    for path, page in pages.items():
        faqs = re.findall(r'<details class="vd-faq-item"[^>]*>\s*<summary>(.*?)</summary>(.*?)</details>',
                          page.html, re.S)
        questions = page.nodes.get("FAQPage", {}).get("mainEntity", [])
        assert [(q["name"], q["acceptedAnswer"]["text"]) for q in questions] == [
            (visible(q), visible(a)) for q, a in faqs
        ], path


def test_internal_links_and_anchors_resolve_without_redirects(pages):
    for path, page in pages.items():
        for href in page.links:
            target = urlsplit(urljoin(ORIGIN + path, href))
            if target.hostname not in ("vergedocs.com", "www.vergedocs.com"):
                continue
            assert target.scheme == "https" and target.netloc == "vergedocs.com"
            if target.path in pages:
                assert not target.fragment or target.fragment in pages[target.path].ids, (path, href)
            else:
                assert not target.path.endswith(".html") and (SITE / target.path[1:]).is_file(), (path, href)


@pytest.mark.parametrize("hub", ["/copiers/", "/errors/"])
def test_collection_list_covers_linked_children(pages, hub):
    items = pages[hub].nodes["ItemList"]["itemListElement"]
    children = {p for p in pages if p.startswith(hub) and p != hub}
    assert children <= set(pages[hub].links)
    assert [item["position"] for item in items] == list(range(1, len(children) + 1))
    assert {item["url"] for item in items} == {ORIGIN + path for path in children}


def test_deadline_and_copier_entities(pages):
    products = {"tax": "1099-converter", "practice": "1099-converter", "scan": "scan-relay", "pub": "publisher-rescue"}
    assert len(DEADLINES) == 15
    for guide in DEADLINES:
        page = pages[guide.path]
        article = page.nodes["TechArticle"]
        product = pages[f"/tools/{products[guide.topic]}/"].nodes["SoftwareApplication"]
        assert article["about"]["@id"] == product["@id"]
        assert article["citation"] == [url for _, url in guide.sources]
        assert set(article["citation"]) <= set(page.links)
        assert "FAQPage" not in page.nodes
        assert page.nodes["BreadcrumbList"]["itemListElement"][-1]["name"] == guide.title

    relay = pages["/tools/scan-relay/"].nodes["SoftwareApplication"]
    hub = pages["/copiers/"]
    assert hub.nodes["SoftwareApplication"] == relay
    paths = {f"/copiers/{c['slug']}/" for c in COPIERS}
    assert len(paths) == 30 and paths == {p for p in pages if p.startswith("/copiers/") and p != "/copiers/"}
    assert paths <= set(hub.links)
    for path in paths:
        page = pages[path]
        assert page.nodes["SoftwareApplication"] == relay
        assert page.nodes["TechArticle"]["about"]["@id"] == relay["@id"]
        assert set(page.nodes["TechArticle"]["citation"]) <= set(page.links)
        assert page.nodes["FAQPage"]["mainEntity"]
        brand = path.split("/")[2].split("-")[0]
        assert page.links.count(f"/tools/m365-smtp-fix-generator/?brand={brand}") == 2


def test_rebuild_reproduces_published_site(tmp_path):
    """A clean build must preserve tailored copier content, product links and interactive controls."""
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    for path, source in PAGES.items():
        if path.startswith(("/1099/", "/copiers/", "/formats/", "/guides/", "/compare/", "/solutions/")):
            continue
        if any(path == g.path for g in DEADLINES):
            continue
        target = tmp_path / source.relative_to(ROOT)
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, target)
    subprocess.run([sys.executable, "scripts/build_seo_pages.py"], cwd=tmp_path, check=True)
    rebuilt = tmp_path / "site"
    for file in [*PAGES.values(), SITE / "llms.txt", SITE / "sitemap.xml"]:
        assert (rebuilt / file.relative_to(SITE)).read_bytes() == file.read_bytes(), file
