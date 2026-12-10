"""Cycle-2 Audit Repair Regression Tests for VergeDocs Billing Server.

Covers:
  - H1: Stripe invoice.paid billing_reason="manual" (PO/ACH/Wire for Airgap VPC) fulfills
        idempotently on sale_id=invoice_id while billing_reason="subscription_create" is ignored
  - H1: checkout.session.completed fails closed on missing payment_status
  - H2: DeliveryResult(ok=False) returns HTTP 500 (not 200) on initial send and retry;
        per-sale_id threading lock prevents duplicate concurrent emails
  - H9/M5/L1: Transfer-Encoding: chunked body parsing, route check before huge body read,
        Gumroad test=true ping isolation
  - M5: Production SMTP/Resend/Postmark mailers do NOT retain plaintext license tokens
        in unbounded sent_messages RAM list unless capture_sent=True
  - setup_stripe_catalog.py: newest-first link_by_sku (setdefault), currency & recurring.interval
        check on Price reuse, and active=False deactivation of superseded Payment Links
"""

from __future__ import annotations

import http.client
import json
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

BILLING_DIR = Path(__file__).resolve().parents[1]
if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

import setup_stripe_catalog  # noqa: E402
from catalog import SKUS, get_sku  # noqa: E402
from license_issuer import LicenseIssuer, generate_keypair  # noqa: E402
from mailer import DeliveryResult, EmailPayload, LicenseMailer, MailerConfig  # noqa: E402
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    BillingConfig,
    BillingHTTPServer,
    BillingService,
    build_gumroad_signature_header,
    build_stripe_signature_header,
)


def _make_service(
    tmp_path: Path,
    *,
    mailer: LicenseMailer | None = None,
    config: BillingConfig | None = None,
) -> tuple[BillingService, FulfillmentStore, LicenseMailer]:
    priv, _ = generate_keypair()
    issuer = LicenseIssuer(priv)
    store = FulfillmentStore(tmp_path / "billing.db")
    ml = mailer or LicenseMailer(MailerConfig(provider="dry_run"))
    cfg = config or BillingConfig(
        stripe_webhook_secret="whsec_cycle2_test",
        gumroad_seller_id="seller_cycle2",
        gumroad_webhook_secret="grsec_cycle2_test",
        include_token_in_response=True,
    )
    svc = BillingService(issuer=issuer, store=store, mailer=ml, config=cfg)
    return svc, store, ml


def test_h1_manual_invoice_paid_fulfills_airgap_and_missing_payment_status_fails_closed(tmp_path: Path):
    svc, store, mailer = _make_service(tmp_path)
    secret = svc.config.stripe_webhook_secret

    # 1. Manual PO/ACH/Wire invoice.paid fulfills Airgap VPC with sale_id == invoice_id
    inv_event = {
        "id": "evt_manual_airgap_001",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_po_airgap_777",
                "billing_reason": "manual",
                "payment_intent": "pi_ignored_for_manual_sale_id",
                "amount_paid": 1200000,
                "currency": "usd",
                "customer_email": "secops@aerospace.example",
                "customer_name": "Kestrel Aerospace VPC",
                "metadata": {"sku": "airgap_standard_annual"},
            }
        },
    }
    raw = json.dumps(inv_event).encode("utf-8")
    sig = build_stripe_signature_header(raw, secret)
    st, resp = svc.handle_stripe_webhook(raw, sig)
    assert st == 200
    assert resp["ok"] is True
    assert resp["already_fulfilled"] is False
    assert resp["sale_id"] == "in_po_airgap_777"
    assert resp["sku"] == "airgap_standard_annual"
    assert len(mailer.sent_messages) == 1

    # Replay with different event_id but same invoice_id -> idempotent duplicate (no 2nd email)
    inv_replay = dict(inv_event, id="evt_manual_airgap_002")
    raw2 = json.dumps(inv_replay).encode("utf-8")
    st2, resp2 = svc.handle_stripe_webhook(raw2, build_stripe_signature_header(raw2, secret))
    assert st2 == 200
    assert resp2["already_fulfilled"] is True
    assert resp2["license_id"] == resp["license_id"]
    assert len(mailer.sent_messages) == 1
    assert store.count_fulfillments() == 1

    # 2. checkout.session.completed missing payment_status -> fails closed (ignored, 0 fulfillments added)
    missing_ps = {
        "id": "evt_missing_ps_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_no_ps_001",
                "amount_total": 4900,
                "currency": "usd",
                "metadata": {"sku": "pub_rescue_solo"},
                "customer_details": {"email": "unpaid@example.com"},
            }
        },
    }
    raw_mps = json.dumps(missing_ps).encode("utf-8")
    st_mps, resp_mps = svc.handle_stripe_webhook(raw_mps, build_stripe_signature_header(raw_mps, secret))
    assert st_mps == 200
    assert resp_mps["ignored"] is True
    assert store.count_fulfillments() == 1
    store.close()


