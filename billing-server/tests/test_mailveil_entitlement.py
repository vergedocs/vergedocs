"""Unit tests for MailVeil commercial SKUs and MV1 Ed25519 entitlement token issuance.

Verifies exact catalog specs ($49 / $149 / $499) and byte-level wire compatibility
with MailVeil's offline TypeScript verifier (`m3-pii-guard/src/lib/entitlement.ts`):
  - Wire format: ``MV1.<b64url-payload>.<b64url-ed25519-sig>``
  - Signing input: UTF-8/ASCII bytes of ``MV1.<b64url-payload>``
  - Claims schema: ``v: 1``, ``iss: "mailveil.app"``, ``keyId`` / ``kid: "mv-2026-01"``,
    ``sub``, ``entitlementId``, ``tier``, ``tenantDomains``, ``allowedInternalDomains``,
    ``seatLimit``, ``issuedAt`` (ms), ``expiresAt`` (ms), optional seat rosters & ``refreshAfter``.

Copyright (c) 2026 MailVeil — https://mailveil.app
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

BILLING_DIR = Path(__file__).resolve().parent.parent
if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

from catalog import SKU_BY_ID, get_sku  # noqa: E402
from license_issuer import (  # noqa: E402
    MAILVEIL_DEFAULT_KEY_ID,
    MAILVEIL_ISSUER,
    MAILVEIL_TOKEN_PREFIX,
    LicenseIssuanceError,
    LicenseIssuer,
    generate_keypair,
    hash_mailveil_seat_mailbox,
    issue_mailveil_token,
    verify_token,
)


def _b64url_decode_unpadded(seg: str) -> bytes:
    assert "=" not in seg, "Base64URL segments must be unpadded"
    pad = "=" * ((4 - len(seg) % 4) % 4)
    return base64.urlsafe_b64decode((seg + pad).encode("ascii"))


def test_mailveil_catalog_skus_pricing_and_entitlement_specs() -> None:
    expected = [
        ("mailveil_team_25", 49, "month", "team_25", 25, "mailveil-team-25-stripe"),
        ("mailveil_business_150", 149, "month", "business_150", 150, "mailveil-business-150-stripe"),
        ("mailveil_enterprise", 499, "month", "enterprise_unlimited", None, "mailveil-enterprise-stripe"),
    ]
    for sku_id, price_usd, interval, tier, max_seats, stripe_slot in expected:
        assert sku_id in SKU_BY_ID
        spec = get_sku(sku_id)
        assert spec.product_line == "mailveil"
        assert spec.price_usd == price_usd
        assert spec.unit_amount_cents == price_usd * 100
        assert spec.billing_interval == interval
        assert spec.tier == tier
        assert spec.max_seats == max_seats
        assert spec.token_prefix == "MV1"
        assert spec.stripe_slot == stripe_slot
        assert get_sku(stripe_slot) == spec
        assert get_sku(spec.stripe_lookup_key) == spec


def test_issue_mailveil_token_wire_format_ed25519_sig_and_entitlement_ts_schema() -> None:
    priv_pem, pub_pem = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
    exp = now + timedelta(days=35)
    refresh = now + timedelta(days=28)

    issued = issue_mailveil_token(
        priv_pem,
        "mailveil_business_150",
        sub="tenant-northstar-cpa",
        tenant_domains=["NorthstarCPA.com", "@northstarcpa.com."],
        allowed_internal_domains=["northstar-tax.com", "northstar-eu.co.uk"],
        assigned_seats=["CFO@NorthstarCPA.com", "legal@northstarcpa.com"],
        email="cfo@northstarcpa.com",
        entitlement_id="MV-20261212-FIRM150",
        issued_at=now,
        expires_at=exp,
        refresh_after=refresh,
    )

    assert issued.sku == "mailveil_business_150"
    assert issued.product_line == "mailveil"
    assert issued.token_prefix == MAILVEIL_TOKEN_PREFIX == "MV1"
    assert issued.tier == "business_150"
    assert issued.license_id == "MV-20261212-FIRM150"

    # 1. Exact 3-segment wire format: MV1.<b64url-payload>.<b64url-ed25519-sig>
    parts = issued.token.split(".")
    assert len(parts) == 3
    prefix, payload_b64, sig_b64 = parts
    assert prefix == "MV1"

    # 2. Raw Ed25519 signature verification over exact signing input `MV1.<payload_b64>`
    sig_bytes = _b64url_decode_unpadded(sig_b64)
    assert len(sig_bytes) == 64
    raw_pub_bytes = _b64url_decode_unpadded(issued.public_key_b64url)
    assert len(raw_pub_bytes) == 32
    raw_pub_key = Ed25519PublicKey.from_public_bytes(raw_pub_bytes)
    raw_pub_key.verify(sig_bytes, f"MV1.{payload_b64}".encode("ascii"))

    # 3. Unified verify_token also verifies MV1 cleanly
    verified_prefix, verified_claims = verify_token(
        issued.token, pub_pem, expected_prefix="MV1"
    )
    assert verified_prefix == "MV1"

    # 4. Exact JSON payload schema matching m3-pii-guard/src/lib/entitlement.ts
    decoded_claims = json.loads(_b64url_decode_unpadded(payload_b64).decode("utf-8"))
    assert decoded_claims == verified_claims
    assert decoded_claims["v"] == 1
    assert decoded_claims["iss"] == MAILVEIL_ISSUER == "mailveil.app"
    assert decoded_claims["keyId"] == MAILVEIL_DEFAULT_KEY_ID == "mv-2026-01"
    assert decoded_claims["kid"] == MAILVEIL_DEFAULT_KEY_ID == "mv-2026-01"
    assert decoded_claims["sub"] == "tenant-northstar-cpa"
    assert decoded_claims["entitlementId"] == "MV-20261212-FIRM150"
    assert decoded_claims["tier"] == "business_150"
    assert decoded_claims["tenantDomains"] == ["northstarcpa.com"]
    assert decoded_claims["allowedInternalDomains"] == ["northstar-tax.com", "northstar-eu.co.uk"]
    assert decoded_claims["seatLimit"] == 150
    assert decoded_claims["assignedSeats"] == ["cfo@northstarcpa.com", "legal@northstarcpa.com"]
    assert decoded_claims["issuedAt"] == int(now.timestamp() * 1000)
    assert decoded_claims["expiresAt"] == int(exp.timestamp() * 1000)
    assert decoded_claims["refreshAfter"] == int(refresh.timestamp() * 1000)

    # 5. Tampered payload and wrong public key must fail verification
    tampered_claims = dict(decoded_claims)
    tampered_claims["tier"] = "enterprise_unlimited"
    tampered_b64 = base64.urlsafe_b64encode(
        json.dumps(tampered_claims, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    with pytest.raises(InvalidSignature):
        raw_pub_key.verify(sig_bytes, f"MV1.{tampered_b64}".encode("ascii"))
    with pytest.raises(LicenseIssuanceError):
        verify_token(f"MV1.{tampered_b64}.{sig_b64}", pub_pem, expected_prefix="MV1")

    _, other_pub_pem = generate_keypair()
    with pytest.raises(LicenseIssuanceError):
        verify_token(issued.token, other_pub_pem, expected_prefix="MV1")

    # 6. LicenseIssuer.issue_mailveil_token convenience method produces verifiable tokens too
    via_method = issuer.issue_mailveil_token(
        "mailveil_enterprise",
        sub="tenant-global-dlp",
        tenant_domains=["globalcorp.example"],
        days_valid=365,
    )
    assert via_method.payload["tier"] == "enterprise_unlimited"
    assert via_method.payload["seatLimit"] is None
    assert verify_token(via_method.token, issuer.public_key_b64url, expected_prefix="MV1")[0] == "MV1"


def test_mailveil_team_25_hashed_seat_roster_and_validation_guards() -> None:
    priv_pem, pub_pem = generate_keypair()
    issuer = LicenseIssuer(priv_pem)

    ent_id = "MV-20261212-TEAM25"
    scoped_hash = hash_mailveil_seat_mailbox("Finance@Firm.Example", ent_id)
    direct_hash = hash_mailveil_seat_mailbox("Legal@Firm.Example")
    assert scoped_hash == hashlib.sha256(f"{ent_id}:finance@firm.example".encode("utf-8")).hexdigest()
    assert direct_hash == hashlib.sha256(b"legal@firm.example").hexdigest()

    issued = issue_mailveil_token(
        issuer,
        "mailveil_team_25",
        sub="tenant-team-firm",
        tenant_domains=["firm.example"],
        entitlement_id=ent_id,
        assigned_seat_hashes=[scoped_hash, direct_hash],
        days_valid=30,
    )
    _, payload = verify_token(issued.token, pub_pem, expected_prefix="MV1")
    assert payload["tier"] == "team_25"
    assert payload["seatLimit"] == 25
    assert payload["assignedSeatHashes"] == [scoped_hash, direct_hash]
    assert "assignedSeats" not in payload

    # Guard: non-mailveil SKU rejected
    with pytest.raises(ValueError, match="expected 'mailveil'"):
        issue_mailveil_token(
            issuer,
            "fire_1099_standard",
            sub="tenant-x",
            tenant_domains=["firm.example"],
        )

    # Guard: seatLimit exceeding tier cap rejected
    with pytest.raises(ValueError, match="exceeds max 25"):
        issue_mailveil_token(
            issuer,
            "mailveil_team_25",
            sub="tenant-x",
            tenant_domains=["firm.example"],
            seat_limit=26,
        )

    # Guard: assigned seat roster exceeding seatLimit rejected
    with pytest.raises(ValueError, match="exceeds seat_limit"):
        issue_mailveil_token(
            issuer,
            "mailveil_team_25",
            sub="tenant-x",
            tenant_domains=["firm.example"],
            seat_limit=2,
            assigned_seats=["a@firm.example", "b@firm.example", "c@firm.example"],
        )

    # Guard: invalid tenant domain rejected
    with pytest.raises(ValueError, match="Invalid MailVeil domain"):
        issue_mailveil_token(
            issuer,
            "mailveil_team_25",
            sub="tenant-x",
            tenant_domains=["localhost"],
        )


def test_generic_issuer_issue_supports_mailveil_skus() -> None:
    priv_pem, pub_pem = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    issued = issuer.issue(
        "mailveil_team_25",
        org="Acme Accounting",
        email="partner@acme.example",
    )
    assert issued.token.startswith("MV1.")
    prefix, payload = verify_token(issued.token, pub_pem, expected_prefix="MV1")
    assert prefix == "MV1"
    assert payload["v"] == 1
    assert payload["iss"] == "mailveil.app"
    assert payload["keyId"] == "mv-2026-01"
    assert payload["kid"] == "mv-2026-01"
    assert payload["tier"] == "team_25"
    assert payload["tenantDomains"] == ["acme.example"]
    assert payload["assignedSeats"] == ["partner@acme.example"]
    assert payload["seatLimit"] == 25

@pytest.mark.parametrize("sku", ["mailveil_team_25", "mailveil_business_150"])
def test_capped_mailveil_requires_nonempty_roster(sku: str) -> None:
    issuer = LicenseIssuer(generate_keypair()[0])
    with pytest.raises(ValueError, match="non-empty seat roster"):
        issuer.issue_mailveil_token(sku, sub="Tenant", tenant_domains=["firm.example"])
    with pytest.raises(ValueError, match="non-empty seat roster"):
        issuer.issue(sku, org="Tenant", email="billing@firm.example", extra_claims={"assignedSeats": []})


@pytest.mark.parametrize("sku", ["mailveil_team_25", "mailveil_business_150"])
@pytest.mark.parametrize("field", ["assignedSeats", "allowedMailboxes"])
def test_mailveil_rejects_outside_tenant_mailboxes(sku: str, field: str) -> None:
    issuer = LicenseIssuer(generate_keypair()[0])
    roster = ["ops@firm.example", "legal@other.example"]
    with pytest.raises(ValueError, match="purchased tenant domain"):
        issuer.issue(
            sku, org="Tenant", email="billing@other.example",
            extra_claims={"tenantDomains": ["firm.example"], field: roster},
        )
    with pytest.raises(ValueError, match="purchased tenant domain"):
        issuer.issue_mailveil_token(
            sku, sub="Tenant", tenant_domains=["firm.example"],
            allowed_internal_domains=["other.example"],
            assigned_seats=roster if field == "assignedSeats" else None,
            allowed_mailboxes=roster if field == "allowedMailboxes" else None,
        )


def test_mailveil_accepts_normalized_tenant_mailboxes() -> None:
    priv_pem, pub_pem = generate_keypair()
    issuer = LicenseIssuer(priv_pem)
    domains = ["@Firm.Example.", "second.example"]
    assigned = ["Ops@FIRM.EXAMPLE"]
    allowed = ["Legal@Second.Example"]
    for issued in (
        issuer.issue(
            "mailveil_team_25", org="Tenant", email="billing@other.example",
            extra_claims={"tenantDomains": domains, "assignedSeats": assigned, "allowedMailboxes": allowed},
        ),
        issuer.issue_mailveil_token(
            "mailveil_business_150", sub="Tenant", tenant_domains=domains,
            assigned_seats=assigned, allowed_mailboxes=allowed,
        ),
    ):
        _, payload = verify_token(issued.token, pub_pem, expected_prefix="MV1")
        assert payload["assignedSeats"] == ["ops@firm.example"]
        assert payload["allowedMailboxes"] == ["legal@second.example"]
