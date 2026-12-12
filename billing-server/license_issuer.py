"""VergeDocs Unified Offline Ed25519 License Key Issuer & Verifier.

Generates cryptographically signed Ed25519 license tokens across every VergeDocs
product line. Every token is 100% byte-for-byte compatible with the offline
verifiers embedded inside:
  - airgap-engine/license_manager.py          (vd_airgap_v1)
  - tools/scan-relay/license_gate.py          (vd_relay_v1)
  - tools/publisher-rescue/license_gate.py    (vd_pub_v1)
  - tools/1099-converter/license_gate.py      (vd_1099_v1)
  - VergeDocs Suite                           (vd_suite_v1)
  - VergeDocs Cloud API + MCP                 (vd_api_v1)
  - MailVeil for Microsoft 365                (MV1)

Token wire format:
    <token_prefix>.<base64url_canonical_json_payload>.<base64url_ed25519_sig>

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
Copyright (c) 2026 MailVeil — https://mailveil.app
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from catalog import SkuSpec, get_sku

# Unified production Ed25519 public verification key (raw 32 bytes, base64url).
# Matching private key is stored offline and loaded strictly via VERGEDOCS_SIGNING_KEY_PEM_FILE.
PRODUCTION_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
ACCEPTED_PRODUCTION_PUBLIC_KEYS: frozenset[str] = frozenset({PRODUCTION_PUBLIC_KEY_B64URL})

# Enterprise Airgap "unlimited cores" is encoded as a high positive integer because
# airgap-engine/license_manager.py enforces `max_cores > 0` strictly.
AIRGAP_UNLIMITED_CORES_SENTINEL = 100_000

LICENSE_ID_PREFIX_BY_LINE: dict[str, str] = {
    "scan_relay": "VD-RELAY",
    "publisher_rescue": "VD-PUB",
    "fire_1099": "VD-1099",
    "suite": "VD-SUITE",
    "cloud_api": "VD-API",
    "airgap": "VD-AIRGAP",
    "mailveil": "MV",
}

SUPPORTED_TOKEN_PREFIXES = frozenset(
    {
        "vd_airgap_v1",
        "vd_relay_v1",
        "vd_pub_v1",
        "vd_1099_v1",
        "vd_suite_v1",
        "vd_api_v1",
        "MV1",
    }
)

# MailVeil MV1 offline entitlement issuer constants (matching m3-pii-guard/src/lib/entitlement.ts)
MAILVEIL_TOKEN_PREFIX = "MV1"
MAILVEIL_ISSUER = "mailveil.app"
MAILVEIL_DEFAULT_KEY_ID = "mv-2026-01"
MAILVEIL_TIER_MAX_SEATS: dict[str, int | None] = {
    "free": 1,
    "team_25": 25,
    "business_150": 150,
    "enterprise_unlimited": None,
}
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_UNSET: Any = object()


class LicenseIssuanceError(Exception):
    """Raised when license signing, key loading, or verification fails."""


@dataclass(frozen=True)
class IssuedLicense:
    """Result returned when issuing a signed offline Ed25519 license."""

    token: str
    license_id: str
    sku: str
    product_line: str
    token_prefix: str
    tier: str
    holder: str
    email: str
    issued_at: str
    expires_at: str | None
    payload: dict[str, Any]
    public_key_b64url: str


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    if not text or not isinstance(text, str):
        raise LicenseIssuanceError("Empty or invalid base64url segment.")
    padding = "=" * ((4 - len(text) % 4) % 4)
    try:
        return base64.urlsafe_b64decode((text + padding).encode("ascii"))
    except Exception as exc:
        raise LicenseIssuanceError(f"Invalid base64url encoding: {exc}") from exc


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _format_date(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def generate_keypair() -> tuple[bytes, bytes]:
    """Generate a fresh Ed25519 keypair as (private_pem_bytes, public_pem_bytes)."""
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def load_private_key(key_input: bytes | str) -> Ed25519PrivateKey:
    """Load an Ed25519 private key from PKCS#8 PEM or raw 32-byte base64url seed."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if raw.startswith(b"-----BEGIN"):
        try:
            key = serialization.load_pem_private_key(raw, password=None)
        except Exception as exc:
            raise LicenseIssuanceError(f"Invalid PEM private key: {exc}") from exc
        if not isinstance(key, Ed25519PrivateKey):
            raise LicenseIssuanceError("Private key must be an Ed25519 key.")
        return key
    # Handle raw 32-byte bytes directly or base64url string
    if isinstance(key_input, bytes) and len(key_input) == 32:
        return Ed25519PrivateKey.from_private_bytes(key_input)
    seed = _b64url_decode(raw.decode("ascii"))
    if len(seed) != 32:
        raise LicenseIssuanceError("Raw Ed25519 private key seed must be exactly 32 bytes.")
    return Ed25519PrivateKey.from_private_bytes(seed)


