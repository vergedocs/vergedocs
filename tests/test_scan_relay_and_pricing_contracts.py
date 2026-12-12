"""Contract & Playwright E2E tests for Codex Findings #15 (Scan Relay) and #31 (Pricing Entitlements).

Verifies:
  1. Finding #15:
     - Cache-busted `/assets/scan-relay-config.js?v=20261211b` script tag & `_headers` `/assets/*.js` rule
     - Strict LAN bind IP & copier IP/CIDR allowlist validation (zero silent fake IP fallback)
     - Explicit "Load sample lab values" preview & "Clear inputs" controls
     - Pure non-overlapping Exchange Online Application RBAC (no tenant-wide Graph admin consent)
       across ENTRA-SETUP-GUIDE.md, scan-relay/index.html, and generated PowerShell + 403 check
  2. Finding #31:
     - Unified Entitlement Matrix on /pricing/
     - Exact Publisher Rescue trial copy ("3 browser text-recovery PDFs per batch" + Windows desktop + LibreOffice)
     - Clear $29 VergeDocs Studio vs $49 Publisher Rescue Solo distinction
     - Clear 1099 IRIS Converter Free vs $49 Standard vs $149 Practice breakdown beside upgrade cards
  3. Clean-room hygiene, <=3 CTA buttons per card, 0 console/page errors, 0px horizontal overflow.

Copyright (c) 2026 VergeDocs
"""

from __future__ import annotations

import functools
import http.server
import json
import re
import socketserver
import threading
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"

