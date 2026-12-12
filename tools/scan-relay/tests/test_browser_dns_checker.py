"""Playwright Browser QA & Functional Tests for /tools/scan-relay/ Live M365 DNS Checker.

Mocks https://cloudflare-dns.com/dns-query* cleanly for deterministic offline CI reliability.
Verifies:
  1. Strict domain validation & XSS payload rejection (<script>alert(1)</script>, HTML injection,
     and untrusted DNS TXT record strings) with zero script execution and zero DoH leakage.
  2. Offline Sample M365 Domain preset (zero network requests) + relay.json handoff into
     #fleet-diagnostic + Markdown ticket summary generation & copy.
  3. Mocked live Cloudflare DoH response (contoso-mail-com.mail.protection.outlook.com,
     v=spf1 include:spf.protection.outlook.com -all, v=DMARC1; p=reject;) accurately detects
     Exchange Online MX, Direct Send endpoint, strict -all SPF, p=reject DMARC, 550 5.7.68 risk,
     Entra HVE 10 MB comparison, and clean Markdown ticket summary.
  4. RFC 7208 >10 SPF DNS lookup PermError detection.
  5. Desktop (1280x800) & Mobile (390x844) QA on /tools/scan-relay/: 0 console errors,
     0 page errors, 0px horizontal overflow (before and after scorecard render), and full
     preservation of existing Scan Relay wizard, demo video, checkout slots, .exe link, and
     30-day guarantee.
"""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


class _LocalSiteServer:
    """Ephemeral 127.0.0.1 HTTP server serving site/ for browser tests."""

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


@pytest.fixture(scope="module")
def site_url():
    with _LocalSiteServer(SITE_DIR) as srv:
        yield srv.base_url


def _fulfill_doh(route, records_by_key: dict[tuple[str, str], dict], seen: list[dict]) -> None:
    parsed = urlparse(route.request.url)
    qs = parse_qs(parsed.query)
    name = (qs.get("name") or [""])[0].lower()
    qtype = (qs.get("type") or [""])[0].upper()
    seen.append(
        {
            "name": name,
            "type": qtype,
            "accept": route.request.headers.get("accept", ""),
        }
    )
    payload = records_by_key.get((name, qtype), {"Status": 0, "Answer": []})
    route.fulfill(
        status=200,
        content_type="application/dns-json",
        body=json.dumps(payload),
    )


def test_rejects_invalid_domains_and_xss_payloads(site_url: str) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        dialogs: list[str] = []
        doh_calls: list[dict] = []

        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
        page.route(
            "https://cloudflare-dns.com/dns-query*",
            lambda r: _fulfill_doh(r, {}, doh_calls),
        )

        page.goto(f"{site_url}/tools/scan-relay/", wait_until="networkidle")

        invalid_inputs = [
            "",
            "<script>alert(1)</script>",
            "\"><img src=x onerror=window.__xss=1>.com",
            "https://contoso.com/login",
            "contoso..com",
            "localhost",
            "192.168.1.1",
        ]

        for bad in invalid_inputs:
            page.fill("[data-dns-input]", bad)
            page.click("[data-dns-submit]")
            status = page.locator("[data-dns-status]")
            assert status.get_attribute("role") == "alert"
            assert status.inner_text().strip() != ""
            assert page.locator("[data-dns-results]").is_hidden()

        assert doh_calls == [], f"Invalid domains must never trigger DoH calls: {doh_calls}"
        assert dialogs == [], f"Unexpected alert dialog triggered: {dialogs}"
        assert page.evaluate("() => Boolean(window.__xss)") is False
        assert console_errors == []
        assert page_errors == []

        # Also verify untrusted HTML inside a mocked DNS TXT record is strictly text-escaped
        xss_records = {
            ("safe-test.example", "MX"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "safe-test.example.",
                        "type": 15,
                        "TTL": 300,
                        "data": "10 safe-test-example.mail.protection.outlook.com.",
                    }
                ],
            },
            ("safe-test.example", "TXT"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "safe-test.example.",
                        "type": 16,
                        "TTL": 300,
                        "data": "\"v=spf1 include:spf.protection.outlook.com <img src=x onerror=window.__dnsXss=1> -all\"",
                    }
                ],
            },
            ("_dmarc.safe-test.example", "TXT"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "_dmarc.safe-test.example.",
                        "type": 16,
                        "TTL": 300,
                        "data": "\"v=DMARC1; p=reject; rua=mailto:a@b.example <script>window.__dnsXss=2</script>\"",
                    }
                ],
            },
        }
        page.unroute("https://cloudflare-dns.com/dns-query*")
        page.route(
            "https://cloudflare-dns.com/dns-query*",
            lambda r: _fulfill_doh(r, xss_records, doh_calls),
        )

        page.fill("[data-dns-input]", "safe-test.example")
        page.click("[data-dns-submit]")
        page.locator("[data-dns-verdict]").wait_for(state="visible")

        assert page.evaluate("() => Boolean(window.__dnsXss)") is False
        assert page.locator("[data-dns-results] script").count() == 0
        assert page.locator("[data-dns-results] img").count() == 0
        assert console_errors == []
        assert page_errors == []

        browser.close()


