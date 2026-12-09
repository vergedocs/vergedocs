# VergeDocs

**Deterministic, zero-dependency document extraction for legacy enterprise formats — Python SDK, CLI, and built-in MCP Server.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Zero Runtime Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

VergeDocs turns hard-to-parse enterprise documents — Primavera P6 schedules (`.xer`), Visio diagrams (`.vsdx`), OpenDocument suites (`.ods`, `.odt`, `.odp`), Rich Text legal briefs (`.rtf`), IRS Pub. 1220 FIRE 1099 filings, eDiscovery email archives (`.eml`, `.mbox`), XPS fixed-page documents (`.xps`), and Office files (`.docx`, `.xlsx`, `.csv`) — into **structured, RAG-ready Markdown, typed tables, metadata, and deterministic section-aware chunks** completely offline.

---

## Verified Local Benchmarks

Measured locally across the open VergeDocs synthetic enterprise corpus (5 warmup + 50 timed iterations per fixture, zero external binaries, zero JVM/ODBC):

| Metric | Measured Result |
| --- | --- |
| **Median Parse Latency (p50)** | **`3.79 ms`** |
| **Worst-Case Parse Latency (p95)** | **`7.23 ms`** |
| **Structural Invariants Preserved** | **`22 / 22` (`100.0%`)** |
| **External Runtime Dependencies** | **`0` (100% Python stdlib)** |
| **Network Calls / Telemetry** | **`0` (100% offline in-memory)** |

| Fixture | Format | p50 Latency | Preserved Structure |
| --- | --- | ---: | --- |
| `construction_schedule.xer` | Primavera P6 (`.xer`) | `2.56 ms` | 8 WBS nodes, 60 tasks, 65 predecessors, 10 resources |
| `network_architecture.vsdx` | Microsoft Visio (`.vsdx`) | `1.59 ms` | 2 pages, 38 shapes, 20 graph connectors |
| `financial_ledger.ods` | OpenDocument Calc (`.ods`) | `5.02 ms` | 3 sheets, 75 rows, 488 typed cells |
| `legal_brief.rtf` | Rich Text (`.rtf`) | `5.94 ms` | 6 sections, exhibit table, CP1252 / `§` escapes |
| `irs_fire_1099.txt` | IRS FIRE Pub. 1220 | `1.56 ms` | 29×750B records, 25 payees, masked TINs, control tie-out |
| `ediscovery_thread.eml` | RFC 5322 Email (`.eml`) | `5.23 ms` | Full headers, multi-turn thread, SHA-256 attachment manifest |

---

## 1-Line Install

```bash
pip install vergedocs
```

---

## Quickstart

### Python SDK (100% Offline)

```python
from vergedocs import extract_file

result = extract_file("construction_schedule.xer")

print(result["format"])      # "xer"
print(result["elapsed_ms"])  # ~2.5
print(result["metadata"])    # {"project_count": 1, "wbs_count": 8, "task_count": 60, ...}
print(result["tables"][0])   # Structured columns + rows
print(result["markdown"])    # Clean RAG-ready Markdown
print(result["chunks"])      # Deterministic section-aware chunks
```

### CLI

```bash
# Extract clean RAG-ready Markdown to stdout
vergedocs extract construction_schedule.xer --markdown

# Extract full structured JSON (metadata, tables, markdown, chunks) to a file
vergedocs extract irs_fire_1099.txt --json --out extracted.json

# List all 13 built-in offline formats + Cloud/Airgap enterprise formats
vergedocs formats

# Start the built-in stdio MCP server
vergedocs mcp
```

---

## Built-In MCP Server (Claude Desktop, Cursor, Windsurf, LangChain)

VergeDocs ships with a zero-dependency, standards-compliant **stdio JSON-RPC 2.0 MCP server** exposing two tools:

- **`extract_document`** — Extract structured Markdown or JSON from any supported local document offline.
- **`list_formats`** — Inspect built-in local formats and enterprise Cloud/Airgap format coverage.

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "vergedocs": {
      "command": "vergedocs",
      "args": ["mcp"]
    }
  }
}
```

### Cursor (`.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "vergedocs": {
      "command": "vergedocs-mcp"
    }
  }
}
```

*(Prefer Node.js? Run `npx -y vergedocs mcp` with zero Python installation required.)*

---

## Supported Formats & Enterprise Upgrade Path

| Capability | Open Core (`pip install vergedocs`) | VergeDocs Cloud API | VergeDocs Airgap (VPC Docker) |
| --- | --- | --- | --- |
| **License / Pricing** | **MIT (Free)** | Pay-as-you-go API | **`$12k–$25k/yr`** (Offline Ed25519) |
| **13 Built-In Local Formats**<br>`.xer`, `.vsdx`, `.ods`, `.odt`, `.odp`, `.rtf`, IRS FIRE 1099, `.eml`, `.mbox`, `.docx`, `.xlsx`, `.csv`, `.xps` | Built-in (100% offline) | Included | Included |
| **Legacy Binary Formats**<br>`.mpp` (MS Project), `.pub` (Publisher), `.mdb`/`.accdb` (Access), `.wpd` (WordPerfect), `.pst` (Outlook) | — | Included | Included |
| **Zero-Egress Air-Gapped VPC Container**<br>(`vergedocs/airgap`, `internal: true`, non-root read-only FS) | — | — | Included |
| **Offline Cryptographic Licensing & Enterprise SLA** | — | — | Included |

Need `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, or `.pst` inside a regulated or air-gapped VPC?

- **VergeDocs Airgap:** https://vergedocs.com/airgap/ (`vergedocs/airgap`)
- **Cloud API & Docs:** https://vergedocs.com
- **GitHub:** https://github.com/vergedocs/vergedocs
- **Developer Questions:** dev@vergedocs.com
- **Enterprise Licensing:** billing@vergedocs.com

---

*© 2026 VergeDocs · MIT License*

<!-- mcp-name: io.github.vergedocs/vergedocs -->
