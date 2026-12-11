"""Pass-3 Adversarial Audit Kill Regression Suite (Findings #12, #14, #35).

Verifies:
  - Finding #12: Delayed Stripe settlement runbook & handler parity across all 7 required
    Stripe webhook events (`checkout.session.completed`,
    `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`,
    `invoice.paid`, `charge.refunded`, `charge.dispute.created`, `charge.dispute.closed`)
    plus delayed success (1 key) and delayed failure (0 keys) with authoritative line items.
  - Finding #14: Authoritative provider-owned Stripe line-item reconciliation:
    * `session.metadata.price_id` is NEVER treated as an authoritative provider line item
    * Unexpanded Checkout sessions invoke Stripe API lookup
      (`GET https://api.stripe.com/v1/checkout/sessions/{session_id}/line_items`)
    * Shared-price offers ($49, $149) require unique provider price/product + currency +
      expected amount + quantity == 1 match; metadata is cross-checked only
    * Missing/failed/ambiguous/conflicting/multi-quantity orders are HELD in `review_queue`
      with status `needs_review` and issue ZERO keys.
  - Finding #35: Partial refunds, cumulative `refunded_amount_cents` vs `amount_total_cents`,
    `charge.dispute.closed` resolution, and durable `pending_reversals` queueing +
    automatic reconciliation for out-of-order unmatched refunds and disputes.
"""

from __future__ import annotations

import io
import json
import sqlite3
import sys
import urllib.parse
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

BILLING_DIR = Path(__file__).resolve().parents[1]
if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

from license_issuer import LicenseIssuer, generate_keypair  # noqa: E402
from mailer import DeliveryResult, EmailPayload, LicenseMailer, MailerConfig  # noqa: E402
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    BillingConfig,
    BillingService,
    StripeLookupError,
    build_gumroad_signature_header,
    build_stripe_signature_header,
    fetch_stripe_checkout_line_items,
)


def _real_mock_mailer() -> LicenseMailer:
    def _transport(payload: EmailPayload) -> DeliveryResult:
        return DeliveryResult(
            ok=True,
            provider="mock-smtp",
            message_id=f"mock-{payload.license_id}",
            detail="Delivered via Pass-3 test transport",
            simulated=False,
        )

    return LicenseMailer(
        MailerConfig(provider="smtp", smtp_host="smtp.test.invalid"),
        transport=_transport,
        capture_sent=True,
    )


def _make_service(
    tmp_path: Path,
    *,
    config: BillingConfig | None = None,
    stripe_line_items_fetcher: Any = None,
    db_name: str = "pass3.db",
) -> tuple[BillingService, FulfillmentStore, LicenseMailer]:
    priv, _ = generate_keypair()
    issuer = LicenseIssuer(priv)
    store = FulfillmentStore(tmp_path / db_name)
    mailer = _real_mock_mailer()
    cfg = config or BillingConfig(
        stripe_webhook_secret="whsec_pass3_test_secret",
        gumroad_seller_id="seller_pass3",
        gumroad_webhook_secret="grsec_pass3_secret",
        environment="test",
    )
    svc = BillingService(
        issuer=issuer,
        store=store,
        mailer=mailer,
        config=cfg,
        stripe_line_items_fetcher=stripe_line_items_fetcher,
    )
    return svc, store, mailer


def _post_stripe(svc: BillingService, event: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, svc.config.stripe_webhook_secret)
    return svc.handle_stripe_webhook(raw, sig)


