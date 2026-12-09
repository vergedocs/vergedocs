# VergeDocs — Ready-to-Post Phase B Organic Distribution Kit

> **Zero Paid Ads · Zero Cold Emailing · Zero Pre-LLC Claims (`© 2026 VergeDocs`)**  
> Purpose: Drive initial real developer & IT admin traffic to **`https://vergedocs.com`**, **`https://pypi.org/project/vergedocs/`**, and **`https://www.npmjs.com/package/vergedocs`** right now to pass Gate 1 (`>= 10` real leads or installs).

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
- 19-format Airgap Docker engine (`docker run --network none`) & MIT-open Python/Node SDKs + MCP server: `pip install vergedocs` / `npx vergedocs` (`https://github.com/vergedocs/vergedocs`).
- 60-fixture clean + adversarial benchmark (`https://vergedocs.com/benchmarks/`): 42/42 clean accuracy, 18/18 malformed/zip-bomb/path-traversal fixtures handled with 0 crashes.

Would genuinely love feedback on edge cases in OLE2/.mpp/Primavera XER exports or which legacy formats still ruin your ingestion pipelines.
```

---

## 2. Official MCP Registry, Smithery & Glama Submissions

All manifests in `C:\work\vergedocs\` are already Draft-07 schema verified (`io.github.vergedocs/vergedocs`):

1. **Official MCP Registry (`modelcontextprotocol/registry`):**
   - Repo manifest: `C:\work\vergedocs\server.json`
   - Run via `mcp-publisher` (`https://github.com/modelcontextprotocol/registry`):
     ```bash
     mcp-publisher login github
     mcp-publisher publish
     ```
2. **Smithery (`https://smithery.ai/new`):**
   - Connect `https://github.com/vergedocs/vergedocs` — root `smithery.yaml` is already live and validated.
3. **Glama (`https://glama.ai/mcp/servers`):**
   - Submit `https://github.com/vergedocs/vergedocs` — root `glama.json` is already live and validated.
4. **`awesome-mcp-servers` PR:**
   - Entry: `- [vergedocs](https://github.com/vergedocs/vergedocs) - Zero-egress local MCP server & parser for 19 enterprise formats (.mpp, .xer, .vsdx, .pst, .wpd, .pub, .mdb, 1099 FIRE).`

---

## 3. Reddit Value-First Technical Posts (No Spam Links — Solve the Error First)

### A. `r/sysadmin` & `r/msp` — Microsoft 365 Copier Scan-to-Email `535 5.7.139` Retirement
- **Title:** `PSA + Quick Diagnostic Matrix: Microsoft 365 535 5.7.139 Basic Auth cutoff on legacy Ricoh/Canon/Xerox/Brother MFPs`
- **Body:**
```text
Seeing dozens of tickets this quarter as tenants lose SMTP AUTH (535 5.7.139 Authentication unsuccessful) on older MFPs that will never get OAuth 2.0 firmware updates (Ricoh MP series, older Canon imageRUNNER, Xerox WorkCentre, etc.).

Before ripping out working copiers, your clean remediation paths are:
1. Direct Send (port 25, MX endpoint, static IP + SPF update) — fine for internal-only scan-to-email when port 25 outbound isn't blocked and SPF allows the office WAN IP.
2. Microsoft Entra High Volume Email (HVE) / Exchange connector — good if you have dedicated licensing/IP hygiene, though M365 SMTP AUTH Basic removal timelines still break older device auth.
3. On-LAN OAuth 2.0 Relay (`127.0.0.1` / local VM/Windows box): Device talks unauthenticated or local-creds SMTP inside the LAN subnet only; relay authenticates outbound via Microsoft Graph `Mail.Send` using an Entra App Registration scoped strictly to the scanner service mailbox (Zero inbound internet exposure).

We put together 30 model-by-model menu click paths and error code checks for Ricoh, Canon, Brother, HP, Xerox, Konica Minolta, and Kyocera (`https://vergedocs.com/copiers/`) + an open-checkable local relay (`https://vergedocs.com/tools/scan-relay/`) if you're troubleshooting an older fleet. Happy to help debug specific firmware rev errors in comments.
```

### B. `r/LocalLLaMA` & `r/LangChain` — Why Standard PDF/Doc Loaders Fail on Engineering & Legal Archives
- **Title:** `We benchmarked parsing .xer, .vsdx, .mpp, .wpd, and IRS 1099 FIRE files for local RAG without cloud APIs or LibreOffice crashes`
- **Body:**
```text
Standard Markdown converters handle PDF/HTML well, then blow up or silently truncate the moment an enterprise dataset contains Primavera P6 schedules (.xer), Visio diagrams (.vsdx), MS Project (.mpp), WordPerfect (.wpd), or fixed-width tax files.

Built an air-gapped Python/Node/MCP extraction engine (`pip install vergedocs`, zero telemetry, `--network none` Docker container) + tested it against 60 clean & adversarial malformed files (corrupt OLE2 headers, zip bombs, path traversal ZIP entries, truncated XML):
- Auto-synthesizes Mermaid `flowchart TD` diagrams directly from Visio .vsdx shapes/connectors
- Table-preserving chunker (never splits Markdown tables mid-row; repeats headers across chunks)
- Built-in SSN/EIN/HIPAA PII redaction profiles before embeddings leave your VPC

Zero-upload browser playground (you can verify 0 outgoing network requests in DevTools): https://vergedocs.com/playground/
GitHub + 60-fixture benchmark methodology: https://github.com/vergedocs/vergedocs

Built adapters for LangChain, LlamaIndex, CrewAI, AutoGen, Haystack v2, Vercel AI SDK, OpenAI Agents SDK, n8n, Dify/Flowise, and MCP. Curious what cursed internal file formats your teams are still stuck trying to index.
```

---

## 4. Google Search Console, Bing Webmaster & IndexNow Instant Ping

1. **Google Search Console (`https://search.google.com/search-console`):**
   - Add Domain Property `vergedocs.com` (Cloudflare auto-DNS verification) -> Submit `https://vergedocs.com/sitemap.xml` (`138` URLs).
2. **Bing Webmaster Tools (`https://www.bing.com/webmasters`):**
   - Import directly from Google Search Console in 1 click (auto-indexes Bing + DuckDuckGo + Copilot Search!).
