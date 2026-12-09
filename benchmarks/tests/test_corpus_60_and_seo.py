"""Parametrized 60-fixture clean/adversarial corpus + 138-page site/GTM integrity tests."""

from __future__ import annotations

import csv
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from unittest import mock

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
AIRGAP_DIR = ROOT / "airgap-engine"
CORPUS_60_DIR = ROOT / "benchmarks" / "corpus_60"
SITE_DIR = ROOT / "site"
GTM_DIR = ROOT / "gtm"

if str(AIRGAP_DIR) not in sys.path:
    sys.path.insert(0, str(AIRGAP_DIR))

import extractors  # noqa: E402
import server  # noqa: E402

MANIFEST = json.loads((CORPUS_60_DIR / "manifest.json").read_text(encoding="utf-8"))
FIXTURES = MANIFEST["fixtures"]


def _forbidden_pattern() -> re.Pattern[str]:
    terms = [
        "taurus" + r"\s*" + "silver",
        "still" + "point",
        "ever" + "format",
        "le" + "duc",
        r"49\.12\." + r"253\.235",
        "north" + r"\.pine\.ops",
    ]
    return re.compile("|".join(terms), re.I)


@pytest.mark.parametrize(
    "entry",
    FIXTURES,
    ids=[f["file"] for f in FIXTURES],
)
def test_corpus_60_fixture(entry: dict) -> None:
    """Every clean fixture extracts cleanly and every adversarial fixture never crashes."""
    fpath = CORPUS_60_DIR / entry["file"]
    assert fpath.is_file(), f"Missing fixture file: {fpath}"
    raw = fpath.read_bytes()
    virtual_name = entry.get("virtual_filename") or entry["file"]
    category = entry["category"]
    mode = entry.get("mode", "extract")

    with mock.patch("extractors.shutil.which", return_value=None):
        if category == "clean":
            res = extractors.extract_document(raw, filename=virtual_name)
            assert res.get("markdown") and len(res["markdown"].strip()) > 0
            expected = entry.get("expected_substring")
            if expected:
                assert expected.lower() in res["markdown"].lower(), (
                    f"{entry['file']} missing {expected!r}"
                )
        else:
            if mode == "zip_batch":
                with pytest.raises(extractors.ExtractionError):
                    server.unpack_zip_batch_safely(raw)
            else:
                try:
                    res = extractors.extract_document(raw, filename=virtual_name)
                    assert isinstance(res, dict)
                except (extractors.ExtractionError, ValueError, RuntimeError):
                    pass


def test_sitemap_has_130_plus_unique_valid_routes() -> None:
    sm = ET.fromstring((SITE_DIR / "sitemap.xml").read_text(encoding="utf-8"))
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text.strip() for el in sm.findall(".//s:loc", ns)]
    assert len(locs) >= 130
    assert len(locs) == len(set(locs)), "Duplicate sitemap URLs found"

    for url in locs:
        assert url.startswith("https://vergedocs.com/")
        rel = url.removeprefix("https://vergedocs.com/")
        target = SITE_DIR / "index.html" if not rel else SITE_DIR / rel.rstrip("/") / "index.html"
        assert target.is_file(), f"Missing page for sitemap URL: {url} -> {target}"


def test_key_portals_and_seo_hubs_have_no_leaks_and_valid_jsonld() -> None:
    leak_pat = _forbidden_pattern()
    html_files = list(SITE_DIR.rglob("*.html"))
    assert len(html_files) >= 130
    for html_file in html_files:
        text = html_file.read_text(encoding="utf-8")
        assert not leak_pat.search(text), f"OpSec leak in {html_file}"
        assert "VergeDocs" in text

    for ld_page in [
        SITE_DIR / "formats" / "ms-project-mpp" / "index.html",
        SITE_DIR / "solutions" / "msp-copier-scan-relay" / "index.html",
        SITE_DIR / "copiers" / "ricoh-mp-series-legacy-smtp-535-5-7-139" / "index.html",
        SITE_DIR / "1099" / "1099-nec-fire-to-iris-mapping" / "index.html",
    ]:
        content = ld_page.read_text(encoding="utf-8")
        blocks = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            content,
            flags=re.S | re.I,
        )
        assert len(blocks) >= 1
        for block in blocks:
            json.loads(block)


def test_gtm_100_account_csv_integrity() -> None:
    csv_path = GTM_DIR / "target-intelligence-100.csv"
    assert csv_path.is_file()
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 100
    assert len({r["firm_name"] for r in rows}) == 100
    assert len({r["website"] for r in rows}) == 100
    for r in rows:
        assert r["website"].startswith(("https://", "http://"))
