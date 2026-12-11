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
from contextlib import contextmanager
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from catalog import (
    BRAND_NAME,
    SKUS,
    SkuSpec,
    get_legal_entity,
    get_sku,
    resolve_sku_from_gumroad,
)
from license_issuer import (
    IssuedLicense,
    LicenseIssuanceError,
    LicenseIssuer,
    load_private_key_from_env,
    verify_token,
)
from mailer import LicenseMailer, MailDeliveryError, MailerConfig
from store import FulfillmentRecord, FulfillmentStore

SERVER_VERSION = "1.0.0"
DEFAULT_STRIPE_TOLERANCE_SECONDS = 300  # 5 minutes
MAX_REQUEST_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB
MAX_CHUNKED_TRAILER_LINES = 64
MAX_SALE_LOCKS = 1024
_QUERY_SCRUB_RE = re.compile(r"(/[^\s?\"']*)\?[^\s\"']*")
_SECRET_PARAM_SCRUB_RE = re.compile(r"((?:token|secret|key)=)[^\s&\"']+", re.IGNORECASE)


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


class BillingService:
    """Core fulfillment service orchestrating webhooks, Ed25519 issuance, SQLite, and email."""

    def __init__(
        self,
        *,
        issuer: LicenseIssuer,
        store: FulfillmentStore,
        mailer: LicenseMailer,
        config: BillingConfig,
    ) -> None:
        self.issuer = issuer
        self.store = store
        self.mailer = mailer
        self.config = config
        self._sale_locks_guard = threading.Lock()
        self._sale_locks: dict[str, threading.Lock] = {}
        self._sale_lock_refs: dict[str, int] = {}

    def _prune_idle_sale_locks_locked(self, *, keep_key: str | None = None) -> None:
        """Evict idle unlocked entries from _sale_locks when above MAX_SALE_LOCKS (caller holds guard)."""
        if len(self._sale_locks) < MAX_SALE_LOCKS:
            return
        idle_keys = [
            k
            for k, lk in self._sale_locks.items()
            if k != keep_key and self._sale_lock_refs.get(k, 0) <= 0 and not lk.locked()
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
        lock_key = f"{provider}:{sale_id or event_id}"
        with self._sale_locks_guard:
            self._prune_idle_sale_locks_locked(keep_key=lock_key)
            lock = self._sale_locks.get(lock_key)
            if lock is None:
                lock = threading.Lock()
                self._sale_locks[lock_key] = lock
            self._sale_lock_refs[lock_key] = self._sale_lock_refs.get(lock_key, 0) + 1
        try:
            with lock:
                yield lock
        finally:
            with self._sale_locks_guard:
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
            "legal_entity": self.config.legal_entity,
            "catalog_skus": len(SKUS),
            "public_key_b64url": self.issuer.public_key_b64url,
            "mail_provider": self.mailer.provider,
            "fulfillments_count": self.store.count_fulfillments(),
        }

    # --- Stripe Event Parsing & Fulfillment ---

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

        if event_type not in ("checkout.session.completed", "invoice.paid"):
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

        if event_type == "checkout.session.completed":
            # Fail closed on missing or unpaid payment_status
            payment_status = str(data_obj.get("payment_status") or "").strip().lower()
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
            extracted = self._extract_stripe_checkout_order(data_obj)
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

        spec, buyer_email, buyer_org, sale_id, amount_cents, currency = extracted
        return self._fulfill_order(
            provider="stripe",
            event_id=event_id,
            event_type=event_type,
            sale_id=sale_id,
            spec=spec,
            buyer_email=buyer_email,
            buyer_org=buyer_org,
            amount_cents=amount_cents,
            currency=currency,
        )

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

    def _extract_stripe_checkout_order(
        self, obj: dict[str, Any]
    ) -> tuple[SkuSpec, str, str, str, int, str] | None:
        meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        candidates: list[str] = [
            str(meta.get("sku", "")).strip(),
            str(meta.get("checkout_slot", "")).strip(),
            str(obj.get("client_reference_id", "") or "").strip(),
        ]
        line_items = obj.get("line_items")
        if isinstance(line_items, dict) and isinstance(line_items.get("data"), list):
            for item in line_items["data"]:
                if not isinstance(item, dict):
                    continue
                price = item.get("price") if isinstance(item.get("price"), dict) else {}
                price_meta = (
                    price.get("metadata") if isinstance(price.get("metadata"), dict) else {}
                )
                candidates.extend(
                    [
                        str(price_meta.get("sku", "")).strip(),
                        str(price.get("lookup_key", "") or "").strip(),
                    ]
                )
                prod = price.get("product")
                if isinstance(prod, dict) and isinstance(prod.get("metadata"), dict):
                    candidates.append(str(prod["metadata"].get("sku", "")).strip())

        spec = self._resolve_sku_from_stripe_candidates(candidates)
        if spec is None:
            return None

        cust = obj.get("customer_details") if isinstance(obj.get("customer_details"), dict) else {}
        buyer_email = str(
            cust.get("email") or obj.get("customer_email") or meta.get("email") or ""
        ).strip()
        if not buyer_email:
            return None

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
            or buyer_email
        )
        sale_id = str(obj.get("payment_intent") or obj.get("id") or "").strip()
        raw_amount = obj.get("amount_total")
        amount_cents = int(raw_amount) if raw_amount is not None else spec.unit_amount_cents
        currency = str(obj.get("currency") or "usd").strip().lower()
        return spec, buyer_email, buyer_org, sale_id, amount_cents, currency

    def _extract_stripe_invoice_order(
        self, obj: dict[str, Any]
    ) -> tuple[SkuSpec, str, str, str, int, str] | None:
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
        candidates: list[str] = [
            str(meta.get("sku", "")).strip(),
            str(meta.get("checkout_slot", "")).strip(),
            str(sub_meta.get("sku", "")).strip(),
            str(sub_meta.get("checkout_slot", "")).strip(),
            str(parent_sub_meta.get("sku", "")).strip(),
            str(parent_sub_meta.get("checkout_slot", "")).strip(),
        ]
        lines = obj.get("lines")
        if isinstance(lines, dict) and isinstance(lines.get("data"), list):
            for line in lines["data"]:
                if not isinstance(line, dict):
                    continue
                lmeta = line.get("metadata") if isinstance(line.get("metadata"), dict) else {}
                price = line.get("price") if isinstance(line.get("price"), dict) else {}
                pmeta = price.get("metadata") if isinstance(price.get("metadata"), dict) else {}
                # Stripe API 2025-03-31.basil+ pricing.price_details.price
                pricing = line.get("pricing") if isinstance(line.get("pricing"), dict) else {}
                price_details = (
                    pricing.get("price_details")
                    if isinstance(pricing.get("price_details"), dict)
                    else {}
                )
                pd_price = (
                    price_details.get("price")
                    if isinstance(price_details.get("price"), dict)
                    else {}
                )
                pd_meta = (
                    pd_price.get("metadata")
                    if isinstance(pd_price.get("metadata"), dict)
                    else {}
                )
                candidates.extend(
                    [
                        str(lmeta.get("sku", "")).strip(),
                        str(lmeta.get("checkout_slot", "")).strip(),
                        str(pmeta.get("sku", "")).strip(),
                        str(price.get("lookup_key", "") or "").strip(),
                        str(pd_meta.get("sku", "")).strip(),
                        str(pd_price.get("lookup_key", "") or "").strip(),
                    ]
                )

        spec = self._resolve_sku_from_stripe_candidates(candidates)
        if spec is None:
            return None

        buyer_email = str(obj.get("customer_email") or meta.get("email") or "").strip()
        if not buyer_email:
            return None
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
        billing_reason = str(obj.get("billing_reason") or "").strip().lower()
        if billing_reason == "manual":
            # Use Stripe invoice_id as idempotent sale_id for manual PO/ACH/Wire invoices
            sale_id = str(obj.get("id") or obj.get("payment_intent") or obj.get("charge") or "").strip()
        else:
            sale_id = str(obj.get("payment_intent") or obj.get("id") or obj.get("charge") or "").strip()
        raw_amount = obj.get("amount_paid")
        if raw_amount is None:
            raw_amount = obj.get("total")
        amount_cents = int(raw_amount) if raw_amount is not None else spec.unit_amount_cents
        currency = str(obj.get("currency") or "usd").strip().lower()
        return spec, buyer_email, buyer_org, sale_id, amount_cents, currency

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
        if refunded or disputed:
            sale_id = str(params.get("sale_id", "")).strip()
            self.store.log_audit(
                provider="gumroad",
                event_id=sale_id,
                event_type="gumroad.refund_or_dispute",
                status="ignored",
                detail="Refunded or disputed ping ignored.",
            )
            return int(HTTPStatus.OK), {"ok": True, "ignored": True, "sale_id": sale_id}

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
        try:
            amount_cents = int(price_raw) if price_raw is not None and str(price_raw).strip() != "" else spec.unit_amount_cents
        except (TypeError, ValueError):
            amount_cents = spec.unit_amount_cents
        currency = str(params.get("currency", "usd")).strip().lower() or "usd"

        return self._fulfill_order(
            provider="gumroad",
            event_id=f"gumroad:{sale_id}",
            event_type="gumroad.ping",
            sale_id=sale_id,
            spec=spec,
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
        return IssuedLicense(
            token=record.license_token,
            license_id=record.license_id,
            sku=spec.sku,
            product_line=spec.product_line,
            token_prefix=spec.token_prefix,
            tier=spec.tier,
            holder=record.buyer_org or record.buyer_email,
            email=record.buyer_email,
            issued_at=str(payload.get("issued_at") or record.created_at),
            expires_at=payload.get("expires_at"),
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
        stored_issued = self._issued_from_record(spec, record)
        try:
            delivery = self.mailer.send_license(spec, stored_issued, to_email=record.buyer_email)
        except MailDeliveryError as exc:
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
                "license_id": record.license_id,
                "message": "Existing license found, but email retry failed.",
            }

        if not delivery.ok:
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
                "license_id": record.license_id,
                "message": "Existing license found, but email retry returned ok=False.",
            }

        record = self.store.mark_email_sent(
            record.id,
            email_provider=delivery.provider,
            email_message_id=delivery.message_id,
        )
        self.store.log_audit(
            provider=provider,
            event_id=event_id,
            event_type=event_type,
            status="email_retry_succeeded",
            detail=f"Delivered previously unsent license {record.license_id}",
        )
        resp = self._fulfillment_response(record, already_fulfilled=True)
        resp["email_retried"] = True
        return int(HTTPStatus.OK), resp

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
    ) -> tuple[int, dict[str, Any]]:
        with self._acquire_sale_lock(provider, sale_id, event_id):
            # Fast-path idempotency check before signing a new key
            existing = self.store.find_existing(provider, event_id, sale_id)
            if existing is not None:
                if not existing.email_sent:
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

            issued = self.issuer.issue(
                spec,
                org=buyer_org,
                email=buyer_email,
                extra_claims={"order_ref": sale_id or event_id, "provider": provider},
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
            )

            if not created:
                if not record.email_sent:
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

            try:
                delivery = self.mailer.send_license(spec, issued, to_email=buyer_email)
            except MailDeliveryError as exc:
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
                    "license_id": record.license_id,
                    "message": "License issued and persisted, but email dispatch failed.",
                }

            if not delivery.ok:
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
                    "license_id": record.license_id,
                    "message": "License issued and persisted, but email dispatch returned ok=False.",
                }

            record = self.store.mark_email_sent(
                record.id,
                email_provider=delivery.provider,
                email_message_id=delivery.message_id,
            )
            self.store.log_audit(
                provider=provider,
                event_id=event_id,
                event_type=event_type,
                status="fulfilled",
                detail=f"sku={spec.sku} license_id={record.license_id}",
            )
            return int(HTTPStatus.OK), self._fulfillment_response(
                record, already_fulfilled=False
            )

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
        }
        if self.config.include_token_in_response:
            resp["license_token"] = record.license_token
        return resp


# ---------------------------------------------------------------------------
# Stdlib HTTP Server Layer
# ---------------------------------------------------------------------------


class BillingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying a bound BillingService instance."""

    allow_reuse_address = True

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


def build_service_from_env() -> BillingService:
    """Construct a production BillingService from environment variables."""
    private_key = load_private_key_from_env()
    issuer = LicenseIssuer(private_key)
    db_path = os.environ.get("VERGEDOCS_FULFILLMENTS_DB", "fulfillments.db")
    store = FulfillmentStore(db_path)
    mailer = LicenseMailer(MailerConfig.from_env())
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
        default=os.environ.get("VERGEDOCS_BILLING_HOST", "0.0.0.0"),
        help="Bind host (default: 0.0.0.0).",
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
