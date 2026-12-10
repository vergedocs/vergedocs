# VergeDocs — Ready-to-Post Phase B Organic Distribution Kit

> **Zero Paid Ads · Zero Cold Emailing · Zero Pre-LLC Claims (`© 2026 VergeDocs`)**  
> Purpose: Drive organic developer and IT admin traffic to **`https://vergedocs.com`**, **`https://pypi.org/project/vergedocs/`**, and **`https://registry.npmjs.org/vergedocs`** (`npx vergedocs`).

---

## 1. Show HN (Hacker News)

- **Submit URL:** `https://news.ycombinator.com/submit`
- **URL to link:** `https://vergedocs.com/playground/` *(Best conversion hook: 100% client-side binary parser — visitors can verify `0` network bytes uploaded in DevTools right away)*
- **Title (79 chars — fits HN limit cleanly):**
  `Show HN: VergeDocs – Parse .mpp, .xer, .vsdx, .wpd, .pub & 1099 FIRE 100% in-browser`
- **First Comment (post immediately after submitting):**
```text
Hey HN — I built VergeDocs because RAG and document pipelines still break silently on legacy enterprise formats: MS Project (.mpp), Primavera P6 (.xer), Visio (.vsdx), WordPerfect (.wpd), Publisher (.pub), Outlook (.pst/.msg), Access (.mdb/.accdb), and fixed-width IRS Pub 1220 1099 FIRE files.

Two things we refused to ship:
1. No mandatory cloud uploads for sensitive schedules/tax/eDiscovery files.
2. No "silent fail" chunking that drops Markdown table headers mid-row or leaks SSNs/EINs into vector stores.

What's live right now to inspect directly:
- Zero-upload browser Playground (`https://vergedocs.com/playground/`): Open Chrome DevTools -> Network tab and drop in a real .xer / .vsdx / .ods / .rtf / .eml / 1099 file (or click the built-in samples). Pure-JS DEFLATE + OLE2 sector/stream parsing extracts Markdown, table-preserving RAG JSON chunks (live token slider), Gantt schedules (.xer), auto-generated SVG/Mermaid flowcharts (.vsdx), and client-side PII/TIN redaction with zero bytes leaving the tab.
- 19-format Airgap Docker engine (`docker run --network none`) & MIT-open Python/Node SDKs + MCP server (`io.github.vergedocs/vergedocs` on the Official MCP Registry): `pip install vergedocs` / `npx vergedocs` (`https://github.com/vergedocs/vergedocs`) plus GitHub Action (`https://github.com/vergedocs/vergedocs-action`).
- 60-fixture clean + adversarial benchmark (`https://vergedocs.com/benchmarks/`): 42/42 clean accuracy, 18/18 malformed/zip-bomb/path-traversal fixtures handled with 0 crashes (aggregate p50 0.499 ms, 2.148 MB peak RSS delta).

Would genuinely love feedback on edge cases in OLE2/.mpp/Primavera XER exports or which legacy formats still ruin your ingestion pipelines.
```

---

## 2. MCP Registry, Glama, GitHub Action & Directory Submissions

All manifests in `C:\work\vergedocs\` are schema-verified for **`io.github.vergedocs/vergedocs`** (`0.1.0`):

1. **Official MCP Registry (`io.github.vergedocs/vergedocs` `0.1.0`) — LIVE:**
   - Verified endpoint: `https://registry.modelcontextprotocol.io/v0/servers?search=vergedocs`
   - Repo manifest & CI workflow: `server.json` and `.github/workflows/publish-mcp-registry.yml`
2. **Glama MCP Directory (`@vergedocs/vergedocs`) — LIVE:**
   - Live listing: `https://glama.ai/mcp/servers/@vergedocs/vergedocs` (score badge rated **B**)
   - Badge URL: `https://glama.ai/mcp/servers/@vergedocs/vergedocs/badges/score.svg` (embedded in `README.md` for `punkpeye/awesome-mcp-servers` PR compliance)
3. **GitHub Action (`vergedocs/vergedocs-action` `v1.0.0`) — LIVE:**
   - Repository: `https://github.com/vergedocs/vergedocs-action`
   - Release `v1.0.0`: `https://github.com/vergedocs/vergedocs-action/releases/tag/v1.0.0`
4. **Smithery (`smithery.yaml`):**
   - Self-serve submissions on Smithery retired October 31, 2026 (`https://www.smithery.ai/future`). Keep `smithery.yaml` in repo root only as reference metadata.
5. **Additional MCP Directories (Submission Queue):**
   - **MCPServers.org (`wong2/awesome-mcp-servers`):** `https://mcpservers.org/submit`
   - **PulseMCP:** `https://www.pulsemcp.com/submit`
   - **MCP.so:** `https://mcp.so/submit`
   - **`punkpeye/awesome-mcp-servers` PR entry:**
     `- [vergedocs](https://github.com/vergedocs/vergedocs) - Zero-egress local MCP server & parser for 19 enterprise formats (.mpp, .xer, .vsdx, .pst, .wpd, .pub, .mdb, 1099 FIRE).`