def _post_gumroad(svc: BillingService, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    body = urllib.parse.urlencode(params).encode("utf-8")
    sig = build_gumroad_signature_header(body, svc.config.gumroad_webhook_secret)
    return svc.handle_gumroad_webhook(
        body,
        content_type="application/x-www-form-urlencoded",
        headers={"X-Gumroad-Signature": sig},
    )


# ---------------------------------------------------------------------------
# Finding #12: Runbook 7-Event Parity & Delayed Settlement Verification
# ---------------------------------------------------------------------------


def test_f12_runbook_and_server_cover_all_7_required_stripe_events_and_delayed_verification(
    tmp_path: Path,
) -> None:
    runbook_path = BILLING_DIR / "DAY1-WAVE1-CHECKOUT-RUNBOOK.md"
    runbook = runbook_path.read_text(encoding="utf-8")

    required_events = {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
        "checkout.session.async_payment_failed",
        "invoice.paid",
        "charge.refunded",
        "charge.dispute.created",
        "charge.dispute.closed",
    }
    for evt in required_events:
        assert evt in runbook, f"Runbook missing required Stripe event: {evt}"

    # Server supported events must match all 7 required events
    assert required_events.issubset(BillingService._SUPPORTED_STRIPE_EVENTS)

    # Runbook explicitly documents delayed success (1 key) and delayed failure (0 keys) test-mode check
    assert "Delayed Success Path" in runbook
    assert "Delayed Failure Path" in runbook
    assert "payment_status=unpaid" in runbook

    # End-to-end delayed settlement with authoritative Stripe API line_items lookup:
    # delayed success -> 1 key; delayed failure -> 0 keys
    line_items_by_session = {
        "cs_delayed_ok_1": [
            {
                "quantity": 1,
                "price": {
                    "id": "price_live_1099_std_49",
                    "unit_amount": 4900,
                    "currency": "usd",
                    "product": "prod_1099_std",
                },
            }
        ],
    }
    cfg = BillingConfig(
        stripe_webhook_secret="whsec_f12_pass3",
        stripe_price_id_to_sku={"price_live_1099_std_49": "fire_1099_standard"},
        stripe_product_id_to_sku={"prod_1099_std": "fire_1099_standard"},
    )
    svc, store, mailer = _make_service(
        tmp_path,
        config=cfg,
        stripe_line_items_fetcher=lambda sid: line_items_by_session[sid],
    )
    try:
        # 1. Delayed success flow: unpaid -> 0 keys, then async_payment_succeeded -> 1 key
        st_u, r_u = _post_stripe(
            svc,
            {
                "id": "evt_f12_unpaid_1",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_delayed_ok_1",
                        "payment_intent": "pi_delayed_ok_1",
                        "payment_status": "unpaid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard"},
                        "customer_details": {"email": "ach-ok@example.com"},
                    }
                },
            },
        )
        assert st_u == 200 and r_u["pending"] is True
        assert store.count_fulfillments() == 0
        assert len(mailer.sent_messages) == 0

        st_s, r_s = _post_stripe(
            svc,
            {
                "id": "evt_f12_succ_1",
                "type": "checkout.session.async_payment_succeeded",
                "data": {
                    "object": {
                        "id": "cs_delayed_ok_1",
                        "payment_intent": "pi_delayed_ok_1",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard"},
                        "customer_details": {"email": "ach-ok@example.com"},
                    }
                },
            },
        )
        assert st_s == 200
        assert r_s["ok"] is True
        assert r_s["already_fulfilled"] is False
        assert r_s["sku"] == "fire_1099_standard"
        assert store.count_fulfillments() == 1
        assert len(mailer.sent_messages) == 1

        # 2. Delayed failure flow: unpaid -> 0 keys, then async_payment_failed -> 0 keys
        st_u2, r_u2 = _post_stripe(
            svc,
            {
                "id": "evt_f12_unpaid_2",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_delayed_fail_2",
                        "payment_intent": "pi_delayed_fail_2",
                        "payment_status": "unpaid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard"},
                        "customer_details": {"email": "ach-fail@example.com"},
                    }
                },
            },
        )
        assert st_u2 == 200 and r_u2["pending"] is True
        st_f2, r_f2 = _post_stripe(
            svc,
            {
                "id": "evt_f12_fail_2",
                "type": "checkout.session.async_payment_failed",
                "data": {
                    "object": {
                        "id": "cs_delayed_fail_2",
                        "payment_intent": "pi_delayed_fail_2",
                        "customer_details": {"email": "ach-fail@example.com"},
                    }
                },
            },
        )
        assert st_f2 == 200 and r_f2["async_payment_failed"] is True
        pend = store.get_pending_session("stripe", "cs_delayed_fail_2")
        assert pend is not None and pend.status == "failed"
        assert store.count_fulfillments() == 1
        assert len(mailer.sent_messages) == 1
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Finding #14: Authoritative Provider Line-Items Reconciliation & API Lookup
# ---------------------------------------------------------------------------


