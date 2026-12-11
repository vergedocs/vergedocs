"""Tests for VERGEDOCS_LEGAL_ENTITY 1-env-var Day-1 flip & Wave-1 Gumroad/Stripe kit.

Covers:
  1. Default VERGEDOCS_LEGAL_ENTITY ("VergeDocs") and 1-env-var override across
     catalog, MailerConfig, render_license_email, BillingService.health(),
     fulfillment responses, and setup_stripe_catalog.py (--dry-run / --apply).
  2. gumroad_day1_manifest.json schema, exact Wave-1 pricing tiers, 1:1
     catalog SKU & Gumroad permalink resolution, and live /webhooks/gumroad
     fulfillment for all Wave-1 tiers including VergeDocs Studio aliases.
  3. Strict Clean-Room OpSec validation on gumroad_day1_manifest.json and
     DAY1-WAVE1-CHECKOUT-RUNBOOK.md.

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
from pathlib import Path

import pytest

BILLING_DIR = Path(__file__).resolve().parent.parent
if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

from catalog import (  # noqa: E402
    BRAND_NAME,
    ENV_LEGAL_ENTITY,
    SKU_BY_ID,
    format_copyright_line,
    get_legal_entity,
    get_sku,
    resolve_sku_from_gumroad,
)
from license_issuer import LicenseIssuer, generate_keypair  # noqa: E402
from mailer import LicenseMailer, MailerConfig, render_license_email  # noqa: E402
from setup_stripe_catalog import main as setup_stripe_main  # noqa: E402
from store import FulfillmentStore  # noqa: E402
from webhook_server import BillingConfig, BillingService, build_service_from_env  # noqa: E402

MANIFEST_PATH = BILLING_DIR / "gumroad_day1_manifest.json"
RUNBOOK_PATH = BILLING_DIR / "DAY1-WAVE1-CHECKOUT-RUNBOOK.md"

# Patterns strictly prohibited in clean-room public files (built dynamically to stay clean)
_FORBIDDEN_RX = re.compile(
    r"(?:"
    + "|".join(
        [
            r"\bty" + r"ler\b",
            r"ever" + r"format",
            r"le" + r"duc",
            r"still" + r"point",
            r"taurus\s+sil" + r"ver",
            r"north" + r"\.pine\.ops",
            r"49" + r"\.12" + r"\.253" + r"\.235",
            r"[A-Za-z]:\\" + r"Users\\",
        ]
    )
    + r")",
    re.IGNORECASE,
)


def test_legal_entity_defaults_to_vergedocs_and_flips_via_single_env_var(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Default pre-LLC behavior when VERGEDOCS_LEGAL_ENTITY is unset
    monkeypatch.delenv(ENV_LEGAL_ENTITY, raising=False)
    assert get_legal_entity() == BRAND_NAME == "VergeDocs"
    assert format_copyright_line() == "© 2026 VergeDocs"

    priv_pem, _ = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    spec = get_sku("fire_1099_standard")
    issued = issuer.issue(spec, org="Meridian Tax LLC", email="cpa@meridian.example")

    default_email = render_license_email(spec, issued, to_email="cpa@meridian.example")
    assert "Seller:        VergeDocs" in default_email.text_body
    assert "© 2026 VergeDocs" in default_email.text_body
    assert "<td>VergeDocs</td>" in default_email.html_body or ">VergeDocs<" in default_email.html_body

    # 2. Single-env-var Day-1 flip to an arbitrary LLC name
    monkeypatch.setenv(ENV_LEGAL_ENTITY, "Example Holdings LLC")
    assert get_legal_entity() == "Example Holdings LLC"
    assert format_copyright_line() == "© 2026 Example Holdings LLC (VergeDocs)"

    mcfg = MailerConfig.from_env()
    assert mcfg.legal_entity == "Example Holdings LLC"

    flipped_email = render_license_email(
        spec, issued, to_email="cpa@meridian.example", legal_entity=mcfg.legal_entity
    )
    assert "Seller:        Example Holdings LLC" in flipped_email.text_body
    assert "© 2026 Example Holdings LLC (VergeDocs)" in flipped_email.text_body
    assert "Example Holdings LLC" in flipped_email.html_body

    # 3. Full BillingService built from env reflects VERGEDOCS_LEGAL_ENTITY in authenticated health + receipts
    key_file = tmp_path / "signing_key.pem"
    key_file.write_bytes(priv_pem)
    monkeypatch.setenv("VERGEDOCS_SIGNING_KEY_PEM_FILE", str(key_file))
    monkeypatch.setenv("VERGEDOCS_FULFILLMENTS_DB", str(tmp_path / "billing.db"))
    monkeypatch.setenv("VERGEDOCS_BILLING_ENV", "test")
    monkeypatch.setenv("VERGEDOCS_ALLOW_DRY_RUN", "1")
    monkeypatch.setenv("VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY", "1")
    monkeypatch.setenv("VERGEDOCS_MAIL_PROVIDER", "dry_run")
    monkeypatch.setenv("GUMROAD_SELLER_ID", "seller_flip_test")
    monkeypatch.setenv("GUMROAD_WEBHOOK_SECRET", "secret_flip_test")

    svc = build_service_from_env()
    try:
        pub_health = svc.health(authenticated=False)
        assert pub_health == {"status": "ok"}

        health = svc.health(authenticated=True)
        assert health["ok"] is True
        assert health["legal_entity"] == "Example Holdings LLC"

        form_body = urllib.parse.urlencode(
            {
                "seller_id": "seller_flip_test",
                "sale_id": "gr_flip_001",
                "product_permalink": "vergedocs-1099-standard",
                "email": "cpa@meridian.example",
                "full_name": "Meridian Tax LLC",
                "price": "4900",
                "currency": "usd",
            }
        ).encode("utf-8")
        status, resp = svc.handle_gumroad_webhook(
            form_body,
            content_type="application/x-www-form-urlencoded",
            headers={"X-Gumroad-Secret": "secret_flip_test"},
        )
        assert status == 200
        assert resp["ok"] is True
        assert resp["legal_entity"] == "Example Holdings LLC"
        assert len(svc.mailer.sent_messages) == 1
        assert "Example Holdings LLC" in svc.mailer.sent_messages[0].text_body
    finally:
        svc.store.close()


def test_setup_stripe_catalog_apply_flag_and_legal_entity_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setenv(ENV_LEGAL_ENTITY, "Example Holdings LLC")

    # --dry-run succeeds with 0 network calls and reports legal_entity
    rc_dry = setup_stripe_main(["--dry-run", "--json"])
    assert rc_dry == 0
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["dry_run"] is True
    assert dry_payload["legal_entity"] == "Example Holdings LLC"

    # --apply without STRIPE_SECRET_KEY fails cleanly with exit 2
    rc_no_key = setup_stripe_main(["--apply"])
    assert rc_no_key == 2
    assert "STRIPE_SECRET_KEY" in capsys.readouterr().err

    # --dry-run + --apply conflict returns exit 2
    rc_conflict = setup_stripe_main(["--dry-run", "--apply"])
    assert rc_conflict == 2


def test_gumroad_day1_manifest_schema_pricing_and_opsec(tmp_path: Path) -> None:
    assert MANIFEST_PATH.is_file(), f"Missing {MANIFEST_PATH}"
    assert RUNBOOK_PATH.is_file(), f"Missing {RUNBOOK_PATH}"

    raw_manifest = MANIFEST_PATH.read_text(encoding="utf-8")
    raw_runbook = RUNBOOK_PATH.read_text(encoding="utf-8")

    # Strict Clean-Room OpSec validation on both Day-1 files
    assert _FORBIDDEN_RX.search(raw_manifest) is None, "OpSec violation found in gumroad_day1_manifest.json"
    assert _FORBIDDEN_RX.search(raw_runbook) is None, "OpSec violation found in DAY1-WAVE1-CHECKOUT-RUNBOOK.md"

    manifest = json.loads(raw_manifest)
    assert manifest["brand"] == "VergeDocs"
    assert manifest["site_url"] == "https://vergedocs.com"
    assert manifest["support_email"] == "support@vergedocs.com"
    assert manifest["billing_email"] == "billing@vergedocs.com"
    assert manifest["legal_entity_env_var"] == "VERGEDOCS_LEGAL_ENTITY"
    assert manifest["default_legal_entity"] == "VergeDocs"
    assert manifest["webhook"]["endpoint_path"] == "/webhooks/gumroad"

    products = {p["product_id"]: p for p in manifest["products"]}
    assert set(products.keys()) == {
        "publisher_rescue",
        "fire_1099",
        "scan_relay",
        "vergedocs_studio",
    }

    # Exact Wave-1 tier prices (all 4 Scan Relay tiers including Office $149)
    assert [t["price_usd"] for t in products["publisher_rescue"]["tiers"]] == [49, 149, 299]
    assert [t["price_usd"] for t in products["fire_1099"]["tiers"]] == [49, 149]
    assert [t["price_usd"] for t in products["scan_relay"]["tiers"]] == [99, 149, 290, 625]
    assert [t["price_usd"] for t in products["vergedocs_studio"]["tiers"]] == [29, 79]
    office_tiers = [t for t in products["scan_relay"]["tiers"] if t["catalog_sku"] == "scan_relay_office"]
    assert len(office_tiers) == 1
    assert office_tiers[0]["gumroad_checkout_slot"] == "scan-relay-multi-gumroad"

    # Verify every single tier's SKU and Gumroad permalink resolves and fulfills end-to-end
    priv_pem, _ = generate_keypair()
    svc = BillingService(
        issuer=LicenseIssuer(priv_pem),
        store=FulfillmentStore(tmp_path / "wave1_manifest.db"),
        mailer=LicenseMailer(MailerConfig(provider="dry_run")),
        config=BillingConfig(
            gumroad_seller_id="seller_wave1",
            gumroad_webhook_secret="secret_wave1",
            include_token_in_response=True,
        ),
    )
    try:
        idx = 0
        for product in manifest["products"]:
            for tier in product["tiers"]:
                idx += 1
                assert tier["catalog_sku"] in SKU_BY_ID
                resolved = resolve_sku_from_gumroad(product_permalink=tier["gumroad_permalink"])
                assert resolved.sku == tier["catalog_sku"]

                payload = urllib.parse.urlencode(
                    {
                        "seller_id": "seller_wave1",
                        "sale_id": f"gr_wave1_{idx:03d}",
                        "product_permalink": tier["gumroad_permalink"],
                        "email": f"buyer{idx}@example.org",
                        "full_name": f"Wave1 Buyer {idx}",
                        "price": str(tier["price_usd"] * 100),
                        "currency": "usd",
                    }
                ).encode("utf-8")
                status, resp = svc.handle_gumroad_webhook(
                    payload,
                    content_type="application/x-www-form-urlencoded",
                    headers={"X-Gumroad-Secret": "secret_wave1"},
                )
                assert status == 200, f"Failed fulfillment for {tier['gumroad_permalink']}: {resp}"
                assert resp["ok"] is True
                assert resp["sku"] == tier["catalog_sku"]
                assert resp["license_token"].startswith(f"{product['token_prefix']}.")
        assert svc.store.count_fulfillments() == 11
    finally:
        svc.store.close()

    # Verify Runbook documents all key Wave-1 flip commands, unified public key & endpoints
    assert "VERGEDOCS_LEGAL_ENTITY" in raw_runbook
    assert "VERGEDOCS_SIGNING_KEY_PEM_FILE" in raw_runbook
    assert "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM" in raw_runbook
    assert "setup_stripe_catalog.py" in raw_runbook
    assert "--apply" in raw_runbook
    assert "/webhooks/gumroad" in raw_runbook
    assert "/webhooks/stripe" in raw_runbook
