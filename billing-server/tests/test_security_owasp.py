"""OWASP Security & Hardening Test Suite for VergeDocs Billing Webhook Server.

Covers:
  1. Stripe & Gumroad webhook signature/secret spoofing & fail-closed checks
  2. Replay-window enforcement & SQLite idempotency (no duplicate issuance/email)
  3. SQL injection resistance in email, sale_id, event_id, and query parameters
  4. Path traversal & dot-file probing rejection (404, zero filesystem disclosure)
  5. Oversized body rejection (413) & invalid Content-Length (400)
  6. Malformed JSON / non-object JSON payload rejection (400)
  7. Unauthorized admin/debug endpoint probing & default token non-disclosure

Copyright (c) 2026 VergeDocs — https://vergedocs.com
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

import pytest

BILLING_DIR = Path(__file__).resolve().parent.parent
if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

from license_issuer import LicenseIssuer, generate_keypair  # noqa: E402
from mailer import LicenseMailer, MailerConfig  # noqa: E402
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    MAX_REQUEST_BODY_BYTES,
    BillingConfig,
    BillingHTTPServer,
    BillingService,
    build_stripe_signature_header,
)


@pytest.fixture()
def secure_server(tmp_path: Path):
    priv_pem, _ = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    store = FulfillmentStore(tmp_path / "owasp_fulfillments.db")
    mailer = LicenseMailer(MailerConfig(provider="dry_run"))
    config = BillingConfig(
        stripe_webhook_secret="whsec_owasp_test_secret_2026",
        stripe_tolerance_seconds=300,
        gumroad_seller_id="seller_owasp_2026",
        gumroad_webhook_secret="gr_owasp_secret_2026",
        include_token_in_response=False,  # Production default: do not return raw token in HTTP body
    )
    service = BillingService(issuer=issuer, store=store, mailer=mailer, config=config)
    httpd = BillingHTTPServer(("127.0.0.1", 0), service)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield {
            "port": port,
            "service": service,
            "store": store,
            "mailer": mailer,
            "config": config,
        }
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)
        store.close()


def _req(
    port: int,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        parsed = json.loads(raw) if raw.strip() else {}
        return resp.status, hdrs, parsed
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 1. Stripe & Gumroad Signature Spoofing & Fail-Closed Checks
# ---------------------------------------------------------------------------


def test_stripe_signature_spoofing_and_fail_closed(secure_server: dict[str, Any], tmp_path: Path) -> None:
    port = secure_server["port"]
    secret = secure_server["config"].stripe_webhook_secret
    payload = json.dumps(
        {
            "id": "evt_spoof_001",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_spoof_001",
                    "payment_status": "paid",
                    "metadata": {"sku": "airgap_enterprise_annual"},
                    "customer_details": {"email": "attacker@evil.example"},
                }
            },
        }
    ).encode("utf-8")

    now_ts = int(time.time())
    spoof_headers = [
        f"t={now_ts},v1={'0' * 64}",
        f"t={now_ts},v1=deadbeef,v1=cafebabe",
        f"t={now_ts}",
        "t=not_an_int,v1=" + "a" * 64,
        "malformed_without_equals",
        build_stripe_signature_header(payload, "whsec_wrong_secret", timestamp=now_ts),
        build_stripe_signature_header(payload, secret, timestamp=now_ts - 360),
        build_stripe_signature_header(payload, secret, timestamp=now_ts + 360),
    ]
    for hdr in spoof_headers:
        st, hdrs, resp = _req(
            port,
            "POST",
            "/webhooks/stripe",
            body=payload,
            headers={"Content-Type": "application/json", "Stripe-Signature": hdr},
        )
        assert st == 400
        assert resp.get("ok") is False
        assert hdrs.get("x-content-type-options") == "nosniff"

    assert secure_server["store"].count_fulfillments() == 0
    assert len(secure_server["mailer"].sent_messages) == 0

    # Fail-closed when Stripe webhook secret is unconfigured
    priv, _ = generate_keypair()
    unconf_svc = BillingService(
        issuer=LicenseIssuer(priv),
        store=FulfillmentStore(tmp_path / "unconf.db"),
        mailer=LicenseMailer(MailerConfig(provider="dry_run")),
        config=BillingConfig(stripe_webhook_secret="", gumroad_seller_id="", gumroad_webhook_secret=""),
    )
    try:
        st_unconf, resp_unconf = unconf_svc.handle_stripe_webhook(payload, f"t={now_ts},v1=abc")
        assert st_unconf == 500
        assert resp_unconf["error"] == "stripe_secret_not_configured"
        st_gr, resp_gr = unconf_svc.handle_gumroad_webhook(b"seller_id=x&sale_id=1&email=a@b.c")
        assert st_gr == 403
        assert resp_gr["error"] == "gumroad_auth_failed"
    finally:
        unconf_svc.store.close()


def test_gumroad_spoofing_and_refund_protection(secure_server: dict[str, Any]) -> None:
    port = secure_server["port"]
    cfg = secure_server["config"]

    base_params = {
        "seller_id": cfg.gumroad_seller_id,
        "sale_id": "gr_spoof_001",
        "product_permalink": "vergedocs-pub-rescue-agency",
        "email": "attacker@evil.example",
    }

    # Missing secret -> 403
    body = urllib.parse.urlencode(base_params).encode("utf-8")
    st1, _, r1 = _req(
        port,
        "POST",
        "/webhooks/gumroad",
        body=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert st1 == 403
    assert r1["error"] == "gumroad_auth_failed"

    # Wrong X-Gumroad-Secret -> 403
    st2, _, _ = _req(
        port,
        "POST",
        "/webhooks/gumroad",
        body=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "X-Gumroad-Secret": "wrong"},
    )
    assert st2 == 403

    # Wrong seller_id even with valid secret -> 403
    wrong_seller = urllib.parse.urlencode({**base_params, "seller_id": "forged_seller"}).encode("utf-8")
    st3, _, _ = _req(
        port,
        "POST",
        f"/webhooks/gumroad?token={cfg.gumroad_webhook_secret}",
        body=wrong_seller,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert st3 == 403

    # Refunded ping must NOT issue a license
    refund_body = urllib.parse.urlencode({**base_params, "refunded": "true"}).encode("utf-8")
    st4, _, r4 = _req(
        port,
        "POST",
        f"/webhooks/gumroad?token={cfg.gumroad_webhook_secret}",
        body=refund_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert st4 == 200
    assert r4.get("ignored") is True
    assert secure_server["store"].count_fulfillments() == 0


# ---------------------------------------------------------------------------
# 2. Replay / Idempotency & Default Token Non-Disclosure
# ---------------------------------------------------------------------------


def test_replay_idempotency_and_token_non_disclosure(secure_server: dict[str, Any]) -> None:
    port = secure_server["port"]
    secret = secure_server["config"].stripe_webhook_secret

    event = {
        "id": "evt_replay_guard_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_replay_001",
                "payment_status": "paid",
                "amount_total": 4900,
                "currency": "usd",
                "metadata": {"sku": "pub_rescue_solo"},
                "customer_details": {"email": "buyer@northwind.example", "name": "Northwind Logistics"},
            }
        },
    }
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, secret)

    st1, _, r1 = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": sig},
    )
    assert st1 == 200
    assert r1["already_fulfilled"] is False
    # Production default: license_token is NEVER leaked in HTTP webhook response body
    assert "license_token" not in r1

    # Replay same event with fresh signature -> idempotent, no duplicate email or row
    sig2 = build_stripe_signature_header(raw, secret)
    st2, _, r2 = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": sig2},
    )
    assert st2 == 200
    assert r2["already_fulfilled"] is True
    assert r2["license_id"] == r1["license_id"]
    assert secure_server["store"].count_fulfillments() == 1
    assert len(secure_server["mailer"].sent_messages) == 1

    # Replay same event with stale timestamp -> rejected with 400
    stale_sig = build_stripe_signature_header(raw, secret, timestamp=int(time.time()) - 900)
    st3, _, r3 = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": stale_sig},
    )
    assert st3 == 400
    assert r3["error"] == "stripe_timestamp_out_of_tolerance"


# ---------------------------------------------------------------------------
# 3. SQL Injection Resistance in Query / Email / Sale ID Params
# ---------------------------------------------------------------------------


def test_sql_injection_resistance_in_email_and_query_params(secure_server: dict[str, Any]) -> None:
    port = secure_server["port"]
    secret = secure_server["config"].stripe_webhook_secret
    cfg = secure_server["config"]

    sqli_email = "attacker@evil.example'; DROP TABLE fulfillments; --"
    sqli_sale = "sale_1' OR '1'='1"

    # Attempt SQLi via Stripe email & sale_id
    event = {
        "id": "evt_sqli_001' OR '1'='1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": sqli_sale,
                "payment_status": "paid",
                "amount_total": 4900,
                "currency": "usd",
                "metadata": {"sku": "pub_rescue_solo", "org": "'); DELETE FROM audit_events; --"},
                "customer_details": {"email": sqli_email},
            }
        },
    }
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, secret)
    st, _, resp = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": sig},
    )
    assert st == 200
    assert resp["ok"] is True

    # Attempt SQLi via Gumroad query parameters & form fields
    gr_body = urllib.parse.urlencode(
        {
            "seller_id": cfg.gumroad_seller_id,
            "sale_id": "gr_sqli' UNION SELECT * FROM fulfillments --",
            "product_permalink": "vergedocs-pub-rescue-solo",
            "email": "user' OR 1=1 --@example.com",
            "price": "4900",
            "currency": "usd",
        }
    ).encode("utf-8")
    sqli_q = urllib.parse.quote("' OR '1'='1")
    st_gr, _, _ = _req(
        port,
        "POST",
        f"/webhooks/gumroad?token={urllib.parse.quote(cfg.gumroad_webhook_secret)}&email={sqli_q}",
        body=gr_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert st_gr == 200

    # Verify SQLite tables & parameterized lookups remain completely intact
    assert secure_server["store"].count_fulfillments() == 2
    assert secure_server["store"].get_by_sale("stripe", "' OR '1'='1") is None
    assert secure_server["store"].get_by_sale("stripe", sqli_sale) is not None
    assert len(secure_server["store"].list_audit_events(limit=10)) >= 2


# ---------------------------------------------------------------------------
# 4. Path Traversal, Oversized Body, Malformed JSON & Admin Probes
# ---------------------------------------------------------------------------


def test_path_traversal_and_unauthorized_admin_endpoints(secure_server: dict[str, Any]) -> None:
    port = secure_server["port"]

    probed_paths = [
        "/../../etc/passwd",
        "/webhooks/stripe/../../fulfillments.db",
        "/%2e%2e/%2e%2e/etc/shadow",
        "/admin",
        "/admin/licenses",
        "/admin/fulfillments",
        "/admin/export",
        "/debug/vars",
        "/fulfillments.db",
        "/.env",
    ]
    for path in probed_paths:
        st_get, hdrs_get, resp_get = _req(port, "GET", path)
        assert st_get == 404, f"Expected 404 for GET {path}, got {st_get}"
        assert resp_get.get("error") == "not_found"
        assert hdrs_get.get("x-content-type-options") == "nosniff"

        st_post, _, resp_post = _req(
            port,
            "POST",
            path,
            body=b"{}",
            headers={"Content-Type": "application/json", "Content-Length": "2"},
        )
        assert st_post == 404, f"Expected 404 for POST {path}, got {st_post}"
        assert resp_post.get("error") == "not_found"


def test_oversized_body_and_malformed_json_rejections(secure_server: dict[str, Any]) -> None:
    port = secure_server["port"]
    secret = secure_server["config"].stripe_webhook_secret

    # 1. Oversized Content-Length -> 413 payload_too_large
    too_big_len = MAX_REQUEST_BODY_BYTES + 1024
    st_big, _, resp_big = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=b"{}",
        headers={
            "Content-Type": "application/json",
            "Content-Length": str(too_big_len),
        },
    )
    assert st_big == 413
    assert resp_big["error"] == "payload_too_large"

    # 2. Invalid Content-Length header -> 400
    st_cl, _, resp_cl = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": "invalid"},
    )
    assert st_cl == 400
    assert resp_cl["error"] == "invalid_content_length"

    # 3. Valid Stripe signature over malformed JSON -> 400 invalid_json
    bad_json = b"{broken_json: [1, 2,"
    sig_bad = build_stripe_signature_header(bad_json, secret)
    st_mj, _, resp_mj = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=bad_json,
        headers={"Content-Type": "application/json", "Stripe-Signature": sig_bad},
    )
    assert st_mj == 400
    assert resp_mj["error"] == "invalid_json"

    # 4. Valid Stripe signature over non-object JSON (array) -> 400 invalid_payload
    arr_json = b"[1, 2, 3]"
    sig_arr = build_stripe_signature_header(arr_json, secret)
    st_arr, _, resp_arr = _req(
        port,
        "POST",
        "/webhooks/stripe",
        body=arr_json,
        headers={"Content-Type": "application/json", "Stripe-Signature": sig_arr},
    )
    assert st_arr == 400
    assert resp_arr["error"] == "invalid_payload"

    # 5. Malformed JSON on Gumroad endpoint -> 400 invalid_payload
    st_gr_mj, _, resp_gr_mj = _req(
        port,
        "POST",
        f"/webhooks/gumroad?token={secure_server['config'].gumroad_webhook_secret}",
        body=b"{not-valid-json",
        headers={"Content-Type": "application/json"},
    )
    assert st_gr_mj == 400
    assert resp_gr_mj["error"] == "invalid_payload"
