<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/vergedocs-mark-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="brand/vergedocs-mark-light.svg" />
  <img src="brand/vergedocs-mark-dark.svg" alt="VergeDocs" width="64" height="64" />
</picture>

# VergeDocs

**Deterministic, zero-dependency document extraction for the legacy enterprise formats that break RAG pipelines — plus 100% offline B2B migration utilities.**

[![CI](https://github.com/vergedocs/vergedocs/actions/workflows/ci.yml/badge.svg)](https://github.com/vergedocs/vergedocs/actions/workflows/ci.yml)
[![13 Native Formats](https://img.shields.io/badge/Formats-13%20Native%20%7C%2019%20Airgap-2E5A44?style=flat-square)](#supported-formats--coverage-matrix)
[![3.79 ms Median p50](https://img.shields.io/badge/Median%20p50-3.79%20ms-0F766E?style=flat-square)](#measured-benchmarks)
[![22/22 Invariants](https://img.shields.io/badge/Invariants-22%2F22%20(100%25)-15803D?style=flat-square)](#measured-benchmarks)
[![Zero Egress Airgap](https://img.shields.io/badge/Airgap-Zero%20Egress%20VPC-1E293B?style=flat-square)](#4-self-hosted-airgap-docker)
[![Open Core: MIT](https://img.shields.io/badge/Open%20Core-MIT-334155?style=flat-square)](LICENSE)

[![vergedocs MCP server](https://glama.ai/mcp/servers/@vergedocs/vergedocs/badges/score.svg)](https://glama.ai/mcp/servers/@vergedocs/vergedocs)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-vergedocs-vergedocs-5af2d3c0/badge.svg)](https://www.tensorblock.co/mcp/servers/github-vergedocs-vergedocs-5af2d3c0)

[Quick-Install Matrix](#quick-install-matrix) · [Open-Source Examples](#open-source-companion-tools--starters-examples) · [Desktop & Browser Tools](#desktop-apps-airgap-vpc--live-browser-tools) · [Benchmarks](#measured-benchmarks) · [Coverage Matrix](#supported-formats--coverage-matrix) · [Changelog v0.2.0](CHANGELOG-v0.2.0.md) · [vergedocs.com](https://vergedocs.com)

</div>

---

## Quick-Install Matrix

| Channel | Install / Run Command | What You Get |
| --- | --- | --- |
| **Python SDK, CLI & MCP** | `pip install vergedocs` | Pure-stdlib Python 3.10+ SDK, `vergedocs` CLI, stdio MCP server (`13` native offline formats) |
| **Node.js CLI, ESM & MCP** | `npx vergedocs` | Zero-dependency Node.js 18+ CLI, ESM SDK, and `npx -y vergedocs mcp` server |
| **Windows Scoop Bucket** | `scoop bucket add vergedocs https://github.com/vergedocs/scoop-vergedocs`<br>`scoop install vergedocs/vergedocs-1099` | Official Scoop manifests for `vergedocs-1099`, `vergedocs-publisher-rescue`, `vergedocs-scan-relay`, and `vergedocs-suite` |
| **Direct Win64 `.exe` Releases** | [GitHub Releases `v1.0.0`](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) | Single-file offline Windows 64-bit desktop/CLI executables verified against [`releases/SHA256SUMS.txt`](releases/SHA256SUMS.txt) |
| **Official MCP Registry** | `io.github.vergedocs/vergedocs` | [Live Official Registry Entry](https://registry.modelcontextprotocol.io/v0/servers?search=vergedocs) · [Glama Directory (Grade B)](https://glama.ai/mcp/servers/@vergedocs/vergedocs) |
| **Self-Hosted Airgap Docker** | `docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap` | Hardened zero-egress `--network none` VPC appliance supporting all `19` formats + PII/HIPAA/1099 redaction |

---

## Open-Source Companion Tools & Starters (`examples/`)

Three standalone, MIT-licensed, test-verified utilities ready to clone and run immediately — zero cloud calls, zero vendor lock-in:

| Starter | What It Does | Run Locally |
| --- | --- | --- |
| [**`examples/irs-fire-2026-test-generator/`**](examples/irs-fire-2026-test-generator/) | Zero-dependency Python CLI that generates 100% synthetic, IRS Pub. 1220-compliant 750-byte FIRE test files across **all 7 1099 forms** (`NEC`, `MISC`, `INT`, `DIV`, `R`, `B` w/ signed losses + positive Code `4`, `K` w/ pos 547/548), exact per-form FATCA offsets, and exact `C`/`K`/`T`/`F` tie-outs with safe `555`-area/synthetic TINs | `python examples/irs-fire-2026-test-generator/generate_fire_2026.py --form all --payees 5 --out sample.fire` |
| [**`examples/m365-smtp-535-diagnostic/`**](examples/m365-smtp-535-diagnostic/) | **100% read-only** Windows PowerShell diagnostic script for legacy copier/scanner Microsoft 365 `535 5.7.139` SMTP AUTH failures — tests `smtp.office365.com:587` TLS, MX Direct Send port 25, SPF/DKIM/DMARC, optional read-only Exchange Online flags, and prints a Direct Send vs. Entra HVE vs. Graph OAuth 2.0 relay matrix | `.\examples\m365-smtp-535-diagnostic\Diagnose-M365CopierSmtp.ps1 -SenderDomain contoso.com` |
| [**`examples/airgap-mcp-rag-starter/`**](examples/airgap-mcp-rag-starter/) | Zero-egress Python RAG pipeline parsing `.xer` (Primavera P6), `.vsdx` (Visio), `.mpp` (MS Project), `.eml`, and IRS FIRE files through `extractors.py` + `redactor.py` + `chunker.py` into provenance-tagged, table-preserving JSONL chunks + ready-to-copy Claude Desktop / Cursor `mcp_config.example.json` | `python examples/airgap-mcp-rag-starter/rag_pipeline.py --redact strict --out chunks.jsonl` |

---

## Desktop Apps, Airgap VPC & Live Browser Tools

Every VergeDocs desktop tool runs **100% locally** with zero telemetry, zero cloud uploads, and offline Ed25519 license keys. Try the live zero-upload browser utilities directly in DevTools (`0` outbound bytes):

| Product | Primary Use Case | Distribution & Offline Trial | Live Browser Tool / Docs |
| --- | --- | --- | --- |
| **VergeDocs 1099 Converter** | Offline bidirectional IRS Pub. 1220 FIRE 750-byte ↔ IRS IRIS CSV (100-return auto-batch) & IRIS XML across all 7 1099 forms with exact-cent tie-out | [`VergeDocs-1099Converter-1.0.0-win64.exe`](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) · `scoop install vergedocs/vergedocs-1099` · Free 3-payee trial (`$49–$149` one-time) | [vergedocs.com/tools/1099-converter/](https://vergedocs.com/tools/1099-converter/) |
| **VergeDocs Publisher Rescue** | Offline bulk Microsoft Publisher (`.pub`) to PDF/DOCX/PPTX migration & Oct 2026 EOL folder audit report (via local LibreOffice) | [`VergeDocs-PublisherRescue-1.0.0-win64.exe`](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) · `scoop install vergedocs/vergedocs-publisher-rescue` · Free 3-PDF trial (`$49–$299` one-time) | [vergedocs.com/tools/publisher-rescue/](https://vergedocs.com/tools/publisher-rescue/) |
| **VergeDocs Scan Relay** | On-prem LAN SMTP (`:2525`) to Microsoft 365 Graph OAuth 2.0 (`Mail.Send`) copier relay with IP allowlist, DLQ & zero disk retention | [`VergeDocs-ScanRelay-1.0.0-win64.exe`](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) · `scoop install vergedocs/vergedocs-scan-relay` · Free 10-scan / 1-copier trial (`$99–$625` one-time) | [vergedocs.com/tools/scan-relay/](https://vergedocs.com/tools/scan-relay/) · [30 Copier Guides](https://vergedocs.com/copiers/) |
| **VergeDocs Suite** | Zero-retention commercial viewer workbench & 19-format batch exporter (Rendered Tables, RAG Markdown, Structured JSON, HTML) | [`VergeDocs-Suite-1.0.0-win64.exe`](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) · `scoop install vergedocs/vergedocs-suite` · Free 5-file trial (`$79/yr` Solo · `$199/yr` 5-Seat Team) | [vergedocs.com/pricing/](https://vergedocs.com/pricing/) |
| **VergeDocs Airgap Docker** | Self-hosted zero-egress `--network none` VPC extraction API (`POST /v1/extract`) across all 19 formats with table-preserving chunker & PII/HIPAA/1099 redaction | `docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap` · [`docker-compose.airgap.yml`](airgap-engine/docker-compose.airgap.yml) (`$12k–$25k/yr`) | [vergedocs.com/airgap/](https://vergedocs.com/airgap/) · [vergedocs.com/docs/](https://vergedocs.com/docs/) |
| **Zero-Upload Browser Playground** | Client-side pure-JS binary parser for `.xer`, `.vsdx`, `.ods`, `.rtf`, `.eml`, and IRS FIRE 1099 with live RAG chunker & redaction preview | Instant browser execution (`0` bytes leave the tab — verify in DevTools Network panel) | [vergedocs.com/playground/](https://vergedocs.com/playground/) · [vergedocs.com/benchmarks/](https://vergedocs.com/benchmarks/) |

---

## Why VergeDocs?

Modern AI ingestion stacks — **Unstructured**, **Microsoft MarkItDown**, **IBM Docling**, and **LlamaParse** — are built around PDFs, HTML, and modern Office XML. Point them at the binary and fixed-width files that actually run construction, defense, legal, accounting, and manufacturing operations, and they either throw `UnsupportedFormatError`, spawn brittle headless LibreOffice/JVM subprocesses, or flatten structured tables into unreadable text:

- **Primavera P6 (`.xer`) & Microsoft Project (`.mpp`)** — WBS hierarchies, driving critical paths, predecessor graphs, and float hours vanish unless parsed natively.
- **Microsoft Visio (`.vsdx`)** — Architecture and network diagrams lose directed connector topology (`FromSheet → ToSheet`) when rasterized or stripped to flat text.
- **IRS Pub. 1220 FIRE 1099 (`.fire` / `.txt`)** — 750-byte fixed-width `T`/`A`/`B`/`C`/`K`/`F` records require exact integer-cent control tie-outs, per-form FATCA positions, signed negative 1099-B losses, leading-zero ZIP/TIN preservation, and default TIN masking before RAG indexing.
- **Microsoft Publisher (`.pub`), Access (`.mdb`/`.accdb`), WordPerfect (`.wpd`), Outlook (`.pst`/`.msg`), XPS (`.xps`), RTF, and OpenDocument (`.ods`/`.odt`/`.odp`)** — Regulated teams cannot ship these files to third-party cloud APIs and do not want 2 GB OCR/JVM containers in an air-gapped enclave.

**VergeDocs** solves this with **deterministic, pure-stdlib in-memory parsers** (`0` runtime dependencies, `0` outbound network calls, `0` disk retention) outputting structured **RAG-ready Markdown, typed tables, metadata, and section-aware chunks** via Python, Node.js, built-in **MCP**, or a hardened **zero-egress Docker VPC appliance**.

---

## 60-Second Quickstarts

### 1. Python SDK & CLI (`pip install vergedocs`)

Zero external dependencies (`100%` Python 3.10+ stdlib). Supports all **13 built-in offline formats** natively in memory.

```bash
pip install vergedocs

# Extract clean RAG-ready Markdown to stdout
vergedocs extract benchmarks/corpus/construction_schedule.xer --markdown

# Extract full structured JSON (metadata, tables, markdown, chunks)
vergedocs extract benchmarks/corpus/irs_fire_1099.txt --json --out extracted.json

# Inspect all 13 local + 6 enterprise Airgap/Cloud formats
vergedocs formats
```

```python
from vergedocs import extract_file

result = extract_file("benchmarks/corpus/construction_schedule.xer")

print(result["format"])      # "xer"
print(result["elapsed_ms"])  # ~2.56
print(result["metadata"])    # {"project_count": 1, "wbs_count": 8, "task_count": 60, ...}
print(result["tables"][0])   # Typed PROJECT / PROJWBS / TASK / TASKPRED tables
print(result["markdown"])    # Deterministic RAG-ready Markdown
print(result["chunks"])      # Section-aware chunks ready for vector indexing
```

### 2. Node.js CLI & ESM SDK (`npx vergedocs`)

Zero npm dependencies (Node.js 18+). Native JS extraction for `.xer`, `.csv`/`.tsv`, and IRS FIRE 1099 out of the box, with seamless bridging to local Python `vergedocs`, self-hosted **VergeDocs Airgap**, or **VergeDocs Cloud API**.

```bash
# Zero-install CLI extraction
npx vergedocs extract benchmarks/corpus/construction_schedule.xer --markdown

# Extract IRS FIRE 1099 with TINs masked by default
npx vergedocs extract benchmarks/corpus/irs_fire_1099.txt --json

# Point at a self-hosted VergeDocs Airgap container for .mpp / .pub / .mdb / .wpd / .pst
VERGEDOCS_URL=http://127.0.0.1:8080 npx vergedocs extract schedule.mpp --json
```

```js
import { extractFile } from "vergedocs";

const doc = await extractFile("./benchmarks/corpus/construction_schedule.xer");
console.log(doc.metadata, doc.tables.length, doc.chunks.length);
```

### 3. Built-In MCP Server (Claude Desktop & Cursor)

Both the Python and Node packages ship a zero-dependency **stdio JSON-RPC 2.0 MCP server** exposing `extract_document` and `list_formats` (see also [`examples/airgap-mcp-rag-starter/mcp_config.example.json`](examples/airgap-mcp-rag-starter/mcp_config.example.json)).

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "vergedocs": {
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"]
    }
  }
}
```

**Cursor** (`.cursor/mcp.json` — using local Python CLI or self-hosted Airgap):

```json
{
  "mcpServers": {
    "vergedocs": {
      "command": "vergedocs",
      "args": ["mcp"],
      "env": {
        "VERGEDOCS_URL": "http://127.0.0.1:8080"
      }
    }
  }
}
```

#### MCP Directories

- **Official MCP Registry (`io.github.vergedocs/vergedocs`):** [Live Registry Entry](https://registry.modelcontextprotocol.io/v0/servers?search=vergedocs)
- **Glama MCP Directory:** [vergedocs on Glama](https://glama.ai/mcp/servers/@vergedocs/vergedocs)

### 4. Self-Hosted Airgap Docker (`vergedocs/airgap`)

Run a hardened, zero-egress HTTP extraction engine inside your VPC (`GET /v1/health`, `GET /v1/formats`, `POST /v1/extract`).

```bash
# Quick local run (watermarked evaluation mode — no license key required)
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# Extract a file against the local engine
curl -s -X POST http://127.0.0.1:8080/v1/extract \
  -F "file=@benchmarks/corpus/network_architecture.vsdx" \
  -F "chunk_size=1500"
```

For production air-gapped enclaves (`internal: true` bridge network, non-root `UID 10001`, `read_only: true`, `cap_drop: [ALL]`, offline Ed25519 license verification), use [`airgap-engine/docker-compose.airgap.yml`](airgap-engine/docker-compose.airgap.yml).

---

## Measured Benchmarks

All metrics below are **directly measured locally** on the open, deterministic synthetic enterprise corpus ([`benchmarks/BENCHMARK-REPORT.md`](benchmarks/BENCHMARK-REPORT.md)) using **5 warmup runs + 50 timed in-memory iterations** per fixture against [`airgap-engine/extractors.py`](airgap-engine/extractors.py) (Python 3.12.6, AMD64, `0` external binaries, `0` JVM/ODBC):

- **Median p50 Parse Latency:** `3.79 ms` (`3.790 ms`)
- **Worst-Case p95 Parse Latency:** `7.23 ms` (`7.227 ms`)
- **Structural Invariants Preserved:** `22 / 22` (`100.0%`)

| Fixture | Format | Input Size | p50 | p95 | Throughput | Invariants | Preserved Structure |
|---|---|---:|---:|---:|---:|:---:|---|
| [`irs_fire_1099.txt`](benchmarks/corpus/irs_fire_1099.txt) | IRS FIRE Pub 1220 (`.txt`) | 21,808 B | **1.56 ms** | 1.94 ms | 13.1 MB/s | **5 / 5** | 29×750B records, 25 payees, `$201,509.00` tie-out, leading-zero ZIPs |
| [`network_architecture.vsdx`](benchmarks/corpus/network_architecture.vsdx) | Microsoft Visio (`.vsdx`) | 4,028 B | **1.59 ms** | 1.80 ms | 2.4 MB/s | **3 / 3** | 2 pages, 18 labeled nodes (38 shapes), 20 graph connectors |
| [`construction_schedule.xer`](benchmarks/corpus/construction_schedule.xer) | Primavera P6 (`.xer`) | 13,370 B | **2.56 ms** | 2.74 ms | 5.2 MB/s | **5 / 5** | 8 WBS nodes, 60 tasks, 65 predecessors, 10 resources |
| [`financial_ledger.ods`](benchmarks/corpus/financial_ledger.ods) | OpenDocument Calc (`.ods`) | 3,954 B | **5.02 ms** | 5.43 ms | 0.8 MB/s | **3 / 3** | 3 sheets, 75 rows, 488 typed cells |
| [`ediscovery_thread.eml`](benchmarks/corpus/ediscovery_thread.eml) | RFC 5322 eDiscovery (`.eml`) | 5,311 B | **5.23 ms** | 6.30 ms | 0.9 MB/s | **3 / 3** | 7 headers, 3 thread turns, 2 MIME attachments w/ SHA-256 |
| [`legal_brief.rtf`](benchmarks/corpus/legal_brief.rtf) | Rich Text Legal Brief (`.rtf`) | 5,128 B | **5.94 ms** | 7.23 ms | 0.9 MB/s | **3 / 3** | 6 sections, 6-row exhibit table, CP1252 / `§` escapes |

> **Methodology & Transparency Note:** Competitor parse latencies are **intentionally omitted** because general PDF-first parsers do not natively support most legacy enterprise formats in the matrix below. Every benchmark fixture uses 100% synthetic data (`0` PII) and reproduces locally in under 5 seconds:
>
> ```bash
> cd benchmarks && python generate_corpus.py && python run_benchmark.py
> ```

---

## Supported Formats & Coverage Matrix

Factual comparison of documented native parsing support for legacy and proprietary enterprise formats across open and commercial extraction engines:

| Format | Enterprise Domain | VergeDocs | MarkItDown | Docling | Unstructured | LlamaParse |
|---|---|---|---|---|---|---|
| **`.xer`** | Oracle Primavera P6 Schedules | **Native (Open Core)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.vsd / .vsdx`** | Microsoft Visio Diagrams | **Native (Open Core)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`IRS FIRE Pub 1220`** | 750-Byte Fixed-Width 1099 | **Native (Open Core)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.ods / .odt / .odp`** | OpenDocument Suite | **Native (Open Core)** | Unsupported | Unsupported | Via LibreOffice | Cloud Only |
| **`.xps / .oxps`** | Microsoft XPS Print Archives | **Native (Open Core)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.rtf`** | Rich Text Legal Pleadings | **Native (Open Core)** | Unsupported | Unsupported | Via Pandoc | Supported |
| **`.eml / .mbox`** | eDiscovery Email Archives | **Native (Open Core)** | Unsupported | Unsupported | `.eml` only | Unsupported |
| **`.mpp / .mpt`** | Microsoft Project Schedules | **Native (Airgap / Cloud)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.pub`** | Microsoft Publisher Archives | **Native (Airgap / Cloud)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.mdb / .accdb`** | Microsoft Access Databases | **Native (Airgap / Cloud)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.wpd`** | Corel WordPerfect Pleadings | **Native (Airgap / Cloud)** | Unsupported | Unsupported | Unsupported | Unsupported |
| **`.pst / .msg`** | Outlook Archives & Messages | **Native (Airgap / Cloud)** | `.msg` only | Unsupported | `.msg` only | Unsupported |

*Open Core also includes native zero-dependency extractors for `.docx`, `.xlsx`, and `.csv`/`.tsv` (13 built-in offline formats total; 19 formats across VergeDocs Airgap & Cloud API).*

---

## Repository Map

| Path | Description | License |
|---|---|---|
| [`examples/`](examples/) | 3 runnable, pytest-verified companion starters (`irs-fire-2026-test-generator`, `m365-smtp-535-diagnostic`, `airgap-mcp-rag-starter`) | MIT |
| [`packages/python/`](packages/python/) | Zero-dependency Python SDK, `vergedocs` CLI, and built-in stdio MCP server (13 native formats) | MIT |
| [`packages/node/`](packages/node/) | Zero-dependency Node.js/ESM SDK, `npx vergedocs` CLI, and stdio MCP server | MIT |
| [`benchmarks/`](benchmarks/) | Deterministic synthetic enterprise corpus generator, 60-fixture adversarial suite, and [`BENCHMARK-REPORT.md`](benchmarks/BENCHMARK-REPORT.md) | MIT |
| [`airgap-engine/`](airgap-engine/) | Self-hosted, zero-egress VPC Docker engine (`vergedocs/airgap`) with table-preserving chunker, PII redactor & offline Ed25519 licensing | Commercial |
| [`suite/`](suite/) | Local zero-retention commercial document viewer workbench (Rendered Tables, RAG Markdown, Structured JSON, 19-format batch export) | Commercial |
| [`tools/scan-relay/`](tools/scan-relay/) | On-prem LAN SMTP-to-Microsoft-365 Graph OAuth 2.0 copier/scanner relay (zero disk retention) | Commercial |
| [`tools/publisher-rescue/`](tools/publisher-rescue/) | Offline bulk Microsoft Publisher (`.pub`) to PDF/DOCX/PPTX desktop & CLI migration tool | Commercial |
| [`tools/1099-converter/`](tools/1099-converter/) | Offline bidirectional IRS Pub. 1220 FIRE 750-byte ↔ IRS IRIS CSV/XML converter with exact-cent tie-out verification | Commercial |
| [`deploy/scoop/`](deploy/scoop/) | Official Windows Scoop bucket manifests (`vergedocs/scoop-vergedocs`) | MIT |
| [`releases/SHA256SUMS.txt`](releases/SHA256SUMS.txt) | Published SHA-256 verification checksums for standalone Windows `.exe` builds (`v1.0.0`) | Commercial |
| [`CHANGELOG-v0.2.0.md`](CHANGELOG-v0.2.0.md) | Detailed v0.2.0 release notes covering Pass 1–3 IRS Pub. 1220/5717, Airgap redactor, security hardening & companion starters | MIT |

---

## Commercial & Airgap Licensing

VergeDocs follows a clean **open-core** model: the core SDKs, CLIs, MCP servers, `examples/` companion starters, and public benchmark suite are **MIT-licensed** and free for commercial and personal use. Regulated VPC deployments and specialized B2B desktop tools are licensed commercially with **100% offline Ed25519 keys** (no cloud phone-home).

| Product | Scope | License / Pricing | Contact & Details |
|---|---|---|---|
| **VergeDocs Open Core** (`packages/`, `examples/`, `benchmarks/`) | Python & Node SDKs, CLIs, MCP servers, 13 native formats, companion tools, benchmark corpus | **MIT (Free)** | [`LICENSE`](LICENSE) |
| **VergeDocs Airgap** (`airgap-engine/`) | Self-hosted zero-egress VPC Docker (`vergedocs/airgap`), all 19 formats (`.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, `.pst`), offline Ed25519 license, enterprise SLA | **`$12k–$25k/yr`** | [`billing@vergedocs.com`](mailto:billing@vergedocs.com) · [vergedocs.com/airgap](https://vergedocs.com/airgap/) |
| **VergeDocs Suite** (`suite/`) | Local zero-retention commercial viewer workbench for legacy enterprise formats | **`$79/yr`** Solo · **`$199/yr`** 5-Seat Team | [vergedocs.com/pricing](https://vergedocs.com/pricing/) |
| **B2B Desktop Tools** (`tools/`) | `Scan Relay` (`$99–$625`), `Publisher Rescue` (`$49–$299`), `1099 Converter` (`$49–$149`) — one-time perpetual offline keys | **One-time perpetual** | [vergedocs.com/pricing](https://vergedocs.com/pricing/) |

---

## Security & Contributing

- **Security & Zero-Retention Architecture:** See [`SECURITY.md`](SECURITY.md) for responsible disclosure (`support@vergedocs.com`), zero-egress guarantees, and offline Ed25519 verification details.
- **Contributing Parsers & Benchmarks:** See [`CONTRIBUTING.md`](CONTRIBUTING.md) for adding deterministic zero-dependency extractors and synthetic corpus fixtures.

---

<div align="center">
  <sub>© 2026 VergeDocs · <a href="https://vergedocs.com">vergedocs.com</a> · <a href="mailto:dev@vergedocs.com">dev@vergedocs.com</a> · <a href="mailto:billing@vergedocs.com">billing@vergedocs.com</a></sub>
</div>