def test_f14_stripe_api_line_items_lookup_helper_url_auth_and_validation() -> None:
    captured_req: dict[str, Any] = {}

    class _FakeResp:
        def __init__(self, body: bytes) -> None:
            self._buf = io.BytesIO(body)

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_args: Any) -> None:
            return None

    def _fake_open(self_opener: Any, req: Any, timeout: float = 10.0) -> _FakeResp:
        captured_req["url"] = req.full_url
        captured_req["method"] = req.get_method()
        captured_req["auth"] = req.get_header("Authorization")
        captured_req["timeout"] = timeout
        body = json.dumps(
            {
                "object": "list",
                "data": [
                    {
                        "id": "li_1",
                        "quantity": 1,
                        "price": {
                            "id": "price_live_1099_49",
                            "unit_amount": 4900,
                            "currency": "usd",
                            "product": {"id": "prod_1099_std", "metadata": {"sku": "fire_1099_standard"}},
                        },
                    }
                ],
            }
        ).encode("utf-8")
        return _FakeResp(body)

    with mock.patch("urllib.request.OpenerDirector.open", _fake_open):
        items = fetch_stripe_checkout_line_items("cs_live_abc123", "sk_test_secret_999", timeout_seconds=7.5)

    assert len(items) == 1
    assert items[0]["price"]["id"] == "price_live_1099_49"
    assert items[0]["quantity"] == 1
    assert captured_req["method"] == "GET"
    assert (
        captured_req["url"]
        == "https://api.stripe.com/v1/checkout/sessions/cs_live_abc123/line_items?limit=100&expand[]=data.price.product"
    )
    assert captured_req["auth"] == "Bearer sk_test_secret_999"
    assert captured_req["timeout"] == 7.5

    # Rejects path-traversal session IDs and missing API key
    with pytest.raises(StripeLookupError):
        fetch_stripe_checkout_line_items("../charges", "sk_test_secret_999")
    with pytest.raises(StripeLookupError):
        fetch_stripe_checkout_line_items("cs_live_abc123", "")


