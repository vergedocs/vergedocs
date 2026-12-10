#!/usr/bin/env python3
"""Day-1 Partner Center helper: swap Publisher CN, Identity Name/Prefix, and Version in AppxManifest.xml files.

Examples:
  python msix/update_publisher_id.py "CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890"
  python msix/update_publisher_id.py "CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890" --identity-prefix "12345MyOrg" --dry-run
  python msix/update_publisher_id.py --publisher "CN=A1B2C3D4-E5F6-7890-ABCD-EF1234567890" --version 1.0.1.0
  python msix/update_publisher_id.py --app vergedocs-studio --identity-name "12345MyOrg.VergeDocsStudio" --no-build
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
IDENTITY_NAME_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{2,49}$")
IDENTITY_PREFIX_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{1,30}$")

IDENTITY_NAME_ATTR_RX = re.compile(r'(<Identity\b[^>]*?\bName=")([^"]+)(")', re.S)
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


def validate_identity_name(name: str) -> str:
    value = name.strip()
    if not IDENTITY_NAME_RX.match(value):
        raise ValueError(
            f"Invalid MSIX Identity Name {name!r}. Expected 3-50 chars matching [A-Za-z0-9.-]."
        )
    return value


def validate_identity_prefix(prefix: str) -> str:
    value = prefix.strip().rstrip(".")
    if not IDENTITY_PREFIX_RX.match(value):
        raise ValueError(
            f"Invalid MSIX Identity Prefix {prefix!r}. Expected alphanumeric/dot/dash prefix (e.g. '12345MyOrg')."
        )
    return value


def update_manifest_text(
    xml_text: str,
    *,
    publisher: str | None = None,
    version: str | None = None,
    publisher_display_name: str | None = None,
    identity_name: str | None = None,
    identity_prefix: str | None = None,
) -> tuple[str, list[str]]:
    updated = xml_text
    changes: list[str] = []

    if identity_name is not None or identity_prefix is not None:
        m = IDENTITY_NAME_ATTR_RX.search(updated)
        if not m:
            raise ValueError('Could not find <Identity Name="..."> attribute in manifest')
        old_name = m.group(2)
        if identity_name is not None:
            new_name = validate_identity_name(identity_name)
        else:
            prefix = validate_identity_prefix(identity_prefix or "")
            suffix = old_name.rsplit(".", 1)[-1]
            new_name = validate_identity_name(f"{prefix}.{suffix}")

        if old_name != new_name:
            updated = IDENTITY_NAME_ATTR_RX.sub(rf"\g<1>{new_name}\g<3>", updated, count=1)
            changes.append(f"Identity Name: {old_name!r} -> {new_name!r}")
        else:
            changes.append(f"Identity Name: unchanged ({old_name!r})")

    if publisher is not None:
        m = IDENTITY_PUBLISHER_ATTR_RX.search(updated)
        if not m:
            raise ValueError('Could not find <Identity Publisher="..."> attribute in manifest')
        old = m.group(2)
        if old != publisher:
            updated = IDENTITY_PUBLISHER_ATTR_RX.sub(rf"\g<1>{publisher}\g<3>", updated, count=1)
            changes.append(f"Publisher: {old!r} -> {publisher!r}")
        else:
            changes.append(f"Publisher: unchanged ({old!r})")

    if version is not None:
        m = IDENTITY_VERSION_ATTR_RX.search(updated)
        if not m:
            raise ValueError('Could not find <Identity Version="..."> attribute in manifest')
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


def _parse_identity_name_overrides(
    raw_items: list[str] | None,
    selected_apps: list[build_msix.AppSpec],
) -> dict[str, str]:
    overrides: dict[str, str] = {}
    if not raw_items:
        return overrides
    for raw in raw_items:
        if "=" in raw:
            key, val = raw.split("=", 1)
            overrides[key.strip()] = validate_identity_name(val)
        else:
            if len(selected_apps) != 1:
                raise ValueError(
                    "Plain --identity-name without '<app_key>=' requires selecting a single --app."
                )
            overrides[selected_apps[0].key] = validate_identity_name(raw)
    return overrides


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Update Partner Center Publisher CN / Identity Name across VergeDocs AppxManifest.xml files and rebuild .msix packages."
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
        "--identity-prefix",
        help="Partner Center Package/Identity Name prefix applied to all selected apps (e.g. '12345MyOrg').",
    )
    parser.add_argument(
        "--identity-name",
        action="append",
        help="Explicit <Identity Name> override (either 'vergedocs-studio=12345.VergeDocsStudio' or bare name with single --app).",
    )
    parser.add_argument(
        "--app",
        action="append",
        choices=[a.key for a in build_msix.APPS],
        help="Optional subset of app keys to update/build (default: all 3).",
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

    selected_apps = [a for a in build_msix.APPS if not args.app or a.key in args.app]
    raw_publisher = args.publisher_opt or args.publisher_pos
    has_identity_change = bool(args.identity_prefix or args.identity_name or args.version or args.publisher_display_name)
    if not raw_publisher and not has_identity_change:
        if args.dry_run:
            raw_publisher = "CN=00000000-0000-0000-0000-000000000000"
        else:
            parser.error("Provide a Partner Center Publisher CN or --identity-prefix / --identity-name.")

    publisher = validate_publisher(raw_publisher) if raw_publisher else None
    version = validate_version(args.version) if args.version else None
    identity_prefix = validate_identity_prefix(args.identity_prefix) if args.identity_prefix else None
    identity_overrides = _parse_identity_name_overrides(args.identity_name, selected_apps)

    mode = "DRY-RUN" if args.dry_run else "APPLY"
    print(f"[{mode}] Updating {len(selected_apps)} VergeDocs AppxManifest.xml file(s)...")

    for app in selected_apps:
        manifest_path = MSIX_ROOT / app.key / "AppxManifest.xml"
        original = manifest_path.read_text(encoding="utf-8")
        updated, changes = update_manifest_text(
            original,
            publisher=publisher,
            version=version,
            publisher_display_name=args.publisher_display_name,
            identity_name=identity_overrides.get(app.key),
            identity_prefix=identity_prefix if app.key not in identity_overrides else None,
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

    print(f"[BUILD] Rebuilding {len(selected_apps)} .msix package(s) via makeappx.exe...")
    build_msix.build_all(selected_keys=args.app, makeappx_path=args.makeappx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
