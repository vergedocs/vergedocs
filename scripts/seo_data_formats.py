"""Structured content definitions for the 12 VergeDocs Format Pages."""

from __future__ import annotations

FORMATS: list[dict] = [
    {
        "slug": "ms-project-mpp",
        "ext": ".mpp / .mpt",
        "short_name": "Microsoft Project (.mpp)",
        "category": "Project Schedules",
        "tier_badge": "Airgap VPC · Cloud API · Studio",
        "title": "Parse Microsoft Project (.mpp) Files to JSON & Markdown — VergeDocs",
        "description": "Extract WBS hierarchy, task durations, total float, critical path, and predecessor graphs from binary Microsoft Project (.mpp) files without Windows COM or JVM bloat.",
        "h1": "Parse Microsoft Project (.mpp) schedules into structured JSON & Markdown.",
        "lead": "Binary Microsoft Project (.mpp) files lock critical-path schedules, WBS trees, and resource allocations inside proprietary OLE2 Compound File streams. VergeDocs extracts typed task tables and RAG-ready Markdown via zero-egress Airgap Docker or ephemeral Cloud API — with zero Windows COM automation.",
        "specs": {
            "Container": "OLE2 Compound File Binary Format (CFBF)",
            "Magic Header": "D0 CF 11 E0 A1 B1 1A E1",
            "Internal Streams": "Props9 / Props12 / Props14, TBkndTask, TBkndRsrc, TBkndCons",
            "Versions": "Project 98 (MPP8) through Project 2024 (MPP14)",
            "Runtime": "VergeDocs Airgap Docker & Cloud API (0 Windows COM)",
            "Outputs": "Structured JSON, Typed WBS Tables, RAG Markdown, Chunks",
        },
        "why_rag_fails": [
            (
                "Proprietary OLE2 Fixed-Record Streams",
                "Standard PDF and Office XML parsers (Unstructured, MarkItDown, Docling, LlamaParse) cannot decode Microsoft Project's internal binary tables (`TBkndTask`, `TBkndCons`) and throw unsupported format errors.",
            ),
            (
                "Lost Critical Path & Predecessor Topology",
                "Exporting `.mpp` schedules to flat PDF Gantt charts visually destroys Finish-to-Start lag relationships, total float calculations, and WBS parent-child indentation needed for downstream schedule Q&A.",
            ),
            (
                "Windows COM & JVM Operational Friction",
                "Automating `WINPROJ.EXE` via COM fails in headless Linux containers, while Java-based libraries require shipping a 300+ MB JVM alongside Python RAG workers.",
            ),
        ],
        "code_tabs_note": "Point the zero-dependency Python CLI at a local VergeDocs Airgap container (`VERGEDOCS_URL`) or invoke `/v1/extract` directly over HTTP.",
        "code_snippet": """# 1. Start VergeDocs Airgap locally (eval mode or offline Ed25519 key)
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Extract structured JSON & Markdown via HTTP
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@substation_upgrade.mpp" \\
  -F "chunk_size=1500"

# 3. Or invoke from Python CLI / SDK (zero external dependencies)
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract substation_upgrade.mpp --markdown""",
        "json_example": """{
  "format": "mpp",
  "engine": "vergedocs-airgap",
  "metadata": {
    "project_title": "Substation Upgrade Phase II",
    "mpp_version": "MPP14",
    "tasks_count": 142,
    "critical_tasks_count": 29,
    "calendar": "Standard 5-Day"
  },
  "tables": [
    {
      "name": "tasks",
      "columns": ["id", "wbs", "name", "duration_days", "total_float_days", "critical", "predecessors"],
      "rows": [
        [14, "2.1.4", "Switchgear Factory Acceptance Test", 5.0, 0.0, true, "12FS, 13FS"],
        [15, "2.1.5", "Rigging & Pad Placement", 3.0, 0.0, true, "14FS+2d"]
      ]
    }
  ],
  "chunks": [
    {
      "index": 0,
      "section": "WBS 2.1 — High Voltage Equipment",
      "text": "## WBS 2.1 High Voltage Equipment\\n- [CRITICAL] 2.1.4 Switchgear Factory Acceptance Test (5d, 0d float, pred: 12FS, 13FS)..."
    }
  ]
}""",
        "faqs": [
            (
                "Can VergeDocs parse .mpp files on Linux Docker without Microsoft Project installed?",
                "Yes. VergeDocs Airgap parses `.mpp` binary structures directly inside a Linux container without Windows COM, Wine, or a desktop Microsoft Project license.",
            ),
            (
                "Does extraction preserve predecessor relationships and critical-path flags?",
                "Yes. Task IDs, WBS hierarchy codes, durations, total float, critical flags, and predecessor links (FS/SS/FF/SF with lag) are emitted in structured tables and section-aware Markdown.",
            ),
            (
                "Can defense or infrastructure teams parse .mpp schedules with zero internet egress?",
                "Yes. Deploy `vergedocs/airgap` on an internal Docker or Kubernetes network with outbound egress blocked (`--network=none` or deny-all egress). Licenses verify locally via embedded Ed25519 keys.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Parse .mpp Without Windows COM", "/guides/parse-ms-project-mpp-without-windows-com/"),
            ("VergeDocs vs MPXJ", "/compare/vergedocs-vs-mpxj/"),
            ("Primavera P6 (.xer) Format", "/formats/primavera-p6-xer/"),
        ],
    },
    {
        "slug": "ms-publisher-pub",
        "ext": ".pub",
        "short_name": "Microsoft Publisher (.pub)",
        "category": "Desktop Publishing Archives",
        "tier_badge": "Publisher Rescue · Airgap · Cloud API",
        "title": "Parse & Convert Microsoft Publisher (.pub) Files — VergeDocs",
        "description": "Extract story text, layout frames, and embedded assets from Microsoft Publisher (.pub) OLE2 binaries or bulk-migrate archives to PDF, DOCX, and PPTX after Publisher’s October 2026 retirement.",
        "h1": "Parse & migrate Microsoft Publisher (.pub) archives after Publisher’s October 2026 retirement.",
        "lead": "Microsoft Publisher retired in October 2026, leaving decades of municipal, school, marketing, and legal `.pub` files unreadable in Microsoft 365. VergeDocs extracts clean story text and metadata for RAG pipelines, and Publisher Rescue bulk-converts local folders offline to PDF, DOCX, and PPTX.",
        "specs": {
            "Container": "OLE2 Compound File Binary Format (CFBF)",
            "Magic Header": "D0 CF 11 E0 A1 B1 1A E1",
            "CLSID / Streams": "{00021201-0000-0000-C000-000000000046}, Quill\\QuillSub\\CONTENTS",
            "Legacy Scope": "Publisher 98 through Publisher 2021 / M365",
            "Runtime": "Publisher Rescue Desktop · Airgap Docker · Cloud API",
            "Outputs": "PDF, DOCX, PPTX (Rescue) · JSON & Markdown (Airgap/API)",
        },
        "why_rag_fails": [
            (
                "Binary Quill Text Streams",
                "Publisher does not use OOXML like `.docx`. Story text is stored in UTF-16LE `QuillSub` binary chunks paired with Escher drawing records that XML-only parsers cannot read.",
            ),
            (
                "Multi-Column & Linked Frame Ordering",
                "Naive string scrapers pull text frames out of reading order, interleaving sidebars, footers, and pull-quotes into garbled paragraphs that degrade LLM retrieval quality.",
            ),
            (
                "October 2026 End-of-Life Lockout",
                "Microsoft 365 no longer includes Publisher. Teams that relied on Save As PDF can inventory their `.pub` files and convert archives locally.",
            ),
        ],
        "code_tabs_note": "Use VergeDocs Airgap for automated RAG extraction, or VergeDocs Publisher Rescue for offline recursive folder migration to PDF, DOCX, and PPTX.",
        "code_snippet": """# 1. Extract structured story text & metadata via Airgap Docker
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@annual_catalog_2026.pub"

# 2. Or call from Python CLI pointed at local Airgap
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract annual_catalog_2026.pub --json""",
        "json_example": """{
  "format": "pub",
  "engine": "vergedocs-airgap",
  "metadata": {
    "page_count": 12,
    "text_frames": 38,
    "embedded_images": 14,
    "container": "OLE2/Quill"
  },
  "markdown": "# 2026 Municipal Facilities Maintenance Guide\\n\\n## Page 1\\nUpdated quarterly HVAC, roofing, and safety inspection checklists for district buildings...",
  "chunks": [
    {
      "index": 0,
      "section": "Page 1 — Maintenance Schedule Overview",
      "text": "Updated quarterly HVAC, roofing, and safety inspection checklists for district buildings..."
    }
  ]
}""",
        "faqs": [
            (
                "Should I use Publisher Rescue or VergeDocs Airgap for .pub files?",
                "Choose VergeDocs Publisher Rescue ($49–$299 one-time desktop tool) if you want to bulk-convert folders of `.pub` files into archival PDF, editable DOCX, and PPTX offline. Choose VergeDocs Airgap if you are feeding `.pub` archives into an enterprise RAG or search pipeline.",
            ),
            (
                "Does conversion require uploading sensitive newsletters or HR forms to the cloud?",
                "No. Both Publisher Rescue (local Windows desktop/CLI) and VergeDocs Airgap (self-hosted VPC Docker) process `.pub` files strictly on your own hardware with zero cloud uploads.",
            ),
            (
                "How accurately do complex multi-column Publisher layouts convert to DOCX?",
                "PDF preserves fixed print page geometry best for permanent archives. DOCX extracts clean editable story text, headings, tables, and embedded images into reflowable Word paragraphs, while PPTX maps pages to editable visual slides.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("View Publisher Rescue ($49–$299)", "/tools/publisher-rescue/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-PublisherRescue-1.0.0-win64.exe"),
        "related_links": [
            ("Publisher Oct 2026 EOL Migration Guide", "/guides/microsoft-publisher-october-2026-eol-migration/"),
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("XPS / OXPS Print Archives", "/formats/xps-oxps/"),
        ],
    },
    {
        "slug": "primavera-p6-xer",
        "ext": ".xer",
        "short_name": "Primavera P6 (.xer)",
        "category": "Capital Project Schedules",
        "tier_badge": "Open Core (MIT) · Airgap · Playground",
        "title": "Parse Oracle Primavera P6 (.xer) Files to JSON & Markdown — VergeDocs",
        "description": "Zero-dependency native parser for Oracle Primavera P6 (.xer) schedules. Extract PROJECT, PROJWBS, TASK, TASKPRED, and RSRC tables in 2.56 ms median p50.",
        "h1": "Parse Primavera P6 (.xer) schedules into typed tables and critical-path Markdown.",
        "lead": "Oracle Primavera P6 `.xer` exports drive multi-billion-dollar construction, energy, and defense capital programs. VergeDocs ships a zero-dependency MIT open-core parser that decodes `ERMHDR`, `%T`, `%F`, and `%R` relational blocks in 2.56 ms median p50 — locally in Python, Node.js, your browser, or Airgap Docker.",
        "specs": {
            "Container": "Relational Tab-Delimited ASCII / CP1252 / UTF-8 Text",
            "Magic Header": "ERMHDR\\t<version> (e.g. ERMHDR\\t19.12)",
            "Record Markers": "%T (Table), %F (Columns), %R (Row), %E (EOF)",
            "Measured Benchmark": "2.56 ms p50 · 2.74 ms p95 · 5/5 invariants preserved",
            "Runtime": "Open Core Python/Node (MIT) · Airgap · Browser Playground",
            "Outputs": "PROJECT, PROJWBS, TASK, TASKPRED, RSRC JSON & Markdown",
        },
        "why_rag_fails": [
            (
                "Flat Text Splitting Breaks Relational Joins",
                "Chunking raw `.xer` text by token count separates `%F` column headers from `%R` rows and strips foreign keys linking `TASK.wbs_id` to `PROJWBS` and `TASKPRED` predecessor logic.",
            ),
            (
                "Unsupported by General PDF Parsers",
                "MarkItDown, Docling, Unstructured, and LlamaParse do not implement Primavera `%T/%F/%R` table reconstruction, returning raw tab soup or rejecting the `.xer` extension entirely.",
            ),
            (
                "Encoding & Float Precision Traps",
                "Legacy P6 exports frequently mix Windows-1252 characters with empty tab columns and hour-denominated float values (`total_float_hr_cnt`) that must be decoded cleanly to identify zero-float critical activities.",
            ),
        ],
        "code_tabs_note": "Primavera P6 `.xer` is included natively in MIT-licensed VergeDocs Open Core (zero dependencies) as well as Airgap Docker and Cloud API.",
        "code_snippet": """# 1. Native zero-dependency Python CLI (100% offline, MIT open core)
pip install vergedocs
vergedocs extract construction_schedule.xer --markdown
vergedocs extract construction_schedule.xer --json --out schedule.json

# 2. Or via self-hosted VergeDocs Airgap HTTP API
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@construction_schedule.xer" -F "chunk_size=1500" """,
        "json_example": """{
  "format": "xer",
  "elapsed_ms": 2.56,
  "metadata": {
    "ermhdr_version": "19.12",
    "project_count": 1,
    "wbs_count": 8,
    "task_count": 60,
    "predecessor_count": 65,
    "resource_count": 10,
    "critical_task_count": 33
  },
  "tables": [
    {
      "name": "TASK",
      "columns": ["task_code", "task_name", "wbs_name", "status_code", "target_drtn_hr_cnt", "total_float_hr_cnt"],
      "rows": [
        ["A1040", "Structural Steel Erection", "Superstructure", "TK_Active", 80.0, 0.0],
        ["A1050", "Metal Decking & Pour Stops", "Superstructure", "TK_NotStart", 40.0, 0.0]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "Is Primavera P6 .xer parsing free in the Python and Node SDKs?",
                "Yes. Native `.xer` parsing is built into MIT-licensed `vergedocs` for both Python (`pip install vergedocs`) and Node.js (`npx vergedocs`) with zero external dependencies.",
            ),
            (
                "Can I test a .xer file without installing anything or uploading it to a server?",
                "Yes. The VergeDocs Live Playground at `/playground/` parses `.xer` files 100% locally inside your browser tab using client-side JavaScript — zero bytes leave your machine.",
            ),
            (
                "Which Primavera P6 tables does VergeDocs reconstruct?",
                "VergeDocs parses all `%T` tables present in the file and surfaces structured summaries and typed tables for `PROJECT`, `PROJWBS`, `TASK`, `TASKPRED`, `RSRC`, and `TASKRSRC`, including zero-float critical path identification.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Extract P6 XER Critical Path in Python", "/guides/extract-primavera-p6-xer-critical-path-python/"),
            ("VergeDocs vs MPXJ", "/compare/vergedocs-vs-mpxj/"),
            ("Microsoft Project (.mpp) Format", "/formats/ms-project-mpp/"),
        ],
    },
    {
        "slug": "ms-visio-vsdx",
        "ext": ".vsdx / .vsd",
        "short_name": "Microsoft Visio (.vsdx)",
        "category": "Architecture & Process Diagrams",
        "tier_badge": "Open Core (MIT) · Airgap · Cloud API",
        "title": "Parse Microsoft Visio (.vsdx) Diagrams to Graph JSON & Markdown — VergeDocs",
        "description": "Extract multi-page shape inventories, labeled nodes, and directed connector topology (FromSheet to ToSheet) from Visio (.vsdx) diagrams in 1.59 ms median p50.",
        "h1": "Extract directed graph topology from Microsoft Visio (.vsdx) diagrams.",
        "lead": "Network topologies, cloud security boundaries, and P&ID process flows live in Microsoft Visio `.vsdx` files. VergeDocs parses Open Packaging Conventions XML natively in 1.59 ms median p50 to reconstruct every page's labeled nodes and directed `FromSheet -> ToSheet` edges for AI reasoning.",
        "specs": {
            "Container": "Open Packaging Conventions (OPC) ZIP Archive",
            "Magic Header": "50 4B 03 04 (PK ZIP) · visio/document.xml",
            "Graph XML": "visio/pages/page*.xml (<Shape>, <Connect FromSheet/ToSheet>)",
            "Measured Benchmark": "1.59 ms p50 · 1.80 ms p95 · 3/3 invariants preserved",
            "Runtime": "Open Core Python (MIT) · Airgap Docker · Cloud API",
            "Outputs": "Pages, Labeled Nodes, Directed Edges JSON & Markdown",
        },
        "why_rag_fails": [
            (
                "Flat Text Extraction Loses Connectivity",
                "Stripping XML text tags dumps shape labels like 'Firewall', 'DMZ', and 'Database' into an unordered bag of words — an LLM cannot tell which component connects to which or in what direction.",
            ),
            (
                "OCR Rasterization Hallucinates Labels & Arrows",
                "Converting Visio diagrams to PNG and running vision-OCR struggles with overlapping orthogonal connectors, small port numbers, and multi-page cross-references.",
            ),
            (
                "Missing Native Support in RAG Frameworks",
                "Standard document loaders skip `.vsdx` entirely or treat it as an opaque binary blob, leaving critical enterprise architecture documentation invisible to engineering copilots.",
            ),
        ],
        "code_tabs_note": "Visio `.vsdx` graph extraction is built directly into MIT-licensed `vergedocs` (Python stdlib `zipfile` + `xml.etree.ElementTree`, zero dependencies) and VergeDocs Airgap.",
        "code_snippet": """# 1. Native zero-dependency Python CLI (100% offline, MIT open core)
pip install vergedocs
vergedocs extract network_architecture.vsdx --markdown

# 2. Extract directed topology via Airgap Docker HTTP endpoint
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@network_architecture.vsdx" -F "chunk_size=1500" """,
        "json_example": """{
  "format": "vsdx",
  "elapsed_ms": 1.59,
  "metadata": {
    "page_count": 2,
    "labeled_nodes": 18,
    "shape_count": 38,
    "connector_edges": 20
  },
  "tables": [
    {
      "name": "connections",
      "columns": ["page", "from_node", "to_node", "connector_label"],
      "rows": [
        ["Page-1", "VPC Ingress ALB", "VergeDocs Airgap Container", "TLS 1.3 :8080"],
        ["Page-1", "VergeDocs Airgap Container", "Internal RAG Index", "JSON / Markdown"]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "How does VergeDocs know which shapes are connected in a .vsdx file?",
                "VergeDocs parses each page's `<Connects>` XML table, resolving `FromSheet` (connector ID) and `ToSheet` (endpoint shape ID) along with `FromCell` (`BeginX`/`EndX`) to reconstruct accurate directed edges.",
            ),
            (
                "Does Visio extraction handle multi-page workbooks and grouped shapes?",
                "Yes. VergeDocs iterates over all pages referenced in `visio/pages/pages.xml`, traverses nested `<Shapes>` hierarchies for grouped labels, and preserves page-scoped metadata.",
            ),
            (
                "What about legacy binary .vsd (Visio 2003–2010) diagrams?",
                "VergeDocs Airgap and Cloud API support legacy binary OLE2 `.vsd` files alongside modern `.vsdx` OPC archives.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("VergeDocs vs LlamaParse", "/compare/vergedocs-vs-llamaparse/"),
            ("VergeDocs vs Docling", "/compare/vergedocs-vs-docling/"),
            ("MCP Server for Legacy Docs", "/guides/mcp-server-legacy-enterprise-documents/"),
        ],
    },
    {
        "slug": "ms-access-mdb",
        "ext": ".mdb",
        "short_name": "Microsoft Access (.mdb)",
        "category": "Legacy Relational Databases",
        "tier_badge": "Airgap VPC · Cloud API · Studio",
        "title": "Parse Microsoft Access (.mdb) Databases on Linux & Docker — VergeDocs",
        "description": "Extract schemas, typed tables, and rows from legacy Jet 3.x / 4.0 Microsoft Access (.mdb) databases inside Linux containers with zero Windows ODBC drivers or JVM.",
        "h1": "Extract schemas and rows from Microsoft Access (.mdb) files without ODBC.",
        "lead": "Decades of departmental inventory logs, manufacturing specs, and compliance registers sit inside Jet 3.x and Jet 4.0 `.mdb` files. VergeDocs reads binary Jet data pages directly inside Linux Docker or Cloud API — eliminating Windows ODBC drivers, Access Runtime installs, and JVM wrappers.",
        "specs": {
            "Container": "Microsoft Jet Database Engine (Jet 3.x / Jet 4.0)",
            "Magic Header": "00 01 00 00 53 74 61 6E 64 61 72 64 20 4A 65 74 20 44 42",
            "ASCII Signature": "Standard Jet DB (offset 0x04)",
            "Page Structure": "2 KB (Jet 3) / 4 KB (Jet 4) pages · MSysObjects catalog",
            "Runtime": "VergeDocs Airgap Docker & Cloud API (0 Windows ODBC)",
            "Outputs": "Per-Table JSON Schemas, Typed Rows, RAG Markdown",
        },
        "why_rag_fails": [
            (
                "Windows-Only ODBC / ACE Driver Lock-In",
                "Microsoft's official Access ODBC drivers only run on Windows, breaking Linux Kubernetes ETL workers and CI/CD pipelines that need to index archived `.mdb` databases.",
            ),
            (
                "Binary Page Fragmentation & Memo Overflow",
                "Jet databases store table definitions, fixed/variable column offsets, bitmaps, and long `MEMO` (LVAL) pages across non-contiguous binary blocks that generic text extractors cannot interpret.",
            ),
            (
                "Unstructured Text Dumps Lose Relational Schema",
                "Running `strings` on an `.mdb` file destroys column names, row boundaries, numeric types, and NULL bitmaps, producing unusable noise for vector search.",
            ),
        ],
        "code_tabs_note": "Deploy `vergedocs/airgap` in any Linux VPC to turn `.mdb` archives into clean JSON tables and Markdown chunks over HTTP.",
        "code_snippet": """# 1. Launch VergeDocs Airgap on Linux Docker (no Wine, no ODBC, no JVM)
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Extract all user tables & schemas from a legacy .mdb database
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@plant_asset_registry.mdb" \\
  -F "chunk_size=2000"

# 3. Query from Python via VergeDocs CLI
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract plant_asset_registry.mdb --json""",
        "json_example": """{
  "format": "mdb",
  "engine": "vergedocs-airgap",
  "metadata": {
    "jet_version": "Jet 4.0",
    "user_tables": ["EquipmentAssets", "CalibrationLogs", "Vendors"],
    "total_rows": 4280
  },
  "tables": [
    {
      "name": "EquipmentAssets",
      "columns": ["AssetID", "TagNumber", "Location", "LastInspected", "Status"],
      "rows": [
        [101, "VALVE-4B", "Turbine Hall North", "2026-03-14", "Active"],
        [102, "PUMP-12A", "Cooling Loop East", "2026-04-02", "Maintenance"]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "Does VergeDocs require installing Microsoft Access Database Engine or unixODBC?",
                "No. VergeDocs Airgap bundles native Linux-compatible binary page extraction inside the container image with zero Windows ODBC dependencies.",
            ),
            (
                "Are Jet 3.x (Access 97) and Jet 4.0 (Access 2000–2003) both supported?",
                "Yes. Both 2 KB-page Jet 3.x and 4 KB-page Jet 4.0 `.mdb` files are detected via header version bytes and parsed into typed tables.",
            ),
            (
                "Are system tables like MSysObjects excluded from RAG Markdown chunks?",
                "Yes. Internal `MSys*` catalog tables are used to discover user table schemas and metadata, while RAG chunks focus cleanly on user tables.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Query Access MDB/ACCDB on Linux Docker", "/guides/query-legacy-access-mdb-accdb-linux-docker/"),
            ("Microsoft Access (.accdb) Format", "/formats/ms-access-accdb/"),
            ("VergeDocs vs Apache Tika", "/compare/vergedocs-vs-apache-tika/"),
        ],
    },
    {
        "slug": "ms-access-accdb",
        "ext": ".accdb",
        "short_name": "Microsoft Access (.accdb)",
        "category": "Modern Access Databases",
        "tier_badge": "Airgap VPC · Cloud API · Studio",
        "title": "Parse Microsoft Access (.accdb) Files on Linux Without ODBC — VergeDocs",
        "description": "Extract tables, typed columns, and RAG-ready Markdown from Microsoft Access ACE (.accdb) databases on Linux and Docker without Windows drivers or JVM.",
        "h1": "Parse Microsoft Access (.accdb) databases in Linux pipelines with zero ODBC.",
        "lead": "Introduced in Access 2007 and still ubiquitous across finance, healthcare, and municipal teams, `.accdb` files use Microsoft's ACE binary page format. VergeDocs extracts complete table schemas, compressed Unicode text, and structured rows in memory on Linux.",
        "specs": {
            "Container": "Microsoft Access Database Engine (ACE 12 / 14 / 15 / 16)",
            "Magic Header": "00 01 00 00 53 74 61 6E 64 61 72 64 20 41 43 45 20 44 42",
            "ASCII Signature": "Standard ACE DB (offset 0x04)",
            "Page Structure": "4 KB binary pages · UTF-16LE / compressed Unicode strings",
            "Runtime": "VergeDocs Airgap Docker & Cloud API (Linux native)",
            "Outputs": "Typed Table JSON, CSV-Compatible Rows, RAG Markdown",
        },
        "why_rag_fails": [
            (
                "Proprietary ACE Binary Format",
                "Unlike `.docx` or `.xlsx`, `.accdb` is NOT a ZIP/XML container. It is a binary page-level storage format that fails in OpenXML and PDF-focused ingestion libraries.",
            ),
            (
                "32-Bit vs 64-Bit Driver Conflicts",
                "Even on Windows hosts, mixing 32-bit Office installs with 64-bit Python processes causes notorious `IM002 Data source name not found` ODBC failures.",
            ),
            (
                "Complex Data Types & Compressed Unicode",
                "ACE files encode compressed UTF-16LE (`0xFF 0xFE` prefix), fixed-point decimals, OLE/attachment metadata, and multi-page memo fields that require dedicated binary decoding.",
            ),
        ],
        "code_tabs_note": "Run `vergedocs/airgap` in Docker or Kubernetes to parse `.accdb` files directly into structured JSON tables and section-aware Markdown.",
        "code_snippet": """# 1. Start VergeDocs Airgap in your VPC or local Docker host
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Extract schemas and rows from an .accdb database
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@clinical_trial_sites.accdb" \\
  -F "chunk_size=1800"

# 3. Call from Python CLI
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract clinical_trial_sites.accdb --markdown""",
        "json_example": """{
  "format": "accdb",
  "engine": "vergedocs-airgap",
  "metadata": {
    "ace_version": "ACE14",
    "table_count": 4,
    "total_rows": 1850
  },
  "tables": [
    {
      "name": "SiteEnrollments",
      "columns": ["SiteCode", "Region", "ActivePatients", "IRBStatus"],
      "rows": [
        ["SW-04", "Southwest", 64, "Approved"],
        ["NE-11", "Northeast", 49, "Renewal Pending"]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "How does .accdb differ from .mdb?",
                "Both share a page-based database ancestry, but `.accdb` uses the newer `Standard ACE DB` header (ACE 12–16), 4 KB pages, modern AES encryption options, and extended column types.",
            ),
            (
                "Can VergeDocs parse encrypted or password-protected .accdb files?",
                "Unencrypted `.accdb` databases parse automatically. Password-protected databases require unlocking prior to ingestion because VergeDocs never attempts credential cracking.",
            ),
            (
                "Can I run .accdb extraction completely offline for HIPAA or regulated healthcare datasets?",
                "Yes. VergeDocs Airgap runs inside your private VPC with zero outbound internet calls and zero disk persistence, keeping PHI strictly within your own compliance boundary.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Query Access MDB/ACCDB on Linux Docker", "/guides/query-legacy-access-mdb-accdb-linux-docker/"),
            ("Microsoft Access (.mdb) Format", "/formats/ms-access-mdb/"),
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
        ],
    },
    {
        "slug": "outlook-pst",
        "ext": ".pst / .ost",
        "short_name": "Outlook Archive (.pst)",
        "category": "eDiscovery & Legal Mail",
        "tier_badge": "Airgap VPC · Cloud API · Studio",
        "title": "Parse Outlook (.pst) Mail Archives to eDiscovery JSON & Markdown — VergeDocs",
        "description": "Extract folder hierarchies, RFC 5322 headers, multi-turn email threads, and MIME attachment inventories from binary Outlook (.pst) archives offline in Docker.",
        "h1": "Parse Outlook (.pst) archives into clean eDiscovery Markdown and JSON.",
        "lead": "Litigation holds, M&A data rooms, and departing-employee archives routinely arrive as multi-gigabyte binary Outlook `.pst` stores. VergeDocs walks the MS-PST B-tree node database directly inside zero-egress Airgap Docker — emitting thread-ordered Markdown, sender/recipient headers, and SHA-256 attachment inventories.",
        "specs": {
            "Container": "MS-PST Personal Storage Table (NDB + LTP B-Trees)",
            "Magic Header": "21 42 44 4E (!BDN)",
            "Versions": "ANSI 32-bit (0x0E/0x0F) & Unicode 64-bit (0x17/0x24)",
            "Data Model": "Node/Block B-Trees (NBT/BBT), MAPI Property Contexts",
            "Runtime": "VergeDocs Airgap Docker & Cloud API (0 Outlook COM)",
            "Outputs": "Folder Tree, Threaded Markdown, Headers, Attachment Hashes",
        },
        "why_rag_fails": [
            (
                "Proprietary NDB B-Tree & Permutative Encoding",
                "PST files store messages inside internal Node and Block B-trees with optional `Permutable` byte obfuscation and LZFu RTF compression (`PidTagRtfCompressed`) that standard MIME parsers cannot open.",
            ),
            (
                "Strict Privilege & Data-Residency Constraints",
                "Law firms and corporate counsel cannot upload attorney-client privileged `.pst` files to public SaaS document APIs. Processing must happen locally inside a controlled VPC.",
            ),
            (
                "Broken Thread Context & Missing Attachments",
                "Dumping raw text without preserving folder paths, `Message-ID` / `In-Reply-To` headers, and attachment filenames destroys evidentiary chain-of-custody for legal search.",
            ),
        ],
        "code_tabs_note": "Process privileged `.pst` archives strictly inside your private enclave using `vergedocs/airgap` with zero outbound egress.",
        "code_snippet": """# 1. Start zero-egress VergeDocs Airgap container
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Extract folders, messages, and attachment metadata from a .pst archive
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@custodian_inbox_2025.pst" \\
  -F "chunk_size=1500"

# 3. CLI wrapper pointing at local Airgap
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract custodian_inbox_2025.pst --markdown""",
        "json_example": """{
  "format": "pst",
  "engine": "vergedocs-airgap",
  "metadata": {
    "pst_format": "Unicode 64-bit",
    "folders_count": 14,
    "messages_count": 612,
    "attachments_count": 94
  },
  "tables": [
    {
      "name": "messages",
      "columns": ["folder", "date_utc", "from", "to", "subject", "attachments"],
      "rows": [
        ["/Inbox/Contracts", "2025-11-04T16:22:10Z", "counsel@acme.example", "ops@acme.example", "RE: Addendum 3 Redlines", "addendum_3.docx"]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "Does VergeDocs support both older ANSI and modern Unicode .pst files?",
                "Yes. VergeDocs inspects the MS-PST `wVer` header (`0x0E`/`0x0F` ANSI vs `0x17`/`0x24` Unicode) to decode both 32-bit legacy and 64-bit modern Outlook stores.",
            ),
            (
                "Are email attachments listed with cryptographic hashes for eDiscovery audits?",
                "Yes. Extracted message metadata records attachment filenames, MIME types, byte lengths, and SHA-256 digests so legal teams can verify provenance.",
            ),
            (
                "Does VergeDocs Airgap log email subjects or filenames to stdout?",
                "No. By design, VergeDocs Airgap enforces zero filename logging and zero payload retention — documents are parsed in RAM and discarded immediately after response.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Extract Outlook PST for eDiscovery", "/guides/extract-outlook-pst-ediscovery-markdown/"),
            ("Outlook Message (.msg) Format", "/formats/outlook-msg/"),
            ("Air-Gapped RAG VPC Guide", "/guides/air-gapped-rag-document-ingestion-vpc/"),
        ],
    },
    {
        "slug": "outlook-msg",
        "ext": ".msg",
        "short_name": "Outlook Message (.msg)",
        "category": "Individual Email Exhibits",
        "tier_badge": "Airgap VPC · Cloud API · Studio",
        "title": "Parse Outlook (.msg) Email Files to JSON & Markdown — VergeDocs",
        "description": "Decode binary MS-OXMSG OLE2 Outlook (.msg) emails, MAPI properties, RTF/HTML bodies, and nested attachments into clean JSON and RAG Markdown.",
        "h1": "Decode Outlook (.msg) OLE2 email exhibits into clean Markdown & JSON.",
        "lead": "Individual Outlook emails dragged out of desktop Outlook are saved as binary OLE2 `.msg` containers implementing MS-OXMSG — not standard RFC 5322 `.eml` text. VergeDocs decodes MAPI property streams, recipient tables, and embedded attachments deterministically.",
        "specs": {
            "Container": "OLE2 Compound File Binary Format (MS-OXMSG)",
            "Magic Header": "D0 CF 11 E0 A1 B1 1A E1",
            "Property Streams": "__substg1.0_0037001F (Subject), 1000001F (Body), 10130102 (HTML)",
            "Attachments": "__attach_version1.0_#XXXXXXXX sub-storages + nested .msg",
            "Runtime": "VergeDocs Airgap Docker & Cloud API",
            "Outputs": "Headers, Clean Body Markdown, Attachment Manifest, Chunks",
        },
        "why_rag_fails": [
            (
                "Not RFC 5322 Plain Text",
                "Python's stdlib `email` module fails on `.msg` because MAPI properties are split across dozens of hex-named OLE2 streams (`__substg1.0_XXXXYYYY`) in UTF-16LE or CP1252.",
            ),
            (
                "Compressed RTF & Nested Forwarded Messages",
                "Many enterprise `.msg` files store their primary body inside LZFu-compressed RTF (`PidTagRtfCompressed`) or embed another `.msg` inside an attachment sub-storage.",
            ),
            (
                "Incomplete Header Reconstruction",
                "Basic parsers often miss Exchange X.500 Distinguished Names (`EX`) vs SMTP addresses (`PidTagSmtpAddress`), losing accurate sender attribution in RAG citations.",
            ),
        ],
        "code_tabs_note": "Extract single `.msg` exhibits or batch-process legal folders using VergeDocs Airgap Docker (`POST /v1/extract`).",
        "code_snippet": """# 1. Start VergeDocs Airgap container locally
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Extract MAPI headers, body Markdown, and attachment metadata
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@change_order_approval.msg"

# 3. Call from Python CLI
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract change_order_approval.msg --markdown""",
        "json_example": """{
  "format": "msg",
  "engine": "vergedocs-airgap",
  "metadata": {
    "subject": "RE: Change Order #19 Approval",
    "from": "director@contractor.example",
    "to": ["pm@owner.example"],
    "sent_utc": "2026-02-18T14:05:33Z",
    "attachments": [
      {"filename": "CO-19_signed.pdf", "bytes": 184320, "sha256": "9f86d081..."}
    ]
  },
  "markdown": "# RE: Change Order #19 Approval\\n\\n**From:** director@contractor.example\\n**Date:** 2026-02-18T14:05:33Z\\n\\nApproved for structural steel overtime up to $42,500..."
}""",
        "faqs": [
            (
                "What is the difference between .eml and .msg?",
                "`.eml` is an open plain-text RFC 5322 MIME format (supported natively in VergeDocs Open Core and `/playground/`). `.msg` is Microsoft's binary OLE2 MAPI container (supported in VergeDocs Airgap, Cloud API, and Suite).",
            ),
            (
                "Does VergeDocs handle UTF-16LE Unicode and legacy CP1252 .msg streams?",
                "Yes. Property type suffixes (`001F` UTF-16LE Unicode vs `001E` ANSI string) are decoded strictly according to MS-OXMSG type identifiers.",
            ),
            (
                "Can I also inspect .eml files right now in the browser?",
                "Yes. Drop any `.eml` thread into `/playground/` to test VergeDocs header, thread-turn, and attachment extraction 100% locally in your browser.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Outlook Archive (.pst) Format", "/formats/outlook-pst/"),
            ("VergeDocs vs Unstructured", "/compare/vergedocs-vs-unstructured/"),
            ("VergeDocs vs MarkItDown", "/compare/vergedocs-vs-markitdown/"),
        ],
    },
    {
        "slug": "wordperfect-wpd",
        "ext": ".wpd / .wp",
        "short_name": "WordPerfect (.wpd)",
        "category": "Legal & Government Pleadings",
        "tier_badge": "Airgap VPC · Cloud API · Studio",
        "title": "Parse Corel WordPerfect (.wpd) Legal Documents to JSON & Markdown — VergeDocs",
        "description": "Decode binary Corel WordPerfect (.wpd) 5.x through X9 pleadings, contracts, and government archives into clean UTF-8 Markdown and structured JSON offline.",
        "h1": "Convert legacy WordPerfect (.wpd) legal archives into clean Markdown & JSON.",
        "lead": "Courts, federal agencies, and law firms maintain millions of historical briefs, title deeds, and motions in Corel WordPerfect `.wpd` format. VergeDocs decodes binary `\\xFFWPC` headers, WP character sets, tables, and footnotes cleanly on Linux — with zero Corel desktop licenses.",
        "specs": {
            "Container": "WordPerfect Binary Document Prefix + Function Stream",
            "Magic Header": "FF 57 50 43 (\\xFFWPC)",
            "Header Layout": "16-byte prefix (Doc Area Pointer, Product 0x01, Type 0x0A)",
            "Versions": "WordPerfect 5.0 / 5.1 through WP 6.x–X9 / 2021",
            "Runtime": "VergeDocs Airgap Docker & Cloud API",
            "Outputs": "UTF-8 Legal Markdown, Preserved §/¶ Symbols, Tables, Chunks",
        },
        "why_rag_fails": [
            (
                "Inline Binary Function Codes & Multi-Byte Character Sets",
                "WordPerfect embeds variable-length binary formatting opcodes (`0xC0–0xFF`) and custom 15-plane character tables (for `§`, `¶`, smart quotes, and diacritics) directly inside the text stream.",
            ),
            (
                "Zero Support in Modern AI Parsers",
                "LlamaParse, Docling, and MarkItDown do not parse `.wpd` binaries, leaving decades of precedent briefs and statutory archives locked out of legal RAG systems.",
            ),
            (
                "Corrupted Legal Citations via Raw Scraping",
                "Naive ASCII stripping deletes section symbols (`§`), footnote references, and table cell delimiters, breaking statutory citation lookup (e.g., `42 U.S.C. § 1983`).",
            ),
        ],
        "code_tabs_note": "Deploy `vergedocs/airgap` inside your firm's private VPC to index WordPerfect archives without sending client pleadings to external servers.",
        "code_snippet": """# 1. Start zero-egress VergeDocs Airgap container
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Extract clean UTF-8 Markdown with preserved § / ¶ legal symbols
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@motion_summary_judgment_1999.wpd" \\
  -F "chunk_size=1500"

# 3. Call from Python CLI
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract motion_summary_judgment_1999.wpd --markdown""",
        "json_example": """{
  "format": "wpd",
  "engine": "vergedocs-airgap",
  "metadata": {
    "wpd_version": "WordPerfect 6.x+",
    "sections_count": 7,
    "tables_count": 2,
    "footnotes_count": 11
  },
  "markdown": "# MOTION FOR SUMMARY JUDGMENT\\n\\nPursuant to Fed. R. Civ. P. 56 and 28 U.S.C. § 1332, Defendant respectfully moves this Court for summary judgment on Counts I and II...",
  "chunks": [
    {
      "index": 0,
      "section": "I. Preliminary Statement",
      "text": "Pursuant to Fed. R. Civ. P. 56 and 28 U.S.C. § 1332, Defendant respectfully moves this Court..."
    }
  ]
}""",
        "faqs": [
            (
                "Does VergeDocs preserve legal symbols like § (section) and ¶ (paragraph) from WordPerfect files?",
                "Yes. WordPerfect's extended multi-byte character set codes (Set 4 Typographic Symbols) are mapped deterministically to standard UTF-8 code points.",
            ),
            (
                "Does VergeDocs handle both WP 5.1 DOS archives and newer WP 6+ / X9 documents?",
                "Yes. The 16-byte `\\xFFWPC` file header identifies major/minor format versions so both legacy 5.x and 6.x+ packet streams are decoded accurately.",
            ),
            (
                "Can our law firm process confidential .wpd archives with zero external API traffic?",
                "Yes. VergeDocs Airgap runs strictly inside your private VPC or on-prem Docker host with offline Ed25519 license verification and zero egress.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("Convert WordPerfect Legal Archives", "/guides/convert-wordperfect-wpd-legal-archives/"),
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("Outlook Archive (.pst) Format", "/formats/outlook-pst/"),
        ],
    },
    {
        "slug": "opendocument-ods",
        "ext": ".ods / .odt / .odp",
        "short_name": "OpenDocument Calc (.ods)",
        "category": "OpenDocument Spreadsheets",
        "tier_badge": "Open Core (MIT) · Airgap · Cloud API",
        "title": "Parse OpenDocument Spreadsheet (.ods) Files in Python & Docker — VergeDocs",
        "description": "Zero-dependency native parser for ISO/IEC 26300 OpenDocument (.ods) spreadsheets. Handles repeated empty cells and typed values in 5.02 ms median p50.",
        "h1": "Parse OpenDocument (.ods) spreadsheets deterministically with zero LibreOffice.",
        "lead": "European public-sector agencies, universities, and open-source finance teams exchange multi-sheet ledgers in ISO/IEC 26300 `.ods` format. VergeDocs parses `content.xml` natively in 5.02 ms median p50 — accurately expanding `table:number-columns-repeated` runs and typed numeric values without spawning LibreOffice.",
        "specs": {
            "Container": "ISO/IEC 26300 OpenDocument ZIP Package",
            "Magic Header": "50 4B 03 04 (PK ZIP) · uncompressed mimetype entry",
            "MIME Type": "application/vnd.oasis.opendocument.spreadsheet",
            "Measured Benchmark": "5.02 ms p50 · 5.43 ms p95 · 3/3 invariants preserved",
            "Runtime": "Open Core Python (MIT) · Airgap Docker · Cloud API",
            "Outputs": "Multi-Sheet Typed Tables, Markdown Grids, Chunks",
        },
        "why_rag_fails": [
            (
                "Run-Length Column Repetition Traps",
                "OpenDocument compresses sparse rows via `table:number-columns-repeated=\"1024\"`. Naive XML parsers either shift every subsequent column left (corrupting financial alignment) or allocate gigabytes expanding trailing empty cells.",
            ),
            (
                "Heavy LibreOffice Subprocess Overhead",
                "Many ingestion pipelines shell out to `soffice --headless --convert-to xlsx` just to read an `.ods` ledger, adding 1+ GB of container dependencies and single-threaded lock contention.",
            ),
            (
                "Typed Value vs Display String Drift",
                "ODS separates `office:value` / `office:currency` attributes from `<text:p>` display labels; preserving both avoids truncating high-precision decimals or currency codes.",
            ),
        ],
        "code_tabs_note": "OpenDocument `.ods` (plus `.odt` and `.odp`) is parsed natively with zero dependencies in MIT-licensed `vergedocs`.",
        "code_snippet": """# 1. Native zero-dependency Python CLI (100% offline, MIT open core)
pip install vergedocs
vergedocs extract financial_ledger.ods --markdown
vergedocs extract financial_ledger.ods --json --out ledger.json

# 2. Or via self-hosted VergeDocs Airgap HTTP API
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@financial_ledger.ods" """,
        "json_example": """{
  "format": "ods",
  "elapsed_ms": 5.02,
  "metadata": {
    "sheet_count": 3,
    "total_rows": 75,
    "typed_cells": 488
  },
  "tables": [
    {
      "name": "Q4_Operating_Ledger",
      "columns": ["Account", "Department", "Budget_USD", "Actual_USD", "Variance"],
      "rows": [
        ["5100", "Infrastructure", 145000.0, 141250.0, -3750.0],
        ["5210", "Security Audit", 62000.0, 62000.0, 0.0]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "Does VergeDocs require LibreOffice or Java to parse .ods files?",
                "No. VergeDocs parses OpenDocument ZIP/XML packages natively using Python's standard library in ~5 ms median latency with zero external binaries.",
            ),
            (
                "How does VergeDocs handle table:number-columns-repeated safely?",
                "Interior repeated cells are expanded to preserve exact column alignment, while unbounded trailing empty cell runs are cleanly trimmed to prevent memory blowups.",
            ),
            (
                "Are .odt (Writer) and .odp (Impress) also supported?",
                "Yes. All three core OpenDocument formats (`.ods`, `.odt`, `.odp`) are built natively into VergeDocs Open Core and Airgap.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("VergeDocs vs Unstructured", "/compare/vergedocs-vs-unstructured/"),
            ("XPS / OXPS Print Archives", "/formats/xps-oxps/"),
        ],
    },
    {
        "slug": "xps-oxps",
        "ext": ".xps / .oxps",
        "short_name": "Microsoft XPS (.xps / .oxps)",
        "category": "Fixed-Layout Print Archives",
        "tier_badge": "Open Core (MIT) · Airgap · Cloud API",
        "title": "Parse Microsoft XPS & OpenXPS (.xps / .oxps) Files to Markdown — VergeDocs",
        "description": "Extract clean reading-order text and structured pages from Microsoft XPS and ECMA-388 OpenXPS (.xps / .oxps) print archives with zero dependencies.",
        "h1": "Extract reading-order text from Microsoft XPS & OpenXPS (.xps / .oxps) archives.",
        "lead": "Healthcare EHR print spools, insurance claim packets, and Windows ERP report generators routinely archive fixed-layout documents as `.xps` or `.oxps`. VergeDocs reconstructs exact line reading order from FixedPage XAML `<Glyphs>` coordinates — zero OCR and zero Windows Print Spooler required.",
        "specs": {
            "Container": "Open Packaging Conventions (OPC) ZIP (ECMA-388 OpenXPS)",
            "Magic Header": "50 4B 03 04 (PK ZIP) · FixedDocumentSequence.fdseq",
            "Page Markup": "Documents/*/Pages/*.fpage (<Glyphs UnicodeString OriginX/Y>)",
            "Runtime": "Open Core Python (MIT) · Airgap Docker · Cloud API",
            "Dependencies": "Zero external binaries, zero OCR, zero Poppler/MuPDF",
            "Outputs": "Per-Page Reading-Order Markdown, Metadata, RAG Chunks",
        },
        "why_rag_fails": [
            (
                "Skipped by Almost Every PDF-First Parser",
                "Despite serving the exact same archival role as PDF on Windows fleets, `.xps` and `.oxps` are unsupported by LlamaParse, Docling, MarkItDown, and standard Unstructured setups.",
            ),
            (
                "Out-of-Order XAML Glyph Positioning",
                "XPS `<Glyphs>` nodes can appear out of visual top-to-bottom order in `.fpage` XML. Simply concatenating `UnicodeString` attributes scrambles multi-column invoices and lab reports.",
            ),
            (
                "Unnecessary Rasterization + OCR Cost",
                "Converting `.xps` to images and running OCR wastes GPU cycles and introduces character errors even though the exact Unicode text already exists inside `UnicodeString`.",
            ),
        ],
        "code_tabs_note": "XPS and OpenXPS extraction is built natively into MIT-licensed `vergedocs` (zero external dependencies) and VergeDocs Airgap.",
        "code_snippet": """# 1. Native zero-dependency Python CLI (100% offline, MIT open core)
pip install vergedocs
vergedocs extract claims_packet_2026.oxps --markdown
vergedocs extract claims_packet_2026.oxps --json --out claims.json

# 2. Extract via VergeDocs Airgap Docker container
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@claims_packet_2026.oxps" """,
        "json_example": """{
  "format": "oxps",
  "metadata": {
    "specification": "ECMA-388 OpenXPS",
    "page_count": 6,
    "glyph_runs": 412
  },
  "markdown": "# Page 1\\n\\nEXPLANATION OF BENEFITS — CLAIM #884120\\nService Date: 2026-01-19 | Provider: Desert Valley Diagnostics\\n\\n| Procedure | Billed | Allowed | Plan Paid |\\n|---|---:|---:|---:|...",
  "chunks": [
    {
      "index": 0,
      "section": "Page 1",
      "text": "EXPLANATION OF BENEFITS — CLAIM #884120..."
    }
  ]
}""",
        "faqs": [
            (
                "What is the difference between .xps and .oxps?",
                "`.xps` is Microsoft's original 2006 XML Paper Specification; `.oxps` is the standardized ECMA-388 OpenXPS format (default in Windows 8/10/11). VergeDocs handles both XML namespaces automatically.",
            ),
            (
                "How does VergeDocs preserve visual reading order from XAML Glyphs?",
                "VergeDocs reads `OriginY` and `OriginX` coordinates on every `<Glyphs>` element, groups runs onto logical visual lines, and strips XPS escape prefixes like `{}` before emitting Markdown.",
            ),
            (
                "Is XPS parsing completely offline?",
                "Yes. Both MIT Open Core (`pip install vergedocs`) and VergeDocs Airgap parse `.xps`/`.oxps` strictly in local RAM with zero outbound network calls.",
            ),
        ],
        "primary_cta": ("VergeDocs Studio Offline ($29–$79)", "/pricing/#suite"),
        "secondary_cta": ("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
        "related_links": [
            ("VergeDocs vs Docling", "/compare/vergedocs-vs-docling/"),
            ("VergeDocs vs Apache Tika", "/compare/vergedocs-vs-apache-tika/"),
            ("Microsoft Publisher (.pub) Format", "/formats/ms-publisher-pub/"),
        ],
    },
    {
        "slug": "irs-fire-1099",
        "ext": "FIRE Pub. 1220 (.txt)",
        "short_name": "IRS FIRE 1099 (Pub. 1220)",
        "category": "Fixed-Width Tax & Payroll",
        "tier_badge": "Open Core (MIT) · 1099 Converter · Playground",
        "title": "Parse IRS FIRE Publication 1220 750-Byte 1099 Files — VergeDocs",
        "description": "Deterministic parser and offline IRS IRIS converter for 750-byte fixed-width IRS FIRE Publication 1220 1099 files. 1.56 ms p50, exact-cent tie-out, leading-zero safe.",
        "h1": "Parse & convert 750-byte IRS FIRE Publication 1220 1099 files with exact-cent tie-outs.",
        "lead": "Legacy ERPs and payroll engines export 1099-NEC and 1099-MISC returns as rigid 750-byte fixed-width IRS FIRE text files while the IRS retires FIRE in favor of IRIS. VergeDocs parses T/A/B/C/K/F records in 1.56 ms median p50 with automatic Box 1 control reconciliation, leading-zero preservation, and default TIN masking for RAG.",
        "specs": {
            "Container": "IRS Publication 1220 Fixed-Width ASCII / UTF-8",
            "Record Width": "Exactly 750 bytes per logical record (CR/LF terminated)",
            "Record Types": "T (Transmitter), A (Payer), B (Payee), C (Payer Totals), K (State), F (End)",
            "Measured Benchmark": "1.56 ms p50 · 1.94 ms p95 · 5/5 invariants preserved",
            "Runtime": "Open Core Python/Node (MIT) · 1099 Converter · Browser Playground",
            "Safety Controls": "Exact integer-cent tie-out · Leading-zero ZIP/TIN · Default TIN masking",
        },
        "why_rag_fails": [
            (
                "Excel & Generic CSV Tools Destroy Leading Zeros",
                "Opening a fixed-width 1099 export in spreadsheet software silently strips leading zeros from Northeast ZIP codes (`01851` -> `1851`) and 9-digit TINs/SSNs, causing IRS IRIS validation rejections.",
            ),
            (
                "Unmasked Taxpayer SSNs in AI Vector Indexes",
                "Naively feeding raw Pub. 1220 lines into an LLM or cloud API exposes unredacted 9-digit SSNs (`positions 12–20` in B-records). VergeDocs masks TINs to `***-**-XXXX` by default during RAG extraction.",
            ),
            (
                "Floating-Point Drift & Unverified Control Totals",
                "FIRE stores amounts as zero-padded 12-digit integer cents. VergeDocs computes exact integer-cent sums across every Payee B-record and reconciles them against Payer C-record control totals.",
            ),
        ],
        "code_tabs_note": "IRS FIRE Pub. 1220 parsing is included in MIT Open Core (`pip install vergedocs` and `npx vergedocs`), `/playground/` (100% browser-local), and the offline VergeDocs 1099 Converter desktop app.",
        "code_snippet": """# 1. Zero-dependency Python CLI (TINs masked by default, 0 network calls)
pip install vergedocs
vergedocs extract irs_fire_1099.txt --json --out audit.json

# 2. Zero-install Node.js CLI
npx vergedocs extract irs_fire_1099.txt --markdown

# 3. Self-hosted VergeDocs Airgap container
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract -F "file=@irs_fire_1099.txt" """,
        "json_example": """{
  "format": "irs_fire_1099",
  "elapsed_ms": 1.56,
  "metadata": {
    "record_width_bytes": 750,
    "record_counts": {"T": 1, "A": 1, "B": 25, "C": 1, "F": 1},
    "tin_masking": "enabled",
    "control_tie_out_passed": true,
    "box_1_total_usd": "201509.00"
  },
  "tables": [
    {
      "name": "payees",
      "columns": ["seq", "tin_masked", "payee_name", "zip", "box_1_usd"],
      "rows": [
        [1, "***-**-4821", "NORTHSTAR MECHANICAL CORP", "01851", "14250.00"],
        [2, "***-**-9104", "GRANITE STATE ELECTRICAL", "03101", "8940.00"]
      ]
    }
  ]
}""",
        "faqs": [
            (
                "Does VergeDocs upload taxpayer SSNs or EINs to the cloud?",
                "No. The VergeDocs 1099 Converter desktop app, the MIT Open Core CLI, and the `/playground/` browser tool all process files 100% locally with zero bytes transmitted.",
            ),
            (
                "Should accounting firms use the Open Core CLI or VergeDocs 1099 Converter?",
                "Engineers building internal audits or RAG pipelines can use the MIT Open Core CLI (which masks TINs by default). CPAs and payroll teams preparing actual IRS IRIS filings should use VergeDocs 1099 Converter ($49 / $149 one-time) to export unmasked, schema-validated IRIS CSV/XML locally.",
            ),
            (
                "How does VergeDocs verify mathematical accuracy before filing?",
                "Every Payee B-Record payment field is summed in exact integer cents and cross-checked against Payer C-Record control totals, flagging any 1-cent discrepancy or malformed 750-byte line immediately.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("Open Browser 1099 Converter ($49)", "/tools/1099-converter/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe"),
        "related_links": [
            ("IRS FIRE to IRIS 1099 Conversion Guide", "/guides/irs-fire-to-iris-1099-conversion-guide/"),
            ("Public Parser Benchmarks", "/benchmarks/"),
            ("VergeDocs vs Unstructured", "/compare/vergedocs-vs-unstructured/"),
        ],
    },
]
