# VergeDocs — 30-Day Organic Community Authority Playbook

> **Hard Guardrails:** Strictly **ZERO cold emailing** · **ZERO paid ads (`$0/day`)** · **ZERO astroturfing** · **`© 2026 VergeDocs` clean-room brand identity only**  
> **Core Principle:** Lead every single post with a **free, MIT-licensed, runnable technical artifact** (`examples/` script, reproducible benchmark, or verifiable zero-upload browser tool) that solves the reader's pain point even if they never spend a dollar.

---

## 1. Disclosure Best Practices & Anti-Spam Rules

Every community in this playbook aggressively moderates disguised marketing. Follow these rules without exception:

### Transparent Maintainer Disclosure
- **Always disclose affiliation upfront** in one plain sentence (e.g., *"Disclosure: I maintain VergeDocs; the script/generator linked below is MIT-licensed and standalone, and we also sell commercial offline Windows utilities for teams who want a GUI/batch runner."*).
- **Never** post from alt accounts, never fake "just stumbled across this tool!" phrasing, and never upvote/brigade your own threads.
- **Keep commercial links secondary:** Put the MIT open-source script, exact CLI snippet, or technical diagnostic matrix at the top. Mention commercial offline tools or free trials only once at the bottom as an optional path.

### Anti-Spam & Community Hygiene Rules
1. **9:1 Helpful Comment Ratio:** Before submitting any link or Show post to a subreddit or technical forum, contribute helpful, link-free technical answers on unrelated threads in that community (e.g., debugging SPF/DKIM, PowerShell TLS handshakes, IRS Pub. 1220 byte offsets, or RAG table chunking).
2. **Zero Cross-Post Spam Blasts:** Space submissions across the 30-day calendar (at most 1–2 communities per week; never drop the same text across multiple subreddits on the same day).
3. **Subreddit & Platform Rule Check Before Clicking Submit:** Check each community's sidebar rules (`r/sysadmin` vendor rules, `r/msp` Vendor Promotion / AMAs, `r/accounting` self-promotion policy, Lobste.rs tag guidelines, HN Show HN guidelines — must be something people can directly try without signing up).
4. **Stay Live for 3+ Hours Post-Publish:** Answer every technical objection with code, byte offsets, or benchmark reproduction commands. If someone spots a real edge case (e.g., an unusual copier firmware quirk or 1099-B record layout), open an issue or commit a fix and reply with the commit link.
5. **No Cold Outreach:** Never scrape emails or DM community members unsolicited. Respond publicly in threads so future searchers benefit.

---

## 2. 30-Day Organic Launch Calendar

