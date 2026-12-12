"""Comprehensive Regression Suite for Codex Kill Session E (Findings #1, #11, #12, #13, #14, #32, #35).

Covers:
  - Finding #1:  Honest Pre-LLC button relabeling + live checkout <a> link upgrade + verify_checkout_slots.py
  - Finding #11: Strict delivery_status separation (pending / simulated / sent / failed) + production dry-run refusal
  - Finding #12: Delayed async Stripe payments (unpaid -> async_payment_succeeded / async_payment_failed + out-of-order)
  - Finding #13: Startup Ed25519 public-key manifest lock (fail-fast in production on key mismatch)
  - Finding #14: Strict provider price/product ID & amount/currency reconciliation + review_queue quarantine
  - Finding #35: Refund & dispute entitlement tracking (Stripe + Gumroad) + automated resend blocking
  - Finding #32: Unified waitlist stored===true contract & monotonic modalRequestId in-flight race guard

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

BILLING_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BILLING_DIR.parent
SITE_DIR = REPO_ROOT / "site"

if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

from catalog import LEAD_CAPTURE_SLOTS, SKUS  # noqa: E402
from license_issuer import (  # noqa: E402
    PRODUCTION_PUBLIC_KEY_B64URL,
    LicenseIssuanceError,
    LicenseIssuer,
    generate_keypair,
)
from mailer import (  # noqa: E402
    DeliveryResult,
    EmailPayload,
    LicenseMailer,
    MailDeliveryError,
    MailerConfig,
)
from store import FulfillmentStore  # noqa: E402
from verify_checkout_slots import (  # noqa: E402
    is_valid_provider_checkout_url,
    main as verify_slots_main,
    verify_checkout_slots,
)
from webhook_server import (  # noqa: E402
    BillingConfig,
    BillingService,
    build_gumroad_signature_header,
    build_service_from_env,
    build_stripe_signature_header,
)


def _real_mock_mailer() -> LicenseMailer:
    """In-memory mailer that simulates a genuinely delivered (non-dry-run) transport."""
    return LicenseMailer(
        MailerConfig(provider="smtp", smtp_host="smtp.test.local"),
        transport=lambda payload: DeliveryResult(
            ok=True,
            provider="test-smtp",
            message_id=f"smtp-test-{payload.license_id}",
            detail="Delivered by test transport",
            simulated=False,
        ),
    )


def _make_service(
    tmp_path: Path,
    *,
    mailer: LicenseMailer | None = None,
    config: BillingConfig | None = None,
    issuer: LicenseIssuer | None = None,
) -> tuple[BillingService, FulfillmentStore, LicenseMailer]:
    if issuer is None:
        priv, _ = generate_keypair()
        issuer = LicenseIssuer(priv)
    store = FulfillmentStore(tmp_path / "session_e.db")
    ml = mailer if mailer is not None else _real_mock_mailer()
    cfg = config or BillingConfig(
        stripe_webhook_secret="whsec_session_e_test",
        gumroad_seller_id="seller_session_e",
        gumroad_webhook_secret="grsec_session_e_test",
        include_token_in_response=True,
        environment="test",
        allow_dry_run=True,
    )
    svc = BillingService(issuer=issuer, store=store, mailer=ml, config=cfg)
    return svc, store, ml


def _post_stripe(svc: BillingService, event: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, svc.config.stripe_webhook_secret)
    return svc.handle_stripe_webhook(raw, sig)


def _post_gumroad(svc: BillingService, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    raw = urllib.parse.urlencode(params).encode("utf-8")
    sig = build_gumroad_signature_header(raw, svc.config.gumroad_webhook_secret)
    return svc.handle_gumroad_webhook(
        raw,
        content_type="application/x-www-form-urlencoded",
        headers={"X-Gumroad-Signature": sig},
    )


# ---------------------------------------------------------------------------
# Finding #1: Honest Pre-LLC Button Labeling & verify_checkout_slots.py Guard
# ---------------------------------------------------------------------------


def test_f1_verify_checkout_slots_fails_launch_on_empty_buy_buttons_and_passes_when_populated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Current pre-LLC site MUST pass prelaunch check (runtime relabel guard present)
    pre = verify_checkout_slots(SITE_DIR, mode="prelaunch")
    assert pre["ok"] is True, f"Prelaunch violations: {pre['violations']}"
    assert pre["violation_count"] == 0
    assert pre["html_elements_checked"] >= 30

    # 2. Current pre-LLC site MUST FAIL non-zero in launch mode (empty Buy buttons!)
    rc_launch_fail = verify_slots_main(["--site-dir", str(SITE_DIR), "--mode", "launch", "--json"])
    assert rc_launch_fail == 1
    launch_report = json.loads(capsys.readouterr().out)
    assert launch_report["ok"] is False
    codes = {v["code"] for v in launch_report["violations"]}
    assert "buy_button_with_empty_slot" in codes

    # 3. With all commercial slots populated by valid Stripe/Gumroad HTTPS URLs -> launch mode PASSES (exit 0)
    full_map: dict[str, str] = {lead: "" for lead in LEAD_CAPTURE_SLOTS}
    for spec in SKUS:
        full_map[spec.stripe_slot] = f"https://buy.stripe.com/live_{spec.sku}"
        if spec.gumroad_slot:
            full_map[spec.gumroad_slot] = f"https://vergedocs.gumroad.com/l/{spec.gumroad_permalink}"

    urls_json = tmp_path / "checkout-urls.json"
    urls_json.write_text(json.dumps(full_map), encoding="utf-8")
    rc_launch_ok = verify_slots_main(
        ["--site-dir", str(SITE_DIR), "--mode", "launch", "--checkout-urls", str(urls_json), "--json"]
    )
    assert rc_launch_ok == 0
    ok_report = json.loads(capsys.readouterr().out)
    assert ok_report["ok"] is True
    assert ok_report["violation_count"] == 0

    # 4. Rejects unapproved/insecure checkout URLs
    assert is_valid_provider_checkout_url("1099-standard-stripe", "http://buy.stripe.com/abc")[0] is False
    assert is_valid_provider_checkout_url("1099-standard-stripe", "javascript:alert(1)")[0] is False
    assert is_valid_provider_checkout_url("1099-standard-stripe", "https://evil.example/pay")[0] is False
    assert is_valid_provider_checkout_url("1099-standard-gumroad", "https://buy.stripe.com/wrong")[0] is False
    assert is_valid_provider_checkout_url("1099-standard-gumroad", "https://vergedocs.gumroad.com/l/vergedocs-1099-standard")[0] is True


def test_f1_and_f32_app_js_runtime_relabeling_live_link_and_waitlist_race_guard() -> None:
    """Exercise site/assets/app.js in a real Node DOM harness covering Findings #1 and #32."""
    node_script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const appJsPath = process.argv[1];