def test_f14_never_trusts_session_metadata_price_id_or_shared_price_ambiguity(tmp_path: Path) -> None:
    # Shared-$49 catalog offers: pub_rescue_solo ($49) vs fire_1099_standard ($49)
    price_map = {
        "price_live_pub_49": "pub_rescue_solo",
        "price_live_1099_49": "fire_1099_standard",
    }
    prod_map = {
        "prod_live_pub": "pub_rescue_solo",
        "prod_live_1099": "fire_1099_standard",
    }

    # Case 1: session.metadata.price_id WITHOUT line_items & WITHOUT API fetcher MUST be held in review_queue!
    # Even when environment="test" and NO price map is configured, metadata.price_id is NEVER trusted!
    svc_bare, store_bare, mailer_bare = _make_service(tmp_path, db_name="bare.db")
    try:
        st_m, r_m = _post_stripe(
            svc_bare,
            {
                "id": "evt_f14_meta_pid_only",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_meta_pid_only",
                        "payment_intent": "pi_meta_pid_only",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo", "price_id": "price_live_pub_49"},
                        "customer_details": {"email": "spoof@example.com"},
                    }
                },
            },
        )
        assert st_m == 422
        assert r_m["quarantined"] is True
        assert r_m["status"] == "needs_review"
        assert r_m["error"] == "missing_provider_line_items"
        assert store_bare.count_fulfillments() == 0
        assert len(mailer_bare.sent_messages) == 0
        q = store_bare.list_review_queue()
        assert len(q) == 1 and q[0].status == "needs_review"
    finally:
        store_bare.close()

    # Case 2: Unexpanded webhook triggers Stripe API lookup -> resolves shared-$49 offers authoritatively,
    # cross-checks metadata, rejects mismatches/ambiguity/bad quantity/lookup failures with status='needs_review'!
    api_responses: dict[str, Any] = {
        # Exact match for fire_1099_standard ($49)
        "cs_lookup_1099_ok": [
            {
                "quantity": 1,
                "price": {
                    "id": "price_live_1099_49",
                    "unit_amount": 4900,
                    "currency": "usd",
                    "product": "prod_live_1099",
                },
            }
        ],
        # Provider line item is pub_rescue_solo ($49) while session metadata claims fire_1099_standard ($49)!
        "cs_lookup_shared_price_mismatch": [
            {
                "quantity": 1,
                "price": {
                    "id": "price_live_pub_49",
                    "unit_amount": 4900,
                    "currency": "usd",
                    "product": "prod_live_pub",
                },
            }
        ],
        # Provider line item has quantity=2 (must hold for review, not silently issue 1 key!)
        "cs_lookup_qty_2": [
            {
                "quantity": 2,
                "price": {
                    "id": "price_live_pub_49",
                    "unit_amount": 4900,
                    "currency": "usd",
                    "product": "prod_live_pub",
                },
            }
        ],
        # Multi-line-item cart -> must hold for review
        "cs_lookup_multi_items": [
            {
                "quantity": 1,
                "price": {"id": "price_live_pub_49", "unit_amount": 4900, "currency": "usd", "product": "prod_live_pub"},
            },
            {
                "quantity": 1,
                "price": {"id": "price_live_1099_49", "unit_amount": 4900, "currency": "usd", "product": "prod_live_1099"},
            },
        ],
        # Metadata price_id disagrees with authoritative line_item price.id
        "cs_lookup_meta_pid_disagree": [
            {
                "quantity": 1,
                "price": {"id": "price_live_1099_49", "unit_amount": 4900, "currency": "usd", "product": "prod_live_1099"},
            }
        ],
    }
    lookup_calls: list[str] = []

    def _mock_fetcher(session_id: str) -> list[dict[str, Any]]:
        lookup_calls.append(session_id)
        if session_id == "cs_lookup_api_err":
            raise StripeLookupError("Simulated Stripe 503 outage")
        return api_responses[session_id]

    cfg_strict = BillingConfig(
        stripe_webhook_secret="whsec_f14_strict",
        stripe_price_id_to_sku=price_map,
        stripe_product_id_to_sku=prod_map,
    )
    svc, store, mailer = _make_service(
        tmp_path,
        config=cfg_strict,
        stripe_line_items_fetcher=_mock_fetcher,
        db_name="strict.db",
    )
    try:
        # 2a. Unexpanded event -> calls Stripe API lookup -> confirms fire_1099_standard -> issues 1 key!
        st_ok, r_ok = _post_stripe(
            svc,
            {
                "id": "evt_f14_lookup_ok",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_lookup_1099_ok",
                        "payment_intent": "pi_lookup_1099_ok",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard"},
                        "customer_details": {"email": "cpa@lookup.example"},
                    }
                },
            },
        )
        assert st_ok == 200 and r_ok["ok"] is True
        assert r_ok["sku"] == "fire_1099_standard"
        assert "cs_lookup_1099_ok" in lookup_calls
        assert store.count_fulfillments() == 1
        assert len(mailer.sent_messages) == 1

        # 2b. Same $49 price, metadata claims fire_1099_standard, Stripe API says pub_rescue_solo -> HELD!
        st_mm, r_mm = _post_stripe(
            svc,
            {
                "id": "evt_f14_shared_mm",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_lookup_shared_price_mismatch",
                        "payment_intent": "pi_shared_mm",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard"},
                        "customer_details": {"email": "mm@lookup.example"},
                    }
                },
            },
        )
        assert st_mm == 422
        assert r_mm["quarantined"] is True
        assert r_mm["status"] == "needs_review"
        assert r_mm["error"] == "price_entitlement_mismatch"

        # 2c. Metadata price_id disagrees with authoritative provider price.id -> HELD!
        st_mp, r_mp = _post_stripe(
            svc,
            {
                "id": "evt_f14_meta_pid_disagree",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_lookup_meta_pid_disagree",
                        "payment_intent": "pi_meta_pid_disagree",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard", "price_id": "price_live_pub_49"},
                        "customer_details": {"email": "mp@lookup.example"},
                    }
                },
            },
        )
        assert st_mp == 422 and r_mp["status"] == "needs_review"
        assert r_mp["error"] == "price_entitlement_mismatch"

        # 2d. Quantity == 2 -> HELD in review_queue with status='needs_review'!
        st_q2, r_q2 = _post_stripe(
            svc,
            {
                "id": "evt_f14_qty_2",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_lookup_qty_2",
                        "payment_intent": "pi_qty_2",
                        "payment_status": "paid",
                        "amount_total": 9800,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "qty2@lookup.example"},
                    }
                },
            },
        )
        assert st_q2 == 422 and r_q2["status"] == "needs_review"
        assert r_q2["error"] == "unexpected_line_item_quantity"

        # 2e. Multi-item cart -> HELD in review_queue!
        st_mi, r_mi = _post_stripe(
            svc,
            {
                "id": "evt_f14_multi_items",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_lookup_multi_items",
                        "payment_intent": "pi_multi_items",
                        "payment_status": "paid",
                        "amount_total": 9800,
                        "currency": "usd",
                        "customer_details": {"email": "multi@lookup.example"},
                    }
                },
            },
        )
        assert st_mi == 422 and r_mi["status"] == "needs_review"
        assert r_mi["error"] == "multiple_line_items_needs_review"

        # 2f. Stripe API lookup error -> HELD in review_queue (NEVER falls back to metadata)!
        st_err, r_err = _post_stripe(
            svc,
            {
                "id": "evt_f14_api_err",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_lookup_api_err",
                        "payment_intent": "pi_api_err",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "err@lookup.example"},
                    }
                },
            },
        )
        assert st_err == 422 and r_err["status"] == "needs_review"
        assert r_err["error"] == "provider_line_items_lookup_failed"

        # Still ONLY 1 fulfillment (2a) and 5 quarantined anomalies all with status='needs_review'!
        assert store.count_fulfillments() == 1
        assert len(mailer.sent_messages) == 1
        anomalies = store.list_review_queue(limit=20)
        assert len(anomalies) == 5
        assert all(a.status == "needs_review" for a in anomalies)
    finally:
        store.close()

    # Case 3: Ambiguous opaque price shared by multiple $49 offers with NO price map -> HELD!
    cfg_ambig = BillingConfig(
        stripe_webhook_secret="whsec_f14_ambig",
        require_provider_line_items=True,
    )
    svc_ambig, store_ambig, mailer_ambig = _make_service(
        tmp_path,
        config=cfg_ambig,
        stripe_line_items_fetcher=lambda _sid: [
            {
                "quantity": 1,
                "price": {
                    "id": "price_opaque_49_no_lookup_key",
                    "unit_amount": 4900,
                    "currency": "usd",
                    "product": "prod_opaque_no_meta",
                },
            }
        ],
        db_name="ambig.db",
    )
    try:
        st_a, r_a = _post_stripe(
            svc_ambig,
            {
                "id": "evt_f14_ambig_49",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_ambig_49",
                        "payment_intent": "pi_ambig_49",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "ambig@example.com"},
                    }
                },
            },
        )
        assert st_a == 422
        assert r_a["quarantined"] is True
        assert r_a["status"] == "needs_review"
        assert r_a["error"] == "unverified_or_ambiguous_provider_item"
        assert "shared by" in r_a["message"]
        assert store_ambig.count_fulfillments() == 0
        assert len(mailer_ambig.sent_messages) == 0
    finally:
        store_ambig.close()


