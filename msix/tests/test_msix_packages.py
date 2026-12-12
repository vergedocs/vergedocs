"""Automated verification suite for all 3 policy-safe VergeDocs MSIX packages."""
from __future__ import annotations

import hashlib
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

MSIX_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = MSIX_ROOT / "dist"
if str(MSIX_ROOT) not in sys.path:
    sys.path.insert(0, str(MSIX_ROOT))

import build_msix  # noqa: E402
import update_publisher_id  # noqa: E402


def _read_png_dimensions(raw_png: bytes) -> tuple[int, int]:
    """Read (width, height) from a PNG IHDR chunk without requiring external Pillow."""
    assert raw_png[:8] == b"\x89PNG\r\n\x1a\n", "Not a valid PNG signature"
    assert raw_png[12:16] == b"IHDR", "Missing PNG IHDR chunk"
    width, height = struct.unpack(">II", raw_png[16:24])
    return int(width), int(height)


def _require_built_msix(msix_path: Path) -> None:
    """Require compiled .msix on Windows; skip cleanly on non-Windows when dist/ is absent."""
    if not msix_path.is_file() and sys.platform != "win32":
        pytest.skip(f"Compiled MSIX archive {msix_path.name} requires Windows makeappx.exe build")

NS = {
    "pkg": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
}

PACKAGED_ICON_DIMS: dict[str, tuple[int, int]] = {
    "Square44x44Logo.png": (44, 44),
    "Square44x44Logo.targetsize-48_altform-unplated.png": (48, 48),
    "Square71x71Logo.png": (71, 71),
    "Square150x150Logo.png": (150, 150),
    "Wide310x150Logo.png": (310, 150),
    "StoreLogo.png": (50, 50),
    "SplashScreen.png": (620, 300),
}

DISK_ONLY_ICON_DIMS: dict[str, tuple[int, int]] = {
    "StoreIcon300x300.png": (300, 300),
}

EXPECTED_EXTENSIONS: dict[str, set[str]] = {
    "vergedocs-studio": {
        ".ods", ".odp", ".odt", ".wpd", ".xps", ".oxps",
        ".mpp", ".xer", ".vsdx", ".mdb", ".accdb", ".rtf",
    },
    "publisher-rescue": {".pub"},
    "1099-iris-converter": {".fire", ".1099"},
}

REBUILT_ONEDIR_GUI_APPS = {"vergedocs-studio", "publisher-rescue", "1099-iris-converter"}
VERSION_RX = re.compile(r"^\d+\.\d+\.\d+\.\d+$")


def _parse_manifest_xml(raw_xml: bytes) -> ET.Element:
    return ET.fromstring(raw_xml)


def _extract_file_types(root: ET.Element) -> set[str]:
    return {
        (el.text or "").strip().lower()
        for el in root.findall(".//uap:SupportedFileTypes/uap:FileType", NS)
        if (el.text or "").strip()
    }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_pe_subsystem(pe_bytes: bytes) -> int:
    """Parse Windows PE Optional Header Subsystem (2=GUI, 3=CUI)."""
    assert pe_bytes[:2] == b"MZ", "Not a Windows PE binary"
    pe_offset = struct.unpack_from("<I", pe_bytes, 0x3C)[0]
    assert pe_bytes[pe_offset : pe_offset + 4] == b"PE\x00\x00", "Missing PE signature"
    opt_header_offset = pe_offset + 24
    # Subsystem is at offset 68 in both PE32 and PE32+ Optional Headers
    return struct.unpack_from("<H", pe_bytes, opt_header_offset + 68)[0]