const code = fs.readFileSync(appJsPath, 'utf8');

class FakeClassList {
  constructor() { this._set = new Set(); }
  add(c) { this._set.add(c); }
  remove(c) { this._set.delete(c); }
  contains(c) { return this._set.has(c); }
  toggle(c, force) {
    if (force === undefined) {
      if (this._set.has(c)) { this._set.delete(c); return false; }
      this._set.add(c); return true;
    }
    if (force) { this._set.add(c); return true; }
    this._set.delete(c); return false;
  }
}

class FakeElement {
  constructor(tag, attrs = {}, text = '') {
    this.tagName = tag.toUpperCase();
    this._attrs = new Map();
    for (const [k, v] of Object.entries(attrs)) this._attrs.set(k.toLowerCase(), String(v));
    this.textContent = text;
    this.children = [];
    this.parentNode = null;
    this.classList = new FakeClassList();
    this.listeners = new Map();
    this.hidden = false;
    this.disabled = false;
    this.value = '';
    this._innerHTML = '';
  }
  get attributes() {
    return [...this._attrs.entries()].map(([name, value]) => ({ name, value }));
  }
  get className() { return this._attrs.get('class') || ''; }
  set className(v) { this._attrs.set('class', String(v)); }
  getAttribute(k) { const v = this._attrs.get(k.toLowerCase()); return v === undefined ? null : v; }
  setAttribute(k, v) { this._attrs.set(k.toLowerCase(), String(v)); }
  removeAttribute(k) { this._attrs.delete(k.toLowerCase()); }
  hasAttribute(k) { return this._attrs.has(k.toLowerCase()); }
  appendChild(child) { child.parentNode = this; this.children.push(child); return child; }
  replaceChild(newChild, oldChild) {
    const idx = this.children.indexOf(oldChild);
    if (idx === -1) throw new Error('oldChild not found');
    newChild.parentNode = this;
    oldChild.parentNode = null;
    this.children[idx] = newChild;
    return oldChild;
  }
  addEventListener(ev, fn) {
    if (!this.listeners.has(ev)) this.listeners.set(ev, []);
    this.listeners.get(ev).push(fn);
  }
  dispatchEvent(evObj) {
    const fns = this.listeners.get(evObj.type) || [];
    for (const fn of fns) fn(evObj);
  }
  focus() {}
  closest(sel) {
    const parts = sel.split(',').map(s => s.trim());
    let cur = this;
    while (cur) {
      for (const p of parts) {
        if (cur._matches(p)) return cur;
      }
      cur = cur.parentNode;
    }
    return null;
  }
  _matches(sel) {
    const attrMatch = sel.match(/^\[([a-z0-9-]+)(?:="([^"]*)")?\]$/i);
    if (attrMatch) {
      const val = this.getAttribute(attrMatch[1]);
      return attrMatch[2] === undefined ? val !== null : val === attrMatch[2];
    }
    if (sel.startsWith('#')) return this.getAttribute('id') === sel.slice(1);
    return this.tagName === sel.toUpperCase();
  }
  querySelectorAll(sel) {
    const out = [];
    const parts = sel.split(',').map(s => s.trim());
    const walk = (node) => {
      for (const ch of node.children) {
        if (parts.some(p => ch._matches(p))) out.push(ch);
        walk(ch);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  set innerHTML(htmlStr) {
    this._innerHTML = htmlStr;
    // Build minimal modal DOM nodes queried by ensureModal()
    this.children = [];
    const form = new FakeElement('form', { 'data-modal-form': '' });
    const emailInput = new FakeElement('input', { id: 'vd-lead-email', name: 'email' });
    const companyInput = new FakeElement('input', { id: 'vd-lead-company', name: 'company' });
    const errorEl = new FakeElement('p', { 'data-modal-error': '' });
    const submitBtn = new FakeElement('button', { 'data-modal-submit': '' }, 'Notify Me');
    const directMailto = new FakeElement('a', { 'data-modal-mailto': '' });
    const closeBtn = new FakeElement('button', { 'data-modal-close': '' }, 'Cancel');
    form.appendChild(emailInput);
    form.appendChild(companyInput);
    form.appendChild(errorEl);
    form.appendChild(submitBtn);
    form.appendChild(directMailto);
    form.appendChild(closeBtn);

    const resultEl = new FakeElement('div', { 'data-modal-result': '' });
    resultEl.hidden = true;
    const resultBadge = new FakeElement('span', { 'data-result-badge': '' });
    const resultMsg = new FakeElement('p', { 'data-result-msg': '' });
    const resultMailto = new FakeElement('a', { 'data-result-mailto': '' });
    const resultCopy = new FakeElement('button', { 'data-result-copy': '' }, 'Copy Details');
    const doneBtn = new FakeElement('button', { 'data-modal-close': '' }, 'Done');
    resultEl.appendChild(resultBadge);
    resultEl.appendChild(resultMsg);
    resultEl.appendChild(resultMailto);
    resultEl.appendChild(resultCopy);
    resultEl.appendChild(doneBtn);

    this.appendChild(new FakeElement('span', { 'data-modal-eyebrow': '' }));
    this.appendChild(new FakeElement('h3', { id: 'vd-modal-title' }));
    this.appendChild(new FakeElement('p', { 'data-modal-desc': '' }));
    this.appendChild(new FakeElement('div', { 'data-modal-meta': '' }));
    this.appendChild(form);
    this.appendChild(resultEl);
  }
}

const body = new FakeElement('body');
const buyStripeBtn = new FakeElement('button', {
  type: 'button',
  class: 'vd-btn vd-btn--pine',
  'data-checkout-slot': '1099-standard-stripe',
  'data-product-name': 'VergeDocs 1099 Standard',
  'data-product-price': '$49 one-time',
}, 'Buy with Card ($49)');
const buyGumroadBtn = new FakeElement('button', {
  type: 'button',
  class: 'vd-btn vd-btn--outline',
  'data-checkout-slot': '1099-standard-gumroad',
  'data-product-name': 'VergeDocs 1099 Standard (Gumroad)',
  'data-product-price': '$49 one-time',
}, 'PayPal / Gumroad');
const leadBtn = new FakeElement('button', {
  type: 'button',
  'data-checkout-slot': 'airgap-eval-request',
  'data-product-name': 'Airgap Eval',
}, 'Request Evaluation');
const secondSkuBtn = new FakeElement('button', {
  type: 'button',
  'data-checkout-slot': 'scan-relay-single-stripe',
  'data-product-name': 'VergeDocs Scan Relay Single',
  'data-product-price': '$99 one-time',
}, 'Buy with Card ($99)');

body.appendChild(buyStripeBtn);
body.appendChild(buyGumroadBtn);
body.appendChild(leadBtn);
body.appendChild(secondSkuBtn);

const docListeners = new Map();
const documentObj = {
  readyState: 'complete',
  body,
  createElement: (tag) => new FakeElement(tag),
  querySelector: (sel) => body.querySelector(sel),
  querySelectorAll: (sel) => body.querySelectorAll(sel),
  addEventListener: (ev, fn) => {
    if (!docListeners.has(ev)) docListeners.set(ev, []);
    docListeners.get(ev).push(fn);
  },
  dispatchClick: (target) => {
    let prevented = false;
    const ev = { type: 'click', target, preventDefault: () => { prevented = true; } };
    for (const fn of (docListeners.get('click') || [])) fn(ev);
    return prevented;
  }
};

const pendingFetches = [];
const sandbox = {
  console,
  URL,
  JSON,
  Promise,
  setTimeout,
  clearTimeout,
  encodeURIComponent,
  navigator: {},
  document: documentObj,
  location: { pathname: '/tools/1099-converter/', hash: '', href: '' },
  history: { replaceState: () => {} },
  fetch: (url, opts) => new Promise((resolve, reject) => {
    pendingFetches.push({ url, opts, resolve, reject });
  }),
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

vm.runInNewContext(code, sandbox, { filename: appJsPath });

// 1. Honest pre-LLC relabeling on empty slots (P0-2 single primary CTA)
assert.strictEqual(buyStripeBtn.textContent, 'Lock Launch Price');
assert.strictEqual(buyStripeBtn.getAttribute('data-checkout-mode'), 'waitlist');
assert.strictEqual(buyGumroadBtn.textContent, 'Notify Me at Launch');
assert.strictEqual(buyGumroadBtn.getAttribute('data-checkout-mode'), 'waitlist');
assert.strictEqual(leadBtn.textContent, 'Request Evaluation'); // Lead button untouched

// 2. Populating a live Stripe URL upgrades button -> real <a href="https://buy.stripe.com/..."> with Buy label
sandbox.VERGEDOCS_CHECKOUT_URLS['1099-standard-stripe'] = 'https://buy.stripe.com/live_1099_std';
sandbox.VergeDocsSyncCheckoutSlots(documentObj);
const upgraded = body.querySelector('[data-checkout-slot="1099-standard-stripe"]');
assert.strictEqual(upgraded.tagName, 'A');
assert.strictEqual(upgraded.getAttribute('href'), 'https://buy.stripe.com/live_1099_std');
assert.strictEqual(upgraded.getAttribute('rel'), 'noopener noreferrer');
assert.strictEqual(upgraded.getAttribute('data-checkout-mode'), 'live');
assert.strictEqual(upgraded.textContent, 'Buy with Card ($49)');

// Reset slot back to empty for waitlist modal tests
sandbox.VERGEDOCS_CHECKOUT_URLS['1099-standard-stripe'] = '';
sandbox.VergeDocsSyncCheckoutSlots(documentObj);

(async () => {
  // 3. Waitlist contract: { ok: true } WITHOUT stored===true MUST show fallback, NOT confirmed!
  sandbox.VergeDocsOpenWaitlist({ slot: '1099-standard-stripe', product: '1099 Standard', price: '$49' });
  const modal = body.querySelector('.vd-modal-backdrop') || body.children[body.children.length - 1];
  const form = modal.querySelector('[data-modal-form]');
  const emailInput = modal.querySelector('#vd-lead-email');
  const resultEl = modal.querySelector('[data-modal-result]');
  const badge = modal.querySelector('[data-result-badge]');
  const msg = modal.querySelector('[data-result-msg]');

  emailInput.value = 'buyer@example.com';
  form.dispatchEvent({ type: 'submit', preventDefault: () => {} });
  assert.strictEqual(pendingFetches.length, 1);
  pendingFetches.shift().resolve({ ok: true, status: 200, json: async () => ({ ok: true }) });
  await new Promise(r => setTimeout(r, 15));
  assert.strictEqual(resultEl.hidden, false);
  assert.strictEqual(badge.textContent, 'Direct Request Ready');

  // 4. Waitlist contract: { ok: true, stored: true } shows confirmed
  sandbox.VergeDocsOpenWaitlist({ slot: '1099-standard-stripe', product: '1099 Standard', price: '$49' });
  emailInput.value = 'buyer@example.com';
  form.dispatchEvent({ type: 'submit', preventDefault: () => {} });
  pendingFetches.shift().resolve({ ok: true, status: 201, json: async () => ({ ok: true, stored: true, id: 'lead:1' }) });
  await new Promise(r => setTimeout(r, 15));
  assert.strictEqual(badge.textContent, 'Priority Launch Rate Locked');
  assert.ok(msg.textContent.includes('1099 Standard'));

  // 5. Monotonic modalRequestId race test: submit SKU A -> switch modal to SKU B -> A resolves -> B MUST NOT confirm!
  sandbox.VergeDocsOpenWaitlist({ slot: '1099-standard-stripe', product: 'SKU_ALPHA', price: '$49' });
  emailInput.value = 'race@example.com';
  form.dispatchEvent({ type: 'submit', preventDefault: () => {} });
  const slowReqA = pendingFetches.shift();

  // Switch modal to SKU B while A is still in-flight!
  sandbox.VergeDocsOpenWaitlist({ slot: 'scan-relay-single-stripe', product: 'SKU_BETA', price: '$99' });
  assert.strictEqual(form.hidden, false);
  assert.strictEqual(resultEl.hidden, true);

  // Now stale request A finally returns ok:true, stored:true
  slowReqA.resolve({ ok: true, status: 201, json: async () => ({ ok: true, stored: true, id: 'lead:stale' }) });
  await new Promise(r => setTimeout(r, 15));

  // Modal MUST still show SKU B's open form, NOT confirmed result!
  assert.strictEqual(form.hidden, false, 'Stale in-flight response hid the newly opened modal form!');
  assert.strictEqual(resultEl.hidden, true, 'Stale in-flight response falsely confirmed the wrong SKU!');
  process.stdout.write('APP_JS_ALL_OK');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(
        ["node", "-e", node_script, str(SITE_DIR / "assets" / "app.js")],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, f"app.js Node test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "APP_JS_ALL_OK" in proc.stdout


# ---------------------------------------------------------------------------
# Finding #11: Never Mark Dry-Run Emails as Real email_sent=1 in Production
# ---------------------------------------------------------------------------


def test_f11_dry_run_never_marks_sent_and_production_refuses_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Dry-run delivery persists delivery_status='simulated' and email_sent=False (NEVER sent/1)
    dry_mailer = LicenseMailer(MailerConfig(provider="dry_run"))
    svc, store, _ = _make_service(tmp_path / "dry", mailer=dry_mailer)
    try:
        st, resp = _post_stripe(
            svc,
            {
                "id": "evt_f11_dry_001",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f11_dry_001",
                        "payment_intent": "pi_f11_dry_001",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "buyer@drytest.example"},
                    }
                },
            },
        )
        assert st == 200
        assert resp["email_sent"] is False
        assert resp["delivery_status"] == "simulated"
        rec = store.get_by_event("stripe", "evt_f11_dry_001")
        assert rec is not None
        assert rec.email_sent is False
        assert rec.delivery_status == "simulated"

        # 2. Upgrading same DB with a real transport retries & delivers real email -> email_sent=True, delivery_status='sent'
        real_mailer = _real_mock_mailer()
        real_svc = BillingService(issuer=svc.issuer, store=store, mailer=real_mailer, config=svc.config)
        st2, resp2 = _post_stripe(
            real_svc,
            {
                "id": "evt_f11_dry_001",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f11_dry_001",
                        "payment_intent": "pi_f11_dry_001",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "buyer@drytest.example"},
                    }
                },
            },
        )
        assert st2 == 200
        assert resp2["email_retried"] is True
        assert resp2["email_sent"] is True
        assert resp2["delivery_status"] == "sent"
        assert resp2["license_id"] == rec.license_id
        assert len(real_mailer.sent_messages) == 1
        rec2 = store.get_by_event("stripe", "evt_f11_dry_001")
        assert rec2 is not None and rec2.email_sent is True and rec2.delivery_status == "sent"
    finally:
        store.close()

    # 3. Direct BillingService in production refuses dry_run mailer
    priv, _ = generate_keypair()
    with pytest.raises(MailDeliveryError, match="Refusing to start billing server in production"):
        BillingService(
            issuer=LicenseIssuer(priv),
            store=FulfillmentStore(tmp_path / "prod_fail.db"),
            mailer=LicenseMailer(MailerConfig(provider="dry_run")),
            config=BillingConfig(environment="production", allow_dry_run=True),
        )

    # 4. build_service_from_env() refuses dry-run in production AND in staging without VERGEDOCS_ALLOW_DRY_RUN=1
    key_file = tmp_path / "ephemeral.pem"
    key_file.write_bytes(priv)
    monkeypatch.setenv("VERGEDOCS_SIGNING_KEY_PEM_FILE", str(key_file))
    monkeypatch.setenv("VERGEDOCS_FULFILLMENTS_DB", str(tmp_path / "env_fail.db"))
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("POSTMARK_SERVER_TOKEN", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("VERGEDOCS_MAIL_PROVIDER", raising=False)
    monkeypatch.setenv("VERGEDOCS_BILLING_ENV", "production")
    monkeypatch.setenv("VERGEDOCS_ALLOW_DRY_RUN", "1")  # Ignored in production!
    with pytest.raises(MailDeliveryError, match="production"):
        build_service_from_env()

    monkeypatch.setenv("VERGEDOCS_BILLING_ENV", "staging")
    monkeypatch.delenv("VERGEDOCS_ALLOW_DRY_RUN", raising=False)
    with pytest.raises(MailDeliveryError, match="VERGEDOCS_ALLOW_DRY_RUN=1"):
        build_service_from_env()


# ---------------------------------------------------------------------------
# Finding #12: Delayed Async Stripe Payments (ACH / SEPA / Boleto)
# ---------------------------------------------------------------------------


def test_f12_delayed_async_stripe_payment_succeeded_failed_and_out_of_order(tmp_path: Path) -> None:
    svc, store, mailer = _make_service(tmp_path)
    try:
        # Flow A: checkout.session.completed(unpaid) -> pending, NO key; then async_payment_succeeded -> 1 key, 1 email
        st_pend, resp_pend = _post_stripe(
            svc,
            {
                "id": "evt_async_comp_001",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_async_ach_001",
                        "payment_intent": "pi_async_ach_001",
                        "payment_status": "unpaid",
                        "amount_total": 14900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_firm", "org": "ACH Accounting LLC"},
                        "customer_details": {"email": "ach@firm.example"},
                    }
                },
            },
        )
        assert st_pend == 200
        assert resp_pend["pending"] is True
        assert store.count_fulfillments() == 0
        assert len(mailer.sent_messages) == 0
        pend_row = store.get_pending_session("stripe", "cs_async_ach_001")
        assert pend_row is not None and pend_row.status == "pending"

