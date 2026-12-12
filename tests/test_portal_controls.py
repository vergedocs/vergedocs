"""Exercise the interactive portals offline with the site's declared CSP."""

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


@pytest.fixture(params=[(1440, 900), (390, 844)], ids=["desktop", "mobile"])
def playground(page, request):
    width, height = request.param
    page.set_viewport_size({"width": width, "height": height})
    page.goto(ORIGIN + "/playground/")
    expect(page.locator("[data-active-format]")).to_contain_text(".xer")
    return page


def test_playground_chunk_scroll_and_slider_limits(playground):
    page = playground
    page.get_by_role("tab", name="Structured Markdown").press("ArrowRight")
    expect(page.get_by_role("tab", name="RAG Chunks JSON")).to_be_focused()
    maximum = page.get_by_role("slider", name="Max Tokens")
    overlap = page.get_by_role("slider", name="Overlap Tokens")
    previews = page.get_by_role("region", name="Chunk previews")
    cards = previews.get_by_role("article")
    for count in (4, 13):
        if count == 13:
            maximum.press("Home")
            overlap.press("Home")
        expect(cards).to_have_count(count)
        assert cards.evaluate_all("cards => cards.every(c => c.scrollHeight <= c.clientHeight)")
        overlap.press("Tab")
        expect(previews).to_be_focused()
        previews.press("End")
        expect(cards.last).to_be_in_viewport()
        previews.press("Home")
        expect(cards.first).to_be_in_viewport()

    overlap.press("End")
    expect(overlap).to_have_attribute("max", "112")
    expect(overlap).to_have_value("112")
    expect(page.locator("[data-overlap-val]")).to_have_text("112")
    config = json.loads(page.locator("[data-chunks-json]").text_content())["chunk_config"]
    assert config == {"max_tokens": 128, "overlap_tokens": 112}
    maximum.press("End")
    expect(overlap).to_have_attribute("max", "128")
    overlap.press("End")
    overlap.press("ArrowLeft")
    expect(overlap).to_have_value("120")
    maximum.press("Home")
    expect(overlap).to_have_value("112")


def test_playground_tabs_and_node_inspection(playground):
    page = playground
    page.locator("[data-sample-id=vsdx]").click()
    expect(page.locator("[data-active-format]")).to_contain_text(".vsdx")
    tabs = page.get_by_role("tab")
    tabs.first.focus()
    for key, index in [("ArrowLeft", 4), ("ArrowRight", 0), ("End", 4), ("Home", 0),
                       ("ArrowRight", 1), ("ArrowRight", 2), ("ArrowRight", 3), ("ArrowRight", 4)]:
        page.keyboard.press(key)
        active = tabs.nth(index)
        expect(active).to_be_focused()
        expect(active).to_have_attribute("aria-selected", "true")
        assert tabs.evaluate_all("els => els.filter(e => e.tabIndex === 0).length") == 1
        panel = page.get_by_role("tabpanel")
        expect(panel).to_have_attribute("id", active.get_attribute("aria-controls"))
        expect(panel).to_have_attribute("aria-labelledby", active.get_attribute("id"))

    page.keyboard.press("Tab")
    expect(page.locator("[data-pg-copy]")).to_be_focused()
    exports = page.get_by_role("group", name="Download formatted exports")
    for suffix in (".md", ".json", ".csv"):
        page.keyboard.press("Tab")
        button = exports.get_by_role("button", name=suffix)
        expect(button).to_be_focused()
        assert "Download" in button.get_attribute("aria-label")

    nodes = page.get_by_role("group", name="Flowchart nodes").get_by_role("button")
    expect(nodes).to_have_count(6)
    inspector = panel.get_by_role("status")
    results = []
    for node in nodes.all():
        page.keyboard.press("Tab")
        expect(node).to_be_focused()
        expect(node).to_be_in_viewport(ratio=0.99)
        assert node.evaluate("e => getComputedStyle(e).outlineStyle === 'solid'")
        assert node.bounding_box()["height"] >= 48
        page.keyboard.press("Enter")
        expect(node).to_have_attribute("aria-pressed", "true")
        text = inspector.inner_text()
        assert node.get_attribute("data-flow-node") in text
        assert "Incoming:" in text and "Outgoing:" in text
        results.append(text)
    assert "Outgoing: P1_S2" in results[0]
    for node, result in zip(nodes.all(), results, strict=True):
        node.press("Space")
        assert inspector.inner_text() == result
    for node, result in zip(nodes.all(), results, strict=True):
        node.click()
        assert inspector.inner_text() == result
    assert panel.evaluate("e => e.scrollWidth === e.clientWidth")


def test_playground_redaction_is_repeatable(page):
    page.goto(ORIGIN + "/playground/?sample=eml")
    page.locator("[data-out-tab=chunks]").click()
    # Compare the UI with Strict applied directly to a fresh, unmodified parse.
    direct, unchanged = page.evaluate("""async () => {
        const engine = window.VergeDocsEngine, sample = engine.SAMPLES.eml;
        const input = await engine.parseBytes(engine.encodeUtf8(sample.getData()), sample.filename);
        const original = JSON.stringify(input);
        const strict = engine.applyRedactionAndChunking(input, "strict", 512, 64);
        engine.applyRedactionAndChunking(input, "off", 128, 0);
        return [strict.json.redaction, JSON.stringify(input) === original];
    }""")
    assert unchanged and direct["total_redactions"] > 0
    assert direct["total_redactions"] == sum(direct["by_type"].values())
    for profile in ("strict", "off", "strict"):
        page.locator(f"[data-redact-profile={profile}]").click()
        audit = json.loads(page.locator("[data-chunks-json]").text_content())["redaction"]
        expect(page.locator("[data-redact-badge]")).to_contain_text(f"Redactions: {audit['total_redactions']} ")
        if profile == "off":
            assert audit["total_redactions"] == 0
        else:
            assert audit == direct


@pytest.mark.parametrize("path", [
    "/1099/quickbooks-desktop-fire-to-iris-csv/",
    "/copiers/ricoh-im-c-series-m365-scan-to-email/",
])
def test_guide_metadata_under_published_csp(page, path):
    page.goto(ORIGIN + path)
    expect(page.locator('link[rel="canonical"]')).to_have_attribute("href", ORIGIN + path)
    blocks = page.locator('head script[type="application/ld+json"]').all_text_contents()
    nodes = {node["@type"]: node for node in map(json.loads, blocks)}
    assert nodes["TechArticle"]["url"] == ORIGIN + path
    page.locator("[data-inline-waitlist-submit]").click()
    expect(page.locator("[data-inline-waitlist-msg]")).to_be_visible()