def load_public_key(key_input: bytes | str) -> Ed25519PublicKey:
    """Load an Ed25519 public key from PEM or raw 32-byte bytes / base64url."""
    if isinstance(key_input, bytes) and len(key_input) == 32:
        return Ed25519PublicKey.from_public_bytes(key_input)
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if raw.startswith(b"-----BEGIN"):
        try:
            key = serialization.load_pem_public_key(raw)
        except Exception as exc:
            raise LicenseIssuanceError(f"Invalid PEM public key: {exc}") from exc
        if not isinstance(key, Ed25519PublicKey):
            raise LicenseIssuanceError("Public key must be an Ed25519 key.")
        return key
    key_bytes = _b64url_decode(raw.decode("ascii"))
    if len(key_bytes) != 32:
        raise LicenseIssuanceError("Raw Ed25519 public key must be exactly 32 bytes.")
    return Ed25519PublicKey.from_public_bytes(key_bytes)


def export_public_key_b64url(key: Ed25519PrivateKey | Ed25519PublicKey | bytes | str) -> str:
    """Export an Ed25519 public key in compact raw 32-byte base64url format."""
    if isinstance(key, Ed25519PrivateKey):
        pub = key.public_key()
    elif isinstance(key, Ed25519PublicKey):
        pub = key
    else:
        pub = load_public_key(key)
    raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return _b64url_encode(raw)


def export_public_key_pem(key: Ed25519PrivateKey | Ed25519PublicKey) -> bytes:
    """Export an Ed25519 public key in SubjectPublicKeyInfo PEM format."""
    pub = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    return pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def load_private_key_from_env(
    *,
    env_key: str = "VERGEDOCS_SIGNING_PRIVATE_KEY",
    env_file: str = "VERGEDOCS_SIGNING_KEY_PEM_FILE",
    legacy_env_file: str = "VERGEDOCS_SIGNING_PRIVATE_KEY_FILE",
) -> Ed25519PrivateKey:
    """Load the VergeDocs Ed25519 signing private key from environment variables."""
    inline = os.environ.get(env_key, "").strip()
    if inline:
        # Support literal \n in single-line env vars for PEM keys
        normalized = inline.replace("\\n", "\n")
        return load_private_key(normalized)
    file_path = (
        os.environ.get(env_file, "").strip()
        or os.environ.get(legacy_env_file, "").strip()
    )
    if file_path:
        path = Path(file_path)
        if not path.is_file():
            raise LicenseIssuanceError(f"Signing private key file not found: {path}")
        return load_private_key(path.read_bytes())
    raise LicenseIssuanceError(
        f"No Ed25519 signing key configured. Set {env_file} (or {env_key})."
    )


def _generate_license_id(product_line: str, now: datetime) -> str:
    prefix = LICENSE_ID_PREFIX_BY_LINE.get(product_line, "VD-LIC")
    stamp = now.strftime("%Y%m%d")
    suffix = secrets.token_hex(4).upper()
    return f"{prefix}-{stamp}-{suffix}"


