"""Offline Ed25519 License Gate for VergeDocs 1099 Converter.

100% offline cryptographic verification with zero network phone-home.

Token format:
    vd_1099_v1.<base64url_payload>.<base64url_sig>

Payload schema:
    {
        "product": "1099-converter",
        "org": "<Company or Firm Name>",
        "tier": "standard" | "firm",
        "seats": 1 | 5,
        "issued_at": "<ISO-8601 UTC timestamp>",
        "expires_at": null | "<ISO-8601 UTC timestamp>"
    }

Free Preview Mode (no license key):
    - Parses and reconciles the entire FIRE file accurately (Box 1 / Box 4 tie-out).
    - Caps IRIS CSV export to the first 3 payees with masked TINs.

Licensed Mode (valid Ed25519 signature):
    - Unlocks unlimited payees and unmasked 9-digit TINs in IRIS CSV export.
    - 'firm' tier additionally enables multi-file batch folder conversion.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

TOKEN_PREFIX = "vd_1099_v1"
PRODUCT_ID = "1099-converter"
FREE_PREVIEW_PAYEE_LIMIT = 3
CLOCK_SKEW_TOLERANCE_SECONDS = 300
FIRM_MAX_SEATS = 5
VALID_TIERS = frozenset({"standard", "firm", "store"})

# Embedded VergeDocs 1099 Converter offline Ed25519 public key (raw 32 bytes, base64url).
# Never embed a private key in client distributions.
DEFAULT_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

# Expected Microsoft Store MSIX package family prefix/name for signed offline Store receipts
EXPECTED_MSIX_PACKAGE_FAMILY = "VergeDocs.1099Converter_8wekyb3d8bbwe"

ENV_LICENSE_KEY = "VERGEDOCS_1099_LICENSE"
ENV_PUBLIC_KEY = "VERGEDOCS_1099_PUBLIC_KEY"
# Legacy UI-only packaging hint (NEVER grants paid entitlement; disabled in frozen/release builds)
ENV_MSIX_STORE = "VERGEDOCS_MSIX_STORE"
ENV_STORE_RECEIPT = "VERGEDOCS_1099_STORE_RECEIPT"


class LicenseError(Exception):
    """Raised when a supplied offline license token is malformed, invalid, or expired."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class LicenseStatus:
    """Resolved licensing capabilities for a conversion run."""

    licensed: bool
    mode: str  # "preview" or "licensed"
    tier: str  # "preview", "standard", "firm", or "store"
    org: str
    seats: int
    max_payees: int | None
    mask_tins: bool
    batch_enabled: bool
    issued_at: str | None = None
    expires_at: str | None = None
    algorithm: str = "ed25519"
    msix_store: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "licensed": self.licensed,
            "mode": self.mode,
            "tier": self.tier,
            "org": self.org,
            "seats": self.seats,
            "max_payees": self.max_payees,
            "mask_tins": self.mask_tins,
            "batch_enabled": self.batch_enabled,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "algorithm": self.algorithm,
            "msix_store": self.msix_store,
            "offline": True,
        }


def is_release_build() -> bool:
    """Return True when running inside a frozen PyInstaller executable or real Win32 MSIX package."""
    return bool(getattr(sys, "frozen", False)) or (_get_win32_package_full_name() is not None)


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


def is_msix_packaged() -> bool:
    """Detect whether the app is running inside an MSIX package (for Store UI Policy 10.8 only).

    IMPORTANT: Packaging detection NEVER grants a paid license entitlement. An unpurchased MSIX
    installation retains Free Preview limits (3 rows, masked TINs) until an authenticated
    Windows Store purchase or vendor-signed Ed25519 receipt bound to the package family is verified.
    """
    if _get_win32_package_full_name() is not None:
        return True
    # Dev/pytest-only UI hint for Policy 10.8 rendering tests; strictly disabled in frozen release builds
    # and NEVER consulted for paid entitlement resolution.
    if not getattr(sys, "frozen", False) and "pytest" in sys.modules:
        if os.environ.get(ENV_MSIX_STORE, "").strip() == "1":
            return True
    return False


