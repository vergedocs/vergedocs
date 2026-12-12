"""VergeDocs Publisher Rescue — Offline Ed25519 License Verifier & Gate.

100% offline cryptographic license verification with zero outbound network calls.

Token format:
    vd_pub_v1.<base64url_payload>.<base64url_ed25519_sig>

Payload schema:
    {
        "product": "publisher-rescue",
        "license_id": "VD-PUB-2026-0001",
        "holder": "Acme Municipal Communications",
        "email": "ops@acme.example",
        "tier": "solo" | "team" | "agency",
        "seats": 1 | 5 | 0,               # 0 = unlimited org-wide seats
        "issued_at": "2026-10-01T00:00:00Z",
        "expires_at": null | "2027-10-01T00:00:00Z"
    }

Licensing policy:
    - Free Trial (unlicensed):
        * Up to 3 .pub files converted per batch
        * PDF output only
        * Single-format trial runs (DOCX/PPTX and unattended multi-format CLI batch require a license)
    - Licensed (Solo $49 / Team $149 / Agency $299):
        * Unlimited bulk folder conversions
        * PDF, DOCX, and PPTX targets
        * Full CLI batch automation

Copyright (c) 2026 VergeDocs — https://vergedocs.com/tools/publisher-rescue/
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
from typing import Any, Iterable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

TOKEN_PREFIX = "vd_pub_v1"
PRODUCT_ID = "publisher-rescue"
CLOCK_SKEW_TOLERANCE_SECONDS = 300

TRIAL_MAX_FILES = 3
TRIAL_ALLOWED_FORMATS: tuple[str, ...] = ("pdf",)
LICENSED_ALLOWED_FORMATS: tuple[str, ...] = ("pdf", "docx", "pptx")

TIER_CATALOG: dict[str, dict[str, Any]] = {
    "solo": {
        "label": "Solo",
        "price_usd": 49,
        "default_seats": 1,
        "description": "1 workstation, unlimited offline PDF/DOCX/PPTX bulk conversion.",
    },
    "team": {
        "label": "Team",
        "price_usd": 149,
        "default_seats": 5,
        "description": "Up to 5 workstations, GUI + CLI bulk folder runner.",
    },
    "agency": {
        "label": "Agency",
        "price_usd": 299,
        "default_seats": 0,  # 0 denotes unlimited seats across one organization
        "description": "Unlimited workstations across one organization, unattended CLI batch.",
    },
}

VALID_TIERS: frozenset[str] = frozenset(TIER_CATALOG.keys())

# Production Ed25519 public verification key (raw 32-byte base64url).
# Never embed a private signing key in shipped binaries.
DEFAULT_PUBLIC_KEY_B64 = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

# UI-only packaging hint (NEVER grants paid entitlement; disabled in frozen/release builds)
ENV_MSIX_STORE = "VERGEDOCS_MSIX_STORE"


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
    installation stays in Free Trial mode until an authenticated Windows Store purchase is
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


def verify_windows_store_entitlement(
    *,
    expected_package_family: str | None = None,
) -> LicenseClaims | None:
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

    return LicenseClaims(
        mode="licensed",
        tier="store",
        holder="Microsoft Store License",
        seats=1,
        expires_at=exp_str,
        max_files=None,
        allowed_formats=LICENSED_ALLOWED_FORMATS,
        cli_batch_enabled=True,
        algorithm="windows-store-context",
    )


class LicenseError(Exception):
    """Raised when an offline license token is malformed, invalid, expired, or insufficient."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class LicenseClaims:
    """Validated runtime capabilities for either Free Trial or a Licensed tier."""

    mode: str  # "trial" | "licensed"
    tier: str  # "trial" | "solo" | "team" | "agency"
    holder: str
    email: str = ""
    license_id: str = ""
    seats: int = 1
    issued_at: str = ""
    expires_at: str | None = None
    max_files: int | None = TRIAL_MAX_FILES
    allowed_formats: tuple[str, ...] = TRIAL_ALLOWED_FORMATS
    cli_batch_enabled: bool = False
    algorithm: str = "ed25519"
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_licensed(self) -> bool:
        return self.mode == "licensed"

    @property
    def is_perpetual(self) -> bool:
        return self.is_licensed and self.expires_at is None

    @property
    def tier_label(self) -> str:
        if self.tier == "store":
            return "Microsoft Store"
        if self.tier in TIER_CATALOG:
            return str(TIER_CATALOG[self.tier]["label"])
        return "Free Trial"

    def can_convert_format(self, fmt: str) -> bool:
        return fmt.strip().lower() in self.allowed_formats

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
            "max_files": self.max_files,
            "allowed_formats": list(self.allowed_formats),
            "cli_batch_enabled": self.cli_batch_enabled,
            "algorithm": self.algorithm,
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
    """Load an Ed25519 private key from PEM bytes/str or raw base64url 32-byte seed."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if raw.startswith(b"-----BEGIN"):
        try:
            key = serialization.load_pem_private_key(raw, password=None)
        except Exception as exc:
            raise LicenseError("key_invalid", f"Unable to load PEM private key: {exc}") from exc
        if not isinstance(key, Ed25519PrivateKey):
            raise LicenseError("key_invalid", "Private key must be an Ed25519 key.")
        return key
    seed = _b64url_decode(raw.decode("ascii"))
    if len(seed) != 32:
        raise LicenseError("key_invalid", "Raw Ed25519 private key must be exactly 32 bytes.")
    return Ed25519PrivateKey.from_private_bytes(seed)


def load_public_key(key_input: bytes | str) -> Ed25519PublicKey:
    """Load an Ed25519 public key from PEM bytes/str or raw base64url 32-byte key."""
    raw = key_input.encode("utf-8") if isinstance(key_input, str) else key_input
    raw = raw.strip()
    if raw.startswith(b"-----BEGIN"):
        try:
            key = serialization.load_pem_public_key(raw)
        except Exception as exc:
            raise LicenseError("key_invalid", f"Unable to load PEM public key: {exc}") from exc
        if not isinstance(key, Ed25519PublicKey):
            raise LicenseError("key_invalid", "Public key must be an Ed25519 key.")
        return key
    key_bytes = _b64url_decode(raw.decode("ascii"))
    if len(key_bytes) != 32:
        raise LicenseError("key_invalid", "Raw Ed25519 public key must be exactly 32 bytes.")
    return Ed25519PublicKey.from_public_bytes(key_bytes)


def export_public_key_b64url(public_key_input: bytes | str) -> str:
    """Export an Ed25519 public key in compact base64url raw 32-byte format."""
    key = load_public_key(public_key_input)
    raw = key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return _b64url_encode(raw)


def issue_license(
    private_key_input: bytes | str,
    *,
    holder: str,
    tier: str = "solo",
    email: str = "",
    license_id: str = "",
    seats: int | None = None,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    days_valid: int | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Create and sign a VergeDocs Publisher Rescue offline Ed25519 license token.

    If neither ``expires_at`` nor ``days_valid`` is supplied, the issued license
    is perpetual (``expires_at: null``), matching our one-time desktop licenses.
    """
    if not holder or not holder.strip():
        raise ValueError("holder must be a non-empty string")
    normalized_tier = tier.strip().lower()
    if normalized_tier not in VALID_TIERS:
        raise ValueError(f"tier must be one of {sorted(VALID_TIERS)}, got {tier!r}")

    resolved_seats = (
        TIER_CATALOG[normalized_tier]["default_seats"]
        if seats is None
        else int(seats)
    )
    if resolved_seats < 0:
        raise ValueError("seats must be >= 0 (0 indicates unlimited org-wide seats)")

    now = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if expires_at is not None and days_valid is not None:
        raise ValueError("Specify either expires_at or days_valid, not both")

    exp_str: str | None = None
    if expires_at is not None:
        exp_dt = expires_at.astimezone(timezone.utc)
        if exp_dt <= now:
            raise ValueError("expires_at must be strictly after issued_at")
        exp_str = _format_utc(exp_dt)
    elif days_valid is not None:
        if days_valid <= 0:
            raise ValueError("days_valid must be a positive integer")
        exp_str = _format_utc(now + timedelta(days=days_valid))

    payload: dict[str, Any] = {
        "product": PRODUCT_ID,
        "license_id": license_id.strip() or f"VD-PUB-{now.strftime('%Y%m%d%H%M%S')}",
        "holder": holder.strip(),
        "email": email.strip(),
        "tier": normalized_tier,
        "seats": resolved_seats,
        "issued_at": _format_utc(now),
        "expires_at": exp_str,
    }
    if extra_claims:
        for k, v in extra_claims.items():
            if k not in payload:
                payload[k] = v

    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_b64 = _b64url_encode(canonical_json)
    signing_input = f"{TOKEN_PREFIX}.{payload_b64}".encode("ascii")

    key = load_private_key(private_key_input)
    signature = key.sign(signing_input)
    sig_b64 = _b64url_encode(signature)
    return f"{TOKEN_PREFIX}.{payload_b64}.{sig_b64}"


