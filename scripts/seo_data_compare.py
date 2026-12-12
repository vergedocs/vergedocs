"""Structured content definitions for the 11 VergeDocs Head-to-Head Comparison Pages."""

from __future__ import annotations

COMPARISONS: list[dict] = [
    {
        "slug": "vergedocs-vs-llamaparse",
        "competitor": "LlamaParse",
        "category": "Cloud PDF OCR vs Deterministic Dark Formats",
        "title": "VergeDocs vs LlamaParse — Legacy Enterprise Formats & Airgap VPC Comparison",
        "description": "Fair technical comparison of VergeDocs and LlamaParse: where LlamaParse shines on scanned OCR PDFs and where VergeDocs wins on .mpp, .xer, .vsdx, .pub, and zero-egress Airgap VPCs.",
        "h1": "VergeDocs vs LlamaParse: Vision-OCR PDFs vs deterministic legacy binaries.",
        "lead": "LlamaParse excels at cloud-hosted multimodal parsing for complex scanned PDFs, charts, and invoices. VergeDocs is built for the opposite side of the enterprise estate: deterministic binary schedules (.mpp, .xer), diagrams (.vsdx), Publisher, Access, Outlook, and IRS FIRE files — running with zero egress inside your VPC.",
        "competitor_shines": [
            "Multimodal vision-LLM extraction for scanned PDFs, multi-column financial reports, and embedded charts.",
            "Turnkey integration with the LlamaIndex cloud ecosystem when sending documents to a hosted cloud API is acceptable.",
            "Rich layout reconstruction on visually noisy PDFs that lack embedded text layers.",
        ],
        "vergedocs_wins": [
            "Native deterministic parsing for proprietary legacy enterprise formats LlamaParse does not parse: `.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`, `.wpd`, `.xps`, and IRS FIRE 1099.",
            "100% offline zero-egress `vergedocs/airgap` Docker container with embedded Ed25519 license verification — zero third-party cloud uploads, zero per-page metering.",
            "Deterministic sub-10 ms parsing on measured open benchmarks (3.79 ms median p50, 7.23 ms p95, 22/22 invariants) with zero LLM hallucination risk.",
        ],
        "table_rows": [
            ("Primary Strength", "Deterministic binary & legacy enterprise formats", "Cloud multimodal / vision-LLM parsing for PDFs"),
            ("Primavera P6 (.xer) & MS Project (.mpp)", "Native structured WBS, tasks, float & predecessors", "Unsupported"),
            ("Visio (.vsdx) Directed Topology", "Native FromSheet -> ToSheet graph extraction", "Unsupported"),
            ("Access (.mdb/.accdb), Outlook (.pst), Publisher (.pub)", "Native via Airgap Docker / Cloud API", "Unsupported"),
            ("Scanned PDF OCR & Visual Charts", "Not an OCR engine (pair with PDF OCR tools)", "Strong native multimodal OCR"),
            ("Zero-Egress Airgap VPC Docker", "Yes — offline Ed25519 container (0 outbound bytes)", "Cloud-first SaaS (enterprise deployment separate)"),
            ("Determinism", "100% deterministic — identical bytes produce identical JSON", "Probabilistic when VLM/LLM modes are enabled"),
            ("Pricing Model", "MIT Open Core · Cloud API · Flat Annual Airgap ($12k–$25k/yr)", "Per-page / credit-based cloud metering"),
        ],
        "architecture_note": "Many engineering teams run both side by side: route scanned PDFs to LlamaParse (or Docling), and route `.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`, `.pst`, `.wpd`, `.ods`, `.xps`, and IRS FIRE files to VergeDocs.",
        "code_snippet": """# Hybrid RAG router: send legacy enterprise formats to VergeDocs
from pathlib import Path
from vergedocs import extract_file

DARK_FORMATS = {".xer", ".vsdx", ".ods", ".odt", ".odp", ".xps", ".oxps", ".eml", ".rtf"}

def ingest_document(path: str) -> dict:
    ext = Path(path).suffix.lower()
    if ext in DARK_FORMATS:
        # Local zero-dependency MIT Open Core (3.79 ms median p50 on benchmark corpus)
        return extract_file(path)
    # Route .mpp / .pub / .mdb / .accdb / .pst / .wpd to local VergeDocs Airgap container
    raise ValueError(f"Route {ext} to VERGEDOCS_URL or PDF OCR pipeline")""",
        "faqs": [
            (
                "Does VergeDocs replace LlamaParse for scanned PDFs?",
                "No, and we state that openly. If your bottleneck is OCR on scanned PDFs with complex visual charts, LlamaParse is purpose-built for that job. VergeDocs handles the legacy binary and fixed-width enterprise files that PDF-first parsers skip or cannot run offline.",
            ),
            (
                "Why are LlamaParse latency numbers omitted from the comparison table?",
                "We never fabricate competitor latency figures. VergeDocs publishes reproducible local benchmarks (`3.79 ms` median p50 across our open synthetic corpus), and LlamaParse does not natively parse those legacy formats for an apples-to-apples run.",
            ),
            (
                "Can VergeDocs feed directly into LlamaIndex?",
                "Yes. Every VergeDocs extraction returns section-aware `chunks`, clean `markdown`, and typed `metadata` dictionaries that drop directly into LlamaIndex `Document` objects.",
            ),
        ],
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("View Public Benchmarks", "/benchmarks/"),
        "related_links": [
            ("VergeDocs vs Unstructured", "/compare/vergedocs-vs-unstructured/"),
            ("VergeDocs vs Docling", "/compare/vergedocs-vs-docling/"),
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
        ],
    },
    {
        "slug": "vergedocs-vs-unstructured",
        "competitor": "Unstructured",
        "category": "Heavy Pipeline Framework vs Zero-Dependency Parsers",
        "title": "VergeDocs vs Unstructured — Enterprise Dark Format Parsing Comparison",
        "description": "Honest comparison of VergeDocs vs Unstructured.io for enterprise RAG pipelines: dependency weight, legacy binary coverage (.mpp, .xer, .vsdx, .pst), and zero-egress Airgap Docker.",
        "h1": "VergeDocs vs Unstructured: Lightweight deterministic parsers vs heavy ML ingestion.",
        "lead": "Unstructured provides a broad connector ecosystem and ML layout-detection models for common office files and PDFs. VergeDocs focuses on zero-dependency, deterministic extraction for proprietary enterprise formats that Unstructured drops or delegates to heavy LibreOffice/Pandoc subprocesses.",
        "competitor_shines": [
            "Wide catalog of source/destination data connectors (S3, SharePoint, Confluence, vector DB sinks) in its platform.",
            "ML-powered PDF layout partitioning (`hi_res` / Detectron/YOLOX) for scanned documents and tables.",
            "Mature open-source community for standard `.pdf`, `.html`, `.docx`, and `.pptx` chunking.",
        ],
        "vergedocs_wins": [
            "Native support for `.xer`, `.mpp`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`, `.wpd`, `.xps`/`.oxps`, and IRS FIRE 1099 without throwing unsupported-format errors.",
            "Zero external runtime dependencies in Open Core (`100%` Python stdlib; `0` PyTorch, `0` Poppler, `0` LibreOffice, `0` Pandoc) vs multi-gigabyte container images.",
            "Preserves structured domain invariants (critical path float, Visio `FromSheet -> ToSheet` edges, FIRE exact-cent tie-outs) instead of flattening everything into generic text elements.",
        ],
        "table_rows": [
            ("Open-Core Runtime Dependencies", "Zero external packages (Python 3.10+ stdlib / Node 18+)", "Heavy Python + system binary deps (Poppler, Tesseract, LibreOffice, Pandoc)"),
            ("Primavera P6 (.xer) & MS Project (.mpp)", "Native WBS, task & predecessor tables", "Unsupported"),
            ("Microsoft Visio (.vsdx)", "Native directed node/edge topology", "Unsupported"),
            ("OpenDocument (.ods/.odt/.odp)", "Native ZIP/XML parser (5.02 ms p50)", "Requires LibreOffice subprocess conversion"),
            ("Outlook (.pst / .msg)", "Native .pst & .msg (Airgap/Cloud); .eml (Open Core)", ".msg and .eml only (no native .pst)"),
            ("IRS FIRE 1099 & XPS/OXPS", "Native Open Core (with default TIN masking)", "Unsupported"),
            ("Scanned PDF Layout ML", "Out of scope (pair with ML PDF parser)", "Strong built-in hi_res PDF models"),
            ("Zero-Egress Offline Licensing", "Offline Ed25519 Airgap Docker ($12k–$25k/yr)", "Open-source library + commercial platform tiers"),
        ],
        "architecture_note": "If your container budget is tight or your pipeline ingests engineering schedules, Visio topologies, Access DBs, or tax files, replacing LibreOffice/Pandoc fallbacks with VergeDocs shrinks image sizes and removes format blind spots.",
        "code_snippet": """# Install VergeDocs with zero transitive packages
pip install vergedocs

# Extract Visio topology or Primavera schedule in milliseconds (no LibreOffice/Poppler)
vergedocs extract network_architecture.vsdx --json --out topology.json
vergedocs extract financial_ledger.ods --markdown""",
        "faqs": [
            (
                "Can VergeDocs run alongside Unstructured in the same Python worker?",
                "Yes. Because `vergedocs` has zero third-party dependencies, installing it introduces zero version conflicts with `unstructured`, `torch`, or `pydantic`.",
            ),
            (
                "How does OpenDocument (.ods) parsing differ between VergeDocs and Unstructured?",
                "Unstructured converts `.ods` by spawning LibreOffice in the background. VergeDocs parses ISO/IEC 26300 `content.xml` directly in Python memory (`5.02 ms` median p50 on our benchmark fixture) with zero LibreOffice install.",
            ),
            (
                "Does VergeDocs include an MCP server out of the box?",
                "Yes. Both `vergedocs mcp` (Python) and `npx vergedocs mcp` (Node.js) provide a zero-dependency stdio JSON-RPC 2.0 MCP server for Claude Desktop and Cursor.",
            ),
        ],
        "primary_cta": ("Try Live Playground", "/playground/"),
        "secondary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "related_links": [
            ("VergeDocs vs MarkItDown", "/compare/vergedocs-vs-markitdown/"),
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("OpenDocument (.ods) Format", "/formats/opendocument-ods/"),
        ],
    },
    {
        "slug": "vergedocs-vs-markitdown",
        "competitor": "Microsoft MarkItDown",
        "category": "General Markdown Utility vs Enterprise Binary Infrastructure",
        "title": "VergeDocs vs Microsoft MarkItDown — Legacy Enterprise Document Comparison",
        "description": "Fair technical comparison of VergeDocs vs Microsoft MarkItDown: where MarkItDown shines for quick Office/audio/URL Markdown and where VergeDocs wins on legacy binary formats and structured JSON.",
        "h1": "VergeDocs vs MarkItDown: Quick general Markdown vs structured enterprise binaries.",
        "lead": "Microsoft MarkItDown is a fast, approachable open-source utility for turning common Office XML files, PDFs, HTML, and audio transcripts into Markdown. VergeDocs picks up where MarkItDown stops: dark enterprise binaries (`.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`, `.wpd`, `.xps`, IRS FIRE) plus typed JSON tables and hardened Airgap VPC deployment.",
        "competitor_shines": [
            "Fast MIT-licensed conversion of everyday `.docx`, `.xlsx`, `.pptx`, `.pdf`, `.html`, audio, and YouTube URLs to plain Markdown.",
            "Simple one-line Python API and broad plugin ecosystem for personal productivity and lightweight prototypes.",
            "Built-in support for standard `.msg` emails via `extract-msg` optional extras.",
        ],
        "vergedocs_wins": [
            "Parses 12+ specialized legacy enterprise formats that MarkItDown does not support: `.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`, `.wpd`, `.ods`/`.odt`/`.odp`, `.xps`/`.oxps`, `.rtf`, and IRS FIRE 1099.",
            "Outputs typed JSON tables, normalized metadata, and section-aware RAG chunks alongside Markdown — critical when downstream analytics need structured columns (float hours, graph edges, exact-cent tax sums).",
            "Zero transitive dependencies in Open Core and an audited, hardened `vergedocs/airgap` zero-egress Docker appliance for regulated enterprises.",
        ],
        "table_rows": [
            ("License / Model", "MIT Open Core + Commercial Airgap & Desktop Tools", "MIT Open Source"),
            ("Output Representation", "Typed JSON Tables + Metadata + RAG Chunks + Markdown", "Plain Markdown text stream"),
            ("Primavera (.xer), MS Project (.mpp), Visio (.vsdx)", "Native structured extraction", "Unsupported"),
            ("Access (.mdb/.accdb), Publisher (.pub), WordPerfect (.wpd)", "Native via Airgap Docker / Cloud API", "Unsupported"),
            ("OpenDocument (.ods/.odt/.odp) & XPS/OXPS", "Native Open Core (zero dependencies)", "Unsupported"),
            ("IRS FIRE 1099 Fixed-Width", "Native Open Core (exact tie-out + TIN masking)", "Unsupported"),
            ("Audio / Image EXIF / YouTube URLs", "Out of scope", "Supported via optional extras"),
            ("Enterprise Airgap Docker + SLA", "Yes (`vergedocs/airgap`, offline Ed25519 keys)", "DIY packaging only"),
        ],
        "architecture_note": "MarkItDown is ideal for personal Markdown notes and everyday OOXML files; VergeDocs is engineered for deterministic, schema-preserving ingestion of legacy enterprise formats in production AI and compliance workflows.",
        "code_snippet": """# VergeDocs returns typed tables, metadata, chunks, AND Markdown in one pass
from vergedocs import extract_file

doc = extract_file("construction_schedule.xer")
print(doc["metadata"])   # {"project_count": 1, "wbs_count": 8, "task_count": 60, ...}
print(doc["tables"][0])  # Structured rows + column types
print(doc["markdown"])   # Clean RAG-ready Markdown""",
        "faqs": [
            (
                "Why do structured JSON tables matter if my LLM accepts Markdown?",
                "LLMs and RAG pipelines still need deterministic filters, metadata citations, and exact calculations (such as zero-float critical tasks or IRS Box 1 control totals). VergeDocs emits both typed JSON tables and clean Markdown from the same single-pass parse.",
            ),
            (
                "Does VergeDocs also support .docx, .xlsx, and .csv like MarkItDown?",
                "Yes. VergeDocs Open Core includes native zero-dependency parsers for `.docx`, `.xlsx`, and `.csv`/`.tsv` in addition to `.xer`, `.vsdx`, `.ods`/`.odt`/`.odp`, `.xps`/`.oxps`, `.rtf`, `.eml`, and IRS FIRE 1099.",
            ),
            (
                "Does VergeDocs ship an official MCP server?",
                "Yes. Run `vergedocs mcp` or `npx vergedocs mcp` to expose `extract_document` and `list_formats` to Claude Desktop, Cursor, or any MCP client.",
            ),
        ],
        "primary_cta": ("Try Live Playground", "/playground/"),
        "secondary_cta": ("Explore Benchmarks", "/benchmarks/"),
        "related_links": [
            ("MCP Server for Legacy Enterprise Docs", "/guides/mcp-server-legacy-enterprise-documents/"),
            ("VergeDocs vs Docling", "/compare/vergedocs-vs-docling/"),
            ("Microsoft Visio (.vsdx) Format", "/formats/ms-visio-vsdx/"),
        ],
    },
    {
        "slug": "vergedocs-vs-docling",
        "competitor": "IBM Docling",
        "category": "Deep-Learning PDF Layout vs Deterministic Binary Parsing",
        "title": "VergeDocs vs IBM Docling — PDF Deep Learning vs Legacy Enterprise Formats",
        "description": "Honest comparison of VergeDocs vs IBM Docling: where Docling excels on academic/scanned PDFs and where VergeDocs wins on .mpp, .xer, .vsdx, .pub, .mdb, and zero-GPU containers.",
        "h1": "VergeDocs vs IBM Docling: Complementary layers for enterprise RAG.",
        "lead": "IBM Docling is an outstanding open-source engine for deep-learning PDF layout analysis, reading order, tables, and academic formulas. VergeDocs solves the orthogonal problem: zero-GPU, zero-dependency deterministic extraction for legacy binary and fixed-width enterprise formats Docling does not parse.",
        "competitor_shines": [
            "State-of-the-art open-source PDF layout analysis (`DocLayNet` / `TableFormer`) for multi-column research papers, financial PDFs, and formulas.",
            "Local self-hosted execution without sending PDFs to third-party APIs (when GPU/CPU budget accommodates model weights).",
            "Rich `DoclingDocument` structured hierarchy for PDF, DOCX, PPTX, and HTML.",
        ],
        "vergedocs_wins": [
            "Parses legacy enterprise formats outside Docling's scope: `.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`/`.msg`, `.wpd`, `.ods`, `.xps`/`.oxps`, `.rtf`, and IRS FIRE 1099.",
            "Zero ML weights and zero GPU requirement — runs on minimal CPU containers at 3.79 ms median p50 on our open benchmark corpus.",
            "100% deterministic output with zero model-download step inside air-gapped enclaves (no Hugging Face weight syncing).",
        ],
        "table_rows": [
            ("Core Engine", "Pure deterministic binary/XML/fixed-width parsers", "Deep-learning layout + OCR models (PyTorch/ONNX)"),
            ("Hardware Requirement", "CPU-only, tiny memory footprint, 0 model weights", "Multi-GB model weights; GPU strongly recommended for throughput"),
            ("Academic & Scanned PDFs", "Not a PDF OCR engine (use Docling for PDFs)", "Best-in-class open-source PDF layout & tables"),
            ("Primavera (.xer), MS Project (.mpp), Visio (.vsdx)", "Native structured extraction", "Unsupported"),
            ("Access (.mdb/.accdb), Outlook (.pst), Publisher (.pub)", "Native via Airgap Docker / Cloud API", "Unsupported"),
            ("WordPerfect (.wpd), XPS/OXPS, IRS FIRE 1099", "Native deterministic parsers", "Unsupported"),
            ("Air-Gapped Deployment Simplicity", "Single container + offline Ed25519 key, 0 weight downloads", "Requires pre-bundling Hugging Face model artifacts"),
        ],
        "architecture_note": "For an air-gapped enterprise RAG stack, Docling + VergeDocs Airgap is a strong pairing: Docling handles PDFs while VergeDocs Airgap handles schedules, diagrams, databases, print archives, and mail stores with zero egress.",
        "code_snippet": """# Example air-gapped Docker Compose pairing:
# Route .pdf -> internal Docling service
# Route .mpp / .xer / .vsdx / .pub / .mdb / .pst / .wpd / .xps -> vergedocs/airgap
docker run -d --name vergedocs-airgap \\
  --network internal-rag-net --read-only \\
  -e VERGEDOCS_LICENSE_KEY="vd_airgap_v1.<payload>.<sig>" \\
  vergedocs/airgap""",
        "faqs": [
            (
                "Should we pick VergeDocs or Docling for a regulated VPC?",
                "Use Docling for scanned or complex layout PDFs. Use VergeDocs Airgap for legacy binary and structured enterprise formats (`.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`, `.wpd`, `.xps`, `.ods`, IRS FIRE). Many regulated VPCs deploy both behind a single internal router.",
            ),
            (
                "Does VergeDocs Airgap download any model weights on container startup?",
                "Never. `vergedocs/airgap` contains zero ML weights and makes zero outbound network requests at startup or runtime.",
            ),
            (
                "How fast is VergeDocs on CPU-only Kubernetes pods?",
                "On our reproducible local CPU benchmark suite (Python 3.12, AMD64, 0 GPUs), VergeDocs measures `3.79 ms` median p50 and `7.23 ms` worst-case p95 with `22/22` structural invariants preserved.",
            ),
        ],
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("Air-Gapped RAG VPC Guide", "/guides/air-gapped-rag-document-ingestion-vpc/"),
        "related_links": [
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
            ("VergeDocs vs LlamaParse", "/compare/vergedocs-vs-llamaparse/"),
            ("XPS / OXPS Print Archives", "/formats/xps-oxps/"),
        ],
    },
    {
        "slug": "vergedocs-vs-apache-tika",
        "competitor": "Apache Tika",
        "category": "JVM Extraction Server vs Modern Zero-JVM RAG Engine",
        "title": "VergeDocs vs Apache Tika — Zero-JVM Structured Enterprise Document Extraction",
        "description": "Compare VergeDocs vs Apache Tika: eliminate JVM memory overhead and flat text dumps in favor of zero-JVM, RAG-ready Markdown, typed tables, and domain-aware enterprise parsers.",
        "h1": "VergeDocs vs Apache Tika: Structured RAG output without a JVM heap.",
        "lead": "Apache Tika has been a workhorse for MIME-type detection and broad raw text extraction in Java ecosystems for over a decade. VergeDocs is built specifically for modern Python/Node AI pipelines and air-gapped containers that need typed schedules, graph topologies, and clean RAG chunks — without running a JVM.",
        "competitor_shines": [
            "Massive MIME-type detection registry covering 1,000+ obscure file extensions and archive containers.",
            "Natural fit for existing Java / Apache Solr / Lucene enterprise search clusters where a JVM is already managed.",
            "Permissive Apache 2.0 open-source license with a long track record for full-text keyword indexing.",
        ],
        "vergedocs_wins": [
            "Zero JVM required — eliminates Java runtime CVEs, garbage-collection pauses, and 500 MB–2 GB JVM heap sizing in Python/Node microservices.",
            "Domain-structured output instead of flat XHTML/text dumps: preserves Primavera/Project WBS + float, Visio `FromSheet -> ToSheet` edges, Access table schemas, and IRS FIRE exact-cent tie-outs.",
            "RAG-native output contract: section-aware chunks, clean Markdown tables, typed JSON tables, and built-in stdio MCP server out of the box.",
        ],
        "table_rows": [
            ("Runtime Footprint", "Zero JVM (Python stdlib / Node 18+ / slim Docker)", "Requires JRE/JVM + large shaded JARs (tika-server)"),
            ("Output Fidelity for RAG", "Clean Markdown, typed JSON tables, section-aware chunks", "Primarily flat text or XHTML body requiring custom post-processing"),
            ("Primavera P6 (.xer) & MS Project (.mpp)", "Native WBS, critical path, float & predecessor tables", "Unsupported / raw unparsed text"),
            ("Visio (.vsdx) Directed Connectors", "Native FromSheet -> ToSheet graph edges", "Flat text strings only (no graph edges)"),
            ("IRS FIRE 1099 Fixed-Width", "Native 750B T/A/B/C/K/F parser + TIN masking", "Treated as generic plain text"),
            ("Broad 1,000+ MIME Detection", "Focused on 19 high-value enterprise formats", "Unmatched breadth across legacy MIME types"),
            ("Built-In MCP Server", "Yes (`vergedocs mcp` / `npx vergedocs mcp`)", "Not built in"),
        ],
        "architecture_note": "Tika's flat text output was designed for BM25 keyword search in 2010; VergeDocs emits typed schemas, graph connections, and clean Markdown designed for 2026 LLMs and vector retrieval.",
        "code_snippet": """# No JVM, no tika-server daemon, no Java heap flags
pip install vergedocs

# Extract typed tables + RAG-ready Markdown directly in-process
vergedocs extract network_architecture.vsdx --markdown
vergedocs extract construction_schedule.xer --json --out schedule.json""",
        "faqs": [
            (
                "Why does flat XHTML from Tika hurt LLM accuracy on Visio or schedules?",
                "When Tika extracts a Visio diagram or spreadsheet to flat text, spatial relationships, directed arrows, and table column alignments collapse into a stream of isolated labels, causing LLMs to hallucinate connections.",
            ),
            (
                "Does VergeDocs Airgap bundle a JVM inside the container?",
                "No. `vergedocs/airgap` runs a hardened stdlib Python HTTP server with zero JVM and zero external web framework bloat, keeping the attack surface minimal.",
            ),
            (
                "Can I still use Tika for MIME sniffing and route enterprise formats to VergeDocs?",
                "Yes. Many data engineering teams use lightweight magic-byte or MIME routing to send high-value enterprise files (`.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`, `.pst`, `.wpd`, `.ods`, `.xps`, FIRE 1099) to VergeDocs.",
            ),
        ],
        "primary_cta": ("View Public Benchmarks", "/benchmarks/"),
        "secondary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "related_links": [
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("Microsoft Access (.mdb) Format", "/formats/ms-access-mdb/"),
            ("Microsoft Visio (.vsdx) Format", "/formats/ms-visio-vsdx/"),
        ],
    },
    {
        "slug": "vergedocs-vs-libreoffice-headless",
        "competitor": "LibreOffice Headless",
        "category": "GUI Subprocess Conversion vs In-Memory Binary Parsers",
        "title": "VergeDocs vs LibreOffice Headless (soffice) — Server-Side Parsing Comparison",
        "description": "Compare VergeDocs vs headless LibreOffice (`soffice --headless`) for .pub, .wpd, .ods, and .vsdx pipelines: concurrency, container size, security surface, and structured RAG data.",
        "h1": "VergeDocs vs LibreOffice Headless: Native in-memory parsing vs `soffice` subprocesses.",
        "lead": "Shelling out to `soffice --headless --convert-to pdf` is a classic hack for legacy Office, Publisher, WordPerfect, and OpenDocument files — until profile lock collisions, zombie processes, 1.5 GB container images, and unindexed visual PDFs hit production.",
        "competitor_shines": [
            "Free open-source visual rendering when you specifically need a print-style PDF preview of `.odt`, `.docx`, `.wpd`, or `.pub` documents.",
            "Broad desktop suite filters (`libmspub`, `libwpd`, `libvisio`) maintained over decades for human visual editing.",
            "Zero licensing cost for low-volume batch scripts where latency and container size are non-issues.",
        ],
        "vergedocs_wins": [
            "Thread-safe, in-memory HTTP/CLI parsing with zero user-profile lock contention (`-env:UserInstallation`), zero zombie `soffice.bin` processes, and zero temporary disk sprawl.",
            "Emits structured JSON tables, graph edges, and RAG-ready Markdown directly — instead of converting a `.vsdx` or `.ods` into a PDF that you then have to parse a second time.",
            "Covers critical enterprise formats LibreOffice does not handle at all: `.mpp`, `.xer`, `.mdb`/`.accdb`, `.pst`/`.msg`, `.xps`/`.oxps`, and IRS FIRE 1099.",
        ],
        "table_rows": [
            ("Concurrency & Stability", "Thread-safe in-memory server (`vergedocs/airgap`)", "Single-instance profile locks; requires isolated UserInstallation dirs"),
            ("Container Image Size", "Slim Python/Airgap image (zero GUI/X11/font bloat)", "Typically 1.0–1.8 GB with LibreOffice + font packages"),
            ("Direct RAG Output (JSON / Markdown)", "Native first-class JSON tables, metadata & Markdown", "Converts to PDF/DOCX — requires a second parser to get RAG chunks"),
            ("Primavera (.xer), MS Project (.mpp), Access, Outlook", "Native structured extraction", "Unsupported"),
            ("OpenDocument (.ods) Parse Speed", "5.02 ms median p50 in memory (zero subprocess spawn)", "Subprocess startup overhead on every batch"),
            ("Bulk .pub Migration for Non-Technical Staff", "VergeDocs Publisher Rescue GUI + CLI ($49 one-time)", "Requires CLI scripting and manual format verification"),
        ],
        "architecture_note": "If your team just needs a quick visual PDF of a single `.odt` on a laptop, LibreOffice is great. For production RAG servers, concurrent APIs, or turnkey staff `.pub` migrations, VergeDocs removes `soffice` operational fragility.",
        "code_snippet": """# Replace fragile `soffice --headless --convert-to xlsx` subprocess pipelines:
pip install vergedocs

# Native in-memory OpenDocument extraction (5.02 ms median p50, zero LibreOffice)
vergedocs extract financial_ledger.ods --json --out ledger.json

# Or extract .pub / .wpd concurrently over HTTP via VergeDocs Airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract -F "file=@pleading_2004.wpd" """,
        "faqs": [
            (
                "Why does `soffice --headless` fail under concurrent server load?",
                "LibreOffice locks a single user profile directory per process. Running parallel conversions without per-request `-env:UserInstallation=file:///tmp/...` sandboxes causes silent exit-code-0 drops or hung `soffice.bin` daemons.",
            ),
            (
                "Does VergeDocs Publisher Rescue require installing LibreOffice on end-user Windows PCs?",
                "Publisher Rescue is delivered as a turnkey offline Windows desktop & CLI migration tool with clear PDF, DOCX, and PPTX export workflows and per-file `migration_report.csv` auditing.",
            ),
            (
                "Can VergeDocs handle .ods, .odt, and .odp without any external binaries?",
                "Yes. VergeDocs Open Core parses `.ods`, `.odt`, and `.odp` strictly in pure Python standard library with zero external binaries.",
            ),
        ],
        "primary_cta": ("View Publisher Rescue ($49–$299)", "/tools/publisher-rescue/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-PublisherRescue-1.0.0-win64.exe"),
        "related_links": [
            ("Publisher Oct 2026 EOL Migration Guide", "/guides/microsoft-publisher-october-2026-eol-migration/"),
            ("Convert WordPerfect Legal Archives", "/guides/convert-wordperfect-wpd-legal-archives/"),
            ("OpenDocument (.ods) Format", "/formats/opendocument-ods/"),
        ],
    },
    {
        "slug": "vergedocs-vs-mpxj",
        "competitor": "MPXJ",
        "category": "Java/.NET Schedule Library vs Zero-JVM AI & Multi-Format Engine",
        "title": "VergeDocs vs MPXJ — Parsing MS Project (.mpp) & Primavera P6 (.xer) in Python",
        "description": "Fair comparison of VergeDocs vs MPXJ for .mpp and .xer schedule parsing: where MPXJ shines in Java/.NET read-write apps and where VergeDocs wins in Python RAG, MCP, and zero-JVM Docker.",
        "h1": "VergeDocs vs MPXJ: Zero-JVM Python/HTTP extraction vs Java/.NET schedule SDKs.",
        "lead": "MPXJ is the gold-standard open-source Java/.NET library for deep programmatic read/write manipulation of dozens of project management formats. VergeDocs is built for Python, Node.js, AI agents, and air-gapped RAG pipelines that want instant `.xer` and `.mpp` extraction without embedding a JVM or writing custom Markdown serializers.",
        "competitor_shines": [
            "Exhaustive read/write object model across 20+ scheduling tools (MS Project, Primavera P6, Asta Powerproject, Phoenix, FastTrack, GanttProject).",
            "Ideal if your application is already written in Java or C# (.NET) and needs to author or round-trip project schedule files.",
            "Mature LGPL open-source library backed by two decades of scheduling domain depth.",
        ],
        "vergedocs_wins": [
            "Zero JVM for Primavera P6 `.xer` in MIT-licensed Python & Node.js (2.56 ms median p50) — no JPype bridge, no JDK install, no JVM memory tuning.",
            "RAG-ready out of the box: emits clean Markdown tables, critical-path summaries, typed JSON, and section-aware chunks ready for vector databases and MCP agents.",
            "Covers the entire surrounding project document packet in one engine — not just schedules, but also Visio `.vsdx` diagrams, Access `.mdb`/`.accdb` logs, Outlook `.pst`/`.msg` correspondence, and Publisher/XPS archives.",
        ],
        "table_rows": [
            ("Primary Language / Runtime", "Zero-dependency Python & Node + Airgap HTTP API", "Java (JVM) / .NET (Python requires JPype + JDK)"),
            ("Primavera P6 (.xer) Extraction", "Pure Python/Node MIT Open Core (2.56 ms p50, 0 JVM)", "Supported via JVM / JPype bridge"),
            ("Microsoft Project (.mpp) Extraction", "Airgap Docker / Cloud API (HTTP JSON/Markdown)", "Broad native read support across MPP versions"),
            ("Write / Round-Trip Schedule Files", "Read & extraction focused (JSON / Markdown / Tables)", "Strong schedule writing (MSPDI XML, MPX, XER, etc.)"),
            ("Non-Schedule Project Files (.vsdx, .pst, .mdb, .pub)", "All 19 enterprise formats in one unified engine", "Project schedule formats only"),
            ("Built-In RAG Chunking & MCP Server", "Yes (section-aware chunks + stdio MCP server)", "Requires custom serialization & MCP wrapper"),
            ("License", "MIT Open Core · Commercial Airgap VPC", "LGPL 2.1"),
        ],
        "architecture_note": "Building a Java desktop schedule editor that writes `.mspdi` XML? Use MPXJ. Building a Python/TypeScript AI copilot or air-gapped RAG system over construction schedules, Visio diagrams, and Outlook emails? Use VergeDocs.",
        "code_snippet": """# Parse Primavera P6 .xer in pure Python — zero JDK, zero JPype
pip install vergedocs

python -c '
from vergedocs import extract_file
doc = extract_file("construction_schedule.xer")
print("Tasks:", doc["metadata"]["task_count"])
print("Critical:", doc["metadata"]["critical_task_count"])
'""",
        "faqs": [
            (
                "Why do Python teams struggle with MPXJ via JPype?",
                "Using MPXJ from Python requires shipping a compatible JDK, configuring `jpype.startJVM()`, managing JVM heap limits inside Docker containers, and writing custom Python serialization code to turn Java `Task` objects into LLM-ready Markdown.",
            ),
            (
                "When should I choose MPXJ over VergeDocs?",
                "Choose MPXJ if you need to programmatically create or modify project schedule files (write support), parse niche formats like Asta Powerproject or SureTrak, or already operate inside a Java/.NET application.",
            ),
            (
                "Can I test VergeDocs on a Primavera .xer schedule in my browser right now?",
                "Yes. Open `/playground/` and drop any `.xer` file (or click the built-in sample) to inspect extracted tables, RAG Markdown, and JSON 100% client-side.",
            ),
        ],
        "primary_cta": ("Try .xer in Playground", "/playground/"),
        "secondary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "related_links": [
            ("Extract P6 XER Critical Path in Python", "/guides/extract-primavera-p6-xer-critical-path-python/"),
            ("Parse .mpp Without Windows COM", "/guides/parse-ms-project-mpp-without-windows-com/"),
            ("Primavera P6 (.xer) Format", "/formats/primavera-p6-xer/"),
        ],
    },
    {
        "slug": "vergedocs-vs-smtp2go-scan-relay",
        "competitor": "SMTP2GO",
        "category": "SaaS Cloud Relay vs Local On-Prem M365 OAuth2 Relay",
        "title": "VergeDocs Scan Relay vs SMTP2GO — Fix M365 535 5.7.139 Without Cloud Fees",
        "description": "Honest comparison of VergeDocs Scan Relay vs SMTP2GO for legacy office copiers after Microsoft 365 Basic Auth retirement: one-time local relay vs recurring SaaS SMTP.",
        "h1": "VergeDocs Scan Relay vs SMTP2GO: On-prem OAuth 2.0 vs cloud SMTP SaaS.",
        "lead": "When Microsoft 365 SMTP Basic Auth retirement triggers `535 5.7.139` on legacy Ricoh, HP, Xerox, Canon, or Konica Minolta copiers, IT admins face two paths: route scanned documents through a third-party cloud relay like SMTP2GO, or run VergeDocs Scan Relay locally on your LAN straight to Microsoft Graph OAuth 2.0.",
        "competitor_shines": [
            "Purpose-built hosted transactional email infrastructure with global delivery redundancy, bounce tracking, and open/click analytics.",
            "Zero local server or VM required — configure copier SMTP credentials directly to SMTP2GO's cloud endpoints.",
            "Generous free tier for very small offices with low monthly email volume and non-sensitive documents.",
        ],
        "vergedocs_wins": [
            "Zero third-party cloud middleman — scanned medical charts, HR packets, legal contracts, and financial forms travel strictly from your LAN copier to your local relay and straight to your Microsoft 365 tenant over OAuth 2.0 / Graph.",
            "One-time perpetual license ($99 Single Site, $149 Office, $290 Multi-Site for up to 250 MFPs in one organization, or $625 MSP Unlimited) instead of recurring monthly SaaS subscriptions across every client tenant.",
            "Zero disk retention of scanned PDF attachments, strict LAN IP allowlisting, and no SPF/DKIM third-party relay records required because mail sends natively through your own M365 tenant.",
        ],
        "table_rows": [
            ("Architecture", "100% local LAN server/VM -> M365 Graph OAuth 2.0", "Copier -> Third-party SMTP2GO Cloud -> Recipient"),
            ("Third-Party Cloud Touching Scans", "None — direct to your own Microsoft 365 tenant", "Yes — scanned PDF attachments transit SaaS servers"),
            ("Pricing Model", "One-time perpetual ($99–$625, $0/month forever)", "Monthly recurring SaaS plans (scaled by volume)"),
            ("SPF / DKIM / DMARC Changes", "None required (native Microsoft 365 tenant send)", "Requires adding SMTP2GO SPF/DKIM DNS records"),
            ("Requires Local Host (Windows/Linux/Docker)", "Yes — lightweight local service on existing VM/PC", "No local host required"),
            ("Marketing / Bulk Transactional Analytics", "Out of scope (focused strictly on scan/device relay)", "Full bounce, webhook, and delivery dashboard"),
            ("MSP Multi-Client Economics", "$290 Multi-Site (up to 250 MFPs in one organization) or $625 MSP Unlimited", "Ongoing per-client or pooled monthly SaaS billing"),
        ],
        "architecture_note": "If you need bulk transactional app email with delivery analytics, SMTP2GO is an excellent SaaS platform. If you just need legacy office copiers to keep scanning sensitive PDFs into Microsoft 365 without monthly fees or external relays, VergeDocs Scan Relay is built for that exact job.",
        "code_snippet": """# Local Scan Relay architecture (Zero third-party mail cloud):
# 1. Point Ricoh / HP / Xerox / Konica MFP SMTP to your local LAN IP :2525
# 2. Enforce strict LAN IP allowlist in relay.json:
{
  "listen_host": "0.0.0.0",
  "listen_port": 2525,
  "allowed_client_ips": ["192.168.10.41", "192.168.10.42"],
  "tenant_id": "<entra-tenant-id>",
  "client_id": "<entra-app-client-id>",
  "sender_mailbox": "scans@yourdomain.com"
}
# 3. Relay authenticates via Entra ID OAuth 2.0 -> Microsoft Graph sendMail (TLS 1.3)""",
        "faqs": [
            (
                "Why do HIPAA, legal, and CPA offices avoid third-party cloud SMTP relays for scanners?",
                "Office copiers regularly scan tax returns, patient intake forms, and privileged contracts. Routing those attachments through an external SMTP SaaS adds a third-party data processor and often requires a BAA or vendor security review. VergeDocs Scan Relay sends directly into your existing M365 tenant.",
            ),
            (
                "Do I need to modify our domain's SPF or DKIM DNS records for VergeDocs Scan Relay?",
                "No. Because Scan Relay submits mail directly through Microsoft Graph API using your Entra ID app registration, messages originate natively inside your Exchange Online tenant.",
            ),
            (
                "Can MSPs deploy VergeDocs Scan Relay across multiple client offices?",
                "Yes. MSP Unlimited ($625 one-time for unlimited client sites) lets MSPs standardize copier remediation across clients with zero recurring per-mailbox fees.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("Open Scan Relay Wizard ($99–$625)", "/tools/scan-relay/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe"),
        "related_links": [
            ("Fix M365 535 5.7.139 on Legacy Copiers", "/guides/fix-microsoft-365-535-5-7-139-copier-scan/"),
            ("VergeDocs Scan Relay Product Page", "/tools/scan-relay/"),
            ("Compare All VergeDocs Pricing", "/pricing/"),
        ],
    },
    {
        "slug": "vergedocs-vs-adobe-acrobat-redact",
        "competitor": "Adobe Acrobat Redact",
        "category": "Desktop Visual PDF Redaction vs Deterministic Local & Airgap PII Redaction",
        "title": "VergeDocs vs Adobe Acrobat Redact — Zero-Upload Local & Airgap Redaction Comparison",
        "description": "Honest comparison of VergeDocs vs Adobe Acrobat Redact for legal, HIPAA, and compliance teams: visual PDF pixel burn-in vs deterministic local/Airgap PII redaction across legacy formats.",
        "h1": "VergeDocs vs Adobe Acrobat Redact: Deterministic zero-upload redaction vs PDF-first desktop subscriptions.",
        "lead": "Adobe Acrobat Pro's Redact tool is purpose-built for visually selecting and burning out text or image regions inside finished PDFs. VergeDocs solves the upstream and multi-format problem: zero-upload browser and Airgap VPC (`airgap-engine/redactor.py`) PII, HIPAA, and tax redaction across DOCX, XLSX, CSV, Outlook `.pst`/`.msg`, WordPerfect `.wpd`, Visio `.vsdx`, Primavera `.xer`, MS Project `.mpp`, and IRS FIRE 1099 — with structured zero-PII audit counts and predictable one-time or flat annual pricing.",
        "competitor_shines": [
            "Interactive page-by-page visual selection and permanent pixel burn-in on scanned or print-layout PDFs where a finished redacted PDF must match the original visual page.",
            "Broad desktop PDF editing, Bates numbering, e-signature, and OCR capabilities already standardized inside many legal and corporate Windows/macOS fleets.",
            "Built-in visual PDF sanitization inspector for removing hidden bookmarks, thumbnails, and PDF form fields inside Acrobat Pro.",
        ],
        "vergedocs_wins": [
            "Zero-upload browser Playground and offline `vergedocs/airgap` Docker container (`airgap-engine/redactor.py`) with verifiable 0-byte outbound egress and no per-seat cloud account dependency.",
            "Deterministic compliance profiles (`strict`, `hipaa`, `tax_1099`) automatically detect and replace SSNs, EINs, TINs, emails, phone numbers, Luhn-validated card numbers, DOBs, MRNs, and IP addresses with indexed placeholders (`[SSN_1]`, `[MRN_1]`, `[EMAIL_1]`) across Markdown, structured tables, and metadata.",
            "Covers 14+ legacy enterprise formats Acrobat cannot natively redact without lossy PDF conversion (`.docx`, `.xlsx`, `.csv`, `.pst`/`.msg`, `.wpd`, `.rtf`, `.ods`, `.vsdx`, `.xer`, `.mpp`, `.xps`, IRS FIRE 1099), emitting a zero-PII `RedactionAudit` summary and `container_sha256` custody hash.",
        ],
        "table_rows": [
            ("Primary Strength", "Deterministic local & Airgap extraction + PII/HIPAA/Tax redaction across structured & legacy formats", "Interactive visual PDF redaction, OCR, and page-level PDF editing"),
            ("Processing Location", "100% browser-local Playground, offline Studio desktop, or zero-egress Airgap VPC Docker (Cloud API optional RAM-only)", "Desktop Acrobat Pro application; optional Adobe Document Cloud services"),
            ("Supported File Types", "Native DOCX, XLSX, CSV, EML, RTF, ODF, XPS, XER, VSDX, FIRE 1099 (Open Core) + MPP, PUB, MDB, PST, MSG, WPD (Studio/Airgap)", "PDF-first; DOCX, CSV, email archives, and legacy binaries require prior conversion to PDF"),
            ("Automated PII / PHI Detection", "Deterministic `strict`, `hipaa`, and `tax_1099` profiles (`SSN`, `EIN`, `TIN`, `EMAIL`, `PHONE`, Luhn `CC`, `DOB`, `MRN`, `IP`)", "Manual mark-for-redaction plus built-in pattern search inside PDFs"),
            ("Scanned PDF Visual Burn-In", "Not a scanned-PDF OCR or pixel-painting editor (pair with visual PDF redactors)", "Strong native visual burn-in and OCR on scanned PDFs"),
            ("Structured Audit Evidence", "Zero-PII `RedactionAudit` JSON (`profile`, `total_redactions`, `by_type`) + `container_sha256` custody hash", "Application-level PDF redaction metadata; no unified JSON audit across non-PDF formats"),
            ("Zero-Upload Verification", "Inspect browser DevTools Network tab (Playground) or run Airgap Docker with `--network=none`", "Desktop local execution possible, though Acrobat account sign-in and cloud sync require careful IT policy lock-down"),
            ("Published Pricing", "MIT Open Core $0 · Studio $29 Solo / $79 Team one-time · Cloud API $0–$199/mo · Airgap VPC $12k–$25k/yr", "Per-seat recurring Acrobat Pro subscription (public vendor estimates start near $19.99/mo/user; confirm current Adobe quotes)"),
        ],
        "architecture_note": "If your team needs visual pixel burn-in on scanned court exhibits in PDF form, keep Adobe Acrobat Pro in that lane. If you need zero-upload, repeatable PII/HIPAA/Tax redaction across spreadsheets, Word documents, email stores, schedules, and tax records — or automated RAG/compliance pipelines inside a private VPC — run VergeDocs.",
        "code_snippet": """# Run VergeDocs Airgap locally with zero outbound network access (--network=none)
docker run -d --name vergedocs-airgap \\
  --network=none --read-only \\
  -e VERGEDOCS_LICENSE_KEY="vd_airgap_v1.<payload>.<sig>" \\
  vergedocs/airgap

# Or call airgap-engine/redactor.py directly inside your local Python pipeline
from redactor import redact_extraction_payload

redacted_md, redacted_tables, redacted_meta, audit = redact_extraction_payload(
    markdown=doc["markdown"],
    tables=doc["tables"],
    metadata=doc["metadata"],
    profile="hipaa",  # off | strict | hipaa | tax_1099
)
# audit -> {"profile": "hipaa", "total_redactions": 14, "by_type": {"DOB": 3, "EMAIL": 4, "MRN": 4, "SSN": 3}}""",
        "faqs": [
            (
                "Does VergeDocs replace Adobe Acrobat Pro for scanned image-based PDFs?",
                "No, and we state that plainly. VergeDocs is a deterministic structural parser and in-memory text, table, and metadata redaction engine, not a scanned-PDF OCR or visual pixel burn-in editor. Use Acrobat Pro (or another true PDF redaction sanitizer) when you must paint over pixels on scanned PDF pages, and use VergeDocs to extract and deterministically redact structured documents, spreadsheets, mail stores, and legacy enterprise files.",
            ),
            (
                "How can legal or HIPAA teams verify zero-upload behavior in VergeDocs?",
                "In the browser Playground at `/playground/`, open your browser DevTools Network tab before dropping a file and applying the `strict`, `hipaa`, or `tax_1099` redaction profile — you will observe zero outbound file bytes. For server pipelines, `vergedocs/airgap` supports `--network=none` and `--read-only` with offline Ed25519 license verification.",
            ),
            (
                "What audit evidence does VergeDocs produce after redaction?",
                "Both the browser Playground redactor and `airgap-engine/redactor.py` produce a structured `RedactionAudit` object recording the compliance profile, total redaction count, and per-entity-type counts (`SSN`, `EIN`, `TIN`, `EMAIL`, `PHONE`, `CC`, `DOB`, `MRN`, `IP`) without storing any raw sensitive values, alongside `container_sha256` custody hashes in Airgap extraction responses.",
            ),
            (
                "How does VergeDocs pricing compare to per-seat Acrobat subscriptions?",
                "VergeDocs MIT Open Core CLI/SDK is free. VergeDocs Studio is a one-time perpetual desktop license ($29 Solo for 1 seat, $79 Team for 5 seats) with zero monthly subscription. Teams needing API or private-VPC automation can use the ephemeral RAM-only Cloud API ($0–$199/mo) or flat annual Airgap VPC Docker licensing ($12,000–$25,000/yr) with unlimited documents.",
            ),
        ],
        "waitlist": {
            "slot": "suite-solo-stripe",
            "product": "VergeDocs Studio Solo",
            "label": "VergeDocs Studio",
            "price": "$29 Solo / $79 Team one-time",
            "note": "Free Pre-LLC Early Access alert — no payment or subscription created.",
            "button": "Request Early Access",
        },
        "primary_cta": ("Try Zero-Upload Playground", "/playground/"),
        "secondary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "related_links": [
            ("VergeDocs vs Manual Black-Box PDF Redaction", "/compare/vergedocs-vs-manual-black-box/"),
            ("VergeDocs vs Cloud PII APIs", "/compare/vergedocs-vs-cloud-pii-apis/"),
            ("Healthcare & HIPAA RAG Solution", "/solutions/healthcare-hipaa-rag/"),
        ],
    },
    {
        "slug": "vergedocs-vs-manual-black-box",
        "competitor": "Manual Black-Box PDF Redaction",
        "category": "Visual Cover-Up Risk vs Deterministic Data-Layer Redaction",
        "title": "VergeDocs vs Manual Black-Box PDF Redaction — Stop Hidden Text-Layer Leaks",
        "description": "Why drawing black rectangles over text fails FOIA, discovery, and compliance reviews, and how VergeDocs removes sensitive entities at the data layer with zero-upload local & Airgap processing.",
        "h1": "VergeDocs vs Manual Black-Box PDF Redaction: Remove sensitive data instead of painting over it.",
        "lead": "Drawing a black rectangle or black highlighter over sensitive text only changes pixels on screen while leaving the underlying characters intact in the file's text stream, metadata, and tables. VergeDocs removes sensitive PII, PHI, and tax identifiers directly from extracted text, structured tables, and metadata using deterministic rules (`airgap-engine/redactor.py` and the zero-upload browser Playground) — producing clean, verifiable output with zero cloud uploads.",
        "competitor_shines": [
            "Rough internal mockups or non-sensitive slide screenshots where security, FOIA compliance, and text extraction resistance are not required.",
            "Zero additional software install when someone only needs to visually obscure a non-confidential screenshot exported strictly as a flattened raster image.",
        ],
        "vergedocs_wins": [
            "Replaces sensitive entities (`SSN`, `EIN`, `TIN`, `EMAIL`, `PHONE`, Luhn-validated `CC`, `DOB`, `MRN`, `IP`) directly in the underlying data stream (`markdown`, structured `tables`, and `metadata`) with deterministic indexed placeholders (`[SSN_1]`, `[TIN_1]`, `[EMAIL_1]`) so raw values cannot be copy-pasted or recovered.",
            "Handles unhyphenated 9-digit TIN/SSN/EIN columns in structured tables and IRS FIRE 1099 payloads (with TIN masking enabled by default), preventing silent leaks across spreadsheets, CSVs, and tax filings.",
            "Runs 100% locally in the browser Playground (`/playground/`), offline Studio desktop (`$29 Solo / $79 Team` one-time), or zero-egress Airgap VPC Docker (`$12k–$25k/yr`) with structured zero-PII `RedactionAudit` counts and `container_sha256` custody hashes.",
        ],
        "table_rows": [
            ("Removes Underlying Sensitive Text", "Yes — replaces entities directly in text, structured tables, and metadata (raw values stripped)", "No — characters remain selectable, searchable, and extractable behind the black shape"),
            ("Resistant to Copy-Paste & `pdftotext`", "Yes — redacted output contains only deterministic placeholders (`[SSN_1]`, `[EMAIL_1]`)", "No — Select All + Copy or `pdftotext` reveals hidden text immediately"),
            ("Structured Table & 9-Digit TIN Columns", "Yes — detects labeled TINs, masked patterns, and 9-digit SSN/EIN/TIN table columns consistently", "No — manual box drawing misses duplicate values across cells, headers, and metadata"),
            ("Compliance Profiles", "Built-in deterministic `strict`, `hipaa`, and `tax_1099` profiles (`airgap-engine/redactor.py`)", "None — relies entirely on manual human visual inspection"),
            ("Audit Log / Custody Proof", "Zero-PII `RedactionAudit` JSON (`profile`, `total_redactions`, `by_type`) + `container_sha256` hash", "None — no repeatable verification log or entity count summary"),
            ("Legacy & Non-PDF File Coverage", "Native DOCX, XLSX, CSV, RTF, WPD, PST/MSG, EML, XPS, ODF, XER, MPP, VSDX, FIRE 1099", "Limited to manual markup on PDFs or print-to-PDF workarounds"),
            ("Zero-Upload Local Processing", "Yes — 0 outbound bytes in Playground, offline Studio, or `--network=none` Airgap container", "Local if done offline, but often paired with risky free online PDF editors"),
            ("Pricing", "MIT Open Core $0 · Studio $29/$79 one-time · Cloud API $0–$199/mo · Airgap VPC $12k–$25k/yr", "No direct license fee, but high labor cost and severe FOIA / privilege breach liability"),
        ],
        "architecture_note": "Never rely on black highlighters, shape overlays, or print-to-PDF workarounds for FOIA, PACER, or privilege review. Use VergeDocs to extract and deterministically strip PII/PHI/TINs from structured documents, tables, and legacy legal archives locally, and pair with a dedicated PDF pixel-burn redactor whenever you must distribute a visual scanned-page PDF.",
        "code_snippet": """# Deterministic data-layer redaction via local VergeDocs Airgap container (zero cloud egress)
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@court_exhibit_archive.rtf" \\
  -F "redact=strict"

# Response includes sanitized markdown/tables/metadata + zero-PII audit summary:
# {
#   "redaction": {
#     "profile": "strict",
#     "total_redactions": 9,
#     "by_type": {"DOB": 1, "EMAIL": 3, "PHONE": 2, "SSN": 3}
#   },
#   "metadata": {"container_sha256": "...", "custody_hash_algorithm": "sha256"}
# }""",
        "faqs": [
            (
                "Why does drawing a black rectangle over PDF text fail FOIA and court filings?",
                "PDF files store visual vector shapes and character text streams in separate layers. Drawing a black box only adds a visual overlay while leaving the original text objects, annotations, and metadata intact so anyone can copy-paste, search, or extract the hidden characters with tools like `pdftotext`.",
            ),
            (
                "Does VergeDocs send privileged documents to a cloud server during redaction?",
                "No. The VergeDocs Playground (`/playground/`) executes the deterministic redaction engine entirely in your browser with zero outbound file bytes, VergeDocs Studio runs 100% offline on your workstation ($29 Solo / $79 Team one-time), and VergeDocs Airgap (`vergedocs/airgap`) runs inside your private VPC with `--network=none` support.",
            ),
            (
                "How does VergeDocs preserve document readability after redacting PII?",
                "Instead of corrupting table layouts or deleting sentences, `airgap-engine/redactor.py` assigns consistent indexed placeholders such as `[SSN_1]`, `[EMAIL_1]`, `[PHONE_1]`, and `[MRN_1]` across Markdown, structured tables, and metadata. Identical values map to the same placeholder index within a document while zero raw sensitive values appear in the output or audit counts.",
            ),
            (
                "What if I need to visually burn out pixels on a scanned image PDF?",
                "VergeDocs focuses on deterministic extraction and data-layer redaction of structured text, tables, metadata, and legacy formats (`.rtf`, `.wpd`, `.pst`, `.msg`, `.docx`, `.xlsx`, `.csv`, `.xps`, IRS FIRE 1099). For scanned image-based PDFs that must remain visual page images, pair VergeDocs with a dedicated PDF sanitizer that permanently rasterizes and burns out image regions — never manual black boxes.",
            ),
        ],
        "waitlist": {
            "slot": "suite-solo-stripe",
            "product": "VergeDocs Studio Solo",
            "label": "VergeDocs Studio",
            "price": "$29 Solo / $79 Team one-time",
            "note": "Free Pre-LLC Early Access alert — no payment or subscription created.",
            "button": "Request Early Access",
        },
        "primary_cta": ("Test Redaction in Playground", "/playground/"),
        "secondary_cta": ("Explore Airgap VPC ($12k–$25k/yr)", "/airgap/"),
        "related_links": [
            ("VergeDocs vs Adobe Acrobat Redact", "/compare/vergedocs-vs-adobe-acrobat-redact/"),
            ("Legal & eDiscovery Solution", "/solutions/legal-ediscovery/"),
            ("Parse Legacy RTF Court Filings", "/guides/parse-legacy-rtf-court-filings-python/"),
        ],
    },
    {
        "slug": "vergedocs-vs-cloud-pii-apis",
        "competitor": "Cloud PII APIs (AWS Macie / Presidio)",
        "category": "Metered Cloud Scanning vs Zero-Egress Deterministic Redaction",
        "title": "VergeDocs vs Cloud PII APIs (AWS Macie / Presidio) — Zero-Egress Redaction Comparison",
        "description": "Compare VergeDocs vs AWS Macie and hosted Microsoft Presidio for PII/HIPAA/Tax redaction: zero-egress Airgap VPC Docker, legacy enterprise format parsing, and flat predictable pricing.",
        "h1": "VergeDocs vs Cloud PII APIs: Zero-egress local & Airgap redaction vs metered cloud scanning.",
        "lead": "AWS Macie excels at continuous S3 bucket discovery across cloud data lakes, and Microsoft Presidio provides extensible ML/NER recognizers when you want to operate Python NLP services. VergeDocs is built for teams that need deterministic, zero-egress PII/HIPAA/Tax redaction (`airgap-engine/redactor.py`) paired directly with native legacy enterprise document extraction — in a browser Playground, offline desktop Studio, or single Airgap VPC container with flat predictable pricing.",
        "competitor_shines": [
            "AWS Macie: automated continuous scanning of large Amazon S3 estates with native IAM, Security Hub, and EventBridge integration inside AWS accounts.",
            "Microsoft Presidio: open-source Python framework with spaCy/transformer NER models for probabilistic detection of free-form person names, street addresses, and custom NLP entities.",
            "Cloud-native teams whose sensitive documents already reside inside AWS/Azure object storage and whose compliance policy permits cloud-hosted PII scanning.",
        ],
        "vergedocs_wins": [
            "True zero-egress execution: run the deterministic redactor in the zero-upload browser Playground (`/playground/`), offline Studio (`$29/$79` one-time), or `vergedocs/airgap` Docker (`--network=none`, offline Ed25519 key, 0 outbound bytes, 0 Hugging Face / ML weight downloads).",
            "Parse and redact in one deterministic RAM-only pass across 19 enterprise formats (`POST /v1/extract` with `redact=strict|hipaa|tax_1099`), covering `.pst`/`.msg`, `.mdb`/`.accdb`, `.xer`, `.mpp`, `.vsdx`, `.wpd`, `.pub`, `.xps`, `.ods`, `.docx`, `.xlsx`, `.csv`, and IRS FIRE 1099 before chunks ever reach an LLM or vector DB.",
            "Predictable pricing with zero per-GB or per-finding surprises: MIT Open Core CLI/MCP `$0`, Studio `$29 Solo / $79 Team` one-time, ephemeral RAM-only Cloud API `$0–$199/mo` (`100` to `60,000` parses/mo), and flat annual Airgap VPC `$12,000–$25,000/yr` for unlimited documents.",
        ],
        "table_rows": [
            ("Data Egress & Residency", "Zero egress in Playground, Studio, or Airgap VPC (`--network=none`); optional Cloud API is ephemeral RAM-only", "AWS Macie scans inside AWS regions; hosted Presidio requires operating cloud/cluster infrastructure"),
            ("Legacy Document Parsing Built In", "Yes — native deterministic extraction for 19 enterprise formats before redaction (`.pst`, `.mdb`, `.xer`, `.mpp`, `.vsdx`, `.wpd`, `.xps`, FIRE 1099)", "Text/S3 object focused — requires separate parsers for binary schedules, Visio, Outlook PST, Access, or FIRE 1099"),
            ("Detection Engine", "100% deterministic regex + Luhn + structured TIN-column rules (`strict`, `hipaa`, `tax_1099`) — zero ML weights or GPU required", "AWS managed identifiers + ML (Macie); regex + spaCy/transformer NER models (Presidio)"),
            ("Free-Form Person Name NER", "Focused on high-precision structured identifiers (`SSN`, `EIN`, `TIN`, `EMAIL`, `PHONE`, `CC`, `DOB`, `MRN`, `IP`)", "Strong probabilistic NER for unstructured person/location names (Presidio / cloud NLP)"),
            ("Output Contract & Audit", "Indexed placeholders (`[SSN_1]`, `[MRN_1]`) across Markdown, tables & metadata + zero-PII `RedactionAudit` JSON + Prometheus counter", "Cloud Security Hub findings (Macie) or custom Python anonymizer output (Presidio)"),
            ("Air-Gapped / Offline Deployment", "Single `--read-only` Docker container + offline Ed25519 token + 27-component CycloneDX 1.5 SBOM", "Macie requires AWS cloud connectivity; self-hosted Presidio requires bundling NLP model weights offline"),
            ("Pricing Predictability", "Open Core $0 · Studio $29/$79 one-time · Cloud API $0–$199/mo · Airgap VPC $12k–$25k/yr flat", "Per-GB scanned + per-bucket metering (AWS Macie; confirm current AWS pricing) or self-hosted compute + engineering maintenance (Presidio)"),
        ],
        "architecture_note": "If you are auditing petabytes of existing S3 buckets inside AWS, AWS Macie is built for that job. If you need to parse legacy enterprise files and deterministically strip SSNs, TINs, MRNs, emails, phone numbers, and Luhn-valid cards inside a zero-egress VPC before RAG ingestion — without GPU/ML weight sprawl or per-GB cloud bills — deploy VergeDocs Airgap.",
        "code_snippet": """# Single-pass parse + deterministic PII redaction + RAG chunking in VergeDocs Airgap
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@patient_intake_export.ods" \\
  -F "redact=hipaa" \\
  -F "chunk_max_tokens=512"

# Prometheus telemetry exposes zero-PII redaction counters at GET /metrics:
# vergedocs_airgap_redactions_total{type="DOB"} 12
# vergedocs_airgap_redactions_total{type="MRN"} 12
# vergedocs_airgap_redactions_total{type="SSN"} 9""",
        "faqs": [
            (
                "How does VergeDocs redaction differ from Microsoft Presidio?",
                "Microsoft Presidio uses NLP and spaCy/transformer NER models to detect unstructured entities like free-form person names, which requires bundling ML weights and tuning false positives. VergeDocs (`airgap-engine/redactor.py`) uses 100% deterministic, zero-ML-weight rules for structured identifiers (`SSN`, `EIN`, `TIN`, `EMAIL`, `PHONE`, Luhn-validated `CC`, `DOB`, `MRN`, `IP`) plus structured 9-digit TIN table columns, running directly inline with native parsing for 19 enterprise file formats.",
            ),
            (
                "Can VergeDocs Airgap run in a completely disconnected VPC or GovCloud enclave?",
                "Yes. `vergedocs/airgap` validates an offline Ed25519 signed license token locally using an embedded public key, contains zero ML weight downloads, ships a 27-component CycloneDX 1.5 SBOM (`/security/`), and runs under `--network=none` and `--read-only` with zero outbound network traffic.",
            ),
            (
                "What if we want a hosted API without running our own Docker container?",
                "VergeDocs Cloud API (`api.vergedocs.com`) offers Developer Free ($0/mo for 100 parses), Starter ($29/mo for 2,500 parses), Pro ($49/mo for 10,000 parses), and Team ($199/mo for 60,000 parses) with ephemeral RAM-only zero-retention processing. For strict data-residency or zero-egress mandates, choose VergeDocs Airgap ($12,000–$25,000/yr) or local Studio ($29/$79 one-time).",
            ),
            (
                "Can I test the exact VergeDocs redaction profiles before requesting an Airgap evaluation?",
                "Yes. Open `/playground/` in your browser, drop a sample document or click a built-in fixture, and toggle the `strict`, `hipaa`, or `tax_1099` redaction profile. The browser Playground runs the same deterministic placeholder and audit logic client-side with zero file uploads.",
            ),
        ],
        "waitlist": {
            "slot": "airgap-eval-request",
            "product": "VergeDocs Airgap VPC Evaluation",
            "label": "VergeDocs Airgap VPC",
            "price": "$12k–$25k/yr (Cloud API $0–$199/mo)",
            "note": "Request Pre-LLC Early Access or offline Ed25519 evaluation — free, no subscription created.",
            "button": "Request Early Access",
        },
        "primary_cta": ("Explore Airgap VPC Docker", "/airgap/"),
        "secondary_cta": ("Try Browser Redaction Playground", "/playground/"),
        "related_links": [
            ("VergeDocs Trust Center & SBOM", "/security/"),
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
            ("VergeDocs vs Adobe Acrobat Redact", "/compare/vergedocs-vs-adobe-acrobat-redact/"),
        ],
    },
]
