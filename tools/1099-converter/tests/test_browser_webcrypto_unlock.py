"""End-to-End Playwright + WebCrypto Ed25519 Offline Unlock Tests for /tools/1099-converter/.

Verifies:
  1. Production Ed25519 public key parity across wave1-tools.js, billing-server/license_issuer.py,
     and tools/1099-converter/license_gate.py, plus strict rejection of untrusted signatures on
     unmodified production assets.
  2. Free Browser Preview protection: caps preview table & CSV at 3 masked payees (***-**-XXXX /
     **-***XXXX) and strictly blocks 100-row ZIP export.
  3. Tampered signatures, tampered payloads, wrong-product tokens, and expired tokens are strictly
     rejected via browser native WebCrypto Ed25519.
  4. A real Ed25519-signed vd_1099_v1 token issued by billing-server/license_issuer.py unlocks:
     - Unlimited unmasked Pub. 5717 IRIS CSV (with leading zeros, Entity vs. Individual name
       splitting, Foreign Country Indicator, 1099-K Filer/Payment indicators, and blank "" unused boxes)
     - Real downloadable PKZIP 2.0 archive (zipfile.ZipFile + testzip() verified) strictly bucketed
       into <=100-row CSVs by (tax_year, payer_tin, form_type) + batch_manifest.json
     - Zero outbound network requests (0 external requests; 0 requests during unlock/export)
     - localStorage persistence across reload + clean Remove Key revocation.
  5. Desktop (1280x800) and Mobile (390x844) layout QA: 0 console errors, 0 page errors, 0px overflow.
"""

from __future__ import annotations

import base64
import csv
import functools
import http.server
import io
import json
import socketserver
import sys
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"
BILLING_DIR = REPO_ROOT / "billing-server"
CONVERTER_DIR = REPO_ROOT / "tools" / "1099-converter"

if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))
if str(CONVERTER_DIR) not in sys.path:
    sys.path.insert(0, str(CONVERTER_DIR))

from license_gate import DEFAULT_PUBLIC_KEY_B64URL, issue_license  # noqa: E402
from license_issuer import (  # noqa: E402
    PRODUCTION_PUBLIC_KEY_B64URL,
    LicenseIssuer,
    generate_keypair,
)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


class _LocalSiteServer:
    """Ephemeral 127.0.0.1 HTTP server serving C:\\work\\vergedocs\\site (WebCrypto secure context)."""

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


def _make_fixed_rec(placements: list[tuple[int, int, str, str, bool]]) -> str:
    buf = [" "] * 750
    for pos1, width, val, pad, right in placements:
        s = str(val)
        s = s.rjust(width, pad) if right else s.ljust(width, pad)
        s = s[:width]
        buf[pos1 - 1 : pos1 - 1 + width] = list(s)
    return "".join(buf)


