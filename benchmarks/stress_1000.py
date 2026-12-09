#!/usr/bin/env python3
"""VergeDocs 1,000-Request Concurrent Stress Benchmark.

Spins up live loopback VergeDocs Airgap (`airgap-engine/server.py`) and
VergeDocs Billing (`billing-server/webhook_server.py`) HTTP servers on ephemeral
ports, runs 1,000 concurrent requests (500 Airgap /v1/extract + 500 Billing
webhooks), asserts 0 unexpected errors, and writes `stress_results.json`.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import http.client
import json
import math
import platform
import sys
import tempfile
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parent
AIRGAP_DIR = REPO_ROOT / "airgap-engine"
BILLING_DIR = REPO_ROOT / "billing-server"
CORPUS_DIR = BENCH_DIR / "corpus"

for d in (str(AIRGAP_DIR), str(BILLING_DIR)):
    if d not in sys.path:
        sys.path.insert(0, d)

import license_manager as airgap_lm  # noqa: E402
import server as airgap_server  # noqa: E402
from license_issuer import LicenseIssuer, generate_keypair as billing_gen_keys  # noqa: E402
from mailer import LicenseMailer, MailerConfig  # noqa: E402
from store import FulfillmentStore  # noqa: E402
from webhook_server import (  # noqa: E402
    BillingConfig,
    BillingHTTPServer,
    BillingRequestHandler,
    BillingService,
    build_stripe_signature_header,
)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def _load_airgap_samples() -> list[tuple[str, bytes, str]]:
    samples: list[tuple[str, bytes, str]] = []
    corpus_files = [
        ("construction_schedule.xer", "/v1/extract?chunk_max_tokens=256"),
        ("network_architecture.vsdx", "/v1/extract"),
        ("financial_ledger.ods", "/v1/extract"),
        ("legal_brief.rtf", "/v1/extract?redact=strict"),
        ("irs_fire_1099.txt", "/v1/extract?redact=tax_1099"),
        ("ediscovery_thread.eml", "/v1/extract?redact=strict"),
    ]
    for fname, path in corpus_files:
        fp = CORPUS_DIR / fname
        if fp.is_file():
            samples.append((fname, fp.read_bytes(), path))
    if not samples:
        samples.append(("metrics.csv", b"id,name,val\n1,alpha,100\n2,beta,200\n", "/v1/extract"))
    return samples


def run_stress_1000(
    *,
    airgap_count: int = 500,
    billing_count: int = 500,
    max_workers: int = 24,
) -> dict[str, Any]:
    samples = _load_airgap_samples()

    # 1. Start live Airgap server
    ag_priv, ag_pub = airgap_lm.generate_keypair()
    ag_token = airgap_lm.issue_license(ag_priv, org="Stress Benchmark Enclave", tier="sovereign", max_cores=16)
    lm = airgap_lm.LicenseManager(license_token=ag_token, public_key=ag_pub, eval_mode=False)
    ag_srv = airgap_server.create_server("127.0.0.1", 0, license_manager=lm, quiet_logs=True)
    ag_port = ag_srv.server_address[1]
    ag_thread = threading.Thread(target=ag_srv.serve_forever, daemon=True)
    ag_thread.start()

    # 2. Start live Billing server
    tmp_dir = tempfile.TemporaryDirectory(prefix="vd_stress_")
    db_path = Path(tmp_dir.name) / "stress_fulfillments.db"
    b_priv, _ = billing_gen_keys()
    issuer = LicenseIssuer(b_priv)
    store = FulfillmentStore(db_path)
    mailer = LicenseMailer(MailerConfig(provider="dry_run"))
    stripe_secret = "whsec_stress_test_secret_2026"
    gumroad_seller = "seller_stress_2026"
    gumroad_secret = "gr_stress_secret_2026"
    cfg = BillingConfig(
        stripe_webhook_secret=stripe_secret,
        stripe_tolerance_seconds=300,
        gumroad_seller_id=gumroad_seller,
        gumroad_webhook_secret=gumroad_secret,
        include_token_in_response=False,
    )
    service = BillingService(issuer=issuer, store=store, mailer=mailer, config=cfg)

    orig_log_msg = BillingRequestHandler.log_message
    BillingRequestHandler.log_message = lambda self, format, *args: None  # type: ignore[assignment]
    b_srv = BillingHTTPServer(("127.0.0.1", 0), service)
    b_port = b_srv.server_address[1]
    b_thread = threading.Thread(target=b_srv.serve_forever, daemon=True)
    b_thread.start()

    airgap_latencies: list[float] = []
    billing_latencies: list[float] = []
    unexpected_errors: list[str] = []

    def _do_airgap(idx: int) -> tuple[str, float, str | None]:
        fname, raw, path = samples[idx % len(samples)]
        t0 = time.perf_counter_ns()
        conn = http.client.HTTPConnection("127.0.0.1", ag_port, timeout=15)
        try:
            conn.request(
                "POST",
                path,
                body=raw,
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-Filename": fname,
                    "Content-Length": str(len(raw)),
                },
            )
            resp = conn.getresponse()
            body = resp.read()
            dt = (time.perf_counter_ns() - t0) / 1_000_000.0
            if resp.status != 200:
                return "airgap", dt, f"HTTP {resp.status}: {body[:120]!r}"
            parsed = json.loads(body.decode("utf-8"))
            if parsed.get("status") != "ok":
                return "airgap", dt, f"Bad payload status: {parsed.get('status')}"
            return "airgap", dt, None
        except Exception as exc:
            dt = (time.perf_counter_ns() - t0) / 1_000_000.0
            return "airgap", dt, f"{type(exc).__name__}: {exc}"
        finally:
            conn.close()

    def _do_billing(idx: int) -> tuple[str, float, str | None]:
        t0 = time.perf_counter_ns()
        conn = http.client.HTTPConnection("127.0.0.1", b_port, timeout=15)
        try:
            if idx % 2 == 0:
                evt = {
                    "id": f"evt_stress_{idx}",
                    "type": "checkout.session.completed",
                    "data": {
                        "object": {
                            "id": f"cs_stress_{idx}",
                            "payment_status": "paid",
                            "amount_total": 14900,
                            "currency": "usd",
                            "metadata": {"sku": "scan_relay_office"},
                            "customer_details": {
                                "email": f"buyer{idx}@northwind.example",
                                "name": "Northwind Logistics",
                            },
                        }
                    },
                }
                raw = json.dumps(evt).encode("utf-8")
                sig = build_stripe_signature_header(raw, stripe_secret)
                conn.request(
                    "POST",
                    "/webhooks/stripe",
                    body=raw,
                    headers={
                        "Content-Type": "application/json",
                        "Stripe-Signature": sig,
                        "Content-Length": str(len(raw)),
                    },
                )
            else:
                raw = urllib.parse.urlencode(
                    {
                        "seller_id": gumroad_seller,
                        "sale_id": f"gr_stress_{idx}",
                        "product_permalink": "vergedocs-pub-rescue-team",
                        "email": f"buyer{idx}@acme-industrial.example",
                        "full_name": "Acme Industrial",
                        "price": "14900",
                        "currency": "usd",
                    }
                ).encode("utf-8")
                conn.request(
                    "POST",
                    f"/webhooks/gumroad?token={gumroad_secret}",
                    body=raw,
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Content-Length": str(len(raw)),
                    },
                )

            resp = conn.getresponse()
            body = resp.read()
            dt = (time.perf_counter_ns() - t0) / 1_000_000.0
            if resp.status != 200:
                return "billing", dt, f"HTTP {resp.status}: {body[:120]!r}"
            parsed = json.loads(body.decode("utf-8"))
            if parsed.get("ok") is not True:
                return "billing", dt, f"Bad billing response: {parsed}"
            return "billing", dt, None
        except Exception as exc:
            dt = (time.perf_counter_ns() - t0) / 1_000_000.0
            return "billing", dt, f"{type(exc).__name__}: {exc}"
        finally:
            conn.close()

    try:
        wall_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = []
            total_tasks = max(airgap_count, billing_count)
            for i in range(total_tasks):
                if i < airgap_count:
                    futures.append(pool.submit(_do_airgap, i))
                if i < billing_count:
                    futures.append(pool.submit(_do_billing, i))

            for fut in as_completed(futures):
                kind, dt_ms, err = fut.result()
                if kind == "airgap":
                    airgap_latencies.append(dt_ms)
                else:
                    billing_latencies.append(dt_ms)
                if err is not None:
                    unexpected_errors.append(f"[{kind}] {err}")
        wall_elapsed = max(0.001, time.perf_counter() - wall_start)
    finally:
        ag_srv.shutdown()
        ag_srv.server_close()
        ag_thread.join(timeout=3)
        b_srv.shutdown()
        b_srv.server_close()
        b_thread.join(timeout=3)
        BillingRequestHandler.log_message = orig_log_msg  # type: ignore[assignment]
        store.close()
        tmp_dir.cleanup()

    all_lat = sorted(airgap_latencies + billing_latencies)
    ag_sorted = sorted(airgap_latencies)
    b_sorted = sorted(billing_latencies)
    total_reqs = len(all_lat)

    results = {
        "brand": "VergeDocs",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "environment": {
            "python": platform.python_version(),
            "os": f"{platform.system()} {platform.release()}",
            "arch": platform.machine(),
            "concurrency_workers": max_workers,
        },
        "summary": {
            "total_requests": total_reqs,
            "airgap_requests": len(ag_sorted),
            "billing_requests": len(b_sorted),
            "unexpected_errors": len(unexpected_errors),
            "error_rate_pct": round((len(unexpected_errors) / total_reqs) * 100.0, 4) if total_reqs else 0.0,
            "total_elapsed_s": round(wall_elapsed, 3),
            "req_per_sec": round(total_reqs / wall_elapsed, 2),
            "p50_ms": round(_percentile(all_lat, 50), 3),
            "p95_ms": round(_percentile(all_lat, 95), 3),
            "airgap_p50_ms": round(_percentile(ag_sorted, 50), 3),
            "airgap_p95_ms": round(_percentile(ag_sorted, 95), 3),
            "billing_p50_ms": round(_percentile(b_sorted, 50), 3),
            "billing_p95_ms": round(_percentile(b_sorted, 95), 3),
        },
        "errors_sample": unexpected_errors[:10],
    }
    return results


def main() -> int:
    data = run_stress_1000()
    out_path = BENCH_DIR / "stress_results.json"
    out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    sm = data["summary"]
    print("1,000-Request Concurrent Stress Benchmark Complete:")
    print(f"  Requests:          {sm['total_requests']} ({sm['airgap_requests']} Airgap + {sm['billing_requests']} Billing)")
    print(f"  Unexpected Errors: {sm['unexpected_errors']}")
    print(f"  Throughput:        {sm['req_per_sec']:.2f} req/s ({sm['total_elapsed_s']:.3f}s)")
    print(f"  Overall Latency:   p50={sm['p50_ms']:.3f}ms | p95={sm['p95_ms']:.3f}ms")
    print(f"  Airgap Latency:    p50={sm['airgap_p50_ms']:.3f}ms | p95={sm['airgap_p95_ms']:.3f}ms")
    print(f"  Billing Latency:   p50={sm['billing_p50_ms']:.3f}ms | p95={sm['billing_p95_ms']:.3f}ms")

    assert sm["total_requests"] == 1000, sm
    assert sm["unexpected_errors"] == 0, data["errors_sample"]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