def verify_license(
    token: str,
    public_key_input: bytes | str,
    *,
    now: datetime | None = None,
) -> LicenseClaims:
    """Verify an offline VergeDocs Publisher Rescue Ed25519 license token.

    Performs zero network calls. Raises ``LicenseError`` on any signature,
    format, product-scope, or expiration failure.
    """
    if not isinstance(token, str) or not token.strip():
        raise LicenseError("license_missing", "No VergeDocs Publisher Rescue license token supplied.")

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
    if len(signature) != 64:
        raise LicenseError("license_invalid_signature", "Invalid Ed25519 signature length.")

    pub_key = load_public_key(DEFAULT_PUBLIC_KEY_B64 if getattr(sys, "frozen", False) else public_key_input)
    try:
        pub_key.verify(signature, signing_input)
    except InvalidSignature as exc:
        raise LicenseError(
            "license_invalid_signature",
            "License cryptographic signature is invalid or token was tampered with.",
        ) from exc

    payload_bytes = _b64url_decode(payload_b64)
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise LicenseError("license_malformed", f"Corrupt license payload JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise LicenseError("license_malformed", "License payload must be a JSON object.")

    product = payload.get("product")
    if product != PRODUCT_ID:
        raise LicenseError(
            "license_wrong_product",
            f"License is not valid for '{PRODUCT_ID}' (found {product!r}).",
        )

    holder = payload.get("holder")
    tier = payload.get("tier")
    seats = payload.get("seats")
    license_id = payload.get("license_id", "")
    email = payload.get("email", "")

    if not isinstance(holder, str) or not holder.strip():
        raise LicenseError("license_malformed", "License missing valid 'holder' claim.")
    if not isinstance(tier, str) or tier.strip().lower() not in VALID_TIERS:
        raise LicenseError(
            "license_malformed",
            f"License tier must be one of {sorted(VALID_TIERS)}.",
        )
    if not isinstance(seats, int) or isinstance(seats, bool) or seats < 0:
        raise LicenseError("license_malformed", "License missing valid non-negative integer 'seats' claim.")
    if not isinstance(license_id, str):
        raise LicenseError("license_malformed", "License 'license_id' must be a string.")
    if not isinstance(email, str):
        raise LicenseError("license_malformed", "License 'email' must be a string.")

    issued_dt = _parse_iso8601_utc(payload.get("issued_at"), "issued_at")
    raw_expires = payload.get("expires_at")
    expires_dt: datetime | None = None
    if raw_expires is not None:
        expires_dt = _parse_iso8601_utc(raw_expires, "expires_at")
        if expires_dt <= issued_dt:
            raise LicenseError("license_malformed", "License 'expires_at' must be after 'issued_at'.")

    check_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if check_now + timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS) < issued_dt:
        raise LicenseError("license_not_yet_valid", "License is not yet valid on this clock.")
    if expires_dt is not None and check_now >= expires_dt:
        raise LicenseError(
            "license_expired",
            "License has expired. Contact support@vergedocs.com to renew.",
        )

    known_keys = {"product", "license_id", "holder", "email", "tier", "seats", "issued_at", "expires_at"}
    extra = {k: v for k, v in payload.items() if k not in known_keys}

    return LicenseClaims(
        mode="licensed",
        tier=tier.strip().lower(),
        holder=holder.strip(),
        email=email.strip(),
        license_id=license_id.strip(),
        seats=seats,
        issued_at=_format_utc(issued_dt),
        expires_at=_format_utc(expires_dt) if expires_dt is not None else None,
        max_files=None,
        allowed_formats=LICENSED_ALLOWED_FORMATS,
        cli_batch_enabled=True,
        algorithm="ed25519",
        extra=extra,
    )