def _normalize_mailveil_domain(domain: str) -> str:
    """Normalize a MailVeil tenant/internal domain identically to entitlement.ts."""
    return str(domain or "").strip().lower().lstrip("@").rstrip(".")


def _normalize_mailveil_email(email: str | None) -> str | None:
    """Normalize a MailVeil mailbox email identically to entitlement.ts."""
    raw = str(email or "").strip().lower()
    if not raw or any(ch.isspace() for ch in raw):
        return None
    at = raw.rfind("@")
    if at <= 0 or at >= len(raw) - 1:
        return None
    local = raw[:at]
    dom = _normalize_mailveil_domain(raw[at + 1 :])
    if not local or not dom or "." not in dom:
        return None
    return f"{local}@{dom}"


def hash_mailveil_seat_mailbox(email: str, entitlement_id: str | None = None) -> str:
    """Compute SHA-256 hex digest for privacy-preserving MailVeil seat rosters.

    Matches ``hashSeatMailbox(email, entitlementId)`` in ``m3-pii-guard/src/lib/entitlement.ts``.
    """
    norm = _normalize_mailveil_email(email) or str(email or "").strip().lower()
    payload = f"{entitlement_id.strip()}:{norm}" if entitlement_id else norm
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _dedupe_normalized_domains(domains: Sequence[str] | None) -> list[str]:
    if not domains:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in domains:
        norm = _normalize_mailveil_domain(raw)
        if not norm or "." not in norm:
            raise ValueError(f"Invalid MailVeil domain: {raw!r}")
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _dedupe_normalized_emails(emails: Sequence[str] | None, *, field_name: str) -> list[str]:
    if not emails:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in emails:
        norm = _normalize_mailveil_email(raw)
        if not norm:
            raise ValueError(f"Invalid email in {field_name}: {raw!r}")
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _dedupe_seat_hashes(hashes: Sequence[str] | None) -> list[str]:
    if not hashes:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in hashes:
        norm = str(raw or "").strip().lower()
        if not _SHA256_HEX_RE.match(norm):
            raise ValueError(f"Invalid SHA-256 seat hash: {raw!r}")
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


_MAILVEIL_ROSTER_KEYS = ("assignedSeats", "allowedMailboxes", "assignedSeatHashes")


def _mailveil_roster(
    tenant_domains: Sequence[str],
    resolved_seat_limit: int | None,
    assigned_seats: Sequence[str] | None,
    allowed_mailboxes: Sequence[str] | None,
    assigned_seat_hashes: Sequence[str] | None,
) -> dict[str, list[str]]:
    norm_assigned_seats = _dedupe_normalized_emails(assigned_seats, field_name="assigned_seats")
    norm_allowed_mailboxes = _dedupe_normalized_emails(allowed_mailboxes, field_name="allowed_mailboxes")
    norm_seat_hashes = _dedupe_seat_hashes(assigned_seat_hashes)

    mailboxes = set(norm_assigned_seats) | set(norm_allowed_mailboxes)
    for mailbox in mailboxes:
        domain = mailbox.rsplit("@", 1)[1]
        if domain not in tenant_domains:
            raise ValueError(f"Mailbox domain {domain!r} does not match any purchased tenant domain.")

    total_assigned = len(mailboxes) + len(norm_seat_hashes)
    if resolved_seat_limit is not None and not total_assigned:
        raise ValueError("A capped MailVeil entitlement requires a non-empty seat roster.")
    if resolved_seat_limit is not None and total_assigned > resolved_seat_limit:
        raise ValueError(
            f"Assigned seat roster ({total_assigned}) exceeds seat_limit ({resolved_seat_limit})."
        )

    payload: dict[str, list[str]] = {}
    if norm_assigned_seats:
        payload["assignedSeats"] = norm_assigned_seats
    if norm_allowed_mailboxes:
        payload["allowedMailboxes"] = norm_allowed_mailboxes
    if norm_seat_hashes:
        payload["assignedSeatHashes"] = norm_seat_hashes
    return payload