        # Now ACH settles!
        st_succ, resp_succ = _post_stripe(
            svc,
            {
                "id": "evt_async_succ_001",
                "type": "checkout.session.async_payment_succeeded",
                "data": {
                    "object": {
                        "id": "cs_async_ach_001",
                        "payment_intent": "pi_async_ach_001",
                        "payment_status": "paid",
                        "amount_total": 14900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_firm", "org": "ACH Accounting LLC"},
                        "customer_details": {"email": "ach@firm.example"},
                    }
                },
            },
        )
        assert st_succ == 200
        assert resp_succ["ok"] is True
        assert resp_succ["already_fulfilled"] is False
        assert resp_succ["email_sent"] is True
        assert resp_succ["sku"] == "fire_1099_firm"
        assert store.count_fulfillments() == 1
        assert len(mailer.sent_messages) == 1
        pend_after = store.get_pending_session("stripe", "cs_async_ach_001")
        assert pend_after is not None and pend_after.status == "succeeded"

        # Duplicate async_payment_succeeded -> idempotent, ZERO extra emails
        st_dup, resp_dup = _post_stripe(
            svc,
            {
                "id": "evt_async_succ_002_dup",
                "type": "checkout.session.async_payment_succeeded",
                "data": {
                    "object": {
                        "id": "cs_async_ach_001",
                        "payment_intent": "pi_async_ach_001",
                        "payment_status": "paid",
                        "amount_total": 14900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_firm"},
                        "customer_details": {"email": "ach@firm.example"},
                    }
                },
            },
        )
        assert st_dup == 200
        assert resp_dup["already_fulfilled"] is True
        assert resp_dup["license_id"] == resp_succ["license_id"]
        assert len(mailer.sent_messages) == 1

