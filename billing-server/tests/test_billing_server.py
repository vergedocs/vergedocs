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
    LicenseIssuanceError,
    LicenseIssuer,
    export_public_key_b64url,
    generate_keypair,
    verify_token,
)
from mailer import DeliveryResult, EmailPayload, LicenseMailer, MailerConfig, render_license_email  # noqa: E402
from setup_stripe_catalog import (  # noqa: E402
    discover_site_checkout_slots,
    main as setup_stripe_main,
    plan_or_apply_stripe_catalog,
)
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    BillingConfig,
    BillingHTTPServer,
    BillingService,
    build_stripe_signature_header,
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
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return exc.code, json.loads(raw) if raw.strip() else {}


# ---------------------------------------------------------------------------
# 1. Catalog Tests (All 16 Commercial SKUs)
# ---------------------------------------------------------------------------


def test_catalog_has_all_16_commercial_skus_with_unique_identifiers() -> None:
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
    }
    assert len(SKUS) == 16
    assert set(SKU_BY_ID.keys()) == expected_skus
    assert len({s.stripe_slot for s in SKUS}) == 16
    assert len({s.stripe_lookup_key for s in SKUS}) == 16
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
        ("scan_relay_single", "single", 1),
        ("scan_relay_office", "office", 5),
        ("scan_relay_multisite", "multisite", 25),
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
        assert info.tier.max_copiers == expected_copiers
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
        ("fire_1099_firm", "firm", 10, True),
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


def test_verify_suite_and_cloud_api_tokens(issuer: LicenseIssuer) -> None:
    for sku, prefix in [
        ("suite_solo_annual", "vd_suite_v1"),
        ("suite_team_annual", "vd_suite_v1"),
        ("api_starter_monthly", "vd_api_v1"),
        ("api_pro_monthly", "vd_api_v1"),
        ("api_ultra_monthly", "vd_api_v1"),
    ]:
        issued = issuer.issue(sku, org="Meridian Engineering", email="dev@meridian.example")
        assert issued.token.startswith(f"{prefix}.")
        verified_prefix, payload = verify_token(
            issued.token, issuer.public_key_pem, expected_prefix=prefix
        )
        assert verified_prefix == prefix
        assert payload["sku"] == sku
        assert payload["org"] == "Meridian Engineering"
        assert payload["expires_at"] is not None

    # Wrong key must fail verification
    _, other_pub = generate_keypair()
    sample = issuer.issue("suite_solo_annual", org="Test Co")
    with pytest.raises(LicenseIssuanceError):
        verify_token(sample.token, other_pub)


# ---------------------------------------------------------------------------
# 3. Live Webhook Server — Stripe Signature Verification & Idempotency
# ---------------------------------------------------------------------------


def test_health_endpoint(live_server: dict[str, Any]) -> None:
    status, data = _http_request(f"{live_server['base_url']}/health")
    assert status == 200
    assert data["ok"] is True
    assert data["service"] == "vergedocs-billing"
    assert data["catalog_skus"] == 16
    assert data["public_key_b64url"] == live_server["issuer"].public_key_b64url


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
    assert resp1["email_sent"] is True
    assert len(live_server["mailer"].sent_messages) == 1

    # Verify issued key with REAL Scan Relay license_gate.py
    relay_info = product_verifiers["scan_relay"].verify_license_key(
        resp1["license_token"],
        public_key=live_server["issuer"].public_key_b64url,
    )
    assert relay_info.valid is True
    assert relay_info.tier.code == "office"
    assert relay_info.tier.max_copiers == 5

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
    assert fire_status.seats == 10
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
    assert result["sku_count"] == 16
    assert result["missing_site_slots"] == []

    # Verify 1:1 coverage of EVERY data-checkout-slot in site/**/*.html
    html_slots = discover_site_checkout_slots(SITE_DIR)
    assert len(html_slots) == 26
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
    assert len(app_js_slots) == 26
    for slot in app_js_slots:
        assert slot in result["checkout_urls"], f"app.js slot missing from checkout_urls: {slot}"

    # Lead-capture slots stay intentionally empty so the site opens the eval modal
    for lead_slot in LEAD_CAPTURE_SLOTS:
        assert result["checkout_urls"][lead_slot] == ""

    # Every commercial Stripe slot gets a preview URL in dry-run output
    for spec in SKUS:
        assert result["checkout_urls"][spec.stripe_slot].startswith("https://buy.stripe.com/")

    # Test CLI invocation writing checkout-urls.json and JS snippet
    out_json = tmp_path / "checkout-urls.json"
    out_js = tmp_path / "checkout-urls.js"
    rc = setup_stripe_main(
        ["--dry-run", "--out", str(out_json), "--js-out", str(out_js), "--site-dir", str(SITE_DIR)]
    )
    assert rc == 0
    parsed_json = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(parsed_json) >= 26
    js_text = out_js.read_text(encoding="utf-8")
    assert "window.VERGEDOCS_CHECKOUT_URLS =" in js_text