def test_sample_preset_and_mocked_live_m365_dns_audit(site_url: str) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        doh_calls: list[dict] = []

        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # Stub navigator.clipboard so copy button can be verified deterministically
        page.add_init_script(
            """
            window.__copiedText = "";
            Object.defineProperty(navigator, "clipboard", {
              value: {
                writeText: function (txt) {
                  window.__copiedText = txt;
                  return Promise.resolve();
                }
              },
              configurable: true
            });
            """
        )

        mock_records = {
            ("contoso-mail.com", "MX"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "contoso-mail.com.",
                        "type": 15,
                        "TTL": 3600,
                        "data": "0 contoso-mail-com.mail.protection.outlook.com.",
                    }
                ],
            },
            ("contoso-mail.com", "TXT"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "contoso-mail.com.",
                        "type": 16,
                        "TTL": 3600,
                        "data": "\"v=spf1 include:spf.protection.outlook.com -all\"",
                    }
                ],
            },
            ("_dmarc.contoso-mail.com", "TXT"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "_dmarc.contoso-mail.com.",
                        "type": 16,
                        "TTL": 3600,
                        "data": "\"v=DMARC1; p=reject;\"",
                    }
                ],
            },
            ("spf-heavy.example", "MX"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "spf-heavy.example.",
                        "type": 15,
                        "TTL": 300,
                        "data": "10 spf-heavy-example.mail.protection.outlook.com.",
                    }
                ],
            },
            ("spf-heavy.example", "TXT"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "spf-heavy.example.",
                        "type": 16,
                        "TTL": 300,
                        "data": (
                            "\"v=spf1 include:spf.protection.outlook.com "
                            "include:a1.example include:a2.example include:a3.example "
                            "include:a4.example include:a5.example include:a6.example "
                            "include:a7.example include:a8.example include:a9.example "
                            "include:a10.example ~all\""
                        ),
                    }
                ],
            },
            ("_dmarc.spf-heavy.example", "TXT"): {
                "Status": 0,
                "Answer": [
                    {
                        "name": "_dmarc.spf-heavy.example.",
                        "type": 16,
                        "TTL": 300,
                        "data": "\"v=DMARC1; p=quarantine; pct=100\"",
                    }
                ],
            },
        }

        page.route(
            "https://cloudflare-dns.com/dns-query*",
            lambda r: _fulfill_doh(r, mock_records, doh_calls),
        )

        page.goto(f"{site_url}/tools/scan-relay/", wait_until="networkidle")

        # 1. Offline Sample Preset (must make zero DoH requests)
        page.click("[data-dns-sample]")
        page.locator("[data-dns-verdict='fail']").wait_for(state="visible")
        assert doh_calls == [], "Sample preset must work completely offline"

        sample_text = page.locator("[data-dns-results]").inner_text()
        assert "contoso-com.mail.protection.outlook.com" in sample_text
        assert "STRICT -ALL" in sample_text
        assert "P=REJECT" in sample_text
        assert "550 5.7.68" in sample_text

        # 2. Mocked Live M365 DNS response
        page.fill("[data-dns-input]", "contoso-mail.com")
        page.click("[data-dns-submit]")
        page.locator("[data-dns-results]", has_text="contoso-mail-com.mail.protection.outlook.com:25").wait_for(state="visible")

        assert len(doh_calls) == 3
        called_pairs = {(c["name"], c["type"]) for c in doh_calls}
        assert called_pairs == {
            ("contoso-mail.com", "MX"),
            ("contoso-mail.com", "TXT"),
            ("_dmarc.contoso-mail.com", "TXT"),
        }
        assert all("application/dns-json" in c["accept"] for c in doh_calls)

        live_text = page.locator("[data-dns-results]").inner_text()
        assert "contoso-mail-com.mail.protection.outlook.com:25" in live_text
        assert "M365 MX DETECTED" in live_text
        assert "STRICT -ALL" in live_text
        assert "P=REJECT" in live_text
        assert "550 5.7.68" in live_text
        assert "535 5.7.139" in live_text
        assert "10 MB" in live_text
        assert "Local Graph API OAuth 2.0 Relay" in live_text

        # 3. Copy Diagnostic Summary (.md) button & clean ticket report
        page.click("[data-dns-copy]")
        copied_md = page.evaluate("() => window.__copiedText")
        assert "## M365 Scan-to-Email DNS Diagnostic — `contoso-mail.com`" in copied_md
        assert "contoso-mail-com.mail.protection.outlook.com" in copied_md
        assert "v=spf1 include:spf.protection.outlook.com -all" in copied_md
        assert "v=DMARC1; p=reject;" in copied_md
        assert "550 5.7.68" in copied_md
        assert "Local Graph API OAuth 2.0 Relay" in copied_md

        # 4. Handoff to #fleet-diagnostic relay.json generator (requires real LAN/copier IPs per #15)
        page.click("[data-dns-goto-generator]")
        assert page.locator("#vd-scan-sender").input_value() == "scans@contoso-mail.com"
        assert "withheld" in page.locator("[data-w1-code-out]").inner_text().lower()
        page.fill("#vd-scan-ip", "10.20.30.10")
        page.fill("#vd-scan-allowed-ips", "10.20.30.0/24")
        assert "scans@contoso-mail.com" in page.locator("[data-w1-code-out]").inner_text()

        # 5. RFC 7208 >10 SPF DNS lookup PermError detection
        page.fill("[data-dns-input]", "spf-heavy.example")
        page.click("[data-dns-submit]")
        page.locator("[data-dns-results]", has_text="spf-heavy.example").wait_for(state="visible")
        heavy_text = page.locator("[data-dns-results]").inner_text()
        assert "SPF >10 LOOKUPS" in heavy_text
        assert "11/10" in heavy_text
        assert "P=QUARANTINE" in heavy_text

        assert console_errors == []
        assert page_errors == []

        browser.close()