# ---------------------------------------------------------------------------
# Finding #35: Partial Refunds, Full Refunds, Dispute Closed & Out-of-Order Reversals
# ---------------------------------------------------------------------------


def test_f35_partial_refund_then_full_refund_progression_and_resend_policy(tmp_path: Path) -> None:
    svc, store, mailer = _make_service(tmp_path, db_name="f35_partial.db")
    try:
        # 1. Create a 4,900-cent ($49) order
        st_buy, r_buy = _post_stripe(
            svc,
            {
                "id": "evt_f35_buy_4900",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f35_4900",
                        "payment_intent": "pi_f35_4900",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "partial@example.com"},
                    }
                },
            },
        )
        assert st_buy == 200
        assert r_buy["entitlement_status"] == "active"
        assert r_buy["amount_total_cents"] == 4900
        assert r_buy["refunded_amount_cents"] == 0
        assert len(mailer.sent_messages) == 1

        # 2. 100-cent partial refund on 4,900-cent order -> MUST mark 'partially_refunded' (NOT 'refunded'!)
        # Even if webhook payload erroneously carries refunded=True alongside amount_refunded=100!
        st_p1, r_p1 = _post_stripe(
            svc,
            {
                "id": "evt_f35_ref_100",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_4900",
                        "payment_intent": "pi_f35_4900",
                        "amount": 4900,
                        "amount_refunded": 100,
                        "refunded": False,
                    }
                },
            },
        )
        assert st_p1 == 200
        assert r_p1["updated"] is True
        assert r_p1["entitlement_status"] == "partially_refunded"
        assert r_p1["refunded_amount_cents"] == 100
        assert r_p1["amount_total_cents"] == 4900

        rec1 = store.get_by_sale("stripe", "pi_f35_4900")
        assert rec1 is not None
        assert rec1.entitlement_status == "partially_refunded"
        assert rec1.refunded_amount_cents == 100
        assert rec1.amount_total_cents == 4900

        # Idempotent replay of exact same 100-cent refund event does NOT double-count!
        st_p1_dup, r_p1_dup = _post_stripe(
            svc,
            {
                "id": "evt_f35_ref_100",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_4900",
                        "payment_intent": "pi_f35_4900",
                        "amount": 4900,
                        "amount_refunded": 100,
                        "refunded": False,
                    }
                },
            },
        )
        assert st_p1_dup == 200
        assert r_p1_dup["refunded_amount_cents"] == 100
        assert r_p1_dup["entitlement_status"] == "partially_refunded"

        # Automated license resend MUST STILL WORK while partially_refunded!
        st_resend_ok, r_resend_ok = svc.resend_license(provider="stripe", sale_id="pi_f35_4900")
        assert st_resend_ok == 200
        assert r_resend_ok["ok"] is True
        assert r_resend_ok["entitlement_status"] == "partially_refunded"
        assert r_resend_ok["refunded_amount_cents"] == 100
        assert len(mailer.sent_messages) == 2

        # 3. Subsequent 4,800-cent refund (cumulative 4,900) -> transitions to 'refunded' & BLOCKS resends!
        st_full, r_full = _post_stripe(
            svc,
            {
                "id": "evt_f35_ref_4800_rem",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_4900",
                        "payment_intent": "pi_f35_4900",
                        "amount": 4900,
                        "amount_refunded": 4800,
                        "refunded": True,
                    }
                },
            },
        )
        assert st_full == 200
        assert r_full["updated"] is True
        assert r_full["entitlement_status"] == "refunded"
        assert r_full["refunded_amount_cents"] == 4900
        assert r_full["amount_total_cents"] == 4900

        rec_full = store.get_by_sale("stripe", "pi_f35_4900")
        assert rec_full is not None
        assert rec_full.entitlement_status == "refunded"
        assert rec_full.refunded_amount_cents == 4900

        # Automated resend MUST now be blocked (HTTP 409)
        st_blk, r_blk = svc.resend_license(provider="stripe", sale_id="pi_f35_4900")
        assert st_blk == 409
        assert r_blk["error"] == "entitlement_revoked"
        assert r_blk["entitlement_status"] == "refunded"
        assert len(mailer.sent_messages) == 2

        # Late out-of-order replay of a smaller refund (100 cents) NEVER downgrades 'refunded'
        st_late, r_late = _post_stripe(
            svc,
            {
                "id": "evt_f35_ref_late_small",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_4900",
                        "payment_intent": "pi_f35_4900",
                        "amount": 4900,
                        "amount_refunded": 100,
                        "refunded": False,
                    }
                },
            },
        )
        assert st_late == 200
        assert r_late["entitlement_status"] == "refunded"
        assert r_late["refunded_amount_cents"] == 4900

        # 4. Also verify Stripe standard cumulative format (100 -> 4900) AND erroneous refunded=True on 100c partial!
        st_b2, _ = _post_stripe(
            svc,
            {
                "id": "evt_f35_buy_2",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_f35_2",
                        "payment_intent": "pi_f35_2",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_standard"},
                        "customer_details": {"email": "partial2@example.com"},
                    }
                },
            },
        )
        assert st_b2 == 200
        st_p2, r_p2 = _post_stripe(
            svc,
            {
                "id": "evt_f35_p2_100",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_2",
                        "payment_intent": "pi_f35_2",
                        "amount": 4900,
                        "amount_refunded": 100,
                        "refunded": True,  # Even with refunded=True, 100 < 4900 => partially_refunded!
                    }
                },
            },
        )
        assert st_p2 == 200
        assert r_p2["entitlement_status"] == "partially_refunded"
        assert r_p2["refunded_amount_cents"] == 100

        st_f2, r_f2 = _post_stripe(
            svc,
            {
                "id": "evt_f35_p2_4900",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_f35_2",
                        "payment_intent": "pi_f35_2",
                        "amount": 4900,
                        "amount_refunded": 4900,
                        "refunded": True,
                    }
                },
            },
        )
        assert st_f2 == 200
        assert r_f2["entitlement_status"] == "refunded"
        assert r_f2["refunded_amount_cents"] == 4900
    finally:
        store.close()