| Window | Day | Channel | Technical Hook & Free Artifact | Target Audience |
| --- | --- | --- | --- | --- |
| **Week 1** | Day 1–2 | Warm-up (Comments Only) | Answer 3–5 live threads in `r/sysadmin`, `r/accounting`, and `r/LocalLLaMA` with zero links | Sysadmins, CPAs, AI Engineers |
| **Week 1** | Day 3 (Tue 09:00 ET) | **Show HN** | Zero-upload browser binary parser (`.xer`, `.vsdx`, `.mpp`, IRS FIRE 1099) + `examples/airgap-mcp-rag-starter/` | Developers, Security/AI Engineers |
| **Week 1** | Day 5 (Thu) | **Dev.to** | Deep-dive tutorial: *Parsing 750-Byte IRS Pub. 1220 FIRE Files & Building Table-Preserving Airgap RAG Pipelines in Pure Python* | Python / Node / RAG Developers |
| **Week 2** | Day 8 (Tue 10:00 ET) | **r/sysadmin** | Read-only PowerShell script `Diagnose-M365CopierSmtp.ps1` for Microsoft 365 `535 5.7.139` SMTP AUTH failures | Enterprise Sysadmins |
| **Week 2** | Day 10 (Thu) | **Microsoft Tech Community** | Technical reference post in Exchange / M365 & Office Migration boards: `535 5.7.139` diagnostic checklist + Publisher Oct 2026 `.pub` EOL audit workflow | M365 Admins & IT Architects |
| **Week 2** | Day 12 (Sat) | Follow-up Engineering | Ship any community-reported fixes/PRs from Week 1–2 feedback into `examples/` & `CHANGELOG` | Contributors & Early Adopters |
| **Week 3** | Day 15 (Tue 10:00 ET) | **r/accounting** | MIT-licensed zero-PII `generate_fire_2026.py` synthetic IRS Pub. 1220 FIRE test file generator covering all 7 1099 forms for Tax Year 2026 IRIS testing | CPAs, Tax Technologists, ERP Admins |
| **Week 3** | Day 17 (Thu 10:00 ET) | **r/LocalLLaMA** | `examples/airgap-mcp-rag-starter/` — zero-egress `.xer`/`.vsdx`/`.mpp` extraction + table-preserving chunker + PII redaction for local LLMs & MCP | Local LLM / RAG / Privacy Builders |
| **Week 4** | Day 22 (Tue 10:00 ET) | **r/msp** | MSP-ready `-Json` mode in `Diagnose-M365CopierSmtp.ps1` + remediation matrix (Direct Send vs. Entra HVE vs. LAN Graph OAuth 2.0 relay) | MSP Owners & Tier-3 Engineers |
| **Week 4** | Day 24 (Thu) | **Lobste.rs** | Technical post on deterministic zero-dependency binary/fixed-width parsing (OLE2 `.mpp`, `.xer`, `.vsdx`, 750-byte IRS FIRE) without LibreOffice/JVM | Systems & Parsing Engineers |
| **Week 4** | Day 26–30 | Recap & Evergreen Maintenance | Publish follow-up Dev.to post summarizing real-world edge cases collected across the 30 days; update `README.md` FAQs & benchmarks | Search / Evergreen Organic Traffic |

---

## 3. Channel-Specific Value-First Technical Post Drafts

### Channel 1: Show HN (Hacker News)
- **Submit URL:** `https://vergedocs.com/playground/` *(immediately verifiable in DevTools: 0 outbound network bytes)*
- **Title (78 chars):**
  `Show HN: VergeDocs – Zero-egress parsers for .xer, .vsdx, .mpp & 1099 FIRE`
- **Opening Author Comment (post right after submission):**
```text
Hi HN — I maintain VergeDocs. We built deterministic, zero-dependency in-memory parsers for the legacy enterprise formats that still break modern RAG and migration pipelines: Primavera P6 (.xer), Visio (.vsdx), MS Project (.mpp), WordPerfect (.wpd), Publisher (.pub), Access (.mdb/.accdb), Outlook (.pst/.msg), and 750-byte IRS Pub. 1220 FIRE 1099 files.

Two design constraints drove everything:
1. Zero mandatory cloud uploads — regulated teams should never have to ship schedules, legal archives, or SSN/TIN tax files to a third-party API.
2. Deterministic structure preservation — no flattening Visio connector graphs, no splitting Markdown tables mid-row during chunking, and exact integer-cent control tie-outs on fixed-width 1099 files.

What you can inspect or run right now with zero signup:
- Browser zero-upload playground (`https://vergedocs.com/playground/`): Open DevTools -> Network tab, load a built-in sample (or local .xer/.vsdx/.ods/.rtf/.eml/FIRE file), and verify 0 bytes leave the browser tab.
- MIT-licensed Python/Node SDKs, stdio MCP server (`io.github.vergedocs/vergedocs`), and 3 runnable examples in `https://github.com/vergedocs/vergedocs/tree/main/examples`:
  * `irs-fire-2026-test-generator`: generates synthetic 750-byte Pub. 1220 FIRE files across all 7 1099 forms (with exact per-form FATCA positions and signed negative 1099-B losses) using safe 555-area synthetic TINs.
  * `m365-smtp-535-diagnostic`: read-only PowerShell script diagnosing Microsoft 365 copier 535 5.7.139 SMTP AUTH failures.
  * `airgap-mcp-rag-starter`: offline `.xer`/`.vsdx`/`.mpp` -> PII redaction -> table-preserving RAG chunk pipeline.
