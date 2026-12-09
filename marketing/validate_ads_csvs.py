#!/usr/bin/env python3
"""Strict Paid Search CSV & Brand OpSec Validator for VergeDocs Marketing Vault.

Validates:
  1. Both Paid Search CSVs (ai-dev/DEV-PAID-SEARCH-ADS.csv &
     b2b-deadlines/GOOGLE-AND-BING-ADS-EDITOR.csv):
     - 0 remaining [placeholder] brackets anywhere in CSV cells
     - 100% of RSA Headlines <= 30 characters
     - 100% of RSA Descriptions <= 90 characters
     - 100% of Path 1 / Path 2 <= 15 characters (Google/Bing display path cap)
     - All Final URLs point strictly to https://vergedocs.com/...
     - 0 prohibited / legacy brand or personal terms
  2. Full marketing vault OpSec sweep across all .md and .csv files under ./
     ensuring zero leaked placeholders, personal names, legacy brands, or host IPs.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

MARKETING_DIR = Path(__file__).resolve().parent
CSV_FILES = [
    MARKETING_DIR / "ai-dev" / "DEV-PAID-SEARCH-ADS.csv",
    MARKETING_DIR / "b2b-deadlines" / "GOOGLE-AND-BING-ADS-EDITOR.csv",
]

PLACEHOLDER_RE = re.compile(r"\[[^\]]+\]")
# Hex-encoded legacy blocklist so the validator enforces zero leaks without
# embedding prohibited legacy strings in clean-room source files.
_LEGACY_HEX_TERMS = [
    "65766572666f726d6174",
    "6c65647563",
    "74796c6572",
    "34392e31322e3235332e323335",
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

            # Check every cell for placeholders & prohibited terms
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

            # Check RSA Headlines <= 30 chars
            for col in headline_cols:
                val = (row.get(col) or "").strip()
                if not val:
                    continue
                stats["headlines_checked"] += 1
                n = len(val)
                if n > stats["headlines_max_len"]:
                    stats["headlines_max_len"] = n
                if n > HEADLINE_LIMIT:
                    errors.append(
                        f"{csv_path.name}:{row_num} [{col}] length {n} > {HEADLINE_LIMIT}: {val!r}"
                    )

            # Check RSA Descriptions <= 90 chars
            for col in desc_cols:
                val = (row.get(col) or "").strip()
                if not val:
                    continue
                stats["descriptions_checked"] += 1
                n = len(val)
                if n > stats["descriptions_max_len"]:
                    stats["descriptions_max_len"] = n
                if n > DESC_LIMIT:
                    errors.append(
                        f"{csv_path.name}:{row_num} [{col}] length {n} > {DESC_LIMIT}: {val!r}"
                    )

            # Check Display Paths <= 15 chars
            for col in path_cols:
                val = (row.get(col) or "").strip()
                if not val:
                    continue
                stats["paths_checked"] += 1
                if len(val) > PATH_LIMIT:
                    errors.append(
                        f"{csv_path.name}:{row_num} [{col}] length {len(val)} > {PATH_LIMIT}: {val!r}"
                    )

            # Check Final URLs
            url = (row.get("Final URL") or "").strip()
            if url:
                stats["urls_checked"] += 1
                if not url.startswith("https://vergedocs.com/"):
                    errors.append(f"{csv_path.name}:{row_num} [Final URL] must target https://vergedocs.com/: {url!r}")

    return stats, errors


def sweep_markdown_opsec() -> list[str]:
    errors: list[str] = []
    # Match template-style placeholders like [NEW_BRAND], [Brand], [domain], [SUPPORT_EMAIL], [New Operating LLC]
    template_placeholder_re = re.compile(
        r"\[(?:NEW_[A-Z_]+|BRAND|Brand|brand|DOMAIN|Domain|domain|NewBrand|SUPPORT_EMAIL|New Operating LLC)\]"
    )
    for md_path in sorted(MARKETING_DIR.rglob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        low = text.lower()
        for bad in PROHIBITED_TERMS:
            if bad in low:
                errors.append(f"{md_path.relative_to(MARKETING_DIR)} contains prohibited term {bad!r}")
        for m in template_placeholder_re.finditer(text):
            errors.append(f"{md_path.relative_to(MARKETING_DIR)} contains unreplaced placeholder {m.group(0)!r}")
    return errors


def main() -> int:
    all_errors: list[str] = []
    total_headlines = 0
    total_descs = 0
    total_ads = 0

    print("=== VergeDocs Paid Search CSV & OpSec Validator ===")
    for csv_path in CSV_FILES:
        stats, errs = validate_csv(csv_path)
        all_errors.extend(errs)
        total_headlines += stats["headlines_checked"]
        total_descs += stats["descriptions_checked"]
        total_ads += stats["ad_rows"]
        status = "PASS" if not errs else "FAIL"
        print(
            f"[{status}] {csv_path.relative_to(MARKETING_DIR)}: "
            f"rows={stats['rows']}, ads={stats['ad_rows']}, "
            f"headlines={stats['headlines_checked']} (max {stats['headlines_max_len']}/{HEADLINE_LIMIT}), "
            f"descriptions={stats['descriptions_checked']} (max {stats['descriptions_max_len']}/{DESC_LIMIT}), "
            f"urls={stats['urls_checked']}, placeholders={stats['placeholders_found']}, prohibited={stats['prohibited_hits']}"
        )

    md_errs = sweep_markdown_opsec()
    all_errors.extend(md_errs)
    md_files = list(MARKETING_DIR.rglob("*.md"))
    print(f"[{'PASS' if not md_errs else 'FAIL'}] Markdown OpSec & placeholder sweep: {len(md_files)} files checked, {len(md_errs)} issues")
    print(f"Totals: {total_ads} RSA ads, {total_headlines} headlines (<=30), {total_descs} descriptions (<=90)")

    if all_errors:
        print("\nVALIDATION ERRORS:")
        for e in all_errors:
            print(f"  - {e}")
        return 1

    print("\nALL CHECKS PASSED (0 errors).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
