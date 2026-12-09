# VergeDocs (`npx vergedocs`)

**Zero-dependency CLI, JavaScript/ESM SDK, and built-in stdio MCP Server for deterministic legacy enterprise document extraction.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Node 18+](https://img.shields.io/badge/node-18%2B-brightgreen.svg)](https://nodejs.org/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](package.json)

`vergedocs` extracts clean, RAG-ready Markdown, typed tables, metadata, and deterministic section-aware chunks from enterprise documents — working **out-of-the-box with zero external npm packages and zero Python required** for Primavera P6 `.xer`, `.csv`/`.tsv`, and IRS Pub. 1220 FIRE 1099 files, and seamlessly bridging to:

1. **VergeDocs Airgap** self-hosted VPC Docker (`VERGEDOCS_URL=http://localhost:8080`)
2. **VergeDocs Cloud API** (`https://api.vergedocs.com` + `VERGEDOCS_API_KEY`)
3. **Local Python `vergedocs` CLI** (`pip install vergedocs`) for all 13 offline native formats (`.vsdx`, `.ods`/`.odt`/`.odp`, `.rtf`, `.eml`/`.mbox`, `.docx`/`.xlsx`/`.xps`, `.xer`, `.csv`, IRS FIRE 1099).

---

## Quickstart

### Zero-Install CLI (`npx`)

```bash
# Extract a Primavera P6 schedule to Markdown (zero Python needed!)
npx vergedocs extract construction_schedule.xer --markdown

# Extract an IRS FIRE 1099 filing to structured JSON with masked TINs
npx vergedocs extract irs_fire_1099.txt --json --out extracted.json

# List available local & enterprise formats
npx vergedocs formats

# Route extraction to your self-hosted VergeDocs Airgap container
VERGEDOCS_URL=http://localhost:8080 npx vergedocs extract project_plan.mpp --json
```

### JavaScript / ESM SDK

```bash
npm install vergedocs
```

```js
import { extractFile, listFormats } from "vergedocs";

const result = await extractFile("./construction_schedule.xer");
console.log(result.format);    // "xer"
console.log(result.metadata);  // { project_count: 1, wbs_count: 8, task_count: 60, ... }
console.log(result.tables);    // Structured PROJECT, PROJWBS, TASK, TASKPRED tables
console.log(result.markdown);  // RAG-ready Markdown
console.log(result.chunks);    // Deterministic section-aware chunks

// Or connect to your self-hosted VergeDocs Airgap container:
const airgapResult = await extractFile("./schedule.mpp", {
  url: "http://localhost:8080",
});

// Or connect to VergeDocs Cloud API:
const cloudResult = await extractFile("./archive.pst", {
  apiKey: process.env.VERGEDOCS_API_KEY,
});

const catalog = await listFormats();
console.log(catalog.formats.length);
```

---

## Built-In Stdio MCP Server (`npx -y vergedocs mcp`)

Connect Claude Desktop, Cursor, Windsurf, or LangChain to VergeDocs in seconds with zero dependencies.

Exposes two MCP tools:

- **`extract_document`** — Extract structured Markdown or JSON from a local file.
- **`list_formats`** — Inspect built-in JS, local Python CLI, and Airgap/Cloud formats.

### Claude Desktop (`claude_desktop_config.json`)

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

### Cursor (`.cursor/mcp.json`) with Self-Hosted VergeDocs Airgap

```json
{
  "mcpServers": {
    "vergedocs": {
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"],
      "env": {
        "VERGEDOCS_URL": "http://localhost:8080"
      }
    }
  }
}
```

---

## VergeDocs Airgap — Self-Hosted Zero-Egress VPC Engine

Need **100% air-gapped extraction** inside a regulated VPC — including legacy binary formats (`.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, `.pst`), offline Ed25519 cryptographic licensing, zero outbound egress, and zero filename logging?

| Tier | Deployment | Formats | Pricing |
| --- | --- | --- | --- |
| **Open Core (`npx vergedocs` / `pip install vergedocs`)** | Local CLI, SDK & MCP Server | Native `.xer`, `.csv`, IRS FIRE 1099 in JS (+ 10 more via `pip install vergedocs`) | **MIT (Free)** |
| **VergeDocs Cloud API** | Managed HTTPS (`api.vergedocs.com`) | All 19 formats including `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, `.pst` | Pay-as-you-go |
| **VergeDocs Airgap** | Self-hosted VPC Docker (`vergedocs/airgap`) | All 19 formats, zero outbound egress, offline Ed25519 license, enterprise SLA | **`$12k–$25k/yr`** |

- **VergeDocs Airgap:** https://vergedocs.com/airgap/
- **Website & Docs:** https://vergedocs.com
- **GitHub:** https://github.com/vergedocs/vergedocs
- **Developer Support:** dev@vergedocs.com
- **Enterprise Licensing:** billing@vergedocs.com

---

*© 2026 VergeDocs · MIT License*
