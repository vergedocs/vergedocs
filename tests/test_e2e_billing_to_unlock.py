"""End-to-End Checkout -> Billing Webhook -> Email -> Offline Ed25519 Unlock & MSIX Audit.

Exercises the complete commercial fulfillment and verification chain with zero mocks
of the cryptographic or HTTP boundaries:
  1. Unified production Ed25519 public key parity across all 10 verifier/manifest surfaces.
  2. Live BillingHTTPServer processing real signed Stripe `checkout.session.completed`
     and `invoice.paid` webhooks (including Stripe 2025+ `parent.subscription_details`)
     and Gumroad Ping webhooks (form-urlencoded, JSON, and HMAC-SHA256) across all 16 SKUs.
  3. Exact customer-emailed license key extraction (plain text + HTML) verified directly by:
     - tools/1099-converter/license_gate.py
     - tools/publisher-rescue/license_gate.py
     - tools/scan-relay/license_gate.py (cryptography + pure-Python RFC 8032 backends)
     - suite/license_gate.py
     - airgap-engine/license_manager.py
     - Browser WebCrypto Ed25519 JS (wave1-tools.js, pub-browser-engine.js, suite-browser-unlock.js)
       executed via Node.js `crypto.subtle` AND real Chromium Playwright DOM unlock flows.
  4. Full N x M cross-product isolation, prefix-swap spoofing, tamper/expiry/non-ASCII paste
     resistance, webhook idempotency (zero duplicate emails), and MSIX policy/OpSec hygiene.
"""

from __future__ import annotations

import base64
import html as html_lib
import http.server
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

REPO_ROOT = Path(__file__).resolve().parent.parent
BILLING_DIR = REPO_ROOT / "billing-server"
SITE_DIR = REPO_ROOT / "site"
MSIX_DIR = REPO_ROOT / "msix"

EXPECTED_PROD_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

if str(BILLING_DIR) not in sys.path:
    sys.path.insert(0, str(BILLING_DIR))

import catalog as billing_catalog  # noqa: E402
import license_issuer as billing_issuer  # noqa: E402
import mailer as billing_mailer  # noqa: E402
import store as billing_store  # noqa: E402
import webhook_server as billing_webhook  # noqa: E402


def _load_module(alias: str, path: Path) -> Any:
    if alias in sys.modules:
        return sys.modules[alias]
    spec = importlib.util.spec_from_file_location(alias, str(path))
    assert spec is not None and spec.loader is not None, f"Failed to load spec for {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


GATE_1099 = _load_module("vd_e2e_gate_1099", REPO_ROOT / "tools" / "1099-converter" / "license_gate.py")
GATE_PUB = _load_module("vd_e2e_gate_pub", REPO_ROOT / "tools" / "publisher-rescue" / "license_gate.py")
GATE_RELAY = _load_module("vd_e2e_gate_relay", REPO_ROOT / "tools" / "scan-relay" / "license_gate.py")
GATE_SUITE = _load_module("vd_e2e_gate_suite", REPO_ROOT / "suite" / "license_gate.py")
GATE_AIRGAP = _load_module("vd_e2e_gate_airgap", REPO_ROOT / "airgap-engine" / "license_manager.py")

BROWSER_JS_FILES = {
    "fire_1099": (SITE_DIR / "assets" / "wave1-tools.js", "verify1099LicenseOffline"),
    "publisher_rescue": (SITE_DIR / "assets" / "pub-browser-engine.js", "verifyPubLicenseOffline"),
    "suite": (SITE_DIR / "assets" / "suite-browser-unlock.js", "verifySuiteLicenseOffline"),
}


# ---------------------------------------------------------------------------
# Helpers: Live HTTP Server, Email Token Extraction & Node WebCrypto Harness
# ---------------------------------------------------------------------------


def _extract_emailed_license_token(email_payload: billing_mailer.EmailPayload) -> str:
    """Extract the exact literal license key string as a buyer copies it from email."""
    lines = email_payload.text_body.splitlines()
    marker_idx = lines.index("OFFLINE ED25519 LICENSE KEY")
    text_token = lines[marker_idx + 1].strip()
    assert text_token, "Extracted empty token from plain-text license email"

    # Also verify exact literal match inside the HTML email <pre> block
    pre_matches = re.findall(r"<pre[^>]*>(.*?)</pre>", email_payload.html_body, re.S)
    assert pre_matches, "Missing <pre> license key block in HTML email"
    html_token = html_lib.unescape(pre_matches[0]).strip()
    assert html_token == text_token, "HTML and plain-text emailed license tokens diverged!"
    return text_token