def get_windows_store_runtime_error() -> str | None:
    """Return a diagnostic message if the WinRT StoreContext runtime cannot be imported, else None."""
    try:
        from winrt.windows.services.store import StoreContext  # type: ignore[import-not-found]

        _ = StoreContext
        return None
    except Exception as exc:
        return (
            "Windows Store entitlement runtime (winrt.windows.services.store) could not be loaded "
            f"({type(exc).__name__}: {exc})."
        )


def verify_windows_store_entitlement(
    *,
    expected_package_family: str | None = None,
) -> LicenseStatus | None:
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

    return LicenseStatus(
        licensed=True,
        mode="licensed",
        tier="store",
        org="Microsoft Store Licensed Edition",
        seats=1,
        max_payees=None,
        mask_tins=False,
        batch_enabled=True,
        issued_at=None,
        expires_at=exp_str,
        algorithm="windows-store-context",
        msix_store=True,
    )


def msix_store_status(
    *,
    verified_store_receipt: str | None = None,
    public_key: bytes | str | None = None,
    expected_package_family: str | None = None,
    now: datetime | None = None,
) -> LicenseStatus:
    """Return paid Store status ONLY after cryptographic or StoreContext purchase verification.

    Never grants paid access based on MSIX packaging alone or unverified environment variables.
    """
    if verified_store_receipt is not None and verified_store_receipt.strip():
        status = verify_license(
            verified_store_receipt,
            public_key_input=public_key,
            expected_package_family=expected_package_family,
            now=now,
        )
        if status.tier != "store":
            raise LicenseError(
                "license_wrong_tier",
                f"Store receipt must carry tier='store' (got {status.tier!r}).",
            )
        return status

    verified = verify_windows_store_entitlement(expected_package_family=expected_package_family)
    if verified is not None:
        return verified

    raise LicenseError(
        "store_entitlement_unverified",
        "Microsoft Store purchase could not be verified via StoreContext or a signed offline Store receipt.",
    )


def preview_status() -> LicenseStatus:
    """Return the default Free Preview status (first 3 payees, masked TINs)."""
    return LicenseStatus(
        licensed=False,
        mode="preview",
        tier="preview",
        org="Free Preview",
        seats=0,
        max_payees=FREE_PREVIEW_PAYEE_LIMIT,
        mask_tins=True,
        batch_enabled=False,
        issued_at=None,
        expires_at=None,
        algorithm="none",
        msix_store=False,
    )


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
    """Load an Ed25519 private key from PEM bytes/str or raw 32-byte base64url seed."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if raw.startswith(b"-----BEGIN"):
        key = serialization.load_pem_private_key(raw, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise LicenseError("key_invalid", "Private key must be an Ed25519 key.")
        return key
    seed = _b64url_decode(raw.decode("ascii"))
    if len(seed) != 32:
        raise LicenseError("key_invalid", "Raw Ed25519 private key must be 32 bytes.")
    return Ed25519PrivateKey.from_private_bytes(seed)


def load_public_key(key_input: bytes | str) -> Ed25519PublicKey:
    """Load an Ed25519 public key from PEM bytes/str or raw 32-byte base64url key."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if raw.startswith(b"-----BEGIN"):
        key = serialization.load_pem_public_key(raw)
        if not isinstance(key, Ed25519PublicKey):
            raise LicenseError("key_invalid", "Public key must be an Ed25519 key.")
        return key
    key_bytes = _b64url_decode(raw.decode("ascii"))
    if len(key_bytes) != 32:
        raise LicenseError("key_invalid", "Raw Ed25519 public key must be 32 bytes.")
    return Ed25519PublicKey.from_public_bytes(key_bytes)


