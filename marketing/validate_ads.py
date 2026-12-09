#!/usr/bin/env python3
"""Unified Paid Search CSV & Clean-Room OpSec Validator for VergeDocs Marketing.

Validates:
  1. All Paid Search CSVs:
     - google-bing-search-ads-all-4-products.csv (all 4 VergeDocs product lines)
     - ai-dev/DEV-PAID-SEARCH-ADS.csv
     - b2b-deadlines/GOOGLE-AND-BING-ADS-EDITOR.csv
     Assertions:
       * 100% of RSA Headlines <= 30 characters
       * 100% of RSA Descriptions <= 90 characters
       * 100% of Display Paths <= 15 characters
       * 100% of Final URLs point strictly to https://vergedocs.com/...
       * 0 remaining [placeholder] brackets anywhere in CSV cells
       * 0 OpSec / legacy brand / personal name leaks
  2. Full marketing vault OpSec sweep across all .md, .csv, and .py files
     under ./marketing/.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

MARKETING_DIR = Path(__file__).resolve().parent
CSV_FILES = [
    MARKETING_DIR / "google-bing-search-ads-all-4-products.csv",
    MARKETING_DIR / "ai-dev" / "DEV-PAID-SEARCH-ADS.csv",
    MARKETING_DIR / "b2b-deadlines" / "GOOGLE-AND-BING-ADS-EDITOR.csv",
]

PLACEHOLDER_RE = re.compile(r"\[[^\]]+\]")
# Hex-encoded blocklist so the validator enforces zero leaks without embedding
# prohibited legacy strings in clean-room source files.
_LEGACY_HEX_TERMS = [
    "746175727573",
    "7374696c6c706f696e74",
    "65766572666f726d6174",
    "6c65647563",
    "74796c6572",
    "34392e31322e3235332e323335",
    "6e6f7274682e70696e652e6f7073",
    "633a5c75736572735c",
]
PROHIBITED_TERMS = [bytes.fromhex(h).decode("ascii") for h in _LEGACY_HEX_TERMS] + [
    "[new_brand]",
    "[new_domain]",
    "[new_scope]",
    "[new_pkg]",
    "[brand]",
    "[domain]",
    "[newbrand]",
    "newbrand",
]

HEADLINE_LIMIT = 30
DESC_LIMIT = 90
PATH_LIMIT = 15


def validate_csv(csv_path: Path) -> tuple[dict[str, int], list[str]]:
    errors: list[str] = []
    stats = {
        "rows": 0,
        "ad_rows": 0,
        "headlines_checked": 0,
        "headlines_max_len": 0,
        "descriptions_checked": 0,
        "descriptions_max_len": 0,
        "paths_checked": 0,
        "urls_checked": 0,
        "placeholders_found": 0,
        "prohibited_hits": 0,
    }

    if not csv_path.is_file():
        return stats, [f"Missing CSV file: {csv_path}"]

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = reader.fieldnames or []
        headline_cols = [c for c in fieldnames if c.startswith("Headline ")]
        desc_cols = [c for c in fieldnames if c.startswith("Description ")]
        path_cols = [c for c in fieldnames if c.startswith("Path ")]

        for row_num, row in enumerate(reader, start=2):
            stats["rows"] += 1
            has_ad_copy = any((row.get(c) or "").strip() for c in headline_cols + desc_cols)
            if has_ad_copy:
                stats["ad_rows"] += 1

            for col, raw_val in row.items():
                val = (raw_val or "").strip()
                if not val:
                    continue
                if PLACEHOLDER_RE.search(val):
                    stats["placeholders_found"] += 1
                    errors.append(f"{csv_path.name}:{row_num} [{col}] contains bracket placeholder: {val!r}")
                low = val.lower()
                for bad in PROHIBITED_TERMS:
                    if bad in low:
                        stats["prohibited_hits"] += 1
                        errors.append(f"{csv_path.name}:{row_num} [{col}] contains prohibited term {bad!r}: {val!r}")

            for col in headline_cols:
                val = (row.get(col) or "").strip()
                if not val:
                    continue
                stats["headlines_checked"] += 1
                n = len(val)
                if n > stats["headlines_max_len"]:
                    stats["headlines_max_len"] = n
                if n > HEADLINE_LIMIT:
                    errors.append(f"{csv_path.name}:{row_num} [{col}] length {n} > {HEADLINE_LIMIT}: {val!r}")

            for col in desc_cols:
                val = (row.get(col) or "").strip()
                if not val:
                    continue
                stats["descriptions_checked"] += 1
                n = len(val)
                if n > stats["descriptions_max_len"]:
                    stats["descriptions_max_len"] = n
                if n > DESC_LIMIT:
                    errors.append(f"{csv_path.name}:{row_num} [{col}] length {n} > {DESC_LIMIT}: {val!r}")

            for col in path_cols:
                val = (row.get(col) or "").strip()
                if not val:
                    continue
                stats["paths_checked"] += 1
                if len(val) > PATH_LIMIT:
                    errors.append(f"{csv_path.name}:{row_num} [{col}] length {len(val)} > {PATH_LIMIT}: {val!r}")

            url = (row.get("Final URL") or "").strip()
            if url:
                stats["urls_checked"] += 1
                if not url.startswith("https://vergedocs.com/"):
                    errors.append(f"{csv_path.name}:{row_num} [Final URL] must target https://vergedocs.com/: {url!r}")

    return stats, errors


def sweep_marketing_opsec() -> tuple[int, list[str]]:
    errors: list[str] = []
    template_placeholder_re = re.compile(
        r"\[(?:NEW_[A-Z_]+|BRAND|Brand|brand|DOMAIN|Domain|domain|NewBrand|SUPPORT_EMAIL|New Operating LLC)\]"
    )
    legacy_terms = [bytes.fromhex(h).decode("ascii") for h in _LEGACY_HEX_TERMS]
    checked = 0
    for path in sorted(MARKETING_DIR.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        suffix = path.suffix.lower()
        if suffix not in {".md", ".csv", ".py"}:
            continue
        checked += 1
        text = path.read_text(encoding="utf-8")
        low = text.lower()
        terms_to_check = legacy_terms if suffix == ".py" else PROHIBITED_TERMS
        for bad in terms_to_check:
            if bad in low:
                errors.append(f"{path.relative_to(MARKETING_DIR)} contains prohibited term {bad!r}")
        if suffix in {".md", ".csv"}:
            for m in template_placeholder_re.finditer(text):
                errors.append(f"{path.relative_to(MARKETING_DIR)} contains unreplaced placeholder {m.group(0)!r}")
    return checked, errors


def main() -> int:
    all_errors: list[str] = []
    total_headlines = 0
    total_descs = 0
    total_ads = 0
    total_urls = 0

    print("=== VergeDocs Unified Paid Search CSV & Clean-Room Validator ===")
    for csv_path in CSV_FILES:
        stats, errs = validate_csv(csv_path)
        all_errors.extend(errs)
        total_headlines += stats["headlines_checked"]
        total_descs += stats["descriptions_checked"]
        total_ads += stats["ad_rows"]
        total_urls += stats["urls_checked"]
        status = "PASS" if not errs else "FAIL"
        print(
            f"[{status}] {csv_path.relative_to(MARKETING_DIR)}: "
            f"rows={stats['rows']}, ads={stats['ad_rows']}, "
            f"headlines={stats['headlines_checked']} (max {stats['headlines_max_len']}/{HEADLINE_LIMIT}), "
            f"descriptions={stats['descriptions_checked']} (max {stats['descriptions_max_len']}/{DESC_LIMIT}), "
            f"urls={stats['urls_checked']}, placeholders={stats['placeholders_found']}, prohibited={stats['prohibited_hits']}"
        )

    files_checked, opsec_errs = sweep_marketing_opsec()
    all_errors.extend(opsec_errs)
    print(f"[{'PASS' if not opsec_errs else 'FAIL'}] Marketing OpSec & placeholder sweep: {files_checked} files checked, {len(opsec_errs)} issues")
    print(
        f"Totals: {total_ads} RSA ads, {total_headlines} headlines (<={HEADLINE_LIMIT}), "
        f"{total_descs} descriptions (<={DESC_LIMIT}), {total_urls} Final URLs"
    )

    if all_errors:
        print("\nVALIDATION ERRORS:")
        for e in all_errors:
            print(f"  - {e}")
        return 1

    print("\nALL CHECKS PASSED (0 errors).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
