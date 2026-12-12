"""Static publishing checks for the Wave 1 deadline guides."""

from html import unescape
from itertools import combinations
from pathlib import Path
import re
import unittest
from xml.etree import ElementTree

from scripts.seo_deadlines import DEADLINES


SITE = Path(__file__).resolve().parents[1] / "site"


class DeadlinePages(unittest.TestCase):
    def test_published_pages(self):
        sitemap = ElementTree.parse(SITE / "sitemap.xml")
        locations = [node.text for node in sitemap.findall(".//{*}loc")]
        self.assertEqual(len({g.path for g in DEADLINES}), 15)
        for guide in DEADLINES:
            with self.subTest(path=guide.path):
                folder = SITE / guide.path.strip("/")
                page = (folder / "index.html").read_text(encoding="utf-8")
                canonical = "https://vergedocs.com" + guide.path
                self.assertEqual(locations.count(canonical), 1)
                self.assertEqual(re.findall(r'rel="canonical" href="([^"]+)"', page), [canonical])
                self.assertIn(guide.path, (folder.parent / "index.html").read_text(encoding="utf-8"))
                self.assertNotIn("airgap", page.lower())
                self.assertNotIn("FAQPage", page)
                self.assertIn("<table", page)
                slot = {
                    "tax": "1099-standard-stripe",
                    "practice": "1099-firm-stripe",
                    "scan": "scan-relay-single-stripe",
                    "pub": "publisher-rescue-solo-stripe",
                }[guide.topic]
                self.assertIn(f'data-inline-waitlist data-slot="{slot}"', page)
                self.assertIn(f'data-checkout-slot="{slot}"', page)

    def test_article_specific_content(self):
        shingles = {}
        for guide in DEADLINES:
            page = (SITE / guide.path.strip("/") / "index.html").read_text(encoding="utf-8")
            article = page.split("<article ", 1)[1].split(">", 1)[1].split("</article>", 1)[0]
            words = re.findall(r"[a-z0-9]+", unescape(re.sub(r"<[^>]+>", " ", article)).lower())
            self.assertGreaterEqual(len(words), 500, guide.path)
            shingles[guide.path] = {tuple(words[i:i + 5]) for i in range(len(words) - 4)}
        for left, right in combinations(shingles, 2):
            a, b = shingles[left], shingles[right]
            self.assertLess(len(a & b) / len(a | b), 0.35, (left, right))