@pytest.mark.parametrize("app", build_msix.APPS, ids=lambda a: a.key)
def test_msix_package_exists_and_valid_zip(app: build_msix.AppSpec) -> None:
    msix_path = DIST_DIR / app.msix_name
    _require_built_msix(msix_path)
    assert msix_path.is_file(), f"Missing compiled MSIX: {msix_path}"
    assert msix_path.stat().st_size > 1_000_000, f"MSIX unexpectedly small: {msix_path}"

    with zipfile.ZipFile(msix_path, "r") as zf:
        assert zf.testzip() is None, f"Corrupt ZIP member in {msix_path}"
        names = set(zf.namelist())
        assert "AppxManifest.xml" in names
        assert "AppxBlockMap.xml" in names
        assert "[Content_Types].xml" in names
        assert f"app/{app.exe_name}" in names

        if app.key in REBUILT_ONEDIR_GUI_APPS or any(n.startswith("app/_internal/") for n in names):
            # Verify --onedir layout (no runtime %TEMP%\_MEI* unpacking) & GUI PE subsystem
            assert any(n.startswith("app/_internal/") for n in names), (
                f"{app.msix_name} must package a PyInstaller --onedir layout under app/_internal/"
            )
            exe_bytes = zf.read(f"app/{app.exe_name}")
            subsystem = _read_pe_subsystem(exe_bytes)
            assert subsystem == 2, (
                f"{app.msix_name}!/app/{app.exe_name} has PE subsystem={subsystem}, expected 2 (WINDOWS_GUI)"
            )
            # Verify unplated taskbar icon is packaged and unused StoreIcon300x300.png is excluded
            for icon_name in PACKAGED_ICON_DIMS:
                assert f"Assets/{icon_name}" in names, f"Missing Assets/{icon_name} in {app.msix_name}"
            assert "Assets/StoreIcon300x300.png" not in names, (
                f"Unused StoreIcon300x300.png should not be packaged inside {app.msix_name}"
            )
            build_msix.verify_winrt_bundled_in_msix(msix_path)


def test_sha256sums_match_compiled_msix_files() -> None:
    sums_path = MSIX_ROOT / "SHA256SUMS.txt"
    assert sums_path.is_file()
    if not any((DIST_DIR / a.msix_name).is_file() for a in build_msix.APPS) and sys.platform != "win32":
        pytest.skip("Compiled MSIX archives in msix/dist/ require Windows makeappx.exe build")
    entries: dict[str, str] = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, filename = line.split(None, 1)
        entries[filename.strip()] = digest.strip().lower()

    expected_names = {a.msix_name for a in build_msix.APPS if (DIST_DIR / a.msix_name).is_file()}
    assert set(entries.keys()) == expected_names
    for app in build_msix.APPS:
        msix_path = DIST_DIR / app.msix_name
        if msix_path.is_file():
            actual = build_msix.sha256_file(msix_path)
            assert entries[app.msix_name] == actual


@pytest.mark.parametrize("app", build_msix.APPS, ids=lambda a: a.key)
def test_manifest_xml_valid_inside_msix_and_on_disk(app: build_msix.AppSpec) -> None:
    disk_manifest = (MSIX_ROOT / app.key / "AppxManifest.xml").read_bytes()
    sources = [("disk", disk_manifest)]
    msix_path = DIST_DIR / app.msix_name
    if msix_path.is_file() or sys.platform == "win32":
        with zipfile.ZipFile(msix_path, "r") as zf:
            packed_manifest = zf.read("AppxManifest.xml")
        if app.key in REBUILT_ONEDIR_GUI_APPS:
            sources.append(("msix", packed_manifest))

    for source_label, raw_xml in sources:
        root = _parse_manifest_xml(raw_xml)

        identity = root.find("pkg:Identity", NS)
        assert identity is not None, f"Missing <Identity> in {source_label} manifest"
        id_name = identity.attrib["Name"]
        assert update_publisher_id.IDENTITY_NAME_RX.match(id_name), f"Invalid Identity Name {id_name!r}"
        assert identity.attrib["ProcessorArchitecture"] == "x64"
        assert update_publisher_id.PUBLISHER_RX.match(identity.attrib["Publisher"])
        assert VERSION_RX.match(identity.attrib["Version"])

        props = root.find("pkg:Properties", NS)
        assert props is not None
        pub_disp = props.find("pkg:PublisherDisplayName", NS)
        assert pub_disp is not None and bool((pub_disp.text or "").strip())

        tdf = root.find("pkg:Dependencies/pkg:TargetDeviceFamily", NS)
        assert tdf is not None
        assert tdf.attrib["Name"] == "Windows.Desktop"
        assert tdf.attrib["MinVersion"] == "10.0.19041.0"
        assert tdf.attrib["MaxVersionTested"] == "10.0.26100.0"

        app_el = root.find("pkg:Applications/pkg:Application", NS)
        assert app_el is not None
        assert app_el.attrib["Executable"] == f"app\\{app.exe_name}"
        assert app_el.attrib["EntryPoint"] == "Windows.FullTrustApplication"

        cap = root.find("pkg:Capabilities/rescap:Capability", NS)
        assert cap is not None and cap.attrib["Name"] == "runFullTrust"

        file_types = _extract_file_types(root)
        assert file_types == EXPECTED_EXTENSIONS[app.key]


