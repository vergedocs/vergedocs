"""VergeDocs Suite — Offline Ed25519 License Activation & Validation Helper.

100% offline cryptographic license verification with zero outbound network calls.

Token format:
    vd_suite_v1.<base64url_payload>.<base64url_ed25519_sig>

Supported tiers:
    - trial      : Free Evaluation (workbench preview + up to 5 batch files)
    - solo       : Solo ($29 one-time, 1 seat, unlimited batch directory export)
    - team       : 5-Seat Team ($79 one-time, 5 seats, unlimited batch directory export)
    - store      : Microsoft Store MSIX (automatic full unlock, zero external paywall)

Copyright (c) 2026 VergeDocs — https://vergedocs.com — support@vergedocs.com
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

TOKEN_PREFIX = "vd_suite_v1"
PRODUCT_ID = "suite"
CLOCK_SKEW_TOLERANCE_SECONDS = 300
TRIAL_MAX_BATCH_FILES = 5

ENV_LICENSE_KEY = "VERGEDOCS_SUITE_LICENSE"
ENV_PUBLIC_KEY = "VERGEDOCS_SUITE_PUBLIC_KEY"
# UI-only packaging hint (NEVER grants paid entitlement; disabled in frozen/release builds)
ENV_MSIX_STORE = "VERGEDOCS_MSIX_STORE"

# Embedded production Ed25519 verification key (raw 32 bytes, base64url).
# Never embed a private signing key in shipped binaries.
DEFAULT_PUBLIC_KEY_B64 = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

TIER_CATALOG: dict[str, dict[str, Any]] = {
    "solo": {
        "label": "Solo",
        "price_usd": 29,
        "billing": "one-time",
        "default_seats": 1,
        "description": "1 workstation, all formats, unlimited batch directory export.",
    },
    "team": {
        "label": "5-Seat Team",
        "price_usd": 79,
        "billing": "one-time",
        "default_seats": 5,
        "description": "Up to 5 workstations, shared commercial workbench & batch export.",
    },
}

VALID_TIERS: frozenset[str] = frozenset(TIER_CATALOG.keys())


def _get_win32_package_full_name() -> str | None:
    """Query Win32 GetCurrentPackageFullName strictly from kernel32 (no env var shortcuts)."""
    if os.name != "nt":
        return None
    try:
        fn = ctypes.windll.kernel32.GetCurrentPackageFullName
        length = ctypes.c_uint32(0)
        rc = fn(ctypes.byref(length), None)
        if rc == 0:
            return "MSIX_PACKAGE"
        # ERROR_INSUFFICIENT_BUFFER (122) means we ARE in a package and length holds required size.
        if rc == 122 and length.value > 0:
            buf = ctypes.create_unicode_buffer(length.value)
            rc2 = fn(ctypes.byref(length), buf)
            if rc2 == 0:
                return buf.value or "MSIX_PACKAGE"
    except Exception:
        return None
    return None


def get_current_package_family_name() -> str | None:
    """Query Win32 GetCurrentPackageFamilyName when running in a packaged MSIX process."""
    if os.name != "nt":
        return None
    try:
        fn = ctypes.windll.kernel32.GetCurrentPackageFamilyName
        length = ctypes.c_uint32(0)
        rc = fn(ctypes.byref(length), None)
        if rc == 122 and length.value > 0:
            buf = ctypes.create_unicode_buffer(length.value)
            rc2 = fn(ctypes.byref(length), buf)
            if rc2 == 0 and buf.value:
                return buf.value
    except Exception:
        return None
    return None


def is_release_build() -> bool:
    """Return True when running inside a frozen PyInstaller executable or real Win32 MSIX package."""
    return bool(getattr(sys, "frozen", False)) or (_get_win32_package_full_name() is not None)


def is_msix_packaged() -> bool:
    """Detect whether the app is running inside an MSIX package (for Store UI Policy 10.8 only).

    IMPORTANT: Packaging detection NEVER grants paid license claims. An unpurchased MSIX
    installation stays in Free Evaluation mode until an authenticated Windows Store purchase is
    verified via ``verify_windows_store_entitlement()`` or a valid Ed25519 license is supplied.
    """
    if _get_win32_package_full_name() is not None:
        return True
    # Dev/pytest-only UI hint for Policy 10.8 rendering tests; strictly disabled in frozen release
    # builds and NEVER consulted for paid entitlement resolution.
    if not getattr(sys, "frozen", False) and "pytest" in sys.modules:
        if os.environ.get(ENV_MSIX_STORE, "").strip() == "1":
            return True
    return False


class SuiteLicenseError(Exception):
    """Raised when a VergeDocs Suite offline license key is malformed, invalid, or expired."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SuiteLicenseClaims:
    """Validated claims for VergeDocs Suite (trial or offline-licensed)."""

    mode: str  # "trial" | "licensed"
    tier: str  # "trial" | "solo" | "team" | "enterprise"
    holder: str
    email: str = ""
    license_id: str = ""
    seats: int = 1
    issued_at: str = ""
    expires_at: str | None = None
    max_batch_files: int | None = TRIAL_MAX_BATCH_FILES
    algorithm: str = "ed25519"
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_licensed(self) -> bool:
        return self.mode == "licensed"

    @property
    def is_perpetual(self) -> bool:
        return self.is_licensed and not self.expires_at

    @property
    def tier_label(self) -> str:
        if not self.is_licensed:
            return "Free Evaluation"
        if self.tier == "store":
            return "Microsoft Store"
        return str(TIER_CATALOG.get(self.tier, {}).get("label", self.tier.title()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "is_licensed": self.is_licensed,
            "tier": self.tier,
            "tier_label": self.tier_label,
            "holder": self.holder,
            "email": self.email,
            "license_id": self.license_id,
            "seats": self.seats,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "perpetual": self.is_perpetual,
            "max_batch_files": self.max_batch_files,
            "algorithm": self.algorithm,
            "msix_store": self.tier == "store" or self.algorithm in {"msix-store", "windows-store-context"},
            "offline": True,
        }


def verify_windows_store_entitlement(
    *,
    expected_package_family: str | None = None,
) -> SuiteLicenseClaims | None:
    """Verify an authenticated paid Windows Store purchase via Windows.Services.Store.StoreContext.

    Fails closed (returns ``None``) whenever:
      - the process is not packaged in a real Win32 MSIX package,
      - the Windows Store WinRT runtime/StoreContext is unavailable,
      - the returned StoreAppLicense is inactive, expired, or in trial mode, or
      - the active package family does not match ``expected_package_family`` (when provided).
    """
    if _get_win32_package_full_name() is None:
        return None

    actual_family = get_current_package_family_name()
    if expected_package_family and actual_family:
        if actual_family.strip().lower() != expected_package_family.strip().lower():
            return None

    try:
        import asyncio
        from winrt.windows.services.store import StoreContext  # type: ignore[import-not-found]
    except Exception:
        return None

    try:
        ctx = StoreContext.get_default()
        if ctx is None:
            return None

        async def _fetch() -> Any:
            return await ctx.get_app_license_async()

        app_license = asyncio.run(_fetch())
    except Exception:
        return None

    if app_license is None:
        return None

    is_active = bool(getattr(app_license, "is_active", False))
    is_trial = bool(getattr(app_license, "is_trial", True))
    if not is_active or is_trial:
        return None

    exp_dt = getattr(app_license, "expiration_date", None)
    exp_str: str | None = None
    if isinstance(exp_dt, datetime):
        exp_utc = exp_dt.astimezone(timezone.utc) if exp_dt.tzinfo else exp_dt.replace(tzinfo=timezone.utc)
        if exp_utc < datetime.now(timezone.utc) - timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS):
            return None
        exp_str = _format_utc(exp_utc)

    return SuiteLicenseClaims(
        mode="licensed",
        tier="store",
        holder="Microsoft Store License",
        seats=1,
        expires_at=exp_str,
        max_batch_files=None,
        algorithm="windows-store-context",
    )


