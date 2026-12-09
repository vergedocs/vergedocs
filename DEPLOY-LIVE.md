# VergeDocs — 5-Minute Public Go-Live Guide (Cloudflare Pages)

This folder (`C:\work\vergedocs\site\`) is pre-LLC clean, zero-dependency, and ready for immediate public launch on **Cloudflare Pages** (`vergedocs.com`).

---

## Step 1: Register `vergedocs.com` on a Clean Cloudflare Account
1. Create a brand-new, isolated Cloudflare account dedicated to VergeDocs.
2. In **Domain Registration -> Register Domains**, register **`vergedocs.com`** at registrar cost.
3. Verify **WHOIS Redaction / Privacy Protection** is **ON** (enabled by default on Cloudflare Registrar).
4. Optional (2 minutes): Enable **Email Routing** in Cloudflare DNS to forward:
   - `support@vergedocs.com`
   - `billing@vergedocs.com`

---

## Step 2: Deploy `C:\work\vergedocs\site` to Cloudflare Pages

### Option A — Instant CLI Deploy (Recommended: Activates `/api/waitlist` Pages Function)
```powershell
npx wrangler login
npx wrangler pages deploy C:\work\vergedocs\site --project-name vergedocs
```

Optional lead-storage bindings in **Cloudflare Dashboard -> Workers & Pages -> `vergedocs` -> Settings -> Functions**:
- **KV Namespace Binding:** `WAITLIST_KV` (stores every lead JSON under `lead:<iso-timestamp>:<uuid>`)
- **Environment Variable (Secret):** `WAITLIST_WEBHOOK_URL` (`https://...` webhook for instant Slack/Discord/email notifications)

### Option B — 1-Click Drag-and-Drop (Static Only, Zero CLI)
1. Go to **Cloudflare Dashboard -> Workers & Pages -> Create -> Pages -> Direct Upload**.
2. Name the project **`vergedocs`** and drag **`C:\work\vergedocs\site`** into the upload box.
3. Click **Deploy site**. (If `/api/waitlist` is unbound on Direct Upload, the lead modal automatically falls back to a prefilled `mailto:billing@vergedocs.com` + one-click Copy Details confirmation state.)

---

## Step 3: Attach Custom Domains (`vergedocs.com` + `www.vergedocs.com`)
1. Open **Workers & Pages -> `vergedocs` -> Custom domains**.
2. Add **`vergedocs.com`** and confirm the automatic CNAME DNS record.
3. Add **`www.vergedocs.com`** — `_redirects` automatically 301-redirects `www.vergedocs.com` to `https://vergedocs.com/`.
4. Verify HTTPS and security headers (`_headers` applies HSTS, strict CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy`).

Smoke-test all 9 live routes:
- `https://vergedocs.com/`
- `https://vergedocs.com/airgap/`
- `https://vergedocs.com/benchmarks/`
- `https://vergedocs.com/pricing/`
- `https://vergedocs.com/tools/scan-relay/`
- `https://vergedocs.com/tools/publisher-rescue/`
- `https://vergedocs.com/tools/1099-converter/`
- `https://vergedocs.com/privacy/`
- `https://vergedocs.com/terms/`

---

## Step 4: Publish Distribution Channels (`pip`, `npx`, `github.com/vergedocs`)
1. **GitHub Org:** Create **`https://github.com/vergedocs`** under a clean brand account and publish the public benchmark corpus + SDK repos (`vergedocs-benchmarks`, `vergedocs-python`, `vergedocs-node`, `vergedocs-mcp`).
2. **PyPI (`pip install vergedocs`):** Create a clean PyPI account (`support@vergedocs.com`), claim the `vergedocs` package name, and publish the Python client/CLI (`python -m build && twine upload dist/*`).
3. **npm (`npx vergedocs`):** Create a clean npm account (`support@vergedocs.com`), claim `vergedocs`, and publish the Node CLI / MCP server (`npm publish --access public`).
4. **Live Checkout Activation:** Once Stripe Payment Links or Gumroad URLs are live, paste them into `window.VERGEDOCS_CHECKOUT_URLS` in `C:\work\vergedocs\site\assets\app.js` and re-deploy.

---

## Post-Approval Legal Entity Swap
<!-- LLC_ENTITY_SLOT -->

The live site currently publishes cleanly as **`VergeDocs`** (`© 2026 VergeDocs`) with zero premature LLC claims. Once **`Taurus Silver LLC`** state approval is confirmed, run this single PowerShell 1-liner to update every footer copyright across `C:\work\vergedocs\site\` and re-deploy:

```powershell
Get-ChildItem C:\work\vergedocs\site -Recurse -Include *.html | ForEach-Object { (Get-Content $_.FullName -Raw) -replace '&copy; 2026 VergeDocs', '&copy; 2026 Taurus Silver LLC &middot; DBA VergeDocs' | Set-Content $_.FullName -NoNewline }
```

Then update the entity notice on `/privacy/`, `/terms/`, and `/pricing/` to list `Taurus Silver LLC (DBA VergeDocs)` and re-run `npx wrangler pages deploy C:\work\vergedocs\site --project-name vergedocs`.