@pytest.mark.parametrize("app", build_msix.APPS, ids=lambda a: a.key)
def test_exact_icon_dimensions_on_disk_and_in_msix(app: build_msix.AppSpec) -> None:
    assets_dir = MSIX_ROOT / app.key / "assets"
    all_disk_icons = {**PACKAGED_ICON_DIMS, **DISK_ONLY_ICON_DIMS}
    for icon_name, expected_size in all_disk_icons.items():
        disk_path = assets_dir / icon_name
        assert disk_path.is_file(), f"Missing icon on disk: {disk_path}"
        size = _read_png_dimensions(disk_path.read_bytes())
        assert size == expected_size, f"{disk_path} size {size} != {expected_size}"

    msix_path = DIST_DIR / app.msix_name
    if app.key in REBUILT_ONEDIR_GUI_APPS and (msix_path.is_file() or sys.platform == "win32"):
        with zipfile.ZipFile(msix_path, "r") as zf:
            for icon_name, expected_size in PACKAGED_ICON_DIMS.items():
                packed_bytes = zf.read(f"Assets/{icon_name}")
                size = _read_png_dimensions(packed_bytes)
                assert size == expected_size, (
                    f"{app.msix_name}!/Assets/{icon_name} size {size} != {expected_size}"
                )


def test_storefront_screenshots_dimensions_and_distinctness() -> None:
    all_hashes: set[str] = set()
    for app in build_msix.APPS:
        shots_dir = MSIX_ROOT / app.key / "screenshots"
        pngs = sorted(shots_dir.glob("*.png"))
        assert len(pngs) == 3, f"Expected 3 screenshots in {shots_dir}, found {len(pngs)}"
        for shot in pngs:
            raw = shot.read_bytes()
            size = _read_png_dimensions(raw)
            assert size == (1366, 768), f"{shot} size {size} != (1366, 768)"
            digest = _sha256_bytes(raw)
            assert digest not in all_hashes, f"Duplicate screenshot detected: {shot}"
            all_hashes.add(digest)
    assert len(all_hashes) == 9