def build_claims_for_sku(
    spec: SkuSpec,
    *,
    org: str,
    email: str = "",
    license_id: str | None = None,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    days_valid: int | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str, str, str | None]:
    """Build exact product-verifier-compatible JSON claims for a VergeDocs SKU.

    Returns ``(payload, license_id, issued_at_str, expires_at_str)``.
    """
    holder = (org or "").strip() or (email or "").strip()
    if not holder:
        raise ValueError("Either org or email must be provided to issue a license.")

    now = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    resolved_license_id = (license_id or "").strip() or _generate_license_id(
        spec.product_line, now
    )

    if expires_at is not None and days_valid is not None:
        raise ValueError("Specify either expires_at or days_valid, not both.")

    exp_dt: datetime | None = None
    if expires_at is not None:
        exp_dt = expires_at.astimezone(timezone.utc)
    elif days_valid is not None:
        if days_valid <= 0:
            raise ValueError("days_valid must be a positive integer.")
        exp_dt = now + timedelta(days=days_valid)
    elif spec.default_days_valid is not None:
        exp_dt = now + timedelta(days=spec.default_days_valid)

    if exp_dt is not None and exp_dt <= now:
        raise ValueError("expires_at must be strictly after issued_at.")

    issued_str = _format_utc(now)
    # Scan Relay's license_gate.py parses expires_at via date.fromisoformat("YYYY-MM-DD")
    if spec.product_line == "scan_relay":
        expires_str: str | None = _format_date(exp_dt) if exp_dt is not None else None
    else:
        expires_str = _format_utc(exp_dt) if exp_dt is not None else None

    clean_email = (email or "").strip()

    if spec.product_line == "airgap":
        if exp_dt is None:
            exp_dt = now + timedelta(days=365)
            expires_str = _format_utc(exp_dt)
        effective_cores = (
            spec.max_cores
            if (spec.max_cores is not None and spec.max_cores > 0)
            else AIRGAP_UNLIMITED_CORES_SENTINEL
        )
        payload: dict[str, Any] = {
            "org": holder,
            "tier": spec.tier,
            "max_cores": int(effective_cores),
            "issued_at": issued_str,
            "expires_at": expires_str,
            "airgap_only": True,
            "product": spec.license_product_id,
            "sku": spec.sku,
            "license_id": resolved_license_id,
            "email": clean_email,
            "unlimited_cores": spec.max_cores is None,
        }

    elif spec.product_line == "scan_relay":
        payload = {
            "product": spec.license_product_id,
            "sku": spec.sku,
            "license_id": resolved_license_id,
            "customer": holder,
            "org": holder,
            "email": clean_email,
            "tier": spec.tier,
            "max_copiers": spec.max_copiers,
            "issued_at": issued_str,
            "expires_at": expires_str,
        }

    elif spec.product_line == "publisher_rescue":
        seats = 0 if spec.max_seats is None else int(spec.max_seats)
        payload = {
            "product": spec.license_product_id,
            "sku": spec.sku,
            "license_id": resolved_license_id,
            "holder": holder,
            "org": holder,
            "email": clean_email,
            "tier": spec.tier,
            "seats": seats,
            "max_seats": seats,
            "issued_at": issued_str,
            "expires_at": expires_str,
        }

    elif spec.product_line == "fire_1099":
        seats = int(spec.max_seats or spec.max_workstations or 1)
        payload = {
            "product": spec.license_product_id,
            "sku": spec.sku,
            "license_id": resolved_license_id,
            "org": holder,
            "email": clean_email,
            "tier": spec.tier,
            "seats": seats,
            "max_workstations": int(spec.max_workstations or seats),
            "issued_at": issued_str,
            "expires_at": expires_str,
        }

    elif spec.product_line == "suite":
        seats = int(spec.max_seats or 1)
        payload = {
            "product": spec.license_product_id,
            "sku": spec.sku,
            "license_id": resolved_license_id,
            "org": holder,
            "holder": holder,
            "email": clean_email,
            "tier": spec.tier,
            "seats": seats,
            "max_seats": seats,
            "issued_at": issued_str,
            "expires_at": expires_str,
        }

    elif spec.product_line == "cloud_api":
        payload = {
            "product": spec.license_product_id,
            "sku": spec.sku,
            "license_id": resolved_license_id,
            "org": holder,
            "email": clean_email,
            "tier": spec.tier,
            "monthly_requests": int(spec.monthly_requests or 0),
            "issued_at": issued_str,
            "expires_at": expires_str,
        }

    elif spec.product_line == "mailveil":
        if exp_dt is None:
            exp_dt = now + timedelta(days=spec.default_days_valid or 35)
            expires_str = _format_utc(exp_dt)
        extra = extra_claims or {}
        norm_email = _normalize_mailveil_email(clean_email)
        raw_domains = extra.get("tenantDomains")
        if isinstance(raw_domains, (list, tuple)) and raw_domains:
            tenant_domains = _dedupe_normalized_domains(raw_domains)
        elif norm_email:
            tenant_domains = [norm_email.rsplit("@", 1)[1]]
        else:
            tenant_domains = ["tenant.invalid"]
        raw_internal = extra.get("allowedInternalDomains")
        internal_domains = (
            _dedupe_normalized_domains(raw_internal)
            if isinstance(raw_internal, (list, tuple))
            else []
        )
        kid_val = str(extra.get("kid") or extra.get("keyId") or MAILVEIL_DEFAULT_KEY_ID).strip()
        iss_val = str(extra.get("iss") or MAILVEIL_ISSUER).strip()
        payload = {
            "v": 1,
            "iss": iss_val,
            "sub": holder,
            "entitlementId": resolved_license_id,
            "keyId": kid_val,
            "kid": kid_val,
            "tier": spec.tier,
            "tenantDomains": tenant_domains,
            "allowedInternalDomains": internal_domains,
            "seatLimit": spec.max_seats,
            "issuedAt": int(now.timestamp() * 1000),
            "expiresAt": int(exp_dt.timestamp() * 1000),
            "sku": spec.sku,
            "org": holder,
            "email": clean_email,
        }
        assigned = extra.get("assignedSeats")
        # Preserve the single-mailbox shorthand only for direct issuance without tenant claims.
        if (spec.max_seats is not None and norm_email and "tenantDomains" not in extra
                and not any(k in extra for k in _MAILVEIL_ROSTER_KEYS)):
            assigned = [norm_email]
        payload.update(_mailveil_roster(
            tenant_domains, spec.max_seats, assigned, extra.get("allowedMailboxes"), extra.get("assignedSeatHashes")
        ))

    else:  # pragma: no cover - guarded by ProductLine literal
        raise LicenseIssuanceError(f"Unsupported product_line: {spec.product_line!r}")

    if extra_claims:
        for k, v in extra_claims.items():
            if spec.product_line == "mailveil" and k in _MAILVEIL_ROSTER_KEYS:
                continue
            if k not in payload:
                payload[k] = v

    return payload, resolved_license_id, issued_str, expires_str


