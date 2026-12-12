"""VergeDocs Zero-Touch Billing Webhook Server (Stdlib ThreadingHTTPServer).

Exposes:
  - GET  /health           — Service health, catalog count, public verification key
  - POST /webhooks/stripe  — RFC-compliant Stripe-Signature HMAC-SHA256 verification
                             with 5-minute replay-window tolerance, handling
                             checkout.session.completed and invoice.paid
  - POST /webhooks/gumroad — Gumroad Ping webhook verification (seller_id &/or
                             shared webhook secret), form-urlencoded or JSON

Zero external web framework dependencies. Issues offline Ed25519 license keys
verified identically by every VergeDocs product, persists idempotently in SQLite,
and emails the buyer automatically.

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlparse

from catalog import (
    BRAND_NAME,
    SKUS,
    SkuSpec,
    get_legal_entity,
    get_sku,
    resolve_sku_from_gumroad,
)
from license_issuer import (
    PRODUCTION_PUBLIC_KEY_B64URL,
    IssuedLicense,
    LicenseIssuanceError,
    LicenseIssuer,
    load_private_key_from_env,
    verify_signing_key_matches_manifest,
    verify_token,
)
from mailer import (
    LicenseMailer,
    MailDeliveryError,
    MailerConfig,
    validate_mailer_for_environment,
)
from store import FulfillmentRecord, FulfillmentStore

SERVER_VERSION = "1.0.0"
DEFAULT_STRIPE_TOLERANCE_SECONDS = 300  # 5 minutes
MAX_REQUEST_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB
MAX_CHUNKED_TRAILER_LINES = 64
MAX_SALE_LOCKS = 1024
STRIPE_API_BASE_URL = "https://api.stripe.com/v1"
_STRIPE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,128}$")
_QUERY_SCRUB_RE = re.compile(r"(/[^\s?\"']*)\?[^\s\"']*")
_SECRET_PARAM_SCRUB_RE = re.compile(r"((?:token|secret|key)=)[^\s&\"']+", re.IGNORECASE)


class StripeLookupError(Exception):
    """Raised when authoritative Stripe line-item lookup fails."""


def fetch_stripe_checkout_line_items(
    session_id: str,
    secret_key: str,
    *,
    timeout_seconds: float = 10.0,
) -> list[dict[str, Any]]:
    """Fetch authoritative provider-owned line items from Stripe Checkout Sessions API.

    Calls ``GET https://api.stripe.com/v1/checkout/sessions/{session_id}/line_items``
    with ``expand[]=data.price.product`` over HTTPS only.
    """
    sid = (session_id or "").strip()
    if not sid or not _STRIPE_SESSION_ID_RE.fullmatch(sid):
        raise StripeLookupError(f"Invalid Stripe checkout session_id for lookup: {session_id!r}")
    key = (secret_key or "").strip()
    if not key:
        raise StripeLookupError("STRIPE_SECRET_KEY is not configured for Stripe line_items lookup.")

    url = (
        f"{STRIPE_API_BASE_URL}/checkout/sessions/{quote(sid, safe='')}/line_items"
        "?limit=100&expand[]=data.price.product"
    )
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() != "api.stripe.com":
        raise StripeLookupError(f"Refusing non-Stripe HTTPS lookup URL: {url!r}")

    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": f"VergeDocs-Billing/{SERVER_VERSION}",
        },
    )
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)

    try:
        with opener.open(req, timeout=float(timeout_seconds)) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        raise StripeLookupError(
            f"Stripe line_items lookup HTTP {exc.code} for session {sid}: {err_body}"
        ) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise StripeLookupError(
            f"Stripe line_items network error for session {sid}: {exc}"
        ) from exc

    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise StripeLookupError(
            f"Stripe line_items response was not valid JSON for session {sid}."
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise StripeLookupError(
            f"Stripe line_items response missing 'data' list for session {sid}."
        )
    return [item for item in payload["data"] if isinstance(item, dict)]


class WebhookAuthError(Exception):
    """Raised when a webhook fails cryptographic or secret authentication."""

    def __init__(self, code: str, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


# ---------------------------------------------------------------------------
# Stripe Signature Verification (HMAC-SHA256 + 5-Minute Replay Tolerance)
# ---------------------------------------------------------------------------


def build_stripe_signature_header(
    payload: bytes,
    webhook_secret: str,
    *,
    timestamp: int | None = None,
) -> str:
    """Build a valid Stripe ``Stripe-Signature`` header value (``t=...,v1=...``)."""
    ts = int(time.time()) if timestamp is None else int(timestamp)
    signed_payload = f"{ts}.".encode("ascii") + payload
    sig = hmac.new(
        webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()
    return f"t={ts},v1={sig}"


def verify_stripe_signature(
    payload: bytes,
    sig_header: str | None,
    webhook_secret: str,
    *,
    tolerance_seconds: int = DEFAULT_STRIPE_TOLERANCE_SECONDS,
    now: int | None = None,
) -> int:
    """Verify a Stripe ``Stripe-Signature`` header. Returns verified Unix timestamp.

    Raises ``WebhookAuthError`` (HTTP 400) on missing header, malformed format,
    timestamp outside replay tolerance window, or invalid HMAC-SHA256 signature.
    """
    if not webhook_secret:
        raise WebhookAuthError(
            "stripe_secret_not_configured",
            "Stripe webhook signing secret is not configured.",
            status=HTTPStatus.INTERNAL_SERVER_ERROR,
        )
    if not sig_header or not sig_header.strip():
        raise WebhookAuthError(
            "stripe_signature_missing",
            "Missing Stripe-Signature header.",
            status=HTTPStatus.BAD_REQUEST,
        )

    timestamp_str: str | None = None
    v1_signatures: list[str] = []
    for part in sig_header.split(","):
        piece = part.strip()
        if "=" not in piece:
            continue
        key, val = piece.split("=", 1)
        key = key.strip()
        val = val.strip()
        if key == "t":
            timestamp_str = val
        elif key == "v1" and val:
            v1_signatures.append(val)

    if timestamp_str is None or not v1_signatures:
        raise WebhookAuthError(
            "stripe_signature_malformed",
            "Malformed Stripe-Signature header (missing t or v1).",
            status=HTTPStatus.BAD_REQUEST,
        )

    try:
        ts = int(timestamp_str)
    except ValueError as exc:
        raise WebhookAuthError(
            "stripe_signature_malformed",
            "Invalid timestamp in Stripe-Signature header.",
            status=HTTPStatus.BAD_REQUEST,
        ) from exc

    current_ts = int(time.time()) if now is None else int(now)
    if abs(current_ts - ts) > tolerance_seconds:
        raise WebhookAuthError(
            "stripe_timestamp_out_of_tolerance",
            f"Stripe webhook timestamp outside {tolerance_seconds}s replay tolerance.",
            status=HTTPStatus.BAD_REQUEST,
        )

    signed_payload = f"{ts}.".encode("ascii") + payload
    expected = hmac.new(
        webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()

    if not any(hmac.compare_digest(expected, candidate) for candidate in v1_signatures):
        raise WebhookAuthError(
            "stripe_signature_invalid",
            "Stripe-Signature HMAC-SHA256 verification failed.",
            status=HTTPStatus.BAD_REQUEST,
        )

    return ts


# ---------------------------------------------------------------------------
# Gumroad HMAC-SHA256 Signature Verification
# ---------------------------------------------------------------------------


def build_gumroad_signature_header(
    payload: bytes,
    webhook_secret: str,
    *,
    timestamp: int | None = None,
) -> str:
    """Build an HMAC-SHA256 ``X-Gumroad-Signature`` header.

    If ``timestamp`` is provided, emits ``t=<ts>,v1=<hex>`` over ``<ts>.<payload>``.
    Otherwise emits a raw hex HMAC-SHA256 digest over ``payload``.
    """
    if timestamp is not None:
        ts = int(timestamp)
        signed_payload = f"{ts}.".encode("ascii") + payload
        sig = hmac.new(
            webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()
        return f"t={ts},v1={sig}"
    return hmac.new(webhook_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_gumroad_signature(
    payload: bytes,
    sig_header: str,
    webhook_secret: str,
    *,
    tolerance_seconds: int = DEFAULT_STRIPE_TOLERANCE_SECONDS,
    now: int | None = None,
) -> bool:
    """Verify ``X-Gumroad-Signature`` supporting both ``t=...,v1=...`` and hex digests."""
    if not webhook_secret or not sig_header or not sig_header.strip():
        return False

    header = sig_header.strip()
    if "t=" in header and "v1=" in header:
        timestamp_str: str | None = None
        v1_signatures: list[str] = []
        for part in header.split(","):
            piece = part.strip()
            if "=" not in piece:
                continue
            key, val = piece.split("=", 1)
            key = key.strip()
            val = val.strip()
            if key == "t":
                timestamp_str = val
            elif key == "v1" and val:
                v1_signatures.append(val)
        if timestamp_str is None or not v1_signatures:
            return False
        try:
            ts = int(timestamp_str)
        except ValueError:
            return False
        current_ts = int(time.time()) if now is None else int(now)
        if abs(current_ts - ts) > tolerance_seconds:
            return False
        signed_payload = f"{ts}.".encode("ascii") + payload
        expected = hmac.new(
            webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()
        return any(hmac.compare_digest(expected, cand.lower()) for cand in v1_signatures)

    # Support raw hex digest (optionally prefixed with "sha256=")
    candidate = header
    if candidate.lower().startswith("sha256="):
        candidate = candidate.split("=", 1)[1].strip()
    if not candidate:
        return False
    expected_raw = hmac.new(
        webhook_secret.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected_raw, candidate.lower())


def sanitize_log_text(message: str) -> str:
    """Redact query strings and secret tokens from HTTP log lines."""
    redacted = _QUERY_SCRUB_RE.sub(r"\1?[REDACTED]", message)
    redacted = _SECRET_PARAM_SCRUB_RE.sub(r"\1[REDACTED]", redacted)
    return redacted


# ---------------------------------------------------------------------------
# Billing Application Service (Testable Without Sockets)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BillingConfig:
    """Configuration for the VergeDocs billing webhook service."""

    stripe_webhook_secret: str = ""
    stripe_tolerance_seconds: int = DEFAULT_STRIPE_TOLERANCE_SECONDS
    gumroad_seller_id: str = ""
    gumroad_webhook_secret: str = ""
    admin_token: str = ""
    include_token_in_response: bool = False
    allow_gumroad_test_fulfillment: bool = False
    legal_entity: str = BRAND_NAME
    # Runtime environment & startup safety locks
    environment: str = "test"  # "production" | "staging" | "test"
    allow_dry_run: bool = True
    require_production_key_match: bool = False
    accepted_public_keys: tuple[str, ...] = (PRODUCTION_PUBLIC_KEY_B64URL,)
    # Stripe API secret for authoritative line-item retrieval when webhook lacks expanded line_items
    stripe_secret_key: str = ""
    stripe_api_timeout_seconds: float = 10.0
    # Strict provider-owned line-item enforcement (None => True in production/staging or when API/maps set)
    require_provider_line_items: bool | None = None
    # Optional strict provider-owned price/product ID -> canonical SKU maps
    stripe_price_id_to_sku: dict[str, str] = field(default_factory=dict)
    stripe_product_id_to_sku: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _ReconciliationError:
    """Represents a quarantined price, currency, or provider-entitlement mismatch."""

    reason: str
    detail: str
    sku: str = ""
    buyer_email: str = ""
    sale_id: str = ""
    actual_amount_cents: int | None = None
    raw_amount: str = ""
    expected_amount_cents: int = 0
    currency: str = ""


@dataclass(frozen=True)
class _ExtractedOrder:
    """Validated order fields ready for idempotent license fulfillment."""

    spec: SkuSpec
    buyer_email: str
    buyer_org: str
    sale_id: str
    amount_cents: int
    currency: str
    payment_intent_id: str = ""
    session_id: str = ""
    charge_id: str = ""
    subscription_id: str = ""
    provisioning: dict[str, Any] = field(default_factory=dict)


def _provisioning_fields(obj: dict[str, Any]) -> dict[str, Any]:
    """Read product-specific fields without forwarding arbitrary provider metadata to the token."""
    fields = obj.get("custom_fields")
    if isinstance(fields, list):
        return {
            item["key"]: item["text"].get("value")
            for item in fields
            if isinstance(item, dict) and item.get("key") and isinstance(item.get("text"), dict)
        }
    if isinstance(fields, dict):
        return fields
    return {
        k[len("custom_fields["):-1]: value for k, value in obj.items()
        if k.startswith("custom_fields[") and k.endswith("]")
    }


def _mailveil_claims(fields: dict[str, Any]) -> dict[str, list[str]]:
    keys = ("tenantDomains", "allowedInternalDomains", "assignedSeats", "allowedMailboxes", "assignedSeatHashes")
    normalized = {str(k).lower().replace("_", "").replace(" ", ""): v for k, v in fields.items()}
    claims = {}
    for key in keys:
        value = normalized.get(key.lower())
        if value is None:
            continue
        if isinstance(value, str):
            value = json.loads(value) if value.strip().startswith("[") else re.split(r"[,;\n]", value)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError("Invalid MailVeil provisioning list")
        claims[key] = [item.strip() for item in value if item.strip()]
    if not claims.get("tenantDomains"):
        raise ValueError("Missing tenant domains")
    return claims


class BillingService:
    """Core fulfillment service orchestrating webhooks, Ed25519 issuance, SQLite, and email."""

    def __init__(
        self,
        *,
        issuer: LicenseIssuer,
        store: FulfillmentStore,
        mailer: LicenseMailer,
        config: BillingConfig,
        stripe_line_items_fetcher: Callable[[str], list[dict[str, Any]] | dict[str, Any]] | None = None,
    ) -> None:
        env_norm = (config.environment or "production").strip().lower()
        validate_mailer_for_environment(
            mailer,
            environment=env_norm,
            allow_dry_run=config.allow_dry_run,
        )
        if env_norm == "production" or config.require_production_key_match:
            verify_signing_key_matches_manifest(
                issuer,
                expected_public_keys=config.accepted_public_keys,
            )
        self.issuer = issuer
        self.store = store
        self.mailer = mailer
        self.config = config
        self._stripe_line_items_fetcher = stripe_line_items_fetcher
        self._sale_locks_guard = threading.Lock()
        self._sale_locks: dict[str, threading.Lock] = {}
        self._sale_lock_refs: dict[str, int] = {}

    def _prune_idle_sale_locks_locked(
        self,
        *,
        keep_key: str | None = None,
        keep_keys: set[str] | None = None,
    ) -> None:
        """Evict idle unlocked entries from _sale_locks when above MAX_SALE_LOCKS (caller holds guard)."""
        if len(self._sale_locks) < MAX_SALE_LOCKS:
            return
        protected = set(keep_keys or ())
        if keep_key is not None:
            protected.add(keep_key)
        idle_keys = [
            k
            for k, lk in self._sale_locks.items()
            if k not in protected and self._sale_lock_refs.get(k, 0) <= 0 and not lk.locked()
        ]
        for k in idle_keys:
            self._sale_locks.pop(k, None)
            self._sale_lock_refs.pop(k, None)

    def _get_sale_lock(self, provider: str, sale_id: str, event_id: str) -> threading.Lock:
        lock_key = f"{provider}:{sale_id or event_id}"
        with self._sale_locks_guard:
            self._prune_idle_sale_locks_locked(keep_key=lock_key)
            lock = self._sale_locks.get(lock_key)
            if lock is None:
                lock = threading.Lock()
                self._sale_locks[lock_key] = lock
            return lock

    @contextmanager
    def _acquire_sale_lock(self, provider: str, sale_id: str, event_id: str):
        """Acquire both event_id and sale_id locks in canonical sorted order (deadlock-free)."""
        raw_keys: set[str] = set()
        if event_id:
            raw_keys.add(f"{provider}:evt:{event_id}")
        if sale_id:
            raw_keys.add(f"{provider}:sale:{sale_id}")
        if not raw_keys:
            raw_keys.add(f"{provider}:anon")
        lock_keys = sorted(raw_keys)

        locks: list[tuple[str, threading.Lock]] = []
        with self._sale_locks_guard:
            self._prune_idle_sale_locks_locked(keep_keys=raw_keys)
            for lock_key in lock_keys:
                lock = self._sale_locks.get(lock_key)
                if lock is None:
                    lock = threading.Lock()
                    self._sale_locks[lock_key] = lock
                self._sale_lock_refs[lock_key] = self._sale_lock_refs.get(lock_key, 0) + 1
                locks.append((lock_key, lock))

        acquired: list[threading.Lock] = []
        try:
            for _lock_key, lock in locks:
                lock.acquire()
                acquired.append(lock)
            yield acquired[0]
        finally:
            for lock in reversed(acquired):
                lock.release()
            with self._sale_locks_guard:
                for lock_key, lock in locks:
                    remaining = self._sale_lock_refs.get(lock_key, 1) - 1
                    if remaining <= 0:
                        self._sale_lock_refs.pop(lock_key, None)
                        if len(self._sale_locks) > MAX_SALE_LOCKS and not lock.locked():
                            self._sale_locks.pop(lock_key, None)
                    else:
                        self._sale_lock_refs[lock_key] = remaining

    def health(self, *, authenticated: bool = False) -> dict[str, Any]:
        if not authenticated:
            return {"status": "ok"}
        return {
            "status": "ok",
            "ok": True,
            "service": "vergedocs-billing",
            "version": SERVER_VERSION,
            "environment": self.config.environment,
            "legal_entity": self.config.legal_entity,
            "catalog_skus": len(SKUS),
            "public_key_b64url": self.issuer.public_key_b64url,
            "signing_key_verified": self.issuer.public_key_b64url in set(self.config.accepted_public_keys),
            "mail_provider": self.mailer.provider,
            "dry_run_mailer": bool(getattr(self.mailer, "is_dry_run", False)),
            "fulfillments_count": self.store.count_fulfillments(),
        }

    # --- Quarantine Helper ---

    def _quarantine_order(
        self,
        *,
        provider: str,
        event_id: str,
        event_type: str,
        err: _ReconciliationError,
    ) -> tuple[int, dict[str, Any]]:
        anomaly = self.store.record_review_anomaly(
            provider=provider,
            event_id=event_id,
            sale_id=err.sale_id,
            sku=err.sku,
            buyer_email=err.buyer_email,
            actual_amount_cents=err.actual_amount_cents,
            raw_amount=err.raw_amount,
            expected_amount_cents=err.expected_amount_cents,
            currency=err.currency,
            reason=err.reason,
            detail=err.detail,
            status="needs_review",
        )
        self.store.log_audit(
            provider=provider,
            event_id=event_id,
            event_type=event_type,
            status="quarantined",
            detail=f"{err.reason}: {err.detail}",
        )
        return int(HTTPStatus.UNPROCESSABLE_ENTITY), {
            "ok": False,
            "quarantined": True,
            "status": anomaly.status,
            "anomaly_id": anomaly.id,
            "error": err.reason,
            "message": err.detail,
            "sku": err.sku,
            "actual_amount_cents": err.actual_amount_cents,
            "expected_amount_cents": err.expected_amount_cents,
            "currency": err.currency,
        }

    # --- Stripe Event Parsing & Fulfillment ---

    _SUPPORTED_STRIPE_EVENTS: frozenset[str] = frozenset(
        {
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded",
            "checkout.session.async_payment_failed",
            "invoice.paid",
            "charge.refunded",
            "charge.dispute.created",
            "charge.dispute.closed",
        }
    )

    def handle_stripe_webhook(
        self,
        raw_body: bytes,
        sig_header: str | None,
        *,
        now: int | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Authenticate and process a Stripe webhook payload."""
        try:
            verify_stripe_signature(
                raw_body,
                sig_header,
                self.config.stripe_webhook_secret,
                tolerance_seconds=self.config.stripe_tolerance_seconds,
                now=now,
            )
        except WebhookAuthError as exc:
            self.store.log_audit(
                provider="stripe",
                event_id="",
                event_type="auth_failed",
                status="rejected",
                detail=exc.code,
            )
            return int(exc.status), {"ok": False, "error": exc.code, "message": exc.message}

        try:
            event = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return int(HTTPStatus.BAD_REQUEST), {
                "ok": False,
                "error": "invalid_json",
                "message": "Webhook body must be valid JSON.",
            }

        if not isinstance(event, dict):
            return int(HTTPStatus.BAD_REQUEST), {
                "ok": False,
                "error": "invalid_payload",
                "message": "Webhook JSON must be an object.",
            }

        event_id = str(event.get("id", "")).strip()
        event_type = str(event.get("type", "")).strip()
        raw_data = event.get("data")
        data_obj = raw_data.get("object") if isinstance(raw_data, dict) else None
        if not event_id or not isinstance(data_obj, dict):
            return int(HTTPStatus.BAD_REQUEST), {
                "ok": False,
                "error": "invalid_event",
                "message": "Missing Stripe event id or data.object.",
            }

        if event_type not in self._SUPPORTED_STRIPE_EVENTS:
            self.store.log_audit(
                provider="stripe",
                event_id=event_id,
                event_type=event_type,
                status="ignored",
                detail="Unhandled Stripe event type.",
            )
            return int(HTTPStatus.OK), {
                "ok": True,
                "ignored": True,
                "event_id": event_id,
                "event_type": event_type,
            }

        # --- Refund & Dispute Entitlement Tracking ---
        if event_type == "charge.refunded":
            return self._handle_stripe_refund(event_id, data_obj)

        if event_type == "charge.dispute.created":
            return self._handle_stripe_dispute(event_id, data_obj)

        if event_type == "charge.dispute.closed":
            return self._handle_stripe_dispute_closed(event_id, data_obj)

        # --- Delayed Async Payment Failure ---
        if event_type == "checkout.session.async_payment_failed":
            return self._handle_stripe_async_payment_failed(event_id, data_obj)

        # --- Checkout Session Completed (Immediate OR Pending Async) ---
        if event_type == "checkout.session.completed":
            payment_status = str(data_obj.get("payment_status") or "").strip().lower()
            if payment_status == "unpaid":
                return self._record_pending_stripe_session(event_id, data_obj)
            if payment_status not in ("paid", "no_payment_required"):
                self.store.log_audit(
                    provider="stripe",
                    event_id=event_id,
                    event_type=event_type,
                    status="ignored",
                    detail=f"Session payment_status={payment_status or 'missing'}",
                )
                return int(HTTPStatus.OK), {
                    "ok": True,
                    "ignored": True,
                    "reason": f"payment_status={payment_status or 'missing'}",
                    "event_id": event_id,
                }
            extracted = self._extract_stripe_checkout_order(data_obj, allow_zero_no_payment=(payment_status == "no_payment_required"))

        # --- Delayed Async Payment Succeeded (ACH / SEPA / Boleto) ---
        elif event_type == "checkout.session.async_payment_succeeded":
            session_id = str(data_obj.get("id") or "").strip()
            payment_status = str(data_obj.get("payment_status") or "paid").strip().lower()
            pending = self.store.get_pending_session("stripe", session_id) if session_id else None
            extracted = self._extract_stripe_checkout_order(
                data_obj,
                allow_zero_no_payment=(payment_status == "no_payment_required"),
                pending_fallback=pending,
            )
            if isinstance(extracted, _ExtractedOrder) and session_id:
                self.store.upsert_pending_session(
                    provider="stripe",
                    session_id=session_id,
                    payment_intent_id=extracted.payment_intent_id,
                    event_id=event_id,
                    sku=extracted.spec.sku,
                    buyer_email=extracted.buyer_email,
                    buyer_org=extracted.buyer_org,
                    amount_cents=extracted.amount_cents,
                    currency=extracted.currency,
                    status="succeeded",
                    detail="Delayed async payment settled.",
                )

        # --- Invoice Paid (Manual PO/ACH/Wire & Subscription Renewals) ---
        else:
            billing_reason = str(data_obj.get("billing_reason") or "").strip().lower()
            # Only ignore subscription_create (duplicates checkout.session.completed).
            # DO fulfill manual invoices (Stripe PO / ACH / Wire for Airgap VPC) & renewals!
            if billing_reason == "subscription_create":
                self.store.log_audit(
                    provider="stripe",
                    event_id=event_id,
                    event_type=event_type,
                    status="ignored",
                    detail=f"Invoice billing_reason={billing_reason} handled by checkout.session.completed",
                )
                return int(HTTPStatus.OK), {
                    "ok": True,
                    "ignored": True,
                    "reason": f"billing_reason={billing_reason}",
                    "event_id": event_id,
                }
            extracted = self._extract_stripe_invoice_order(data_obj)

        if isinstance(extracted, _ReconciliationError):
            return self._quarantine_order(
                provider="stripe",
                event_id=event_id,
                event_type=event_type,
                err=extracted,
            )

        if extracted is None:
            self.store.log_audit(
                provider="stripe",
                event_id=event_id,
                event_type=event_type,
                status="error",
                detail="Unable to resolve SKU or buyer email from Stripe object.",
            )
            return int(HTTPStatus.UNPROCESSABLE_ENTITY), {
                "ok": False,
                "error": "unresolvable_order",
                "message": "Could not resolve VergeDocs SKU or buyer email from Stripe event.",
            }

        return self._fulfill_order(
            provider="stripe",
            event_id=event_id,
            event_type=event_type,
            sale_id=extracted.sale_id,
            spec=extracted.spec,
            buyer_email=extracted.buyer_email,
            buyer_org=extracted.buyer_org,
            amount_cents=extracted.amount_cents,
            currency=extracted.currency,
            payment_intent_id=extracted.payment_intent_id,
            session_id=extracted.session_id,
            charge_id=extracted.charge_id,
            subscription_id=extracted.subscription_id,
            provisioning=extracted.provisioning,
        )

    def _record_pending_stripe_session(
        self, event_id: str, data_obj: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        session_id = str(data_obj.get("id") or "").strip()
        pi_id = str(data_obj.get("payment_intent") or "").strip()
        meta = data_obj.get("metadata") if isinstance(data_obj.get("metadata"), dict) else {}
        cust = data_obj.get("customer_details") if isinstance(data_obj.get("customer_details"), dict) else {}
        buyer_email = str(
            cust.get("email") or data_obj.get("customer_email") or meta.get("email") or ""
        ).strip()
        buyer_org = (
            str(meta.get("org") or meta.get("organization") or "").strip()
            or str(cust.get("name") or "").strip()
            or buyer_email
        )
        sku_guess = str(meta.get("sku") or meta.get("checkout_slot") or "").strip()
        raw_amount = data_obj.get("amount_total")
        amount_cents = 0
        if isinstance(raw_amount, int) and not isinstance(raw_amount, bool) and raw_amount >= 0:
            amount_cents = raw_amount
        currency = str(data_obj.get("currency") or "usd").strip().lower() or "usd"
        if session_id:
            self.store.upsert_pending_session(
                provider="stripe",
                session_id=session_id,
                payment_intent_id=pi_id,
                event_id=event_id,
                sku=sku_guess,
                buyer_email=buyer_email,
                buyer_org=buyer_org,
                amount_cents=amount_cents,
                currency=currency,
                status="pending",
                detail="Checkout completed with payment_status=unpaid; awaiting async settlement.",
            )
        self.store.log_audit(
            provider="stripe",
            event_id=event_id,
            event_type="checkout.session.completed",
            status="pending_async_payment",
            detail=f"session_id={session_id} payment_status=unpaid",
        )
        return int(HTTPStatus.OK), {
            "ok": True,
            "ignored": True,
            "pending": True,
            "reason": "payment_status=unpaid",
            "session_id": session_id,
            "event_id": event_id,
        }

    def _handle_stripe_async_payment_failed(
        self, event_id: str, data_obj: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        session_id = str(data_obj.get("id") or "").strip()
        pi_id = str(data_obj.get("payment_intent") or "").strip()
        meta = data_obj.get("metadata") if isinstance(data_obj.get("metadata"), dict) else {}
        cust = data_obj.get("customer_details") if isinstance(data_obj.get("customer_details"), dict) else {}
        buyer_email = str(
            cust.get("email") or data_obj.get("customer_email") or meta.get("email") or ""
        ).strip()
        sku_guess = str(meta.get("sku") or meta.get("checkout_slot") or "").strip()
        if session_id:
            self.store.upsert_pending_session(
                provider="stripe",
                session_id=session_id,
                payment_intent_id=pi_id,
                event_id=event_id,
                sku=sku_guess,
                buyer_email=buyer_email,
                status="failed",
                detail="Delayed async payment failed; license not issued.",
            )
        self.store.log_audit(
            provider="stripe",
            event_id=event_id,
            event_type="checkout.session.async_payment_failed",
            status="async_payment_failed",
            detail=f"session_id={session_id} payment failed; no key issued.",
        )
        return int(HTTPStatus.OK), {
            "ok": True,
            "async_payment_failed": True,
            "session_id": session_id,
            "event_id": event_id,
        }

    def _handle_stripe_refund(
        self, event_id: str, data_obj: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        charge_id = str(data_obj.get("id") or "").strip()
        pi_id = str(data_obj.get("payment_intent") or "").strip()
        invoice_id = str(data_obj.get("invoice") or "").strip()
        amount_refunded = self._parse_non_negative_int(data_obj.get("amount_refunded"))
        refund_delta = self._parse_non_negative_int(data_obj.get("refund_delta_cents"))
        refunded_flag = bool(data_obj.get("refunded") is True)

        existing = self.store.find_for_entitlement_update(
            "stripe",
            sale_id=pi_id or invoice_id or charge_id,
            payment_intent_id=pi_id,
            charge_id=charge_id,
        )
        if existing is None and invoice_id:
            existing = self.store.find_for_entitlement_update("stripe", sale_id=invoice_id)

        note = (
            f"stripe charge.refunded charge={charge_id} "
            f"amount_refunded={amount_refunded} refunded={refunded_flag}"
        )
        if existing is not None:
            updated = self.store.apply_refund(
                existing.id,
                cumulative_refunded_cents=amount_refunded if refund_delta is None else None,
                refund_delta_cents=refund_delta,
                full_refund_flag=refunded_flag,
                provider="stripe",
                event_id=event_id,
                charge_id=charge_id,
                note=note,
            )
            self.store.log_audit(
                provider="stripe",
                event_id=event_id,
                event_type="charge.refunded",
                status=f"entitlement_{updated.entitlement_status}",
                detail=(
                    f"license_id={updated.license_id} "
                    f"refunded={updated.refunded_amount_cents}/{updated.amount_total_cents} {note}"
                ),
            )
            return int(HTTPStatus.OK), {
                "ok": True,
                "event_id": event_id,
                "entitlement_status": updated.entitlement_status,
                "refunded_amount_cents": updated.refunded_amount_cents,
                "amount_total_cents": updated.amount_total_cents,
                "license_id": updated.license_id,
                "updated": True,
            }

        queued = self.store.record_pending_reversal(
            provider="stripe",
            event_id=event_id,
            event_type="charge.refunded",
            reversal_kind="refund",
            sale_id=pi_id or invoice_id or charge_id,
            payment_intent_id=pi_id,
            charge_id=charge_id,
            refund_amount_cents=refund_delta if refund_delta is not None else amount_refunded,
            is_cumulative_amount=(refund_delta is None),
            full_refund_flag=refunded_flag,
            note=note,
        )
        self.store.log_audit(
            provider="stripe",
            event_id=event_id,
            event_type="charge.refunded",
            status="queued_for_reconciliation",
            detail=f"reversal_id={queued.id} {note}",
        )
        return int(HTTPStatus.OK), {
            "ok": True,
            "event_id": event_id,
            "entitlement_status": "pending_reconciliation",
            "refunded_amount_cents": amount_refunded if refund_delta is None else refund_delta,
            "queued_for_reconciliation": True,
            "reversal_id": queued.id,
            "updated": False,
        }

    def _handle_stripe_dispute(
        self, event_id: str, data_obj: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        dispute_id = str(data_obj.get("id") or "").strip()
        charge_id = str(data_obj.get("charge") or "").strip()
        pi_id = str(data_obj.get("payment_intent") or "").strip()
        reason = str(data_obj.get("reason") or "disputed").strip()

        existing = self.store.find_for_entitlement_update(
            "stripe",
            sale_id=pi_id or charge_id,
            payment_intent_id=pi_id,
            charge_id=charge_id,
        )
        note = f"stripe charge.dispute.created dispute={dispute_id} charge={charge_id} reason={reason}"
        if existing is not None:
            updated = self.store.apply_dispute_update(
                existing.id,
                reversal_kind="dispute_created",
                dispute_status=str(data_obj.get("status") or "needs_response").strip(),
                provider="stripe",
                event_id=event_id,
                charge_id=charge_id,
                note=note,
            )
            self.store.log_audit(
                provider="stripe",
                event_id=event_id,
                event_type="charge.dispute.created",
                status="entitlement_disputed",
                detail=f"license_id={updated.license_id} {note}",
            )
            return int(HTTPStatus.OK), {
                "ok": True,
                "event_id": event_id,
                "entitlement_status": updated.entitlement_status,
                "refunded_amount_cents": updated.refunded_amount_cents,
                "amount_total_cents": updated.amount_total_cents,
                "license_id": updated.license_id,
                "updated": True,
            }

        queued = self.store.record_pending_reversal(
            provider="stripe",
            event_id=event_id,
            event_type="charge.dispute.created",
            reversal_kind="dispute_created",
            sale_id=pi_id or charge_id,
            payment_intent_id=pi_id,
            charge_id=charge_id,
            dispute_status=str(data_obj.get("status") or "needs_response").strip(),
            note=note,
        )
        self.store.log_audit(
            provider="stripe",
            event_id=event_id,
            event_type="charge.dispute.created",
            status="queued_for_reconciliation",
            detail=f"reversal_id={queued.id} {note}",
        )
        return int(HTTPStatus.OK), {
            "ok": True,
            "event_id": event_id,
            "entitlement_status": "pending_reconciliation",
            "queued_for_reconciliation": True,
            "reversal_id": queued.id,
            "updated": False,
        }

    def _handle_stripe_dispute_closed(
        self, event_id: str, data_obj: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        dispute_id = str(data_obj.get("id") or "").strip()
        charge_id = str(data_obj.get("charge") or "").strip()
        pi_id = str(data_obj.get("payment_intent") or "").strip()
        dispute_status = str(data_obj.get("status") or "lost").strip().lower()

        existing = self.store.find_for_entitlement_update(
            "stripe",
            sale_id=pi_id or charge_id,
            payment_intent_id=pi_id,
            charge_id=charge_id,
        )
        note = (
            f"stripe charge.dispute.closed dispute={dispute_id} "
            f"charge={charge_id} status={dispute_status}"
        )
        if existing is not None:
            updated = self.store.apply_dispute_update(
                existing.id,
                reversal_kind="dispute_closed",
                dispute_status=dispute_status,
                provider="stripe",
                event_id=event_id,
                charge_id=charge_id,
                note=note,
            )
            self.store.log_audit(
                provider="stripe",
                event_id=event_id,
                event_type="charge.dispute.closed",
                status=f"entitlement_{updated.entitlement_status}",
                detail=f"license_id={updated.license_id} {note}",
            )
            return int(HTTPStatus.OK), {
                "ok": True,
                "event_id": event_id,
                "entitlement_status": updated.entitlement_status,
                "dispute_status": dispute_status,
                "refunded_amount_cents": updated.refunded_amount_cents,
                "amount_total_cents": updated.amount_total_cents,
                "license_id": updated.license_id,
                "updated": True,
            }

        queued = self.store.record_pending_reversal(
            provider="stripe",
            event_id=event_id,
            event_type="charge.dispute.closed",
            reversal_kind="dispute_closed",
            sale_id=pi_id or charge_id,
            payment_intent_id=pi_id,
            charge_id=charge_id,
            dispute_status=dispute_status,
            note=note,
        )
        self.store.log_audit(
            provider="stripe",
            event_id=event_id,
            event_type="charge.dispute.closed",
            status="queued_for_reconciliation",
            detail=f"reversal_id={queued.id} {note}",
        )
        return int(HTTPStatus.OK), {
            "ok": True,
            "event_id": event_id,
            "entitlement_status": "pending_reconciliation",
            "dispute_status": dispute_status,
            "queued_for_reconciliation": True,
            "reversal_id": queued.id,
            "updated": False,
        }

    @staticmethod
    def _resolve_sku_from_stripe_candidates(candidates: list[str]) -> SkuSpec | None:
        for raw in candidates:
            if not raw:
                continue
            try:
                return get_sku(raw)
            except KeyError:
                continue
        return None

    @staticmethod
    def _parse_non_negative_int(value: Any) -> int | None:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if value >= 0 else None
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            if stripped.isdigit():
                return int(stripped)
            return None
        return None

    def _is_strict_provider_reconciliation(self) -> bool:
        """Return True when authoritative provider-owned line items are strictly required."""
        env_norm = (self.config.environment or "production").strip().lower()
        if env_norm in ("production", "staging"):
            return True
        if self.config.require_provider_line_items is True:
            return True
        if self.config.require_provider_line_items is False:
            return False
        return bool(
            self.config.stripe_secret_key
            or self._stripe_line_items_fetcher is not None
            or self.config.stripe_price_id_to_sku
            or self.config.stripe_product_id_to_sku
        )

    def _resolve_checkout_line_items(
        self,
        obj: dict[str, Any],
        *,
        session_id: str,
        buyer_email: str,
        sale_id: str,
        raw_amount: Any,
        raw_currency: str,
    ) -> tuple[list[dict[str, Any]] | None, bool, _ReconciliationError | None]:
        """Return authoritative Stripe Checkout line_items from event or Stripe API lookup."""
        has_inline_field = "line_items" in obj and obj.get("line_items") is not None
        inline_items: list[dict[str, Any]] = []
        raw_line_items = obj.get("line_items")
        if isinstance(raw_line_items, dict) and isinstance(raw_line_items.get("data"), list):
            inline_items = [item for item in raw_line_items["data"] if isinstance(item, dict)]

        if inline_items:
            return inline_items, True, None

        # Webhook lacks expanded line_items -> retrieve authoritatively from Stripe API if configured
        if self._stripe_line_items_fetcher is not None or self.config.stripe_secret_key:
            if not session_id:
                return (
                    None,
                    True,
                    _ReconciliationError(
                        reason="missing_provider_line_items",
                        detail="Stripe Checkout webhook missing session_id required for authoritative line_items lookup.",
                        buyer_email=buyer_email,
                        sale_id=sale_id,
                        actual_amount_cents=self._parse_non_negative_int(raw_amount),
                        raw_amount="" if raw_amount is None else str(raw_amount),
                        currency=raw_currency,
                    ),
                )
            try:
                if self._stripe_line_items_fetcher is not None:
                    fetched = self._stripe_line_items_fetcher(session_id)
                else:
                    fetched = fetch_stripe_checkout_line_items(
                        session_id,
                        self.config.stripe_secret_key,
                        timeout_seconds=self.config.stripe_api_timeout_seconds,
                    )
            except Exception as exc:
                return (
                    None,
                    True,
                    _ReconciliationError(
                        reason="provider_line_items_lookup_failed",
                        detail=f"Unable to fetch authoritative Stripe line_items for session {session_id}: {exc}",
                        buyer_email=buyer_email,
                        sale_id=sale_id,
                        actual_amount_cents=self._parse_non_negative_int(raw_amount),
                        raw_amount="" if raw_amount is None else str(raw_amount),
                        currency=raw_currency,
                    ),
                )

            if isinstance(fetched, dict) and isinstance(fetched.get("data"), list):
                fetched_items = [item for item in fetched["data"] if isinstance(item, dict)]
            elif isinstance(fetched, list):
                fetched_items = [item for item in fetched if isinstance(item, dict)]
            else:
                return (
                    None,
                    True,
                    _ReconciliationError(
                        reason="provider_line_items_lookup_failed",
                        detail=f"Unexpected Stripe line_items response shape for session {session_id}.",
                        buyer_email=buyer_email,
                        sale_id=sale_id,
                        actual_amount_cents=self._parse_non_negative_int(raw_amount),
                        raw_amount="" if raw_amount is None else str(raw_amount),
                        currency=raw_currency,
                    ),
                )
            return fetched_items, True, None

        if has_inline_field:
            return [], True, None
        return None, False, None

    def _reconcile_provider_ids_and_metadata(
        self,
        *,
        provider_price_ids: list[str],
        provider_product_ids: list[str],
        provider_lookup_keys: list[str],
        provider_meta_skus: list[str],
        order_meta_candidates: list[str],
        line_unit_amounts: list[int],
        line_currencies: list[str],
        buyer_email: str,
        sale_id: str,
        meta_price_id: str = "",
        line_quantities: list[Any] | None = None,
        require_provider_resolution: bool = False,
        require_quantity_one: bool = False,
        raw_amount: Any = None,
        raw_currency: str = "",
    ) -> SkuSpec | _ReconciliationError | None:
        """Resolve SKU with strict provider-owned Price/Product ID reconciliation.

        Order/session metadata is treated strictly as a cross-check whenever authoritative
        provider line-item reconciliation is active; metadata alone can never authorize a SKU
        or override provider-owned line items.
        """
        resolved_by_provider_id: list[SkuSpec] = []

        # 1. Explicit configured Stripe Price ID / Product ID maps (highest authority)
        for pid in provider_price_ids:
            if not pid:
                continue
            if self.config.stripe_price_id_to_sku:
                mapped = self.config.stripe_price_id_to_sku.get(pid)
                if not mapped:
                    return _ReconciliationError(
                        reason="unrecognized_provider_price_id",
                        detail=f"Stripe price_id {pid!r} is not in configured accepted price map.",
                        buyer_email=buyer_email,
                        sale_id=sale_id,
                        actual_amount_cents=self._parse_non_negative_int(raw_amount),
                        raw_amount="" if raw_amount is None else str(raw_amount),
                        currency=raw_currency,
                    )
                resolved_by_provider_id.append(get_sku(mapped))

        for prod_id in provider_product_ids:
            if not prod_id:
                continue
            if self.config.stripe_product_id_to_sku:
                mapped = self.config.stripe_product_id_to_sku.get(prod_id)
                if not mapped:
                    return _ReconciliationError(
                        reason="unrecognized_provider_product_id",
                        detail=f"Stripe product_id {prod_id!r} is not in configured accepted product map.",
                        buyer_email=buyer_email,
                        sale_id=sale_id,
                        actual_amount_cents=self._parse_non_negative_int(raw_amount),
                        raw_amount="" if raw_amount is None else str(raw_amount),
                        currency=raw_currency,
                    )
                resolved_by_provider_id.append(get_sku(mapped))

        # 2. Provider-owned price lookup_key & price/product metadata
        for lk in provider_lookup_keys:
            if not lk:
                continue
            try:
                resolved_by_provider_id.append(get_sku(lk))
            except KeyError:
                pass
        for pm in provider_meta_skus:
            if not pm:
                continue
            try:
                resolved_by_provider_id.append(get_sku(pm))
            except KeyError:
                pass

        # Ensure all provider-owned signals agree with each other
        distinct_provider_skus = {s.sku for s in resolved_by_provider_id}
        if len(distinct_provider_skus) > 1:
            return _ReconciliationError(
                reason="price_entitlement_mismatch",
                detail=f"Conflicting provider price/product entitlements: {sorted(distinct_provider_skus)}",
                sku=sorted(distinct_provider_skus)[0],
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=self._parse_non_negative_int(raw_amount),
                raw_amount="" if raw_amount is None else str(raw_amount),
                currency=raw_currency,
            )

        provider_spec = resolved_by_provider_id[0] if resolved_by_provider_id else None
        meta_spec = self._resolve_sku_from_stripe_candidates(order_meta_candidates)

        # Cross-check metadata price_id against authoritative provider line item price_id
        if meta_price_id and provider_price_ids and meta_price_id not in provider_price_ids:
            return _ReconciliationError(
                reason="price_entitlement_mismatch",
                detail=(
                    f"Session metadata price_id {meta_price_id!r} disagrees with "
                    f"authoritative provider line item price_id {provider_price_ids!r}."
                ),
                sku=provider_spec.sku if provider_spec is not None else (meta_spec.sku if meta_spec else ""),
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=self._parse_non_negative_int(raw_amount),
                raw_amount="" if raw_amount is None else str(raw_amount),
                expected_amount_cents=provider_spec.unit_amount_cents if provider_spec is not None else 0,
                currency=raw_currency,
            )

        if provider_spec is not None and meta_spec is not None and provider_spec.sku != meta_spec.sku:
            return _ReconciliationError(
                reason="price_entitlement_mismatch",
                detail=(
                    f"Provider price/product resolved to {provider_spec.sku!r} "
                    f"but session/invoice metadata claimed {meta_spec.sku!r}."
                ),
                sku=provider_spec.sku,
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=self._parse_non_negative_int(raw_amount),
                raw_amount="" if raw_amount is None else str(raw_amount),
                expected_amount_cents=provider_spec.unit_amount_cents,
                currency=raw_currency,
            )

        if provider_spec is None:
            if require_provider_resolution:
                shared_price_skus = []
                parsed_amt = self._parse_non_negative_int(raw_amount)
                check_amt = line_unit_amounts[0] if line_unit_amounts else parsed_amt
                if check_amt is not None:
                    shared_price_skus = [s.sku for s in SKUS if s.unit_amount_cents == check_amt]
                ambiguity_note = (
                    f" Price {check_amt} cents is shared by {shared_price_skus}."
                    if len(shared_price_skus) > 1
                    else ""
                )
                return _ReconciliationError(
                    reason="unverified_or_ambiguous_provider_item",
                    detail=(
                        "Authoritative provider line items did not uniquely map to an approved "
                        f"catalog SKU (price_ids={provider_price_ids}, product_ids={provider_product_ids}); "
                        f"refusing to auto-issue from order metadata alone.{ambiguity_note}"
                    ),
                    sku=meta_spec.sku if meta_spec is not None else "",
                    buyer_email=buyer_email,
                    sale_id=sale_id,
                    actual_amount_cents=parsed_amt,
                    raw_amount="" if raw_amount is None else str(raw_amount),
                    expected_amount_cents=meta_spec.unit_amount_cents if meta_spec is not None else 0,
                    currency=raw_currency or (line_currencies[0] if line_currencies else ""),
                )
            spec = meta_spec
        else:
            spec = provider_spec

        if spec is None:
            return None

        # 3. Validate line-item currency & unit_amount against catalog (catches retired/stale prices)
        for lc in line_currencies:
            if lc and lc != "usd":
                return _ReconciliationError(
                    reason="currency_mismatch",
                    detail=f"Line item currency {lc!r} does not match catalog currency 'usd' for {spec.sku}.",
                    sku=spec.sku,
                    buyer_email=buyer_email,
                    sale_id=sale_id,
                    actual_amount_cents=self._parse_non_negative_int(raw_amount),
                    raw_amount="" if raw_amount is None else str(raw_amount),
                    expected_amount_cents=spec.unit_amount_cents,
                    currency=lc,
                )
        for ua in line_unit_amounts:
            if ua != spec.unit_amount_cents:
                return _ReconciliationError(
                    reason="retired_or_mismatched_price",
                    detail=(
                        f"Line item unit_amount={ua} cents does not match catalog price "
                        f"{spec.unit_amount_cents} cents for {spec.sku}."
                    ),
                    sku=spec.sku,
                    buyer_email=buyer_email,
                    sale_id=sale_id,
                    actual_amount_cents=ua,
                    raw_amount=str(ua),
                    expected_amount_cents=spec.unit_amount_cents,
                    currency="usd",
                )

        # 4. Validate line-item quantity (single-key automatic issuance requires quantity == 1)
        if line_quantities is not None:
            if require_quantity_one and not line_quantities:
                return _ReconciliationError(
                    reason="unexpected_line_item_quantity",
                    detail=f"Missing line item quantity for {spec.sku}; holding order for review.",
                    sku=spec.sku,
                    buyer_email=buyer_email,
                    sale_id=sale_id,
                    actual_amount_cents=self._parse_non_negative_int(raw_amount),
                    raw_amount="" if raw_amount is None else str(raw_amount),
                    expected_amount_cents=spec.unit_amount_cents,
                    currency=raw_currency or "usd",
                )
            for qty in line_quantities:
                if isinstance(qty, bool) or not isinstance(qty, int) or qty != 1:
                    return _ReconciliationError(
                        reason="unexpected_line_item_quantity",
                        detail=(
                            f"Line item quantity={qty!r} for {spec.sku} does not equal 1; "
                            "holding order for manual review."
                        ),
                        sku=spec.sku,
                        buyer_email=buyer_email,
                        sale_id=sale_id,
                        actual_amount_cents=self._parse_non_negative_int(raw_amount),
                        raw_amount="" if raw_amount is None else str(raw_amount),
                        expected_amount_cents=spec.unit_amount_cents,
                        currency=raw_currency or "usd",
                    )

        return spec

    def _reconcile_charged_amount(
        self,
        *,
        spec: SkuSpec,
        raw_amount: Any,
        currency: str,
        buyer_email: str,
        sale_id: str,
        amount_discount: int = 0,
        amount_tax: int = 0,
        amount_shipping: int = 0,
        allow_zero_promo: bool = False,
        has_offer_code: bool = False,
        has_explicit_total_details: bool = False,
    ) -> tuple[int, str] | _ReconciliationError:
        """Validate actual charged amount & currency against catalog; never fabricate price."""
        norm_currency = (currency or "").strip().lower()
        if norm_currency and norm_currency != "usd":
            actual_val = self._parse_non_negative_int(raw_amount)
            return _ReconciliationError(
                reason="currency_mismatch",
                detail=f"Charged currency {norm_currency!r} does not match catalog currency 'usd' for {spec.sku}.",
                sku=spec.sku,
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=actual_val,
                raw_amount="" if raw_amount is None else str(raw_amount),
                expected_amount_cents=spec.unit_amount_cents,
                currency=norm_currency,
            )

        amount_cents = self._parse_non_negative_int(raw_amount)
        if amount_cents is None:
            return _ReconciliationError(
                reason="missing_or_invalid_amount",
                detail=(
                    f"Missing or malformed charged amount ({raw_amount!r}) for {spec.sku}; "
                    "refusing to fabricate catalog price."
                ),
                sku=spec.sku,
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=None,
                raw_amount="" if raw_amount is None else str(raw_amount),
                expected_amount_cents=spec.unit_amount_cents,
                currency=norm_currency or "usd",
            )

        expected = spec.unit_amount_cents
        effective_currency = norm_currency or "usd"

        if amount_cents == 0:
            if allow_zero_promo or has_offer_code or amount_discount >= expected:
                return 0, effective_currency
            return _ReconciliationError(
                reason="unexpected_zero_amount",
                detail=(
                    f"Zero-amount charge for {spec.sku} (expected {expected} cents) "
                    "without approved promotion or discount."
                ),
                sku=spec.sku,
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=0,
                raw_amount=str(raw_amount),
                expected_amount_cents=expected,
                currency=effective_currency,
            )

        if amount_cents < expected:
            if has_offer_code:
                return amount_cents, effective_currency
            if amount_discount > 0 and (amount_cents + amount_discount - amount_tax - amount_shipping) >= expected:
                return amount_cents, effective_currency
            return _ReconciliationError(
                reason="amount_underpaid",
                detail=(
                    f"Charged {amount_cents} cents for {spec.sku} is below catalog price "
                    f"{expected} cents without an approved discount."
                ),
                sku=spec.sku,
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=amount_cents,
                raw_amount=str(raw_amount),
                expected_amount_cents=expected,
                currency=effective_currency,
            )

        if amount_cents > expected:
            net_pre_tax = amount_cents - amount_tax - amount_shipping + amount_discount
            if net_pre_tax == expected or (net_pre_tax > 0 and net_pre_tax % expected == 0):
                return amount_cents, effective_currency
            if not has_explicit_total_details and (
                amount_cents % expected == 0 or amount_cents <= int(expected * 1.25)
            ):
                return amount_cents, effective_currency
            return _ReconciliationError(
                reason="amount_mismatch",
                detail=(
                    f"Charged {amount_cents} cents for {spec.sku} does not reconcile with "
                    f"catalog price {expected} cents (tax={amount_tax}, discount={amount_discount})."
                ),
                sku=spec.sku,
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=amount_cents,
                raw_amount=str(raw_amount),
                expected_amount_cents=expected,
                currency=effective_currency,
            )

        return amount_cents, effective_currency

    def _extract_stripe_checkout_order(
        self,
        obj: dict[str, Any],
        *,
        allow_zero_no_payment: bool = False,
        pending_fallback: Any = None,
    ) -> _ExtractedOrder | _ReconciliationError | None:
        meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        order_meta_candidates: list[str] = [
            str(meta.get("sku", "")).strip(),
            str(meta.get("checkout_slot", "")).strip(),
            str(obj.get("client_reference_id", "") or "").strip(),
        ]
        if pending_fallback is not None and getattr(pending_fallback, "sku", ""):
            order_meta_candidates.append(str(pending_fallback.sku).strip())

        # Session metadata price_id is NEVER treated as an authoritative provider line item;
        # it is retained strictly as a cross-check against authoritative line_items.
        meta_price_id = str(meta.get("price_id", "")).strip()

        cust = obj.get("customer_details") if isinstance(obj.get("customer_details"), dict) else {}
        buyer_email = str(
            cust.get("email")
            or obj.get("customer_email")
            or meta.get("email")
            or (getattr(pending_fallback, "buyer_email", "") if pending_fallback else "")
            or ""
        ).strip()
        session_id = str(obj.get("id") or "").strip()
        payment_intent_id = str(obj.get("payment_intent") or "").strip()
        sale_id = payment_intent_id or session_id

        raw_amount = obj.get("amount_total")
        if raw_amount is None and pending_fallback is not None and getattr(pending_fallback, "amount_cents", 0) > 0:
            raw_amount = pending_fallback.amount_cents
        raw_currency = str(
            obj.get("currency")
            or (getattr(pending_fallback, "currency", "") if pending_fallback else "")
            or ""
        ).strip().lower()

        resolved_items, has_line_items_context, lookup_err = self._resolve_checkout_line_items(
            obj,
            session_id=session_id,
            buyer_email=buyer_email,
            sale_id=sale_id,
            raw_amount=raw_amount,
            raw_currency=raw_currency,
        )
        if lookup_err is not None:
            return lookup_err

        # Require authoritative provider line items in production/staging, whenever Stripe API
        # or price/product maps are configured, whenever line_items are present on the event,
        # or whenever session.metadata.price_id is present (never trust metadata.price_id alone).
        strict_provider = (
            self._is_strict_provider_reconciliation()
            or has_line_items_context
            or bool(meta_price_id)
        )

        provider_price_ids: list[str] = []
        provider_product_ids: list[str] = []
        provider_lookup_keys: list[str] = []
        provider_meta_skus: list[str] = []
        line_unit_amounts: list[int] = []
        line_currencies: list[str] = []
        line_quantities: list[Any] | None = None

        if strict_provider and not resolved_items:
            meta_spec = self._resolve_sku_from_stripe_candidates(order_meta_candidates)
            return _ReconciliationError(
                reason="missing_provider_line_items",
                detail=(
                    f"Stripe Checkout session {session_id or sale_id!r} lacks authoritative "
                    "provider line_items; holding order for review instead of trusting session metadata."
                ),
                sku=meta_spec.sku if meta_spec is not None else "",
                buyer_email=buyer_email,
                sale_id=sale_id,
                actual_amount_cents=self._parse_non_negative_int(raw_amount),
                raw_amount="" if raw_amount is None else str(raw_amount),
                expected_amount_cents=meta_spec.unit_amount_cents if meta_spec is not None else 0,
                currency=raw_currency,
            )

        if resolved_items:
            if len(resolved_items) > 1:
                return _ReconciliationError(
                    reason="multiple_line_items_needs_review",
                    detail=(
                        f"Stripe Checkout session {session_id or sale_id!r} contains "
                        f"{len(resolved_items)} line items; holding order for manual review."
                    ),
                    buyer_email=buyer_email,
                    sale_id=sale_id,
                    actual_amount_cents=self._parse_non_negative_int(raw_amount),
                    raw_amount="" if raw_amount is None else str(raw_amount),
                    currency=raw_currency,
                )
            line_quantities = []
            for item in resolved_items:
                if "quantity" in item:
                    line_quantities.append(item.get("quantity"))
                else:
                    line_quantities.append(None)
                price = item.get("price") if isinstance(item.get("price"), dict) else {}
                pid = str(price.get("id", "") or "").strip()
                if pid:
                    provider_price_ids.append(pid)
                lk = str(price.get("lookup_key", "") or "").strip()
                if lk:
                    provider_lookup_keys.append(lk)
                price_meta = (
                    price.get("metadata") if isinstance(price.get("metadata"), dict) else {}
                )
                pm_sku = str(price_meta.get("sku", "")).strip()
                if pm_sku:
                    provider_meta_skus.append(pm_sku)
                ua = self._parse_non_negative_int(price.get("unit_amount"))
                if ua is not None:
                    line_unit_amounts.append(ua)
                lc = str(price.get("currency", "") or "").strip().lower()
                if lc:
                    line_currencies.append(lc)
                prod = price.get("product")
                if isinstance(prod, str) and prod.strip():
                    provider_product_ids.append(prod.strip())
                elif isinstance(prod, dict):
                    prod_id = str(prod.get("id", "") or "").strip()
                    if prod_id:
                        provider_product_ids.append(prod_id)
                    if isinstance(prod.get("metadata"), dict):
                        prod_sku = str(prod["metadata"].get("sku", "")).strip()
                        if prod_sku:
                            provider_meta_skus.append(prod_sku)

        spec_or_err = self._reconcile_provider_ids_and_metadata(
            provider_price_ids=provider_price_ids,
            provider_product_ids=provider_product_ids,
            provider_lookup_keys=provider_lookup_keys,
            provider_meta_skus=provider_meta_skus,
            order_meta_candidates=order_meta_candidates,
            line_unit_amounts=line_unit_amounts,
            line_currencies=line_currencies,
            buyer_email=buyer_email,
            sale_id=sale_id,
            meta_price_id=meta_price_id,
            line_quantities=line_quantities,
            require_provider_resolution=strict_provider,
            require_quantity_one=bool(resolved_items),
            raw_amount=raw_amount,
            raw_currency=raw_currency,
        )
        if isinstance(spec_or_err, _ReconciliationError):
            return spec_or_err
        if spec_or_err is None or not buyer_email:
            return None
        spec = spec_or_err

        # Check custom_fields for an Organization / Company field if supplied
        custom_org = ""
        if isinstance(obj.get("custom_fields"), list):
            for cf in obj["custom_fields"]:
                if isinstance(cf, dict) and cf.get("key") in ("organization", "company", "org"):
                    text_obj = cf.get("text")
                    if isinstance(text_obj, dict) and text_obj.get("value"):
                        custom_org = str(text_obj["value"]).strip()
                        break

        buyer_org = (
            custom_org
            or str(meta.get("org") or meta.get("organization") or "").strip()
            or str(cust.get("name") or "").strip()
            or (getattr(pending_fallback, "buyer_org", "") if pending_fallback else "")
            or buyer_email
        )

        total_details = obj.get("total_details") if isinstance(obj.get("total_details"), dict) else None
        amount_discount = self._parse_non_negative_int(total_details.get("amount_discount")) or 0 if total_details else 0
        amount_tax = self._parse_non_negative_int(total_details.get("amount_tax")) or 0 if total_details else 0
        amount_shipping = self._parse_non_negative_int(total_details.get("amount_shipping")) or 0 if total_details else 0

        reconciled = self._reconcile_charged_amount(
            spec=spec,
            raw_amount=raw_amount,
            currency=raw_currency,
            buyer_email=buyer_email,
            sale_id=sale_id,
            amount_discount=amount_discount,
            amount_tax=amount_tax,
            amount_shipping=amount_shipping,
            allow_zero_promo=allow_zero_no_payment,
            has_explicit_total_details=(total_details is not None),
        )
        if isinstance(reconciled, _ReconciliationError):
            return reconciled
        amount_cents, currency = reconciled

        return _ExtractedOrder(
            subscription_id=str(obj.get("subscription") or ""),
            provisioning={**meta, **_provisioning_fields(obj)},
            spec=spec,
            buyer_email=buyer_email,
            buyer_org=buyer_org,
            sale_id=sale_id,
            amount_cents=amount_cents,
            currency=currency,
            payment_intent_id=payment_intent_id,
            session_id=session_id,
        )

    def _extract_stripe_invoice_order(
        self, obj: dict[str, Any]
    ) -> _ExtractedOrder | _ReconciliationError | None:
        meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        sub_details = (
            obj.get("subscription_details")
            if isinstance(obj.get("subscription_details"), dict)
            else {}
        )
        # Stripe API 2025-03-31.basil+ moved invoice.subscription_details -> invoice.parent.subscription_details
        parent_obj = obj.get("parent") if isinstance(obj.get("parent"), dict) else {}
        parent_sub_details = (
            parent_obj.get("subscription_details")
            if isinstance(parent_obj.get("subscription_details"), dict)
            else {}
        )
        sub_meta = (
            sub_details.get("metadata")
            if isinstance(sub_details.get("metadata"), dict)
            else {}
        )
        parent_sub_meta = (
            parent_sub_details.get("metadata")
            if isinstance(parent_sub_details.get("metadata"), dict)
            else {}
        )
        order_meta_candidates: list[str] = [
            str(meta.get("sku", "")).strip(),
            str(meta.get("checkout_slot", "")).strip(),
            str(sub_meta.get("sku", "")).strip(),
            str(sub_meta.get("checkout_slot", "")).strip(),
            str(parent_sub_meta.get("sku", "")).strip(),
            str(parent_sub_meta.get("checkout_slot", "")).strip(),
        ]
        provider_price_ids: list[str] = []
        provider_product_ids: list[str] = []
        provider_lookup_keys: list[str] = []
        provider_meta_skus: list[str] = []
        line_unit_amounts: list[int] = []
        line_currencies: list[str] = []

        lines = obj.get("lines")
        if isinstance(lines, dict) and isinstance(lines.get("data"), list):
            for line in lines["data"]:
                if not isinstance(line, dict):
                    continue
                lmeta = line.get("metadata") if isinstance(line.get("metadata"), dict) else {}
                for k in ("sku", "checkout_slot"):
                    v = str(lmeta.get(k, "")).strip()
                    if v:
                        order_meta_candidates.append(v)

                price = line.get("price") if isinstance(line.get("price"), dict) else {}
                pmeta = price.get("metadata") if isinstance(price.get("metadata"), dict) else {}
                if price:
                    pid = str(price.get("id", "") or "").strip()
                    if pid:
                        provider_price_ids.append(pid)
                    lk = str(price.get("lookup_key", "") or "").strip()
                    if lk:
                        provider_lookup_keys.append(lk)
                    p_sku = str(pmeta.get("sku", "")).strip()
                    if p_sku:
                        provider_meta_skus.append(p_sku)
                    ua = self._parse_non_negative_int(price.get("unit_amount"))
                    if ua is not None:
                        line_unit_amounts.append(ua)
                    lc = str(price.get("currency", "") or "").strip().lower()
                    if lc:
                        line_currencies.append(lc)
                    prod = price.get("product")
                    if isinstance(prod, str) and prod.strip():
                        provider_product_ids.append(prod.strip())
                    elif isinstance(prod, dict):
                        prod_id = str(prod.get("id", "") or "").strip()
                        if prod_id:
                            provider_product_ids.append(prod_id)

                # Stripe API 2025-03-31.basil+ pricing.price_details.price
                pricing = line.get("pricing") if isinstance(line.get("pricing"), dict) else {}
                price_details = (
                    pricing.get("price_details")
                    if isinstance(pricing.get("price_details"), dict)
                    else {}
                )
                raw_pd_price = price_details.get("price")
                if isinstance(raw_pd_price, str) and raw_pd_price.strip():
                    provider_price_ids.append(raw_pd_price.strip())
                elif isinstance(raw_pd_price, dict):
                    pd_id = str(raw_pd_price.get("id", "") or "").strip()
                    if pd_id:
                        provider_price_ids.append(pd_id)
                    pd_meta = (
                        raw_pd_price.get("metadata")
                        if isinstance(raw_pd_price.get("metadata"), dict)
                        else {}
                    )
                    pd_sku = str(pd_meta.get("sku", "")).strip()
                    if pd_sku:
                        provider_meta_skus.append(pd_sku)
                    pd_lk = str(raw_pd_price.get("lookup_key", "") or "").strip()
                    if pd_lk:
                        provider_lookup_keys.append(pd_lk)

        buyer_email = str(obj.get("customer_email") or meta.get("email") or "").strip()
        billing_reason = str(obj.get("billing_reason") or "").strip().lower()
        payment_intent_id = str(obj.get("payment_intent") or "").strip()
        charge_id = str(obj.get("charge") or "").strip()
        invoice_id = str(obj.get("id") or "").strip()
        if billing_reason == "manual":
            # Use Stripe invoice_id as idempotent sale_id for manual PO/ACH/Wire invoices
            sale_id = invoice_id or payment_intent_id or charge_id
        else:
            sale_id = payment_intent_id or invoice_id or charge_id

        spec_or_err = self._reconcile_provider_ids_and_metadata(
            provider_price_ids=provider_price_ids,
            provider_product_ids=provider_product_ids,
            provider_lookup_keys=provider_lookup_keys,
            provider_meta_skus=provider_meta_skus,
            order_meta_candidates=order_meta_candidates,
            line_unit_amounts=line_unit_amounts,
            line_currencies=line_currencies,
            buyer_email=buyer_email,
            sale_id=sale_id,
            require_provider_resolution=self._is_strict_provider_reconciliation(),
            raw_amount=obj.get("amount_paid") if obj.get("amount_paid") is not None else obj.get("total"),
            raw_currency=str(obj.get("currency") or "").strip().lower(),
        )
        if isinstance(spec_or_err, _ReconciliationError):
            return spec_or_err
        if spec_or_err is None or not buyer_email:
            return None
        spec = spec_or_err

        buyer_org = (
            str(
                meta.get("org")
                or sub_meta.get("org")
                or parent_sub_meta.get("org")
                or ""
            ).strip()
            or str(obj.get("customer_name") or "").strip()
            or buyer_email
        )

        raw_amount = obj.get("amount_paid")
        if raw_amount is None:
            raw_amount = obj.get("total")
        amount_tax = self._parse_non_negative_int(obj.get("tax")) or 0
        amount_discount = 0
        if isinstance(obj.get("total_discount_amounts"), list):
            for entry in obj["total_discount_amounts"]:
                if isinstance(entry, dict):
                    amount_discount += self._parse_non_negative_int(entry.get("amount")) or 0
        raw_currency = str(obj.get("currency") or "").strip().lower()

        reconciled = self._reconcile_charged_amount(
            spec=spec,
            raw_amount=raw_amount,
            currency=raw_currency,
            buyer_email=buyer_email,
            sale_id=sale_id,
            amount_discount=amount_discount,
            amount_tax=amount_tax,
            allow_zero_promo=(amount_discount >= spec.unit_amount_cents),
        )
        if isinstance(reconciled, _ReconciliationError):
            return reconciled
        amount_cents, currency = reconciled

        return _ExtractedOrder(
            subscription_id=str(obj.get("subscription") or parent_sub_details.get("subscription") or ""),
            provisioning={**sub_meta, **parent_sub_meta, **meta},
            spec=spec,
            buyer_email=buyer_email,
            buyer_org=buyer_org,
            sale_id=sale_id,
            amount_cents=amount_cents,
            currency=currency,
            payment_intent_id=payment_intent_id,
            charge_id=charge_id,
        )

    # --- Gumroad Ping Verification & Fulfillment ---

    def handle_gumroad_webhook(
        self,
        raw_body: bytes,
        *,
        content_type: str = "",
        headers: dict[str, str] | None = None,
        query_params: dict[str, list[str]] | None = None,
        now: int | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Authenticate and process a Gumroad Ping webhook (form-urlencoded or JSON)."""
        params = self._parse_gumroad_body(raw_body, content_type=content_type)
        if params is None:
            return int(HTTPStatus.BAD_REQUEST), {
                "ok": False,
                "error": "invalid_payload",
                "message": "Unable to parse Gumroad webhook payload.",
            }

        if not self._verify_gumroad_auth(
            raw_body,
            params,
            headers=headers or {},
            query_params=query_params or {},
            now=now,
        ):
            self.store.log_audit(
                provider="gumroad",
                event_id=str(params.get("sale_id", "")),
                event_type="gumroad.ping",
                status="rejected",
                detail="Invalid Gumroad seller_id, HMAC signature, or webhook secret.",
            )
            return int(HTTPStatus.FORBIDDEN), {
                "ok": False,
                "error": "gumroad_auth_failed",
                "message": "Invalid Gumroad seller_id, HMAC signature, or webhook secret.",
            }

        refunded = str(params.get("refunded", "")).strip().lower() in ("true", "1", "yes")
        disputed = str(params.get("disputed", "")).strip().lower() in ("true", "1", "yes")
        gumroad_refunded_cents = self._parse_non_negative_int(
            params.get("refunded_amount")
            if params.get("refunded_amount") is not None
            else params.get("amount_refunded")
        )
        has_partial_refund = gumroad_refunded_cents is not None and gumroad_refunded_cents > 0
        if refunded or disputed or has_partial_refund:
            sale_id = str(params.get("sale_id", "")).strip()
            existing = (
                self.store.find_for_entitlement_update("gumroad", sale_id=sale_id)
                if sale_id
                else None
            )
            note = (
                f"gumroad ping refunded={refunded} disputed={disputed} "
                f"refunded_amount={gumroad_refunded_cents}"
            )
            rev_event_id = (
                f"gumroad:dispute:{sale_id}"
                if disputed
                else f"gumroad:refund:{sale_id}:{gumroad_refunded_cents if gumroad_refunded_cents is not None else 'full'}"
            )
            if existing is not None:
                if disputed:
                    updated = self.store.apply_dispute_update(
                        existing.id,
                        reversal_kind="dispute_created",
                        provider="gumroad",
                        event_id=rev_event_id,
                        note=note,
                    )
                else:
                    updated = self.store.apply_refund(
                        existing.id,
                        cumulative_refunded_cents=gumroad_refunded_cents,
                        full_refund_flag=refunded,
                        provider="gumroad",
                        event_id=rev_event_id,
                        note=note,
                    )
                self.store.log_audit(
                    provider="gumroad",
                    event_id=sale_id,
                    event_type="gumroad.refund_or_dispute",
                    status=f"entitlement_{updated.entitlement_status}",
                    detail=(
                        f"license_id={updated.license_id} "
                        f"refunded={updated.refunded_amount_cents}/{updated.amount_total_cents} {note}"
                    ),
                )
                return int(HTTPStatus.OK), {
                    "ok": True,
                    "ignored": True,
                    "sale_id": sale_id,
                    "entitlement_status": updated.entitlement_status,
                    "refunded_amount_cents": updated.refunded_amount_cents,
                    "amount_total_cents": updated.amount_total_cents,
                    "license_id": updated.license_id,
                    "updated": True,
                }
            queued = self.store.record_pending_reversal(
                provider="gumroad",
                event_id=rev_event_id,
                event_type="gumroad.refund_or_dispute",
                reversal_kind="dispute_created" if disputed else "refund",
                sale_id=sale_id,
                refund_amount_cents=None if disputed else gumroad_refunded_cents,
                is_cumulative_amount=True,
                full_refund_flag=refunded,
                note=note,
            )
            self.store.log_audit(
                provider="gumroad",
                event_id=sale_id,
                event_type="gumroad.refund_or_dispute",
                status="queued_for_reconciliation",
                detail=f"reversal_id={queued.id} {note}",
            )
            return int(HTTPStatus.OK), {
                "ok": True,
                "ignored": True,
                "sale_id": sale_id,
                "entitlement_status": "pending_reconciliation",
                "queued_for_reconciliation": True,
                "reversal_id": queued.id,
                "updated": False,
            }

        is_test_ping = str(params.get("test", "")).strip().lower() in ("true", "1", "yes")
        if is_test_ping and not self.config.allow_gumroad_test_fulfillment:
            sale_id = str(params.get("sale_id", "")).strip()
            self.store.log_audit(
                provider="gumroad",
                event_id=sale_id,
                event_type="gumroad.test_ping",
                status="ignored",
                detail="Gumroad test=true ping isolated from production fulfillments ledger.",
            )
            return int(HTTPStatus.OK), {"ok": True, "test": True, "ignored": True, "sale_id": sale_id}

        sale_id = str(params.get("sale_id", "")).strip()
        buyer_email = str(params.get("email", "")).strip()
        if not sale_id or not buyer_email:
            return int(HTTPStatus.BAD_REQUEST), {
                "ok": False,
                "error": "missing_fields",
                "message": "Gumroad payload must include sale_id and email.",
            }

        try:
            spec = resolve_sku_from_gumroad(
                product_permalink=str(params.get("product_permalink", "")),
                permalink=str(params.get("permalink", "")),
                sku=str(params.get("sku", "") or params.get("short_product_id", "")),
                product_name=str(params.get("product_name", "")),
            )
        except KeyError as exc:
            self.store.log_audit(
                provider="gumroad",
                event_id=sale_id,
                event_type="gumroad.ping",
                status="error",
                detail=str(exc),
            )
            return int(HTTPStatus.UNPROCESSABLE_ENTITY), {
                "ok": False,
                "error": "unknown_product",
                "message": str(exc),
            }

        custom_org = ""
        for form_key, form_val in params.items():
            low_k = str(form_key).strip().lower()
            if low_k in (
                "custom_fields[organization]",
                "custom_fields[company]",
                "custom_fields[org]",
                "custom_fields[company / organization]",
            ):
                if form_val is not None and str(form_val).strip():
                    custom_org = str(form_val).strip()
                    break
        if not custom_org and isinstance(params.get("custom_fields"), dict):
            cf = params["custom_fields"]
            for field_key, val in cf.items():
                if str(field_key).strip().lower() in (
                    "organization",
                    "company",
                    "org",
                    "company / organization",
                ):
                    if val is not None and str(val).strip():
                        custom_org = str(val).strip()
                        break

        buyer_org = (
            custom_org
            or str(params.get("full_name", "")).strip()
            or str(params.get("purchaser_name", "")).strip()
            or buyer_email
        )
        price_raw = params.get("price")
        raw_currency = str(params.get("currency", "") or "").strip().lower()
        offer_code = str(
            params.get("offer_code")
            or params.get("discount_code")
            or params.get("coupon")
            or ""
        ).strip()
        tax_cents = self._parse_non_negative_int(
            params.get("gumroad_tax") if params.get("gumroad_tax") is not None else params.get("tax")
        ) or 0

        reconciled = self._reconcile_charged_amount(
            spec=spec,
            raw_amount=price_raw,
            currency=raw_currency,
            buyer_email=buyer_email,
            sale_id=sale_id,
            amount_tax=tax_cents,
            has_offer_code=bool(offer_code),
        )
        if isinstance(reconciled, _ReconciliationError):
            return self._quarantine_order(
                provider="gumroad",
                event_id=f"gumroad:{sale_id}",
                event_type="gumroad.ping",
                err=reconciled,
            )
        amount_cents, currency = reconciled

        return self._fulfill_order(
            provider="gumroad",
            event_id=f"gumroad:{sale_id}",
            event_type="gumroad.ping",
            sale_id=sale_id,
            spec=spec,
            subscription_id=str(params.get("subscription_id") or ""),
            provisioning={**params, **_provisioning_fields(params)},
            buyer_email=buyer_email,
            buyer_org=buyer_org,
            amount_cents=amount_cents,
            currency=currency,
        )

    @staticmethod
    def _parse_gumroad_body(raw_body: bytes, *, content_type: str) -> dict[str, Any] | None:
        text = raw_body.decode("utf-8", errors="replace").strip()
        if not text:
            return None
        ct = (content_type or "").lower()
        if "application/json" in ct or text.startswith("{"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                return None
        try:
            qs = parse_qs(text, keep_blank_values=True)
            return {k: v[0] if v else "" for k, v in qs.items()}
        except Exception:
            return None

    def _verify_gumroad_auth(
        self,
        raw_body: bytes,
        params: dict[str, Any],
        *,
        headers: dict[str, str],
        query_params: dict[str, list[str]],
        now: int | None = None,
    ) -> bool:
        expected_seller = self.config.gumroad_seller_id.strip()
        expected_secret = self.config.gumroad_webhook_secret.strip()
        # Require a cryptographic/shared webhook secret — never accept bare seller_id alone
        if not expected_secret:
            return False

        if expected_seller:
            actual_seller = str(params.get("seller_id", "")).strip()
            if not actual_seller or not hmac.compare_digest(actual_seller, expected_seller):
                return False

        norm_headers = {k.lower(): v for k, v in headers.items()}
        sig_header = norm_headers.get("x-gumroad-signature", "").strip()
        if sig_header:
            return verify_gumroad_signature(
                raw_body,
                sig_header,
                expected_secret,
                tolerance_seconds=self.config.stripe_tolerance_seconds,
                now=now,
            )

        supplied_secret = (
            norm_headers.get("x-gumroad-secret", "").strip()
            or (query_params.get("token") or [""])[0].strip()
            or (query_params.get("secret") or [""])[0].strip()
            or str(params.get("secret", "")).strip()
        )
        if not supplied_secret or not hmac.compare_digest(supplied_secret, expected_secret):
            return False

        return True

    # --- Shared Idempotent Issuance & Email Delivery ---

    def _issued_from_record(self, spec: SkuSpec, record: FulfillmentRecord) -> IssuedLicense:
        """Reconstruct an IssuedLicense view from a persisted FulfillmentRecord for email retry."""
        payload: dict[str, Any] = {}
        try:
            _, payload = verify_token(record.license_token, self.issuer.public_key_pem)
        except LicenseIssuanceError:
            payload = {}
        issued_at = str(payload.get("issued_at") or record.created_at)
        expires_at = payload.get("expires_at")
        if spec.product_line == "mailveil":
            def utc_from_ms(value: int) -> str:
                return datetime.fromtimestamp(value / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            issued_at = utc_from_ms(payload["issuedAt"]) if "issuedAt" in payload else record.created_at
            expires_at = utc_from_ms(payload["expiresAt"]) if "expiresAt" in payload else "Expiration unavailable"
        return IssuedLicense(
            token=record.license_token,
            license_id=record.license_id,
            sku=spec.sku,
            product_line=spec.product_line,
            token_prefix=spec.token_prefix,
            tier=spec.tier,
            holder=record.buyer_org or record.buyer_email,
            email=record.buyer_email,
            issued_at=issued_at,
            expires_at=expires_at,
            payload=payload,
            public_key_b64url=self.issuer.public_key_b64url,
        )

    def _retry_unsent_email(
        self,
        *,
        provider: str,
        event_id: str,
        event_type: str,
        spec: SkuSpec,
        record: FulfillmentRecord,
    ) -> tuple[int, dict[str, Any]]:
        """Re-attempt email delivery for a persisted order whose email_sent flag is still 0."""
        if record.entitlement_status in ("refunded", "disputed"):
            self.store.log_audit(
                provider=provider,
                event_id=event_id,
                event_type=event_type,
                status="resend_blocked_revoked",
                detail=f"Blocked email retry for {record.entitlement_status} license {record.license_id}",
            )
            return int(HTTPStatus.OK), self._revoked_resend_response(record)

        stored_issued = self._issued_from_record(spec, record)
        try:
            delivery = self.mailer.send_license(spec, stored_issued, to_email=record.buyer_email)
        except MailDeliveryError as exc:
            self.store.mark_delivery_status(
                record.id,
                delivery_status="failed",
                email_provider=self.mailer.provider,
            )
            self.store.log_audit(
                provider=provider,
                event_id=event_id,
                event_type=event_type,
                status="email_retry_failed",
                detail=str(exc),
            )
            return int(HTTPStatus.INTERNAL_SERVER_ERROR), {
                "ok": False,
                "error": "email_delivery_failed",
                "delivery_status": "failed",
                "license_id": record.license_id,
                "message": "Existing license found, but email retry failed.",
            }

        if not delivery.ok:
            self.store.mark_delivery_status(
                record.id,
                delivery_status="failed",
                email_provider=delivery.provider,
                email_message_id=delivery.message_id,
            )
            self.store.log_audit(
                provider=provider,
                event_id=event_id,
                event_type=event_type,
                status="email_retry_failed",
                detail=delivery.detail or f"{delivery.provider} returned ok=False",
            )
            return int(HTTPStatus.INTERNAL_SERVER_ERROR), {
                "ok": False,
                "error": "email_delivery_failed",
                "delivery_status": "failed",
                "license_id": record.license_id,
                "message": "Existing license found, but email retry returned ok=False.",
            }

        new_delivery_status = "simulated" if getattr(delivery, "simulated", False) else "sent"
        record = self.store.mark_delivery_status(
            record.id,
            delivery_status=new_delivery_status,
            email_provider=delivery.provider,
            email_message_id=delivery.message_id,
        )
        self.store.log_audit(
            provider=provider,
            event_id=event_id,
            event_type=event_type,
            status="email_retry_simulated" if new_delivery_status == "simulated" else "email_retry_succeeded",
            detail=f"Delivery status={new_delivery_status} for previously unsent license {record.license_id}",
        )
        resp = self._fulfillment_response(record, already_fulfilled=True)
        resp["email_retried"] = True
        return int(HTTPStatus.OK), resp

    def _needs_delivery_retry(self, record: FulfillmentRecord) -> bool:
        """Return True if an existing fulfillment should retry email delivery."""
        if record.entitlement_status in ("refunded", "disputed"):
            return False
        if record.delivery_status == "sent" and record.email_sent:
            return False
        if record.delivery_status == "simulated" and bool(getattr(self.mailer, "is_dry_run", False)):
            return False
        return True

    def resend_license(self, *, provider: str, sale_id: str) -> tuple[int, dict[str, Any]]:
        """Idempotently resend the original license email unless refunded or disputed."""
        record = self.store.find_for_entitlement_update(
            provider,
            sale_id=sale_id,
            payment_intent_id=sale_id,
            session_id=sale_id,
        )
        if record is None:
            return int(HTTPStatus.NOT_FOUND), {
                "ok": False,
                "error": "fulfillment_not_found",
                "message": f"No fulfillment found for {provider}:{sale_id}.",
            }
        if record.entitlement_status in ("refunded", "disputed"):
            self.store.log_audit(
                provider=provider,
                event_id=record.event_id,
                event_type="manual.resend",
                status="resend_blocked_revoked",
                detail=f"Blocked manual resend for {record.entitlement_status} license {record.license_id}",
            )
            return int(HTTPStatus.CONFLICT), {
                "ok": False,
                "error": "entitlement_revoked",
                "entitlement_status": record.entitlement_status,
                "license_id": record.license_id,
                "message": f"Automated resend blocked: order is {record.entitlement_status}.",
            }
        spec = get_sku(record.sku)
        return self._retry_unsent_email(
            provider=provider,
            event_id=record.event_id,
            event_type="manual.resend",
            spec=spec,
            record=record,
        )

    def _fulfill_order(
        self,
        *,
        provider: str,
        event_id: str,
        event_type: str,
        sale_id: str,
        spec: SkuSpec,
        buyer_email: str,
        buyer_org: str,
        amount_cents: int,
        currency: str,
        payment_intent_id: str = "",
        session_id: str = "",
        charge_id: str = "",
        subscription_id: str = "",
        provisioning: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        with self._acquire_sale_lock(provider, sale_id, event_id):
            # Fast-path idempotency check before signing a new key
            existing = self.store.find_existing(
                provider,
                event_id,
                sale_id,
                payment_intent_id=payment_intent_id,
                session_id=session_id,
            )
            if existing is not None:
                if existing.entitlement_status in ("refunded", "disputed"):
                    self.store.log_audit(
                        provider=provider,
                        event_id=event_id,
                        event_type=event_type,
                        status="resend_blocked_revoked",
                        detail=f"Order {existing.license_id} is {existing.entitlement_status}; resend blocked.",
                    )
                    return int(HTTPStatus.OK), self._revoked_resend_response(existing)
                if self._needs_delivery_retry(existing):
                    return self._retry_unsent_email(
                        provider=provider,
                        event_id=event_id,
                        event_type=event_type,
                        spec=spec,
                        record=existing,
                    )
                self.store.log_audit(
                    provider=provider,
                    event_id=event_id,
                    event_type=event_type,
                    status="duplicate",
                    detail=f"Returning existing license {existing.license_id}",
                )
                return int(HTTPStatus.OK), self._fulfillment_response(
                    existing, already_fulfilled=True
                )

            extra: dict[str, Any] = {"order_ref": sale_id or event_id, "provider": provider}
            try:
                if spec.product_line == "mailveil":
                    fields = provisioning or {}
                    previous = self.store.latest_mailveil_token(provider, subscription_id)
                    if previous:
                        _, prior = verify_token(previous, self.issuer.public_key_pem, expected_prefix="MV1")
                        fields = {**prior, **fields}
                    extra.update(_mailveil_claims(fields))
                issued = self.issuer.issue(spec, org=buyer_org, email=buyer_email, extra_claims=extra)
            except (ValueError, LicenseIssuanceError):
                if spec.product_line != "mailveil":
                    raise
                return self._quarantine_order(
                    provider=provider, event_id=event_id, event_type=event_type,
                    err=_ReconciliationError(
                        reason="invalid_mailveil_provisioning",
                        detail="Review the purchased tenant domains and assigned mailbox roster.",
                        sku=spec.sku, buyer_email=buyer_email, sale_id=sale_id,
                        actual_amount_cents=amount_cents, expected_amount_cents=spec.unit_amount_cents,
                        currency=currency,
                    ),
                )

            record, created = self.store.save_or_get_existing(
                provider=provider,
                event_id=event_id,
                sale_id=sale_id,
                sku=spec.sku,
                product_line=spec.product_line,
                tier=spec.tier,
                buyer_email=buyer_email,
                buyer_org=buyer_org,
                amount_cents=amount_cents,
                currency=currency,
                license_id=issued.license_id,
                license_token=issued.token,
                payment_intent_id=payment_intent_id,
                session_id=session_id,
                charge_id=charge_id,
                subscription_id=subscription_id,
            )

            if not created:
                if record.entitlement_status in ("refunded", "disputed"):
                    self.store.log_audit(
                        provider=provider,
                        event_id=event_id,
                        event_type=event_type,
                        status="resend_blocked_revoked",
                        detail=f"Concurrent duplicate blocked for {record.entitlement_status} {record.license_id}",
                    )
                    return int(HTTPStatus.OK), self._revoked_resend_response(record)
                if self._needs_delivery_retry(record):
                    return self._retry_unsent_email(
                        provider=provider,
                        event_id=event_id,
                        event_type=event_type,
                        spec=spec,
                        record=record,
                    )
                self.store.log_audit(
                    provider=provider,
                    event_id=event_id,
                    event_type=event_type,
                    status="duplicate",
                    detail=f"Concurrent duplicate returned existing {record.license_id}",
                )
                return int(HTTPStatus.OK), self._fulfillment_response(
                    record, already_fulfilled=True
                )

            # If an out-of-order full refund or dispute arrived before this sale and was
            # automatically reconciled on insert, DO NOT email a license key!
            if record.entitlement_status in ("refunded", "disputed"):
                self.store.log_audit(
                    provider=provider,
                    event_id=event_id,
                    event_type=event_type,
                    status="delivery_blocked_reconciled_reversal",
                    detail=(
                        f"Reconciled out-of-order {record.entitlement_status} reversal for "
                        f"{record.license_id}; license delivery blocked."
                    ),
                )
                revoked_resp = self._revoked_resend_response(record)
                revoked_resp["already_fulfilled"] = False
                revoked_resp["reconciled_reversals"] = True
                return int(HTTPStatus.OK), revoked_resp

            try:
                delivery = self.mailer.send_license(spec, issued, to_email=buyer_email)
            except MailDeliveryError as exc:
                self.store.mark_delivery_status(
                    record.id,
                    delivery_status="failed",
                    email_provider=self.mailer.provider,
                )
                self.store.log_audit(
                    provider=provider,
                    event_id=event_id,
                    event_type=event_type,
                    status="email_failed",
                    detail=str(exc),
                )
                return int(HTTPStatus.INTERNAL_SERVER_ERROR), {
                    "ok": False,
                    "error": "email_delivery_failed",
                    "delivery_status": "failed",
                    "license_id": record.license_id,
                    "message": "License issued and persisted, but email dispatch failed.",
                }

            if not delivery.ok:
                self.store.mark_delivery_status(
                    record.id,
                    delivery_status="failed",
                    email_provider=delivery.provider,
                    email_message_id=delivery.message_id,
                )
                self.store.log_audit(
                    provider=provider,
                    event_id=event_id,
                    event_type=event_type,
                    status="email_failed",
                    detail=delivery.detail or f"{delivery.provider} returned ok=False",
                )
                return int(HTTPStatus.INTERNAL_SERVER_ERROR), {
                    "ok": False,
                    "error": "email_delivery_failed",
                    "delivery_status": "failed",
                    "license_id": record.license_id,
                    "message": "License issued and persisted, but email dispatch returned ok=False.",
                }

            new_delivery_status = "simulated" if getattr(delivery, "simulated", False) else "sent"
            record = self.store.mark_delivery_status(
                record.id,
                delivery_status=new_delivery_status,
                email_provider=delivery.provider,
                email_message_id=delivery.message_id,
            )
            self.store.log_audit(
                provider=provider,
                event_id=event_id,
                event_type=event_type,
                status="fulfilled_simulated" if new_delivery_status == "simulated" else "fulfilled",
                detail=f"sku={spec.sku} license_id={record.license_id} delivery_status={new_delivery_status}",
            )
            return int(HTTPStatus.OK), self._fulfillment_response(
                record, already_fulfilled=False
            )

    def _revoked_resend_response(self, record: FulfillmentRecord) -> dict[str, Any]:
        return {
            "ok": True,
            "already_fulfilled": True,
            "resend_blocked": True,
            "legal_entity": self.config.legal_entity,
            "provider": record.provider,
            "event_id": record.event_id,
            "sale_id": record.sale_id,
            "sku": record.sku,
            "tier": record.tier,
            "license_id": record.license_id,
            "email_sent": record.email_sent,
            "delivery_status": record.delivery_status,
            "entitlement_status": record.entitlement_status,
            "amount_total_cents": record.amount_total_cents,
            "refunded_amount_cents": record.refunded_amount_cents,
        }

    def _fulfillment_response(
        self, record: FulfillmentRecord, *, already_fulfilled: bool
    ) -> dict[str, Any]:
        resp: dict[str, Any] = {
            "ok": True,
            "already_fulfilled": already_fulfilled,
            "legal_entity": self.config.legal_entity,
            "provider": record.provider,
            "event_id": record.event_id,
            "sale_id": record.sale_id,
            "sku": record.sku,
            "tier": record.tier,
            "license_id": record.license_id,
            "email_sent": record.email_sent,
            "delivery_status": record.delivery_status,
            "entitlement_status": record.entitlement_status,
            "amount_total_cents": record.amount_total_cents,
            "refunded_amount_cents": record.refunded_amount_cents,
        }
        if self.config.include_token_in_response and record.entitlement_status in (
            "active",
            "partially_refunded",
        ):
            resp["license_token"] = record.license_token
        return resp


# ---------------------------------------------------------------------------
# Stdlib HTTP Server Layer
# ---------------------------------------------------------------------------


class BillingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying a bound BillingService instance."""

    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128

    def __init__(
        self,
        server_address: tuple[str, int],
        service: BillingService,
    ) -> None:
        self.service = service
        super().__init__(server_address, BillingRequestHandler)


class BillingRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler for /health, /webhooks/stripe, and /webhooks/gumroad."""

    server: BillingHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Structured minimal stderr log — scrub query parameters & tokens so secrets never leak
        rendered = sanitize_log_text(format % args)
        sys.stderr.write(f"[vergedocs-billing] {self.address_string()} - {rendered}\n")

    def _is_admin_authorized(self) -> bool:
        expected = self.server.service.config.admin_token.strip()
        if not expected:
            return False
        auth = (self.headers.get("Authorization") or "").strip()
        if not auth.lower().startswith("bearer "):
            return False
        supplied = auth[7:].strip()
        return bool(supplied) and hmac.compare_digest(supplied, expected)

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        encoded = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_chunked_body(self) -> bytes | None:
        """Read an HTTP/1.1 Transfer-Encoding: chunked request body up to MAX_REQUEST_BODY_BYTES."""
        chunks: list[bytes] = []
        total = 0
        while True:
            size_line = self.rfile.readline(1024)
            if not size_line:
                self._send_json(
                    int(HTTPStatus.BAD_REQUEST),
                    {"ok": False, "error": "invalid_chunked_encoding"},
                )
                return None
            size_token = size_line.split(b";", 1)[0].strip()
            try:
                chunk_size = int(size_token, 16)
            except ValueError:
                self._send_json(
                    int(HTTPStatus.BAD_REQUEST),
                    {"ok": False, "error": "invalid_chunked_encoding"},
                )
                return None
            if chunk_size < 0:
                self._send_json(
                    int(HTTPStatus.BAD_REQUEST),
                    {"ok": False, "error": "invalid_chunked_encoding"},
                )
                return None
            if chunk_size == 0:
                # Drain optional trailer headers until terminating CRLF, bounded to prevent slow-loris / DoS
                trailer_lines = 0
                while True:
                    trailer = self.rfile.readline(1024)
                    if not trailer or trailer in (b"\r\n", b"\n"):
                        break
                    trailer_lines += 1
                    if trailer_lines > MAX_CHUNKED_TRAILER_LINES:
                        self._send_json(
                            int(HTTPStatus.BAD_REQUEST),
                            {"ok": False, "error": "too_many_chunked_trailers"},
                        )
                        return None
                return b"".join(chunks)
            if total + chunk_size > MAX_REQUEST_BODY_BYTES:
                self._send_json(
                    int(HTTPStatus.REQUEST_ENTITY_TOO_LARGE),
                    {"ok": False, "error": "payload_too_large"},
                )
                return None
            data = self.rfile.read(chunk_size)
            if len(data) != chunk_size:
                self._send_json(
                    int(HTTPStatus.BAD_REQUEST),
                    {"ok": False, "error": "truncated_chunked_body"},
                )
                return None
            crlf = self.rfile.readline(4)
            if crlf not in (b"\r\n", b"\n"):
                self._send_json(
                    int(HTTPStatus.BAD_REQUEST),
                    {"ok": False, "error": "invalid_chunked_encoding"},
                )
                return None
            chunks.append(data)
            total += chunk_size

    def _read_body(self) -> bytes | None:
        te_header = (self.headers.get("Transfer-Encoding") or "").strip().lower()
        if "chunked" in te_header:
            return self._read_chunked_body()

        length_raw = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(length_raw)
        except ValueError:
            self._send_json(
                int(HTTPStatus.BAD_REQUEST),
                {"ok": False, "error": "invalid_content_length"},
            )
            return None
        if length < 0 or length > MAX_REQUEST_BODY_BYTES:
            self._send_json(
                int(HTTPStatus.REQUEST_ENTITY_TOO_LARGE),
                {"ok": False, "error": "payload_too_large"},
            )
            return None
        return self.rfile.read(length) if length > 0 else b""

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/health", "/healthz"):
            self._send_json(
                int(HTTPStatus.OK),
                self.server.service.health(authenticated=self._is_admin_authorized()),
            )
            return
        self._send_json(
            int(HTTPStatus.NOT_FOUND),
            {"ok": False, "error": "not_found", "path": parsed.path},
        )

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path not in ("/webhooks/stripe", "/webhooks/gumroad"):
            self._send_json(
                int(HTTPStatus.NOT_FOUND),
                {"ok": False, "error": "not_found", "path": parsed.path},
            )
            return

        body = self._read_body()
        if body is None:
            return

        if parsed.path == "/webhooks/stripe":
            status, resp = self.server.service.handle_stripe_webhook(
                body,
                self.headers.get("Stripe-Signature"),
            )
            self._send_json(status, resp)
            return

        header_map = {k: v for k, v in self.headers.items()}
        query_map = parse_qs(parsed.query)
        status, resp = self.server.service.handle_gumroad_webhook(
            body,
            content_type=self.headers.get("Content-Type", ""),
            headers=header_map,
            query_params=query_map,
        )
        self._send_json(status, resp)


def _parse_json_str_map_env(env_var: str) -> dict[str, str]:
    raw = os.environ.get(env_var, "").strip()
    if not raw:
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError(f"{env_var} must be a JSON object mapping provider IDs to SKUs.")
    return {str(k).strip(): str(v).strip() for k, v in parsed.items() if str(k).strip() and str(v).strip()}


def build_service_from_env() -> BillingService:
    """Construct a BillingService from environment variables with fail-fast production guards."""
    billing_env = (os.environ.get("VERGEDOCS_BILLING_ENV", "production") or "production").strip().lower()
    allow_dry_run = os.environ.get("VERGEDOCS_ALLOW_DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    allow_unverified_key = os.environ.get(
        "VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY", ""
    ).strip().lower() in {"1", "true", "yes"}

    private_key = load_private_key_from_env()
    issuer = LicenseIssuer(private_key)
    mailer = LicenseMailer(MailerConfig.from_env())

    # Production startup locks — validate BEFORE opening SQLite or accepting traffic:
    # 1. Dry-run mailer forbidden in production (and requires VERGEDOCS_ALLOW_DRY_RUN=1 in non-prod)
    validate_mailer_for_environment(
        mailer,
        environment=billing_env,
        allow_dry_run=allow_dry_run,
    )
    # 2. Ed25519 signing key must derive PRODUCTION_PUBLIC_KEY_B64URL in production
    #    (override permitted ONLY in non-production with explicit VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY=1)
    accepted_keys_raw = os.environ.get("VERGEDOCS_ACCEPTED_PUBLIC_KEYS", "").strip()
    if accepted_keys_raw and billing_env != "production":
        accepted_keys = tuple(k.strip() for k in accepted_keys_raw.split(",") if k.strip())
    else:
        accepted_keys = (PRODUCTION_PUBLIC_KEY_B64URL,)

    require_key_match = billing_env == "production" or not allow_unverified_key
    if require_key_match:
        verify_signing_key_matches_manifest(issuer, expected_public_keys=accepted_keys)

    db_path = os.environ.get("VERGEDOCS_FULFILLMENTS_DB", "fulfillments.db")
    store = FulfillmentStore(db_path)
    config = BillingConfig(
        stripe_webhook_secret=os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip(),
        stripe_tolerance_seconds=int(
            os.environ.get("STRIPE_TOLERANCE_SECONDS", str(DEFAULT_STRIPE_TOLERANCE_SECONDS))
        ),
        gumroad_seller_id=os.environ.get("GUMROAD_SELLER_ID", "").strip(),
        gumroad_webhook_secret=os.environ.get("GUMROAD_WEBHOOK_SECRET", "").strip(),
        admin_token=os.environ.get("VERGEDOCS_ADMIN_TOKEN", "").strip(),
        include_token_in_response=os.environ.get(
            "VERGEDOCS_DEBUG_RETURN_TOKEN", ""
        ).strip().lower()
        in {"1", "true", "yes"},
        allow_gumroad_test_fulfillment=os.environ.get(
            "VERGEDOCS_ALLOW_GUMROAD_TEST", ""
        ).strip().lower()
        in {"1", "true", "yes"},
        legal_entity=get_legal_entity(),
        environment=billing_env,
        allow_dry_run=(allow_dry_run and billing_env != "production"),
        require_production_key_match=require_key_match,
        accepted_public_keys=accepted_keys,
        stripe_secret_key=os.environ.get("STRIPE_SECRET_KEY", "").strip(),
        require_provider_line_items=True if billing_env in ("production", "staging") else None,
        stripe_price_id_to_sku=_parse_json_str_map_env("VERGEDOCS_STRIPE_PRICE_MAP_JSON"),
        stripe_product_id_to_sku=_parse_json_str_map_env("VERGEDOCS_STRIPE_PRODUCT_MAP_JSON"),
    )
    return BillingService(issuer=issuer, store=store, mailer=mailer, config=config)


def make_shutdown_handler(httpd: ThreadingHTTPServer):
    """Return a signal handler that stops serve_forever() off the main thread (no deadlock)."""

    def _shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    return _shutdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vergedocs-billing-server",
        description="VergeDocs zero-touch Stripe & Gumroad Ed25519 license fulfillment server.",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("VERGEDOCS_BILLING_HOST", "127.0.0.1"),
        help="Bind host (default: 127.0.0.1; set VERGEDOCS_BILLING_HOST=0.0.0.0 in Docker).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("VERGEDOCS_BILLING_PORT", "8088")),
        help="Bind port (default: 8088).",
    )
    args = parser.parse_args(argv)

    service = build_service_from_env()
    httpd = BillingHTTPServer((args.host, args.port), service)

    _shutdown = make_shutdown_handler(httpd)
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    sys.stderr.write(
        f"[vergedocs-billing] Listening on http://{args.host}:{args.port} "
        f"(skus={len(SKUS)}, pubkey={service.issuer.public_key_b64url}, "
        f"mailer={service.mailer.provider})\n"
    )
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
        service.store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