def test_policy_10_1_1_distinct_identities_and_non_overlapping_extensions() -> None:
    identity_names: list[str] = []
    display_names: list[str] = []
    app_ids: list[str] = []
    executables: list[str] = []
    descriptions: list[str] = []
    fta_names: list[str] = []
    icon_hashes: list[str] = []
    ext_sets: dict[str, set[str]] = {}

    for app in build_msix.APPS:
        root = _parse_manifest_xml((MSIX_ROOT / app.key / "AppxManifest.xml").read_bytes())
        identity_names.append(root.find("pkg:Identity", NS).attrib["Name"])  # type: ignore[union-attr]
        display_names.append(root.find("pkg:Properties/pkg:DisplayName", NS).text or "")  # type: ignore[union-attr]
        app_el = root.find("pkg:Applications/pkg:Application", NS)
        assert app_el is not None
        app_ids.append(app_el.attrib["Id"])
        executables.append(app_el.attrib["Executable"])
        ve = app_el.find("uap:VisualElements", NS)
        assert ve is not None
        descriptions.append(ve.attrib["Description"])
        fta = app_el.find(".//uap:FileTypeAssociation", NS)
        assert fta is not None
        fta_names.append(fta.attrib["Name"])
        ext_sets[app.key] = _extract_file_types(root)
        icon_hashes.append(
            _sha256_bytes((MSIX_ROOT / app.key / "assets" / "StoreIcon300x300.png").read_bytes())
        )

    assert len(set(identity_names)) == 3
    assert len(set(display_names)) == 3
    assert len(set(app_ids)) == 3
    assert len(set(executables)) == 3
    assert len(set(descriptions)) == 3
    assert len(set(fta_names)) == 3
    assert len(set(icon_hashes)) == 3

    keys = list(ext_sets.keys())
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            overlap = ext_sets[keys[i]] & ext_sets[keys[j]]
            assert not overlap, f"Overlapping file types between {keys[i]} and {keys[j]}: {overlap}"