---

## 3. Reddit Value-First Technical Posts (No Spam Links — Solve the Error First)

### A. `r/sysadmin` & `r/msp` — Microsoft 365 Copier Scan-to-Email `535 5.7.139` Retirement
- **Title:** `PSA + Quick Diagnostic Matrix: Microsoft 365 535 5.7.139 Basic Auth cutoff on legacy Ricoh/Canon/Xerox/Brother MFPs`
- **Body:**
```text
Seeing dozens of tickets this quarter as tenants lose SMTP AUTH (535 5.7.139 Authentication unsuccessful) on older MFPs that will never get OAuth 2.0 firmware updates (Ricoh MP series, older Canon imageRUNNER, Xerox WorkCentre, etc.).

Before ripping out working copiers, your clean remediation paths are:
1. Direct Send (port 25, MX endpoint, static IP + SPF update) — works for internal-only scan-to-email when ISP outbound port 25 isn't blocked and SPF includes the office WAN IP, though anti-spoofing enforcement continues to tighten.
2. Microsoft Entra High Volume Email (HVE) / Exchange connector — viable for bulk internal/app mail, though legacy MFP TLS 1.0/1.1 stacks and SMTP AUTH constraints still trip older hardware.
3. On-LAN OAuth 2.0 Graph Relay: Copier talks local LAN SMTP (:2525, strict IP/CIDR allowlist) to an internal host; the relay authenticates outbound via Microsoft Graph `Mail.Send` using an Entra App Registration scoped via Exchange RBAC strictly to the dedicated scanner mailbox (zero inbound internet exposure, zero disk retention).

We documented 30 model-by-model menu click paths and error code checks for Ricoh, Canon, Brother, HP, Xerox, Konica Minolta, and Kyocera (`https://vergedocs.com/copiers/`) + a local LAN Graph relay (`https://vergedocs.com/tools/scan-relay/`) if you're remediating an older fleet. Happy to help debug specific firmware rev errors in comments.
```

### B. `r/LocalLLaMA` & `r/LangChain` — Why Standard PDF/Doc Loaders Fail on Engineering & Legal Archives
- **Title:** `We benchmarked parsing .xer, .vsdx, .mpp, .wpd, and IRS 1099 FIRE files for local RAG without cloud APIs or LibreOffice crashes`
- **Body:**
```text
Standard Markdown converters handle PDF/HTML well, then fail or silently flatten structure when an enterprise corpus includes Primavera P6 schedules (.xer), Visio diagrams (.vsdx), MS Project (.mpp), WordPerfect (.wpd), or fixed-width 750-byte tax files.

We built an air-gapped Python/Node/MCP extraction engine (`pip install vergedocs`, zero runtime dependencies, `--network none` Docker container) and benchmarked it across 60 clean & adversarial malformed files (corrupt OLE2 headers, zip bombs, path traversal ZIP entries, truncated archives):
- 42/42 clean accuracy and 18/18 adversarial fixtures handled with 0 crashes (aggregate p50 0.499 ms, 2.148 MB peak RSS delta, 0 leftover temp files)
- Auto-synthesizes Mermaid `flowchart TD` diagrams directly from Visio .vsdx shapes/connectors
- Table-preserving chunker (never splits Markdown tables mid-row; repeats headers across continuation chunks)
- Built-in SSN/EIN/HIPAA/1099 TIN redaction profiles before embeddings leave your VPC

Zero-upload browser playground (verify 0 outgoing network requests in DevTools): https://vergedocs.com/playground/
Benchmark methodology & results: https://vergedocs.com/benchmarks/
GitHub (MIT open-core SDKs + MCP): https://github.com/vergedocs/vergedocs

Curious which internal legacy file formats are still breaking your ingestion pipelines.
```

---

## 4. Search Indexing, Bing Webmaster & IndexNow Instant Ping

1. **IndexNow (`scripts/ping_indexnow.py`) — LIVE:**
   - Verified key file and submitted all **`138`** canonical URLs from `https://vergedocs.com/sitemap.xml` to `https://api.indexnow.org/indexnow` (feeds Bing, DuckDuckGo, Yandex, and ecosystem search indexes).
2. **Google Search Console (`https://search.google.com/search-console`):**
   - Verify Domain Property `vergedocs.com` -> submit `https://vergedocs.com/sitemap.xml` (`138` URLs).
3. **Bing Webmaster Tools (`https://www.bing.com/webmasters`):**
   - Import from Google Search Console to confirm sitemap coverage alongside live IndexNow pings.
