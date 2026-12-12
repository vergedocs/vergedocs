"""Playwright E2E tests for the 6 VergeDocs Browser-Local Micro-Tools + /tools/ Hub.

Enforces the production strict Content-Security-Policy header from site/_headers
(minus upgrade-insecure-requests on local HTTP) to verify zero console errors,
zero page errors, zero CSP violations, zero outbound network requests during
local tool execution, working interactive controls on all 6 tools, inline
Pre-LLC waitlist POST /api/waitlist contract, and 0px horizontal overflow at
Desktop (1280x800) and Mobile (390x844).
"""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"

MICROTOOL_ROUTES = [
    "/tools/",
    "/tools/ssn-ein-redactor/",
    "/tools/hipaa-18-checker/",
    "/tools/credit-card-luhn-scrubber/",
    "/tools/email-phone-anonymizer/",
    "/tools/foia-exemption-estimator/",
    "/tools/json-log-sanitizer/",
]


def _extract_local_csp() -> str:
    headers = (SITE_DIR / "_headers").read_text(encoding="utf-8")
    for line in headers.splitlines():
        if "Content-Security-Policy:" in line:
            csp = line.split("Content-Security-Policy:", 1)[1].strip()
            return csp.replace("; upgrade-insecure-requests", "")
    raise AssertionError("Content-Security-Policy header missing from site/_headers")


LOCAL_CSP = _extract_local_csp()


class _CspStaticHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", LOCAL_CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


@pytest.fixture(scope="module")
def site_url():
    handler = functools.partial(_CspStaticHandler, directory=str(SITE_DIR))
    server = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        try:
            yield br
        finally:
            br.close()


@pytest.mark.parametrize("path", MICROTOOL_ROUTES)
@pytest.mark.parametrize(
    "viewport",
    [
        {"width": 1280, "height": 800},
        {"width": 390, "height": 844},
    ],
)
def test_strict_csp_zero_errors_and_zero_horizontal_overflow(browser, site_url, path, viewport):
    context = browser.new_context(viewport=viewport)
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    csp_violations: list[str] = []
    external_requests: list[str] = []

    page.add_init_script(
        """
        window.__cspViolations = [];
        document.addEventListener('securitypolicyviolation', (e) => {
          window.__cspViolations.push(e.violatedDirective + ':' + (e.blockedURI || 'inline'));
        });
        """
    )
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.on(
        "request",
        lambda req: external_requests.append(req.url)
        if not req.url.startswith(site_url) and not req.url.startswith("data:") and not req.url.startswith("blob:")
        else None,
    )

    resp = page.goto(f"{site_url}{path}", wait_until="networkidle")
    assert resp is not None and resp.status == 200
    csp_violations = page.evaluate("() => window.__cspViolations")

    overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0, f"Horizontal overflow {overflow}px on {path} at {viewport}"
    assert console_errors == [], f"Console errors on {path}: {console_errors}"
    assert page_errors == [], f"Page errors on {path}: {page_errors}"
    assert csp_violations == [], f"CSP violations on {path}: {csp_violations}"
    assert external_requests == [], f"Unexpected external requests on {path}: {external_requests}"
    context.close()


