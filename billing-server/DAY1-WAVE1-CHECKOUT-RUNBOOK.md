# VergeDocs Wave 1 — Instant Day-1 Stripe + Gumroad Flip Runbook (<15 Minutes)

This runbook takes **VergeDocs Wave 1 Direct Checkout** (`Publisher Rescue`, `1099 IRIS Converter`, `Scan Relay`, and `VergeDocs Studio`) from cold start to live automated Ed25519 license fulfillment in under **15 minutes** once business banking and merchant accounts are active.

> **OpSec & Legal Entity Control:** Never hardcode an LLC name into public source files. Set the single environment variable `VERGEDOCS_LEGAL_ENTITY` at runtime on the billing host to flip all authenticated health responses, fulfillment metadata, and buyer license receipt emails in one step.

---

## Unified Production Ed25519 Keypair (Pre-Baked Into Shipped Binaries)

All shipped Wave-1 executables verify offline licenses against the single unified production Ed25519 public key:

```text
PRODUCTION_PUBLIC_KEY_B64URL = J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM
```

> **CRITICAL:** Do **NOT** generate a brand-new Ed25519 keypair on Day 1 unless you also rebuild and re-upload every `.exe` / `.msix` artifact with the new public key. Always mount the pre-generated matching private key from your offline secure vault and point `VERGEDOCS_SIGNING_KEY_PEM_FILE` to it. Confirm `public_key_b64url` on authenticated `GET /health` matches `J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM` before opening checkout!

---

## Wave 1 Pricing & Product Matrix

| Product | Tiers (USD, One-Time Perpetual) | Release Binary | Offline Token Prefix | Gumroad Permalinks |
| --- | --- | --- | --- | --- |
| **Publisher Rescue** | `$49` Solo (1 seat) / `$149` Team (5 seats) / `$299` Agency (Unlimited / 25+ seats) | `VergeDocs-PublisherRescue-1.0.0-win64.exe` | `vd_pub_v1` | `vergedocs-pub-rescue-solo`, `vergedocs-pub-rescue-team`, `vergedocs-pub-rescue-agency` |
| **1099 IRIS Converter** | `$49` Standard (1 seat, all 1099 forms) / `$149` Practice (5 seats, multi-payer, all 1099 forms) | `VergeDocs-1099Converter-1.0.0-win64.exe` | `vd_1099_v1` | `vergedocs-1099-standard`, `vergedocs-1099-firm` |
| **Scan Relay** | `$99` Single Site (up to 3 MFPs) / `$149` Office (up to 15 MFPs) / `$290` Multi-Site (up to 250 MFPs) / `$625` MSP Unlimited | `VergeDocs-ScanRelay-1.0.0-win64.exe` | `vd_relay_v1` | `vergedocs-scan-relay-single`, `vergedocs-scan-relay-office`, `vergedocs-scan-relay-multisite`, `vergedocs-scan-relay-msp` |
| **VergeDocs Studio** | `$29` Solo (1 seat, perpetual) / `$79` Team (5 seats, perpetual) | `VergeDocs-Suite-1.0.0-win64.exe` | `vd_suite_v1` | `vergedocs-studio-solo`, `vergedocs-studio-team` |

Cloud API recurring plans (Stripe only): **Starter** `$29/mo` (`cloud-starter-stripe`), **Pro** `$49/mo` (`cloud-pro-stripe`), **Team** `$199/mo` (`cloud-team-stripe`).

All copy-paste Gumroad titles, descriptions, permalinks, and SKU mappings live in [`gumroad_day1_manifest.json`](./gumroad_day1_manifest.json).

---

## Step 1 — Mount Pre-Baked Signing Key & Configure Runtime Env (2 min)

Copy the offline production Ed25519 private key from your encrypted vault to a root-only read-only path on the billing host (`/secrets/vergedocs_license_signing_ed25519.pem`, `chmod 600`) and configure:

```bash
export VERGEDOCS_LEGAL_ENTITY="<Approved Legal Entity LLC>"   # Defaults to "VergeDocs" if unset
export VERGEDOCS_SIGNING_KEY_PEM_FILE="/secrets/vergedocs_license_signing_ed25519.pem"
export VERGEDOCS_FULFILLMENTS_DB="/data/fulfillments.db"
export VERGEDOCS_ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"

# Stripe Live Credentials
export STRIPE_SECRET_KEY="sk_live_..."
export STRIPE_WEBHOOK_SECRET="whsec_..."

# Gumroad Live Credentials (GUMROAD_WEBHOOK_SECRET is mandatory — bare seller_id is rejected)
export GUMROAD_SELLER_ID="<gumroad_seller_id>"
export GUMROAD_WEBHOOK_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"

# Transactional Email (Resend, Postmark, or SMTP)
export VERGEDOCS_MAIL_PROVIDER="resend"
export RESEND_API_KEY="re_..."
export VERGEDOCS_MAIL_FROM="VergeDocs Billing <billing@vergedocs.com>"
export VERGEDOCS_MAIL_REPLY_TO="support@vergedocs.com"
```

---

## Step 2 — Start Billing Webhook Server & Verify `/health` (2 min)

```bash
python3 webhook_server.py --host 0.0.0.0 --port 8088
```

