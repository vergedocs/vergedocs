# VergeDocs Wave 1 — Instant Day-1 Stripe + Gumroad Flip Runbook (<15 Minutes)

This runbook takes **VergeDocs Wave 1 Direct Checkout** (`Publisher Rescue`, `1099 IRIS Converter`, `Scan Relay`, and `VergeDocs Studio`) from cold start to live automated Ed25519 license fulfillment in under **15 minutes** once business banking and merchant accounts are active.

> **OpSec & Legal Entity Control:** Never hardcode an LLC name into public source files. Set the single environment variable `VERGEDOCS_LEGAL_ENTITY` at runtime on the billing host to flip all health responses, fulfillment metadata, and buyer license receipt emails in one step.

---

## Wave 1 Pricing & Product Matrix

| Product | Tiers (USD) | Release Binary | Offline Token Prefix | Gumroad Permalinks |
| --- | --- | --- | --- | --- |
| **Publisher Rescue** | `$49` Solo / `$149` Team (5) / `$299` Agency (Unl.) | `VergeDocs-PublisherRescue-1.0.0-win64.exe` | `vd_pub_v1` | `vergedocs-pub-rescue-solo`, `vergedocs-pub-rescue-team`, `vergedocs-pub-rescue-agency` |
| **1099 IRIS Converter** | `$49` Standard (1 WS) / `$149` Firm (10 WS) | `VergeDocs-1099Converter-1.0.0-win64.exe` | `vd_1099_v1` | `vergedocs-1099-standard`, `vergedocs-1099-firm` |
| **Scan Relay** | `$99` Single / `$299` Multi-Site (25) / `$625` MSP (Unl.) | `VergeDocs-ScanRelay-1.0.0-win64.exe` | `vd_relay_v1` | `vergedocs-scan-relay-single`, `vergedocs-scan-relay-multisite`, `vergedocs-scan-relay-msp` |
| **VergeDocs Studio** | `$29` Solo / `$79` Team | `VergeDocs-Suite-1.0.0-win64.exe` | `vd_suite_v1` | `vergedocs-studio-solo`, `vergedocs-studio-team` |

All copy-paste Gumroad titles, descriptions, permalinks, and SKU mappings live in [`gumroad_day1_manifest.json`](./gumroad_day1_manifest.json).

---

## Step 1 — Set Runtime Environment & Legal Entity Flip (2 min)

On the billing host (or container secret store), configure:

```bash
export VERGEDOCS_LEGAL_ENTITY="<Approved Legal Entity LLC>"   # Defaults to "VergeDocs" if unset
export VERGEDOCS_SIGNING_PRIVATE_KEY_FILE="/secrets/ed25519_private.pem"
export VERGEDOCS_FULFILLMENTS_DB="/data/fulfillments.db"

# Stripe Live Credentials
export STRIPE_SECRET_KEY="sk_live_..."
export STRIPE_WEBHOOK_SECRET="whsec_..."

# Gumroad Live Credentials
export GUMROAD_SELLER_ID="<gumroad_seller_id>"
export GUMROAD_WEBHOOK_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"

# Transactional Email (Resend, Postmark, or SMTP)
export VERGEDOCS_MAIL_PROVIDER="resend"
export RESEND_API_KEY="re_..."
export VERGEDOCS_MAIL_FROM="VergeDocs Billing <billing@vergedocs.com>"
export VERGEDOCS_MAIL_REPLY_TO="support@vergedocs.com"
```

If generating a brand-new production Ed25519 keypair:

```bash
python3 -c "from license_issuer import generate_keypair, export_public_key_b64url; priv, pub = generate_keypair(); open('/secrets/ed25519_private.pem','wb').write(priv); open('/secrets/ed25519_public.pem','wb').write(pub); print('EMBED_PUBLIC_KEY_B64URL=', export_public_key_b64url(pub))"
chmod 600 /secrets/ed25519_private.pem
```

---

## Step 2 — Start Billing Webhook Server & Verify `/health` (2 min)

```bash
python3 webhook_server.py --host 0.0.0.0 --port 8088
```

Verify TLS-terminated health endpoint:

```bash
curl -sS https://billing.vergedocs.com/health | python3 -m json.tool
```

Expected response confirms `"ok": true`, `"catalog_skus": 16`, `"legal_entity"` matching `VERGEDOCS_LEGAL_ENTITY`, and your `public_key_b64url`.

---

## Step 3 — Provision Stripe Products, Prices & Payment Links via `--apply` (3 min)

1. Dry-run first (zero network calls) to confirm 100% `site/` checkout slot coverage:

```bash
python3 setup_stripe_catalog.py --dry-run --include-gumroad-urls
```

2. Execute live idempotent Stripe sync and emit drop-in checkout URLs:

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
     - `checkout.session.completed`
     - `invoice.paid`
   - Copy the signing secret (`whsec_...`) into `STRIPE_WEBHOOK_SECRET` and restart `webhook_server.py`.

---

## Step 4 — Publish Wave-1 Gumroad Listings & Wire `/webhooks/gumroad` (5 min)

1. Create each product tier in Gumroad using the exact fields in [`gumroad_day1_manifest.json`](./gumroad_day1_manifest.json):
   - Set **Custom URL / Permalink** to the exact `gumroad_permalink` (e.g., `vergedocs-1099-standard`, `vergedocs-pub-rescue-solo`, `vergedocs-scan-relay-single`, `vergedocs-studio-solo`).
   - Add an optional custom checkout field named **`Organization`** (mapped automatically into the buyer's offline Ed25519 license key).
   - Attach the matching clean-room Windows `.exe` release artifact (or link directly to `https://vergedocs.com/tools/...`).
2. Configure **Gumroad Settings → Advanced → Ping**:
   - **Ping URL:** `https://billing.vergedocs.com/webhooks/gumroad?token=<GUMROAD_WEBHOOK_SECRET>`
   - Alternatively, if routing through a proxy, pass header `X-Gumroad-Secret: <GUMROAD_WEBHOOK_SECRET>`.
   - Copy your Gumroad `seller_id` into `GUMROAD_SELLER_ID`.
3. Send a test Gumroad Ping from the Gumroad dashboard and verify HTTP `200`, `email_sent: true`, and `fulfillments_count` increment on `/health`.

---

## Step 5 — Publish `checkout-urls.js` & Run Live Smoke Test (3 min)

1. Paste the emitted `window.VERGEDOCS_CHECKOUT_URLS = { ... };` block from `checkout-urls.js` into `site/assets/app.js` and deploy the static site.
2. Complete one `$1` promo-code Stripe test checkout (or Stripe CLI `stripe trigger checkout.session.completed`) and confirm:
   - Webhook returns HTTP `200` with `"already_fulfilled": false` and `"email_sent": true`.
   - Buyer email arrives from `VergeDocs Billing <billing@vergedocs.com>` with Seller set to `VERGEDOCS_LEGAL_ENTITY` and a valid offline Ed25519 key.
   - Replaying the exact same Stripe event returns HTTP `200` with `"already_fulfilled": true` and sends **zero** duplicate emails.
   - Running the offline CLI verifier on the buyer's key succeeds with zero network access:
     - `VergeDocs-1099Converter-1.0.0-win64.exe license-status --license "<KEY>"`
     - `VergeDocs-PublisherRescue-1.0.0-win64.exe inspect-license --license "<KEY>"`
     - `VergeDocs-ScanRelay-1.0.0-win64.exe verify-license --key "<KEY>"`

---

© 2026 VergeDocs · https://vergedocs.com · billing@vergedocs.com · support@vergedocs.com