def test_ssn_ein_redactor_interactive(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(f"{site_url}/tools/ssn-ein-redactor/", wait_until="networkidle")

    page.click("#mt-ssn-sample")
    out = page.locator("#mt-ssn-output").input_value()
    assert "XXX-XX-6789" in out
    assert "XX-XXX6789" in out
    assert "XXX-XX-1234" in out
    assert "123-45-6789" not in out
    assert int(page.locator("#mt-total-count").text_content() or "0") >= 7

    page.click("#mt-ssn-clear")
    assert page.locator("#mt-ssn-output").input_value() == ""
    assert page.locator("#mt-total-count").text_content() == "0"
    context.close()


def test_hipaa_18_checker_interactive(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(f"{site_url}/tools/hipaa-18-checker/", wait_until="networkidle")

    page.click("#mt-hipaa-sample")
    stats_text = page.locator("#mt-hipaa-stats").text_content() or ""
    assert "/18" in stats_text
    redacted_text = page.locator("#mt-hipaa-redacted").text_content() or ""
    assert "[NAME]" in redacted_text
    assert "[SSN]" in redacted_text
    assert "[MRN]" in redacted_text
    assert "[EMAIL]" in redacted_text
    assert page.locator("#mt-hipaa-highlighted mark").count() >= 14

    page.click("#mt-hipaa-clear")
    assert page.locator("#mt-hipaa-highlighted mark").count() == 0
    context.close()


def test_credit_card_luhn_scrubber_interactive(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(f"{site_url}/tools/credit-card-luhn-scrubber/", wait_until="networkidle")

    page.click("#mt-luhn-sample")
    out_text = page.locator("#mt-luhn-output").text_content() or ""
    assert "[CARD: 453201******0366]" in out_text
    assert "[IBAN: DE89**************3000]" in out_text
    assert "[IBAN: GB29**************6819]" in out_text
    assert "1234 5678 9012 3456" in out_text  # invalid Luhn untouched
    assert "XX00 1234 5678 9012 3456 78" in out_text  # invalid IBAN untouched
    stats_text = page.locator("#mt-luhn-stats").text_content() or ""
    assert "3 cards" in stats_text and "4 IBANs" in stats_text
    context.close()


def test_email_phone_anonymizer_interactive(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(f"{site_url}/tools/email-phone-anonymizer/", wait_until="networkidle")

    page.click("#mt-anon-sample")
    out = page.locator("#mt-anon-output").input_value()
    assert "[EMAIL_01]" in out
    assert "[PHONE_01]" in out
    assert "[IP_01]" in out
    assert "support@northwindsupply.co" not in out

    mapping = json.loads(page.locator("#mt-anon-mapping").input_value())
    assert mapping["[EMAIL_01]"] == "support@northwindsupply.co"
    assert int(page.locator("#mt-anon-emails").text_content() or "0") == 3
    assert int(page.locator("#mt-anon-ips").text_content() or "0") == 3
    context.close()


def test_foia_exemption_estimator_interactive(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(f"{site_url}/tools/foia-exemption-estimator/", wait_until="networkidle")

    page.click("#mt-foia-sample")
    score_val = int(page.locator("#mt-foia-score").text_content() or "100")
    assert 0 <= score_val < 50
    assert "High risk" in (page.locator("#mt-foia-verdict").text_content() or "")
    assert page.locator("#mt-foia-findings .vd-mt-finding").count() >= 6
    context.close()


def test_json_log_sanitizer_interactive_and_waitlist(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    captured: list[dict] = []

    def _mock_waitlist(route):
        captured.append(route.request.post_data_json)
        route.fulfill(
            status=201,
            content_type="application/json",
            body=json.dumps({"ok": True, "stored": True, "message": "Early access recorded."}),
        )

    page.route("**/api/waitlist", _mock_waitlist)
    page.goto(f"{site_url}/tools/json-log-sanitizer/", wait_until="networkidle")

    page.click("#mt-json-sample")
    parsed = json.loads(page.locator("#mt-json-output").input_value())
    assert parsed["request"]["headers"]["Authorization"] == "Bearer ***REDACTED***"
    assert parsed["request"]["headers"]["X-Api-Key"] == "***REDACTED***"
    assert parsed["request"]["body"]["email"] == "***EMAIL***"
    assert parsed["request"]["body"]["ssn"] == "***SSN***"
    assert parsed["request"]["body"]["password"] == "***REDACTED***"

    # Verify Pre-LLC Early Access waitlist form submits to POST /api/waitlist
    page.fill("#wl-json-log-sanitizer-email", "security-team@example.org")
    page.click("form[data-inline-waitlist] button[type='submit']")
    expect(page.locator("form[data-inline-waitlist] [data-inline-waitlist-msg]")).to_be_visible()
    assert len(captured) == 1
    assert captured[0]["email"] == "security-team@example.org"
    assert captured[0]["page"] == "/tools/json-log-sanitizer/"
    context.close()
