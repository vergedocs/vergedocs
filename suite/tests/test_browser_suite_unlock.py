"""End-to-End Playwright + WebCrypto Ed25519 Offline Unlock & Batch ZIP Tests for /playground/.

Verifies:
  1. Production Ed25519 public key parity across suite-browser-unlock.js,
     billing-server/license_issuer.py, and suite/license_gate.py, plus strict rejection of
     untrusted signers and wrong-product tokens (vd_pub_v1) on unmodified production assets.
  2. Free Trial mode: 7-file mixed sample batch exports strictly 5 files inside a valid
     PKZIP 2.0 archive (zipfile.ZipFile + testzip() verified) and marks 2 files as locked.
  3. Tampered signatures, tampered payloads, wrong-product tokens (vd_pub_v1), and expired
     tokens are strictly rejected via browser-native WebCrypto Ed25519.
  4. Real Ed25519-signed vd_suite_v1 token (suite_solo_annual via billing-server/license_issuer.py)
     unlocks all 7/7 files inside a valid PKZIP 2.0 archive with batch-manifest.json,
     markdown/*.md, chunks/*.chunks.json, 0 external network requests, localStorage persistence
     across reload, and clean Remove Key revocation.
  5. Desktop (1280x800) and Mobile (390x844) visual/layout QA on /playground/:
     0 console errors, 0 page errors, 0px horizontal overflow, and intact demo video.
"""

from __future__ import annotations

import base64
import functools
import http.server
import json
import socketserver
import sys
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
SITE_DIR = REPO_ROOT / "site"
BILLING_DIR = REPO_ROOT / "billing-server"
SUITE_DIR = REPO_ROOT / "suite"

if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))
if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))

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


def test_production_pubkey_parity_and_forged_rejection():
    """Verify exact unified production Ed25519 key parity and strict rejection on production assets."""
    js_text = (SITE_DIR / "assets" / "suite-browser-unlock.js").read_text(encoding="utf-8")
    html_text = (SITE_DIR / "playground" / "index.html").read_text(encoding="utf-8")

    assert PRODUCTION_PUBLIC_KEY_B64URL == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    assert DEFAULT_PUBLIC_KEY_B64 == PRODUCTION_PUBLIC_KEY_B64URL
    assert f'LICENSE_SUITE_PUBLIC_KEY_B64URL = "{PRODUCTION_PUBLIC_KEY_B64URL}"' in js_text
    assert 'vergedocs-playground-demo.mp4' in html_text
    assert '/assets/suite-browser-unlock.js' in html_text

    untrusted_priv, _ = generate_keypair()
    untrusted_issuer = LicenseIssuer(untrusted_priv)
    untrusted_suite = untrusted_issuer.issue("suite_solo_annual", org="Untrusted Org LLC").token
    wrong_product_pub = untrusted_issuer.issue("pub_rescue_solo", org="Wrong Product Org").token
    assert wrong_product_pub.startswith("vd_pub_v1.")

    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{srv.base_url}/playground/", wait_until="networkidle")
        page.locator("[data-sb-license-details] summary").click()

        # 1. Untrusted signature with valid vd_suite_v1 structure must be rejected
        page.locator("[data-sb-license-input]").fill(untrusted_suite)
        page.locator("[data-sb-license-apply]").click()
        page.wait_for_function(
            "() => document.querySelector('[data-sb-license-msg]')?.classList.contains('vd-sb-lic-msg--fail')"
        )
        assert "failed" in page.locator("[data-sb-license-msg]").inner_text().lower()
        assert page.locator("[data-sb-license-banner]").get_attribute("data-license-state") == "trial"

        # 2. Wrong-product vd_pub_v1 token must be rejected
        page.evaluate(
            "() => { const el = document.querySelector('[data-sb-license-msg]'); if (el) { el.className = 'vd-sb-lic-msg'; el.textContent = ''; } }"
        )
        page.locator("[data-sb-license-input]").fill(wrong_product_pub)
        page.locator("[data-sb-license-apply]").click()
        page.wait_for_function(
            "() => document.querySelector('[data-sb-license-msg]')?.classList.contains('vd-sb-lic-msg--fail')"
        )
        assert "vd_suite_v1" in page.locator("[data-sb-license-msg]").inner_text().lower()
        assert page.locator("[data-sb-license-banner]").get_attribute("data-license-state") == "trial"

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
        browser.close()