@pytest.mark.parametrize(
    "viewport",
    [
        {"width": 1280, "height": 800},
        {"width": 390, "height": 844},
    ],
)
def test_desktop_and_mobile_qa_and_page_preservation(site_url: str, viewport: dict[str, int]) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport=viewport)
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []

        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{site_url}/tools/scan-relay/", wait_until="networkidle")

        # Initial layout overflow check
        overflow_before = page.evaluate(
            "() => document.documentElement.scrollWidth - window.innerWidth"
        )
        assert overflow_before <= 0, f"Initial horizontal overflow at {viewport}: {overflow_before}px"

        # Render full diagnostic scorecard using offline sample preset & re-verify overflow
        page.click("[data-dns-sample]")
        page.locator("[data-dns-scorecard]").wait_for(state="visible")

        overflow_after = page.evaluate(
            "() => document.documentElement.scrollWidth - window.innerWidth"
        )
        assert overflow_after <= 0, f"Post-render horizontal overflow at {viewport}: {overflow_after}px"

        # Verify all existing Scan Relay page features remain intact
        assert page.locator("#fleet-diagnostic [data-w1-scan]").count() == 1
        assert page.locator("#demo-walkthrough video").count() == 1
        assert page.locator("#scan-relay-pricing [data-checkout-slot]").count() == 8
        assert page.locator("#fleet-diagnostic [data-w1-rec-btn][data-checkout-slot]").count() == 1
        assert (
            page.locator(
                "a[href='https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe']"
            ).count()
            >= 3
        )
        assert "30-Day Money-Back Guarantee" in page.locator("#scan-relay-pricing").inner_text()

        assert console_errors == [], f"Console errors at {viewport}: {console_errors}"
        assert page_errors == [], f"Page errors at {viewport}: {page_errors}"

        browser.close()


