# Day-1 Developer Launch Playbook — VergeDocs

**Canonical Brand Configuration (Clean-Room):**
- **Brand:** VergeDocs (operated by **Taurus Silver LLC**)
- **Website:** `https://vergedocs.com`
- **Cloud API:** `https://api.vergedocs.com`
- **Air-Gapped Container:** **VergeDocs Airgap** (`docker run vergedocs/airgap`)
- **Python SDK:** `pip install vergedocs`
- **Node / CLI / MCP:** `npm install vergedocs` · `npx vergedocs`
- **GitHub:** `https://github.com/vergedocs`
- **Support:** `support@vergedocs.com`

> **Publishing Rules:** Publish strictly under VergeDocs brand accounts (zero personal names or prior-entity links). Never spam multiple subreddits simultaneously (space posts 24–48h apart). Lead with technical honesty, exact measured latency/format limits, and working code—never hype.

---

## 1. Show HN Post

### Title (80 chars max)
`Show HN: VergeDocs – Parse 58 legacy binary formats (.mpp, .pub, .mdb, .xer)`

*(Alternate title: `Show HN: Parse .mpp, .pub, .mdb, .xer, .wpd into RAG Markdown without JVM/ODBC`)*

### URL
`https://vergedocs.com/api/`

### First Comment (Post immediately after submission)
```markdown
Hi HN — I built VergeDocs after repeatedly watching RAG pipelines, internal tools, and SaaS file uploaders break the moment an enterprise user uploads a real-world legacy file: Microsoft Project (.mpp), Publisher (.pub), Access (.mdb/.accdb), Primavera P6 (.xer), Visio (.vsd/.vsdx), WordPerfect (.wpd), Outlook (.msg/.pst), SAS (.sas7bdat), or Apple iWork (.pages/.numbers/.key).

General parsers like Unstructured, Docling, and MarkItDown are great for PDFs and modern OOXML, but hit UnsupportedFormatException on older binary formats—forcing teams to bundle a 400 MB JVM for MPXJ, compile mdbtools/unixODBC in Docker, or run headless LibreOffice scripts that silently exit 0 on broken OLE2 files.

What VergeDocs does:
- One HTTPS endpoint (`POST https://api.vergedocs.com/v1/extract`) that returns deterministic, RAG-ready GitHub-Flavored Markdown + structured JSON tables/metadata across 58 legacy formats.
- Direct binary conversion (`POST https://api.vergedocs.com/v1/convert`) to PDF, DOCX, XLSX, CSV, SVG, PNG, or IDML (especially useful right now after Microsoft Publisher's Oct 2026 retirement).
- Zero-dependency SDKs & agent integrations:
  - Python: `pip install vergedocs` (includes drop-in LangChain `VergeDocsLoader` & LlamaIndex `VergeDocsReader`)
  - TypeScript/JS: `npm install vergedocs` (includes Vercel AI SDK, OpenAI & Anthropic tool wrappers)
  - MCP Server: `npx -y vergedocs mcp` (for Claude, Cursor, Windsurf — includes `max_table_rows` cap so a 50k-row `.mdb` doesn't blow up your context window)
- Zero file retention: every hosted request is parsed strictly in memory and discarded immediately. For regulated teams that cannot send documents outside their VPC, we ship **VergeDocs Airgap** (`docker run vergedocs/airgap`) — the exact same deterministic engine in a zero-egress container.

OpenAPI 3.1 spec and reproducible parser benchmarks are at `https://vergedocs.com/api/openapi.yaml` and `https://github.com/vergedocs`. Would love feedback on edge-case formats you still struggle to ingest in production!
```

### Anticipated Tough HN Questions & Honest Answers
1. **"Why not just run LibreOffice headless + MPXJ + mdbtools myself?"**
   - *Answer:* You totally can if you only need one format and don't mind maintaining a 500+ MB Docker image with JVM/JPype ARM64 quirks, broken `.accdb` ODBC drivers, and silent `exit code 0` LibreOffice failures. VergeDocs is for teams who'd rather pay `$19–$79/mo` (or drop in `docker run vergedocs/airgap` inside their VPC) than spend engineering sprints babysitting 1990s binary parsers.
2. **"How do I know you actually don't retain or train on my files?"**
   - *Answer:* Hosted workers parse strictly in ephemeral memory and purge on response completion (no database storage of document bodies, zero model training). For regulated legal, healthcare, or defense workloads where "trust us" isn't enough, **VergeDocs Airgap** runs offline inside your own VPC with zero outbound network calls.
3. **"Does `.mpp` / `.xer` preserve critical path and predecessor logic, or just dump flat text?"**
   - *Answer:* `/v1/extract` prioritizes `PROJECT`, `PROJWBS`, `TASK`, `TASKPRED`, and `RSRC` tables with WBS, float, and critical-path flags intact; `/v1/convert?target_format=json` gives you the full relational JSON if you want to load it into SQLite/Postgres for Text-to-SQL instead of naive chunking.
4. **"What happens on corrupt or password-protected files?"**
   - *Answer:* Explicit `HTTP 422` with a machine-readable error code and automatic quota rollback—never a silent empty PDF.

---

## 2. Five Community-Native Posts

### Post A — `r/LocalLLaMA`
- **Title:** `Built a zero-retention parser & MCP server for the 58 legacy binary formats that break Docling/MarkItDown (.mpp, .pub, .mdb, .xer, .vsdx, .wpd)`
- **Body:**
  > If you're building local RAG or agent workflows for real-world businesses, you've probably hit the wall where Docling / MarkItDown / Unstructured handle PDFs fine, then crash on Microsoft Project (`.mpp`), Access (`.mdb`/`.accdb`), Visio (`.vsdx`), Publisher (`.pub`), Primavera P6 (`.xer`), WordPerfect (`.wpd`), or SAS (`.sas7bdat`).
  >
  > I built **VergeDocs** (`https://vergedocs.com/api/`) to handle deterministic extraction of all 58 legacy binary formats into clean Markdown tables + JSON metadata without bundling a JVM (`mpxj`) or compiling `mdbtools`:
  > - Python (`pip install vergedocs`): zero dependencies, includes LangChain & LlamaIndex loaders
  > - MCP (`npx -y vergedocs mcp`): `extract_markdown`, `convert_json`, `convert_file`, with `max_table_rows` cap so huge tables don't nuke your context window
  > - Zero disk retention on the hosted API (`api.vergedocs.com`), plus **VergeDocs Airgap** (`docker run vergedocs/airgap`) for fully offline local/VPC deployments.
  >
  > Curious which nasty legacy formats keep showing up in your local RAG pipelines—happy to add benchmark & parser coverage for anything weird you're seeing.

### Post B — `r/MCP`
- **Title:** `Published VergeDocs MCP server (npx vergedocs) — let Claude/Cursor read & convert 58 legacy enterprise files (.mpp, .pub, .mdb, .xer, .vsdx, .wpd, .msg)`
- **Body:**
  > We just published the **VergeDocs** MCP server (`npx -y vergedocs mcp`, zero-dependency Node 18+ stdio MCP server, also listed in the Official MCP Registry).
  >
  > **5 tools exposed:**
  > 1. `extract_markdown` — parses `.mpp`, `.pub`, `.mdb`/`.accdb`, `.xer`, `.vsdx`, `.wpd`, `.msg`, `.ods`, `.xps`, `.sas7bdat`, `.pages`/`.numbers`/`.key` into clean Markdown (with `table` filter + `max_table_rows` cap to prevent token bloat)
  > 2. `convert_json` — raw structured tables/tasks/schemas
  > 3. `convert_file` — convert legacy files directly to `pdf`, `docx`, `xlsx`, `csv`, `idml`, `svg`, or `png` and save to `output_path`
  > 4. `list_formats` — query all 58 supported formats
  > 5. `check_usage` — inspect remaining monthly quota
  >
  > Quick config for Claude Desktop / Cursor / Windsurf:
  > ```json
  > {
  >   "mcpServers": {
  >     "vergedocs": {
  >       "command": "npx",
  >       "args": ["-y", "vergedocs", "mcp"],
  >       "env": { "VERGEDOCS_API_KEY": "your_key" }
  >     }
  >   }
  > }
  > ```
  > Docs, benchmarks & OpenAPI 3.1: `https://vergedocs.com/api/` · `https://github.com/vergedocs`

### Post C — `r/LangChain`
- **Title:** `Drop-in LangChain Loader for legacy binary formats (.mpp, .pub, .mdb, .accdb, .xer, .vsdx, .wpd) — zero JVM or ODBC`
- **Body:**
  > Sharing a lightweight, zero-dependency LangChain loader we built for teams whose users keep uploading legacy enterprise files that `Unstructured` / `PyPDF` / `MarkItDown` skip:
  >
  > ```python
  > # pip install vergedocs
  > from vergedocs.integrations.langchain import VergeDocsLoader
  >
  > loader = VergeDocsLoader(
  >     ["schedule.mpp", "inventory.mdb", "p6-plan.xer", "lease-1998.wpd"],
  >     api_key="your_key",
  >     max_table_rows=200,
  > )
  > docs = loader.load()
  > ```
  >
  > It returns native `langchain_core.documents.Document` objects with clean GitHub-Flavored Markdown tables + file metadata (`source_extension`, `task_count`/`table_count`, `zero_retention=True`). Works on Lambda/Docker without bundling Java (`mpxj`) or `mdbtools`, or point `base_url` at a local **VergeDocs Airgap** container (`docker run vergedocs/airgap`). Format guides & live JSON/Markdown samples: `https://vergedocs.com/api/`.

### Post D — `r/ClaudeAI`
- **Title:** `Made an MCP tool so Claude can directly read Microsoft Project (.mpp), Access (.mdb), Visio (.vsdx), Publisher (.pub), and Primavera (.xer) files`
- **Body:**
  > Whenever someone sends me a `.mpp` construction schedule, an old `.mdb` Access database, a `.vsdx` network diagram, or a `.pub` file (now that Microsoft retired Publisher), Claude normally can't open the binary format directly.
  >
  > Built a lightweight MCP server (`npx -y vergedocs mcp`) that parses 58 legacy binary formats into clean Markdown tables (with a row cap so large Access/Primavera files don't blow up context) and can also convert them straight to PDF/XLSX/DOCX on disk.
  >
  > Setup takes ~30 seconds in Claude Desktop config: `https://vergedocs.com/api/`. Happy to answer questions on how we handle WBS schedules and multi-table databases!

### Post E — `r/n8n`
- **Title:** `9 ready-to-import n8n workflow JSONs for converting legacy attachments (.mpp, .pub, .mdb, .xer, .wpd, .xps, .ods) without Code Node hacks`
- **Body:**
  > Saw a lot of folks in `r/n8n` wrestling with Code Nodes or headless LibreOffice containers to convert weird client attachments coming in via Gmail/Drive/SharePoint (`.mpp` → Excel, `.mdb` → Excel, `.pub` → PDF after Microsoft's Oct 2026 Publisher retirement, `.xer` → CSV, `.wpd` → Word, `.xps` → PDF).
  >
  > We put together 9 downloadable n8n workflow JSON templates (`Import from File` → drop in your VergeDocs API key) that handle all of these via one zero-retention HTTPS node (`https://api.vergedocs.com/v1/convert`), plus `/v1/extract` if you want clean Markdown straight into an AI Agent node:
  > `https://vergedocs.com/api/n8n-make-automation/`

---

## 3. Awesome-List PR Templates & Official MCP Registry Clean-Room Checklist

### `awesome-mcp-servers` PR Entry
```markdown
- [VergeDocs MCP Server (`vergedocs`)](https://vergedocs.com/api/) — Parse and convert 58 legacy enterprise binary formats (`.mpp`, `.pub`, `.mdb`/`.accdb`, `.xer`, `.vsd`/`.vsdx`, `.wpd`, `.msg`, `.ods`, `.xps`, `.sas7bdat`, `.pages`/`.numbers`/`.key`) into RAG-ready Markdown, JSON, PDF, DOCX, XLSX, or IDML with zero file retention.
```

### `awesome-rag` / `awesome-langchain` PR Entry
```markdown
- [VergeDocs Document API](https://vergedocs.com/api/) — Deterministic, zero-retention parser for 58 legacy binary enterprise formats (`.mpp`, `.pub`, `.mdb`, `.xer`, `.vsdx`, `.wpd`, `.msg`, `.sas7bdat`) with zero-dependency Python (`pip install vergedocs`), TypeScript (`npm install vergedocs`), MCP server, and air-gapped Docker (`vergedocs/airgap`).
```

### Official MCP Registry Clean-Room Checklist (Day 1 under VergeDocs)
- [ ] Publish `vergedocs@1.0.0` on npm under brand-only org `vergedocs` with `"mcpName": "com.vergedocs/mcp-server"` in `package.json`.
- [ ] Generate fresh Ed25519 keypair (never reuse keys from any prior entity) and serve public key at `https://vergedocs.com/.well-known/mcp-registry-auth`.
- [ ] Serve clean `https://vergedocs.com/.well-known/mcp/server-card.json` and `https://vergedocs.com/.well-known/mcp.json` referencing ONLY VergeDocs / `vergedocs.com` / `api.vergedocs.com`.
- [ ] Run `mcp-publisher publish` via DNS/HTTP domain proof (100% personal-account free).
- [ ] Verify `GET https://registry.modelcontextprotocol.io/v0.1/servers?search=com.vergedocs` returns `status=active`, `latest=true`.
- [ ] Verify auto-ingestion into PulseMCP, Smithery, and Glama within 24–72h.
- [ ] Verify support contact `support@vergedocs.com` and legal operator **Taurus Silver LLC** across all package metadata and registry manifests.
