# VergeDocs — Awesome Lists & Developer Directory Submission Kit

Copy-paste-ready, concise, zero-hype entries for MCP registries, curated GitHub awesome lists, and developer directories.

- **Website:** `https://vergedocs.com`
- **Repository:** `https://github.com/vergedocs/vergedocs`
- **npm:** `vergedocs` (`npx -y vergedocs mcp`)
- **PyPI:** `vergedocs` (`pip install vergedocs && vergedocs mcp`)
- **Contact:** `dev@vergedocs.com` / `support@vergedocs.com`
- **License:** MIT (`© 2026 VergeDocs`)

---

## 1. `punkpeye/awesome-mcp-servers`

- **Target file:** `README.md`
- **Recommended section:** `File Systems` or `Knowledge & Memory` (alphabetical order under `V`)
- **PR title:** `Add VergeDocs MCP server (offline legacy document extraction)`

### Markdown Snippet

```markdown
- [vergedocs/vergedocs](https://github.com/vergedocs/vergedocs) 🐍 📇 🏠 - Zero-dependency stdio MCP server for deterministic offline extraction of legacy enterprise formats (`.xer`, `.vsdx`, `.ods`/`.odt`/`.odp`, `.rtf`, IRS FIRE 1099, `.eml`/`.mbox`, `.xps`, `.docx`/`.xlsx`/`.csv`) into RAG-ready Markdown, typed tables, and chunks.
```

### PR Body

```markdown
Adds [VergeDocs](https://github.com/vergedocs/vergedocs) (`io.github.vergedocs/vergedocs`), a zero-dependency MIT-licensed stdio MCP server available on PyPI (`pip install vergedocs`) and npm (`npx -y vergedocs mcp`).

- **Tools exposed:** `extract_document`, `list_formats`
- **Offline native formats:** `.xer` (Primavera P6), `.vsdx` (Visio), `.ods`/`.odt`/`.odp`, `.rtf`, IRS Pub. 1220 FIRE 1099 (with default TIN masking), `.eml`/`.mbox`, `.docx`/`.xlsx`/`.csv`, `.xps`
- **Transport:** `stdio` (JSON-RPC 2.0, zero external runtime dependencies)
- **Registry manifest:** `server.json` (`io.github.vergedocs/vergedocs`)
```

---

## 2. `modelcontextprotocol/servers` (Community Servers Note)

> **Important note:** The upstream `modelcontextprotocol/servers` README now restricts itself to reference servers and redirects community server discovery to the **Official MCP Registry** (`https://registry.modelcontextprotocol.io`). Publish `server.json` via `mcp-publisher publish` (see `PUBLISH-CHECKLIST.md`) to appear in the official directory automatically.

If submitting to a downstream community mirror or fork that still maintains a `Community Servers` Markdown list:

```markdown
- **[VergeDocs](https://github.com/vergedocs/vergedocs)** - Zero-dependency stdio MCP server (Python & Node.js) for deterministic offline extraction of legacy enterprise files (`.xer`, `.vsdx`, `.ods`/`.odt`/`.odp`, `.rtf`, IRS FIRE 1099, `.eml`/`.mbox`, `.xps`, `.docx`/`.xlsx`/`.csv`) to RAG-ready Markdown and structured JSON.
```

---

## 3. `awesome-rag` & `awesome-llm`

### `awesome-rag` (e.g., `Danielskry/Awesome-RAG`, `awesome-rag` lists)

- **Recommended section:** `Document Parsing / Data Ingestion` or `Tools & Libraries`
- **PR title:** `Add VergeDocs (deterministic zero-dependency parser for legacy enterprise formats)`

```markdown
- [VergeDocs](https://github.com/vergedocs/vergedocs) - Zero-dependency Python/Node.js parser and MCP server that deterministically extracts legacy enterprise formats (Primavera P6 `.xer`, Visio `.vsdx`, OpenDocument `.ods`/`.odt`/`.odp`, `.rtf`, IRS FIRE 1099, `.eml`/`.mbox`, `.xps`) into RAG-ready Markdown, typed tables, and section-aware chunks (~3.8 ms p50 locally, MIT).
```

### `awesome-llm` (e.g., `Hannibal046/Awesome-LLM`, `awesome-llm-apps`)

- **Recommended section:** `Frameworks & Tools` / `RAG & Document Processing`
- **PR title:** `Add VergeDocs (offline document extraction SDK & MCP server)`