def msix_store_claims(
    *,
    expected_package_family: str | None = None,
) -> LicenseClaims:
    """Return paid Store claims ONLY after authenticated Windows StoreContext verification.

    Never grants paid access based on MSIX packaging alone or unverified environment variables.
    """
    verified = verify_windows_store_entitlement(expected_package_family=expected_package_family)
    if verified is not None:
        return verified
    raise LicenseError(
        "store_entitlement_unverified",
        "Microsoft Store purchase could not be verified via Windows StoreContext.",
    )


def trial_claims() -> LicenseClaims:
    """Return the default Free Trial capability claims (3 .pub files -> PDF)."""
    return LicenseClaims(
        mode="trial",
        tier="trial",
        holder="Free Trial (Unlicensed)",
        seats=1,
        max_files=TRIAL_MAX_FILES,
        allowed_formats=TRIAL_ALLOWED_FORMATS,
        cli_batch_enabled=False,
        algorithm="none",
    )


def default_license_store_path() -> Path:
    """Return the local offline path where the desktop UI stores an activated key."""
    if sys.platform == "win32" or os.name == "nt":
        local_appdata = os.environ.get("LOCALAPPDATA")
        base = Path(local_appdata) if local_appdata else (Path.home() / "AppData" / "Local")
        return base / "VergeDocs" / "publisher-rescue.lic"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "VergeDocs" / "publisher-rescue.lic"