def test_scan_relay_configurator_rbac_150mb_and_tier_routing(site_url: str) -> None:
    """Verify Codex #15 & #29 fixes: Mail.ReadWrite + 150 MB RBAC script, real Object ID/LAN IP, and 251+ -> MSP Unlimited."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{site_url}/tools/scan-relay/", wait_until="networkidle")

        # 1. Expand advanced LAN/RBAC disclosure (collapsed by default per P1-1) and enter real IDs
        adv_details = page.locator("details.vd-w1-advanced")
        if adv_details.count() > 0 and adv_details.get_attribute("open") is None:
            adv_details.locator("summary").click()
        page.fill("#vd-scan-ip", "192.168.50.10")
        page.fill("#vd-scan-allowed-ips", "192.168.50.0/24")
        page.fill("#vd-scan-sender", "scans@clinic-alpha.example")
        page.fill("#vd-scan-appid", "aaaaaaaa-1111-2222-3333-444444444444")
        page.fill("#vd-scan-objid", "bbbbbbbb-5555-6666-7777-888888888888")

        ps_out = page.locator("[data-w1-code-out]").inner_text()
        assert "Application Mail.Send" in ps_out
        assert "Application Mail.ReadWrite" in ps_out
        assert "Set-Mailbox -Identity $SenderMailbox -MaxSendSize 150MB" in ps_out
        assert "bbbbbbbb-5555-6666-7777-888888888888" in ps_out
        assert "aaaaaaaa-1111-2222-3333-444444444444" in ps_out
        assert page.locator("[data-w1-bind-warn]").is_hidden()

        # Loopback 127.0.0.1 shows warning
        page.fill("#vd-scan-ip", "127.0.0.1")
        assert page.locator("[data-w1-bind-warn]").is_visible()
        page.fill("#vd-scan-ip", "192.168.50.10")

        # Switch to relay.json tab -> 150 MB ceiling + custom LAN IP + subnet
        page.click("[data-w1-scan-tab='config']")
        cfg_json = json.loads(page.locator("[data-w1-code-out]").inner_text())
        assert cfg_json["smtp"]["host"] == "192.168.50.10"
        assert cfg_json["smtp"]["max_message_bytes"] == 157286400
        assert "192.168.50.0/24" in cfg_json["smtp"]["allowed_ips"]
        assert cfg_json["graph"]["default_sender"] == "scans@clinic-alpha.example"
        assert cfg_json["graph"]["secret_expiry_warn_days"] == 30

        # 2. Tier routing: 16-250 (single org) -> Multi-Site ($290); 251+ -> MSP Unlimited ($625)!
        page.click("[data-w1-fleet='16-250']")
        assert "Multi-Site ($290 one-time)" in page.locator("[data-w1-rec-name]").inner_text()

        page.click("[data-w1-fleet='251+']")
        assert "MSP Unlimited ($625 one-time)" in page.locator("[data-w1-rec-name]").inner_text()

        # Switching to 1-3 + MSP client ownership also routes to MSP Unlimited ($625)
        page.click("[data-w1-fleet='1-3']")
        assert "Single Site ($99 one-time)" in page.locator("[data-w1-rec-name]").inner_text()
        page.select_option("#vd-scan-ownership", "msp_clients")
        assert "MSP Unlimited ($625 one-time)" in page.locator("[data-w1-rec-name]").inner_text()

        assert console_errors == []
        assert page_errors == []
        browser.close()