def test_update_publisher_id_dry_run_succeeds_without_mutation() -> None:
    before = {
        app.key: (MSIX_ROOT / app.key / "AppxManifest.xml").read_text(encoding="utf-8")
        for app in build_msix.APPS
    }
    proc = subprocess.run(
        [
            sys.executable,
            str(MSIX_ROOT / "update_publisher_id.py"),
            "CN=12345678-90AB-CDEF-1234-567890ABCDEF",
            "--identity-prefix",
            "54321PartnerOrg",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"dry-run failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "[DRY-RUN]" in proc.stdout
    assert "54321PartnerOrg.VergeDocsStudio" in proc.stdout
    for app in build_msix.APPS:
        assert f"{app.key}/AppxManifest.xml" in proc.stdout
        after = (MSIX_ROOT / app.key / "AppxManifest.xml").read_text(encoding="utf-8")
        assert after == before[app.key], f"dry-run mutated {app.key}/AppxManifest.xml!"


def test_update_publisher_id_transform_preserves_valid_xml() -> None:
    sample_xml = (MSIX_ROOT / "vergedocs-studio" / "AppxManifest.xml").read_text(encoding="utf-8")
    new_pub = "CN=12345678-90AB-CDEF-1234-567890ABCDEF"
    updated, changes = update_publisher_id.update_manifest_text(
        sample_xml,
        publisher=new_pub,
        version="1.0.2.0",
        identity_prefix="54321PartnerOrg",
    )
    assert len(changes) == 3
    root = ET.fromstring(updated.encode("utf-8"))
    identity = root.find("pkg:Identity", NS)
    assert identity is not None
    assert identity.attrib["Name"] == "54321PartnerOrg.VergeDocsStudio"
    assert identity.attrib["Publisher"] == new_pub
    assert identity.attrib["Version"] == "1.0.2.0"

    # Explicit --identity-name override
    updated2, _ = update_publisher_id.update_manifest_text(
        sample_xml,
        identity_name="99999Custom.StudioApp",
    )
    root2 = ET.fromstring(updated2.encode("utf-8"))
    assert root2.find("pkg:Identity", NS).attrib["Name"] == "99999Custom.StudioApp"  # type: ignore[union-attr]


def test_store_submissions_doc_present_and_complete() -> None:
    doc = (MSIX_ROOT / "STORE-SUBMISSIONS.md").read_text(encoding="utf-8")
    for required in (
        "VergeDocs Studio",
        "VergeDocs Publisher Rescue",
        "VergeDocs 1099 IRIS Converter",
        "VergeDocs.VergeDocsStudio",
        "VergeDocs.PublisherRescue",
        "VergeDocs.1099IRISConverter",
        "https://vergedocs.com/privacy/",
        "support@vergedocs.com",
        "Policy 10.1.1",
        "$29.99",
        "$49.00",
    ):
        assert required in doc, f"Missing required text {required!r} in STORE-SUBMISSIONS.md"
    # Verify fabricated claims and un-runnable Store CLI claims were removed
    assert "IDML" not in doc
    assert "HTML5 web archives" not in doc
    assert "84 mixed legacy documents" not in doc
    assert "batch-export" not in doc
    assert "Run `audit` from the command line" not in doc
    # Pass 3B H3 regression: 1099 Store copy aligns truthfully with GUI (no round-trip CLI or IRS A2A XSD claims)
    assert "round-trip back to FIRE" not in doc
    assert "IRIS -> FIRE" not in doc
    assert "IRIS A2A XML" not in doc
    assert "structured IRIS Exchange XML (well-formed XML verified locally)" in doc
    assert "Generate EOL Audit Report (.html)" in doc


def test_studio_msix_excludes_server_keygen_caches_pyc_and_1099_corpus() -> None:
    """C3 regression: VergeDocs Studio MSIX must bundle ONLY minimal runtime modules & Policy 10.1.1 clean corpus."""
    studio_msix = DIST_DIR / "VergeDocs-Studio-1.0.0-x64.msix"
    _require_built_msix(studio_msix)
    assert studio_msix.is_file()
    with zipfile.ZipFile(studio_msix, "r") as zf:
        names = zf.namelist()
        lower_names = [n.lower() for n in names]

    forbidden_substrings = (
        "keygen_cli.py",
        "airgap-engine/server.py",
        "license_manager.py",
        "dockerfile",
        "docker-compose",
        ".pytest_cache",
        "__pycache__",
        "irs_fire_1099.txt",
    )
    for bad in forbidden_substrings:
        matches = [n for n in lower_names if bad in n]
        assert not matches, f"Forbidden artifact matching {bad!r} found inside VergeDocs Studio MSIX: {matches[:5]}"

    pyc_files = [n for n in lower_names if n.endswith(".pyc")]
    assert not pyc_files, f"Compiled .pyc files must not be packaged loose inside MSIX: {pyc_files[:5]}"

    # Pass 3B L2 regression: staged benchmarks/corpus/manifest.json inside Studio MSIX must have zero 1099 entries
    with zipfile.ZipFile(studio_msix, "r") as zf:
        manifest_members = [n for n in zf.namelist() if n.lower().endswith("benchmarks/corpus/manifest.json")]
        assert manifest_members, "Expected staged benchmarks/corpus/manifest.json in VergeDocs Studio MSIX"
        for mname in manifest_members:
            manifest_raw = zf.read(mname).decode("utf-8")
            assert "irs_fire_1099.txt" not in manifest_raw
            assert "fire_1099" not in manifest_raw
            import json as _json

            parsed = _json.loads(manifest_raw)
            fixture_files = [f.get("file") for f in parsed.get("fixtures", [])]
            assert "irs_fire_1099.txt" not in fixture_files
            assert len(fixture_files) == 5


def test_filter_studio_corpus_manifest_helper() -> None:
    """Pass 3B L2 unit test: filter_studio_corpus_manifest strips irs_fire_1099.txt / fire_1099."""
    import json as _json

    raw = (MSIX_ROOT.parent / "benchmarks" / "corpus" / "manifest.json").read_text(encoding="utf-8")
    filtered = build_msix.filter_studio_corpus_manifest(raw)
    assert "irs_fire_1099.txt" not in filtered
    assert "fire_1099" not in filtered
    parsed = _json.loads(filtered)
    assert len(parsed["fixtures"]) == 5
    assert all(f["format"] != "fire_1099" for f in parsed["fixtures"])
