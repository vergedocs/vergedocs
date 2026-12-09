#!/usr/bin/env python3
"""VergeDocs Airgap — CycloneDX 1.5 SBOM Generator.

Generates a deterministic CycloneDX 1.5 JSON Software Bill of Materials
cataloging:
  - VergeDocs Airgap core Python modules (with live SHA-256 file hashes)
  - Python 3.12 runtime & standard library modules used in extraction/HTTP
  - Runtime PyPI dependency (`cryptography` for offline Ed25519 verification)
  - Optional external CLI adapters (`WITH_ADAPTERS=1`) marked scope=optional

Zero external dependencies (Python 3.10+ stdlib only).
© 2026 VergeDocs — https://vergedocs.com/airgap/
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import pathlib
import re
import sys
import uuid
from typing import Any

BOM_SCHEMA = "http://cyclonedx.org/schema/bom-1.5.schema.json"
APP_NAME = "vergedocs-airgap"
APP_VERSION = "1.0.0"
DEFAULT_TIMESTAMP = "2026-12-09T00:00:00Z"

CORE_AIRGAP_MODULES = (
    ("server.py", "Stdlib ThreadingHTTPServer zero-retention extraction API"),
    ("extractors.py", "Deterministic native parsers and ephemeral adapter sandboxes"),
    ("license_manager.py", "Offline RFC 8032 Ed25519 license verification engine"),
    ("ole2_parser.py", "Pure-Python OLE2 Compound File Binary Format parser"),
    ("keygen_cli.py", "Offline Ed25519 keypair and license verification CLI"),
)

STDLIB_COMPONENTS = (
    ("http.server", "HTTP/1.1 ThreadingHTTPServer request handling"),
    ("io", "In-memory BytesIO stream processing (zero disk persistence)"),
    ("zipfile", "In-memory OOXML/ODF/XPS ZIP archive parsing"),
    ("xml.etree.ElementTree", "Deterministic XML parsing for VSDX/OOXML/ODF/XPS"),
    ("email", "RFC 5322 EML and MBOX email container parsing"),
    ("csv", "RFC 4180 delimiter-separated tabular parsing"),
    ("json", "Canonical JSON serialization for API and Ed25519 claims"),
    ("threading", "Bounded concurrency semaphore and worker coordination"),
    ("tempfile", "Ephemeral TemporaryDirectory sandbox for optional adapters"),
    ("hashlib", "SHA-256 hashing for integrity and fallback cryptographic primitives"),
    ("hmac", "Constant-time HMAC verification primitives"),
    ("struct", "Binary struct unpacking for OLE2/XER/fixed-width records"),
)

OPTIONAL_ADAPTERS = (
    {
        "name": "libreoffice-writer",
        "version": "deb-bookworm",
        "license": "MPL-2.0",
        "purl": "pkg:deb/debian/libreoffice-writer?arch=amd64",
        "description": "Optional adapter (WITH_ADAPTERS=1) for .wpd WordPerfect conversion",
    },
    {
        "name": "libreoffice-draw",
        "version": "deb-bookworm",
        "license": "MPL-2.0",
        "purl": "pkg:deb/debian/libreoffice-draw?arch=amd64",
        "description": "Optional adapter (WITH_ADAPTERS=1) for .pub Microsoft Publisher conversion",
    },
    {
        "name": "mdbtools",
        "version": "deb-bookworm",
        "license": "LGPL-2.0-or-later",
        "purl": "pkg:deb/debian/mdbtools?arch=amd64",
        "description": "Optional adapter (WITH_ADAPTERS=1) for .mdb / .accdb Access extraction",
    },
    {
        "name": "pst-utils",
        "version": "deb-bookworm",
        "license": "GPL-2.0-or-later",
        "purl": "pkg:deb/debian/pst-utils?arch=amd64",
        "description": "Optional adapter (WITH_ADAPTERS=1) for Outlook .pst mailbox extraction",
    },
    {
        "name": "default-jre-headless",
        "version": "deb-bookworm",
        "license": "GPL-2.0-with-classpath-exception",
        "purl": "pkg:deb/debian/default-jre-headless?arch=amd64",
        "description": "Optional headless JVM runtime (WITH_ADAPTERS=1) for MPXJ .mpp hook",
    },
    {
        "name": "mpxj",
        "version": "optional-jar-hook",
        "license": "LGPL-2.1-or-later",
        "purl": "pkg:generic/mpxj@optional-jar-hook",
        "description": "Optional customer-supplied /opt/mpxj/mpxj-cli.jar bridge for legacy .mpp",
    },
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_cryptography_version(requirements_path: pathlib.Path) -> tuple[str, str]:
    """Return (version_string, requirement_spec) for cryptography."""
    spec = "cryptography>=42.0.0"
    if requirements_path.is_file():
        for raw_line in requirements_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and line.lower().startswith("cryptography"):
                spec = line
                break
    try:
        installed = importlib.metadata.version("cryptography")
        return installed, spec
    except importlib.metadata.PackageNotFoundError:
        m = re.search(r"([0-9]+\.[0-9]+\.[0-9]+)", spec)
        return (m.group(1) if m else "42.0.0"), spec


def stdlib_module_hash(module_name: str) -> str | None:
    try:
        spec = importlib.util.find_spec(module_name)
    except Exception:
        return None
    if spec is None or not spec.origin or spec.origin in ("built-in", "frozen"):
        return None
    origin_path = pathlib.Path(spec.origin)
    if origin_path.is_file():
        return sha256_file(origin_path)
    return None


def build_sbom(repo_root: pathlib.Path, timestamp: str = DEFAULT_TIMESTAMP) -> dict[str, Any]:
    airgap_dir = repo_root / "airgap-engine"
    requirements_path = airgap_dir / "requirements.txt"

    components: list[dict[str, Any]] = []
    dep_refs: list[str] = []

    # 1. Core VergeDocs Airgap Python modules
    core_hashes: list[str] = []
    for filename, desc in CORE_AIRGAP_MODULES:
        mod_path = airgap_dir / filename
        bom_ref = f"vergedocs-airgap/{filename}@{APP_VERSION}"
        comp: dict[str, Any] = {
            "type": "library",
            "bom-ref": bom_ref,
            "name": f"vergedocs-airgap/{filename}",
            "version": APP_VERSION,
            "scope": "required",
            "description": desc,
            "supplier": {"name": "VergeDocs", "url": ["https://vergedocs.com"]},
            "licenses": [{"license": {"name": "Commercial (VergeDocs Airgap)"}}],
            "purl": f"pkg:generic/vergedocs-airgap/{filename}@{APP_VERSION}",
        }
        if mod_path.is_file():
            digest = sha256_file(mod_path)
            core_hashes.append(digest)
            comp["hashes"] = [{"alg": "SHA-256", "content": digest}]
        components.append(comp)
        dep_refs.append(bom_ref)

    # 2. Base OCI runtime & Python 3.12 interpreter component
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    base_ref = f"pkg:oci/python@{py_ver}-slim"
    components.append({
        "type": "container",
        "bom-ref": base_ref,
        "name": "python",
        "version": f"{py_ver}-slim",
        "scope": "required",
        "description": "Multi-stage hardened Debian Bookworm Python 3.12-slim runtime container base",
        "licenses": [{"license": {"id": "PSF-2.0"}}],
        "purl": f"pkg:oci/python?tag={py_ver}-slim",
    })
    dep_refs.append(base_ref)

    # 3. Python Standard Library modules
    for mod_name, desc in STDLIB_COMPONENTS:
        bom_ref = f"pkg:pypi/python-stdlib-{mod_name}@{py_ver}"
        comp = {
            "type": "library",
            "bom-ref": bom_ref,
            "name": f"python-stdlib:{mod_name}",
            "version": py_ver,
            "scope": "required",
            "description": desc,
            "licenses": [{"license": {"id": "PSF-2.0"}}],
            "purl": f"pkg:generic/python-stdlib/{mod_name}@{py_ver}",
        }
        mod_hash = stdlib_module_hash(mod_name)
        if mod_hash:
            comp["hashes"] = [{"alg": "SHA-256", "content": mod_hash}]
        components.append(comp)
        dep_refs.append(bom_ref)

    # 4. Third-party runtime dependency: cryptography
    crypto_ver, crypto_spec = detect_cryptography_version(requirements_path)
    crypto_ref = f"pkg:pypi/cryptography@{crypto_ver}"
    crypto_comp: dict[str, Any] = {
        "type": "library",
        "bom-ref": crypto_ref,
        "name": "cryptography",
        "version": crypto_ver,
        "scope": "required",
        "description": f"Offline RFC 8032 Ed25519 signature verification ({crypto_spec})",
        "licenses": [{"expression": "Apache-2.0 OR BSD-3-Clause"}],
        "purl": crypto_ref,
        "properties": [
            {"name": "vergedocs:requirement_spec", "value": crypto_spec},
        ],
    }
    try:
        dist = importlib.metadata.distribution("cryptography")
        init_file = pathlib.Path(str(dist.locate_file("cryptography/__init__.py")))
        if init_file.is_file():
            crypto_comp["hashes"] = [{"alg": "SHA-256", "content": sha256_file(init_file)}]
    except Exception:
        pass
    components.append(crypto_comp)
    dep_refs.append(crypto_ref)

    # 5. Optional CLI adapter components (excluded unless built with WITH_ADAPTERS=1)
    for adapter in OPTIONAL_ADAPTERS:
        bom_ref = adapter["purl"]
        components.append({
            "type": "application",
            "bom-ref": bom_ref,
            "name": adapter["name"],
            "version": adapter["version"],
            "scope": "optional",
            "description": adapter["description"],
            "licenses": [{"license": {"id": adapter["license"]}}],
            "purl": adapter["purl"],
            "properties": [
                {"name": "vergedocs:build_arg", "value": "WITH_ADAPTERS=1"},
            ],
        })
        dep_refs.append(bom_ref)

    root_ref = f"pkg:oci/{APP_NAME}@{APP_VERSION}"
    seed_digest = sha256_bytes("|".join(core_hashes + [APP_VERSION, crypto_ver]).encode("utf-8"))
    serial_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f"https://vergedocs.com/sbom/{APP_NAME}/{APP_VERSION}/{seed_digest}")

    return {
        "$schema": BOM_SCHEMA,
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{serial_uuid}",
        "version": 1,
        "metadata": {
            "timestamp": timestamp,
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "vergedocs-sbom-generator",
                        "version": APP_VERSION,
                        "publisher": "VergeDocs",
                    }
                ]
            },
            "component": {
                "type": "application",
                "bom-ref": root_ref,
                "name": APP_NAME,
                "version": APP_VERSION,
                "description": "Self-hosted zero-egress, zero-retention deterministic document extraction engine.",
                "supplier": {
                    "name": "VergeDocs",
                    "url": ["https://vergedocs.com/airgap/"],
                    "contact": [{"email": "support@vergedocs.com"}],
                },
                "copyright": "© 2026 VergeDocs",
                "licenses": [{"license": {"name": "Commercial (VergeDocs Airgap)"}}],
                "purl": root_ref,
            },
        },
        "components": components,
        "dependencies": [
            {
                "ref": root_ref,
                "dependsOn": dep_refs,
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    default_root = pathlib.Path(__file__).resolve().parents[2]
    default_out = pathlib.Path(__file__).resolve().parent / "vergedocs-airgap-sbom.cdx.json"

    parser = argparse.ArgumentParser(description="Generate CycloneDX 1.5 SBOM for VergeDocs Airgap")
    parser.add_argument("--repo-root", type=pathlib.Path, default=default_root, help="Repository root path")
    parser.add_argument("--out", type=pathlib.Path, default=default_out, help="Output CycloneDX JSON path")
    parser.add_argument("--timestamp", default=DEFAULT_TIMESTAMP, help="ISO-8601 UTC timestamp")
    args = parser.parse_args(argv)

    bom = build_sbom(args.repo_root.resolve(), timestamp=args.timestamp)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(bom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Generated CycloneDX {bom['specVersion']} SBOM -> {args.out} ({len(bom['components'])} components)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