def _build_multi_payer_135_fire() -> str:
    """Build a valid 750-byte Pub. 1220 FIRE file with 135 payees across 2 payers & 2 forms:
    - Payer 1 (EIN 012345678, leading zero!): 105 x 1099-NEC payees -> 2 IRIS batches (100 + 5)
    - Payer 2 (EIN 223456789): 30 x 1099-K payees -> 1 IRIS batch (30) with Filer/Payment indicators
    """
    records: list[str] = []
    seq = 1

    # T-Record
    records.append(
        _make_fixed_rec(
            [
                (1, 1, "T", " ", False),
                (2, 4, "2026", " ", False),
                (7, 9, "012345678", " ", False),
                (16, 5, "9Z401", " ", False),
                (30, 40, "BEACON HILL PAYROLL LLC", " ", False),
                (110, 40, "BEACON HILL PAYROLL LLC", " ", False),
                (190, 40, "100 FEDERAL ST", " ", False),
                (230, 40, "BOSTON", " ", False),
                (270, 2, "MA", " ", False),
                (272, 9, "02110", " ", False),
                (296, 8, "135", "0", True),
                (500, 8, str(seq), "0", True),
            ]
        )
    )
    seq += 1

    # --- Payer 1: 105 x 1099-NEC ---
    records.append(
        _make_fixed_rec(
            [
                (1, 1, "A", " ", False),
                (2, 4, "2026", " ", False),
                (12, 9, "012345678", " ", False),
                (21, 4, "BEAC", " ", False),
                (26, 2, "NE", " ", False),
                (28, 18, "14", " ", False),
                (53, 40, "BEACON HILL PAYROLL LLC", " ", False),
                (134, 40, "100 FEDERAL ST", " ", False),
                (174, 40, "BOSTON", " ", False),
                (214, 2, "MA", " ", False),
                (216, 9, "02110", " ", False),
                (225, 15, "6175550101", " ", False),
                (500, 8, str(seq), "0", True),
            ]
        )
    )
    seq += 1

    p1_box1_sum = 0
    p1_box4_sum = 0
    for i in range(1, 106):
        amt1 = 100000 + i * 100  # $1,001.00 .. $1,105.00
        amt4 = 5000 if i == 1 else 0
        p1_box1_sum += amt1
        p1_box4_sum += amt4

        if i == 1:
            # Individual SSN with leading zeros, middle initial + suffix, leading-zero ZIP & acct
            tin_type = "2"
            tin = "001234567"
            name1 = "ELENA M VANCE JR"
            foreign_ind = " "
            state = "MA"
            zip_code = "02138"
            acct = "00042"
        elif i == 2:
            # Foreign entity payee
            tin_type = "1"
            tin = "981234567"
            name1 = "NORTHBRIDGE DESIGN LTD"
            foreign_ind = "1"
            state = "  "
            zip_code = "M5V2T6"
            acct = "FOR-002"
        else:
            tin_type = "1"
            tin = f"20{i:07d}"
            name1 = f"VENDOR CONTRACTING {i:03d} LLC"
            foreign_ind = " "
            state = "NJ"
            zip_code = "07030"
            acct = f"00{i:04d}"

        records.append(
            _make_fixed_rec(
                [
                    (1, 1, "B", " ", False),
                    (2, 4, "2026", " ", False),
                    (7, 4, "VEND", " ", False),
                    (11, 1, tin_type, " ", False),
                    (12, 9, tin, " ", False),
                    (21, 20, acct, " ", False),
                    (55, 12, str(amt1), "0", True),
                    (91, 12, str(amt4), "0", True),
                    (287, 1, foreign_ind, " ", False),
                    (288, 40, name1, " ", False),
                    (368, 40, f"{i} HARBOR AVE", " ", False),
                    (448, 40, "CAMBRIDGE", " ", False),
                    (488, 2, state, " ", False),
                    (490, 9, zip_code, " ", False),
                    (500, 8, str(seq), "0", True),
                ]
            )
        )
        seq += 1

    # C-Record for Payer 1
    records.append(
        _make_fixed_rec(
            [
                (1, 1, "C", " ", False),
                (2, 8, "105", "0", True),
                (16, 18, str(p1_box1_sum), "0", True),
                (70, 18, str(p1_box4_sum), "0", True),
                (500, 8, str(seq), "0", True),
            ]
        )
    )
    seq += 1

    # --- Payer 2: 30 x 1099-K ---
    records.append(
        _make_fixed_rec(
            [
                (1, 1, "A", " ", False),
                (2, 4, "2026", " ", False),
                (12, 9, "223456789", " ", False),
                (21, 4, "SETT", " ", False),
                (26, 2, "MC", " ", False),
                (28, 18, "15", " ", False),
                (53, 40, "SETTLEMENT RAILWAYS INC", " ", False),
                (134, 40, "500 MARKET ST", " ", False),
                (174, 40, "NEWARK", " ", False),
                (214, 2, "NJ", " ", False),
                (216, 9, "07102", " ", False),
                (500, 8, str(seq), "0", True),
            ]
        )
    )
    seq += 1

    p2_box1_sum = 0
    p2_box5a_sum = 0
    for j in range(1, 31):
        gross = 250000 + j * 500
        jan = 25000
        p2_box1_sum += gross
        p2_box5a_sum += jan
        records.append(
            _make_fixed_rec(
                [
                    (1, 1, "B", " ", False),
                    (2, 4, "2026", " ", False),
                    (7, 4, "MERC", " ", False),
                    (11, 1, "1", " ", False),
                    (12, 9, f"30{j:07d}", " ", False),
                    (21, 20, f"MCH-{j:04d}", " ", False),
                    (55, 12, str(gross), "0", True),   # Code 1 -> Box 1a
                    (103, 12, str(jan), "0", True),    # Code 5 -> Box 5a January
                    (288, 40, f"MERCHANT STORE {j:02d} INC", " ", False),
                    (368, 40, f"{j} COMMERCE WAY", " ", False),
                    (448, 40, "NEWARK", " ", False),
                    (488, 2, "NJ", " ", False),
                    (490, 9, "07102", " ", False),
                    (500, 8, str(seq), "0", True),
                    (547, 1, "1", " ", False),         # 1099-K Filer Type Indicator
                    (548, 1, "2", " ", False),         # 1099-K Payment Type Indicator
                ]
            )
        )
        seq += 1

    # C-Record for Payer 2 (Code 1 at pos 16..33, Code 5 at pos 16 + 4*18 = 88..105)
    records.append(
        _make_fixed_rec(
            [
                (1, 1, "C", " ", False),
                (2, 8, "30", "0", True),
                (16, 18, str(p2_box1_sum), "0", True),
                (88, 18, str(p2_box5a_sum), "0", True),
                (500, 8, str(seq), "0", True),
            ]
        )
    )
    seq += 1

    # F-Record
    records.append(
        _make_fixed_rec(
            [
                (1, 1, "F", " ", False),
                (2, 8, "2", "0", True),
                (50, 8, "135", "0", True),
                (500, 8, str(seq), "0", True),
            ]
        )
    )

    return "\r\n".join(records) + "\r\n"


