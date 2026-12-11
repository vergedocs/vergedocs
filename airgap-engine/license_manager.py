"""VergeDocs Airgap — Offline Ed25519 License Verification & Generation.

100% offline cryptographic license verification with zero outbound network calls.
Token format:
    vd_airgap_v1.<base64url_payload>.<base64url_sig>

Payload schema:
    {
        "org": "<Organization Name>",
        "tier": "team" | "enterprise" | "sovereign",
        "max_cores": <int>,
        "issued_at": "<ISO-8601 UTC timestamp>",
        "expires_at": "<ISO-8601 UTC timestamp>",
        "airgap_only": true
    }

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TOKEN_PREFIX = "vd_airgap_v1"
# Embedded VergeDocs Airgap production Ed25519 public key (raw 32 bytes, base64url).
# Overridable via VERGEDOCS_PUBLIC_KEY or VERGEDOCS_PUBLIC_KEY_FILE.
PRODUCTION_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
CLOCK_SKEW_TOLERANCE_SECONDS = 300
DEFAULT_EVAL_RATE_LIMIT_RPM = 20
DEFAULT_EVAL_MAX_BYTES = 10 * 1024 * 1024  # 10 MiB
DEFAULT_LICENSED_MAX_BYTES = 100 * 1024 * 1024  # 100 MiB

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )

    CRYPTO_BACKEND = "ed25519"
except ImportError:  # pragma: no cover - fallback only when cryptography is absent
    InvalidSignature = Exception  # type: ignore[misc, assignment]
    serialization = None  # type: ignore[assignment]
    Ed25519PrivateKey = None  # type: ignore[misc, assignment]
    Ed25519PublicKey = None  # type: ignore[misc, assignment]
    CRYPTO_BACKEND = "hmac-sha256-fallback"


class LicenseError(Exception):
    """Raised when an offline license token is missing, malformed, or invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class LicenseClaims:
    """Validated claims parsed from an offline VergeDocs Airgap license."""

    org: str
    tier: str
    max_cores: int
    issued_at: str
    expires_at: str
    airgap_only: bool
    algorithm: str
    mode: str = "licensed"
    watermarked: bool = False
    rate_limit_rpm: int | None = None
    max_file_bytes: int = DEFAULT_LICENSED_MAX_BYTES
    extra: dict[str, Any] = field(default_factory=dict)

    def to_public_dict(self) -> dict[str, Any]:
        """Return safe status metadata suitable for /v1/health."""
        host_cores = os.cpu_count() or 1
        effective_cores = min(host_cores, self.max_cores) if self.max_cores > 0 else host_cores
        return {
            "valid": True,
            "mode": self.mode,
            "org": self.org,
            "tier": self.tier,
            "max_cores": self.max_cores,
            "host_cores": host_cores,
            "effective_cores": effective_cores,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "airgap_only": self.airgap_only,
            "algorithm": self.algorithm,
            "watermarked": self.watermarked,
            "rate_limit_rpm": self.rate_limit_rpm,
        }


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    if not text or not isinstance(text, str):
        raise LicenseError("license_malformed", "Empty or invalid base64url segment.")
    padding = "=" * ((4 - len(text) % 4) % 4)
    try:
        return base64.urlsafe_b64decode((text + padding).encode("ascii"))
    except Exception as exc:
        raise LicenseError("license_malformed", f"Invalid base64url encoding: {exc}") from exc