- Benchmarks (reproducible locally via `benchmarks/run_benchmark.py`): 3.79 ms median p50 across the 6-fixture synthetic corpus, 22/22 structural invariants, and 60/60 clean + adversarial malformed fixtures handled with 0 crashes.

Disclosure: The SDKs, MCP server, benchmarks, and `examples/` are MIT-licensed; we sell commercial offline Ed25519 licenses for the 19-format Airgap Docker container and Windows desktop tools.

Would love feedback on legacy format quirks (especially weird Primavera XER encodings, OLE2 .mpp versions, or IRS Pub. 1220 edge cases) that have bitten your pipelines.
```

---

### Channel 2: `r/sysadmin`
- **Flair:** `PowerShell` or `Office 365` (check current subreddit flair)
- **Title:** `I wrote a read-only PowerShell diagnostic script for M365 copier SMTP 535 5.7.139 failures (checks TLS 587, MX port 25, SPF/DKIM/DMARC & EXO flags)`
- **Body:**
```text
With Exchange Online continuing to lock down legacy SMTP AUTH (`535 5.7.139 Authentication unsuccessful`), troubleshooting older Ricoh/Canon/Xerox/Brother/HP MFPs usually means bouncing between `Test-NetConnection`, OpenSSL/STARTTLS probes, `Resolve-DnsName`, and `Get-CASMailbox`.

I put together a **100% read-only** PowerShell script (`Diagnose-M365CopierSmtp.ps1`, MIT-licensed, zero `Set-*`/`Remove-*`/`Disable-*` cmdlets — AST-tested in CI) to pull everything into one report (or `-Json` for tickets):

What it checks:
1. TCP + `EHLO` + `STARTTLS` TLS version & cipher negotiation to `smtp.office365.com:587` (flags older MFPs stuck on TLS 1.0/1.1).
2. Resolves your primary MX and probes outbound TCP `25` + `STARTTLS` to immediately tell you if ISP/firewall port-25 blocking rules out Direct Send.
3. Audits `MX`, `SPF` (including optional `-CopierWanIp` match), `DKIM` (`selector1`/`selector2`), and `DMARC` policy.
4. Optional `-CheckExchangeOnline` flag: if `ExchangeOnlineManagement` is already connected in your shell, reads `Get-TransportConfig` and `Get-CASMailbox` `SmtpClientAuthenticationDisabled` flags without changing anything.
5. Prints a root-cause summary + comparison table of the 3 clean fixes (Direct Send vs. Microsoft Entra HVE vs. an on-LAN OAuth 2.0 Graph relay).

Script & source (MIT): https://github.com/vergedocs/vergedocs/tree/main/examples/m365-smtp-535-diagnostic

Example run:
```powershell
.\Diagnose-M365CopierSmtp.ps1 -SenderEmail scans@contoso.com -CopierWanIp 203.0.113.10
```