def test_production_pubkey_parity_and_untrusted_rejection():
    """Verify exact unified production Ed25519 key is embedded and rejects untrusted signers."""
    js_text = (SITE_DIR / "assets" / "wave1-tools.js").read_text(encoding="utf-8")
    assert PRODUCTION_PUBLIC_KEY_B64URL == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    assert DEFAULT_PUBLIC_KEY_B64URL == PRODUCTION_PUBLIC_KEY_B64URL
    assert f'LICENSE_1099_PUBLIC_KEY_B64URL = "{PRODUCTION_PUBLIC_KEY_B64URL}"' in js_text

    # Generate an untrusted keypair and verify the unmodified production page strictly rejects it
    untrusted_priv, _ = generate_keypair()
    untrusted_issuer = LicenseIssuer(untrusted_priv)
    untrusted_token = untrusted_issuer.issue("fire_1099_standard", org="Untrusted Co").token

    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        console_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.goto(f"{srv.base_url}/tools/1099-converter/", wait_until="networkidle")

        page.locator("[data-w1-license-details] summary").click()
        page.locator("[data-w1-license-input]").fill(untrusted_token)
        page.locator("[data-w1-license-apply]").click()

        page.wait_for_function(
            "() => (document.querySelector('[data-w1-license-msg]')?.textContent || '').includes('failed')"
        )
        assert page.locator("[data-w1-license-banner]").get_attribute("data-license-state") == "preview"
        assert page.locator("[data-w1-download-zip].is-locked-cta").is_enabled()
        assert console_errors == []
        browser.close()


