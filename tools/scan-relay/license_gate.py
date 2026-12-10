"""VergeDocs Scan Relay — Offline Ed25519 License Gate.

Zero phone-home, zero network calls. Validates offline-signed license tokens:
    vd_relay_v1.<base64url_json_payload>.<base64url_ed25519_sig>

Supported tiers:
    - trial     : Free Trial (up to 10 test scans per session, 1 copier)
    - single    : Single Site ($99 one-time, up to 3 copiers, unlimited scans)
    - office    : Office ($149 one-time, up to 15 copiers, unlimited scans)
    - multisite : Multi-Site ($290 one-time, up to 250 copiers, unlimited scans)
    - msp       : MSP Unlimited ($625 one-time, unlimited copiers & scans)

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import json
import threading
from dataclasses import dataclass
from typing import Any, Callable, Optional

try:
    from cryptography.exceptions import InvalidSignature as _CryptoInvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PublicKey as _CryptoEd25519PublicKey,
    )

    _HAS_CRYPTOGRAPHY = True
except Exception:  # pragma: no cover - optional acceleration
    _HAS_CRYPTOGRAPHY = False


TOKEN_PREFIX = "vd_relay_v1"
TRIAL_MAX_SCANS_PER_SESSION = 10
TRIAL_MAX_COPIERS = 1
PURCHASE_URL = "https://vergedocs.com/tools/scan-relay/"
SUPPORT_EMAIL = "support@vergedocs.com"

# Embedded production Ed25519 public key (32 bytes, base64url without padding).
# Injectable in tests and enterprise deployments via LicenseGate(public_key=...).
DEFAULT_PUBLIC_KEY_B64 = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"


@dataclass(frozen=True)
class TierSpec:
    code: str
    label: str
    price_usd: int
    max_copiers: Optional[int]  # None means unlimited
    max_scans_per_session: Optional[int]  # None means unlimited


TIERS: dict[str, TierSpec] = {
    "trial": TierSpec(
        code="trial",
        label="Free Trial",
        price_usd=0,
        max_copiers=TRIAL_MAX_COPIERS,
        max_scans_per_session=TRIAL_MAX_SCANS_PER_SESSION,
    ),
    "single": TierSpec(
        code="single",
        label="Single Site (3 Copiers)",
        price_usd=99,
        max_copiers=3,
        max_scans_per_session=None,
    ),
    "office": TierSpec(
        code="office",
        label="Office (15 Copiers)",
        price_usd=149,
        max_copiers=15,
        max_scans_per_session=None,
    ),
    "multisite": TierSpec(
        code="multisite",
        label="Multi-Site (250 Copiers)",
        price_usd=290,
        max_copiers=250,
        max_scans_per_session=None,
    ),
    "msp": TierSpec(
        code="msp",
        label="MSP Unlimited",
        price_usd=625,
        max_copiers=None,
        max_scans_per_session=None,
    ),
}

PAID_TIERS = frozenset({"single", "office", "multisite", "msp"})


# ---------------------------------------------------------------------------
# Pure-Python RFC 8032 Ed25519 Signature Verification (Zero Dependencies)
# ---------------------------------------------------------------------------

_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)
_NEUTRAL = (0, 1, 1, 0)


def _recover_x(y: int, sign: int) -> Optional[int]:
    if y >= _P:
        return None
    y2 = (y * y) % _P
    u = (y2 - 1) % _P
    v = (_D * y2 + 1) % _P
    x2 = (u * pow(v, _P - 2, _P)) % _P
    if x2 == 0:
        return None if sign == 1 else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = (x * _SQRT_M1) % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _point_decompress(encoded: bytes) -> Optional[tuple[int, int, int, int]]:
    if len(encoded) != 32:
        return None
    y_raw = int.from_bytes(encoded, "little")
    sign = (y_raw >> 255) & 1
    y = y_raw & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, (x * y) % _P)


def _point_add(
    p1: tuple[int, int, int, int],
    p2: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % _P
    b = ((y1 + x1) * (y2 + x2)) % _P
    c = (2 * t1 * t2 * _D) % _P
    d = (2 * z1 * z2) % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return ((e * f) % _P, (g * h) % _P, (f * g) % _P, (e * h) % _P)


def _scalar_mul(scalar: int, point: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    result = _NEUTRAL
    addend = point
    k = scalar
    while k > 0:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def _point_equal(
    p1: tuple[int, int, int, int],
    p2: tuple[int, int, int, int],
) -> bool:
    if (p1[0] * p2[2] - p2[0] * p1[2]) % _P != 0:
        return False
    if (p1[1] * p2[2] - p2[1] * p1[2]) % _P != 0:
        return False
    return True


_BASE_Y = (4 * pow(5, _P - 2, _P)) % _P
_BASE_X = _recover_x(_BASE_Y, 0)
assert _BASE_X is not None
_BASE_POINT = (_BASE_X, _BASE_Y, 1, (_BASE_X * _BASE_Y) % _P)


def _ed25519_verify_pure(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Verify an RFC 8032 Ed25519 signature using pure Python stdlib."""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    a_point = _point_decompress(public_key)
    r_point = _point_decompress(signature[:32])
    if a_point is None or r_point is None:
        return False
    s_int = int.from_bytes(signature[32:], "little")
    if s_int >= _L:
        return False
    digest = hashlib.sha512(signature[:32] + public_key + message).digest()
    h_int = int.from_bytes(digest, "little") % _L
    lhs = _scalar_mul(s_int, _BASE_POINT)
    rhs = _point_add(r_point, _scalar_mul(h_int, a_point))
    return _point_equal(lhs, rhs)


