"""Cycle-3 Final Surgical Polish Regression Tests for VergeDocs Billing Server.

Covers:
  - MEDIUM 7 (setup_stripe_catalog.py):
      * build_payment_link_payload stores 'price_id' in Payment Link metadata
      * Reuses an active Payment Link ONLY if its metadata 'price_id' == price['id']
        (or line_items matches price['id'])
      * Rotates when existing link has missing/mismatched price_id even if price was reused
      * Deactivates ALL older active Payment Links for a SKU when rotating (or pruning duplicates)
  - LOW 10 (webhook_server.py):
      * Caps chunked trailer lines (MAX_CHUNKED_TRAILER_LINES=64 -> HTTP 400 if exceeded)
      * Bounds/evicts idle entries in _sale_locks cleanly when exceeding MAX_SALE_LOCKS
"""

from __future__ import annotations

import http.client
import json
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

BILLING_DIR = Path(__file__).resolve().parents[1]
if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

import setup_stripe_catalog  # noqa: E402
import webhook_server  # noqa: E402
from catalog import get_sku  # noqa: E402
from license_issuer import LicenseIssuer, generate_keypair  # noqa: E402
from mailer import LicenseMailer, MailerConfig  # noqa: E402
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    MAX_CHUNKED_TRAILER_LINES,
    BillingConfig,
    BillingHTTPServer,
    BillingService,
    build_stripe_signature_header,
)


def _make_service(tmp_path: Path) -> tuple[BillingService, FulfillmentStore]:
    priv, _ = generate_keypair()
    issuer = LicenseIssuer(priv)
    store = FulfillmentStore(tmp_path / "billing_c3.db")
    mailer = LicenseMailer(MailerConfig(provider="dry_run"))
    cfg = BillingConfig(
        stripe_webhook_secret="whsec_cycle3_test",
        gumroad_seller_id="seller_cycle3",
        gumroad_webhook_secret="grsec_cycle3_test",
    )
    return BillingService(issuer=issuer, store=store, mailer=mailer, config=cfg), store


