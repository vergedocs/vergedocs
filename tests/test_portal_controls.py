"""Exercise the four interactive portals offline with the site's declared CSP."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from scripts import build_security_sbom

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
ORIGIN = "https://vergedocs.com"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    rules = (SITE / "_headers").read_text(encoding="utf-8")
    global_rules = rules.split("\n/*\n", 1)[1].split("\n\n", 1)[0]
    headers = dict(line.strip().split(": ", 1) for line in global_rules.splitlines())
    csp = headers["Content-Security-Policy"]
    scripts = next(rule.strip() for rule in csp.split(";") if rule.strip().startswith("script-src "))
    assert "'self'" in scripts and "'unsafe-inline'" not in scripts

    def local_only(route):
        if not route.request.url.startswith(ORIGIN + "/"):
            return route.abort()
        path = SITE / urlsplit(route.request.url).path.lstrip("/")
        if path.is_dir():
            path /= "index.html"
        route.fulfill(path=path, headers=headers)

    with browser.new_page() as tab:
        errors = []
        tab.on("pageerror", lambda error: errors.append(str(error)))
        tab.route("**/*", local_only)
        tab.add_init_script("""
            window.violations = [];
            document.addEventListener("securitypolicyviolation", event => {
                window.violations.push([event.effectiveDirective, event.blockedURI]);
            });
        """)
        yield tab
        assert tab.evaluate("window.violations") == []
        assert errors == []


def test_benchmark_filter(page):
    page.goto(ORIGIN + "/benchmarks/")
    visible = page.locator("[data-b60-table] tbody tr:visible")
    expect(visible).to_have_count(42)
    page.locator('[data-b60-filter="adv"]').click()
    expect(visible).to_have_count(18)
    page.locator('[data-b60-filter="all"]').click()
    expect(visible).to_have_count(60)


def test_mobile_docs_jump(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(ORIGIN + "/docs/")
    heading = page.locator("#node-sdk h2")
    expect(heading).not_to_be_in_viewport()
    page.locator("[data-docs-jump]").select_option("#node-sdk")
    expect(heading).to_be_in_viewport()


def test_roi_preset(page):
    page.goto(ORIGIN + "/roi/")
    page.locator('[data-roi-preset="1000000"]').click()
    expect(page.locator("[data-roi-pages-val]")).to_have_text("1,000,000 pages/mo")
    expect(page.locator("[data-roi-annual-pages]")).to_have_text("12.0M pages / year")


@pytest.fixture(scope="module")
def sbom():
    return json.loads(build_security_sbom.SBOM.read_text(encoding="utf-8"))


def test_published_inventory_is_current(sbom):
    html = (SITE / "security/index.html").read_text(encoding="utf-8")
    assert build_security_sbom.render_page(html, sbom) == html, "Run python3 scripts/build_security_sbom.py"


def test_inventory_filter(page, sbom):
    page.goto(ORIGIN + "/security/")
    components = sbom["components"]
    core = [c["name"] for c in components if c["name"].startswith("vergedocs-airgap/")]
    rows = page.locator("[data-sbom-table] tbody tr:visible")
    expect(rows).to_have_count(len(components))
    page.locator('[data-sbom-filter="core"]').click()
    expect(rows.locator("td:first-child")).to_have_text(core)
    page.locator('[data-sbom-filter="all"]').click()
    cells = rows.evaluate_all("rows => rows.map(row => Array.from(row.cells, cell => cell.textContent))")
    for row, component in zip(cells, components, strict=True):
        name, _, kind, version, detail = row
        assert (name, kind, version) == (component["name"], component["type"], component["version"])
        for digest in component.get("hashes", []):
            if digest["alg"] == "SHA-256":
                assert detail == digest["content"]