def verify_ed25519_signature(
    public_key: bytes,
    message: bytes,
    signature: bytes,
    *,
    force_pure_python: bool = False,
) -> bool:
    """Verify an Ed25519 signature (uses cryptography if installed, else pure Python)."""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    if _HAS_CRYPTOGRAPHY and not force_pure_python:
        try:
            pub = _CryptoEd25519PublicKey.from_public_bytes(public_key)
            pub.verify(signature, message)
            return True
        except (_CryptoInvalidSignature, ValueError):
            return False
    return _ed25519_verify_pure(public_key, message, signature)


# ---------------------------------------------------------------------------
# Base64url Helpers
# ---------------------------------------------------------------------------


def _b64url_decode(segment: str) -> bytes:
    if not segment or any(c.isspace() for c in segment):
        raise ValueError("Invalid base64url segment")
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decode_public_key(public_key: bytes | str) -> bytes:
    if isinstance(public_key, bytes):
        raw = public_key
    else:
        raw = _b64url_decode(public_key.strip())
    if len(raw) != 32:
        raise ValueError("Ed25519 public key must be exactly 32 bytes")
    return raw


# ---------------------------------------------------------------------------
# License Verification & Runtime Gate
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LicenseInfo:
    valid: bool
    mode: str  # "licensed" or "trial"
    tier: TierSpec
    license_id: str = ""
    customer: str = ""
    issued_at: str = ""
    expires_at: Optional[str] = None
    reason: str = ""


@dataclass(frozen=True)
class LicenseCheckResult:
    allowed: bool
    reason: str
    mode: str
    tier_code: str
    trial_scans_used: int
    trial_scans_remaining: Optional[int]
    active_copiers: int
    max_copiers: Optional[int]