        # Flow B: async_payment_failed -> records failed status, issues ZERO keys!
        st_fail_init, _ = _post_stripe(
            svc,
            {
                "id": "evt_async_fail_comp",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_async_fail_002",
                        "payment_intent": "pi_async_fail_002",
                        "payment_status": "unpaid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "bounced@ach.example"},
                    }
                },
            },
        )
        assert st_fail_init == 200
        st_fail, resp_fail = _post_stripe(
            svc,
            {
                "id": "evt_async_fail_002",
                "type": "checkout.session.async_payment_failed",
                "data": {
                    "object": {
                        "id": "cs_async_fail_002",
                        "payment_intent": "pi_async_fail_002",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "bounced@ach.example"},
                    }
                },
            },
        )
        assert st_fail == 200
        assert resp_fail["async_payment_failed"] is True
        fail_row = store.get_pending_session("stripe", "cs_async_fail_002")
        assert fail_row is not None and fail_row.status == "failed"
        assert store.count_fulfillments() == 1  # Unchanged!
        assert len(mailer.sent_messages) == 1

        # Flow C: Out-of-order (async_payment_succeeded arrives BEFORE checkout.session.completed unpaid)
        st_oo1, resp_oo1 = _post_stripe(
            svc,
            {
                "id": "evt_oo_succ",
                "type": "checkout.session.async_payment_succeeded",
                "data": {
                    "object": {
                        "id": "cs_oo_003",
                        "payment_intent": "pi_oo_003",
                        "payment_status": "paid",
                        "amount_total": 9900,
                        "currency": "usd",
                        "metadata": {"sku": "scan_relay_single"},
                        "customer_details": {"email": "oo@firm.example"},
                    }
                },
            },
        )
        assert st_oo1 == 200 and resp_oo1["already_fulfilled"] is False
        st_oo2, _ = _post_stripe(
            svc,
            {
                "id": "evt_oo_comp_late",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_oo_003",
                        "payment_intent": "pi_oo_003",
                        "payment_status": "unpaid",
                        "amount_total": 9900,
                        "currency": "usd",
                        "metadata": {"sku": "scan_relay_single"},
                        "customer_details": {"email": "oo@firm.example"},
                    }
                },
            },
        )
        assert st_oo2 == 200
        # Status must stay 'succeeded' (not downgraded back to 'pending')
        oo_row = store.get_pending_session("stripe", "cs_oo_003")
        assert oo_row is not None and oo_row.status == "succeeded"
        assert store.count_fulfillments() == 2
        assert len(mailer.sent_messages) == 2
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Finding #13: Startup Ed25519 Public-Key Manifest Lock
# ---------------------------------------------------------------------------


