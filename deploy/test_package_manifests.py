#!/usr/bin/env python3
"""Validate winget v1.6.0 YAML and Scoop JSON manifests against releases/SHA256SUMS.txt."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SHA256_FILE = REPO_ROOT / "releases" / "SHA256SUMS.txt"
WINGET_ROOT = REPO_ROOT / "deploy" / "winget" / "manifests" / "v" / "VergeDocs"
SCOOP_BUCKET = REPO_ROOT / "deploy" / "scoop" / "bucket"

EXPECTED_BASE_URL = "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/"

WINGET_APPS = {
    "1099Converter": ("VergeDocs.1099Converter", "VergeDocs-1099Converter-1.0.0-win64.exe"),
    "PublisherRescue": ("VergeDocs.PublisherRescue", "VergeDocs-PublisherRescue-1.0.0-win64.exe"),
    "ScanRelay": ("VergeDocs.ScanRelay", "VergeDocs-ScanRelay-1.0.0-win64.exe"),
    "Suite": ("VergeDocs.Suite", "VergeDocs-Suite-1.0.0-win64.exe"),
}

SCOOP_APPS = {
    "vergedocs-1099.json": "VergeDocs-1099Converter-1.0.0-win64.exe",
    "vergedocs-publisher-rescue.json": "VergeDocs-PublisherRescue-1.0.0-win64.exe",
    "vergedocs-scan-relay.json": "VergeDocs-ScanRelay-1.0.0-win64.exe",
    "vergedocs-suite.json": "VergeDocs-Suite-1.0.0-win64.exe",
}


def load_sha256sums() -> dict[str, str]:
    sums: dict[str, str] = {}
    for raw_line in SHA256_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        assert len(parts) == 2, f"Malformed SHA256SUMS line: {line!r}"
        digest, filename = parts
        assert re.fullmatch(r"[0-9a-f]{64}", digest), f"Invalid lowercase SHA-256: {digest}"
        sums[filename] = digest
    assert len(sums) == 4, f"Expected 4 checksums in SHA256SUMS.txt, found {len(sums)}"
    return sums


def test_winget_manifests() -> None:
    sums = load_sha256sums()
    for folder, (pkg_id, exe_name) in WINGET_APPS.items():
        base = WINGET_ROOT / folder / "1.0.0"
        version_doc = yaml.safe_load((base / f"{pkg_id}.yaml").read_text(encoding="utf-8"))
        installer_doc = yaml.safe_load((base / f"{pkg_id}.installer.yaml").read_text(encoding="utf-8"))
        locale_doc = yaml.safe_load((base / f"{pkg_id}.locale.en-US.yaml").read_text(encoding="utf-8"))

        # Version manifest
        assert version_doc["PackageIdentifier"] == pkg_id
        assert version_doc["PackageVersion"] == "1.0.0"
        assert version_doc["DefaultLocale"] == "en-US"
        assert version_doc["ManifestType"] == "version"
        assert version_doc["ManifestVersion"] == "1.6.0"

        # Installer manifest
        assert installer_doc["PackageIdentifier"] == pkg_id
        assert installer_doc["PackageVersion"] == "1.0.0"
        assert installer_doc["InstallerType"] == "portable"
        assert installer_doc["ManifestType"] == "installer"
        assert installer_doc["ManifestVersion"] == "1.6.0"
        installers = installer_doc["Installers"]
        assert isinstance(installers, list) and len(installers) == 1
        inst = installers[0]
        assert inst["Architecture"] == "x64"
        assert inst["InstallerUrl"] == EXPECTED_BASE_URL + exe_name
        sha_upper = inst["InstallerSha256"]
        assert re.fullmatch(r"[0-9A-F]{64}", sha_upper), f"Winget SHA-256 must be uppercase: {sha_upper}"
        assert sha_upper == sums[exe_name].upper(), f"SHA mismatch for {pkg_id}"

        # DefaultLocale manifest
        assert locale_doc["PackageIdentifier"] == pkg_id
        assert locale_doc["PackageVersion"] == "1.0.0"
        assert locale_doc["PackageLocale"] == "en-US"
        assert locale_doc["Publisher"] == "VergeDocs"
        assert locale_doc["Copyright"] == "Copyright (c) 2026 VergeDocs"
        assert locale_doc["ManifestType"] == "defaultLocale"
        assert locale_doc["ManifestVersion"] == "1.6.0"
        assert locale_doc["ShortDescription"]
        assert locale_doc["Description"]


def test_scoop_manifests() -> None:
    sums = load_sha256sums()
    assert (REPO_ROOT / "deploy" / "scoop" / "README.md").is_file()
    for filename, exe_name in SCOOP_APPS.items():
        data = json.loads((SCOOP_BUCKET / filename).read_text(encoding="utf-8"))
        assert data["version"] == "1.0.0"
        assert data["description"]
        assert data["homepage"].startswith("https://vergedocs.com/")
        arch64 = data["architecture"]["64bit"]
        assert arch64["url"] == EXPECTED_BASE_URL + exe_name
        sha_lower = arch64["hash"]
        assert re.fullmatch(r"[0-9a-f]{64}", sha_lower), f"Scoop hash must be lowercase: {sha_lower}"
        assert sha_lower == sums[exe_name], f"Scoop SHA mismatch for {filename}"
        assert data["bin"][0][0] == exe_name


if __name__ == "__main__":
    test_winget_manifests()
    test_scoop_manifests()
    print("PASS: All 12 winget v1.6.0 YAML manifests and 4 Scoop JSON manifests validated against SHA256SUMS.txt.")