```markdown
- [VergeDocs](https://github.com/vergedocs/vergedocs) - Deterministic, zero-dependency document extraction CLI, SDK (`pip install vergedocs` / `npx vergedocs`), and stdio MCP server turning legacy enterprise files (`.xer`, `.vsdx`, IRS FIRE 1099, `.rtf`, `.ods`/`.odt`/`.odp`, `.eml`/`.mbox`, `.xps`) into structured Markdown and chunks for LLM pipelines.
```

---

## 4. PulseMCP Submission Form (`https://www.pulsemcp.com/servers`)

Use these exact field values when submitting at `https://www.pulsemcp.com/submit` (or linking via the Official MCP Registry sync):

| Field | Exact Value |
| --- | --- |
| **Server Name** | `VergeDocs` |
| **Registry ID** | `io.github.vergedocs/vergedocs` |
| **Source Code / GitHub URL** | `https://github.com/vergedocs/vergedocs` |
| **Website / Documentation URL** | `https://vergedocs.com` |
| **Package (npm)** | `vergedocs` |
| **Package (PyPI)** | `vergedocs` |
| **Short Description (<= 100 chars)** | `Deterministic offline document extraction for legacy enterprise files (.xer, .vsdx, 1099, .rtf).` |
| **Detailed Description** | `Zero-dependency MIT-licensed stdio MCP server for deterministic offline extraction of legacy enterprise documents into RAG-ready Markdown, typed tables, metadata, and section-aware chunks. Natively parses 13 local formats (.xer, .vsdx, .ods, .odt, .odp, .rtf, IRS FIRE 1099 with default TIN masking, .eml, .mbox, .docx, .xlsx, .csv, .xps) with zero network calls and optional routing to VergeDocs Airgap (self-hosted VPC Docker) or VergeDocs Cloud API for legacy binaries (.mpp, .pub, .mdb, .accdb, .wpd, .pst).` |
| **Transport** | `stdio` |
| **Install Command (Node.js)** | `npx -y vergedocs mcp` |
| **Install Command (Python)** | `uvx vergedocs mcp` (or `pip install vergedocs && vergedocs mcp`) |
| **Tools** | `extract_document`, `list_formats` |
| **Category** | `Document Processing` / `Developer Tools` |
| **Tags** | `document-extraction`, `rag`, `markdown`, `primavera`, `xer`, `visio`, `vsdx`, `irs-fire`, `1099`, `opendocument`, `rtf`, `offline` |
| **License** | `MIT` |
| **Maintainer Email** | `dev@vergedocs.com` |

---

## 5. MCP.so Submission Form (`https://mcp.so/submit`)

Use these exact field values when submitting at `https://mcp.so/submit`:

| Field | Exact Value |
| --- | --- |
| **Title / Name** | `VergeDocs` |
| **Server Identifier** | `io.github.vergedocs/vergedocs` |
| **GitHub Repository URL** | `https://github.com/vergedocs/vergedocs` |
| **Homepage URL** | `https://vergedocs.com` |
| **Category** | `File Systems` / `Document Processing` |
| **Tagline** | `Zero-dependency offline extraction of legacy enterprise documents (.xer, .vsdx, 1099, .rtf) to RAG-ready Markdown.` |
| **Description** | `VergeDocs is an open-core (MIT), zero-dependency stdio MCP server available via npm (npx -y vergedocs mcp) and PyPI (pip install vergedocs). It exposes extract_document and list_formats to deterministically convert Primavera P6 (.xer), Visio (.vsdx), OpenDocument (.ods/.odt/.odp), RTF, IRS Pub. 1220 FIRE 1099, email (.eml/.mbox), XPS, and Office files into clean Markdown, typed tables, and RAG chunks completely offline. Optional VERGEDOCS_URL or VERGEDOCS_API_KEY configuration bridges to VergeDocs Airgap or VergeDocs Cloud API for legacy binary formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst).` |
| **Client Config JSON** | See snippet below |
| **Tags** | `document-extraction`, `rag`, `xer`, `vsdx`, `1099`, `rtf`, `markdown`, `offline`, `stdio` |
| **Contact Email** | `dev@vergedocs.com` |

### Client Config JSON (for MCP.so, PulseMCP, Smithery, Glama)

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

### Python (`uvx`) Alternative Config JSON

```json
{
  "mcpServers": {
    "vergedocs": {
      "command": "uvx",
      "args": ["vergedocs", "mcp"]
    }
  }
}
```

---

*© 2026 VergeDocs · `support@vergedocs.com`*