def test_setup_stripe_catalog_price_id_metadata_and_deactivates_all_stale_links(
    monkeypatch: pytest.MonkeyPatch,
):
    sku_a = get_sku("fire_1099_standard")
    sku_b = get_sku("pub_rescue_solo")
    sku_c = get_sku("scan_relay_single")

    # 1. Payload includes price_id in metadata
    pl_payload = setup_stripe_catalog.build_payment_link_payload(sku_a, "price_xyz_123")
    assert pl_payload["metadata"]["price_id"] == "price_xyz_123"
    assert pl_payload["metadata"]["sku"] == sku_a.sku

    monkeypatch.setattr(setup_stripe_catalog, "SKUS", (sku_a, sku_b, sku_c))
    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    class FakeStripeClient:
        def __init__(self, secret_key: str) -> None:
            self.secret_key = secret_key

        def list_all(self, path: str, *, extra_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
            if path == "/products":
                return [
                    {"id": "prod_a", "metadata": {"sku": sku_a.sku}},
                    {"id": "prod_b", "metadata": {"sku": sku_b.sku}},
                    {"id": "prod_c", "metadata": {"sku": sku_c.sku}},
                ]
            if path == "/prices":
                return [
                    # All 3 prices match current specs -> price_action == 'reused' for all 3!
                    {
                        "id": "price_a_cur",
                        "product": "prod_a",
                        "unit_amount": sku_a.unit_amount_cents,
                        "currency": "usd",
                        "recurring": None,
                        "lookup_key": sku_a.stripe_lookup_key,
                    },
                    {
                        "id": "price_b_cur",
                        "product": "prod_b",
                        "unit_amount": sku_b.unit_amount_cents,
                        "currency": "usd",
                        "recurring": None,
                        "lookup_key": sku_b.stripe_lookup_key,
                    },
                    {
                        "id": "price_c_cur",
                        "product": "prod_c",
                        "unit_amount": sku_c.unit_amount_cents,
                        "currency": "usd",
                        "recurring": None,
                        "lookup_key": sku_c.stripe_lookup_key,
                    },
                ]
            if path == "/payment_links":
                return [
                    # sku_a: 2 active links pointing to OLD prices (no match!) -> BOTH must be deactivated!
                    {"id": "plink_a_old_1", "url": "https://buy.stripe.com/a1", "metadata": {"sku": sku_a.sku, "price_id": "price_a_stale"}},
                    {"id": "plink_a_old_2", "url": "https://buy.stripe.com/a2", "metadata": {"sku": sku_a.sku}},
                    # sku_b: matches via line_items + 1 extra stale link -> reuse matching, deactivate stale!
                    {
                        "id": "plink_b_lineitems",
                        "url": "https://buy.stripe.com/b_ok",
                        "metadata": {"sku": sku_b.sku},
                        "line_items": {"data": [{"price": {"id": "price_b_cur"}}]},
                    },
                    {"id": "plink_b_stale", "url": "https://buy.stripe.com/b_stale", "metadata": {"sku": sku_b.sku, "price_id": "price_b_old"}},
                    # sku_c: matches via metadata price_id cleanly
                    {"id": "plink_c_ok", "url": "https://buy.stripe.com/c_ok", "metadata": {"sku": sku_c.sku, "price_id": "price_c_cur"}},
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
            if path == "/payment_links":
                return {"id": "plink_a_fresh", "url": "https://buy.stripe.com/a_fresh"}
            if path.startswith("/payment_links/"):
                return {"id": path.rsplit("/", 1)[-1], "active": False}
            return {}

    monkeypatch.setattr(setup_stripe_catalog, "StripeRestClient", FakeStripeClient)

    result = setup_stripe_catalog.plan_or_apply_stripe_catalog(dry_run=False, secret_key="sk_test_c3")
    by_sku = {a["sku"]: a for a in result["actions"]}

    # sku_a rotated and deactivated BOTH older active links!
    assert by_sku[sku_a.sku]["payment_link_action"] == "created"
    assert by_sku[sku_a.sku]["payment_link_id"] == "plink_a_fresh"
    assert by_sku[sku_a.sku]["deactivated_payment_link_ids"] == ["plink_a_old_1", "plink_a_old_2"]
    assert ("POST", "/payment_links/plink_a_old_1", {"active": False}) in calls
    assert ("POST", "/payment_links/plink_a_old_2", {"active": False}) in calls

    # sku_b reused matching line_items link and deactivated the extra stale link
    assert by_sku[sku_b.sku]["payment_link_action"] == "reused"
    assert by_sku[sku_b.sku]["payment_link_id"] == "plink_b_lineitems"
    assert by_sku[sku_b.sku]["deactivated_payment_link_ids"] == ["plink_b_stale"]

    # sku_c reused cleanly with 0 deactivations
    assert by_sku[sku_c.sku]["payment_link_action"] == "reused"
    assert by_sku[sku_c.sku]["payment_link_id"] == "plink_c_ok"
    assert "deactivated_payment_link_ids" not in by_sku[sku_c.sku]


def test_webhook_server_caps_chunked_trailers_and_bounds_sale_locks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    svc, store = _make_service(tmp_path)
    httpd = BillingHTTPServer(("127.0.0.1", 0), svc)
    host, port = httpd.server_address
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    try:
        payload = json.dumps({"id": "evt_tr", "type": "ping", "data": {"object": {}}}).encode("utf-8")
        sig = build_stripe_signature_header(payload, svc.config.stripe_webhook_secret)

        # 1. > MAX_CHUNKED_TRAILER_LINES trailer lines -> HTTP 400
        too_many_trailers = b"".join(
            f"X-Trailer-{i}: val\r\n".encode("ascii") for i in range(MAX_CHUNKED_TRAILER_LINES + 5)
        )
        wire_bad = (
            f"{len(payload):x}\r\n".encode("ascii")
            + payload
            + b"\r\n0\r\n"
            + too_many_trailers
            + b"\r\n"
        )
        conn = http.client.HTTPConnection(host, port, timeout=5)
        conn.putrequest("POST", "/webhooks/stripe")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Transfer-Encoding", "chunked")
        conn.putheader("Stripe-Signature", sig)
        conn.endheaders()
        conn.send(wire_bad)
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert resp.status == 400
        assert body["error"] == "too_many_chunked_trailers"

        # 2. <= MAX_CHUNKED_TRAILER_LINES trailer lines -> succeeds (200)
        ok_trailers = b"X-Trailer-1: ok\r\nX-Trailer-2: ok\r\n"
        wire_ok = (
            f"{len(payload):x}\r\n".encode("ascii")
            + payload
            + b"\r\n0\r\n"
            + ok_trailers
            + b"\r\n"
        )
        conn2 = http.client.HTTPConnection(host, port, timeout=5)
        conn2.putrequest("POST", "/webhooks/stripe")
        conn2.putheader("Content-Type", "application/json")
        conn2.putheader("Transfer-Encoding", "chunked")
        conn2.putheader("Stripe-Signature", sig)
        conn2.endheaders()
        conn2.send(wire_ok)
        resp2 = conn2.getresponse()
        resp2.read()
        conn2.close()
        assert resp2.status == 200
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)

    # 3. _sale_locks bounds & evicts idle locks cleanly (never grows unboundedly)
    monkeypatch.setattr(webhook_server, "MAX_SALE_LOCKS", 16)
    for idx in range(50):
        with svc._acquire_sale_lock("stripe", f"sale_{idx}", f"evt_{idx}"):
            pass
    assert len(svc._sale_locks) <= 16
    assert svc._sale_lock_refs == {}
    store.close()
