# VergeDocs Airgap — Zero-Egress Local RAG & MCP Starter

A runnable, **zero-dependency, zero-egress** Python starter showing how to parse legacy engineering and enterprise files — **Primavera P6 (`.xer`)**, **Microsoft Visio (`.vsdx`)**, **Microsoft Project (`.mpp`)**, **eDiscovery email (`.eml`)**, and **IRS Pub. 1220 FIRE 1099** — into **redacted, table-preserving, provenance-tagged RAG chunks** ready for local LLMs, vector databases, or Claude Desktop / Cursor via MCP.

## Pipeline Architecture

Every step executes **100% in memory** (`0` outbound HTTP requests, `0` temporary files on disk):

1. **Extract (`airgap-engine/extractors.py`)** — Deterministic pure-Python parsers extract WBS/task schedules (`.xer`/`.mpp`), Visio shape/connector graphs (`.vsdx`), MIME threads (`.eml`), and fixed-width tax batches (`.fire`/`.txt`).
2. **Redact (`airgap-engine/redactor.py`)** — Replaces SSNs, EINs, TINs, emails, phone numbers, credit cards, and HIPAA identifiers with deterministic indexed placeholders (`[SSN_1]`, `[EMAIL_1]`) and emits a zero-PII redaction audit summary (`strict`, `hipaa`, `tax_1099`, or `off`).
3. **Chunk (`airgap-engine/chunker.py`)** — Splits Markdown into token-aware chunks while **never splitting Markdown tables mid-row** and automatically repeating table headers on continuation chunks, attaching `section_path`, `page`, `row_start`/`row_end`, and SHA-256 document provenance.

## Quick Start

```bash
# Run against the built-in synthetic enterprise fixtures (.xer, .vsdx, .mpp, .eml, 1099 FIRE)
python rag_pipeline.py --redact strict --max-tokens 384 --out chunks.jsonl

# Run against your own local files with HIPAA or 1099 tax redaction
python rag_pipeline.py path/to/schedule.xer path/to/diagram.vsdx --redact tax_1099 --out chunks.jsonl
```

### Example JSONL Chunk Output

```json
{
  "doc_id": "construction_schedule_a1b2c3d4e5f6",
  "chunk_id": "construction_schedule:chunk_0001",
  "index": 0,
  "section": "Tasks",
  "section_path": ["Primavera P6 Schedule", "Tasks"],
  "token_count": 312,
  "metadata": {
    "source_file": "construction_schedule.xer",
    "source_sha256": "...",
    "format": "xer",
    "engine": "vergedocs-native-xer",
    "redaction_profile": "strict",
    "has_table": true,
    "row_start": 1,
    "row_end": 18,
    "table_rows": 18
  }
}
```

## Connect Claude Desktop or Cursor via MCP

Copy [`mcp_config.example.json`](mcp_config.example.json) into your Claude Desktop (`claude_desktop_config.json`) or Cursor (`.cursor/mcp.json`) config to expose `extract_document` and `list_formats` directly over local stdio JSON-RPC 2.0 (optionally backed by a `--network none` `vergedocs/airgap` container on `127.0.0.1:8080` for `.mpp`, `.pub`, `.mdb`, `.wpd`, and `.pst`):

```json
{
  "mcpServers": {
    "vergedocs-node-stdio": {
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"],
      "env": {
        "VERGEDOCS_URL": "http://127.0.0.1:8080"
      }
    }
  }
}
```

## Run End-to-End Offline Verification Tests

Hard-blocks all Python socket creation to prove `0` network egress while testing `.xer`, `.vsdx`, `.mpp`, `.eml`, and `1099 FIRE` extraction, table-preserving chunking, and PII redaction:

```bash
python -m pytest -v test_starter.py
```

## Links & Documentation

- **Zero-Upload Browser Playground (verify 0 bytes uploaded in DevTools):** [vergedocs.com/playground/](https://vergedocs.com/playground/)
- **Developer Docs & API Reference:** [vergedocs.com/docs/](https://vergedocs.com/docs/)
- **Official MCP Registry (`io.github.vergedocs/vergedocs`):** [registry.modelcontextprotocol.io/v0/servers?search=vergedocs](https://registry.modelcontextprotocol.io/v0/servers?search=vergedocs)

---

MIT License · © 2026 VergeDocs
