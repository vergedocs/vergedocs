# VergeDocs Changelog — v0.2.0

**Release Date:** December 2026  
**Scope:** Pass 1–3 adversarial compliance, redaction, security hardening, package distribution, and open-source companion tools across `tools/`, `airgap-engine/`, `suite/`, `msix/`, `site/`, and `examples/`.

---

## 1. IRS Pub. 1220 FIRE & Pub. 5717 IRIS Compliance (Pass 1–3)

- **All 7 Major 1099 Forms Verified:** Full bidirectional support across `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-K`, and `1099-B` in both `tools/1099-converter/` and `airgap-engine/extractors.py`.
- **Exact Per-Form FATCA Byte Positions (`B`-Record 1-Based):** Enforced exact IRS Pub. 1220 offsets on both read and write:
  - `1099-MISC`: position `548`
  - `1099-DIV`: position `587`
  - `1099-INT`: position `600`
  - `1099-B`: position `619`
- **Signed Negative `1099-B` Losses & Strict Code `4` Guardrails:** Preserved signed negative profit/loss slots on `1099-B` (`B`, `C`, and `K` tie-outs) while strictly rejecting negative values in Code `4` (Federal Income Tax Withheld) and non-`1099-B` forms.
- **`1099-K` & `1099-R` Special Data Entries:**
  - `1099-K`: Preserved pos `547` (Type of Filer Indicator) and pos `548` (Type of Payment Indicator) end-to-end across FIRE parsing, single-form & multi-form IRIS CSV batch export, and CSV-to-FIRE round-trips.
  - `1099-R`: Mapped Amount Code `9` to Box `9b` (Total Employee Contributions), preserved pos `545–549` distribution/IRA/total flags, and preserved `SecondTINNotice` in IRIS XML exchange.
- **Official Pub. 5717 IRIS Taxpayer Portal CSV Parity:**
  - Split Individual vs. Entity columns cleanly (`First`/`Middle`/`Last`/`Suffix` vs. `Business or Entity Name Line 1/2`) and inferred actual Payer TIN type (`EIN` vs. sole-proprietor `SSN`).
  - Emitted blank `""` for unused optional boxes instead of `"0.00"` and excluded federal tax withholding (`Box 4` / `1099-DIV` Code `A`) from gross payment totals.
  - Hardened `B`-record fixed offsets (`287` Foreign Country Indicator, `288–327` Name Line 1, `328–367` Name Line 2) and continuous un-delimited 750-byte stream parsing.
- **Exact 18-Slot `C` & `K` Tie-Outs + Preflight Validator:** Verified every payment slot (`1..9`, `A..G`, `H`, `J`) in `C` and Combined Federal/State `K` records, strict 1:1 `latin-1` byte-offset decoding even on multibyte characters, TIN masking/redaction in all diagnostic and error strings (including duplicate `T` records and `<=4`-digit malformed TINs without corrupting ZIP+4 or sequence numbers), and explicit `IrisExchangeError` handling on cent overflows.

---

## 2. Airgap Engine, Redactor & Licensing Hardening

- **Word-Boundary TIN Column Redaction (`airgap-engine/redactor.py`):** Replaced loose substring matching with strict word-boundary detection so benign columns (`routing`, `accounting`, `destination`, `rating`) are never falsely redacted.
- **Compliance Profile Isolation:** Enforced `_enabled_types` strictly across structured table & metadata redaction (e.g., `profile="hipaa"` redacts SSNs/emails/DOB/MRN/IP while leaving EINs/TINs untouched when disabled; `profile="tax_1099"` focuses on tax & financial identifiers).
- **Exact Audit Counting:** Switched known-TIN replacements to `re.subn` so redaction audit summaries report exact substitution counts (`0` replacements -> `0` count; `N` replacements -> `N` count) with zero raw PII logged.
- **Strict FIRE Engine Validation (`airgap-engine/extractors.py`):** Surfaced explicit `validation["amount_errors"]` and `tie_out_passed=False` on disallowed negative amounts, non-numeric amount garbage, missing `T`/`F` records, duplicate `C` records, or orphan `B` records.
- **Offline Ed25519 Licensing & SBOM:** Added embedded `PRODUCTION_PUBLIC_KEY_B64URL` fallback in `LicenseManager._resolve_public_key()` (overridable via `VERGEDOCS_PUBLIC_KEY` / `VERGEDOCS_PUBLIC_KEY_FILE`) and regenerated the deterministic CycloneDX SBOM after Pass 3 hardening.

---

## 3. Desktop GUI, MSIX, Billing & Web Security Hardening

- **Local Web UI Security (`tools/1099-converter/app_gui.py`, `suite/server.py`, `tools/scan-relay/admin_ui.py`):**
  - Per-request Content-Security-Policy (CSP) script nonces (removed `unsafe-inline`) and `frame-ancestors 'none'`.
  - Strict `Host`+port validation, `Origin` validation on GET/POST (clean `403` on foreign, `null`, or malformed ports), query-string route stripping, and CSRF token verification.
  - Server-side MSIX Store Mode rendering (zero FOUC, strips license-key chrome and external web links when running in Microsoft Store sandbox mode).
- **Zero-Upload Browser Validator Parity (`site/assets/wave1-tools.js`):** Mirrored illegal negative/invalid `B` & `C` amount errors and `T`/`F` declared count mismatches into `totalErrors` and `tieOutPass` in the client-side browser validator.
- **Desktop & Billing Reliability:** Hardened Scan Relay dead-letter queue (`dlq.py`) and Graph sender retries, Publisher Rescue batch verification logs, and billing webhook/catalog validation (`billing-server/`).

---

## 4. Distribution & Open-Source Companion Tools (`examples/`)

- **Windows Package Distribution (`deploy/scoop/`, `releases/`):** Published official Scoop bucket manifests (`vergedocs/scoop-vergedocs`), Winget manifests, and SHA-256 verified standalone Win64 `.exe` releases (`v1.0.0`).
- **3 New MIT-Licensed, Pytest-Verified Companion Starters (`examples/`):**
  1. [`examples/irs-fire-2026-test-generator/`](examples/irs-fire-2026-test-generator/) — Standalone zero-dependency IRS Pub. 1220 750-byte synthetic test file generator covering all 7 1099 forms with exact FATCA positions, signed negative `1099-B` losses, `1099-K` pos 547/548 indicators, exact `C`/`K`/`T`/`F` tie-outs, and safe synthetic TINs.
  2. [`examples/m365-smtp-535-diagnostic/`](examples/m365-smtp-535-diagnostic/) — Read-only Windows PowerShell diagnostic script for Microsoft 365 copier `535 5.7.139` SMTP AUTH errors (port 587 TLS probe, MX Direct Send port 25 probe, SPF/DKIM/DMARC audit, optional read-only Exchange Online check, and remediation matrix), verified via PowerShell AST parsing with zero destructive cmdlets.
  3. [`examples/airgap-mcp-rag-starter/`](examples/airgap-mcp-rag-starter/) — Zero-egress local Python RAG pipeline parsing `.xer`, `.vsdx`, `.mpp`, `.eml`, and IRS FIRE files through `extractors.py`, `redactor.py`, and `chunker.py` into provenance-tagged, table-preserving JSONL chunks plus ready-to-use Claude Desktop / Cursor `mcp_config.example.json`.

---

© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com) · `support@vergedocs.com`