def verify_license_key(
    token: str,
    *,
    public_key: bytes | str = DEFAULT_PUBLIC_KEY_B64,
    today: Optional[_dt.date] = None,
    force_pure_python: bool = False,
) -> LicenseInfo:
    """Offline-verify a VergeDocs Scan Relay Ed25519 license key.

    Token format:
        vd_relay_v1.<payload_b64url>.<sig_b64url>
    """
    cleaned = (token or "").strip()
    if not cleaned:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="No license key configured — running in Free Trial mode (10 test scans/session).",
        )

    parts = cleaned.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="Malformed license key format (expected vd_relay_v1.<payload>.<sig>).",
        )

    prefix, payload_b64, sig_b64 = parts
    try:
        pub_bytes = decode_public_key(public_key)
        sig_bytes = _b64url_decode(sig_b64)
        payload_bytes = _b64url_decode(payload_b64)
    except Exception:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="License key contains invalid base64url encoding.",
        )

    signed_message = f"{prefix}.{payload_b64}".encode("ascii")
    if not verify_ed25519_signature(
        pub_bytes,
        signed_message,
        sig_bytes,
        force_pure_python=force_pure_python,
    ):
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="Invalid Ed25519 license signature.",
        )

    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="License payload is not valid UTF-8 JSON.",
        )

    if not isinstance(payload, dict):
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="License payload must be a JSON object.",
        )

    product_raw = payload.get("product")
    product_str = product_raw.strip().lower() if isinstance(product_raw, str) else ""
    if product_str != "scan-relay":
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason=f"License product must be 'scan-relay' (got {product_raw!r}).",
        )

    tier_code = str(payload.get("tier", "")).strip().lower()
    if tier_code not in PAID_TIERS:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason=f"Unsupported license tier '{tier_code}'.",
        )

    ref_date = today or _dt.date.today()
    issued_at_raw = payload.get("issued_at")
    issued_at_str = issued_at_raw.strip() if isinstance(issued_at_raw, str) else ""
    if not issued_at_str:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="Missing required issued_at timestamp in license payload.",
        )
    try:
        if "T" in issued_at_str or " " in issued_at_str:
            iso_val = issued_at_str[:-1] + "+00:00" if issued_at_str.endswith("Z") else issued_at_str
            issued_dt = _dt.datetime.fromisoformat(iso_val)
            if issued_dt.tzinfo is None:
                issued_dt = issued_dt.replace(tzinfo=_dt.timezone.utc)
            else:
                issued_dt = issued_dt.astimezone(_dt.timezone.utc)
            ref_dt = (
                _dt.datetime.combine(today, _dt.time(23, 59, 59), tzinfo=_dt.timezone.utc)
                if today is not None
                else _dt.datetime.now(_dt.timezone.utc)
            )
            if issued_dt > ref_dt + _dt.timedelta(hours=24):
                return LicenseInfo(
                    valid=False,
                    mode="trial",
                    tier=TIERS["trial"],
                    reason=f"License issued_at ({issued_at_str}) is too far in the future.",
                )
        else:
            issued_date = _dt.date.fromisoformat(issued_at_str)
            if issued_date > ref_date + _dt.timedelta(days=1):
                return LicenseInfo(
                    valid=False,
                    mode="trial",
                    tier=TIERS["trial"],
                    reason=f"License issued_at ({issued_at_str}) is too far in the future.",
                )
    except ValueError:
        return LicenseInfo(
            valid=False,
            mode="trial",
            tier=TIERS["trial"],
            reason="Invalid issued_at date in license payload.",
        )

    expires_at_raw = payload.get("expires_at")
    expires_at_str: Optional[str] = None
    if expires_at_raw is not None and str(expires_at_raw).strip() != "":
        if not isinstance(expires_at_raw, str):
            return LicenseInfo(
                valid=False,
                mode="trial",
                tier=TIERS["trial"],
                reason="Invalid expires_at date in license payload.",
            )
        expires_at_str = expires_at_raw.strip()
        try:
            if "T" in expires_at_str or " " in expires_at_str:
                iso_exp = expires_at_str[:-1] + "+00:00" if expires_at_str.endswith("Z") else expires_at_str
                exp_dt = _dt.datetime.fromisoformat(iso_exp)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=_dt.timezone.utc)
                else:
                    exp_dt = exp_dt.astimezone(_dt.timezone.utc)
                ref_dt_exp = (
                    _dt.datetime.combine(today, _dt.time(0, 0, 0), tzinfo=_dt.timezone.utc)
                    if today is not None
                    else _dt.datetime.now(_dt.timezone.utc)
                )
                if ref_dt_exp > exp_dt:
                    return LicenseInfo(
                        valid=False,
                        mode="trial",
                        tier=TIERS["trial"],
                        reason=f"License expired on {expires_at_str}.",
                    )
            else:
                exp_date = _dt.date.fromisoformat(expires_at_str)
                if ref_date > exp_date:
                    return LicenseInfo(
                        valid=False,
                        mode="trial",
                        tier=TIERS["trial"],
                        reason=f"License expired on {expires_at_str}.",
                    )
        except ValueError:
            return LicenseInfo(
                valid=False,
                mode="trial",
                tier=TIERS["trial"],
                reason="Invalid expires_at date in license payload.",
            )

    base_spec = TIERS[tier_code]
    max_copiers_override = payload.get("max_copiers")
    effective_max_copiers = base_spec.max_copiers
    if max_copiers_override is not None:
        if isinstance(max_copiers_override, bool) or not isinstance(max_copiers_override, int) or max_copiers_override <= 0:
            return LicenseInfo(
                valid=False,
                mode="trial",
                tier=TIERS["trial"],
                reason="Invalid max_copiers override in license payload.",
            )
        if base_spec.max_copiers is None:
            effective_max_copiers = None
        else:
            effective_max_copiers = min(base_spec.max_copiers, max_copiers_override)

    effective_spec = TierSpec(
        code=base_spec.code,
        label=base_spec.label,
        price_usd=base_spec.price_usd,
        max_copiers=effective_max_copiers,
        max_scans_per_session=None,
    )

    return LicenseInfo(
        valid=True,
        mode="licensed",
        tier=effective_spec,
        license_id=str(payload.get("license_id", "")).strip(),
        customer=str(payload.get("customer", "")).strip(),
        issued_at=issued_at_str,
        expires_at=expires_at_str,
        reason="Offline Ed25519 license verified.",
    )


