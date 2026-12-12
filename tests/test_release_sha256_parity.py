"""CI Guard (QA-CRIT-04): Release SHA-256 Parity Between releases/SHA256SUMS.txt and Site HTML.

Asserts that the authoritative release manifest (`releases/SHA256SUMS.txt`) matches every
full and truncated SHA-256 digest published on:
  - site/tools/1099-converter/index.html
  - site/tools/publisher-rescue/index.html
  - site/tools/scan-relay/index.html
  - site/pricing/index.html

Also enforces ZERO occurrences of retired/stale v1.0.0 hash prefixes (`1dc608ab`,
`ac679b2f`, `dd626a05`, `cb965caf`) across all four pages.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "releases" / "SHA256SUMS.txt"

FULL_HASH_PAGE_ARTIFACTS: dict[str, str] = {
    "site/tools/1099-converter/index.html": "VergeDocs-1099Converter-1.0.0-win64.exe",
    "site/tools/publisher-rescue/index.html": "VergeDocs-PublisherRescue-1.0.0-win64.exe",
    "site/tools/scan-relay/index.html": "VergeDocs-ScanRelay-1.0.0-win64.exe",
    "site/pricing/index.html": "VergeDocs-Suite-1.0.0-win64.exe",
}

PRICING_PAGE_REL = "site/pricing/index.html"

ALL_RELEASE_ARTIFACTS: tuple[str, ...] = (
    "VergeDocs-1099Converter-1.0.0-win64.exe",
    "VergeDocs-PublisherRescue-1.0.0-win64.exe",
    "VergeDocs-ScanRelay-1.0.0-win64.exe",
    "VergeDocs-Suite-1.0.0-win64.exe",
)

STALE_SHA256_PREFIXES: tuple[str, ...] = (
    "1dc608ab",
    "ac679b2f",
    "dd626a05",
    "cb965caf",
)

_MANIFEST_LINE_RE = re.compile(r"^([0-9a-f]{64})\s{2}(\S+)$")


def parse_sha256sums(manifest_path: Path = MANIFEST_PATH) -> dict[str, str]:
    """Parse `releases/SHA256SUMS.txt` into `{filename: sha256_hex}`."""
    assert manifest_path.is_file(), f"Missing release manifest: {manifest_path}"
    parsed: dict[str, str] = {}
    for lineno, raw_line in enumerate(
        manifest_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line:
            continue
        match = _MANIFEST_LINE_RE.match(line)
        assert match is not None, (
            f"Malformed SHA256SUMS.txt line {lineno}: {raw_line!r} "
            "(expected '<64-lowercase-hex>  <filename>')"
        )
        digest, filename = match.group(1), match.group(2)
        parsed[filename] = digest
    return parsed


def build_truncated_digest_regex(digest: str) -> re.Pattern[str]:
    """Match `<first8>&hellip;<last4>` (also accepting `&#8230;`, `…`, or `...`)."""
    prefix = re.escape(digest[:8])
    suffix = re.escape(digest[-4:])
    return re.compile(rf"{prefix}(?:&hellip;|&#8230;|\u2026|\.\.\.){suffix}", re.IGNORECASE)


def check_site_sha256_parity(
    manifest: dict[str, str], page_contents: dict[str, str]
) -> list[str]:
    """Return a list of SHA-256 parity or stale-hash violations across target pages."""
    violations: list[str] = []

    # 1. Full 64-hex SHA-256 digest on each product page + pricing page (Suite)
    for rel_path, artifact in FULL_HASH_PAGE_ARTIFACTS.items():
        expected_digest = manifest.get(artifact)
        if not expected_digest:
            violations.append(f"Manifest missing required artifact {artifact!r}.")
            continue
        html = page_contents.get(rel_path, "")
        if not re.search(rf"(?<![0-9a-f]){re.escape(expected_digest)}(?![0-9a-f])", html, re.IGNORECASE):
            violations.append(
                f"{rel_path} is missing full SHA-256 {expected_digest} for {artifact}."
            )

    # 2. Truncated SHA-256 digests (`<first8>&hellip;<last4>`) for all 4 binaries on pricing page
    pricing_html = page_contents.get(PRICING_PAGE_REL, "")
    for artifact in ALL_RELEASE_ARTIFACTS:
        expected_digest = manifest.get(artifact)
        if not expected_digest:
            continue
        trunc_re = build_truncated_digest_regex(expected_digest)
        if not trunc_re.search(pricing_html):
            violations.append(
                f"{PRICING_PAGE_REL} is missing truncated SHA-256 "
                f"{expected_digest[:8]}...{expected_digest[-4:]} for {artifact}."
            )

    # 3. Zero stale hash prefixes on any target page
    for rel_path, html in page_contents.items():
        lowered = html.lower()
        for stale in STALE_SHA256_PREFIXES:
            if stale in lowered:
                violations.append(f"{rel_path} still contains stale SHA-256 prefix {stale!r}.")

    return violations


def test_release_sha256sums_manifest_is_well_formed() -> None:
    manifest = parse_sha256sums(MANIFEST_PATH)
    for artifact in ALL_RELEASE_ARTIFACTS:
        assert artifact in manifest, f"Missing {artifact} in {MANIFEST_PATH}"
        digest = manifest[artifact]
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
        for stale in STALE_SHA256_PREFIXES:
            assert not digest.startswith(stale), (
                f"Manifest {artifact} has stale prefix {stale}: {digest}"
            )


def test_parity_guard_passes_for_synchronized_html_pages() -> None:
    manifest = parse_sha256sums(MANIFEST_PATH)
    synced_pages = {
        "site/tools/1099-converter/index.html": (
            f"SHA-256: <code>{manifest['VergeDocs-1099Converter-1.0.0-win64.exe']}</code>"
        ),
        "site/tools/publisher-rescue/index.html": (
            f"SHA-256: <code>{manifest['VergeDocs-PublisherRescue-1.0.0-win64.exe']}</code>"
        ),
        "site/tools/scan-relay/index.html": (
            f"SHA-256: <code>{manifest['VergeDocs-ScanRelay-1.0.0-win64.exe']}</code>"
        ),
        "site/pricing/index.html": "\n".join(
            [
                f"SHA-256: <code>{manifest['VergeDocs-Suite-1.0.0-win64.exe']}</code>",
                *(
                    f'<span class="vd-pill-mono">{manifest[art][:8]}&hellip;{manifest[art][-4:]}</span>'
                    for art in ALL_RELEASE_ARTIFACTS
                ),
            ]
        ),
    }
    assert check_site_sha256_parity(manifest, synced_pages) == []

    # Mutating a single stale hash or dropping a truncated digest must be flagged
    broken_pages = dict(synced_pages)
    broken_pages["site/tools/1099-converter/index.html"] = "SHA-256: <code>1dc608ab0000</code>"
    violations = check_site_sha256_parity(manifest, broken_pages)
    assert any("missing full SHA-256" in v for v in violations)
    assert any("stale SHA-256 prefix '1dc608ab'" in v for v in violations)


def test_site_pages_publish_matching_full_and_truncated_release_sha256_digests() -> None:
    manifest = parse_sha256sums(MANIFEST_PATH)
    page_contents: dict[str, str] = {}
    for rel_path in FULL_HASH_PAGE_ARTIFACTS:
        full_path = REPO_ROOT / rel_path
        assert full_path.is_file(), f"Missing target HTML page: {full_path}"
        page_contents[rel_path] = full_path.read_text(encoding="utf-8")

    violations = check_site_sha256_parity(manifest, page_contents)
    assert not violations, "Release SHA-256 parity check failed:\n  - " + "\n  - ".join(violations)
