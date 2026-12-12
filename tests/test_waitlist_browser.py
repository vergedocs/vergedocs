"""Offline checks for first-touch signup and the launch-day checkout switch."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parents[1] / "site"
ORIGIN = "https://vergedocs.com"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch()
        yield instance
        instance.close()


@pytest.fixture
def page(browser):
    tab = browser.new_page(viewport={"width": 390, "height": 844})

    def local_only(route):
        path = urlsplit(route.request.url).path
        if path in ("/1099/", "/pricing/"):
            route.fulfill(path=SITE / path.strip("/") / "index.html")
        elif path in ("/assets/app.js", "/assets/style.css"):
            route.fulfill(path=SITE / path.lstrip("/"))
        else:
            route.abort()

    tab.route("**/*", local_only)
    yield tab
    tab.close()


@pytest.mark.parametrize("response", [
    {"doi_status": "pending", "doi_email_sent": True},
    {"doi_status": "pending", "doi_email_sent": False},
    {"doi_sent": True},
    {"doi_status": "confirmed"},
])
def test_signup_messages_and_first_touch(page, response):
    page.route("**/api/waitlist", lambda route: route.fulfill(json={
        "ok": True, "stored": True, **response
    }))
    page.goto(ORIGIN + "/pricing/?utm_source=search&utm_medium=cpc&utm_campaign=first&ref=PARTNER-123",
              referer="https://partner.example/path?private=1")
    page.goto(ORIGIN + "/1099/?utm_source=later")
    for modal in (False, True):
        if modal:
            page.evaluate("VergeDocsOpenWaitlist({slot:'1099-standard-stripe',product:'1099'})")
        form = page.locator("[data-modal-form]" if modal else "[data-inline-waitlist]")
        form.locator("input[type=email]").fill("buyer@example.org")
        with page.expect_request("**/api/waitlist") as request:
            form.locator("button[type=submit]").click()
        payload = request.value.post_data_json
        assert payload["utm_source"] == "search"
        assert payload["utm_medium"] == "cpc"
        assert payload["utm_campaign"] == "first"
        assert payload["ref_code"] == "PARTNER-123"
        assert payload["referrer"] == "https://partner.example"
        msg = page.locator("[data-result-msg]" if modal else "[data-inline-waitlist-msg]")
        if response.get("doi_status") == "confirmed":
            expect(msg).to_contain_text("You're confirmed")
        else:
            expect(msg).to_contain_text("check your inbox at buyer@example.org")
            expect(msg).to_contain_text("click the confirmation link")
            if response.get("doi_email_sent") is False:
                expect(msg).to_contain_text("billing@vergedocs.com")


def test_inline_checkout_uses_only_live_matching_plans(page):
    page.goto(ORIGIN + "/1099/")
    page.evaluate("""window.VERGEDOCS_CHECKOUT_URLS = {
        '1099-standard-stripe': 'https://example.org/invalid',
        'suite-team-stripe': 'https://buy.stripe.com/team'
    }""")
    page.evaluate("VergeDocsSyncCheckoutSlots(document)")
    expect(page.locator("form[data-inline-waitlist]")).to_be_visible()
    page.evaluate("""Object.assign(window.VERGEDOCS_CHECKOUT_URLS, {
        '1099-standard-stripe': 'https://buy.stripe.com/example',
        '1099-standard-gumroad': 'https://vd.gumroad.com/l/example'
    })""")
    page.evaluate("VergeDocsSyncCheckoutSlots(document)")
    page.evaluate("VergeDocsSyncCheckoutSlots(document)")
    banner = page.locator(".vd-inline-waitlist[data-checkout-mode=live]")
    expect(banner.locator("a")).to_have_count(2)
    expect(banner.get_by_text("Buy Now")).to_have_attribute("href", "https://buy.stripe.com/example")
    expect(banner.get_by_text("Gumroad")).to_have_attribute("href", "https://vd.gumroad.com/l/example")
    page.add_init_script("window.VERGEDOCS_CHECKOUT_URLS = {'suite-team-stripe':'https://buy.stripe.com/team'}")
    page.goto(ORIGIN + "/pricing/")
    expect(banner.get_by_text("Buy Now")).to_have_attribute("href", "https://buy.stripe.com/team")
    expect(page.locator("form[data-inline-waitlist]")).to_have_count(0)