def test_f13_production_startup_ed25519_key_manifest_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    priv, _ = generate_keypair()
    wrong_issuer = LicenseIssuer(priv)
    assert wrong_issuer.public_key_b64url != PRODUCTION_PUBLIC_KEY_B64URL

    # 1. Direct BillingService in production FAILS FAST on non-production signing key
    with pytest.raises(LicenseIssuanceError, match=PRODUCTION_PUBLIC_KEY_B64URL):
        BillingService(
            issuer=wrong_issuer,
            store=FulfillmentStore(tmp_path / "f13_direct.db"),
            mailer=_real_mock_mailer(),
            config=BillingConfig(environment="production", allow_dry_run=False),
        )

    # 2. build_service_from_env() in production FAILS FAST even if VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY=1
    key_file = tmp_path / "wrong_prod.pem"
    key_file.write_bytes(priv)
    monkeypatch.setenv("VERGEDOCS_SIGNING_KEY_PEM_FILE", str(key_file))
    monkeypatch.setenv("VERGEDOCS_FULFILLMENTS_DB", str(tmp_path / "f13_env.db"))
    monkeypatch.setenv("VERGEDOCS_MAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_placeholder")
    monkeypatch.setenv("VERGEDOCS_BILLING_ENV", "production")
    monkeypatch.setenv("VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY", "1")
    with pytest.raises(LicenseIssuanceError, match=PRODUCTION_PUBLIC_KEY_B64URL):
        build_service_from_env()

    # 3. Staging with explicit VERGEDOCS_ACCEPTED_PUBLIC_KEYS matching the staging key SUCCEEDS
    monkeypatch.setenv("VERGEDOCS_BILLING_ENV", "staging")
    monkeypatch.delenv("VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY", raising=False)
    monkeypatch.setenv("VERGEDOCS_ACCEPTED_PUBLIC_KEYS", wrong_issuer.public_key_b64url)
    svc = build_service_from_env()
    try:
        health = svc.health(authenticated=True)
        assert health["signing_key_verified"] is True
        assert health["environment"] == "staging"
    finally:
        svc.store.close()


