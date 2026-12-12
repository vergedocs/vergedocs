"""Playwright E2E tests for VergeDocs Viral Interactive Free Tools.

Verifies:
  1. /tools/iris-error-debugger/     (IRS 2026 IRIS Rejection-Code & CSV Pre-Flight Validator)
  2. /tools/m365-smtp-fix-generator/ (M365 535 5.7.139 & 550 5.7.68 Copier Remediation Generator)
  3. /tools/pub-eol-calculator/      (Microsoft Publisher Oct 2026 EOL Migration Cost & Risk Calculator)

Checks interactive flows, zero console/page errors, zero outbound network requests
during client-side analysis, JSON-LD (SoftwareApplication + FAQPage), canonical URLs,
sitemap presence, clean-room copy hygiene, and 0px horizontal overflow at Desktop
(1280x800) and Mobile (390x844).
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import socketserver
import threading
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"

TOOL_PAGES = [
    ("/tools/iris-error-debugger/", "https://vergedocs.com/tools/iris-error-debugger/"),
    ("/tools/m365-smtp-fix-generator/", "https://vergedocs.com/tools/m365-smtp-fix-generator/"),
    ("/tools/pub-eol-calculator/", "https://vergedocs.com/tools/pub-eol-calculator/"),
]

# Encoded hygiene blocklist tokens so test file itself stays clean-room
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


@pytest.fixture(scope="module")
def site_url():
    handler = functools.partial(_QuietHandler, directory=str(SITE_DIR))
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


def _attach_waitlist_mock(page, captured_payloads: list):
    def _handle(route):
        body = route.request.post_data_json
        captured_payloads.append(body)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "stored": True}),
        )

    page.route("**/api/waitlist", _handle)


def test_sitemap_includes_all_three_viral_tools():
    sitemap_text = (SITE_DIR / "sitemap.xml").read_text(encoding="utf-8")
    locs = re.findall(r"<loc>(.*?)</loc>", sitemap_text)
    assert len(locs) >= 145, f"Expected >= 145 sitemap URLs, got {len(locs)}"
    assert len(locs) == len(set(locs)), "Duplicate URLs detected in sitemap.xml"
    for _, canonical in TOOL_PAGES:
        assert canonical in locs, f"Missing {canonical} from sitemap.xml"


@pytest.mark.parametrize("path,canonical", TOOL_PAGES)
@pytest.mark.parametrize(
    "viewport",
    [
        {"width": 1280, "height": 800},
        {"width": 390, "height": 844},
    ],
)
def test_seo_hygiene_zero_errors_and_no_overflow(browser, site_url, path, canonical, viewport):
    context = browser.new_context(viewport=viewport)
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    resp = page.goto(f"{site_url}{path}", wait_until="networkidle")
    assert resp is not None and resp.status == 200

    # Canonical check
    href = page.locator('link[rel="canonical"]').get_attribute("href")
    assert href == canonical

    # JSON-LD check (SoftwareApplication + FAQPage)
    ld_scripts = page.locator('script[type="application/ld+json"]').all_inner_texts()
    types = set()
    for raw in ld_scripts:
        data = json.loads(raw)
        if isinstance(data, dict) and "@type" in data:
            types.add(data["@type"])
    assert "SoftwareApplication" in types, f"Missing SoftwareApplication JSON-LD on {path}"
    assert "FAQPage" in types, f"Missing FAQPage JSON-LD on {path}"

    # Clean-room copy & copyright check
    body_text = page.locator("body").inner_text().lower()
    assert "© 2026 vergedocs" in body_text
    for forbidden in FORBIDDEN_PATTERNS:
        assert forbidden not in body_text, f"Forbidden token found on {path}"

    # 0px horizontal overflow check
    metrics = page.evaluate(
        "() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth })"
    )
    assert metrics["scrollWidth"] <= metrics["innerWidth"], (
        f"Horizontal overflow on {path} @ {viewport}: "
        f"scrollWidth={metrics['scrollWidth']} > innerWidth={metrics['innerWidth']}"
    )

    assert console_errors == [], f"Console errors on {path}: {console_errors}"
    assert page_errors == [], f"Page errors on {path}: {page_errors}"
    context.close()


def test_iris_error_debugger_interactive_flows(browser, site_url, tmp_path):
    context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    waitlist_payloads: list = []
    _attach_waitlist_mock(page, waitlist_payloads)

    page.goto(f"{site_url}/tools/iris-error-debugger/", wait_until="networkidle")

    # Monitor network requests AFTER initial load to verify 0 outbound requests during analysis
    runtime_requests: list[str] = []
    page.on("request", lambda req: runtime_requests.append(req.url))

    # 1. Sample broken CSV auto-loaded
    assert "6" in page.locator("[data-iris-kpis]").inner_text()
    issues_text = page.locator("[data-iris-issues-wrap]").inner_text()
    assert "IRIS-ZIP-004" in issues_text
    assert "IRIS-TIN-003" in issues_text
    assert "IRIS-FAT-007" in issues_text
    assert "IRIS-DUP-011" in issues_text

    # 2. Severity filtering
    page.locator('[data-iris-sev-filter="warning"]').click()
    warn_text = page.locator("[data-iris-issues-wrap]").inner_text()
    assert "IRIS-EMP-016" in warn_text
    page.locator('[data-iris-sev-filter="all"]').click()

    # 3. Upload a fake .xlsx PK ZIP container renamed to .csv -> IRIS-CSV-001
    fake_xlsx = tmp_path / "excel_renamed.csv"
    fake_xlsx.write_bytes(b"PK\x03\x04fake-xlsx-zip-content")
    page.locator("[data-iris-file]").set_input_files(str(fake_xlsx))
    expect(page.locator("[data-iris-issues-wrap]")).to_contain_text("IRIS-CSV-001")
    expect(page.locator("[data-iris-issues-wrap]")).to_contain_text("File uploaded must be in CSV format")

    # 4. Upload a 105-row CSV -> IRIS-CSV-002 (>100-row portal limit, 2 batches)
    big_csv = tmp_path / "over_100_rows.csv"
    header = "Form_Type,Tax_Year,Payer_TIN,Recipient_TIN,Recipient_Name,Recipient_State,Recipient_ZIP,Box1_Amount,FATCA_Indicator,Sequence_Number"
    lines = [header] + [
        f"1099-NEC,2026,842910451,{100000001 + i},Vendor {i} LLC,MA,02138,1250.00,,{i + 1}"
        for i in range(105)
    ]
    big_csv.write_text("\n".join(lines), encoding="utf-8")
    page.locator("[data-iris-file]").set_input_files(str(big_csv))
    expect(page.locator("[data-iris-issues-wrap]")).to_contain_text("IRIS-CSV-002")
    expect(page.locator("[data-iris-kpis]")).to_contain_text("105")

    # 5. Download Compliance Check Report
    with page.expect_download() as dl_info:
        page.locator("[data-iris-download-report]").click()
    dl = dl_info.value
    assert dl.suggested_filename.endswith(".html")
    report_html = Path(dl.path()).read_text(encoding="utf-8")
    assert "over_100_rows.csv" in report_html
    assert "IRIS-CSV-002" in report_html

    # 5b. Codex #17 Regression: "Payer TIN Type" must NEVER collide with "Payer Taxpayer ID Number",
    #     both dashed (12-3456789 / 123-45-6789) and raw 9-digit TINs must pass cleanly,
    #     and invalid/duplicate TINs must be MASKED in BOTH DOM and downloaded HTML Compliance Report!
    official_clean_csv = tmp_path / "official_iris_dashed_clean.csv"
    official_clean_csv.write_text(
        "\n".join(
            [
                "Form Type,Tax Year,Payer TIN Type,Payer Taxpayer ID Number,Recipient TIN Type,Recipient Taxpayer ID Number,Recipient Name,Recipient State,Recipient ZIP Code,Box 1 Nonemployee Compensation,FATCA Indicator,Sequence Number",
                "1099-NEC,2026,EIN,12-3456789,SSN,123-45-6789,Vendor Alpha LLC,MA,02138,4500.00,,1",
                "1099-NEC,2026,EIN,842910451,EIN,98-7654321,Vendor Beta Inc,NY,10001,7200.50,,2",
                "1099-NEC,2026,EIN,842910451,SSN,555443333,Vendor Gamma LLC,TX,78701,1900.00,,3",
            ]
        ),
        encoding="utf-8",
    )
    page.locator("[data-iris-file]").set_input_files(str(official_clean_csv))
    expect(page.locator("[data-iris-issues-wrap]")).to_contain_text("PASS")
    assert "0" in page.locator("[data-iris-kpis] .vd-w1-kpi").nth(1).inner_text()

    sensitive_bad_csv = tmp_path / "sensitive_bad_tins.csv"
    sensitive_bad_csv.write_text(
        "\n".join(
            [
                "Form Type,Tax Year,Payer TIN Type,Payer Taxpayer ID Number,Recipient TIN Type,Recipient Taxpayer ID Number,Recipient Name,Recipient State,Recipient ZIP Code,Box 1 Nonemployee Compensation",
                "1099-NEC,2026,EIN,12-3456789,SSN,48219034,Vendor Masked One,MA,02138,1500.00",
                "1099-NEC,2026,EIN,12-3456789,SSN,666-77-8888,Vendor Dup A,MA,02138,1200.00",
                "1099-NEC,2026,EIN,12-3456789,SSN,666-77-8888,Vendor Dup B,MA,02138,1300.00",
                "1099-NEC,2026,EIN,12-3456789,EIN,1234-56789,Vendor Bad Dash,MA,02138,900.00",
            ]
        ),
        encoding="utf-8",
    )
    page.locator("[data-iris-file]").set_input_files(str(sensitive_bad_csv))
    expect(page.locator("[data-iris-issues-wrap]")).to_contain_text("****9034")
    dom_issues = page.locator("[data-iris-issues-wrap]").inner_text()
    for leaked in ("48219034", "048219034", "666-77-8888", "666778888", "1234-56789", "123456789"):
        assert leaked not in dom_issues, f"Unmasked TIN {leaked} leaked in DOM issues!"
    assert "***-**-8888" in dom_issues

    with page.expect_download() as dl_masked_info:
        page.locator("[data-iris-download-report]").click()
    masked_report_html = Path(dl_masked_info.value.path()).read_text(encoding="utf-8")
    for leaked in ("48219034", "048219034", "666-77-8888", "666778888", "1234-56789", "123456789"):
        assert leaked not in masked_report_html, f"Unmasked TIN {leaked} leaked in downloaded HTML report!"
    assert "****9034" in masked_report_html
    assert "***-**-8888" in masked_report_html

    # 6. Searchable 16-error database
    assert "Showing 16 of 16 errors" in page.locator("[data-iris-db-count]").inner_text()
    page.locator("[data-iris-search]").fill("FATCA filing requirement")
    assert "Showing 1 of 16 errors" in page.locator("[data-iris-db-count]").inner_text()
    card = page.locator('[data-iris-code="IRIS-FAT-007"]')
    card.click()
    assert "Exact Fix:" in card.inner_text()
    page.locator("[data-iris-search]").fill("")
    page.locator('[data-iris-cat="tin-zip"]').click()
    assert "Showing 3 of 16 errors" in page.locator("[data-iris-db-count]").inner_text()

    # Assert ZERO network requests during all file parsing, report download, and DB searches
    non_blob_reqs = [u for u in runtime_requests if not u.startswith("blob:")]
    assert non_blob_reqs == [], f"Unexpected outbound network requests during IRIS analysis: {non_blob_reqs}"

    # 7. Waitlist modal POST /api/waitlist wiring
    page.locator('[data-checkout-slot="1099-standard-stripe"]').click()
    page.locator("#vd-lead-email").fill("cpa@example-firm.com")
    page.locator("#vd-lead-company").fill("Harbor Tax Group")
    page.locator("[data-modal-submit]").click()
    page.locator("[data-modal-result]").wait_for(state="visible")
    assert len(waitlist_payloads) == 1
    assert waitlist_payloads[0]["slot"] == "1099-standard-stripe"

    assert console_errors == []
    assert page_errors == []
    context.close()


def test_wave1_structured_data(browser, site_url):
    page = browser.new_page()
    origin = "https://vergedocs.com"

    def schemas(path):
        page.goto(site_url + path, wait_until="domcontentloaded")
        scripts = page.locator('head script[type="application/ld+json"]').all_text_contents()
        nodes = [json.loads(script) for script in scripts]
        assert all(node["@context"] == "https://schema.org" for node in nodes)
        by_type = {node["@type"]: node for node in nodes}
        assert len(by_type) == len(nodes), f"Duplicate schema on {path}"
        return by_type

    org = schemas("/")["Organization"]
    assert org["name"] == "VergeDocs"
    assert org["url"] == origin + "/"
    assert org["@id"] == org["url"] + "#organization"
    assert org["logo"].startswith(origin + "/assets/")
    assert (SITE_DIR / org["logo"].removeprefix(origin + "/")).is_file()
    for contact in org["contactPoint"]:
        assert page.locator(f'a[href="mailto:{contact["email"]}"]').count()

    for slug in ("1099-converter", "scan-relay", "publisher-rescue"):
        nodes = schemas(f"/tools/{slug}/")
        assert nodes["FAQPage"]["mainEntity"]
        app = nodes["SoftwareApplication"]
        video = nodes["VideoObject"]
        canonical = page.locator('link[rel="canonical"]').get_attribute("href")
        assert app["url"] == canonical
        assert app["@id"] == canonical + "#software"
        assert app["applicationCategory"] and app["operatingSystem"] and app["featureList"]
        for node in (app, video):
            assert node["publisher"]["@id"] == org["@id"]
            assert node["name"] and node["description"]

        pricing = page.locator('section[id$="-pricing"]')
        cards = pricing.locator("article").filter(has=page.locator(".vd-price-num")).all()
        assert len(cards) == len(app["offers"]) > 0
        for offer, card in zip(app["offers"], cards):
            assert offer["@type"] == "Offer" and offer["priceCurrency"] == "USD"
            assert offer["url"] == canonical + "#" + pricing.get_attribute("id")
            assert offer["name"] == card.locator("h3").text_content()
            assert "$" + offer["price"] == card.locator(".vd-price-num").text_content()

        assert app["subjectOf"]["@id"] == video["@id"] == canonical + "#demo-walkthrough"
        assert video["about"]["@id"] == app["@id"]
        assert datetime.fromisoformat(video["uploadDate"]).tzinfo is not None
        assert re.fullmatch(r"PT[1-9]\d*(?:\.\d+)?S", video["duration"])
        player = page.locator("#demo-walkthrough video")
        assert video["thumbnailUrl"] == origin + player.get_attribute("poster")
        assert video["contentUrl"] == origin + player.locator("source").get_attribute("src")
        for key in ("thumbnailUrl", "contentUrl"):
            assert (SITE_DIR / video[key].removeprefix(origin + "/")).is_file()
    page.close()


def test_all_copier_guides_preselect_brand(browser, site_url):
    guides = sorted((SITE_DIR / "copiers").glob("*/index.html"))
    assert len(guides) == 30
    page = browser.new_page()
    for guide in guides:
        slug = guide.parent.name
        brand = slug.split("-")[0]
        page.goto(f"{site_url}/copiers/{slug}/", wait_until="domcontentloaded")
        vendor = page.locator("h1").inner_text().split()[0]
        links = page.locator('a[href^="/tools/m365-smtp-fix-generator/"]')
        target = f"/tools/m365-smtp-fix-generator/?brand={brand}"
        assert links.evaluate_all("els => els.map(a => a.getAttribute('href'))") == [target, target], slug
        links.first.click()
        page.wait_for_url(site_url + target, wait_until="domcontentloaded")
        assert page.locator("[data-fix-brand]").input_value() == brand, slug
        label = page.locator("[data-fix-brand] option:checked").text_content()
        assert vendor in label, slug
        for output in ("diag-title", "ps-out", "portal-title", "checklist-items"):
            assert label in page.locator(f"[data-fix-{output}]").text_content(), slug
    page.close()


def test_brand_query_defaults_and_manual_override(browser, site_url):
    page = browser.new_page()
    url = site_url + "/tools/m365-smtp-fix-generator/"
    select = page.locator("[data-fix-brand]")
    for query in ("", "?brand=", "?brand=unknown", "?brand=constructor", "?brand=__proto__"):
        page.goto(url + query, wait_until="domcontentloaded")
        assert select.input_value() == "ricoh"
    for alias, brand in (("pfu", "fujitsu"), ("savin", "lanier"), ("konica-minolta", "konica")):
        page.goto(url + "?brand=" + alias, wait_until="domcontentloaded")
        assert select.input_value() == brand
    page.goto(url + "?ref=guide&brand=%20CaNoN%20#fix-generator", wait_until="domcontentloaded")
    assert select.input_value() == "canon"
    select.select_option("brother")
    page.locator("[data-fix-error]").select_option("550")
    assert select.input_value() == "brother"
    assert "Brother" in page.locator("[data-fix-diag-title]").inner_text()
    page.close()


def test_m365_smtp_fix_generator_interactive_flows(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    waitlist_payloads: list = []
    _attach_waitlist_mock(page, waitlist_payloads)

    page.goto(f"{site_url}/tools/m365-smtp-fix-generator/", wait_until="networkidle")

    runtime_requests: list[str] = []
    page.on("request", lambda req: runtime_requests.append(req.url))

    # 1. Verify all 11 required copier brands exist
    brand_values = page.locator("[data-fix-brand] option").evaluate_all("els => els.map(e => e.value)")
    expected_brands = {
        "ricoh", "canon", "brother", "hp", "xerox",
        "konica", "kyocera", "sharp", "toshiba", "lexmark", "epson",
    }
    assert expected_brands.issubset(set(brand_values))

    # 2. Customize brand, error code, tenant domain, and scanner address
    page.locator("[data-fix-brand]").select_option("kyocera")
    page.locator("[data-fix-error]").select_option("550")
    page.locator("[data-fix-domain]").fill("acme-mfg.example")
    page.locator("[data-fix-sender]").fill("copier1@acme-mfg.example")

    ps_text = page.locator("[data-fix-ps-out]").inner_text()
    assert "Kyocera (TASKalfa / ECOSYS)" in ps_text
    assert "acme-mfg.example" in ps_text
    assert "copier1@acme-mfg.example" in ps_text
    assert "Get-InboundConnector" in ps_text
    assert "RejectDirectSend" in ps_text

    # 3. Download .ps1 script
    with page.expect_download() as dl_info:
        page.locator("[data-fix-download-ps]").click()
    dl = dl_info.value
    assert dl.suggested_filename == "vergedocs-m365-check-kyocera-550.ps1"
    ps_downloaded = Path(dl.path()).read_text(encoding="utf-8")
    assert "copier1@acme-mfg.example" in ps_downloaded

    # 4. Switch to Printer Web-UI Checklist tab & interact with checkboxes
    page.locator('[data-fix-tab="checklist"]').click()
    assert "Command Center RX" in page.locator("[data-fix-portal-title]").inner_text()
    checkboxes = page.locator("[data-fix-check-id]")
    assert checkboxes.count() == 6
    checkboxes.nth(0).check()
    checkboxes.nth(1).check()
    assert "2 / 6 completed" in page.locator("[data-fix-progress]").inner_text()

    # 5. Check HVE & 451 modes
    page.locator('[data-fix-tab="powershell"]').click()
    page.locator("[data-fix-error]").select_option("hve")
    assert "10 MB" in page.locator("[data-fix-diag-copy]").inner_text()
    page.locator("[data-fix-error]").select_option("451")
    assert "STARTTLS" in page.locator("[data-fix-diag-title]").inner_text()

    # 0 outbound network requests during all interactive steps
    non_blob_reqs = [u for u in runtime_requests if not u.startswith("blob:")]
    assert non_blob_reqs == [], f"Unexpected network requests in M365 generator: {non_blob_reqs}"

    # 6. Waitlist modal check
    page.locator('[data-checkout-slot="scan-relay-single-stripe"]').click()
    page.locator("#vd-lead-email").fill("it@acme-mfg.example")
    page.locator("#vd-lead-company").fill("Acme Manufacturing")
    page.locator("[data-modal-submit]").click()
    page.locator("[data-modal-result]").wait_for(state="visible")
    assert len(waitlist_payloads) == 1
    assert waitlist_payloads[0]["slot"] == "scan-relay-single-stripe"

    assert console_errors == []
    assert page_errors == []
    context.close()


def test_pub_eol_calculator_interactive_flows(browser, site_url):
    context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    waitlist_payloads: list = []
    _attach_waitlist_mock(page, waitlist_payloads)

    page.goto(f"{site_url}/tools/pub-eol-calculator/", wait_until="networkidle")

    runtime_requests: list[str] = []
    page.on("request", lambda req: runtime_requests.append(req.url))

    # 1. Verify default calculations (250 files, 4 pages, 1 seat, $65/hr, 5 min/file QA, docx)
    #    Manual = 250 hrs ($16,250), License = $49 Solo, QA = 20.83h ($1,354), Net = $14,847
    assert page.locator("[data-calc-manual-cost]").inner_text() == "$16,250"
    assert page.locator("[data-calc-vd-cost]").inner_text() == "$49"
    assert "Solo" in page.locator("[data-calc-vd-tier]").inner_text()
    assert page.locator("[data-calc-savings]").inner_text() == "$14,847"
    assert "Net range:" in page.locator("[data-calc-savings-range]").inner_text()

    # 2. Codex #29 Regression: 1 seat with 1,200 files & CRITICAL urgency MUST stay $49 Solo!
    page.locator("[data-calc-files-num]").fill("1200")
    page.locator("[data-calc-pages-num]").fill("6")
    page.locator("[data-calc-rate-num]").fill("85")
    page.locator("[data-calc-format]").select_option("idml")
    page.locator('[data-calc-urgency="critical"]').click()

    assert "1,200 files" in page.locator("[data-calc-files-out]").inner_text()
    assert page.locator("[data-calc-vd-cost]").inner_text() == "$49"
    assert "Solo" in page.locator("[data-calc-vd-tier]").inner_text()
    assert "CRITICAL RISK" in page.locator("[data-calc-risk-pill]").inner_text().upper()

    # 2b. Seat boundaries: 2-5 seats -> $149 Team; 6+ seats -> $299 Agency
    page.locator("[data-calc-seats-num]").fill("5")
    assert page.locator("[data-calc-vd-cost]").inner_text() == "$149"
    assert "Team" in page.locator("[data-calc-vd-tier]").inner_text()

    page.locator("[data-calc-seats-num]").fill("6")
    assert page.locator("[data-calc-vd-cost]").inner_text() == "$299"
    assert "Agency" in page.locator("[data-calc-vd-tier]").inner_text()

    # 2c. Codex #30 Regression: high QA review labor on tiny archive displays genuine negative savings
    neg_metrics = page.evaluate(
        "() => window.VergeDocsPubEolCalc.computeMetrics({ files: 5, pages: 1, seats: 1, rate: 80, reviewMins: 25, format: 'pdf', urgency: 'standard' })"
    )
    assert neg_metrics["netSavings"] < 0
    assert neg_metrics["netSavingsLow"] < 0

    # 3. Download Executive Migration Brief (HTML)
    with page.expect_download() as dl_info:
        page.locator("[data-calc-download-brief]").click()
    dl = dl_info.value
    assert dl.suggested_filename == "vergedocs-publisher-eol-executive-brief.html"
    brief_html = Path(dl.path()).read_text(encoding="utf-8")
    assert "Executive Migration Brief" in brief_html
    assert "1,200" in brief_html
    assert "$299" in brief_html
    assert "QA/layout review" in brief_html
    assert "Net Range" in brief_html
    assert "VergeDocs" in brief_html

    # 0 outbound network requests during calculations & brief export
    non_blob_reqs = [u for u in runtime_requests if not u.startswith("blob:")]
    assert non_blob_reqs == [], f"Unexpected network requests in Publisher EOL calculator: {non_blob_reqs}"

    # 4. Waitlist modal check (dynamically switched to Agency slot)
    waitlist = page.locator("[data-calc-waitlist-btn]")
    expect(waitlist).to_have_attribute("href", "/tools/publisher-rescue/#publisher-pricing")
    waitlist.click()
    page.locator("#vd-lead-email").fill("director@school-district.org")
    page.locator("#vd-lead-company").fill("Oakridge School District")
    page.locator("[data-modal-submit]").click()
    page.locator("[data-modal-result]").wait_for(state="visible")
    assert len(waitlist_payloads) == 1
    assert waitlist_payloads[0]["slot"] == "publisher-rescue-org-stripe"

    assert console_errors == []
    assert page_errors == []
    context.close()
