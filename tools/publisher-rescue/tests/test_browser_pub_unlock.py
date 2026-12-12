"""End-to-End Playwright + WebCrypto Ed25519 Offline Unlock & EOL Audit Tests
for /tools/publisher-rescue/ (site/assets/pub-browser-engine.js).

Verifies:
  1. Production Ed25519 public key parity across pub-browser-engine.js,
     billing-server/license_issuer.py, and tools/publisher-rescue/license_gate.py,
     plus strict rejection of untrusted, forged, tampered, expired, and wrong-product
     (vd_1099_v1) license tokens via browser-native WebCrypto Ed25519.
  2. Spoofed non-Publisher OLE2 rejection (.doc with WordDocument stream rejected cleanly).
  3. Free Browser Trial mode with 5 synthetic .pub files:
     - Generates standalone Oct 2026 EOL Migration Audit HTML report + CSV inventory for all 5 files
     - Strictly caps PDF export at 3 files (blocks >3-file bulk ZIP)
     - Strictly blocks DOCX, PPTX, and All-3 export
  4. Real Ed25519-signed vd_pub_v1 token (pub_rescue_solo via billing-server/license_issuer.py):
     - Unlocks all 5 .pub files -> valid PDF 1.4 (exact xref byte offsets + normalized punctuation),
       valid OOXML .docx (zipfile + ElementTree valid XML, control chars stripped),
       and valid ECMA-376 .pptx (slideMaster1.xml, slideLayout1.xml, theme1.xml, slide1.xml + valid XML)
       inside valid PKZIP 2.0 archives
     - 0 external network requests and 0 post-load network calls
     - localStorage['vergedocs_pub_license_v1'] reload persistence + clean Remove Key revocation
  5. Desktop (1280x800) and Mobile (390x844) Playwright QA:
     - 0 console errors, 0 page errors, 0px horizontal overflow (collapsed & expanded license bar)
     - Preserves all 6 data-checkout-slot buttons, v1.0.0 .exe link, and 30-day guarantee.
"""

from __future__ import annotations

import base64
import csv
import functools
import http.server
import io
import json
import re
import socketserver
import struct
import sys
import threading
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"
BILLING_DIR = REPO_ROOT / "billing-server"
PUB_TOOL_DIR = REPO_ROOT / "tools" / "publisher-rescue"

if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))
if str(PUB_TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(PUB_TOOL_DIR))

from license_gate import DEFAULT_PUBLIC_KEY_B64, issue_license  # noqa: E402
from license_issuer import (  # noqa: E402
    PRODUCTION_PUBLIC_KEY_B64URL,
    LicenseIssuer,
    generate_keypair,
)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


class _LocalSiteServer:
    """Ephemeral 127.0.0.1 HTTP server serving site/ (WebCrypto secure context)."""

    def __init__(self, directory: Path) -> None:
        handler = functools.partial(_QuietHandler, directory=str(directory))
        self._httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        self._httpd.allow_reuse_address = True
        self.port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self) -> "_LocalSiteServer":
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=3)