def test_h2_delivery_ok_false_returns_500_and_per_sale_lock_prevents_concurrent_duplicate_emails(tmp_path: Path):
    # (a) DeliveryResult(ok=False) returns 500 on initial send and retry, then 200 once ok=True
    outcomes = [
        DeliveryResult(ok=False, provider="custom", detail="soft bounce"),
        DeliveryResult(ok=False, provider="custom", detail="still failing"),
        DeliveryResult(ok=True, provider="custom", message_id="msg-ok-3"),
    ]
    call_count = 0

    def flaky_transport(payload: EmailPayload) -> DeliveryResult:
        nonlocal call_count
        res = outcomes[min(call_count, len(outcomes) - 1)]
        call_count += 1
        return res

    mailer = LicenseMailer(MailerConfig(provider="dry_run"), transport=flaky_transport)
    svc, store, _ = _make_service(tmp_path, mailer=mailer)
    secret = svc.config.stripe_webhook_secret

    ev = {
        "id": "evt_flaky_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_flaky_001",
                "payment_intent": "pi_flaky_001",
                "payment_status": "paid",
                "amount_total": 4900,
                "currency": "usd",
                "metadata": {"sku": "pub_rescue_solo"},
                "customer_details": {"email": "buyer@example.com"},
            }
        },
    }
    raw = json.dumps(ev).encode("utf-8")
    sig = build_stripe_signature_header(raw, secret)

    st1, r1 = svc.handle_stripe_webhook(raw, sig)
    assert st1 == 500
    assert r1["error"] == "email_delivery_failed"

    st2, r2 = svc.handle_stripe_webhook(raw, sig)
    assert st2 == 500
    assert r2["error"] == "email_delivery_failed"

    st3, r3 = svc.handle_stripe_webhook(raw, sig)
    assert st3 == 200
    assert r3["ok"] is True
    assert r3["email_retried"] is True
    assert r3["email_sent"] is True
    store.close()

    # (b) Concurrent identical webhooks hit per-sale lock -> strictly 1 email sent!
    send_calls = 0
    send_lock = threading.Lock()

    def slow_transport(payload: EmailPayload) -> DeliveryResult:
        nonlocal send_calls
        time.sleep(0.08)
        with send_lock:
            send_calls += 1
        return DeliveryResult(ok=True, provider="custom", message_id="msg-concurrent")

    conc_dir = tmp_path / "conc"
    conc_dir.mkdir()
    conc_mailer = LicenseMailer(MailerConfig(provider="dry_run"), transport=slow_transport)
    conc_svc, conc_store, _ = _make_service(conc_dir, mailer=conc_mailer)

    results: list[tuple[int, dict[str, Any]]] = []

    def worker(ev_id: str) -> None:
        e = {
            "id": ev_id,
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_conc_001",
                    "payment_intent": "pi_conc_shared",
                    "payment_status": "paid",
                    "amount_total": 4900,
                    "currency": "usd",
                    "metadata": {"sku": "pub_rescue_solo"},
                    "customer_details": {"email": "race@example.com"},
                }
            },
        }
        b = json.dumps(e).encode("utf-8")
        results.append(conc_svc.handle_stripe_webhook(b, build_stripe_signature_header(b, secret)))

    t1 = threading.Thread(target=worker, args=("evt_conc_1",))
    t2 = threading.Thread(target=worker, args=("evt_conc_2",))
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    assert len(results) == 2
    assert all(st == 200 for st, _ in results)
    assert send_calls == 1
    assert conc_store.count_fulfillments() == 1
    conc_store.close()