def test_browser_webcrypto_ed25519_unlock_and_zip_e2e(tmp_path: Path):
    """Full Playwright E2E test of Free Preview cap, tampered rejection, Ed25519 unlock,
    Pub. 5717 unmasked CSV, 100-row multi-payer/multi-form ZIP, and 0 external requests.
    """
    priv_pem, _ = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    valid_firm = issuer.issue(
        "fire_1099_firm",
        org="Beacon Hill CPA LLP",
        email="ops@beaconhill.example",
    )
    wrong_product = issuer.issue("pub_rescue_solo", org="Beacon Hill CPA LLP")

    # Build an expired vd_1099_v1 token signed by the same test key
    now = datetime.now(timezone.utc)
    expired_token = issue_license(
        priv_pem,
        org="Expired CPA LLP",
        tier="standard",
        issued_at=now - timedelta(days=30),
        expires_at=now - timedelta(days=1),
    )

    # Tampered signature (flip a byte-bearing character inside the 64-byte Ed25519 signature)
    t_parts = valid_firm.token.split(".")
    flipped = "A" if t_parts[2][10] != "A" else "B"
    tampered_sig_token = f"{t_parts[0]}.{t_parts[1]}.{t_parts[2][:10]}{flipped}{t_parts[2][11:]}"

    # Tampered payload (keep original signature, mutate org inside payload)
    pad = "=" * ((4 - len(t_parts[1]) % 4) % 4)
    payload_obj = json.loads(base64.urlsafe_b64decode(t_parts[1] + pad).decode("utf-8"))
    payload_obj["org"] = "Forged Org LLC"
    forged_payload_b64 = (
        base64.urlsafe_b64encode(
            json.dumps(payload_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        .rstrip(b"=")
        .decode("ascii")
    )
    tampered_payload_token = f"{t_parts[0]}.{forged_payload_b64}.{t_parts[2]}"

    orig_js = (SITE_DIR / "assets" / "wave1-tools.js").read_text(encoding="utf-8")
    test_js = orig_js.replace(
        f'LICENSE_1099_PUBLIC_KEY_B64URL = "{PRODUCTION_PUBLIC_KEY_B64URL}"',
        f'LICENSE_1099_PUBLIC_KEY_B64URL = "{issuer.public_key_b64url}"',
        1,
    )
    assert test_js != orig_js

    fire_135_path = tmp_path / "ty2026_multi_135.txt"
    fire_135_path.write_text(_build_multi_payer_135_fire(), encoding="latin-1", newline="")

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
            "**/assets/wave1-tools.js",
            lambda route: route.fulfill(
                status=200,
                content_type="application/javascript; charset=utf-8",
                body=test_js,
            ),
        )

        page.goto(f"{srv.base_url}/tools/1099-converter/", wait_until="networkidle")
        requests_after_load = len(all_requests)

        # --- (a) Free Browser Preview: strictly 3 masked payees + ZIP blocked ---
        banner = page.locator("[data-w1-license-banner]")
        assert banner.get_attribute("data-license-state") == "preview"
        assert "Free Browser Preview (3 masked payees)" in banner.inner_text()
        assert page.locator("[data-w1-tbody] tr").count() == 3
        tbody_text = page.locator("[data-w1-tbody]").inner_text()
        assert "***-**-8842" in tbody_text
        assert "990014821" not in tbody_text
        assert "800128842" not in tbody_text
        assert page.locator("[data-w1-download-zip].is-locked-cta").is_enabled()
        page.locator("[data-w1-download-zip]").click()
        meta = page.locator("[data-modal-meta]").inner_text()
        assert "Standard" in meta and "$49" in meta and "12 payees" in meta
        page.locator(".vd-modal-close").click()

        with page.expect_download() as dl_preview_info:
            page.locator("[data-w1-download-csv]").click()
        preview_csv_path = tmp_path / "preview.csv"
        dl_preview_info.value.save_as(str(preview_csv_path))
        preview_csv_text = preview_csv_path.read_text(encoding="utf-8")
        preview_rows = list(csv.DictReader(io.StringIO(preview_csv_text)))
        assert len(preview_rows) == 3, f"Expected 3 capped preview rows, got {len(preview_rows)}"
        assert len(preview_rows[0].keys()) == 54, "Expected exact 54-column IRS 1099-NEC CSV template"
        assert preview_rows[0]["Recipient Taxpayer ID Number"] == "**-***4821"
        assert preview_rows[1]["Recipient Taxpayer ID Number"] == "***-**-8842"
        assert "990014821" not in preview_csv_text
        assert "800128842" not in preview_csv_text

        # --- (c) Tampered / Forged / Wrong-Product / Expired Keys Strictly Rejected ---
        page.locator("[data-w1-license-details] summary").click()
        for label, bad_token, expected_substr in [
            ("tampered_sig", tampered_sig_token, "failed"),
            ("tampered_payload", tampered_payload_token, "failed"),
            ("wrong_product", wrong_product.token, "vd_1099_v1"),
            ("expired", expired_token, "expired"),
        ]:
            page.evaluate("() => { const el = document.querySelector('[data-w1-license-msg]'); if (el) { el.className = 'vd-w1-lic-msg'; el.textContent = ''; } }")
            page.locator("[data-w1-license-input]").fill(bad_token)
            page.locator("[data-w1-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-w1-license-msg]')?.classList.contains('vd-w1-lic-msg--fail')"
            )
            msg_text = page.locator("[data-w1-license-msg]").inner_text().lower()
            assert expected_substr in msg_text, f"{label}: expected {expected_substr!r} in {msg_text!r}"
            assert banner.get_attribute("data-license-state") == "preview", f"{label} should stay locked"
            assert page.locator("[data-w1-download-zip].is-locked-cta").is_enabled()

        # --- (b) Valid Ed25519 Token Unlocks License State, Gated on Audit Pass ---
        page.locator("[data-w1-license-input]").fill(valid_firm.token)
        page.locator("[data-w1-license-apply]").click()
        page.wait_for_function(
            "() => document.querySelector('[data-w1-license-banner]')?.getAttribute('data-license-state') === 'licensed'"
        )
        assert "Beacon Hill CPA LLP" in banner.inner_text()
        assert "Practice" in banner.inner_text()
        # Built-in sample intentionally has 2 pre-flight errors -> filing CSV & ZIP MUST stay gated/blocked!
        assert page.locator("[data-w1-download-csv]").is_disabled()
        assert page.locator("[data-w1-download-zip]").is_disabled()
        assert page.locator("[data-w1-license-clear]").is_visible()
        assert page.evaluate("() => localStorage.getItem('vergedocs_1099_license_v1')") == valid_firm.token

        # Upload clean 135-payee multi-payer/multi-form FIRE file locally -> held until operator confirms ambiguities!
        page.locator("[data-w1-file]").set_input_files(str(fire_135_path))
        page.wait_for_function(
            "() => (document.querySelector('[data-w1-kpis]')?.textContent || '').includes('135 Payees')"
        )
        assert "3 Batches" in page.locator("[data-w1-kpis]").inner_text()
        assert "001234567" in page.locator("[data-w1-tbody]").inner_text()
        # Codex #20: Ambiguous payer TIN / comma-free individual name holds filing export until confirmed
        assert page.locator("[data-w1-download-csv]").is_disabled()
        assert page.locator("[data-w1-download-zip]").is_disabled()
        page.locator("[data-w1-confirm-ambiguity]").check()
        # Codex #3: Mixed 1099-NEC + 1099-K file MUST keep single-file portal CSV disabled & route to Per-Form Portal Batch ZIP!
        assert page.locator("[data-w1-download-csv]").is_disabled()
        assert "Mixed Forms" in page.locator("[data-w1-download-csv]").inner_text()
        assert page.locator("[data-w1-download-zip]").is_enabled()

        # Download real 100-row IRIS Portal ZIP archive and verify with zipfile.ZipFile
        with page.expect_download() as dl_zip_info:
            page.locator("[data-w1-download-zip]").click()
        zip_path = tmp_path / "iris_batches.zip"
        dl_zip_info.value.save_as(str(zip_path))

        with zipfile.ZipFile(zip_path, "r") as zf:
            assert zf.testzip() is None, "PKZIP CRC-32 integrity check failed"
            names = set(zf.namelist())
            assert names == {
                "iris_1099_nec_batch_001.csv",
                "iris_1099_nec_batch_002.csv",
                "iris_1099_k_batch_001.csv",
                "batch_manifest.json",
            }
            nec1 = list(csv.DictReader(io.StringIO(zf.read("iris_1099_nec_batch_001.csv").decode("utf-8"))))
            nec2 = list(csv.DictReader(io.StringIO(zf.read("iris_1099_nec_batch_002.csv").decode("utf-8"))))
            k1 = list(csv.DictReader(io.StringIO(zf.read("iris_1099_k_batch_001.csv").decode("utf-8"))))
            manifest = json.loads(zf.read("batch_manifest.json").decode("utf-8"))

            assert len(nec1) == 100
            assert len(nec2) == 5
            assert len(k1) == 30
            assert len(nec1[0].keys()) == 54
            assert len(k1[0].keys()) == 72
            assert manifest["total_returns"] == 135
            assert manifest["total_batches"] == 3
            assert manifest["tins_masked"] is False
            # Verify Row 1 of NEC batch: Individual SSN with leading zeros + name splitting + leading-zero ZIP & acct
            r0 = nec1[0]
            assert r0["Payer Taxpayer ID Number"] == "01-2345678"
            assert r0["Payer Business or Entity Name Line 1"] == "BEACON HILL PAYROLL LLC"
            assert r0["Recipient TIN Type"] == "SSN"
            assert r0["Recipient Taxpayer ID Number"] == "001-23-4567"
            assert r0["Recipient Name Type"] == "I"
            assert r0["Recipient Business or Entity Name Line 1"] == ""
            assert r0["Recipient First Name"] == "ELENA"
            assert r0["Recipient Middle Name"] == "M"
            assert r0["Recipient Last Name (Surname)"] == "VANCE"
            assert r0["Recipient Suffix"] == "JR"
            assert r0["Recipient Country"] == "US"
            assert r0["Recipient ZIP/Postal Code"] == "02138"
            assert r0["Form Account Number"] == "00042"
            # Verify Row 2 of NEC batch: Foreign entity payee -> blank Recipient Country + Entity name
            r1 = nec1[1]
            assert r1["Recipient Country"] == ""
            assert r1["Recipient Business or Entity Name Line 1"] == "NORTHBRIDGE DESIGN LTD"
            assert r1["Recipient First Name"] == ""
            # Verify exact official IRS headers & blank "" unused boxes on 1099-NEC and 1099-K
            assert "Box 1 - Nonemployee Compensation" in nec1[0]
            assert nec1[0]["Box 4 - Federal income tax withheld"] == "50.00"
            assert nec1[1]["Box 4 - Federal income tax withheld"] == ""  # unused box must be blank ""
            assert "Box 1a - Gross amount of payment card/third party network transactions" in k1[0]
            assert k1[0]["Filer Taxpayer ID Number"] == "22-3456789"
            assert k1[0]["Box 5a - January"] == "250.00"
            assert k1[0]["Box 5b - February"] == ""  # unused month box must be blank ""
            assert k1[0]["Check to indicate if FILER is a (an)"] == "P"
            assert k1[0]["Check to indicate transactions reported are"] == "T"

        # Verify ZERO network requests happened during unlock, upload, CSV export, and ZIP export!
        non_blob_after_load = [u for u in all_requests[requests_after_load:] if not u.startswith("blob:")]
        assert non_blob_after_load == [], f"Unexpected network requests after page load: {non_blob_after_load}"
        assert external_requests == [], f"External requests detected: {external_requests}"

        # Verify persistence across page reload + clean Remove Key revocation
        page.reload(wait_until="networkidle")
        page.wait_for_function(
            "() => document.querySelector('[data-w1-license-banner]')?.getAttribute('data-license-state') === 'licensed'"
        )
        page.locator("[data-w1-license-clear]").click()
        assert banner.get_attribute("data-license-state") == "preview"
        assert page.locator("[data-w1-download-zip].is-locked-cta").is_enabled()
        page.locator("[data-w1-file]").set_input_files(str(fire_135_path))
        page.get_by_text("135 Payees", exact=True).wait_for()
        page.locator("[data-w1-download-zip]").click()
        meta = page.locator("[data-modal-meta]").inner_text()
        assert "Practice" in meta and "$149" in meta and "135 payees (3 × 100-row" in meta
        page.locator(".vd-modal-close").click()

        # Repeat one B record to exercise preview routing, independent of filing validation.
        records = _build_multi_payer_135_fire().splitlines()
        for count, plan in [(500, "Standard"), (501, "Practice")]:
            rows = records[:2] + [records[2]] * count + [records[107], records[-1]]
            page.locator("[data-w1-file]").set_input_files({
                "name": f"single-{count}.txt", "mimeType": "text/plain",
                "buffer": "\r\n".join(rows).encode("ascii"),
            })
            page.get_by_text(f"{count} Payees", exact=True).wait_for()
            page.locator("[data-w1-download-zip]").click()
            assert plan in page.locator("[data-modal-meta]").inner_text()
            page.locator(".vd-modal-close").click()
        assert page.evaluate("() => localStorage.getItem('vergedocs_1099_license_v1')") is None

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
        browser.close()


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_1099_converter_responsive_visual_qa(width: int, height: int):
    """Verify Desktop (1280x800) and Mobile (390x844) render cleanly with 0 console errors & 0px overflow."""
    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{srv.base_url}/tools/1099-converter/", wait_until="networkidle")
        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"Horizontal overflow detected at {width}x{height}: {overflow}px"

        # Expand collapsible license drawer and re-check 0px overflow
        page.locator("[data-w1-license-details] summary").click()
        overflow_open = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow_open <= 0, f"Horizontal overflow with license bar open at {width}x{height}: {overflow_open}px"

        assert console_errors == [], f"Console errors at {width}x{height}: {console_errors}"
        assert page_errors == [], f"Page errors at {width}x{height}: {page_errors}"
        browser.close()