def export_public_key_b64url(public_key_input: bytes | str) -> str:
    """Export an Ed25519 public key as a compact 32-byte base64url string."""
    pub = load_public_key(public_key_input)
    raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return _b64url_encode(raw)


def _validate_seats(tier: str, seats: object) -> int:
    if not isinstance(seats, int) or isinstance(seats, bool) or seats <= 0:
        raise ValueError("seats must be a positive integer")
    if tier == "firm" and seats > FIRM_MAX_SEATS:
        raise ValueError(f"Practice/Firm licenses allow at most {FIRM_MAX_SEATS} seats")
    return seats


def issue_license(
    private_key_input: bytes | str,
    *,
    org: str,
    tier: str = "standard",
    seats: int | None = None,
    days_valid: int | None = None,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Sign an offline VergeDocs 1099 Converter license token (`vd_1099_v1.<payload>.<sig>`)."""
    if not org or not org.strip():
        raise ValueError("org must be a non-empty string")
    norm_tier = tier.strip().lower()
    if norm_tier not in VALID_TIERS:
        raise ValueError(f"tier must be one of {sorted(VALID_TIERS)}")

    if seats is None:
        seats = FIRM_MAX_SEATS if norm_tier == "firm" else 1
    resolved_seats = _validate_seats(norm_tier, seats)

    now = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    exp_str: str | None = None
    if expires_at is not None:
        exp_str = _format_utc(expires_at)
    elif days_valid is not None:
        exp_str = _format_utc(now + timedelta(days=days_valid))

    payload: dict[str, Any] = {
        "product": PRODUCT_ID,
        "org": org.strip(),
        "tier": norm_tier,
        "seats": resolved_seats,
        "issued_at": _format_utc(now),
        "expires_at": exp_str,
    }
    if extra_claims:
        for k, v in extra_claims.items():
            if k not in payload:
                payload[k] = v

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(canonical)
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")

    priv = load_private_key(private_key_input)
    signature = priv.sign(signing_input)
    sig_b64 = _b64url_encode(signature)
    return f"{TOKEN_PREFIX}.{payload_b64}.{sig_b64}"


def issue_store_receipt(
    private_key_input: bytes | str,
    *,
    package_family_name: str = EXPECTED_MSIX_PACKAGE_FAMILY,
    org: str = "Microsoft Store Customer",
    seats: int = 1,
    days_valid: int | None = None,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    store_transaction_id: str | None = None,
) -> str:
    """Issue a vendor-signed Ed25519 offline Store receipt bound to product and MSIX package family."""
    if not package_family_name or not package_family_name.strip():
        raise ValueError("package_family_name must be a non-empty string")
    extra: dict[str, Any] = {"package_family_name": package_family_name.strip()}
    if store_transaction_id:
        extra["store_transaction_id"] = store_transaction_id.strip()
    return issue_license(
        private_key_input,
        org=org,
        tier="store",
        seats=seats,
        days_valid=days_valid,
        issued_at=issued_at,
        expires_at=expires_at,
        extra_claims=extra,
    )


def verify_license(
    token: str,
    public_key_input: bytes | str | None = None,
    *,
    expected_package_family: str | None = None,
    now: datetime | None = None,
) -> LicenseStatus:
    """Verify an offline `vd_1099_v1.<payload>.<sig>` Ed25519 token with zero network calls."""
    if not isinstance(token, str) or not token.strip():
        raise LicenseError("license_missing", "No license key supplied.")

    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise LicenseError(
            "license_malformed",
            f"Invalid license format; expected '{TOKEN_PREFIX}.<payload>.<sig>'.",
        )

    prefix, payload_b64, sig_b64 = parts
    try:
        signing_input = f"{prefix}.{payload_b64}".encode("ascii")
    except UnicodeEncodeError as exc:
        raise LicenseError("license_malformed", "License token contains non-ASCII characters.") from exc
    signature = _b64url_decode(sig_b64)
    if len(signature) != 64:
        raise LicenseError("license_invalid_signature", "Invalid Ed25519 signature length.")

    if public_key_input is not None:
        resolved_pub_input: bytes | str = public_key_input
    elif getattr(sys, "frozen", False):
        # Release builds fail closed to the embedded vendor public key (never honor env key override).
        resolved_pub_input = DEFAULT_PUBLIC_KEY_B64URL
    else:
        resolved_pub_input = os.environ.get(ENV_PUBLIC_KEY, DEFAULT_PUBLIC_KEY_B64URL)
    pub_key = load_public_key(resolved_pub_input)

    try:
        pub_key.verify(signature, signing_input)
    except InvalidSignature as exc:
        raise LicenseError(
            "license_invalid_signature",
            "Offline Ed25519 signature verification failed.",
        ) from exc

    payload_bytes = _b64url_decode(payload_b64)
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise LicenseError("license_malformed", f"Invalid JSON payload: {exc}") from exc

    if not isinstance(payload, dict):
        raise LicenseError("license_malformed", "License payload must be a JSON object.")

    product = str(payload.get("product", "")).strip()
    if product != PRODUCT_ID:
        raise LicenseError(
            "license_wrong_product",
            f"License is for product {product!r}, expected {PRODUCT_ID!r}.",
        )

    org = str(payload.get("org", "")).strip()
    if not org:
        raise LicenseError("license_malformed", "License payload missing 'org'.")

    tier = str(payload.get("tier", "standard")).strip().lower()
    if tier not in VALID_TIERS:
        raise LicenseError("license_malformed", f"Unsupported license tier {tier!r}.")

    is_store_tier = tier == "store"
    if is_store_tier:
        pkg_family = str(payload.get("package_family_name", "")).strip()
        if not pkg_family:
            raise LicenseError(
                "license_missing_package_family",
                "Store receipt payload must be bound to a non-empty 'package_family_name'.",
            )
        runtime_family = get_current_package_family_name()
        required_family = expected_package_family or runtime_family or EXPECTED_MSIX_PACKAGE_FAMILY
        if pkg_family.lower() != required_family.strip().lower():
            raise LicenseError(
                "license_wrong_package_family",
                f"Store receipt package_family_name {pkg_family!r} does not match expected {required_family!r}.",
            )

    try:
        seats_raw = _validate_seats(tier, payload.get("seats", FIRM_MAX_SEATS if tier == "firm" else 1))
    except ValueError as exc:
        raise LicenseError("license_malformed", str(exc)) from exc

    issued_dt = _parse_iso8601_utc(payload.get("issued_at"), "issued_at")
    check_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if issued_dt > check_now + timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS):
        raise LicenseError("license_not_yet_valid", "License issued_at timestamp is in the future.")

    expires_raw = payload.get("expires_at")
    expires_str: str | None = None
    if expires_raw is not None:
        exp_dt = _parse_iso8601_utc(expires_raw, "expires_at")
        if exp_dt < check_now - timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS):
            raise LicenseError("license_expired", f"License expired at {_format_utc(exp_dt)}.")
        expires_str = _format_utc(exp_dt)

    return LicenseStatus(
        licensed=True,
        mode="licensed",
        tier=tier,
        org=org,
        seats=seats_raw,
        max_payees=None,
        mask_tins=False,
        batch_enabled=(tier in {"firm", "store"}),
        issued_at=_format_utc(issued_dt),
        expires_at=expires_str,
        algorithm="ed25519-store-receipt" if is_store_tier else "ed25519",
        msix_store=is_store_tier,
    )


def default_license_file_path() -> Path:
    """Return the platform-native user-local default license file path.

    Windows: ``%LOCALAPPDATA%\\VergeDocs\\1099-converter.lic``
    POSIX:   ``$XDG_DATA_HOME/vergedocs/1099-converter.lic`` (default ``~/.local/share/vergedocs/1099-converter.lic``)
    """
    if sys.platform == "win32" or os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
        return base / "VergeDocs" / "1099-converter.lic"
    xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")
    return base / "vergedocs" / "1099-converter.lic"


def _legacy_license_file_path() -> Path:
    return Path.home() / ".vergedocs" / "1099-converter.lic"


def save_license_key(token: str, path: str | Path | None = None) -> Path:
    """Persist a verified offline Ed25519 license key to the local license file."""
    target = Path(path) if path is not None else default_license_file_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(token.strip() + "\n", encoding="utf-8")
    return target


def clear_saved_license(path: str | Path | None = None) -> None:
    """Remove a persisted local license key file if present."""
    target = Path(path) if path is not None else default_license_file_path()
    try:
        if target.is_file():
            target.unlink()
    except OSError:
        pass


def resolve_license_status(
    *,
    token: str | None = None,
    license_file: str | Path | None = None,
    store_receipt: str | None = None,
    public_key: bytes | str | None = None,
    expected_package_family: str | None = None,
    force_preview: bool = False,
    now: datetime | None = None,
) -> LicenseStatus:
    """Resolve effective license status cleanly (offline, fail-closed).

    Lookup order when ``force_preview`` is False:
    1. Explicit ``token`` (Ed25519-signed license or Store receipt)
    2. Explicit ``store_receipt`` (vendor-signed Ed25519 Store receipt bound to product & package family)
    3. Explicit ``license_file``
    4. Authenticated Windows Store purchase entitlement via ``verify_windows_store_entitlement()``
       (ONLY when running in a real Win32 MSIX package with an active, non-trial Store license —
       NEVER unlocked merely by packaging or an environment flag!)
    5. ``VERGEDOCS_1099_STORE_RECEIPT`` / ``VERGEDOCS_1099_LICENSE`` environment variables (Ed25519 verified)
    6. Default local license file (``%LOCALAPPDATA%\\VergeDocs\\1099-converter.lic`` on Windows,
       ``~/.local/share/vergedocs/1099-converter.lic`` on POSIX), falling back to legacy
       ``~/.vergedocs/1099-converter.lic`` if present.

    Returns Free Preview status (3 payees, masked TINs) if no verified entitlement is found.
    Raises ``LicenseError`` if a key/receipt IS supplied but fails cryptographic verification.
    """
    if force_preview:
        return preview_status()

    candidate: str | None = None
    if token is not None and token.strip():
        candidate = token.strip()
    elif store_receipt is not None and store_receipt.strip():
        return msix_store_status(
            verified_store_receipt=store_receipt,
            public_key=public_key,
            expected_package_family=expected_package_family,
            now=now,
        )
    elif license_file is not None:
        path = Path(license_file)
        if not path.is_file():
            raise LicenseError("license_file_missing", f"License file not found: {path}")
        candidate = path.read_text(encoding="utf-8").strip()
    else:
        store_verified = verify_windows_store_entitlement(expected_package_family=expected_package_family)
        if store_verified is not None:
            return store_verified
        if os.environ.get(ENV_STORE_RECEIPT, "").strip():
            return msix_store_status(
                verified_store_receipt=os.environ[ENV_STORE_RECEIPT].strip(),
                public_key=public_key,
                expected_package_family=expected_package_family,
                now=now,
            )
        if os.environ.get(ENV_LICENSE_KEY, "").strip():
            candidate = os.environ[ENV_LICENSE_KEY].strip()
        else:
            for candidate_path in (default_license_file_path(), _legacy_license_file_path()):
                if candidate_path.is_file():
                    text = candidate_path.read_text(encoding="utf-8").strip()
                    if text:
                        candidate = text
                        break

    if not candidate:
        return preview_status()

    return verify_license(
        candidate,
        public_key_input=public_key,
        expected_package_family=expected_package_family,
        now=now,
    )