def msix_store_claims(
    *,
    expected_package_family: str | None = None,
) -> SuiteLicenseClaims:
    """Return paid Store claims ONLY after authenticated Windows StoreContext verification.

    Never grants paid access based on MSIX packaging alone or unverified environment variables.
    """
    verified = verify_windows_store_entitlement(expected_package_family=expected_package_family)
    if verified is not None:
        return verified
    raise SuiteLicenseError(
        "store_entitlement_unverified",
        "Microsoft Store purchase could not be verified via Windows StoreContext.",
    )


def trial_claims() -> SuiteLicenseClaims:
    """Return default evaluation claims when no offline key is activated."""
    return SuiteLicenseClaims(
        mode="trial",
        tier="trial",
        holder="Evaluation User",
        seats=1,
        max_batch_files=TRIAL_MAX_BATCH_FILES,
        algorithm="none",
    )


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    if not text or not isinstance(text, str) or any(ch.isspace() for ch in text):
        raise SuiteLicenseError("license_malformed", "Empty or invalid base64url segment.")
    padding = "=" * ((4 - len(text) % 4) % 4)
    try:
        return base64.urlsafe_b64decode((text + padding).encode("ascii"))
    except Exception as exc:
        raise SuiteLicenseError("license_malformed", f"Invalid base64url encoding: {exc}") from exc


