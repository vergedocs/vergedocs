"""Pytest suite for VergeDocs Paid Search Ads & Clean-Room OpSec validation."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

MARKETING_DIR = Path(__file__).resolve().parent
if str(MARKETING_DIR) not in sys.path:
    sys.path.insert(0, str(MARKETING_DIR))

import validate_ads  # noqa: E402


def test_all_ads_csvs_meet_limits_urls_and_opsec():
    for csv_path in validate_ads.CSV_FILES:
        stats, errors = validate_ads.validate_csv(csv_path)
        assert errors == [], f"Validation errors in {csv_path.name}: {errors}"
        assert stats["ad_rows"] >= 5
        assert stats["headlines_max_len"] <= 30
        assert stats["descriptions_max_len"] <= 90
        assert stats["urls_checked"] >= 1
        assert stats["placeholders_found"] == 0
        assert stats["prohibited_hits"] == 0


def test_all_4_product_lines_covered_in_unified_csv():
    unified_csv = MARKETING_DIR / "google-bing-search-ads-all-4-products.csv"
    assert unified_csv.is_file()
    with unified_csv.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    urls = {(r.get("Final URL") or "").strip() for r in rows if (r.get("Final URL") or "").strip()}
    assert "https://vergedocs.com/airgap/" in urls
    assert "https://vergedocs.com/tools/scan-relay/" in urls
    assert "https://vergedocs.com/tools/publisher-rescue/" in urls
    assert "https://vergedocs.com/tools/1099-converter/" in urls


def test_marketing_opsec_sweep_clean():
    checked, errors = validate_ads.sweep_marketing_opsec()
    assert checked >= 11
    assert errors == []