# ---------------------------------------------------------------------------
# Finding #14: Strict Provider Price & Entitlement Reconciliation
# ---------------------------------------------------------------------------


def test_f14_strict_price_currency_and_provider_entitlement_reconciliation(tmp_path: Path) -> None:
    cfg = BillingConfig(
        stripe_webhook_secret="whsec_f14_test",
        gumroad_seller_id="seller_f14",
        gumroad_webhook_secret="grsec_f14_test",
        environment="test",
        stripe_price_id_to_sku={
            "price_live_pub_solo_49": "pub_rescue_solo",
            "price_live_pub_agency_299": "pub_rescue_agency",
        },
    )
    svc, store, mailer = _make_service(tmp_path, config=cfg)
    try:
        # 1. Stripe authoritative line_item price_id -> pub_rescue_solo, metadata claims pub_rescue_agency -> QUARANTINED!
        st1, r1 = _post_stripe(
            svc,
            {
                "id": "evt_f14_mismatch_001",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f14_1",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_agency"},
                        "line_items": {
                            "data": [
                                {
                                    "quantity": 1,
                                    "price": {
                                        "id": "price_live_pub_solo_49",
                                        "unit_amount": 4900,
                                        "currency": "usd",
                                    },
                                }
                            ]
                        },
                        "customer_details": {"email": "mismatch@example.com"},
                    }
                },
            },
        )
        assert st1 == 422
        assert r1["quarantined"] is True
        assert r1["status"] == "needs_review"
        assert r1["error"] == "price_entitlement_mismatch"

        # 2. Stripe retired price unit_amount (2900 vs catalog 4900) -> QUARANTINED!
        st2, r2 = _post_stripe(
            svc,
            {
                "id": "evt_f14_retired_002",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f14_2",
                        "payment_status": "paid",
                        "amount_total": 2900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "line_items": {
                            "data": [
                                {
                                    "quantity": 1,
                                    "price": {
                                        "id": "price_live_pub_solo_49",
                                        "unit_amount": 2900,
                                        "currency": "usd",
                                    }
                                }
                            ]
                        },
                        "customer_details": {"email": "retired@example.com"},
                    }
                },
            },
        )
        assert st2 == 422
        assert r2["quarantined"] is True
        assert r2["error"] == "retired_or_mismatched_price"

        # 3. Stripe wrong currency ('eur') -> QUARANTINED!
        st3, r3 = _post_stripe(
            svc,
            {
                "id": "evt_f14_eur_003",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f14_3",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "eur",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "line_items": {
                            "data": [
                                {
                                    "quantity": 1,
                                    "price": {
                                        "id": "price_live_pub_solo_49",
                                        "unit_amount": 4900,
                                        "currency": "eur",
                                    },
                                }
                            ]
                        },
                        "customer_details": {"email": "eur@example.com"},
                    }
                },
            },
        )
        assert st3 == 422
        assert r3["error"] == "currency_mismatch"

        # 4. Stripe underpayment without discount -> QUARANTINED!
        st4, r4 = _post_stripe(
            svc,
            {
                "id": "evt_f14_under_004",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f14_4",
                        "payment_status": "paid",
                        "amount_total": 1000,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "line_items": {
                            "data": [
                                {
                                    "quantity": 1,
                                    "price": {
                                        "id": "price_live_pub_solo_49",
                                        "unit_amount": 4900,
                                        "currency": "usd",
                                    },
                                }
                            ]
                        },
                        "customer_details": {"email": "under@example.com"},
                    }
                },
            },
        )
        assert st4 == 422
        assert r4["error"] == "amount_underpaid"

        # 5. Gumroad missing price -> NEVER fabricates catalog price, QUARANTINED with actual_amount_cents=None!
        st5, r5 = _post_gumroad(
            svc,
            {
                "seller_id": cfg.gumroad_seller_id,
                "sale_id": "gr_f14_missing_price",
                "product_permalink": "vergedocs-pub-rescue-solo",
                "email": "missingprice@example.com",
                "currency": "usd",
            },
        )
        assert st5 == 422
        assert r5["quarantined"] is True
        assert r5["error"] == "missing_or_invalid_amount"
        assert r5["actual_amount_cents"] is None

        # 6. Gumroad malformed price -> QUARANTINED!
        st6, r6 = _post_gumroad(
            svc,
            {
                "seller_id": cfg.gumroad_seller_id,
                "sale_id": "gr_f14_bad_price",
                "product_permalink": "vergedocs-pub-rescue-solo",
                "email": "badprice@example.com",
                "price": "forty-nine",
                "currency": "usd",
            },
        )
        assert st6 == 422
        assert r6["error"] == "missing_or_invalid_amount"

        # 7. Gumroad wrong currency -> QUARANTINED!
        st7, r7 = _post_gumroad(
            svc,
            {
                "seller_id": cfg.gumroad_seller_id,
                "sale_id": "gr_f14_gbp",
                "product_permalink": "vergedocs-pub-rescue-solo",
                "email": "gbp@example.com",
                "price": "4900",
                "currency": "gbp",
            },
        )
        assert st7 == 422
        assert r7["error"] == "currency_mismatch"

        # Zero licenses issued for any of the 7 quarantined anomalies, all 7 preserved in review_queue!
        assert store.count_fulfillments() == 0
        assert len(mailer.sent_messages) == 0
        assert len(store.list_review_queue(limit=20)) == 7

        # 8. Approved Stripe discount + tax with authoritative line_items reconciles cleanly!
        st8, r8 = _post_stripe(
            svc,
            {
                "id": "evt_f14_disc_ok",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f14_ok",
                        "payment_intent": "pi_f14_ok",
                        "payment_status": "paid",
                        "amount_total": 4312,  # 4900 - 1000 discount + 412 tax
                        "currency": "usd",
                        "total_details": {"amount_discount": 1000, "amount_tax": 412, "amount_shipping": 0},
                        "metadata": {"sku": "pub_rescue_solo", "price_id": "price_live_pub_solo_49"},
                        "line_items": {
                            "data": [
                                {
                                    "quantity": 1,
                                    "price": {
                                        "id": "price_live_pub_solo_49",
                                        "unit_amount": 4900,
                                        "currency": "usd",
                                    },
                                }
                            ]
                        },
                        "customer_details": {"email": "disc@example.com"},
                    }
                },
            },
        )
        assert st8 == 200 and r8["ok"] is True
        rec_s = store.get_by_event("stripe", "evt_f14_disc_ok")
        assert rec_s is not None and rec_s.amount_cents == 4312

        # 9. Approved Gumroad offer_code 100%-off promo records actual 0 cents cleanly!
        st9, r9 = _post_gumroad(
            svc,
            {
                "seller_id": cfg.gumroad_seller_id,
                "sale_id": "gr_f14_promo_ok",
                "product_permalink": "vergedocs-pub-rescue-solo",
                "email": "promo@example.com",
                "price": "0",
                "currency": "usd",
                "offer_code": "LAUNCH100",
            },
        )
        assert st9 == 200 and r9["ok"] is True
        rec_g = store.get_by_sale("gumroad", "gr_f14_promo_ok")
        assert rec_g is not None and rec_g.amount_cents == 0
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Finding #35: Refund & Dispute Entitlement Tracking + Resend Blocking
# ---------------------------------------------------------------------------