def test_browser_suite_unlock_and_batch_zip_e2e(tmp_path: Path):
    """Full Playwright E2E test:
    - Free mode 7-file sample batch -> strictly 5 files in valid PKZIP 2.0 + 2 locked
    - Forged / tampered / wrong-product (vd_pub_v1) / expired rejection
    - Real signed suite_solo_annual vd_suite_v1 unlock -> all 7/7 files in valid PKZIP 2.0
    - 0 external network requests, localStorage persistence, and Remove Key revocation
    """
    priv_pem, _ = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    valid_solo = issuer.issue(
        "suite_solo_annual",
        org="Northstar Controls LLC",
        email="ops@northstar.example",
    )
    assert valid_solo.token.startswith("vd_suite_v1.")
    assert valid_solo.payload["product"] == "suite"
    assert valid_solo.payload["tier"] == "solo"

    wrong_product_pub = issuer.issue("pub_rescue_solo", org="Northstar Controls LLC")
    assert wrong_product_pub.token.startswith("vd_pub_v1.")

    now = datetime.now(timezone.utc)
    expired_suite = issue_license(
        priv_pem,
        holder="Expired Engineering LLC",
        tier="solo",
        issued_at=now - timedelta(days=30),
        expires_at=now - timedelta(days=1),
    )

    # Tampered signature
    t_parts = valid_solo.token.split(".")
    flipped = "A" if t_parts[2][12] != "A" else "B"
    tampered_sig_token = f"{t_parts[0]}.{t_parts[1]}.{t_parts[2][:12]}{flipped}{t_parts[2][13:]}"

    # Tampered payload (mutate holder while keeping original signature)
    pad = "=" * ((4 - len(t_parts[1]) % 4) % 4)
    payload_obj = json.loads(base64.urlsafe_b64decode(t_parts[1] + pad).decode("utf-8"))
    payload_obj["holder"] = "Forged Holder LLC"
    forged_payload_b64 = (
        base64.urlsafe_b64encode(
            json.dumps(payload_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        .rstrip(b"=")
        .decode("ascii")
    )
    tampered_payload_token = f"{t_parts[0]}.{forged_payload_b64}.{t_parts[2]}"

    orig_js = (SITE_DIR / "assets" / "suite-browser-unlock.js").read_text(encoding="utf-8")
    test_js = orig_js.replace(
        f'LICENSE_SUITE_PUBLIC_KEY_B64URL = "{PRODUCTION_PUBLIC_KEY_B64URL}"',
        f'LICENSE_SUITE_PUBLIC_KEY_B64URL = "{issuer.public_key_b64url}"',
        1,
    )
    assert test_js != orig_js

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
            "**/assets/suite-browser-unlock.js",
            lambda route: route.fulfill(
                status=200,
                content_type="application/javascript; charset=utf-8",
                body=test_js,
            ),
        )

        page.goto(f"{srv.base_url}/playground/", wait_until="networkidle")
        requests_after_load = len(all_requests)

        # Confirm existing single-file Playground still loaded its default sample
        assert "substation_west_2026.xer" in page.locator("[data-active-file]").inner_text()

        # --- (1) Free mode: Load 7-file mixed sample batch -> 5 ready, 2 locked ---
        banner = page.locator("[data-sb-license-banner]")
        assert banner.get_attribute("data-license-state") == "trial"

        page.locator("[data-sb-load-sample]").click()
        page.wait_for_function("() => document.querySelectorAll('[data-sb-tbody] tr').length === 7")

        assert page.locator("[data-sb-row-status='ready']").count() == 5
        assert page.locator("[data-sb-row-status='locked']").count() == 2
        cap_text = page.locator("[data-sb-cap-note]").inner_text()
        assert "2 files are locked in Free Trial mode" in cap_text
        assert "5 of 7" in page.locator("[data-sb-export-zip]").inner_text()

        # Export ZIP in Free Trial mode -> verify strictly 5 files inside valid PKZIP 2.0 archive
        with page.expect_download() as dl_trial_info:
            page.locator("[data-sb-export-zip]").click()
        trial_zip_path = tmp_path / "trial_5files.zip"
        dl_trial_info.value.save_as(str(trial_zip_path))

        with zipfile.ZipFile(trial_zip_path, "r") as zf:
            assert zf.testzip() is None, "Free Trial PKZIP CRC-32 integrity check failed"
            names = zf.namelist()
            md_names = [n for n in names if n.startswith("markdown/") and n.endswith(".md")]
            chunk_names = [n for n in names if n.startswith("chunks/") and n.endswith(".json")]
            assert len(md_names) == 5, f"Expected 5 markdown files in free trial ZIP, got {md_names}"
            assert len(chunk_names) == 5, f"Expected 5 chunks JSON files in free trial ZIP, got {chunk_names}"
            assert "batch-manifest.json" in names

            manifest = json.loads(zf.read("batch-manifest.json").decode("utf-8"))
            assert manifest["license_mode"] == "trial"
            assert manifest["zero_upload"] is True
            assert manifest["total_queued_files"] == 7
            assert manifest["exported_files_count"] == 5
            assert manifest["locked_files_count"] == 2
            assert len(manifest["files"]) == 5
            assert len(manifest["locked_files"]) == 2
            # Verify each exported markdown & chunk JSON is non-empty and valid
            for entry in manifest["files"]:
                md_body = zf.read(entry["markdown_path"]).decode("utf-8")
                chunk_obj = json.loads(zf.read(entry["chunks_path"]).decode("utf-8"))
                assert len(md_body.strip()) > 20
                assert isinstance(chunk_obj, dict)

        # --- (2) Tampered / Wrong-Product (vd_pub_v1) / Expired Keys Strictly Rejected ---
        page.locator("[data-sb-license-details] summary").click()
        for label, bad_token, expected_substr in [
            ("tampered_sig", tampered_sig_token, "failed"),
            ("tampered_payload", tampered_payload_token, "failed"),
            ("wrong_product", wrong_product_pub.token, "vd_suite_v1"),
            ("expired", expired_suite, "expired"),
        ]:
            page.evaluate(
                "() => { const el = document.querySelector('[data-sb-license-msg]'); if (el) { el.className = 'vd-sb-lic-msg'; el.textContent = ''; } }"
            )
            page.locator("[data-sb-license-input]").fill(bad_token)
            page.locator("[data-sb-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-sb-license-msg]')?.classList.contains('vd-sb-lic-msg--fail')"
            )
            msg = page.locator("[data-sb-license-msg]").inner_text().lower()
            assert expected_substr in msg, f"{label}: expected {expected_substr!r} in {msg!r}"
            assert banner.get_attribute("data-license-state") == "trial", f"{label} must remain locked"
            assert page.locator("[data-sb-row-status='locked']").count() == 2

        # --- (3) Real Signed suite_solo_annual Token Unlocks All 7/7 Files ---
        page.locator("[data-sb-license-input]").fill(valid_solo.token)
        page.locator("[data-sb-license-apply]").click()
        page.wait_for_function(
            "() => document.querySelector('[data-sb-license-banner]')?.getAttribute('data-license-state') === 'licensed'"
        )
        assert "Northstar Controls LLC" in banner.inner_text()
        assert "Solo" in banner.inner_text()
        assert page.locator("[data-sb-license-clear]").is_visible()
        assert page.locator("[data-sb-row-status='locked']").count() == 0
        assert page.locator("[data-sb-row-status='ready']").count() == 7
        assert "All 7 Files" in page.locator("[data-sb-export-zip]").inner_text()
        assert page.evaluate("() => localStorage.getItem('vergedocs_suite_license_v1')") == valid_solo.token

        # Export ZIP in Licensed mode -> verify all 7/7 files inside valid PKZIP 2.0 archive
        with page.expect_download() as dl_full_info:
            page.locator("[data-sb-export-zip]").click()
        full_zip_path = tmp_path / "unlocked_7files.zip"
        dl_full_info.value.save_as(str(full_zip_path))

        with zipfile.ZipFile(full_zip_path, "r") as zf:
            assert zf.testzip() is None, "Unlocked PKZIP CRC-32 integrity check failed"
            names = zf.namelist()
            md_names = [n for n in names if n.startswith("markdown/") and n.endswith(".md")]
            chunk_names = [n for n in names if n.startswith("chunks/") and n.endswith(".json")]
            assert len(md_names) == 7, f"Expected 7 markdown files in unlocked ZIP, got {md_names}"
            assert len(chunk_names) == 7, f"Expected 7 chunks JSON files in unlocked ZIP, got {chunk_names}"
            assert "batch-manifest.json" in names

            manifest = json.loads(zf.read("batch-manifest.json").decode("utf-8"))
            assert manifest["license_mode"] == "licensed"
            assert manifest["license_tier"] == "solo"
            assert manifest["license_holder"] == "Northstar Controls LLC"
            assert manifest["zero_upload"] is True
            assert manifest["total_queued_files"] == 7
            assert manifest["exported_files_count"] == 7
            assert manifest["locked_files_count"] == 0
            assert len(manifest["files"]) == 7
            assert manifest["locked_files"] == []

        # Verify ZERO network requests happened during sample load, unlock, and ZIP exports
        non_blob_after_load = [u for u in all_requests[requests_after_load:] if not u.startswith("blob:")]
        assert non_blob_after_load == [], f"Unexpected network requests after page load: {non_blob_after_load}"
        assert external_requests == [], f"External network requests detected: {external_requests}"

        # --- (4) Persistence Across Reload + Clean Remove Key Revocation ---
        page.reload(wait_until="networkidle")
        page.wait_for_function(
            "() => document.querySelector('[data-sb-license-banner]')?.getAttribute('data-license-state') === 'licensed'"
        )
        assert "Northstar Controls LLC" in page.locator("[data-sb-license-banner]").inner_text()

        # Reload sample batch while persisted license is active -> 0 locked rows
        page.locator("[data-sb-load-sample]").click()
        page.wait_for_function("() => document.querySelectorAll('[data-sb-tbody] tr').length === 7")
        assert page.locator("[data-sb-row-status='locked']").count() == 0

        # Click Remove Key -> clears localStorage & re-applies 5-file free cap immediately
        page.locator("[data-sb-license-clear]").click()
        assert banner.get_attribute("data-license-state") == "trial"
        assert page.evaluate("() => localStorage.getItem('vergedocs_suite_license_v1')") is None
        assert page.locator("[data-sb-row-status='locked']").count() == 2
        assert "5 of 7" in page.locator("[data-sb-export-zip]").inner_text()

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
        browser.close()


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_playground_responsive_visual_qa(width: int, height: int):
    """Verify Desktop (1280x800) and Mobile (390x844) on /playground/:
    0 console errors, 0 page errors, 0px horizontal overflow, intact demo video.
    """
    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{srv.base_url}/playground/", wait_until="networkidle")

        # Verify demo video is preserved
        assert page.locator("video source[src*='vergedocs-playground-demo.mp4']").count() == 1

        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"Horizontal overflow detected at {width}x{height}: {overflow}px"

        # Load 7-file sample batch and expand license drawer -> re-verify 0px overflow
        page.locator("[data-sb-load-sample]").click()
        page.wait_for_function("() => document.querySelectorAll('[data-sb-tbody] tr').length === 7")
        page.locator("[data-sb-license-details] summary").click()

        overflow_loaded = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        assert overflow_loaded <= 0, f"Horizontal overflow with 7-file batch + drawer open at {width}x{height}: {overflow_loaded}px"

        assert console_errors == [], f"Console errors at {width}x{height}: {console_errors}"
        assert page_errors == [], f"Page errors at {width}x{height}: {page_errors}"
        browser.close()