class LicenseIssuer:
    """Unified Ed25519 license issuer supporting all VergeDocs & MailVeil SKUs."""

    def __init__(self, private_key: Ed25519PrivateKey | bytes | str) -> None:
        self._private_key = (
            private_key
            if isinstance(private_key, Ed25519PrivateKey)
            else load_private_key(private_key)
        )
        self._public_key = self._private_key.public_key()
        self._public_key_pem = export_public_key_pem(self._public_key)
        self._public_key_b64url = export_public_key_b64url(self._public_key)

    @property
    def public_key_pem(self) -> bytes:
        return self._public_key_pem

    @property
    def public_key_b64url(self) -> str:
        return self._public_key_b64url

    @property
    def matches_production_key(self) -> bool:
        return self._public_key_b64url in ACCEPTED_PRODUCTION_PUBLIC_KEYS

    @property
    def public_key_raw(self) -> bytes:
        return self._public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )

    def issue(
        self,
        sku: str | SkuSpec,
        *,
        org: str,
        email: str = "",
        license_id: str | None = None,
        issued_at: datetime | None = None,
        expires_at: datetime | None = None,
        days_valid: int | None = None,
        extra_claims: dict[str, Any] | None = None,
    ) -> IssuedLicense:
        """Issue a signed offline Ed25519 license token for any VergeDocs SKU."""
        spec = sku if isinstance(sku, SkuSpec) else get_sku(sku)
        payload, resolved_id, issued_str, expires_str = build_claims_for_sku(
            spec,
            org=org,
            email=email,
            license_id=license_id,
            issued_at=issued_at,
            expires_at=expires_at,
            days_valid=days_valid,
            extra_claims=extra_claims,
        )

        canonical_json = json.dumps(
            payload, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        payload_b64 = _b64url_encode(canonical_json)
        signing_input = f"{spec.token_prefix}.{payload_b64}".encode("ascii")
        signature = self._private_key.sign(signing_input)
        token = f"{spec.token_prefix}.{payload_b64}.{_b64url_encode(signature)}"

        holder = (org or "").strip() or (email or "").strip()
        return IssuedLicense(
            token=token,
            license_id=resolved_id,
            sku=spec.sku,
            product_line=spec.product_line,
            token_prefix=spec.token_prefix,
            tier=spec.tier,
            holder=holder,
            email=(email or "").strip(),
            issued_at=issued_str,
            expires_at=expires_str,
            payload=payload,
            public_key_b64url=self._public_key_b64url,
        )

    def issue_mailveil_token(
        self,
        sku: str | SkuSpec,
        *,
        sub: str,
        tenant_domains: Sequence[str],
        email: str = "",
        entitlement_id: str | None = None,
        kid: str = MAILVEIL_DEFAULT_KEY_ID,
        iss: str = MAILVEIL_ISSUER,
        allowed_internal_domains: Sequence[str] | None = None,
        seat_limit: int | None = _UNSET,
        assigned_seats: Sequence[str] | None = None,
        allowed_mailboxes: Sequence[str] | None = None,
        assigned_seat_hashes: Sequence[str] | None = None,
        issued_at: datetime | None = None,
        expires_at: datetime | None = None,
        days_valid: int | None = None,
        refresh_after: datetime | None = None,
    ) -> IssuedLicense:
        """Issue an offline-verifiable MailVeil MV1 Ed25519 tenant entitlement token."""
        return issue_mailveil_token(
            self._private_key,
            sku,
            sub=sub,
            tenant_domains=tenant_domains,
            email=email,
            entitlement_id=entitlement_id,
            kid=kid,
            iss=iss,
            allowed_internal_domains=allowed_internal_domains,
            seat_limit=seat_limit,
            assigned_seats=assigned_seats,
            allowed_mailboxes=allowed_mailboxes,
            assigned_seat_hashes=assigned_seat_hashes,
            issued_at=issued_at,
            expires_at=expires_at,
            days_valid=days_valid,
            refresh_after=refresh_after,
        )


def issue_mailveil_token(
    private_key: LicenseIssuer | Ed25519PrivateKey | bytes | str,
    sku: str | SkuSpec,
    *,
    sub: str,
    tenant_domains: Sequence[str],
    email: str = "",
    entitlement_id: str | None = None,
    kid: str = MAILVEIL_DEFAULT_KEY_ID,
    iss: str = MAILVEIL_ISSUER,
    allowed_internal_domains: Sequence[str] | None = None,
    seat_limit: int | None = _UNSET,
    assigned_seats: Sequence[str] | None = None,
    allowed_mailboxes: Sequence[str] | None = None,
    assigned_seat_hashes: Sequence[str] | None = None,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    days_valid: int | None = None,
    refresh_after: datetime | None = None,
) -> IssuedLicense:
    """Issue a signed MailVeil MV1 offline Ed25519 tenant entitlement token.

    Emits ``MV1.<b64url-payload>.<b64url-ed25519-sig>`` signing ``MV1.<b64url-payload>``
    with payload claims byte-compatible with ``m3-pii-guard/src/lib/entitlement.ts``.
    """
    spec = sku if isinstance(sku, SkuSpec) else get_sku(sku)
    if spec.product_line != "mailveil":
        raise ValueError(
            f"SKU {spec.sku!r} belongs to product_line {spec.product_line!r}, expected 'mailveil'."
        )

    if isinstance(private_key, LicenseIssuer):
        priv_key = private_key._private_key
    elif isinstance(private_key, Ed25519PrivateKey):
        priv_key = private_key
    else:
        priv_key = load_private_key(private_key)

    clean_sub = (sub or "").strip()
    if not clean_sub:
        raise ValueError("sub (tenant subject) must be a non-empty string.")
    clean_iss = (iss or "").strip()
    if not clean_iss:
        raise ValueError("iss must be a non-empty string.")
    clean_kid = (kid or "").strip()
    if not clean_kid:
        raise ValueError("kid must be a non-empty string.")

    norm_tenant_domains = _dedupe_normalized_domains(tenant_domains)
    if not norm_tenant_domains:
        raise ValueError("At least one valid dotted tenant domain is required.")
    norm_internal_domains = _dedupe_normalized_domains(allowed_internal_domains)

    tier_max = MAILVEIL_TIER_MAX_SEATS.get(spec.tier)
    resolved_seat_limit: int | None = spec.max_seats if seat_limit is _UNSET else seat_limit
    if resolved_seat_limit is not None:
        if isinstance(resolved_seat_limit, bool) or not isinstance(resolved_seat_limit, int) or resolved_seat_limit <= 0:
            raise ValueError("seat_limit must be None or a positive integer.")
        if tier_max is not None and resolved_seat_limit > tier_max:
            raise ValueError(
                f"seat_limit={resolved_seat_limit} exceeds max {tier_max} for tier {spec.tier!r}."
            )
    elif tier_max is not None:
        raise ValueError(f"Tier {spec.tier!r} requires a non-null seat_limit (<= {tier_max}).")

    if expires_at is not None and days_valid is not None:
        raise ValueError("Specify either expires_at or days_valid, not both.")

    now = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if expires_at is not None:
        exp_dt = expires_at.astimezone(timezone.utc)
    elif days_valid is not None:
        if days_valid <= 0:
            raise ValueError("days_valid must be a positive integer.")
        exp_dt = now + timedelta(days=days_valid)
    else:
        exp_dt = now + timedelta(days=spec.default_days_valid or 35)

    issued_ms = int(now.timestamp() * 1000)
    expires_ms = int(exp_dt.timestamp() * 1000)
    if expires_ms <= issued_ms:
        raise ValueError("expires_at must be strictly after issued_at.")

    refresh_ms: int | None = None
    if refresh_after is not None:
        refresh_dt = refresh_after.astimezone(timezone.utc)
        refresh_ms = int(refresh_dt.timestamp() * 1000)
        if refresh_ms < issued_ms or refresh_ms > expires_ms:
            raise ValueError("refresh_after must fall between issued_at and expires_at.")

    resolved_entitlement_id = (entitlement_id or "").strip() or _generate_license_id("mailveil", now)

    payload: dict[str, Any] = {
        "v": 1,
        "iss": clean_iss,
        "sub": clean_sub,
        "entitlementId": resolved_entitlement_id,
        "keyId": clean_kid,
        "kid": clean_kid,
        "tier": spec.tier,
        "tenantDomains": norm_tenant_domains,
        "allowedInternalDomains": norm_internal_domains,
        "seatLimit": resolved_seat_limit,
        "issuedAt": issued_ms,
        "expiresAt": expires_ms,
    }
    payload.update(_mailveil_roster(
        norm_tenant_domains, resolved_seat_limit, assigned_seats, allowed_mailboxes, assigned_seat_hashes
    ))
    if refresh_ms is not None:
        payload["refreshAfter"] = refresh_ms

    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(canonical_json)
    signing_input = f"{MAILVEIL_TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    signature = priv_key.sign(signing_input)
    token = f"{MAILVEIL_TOKEN_PREFIX}.{payload_b64}.{_b64url_encode(signature)}"

    return IssuedLicense(
        token=token,
        license_id=resolved_entitlement_id,
        sku=spec.sku,
        product_line=spec.product_line,
        token_prefix=MAILVEIL_TOKEN_PREFIX,
        tier=spec.tier,
        holder=clean_sub,
        email=(email or "").strip(),
        issued_at=_format_utc(now),
        expires_at=_format_utc(exp_dt),
        payload=payload,
        public_key_b64url=export_public_key_b64url(priv_key),
    )


def verify_token(
    token: str,
    public_key: Ed25519PublicKey | bytes | str,
    *,
    expected_prefix: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Verify any VergeDocs Ed25519 license token and return ``(prefix, payload)``."""
    if not isinstance(token, str) or not token.strip():
        raise LicenseIssuanceError("Empty license token.")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise LicenseIssuanceError("Token must have 3 dot-separated segments.")
    prefix, payload_b64, sig_b64 = parts
    if prefix not in SUPPORTED_TOKEN_PREFIXES:
        raise LicenseIssuanceError(f"Unsupported token prefix: {prefix!r}")
    if expected_prefix is not None and prefix != expected_prefix:
        raise LicenseIssuanceError(
            f"Unexpected token prefix {prefix!r}; expected {expected_prefix!r}."
        )

    signature = _b64url_decode(sig_b64)
    if len(signature) != 64:
        raise LicenseIssuanceError("Invalid Ed25519 signature length.")

    pub = (
        public_key
        if isinstance(public_key, Ed25519PublicKey)
        else load_public_key(public_key)
    )
    try:
        signing_input = f"{prefix}.{payload_b64}".encode("ascii")
    except UnicodeEncodeError as exc:
        raise LicenseIssuanceError("License token contains non-ASCII characters.") from exc
    try:
        pub.verify(signature, signing_input)
    except InvalidSignature as exc:
        raise LicenseIssuanceError("Invalid Ed25519 signature.") from exc

    payload_bytes = _b64url_decode(payload_b64)
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise LicenseIssuanceError(f"Corrupt payload JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise LicenseIssuanceError("License payload must be a JSON object.")
    return prefix, payload


def verify_signing_key_matches_manifest(
    issuer: LicenseIssuer,
    *,
    expected_public_keys: frozenset[str] | set[str] | tuple[str, ...] = ACCEPTED_PRODUCTION_PUBLIC_KEYS,
) -> None:
    """Verify that the loaded Ed25519 signing key derives an accepted shipped public key.

    Raises ``LicenseIssuanceError`` immediately on mismatch so a production server
    can never mint license tokens that shipped VergeDocs clients reject.
    """
    accepted = {k.strip() for k in expected_public_keys if isinstance(k, str) and k.strip()}
    if not accepted:
        raise LicenseIssuanceError("Accepted Ed25519 public-key manifest cannot be empty.")
    actual = issuer.public_key_b64url
    if actual not in accepted:
        expected_str = ", ".join(sorted(accepted))
        raise LicenseIssuanceError(
            f"FATAL: Loaded Ed25519 signing key derives public key {actual!r}, "
            f"which does not match accepted production manifest [{expected_str}]. "
            "Refusing to start because shipped clients would reject issued licenses."
        )