FORBIDDEN_PATTERNS = [
    "".join(["ev", "erformat"]),
    "".join(["le", "duc"]),
    "".join(["still", "point"]),
    "".join(["taurus", " silver"]),
    "".join(["ty", "ler"]),
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


@pytest.fixture(scope="module")
def site_url():
    handler = functools.partial(_QuietHandler, directory=str(SITE_DIR))
    server = _ThreadingTCPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        try:
            yield br
        finally:
            br.close()


def test_scan_relay_cache_busted_script_and_headers_contract():
    html = (SITE_DIR / "tools" / "scan-relay" / "index.html").read_text(encoding="utf-8")
    assert 'src="/assets/scan-relay-config.js?v=20261211b"' in html
    assert 'src="/assets/scan-relay-config.js"' not in html

    headers = (SITE_DIR / "_headers").read_text(encoding="utf-8")
    assert "Content-Security-Policy:" in headers
    assert "/assets/*.js" in headers
    assert "Cache-Control: public, max-age=300, must-revalidate" in headers


def test_entra_setup_guide_pure_exchange_rbac_no_tenant_wide_consent():
    guide = (REPO_ROOT / "tools" / "scan-relay" / "ENTRA-SETUP-GUIDE.md").read_text(encoding="utf-8")
    lower = guide.lower()

    # Must NOT tell admins to grant tenant-wide Graph admin consent in Entra ID
    assert "grant admin consent for \\<your organization\\>" not in lower
    assert "select **microsoft graph** → **application permissions**" not in lower
    assert "as an **application** permission in entra id with admin consent" not in lower
    assert "do not click grant admin consent" in lower

    # Must explain additive rule and instruct pure Exchange Online Application RBAC exclusively
    assert "additive" in lower
    assert "do not" in lower
    assert "New-ManagementScope" in guide
    assert "New-ServicePrincipal" in guide
    assert "New-ManagementRoleAssignment" in guide
    assert "Application Mail.Send" in guide
    assert "Application Mail.ReadWrite" in guide
    assert "Set-Mailbox -Identity $ScannerMailbox -MaxSendSize 150MB" in guide
    assert "Test-ServicePrincipalAuthorization" in guide
    assert "403 AccessDenied" in guide

    # Clean-room hygiene
    for forbidden in FORBIDDEN_PATTERNS:
        assert forbidden not in lower, f"Forbidden token found in ENTRA-SETUP-GUIDE.md"


def test_scan_relay_generator_strict_validation_and_pure_rbac_e2e(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    config_js_responses: list[tuple[int, str, str]] = []

    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on(
        "response",
        lambda r: config_js_responses.append((r.status, r.url, r.headers.get("content-type", "")))
        if "scan-relay-config.js" in r.url
        else None,
    )

    resp = page.goto(f"{site_url}/tools/scan-relay/", wait_until="networkidle")
    assert resp is not None and resp.status == 200

    # 1. Verify cache-busted JS loaded with HTTP 200 and JavaScript MIME type
    assert len(config_js_responses) == 1
    status, req_url, content_type = config_js_responses[0]
    assert status == 200
    assert "scan-relay-config.js?v=20261211b" in req_url
    assert "javascript" in content_type.lower()

    # 2. Initial network inputs MUST be blank (no silently pre-filled fake IPs)
    assert page.locator("[data-w1-bind-ip]").input_value() == ""
    assert page.locator("[data-w1-allowed-ips]").input_value() == ""

    # 3. Default PowerShell tab MUST enforce pure Exchange Online Application RBAC & 403 check
    ps_code = page.locator("[data-w1-code-out]").inner_text()
    assert "DO NOT grant tenant-wide Microsoft Graph Mail.Send or Mail.ReadWrite admin consent" in ps_code
    assert "ADDITIVE" in ps_code
    assert "New-ManagementScope" in ps_code
    assert "New-ServicePrincipal" in ps_code
    assert "Application Mail.Send" in ps_code
    assert "Application Mail.ReadWrite" in ps_code
    assert "Set-Mailbox -Identity $SenderMailbox -MaxSendSize 150MB" in ps_code
    assert "Test-ServicePrincipalAuthorization -Identity $AppId -Resource $SenderMailbox" in ps_code
    assert "Test-ServicePrincipalAuthorization -Identity $AppId -Resource $OutOfScopeMailbox" in ps_code
    assert "403 AccessDenied" in ps_code

    # 4. Programmatic API MUST return null on blank/invalid/loopback inputs (zero fake IPs!)
    invalid_results = page.evaluate(
        """() => {
            const api = window.VergeDocsScanRelayConfig;
            return {
                blankBoth: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '', allowedIps: '' }),
                blankAllowlist: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '0.0.0.0', allowedIps: '' }),
                blankBind: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '', allowedIps: '10.42.8.51' }),
                loopbackBind: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '127.0.0.1', allowedIps: '10.42.8.51' }),
                loopbackOnlyAllow: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '0.0.0.0', allowedIps: '127.0.0.1' }),
                badToken: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '0.0.0.0', allowedIps: '999.999.1.1' }),
                zeroCidr: api.buildRelayLanConfig('ricoh', '1-3', 'single_org', 'app_rbac', { bindIp: '0.0.0.0', allowedIps: '0.0.0.0/0' })
            };
        }"""
    )
    for case_name, res in invalid_results.items():
        assert res is None, f"Expected null for invalid config case {case_name}, got: {res!r}"

    # 5. Switch to LAN Relay & Copier Config tab with blank inputs -> inline alert, disabled Copy, zero fake IPs
    page.locator('[data-w1-scan-tab="config"]').click()
    expect(page.locator("[data-w1-net-validation]")).to_be_visible()
    assert page.locator("[data-w1-copy-btn]").is_disabled()
    withheld_out = page.locator("[data-w1-code-out]").inner_text()
    assert "withheld" in withheld_out.lower()
    for fake_ip in ("192.168.1.50", "192.168.10.51", "192.168.10.0/24", "10.20.30.0/24"):
        assert fake_ip not in withheld_out, f"Silent fake fallback IP {fake_ip} leaked into withheld output!"

    # 6. Click "Load sample lab values" -> explicit lab banner + valid parseable RFC 5737 preview JSON + Copy enabled
    page.locator("[data-w1-load-sample]").click()
    expect(page.locator("[data-w1-sample-banner]")).to_be_visible()
    expect(page.locator("[data-w1-net-validation]")).to_be_hidden()
    assert not page.locator("[data-w1-copy-btn]").is_disabled()
    sample_json = json.loads(page.locator("[data-w1-code-out]").inner_text())
    assert sample_json["smtp"]["host"] == "0.0.0.0"
    assert "198.51.100.51" in sample_json["smtp"]["allowed_ips"]
    assert "198.51.100.0/24" in sample_json["smtp"]["allowed_ips"]

    # 7. Click "Clear inputs" -> returns to strict withheld state
    page.locator("[data-w1-clear-inputs]").click()
    expect(page.locator("[data-w1-sample-banner]")).to_be_hidden()
    expect(page.locator("[data-w1-net-validation]")).to_be_visible()
    assert page.locator("[data-w1-copy-btn]").is_disabled()

    # 8. Enter real production LAN IP & copier allowlist -> valid production JSON, Copy enabled, no lab banner
    page.locator("[data-w1-bind-ip]").fill("10.42.8.25")
    page.locator("[data-w1-allowed-ips]").fill("10.42.8.51, 10.42.8.0/24")
    page.locator("[data-w1-sender]").fill("copier-scans@clinic.example")
    expect(page.locator("[data-w1-net-validation]")).to_be_hidden()
    expect(page.locator("[data-w1-sample-banner]")).to_be_hidden()
    assert not page.locator("[data-w1-copy-btn]").is_disabled()
    prod_json = json.loads(page.locator("[data-w1-code-out]").inner_text())
    assert prod_json["smtp"]["host"] == "10.42.8.25"
    assert prod_json["smtp"]["allowed_ips"] == ["127.0.0.1", "10.42.8.51", "10.42.8.0/24"]
    assert prod_json["graph"]["default_sender"] == "copier-scans@clinic.example"

    # 9. Verify tier routing boundaries still work cleanly
    page.locator('[data-w1-fleet="251+"]').click()
    assert "MSP Unlimited" in page.locator("[data-w1-rec-name]").inner_text()

    assert console_errors == []
    assert page_errors == []
    context.close()


def test_pricing_unified_entitlement_matrix_contract_e2e(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    resp = page.goto(f"{site_url}/pricing/", wait_until="networkidle")
    assert resp is not None and resp.status == 200

    body_text = page.locator("body").inner_text()
    body_lower = body_text.lower()

    # 1. Publisher Rescue trial & fidelity alignment
    assert "3 browser text-recovery pdfs per batch" in body_lower
    assert "windows desktop app + libreoffice" in body_lower
    assert "free trial: 3 pdfs ·" not in body_lower

    # 2. Clear $29 VergeDocs Studio vs $49 Publisher Rescue Solo distinction
    matrix_text = page.locator("#entitlement-matrix").inner_text().lower()
    assert "14 legacy formats" in matrix_text
    assert "universal offline viewer & single-file multi-format converter" in matrix_text
    assert "dedicated batch .pub folder inventory, eol migration audit, multi-file recovery" in matrix_text

    # Also verify Studio tab explicitly carries the distinction
    page.locator('[data-tab-target="suite"]').click()
    suite_text = page.locator("#suite").inner_text().lower()
    assert "14 legacy formats" in suite_text
    assert "universal offline viewer & single-file multi-format converter" in suite_text
    assert "publisher rescue solo ($49)" in suite_text

    # 3. 1099 IRIS Converter Free vs $49 Standard vs $149 Practice beside upgrade cards
    tiers_text = page.locator("#iris-1099-tiers").inner_text().lower()
    assert "3 masked preview rows" in tiers_text
    assert "full diagnostic preflight" in tiers_text
    assert "1 seat" in tiers_text
    assert "single-file portal csv + 100-row portal zip splitting" in tiers_text
    assert "recursive cli multi-folder batch automation" in tiers_text
    assert "multi-payer / multi-client workflows" in tiers_text
    assert "multi-seat firm use" in tiers_text

    # Upgrade buttons exist with proper checkout slots
    assert page.locator('#iris-1099-tiers [data-checkout-slot="1099-standard-stripe"]').count() == 1
    assert page.locator('#iris-1099-tiers [data-checkout-slot="1099-firm-stripe"]').count() == 1

    # 4. Card CTA discipline: max 3 CTA buttons/links per card
    max_ctas = page.evaluate(
        """() => {
            let worst = 0;
            document.querySelectorAll('.vd-card').forEach((card) => {
                const count = card.querySelectorAll('.vd-btn').length;
                if (count > worst) worst = count;
            });
            return worst;
        }"""
    )
    assert max_ctas <= 3, f"Found card with {max_ctas} CTA buttons (max 3 allowed)"

    # 5. Clean-room hygiene
    assert "© 2026 vergedocs" in body_lower
    for forbidden in FORBIDDEN_PATTERNS:
        assert forbidden not in body_lower, f"Forbidden token found on /pricing/"

    assert console_errors == []
    assert page_errors == []
    context.close()


@pytest.mark.parametrize("path", [
    "/tools/scan-relay/",
    "/pricing/",
    "/guides/mcp-setup-claude-desktop-legacy-files/",
])
@pytest.mark.parametrize(
    "viewport,mobile",
    [
        pytest.param({"width": 1280, "height": 800}, False, id="desktop"),
        pytest.param({"width": 390, "height": 844}, True, id="mobile"),
    ],
)
def test_zero_horizontal_overflow_and_hygiene_desktop_mobile(browser, site_url, path, viewport, mobile):
    context = browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile)
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    resp = page.goto(f"{site_url}{path}", wait_until="networkidle")
    assert resp is not None and resp.status == 200

    body_lower = page.locator("body").inner_text().lower()
    assert "© 2026 vergedocs" in body_lower
    for forbidden in FORBIDDEN_PATTERNS:
        assert forbidden not in body_lower, f"Forbidden token found on {path}"

    client, root_scroll, body_scroll = page.evaluate("""() => {
        const root = document.documentElement;
        return [root.clientWidth, root.scrollWidth, document.body.scrollWidth];
    }""")
    assert client == viewport["width"]
    assert max(root_scroll, body_scroll) == client

    assert console_errors == []
    assert page_errors == []
    context.close()


def test_scan_recommendation_tracks_checkout_mode_and_fleet(browser, site_url):
    page = browser.new_page()
    try:
        page.goto(f"{site_url}/tools/scan-relay/")
        cta = page.locator("[data-w1-rec-btn]")
        for fleet, sku, price in [
            ("1-3", "single", 99), ("4-15", "multi", 149),
            ("16-250", "msp5", 290), ("251+", "msp-unlimited", 625),
        ]:
            page.locator(f'[data-w1-fleet="{fleet}"]').click()
            slot = f"scan-relay-{sku}-stripe"
            expect(cta).to_have_attribute("data-checkout-slot", slot)
            expect(cta).to_have_attribute("href", "#scan-relay-pricing")
            cta.click()
            expect(page.locator("[data-modal-meta]")).to_contain_text(f"${price} one-time")
            page.locator(".vd-modal-close").click()
            url = f"https://buy.stripe.com/{sku}"
            page.evaluate("([slot, url]) => window.VERGEDOCS_CHECKOUT_URLS[slot] = url", [slot, url])
            page.locator(f'[data-w1-fleet="{fleet}"]').click()
            expect(cta).to_have_attribute("href", url)
    finally:
        page.close()
