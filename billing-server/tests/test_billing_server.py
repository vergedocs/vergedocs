"""Comprehensive pytest suite for VergeDocs Zero-Touch Billing & Ed25519 Fulfillment Server.

Covers:
  1. Complete 16-SKU catalog validation & resolver tests
  2. Real cross-verification of issued Ed25519 tokens against EVERY existing product verifier:
       - airgap-engine/license_manager.py
       - tools/scan-relay/license_gate.py (cryptography + pure-Python RFC 8032 verifier)
       - tools/publisher-rescue/license_gate.py
       - tools/1099-converter/license_gate.py
       - vd_suite_v1 & vd_api_v1 tokens
  3. Live ThreadingHTTPServer Stripe webhook verification:
       - Valid checkout.session.completed & invoice.paid fulfillment
       - Tampered body, missing header, wrong secret, expired/future timestamp -> HTTP 400
       - SQLite idempotency (replayed event returns already_fulfilled=True, same key, 1 email)
  4. Live ThreadingHTTPServer Gumroad Ping verification:
       - Valid form-urlencoded & JSON payloads -> HTTP 200 + real cross-verified Ed25519 key
       - Invalid secret / wrong seller_id -> HTTP 403
       - Duplicate sale_id replay idempotency
  5. Email rendering (plain text + HTML escaping + CLI activation command + download link)
  6. setup_stripe_catalog.py --dry-run: zero network calls + 1:1 coverage of EVERY
     data-checkout-slot in site/ HTML and site/assets/app.js

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

BILLING_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BILLING_DIR.parent
SITE_DIR = REPO_ROOT / "site"

if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

from catalog import (  # noqa: E402
    LEAD_CAPTURE_SLOTS,
    SKUS,
    SKU_BY_ID,
    get_sku,
    resolve_sku_from_gumroad,
)
from license_issuer import (  # noqa: E402
    PRODUCTION_PUBLIC_KEY_B64URL,
    LicenseIssuanceError,
    LicenseIssuer,
    export_public_key_b64url,
    generate_keypair,
    load_private_key_from_env,
    verify_token,
)
from mailer import (  # noqa: E402
    DeliveryResult,
    EmailPayload,
    LicenseMailer,
    MailDeliveryError,
    MailerConfig,
    render_license_email,
)
from setup_stripe_catalog import (  # noqa: E402
    build_payment_link_payload,
    build_price_payload,
    discover_site_checkout_slots,
    main as setup_stripe_main,
    plan_or_apply_stripe_catalog,
)
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    BillingConfig,
    BillingHTTPServer,
    BillingService,
    build_gumroad_signature_header,
    build_stripe_signature_header,
    make_shutdown_handler,
    sanitize_log_text,
)


def _load_external_module(module_name: str, file_path: Path) -> ModuleType:
    """Dynamically load an existing VergeDocs product verifier without altering sys.path."""
    assert file_path.is_file(), f"Missing product verifier module: {file_path}"
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def product_verifiers() -> dict[str, ModuleType]:
    return {
        "airgap": _load_external_module(
            "vd_real_airgap_license_manager",
            REPO_ROOT / "airgap-engine" / "license_manager.py",
        ),
        "scan_relay": _load_external_module(
            "vd_real_scan_relay_license_gate",
            REPO_ROOT / "tools" / "scan-relay" / "license_gate.py",
        ),
        "publisher_rescue": _load_external_module(
            "vd_real_publisher_rescue_license_gate",
            REPO_ROOT / "tools" / "publisher-rescue" / "license_gate.py",
        ),
        "fire_1099": _load_external_module(
            "vd_real_fire_1099_license_gate",
            REPO_ROOT / "tools" / "1099-converter" / "license_gate.py",
        ),
        "suite": _load_external_module(
            "vd_real_suite_license_gate",
            REPO_ROOT / "suite" / "license_gate.py",
        ),
    }


@pytest.fixture()
def issuer() -> LicenseIssuer:
    priv_pem, _ = generate_keypair()
    return LicenseIssuer(priv_pem)


@pytest.fixture()
def live_server(tmp_path: Path, issuer: LicenseIssuer):
    """Spin up a real ThreadingHTTPServer on an ephemeral loopback port."""
    store = FulfillmentStore(tmp_path / "fulfillments.db")
    mailer = LicenseMailer(MailerConfig(provider="dry_run"))
    config = BillingConfig(
        stripe_webhook_secret="whsec_test_vergedocs_stripe_secret_2026",
        stripe_tolerance_seconds=300,
        gumroad_seller_id="seller_vd_2026",
        gumroad_webhook_secret="gr_test_vergedocs_secret_2026",
        admin_token="adm_test_vergedocs_health_2026",
        include_token_in_response=True,
    )
    service = BillingService(issuer=issuer, store=store, mailer=mailer, config=config)
    httpd = BillingHTTPServer(("127.0.0.1", 0), service)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield {
            "base_url": f"http://127.0.0.1:{port}",
            "service": service,
            "store": store,
            "mailer": mailer,
            "issuer": issuer,
            "config": config,
        }
    finally:
        httpd.shutdown()
        httpd.server_close()
        store.close()


def _http_request(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    parsed = urllib.parse.urlparse(url)
    assert parsed.scheme == "http" and parsed.hostname
    target = parsed.path or "/"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=5)
    try:
        conn.request(method, target, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        return resp.status, json.loads(raw) if raw.strip() else {}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 1. Catalog Tests (All 16 Commercial SKUs)
# ---------------------------------------------------------------------------


def test_catalog_has_all_19_commercial_skus_with_unique_identifiers() -> None:
    expected_skus = {
        "scan_relay_single",
        "scan_relay_office",
        "scan_relay_multisite",
        "scan_relay_msp",
        "pub_rescue_solo",
        "pub_rescue_team",
        "pub_rescue_agency",
        "fire_1099_standard",
        "fire_1099_firm",
        "suite_solo_annual",
        "suite_team_annual",
        "api_starter_monthly",
        "api_pro_monthly",
        "api_ultra_monthly",
        "airgap_standard_annual",
        "airgap_enterprise_annual",
        "mailveil_team_25",
        "mailveil_business_150",
        "mailveil_enterprise",
    }
    assert len(SKUS) == 19
    assert set(SKU_BY_ID.keys()) == expected_skus
    assert len({s.stripe_slot for s in SKUS}) == 19
    assert len({s.stripe_lookup_key for s in SKUS}) == 19
    for spec in SKUS:
        assert spec.price_usd > 0
        assert get_sku(spec.sku) == spec
        assert get_sku(spec.stripe_slot) == spec
        assert get_sku(spec.stripe_lookup_key) == spec
        if spec.gumroad_slot:
            assert get_sku(spec.gumroad_slot) == spec
        if spec.gumroad_permalink:
            assert resolve_sku_from_gumroad(product_permalink=spec.gumroad_permalink) == spec


# ---------------------------------------------------------------------------
# 2. Real Cross-Verification Against EVERY Existing VergeDocs Product Verifier
# ---------------------------------------------------------------------------


def test_cross_verify_airgap_tokens_with_real_airgap_verifier(
    issuer: LicenseIssuer, product_verifiers: dict[str, ModuleType]
) -> None:
    airgap_mod = product_verifiers["airgap"]

    # Standard Annual ($12,000/yr, 8 cores)
    std = issuer.issue(
        "airgap_standard_annual",
        org="Northwind Defense Systems",
        email="infra@northwind.example",
    )
    assert std.token.startswith("vd_airgap_v1.")
    claims_std = airgap_mod.verify_license(std.token, issuer.public_key_pem)
    assert claims_std.org == "Northwind Defense Systems"
    assert claims_std.tier == "standard"
    assert claims_std.max_cores == 8
    assert claims_std.airgap_only is True
    assert claims_std.mode == "licensed"

    # Enterprise Annual ($25,000/yr, unlimited cores)
    ent = issuer.issue(
        "airgap_enterprise_annual",
        org="Apex Sovereign Cloud",
        email="secops@apex.example",
    )
    claims_ent = airgap_mod.verify_license(ent.token, issuer.public_key_b64url)
    assert claims_ent.org == "Apex Sovereign Cloud"
    assert claims_ent.tier == "enterprise"
    assert claims_ent.max_cores >= 100_000
    assert claims_ent.extra.get("unlimited_cores") is True
    assert claims_ent.airgap_only is True

    # Tampered token must be rejected by real airgap verifier
    parts = std.token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.{'A' * len(parts[2])}"
    with pytest.raises(airgap_mod.LicenseError):
        airgap_mod.verify_license(tampered, issuer.public_key_pem)


@pytest.mark.parametrize(
    ("sku", "expected_tier", "expected_copiers"),
    [
        ("scan_relay_single", "single", 3),
        ("scan_relay_office", "office", 15),
        ("scan_relay_multisite", "multisite", 250),
        ("scan_relay_msp", "msp", None),
    ],
)
def test_cross_verify_scan_relay_tokens_with_real_verifier(
    issuer: LicenseIssuer,
    product_verifiers: dict[str, ModuleType],
    sku: str,
    expected_tier: str,
    expected_copiers: int | None,
) -> None:
    relay_mod = product_verifiers["scan_relay"]

    issued = issuer.issue(sku, org="Harbor MSP Group", email="ops@harbormsp.example")
    assert issued.token.startswith("vd_relay_v1.")
    assert issued.payload["max_copiers"] == expected_copiers

    base_tier_cap = relay_mod.TIERS[expected_tier].max_copiers
    expected_effective = (
        None
        if (expected_copiers is None or base_tier_cap is None)
        else min(base_tier_cap, expected_copiers)
    )

    # Verify with BOTH accelerated cryptography AND pure-Python RFC 8032 verifier
    for force_pure in (False, True):
        info = relay_mod.verify_license_key(
            issued.token,
            public_key=issuer.public_key_b64url,
            force_pure_python=force_pure,
        )
        assert info.valid is True, f"Failed verification (pure={force_pure}): {info.reason}"
        assert info.mode == "licensed"
        assert info.tier.code == expected_tier
        assert info.tier.max_copiers == expected_effective
        assert info.customer == "Harbor MSP Group"
        assert info.license_id == issued.license_id

    # Also confirm optional finite expiration formats as YYYY-MM-DD for date.fromisoformat()
    timed = issuer.issue(sku, org="Timed Trial Co", days_valid=30)
    info_timed = relay_mod.verify_license_key(
        timed.token, public_key=issuer.public_key_b64url
    )
    assert info_timed.valid is True
    assert info_timed.expires_at is not None and len(info_timed.expires_at) == 10


@pytest.mark.parametrize(
    ("sku", "expected_tier", "expected_seats"),
    [
        ("pub_rescue_solo", "solo", 1),
        ("pub_rescue_team", "team", 5),
        ("pub_rescue_agency", "agency", 0),
    ],
)
def test_cross_verify_publisher_rescue_tokens_with_real_verifier(
    issuer: LicenseIssuer,
    product_verifiers: dict[str, ModuleType],
    sku: str,
    expected_tier: str,
    expected_seats: int,
) -> None:
    pub_mod = product_verifiers["publisher_rescue"]

    issued = issuer.issue(
        sku, org="Civic Print Archives", email="migrations@civic.example"
    )
    assert issued.token.startswith("vd_pub_v1.")

    claims_pem = pub_mod.verify_license(issued.token, issuer.public_key_pem)
    claims_b64 = pub_mod.verify_license(issued.token, issuer.public_key_b64url)
    for claims in (claims_pem, claims_b64):
        assert claims.is_licensed is True
        assert claims.is_perpetual is True
        assert claims.tier == expected_tier
        assert claims.seats == expected_seats
        assert claims.holder == "Civic Print Archives"
        assert claims.email == "migrations@civic.example"
        assert claims.cli_batch_enabled is True
        assert set(claims.allowed_formats) == {"pdf", "docx", "pptx"}


@pytest.mark.parametrize(
    ("sku", "expected_tier", "expected_seats", "expected_batch"),
    [
        ("fire_1099_standard", "standard", 1, False),
        ("fire_1099_firm", "firm", 5, True),
    ],
)
def test_cross_verify_1099_converter_tokens_with_real_verifier(
    issuer: LicenseIssuer,
    product_verifiers: dict[str, ModuleType],
    sku: str,
    expected_tier: str,
    expected_seats: int,
    expected_batch: bool,
) -> None:
    fire_mod = product_verifiers["fire_1099"]

    issued = issuer.issue(sku, org="Summit Tax & CPA", email="filing@summitcpa.example")
    assert issued.token.startswith("vd_1099_v1.")

    status_pem = fire_mod.verify_license(issued.token, issuer.public_key_pem)
    status_b64 = fire_mod.verify_license(issued.token, issuer.public_key_b64url)
    for status in (status_pem, status_b64):
        assert status.licensed is True
        assert status.mode == "licensed"
        assert status.tier == expected_tier
        assert status.org == "Summit Tax & CPA"
        assert status.seats == expected_seats
        assert status.mask_tins is False
        assert status.batch_enabled is expected_batch


@pytest.mark.parametrize(
    ("sku", "expected_tier", "expected_seats", "expected_price"),
    [
        ("suite_solo_annual", "solo", 1, 29),
        ("suite_team_annual", "team", 5, 79),
    ],
)
def test_cross_verify_suite_tokens_with_real_suite_verifier(
    issuer: LicenseIssuer,
    product_verifiers: dict[str, ModuleType],
    sku: str,
    expected_tier: str,
    expected_seats: int,
    expected_price: int,
) -> None:
    """Verify issued vd_suite_v1 tokens pass suite/license_gate.py with product='suite'."""
    suite_mod = product_verifiers["suite"]
    spec = get_sku(sku)
    assert spec.license_product_id == "suite"
    assert spec.price_usd == expected_price
    assert spec.billing_interval == "one_time"
    assert spec.default_days_valid is None

    issued = issuer.issue(sku, org="Meridian Engineering", email="dev@meridian.example")
    assert issued.token.startswith("vd_suite_v1.")
    assert issued.payload["product"] == "suite"

    for pub in (issuer.public_key_pem, issuer.public_key_b64url):
        claims = suite_mod.verify_license(issued.token, pub)
        assert claims.is_licensed is True
        assert claims.is_perpetual is True
        assert claims.tier == expected_tier
        assert claims.seats == expected_seats
        assert claims.holder == "Meridian Engineering"


def test_verify_suite_and_cloud_api_tokens(issuer: LicenseIssuer) -> None:
    for sku, prefix, expect_exp in [
        ("suite_solo_annual", "vd_suite_v1", False),
        ("suite_team_annual", "vd_suite_v1", False),
        ("api_starter_monthly", "vd_api_v1", True),
        ("api_pro_monthly", "vd_api_v1", True),
        ("api_ultra_monthly", "vd_api_v1", True),
    ]:
        issued = issuer.issue(sku, org="Meridian Engineering", email="dev@meridian.example")
        assert issued.token.startswith(f"{prefix}.")
        verified_prefix, payload = verify_token(
            issued.token, issuer.public_key_pem, expected_prefix=prefix
        )
        assert verified_prefix == prefix
        assert payload["sku"] == sku
        assert payload["org"] == "Meridian Engineering"
        if expect_exp:
            assert payload["expires_at"] is not None
        else:
            assert payload["expires_at"] is None

    # Confirm Cloud API Pro aligned to $49/mo and unified production pubkey constant matches
    assert get_sku("api_pro_monthly").price_usd == 49
    assert get_sku("api_starter_monthly").price_usd == 29
    assert PRODUCTION_PUBLIC_KEY_B64URL == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

    # Wrong key must fail verification
    _, other_pub = generate_keypair()
    sample = issuer.issue("suite_solo_annual", org="Test Co")
    with pytest.raises(LicenseIssuanceError):
        verify_token(sample.token, other_pub)


# ---------------------------------------------------------------------------
# 3. Live Webhook Server — Stripe Signature Verification & Idempotency
# ---------------------------------------------------------------------------


def test_health_endpoint(live_server: dict[str, Any]) -> None:
    # Unauthenticated GET /health returns minimal {"status": "ok"} without leaking counts or entity
    status_pub, data_pub = _http_request(f"{live_server['base_url']}/health")
    assert status_pub == 200
    assert data_pub == {"status": "ok"}
    assert "fulfillments_count" not in data_pub
    assert "legal_entity" not in data_pub

    # Wrong bearer token still returns minimal public response
    status_bad, data_bad = _http_request(
        f"{live_server['base_url']}/health",
        headers={"Authorization": "Bearer wrong_token"},
    )
    assert status_bad == 200
    assert data_bad == {"status": "ok"}

    # Authenticated GET /health with matching admin bearer token exposes full diagnostics
    status_adm, data_adm = _http_request(
        f"{live_server['base_url']}/health",
        headers={"Authorization": f"Bearer {live_server['config'].admin_token}"},
    )
    assert status_adm == 200
    assert data_adm["status"] == "ok"
    assert data_adm["ok"] is True
    assert data_adm["service"] == "vergedocs-billing"
    assert data_adm["catalog_skus"] == 19
    assert data_adm["public_key_b64url"] == live_server["issuer"].public_key_b64url
    assert data_adm["fulfillments_count"] == 0


def test_stripe_checkout_completed_and_idempotency_replay(
    live_server: dict[str, Any], product_verifiers: dict[str, ModuleType]
) -> None:
    event = {
        "id": "evt_test_checkout_scan_relay_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_live_1001",
                "payment_status": "paid",
                "amount_total": 14900,
                "currency": "usd",
                "metadata": {"sku": "scan_relay_office"},
                "customer_details": {
                    "email": "it-admin@contoso.example",
                    "name": "Contoso Office IT",
                },
            }
        },
    }
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, live_server["config"].stripe_webhook_secret)
    headers = {"Content-Type": "application/json", "Stripe-Signature": sig}

    # First delivery -> issues Ed25519 token and sends 1 email
    status1, resp1 = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=raw,
        headers=headers,
    )
    assert status1 == 200
    assert resp1["ok"] is True
    assert resp1["already_fulfilled"] is False
    assert resp1["sku"] == "scan_relay_office"
    assert resp1["email_sent"] is False
    assert resp1["delivery_status"] == "simulated"
    assert len(live_server["mailer"].sent_messages) == 1

    # Verify issued key with REAL Scan Relay license_gate.py
    relay_info = product_verifiers["scan_relay"].verify_license_key(
        resp1["license_token"],
        public_key=live_server["issuer"].public_key_b64url,
    )
    assert relay_info.valid is True
    assert relay_info.tier.code == "office"
    assert relay_info.tier.max_copiers == min(product_verifiers["scan_relay"].TIERS["office"].max_copiers, 15)

    # Exact replay of the same Stripe event -> idempotent, NO second email!
    status2, resp2 = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=raw,
        headers=headers,
    )
    assert status2 == 200
    assert resp2["ok"] is True
    assert resp2["already_fulfilled"] is True
    assert resp2["license_id"] == resp1["license_id"]
    assert resp2["license_token"] == resp1["license_token"]
    assert len(live_server["mailer"].sent_messages) == 1
    assert live_server["store"].count_fulfillments() == 1


def test_stripe_invoice_paid_airgap_fulfillment(
    live_server: dict[str, Any], product_verifiers: dict[str, ModuleType]
) -> None:
    event = {
        "id": "evt_test_invoice_airgap_001",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_live_airgap_9001",
                "amount_paid": 1200000,
                "currency": "usd",
                "customer_email": "procurement@kestrel-aero.example",
                "customer_name": "Kestrel Aerospace Corp",
                "lines": {
                    "data": [
                        {
                            "price": {
                                "lookup_key": "vd_airgap_standard_annual_usd",
                                "metadata": {"sku": "airgap_standard_annual"},
                            }
                        }
                    ]
                },
            }
        },
    }
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, live_server["config"].stripe_webhook_secret)
    status, resp = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": sig},
    )
    assert status == 200
    assert resp["ok"] is True
    assert resp["sku"] == "airgap_standard_annual"

    claims = product_verifiers["airgap"].verify_license(
        resp["license_token"], live_server["issuer"].public_key_pem
    )
    assert claims.org == "Kestrel Aerospace Corp"
    assert claims.max_cores == 8
    assert claims.airgap_only is True


def test_stripe_signature_rejections(live_server: dict[str, Any]) -> None:
    event = {
        "id": "evt_test_bad_sig",
        "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_bad", "metadata": {"sku": "pub_rescue_solo"}}},
    }
    raw = json.dumps(event).encode("utf-8")
    secret = live_server["config"].stripe_webhook_secret

    # 1. Missing Stripe-Signature header -> 400
    status, resp = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=raw,
        headers={"Content-Type": "application/json"},
    )
    assert status == 400
    assert resp["error"] == "stripe_signature_missing"

    # 2. Tampered body after signing -> 400
    valid_sig = build_stripe_signature_header(raw, secret)
    tampered_body = raw.replace(b"pub_rescue_solo", b"pub_rescue_agency")
    status, resp = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=tampered_body,
        headers={"Content-Type": "application/json", "Stripe-Signature": valid_sig},
    )
    assert status == 400
    assert resp["error"] == "stripe_signature_invalid"

    # 3. Expired timestamp (> 5 minutes old) -> 400
    stale_sig = build_stripe_signature_header(raw, secret, timestamp=int(time.time()) - 360)
    status, resp = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": stale_sig},
    )
    assert status == 400
    assert resp["error"] == "stripe_timestamp_out_of_tolerance"

    # 4. Wrong webhook signing secret -> 400
    wrong_sig = build_stripe_signature_header(raw, "whsec_completely_wrong")
    status, resp = _http_request(
        f"{live_server['base_url']}/webhooks/stripe",
        method="POST",
        body=raw,
        headers={"Content-Type": "application/json", "Stripe-Signature": wrong_sig},
    )
    assert status == 400
    assert resp["error"] == "stripe_signature_invalid"

    # Confirm zero fulfillments and zero emails sent
    assert live_server["store"].count_fulfillments() == 0
    assert len(live_server["mailer"].sent_messages) == 0


# ---------------------------------------------------------------------------
# 4. Live Webhook Server — Gumroad Ping Verification & Idempotency
# ---------------------------------------------------------------------------


def test_gumroad_ping_form_and_json_and_auth_rejection(
    live_server: dict[str, Any], product_verifiers: dict[str, ModuleType]
) -> None:
    base_url = live_server["base_url"]
    cfg = live_server["config"]

    # 1. Valid Gumroad application/x-www-form-urlencoded ping -> Publisher Rescue Team
    form_body = urllib.parse.urlencode(
        {
            "seller_id": cfg.gumroad_seller_id,
            "sale_id": "gr_sale_9901",
            "product_permalink": "vergedocs-pub-rescue-team",
            "email": "archives@cityhall.example",
            "full_name": "City Hall Communications",
            "price": "14900",
            "currency": "usd",
        }
    ).encode("utf-8")
    status, resp = _http_request(
        f"{base_url}/webhooks/gumroad?token={cfg.gumroad_webhook_secret}",
        method="POST",
        body=form_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 200
    assert resp["ok"] is True
    assert resp["already_fulfilled"] is False
    assert resp["sku"] == "pub_rescue_team"
    assert len(live_server["mailer"].sent_messages) == 1

    pub_claims = product_verifiers["publisher_rescue"].verify_license(
        resp["license_token"], live_server["issuer"].public_key_pem
    )
    assert pub_claims.tier == "team"
    assert pub_claims.seats == 5
    assert pub_claims.holder == "City Hall Communications"

    # Replay exact same Gumroad sale_id -> idempotent, zero duplicate email
    status_dup, resp_dup = _http_request(
        f"{base_url}/webhooks/gumroad?token={cfg.gumroad_webhook_secret}",
        method="POST",
        body=form_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status_dup == 200
    assert resp_dup["already_fulfilled"] is True
    assert resp_dup["license_token"] == resp["license_token"]
    assert len(live_server["mailer"].sent_messages) == 1

    # 2. Valid JSON Gumroad ping with X-Gumroad-Secret header -> 1099 Firm
    json_body = json.dumps(
        {
            "seller_id": cfg.gumroad_seller_id,
            "sale_id": "gr_sale_9902",
            "product_permalink": "https://vergedocs.gumroad.com/l/vergedocs-1099-firm",
            "email": "tax@granitecpa.example",
            "full_name": "Granite CPA Partners",
            "price": 14900,
            "currency": "usd",
        }
    ).encode("utf-8")
    status_j, resp_j = _http_request(
        f"{base_url}/webhooks/gumroad",
        method="POST",
        body=json_body,
        headers={
            "Content-Type": "application/json",
            "X-Gumroad-Secret": cfg.gumroad_webhook_secret,
        },
    )
    assert status_j == 200
    assert resp_j["sku"] == "fire_1099_firm"
    fire_status = product_verifiers["fire_1099"].verify_license(
        resp_j["license_token"], live_server["issuer"].public_key_b64url
    )
    assert fire_status.licensed is True
    assert fire_status.tier == "firm"
    assert fire_status.seats == 5
    assert fire_status.batch_enabled is True

    # 3. Invalid Gumroad secret -> HTTP 403
    status_bad_secret, resp_bad_secret = _http_request(
        f"{base_url}/webhooks/gumroad?token=wrong_secret",
        method="POST",
        body=form_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status_bad_secret == 403
    assert resp_bad_secret["error"] == "gumroad_auth_failed"

    # 4. Wrong seller_id -> HTTP 403
    bad_seller_body = urllib.parse.urlencode(
        {
            "seller_id": "wrong_seller",
            "sale_id": "gr_sale_9999",
            "product_permalink": "vergedocs-pub-rescue-solo",
            "email": "attacker@example.com",
        }
    ).encode("utf-8")
    status_bad_seller, _ = _http_request(
        f"{base_url}/webhooks/gumroad?token={cfg.gumroad_webhook_secret}",
        method="POST",
        body=bad_seller_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status_bad_seller == 403


# ---------------------------------------------------------------------------
# 5. Mailer Template & Injectable Transport Tests
# ---------------------------------------------------------------------------


def test_mailer_rendering_html_escaping_and_custom_transport(issuer: LicenseIssuer) -> None:
    spec = get_sku("pub_rescue_solo")
    issued = issuer.issue(spec, org='Acme <Script> & "Co"', email="buyer@acme.example")
    rendered = render_license_email(spec, issued, to_email="buyer@acme.example")

    assert rendered.from_header == "VergeDocs Billing <billing@vergedocs.com>"
    assert rendered.reply_to == "support@vergedocs.com"
    assert issued.token in rendered.text_body
    assert issued.token in rendered.html_body
    assert spec.download_url in rendered.text_body
    assert "vergedocs-pub-rescue inspect-license --license" in rendered.text_body
    # Confirm HTML escaping protects against XSS in buyer org names
    assert "<Script>" not in rendered.html_body
    assert "&lt;Script&gt;" in rendered.html_body

    captured: list[EmailPayload] = []

    def custom_transport(payload: EmailPayload) -> DeliveryResult:
        captured.append(payload)
        return DeliveryResult(ok=True, provider="custom-test", message_id="msg-123")

    mailer = LicenseMailer(transport=custom_transport)
    res = mailer.send_license(spec, issued, to_email="buyer@acme.example")
    assert res.ok is True
    assert res.message_id == "msg-123"
    assert len(captured) == 1


# ---------------------------------------------------------------------------
# 6. setup_stripe_catalog.py --dry-run & 1:1 Site Checkout Slot Coverage
# ---------------------------------------------------------------------------


def test_setup_stripe_catalog_dry_run_covers_all_site_checkout_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ensure ZERO network calls can happen during --dry-run
    def _forbid_network(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("Network access attempted during --dry-run!")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)

    result = plan_or_apply_stripe_catalog(dry_run=True, site_dir=SITE_DIR)
    assert result["dry_run"] is True
    assert result["sku_count"] == 19
    assert result["missing_site_slots"] == []

    # Verify 1:1 coverage of EVERY data-checkout-slot in site/**/*.html
    html_slots = discover_site_checkout_slots(SITE_DIR)
    assert len(html_slots) == 29
    for slot in html_slots:
        assert slot in result["checkout_urls"], f"HTML slot missing from checkout_urls: {slot}"

    # Verify 1:1 coverage of EVERY key in site/assets/app.js VERGEDOCS_CHECKOUT_URLS
    app_js_text = (SITE_DIR / "assets" / "app.js").read_text(encoding="utf-8")
    block_match = re.search(
        r"VERGEDOCS_CHECKOUT_URLS\s*=\s*window\.VERGEDOCS_CHECKOUT_URLS\s*\|\|\s*\{([^}]+)\}",
        app_js_text,
    )
    assert block_match is not None
    app_js_slots = re.findall(r'"([^"]+)"\s*:', block_match.group(1))
    assert len(app_js_slots) == 29
    for slot in app_js_slots:
        assert slot in result["checkout_urls"], f"app.js slot missing from checkout_urls: {slot}"

    # Lead-capture slots stay intentionally empty so the site opens the eval modal
    for lead_slot in LEAD_CAPTURE_SLOTS:
        assert result["checkout_urls"][lead_slot] == ""

    # Every commercial Stripe slot gets a preview URL in dry-run output
    for spec in SKUS:
        assert result["checkout_urls"][spec.stripe_slot].startswith("https://buy.stripe.com/")

    # Test CLI invocation with NO flags defaults to safe dry-run (zero network calls!)
    out_json = tmp_path / "checkout-urls.json"
    out_js = tmp_path / "checkout-urls.js"
    rc_default = setup_stripe_main(
        ["--out", str(out_json), "--js-out", str(out_js), "--site-dir", str(SITE_DIR)]
    )
    assert rc_default == 0
    parsed_json = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(parsed_json) >= 29
    js_text = out_js.read_text(encoding="utf-8")
    assert "window.VERGEDOCS_CHECKOUT_URLS =" in js_text


# ---------------------------------------------------------------------------
# 7. Sprint 1B Adversarial Regression Tests
# ---------------------------------------------------------------------------


def test_stripe_double_fire_suppression_and_zero_promo_amount(live_server: dict[str, Any]) -> None:
    base_url = live_server["base_url"]
    secret = live_server["config"].stripe_webhook_secret

    # 1. One-time checkout with 100%-off promo code (amount_total == 0) must persist 0 cents, NOT unit price!
    checkout_event = {
        "id": "evt_zero_promo_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_zero_promo_001",
                "payment_intent": "pi_shared_001",
                "payment_status": "no_payment_required",
                "amount_total": 0,
                "currency": "usd",
                "metadata": {"sku": "pub_rescue_solo"},
                "customer_details": {"email": "promo@buyer.example", "name": "Promo Buyer LLC"},
            }
        },
    }
    raw_cs = json.dumps(checkout_event).encode("utf-8")
    st_cs, resp_cs = _http_request(
        f"{base_url}/webhooks/stripe",
        method="POST",
        body=raw_cs,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": build_stripe_signature_header(raw_cs, secret),
        },
    )
    assert st_cs == 200
    assert resp_cs["already_fulfilled"] is False
    stored = live_server["store"].get_by_event("stripe", "evt_zero_promo_001")
    assert stored is not None
    assert stored.amount_cents == 0

    # 2. Companion invoice.paid with billing_reason="subscription_create" MUST be ignored
    inv_event = {
        "id": "evt_inv_ignore_subscription_create",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_subscription_create_001",
                "billing_reason": "subscription_create",
                "payment_intent": "pi_shared_001",
                "amount_paid": 0,
                "currency": "usd",
                "customer_email": "promo@buyer.example",
                "lines": {"data": [{"price": {"metadata": {"sku": "pub_rescue_solo"}}}]},
            }
        },
    }
    raw_inv = json.dumps(inv_event).encode("utf-8")
    st_inv, resp_inv = _http_request(
        f"{base_url}/webhooks/stripe",
        method="POST",
        body=raw_inv,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": build_stripe_signature_header(raw_inv, secret),
        },
    )
    assert st_inv == 200
    assert resp_inv["ignored"] is True

    # Still only 1 fulfillment and 1 email sent
    assert live_server["store"].count_fulfillments() == 1
    assert len(live_server["mailer"].sent_messages) == 1

    # 3. Recurring subscription_cycle renewal invoice.paid SHOULD still fulfill
    renewal_event = {
        "id": "evt_inv_renewal_001",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_renewal_001",
                "billing_reason": "subscription_cycle",
                "amount_paid": 4900,
                "currency": "usd",
                "customer_email": "api@customer.example",
                "subscription_details": {"metadata": {"sku": "api_pro_monthly"}},
            }
        },
    }
    raw_ren = json.dumps(renewal_event).encode("utf-8")
    st_ren, resp_ren = _http_request(
        f"{base_url}/webhooks/stripe",
        method="POST",
        body=raw_ren,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": build_stripe_signature_header(raw_ren, secret),
        },
    )
    assert st_ren == 200
    assert resp_ren["sku"] == "api_pro_monthly"
    assert resp_ren["already_fulfilled"] is False

    # 4. Non-dict event["data"] (e.g., list or string) returns 400 cleanly instead of AttributeError
    bad_data_event = {"id": "evt_bad_data_001", "type": "checkout.session.completed", "data": ["not-a-dict"]}
    raw_bad = json.dumps(bad_data_event).encode("utf-8")
    st_bad, resp_bad = _http_request(
        f"{base_url}/webhooks/stripe",
        method="POST",
        body=raw_bad,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": build_stripe_signature_header(raw_bad, secret),
        },
    )
    assert st_bad == 400
    assert resp_bad["error"] == "invalid_event"


def test_transient_email_failure_recovers_on_webhook_retry(tmp_path: Path, issuer: LicenseIssuer) -> None:
    store = FulfillmentStore(tmp_path / "retry_email.db")
    attempts = {"count": 0}
    delivered_tokens: list[str] = []

    def flaky_transport(payload: EmailPayload) -> DeliveryResult:
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise MailDeliveryError("Simulated transient SMTP timeout")
        delivered_tokens.append(payload.text_body)
        return DeliveryResult(ok=True, provider="flaky-mock", message_id="msg-recovered-001")

    mailer = LicenseMailer(transport=flaky_transport)
    cfg = BillingConfig(
        stripe_webhook_secret="whsec_retry_test",
        include_token_in_response=True,
    )
    svc = BillingService(issuer=issuer, store=store, mailer=mailer, config=cfg)

    event = {
        "id": "evt_email_retry_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_email_retry_001",
                "payment_status": "paid",
                "amount_total": 4900,
                "currency": "usd",
                "metadata": {"sku": "fire_1099_standard"},
                "customer_details": {"email": "cpa@retry.example", "name": "Retry Tax CPA"},
            }
        },
    }
    raw = json.dumps(event).encode("utf-8")
    sig = build_stripe_signature_header(raw, cfg.stripe_webhook_secret)

    try:
        # Attempt 1: mail fails -> 500, record persisted with email_sent == False
        st1, r1 = svc.handle_stripe_webhook(raw, sig)
        assert st1 == 500
        assert r1["error"] == "email_delivery_failed"
        rec1 = store.get_by_event("stripe", "evt_email_retry_001")
        assert rec1 is not None and rec1.email_sent is False

        # Attempt 2: Stripe retries, mail still fails -> 500 again (does NOT falsely return 200!)
        st2, r2 = svc.handle_stripe_webhook(raw, sig)
        assert st2 == 500
        assert r2["error"] == "email_delivery_failed"
        assert r2["license_id"] == rec1.license_id

        # Attempt 3: Mailer recovers -> 200, delivers SAME stored license token, marks email_sent=True
        st3, r3 = svc.handle_stripe_webhook(raw, sig)
        assert st3 == 200
        assert r3["ok"] is True
        assert r3["email_sent"] is True
        assert r3["email_retried"] is True
        assert r3["license_id"] == rec1.license_id
        assert r3["license_token"] == rec1.license_token
        assert len(delivered_tokens) == 1
        assert rec1.license_token in delivered_tokens[0]

        # Attempt 4: Subsequent replay -> 200, already_fulfilled=True, NO additional email sent
        st4, r4 = svc.handle_stripe_webhook(raw, sig)
        assert st4 == 200
        assert r4["already_fulfilled"] is True
        assert attempts["count"] == 3
    finally:
        store.close()


def test_gumroad_hmac_signature_log_redaction_permalink_and_nested_custom_fields(
    live_server: dict[str, Any], tmp_path: Path, issuer: LicenseIssuer
) -> None:
    base_url = live_server["base_url"]
    cfg = live_server["config"]

    # 1. X-Gumroad-Signature with t=...,v1=... + `permalink` field with query string + nested JSON custom_fields
    payload_obj = {
        "seller_id": cfg.gumroad_seller_id,
        "sale_id": "gr_hmac_001",
        "permalink": "https://vergedocs.gumroad.com/l/vergedocs-scan-relay-office?utm_source=pricing&ref=hero",
        "email": "it@office-buyer.example",
        "custom_fields": {"Organization": "Summit Regional Clinic"},
        "price": 14900,
        "currency": "usd",
    }
    raw_json = json.dumps(payload_obj).encode("utf-8")
    now_ts = int(time.time())
    sig_ts = build_gumroad_signature_header(raw_json, cfg.gumroad_webhook_secret, timestamp=now_ts)
    st1, r1 = _http_request(
        f"{base_url}/webhooks/gumroad",
        method="POST",
        body=raw_json,
        headers={
            "Content-Type": "application/json",
            "X-Gumroad-Signature": sig_ts,
        },
    )
    assert st1 == 200
    assert r1["sku"] == "scan_relay_office"
    stored = live_server["store"].get_by_sale("gumroad", "gr_hmac_001")
    assert stored is not None and stored.buyer_org == "Summit Regional Clinic"

    # 2. X-Gumroad-Signature with raw hex HMAC digest
    payload_obj2 = {**payload_obj, "sale_id": "gr_hmac_002"}
    raw_json2 = json.dumps(payload_obj2).encode("utf-8")
    sig_hex = build_gumroad_signature_header(raw_json2, cfg.gumroad_webhook_secret)
    st2, r2 = _http_request(
        f"{base_url}/webhooks/gumroad",
        method="POST",
        body=raw_json2,
        headers={
            "Content-Type": "application/json",
            "X-Gumroad-Signature": f"sha256={sig_hex}",
        },
    )
    assert st2 == 200
    assert r2["sku"] == "scan_relay_office"

    # 3. Expired timestamp or bad HMAC in X-Gumroad-Signature -> 403
    expired_sig = build_gumroad_signature_header(
        raw_json2, cfg.gumroad_webhook_secret, timestamp=now_ts - 600
    )
    st_exp, _ = _http_request(
        f"{base_url}/webhooks/gumroad",
        method="POST",
        body=raw_json2,
        headers={"Content-Type": "application/json", "X-Gumroad-Signature": expired_sig},
    )
    assert st_exp == 403

    # 4. Bare seller_id without GUMROAD_WEBHOOK_SECRET configured -> MUST reject (403)
    bare_store = FulfillmentStore(tmp_path / "bare_seller.db")
    bare_svc = BillingService(
        issuer=issuer,
        store=bare_store,
        mailer=LicenseMailer(MailerConfig(provider="dry_run")),
        config=BillingConfig(gumroad_seller_id="only_seller_id", gumroad_webhook_secret=""),
    )
    try:
        st_bare, _ = bare_svc.handle_gumroad_webhook(
            b"seller_id=only_seller_id&sale_id=gr_bare&product_permalink=vergedocs-pub-rescue-solo&email=a@b.example"
        )
        assert st_bare == 403
    finally:
        bare_store.close()

    # 5. Query-parameter log redaction never leaks ?token=...
    scrubbed = sanitize_log_text('"POST /webhooks/gumroad?token=super_secret_value_123 HTTP/1.1" 200 -')
    assert "super_secret_value_123" not in scrubbed
    assert "?[REDACTED]" in scrubbed


def test_sigterm_shutdown_handler_does_not_deadlock(tmp_path: Path, issuer: LicenseIssuer) -> None:
    store = FulfillmentStore(tmp_path / "sigterm.db")
    svc = BillingService(
        issuer=issuer,
        store=store,
        mailer=LicenseMailer(MailerConfig(provider="dry_run")),
        config=BillingConfig(),
    )
    httpd = BillingHTTPServer(("127.0.0.1", 0), svc)
    handler = make_shutdown_handler(httpd)
    serve_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    serve_thread.start()
    try:
        handler(15, None)
        serve_thread.join(timeout=3.0)
        assert not serve_thread.is_alive(), "Shutdown handler deadlocked serve_forever()"
    finally:
        httpd.server_close()
        store.close()


def test_stripe_payment_link_and_price_payload_hardening(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # One-time link must NOT enable invoice_creation; recurring link MUST include subscription_data.metadata
    one_time_spec = get_sku("pub_rescue_solo")
    one_time_link = build_payment_link_payload(one_time_spec, "price_123")
    assert "invoice_creation" not in one_time_link
    assert "subscription_data" not in one_time_link

    rec_spec = get_sku("api_pro_monthly")
    rec_link = build_payment_link_payload(rec_spec, "price_456")
    assert "invoice_creation" not in rec_link
    assert rec_link["subscription_data"]["metadata"]["sku"] == "api_pro_monthly"

    # Price payload sets transfer_lookup_key=True
    price_payload = build_price_payload(one_time_spec, "prod_123")
    assert price_payload["transfer_lookup_key"] is True

    # VERGEDOCS_SIGNING_KEY_PEM_FILE loads key cleanly
    priv_pem, _ = generate_keypair()
    pem_path = tmp_path / "test_key.pem"
    pem_path.write_bytes(priv_pem)
    monkeypatch.delenv("VERGEDOCS_SIGNING_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("VERGEDOCS_SIGNING_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.setenv("VERGEDOCS_SIGNING_KEY_PEM_FILE", str(pem_path))
    loaded = load_private_key_from_env()
    assert loaded is not None

    # SQLite UNIQUE(provider, sale_id) enforces DB-level uniqueness
    db = FulfillmentStore(tmp_path / "unique_sale.db")
    try:
        r1, c1 = db.save_or_get_existing(
            provider="stripe",
            event_id="evt_u1",
            sale_id="pi_same_001",
            sku="pub_rescue_solo",
            product_line="publisher_rescue",
            tier="solo",
            buyer_email="u@example.com",
            buyer_org="Org",
            amount_cents=4900,
            currency="usd",
            license_id="VD-1",
            license_token="tok-1",
        )
        r2, c2 = db.save_or_get_existing(
            provider="stripe",
            event_id="evt_u2",
            sale_id="pi_same_001",
            sku="pub_rescue_solo",
            product_line="publisher_rescue",
            tier="solo",
            buyer_email="u@example.com",
            buyer_org="Org",
            amount_cents=4900,
            currency="usd",
            license_id="VD-2",
            license_token="tok-2",
        )
        assert c1 is True and c2 is False
        assert r2.license_id == r1.license_id
    finally:
        db.close()


def test_mailveil_checkout_renewal_and_retry(live_server: dict[str, Any]) -> None:
    service = live_server["service"]
    spec = get_sku("mailveil_team_25")
    fields = build_payment_link_payload(spec, "price_team")["custom_fields"]
    assert {f["key"] for f in fields if not f["optional"]} == {"tenantdomains", "assignedseats"}

    def deliver(event_type, obj):
        event = {"id": "evt_" + obj["id"], "type": event_type, "data": {"object": obj}}
        raw = json.dumps(event).encode()
        sig = build_stripe_signature_header(raw, live_server["config"].stripe_webhook_secret)
        return service.handle_stripe_webhook(raw, sig)

    common = {
        "currency": "usd", "metadata": {"sku": spec.sku},
        "customer_email": "billing@payer.example", "subscription": "sub_team",
    }
    checkout = {**common, "payment_status": "paid", "amount_total": spec.unit_amount_cents}
    status, result = deliver("checkout.session.completed", {**checkout, "id": "cs_missing"})
    assert status == 422 and result["quarantined"]
    assert not live_server["mailer"].sent_messages

    status, result = deliver("checkout.session.completed", {
        **checkout, "id": "cs_team", "custom_fields": [
            {"key": "tenantdomains", "text": {"value": "Tenant.Example"}},
            {"key": "assignedseats", "text": {"value": "Ops@tenant.example, legal@tenant.example"}},
        ],
    })
    assert status == 200, result
    record = live_server["store"].get_by_event("stripe", "evt_cs_team")
    retry = service._issued_from_record(spec, record)
    for attr, claim in (("issued_at", "issuedAt"), ("expires_at", "expiresAt")):
        expected = datetime.fromtimestamp(retry.payload[claim] / 1000, timezone.utc)
        assert getattr(retry, attr) == expected.strftime("%Y-%m-%dT%H:%M:%SZ")
    mail = render_license_email(spec, retry, to_email=record.buyer_email)
    assert retry.expires_at in mail.text_body and "Perpetual" not in mail.html_body

    status, renewal = deliver("invoice.paid", {
        **common, "id": "in_team", "amount_paid": spec.unit_amount_cents,
        "billing_reason": "subscription_cycle",
    })
    assert status == 200, renewal
    for response in (result, renewal):
        _, payload = verify_token(response["license_token"], live_server["issuer"].public_key_pem)
        assert payload["tenantDomains"] == ["tenant.example"]
        assert payload["assignedSeats"] == ["ops@tenant.example", "legal@tenant.example"]