def test_f35_refund_and_dispute_update_entitlement_and_block_resend(tmp_path: Path) -> None:
    svc, store, mailer = _make_service(tmp_path)
    try:
        # 1. Stripe purchase -> charge.refunded -> entitlement_status='refunded' -> resend BLOCKED
        st_buy, r_buy = _post_stripe(
            svc,
            {
                "id": "evt_f35_buy_1",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f35_1",
                        "payment_intent": "pi_f35_refund_1",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "refund@example.com"},
                    }
                },
            },
        )
        assert st_buy == 200 and r_buy["entitlement_status"] == "active"
        assert len(mailer.sent_messages) == 1

        st_ref, r_ref = _post_stripe(
            svc,
            {
                "id": "evt_f35_ref_1",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_1",
                        "payment_intent": "pi_f35_refund_1",
                        "refunded": True,
                        "amount_refunded": 4900,
                    }
                },
            },
        )
        assert st_ref == 200
        assert r_ref["updated"] is True
        assert r_ref["entitlement_status"] == "refunded"
        rec_ref = store.get_by_sale("stripe", "pi_f35_refund_1")
        assert rec_ref is not None and rec_ref.entitlement_status == "refunded"

        # Automated resend via service.resend_license MUST be blocked (HTTP 409)
        st_resend, r_resend = svc.resend_license(provider="stripe", sale_id="pi_f35_refund_1")
        assert st_resend == 409
        assert r_resend["error"] == "entitlement_revoked"
        assert r_resend["entitlement_status"] == "refunded"
        assert len(mailer.sent_messages) == 1

        # Replaying original checkout webhook also blocks resend and hides license_token
        st_rep, r_rep = _post_stripe(
            svc,
            {
                "id": "evt_f35_buy_1",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f35_1",
                        "payment_intent": "pi_f35_refund_1",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "refund@example.com"},
                    }
                },
            },
        )
        assert st_rep == 200
        assert r_rep["resend_blocked"] is True
        assert "license_token" not in r_rep
        assert len(mailer.sent_messages) == 1

        # 2. Stripe purchase -> charge.dispute.created -> entitlement_status='disputed' -> resend BLOCKED
        st_buy2, _ = _post_stripe(
            svc,
            {
                "id": "evt_f35_buy_2",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f35_2",
                        "payment_intent": "pi_f35_dispute_2",
                        "payment_status": "paid",
                        "amount_total": 14900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_firm"},
                        "customer_details": {"email": "dispute@example.com"},
                    }
                },
            },
        )
        assert st_buy2 == 200
        st_disp, r_disp = _post_stripe(
            svc,
            {
                "id": "evt_f35_disp_2",
                "type": "charge.dispute.created",
                "data": {
                    "object": {
                        "id": "dp_f35_2",
                        "charge": "ch_f35_2",
                        "payment_intent": "pi_f35_dispute_2",
                        "reason": "fraudulent",
                    }
                },
            },
        )
        assert st_disp == 200 and r_disp["updated"] is True and r_disp["entitlement_status"] == "disputed"
        st_res2, r_res2 = svc.resend_license(provider="stripe", sale_id="pi_f35_dispute_2")
        assert st_res2 == 409 and r_res2["entitlement_status"] == "disputed"

        # 3. Gumroad purchase -> refunded=true ping -> updates original row to 'refunded' & blocks resend
        st_gb, _ = _post_gumroad(
            svc,
            {
                "seller_id": svc.config.gumroad_seller_id,
                "sale_id": "gr_f35_sale_1",
                "product_permalink": "vergedocs-scan-relay-single",
                "email": "grrefund@example.com",
                "price": "9900",
                "currency": "usd",
            },
        )
        assert st_gb == 200
        st_gr_ref, r_gr_ref = _post_gumroad(
            svc,
            {
                "seller_id": svc.config.gumroad_seller_id,
                "sale_id": "gr_f35_sale_1",
                "product_permalink": "vergedocs-scan-relay-single",
                "email": "grrefund@example.com",
                "refunded": "true",
            },
        )
        assert st_gr_ref == 200
        assert r_gr_ref["updated"] is True
        assert r_gr_ref["entitlement_status"] == "refunded"
        rec_gr = store.get_by_sale("gumroad", "gr_f35_sale_1")
        assert rec_gr is not None and rec_gr.entitlement_status == "refunded"
        st_gr_res, r_gr_res = svc.resend_license(provider="gumroad", sale_id="gr_f35_sale_1")
        assert st_gr_res == 409 and r_gr_res["error"] == "entitlement_revoked"
    finally:
        store.close()
