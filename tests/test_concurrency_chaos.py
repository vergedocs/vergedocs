"""True Multi-Threaded Concurrency Race-Condition Chaos Suite for VergeDocs Billing Server.

Spins up a live `BillingHTTPServer` backed by a real on-disk SQLite WAL database
and fires synchronized multi-threaded webhook storms via `threading.Barrier` to
prove:
  1. 30 simultaneous threads delivering the EXACT SAME Stripe
     `checkout.session.completed` `event_id` within the same millisecond:
     -> ZERO SQLite OperationalError ("database is locked")
     -> ZERO HTTP 500s / connection drops
     -> EXACTLY 1 email sent & EXACTLY 1 license minted
  2. 30 simultaneous threads delivering 30 DISTINCT `event_id`s sharing the
     EXACT SAME `payment_intent` (`sale_id`) within the same millisecond:
     -> ZERO SQLite OperationalError / HTTP 500s
     -> EXACTLY 1 email sent & EXACTLY 1 license minted
  3. 30 simultaneous threads delivering a mixed storm (10 distinct orders × 3
     concurrent retries each, including mixed `sale_id` + empty `payment_intent`
     same-event races) with realistic simulated SMTP latency:
     -> ZERO SQLite OperationalError / HTTP 500s
     -> EXACTLY 10 emails sent & EXACTLY 10 unique licenses minted

Copyright (c) 2026 VergeDocs
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import importlib.util
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BILLING_DIR = REPO_ROOT / "billing-server"


def _load_billing_modules() -> tuple[Any, Any, Any, Any, Any]:
    path_str = str(BILLING_DIR)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

    def _load(name: str, filename: str) -> Any:
        if name in sys.modules:
            return sys.modules[name]
        spec = importlib.util.spec_from_file_location(name, BILLING_DIR / filename)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod

    catalog = _load("catalog", "catalog.py")
    license_issuer = _load("license_issuer", "license_issuer.py")
    store = _load("store", "store.py")
    mailer = _load("mailer", "mailer.py")
    webhook_server = _load("webhook_server", "webhook_server.py")
    return catalog, license_issuer, store, mailer, webhook_server


catalog_mod, issuer_mod, store_mod, mailer_mod, webhook_mod = _load_billing_modules()

WEBHOOK_SECRET = "whsec_chaos_test_secret_2026"


class _SlowDeterministicMailer:
    """Thread-safe test mailer that injects realistic I/O latency to maximize race windows."""

    provider = "chaos-mock"

    def __init__(self, delay_seconds: float = 0.015) -> None:
        self._delay = delay_seconds
        self._lock = threading.Lock()
        self.sent_emails: list[dict[str, Any]] = []

    def send_license(self, spec: Any, issued: Any, *, to_email: str) -> Any:
        time.sleep(self._delay)
        with self._lock:
            idx = len(self.sent_emails) + 1
            self.sent_emails.append(
                {
                    "seq": idx,
                    "to_email": to_email,
                    "sku": spec.sku,
                    "license_id": issued.license_id,
                    "token": issued.token,
                }
            )
        return mailer_mod.DeliveryResult(
            ok=True,
            provider=self.provider,
            message_id=f"chaos-msg-{idx}",
            detail="Delivered by chaos test mailer",
        )


def _sign_stripe_payload(raw_body: bytes, secret: str = WEBHOOK_SECRET) -> str:
    ts = int(time.time())
    signed = f"{ts}.".encode("ascii") + raw_body
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def _build_checkout_event(
    *,
    event_id: str,
    payment_intent: str | None,
    session_id: str = "cs_test_chaos_001",
    sku: str = "fire_1099_firm",
    email: str = "ops@example-firm.test",
    org: str = "Northwind Advisory LLP",
) -> bytes:
    obj: dict[str, Any] = {
        "id": session_id,
        "payment_status": "paid",
        "amount_total": 14900,
        "currency": "usd",
        "customer_details": {"email": email, "name": org},
        "metadata": {"sku": sku, "org": org},
    }
    if payment_intent is not None:
        obj["payment_intent"] = payment_intent
    payload = {
        "id": event_id,
        "type": "checkout.session.completed",
        "data": {"object": obj},
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _post_webhook(port: int, raw_body: bytes, sig_header: str) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request(
            "POST",
            "/webhooks/stripe",
            body=raw_body,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": sig_header,
                "Content-Length": str(len(raw_body)),
            },
        )
        resp = conn.getresponse()
        body_bytes = resp.read()
        return resp.status, json.loads(body_bytes.decode("utf-8"))
    finally:
        conn.close()


def _start_live_server(
    tmp_path: Path, *, mailer_delay: float = 0.015
) -> tuple[Any, threading.Thread, Any, Any, int]:
    priv_pem, _ = issuer_mod.generate_keypair()
    issuer = issuer_mod.LicenseIssuer(priv_pem)
    db_file = tmp_path / "chaos_fulfillments.db"
    store = store_mod.FulfillmentStore(db_file)
    mailer = _SlowDeterministicMailer(delay_seconds=mailer_delay)
    cfg = webhook_mod.BillingConfig(
        stripe_webhook_secret=WEBHOOK_SECRET,
        include_token_in_response=True,
    )
    service = webhook_mod.BillingService(
        issuer=issuer, store=store, mailer=mailer, config=cfg
    )
    httpd = webhook_mod.BillingHTTPServer(("127.0.0.1", 0), service)
    port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread, store, mailer, port


def test_chaos_30_concurrent_threads_exact_same_event_id(tmp_path: Path) -> None:
    """30 simultaneous threads firing the exact same Stripe event_id within 1ms -> 1 license, 1 email, 0 500s."""
    httpd, thread, store, mailer, port = _start_live_server(tmp_path, mailer_delay=0.02)
    n_threads = 30
    barrier = threading.Barrier(n_threads)
    raw_body = _build_checkout_event(
        event_id="evt_chaos_same_id_001",
        payment_intent="pi_chaos_same_id_001",
    )
    sig = _sign_stripe_payload(raw_body)

    def _worker(_idx: int) -> tuple[int, dict[str, Any]]:
        barrier.wait(timeout=10)
        return _post_webhook(port, raw_body, sig)

    try:
        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(_worker, range(n_threads)))
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        store.close()

    statuses = [status for status, _ in results]
    bodies = [body for _, body in results]

    assert all(s == 200 for s in statuses), f"Expected all HTTP 200, got statuses={statuses}"
    assert all(b.get("ok") is True for b in bodies)
    created_flags = [b.get("already_fulfilled") is False for b in bodies]
    assert sum(created_flags) == 1, f"Expected exactly 1 fresh creation, got {sum(created_flags)}"
    license_ids = {b["license_id"] for b in bodies}
    tokens = {b["license_token"] for b in bodies}
    assert len(license_ids) == 1, f"Multiple distinct licenses minted under race: {license_ids}"
    assert len(tokens) == 1, "Multiple distinct license tokens returned under race"
    assert len(mailer.sent_emails) == 1, f"Expected exactly 1 email sent, got {len(mailer.sent_emails)}"

    # Re-open SQLite DB from disk to prove persisted count == 1
    verify_store = store_mod.FulfillmentStore(tmp_path / "chaos_fulfillments.db")
    try:
        assert verify_store.count_fulfillments() == 1
    finally:
        verify_store.close()


def test_chaos_30_concurrent_threads_distinct_events_same_payment_intent(tmp_path: Path) -> None:
    """30 simultaneous threads firing 30 distinct event_ids sharing the exact same payment_intent -> 1 license, 1 email."""
    httpd, thread, store, mailer, port = _start_live_server(tmp_path, mailer_delay=0.02)
    n_threads = 30
    barrier = threading.Barrier(n_threads)
    payloads = []
    for idx in range(n_threads):
        body = _build_checkout_event(
            event_id=f"evt_chaos_distinct_{idx:03d}",
            payment_intent="pi_chaos_shared_intent_999",
            session_id=f"cs_test_shared_{idx:03d}",
        )
        payloads.append((body, _sign_stripe_payload(body)))

    def _worker(idx: int) -> tuple[int, dict[str, Any]]:
        body, sig = payloads[idx]
        barrier.wait(timeout=10)
        return _post_webhook(port, body, sig)

    try:
        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(_worker, range(n_threads)))
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        store.close()

    statuses = [status for status, _ in results]
    bodies = [body for _, body in results]

    assert all(s == 200 for s in statuses), f"Expected all HTTP 200, got statuses={statuses}"
    assert all(b.get("ok") is True for b in bodies)
    created_flags = [b.get("already_fulfilled") is False for b in bodies]
    assert sum(created_flags) == 1, f"Expected exactly 1 fresh creation, got {sum(created_flags)}"
    license_ids = {b["license_id"] for b in bodies}
    assert len(license_ids) == 1, f"Multiple distinct licenses minted for same payment_intent: {license_ids}"
    assert len(mailer.sent_emails) == 1, f"Expected exactly 1 email sent, got {len(mailer.sent_emails)}"

    verify_store = store_mod.FulfillmentStore(tmp_path / "chaos_fulfillments.db")
    try:
        assert verify_store.count_fulfillments() == 1
    finally:
        verify_store.close()


def test_chaos_30_concurrent_threads_mixed_orders_and_event_vs_sale_race(tmp_path: Path) -> None:
    """30 simultaneous threads across 10 orders (3 retries each, including mixed missing/present payment_intent)."""
    httpd, thread, store, mailer, port = _start_live_server(tmp_path, mailer_delay=0.01)
    n_orders = 10
    retries_per_order = 3
    n_threads = n_orders * retries_per_order
    barrier = threading.Barrier(n_threads)

    jobs: list[tuple[int, bytes, str]] = []
    for order_idx in range(n_orders):
        for retry_idx in range(retries_per_order):
            # Intentionally alternate present payment_intent vs absent payment_intent
            # on the SAME event_id to stress cross-key lock ordering!
            pi = f"pi_mixed_{order_idx:03d}" if retry_idx % 2 == 0 else None
            body = _build_checkout_event(
                event_id=f"evt_mixed_{order_idx:03d}",
                payment_intent=pi,
                session_id=f"cs_mixed_{order_idx:03d}",
                email=f"buyer{order_idx}@example-firm.test",
                org=f"Firm {order_idx}",
            )
            jobs.append((order_idx, body, _sign_stripe_payload(body)))

    def _worker(idx: int) -> tuple[int, int, dict[str, Any]]:
        order_idx, body, sig = jobs[idx]
        barrier.wait(timeout=10)
        status, resp = _post_webhook(port, body, sig)
        return order_idx, status, resp

    try:
        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(_worker, range(n_threads)))
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        store.close()

    assert all(status == 200 for _, status, _ in results)
    by_order: dict[int, set[str]] = {}
    for order_idx, _status, body in results:
        assert body.get("ok") is True
        by_order.setdefault(order_idx, set()).add(body["license_id"])

    assert len(by_order) == n_orders
    for order_idx, lic_ids in by_order.items():
        assert len(lic_ids) == 1, f"Order {order_idx} minted multiple licenses under race: {lic_ids}"
    assert len(mailer.sent_emails) == n_orders, (
        f"Expected exactly {n_orders} emails sent across mixed storm, got {len(mailer.sent_emails)}"
    )

    verify_store = store_mod.FulfillmentStore(tmp_path / "chaos_fulfillments.db")
    try:
        assert verify_store.count_fulfillments() == n_orders
    finally:
        verify_store.close()