def sign_license_payload(
    payload: dict[str, Any],
    private_key_bytes: bytes,
) -> str:
    """Helper for tests / offline key issuer using cryptography Ed25519PrivateKey."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    priv = Ed25519PrivateKey.from_private_bytes(private_key_bytes)
    normalized_payload = dict(payload)
    if "product" not in normalized_payload:
        normalized_payload["product"] = "scan-relay"
    if "issued_at" not in normalized_payload:
        normalized_payload["issued_at"] = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    canonical = json.dumps(normalized_payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(canonical)
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    sig = priv.sign(signing_input)
    return f"{TOKEN_PREFIX}.{payload_b64}.{_b64url_encode(sig)}"


class LicenseGate:
    """Thread-safe runtime enforcement for VergeDocs Scan Relay licensing.

    - Zero phone-home (100% offline Ed25519 verification).
    - Tracks distinct copier IPs seen during this process session.
    - Enforces 10-scan per-session cap in Free Trial mode.
    """

    def __init__(
        self,
        license_key: str = "",
        *,
        public_key: bytes | str = DEFAULT_PUBLIC_KEY_B64,
        today_fn: Callable[[], _dt.date] = _dt.date.today,
    ) -> None:
        self._lock = threading.Lock()
        self._public_key = public_key
        self._today_fn = today_fn
        self._license_key = license_key
        self._info = verify_license_key(
            license_key,
            public_key=public_key,
            today=today_fn(),
        )
        self._seen_copiers: set[str] = set()
        self._trial_scans_used = 0

    @property
    def info(self) -> LicenseInfo:
        with self._lock:
            return self._info

    def update_license_key(self, license_key: str) -> LicenseInfo:
        """Verify and activate a new license key live without restarting."""
        info = verify_license_key(
            license_key,
            public_key=self._public_key,
            today=self._today_fn(),
        )
        with self._lock:
            self._license_key = license_key
            self._info = info
        return info

    def check_and_record_scan(
        self,
        copier_ip: str,
        *,
        is_test_scan: bool = False,
    ) -> LicenseCheckResult:
        """Authorize a scan from `copier_ip` and record copier/trial usage.

        When `is_test_scan=True` (Admin UI self-test from 127.0.0.1), trial scan
        count and license validity are still enforced, but `copier_ip` is never
        added to `self._seen_copiers` so self-tests never consume a copier slot.
        """
        norm_ip = (copier_ip or "unknown").strip()
        with self._lock:
            info = self._info
            tier = info.tier

            if info.mode == "trial":
                limit = tier.max_scans_per_session or TRIAL_MAX_SCANS_PER_SESSION
                max_trial_copiers = tier.max_copiers if tier.max_copiers is not None else TRIAL_MAX_COPIERS
                if (
                    not is_test_scan
                    and norm_ip not in self._seen_copiers
                    and len(self._seen_copiers) >= max_trial_copiers
                ):
                    return LicenseCheckResult(
                        allowed=False,
                        reason=(
                            f"Free Trial copier limit reached ({len(self._seen_copiers)}/{max_trial_copiers} copier active). "
                            f"Upgrade to a VergeDocs Scan Relay license at {PURCHASE_URL}"
                        ),
                        mode="trial",
                        tier_code=tier.code,
                        trial_scans_used=self._trial_scans_used,
                        trial_scans_remaining=max(0, limit - self._trial_scans_used),
                        active_copiers=len(self._seen_copiers),
                        max_copiers=max_trial_copiers,
                    )
                if self._trial_scans_used >= limit:
                    return LicenseCheckResult(
                        allowed=False,
                        reason=(
                            f"Free Trial limit reached ({limit}/{limit} test scans used this session). "
                            f"Activate an offline VergeDocs Scan Relay license at {PURCHASE_URL}"
                        ),
                        mode="trial",
                        tier_code=tier.code,
                        trial_scans_used=self._trial_scans_used,
                        trial_scans_remaining=0,
                        active_copiers=len(self._seen_copiers),
                        max_copiers=tier.max_copiers,
                    )
                self._trial_scans_used += 1
                if not is_test_scan:
                    self._seen_copiers.add(norm_ip)
                remaining = max(0, limit - self._trial_scans_used)
                return LicenseCheckResult(
                    allowed=True,
                    reason=f"Free Trial scan {self._trial_scans_used}/{limit} allowed.",
                    mode="trial",
                    tier_code=tier.code,
                    trial_scans_used=self._trial_scans_used,
                    trial_scans_remaining=remaining,
                    active_copiers=len(self._seen_copiers),
                    max_copiers=tier.max_copiers,
                )

            # Licensed mode: enforce max_copiers unless unlimited (MSP) or Admin UI self-test
            max_copiers = tier.max_copiers
            if (
                not is_test_scan
                and max_copiers is not None
                and norm_ip not in self._seen_copiers
                and len(self._seen_copiers) >= max_copiers
            ):
                return LicenseCheckResult(
                    allowed=False,
                    reason=(
                        f"Copier limit reached for {tier.label} license "
                        f"({len(self._seen_copiers)}/{max_copiers} copiers active). "
                        f"Upgrade at {PURCHASE_URL}"
                    ),
                    mode="licensed",
                    tier_code=tier.code,
                    trial_scans_used=self._trial_scans_used,
                    trial_scans_remaining=None,
                    active_copiers=len(self._seen_copiers),
                    max_copiers=max_copiers,
                )

            if not is_test_scan:
                self._seen_copiers.add(norm_ip)
            return LicenseCheckResult(
                allowed=True,
                reason=f"{tier.label} license active.",
                mode="licensed",
                tier_code=tier.code,
                trial_scans_used=self._trial_scans_used,
                trial_scans_remaining=None,
                active_copiers=len(self._seen_copiers),
                max_copiers=max_copiers,
            )

    def status_dict(self) -> dict[str, Any]:
        """Return safe, zero-PII license status summary for Admin UI & CLI."""
        with self._lock:
            info = self._info
            tier = info.tier
            trial_limit = tier.max_scans_per_session
            trial_remaining = (
                max(0, trial_limit - self._trial_scans_used)
                if info.mode == "trial" and trial_limit is not None
                else None
            )
            if info.mode == "trial":
                banner = (
                    f"Free Trial Mode — {trial_remaining} of {trial_limit} test scans remaining "
                    "this session. Zero phone-home; activate an offline license anytime."
                )
            else:
                copier_cap = "Unlimited" if tier.max_copiers is None else str(tier.max_copiers)
                banner = (
                    f"{tier.label} License Active (Offline Ed25519 Verified • "
                    f"{len(self._seen_copiers)}/{copier_cap} copiers active)."
                )
            return {
                "valid": info.valid,
                "mode": info.mode,
                "tier_code": tier.code,
                "tier_label": tier.label,
                "price_usd": tier.price_usd,
                "license_id": info.license_id,
                "customer": info.customer,
                "issued_at": info.issued_at,
                "expires_at": info.expires_at,
                "reason": info.reason,
                "banner": banner,
                "trial_scans_used": self._trial_scans_used,
                "trial_scans_limit": trial_limit,
                "trial_scans_remaining": trial_remaining,
                "active_copiers": len(self._seen_copiers),
                "max_copiers": tier.max_copiers,
                "purchase_url": PURCHASE_URL,
                "support_email": SUPPORT_EMAIL,
                "offline_verified": True,
                "phone_home": False,
            }