def test_f35_out_of_order_unmatched_reversals_queue_and_auto_reconcile(tmp_path: Path) -> None:
    svc, store, mailer = _make_service(tmp_path, db_name="f35_ooo.db")
    try:
        # 1. Out-of-order PARTIAL refund (100c) arrives BEFORE the 4,900c sale!
        st_q1, r_q1 = _post_stripe(
            svc,
            {
                "id": "evt_ooo_ref_partial",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_ooo_1",
                        "payment_intent": "pi_ooo_partial_1",
                        "amount": 4900,
                        "amount_refunded": 100,
                        "refunded": False,
                    }
                },
            },
        )
        assert st_q1 == 200
        assert r_q1["queued_for_reconciliation"] is True
        assert r_q1["updated"] is False
        assert r_q1["reversal_id"] >= 1
        pending_before = store.list_pending_reversals(status="pending_reconciliation")
        assert len(pending_before) == 1
        assert pending_before[0].payment_intent_id == "pi_ooo_partial_1"
        assert pending_before[0].refund_amount_cents == 100

        # Now the matching 4,900c sale arrives -> auto-reconciles to partially_refunded (100/4900) and emails license!
        st_s1, r_s1 = _post_stripe(
            svc,
            {
                "id": "evt_ooo_sale_1",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_ooo_1",
                        "payment_intent": "pi_ooo_partial_1",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "ooo-partial@example.com"},
                    }
                },
            },
        )
        assert st_s1 == 200
        assert r_s1["ok"] is True
        assert r_s1["entitlement_status"] == "partially_refunded"
        assert r_s1["refunded_amount_cents"] == 100
        assert r_s1["amount_total_cents"] == 4900
        assert r_s1["email_sent"] is True
        assert len(mailer.sent_messages) == 1
        assert store.list_pending_reversals(status="pending_reconciliation") == []
        reconciled_rows = store.list_pending_reversals(status="reconciled")
        assert len(reconciled_rows) == 1
        assert reconciled_rows[0].reconciled_license_id == r_s1["license_id"]

        # 2. Out-of-order FULL refund (4,900c) arrives BEFORE the sale -> queued, then auto-reconciles
        #    and BLOCKS emailing a license key!
        st_q2, r_q2 = _post_stripe(
            svc,
            {
                "id": "evt_ooo_ref_full",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "id": "ch_ooo_full",
                        "payment_intent": "pi_ooo_full_2",
                        "amount": 4900,
                        "amount_refunded": 4900,
                        "refunded": True,
                    }
                },
            },
        )
        assert st_q2 == 200 and r_q2["queued_for_reconciliation"] is True

        st_s2, r_s2 = _post_stripe(
            svc,
            {
                "id": "evt_ooo_sale_2",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_ooo_2",
                        "payment_intent": "pi_ooo_full_2",
                        "payment_status": "paid",
                        "amount_total": 4900,
                        "currency": "usd",
                        "metadata": {"sku": "pub_rescue_solo"},
                        "customer_details": {"email": "ooo-full@example.com"},
                    }
                },
            },
        )
        assert st_s2 == 200
        assert r_s2["entitlement_status"] == "refunded"
        assert r_s2["refunded_amount_cents"] == 4900
        assert r_s2["resend_blocked"] is True
        assert r_s2["reconciled_reversals"] is True
        assert r_s2["email_sent"] is False
        assert len(mailer.sent_messages) == 1  # ZERO email sent for already-refunded sale!
        st_res2, _ = svc.resend_license(provider="stripe", sale_id="pi_ooo_full_2")
        assert st_res2 == 409

        # 3. Out-of-order charge.dispute.created -> queued, auto-reconciles on sale, then charge.dispute.closed(won) restores!
        st_d1, r_d1 = _post_stripe(
            svc,
            {
                "id": "evt_ooo_disp_3",
                "type": "charge.dispute.created",
                "data": {
                    "object": {
                        "id": "dp_ooo_3",
                        "charge": "ch_ooo_3",
                        "payment_intent": "pi_ooo_disp_3",
                        "reason": "general",
                    }
                },
            },
        )
        assert st_d1 == 200 and r_d1["queued_for_reconciliation"] is True

        st_s3, r_s3 = _post_stripe(
            svc,
            {
                "id": "evt_ooo_sale_3",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_ooo_3",
                        "payment_intent": "pi_ooo_disp_3",
                        "payment_status": "paid",
                        "amount_total": 14900,
                        "currency": "usd",
                        "metadata": {"sku": "fire_1099_firm"},
                        "customer_details": {"email": "ooo-disp@example.com"},
                    }
                },
            },
        )
        assert st_s3 == 200
        assert r_s3["entitlement_status"] == "disputed"
        assert r_s3["resend_blocked"] is True
        assert len(mailer.sent_messages) == 1

        # Dispute closed as WON -> restores active entitlement and allows resend!
        st_dc_won, r_dc_won = _post_stripe(
            svc,
            {
                "id": "evt_ooo_disp_3_won",
                "type": "charge.dispute.closed",
                "data": {
                    "object": {
                        "id": "dp_ooo_3",
                        "charge": "ch_ooo_3",
                        "payment_intent": "pi_ooo_disp_3",
                        "status": "won",
                    }
                },
            },
        )
        assert st_dc_won == 200
        assert r_dc_won["updated"] is True
        assert r_dc_won["entitlement_status"] == "active"

        st_res3, r_res3 = svc.resend_license(provider="stripe", sale_id="pi_ooo_disp_3")
        assert st_res3 == 200 and r_res3["email_sent"] is True
        assert len(mailer.sent_messages) == 2

        # 4. Gumroad out-of-order partial refund -> queued -> auto-reconciles when sale arrives
        st_gr_q, r_gr_q = _post_gumroad(
            svc,
            {
                "seller_id": svc.config.gumroad_seller_id,
                "sale_id": "gr_ooo_partial_1",
                "refunded_amount": "500",
                "email": "grooo@example.com",
            },
        )
        assert st_gr_q == 200
        assert r_gr_q["queued_for_reconciliation"] is True
        assert r_gr_q["ignored"] is True

        st_gr_s, r_gr_s = _post_gumroad(
            svc,
            {
                "seller_id": svc.config.gumroad_seller_id,
                "sale_id": "gr_ooo_partial_1",
                "product_permalink": "vergedocs-pub-rescue-solo",
                "email": "grooo@example.com",
                "price": "4900",
                "currency": "usd",
            },
        )
        assert st_gr_s == 200
        assert r_gr_s["entitlement_status"] == "partially_refunded"
        assert r_gr_s["refunded_amount_cents"] == 500
        assert r_gr_s["amount_total_cents"] == 4900
    finally:
        store.close()