Verify both the minimal unauthenticated health probe and the authenticated diagnostics endpoint:

```bash
# Public health probe (intentionally minimal — leaks zero counters or entity info):
curl -sS https://billing.vergedocs.com/health
# Expected: {"status":"ok"}

# Authenticated diagnostics check (must match pre-baked unified public key):
curl -sS -H "Authorization: Bearer ${VERGEDOCS_ADMIN_TOKEN}" https://billing.vergedocs.com/health | python3 -m json.tool
```

Confirm `"ok": true`, `"catalog_skus": 16`, `"legal_entity"` matching `VERGEDOCS_LEGAL_ENTITY`, and `"public_key_b64url": "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"`.

---

## Step 3 — Provision Stripe Products, Prices & Payment Links via `--apply` (3 min)

1. Dry-run first (default behavior, zero network calls) to confirm 100% `site/` checkout slot coverage:

```bash
python3 setup_stripe_catalog.py --include-gumroad-urls
```

2. Execute live idempotent Stripe sync (`--apply` required to mutate Stripe) and emit drop-in checkout URLs:

```bash
python3 setup_stripe_catalog.py \
  --apply \
  --include-gumroad-urls \
  --out checkout-urls.json \
  --js-out checkout-urls.js
```

3. Register the Stripe live webhook in **Stripe Dashboard → Developers → Webhooks → Add endpoint**:
   - **Endpoint URL:** `https://billing.vergedocs.com/webhooks/stripe`
   - **Events to listen to:**
     - `checkout.session.completed` (handles all one-time purchases & initial subscription checkout)
     - `invoice.paid` (handles `subscription_cycle` renewals and `manual` Airgap PO/ACH/Wire invoices; `subscription_create` invoices are safely ignored to prevent double-issuing)
   - Copy the signing secret (`whsec_...`) into `STRIPE_WEBHOOK_SECRET` and restart `webhook_server.py`.

---

## Step 4 — Publish Wave-1 Gumroad Listings & Wire `/webhooks/gumroad` (5 min)

1. Create each product tier in Gumroad using the exact fields in [`gumroad_day1_manifest.json`](./gumroad_day1_manifest.json) (all 11 Wave-1 tiers including `scan_relay_office` `$149` and Studio Solo `$29` / Team `$79`):
   - Set **Custom URL / Permalink** to the exact `gumroad_permalink` (e.g., `vergedocs-1099-standard`, `vergedocs-pub-rescue-solo`, `vergedocs-scan-relay-single`, `vergedocs-scan-relay-office`, `vergedocs-studio-solo`).
   - Add an optional custom checkout field named **`Organization`** (mapped automatically into the buyer's offline Ed25519 license key).
   - Attach the matching clean-room Windows `.exe` release artifact (or link directly to `https://vergedocs.com/tools/...`).
2. Configure **Gumroad Settings → Advanced → Ping**:
   - **Preferred (Proxy / Header Auth):** Point to `https://billing.vergedocs.com/webhooks/gumroad` with HMAC-SHA256 header `X-Gumroad-Signature: t=<ts>,v1=<hmac>` (or `X-Gumroad-Secret: <GUMROAD_WEBHOOK_SECRET>`).
   - **Direct Gumroad Ping Fallback:** `https://billing.vergedocs.com/webhooks/gumroad?token=<GUMROAD_WEBHOOK_SECRET>` (query parameters are automatically scrubbed as `?[REDACTED]` in server access logs).
   - Copy your Gumroad `seller_id` into `GUMROAD_SELLER_ID`.
3. Send a test Gumroad Ping from the Gumroad dashboard and verify HTTP `200` (note: by default `test=true` pings return `"ignored": true` to keep the production fulfillments ledger clean; temporarily set `VERGEDOCS_ALLOW_GUMROAD_TEST=1` only if you want a test ping to emit an email and increment `fulfillments_count`).

---

## Step 5 — Publish `checkout-urls.js` & Run Live Smoke Test (3 min)

1. Paste the emitted `window.VERGEDOCS_CHECKOUT_URLS = { ... };` block from `checkout-urls.js` into `site/assets/app.js` and deploy the static site.
2. Complete one `$1` (or `$0` 100%-off promo code) Stripe test checkout (or Stripe CLI `stripe trigger checkout.session.completed`) and confirm:
   - Webhook returns HTTP `200` with `"already_fulfilled": false` and `"email_sent": true`.
   - Buyer email arrives from `VergeDocs Billing <billing@vergedocs.com>` with Seller set to `VERGEDOCS_LEGAL_ENTITY` and a valid offline Ed25519 key.
   - Replaying the exact same Stripe event returns HTTP `200` with `"already_fulfilled": true` and sends **zero** duplicate emails.
   - Running the offline CLI verifier on the buyer's key succeeds with zero network access:
     - `VergeDocs-1099Converter-1.0.0-win64.exe license-status --license "<KEY>"`
     - `VergeDocs-PublisherRescue-1.0.0-win64.exe inspect-license --license "<KEY>"`
     - `VergeDocs-ScanRelay-1.0.0-win64.exe verify-license --key "<KEY>"`

---

© 2026 VergeDocs · https://vergedocs.com · billing@vergedocs.com · support@vergedocs.com
