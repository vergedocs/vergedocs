# VergeDocs Zero-Touch Billing & Ed25519 License Fulfillment Server

Self-contained, zero-framework-dependency Day-1 monetization and offline Ed25519 license fulfillment infrastructure for **VergeDocs** (`https://vergedocs.com`).

## Architecture

- **`catalog.py`** — Single source of truth for all **16 VergeDocs commercial SKUs** across 6 product lines (`scan_relay`, `publisher_rescue`, `fire_1099`, `suite`, `cloud_api`, `airgap`) mapped 1:1 to every `data-checkout-slot` on `vergedocs.com`.
- **`license_issuer.py`** — Unified offline Ed25519 license signer (`cryptography`) producing tokens 100% byte-for-byte verified by every VergeDocs product binary:
  - `vd_airgap_v1` — VergeDocs Airgap VPC (`airgap-engine/license_manager.py`)
  - `vd_relay_v1` — VergeDocs Scan Relay (`tools/scan-relay/license_gate.py`)
  - `vd_pub_v1` — VergeDocs Publisher Rescue (`tools/publisher-rescue/license_gate.py`)
  - `vd_1099_v1` — VergeDocs 1099 Converter (`tools/1099-converter/license_gate.py`)
  - `vd_suite_v1` — VergeDocs Suite
  - `vd_api_v1` — VergeDocs Cloud API + MCP
- **`store.py`** — Thread-safe SQLite WAL idempotency ledger (`fulfillments.db`) preventing duplicate license generation or double emails on webhook retries, while storing zero card credentials.
- **`mailer.py`** — Zero-dependency transactional email dispatcher (`From: VergeDocs Billing <billing@vergedocs.com>`) supporting SMTP (STARTTLS/SSL), Resend HTTPS API, Postmark HTTPS API, and dry-run/mock transports.
- **`webhook_server.py`** — Stdlib `ThreadingHTTPServer` exposing:
  - `GET /health`
  - `POST /webhooks/stripe` (RFC-compliant `Stripe-Signature` HMAC-SHA256 verification with 5-minute replay-window tolerance, handling `checkout.session.completed` and `invoice.paid`)
  - `POST /webhooks/gumroad` (verifies `seller_id` and/or shared webhook secret; supports `application/x-www-form-urlencoded` and JSON)
- **`setup_stripe_catalog.py`** — 1-command idempotent Stripe REST API catalog provisioner (`urllib.request`, zero Stripe SDK) outputting the exact `window.VERGEDOCS_CHECKOUT_URLS` map for `site/assets/app.js`.

## 3-Minute Day-1 Go-Live

### 1. Preview Stripe Catalog & Slot Coverage (Zero Network Calls)

```bash
python setup_stripe_catalog.py --dry-run --out checkout-urls.json
```

### 2. Provision Live Stripe Products, Prices & Payment Links

```bash
export STRIPE_SECRET_KEY="sk_live_..."
python setup_stripe_catalog.py --apply --out checkout-urls.json --js-out checkout-urls.js
```

Paste the emitted `window.VERGEDOCS_CHECKOUT_URLS` block into `site/assets/app.js`.

### 3. Configure Unified Production Ed25519 Signing Key

All shipped VergeDocs executables verify against the unified production public key `J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM`. Mount the matching private key from your offline vault and reference it strictly via `VERGEDOCS_SIGNING_KEY_PEM_FILE` (never commit the private key).

### 4. Run the Webhook Server (Native or Docker)

```bash
export VERGEDOCS_SIGNING_KEY_PEM_FILE=/secrets/vergedocs_license_signing_ed25519.pem
export VERGEDOCS_ADMIN_TOKEN="..."
export STRIPE_WEBHOOK_SECRET="whsec_..."
export GUMROAD_SELLER_ID="..."
export GUMROAD_WEBHOOK_SECRET="..."
export VERGEDOCS_MAIL_PROVIDER="resend"   # or "postmark" or "smtp"
export RESEND_API_KEY="re_..."
python webhook_server.py --host 0.0.0.0 --port 8088
```

Or via Docker:

```bash
docker build -t vergedocs-billing .
docker run -d --name vergedocs-billing \
  -p 8088:8088 \
  -v vergedocs_billing_data:/data \
  -v /path/to/vergedocs_license_signing_ed25519.pem:/secrets/vergedocs_license_signing_ed25519.pem:ro \
  -e VERGEDOCS_SIGNING_KEY_PEM_FILE=/secrets/vergedocs_license_signing_ed25519.pem \
  -e VERGEDOCS_ADMIN_TOKEN="..." \
  -e STRIPE_WEBHOOK_SECRET="whsec_..." \
  -e GUMROAD_WEBHOOK_SECRET="..." \
  -e RESEND_API_KEY="re_..." \
  vergedocs-billing
```

## Running Tests

```bash
python -m pytest -v
```

---

© 2026 VergeDocs · https://vergedocs.com · billing@vergedocs.com · support@vergedocs.com
