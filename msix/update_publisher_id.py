#!/usr/bin/env python3
"""Day-1 Partner Center helper: swap Publisher CN in all 3 AppxManifest.xml files and rebuild .msix packages.

Examples:
  python msix/update_publisher_id.py "CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890"
  python msix/update_publisher_id.py "CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890" --dry-run
  python msix/update_publisher_id.py --publisher "CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890" --version 1.0.1.0
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MSIX_ROOT = Path(__file__).resolve().parent
if str(MSIX_ROOT) not in sys.path:
    sys.path.insert(0, str(MSIX_ROOT))

import build_msix  # noqa: E402

PUBLISHER_RX = re.compile(r"^CN=[A-Za-z0-9._\-, =]+$")
VERSION_RX = re.compile(r"^\d+\.\d+\.\d+\.\d+$")
IDENTITY_PUBLISHER_ATTR_RX = re.compile(r'(<Identity\b[^>]*?\bPublisher=")([^"]+)(")', re.S)
IDENTITY_VERSION_ATTR_RX = re.compile(r'(<Identity\b[^>]*?\bVersion=")([^"]+)(")', re.S)
PUBLISHER_DISPLAY_RX = re.compile(
    r"(<PublisherDisplayName>)([^<]+)(</PublisherDisplayName>)"
)


def validate_publisher(publisher: str) -> str:
    value = publisher.strip()
    if not PUBLISHER_RX.match(value):
        raise ValueError(
            f"Invalid Publisher CN {publisher!r}. Expected format like "
            "'CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890'."
        )
    return value


def validate_version(version: str) -> str:
    value = version.strip()
    if not VERSION_RX.match(value):
        raise ValueError(
            f"Invalid MSIX Version {version!r}. Expected 4-part version like '1.0.0.0'."
        )
    return value


def update_manifest_text(
    xml_text: str,
    *,
    publisher: str | None = None,
    version: str | None = None,
    publisher_display_name: str | None = None,
) -> tuple[str, list[str]]:
    updated = xml_text
    changes: list[str] = []

    if publisher is not None:
        m = IDENTITY_PUBLISHER_ATTR_RX.search(updated)
        if not m:
            raise ValueError("Could not find <Identity Publisher=\"...\"> attribute in manifest")
        old = m.group(2)
        if old != publisher:
            updated = IDENTITY_PUBLISHER_ATTR_RX.sub(rf"\g<1>{publisher}\g<3>", updated, count=1)
            changes.append(f"Publisher: {old!r} -> {publisher!r}")
        else:
            changes.append(f"Publisher: unchanged ({old!r})")

    if version is not None:
        m = IDENTITY_VERSION_ATTR_RX.search(updated)
        if not m:
            raise ValueError("Could not find <Identity Version=\"...\"> attribute in manifest")
        old = m.group(2)
        if old != version:
            updated = IDENTITY_VERSION_ATTR_RX.sub(rf"\g<1>{version}\g<3>", updated, count=1)
            changes.append(f"Version: {old!r} -> {version!r}")
        else:
            changes.append(f"Version: unchanged ({old!r})")

    if publisher_display_name is not None:
        m = PUBLISHER_DISPLAY_RX.search(updated)
        if not m:
            raise ValueError("Could not find <PublisherDisplayName> element in manifest")
        old = m.group(2)
        if old != publisher_display_name:
            updated = PUBLISHER_DISPLAY_RX.sub(
                rf"\g<1>{publisher_display_name}\g<3>", updated, count=1
            )
            changes.append(f"PublisherDisplayName: {old!r} -> {publisher_display_name!r}")
        else:
            changes.append(f"PublisherDisplayName: unchanged ({old!r})")

    return updated, changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Update Partner Center Publisher CN across all 3 VergeDocs AppxManifest.xml files and rebuild .msix packages."
    )
    parser.add_argument(
        "publisher_pos",
        nargs="?",
        help="Partner Center Publisher CN (e.g. 'CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890').",
    )
    parser.add_argument(
        "--publisher",
        dest="publisher_opt",
        help="Partner Center Publisher CN (alternative to positional argument).",
    )
    parser.add_argument(
        "--version",
        help="Optional 4-part MSIX version override (e.g. '1.0.1.0').",
    )
    parser.add_argument(
        "--publisher-display-name",
        help="Optional <PublisherDisplayName> override (default: keep 'VergeDocs').",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview manifest changes without modifying files or rebuilding .msix packages.",
    )
    parser.add_argument(
        "--no-build",
        action="store_true",
        help="Update AppxManifest.xml files only without running makeappx.exe.",
    )
    parser.add_argument(
        "--makeappx",
        help="Optional explicit path to makeappx.exe.",
    )
    args = parser.parse_args(argv)

    raw_publisher = args.publisher_opt or args.publisher_pos
    if not raw_publisher:
        if args.dry_run:
            raw_publisher = "CN=00000000-0000-0000-0000-000000000000"
        else:
            parser.error("Provide a Partner Center Publisher CN (e.g. 'CN=XXXXXXXX-...').")

    publisher = validate_publisher(raw_publisher)
    version = validate_version(args.version) if args.version else None

    mode = "DRY-RUN" if args.dry_run else "APPLY"
    print(f"[{mode}] Updating {len(build_msix.APPS)} VergeDocs AppxManifest.xml files...")

    for app in build_msix.APPS:
        manifest_path = MSIX_ROOT / app.key / "AppxManifest.xml"
        original = manifest_path.read_text(encoding="utf-8")
        updated, changes = update_manifest_text(
            original,
            publisher=publisher,
            version=version,
            publisher_display_name=args.publisher_display_name,
        )
        print(f"  {app.key}/AppxManifest.xml:")
        for c in changes:
            print(f"    - {c}")
        if not args.dry_run and updated != original:
            manifest_path.write_text(updated, encoding="utf-8")

    if args.dry_run:
        print("[DRY-RUN] No files modified; skipping makeappx rebuild.")
        return 0

    if args.no_build:
        print("[OK] Manifests updated; skipping rebuild (--no-build).")
        return 0

    print("[BUILD] Rebuilding all 3 .msix packages via makeappx.exe...")
    build_msix.build_all(makeappx_path=args.makeappx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