def _parse_iso8601_utc(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise SuiteLicenseError("license_malformed", f"Missing or invalid timestamp field '{field_name}'.")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise SuiteLicenseError("license_malformed", f"Invalid ISO-8601 timestamp in '{field_name}'.") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_keypair() -> tuple[bytes, bytes]:
    """Generate a fresh Ed25519 signing keypair as (private_pem, public_pem)."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv_pem, pub_pem


def export_public_key_b64url(public_key_pem: bytes) -> str:
    """Export an Ed25519 SPKI PEM public key to compact 32-byte base64url."""
    pub = serialization.load_pem_public_key(public_key_pem)
    if not isinstance(pub, Ed25519PublicKey):
        raise SuiteLicenseError("license_key_error", "Public key is not an Ed25519 key.")
    raw = pub.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    return _b64url_encode(raw)


def _load_public_key(public_key: bytes | str | None) -> Ed25519PublicKey:
    source: bytes | str
    if public_key is None:
        if getattr(sys, "frozen", False):
            # Compiled production binaries ALWAYS fail closed to the pinned VergeDocs Ed25519 key.
            source = DEFAULT_PUBLIC_KEY_B64
        else:
            env_key = os.environ.get(ENV_PUBLIC_KEY, "").strip()
            source = env_key or DEFAULT_PUBLIC_KEY_B64
    else:
        source = public_key

    if isinstance(source, bytes):
        text_try = source.strip()
        if b"-----BEGIN" in text_try:
            loaded = serialization.load_pem_public_key(text_try)
            if not isinstance(loaded, Ed25519PublicKey):
                raise SuiteLicenseError("license_key_error", "PEM public key is not Ed25519.")
            return loaded
        if len(text_try) == 32:
            return Ed25519PublicKey.from_public_bytes(text_try)
        raw = _b64url_decode(text_try.decode("ascii"))
        return Ed25519PublicKey.from_public_bytes(raw)

    stripped = source.strip()
    if "-----BEGIN" in stripped:
        loaded = serialization.load_pem_public_key(stripped.encode("utf-8"))
        if not isinstance(loaded, Ed25519PublicKey):
            raise SuiteLicenseError("license_key_error", "PEM public key is not Ed25519.")
        return loaded
    raw = _b64url_decode(stripped)
    if len(raw) != 32:
        raise SuiteLicenseError("license_key_error", "Ed25519 public key must be 32 bytes.")
    return Ed25519PublicKey.from_public_bytes(raw)


def issue_license(
    private_key_pem: bytes,
    *,
    holder: str,
    email: str = "",
    tier: str = "solo",
    seats: int | None = None,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    license_id: str | None = None,
) -> str:
    """Issue a signed offline VergeDocs Suite license token (vd_suite_v1.<payload>.<sig>)."""
    norm_tier = tier.strip().lower()
    if norm_tier not in VALID_TIERS:
        raise SuiteLicenseError("license_invalid_tier", f"Unsupported VergeDocs Suite tier: {tier!r}")
    if not holder.strip():
        raise SuiteLicenseError("license_invalid_holder", "License holder name is required.")

    priv = serialization.load_pem_private_key(private_key_pem, password=None)
    if not isinstance(priv, Ed25519PrivateKey):
        raise SuiteLicenseError("license_key_error", "Private key is not an Ed25519 key.")

    issued_dt = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    default_seats = int(TIER_CATALOG[norm_tier]["default_seats"])
    if seats is None:
        resolved_seats = default_seats
    else:
        if isinstance(seats, bool) or not isinstance(seats, int) or seats < 1:
            raise SuiteLicenseError("license_malformed", "License 'seats' must be a positive integer.")
        resolved_seats = seats

    payload: dict[str, Any] = {
        "product": PRODUCT_ID,
        "license_id": license_id or f"VD-SUITE-{issued_dt.strftime('%Y%m%d%H%M%S')}",
        "holder": holder.strip(),
        "email": email.strip(),
        "tier": norm_tier,
        "seats": resolved_seats,
        "issued_at": _format_utc(issued_dt),
        "expires_at": _format_utc(expires_at) if expires_at is not None else None,
    }
    payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    sig_b64 = _b64url_encode(priv.sign(signing_input))
    return f"{TOKEN_PREFIX}.{payload_b64}.{sig_b64}"


def verify_license(
    token: str,
    public_key: bytes | str | None = None,
    *,
    now: datetime | None = None,
) -> SuiteLicenseClaims:
    """Verify an offline VergeDocs Suite Ed25519 license key with zero network calls."""
    if not isinstance(token, str) or not token.strip():
        raise SuiteLicenseError("license_malformed", "License token is empty.")

    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise SuiteLicenseError(
            "license_malformed",
            f"Invalid VergeDocs Suite license format (expected '{TOKEN_PREFIX}.<payload>.<sig>').",
        )

    payload_b64, sig_b64 = parts[1], parts[2]
    payload_bytes = _b64url_decode(payload_b64)
    sig_bytes = _b64url_decode(sig_b64)
    if len(sig_bytes) != 64:
        raise SuiteLicenseError("license_invalid_signature", "Ed25519 signature must be 64 bytes.")

    pub = _load_public_key(public_key)
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")
    try:
        pub.verify(sig_bytes, signing_input)
    except InvalidSignature as exc:
        raise SuiteLicenseError("license_invalid_signature", "License signature verification failed.") from exc

    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SuiteLicenseError("license_malformed", f"Corrupt license payload JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise SuiteLicenseError("license_malformed", "License payload must be a JSON object.")

    product = str(payload.get("product", "")).strip()
    if product != PRODUCT_ID:
        raise SuiteLicenseError(
            "license_wrong_product",
            f"License is scoped to {product!r}, expected {PRODUCT_ID!r}.",
        )

    tier = str(payload.get("tier", "")).strip().lower()
    if tier not in VALID_TIERS:
        raise SuiteLicenseError("license_invalid_tier", f"Unsupported tier {tier!r} in license payload.")

    holder = str(payload.get("holder", "")).strip()
    if not holder:
        raise SuiteLicenseError("license_malformed", "License payload missing 'holder'.")

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    issued_dt = _parse_iso8601_utc(payload.get("issued_at"), "issued_at")
    if current + timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS) < issued_dt:
        raise SuiteLicenseError(
            "license_not_yet_valid",
            f"License is not valid until {_format_utc(issued_dt)}.",
        )

    expires_raw = payload.get("expires_at")
    expires_str: str | None = None
    if expires_raw is not None and str(expires_raw).strip():
        expires_dt = _parse_iso8601_utc(expires_raw, "expires_at")
        expires_str = _format_utc(expires_dt)
        if current - timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS) > expires_dt:
            raise SuiteLicenseError("license_expired", f"License expired on {expires_str}.")

    raw_seats = payload.get("seats", TIER_CATALOG[tier]["default_seats"])
    if isinstance(raw_seats, bool) or not isinstance(raw_seats, int) or raw_seats < 1:
        raise SuiteLicenseError("license_malformed", "License payload 'seats' must be a positive integer.")
    seats = raw_seats
    return SuiteLicenseClaims(
        mode="licensed",
        tier=tier,
        holder=holder,
        email=str(payload.get("email", "")).strip(),
        license_id=str(payload.get("license_id", "")).strip(),
        seats=seats,
        issued_at=_format_utc(issued_dt),
        expires_at=expires_str,
        max_batch_files=None,
        algorithm="ed25519",
        extra={
            k: v
            for k, v in payload.items()
            if k not in {"product", "license_id", "holder", "email", "tier", "seats", "issued_at", "expires_at"}
        },
    )


def default_license_store_path() -> Path:
    """Return the local user-profile path for persisting an activated offline key."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "VergeDocs" / "suite.lic"


class SuiteLicenseGate:
    """Manages offline VergeDocs Suite license verification and optional local persistence."""

    def __init__(
        self,
        *,
        license_token: str | None = None,
        public_key: bytes | str | None = None,
        store_path: Path | None = None,
        use_stored_license: bool = False,
    ) -> None:
        self._public_key = public_key
        self._store_path = store_path or default_license_store_path()
        self._use_stored = use_stored_license
        self._explicit_token = self._resolve_token_input(license_token)

    @staticmethod
    def _resolve_token_input(raw: str | None) -> str | None:
        if raw is None:
            return None
        stripped = raw.strip()
        if not stripped:
            return None
        if stripped.startswith(f"{TOKEN_PREFIX}."):
            return stripped
        try:
            candidate = Path(stripped)
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8").strip()
        except OSError:
            pass
        return stripped

    def get_claims(self, *, now: datetime | None = None) -> SuiteLicenseClaims:
        token = self._explicit_token
        if token is not None:
            return verify_license(token, public_key=self._public_key, now=now)

        store_claims = verify_windows_store_entitlement()
        if store_claims is not None:
            return store_claims

        env_tok = os.environ.get(ENV_LICENSE_KEY, "").strip()
        if env_tok:
            token = self._resolve_token_input(env_tok)
        if token is None and self._use_stored and self._store_path.is_file():
            stored = self._store_path.read_text(encoding="utf-8").strip()
            if stored:
                token = stored

        if token is None:
            return trial_claims()
        return verify_license(token, public_key=self._public_key, now=now)

    def activate_token(
        self,
        token_or_path: str,
        *,
        persist: bool = True,
        now: datetime | None = None,
    ) -> SuiteLicenseClaims:
        resolved = self._resolve_token_input(token_or_path)
        if not resolved:
            raise SuiteLicenseError("license_malformed", "License token is required.")
        claims = verify_license(resolved, public_key=self._public_key, now=now)
        self._explicit_token = resolved
        if persist:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            self._store_path.write_text(resolved + "\n", encoding="utf-8")
        return claims

    def clear_stored_license(self) -> None:
        self._explicit_token = None
        if self._store_path.is_file():
            self._store_path.unlink()


def activate_license(
    token: str,
    *,
    public_key: bytes | str | None = None,
    store_path: Path | None = None,
    persist: bool = False,
    now: datetime | None = None,
) -> SuiteLicenseClaims:
    """Convenience helper to validate (and optionally persist) an offline Suite license key."""
    gate = SuiteLicenseGate(public_key=public_key, store_path=store_path, use_stored_license=persist)
    return gate.activate_token(token, persist=persist, now=now)