class LicenseGate:
    """Offline runtime license gate enforcing trial vs Solo/Team/Agency rules."""

    def __init__(
        self,
        *,
        license_token: str | None = None,
        license_file: str | Path | None = None,
        public_key: bytes | str | None = None,
        public_key_file: str | Path | None = None,
        store_path: str | Path | None = None,
        use_stored_license: bool = False,
    ) -> None:
        self._store_path = Path(store_path) if store_path is not None else default_license_store_path()
        self._public_key = self._resolve_public_key(public_key, public_key_file)
        self._token = self._resolve_token(
            license_token=license_token,
            license_file=license_file,
            use_stored_license=use_stored_license,
        )

    @property
    def has_token(self) -> bool:
        return bool(self._token)

    @property
    def store_path(self) -> Path:
        return self._store_path

    def _resolve_token(
        self,
        *,
        license_token: str | None,
        license_file: str | Path | None,
        use_stored_license: bool,
    ) -> str | None:
        if license_token is not None and license_token.strip():
            candidate = license_token.strip()
            # Support passing either a raw token or a path to a .key/.lic file
            if not candidate.startswith(f"{TOKEN_PREFIX}.") and Path(candidate).is_file():
                return Path(candidate).read_text(encoding="utf-8").strip()
            return candidate

        if license_file is not None:
            path = Path(license_file)
            if not path.is_file():
                raise LicenseError("license_file_missing", f"License file not found: {path}")
            return path.read_text(encoding="utf-8").strip()

        if not getattr(sys, "frozen", False):
            env_token = os.environ.get("VERGEDOCS_PUB_LICENSE_KEY")
            if env_token and env_token.strip():
                return env_token.strip()

            env_file = os.environ.get("VERGEDOCS_PUB_LICENSE_FILE")
            if env_file and env_file.strip():
                path = Path(env_file.strip())
                if not path.is_file():
                    raise LicenseError("license_file_missing", f"License file not found: {path}")
                return path.read_text(encoding="utf-8").strip()

        if use_stored_license and self._store_path.is_file():
            stored = self._store_path.read_text(encoding="utf-8").strip()
            if stored:
                return stored

        return None

    @staticmethod
    def _resolve_public_key(
        public_key: bytes | str | None,
        public_key_file: str | Path | None,
    ) -> bytes | str:
        if getattr(sys, "frozen", False):
            # Compiled production binaries ALWAYS fail closed to the pinned VergeDocs Ed25519 key.
            return DEFAULT_PUBLIC_KEY_B64
        if public_key is not None:
            return public_key
        if public_key_file is not None:
            path = Path(public_key_file)
            if not path.is_file():
                raise LicenseError("public_key_missing", f"Public key file not found: {path}")
            return path.read_bytes()
        env_pk = os.environ.get("VERGEDOCS_PUB_PUBLIC_KEY")
        if env_pk and env_pk.strip():
            return env_pk.strip()
        env_pk_file = os.environ.get("VERGEDOCS_PUB_PUBLIC_KEY_FILE")
        if env_pk_file and env_pk_file.strip():
            path = Path(env_pk_file.strip())
            if not path.is_file():
                raise LicenseError("public_key_missing", f"Public key file not found: {path}")
            return path.read_bytes()
        return DEFAULT_PUBLIC_KEY_B64

    def get_claims(self, *, now: datetime | None = None) -> LicenseClaims:
        """Return validated licensed claims, or Free Trial claims when no verified entitlement exists.

        Inside a real Windows MSIX package with an active, non-trial Microsoft Store purchase
        verified via ``verify_windows_store_entitlement()``, paid features unlock automatically.
        Packaging flags or environment variables alone NEVER grant paid claims.

        When a token IS supplied, invalid/tampered/expired tokens ALWAYS raise ``LicenseError``
        rather than silently downgrading to trial mode.
        """
        if self._token:
            return verify_license(self._token, self._public_key, now=now)
        store_claims = verify_windows_store_entitlement()
        if store_claims is not None:
            return store_claims
        return trial_claims()

    def activate_token(
        self,
        token: str,
        *,
        persist: bool = True,
        now: datetime | None = None,
    ) -> LicenseClaims:
        """Validate and activate an offline license token, optionally saving locally."""
        claims = verify_license(token, self._public_key, now=now)
        self._token = token.strip()
        if persist:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            self._store_path.write_text(self._token + "\n", encoding="utf-8")
        return claims

    def clear_stored_license(self) -> None:
        """Remove any saved local license file and return to Free Trial mode."""
        self._token = None
        if self._store_path.is_file():
            self._store_path.unlink()

    def validate_formats(
        self,
        formats: Iterable[str],
        *,
        now: datetime | None = None,
    ) -> tuple[LicenseClaims, tuple[str, ...]]:
        """Normalize and authorize requested output formats against active license claims."""
        normalized: list[str] = []
        for raw_fmt in formats:
            fmt = raw_fmt.strip().lower().lstrip(".")
            if fmt not in LICENSED_ALLOWED_FORMATS:
                raise ValueError(
                    f"Unsupported output format {raw_fmt!r}. Supported: {', '.join(LICENSED_ALLOWED_FORMATS)}."
                )
            if fmt not in normalized:
                normalized.append(fmt)
        if not normalized:
            raise ValueError("At least one output format must be specified.")

        claims = self.get_claims(now=now)
        for fmt in normalized:
            if not claims.can_convert_format(fmt):
                raise LicenseError(
                    "license_required_format",
                    (
                        f"Format '{fmt.upper()}' requires a VergeDocs Publisher Rescue license "
                        f"(Solo $49 / Team $149 / Agency $299). Free Trial converts up to "
                        f"{TRIAL_MAX_FILES} .pub files to PDF."
                    ),
                )
        return claims, tuple(normalized)