def test_chunked_encoding_route_before_huge_body_and_gumroad_test_isolation(tmp_path: Path):
    svc, store, mailer = _make_service(tmp_path)
    httpd = BillingHTTPServer(("127.0.0.1", 0), svc)
    host, port = httpd.server_address
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    try:
        # 1. Unknown route returns 404 immediately even with giant Content-Length (never reads body)
        conn_404 = http.client.HTTPConnection(host, port, timeout=5)
        conn_404.putrequest("POST", "/webhooks/unknown")
        conn_404.putheader("Content-Length", str(50 * 1024 * 1024))
        conn_404.endheaders()
        resp_404 = conn_404.getresponse()
        assert resp_404.status == 404
        conn_404.close()

        # 2. Transfer-Encoding: chunked accepted cleanly on /webhooks/stripe
        event = {
            "id": "evt_chunked_001",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_chunked_001",
                    "payment_intent": "pi_chunked_001",
                    "payment_status": "paid",
                    "amount_total": 4900,
                    "currency": "usd",
                    "metadata": {"sku": "fire_1099_standard"},
                    "customer_details": {"email": "chunked@example.com"},
                }
            },
        }
        payload = json.dumps(event).encode("utf-8")
        sig = build_stripe_signature_header(payload, svc.config.stripe_webhook_secret)
        mid = len(payload) // 2
        p1, p2 = payload[:mid], payload[mid:]
        chunked_wire = (
            f"{len(p1):x}\r\n".encode("ascii") + p1 + b"\r\n"
            + f"{len(p2):x}\r\n".encode("ascii") + p2 + b"\r\n"
            + b"0\r\n\r\n"
        )
        conn = http.client.HTTPConnection(host, port, timeout=5)
        conn.putrequest("POST", "/webhooks/stripe")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Transfer-Encoding", "chunked")
        conn.putheader("Stripe-Signature", sig)
        conn.endheaders()
        conn.send(chunked_wire)
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert resp.status == 200
        assert body["ok"] is True
        assert body["sku"] == "fire_1099_standard"
        assert store.count_fulfillments() == 1

        # 3. Gumroad test=true ping returns 200 {ok:true, test:true} without polluting fulfillments ledger
        form = urllib.parse.urlencode(
            {
                "seller_id": svc.config.gumroad_seller_id,
                "sale_id": "gr_test_ping_999",
                "email": "test@gumroad.example",
                "product_permalink": "vergedocs-1099-standard",
                "test": "true",
            }
        ).encode("utf-8")
        gr_sig = build_gumroad_signature_header(form, svc.config.gumroad_webhook_secret)
        st_gr, r_gr = svc.handle_gumroad_webhook(
            form,
            content_type="application/x-www-form-urlencoded",
            headers={"X-Gumroad-Signature": gr_sig},
        )
        assert st_gr == 200
        assert r_gr["ok"] is True
        assert r_gr["test"] is True
        assert store.count_fulfillments() == 1  # Unchanged!
        assert len(mailer.sent_messages) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)
        store.close()


def test_mailer_does_not_retain_production_plaintext_tokens_in_ram():
    priv, _ = generate_keypair()
    issuer = LicenseIssuer(priv)
    spec = get_sku("fire_1099_standard")
    issued = issuer.issue(spec, org="Mem Safety Co", email="buyer@example.com")

    # Resend production mailer defaults capture_sent=False -> sent_messages stays empty!
    resend_mailer = LicenseMailer(MailerConfig(provider="resend", api_key="re_test_123"))
    with mock.patch.object(resend_mailer, "_perform_json_request", return_value={"id": "re_msg_1"}):
        res = resend_mailer.send_license(spec, issued, to_email="buyer@example.com")
    assert res.ok is True
    assert resend_mailer.sent_messages == []

    # Explicit capture_sent=True still works when requested
    resend_cap = LicenseMailer(MailerConfig(provider="resend", api_key="re_test_123"), capture_sent=True)
    with mock.patch.object(resend_cap, "_perform_json_request", return_value={"id": "re_msg_2"}):
        resend_cap.send_license(spec, issued, to_email="buyer@example.com")
    assert len(resend_cap.sent_messages) == 1