def _build_ole2_bytes(streams: list[tuple[str, bytes]]) -> bytes:
    """Build a valid minimal OLE2 CFBF v3.62 container with 512-byte sectors."""
    sector_size = 512
    freesect = 0xFFFFFFFF
    endofchain = 0xFFFFFFFE
    fatsect = 0xFFFFFFFD
    nostream = 0xFFFFFFFF

    fat: dict[int, int] = {0: endofchain, 1: fatsect}
    stream_sectors: list[bytes] = []
    dir_specs: list[tuple[str, int, int]] = []
    next_sec = 2

    for name, payload in streams:
        num_secs = max(1, (len(payload) + sector_size - 1) // sector_size)
        start_sec = next_sec if payload else endofchain
        for s in range(num_secs):
            chunk = payload[s * sector_size : (s + 1) * sector_size]
            stream_sectors.append(chunk.ljust(sector_size, b"\x00"))
            fat[next_sec + s] = (next_sec + s + 1) if (s + 1 < num_secs) else endofchain
        next_sec += num_secs
        dir_specs.append((name, start_sec, len(payload)))

    total_dir_entries = 1 + len(dir_specs)
    dir_sectors_needed = max(1, (total_dir_entries * 128 + sector_size - 1) // sector_size)
    extra_dir_sids: list[int] = []
    if dir_sectors_needed > 1:
        prev = 0
        for _ in range(1, dir_sectors_needed):
            sid = next_sec
            next_sec += 1
            extra_dir_sids.append(sid)
            fat[prev] = sid
            fat[sid] = endofchain
            prev = sid

    dir_buf = bytearray(dir_sectors_needed * sector_size)

    def _put_dir(slot: int, name: str, obj_type: int, right_sid: int, child_sid: int, start_sec: int, size: int) -> None:
        off = slot * 128
        raw_name = (name[:31] + "\x00").encode("utf-16-le")
        dir_buf[off : off + len(raw_name)] = raw_name
        struct.pack_into("<H", dir_buf, off + 64, len(raw_name))
        dir_buf[off + 66] = obj_type
        dir_buf[off + 67] = 1
        struct.pack_into("<III", dir_buf, off + 68, nostream, right_sid, child_sid)
        struct.pack_into("<II", dir_buf, off + 116, start_sec, size)

    _put_dir(0, "Root Entry", 5, nostream, 1 if dir_specs else nostream, endofchain, 0)
    for idx, (name, start_sec, size) in enumerate(dir_specs, start=1):
        right = idx + 1 if idx < len(dir_specs) else nostream
        _put_dir(idx, name, 2, right, nostream, start_sec, size)

    header = bytearray(sector_size)
    header[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHHHH", header, 24, 0x003E, 0x0003, 0xFFFE, 9, 6, 0)
    struct.pack_into("<IIIIIIII", header, 44, 1, 0, 0, 0, endofchain, 0, endofchain, 0)
    struct.pack_into("<I", header, 76, 1)
    for i in range(1, 109):
        struct.pack_into("<I", header, 76 + i * 4, freesect)

    fat_sec = bytearray(sector_size)
    for i in range(128):
        struct.pack_into("<I", fat_sec, i * 4, fat.get(i, freesect))

    out = bytearray()
    out.extend(header)
    out.extend(dir_buf[:sector_size])
    out.extend(fat_sec)
    for sec in stream_sectors:
        out.extend(sec)
    for i in range(len(extra_dir_sids)):
        out.extend(dir_buf[(i + 1) * sector_size : (i + 2) * sector_size])
    return bytes(out)


def _write_synthetic_pub_files(base_dir: Path) -> list[Path]:
    """Create 5 realistic synthetic OLE2 .pub files (including smart punctuation & XML control chars)."""
    specs = [
        ("bulletin_01.pub", "Autumn \u201cCommunity\u201d Bulletin \u2014 Oct 2026\x07\x0b", "PAGES=3"),
        ("brochure_02.pub", "Municipal Parks & Trails Guide \u2013 Tri-Fold Edition", "PAGES=2"),
        ("flyer_03.pub", "Annual Harvest Benefit Gala \u2022 Tickets & Sponsorships", "PAGES=1"),
        ("newsletter_04.pub", "Quarterly Impact Report \u2026 Donor Stewardship Summary", "PAGES=4"),
        ("calendar_05.pub", "Academic Calendar 2026\u20132027 \u2014 Key Dates & Closures", "PAGES=2"),
    ]
    paths: list[Path] = []
    media_blob = b"\x00" * 16 + b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + b"\x00" * 32 + b"\xff\xd8\xff\xe0\x00\x10JFIF"
    for fname, headline, pages_marker in specs:
        story = "\x00\x00".join(
            [
                headline,
                f"Body copy for {fname}: legacy Microsoft Publisher archive rescued 100% offline.",
                pages_marker,
            ]
        ).encode("utf-16-le")
        contents = "Publisher Layout\x00\x00Fonts: Calibri, Georgia".encode("utf-16-le")
        data = _build_ole2_bytes(
            [
                ("Quill", story),
                ("Contents", contents),
                ("EscherStm", b"ESCHER_PUB_FRAMES"),
                ("EscherDelayStm", media_blob),
                ("CompObj", b"Microsoft Publisher 16.0 Document"),
            ]
        )
        p = base_dir / fname
        p.write_bytes(data)
        paths.append(p)
    return paths


def _assert_valid_pdf_14(pdf_bytes: bytes, expected_substring: str) -> None:
    """Validate PDF 1.4 header, exact xref byte offsets, startxref, trailer, and %%EOF."""
    assert pdf_bytes.startswith(b"%PDF-1.4\n"), "Missing %PDF-1.4 header"
    assert pdf_bytes.rstrip().endswith(b"%%EOF"), "Missing %%EOF trailer"
    m_start = re.search(rb"startxref\n(\d+)\n%%EOF", pdf_bytes)
    assert m_start is not None, "Missing startxref byte offset"
    xref_off = int(m_start.group(1))
    assert pdf_bytes[xref_off : xref_off + 4] == b"xref", f"xref offset {xref_off} does not point to 'xref'"

    # Verify every in-use object offset in xref points to "<id> 0 obj"
    xref_section = pdf_bytes[xref_off:]
    entries = re.findall(rb"(\d{10}) 00000 n ", xref_section)
    assert len(entries) >= 6, f"Expected at least 6 PDF objects in xref, got {len(entries)}"
    for obj_idx, raw_off in enumerate(entries, start=1):
        off = int(raw_off)
        expected_prefix = f"{obj_idx} 0 obj\n".encode("ascii")
        assert pdf_bytes[off : off + len(expected_prefix)] == expected_prefix, (
            f"PDF xref object {obj_idx} offset {off} mismatch"
        )
    assert expected_substring.encode("latin-1") in pdf_bytes


def _assert_valid_docx_bytes(docx_bytes: bytes, expected_substring: str) -> None:
    """Validate OOXML .docx archive structure and strict XML 1.0 well-formedness."""
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zf:
        assert zf.testzip() is None, "DOCX ZIP CRC-32 check failed"
        names = set(zf.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}.issubset(names)
        for member in names:
            if member.endswith(".xml") or member.endswith(".rels"):
                ET.fromstring(zf.read(member))
        doc_xml = zf.read("word/document.xml").decode("utf-8")
        assert expected_substring in doc_xml
        assert "\x07" not in doc_xml and "\x0b" not in doc_xml


def _assert_valid_pptx_bytes(pptx_bytes: bytes, expected_substring: str) -> None:
    """Validate ECMA-376 .pptx archive structure (slideMaster1, slideLayout1, theme1, slide1) & XML."""
    with zipfile.ZipFile(io.BytesIO(pptx_bytes), "r") as zf:
        assert zf.testzip() is None, "PPTX ZIP CRC-32 check failed"
        names = set(zf.namelist())
        required = {
            "[Content_Types].xml",
            "_rels/.rels",
            "ppt/presentation.xml",
            "ppt/_rels/presentation.xml.rels",
            "ppt/slideMasters/slideMaster1.xml",
            "ppt/slideLayouts/slideLayout1.xml",
            "ppt/theme/theme1.xml",
            "ppt/slides/slide1.xml",
        }
        assert required.issubset(names), f"Missing ECMA-376 PPTX parts: {required - names}"
        for member in names:
            if member.endswith(".xml") or member.endswith(".rels"):
                ET.fromstring(zf.read(member))
        slide1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        assert expected_substring in slide1_xml
        assert "\x07" not in slide1_xml and "\x0b" not in slide1_xml


def test_production_pubkey_parity_and_forged_or_wrong_product_rejection():
    """Verify exact unified production Ed25519 key parity and strict rejection on unmodified assets."""
    js_text = (SITE_DIR / "assets" / "pub-browser-engine.js").read_text(encoding="utf-8")
    assert PRODUCTION_PUBLIC_KEY_B64URL == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    assert DEFAULT_PUBLIC_KEY_B64 == PRODUCTION_PUBLIC_KEY_B64URL
    assert f'LICENSE_PUB_PUBLIC_KEY_B64URL = "{PRODUCTION_PUBLIC_KEY_B64URL}"' in js_text

    untrusted_priv, _ = generate_keypair()
    untrusted_issuer = LicenseIssuer(untrusted_priv)
    forged_pub_token = untrusted_issuer.issue("pub_rescue_solo", org="Untrusted Org").token
    wrong_product_token = untrusted_issuer.issue("fire_1099_standard", org="Untrusted Org").token

    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        console_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.goto(f"{srv.base_url}/tools/publisher-rescue/", wait_until="networkidle")

        page.locator("[data-pub-license-details] summary").click()

        for bad_token, expected_substr in [
            (forged_pub_token, "failed"),
            (wrong_product_token, "vd_pub_v1"),
        ]:
            page.evaluate(
                "() => { const el = document.querySelector('[data-pub-license-msg]'); if (el) { el.className = 'vd-w1-lic-msg'; el.textContent = ''; } }"
            )
            page.locator("[data-pub-license-input]").fill(bad_token)
            page.locator("[data-pub-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-pub-license-msg]')?.classList.contains('vd-w1-lic-msg--fail')"
            )
            msg = page.locator("[data-pub-license-msg]").inner_text().lower()
            assert expected_substr in msg
            assert page.locator("[data-pub-license-banner]").get_attribute("data-license-state") == "trial"
            assert page.locator('[data-pub-format="docx"].is-locked-cta').is_enabled()
            assert page.locator('[data-pub-format="pptx"].is-locked-cta').is_enabled()

        assert console_errors == []
        browser.close()


def test_browser_pub_free_trial_eol_audit_and_webcrypto_unlock_e2e(tmp_path: Path):
    """Full Playwright E2E test:
      - Spoofed .doc rejection
      - Free mode: 5 .pub files -> EOL Audit HTML & CSV for all 5, PDF capped at 3, DOCX/PPTX blocked
      - Real signed vd_pub_v1 (pub_rescue_solo) unlock -> all 5 .pub files converted to valid
        PDF, DOCX, PPTX, and All-3 ZIP with 0 external / 0 post-load network calls
      - localStorage reload persistence & Remove Key revocation.
    """
    priv_pem, _ = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    valid_solo = issuer.issue(
        "pub_rescue_solo",
        org="St. Jude Community Archive",
        email="ops@stjude.example",
    )
    wrong_product_1099 = issuer.issue("fire_1099_standard", org="St. Jude Community Archive")

    now = datetime.now(timezone.utc)
    expired_token = issue_license(
        priv_pem,
        holder="Expired Parish",
        tier="solo",
        issued_at=now - timedelta(days=30),
        expires_at=now - timedelta(days=1),
    )

    # Tampered signature & tampered payload
    parts = valid_solo.token.split(".")
    flipped = "A" if parts[2][8] != "A" else "B"
    tampered_sig = f"{parts[0]}.{parts[1]}.{parts[2][:8]}{flipped}{parts[2][9:]}"

    pad = "=" * ((4 - len(parts[1]) % 4) % 4)
    payload_obj = json.loads(base64.urlsafe_b64decode(parts[1] + pad).decode("utf-8"))
    payload_obj["holder"] = "Forged Holder"
    forged_payload_b64 = (
        base64.urlsafe_b64encode(json.dumps(payload_obj, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        .rstrip(b"=")
        .decode("ascii")
    )
    tampered_payload = f"{parts[0]}.{forged_payload_b64}.{parts[2]}"

    orig_js = (SITE_DIR / "assets" / "pub-browser-engine.js").read_text(encoding="utf-8")
    test_js = orig_js.replace(
        f'LICENSE_PUB_PUBLIC_KEY_B64URL = "{PRODUCTION_PUBLIC_KEY_B64URL}"',
        f'LICENSE_PUB_PUBLIC_KEY_B64URL = "{issuer.public_key_b64url}"',
        1,
    )
    assert test_js != orig_js

    pub_dir = tmp_path / "pub_inputs"
    pub_dir.mkdir()
    five_pubs = _write_synthetic_pub_files(pub_dir)

    # Also build a spoofed .doc (OLE2 container with WordDocument stream renamed to .pub)
    spoofed_doc = tmp_path / "spoofed_word.pub"
    spoofed_doc.write_bytes(_build_ole2_bytes([("WordDocument", b"Fake Word payload")]))

    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        all_requests: list[str] = []
        external_requests: list[str] = []

        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        def _track_req(req) -> None:
            url = req.url
            all_requests.append(url)
            if not (url.startswith(srv.base_url) or url.startswith("blob:") or url.startswith("data:")):
                external_requests.append(url)

        page.on("request", _track_req)

        # Inject ephemeral test public key ONLY in-flight for this Playwright test context
        page.route(
            "**/assets/pub-browser-engine.js",
            lambda route: route.fulfill(
                status=200,
                content_type="application/javascript; charset=utf-8",
                body=test_js,
            ),
        )

        page.goto(f"{srv.base_url}/tools/publisher-rescue/", wait_until="networkidle")
        requests_after_load = len(all_requests)

        # 0. Verify spoofed .doc renamed to .pub is cleanly rejected
        page.locator("[data-pub-files]").set_input_files(str(spoofed_doc))
        page.wait_for_function(
            "() => (document.querySelector('[data-pub-inventory-tbody]')?.textContent || '').includes('Microsoft Word')"
        )
        assert page.locator("[data-pub-convert-btn]").is_disabled()

        # 1. Load our 5 synthetic .pub files in Free Trial mode
        page.locator("[data-pub-files]").set_input_files([str(fp) for fp in five_pubs])
        page.wait_for_function(
            "() => document.querySelectorAll('[data-pub-inventory-tbody] tr').length === 5 && "
            "(document.querySelector('[data-pub-inventory-tbody]')?.textContent || '').includes('bulletin_01.pub')"
        )

        banner = page.locator("[data-pub-license-banner]")
        assert banner.get_attribute("data-license-state") == "trial"
        for fmt in ("docx", "pptx", "all"):
            page.locator(f'[data-pub-format="{fmt}"]').click()
            meta = page.locator("[data-modal-meta]").inner_text()
            assert "Solo" in meta and "$49" in meta and "5 valid .pub files" in meta
            page.locator(".vd-modal-close").click()
            assert page.locator('[data-pub-format="pdf"]').get_attribute("aria-pressed") == "true"

        # 2. Free EOL Audit HTML report for ALL 5 files (zero key required!)
        with page.expect_download() as dl_html_info:
            page.locator("[data-pub-download-audit-html]").click()
        audit_html_path = tmp_path / "eol_audit.html"
        dl_html_info.value.save_as(str(audit_html_path))
        audit_html = audit_html_path.read_text(encoding="utf-8")
        assert "Microsoft Publisher Oct 2026 EOL Migration Audit Report" in audit_html
        for fp in five_pubs:
            assert fp.name in audit_html
        assert "Valid .pub OLE2" in audit_html
        assert "VergeDocs" in audit_html

        # Also verify free CSV inventory has all 5 rows
        with page.expect_download() as dl_csv_info:
            page.locator("[data-pub-download-audit-csv]").click()
        audit_csv_path = tmp_path / "eol_audit.csv"
        dl_csv_info.value.save_as(str(audit_csv_path))
        csv_rows = list(csv.DictReader(io.StringIO(audit_csv_path.read_text(encoding="utf-8"))))
        assert len(csv_rows) == 5
        assert {r["relative_path"] for r in csv_rows} == {fp.name for fp in five_pubs}

        # 3. Free Trial PDF export strictly capped at 3 files (blocks >3-file bulk ZIP!)
        with page.expect_download() as dl_trial_info:
            page.locator("[data-pub-convert-btn]").click()
        trial_zip_path = tmp_path / "trial_pdfs.zip"
        dl_trial_info.value.save_as(str(trial_zip_path))
        with zipfile.ZipFile(trial_zip_path, "r") as zf:
            assert zf.testzip() is None
            pdf_members = [n for n in zf.namelist() if n.endswith(".pdf")]
            assert len(pdf_members) == 3, f"Expected free trial cap of 3 PDFs, got {pdf_members}"
            assert "newsletter_04.pdf" not in pdf_members
            assert "calendar_05.pdf" not in pdf_members
            _assert_valid_pdf_14(zf.read("bulletin_01.pdf"), 'Autumn "Community" Bulletin -- Oct 2026')

        page.locator("[data-pub-export-notice]").get_by_role("button", name="Unlock All 5 Files ($49)").click()
        assert "5 valid .pub files" in page.locator("[data-modal-meta]").inner_text()
        page.locator(".vd-modal-close").click()

        # 4. Reject tampered / wrong-product (vd_1099_v1) / expired tokens
        page.locator("[data-pub-license-details] summary").click()
        for label, bad_token, expected_substr in [
            ("tampered_sig", tampered_sig, "failed"),
            ("tampered_payload", tampered_payload, "failed"),
            ("wrong_product_1099", wrong_product_1099.token, "vd_pub_v1"),
            ("expired", expired_token, "expired"),
        ]:
            page.evaluate(
                "() => { const el = document.querySelector('[data-pub-license-msg]'); if (el) { el.className = 'vd-w1-lic-msg'; el.textContent = ''; } }"
            )
            page.locator("[data-pub-license-input]").fill(bad_token)
            page.locator("[data-pub-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-pub-license-msg]')?.classList.contains('vd-w1-lic-msg--fail')"
            )
            msg = page.locator("[data-pub-license-msg]").inner_text().lower()
            assert expected_substr in msg, f"{label}: expected {expected_substr!r} in {msg!r}"
            assert banner.get_attribute("data-license-state") == "trial"
            assert page.locator('[data-pub-format="docx"].is-locked-cta').is_enabled()

        # 5. Unlock with real Ed25519-signed vd_pub_v1 (pub_rescue_solo) token!
        page.locator("[data-pub-license-input]").fill(valid_solo.token)
        page.locator("[data-pub-license-apply]").click()
        page.wait_for_function(
            "() => document.querySelector('[data-pub-license-banner]')?.getAttribute('data-license-state') === 'licensed'"
        )
        assert "St. Jude Community Archive" in banner.inner_text()
        assert "Solo" in banner.inner_text()
        assert page.locator('[data-pub-format="docx"]').is_enabled()
        assert page.locator('[data-pub-format="pptx"]').is_enabled()
        assert page.locator('[data-pub-format="all"]').is_enabled()
        assert page.evaluate("() => localStorage.getItem('vergedocs_pub_license_v1')") == valid_solo.token

        # 6. Convert all 5 .pub files -> PDF batch ZIP
        page.locator('[data-pub-format="pdf"]').click()
        with page.expect_download() as dl_pdf_zip:
            page.locator("[data-pub-convert-btn]").click()
        pdf_zip_path = tmp_path / "all5_pdf.zip"
        dl_pdf_zip.value.save_as(str(pdf_zip_path))
        with zipfile.ZipFile(pdf_zip_path, "r") as zf:
            assert zf.testzip() is None
            pdf_names = sorted(n for n in zf.namelist() if n.endswith(".pdf"))
            assert pdf_names == [
                "brochure_02.pdf",
                "bulletin_01.pdf",
                "calendar_05.pdf",
                "flyer_03.pdf",
                "newsletter_04.pdf",
            ]
            for name in pdf_names:
                _assert_valid_pdf_14(zf.read(name), "VergeDocs Publisher Rescue")
            _assert_valid_pdf_14(zf.read("bulletin_01.pdf"), 'Autumn "Community" Bulletin -- Oct 2026')

        # 7. Convert all 5 .pub files -> DOCX batch ZIP
        page.locator('[data-pub-format="docx"]').click()
        with page.expect_download() as dl_docx_zip:
            page.locator("[data-pub-convert-btn]").click()
        docx_zip_path = tmp_path / "all5_docx.zip"
        dl_docx_zip.value.save_as(str(docx_zip_path))
        with zipfile.ZipFile(docx_zip_path, "r") as zf:
            assert zf.testzip() is None
            docx_names = sorted(n for n in zf.namelist() if n.endswith(".docx"))
            assert len(docx_names) == 5
            for name in docx_names:
                _assert_valid_docx_bytes(zf.read(name), "legacy Microsoft Publisher archive rescued 100% offline")

        # 8. Convert all 5 .pub files -> PPTX batch ZIP
        page.locator('[data-pub-format="pptx"]').click()
        with page.expect_download() as dl_pptx_zip:
            page.locator("[data-pub-convert-btn]").click()
        pptx_zip_path = tmp_path / "all5_pptx.zip"
        dl_pptx_zip.value.save_as(str(pptx_zip_path))
        with zipfile.ZipFile(pptx_zip_path, "r") as zf:
            assert zf.testzip() is None
            pptx_names = sorted(n for n in zf.namelist() if n.endswith(".pptx"))
            assert len(pptx_names) == 5
            for name in pptx_names:
                _assert_valid_pptx_bytes(zf.read(name), "legacy Microsoft Publisher archive rescued 100% offline")

        # 9. Convert all 5 .pub files -> All 3 Formats (PDF + DOCX + PPTX + audit reports) in 1 ZIP
        page.locator('[data-pub-format="all"]').click()
        with page.expect_download() as dl_all_zip:
            page.locator("[data-pub-convert-btn]").click()
        all_zip_path = tmp_path / "all5_all3.zip"
        dl_all_zip.value.save_as(str(all_zip_path))
        with zipfile.ZipFile(all_zip_path, "r") as zf:
            assert zf.testzip() is None
            names = set(zf.namelist())
            assert sum(1 for n in names if n.endswith(".pdf")) == 5
            assert sum(1 for n in names if n.endswith(".docx")) == 5
            assert sum(1 for n in names if n.endswith(".pptx")) == 5
            assert "migration-audit-report.csv" in names
            assert "migration-audit-report.html" in names

        # 10. Verify 0 external requests & 0 post-load network calls!
        non_blob_after_load = [u for u in all_requests[requests_after_load:] if not u.startswith("blob:")]
        assert non_blob_after_load == [], f"Unexpected post-load network calls: {non_blob_after_load}"
        assert external_requests == [], f"External network requests detected: {external_requests}"

        # 11. Verify localStorage persistence across reload & clean Remove Key revocation
        page.reload(wait_until="networkidle")
        page.wait_for_function(
            "() => document.querySelector('[data-pub-license-banner]')?.getAttribute('data-license-state') === 'licensed'"
        )
        page.locator("[data-pub-license-clear]").click()
        assert banner.get_attribute("data-license-state") == "trial"
        assert page.locator('[data-pub-format="docx"].is-locked-cta').is_enabled()
        assert page.locator('[data-pub-format="pptx"].is-locked-cta').is_enabled()
        assert page.evaluate("() => localStorage.getItem('vergedocs_pub_license_v1')") is None

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
        browser.close()


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_publisher_rescue_responsive_visual_qa(width: int, height: int):
    """Verify Desktop (1280x800) and Mobile (390x844) render cleanly with 0 console errors,
    0px horizontal overflow, and intact checkout/EXE/guarantee elements.
    """
    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{srv.base_url}/tools/publisher-rescue/", wait_until="networkidle")

        # Sample 5-file archive hydrated automatically on load
        assert page.locator("[data-pub-inventory-tbody] tr").count() == 5

        # Verify preserved checkout slots, v1.0.0 .exe link, and 30-day guarantee
        assert page.locator("[data-checkout-slot]").count() == 6
        assert page.locator('a[href*="VergeDocs-PublisherRescue-1.0.0-win64.exe"]').count() >= 1
        assert "30-Day Money-Back Guarantee" in page.content()

        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"Horizontal overflow detected at {width}x{height}: {overflow}px"

        # Expand collapsible license drawer and re-check 0px overflow
        page.locator("[data-pub-license-details] summary").click()
        overflow_open = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow_open <= 0, f"Horizontal overflow with license bar open at {width}x{height}: {overflow_open}px"

        assert console_errors == [], f"Console errors at {width}x{height}: {console_errors}"
        assert page_errors == [], f"Page errors at {width}x{height}: {page_errors}"
        browser.close()


def test_codex_f_honest_fidelity_unicode_repeated_headings_image_only_race_limits_and_webcrypto(tmp_path: Path):
    """Regression suite for Codex Findings #5, #8, #9, #24, #31, #33 on /tools/publisher-rescue/."""
    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()

        # ------------------------------------------------------------------
        # A. Honest Browser vs. Desktop Fidelity Labeling (#8 & #31)
        #    + Unicode BMP, Repeated Headings, Short Labels, Image-Only (#9)
        #    + Classic ZIP Limits & Volume Auto-Split (#33)
        # ------------------------------------------------------------------
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.goto(f"{srv.base_url}/tools/publisher-rescue/", wait_until="networkidle")

        fidelity_text = page.locator("[data-pub-fidelity-compare]").inner_text()
        assert "Browser Inventory & Text Recovery" in fidelity_text
        assert "Desktop Fixed-Layout Archival Conversion" in fidelity_text
        assert "3 browser text-recovery PDFs per batch" in fidelity_text
        assert "Does NOT render:" in fidelity_text
        assert "Recover Text" in page.locator("[data-pub-convert-btn]").inner_text()
        assert "Text PDF" in page.locator('[data-pub-format="pdf"]').inner_text()

        # Verify #9: repeated headings in document order, short headings (>=2 chars),
        # full Unicode BMP (Cyrillic, Greek, CJK), PDF fallback notice, and image-only detection.
        unicode_and_image_res = page.evaluate(
            """() => {
                const eng = window.VergeDocsPubEngine;
                const storyLines = [
                    "Q1",
                    "Quarterly Financial Summary",
                    "FAQ",
                    "Объявление сообщества для всех участников",
                    "Ελληνικό ενημερωτικό δελτίο",
                    "総務部お知らせと年間予定",
                    "Quarterly Financial Summary"
                ];
                const pubBytes = eng.buildSyntheticOle2([
                    { name: "Quill", data: eng.encodeUtf16LeBytes(storyLines.join("\\r\\n")) },
                    { name: "EscherStm", data: new Uint8Array([1, 2, 3, 4]) },
                    { name: "CompObj", data: new TextEncoder().encode("Microsoft Publisher 16.0 Document") }
                ]);
                const doc = eng.inspectPubFileBytes(pubBytes, "intl_report.pub");
                const pdfBytes = Array.from(eng.buildPdfBytes(doc));
                const docxBytes = Array.from(eng.buildDocxBytes(doc));
                const pptxBytes = Array.from(eng.buildPptxBytes(doc));

                // Image-only .pub (valid OLE2 with Escher + PNG, zero text runs)
                const pngHdr = new Uint8Array([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
                const imgOnlyBytes = eng.buildSyntheticOle2([
                    { name: "Quill", data: new Uint8Array(64) },
                    { name: "EscherStm", data: new Uint8Array([9, 8, 7, 6]) },
                    { name: "EscherDelayStm", data: pngHdr },
                    { name: "CompObj", data: new TextEncoder().encode("Microsoft Publisher 16.0 Document") }
                ]);
                const imgDoc = eng.inspectPubFileBytes(imgOnlyBytes, "scanned_poster.pub");

                // Classic PKZIP limit enforcement & multi-volume auto-split (#33)
                const splitEntries = [];
                for (let i = 0; i < 10; i++) {
                    splitEntries.push({ name: `doc_${i + 1}.txt`, data: new TextEncoder().encode(`payload ${i + 1}`) });
                }
                const volumePlan = eng.buildPkzipVolumes(splitEntries, { maxEntries: 4 });
                const volumes = Array.isArray(volumePlan) ? volumePlan : volumePlan.volumes;
                let overLimitErr = "";
                try {
                    const fakeHuge = new Array(65536);
                    eng.buildPkzip(fakeHuge);
                } catch (err) {
                    overLimitErr = String(err && err.message ? err.message : err);
                }

                return {
                    paragraphs: doc.paragraphs,
                    nonLatinDetected: doc.nonLatinDetected,
                    nonLatinScripts: doc.nonLatinScripts,
                    imageOnly: imgDoc.image_only_detected,
                    imgReadiness: imgDoc.migrationReadiness,
                    imgTotalMedia: imgDoc.totalMedia,
                    pdfBytes,
                    docxBytes,
                    pptxBytes,
                    volumeCounts: volumes.map(v => v.entryCount),
                    volumeTotals: volumes.map(v => v.totalVolumes),
                    firstVolBytes: Array.from(typeof volumes[0].buildBytes === "function" ? volumes[0].buildBytes() : volumes[0].bytes),
                    overLimitErr
                };
            }"""
        )

        paras = unicode_and_image_res["paragraphs"]
        assert paras.count("Quarterly Financial Summary") == 2, f"Repeated heading dropped: {paras}"
        assert paras.index("Q1") < paras.index("FAQ")
        assert "Объявление сообщества для всех участников" in paras
        assert "Ελληνικό ενημερωτικό δελτίο" in paras
        assert "総務部お知らせと年間予定" in paras
        assert unicode_and_image_res["nonLatinDetected"] is True
        assert {"Cyrillic", "Greek", "CJK"}.issubset(set(unicode_and_image_res["nonLatinScripts"]))

        # Verify PDF fallback reports Unicode cleanly without raw '????' garbling
        pdf_bytes = bytes(unicode_and_image_res["pdfBytes"])
        _assert_valid_pdf_14(pdf_bytes, "WINANSI TRANSLITERATION WARNING")
        assert b"?????" not in pdf_bytes

        # Verify DOCX & PPTX preserve 100% lossless UTF-8 Unicode + repeated headings
        _assert_valid_docx_bytes(bytes(unicode_and_image_res["docxBytes"]), "Объявление сообщества для всех участников")
        _assert_valid_docx_bytes(bytes(unicode_and_image_res["docxBytes"]), "総務部お知らせと年間予定")
        _assert_valid_pptx_bytes(bytes(unicode_and_image_res["pptxBytes"]), "Ελληνικό ενημερωτικό δελτίο")

        # Verify image-only detection flags Desktop requirement explicitly
        assert unicode_and_image_res["imageOnly"] is True
        assert unicode_and_image_res["imgTotalMedia"] == 1
        assert "Desktop" in unicode_and_image_res["imgReadiness"]

        # Verify classic ZIP limit guard & multi-volume auto-split (#33)
        assert "65535" in unicode_and_image_res["overLimitErr"]
        assert unicode_and_image_res["volumeCounts"] == [4, 4, 2]
        assert unicode_and_image_res["volumeTotals"] == [3, 3, 3]
        with zipfile.ZipFile(io.BytesIO(bytes(unicode_and_image_res["firstVolBytes"])), "r") as zf:
            assert zf.testzip() is None
            assert zf.namelist() == ["doc_1.txt", "doc_2.txt", "doc_3.txt", "doc_4.txt"]

        # ------------------------------------------------------------------
        # B. Request-ID Race Protection (#5): slow Client A vs fast Client B
        # ------------------------------------------------------------------
        client_a = tmp_path / "client_a_slow.pub"
        client_b = tmp_path / "client_b_fast.pub"
        client_a.write_bytes(
            _build_ole2_bytes(
                [
                    ("Quill", "Client Alpha Confidential Bulletin".encode("utf-16-le")),
                    ("EscherStm", b"ESCHER"),
                ]
            )
        )
        client_b.write_bytes(
            _build_ole2_bytes(
                [
                    ("Quill", "Client Beta Final Newsletter".encode("utf-16-le")),
                    ("EscherStm", b"ESCHER"),
                ]
            )
        )

        # Delay ONLY client_a_slow.pub reads by 350ms so fast client_b_fast.pub finishes first
        page.evaluate(
            """() => {
                const origRead = FileReader.prototype.readAsArrayBuffer;
                FileReader.prototype.readAsArrayBuffer = function(file) {
                    if (file && file.name === "client_a_slow.pub") {
                        const self = this;
                        setTimeout(() => origRead.call(self, file), 350);
                        return;
                    }
                    return origRead.call(this, file);
                };
            }"""
        )

        page.locator("[data-pub-files]").set_input_files(str(client_a))
        # Immediately cleared & downloads disabled while Client A is reading
        assert page.locator("[data-pub-convert-btn]").is_disabled()
        assert page.locator("[data-pub-download-audit-html]").is_disabled()

        # Select Client B BEFORE Client A resolves
        page.locator("[data-pub-files]").set_input_files(str(client_b))
        page.wait_for_function(
            "() => (document.querySelector('[data-pub-inventory-tbody]')?.textContent || '').includes('client_b_fast.pub')"
        )
        # Wait past Client A's 350ms delayed callback to ensure stale request is discarded
        page.wait_for_timeout(500)
        inv_text = page.locator("[data-pub-inventory-tbody]").inner_text()
        assert "client_b_fast.pub" in inv_text
        assert "client_a_slow.pub" not in inv_text

        # ------------------------------------------------------------------
        # B2. Browser Safety Ceiling (#33): > 2,000 files or > 512 MB blocked cleanly
        # ------------------------------------------------------------------
        over_cap_notice = page.evaluate(
            """() => {
                const input = document.querySelector('[data-pub-files]');
                const fakeFiles = [];
                for (let i = 0; i < 2001; i++) {
                    fakeFiles.push(new File([new Uint8Array(8)], `bulk_${i}.pub`));
                }
                Object.defineProperty(input, 'files', { configurable: true, value: fakeFiles });
                input.dispatchEvent(new Event('change', { bubbles: true }));
                return {
                    notice: (document.querySelector('[data-pub-export-notice]')?.textContent || ''),
                    convertDisabled: document.querySelector('[data-pub-convert-btn]')?.disabled,
                    auditDisabled: document.querySelector('[data-pub-download-audit-html]')?.disabled
                };
            }"""
        )
        assert "exceeds safe browser RAM limits" in over_cap_notice["notice"]
        assert "Desktop" in over_cap_notice["notice"]
        assert over_cap_notice["convertDisabled"] is True
        assert over_cap_notice["auditDisabled"] is True

        assert console_errors == []
        assert page_errors == []
        page.close()

        # ------------------------------------------------------------------
        # C. Live Chrome 137+ Ed25519 WebCrypto Probe (#24)
        # ------------------------------------------------------------------
        old_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        old_page = old_ctx.new_page()
        old_page.add_init_script(
            """(function () {
                const proto = window.SubtleCrypto && window.SubtleCrypto.prototype;
                if (proto) {
                    const origImport = proto.importKey;
                    Object.defineProperty(proto, "importKey", {
                        configurable: true,
                        writable: true,
                        value: function(fmt, keyData, algo, extractable, usages) {
                            const name = typeof algo === "string" ? algo : (algo && algo.name);
                            if (name === "Ed25519") {
                                return Promise.reject(new DOMException("Algorithm: Unrecognized name", "NotSupportedError"));
                            }
                            return origImport.apply(this, arguments);
                        }
                    });
                }
            })();"""
        )
        old_page.goto(f"{srv.base_url}/tools/publisher-rescue/", wait_until="networkidle")
        notice = old_page.locator("[data-pub-webcrypto-notice]")
        notice.wait_for(state="visible")
        notice_text = notice.inner_text()
        assert "Chrome 137+" in notice_text
        assert "Edge 137+" in notice_text
        assert "Firefox 129+" in notice_text
        assert "Safari 17+" in notice_text
        assert notice.locator('a[href*="VergeDocs-PublisherRescue-1.0.0-win64.exe"]').count() == 1
        old_ctx.close()
        browser.close()
