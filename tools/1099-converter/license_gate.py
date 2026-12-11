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
VALID_TIERS = frozenset({"standard", "firm"})

# Embedded VergeDocs 1099 Converter offline Ed25519 public key (raw 32 bytes, base64url).
# Never embed a private key in client distributions.
DEFAULT_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

ENV_LICENSE_KEY = "VERGEDOCS_1099_LICENSE"
ENV_PUBLIC_KEY = "VERGEDOCS_1099_PUBLIC_KEY"
ENV_MSIX_STORE = "VERGEDOCS_MSIX_STORE"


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


def is_msix_packaged() -> bool:
    """Detect whether the app is running as a paid Microsoft Store MSIX package."""
    if os.environ.get(ENV_MSIX_STORE, "").strip() == "1":
        return True
    if os.name != "nt":
        return False
    try:
        fn = ctypes.windll.kernel32.GetCurrentPackageFullName
        length = ctypes.c_uint32(0)
        rc = fn(ctypes.byref(length), None)
        if rc == 0:
            return True
        # ERROR_INSUFFICIENT_BUFFER (122) means we ARE in a package and length holds required size.
        if rc == 122 and length.value > 0:
            buf = ctypes.create_unicode_buffer(length.value)
            rc2 = fn(ctypes.byref(length), buf)
            return rc2 == 0
    except Exception:
        return False
    return False


def msix_store_status() -> LicenseStatus:
    """Return full unlimited unmasked license status for the Microsoft Store MSIX edition."""
    return LicenseStatus(
        licensed=True,
        mode="licensed",
        tier="store",
        org="Microsoft Store Edition",
        seats=1,
        max_payees=None,
        mask_tins=False,
        batch_enabled=True,
        issued_at=None,
        expires_at=None,
        algorithm="msix-store",
        msix_store=True,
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

    resolved_seats = seats if seats is not None else (5 if norm_tier == "firm" else 1)
    if resolved_seats <= 0:
        raise ValueError("seats must be a positive integer")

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
        "seats": int(resolved_seats),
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


def verify_license(
    token: str,
    public_key_input: bytes | str | None = None,
    *,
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

    resolved_pub_input = (
        public_key_input
        if public_key_input is not None
        else os.environ.get(ENV_PUBLIC_KEY, DEFAULT_PUBLIC_KEY_B64URL)
    )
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

    seats_raw = payload.get("seats", 5 if tier == "firm" else 1)
    if not isinstance(seats_raw, int) or isinstance(seats_raw, bool) or seats_raw <= 0:
        raise LicenseError("license_malformed", "License 'seats' must be a positive integer.")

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
        batch_enabled=(tier == "firm"),
        issued_at=_format_utc(issued_dt),
        expires_at=expires_str,
        algorithm="ed25519",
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
    public_key: bytes | str | None = None,
    force_preview: bool = False,
    now: datetime | None = None,
) -> LicenseStatus:
    """Resolve effective license status cleanly (offline).

    Lookup order when `force_preview` is False:
    1. Explicit `token`
    2. Explicit `license_file`
    3. Microsoft Store MSIX package auto-unlock (`is_msix_packaged()`)
    4. `VERGEDOCS_1099_LICENSE` environment variable
    5. Default local license file (`%LOCALAPPDATA%\\VergeDocs\\1099-converter.lic` on Windows,
       `~/.local/share/vergedocs/1099-converter.lic` on POSIX), falling back to legacy
       `~/.vergedocs/1099-converter.lic` if present.

    Returns Free Preview status (3 payees, masked TINs) if no key is configured.
    Raises `LicenseError` if a key IS supplied but fails verification.
    """
    if force_preview:
        return preview_status()

    candidate: str | None = None
    if token is not None and token.strip():
        candidate = token.strip()
    elif license_file is not None:
        path = Path(license_file)
        if not path.is_file():
            raise LicenseError("license_file_missing", f"License file not found: {path}")
        candidate = path.read_text(encoding="utf-8").strip()
    elif is_msix_packaged():
        return msix_store_status()
    elif os.environ.get(ENV_LICENSE_KEY, "").strip():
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

    return verify_license(candidate, public_key_input=public_key, now=now)