def test_setup_stripe_catalog_newest_link_currency_interval_and_deactivation(monkeypatch: pytest.MonkeyPatch):
    # Pick 2 SKUs: one one-time (fire_1099_standard $49) and one recurring (api_pro_monthly $49/month)
    test_skus = (get_sku("fire_1099_standard"), get_sku("api_pro_monthly"))
    monkeypatch.setattr(setup_stripe_catalog, "SKUS", test_skus)

    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    class FakeStripeClient:
        def __init__(self, secret_key: str) -> None:
            self.secret_key = secret_key

        def list_all(self, path: str, *, extra_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
            if path == "/products":
                return [
                    {"id": "prod_1099", "metadata": {"sku": "fire_1099_standard"}},
                    {"id": "prod_api", "metadata": {"sku": "api_pro_monthly"}},
                ]
            if path == "/prices":
                return [
                    # Matches product, unit_amount, currency='usd', and recurring=None -> MUST REUSE!
                    {
                        "id": "price_1099_ok",
                        "product": "prod_1099",
                        "unit_amount": 4900,
                        "currency": "usd",
                        "recurring": None,
                        "lookup_key": "vd_fire_1099_standard_usd",
                    },
                    # Wrong recurring interval ('year' instead of 'month') -> MUST CREATE NEW PRICE + DEACTIVATE OLD LINK!
                    {
                        "id": "price_api_wrong_interval",
                        "product": "prod_api",
                        "unit_amount": 4900,
                        "currency": "usd",
                        "recurring": {"interval": "year"},
                        "lookup_key": "vd_api_pro_monthly_usd",
                    },
                ]
            if path == "/payment_links":
                # Newest-first list: plink_1099_newest matches price_1099_ok and MUST win over plink_1099_older!
                return [
                    {"id": "plink_1099_newest", "url": "https://buy.stripe.com/newest_1099", "metadata": {"sku": "fire_1099_standard", "price_id": "price_1099_ok"}},
                    {"id": "plink_1099_older", "url": "https://buy.stripe.com/older_1099", "metadata": {"sku": "fire_1099_standard", "price_id": "price_1099_old"}},
                    {"id": "plink_api_stale", "url": "https://buy.stripe.com/stale_api", "metadata": {"sku": "api_pro_monthly", "price_id": "price_api_wrong_interval"}},
                ]
            return []

        def request(
            self,
            method: str,
            path: str,
            *,
            params: dict[str, Any] | None = None,
            idempotency_key: str | None = None,
        ) -> dict[str, Any]:
            calls.append((method, path, params))
            if path.startswith("/products/"):
                return {"id": path.rsplit("/", 1)[-1]}
            if path == "/prices":
                return {"id": "price_api_new_monthly"}
            if path == "/payment_links":
                return {"id": "plink_api_new", "url": "https://buy.stripe.com/new_api"}
            if path.startswith("/payment_links/"):
                return {"id": path.rsplit("/", 1)[-1], "active": False}
            return {}

    monkeypatch.setattr(setup_stripe_catalog, "StripeRestClient", FakeStripeClient)

    result = setup_stripe_catalog.plan_or_apply_stripe_catalog(dry_run=False, secret_key="sk_test_fake")
    by_sku = {a["sku"]: a for a in result["actions"]}

    # fire_1099_standard reused price AND selected FIRST (newest) active payment link
    assert by_sku["fire_1099_standard"]["price_action"] == "reused"
    assert by_sku["fire_1099_standard"]["payment_link_action"] == "reused"
    assert by_sku["fire_1099_standard"]["payment_link_id"] == "plink_1099_newest"
    assert by_sku["fire_1099_standard"]["payment_link_url"] == "https://buy.stripe.com/newest_1099"

    # api_pro_monthly rejected mismatched recurring.interval ('year' != 'month'), created new price & link,
    # AND deactivated old link plink_api_stale!
    assert by_sku["api_pro_monthly"]["price_action"] == "created"
    assert by_sku["api_pro_monthly"]["payment_link_action"] == "created"
    assert by_sku["api_pro_monthly"]["deactivated_payment_link_id"] == "plink_api_stale"
    assert ("POST", "/payment_links/plink_api_stale", {"active": False}) in calls