def test_f35_legacy_sqlite_schema_migration_backfills_amount_total_cents(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE fulfillments (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            provider         TEXT NOT NULL,
            event_id         TEXT NOT NULL,
            sale_id          TEXT NOT NULL DEFAULT '',
            sku              TEXT NOT NULL,
            product_line     TEXT NOT NULL,
            tier             TEXT NOT NULL,
            buyer_email      TEXT NOT NULL,
            buyer_org        TEXT NOT NULL,
            amount_cents     INTEGER NOT NULL DEFAULT 0,
            currency         TEXT NOT NULL DEFAULT 'usd',
            license_id       TEXT NOT NULL,
            license_token    TEXT NOT NULL,
            email_sent       INTEGER NOT NULL DEFAULT 0,
            email_provider   TEXT NOT NULL DEFAULT '',
            email_message_id TEXT NOT NULL DEFAULT '',
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL,
            UNIQUE(provider, event_id),
            UNIQUE(provider, sale_id)
        );
        INSERT INTO fulfillments (
            provider, event_id, sale_id, sku, product_line, tier,
            buyer_email, buyer_org, amount_cents, currency,
            license_id, license_token, email_sent, email_provider,
            email_message_id, created_at, updated_at
        ) VALUES (
            'stripe', 'evt_legacy_1', 'pi_legacy_1', 'pub_rescue_solo', 'publisher_rescue', 'solo',
            'legacy@example.com', 'Legacy Org', 4900, 'usd',
            'VD-LEG-1', 'vd_pub_v1.a.b', 1, 'resend',
            'msg-leg-1', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        );
        """
    )
    conn.commit()
    conn.close()

    store = FulfillmentStore(db_file)
    try:
        rec = store.get_by_sale("stripe", "pi_legacy_1")
        assert rec is not None
        assert rec.amount_total_cents == 4900
        assert rec.refunded_amount_cents == 0
        assert rec.delivery_status == "sent"

        # Applying a 100-cent partial refund on the migrated legacy row works cleanly!
        updated = store.apply_refund(
            rec.id,
            refund_delta_cents=100,
            provider="stripe",
            event_id="evt_leg_ref_1",
            note="legacy partial refund",
        )
        assert updated.entitlement_status == "partially_refunded"
        assert updated.refunded_amount_cents == 100
        assert updated.amount_total_cents == 4900
    finally:
        store.close()