Full disclosure: I maintain VergeDocs (we also build a commercial offline LAN SMTP-to-Graph relay for fleets that can't use Direct Send/HVE), but this diagnostic script is completely standalone, MIT-licensed, and requires nothing from us. Happy to add extra checks (like specific connector/header probes) if folks have suggestions.
```

---

### Channel 3: `r/accounting`
- **Title:** `Free zero-PII IRS Pub. 1220 FIRE test file generator (all 7 1099 forms) for Tax Year 2026 IRIS migration testing`
- **Body:**
```text
For accounting teams, tax technologists, and ERP admins preparing for the IRS FIRE-to-IRIS transition (Tax Year 2026 / Jan 2027 filing season): one of the biggest headaches is testing IRIS CSV/XML converters and pre-flight validators without loading real contractor SSNs or client EINs into test tools.

We released a standalone, zero-dependency Python script (`generate_fire_2026.py`, MIT-licensed) that generates 100% synthetic, IRS Pub. 1220-compliant 750-byte fixed-width FIRE files across all 7 major 1099 forms:
- `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-B`, and `1099-K`
- Exact per-form FATCA indicator byte offsets (`1099-MISC`: pos 548, `1099-DIV`: pos 587, `1099-INT`: pos 600, `1099-B`: pos 619)
- Signed negative `1099-B` Box 8 / Box 11 losses paired with positive Code `4` federal withholding
- `1099-K` pos 547/548 Filer & Payment Type indicators + monthly `5a–5l` sums matching Box `1a`
- Exact integer-cent `T`/`A`/`B`/`C`/Combined Fed-State `K`/`F` control tie-outs
- Strictly synthetic TINs (`555`-area SSNs and valid synthetic EIN prefixes — no `000`/`666`/`900-999` rejection traps) + leading-zero East Coast ZIPs (`02108`, `06103`, `07030`) to catch Excel/CSV zero-stripping bugs.

Source & usage (MIT): https://github.com/vergedocs/vergedocs/tree/main/examples/irs-fire-2026-test-generator

```bash
python generate_fire_2026.py --form all --payees 10 --multi-payer --out synthetic_2026.fire
```

Disclosure: I maintain VergeDocs (we also offer an offline desktop FIRE-to-IRIS converter and a zero-upload browser validator at https://vergedocs.com/tools/1099-converter/), and we open-sourced this generator so anyone can stress-test their own IRIS workflow safely without touching live PII. Let me know if there are specific state CFS codes or 1099 edge cases worth adding!
```

---

### Channel 4: `r/msp`
- **Title:** `Read-only PowerShell script (with -Json output) to triage M365 copier 535 5.7.139 tickets across client sites`
- **Body:**
```text
MSP PSA/ticketing workflow tip for the wave of legacy MFP scan-to-email `535 5.7.139` tickets hitting clients right now:

Instead of manually testing port 587 TLS, checking if the client's Comcast/Spectrum circuit blocks outbound port 25 for Direct Send, and auditing SPF/DKIM/DMARC per ticket, we open-sourced a single **read-only** PowerShell script (`Diagnose-M365CopierSmtp.ps1`, MIT-licensed) that supports `-Json` output so you can run it from your RMM or drop the output straight into a ticket note:

```powershell
.\Diagnose-M365CopierSmtp.ps1 -SenderEmail scans@clientdomain.com -CopierWanIp 203.0.113.10 -Json
```

What it gives a Tier-1/Tier-2 tech in ~5 seconds without touching tenant settings:
- Confirms `smtp.office365.com:587` reachability + negotiated TLS protocol/cipher (catches old Ricoh/Canon/Xerox TLS 1.0 firmware immediately).
- Probes the client's actual Exchange Online MX on port `25` to confirm whether Direct Send is even viable on that ISP circuit.
- Checks `SPF` for the client's office WAN IP + `DKIM` (`selector1`/`selector2`) + `DMARC` policy.
- Optional `-CheckExchangeOnline` read-only inspection of tenant & mailbox `SmtpClientAuthenticationDisabled`.
- Outputs a clean 3-option remediation matrix (Direct Send vs. Entra HVE vs. on-LAN Graph OAuth 2.0 relay).

MIT repo link: https://github.com/vergedocs/vergedocs/tree/main/examples/m365-smtp-535-diagnostic

Disclosure: I maintain VergeDocs — we also publish 30 model-by-model copier menu guides (https://vergedocs.com/copiers/) and a commercial offline LAN Graph relay (`VergeDocs Scan Relay`) for clients whose hardware can't do OAuth 2.0 and whose ISP blocks port 25. The diagnostic script and copier guides are completely free to use.
```

---

### Channel 5: `r/LocalLLaMA`
- **Title:** `Zero-egress local RAG starter for legacy enterprise formats (.xer, .vsdx, .mpp, .eml, 1099 FIRE) — table-preserving chunks + deterministic PII redaction + MCP`
- **Body:**
```text
If you're building local RAG pipelines over real engineering, construction, legal, or finance archives, standard PDF-first parsers (MarkItDown, Docling, Unstructured) usually fail or drop structure on Primavera P6 schedules (`.xer`), Visio diagrams (`.vsdx`), MS Project files (`.mpp`), and fixed-width IRS 1099 FIRE dumps.

We put together a runnable, **zero-egress** Python starter (`examples/airgap-mcp-rag-starter/`) with `0` external runtime dependencies and `0` outbound network calls (verified in pytest by hard-blocking `socket.socket`!):

1. **In-memory native parsing** of `.xer`, `.vsdx` (preserves shape/connector graph topology + Mermaid output), `.mpp`, `.eml`, and IRS FIRE 1099 files.
2. **Deterministic indexed-placeholder PII redaction** (`strict`, `hipaa`, `tax_1099` profiles -> `[SSN_1]`, `[EMAIL_1]`) with exact substitution audit counts before anything hits your local embedding model or vector DB.
3. **Table-preserving semantic chunker** that never splits Markdown tables mid-row, repeats table headers across continuation chunks, and tags every JSONL chunk with `section_path`, `row_start`/`row_end`, and source `sha256`.
4. **Ready-to-copy MCP config** (`mcp_config.example.json`) for Claude Desktop / Cursor (`io.github.vergedocs/vergedocs` on the Official MCP Registry).

Starter code + tests (MIT): https://github.com/vergedocs/vergedocs/tree/main/examples/airgap-mcp-rag-starter
Zero-upload browser playground (check DevTools Network tab = 0 bytes): https://vergedocs.com/playground/

Disclosure: I maintain VergeDocs (open-core MIT SDKs/MCP/examples + commercial air-gapped Docker VPC appliance for enterprise SLAs). Curious what weird binary/legacy formats are still tripping up your local ingestion pipelines!
```

---

### Channel 6: Microsoft Tech Community (Exchange / Microsoft 365 & Office Migration Boards)
- **Board A (Exchange / M365):** *Read-only PowerShell Checklist for Troubleshooting Legacy MFP `535 5.7.139` SMTP AUTH Errors*
- **Body:**
```text
Hello Tech Community — sharing a lightweight, read-only PowerShell diagnostic script (`Diagnose-M365CopierSmtp.ps1`) for Exchange Online administrators auditing multifunction printers/scanners affected by SMTP AUTH Basic Auth retirement (`535 5.7.139 Authentication unsuccessful`).

Before deciding between Direct Send, Microsoft Entra High Volume Email (HVE), or a local Microsoft Graph (`Mail.Send` with Exchange RBAC mailbox scoping) relay, the script collects:
- `smtp.office365.com:587` TCP/STARTTLS reachability, negotiated TLS protocol/cipher, and advertised AUTH mechanisms
- Primary MX TCP port `25` reachability (to verify whether outbound port 25 is permitted on the branch circuit)
- Domain `MX`, `SPF` (including optional office WAN IP match), `DKIM` (`selector1`/`selector2`), and `DMARC` posture
- Optional read-only `Get-TransportConfig` and `Get-CASMailbox` `SmtpClientAuthenticationDisabled` check when run inside an existing `Connect-ExchangeOnline` session

It contains zero mutating cmdlets (`Set-*`/`Remove-*`/`Disable-*`) and is MIT-licensed:
https://github.com/vergedocs/vergedocs/tree/main/examples/m365-smtp-535-diagnostic

Disclosure: I maintain VergeDocs; the script above is standalone and MIT-licensed. For teams also planning around the October 2026 Microsoft Publisher end-of-life, we also maintain an offline `.pub` migration checklist at https://vergedocs.com/tools/publisher-rescue/. Feedback from Exchange admins on additional diagnostic checks is very welcome.
```

---

### Channel 7: Lobste.rs
- **Tags:** `python`, `security`, `programming` (or `release`)
- **URL:** `https://github.com/vergedocs/vergedocs/blob/main/benchmarks/BENCHMARK-REPORT.md` (or a technical Dev.to / `vergedocs.com/blog/` deep-dive engineering post — Lobste.rs prefers pure technical write-ups over marketing landing pages!)
- **Title:** `Deterministic, zero-dependency parsing of legacy enterprise formats (.xer, .vsdx, .mpp, IRS Pub. 1220 FIRE)`
- **Comment (concise, systems-focused):**
```text
Author/maintainer here. A quick technical summary of the parsing constraints that shaped this repo:

- IRS Pub. 1220 FIRE 1099: 750-byte fixed-width records must be decoded 1:1 as Latin-1 so stray multibyte characters never shift downstream byte offsets; FATCA indicator offsets vary per form (1099-MISC: 548, 1099-DIV: 587, 1099-INT: 600, 1099-B: 619); 1099-B permits signed negative values on profit/loss slots while strictly forbidding negatives on Code 4 withholding; all control totals use exact integer cents.
- Visio (.vsdx): OOXML package with `Connect` edge tables mapping `FromSheet` -> `ToSheet`; extracting graph topology deterministically beats rasterizing or stripping XML text.
- Primavera P6 (.xer): Tab-delimited `%T`/`%F`/`%R` relational tables with WBS and predecessor graphs.
- Adversarial safety: Tested against 60 clean + malformed fixtures (corrupt OLE2 FATs, zip bombs, path-traversal ZIP members, truncated streams) with zero external binaries and 0 unhandled crashes.

Open-core MIT SDKs/benchmarks/examples are in the repo; happy to discuss binary format edge cases or parser tradeoffs.
```

---

### Channel 8: Dev.to
- **Title:** `Why Legacy Enterprise Files Break RAG Pipelines — And How to Parse .xer, .vsdx, .mpp & 750-Byte IRS 1099 Files Offline in Pure Python`
- **Tags:** `python`, `ai`, `rag`, `opensource`
- **Article Structure (ready to publish as full technical post):**
  1. **The Silent Failure Mode in Enterprise RAG:** Show concrete examples of what happens when you feed a Primavera `.xer` schedule, a Visio `.vsdx` architecture diagram, or a 750-byte IRS FIRE file into a PDF-first text splitter (lost predecessor links, destroyed connector topology, split Markdown tables, leaked SSNs in vector embeddings).
  2. **Hands-On Walkthrough #1 — Generating Safe Synthetic IRS FIRE Test Data:** Walk through `examples/irs-fire-2026-test-generator/generate_fire_2026.py`, highlighting why exact integer-cent math, per-form FATCA positions, and Latin-1 1:1 byte offsets matter.
  3. **Hands-On Walkthrough #2 — Building a Zero-Egress Local RAG Pipeline:** Walk through `examples/airgap-mcp-rag-starter/rag_pipeline.py` (3-stage architecture: `extractors.py` -> `redactor.py` -> `chunker.py`), showing the exact provenance-tagged JSONL output and how `socket.socket` monkeypatching proves zero egress in CI.
  4. **Connecting Local Tools to Claude Desktop & Cursor via MCP:** Show the 10-line `mcp_config.example.json` using `npx -y vergedocs mcp` (`io.github.vergedocs/vergedocs`).
  5. **Transparent Disclosure & Links:** Link to the MIT repo (`https://github.com/vergedocs/vergedocs`), zero-upload browser playground (`https://vergedocs.com/playground/`), and benchmarks (`https://vergedocs.com/benchmarks/`).

---

## 4. Tracking Organic Authority (Without Invasive Telemetry)

Measure weekly traction strictly from public, privacy-preserving signals:
- GitHub stars, forks, clones, and issues/PRs on `github.com/vergedocs/vergedocs`
- `pip install vergedocs` (PyPI stats) and `npx vergedocs` (npm download counts)
- GitHub Releases `v1.0.0` `.exe` asset download counts & Scoop installs
- Official MCP Registry & Glama directory referrals
- Inbound search impressions & organic clicks in Google Search Console / Bing Webmaster Tools (especially for high-intent queries like `535 5.7.139 copier`, `IRS FIRE to IRIS 2026`, `Publisher EOL 2026`, and `parse xer python`)

---

© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com) · `dev@vergedocs.com`
