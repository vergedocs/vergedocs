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
        if path in ("/", "/1099/", "/pricing/", "/tools/1099-converter/"):
            route.fulfill(path=SITE / path.strip("/") / "index.html")
        elif path in ("/assets/app.js", "/assets/style.css", "/assets/portals.css", "/assets/wave1-tools.js"):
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


@pytest.mark.parametrize("tier, price", [("standard", 49), ("firm", 149)])
def test_converter_suppression_and_retry(page, tier, price):
    payloads = []
    responses = [
        (200, {"ok": True, "stored": False, "suppressed": True, "status": "suppressed"}),
        (503, {"ok": False, "stored": False}),
        (201, {"ok": True, "stored": True, "doi_status": "pending", "doi_email_sent": True}),
    ]

    def respond(route):
        payloads.append(route.request.post_data_json)
        status, body = responses.pop(0)
        route.fulfill(status=status, json=body)

    page.route("**/api/waitlist", respond)
    page.goto(ORIGIN + "/tools/1099-converter/?utm_source=cpa&utm_medium=tool#converter-pricing")
    slot = f"1099-{tier}-stripe"
    opener = page.locator(f'[data-checkout-slot="{slot}"]')
    opener.press("Enter")
    dialog = page.get_by_role("dialog")
    email = dialog.get_by_label("Email Address")
    expect(email).to_be_focused()
    email.fill("withdrawn@example.org")
    email.press("Enter")
    expect(dialog.get_by_role("status")).to_contain_text("preferences are unchanged")
    expect(dialog.get_by_role("link")).to_have_count(0)
    expect(dialog.get_by_role("button")).to_have_count(2)  # Close and Done
    expect(dialog).not_to_contain_text("withdrawn@example.org")
    done = dialog.get_by_role("button", name="Done")
    expect(done).to_be_focused()
    done.press("Enter")
    expect(opener).to_be_focused()
    assert len(payloads) == 1

    opener.press("Enter")
    expect(email).to_have_value("")
    email.fill("buyer@example.org")
    company = dialog.get_by_label("Company")
    company.fill("Sample Practice")
    company.press("Enter")
    expect(dialog.get_by_role("alert")).to_contain_text("try again")
    expect(dialog.get_by_role("status")).to_have_count(0)
    expect(dialog.get_by_role("link")).to_have_count(0)
    expect(email).to_have_value("buyer@example.org")
    expect(company).to_have_value("Sample Practice")
    retry = dialog.get_by_role("button", name="Try again")
    expect(retry).to_be_focused()
    assert len(payloads) == 2
    retry.press("Enter")
    expect(dialog.get_by_role("status")).to_contain_text("click the confirmation link")
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    assert payloads[1] == payloads[2]
    for payload in payloads:
        assert payload["slot"] == slot
        assert payload["price"] == f"${price} one-time"
        assert payload["utm_source"] == "cpa"
        assert payload["page"] == "/tools/1099-converter/"


@pytest.mark.parametrize("suppression", [{"suppressed": True}, {"status": "suppressed"}])
def test_inline_retry_then_suppression_overrides_success_flags(page, suppression):
    requests = []

    def respond(route):
        requests.append(route.request.post_data_json)
        if len(requests) == 1:
            route.abort()
        else:
            route.fulfill(json={"ok": True, "stored": True, "doi_status": "confirmed", **suppression})

    page.route("**/api/waitlist", respond)
    page.goto(ORIGIN + "/")
    form = page.locator("[data-inline-waitlist]")
    plan = form.get_by_role("combobox")
    plan.select_option("1099-standard-stripe")
    email = form.get_by_role("textbox")
    email.fill("buyer@example.org")
    email.press("Enter")
    expect(form.get_by_role("alert")).to_contain_text("try again")
    expect(email).to_have_value("buyer@example.org")
    expect(plan).to_be_enabled()
    form.get_by_role("button", name="Try again").click()
    expect(form.get_by_role("status")).to_contain_text("preferences are unchanged")
    expect(form.get_by_role("button")).to_have_count(0)
    expect(form).not_to_contain_text("confirmed")
    assert len(requests) == 2 and requests[0] == requests[1]
    assert requests[1]["slot"] == "1099-standard-stripe"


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