def _parse_iso8601_utc(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise LicenseError("license_malformed", f"Missing or invalid timestamp field '{field_name}'.")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise LicenseError("license_malformed", f"Invalid ISO-8601 timestamp in '{field_name}'.") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_keypair() -> tuple[bytes, bytes]:
    """Generate a fresh signing keypair as (private_pem_bytes, public_pem_bytes).

    Uses real Ed25519 when `cryptography` is installed; falls back to an
    HMAC-SHA256 shared secret encoded as PEM-like blocks only if absent.
    """
    if CRYPTO_BACKEND == "ed25519":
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

    # Fallback only when cryptography is unavailable
    secret = os.urandom(32)
    encoded = _b64url_encode(secret).encode("ascii")
    return encoded, encoded


def load_private_key(key_input: bytes | str) -> Any:
    """Load an Ed25519 private key from PEM bytes/str or raw base64url 32-byte seed."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if CRYPTO_BACKEND == "ed25519":
        if raw.startswith(b"-----BEGIN"):
            key = serialization.load_pem_private_key(raw, password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise LicenseError("key_invalid", "Private key must be an Ed25519 key.")
            return key
        seed = _b64url_decode(raw.decode("ascii"))
        if len(seed) != 32:
            raise LicenseError("key_invalid", "Raw Ed25519 private key must be 32 bytes.")
        return Ed25519PrivateKey.from_private_bytes(seed)
    return _b64url_decode(raw.decode("ascii"))


def load_public_key(key_input: bytes | str) -> Any:
    """Load an Ed25519 public key from PEM bytes/str or raw base64url 32-byte key."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if CRYPTO_BACKEND == "ed25519":
        if raw.startswith(b"-----BEGIN"):
            key = serialization.load_pem_public_key(raw)
            if not isinstance(key, Ed25519PublicKey):
                raise LicenseError("key_invalid", "Public key must be an Ed25519 key.")
            return key
        key_bytes = _b64url_decode(raw.decode("ascii"))
        if len(key_bytes) != 32:
            raise LicenseError("key_invalid", "Raw Ed25519 public key must be 32 bytes.")
        return Ed25519PublicKey.from_public_bytes(key_bytes)
    return _b64url_decode(raw.decode("ascii"))


def export_public_key_b64url(public_key_pem: bytes | str) -> str:
    """Export an Ed25519 public key in compact base64url raw 32-byte format."""
    key = load_public_key(public_key_pem)
    if CRYPTO_BACKEND == "ed25519":
        raw = key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        return _b64url_encode(raw)
    return _b64url_encode(key)


def issue_license(
    private_key_pem: bytes | str,
    *,
    org: str,
    tier: str = "enterprise",
    max_cores: int = 16,
    days_valid: int = 365,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    airgap_only: bool = True,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Create and sign a VergeDocs Airgap offline license token."""
    if not org or not org.strip():
        raise ValueError("org must be a non-empty string")
    if max_cores <= 0:
        raise ValueError("max_cores must be a positive integer")

    now = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    exp = (expires_at or (now + timedelta(days=days_valid))).astimezone(timezone.utc)

    payload: dict[str, Any] = {
        "org": org.strip(),
        "tier": tier.strip().lower(),
        "max_cores": int(max_cores),
        "issued_at": _format_utc(now),
        "expires_at": _format_utc(exp),
        "airgap_only": bool(airgap_only),
    }
    if extra_claims:
        for k, v in extra_claims.items():
            if k not in payload:
                payload[k] = v

    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(canonical_json)
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")

    key = load_private_key(private_key_pem)
    if CRYPTO_BACKEND == "ed25519":
        signature = key.sign(signing_input)
    else:
        signature = hmac.new(key, signing_input, hashlib.sha256).digest()

    sig_b64 = _b64url_encode(signature)
    return f"{TOKEN_PREFIX}.{payload_b64}.{sig_b64}"


def decode_unverified_payload(token: str) -> dict[str, Any]:
    """Decode the JSON payload of a token WITHOUT cryptographic verification."""
    if not isinstance(token, str):
        raise LicenseError("license_malformed", "License token must be a string.")
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise LicenseError(
            "license_malformed",
            f"Token must match '{TOKEN_PREFIX}.<payload>.<signature>'.",
        )
    payload_bytes = _b64url_decode(parts[1])
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise LicenseError("license_malformed", f"Invalid JSON payload: {exc}") from exc
    if not isinstance(payload, dict):
        raise LicenseError("license_malformed", "License payload must be a JSON object.")
    return payload


def verify_license(
    token: str,
    public_key_pem: bytes | str,
    *,
    now: datetime | None = None,
) -> LicenseClaims:
    """Verify an offline VergeDocs Airgap license token with zero network calls."""
    if not isinstance(token, str) or not token.strip():
        raise LicenseError("license_missing", "No VergeDocs Airgap license token supplied.")

    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise LicenseError(
            "license_malformed",
            f"Invalid license token format; expected '{TOKEN_PREFIX}.<payload>.<sig>'.",
        )

    prefix, payload_b64, sig_b64 = parts
    try:
        signing_input = f"{prefix}.{payload_b64}".encode("ascii")
    except UnicodeEncodeError as exc:
        raise LicenseError("license_malformed", "License token contains non-ASCII characters.") from exc
    signature = _b64url_decode(sig_b64)

    pub_key = load_public_key(public_key_pem)
    if CRYPTO_BACKEND == "ed25519":
        if len(signature) != 64:
            raise LicenseError("license_invalid_signature", "Invalid Ed25519 signature length.")
        try:
            pub_key.verify(signature, signing_input)
        except InvalidSignature as exc:
            raise LicenseError("license_invalid_signature", "License cryptographic signature is invalid.") from exc
    else:
        expected = hmac.new(pub_key, signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            raise LicenseError("license_invalid_signature", "License HMAC signature is invalid.")

    payload_bytes = _b64url_decode(payload_b64)
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise LicenseError("license_malformed", f"Corrupt license payload JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise LicenseError("license_malformed", "License payload must be an object.")

    org = payload.get("org")
    tier = payload.get("tier")
    max_cores = payload.get("max_cores")
    airgap_only = payload.get("airgap_only")

    if not isinstance(org, str) or not org.strip():
        raise LicenseError("license_malformed", "License missing valid 'org' claim.")
    if not isinstance(tier, str) or not tier.strip():
        raise LicenseError("license_malformed", "License missing valid 'tier' claim.")
    if not isinstance(max_cores, int) or isinstance(max_cores, bool) or max_cores <= 0:
        raise LicenseError("license_malformed", "License missing valid positive integer 'max_cores' claim.")
    if airgap_only is not True:
        raise LicenseError("license_scope_invalid", "License is not authorized for Airgap VPC deployment.")

    issued_dt = _parse_iso8601_utc(payload.get("issued_at"), "issued_at")
    expires_dt = _parse_iso8601_utc(payload.get("expires_at"), "expires_at")
    if expires_dt <= issued_dt:
        raise LicenseError("license_malformed", "License 'expires_at' must be after 'issued_at'.")

    check_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if check_now + timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS) < issued_dt:
        raise LicenseError("license_not_yet_valid", "License is not yet valid.")
    if check_now >= expires_dt:
        raise LicenseError("license_expired", "License has expired. Contact support@vergedocs.com to renew.")

    known_keys = {"org", "tier", "max_cores", "issued_at", "expires_at", "airgap_only"}
    extra = {k: v for k, v in payload.items() if k not in known_keys}

    return LicenseClaims(
        org=org.strip(),
        tier=tier.strip().lower(),
        max_cores=max_cores,
        issued_at=_format_utc(issued_dt),
        expires_at=_format_utc(expires_dt),
        airgap_only=True,
        algorithm=CRYPTO_BACKEND,
        mode="licensed",
        watermarked=False,
        rate_limit_rpm=None,
        max_file_bytes=DEFAULT_LICENSED_MAX_BYTES,
        extra=extra,
    )


def _is_truthy(val: str | None) -> bool:
    if not val:
        return False
    return val.strip().lower() in {"1", "true", "yes", "on"}


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-minute sliding-window rate limiter for eval mode."""

    def __init__(self, max_per_minute: int = DEFAULT_EVAL_RATE_LIMIT_RPM) -> None:
        self.max_per_minute = max(1, int(max_per_minute))
        self._timestamps: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self, now: float | None = None) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - 60.0
        with self._lock:
            while self._timestamps and self._timestamps[0] <= cutoff:
                self._timestamps.popleft()
            if len(self._timestamps) >= self.max_per_minute:
                retry_after = max(1, int(60.0 - (ts - self._timestamps[0])) + 1)
                return False, retry_after
            self._timestamps.append(ts)
            return True, 0


class LicenseManager:
    """Runtime offline license state manager for VergeDocs Airgap."""

    def __init__(
        self,
        *,
        license_token: str | None = None,
        license_file: str | Path | None = None,
        public_key: bytes | str | None = None,
        public_key_file: str | Path | None = None,
        eval_mode: bool | None = None,
        eval_rate_limit_rpm: int | None = None,
    ) -> None:
        self._eval_mode = (
            eval_mode if eval_mode is not None else _is_truthy(os.environ.get("VERGEDOCS_EVAL_MODE"))
        )
        rpm = (
            eval_rate_limit_rpm
            if eval_rate_limit_rpm is not None
            else int(os.environ.get("VERGEDOCS_EVAL_RATE_LIMIT_RPM", str(DEFAULT_EVAL_RATE_LIMIT_RPM)))
        )
        self._eval_limiter = SlidingWindowRateLimiter(max_per_minute=rpm)

        self._token = self._resolve_token(license_token, license_file)
        self._public_key = self._resolve_public_key(public_key, public_key_file)

    @staticmethod
    def _resolve_token(license_token: str | None, license_file: str | Path | None) -> str | None:
        if license_token and license_token.strip():
            return license_token.strip()
        env_token = os.environ.get("VERGEDOCS_LICENSE_KEY")
        if env_token and env_token.strip():
            return env_token.strip()
        file_path = license_file or os.environ.get("VERGEDOCS_LICENSE_FILE")
        if file_path:
            path = Path(file_path)
            if path.is_file():
                return path.read_text(encoding="utf-8").strip()
        return None

    @staticmethod
    def _resolve_public_key(public_key: bytes | str | None, public_key_file: str | Path | None) -> bytes | str | None:
        if public_key:
            return public_key
        env_pk = os.environ.get("VERGEDOCS_PUBLIC_KEY")
        if env_pk and env_pk.strip():
            return env_pk.strip()
        pk_file = public_key_file or os.environ.get("VERGEDOCS_PUBLIC_KEY_FILE")
        if pk_file:
            path = Path(pk_file)
            if path.is_file():
                return path.read_bytes()
        return PRODUCTION_PUBLIC_KEY_B64URL

    def get_claims(self, *, now: datetime | None = None) -> LicenseClaims:
        """Return active validated claims or raise LicenseError."""
        if self._token:
            if not self._public_key:
                raise LicenseError(
                    "public_key_missing",
                    "License token provided but VERGEDOCS_PUBLIC_KEY / VERGEDOCS_PUBLIC_KEY_FILE is not configured.",
                )
            return verify_license(self._token, self._public_key, now=now)

        if self._eval_mode:
            now_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
            return LicenseClaims(
                org="Local Evaluation (Unlicensed)",
                tier="evaluation",
                max_cores=min(os.cpu_count() or 1, 2),
                issued_at=_format_utc(now_dt),
                expires_at=_format_utc(now_dt + timedelta(days=1)),
                airgap_only=True,
                algorithm="evaluation-mode",
                mode="evaluation",
                watermarked=True,
                rate_limit_rpm=self._eval_limiter.max_per_minute,
                max_file_bytes=DEFAULT_EVAL_MAX_BYTES,
            )

        raise LicenseError(
            "license_required",
            "Valid VergeDocs Airgap license required. Supply VERGEDOCS_LICENSE_KEY or set VERGEDOCS_EVAL_MODE=1 for local evaluation.",
        )

    def authorize_request(self, *, now: datetime | None = None) -> tuple[LicenseClaims, int]:
        """Authorize an extraction request. Returns (claims, retry_after_seconds_if_limited)."""
        claims = self.get_claims(now=now)
        if claims.mode == "evaluation":
            allowed, retry_after = self._eval_limiter.allow()
            if not allowed:
                return claims, retry_after
        return claims, 0

    def health_status(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Return non-throwing license status dictionary for GET /v1/health."""
        try:
            claims = self.get_claims(now=now)
            return claims.to_public_dict()
        except LicenseError as exc:
            return {
                "valid": False,
                "mode": "unlicensed",
                "error_code": exc.code,
                "error": exc.message,
                "algorithm": CRYPTO_BACKEND,
            }