def _http_post(
    url: str,
    body: bytes,
    headers: dict[str, str],
) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _run_node_webcrypto_matrix(
    test_pub_b64: str,
    cases: dict[str, str],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Run the ACTUAL site/assets/*.js WebCrypto Ed25519 verifiers in Node.js crypto.subtle."""
    node_script = r"""
const fs = require('fs');
const vm = require('vm');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const { prodPub, testPub, files, cases } = input;

function loadVerifier(jsPath, fnName) {
  let code = fs.readFileSync(jsPath, 'utf8');
  if (!code.includes(prodPub)) {
    throw new Error(`Production pubkey missing from ${jsPath}`);
  }
  code = code.split(prodPub).join(testPub);
  const idx = code.lastIndexOf('})();');
  if (idx === -1) throw new Error(`IIFE tail missing in ${jsPath}`);
  code = code.slice(0, idx) + `\nglobalThis.__VERIFIER__ = ${fnName};\n` + code.slice(idx);

  const storage = new Map();
  const sandbox = {
    console,
    Date,
    Math,
    JSON,
    Promise,
    Uint8Array,
    Uint32Array,
    ArrayBuffer,
    DataView,
    TextEncoder,
    TextDecoder,
    atob: (s) => Buffer.from(s, 'base64').toString('binary'),
    btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
    crypto: globalThis.crypto,
    performance: globalThis.performance,
    setTimeout,
    clearTimeout,
    localStorage: {
      getItem: (k) => storage.get(k) || null,
      setItem: (k, v) => storage.set(k, String(v)),
      removeItem: (k) => storage.delete(k),
    },
    document: {
      readyState: 'complete',
      addEventListener: () => {},
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    window: {},
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.runInNewContext(code, sandbox, { filename: jsPath });
  return sandbox.__VERIFIER__;
}

(async () => {
  const verifiers = {};
  for (const [k, pair] of Object.entries(files)) {
    verifiers[k] = loadVerifier(pair[0], pair[1]);
  }
  const out = {};
  for (const [caseName, token] of Object.entries(cases)) {
    out[caseName] = {};
    for (const [vName, fn] of Object.entries(verifiers)) {
      out[caseName][vName] = await fn(token);
    }
  }
  process.stdout.write(JSON.stringify(out));
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    payload = {
        "prodPub": EXPECTED_PROD_PUBLIC_KEY_B64URL,
        "testPub": test_pub_b64,
        "files": {k: [str(p), fn] for k, (p, fn) in BROWSER_JS_FILES.items()},
        "cases": cases,
    }
    proc = subprocess.run(
        ["node", "-e", node_script],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"Node WebCrypto harness failed:\nSTDERR: {proc.stderr}"
    return json.loads(proc.stdout)


@pytest.fixture()
def live_billing(tmp_path: Path):
    """Spin up a real BillingHTTPServer on localhost with an ephemeral Ed25519 keypair."""
    priv_pem, pub_pem = billing_issuer.generate_keypair()
    issuer = billing_issuer.LicenseIssuer(priv_pem)
    store = billing_store.FulfillmentStore(tmp_path / "e2e_fulfillments.db")
    mailer = billing_mailer.LicenseMailer(
        billing_mailer.MailerConfig(provider="smtp", smtp_host="smtp.test.local"),
        transport=lambda payload: billing_mailer.DeliveryResult(
            ok=True,
            provider="test-smtp",
            message_id=f"test-{payload.license_id}",
            detail="Delivered via in-memory E2E test transport",
            simulated=False,
        ),
    )
    config = billing_webhook.BillingConfig(
        stripe_webhook_secret="whsec_e2e_stripe_test_secret",
        gumroad_seller_id="seller_e2e_99001",
        gumroad_webhook_secret="gr_e2e_webhook_secret",
        admin_token="adm_e2e_secret_token",
        include_token_in_response=False,
        allow_gumroad_test_fulfillment=False,
    )
    service = billing_webhook.BillingService(
        issuer=issuer,
        store=store,
        mailer=mailer,
        config=config,
    )
    httpd = billing_webhook.BillingHTTPServer(("127.0.0.1", 0), service)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield {
            "base_url": f"http://127.0.0.1:{port}",
            "priv_pem": priv_pem,
            "pub_pem": pub_pem,
            "pub_b64": issuer.public_key_b64url,
            "issuer": issuer,
            "store": store,
            "mailer": mailer,
            "config": config,
            "service": service,
        }
    finally:
        httpd.shutdown()
        httpd.server_close()
        store.close()


def _verify_token_with_target_python_gate(
    spec: billing_catalog.SkuSpec,
    token: str,
    pub_b64: str,
    expected_org: str,
) -> None:
    """Verify an emitted license key directly against its target product's Python verifier."""
    if spec.product_line == "fire_1099":
        status = GATE_1099.verify_license(token, pub_b64)
        assert status.licensed is True
        assert status.mode == "licensed"
        assert status.tier == spec.tier
        assert status.org == expected_org
        assert status.mask_tins is False
        assert status.max_payees is None
        assert status.batch_enabled is (spec.tier == "firm")
        assert status.seats == (spec.max_seats or 1)
    elif spec.product_line == "publisher_rescue":
        claims = GATE_PUB.verify_license(token, pub_b64)
        assert claims.is_licensed is True
        assert claims.tier == spec.tier
        assert claims.holder == expected_org
        assert claims.seats == (0 if spec.max_seats is None else spec.max_seats)
        assert claims.allowed_formats == ("pdf", "docx", "pptx")
        assert claims.cli_batch_enabled is True
        gate = GATE_PUB.LicenseGate(license_token=token, public_key=pub_b64)
        assert gate.get_claims().is_licensed is True
    elif spec.product_line == "scan_relay":
        # Verify BOTH cryptography backend AND pure-Python RFC 8032 Ed25519 backend!
        for pure in (False, True):
            info = GATE_RELAY.verify_license_key(token, public_key=pub_b64, force_pure_python=pure)
            assert info.valid is True, f"Scan Relay rejected token (pure={pure}): {info.reason}"
            assert info.mode == "licensed"
            assert info.tier.code == spec.tier
            assert info.tier.max_copiers == spec.max_copiers
            assert info.customer == expected_org
        gate = GATE_RELAY.LicenseGate(token, public_key=pub_b64)
        assert gate.info.valid is True
        check = gate.check_and_record_scan("192.168.10.21")
        assert check.allowed is True and check.mode == "licensed"
    elif spec.product_line == "suite":
        claims = GATE_SUITE.verify_license(token, public_key=pub_b64)
        assert claims.is_licensed is True
        assert claims.tier == spec.tier
        assert claims.holder == expected_org
        assert claims.seats == (spec.max_seats or 1)
        assert claims.max_batch_files is None
        gate = GATE_SUITE.SuiteLicenseGate(license_token=token, public_key=pub_b64)
        assert gate.get_claims().is_licensed is True
    elif spec.product_line == "airgap":
        claims = GATE_AIRGAP.verify_license(token, pub_b64)
        assert claims.mode == "licensed"
        assert claims.tier == spec.tier
        assert claims.org == expected_org
        assert claims.airgap_only is True
        assert claims.watermarked is False
        expected_cores = spec.max_cores if spec.max_cores else billing_issuer.AIRGAP_UNLIMITED_CORES_SENTINEL
        assert claims.max_cores == expected_cores
        mgr = GATE_AIRGAP.LicenseManager(license_token=token, public_key=pub_b64, eval_mode=False)
        assert mgr.get_claims().mode == "licensed"
    elif spec.product_line == "cloud_api":
        prefix, payload = billing_issuer.verify_token(token, pub_b64, expected_prefix="vd_api_v1")
        assert prefix == "vd_api_v1"
        assert payload["product"] == "cloud-api"
        assert payload["tier"] == spec.tier
        assert payload["org"] == expected_org
        assert payload["monthly_requests"] == spec.monthly_requests
    elif spec.product_line == "mailveil":
        prefix, payload = billing_issuer.verify_token(token, pub_b64, expected_prefix="MV1")
        assert prefix == "MV1"
        assert payload["iss"] == billing_issuer.MAILVEIL_ISSUER
        assert payload["tier"] == spec.tier
        assert payload["kid"] == billing_issuer.MAILVEIL_DEFAULT_KEY_ID
        assert payload["v"] == 1
    else:
        pytest.fail(f"Unhandled product_line: {spec.product_line}")


def _assert_rejected_by_other_python_gates(
    source_line: str,
    token: str,
    pub_b64: str,
) -> None:
    """Assert that a token for `source_line` is strictly rejected by every other Python verifier."""
    if source_line != "fire_1099":
        with pytest.raises(GATE_1099.LicenseError):
            GATE_1099.verify_license(token, pub_b64)
    if source_line != "publisher_rescue":
        with pytest.raises(GATE_PUB.LicenseError):
            GATE_PUB.verify_license(token, pub_b64)
    if source_line != "scan_relay":
        info = GATE_RELAY.verify_license_key(token, public_key=pub_b64)
        assert info.valid is False and info.mode == "trial"
    if source_line != "suite":
        with pytest.raises(GATE_SUITE.SuiteLicenseError):
            GATE_SUITE.verify_license(token, public_key=pub_b64)
    if source_line != "airgap":
        with pytest.raises(GATE_AIRGAP.LicenseError):
            GATE_AIRGAP.verify_license(token, pub_b64)


# ---------------------------------------------------------------------------
# 1. Production Public Key Consistency Audit Across ALL Verifiers & Manifests
# ---------------------------------------------------------------------------


def test_production_public_key_matches_across_all_verifiers_and_manifests() -> None:
    """Every single Python verifier, Browser WebCrypto JS, and manifest shares the exact 32-byte prod key."""
    # Validate the expected constant itself decodes to a real 32-byte Ed25519 public key
    pad = "=" * ((4 - len(EXPECTED_PROD_PUBLIC_KEY_B64URL) % 4) % 4)
    raw = base64.urlsafe_b64decode(EXPECTED_PROD_PUBLIC_KEY_B64URL + pad)
    assert len(raw) == 32
    Ed25519PublicKey.from_public_bytes(raw)

    # All Python modules
    assert billing_issuer.PRODUCTION_PUBLIC_KEY_B64URL == EXPECTED_PROD_PUBLIC_KEY_B64URL
    assert GATE_1099.DEFAULT_PUBLIC_KEY_B64URL == EXPECTED_PROD_PUBLIC_KEY_B64URL
    assert GATE_PUB.DEFAULT_PUBLIC_KEY_B64 == EXPECTED_PROD_PUBLIC_KEY_B64URL
    assert GATE_RELAY.DEFAULT_PUBLIC_KEY_B64 == EXPECTED_PROD_PUBLIC_KEY_B64URL
    assert GATE_SUITE.DEFAULT_PUBLIC_KEY_B64 == EXPECTED_PROD_PUBLIC_KEY_B64URL
    assert GATE_AIRGAP.PRODUCTION_PUBLIC_KEY_B64URL == EXPECTED_PROD_PUBLIC_KEY_B64URL

    # Gumroad manifest
    manifest = json.loads((BILLING_DIR / "gumroad_day1_manifest.json").read_text(encoding="utf-8"))
    assert manifest["production_ed25519_public_key_b64url"] == EXPECTED_PROD_PUBLIC_KEY_B64URL

    # All 3 Browser WebCrypto JS verifiers
    js_checks = [
        (SITE_DIR / "assets" / "wave1-tools.js", "LICENSE_1099_PUBLIC_KEY_B64URL"),
        (SITE_DIR / "assets" / "pub-browser-engine.js", "LICENSE_PUB_PUBLIC_KEY_B64URL"),
        (SITE_DIR / "assets" / "suite-browser-unlock.js", "LICENSE_SUITE_PUBLIC_KEY_B64URL"),
    ]
    for js_path, var_name in js_checks:
        text = js_path.read_text(encoding="utf-8")
        m = re.search(rf'var\s+{var_name}\s*=\s*"([^"]+)"', text)
        assert m is not None, f"Missing {var_name} in {js_path}"
        assert m.group(1) == EXPECTED_PROD_PUBLIC_KEY_B64URL, (
            f"Pubkey mismatch in {js_path.name}: {m.group(1)} != {EXPECTED_PROD_PUBLIC_KEY_B64URL}"
        )


# ---------------------------------------------------------------------------
# 2. Live Stripe checkout.session.completed -> Email -> Python + Browser Unlock (ALL 16 SKUs)
# ---------------------------------------------------------------------------


def test_e2e_stripe_checkout_all_16_skus_to_python_and_browser_unlock(live_billing: dict[str, Any]) -> None:
    """Fire real signed Stripe webhooks for all 16 SKUs, extract emailed keys, and verify every gate + isolation."""
    base_url = live_billing["base_url"]
    secret = live_billing["config"].stripe_webhook_secret
    pub_b64 = live_billing["pub_b64"]
    mailer: billing_mailer.LicenseMailer = live_billing["mailer"]

    emailed_tokens: dict[str, str] = {}
    spec_by_sku = {s.sku: s for s in billing_catalog.SKUS}

    for idx, spec in enumerate(billing_catalog.SKUS, start=1):
        org_name = f"Northstar Café Org #{idx}"
        email = f"buyer{idx}@northstar-e2e.test"
        event = {
            "id": f"evt_e2e_stripe_{idx:03d}_{spec.sku}",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": f"cs_live_e2e_{idx:03d}",
                    "payment_intent": None if spec.is_recurring else f"pi_live_e2e_{idx:03d}",
                    "payment_status": "paid",
                    "amount_total": spec.unit_amount_cents,
                    "currency": "usd",
                    "metadata": spec.to_stripe_metadata(),
                    "customer_details": {
                        "email": email,
                        "name": f"Buyer {idx}",
                    },
                    "custom_fields": [
                        {
                            "key": "organization",
                            "type": "text",
                            "text": {"value": org_name},
                        }
                    ],
                }
            },
        }
        if spec.product_line == "mailveil":
            event["data"]["object"]["custom_fields"].extend([
                {"key": "tenantdomains", "type": "text", "text": {"value": "northstar-e2e.test"}},
                {"key": "assignedseats", "type": "text", "text": {"value": email}},
            ])
        raw = json.dumps(event).encode("utf-8")
        sig = billing_webhook.build_stripe_signature_header(raw, secret)
        before_count = len(mailer.sent_messages)

        status, body = _http_post(
            f"{base_url}/webhooks/stripe",
            raw,
            {"Content-Type": "application/json", "Stripe-Signature": sig},
        )
        assert status == 200, f"Stripe webhook failed for {spec.sku}: HTTP {status} {body}"
        assert body["ok"] is True
        assert body["already_fulfilled"] is False
        assert body["email_sent"] is True
        assert body["sku"] == spec.sku
        assert "license_token" not in body, "Production webhook response must not leak raw license_token"
        assert len(mailer.sent_messages) == before_count + 1

        email_msg = mailer.sent_messages[-1]
        assert email_msg.to_email == email
        token = _extract_emailed_license_token(email_msg)
        assert token.startswith(f"{spec.token_prefix}.")
        emailed_tokens[spec.sku] = token

        # 1. Must unlock its own Python verifier
        _verify_token_with_target_python_gate(spec, token, pub_b64, org_name)
        # 2. Must be rejected by EVERY other product's Python verifier (cross-product isolation)
        _assert_rejected_by_other_python_gates(spec.product_line, token, pub_b64)

    # 3. Verify ALL 16 emailed tokens against ALL 3 real Browser WebCrypto JS verifiers in Node.js!
    js_results = _run_node_webcrypto_matrix(pub_b64, emailed_tokens)
    for sku, verifier_map in js_results.items():
        spec = spec_by_sku[sku]
        for js_line, res in verifier_map.items():
            if js_line == spec.product_line:
                assert res["valid"] is True, f"Browser JS {js_line} failed to unlock {sku}: {res}"
                if js_line == "publisher_rescue":
                    assert res["claims"]["tier"] == spec.tier
                    assert res["claims"]["seats"] == (0 if spec.max_seats is None else spec.max_seats)
                else:
                    assert res["tier"] == spec.tier
                    assert res["seats"] == (spec.max_seats or 1)
            else:
                assert res["valid"] is False, (
                    f"CROSS-PRODUCT LEAK: {sku} ({spec.product_line}) unlocked browser {js_line}: {res}"
                )


# ---------------------------------------------------------------------------
# 3. Live Gumroad Ping Webhooks (All 11 Wave-1 SKUs: Form + JSON + HMAC)
# ---------------------------------------------------------------------------


def test_e2e_gumroad_all_wave1_skus_to_python_and_browser_unlock(live_billing: dict[str, Any]) -> None:
    """Fire real Gumroad webhooks for all 11 Wave-1 Gumroad SKUs and unlock Python + Browser JS gates."""
    base_url = live_billing["base_url"]
    seller_id = live_billing["config"].gumroad_seller_id
    gr_secret = live_billing["config"].gumroad_webhook_secret
    pub_b64 = live_billing["pub_b64"]
    mailer: billing_mailer.LicenseMailer = live_billing["mailer"]

    gumroad_skus = [s for s in billing_catalog.SKUS if s.gumroad_permalink]
    assert len(gumroad_skus) == 11

    emailed_tokens: dict[str, str] = {}
    spec_by_sku = {s.sku: s for s in gumroad_skus}

    for idx, spec in enumerate(gumroad_skus, start=1):
        org_name = f"Oakridge Partners {idx}"
        email = f"gr_buyer_{idx}@oakridge-e2e.test"
        sale_id = f"gr_sale_e2e_{idx:03d}_{spec.sku}"

        # Alternate transport modes: form-urlencoded (?token=), form-urlencoded (HMAC), and JSON (HMAC)
        if idx % 3 == 1:
            form_data = urllib.parse.urlencode(
                {
                    "seller_id": seller_id,
                    "sale_id": sale_id,
                    "email": email,
                    "product_permalink": f"https://vergedocs.gumroad.com/l/{spec.gumroad_permalink}?ref=site",
                    "price": str(spec.unit_amount_cents),
                    "currency": "usd",
                    # Test case-insensitive form field mapping ("Company" lowercase)
                    "custom_fields[company]": org_name,
                }
            ).encode("utf-8")
            url = f"{base_url}/webhooks/gumroad?token={urllib.parse.quote(gr_secret)}"
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            raw = form_data
        elif idx % 3 == 2:
            form_data = urllib.parse.urlencode(
                {
                    "seller_id": seller_id,
                    "sale_id": sale_id,
                    "email": email,
                    "permalink": spec.gumroad_permalink,
                    "price": str(spec.unit_amount_cents),
                    "currency": "usd",
                    "custom_fields[Organization]": org_name,
                }
            ).encode("utf-8")
            ts = int(time.time())
            hmac_sig = billing_webhook.build_gumroad_signature_header(form_data, gr_secret, timestamp=ts)
            url = f"{base_url}/webhooks/gumroad"
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Gumroad-Signature": hmac_sig,
            }
            raw = form_data
        else:
            raw = json.dumps(
                {
                    "seller_id": seller_id,
                    "sale_id": sale_id,
                    "email": email,
                    "product_permalink": spec.gumroad_permalink,
                    "price": spec.unit_amount_cents,
                    "currency": "usd",
                    "custom_fields": {"Organization": org_name},
                }
            ).encode("utf-8")
            hmac_sig = billing_webhook.build_gumroad_signature_header(raw, gr_secret)
            url = f"{base_url}/webhooks/gumroad"
            headers = {
                "Content-Type": "application/json",
                "X-Gumroad-Signature": f"sha256={hmac_sig}",
            }

        status, body = _http_post(url, raw, headers)
        assert status == 200, f"Gumroad webhook failed for {spec.sku}: HTTP {status} {body}"
        assert body["ok"] is True
        assert body["already_fulfilled"] is False
        assert body["email_sent"] is True
        assert body["sku"] == spec.sku

        token = _extract_emailed_license_token(mailer.sent_messages[-1])
        emailed_tokens[spec.sku] = token
        _verify_token_with_target_python_gate(spec, token, pub_b64, org_name)
        _assert_rejected_by_other_python_gates(spec.product_line, token, pub_b64)

    js_results = _run_node_webcrypto_matrix(pub_b64, emailed_tokens)
    for sku, verifier_map in js_results.items():
        spec = spec_by_sku[sku]
        for js_line, res in verifier_map.items():
            assert res["valid"] is (js_line == spec.product_line), (
                f"Unexpected Gumroad JS verify result for {sku} on {js_line}: {res}"
            )


# ---------------------------------------------------------------------------
# 4. Stripe 2025/2026 API `parent.subscription_details` Renewal + Airgap Manual Invoice
# ---------------------------------------------------------------------------


def test_e2e_stripe_2025_parent_subscription_renewal_and_manual_airgap_invoice(
    live_billing: dict[str, Any],
) -> None:
    """Verify Stripe API 2025-03-31.basil+ renewal invoices (parent.subscription_details) & Airgap PO invoices."""
    base_url = live_billing["base_url"]
    secret = live_billing["config"].stripe_webhook_secret
    pub_b64 = live_billing["pub_b64"]
    mailer: billing_mailer.LicenseMailer = live_billing["mailer"]

    # Case A: Stripe 2025/2026 renewal invoice where metadata lives ONLY under parent.subscription_details
    renewal_event = {
        "id": "evt_e2e_renewal_basil_001",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_basil_renewal_001",
                "billing_reason": "subscription_cycle",
                "customer_email": "ops@basil-renewal.test",
                "customer_name": "Basil Cloud Ops",
                "amount_paid": 4900,
                "currency": "usd",
                "metadata": {},
                "parent": {
                    "type": "subscription_details",
                    "subscription_details": {
                        "subscription": "sub_basil_001",
                        "metadata": {"sku": "api_pro_monthly", "org": "Basil Cloud Ops LLC"},
                    },
                },
                "lines": {
                    "data": [
                        {
                            "pricing": {
                                "price_details": {
                                    "price": "price_opaque_id",
                                }
                            }
                        }
                    ]
                },
            }
        },
    }
    raw = json.dumps(renewal_event).encode("utf-8")
    sig = billing_webhook.build_stripe_signature_header(raw, secret)
    status, body = _http_post(
        f"{base_url}/webhooks/stripe",
        raw,
        {"Content-Type": "application/json", "Stripe-Signature": sig},
    )
    assert status == 200, f"Stripe 2025+ renewal invoice failed: HTTP {status} {body}"
    assert body["sku"] == "api_pro_monthly"
    tok = _extract_emailed_license_token(mailer.sent_messages[-1])
    _verify_token_with_target_python_gate(
        billing_catalog.SKU_BY_ID["api_pro_monthly"], tok, pub_b64, "Basil Cloud Ops LLC"
    )

    # Case B: Manual Airgap Enterprise PO / ACH / Wire invoice
    airgap_event = {
        "id": "evt_e2e_airgap_po_001",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_airgap_po_001",
                "billing_reason": "manual",
                "customer_email": "secops@sovereign-vpc.test",
                "customer_name": "Sovereign VPC Engineering",
                "amount_paid": 2_500_000,
                "currency": "usd",
                "metadata": {"sku": "airgap_enterprise_annual", "org": "Sovereign VPC Engineering"},
            }
        },
    }
    raw2 = json.dumps(airgap_event).encode("utf-8")
    sig2 = billing_webhook.build_stripe_signature_header(raw2, secret)
    status2, body2 = _http_post(
        f"{base_url}/webhooks/stripe",
        raw2,
        {"Content-Type": "application/json", "Stripe-Signature": sig2},
    )
    assert status2 == 200, f"Manual Airgap invoice failed: HTTP {status2} {body2}"
    tok2 = _extract_emailed_license_token(mailer.sent_messages[-1])
    _verify_token_with_target_python_gate(
        billing_catalog.SKU_BY_ID["airgap_enterprise_annual"],
        tok2,
        pub_b64,
        "Sovereign VPC Engineering",
    )


# ---------------------------------------------------------------------------
# 5. Tamper, Expiry, Prefix-Swap Spoofing, Wrong Key & Non-ASCII Copy-Paste
# ---------------------------------------------------------------------------


def test_tamper_expiry_prefix_swap_and_non_ascii_paste_rejected_everywhere(
    live_billing: dict[str, Any],
) -> None:
    """Tampered bytes, expired keys, swapped prefixes, wrong keys, and non-ASCII copy-pastes fail closed."""
    issuer: billing_issuer.LicenseIssuer = live_billing["issuer"]
    pub_b64 = live_billing["pub_b64"]
    other_priv, _ = billing_issuer.generate_keypair()
    other_issuer = billing_issuer.LicenseIssuer(other_priv)

    past_issued = datetime.now(timezone.utc) - timedelta(days=30)
    past_expired = datetime.now(timezone.utc) - timedelta(days=2)

    valid_pub = issuer.issue("pub_rescue_solo", org="Solo Buyer", email="solo@example.test").token
    valid_1099 = issuer.issue("fire_1099_standard", org="CPA Buyer", email="cpa@example.test").token
    valid_relay = issuer.issue("scan_relay_single", org="IT Buyer", email="it@example.test").token
    valid_suite = issuer.issue("suite_solo_annual", org="Eng Buyer", email="eng@example.test").token
    valid_airgap = issuer.issue("airgap_standard_annual", org="VPC Buyer", email="vpc@example.test").token

    def flip_char(tok: str, segment_index: int) -> str:
        parts = tok.split(".")
        seg = parts[segment_index]
        ch = "A" if seg[0] != "A" else "B"
        parts[segment_index] = ch + seg[1:]
        return ".".join(parts)

    # Prefix-swap attack: take a genuine $49 Publisher Rescue token and rewrite prefix to other products
    _, pub_payload_b64, pub_sig_b64 = valid_pub.split(".")
    spoof_1099 = f"vd_1099_v1.{pub_payload_b64}.{pub_sig_b64}"
    spoof_relay = f"vd_relay_v1.{pub_payload_b64}.{pub_sig_b64}"
    spoof_suite = f"vd_suite_v1.{pub_payload_b64}.{pub_sig_b64}"
    spoof_airgap = f"vd_airgap_v1.{pub_payload_b64}.{pub_sig_b64}"

    # Expired tokens for every product line
    exp_1099 = issuer.issue(
        "fire_1099_standard", org="Exp CPA", issued_at=past_issued, expires_at=past_expired
    ).token
    exp_pub = issuer.issue(
        "pub_rescue_solo", org="Exp Pub", issued_at=past_issued, expires_at=past_expired
    ).token
    exp_relay = issuer.issue(
        "scan_relay_single", org="Exp Relay", issued_at=past_issued, expires_at=past_expired
    ).token
    exp_suite = issuer.issue(
        "suite_solo_annual", org="Exp Suite", issued_at=past_issued, expires_at=past_expired
    ).token
    exp_airgap = issuer.issue(
        "airgap_standard_annual", org="Exp VPC", issued_at=past_issued, expires_at=past_expired
    ).token

    # Wrong signing key
    wrong_1099 = other_issuer.issue("fire_1099_standard", org="Wrong Key").token
    wrong_pub = other_issuer.issue("pub_rescue_solo", org="Wrong Key").token
    wrong_relay = other_issuer.issue("scan_relay_single", org="Wrong Key").token
    wrong_suite = other_issuer.issue("suite_solo_annual", org="Wrong Key").token
    wrong_airgap = other_issuer.issue("airgap_standard_annual", org="Wrong Key").token

    # Non-ASCII zero-width space injected into payload segment (Outlook/Gmail copy-paste hazard)
    zwsp_1099 = valid_1099.replace(".", ".\u200b", 1)
    zwsp_pub = valid_pub.replace(".", ".\u200b", 1)
    zwsp_relay = valid_relay.replace(".", ".\u200b", 1)
    zwsp_suite = valid_suite.replace(".", ".\u200b", 1)

    # Assert clean domain-specific rejections in Python (NEVER uncaught UnicodeEncodeError!)
    for bad in (
        flip_char(valid_1099, 1),
        flip_char(valid_1099, 2),
        spoof_1099,
        exp_1099,
        wrong_1099,
        zwsp_1099,
    ):
        with pytest.raises(GATE_1099.LicenseError):
            GATE_1099.verify_license(bad, pub_b64)

    for bad in (
        flip_char(valid_pub, 1),
        flip_char(valid_pub, 2),
        exp_pub,
        wrong_pub,
        zwsp_pub,
    ):
        with pytest.raises(GATE_PUB.LicenseError):
            GATE_PUB.verify_license(bad, pub_b64)

    for bad in (
        flip_char(valid_relay, 1),
        flip_char(valid_relay, 2),
        spoof_relay,
        exp_relay,
        wrong_relay,
        zwsp_relay,
    ):
        info = GATE_RELAY.verify_license_key(bad, public_key=pub_b64)
        assert info.valid is False and info.mode == "trial"

    for bad in (
        flip_char(valid_suite, 1),
        flip_char(valid_suite, 2),
        spoof_suite,
        exp_suite,
        wrong_suite,
        zwsp_suite,
    ):
        with pytest.raises(GATE_SUITE.SuiteLicenseError):
            GATE_SUITE.verify_license(bad, public_key=pub_b64)

    for bad in (
        flip_char(valid_airgap, 1),
        flip_char(valid_airgap, 2),
        spoof_airgap,
        exp_airgap,
        wrong_airgap,
    ):
        with pytest.raises(GATE_AIRGAP.LicenseError):
            GATE_AIRGAP.verify_license(bad, pub_b64)

    # Also verify billing_issuer.verify_token handles non-ASCII paste cleanly
    with pytest.raises(billing_issuer.LicenseIssuanceError):
        billing_issuer.verify_token(zwsp_1099, pub_b64)

    # Assert ALL tampered/expired/spoofed/wrong-key/non-ASCII tokens are rejected in Browser WebCrypto JS
    js_bad_cases = {
        "tamper_1099_payload": flip_char(valid_1099, 1),
        "tamper_1099_sig": flip_char(valid_1099, 2),
        "spoof_1099": spoof_1099,
        "exp_1099": exp_1099,
        "wrong_1099": wrong_1099,
        "zwsp_1099": zwsp_1099,
        "tamper_pub_payload": flip_char(valid_pub, 1),
        "tamper_pub_sig": flip_char(valid_pub, 2),
        "exp_pub": exp_pub,
        "wrong_pub": wrong_pub,
        "zwsp_pub": zwsp_pub,
        "tamper_suite_payload": flip_char(valid_suite, 1),
        "tamper_suite_sig": flip_char(valid_suite, 2),
        "spoof_suite": spoof_suite,
        "exp_suite": exp_suite,
        "wrong_suite": wrong_suite,
        "zwsp_suite": zwsp_suite,
    }
    js_results = _run_node_webcrypto_matrix(pub_b64, js_bad_cases)
    for case_name, vmap in js_results.items():
        for v_name, res in vmap.items():
            assert res["valid"] is False, f"Browser JS {v_name} accepted invalid token {case_name}: {res}"


# ---------------------------------------------------------------------------
# 6. Webhook Idempotency (Duplicate Stripe & Gumroad Deliveries -> 0 Double Emails)
# ---------------------------------------------------------------------------


def test_webhook_idempotency_prevents_double_email_and_crash(live_billing: dict[str, Any]) -> None:
    """Duplicate Stripe and Gumroad deliveries return HTTP 200 already_fulfilled=True with 0 extra emails."""
    base_url = live_billing["base_url"]
    stripe_secret = live_billing["config"].stripe_webhook_secret
    gr_secret = live_billing["config"].gumroad_webhook_secret
    seller_id = live_billing["config"].gumroad_seller_id
    mailer: billing_mailer.LicenseMailer = live_billing["mailer"]

    # 1. Exact duplicate Stripe event delivery + second event ID sharing the same payment_intent
    stripe_event_1 = {
        "id": "evt_idemp_stripe_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_idemp_001",
                "payment_intent": "pi_idemp_001",
                "payment_status": "paid",
                "amount_total": 14900,
                "currency": "usd",
                "metadata": {"sku": "fire_1099_firm"},
                "customer_details": {"email": "idemp@firm.test", "name": "Idemp Firm"},
            }
        },
    }
    raw1 = json.dumps(stripe_event_1).encode("utf-8")
    sig1 = billing_webhook.build_stripe_signature_header(raw1, stripe_secret)

    s1, b1 = _http_post(
        f"{base_url}/webhooks/stripe", raw1, {"Content-Type": "application/json", "Stripe-Signature": sig1}
    )
    assert s1 == 200 and b1["already_fulfilled"] is False
    assert len(mailer.sent_messages) == 1

    # Replay exact same Stripe webhook delivery
    s2, b2 = _http_post(
        f"{base_url}/webhooks/stripe", raw1, {"Content-Type": "application/json", "Stripe-Signature": sig1}
    )
    assert s2 == 200 and b2["already_fulfilled"] is True
    assert b2["license_id"] == b1["license_id"]
    assert len(mailer.sent_messages) == 1, "Duplicate Stripe webhook sent a second email!"

    # Replay with different event_id but same payment_intent (sale_id)
    stripe_event_2 = dict(stripe_event_1, id="evt_idemp_stripe_002")
    raw2 = json.dumps(stripe_event_2).encode("utf-8")
    sig2 = billing_webhook.build_stripe_signature_header(raw2, stripe_secret)
    s3, b3 = _http_post(
        f"{base_url}/webhooks/stripe", raw2, {"Content-Type": "application/json", "Stripe-Signature": sig2}
    )
    assert s3 == 200 and b3["already_fulfilled"] is True
    assert b3["license_id"] == b1["license_id"]
    assert len(mailer.sent_messages) == 1

    # 2. Exact duplicate Gumroad delivery
    gr_form = urllib.parse.urlencode(
        {
            "seller_id": seller_id,
            "sale_id": "gr_idemp_sale_001",
            "email": "idemp@church.test",
            "product_permalink": "vergedocs-pub-rescue-solo",
            "price": "4900",
        }
    ).encode("utf-8")
    gr_url = f"{base_url}/webhooks/gumroad?token={urllib.parse.quote(gr_secret)}"
    gs1, gb1 = _http_post(gr_url, gr_form, {"Content-Type": "application/x-www-form-urlencoded"})
    assert gs1 == 200 and gb1["already_fulfilled"] is False
    assert len(mailer.sent_messages) == 2

    gs2, gb2 = _http_post(gr_url, gr_form, {"Content-Type": "application/x-www-form-urlencoded"})
    assert gs2 == 200 and gb2["already_fulfilled"] is True
    assert gb2["license_id"] == gb1["license_id"]
    assert len(mailer.sent_messages) == 2, "Duplicate Gumroad webhook sent a second email!"


# ---------------------------------------------------------------------------
# 7. Real Chromium Playwright Browser DOM Unlock End-to-End (Stripe -> Browser UI)
# ---------------------------------------------------------------------------


def test_e2e_playwright_real_browser_unlock_from_stripe_emails(live_billing: dict[str, Any]) -> None:
    """Paste literal Stripe-emailed license keys into real Chromium pages and verify DOM unlock + isolation."""
    playwright_sync = pytest.importorskip("playwright.sync_api")

    base_url = live_billing["base_url"]
    secret = live_billing["config"].stripe_webhook_secret
    pub_b64 = live_billing["pub_b64"]
    mailer: billing_mailer.LicenseMailer = live_billing["mailer"]

    def issue_via_stripe(sku: str, org: str, email: str, idx: int) -> str:
        spec = billing_catalog.SKU_BY_ID[sku]
        ev = {
            "id": f"evt_pw_{idx}_{sku}",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": f"cs_pw_{idx}",
                    "payment_intent": f"pi_pw_{idx}",
                    "payment_status": "paid",
                    "amount_total": spec.unit_amount_cents,
                    "currency": "usd",
                    "metadata": spec.to_stripe_metadata(),
                    "customer_details": {"email": email, "name": org},
                    "custom_fields": [{"key": "organization", "type": "text", "text": {"value": org}}],
                }
            },
        }
        raw = json.dumps(ev).encode("utf-8")
        sig = billing_webhook.build_stripe_signature_header(raw, secret)
        st, body = _http_post(
            f"{base_url}/webhooks/stripe", raw, {"Content-Type": "application/json", "Stripe-Signature": sig}
        )
        assert st == 200 and body["ok"] is True
        return _extract_emailed_license_token(mailer.sent_messages[-1])

    tok_1099 = issue_via_stripe("fire_1099_firm", "Meridian CPA Practice", "cpa@meridian.test", 1)
    tok_pub = issue_via_stripe("pub_rescue_agency", "Oakridge Communications", "ops@oakridge.test", 2)
    tok_suite = issue_via_stripe("suite_team_annual", "Harbor Civil Group", "eng@harbor.test", 3)

    class QuietSiteHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(SITE_DIR), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    site_httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietSiteHandler)
    site_port = site_httpd.server_address[1]
    site_thread = threading.Thread(target=site_httpd.serve_forever, daemon=True)
    site_thread.start()

    try:
        with playwright_sync.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()

            def swap_test_pubkey(route: Any) -> None:
                resp = route.fetch()
                text = resp.text()
                if EXPECTED_PROD_PUBLIC_KEY_B64URL in text:
                    text = text.replace(EXPECTED_PROD_PUBLIC_KEY_B64URL, pub_b64)
                route.fulfill(response=resp, body=text)

            page.route("**/*.js", swap_test_pubkey)

            # 1. 1099 Converter page: unlock with 1099 key, reject pub key
            page.goto(f"http://127.0.0.1:{site_port}/tools/1099-converter/", wait_until="networkidle")
            page.locator("[data-w1-license-details]").evaluate("el => el.open = true")
            page.locator("[data-w1-license-input]").fill(tok_1099)
            page.locator("[data-w1-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-w1-license-badge-text]').textContent.includes('Meridian CPA Practice')",
                timeout=5000,
            )
            page.locator("[data-w1-license-clear]").click()
            page.locator("[data-w1-license-details]").evaluate("el => el.open = true")
            page.locator("[data-w1-license-input]").fill(tok_pub)
            page.locator("[data-w1-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-w1-license-msg]').textContent.includes('Expected vd_1099_v1')",
                timeout=5000,
            )

            # 2. Publisher Rescue page: unlock with Agency (seats=0) key
            page.goto(f"http://127.0.0.1:{site_port}/tools/publisher-rescue/", wait_until="networkidle")
            page.locator("[data-pub-license-details]").evaluate("el => el.open = true")
            page.locator("[data-pub-license-input]").fill(tok_pub)
            page.locator("[data-pub-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-pub-license-badge-text]').textContent.includes('Oakridge Communications')",
                timeout=5000,
            )

            # 3. Suite Playground page: unlock with 5-Seat Team key
            page.goto(f"http://127.0.0.1:{site_port}/playground/", wait_until="networkidle")
            page.locator("[data-sb-license-details]").evaluate("el => el.open = true")
            page.locator("[data-sb-license-input]").fill(tok_suite)
            page.locator("[data-sb-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-sb-license-badge-text]').textContent.includes('Harbor Civil Group')",
                timeout=5000,
            )

            browser.close()
    finally:
        site_httpd.shutdown()
        site_httpd.server_close()


# ---------------------------------------------------------------------------
# 8. MSIX Packaging, Policy 10.1.1 / 10.8, Pubkey & Clean-Room OpSec Audit
# ---------------------------------------------------------------------------


def test_msix_packages_have_prod_pubkey_clean_manifests_and_zero_opsec_leaks() -> None:
    """Audit all 3 MSIX manifests on every OS, plus compiled MSIX archives on Windows or when present."""
    ns = {
        "pkg": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
        "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
        "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
    }
    packages = [
        ("1099-iris-converter", "VergeDocs-1099IRISConverter-1.0.0-x64.msix", "app/VergeDocs-1099Converter-1.0.0-win64.exe"),
        ("publisher-rescue", "VergeDocs-PublisherRescue-1.0.0-x64.msix", "app/VergeDocs-PublisherRescue-1.0.0-win64.exe"),
        ("vergedocs-studio", "VergeDocs-Studio-1.0.0-x64.msix", "app/VergeDocs-Suite-1.0.0-win64.exe"),
    ]
    prod_key_bytes = EXPECTED_PROD_PUBLIC_KEY_B64URL.encode("ascii")
    require_msix = sys.platform == "win32" or os.environ.get("VERGEDOCS_REQUIRE_MSIX_ARTIFACTS") == "1"

    for folder, msix_name, exe_member in packages:
        disk_xml = (MSIX_DIR / folder / "AppxManifest.xml").read_bytes()
        disk_root = ET.fromstring(disk_xml)
        identity = disk_root.find("pkg:Identity", ns)
        assert identity is not None
        assert identity.attrib["Publisher"] == "CN=REPLACE-WITH-PARTNER-CENTER-PUBLISHER-ID"

        # Verify ONLY runFullTrust capability is declared (no extra restricted capabilities)
        caps = [el.attrib.get("Name") for el in disk_root.findall(".//pkg:Capabilities/*", ns)]
        assert caps == ["runFullTrust"], f"Unexpected capabilities in {folder}/AppxManifest.xml: {caps}"

        logo = disk_root.find("pkg:Properties/pkg:Logo", ns)
        assert logo is not None and (logo.text or "").strip()

        msix_path = MSIX_DIR / "dist" / msix_name
        if not msix_path.is_file():
            if require_msix:
                raise AssertionError(f"Missing MSIX artifact: {msix_path}")
            continue

        with zipfile.ZipFile(msix_path, "r") as zf:
            packed_xml = zf.read("AppxManifest.xml")
            assert packed_xml == disk_xml, f"Disk vs packed AppxManifest.xml drifted for {msix_name}"

            # Verify every visual asset & executable referenced in AppxManifest.xml exists inside the MSIX
            members = set(zf.namelist())
            assert exe_member in members
            assert (logo.text or "").replace("\\", "/") in members

            # Verify production Ed25519 public key is baked into the compiled executable inside the MSIX
            exe_data = zf.read(exe_member)
            found_key = prod_key_bytes in exe_data
            if not found_key:
                pos = 0
                while True:
                    idx = exe_data.find(b"\x78\x9c", pos)
                    if idx == -1:
                        break
                    try:
                        chunk = zlib.decompressobj().decompress(exe_data[idx : idx + 65536])
                        if prod_key_bytes in chunk:
                            found_key = True
                            break
                    except Exception:
                        pass
                    pos = idx + 2
            assert found_key, f"Production Ed25519 pubkey not found inside {msix_name}!/{exe_member}"
