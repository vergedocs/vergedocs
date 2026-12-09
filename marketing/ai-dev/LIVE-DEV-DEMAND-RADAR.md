# Live Developer Demand Radar — Legacy Binary Document Extraction for AI & RAG

**Prepared for:** VergeDocs (`https://vergedocs.com` · `https://api.vergedocs.com`) — Operated by **Taurus Silver LLC**  
**Research Date:** December 8, 2026  
**Scope:** Real developer pain points, buyer phrasing, and competitor gaps across Reddit (`r/LangChain`, `r/LocalLLaMA`, `r/RAG`, `r/MCP`, `r/ClaudeAI`, `r/n8n`, `r/Office365`), Hacker News, and GitHub Issues (`microsoft/markitdown`, `docling-project/docling`, `unstructured`, `mpxj`).

---

## Executive Summary: Where General AI Parsers Break

Every modern RAG & AI document tool (**Unstructured**, **LlamaParse**, **Docling**, **MarkItDown**) is built PDF-first / modern-OOXML-first. The moment an enterprise customer uploads a real-world legacy binary file—`.mpp`, `.pub`, `.mdb`, `.accdb`, `.xer`, `.vsd`/`.vsdx`, `.wpd`, `.msg`/`.pst`, `.sas7bdat`—developers hit `UnsupportedFormatException`, 400 MB JVM Docker bloat, broken Linux ODBC drivers, or silent LibreOffice failures.

**VergeDocs** wins by positioning **not** as "yet another PDF OCR API," but as **the deterministic, zero-retention parser for the 58 legacy binary formats your existing RAG stack refuses to touch**—available via `api.vergedocs.com` or self-hosted **VergeDocs Airgap** (`docker run vergedocs/airgap`).

---

## 12 Verified Developer Pain Points & Live Discussions

| # | Source / Community | Format(s) | Exact Developer Pain & Buyer Phrasing | Competitor Gap | VergeDocs Winning Angle |
|---|---|---|---|---|---|
| 1 | GitHub `microsoft/markitdown` (Issue #171, Discussion #1566) | `.vsd`, `.vsdx` | Raises `UnsupportedFormatException`; developers begging for native Visio shape text & connector extraction without exporting to SVG/PDF manually. | MarkItDown / Docling lack native Visio shape & connector parsing. | `POST https://api.vergedocs.com/v1/extract` returns clean page-by-page Markdown + graph edges + SVG/PDF via `/v1/convert`. |
| 2 | GitHub `docling-project/docling` (Discussion #2220) | `.pub`, `.vsd`, legacy `.doc` | Legacy binary extensions skipped during file discovery or throw unsupported format errors; maintainers redirect to external converters. | Docling focuses on PDF/DOCX/PPTX/HTML; won't maintain 1990s–2010s binary OLE2 parsers. | Single HTTPS endpoint covering all 58 legacy binary formats with zero local dependencies. |
| 3 | Python / Docker / `mpxj` ecosystem (PyPI & GitHub) | `.mpp`, `.mpt` | "Managing a JVM inside lightweight Docker containers bloats image sizes (300–600 MB)" and "JPype segfaults across `linux/amd64` vs `linux/arm64` (Apple Silicon)." | MPXJ requires Java + JPype; zero pure-Python binary `.mpp` parser exists. | Zero-dep `pip install vergedocs` / `npm install vergedocs` — 0 MB JVM, deterministic sub-second response. |
| 4 | Construction Tech & RAG devs (`mpxj` / Primavera `.xer`) | `.xer` | "XER files lack a rigid published schema; custom parsers break on minor Primavera updates," and flattening WBS/predecessors destroys Critical Path Method context in RAG. | General RAG chunkers destroy WBS/TASK/TASKPRED relational structure. | Prioritized `PROJECT`, `PROJWBS`, `TASK`, `TASKPRED`, `RSRC` Markdown tables + JSON. |
| 5 | Linux / Docker / StackOverflow (`mdbtools`, `pyodbc`, `UCanAccess`) | `.mdb`, `.accdb` | "`mdbtools` on Linux runs into locale issues, missing dependencies, and 64-bit ODBC incompatibility; `UCanAccess` re-introduces JVM complexity." | Unstructured / LlamaParse cannot parse relational Access DBs natively. | Schema-preserving JSON & Markdown tables + `?table=Name` filter with zero ODBC/JVM. |
| 6 | Reddit `r/Office365` & Hacker News (Oct 2026 Publisher Retirement) | `.pub` | M365 retired Publisher **Oct 1, 2026** (perpetual lost support **Oct 13, 2026**). Microsoft's `Convert-PubFileToPDF.ps1` **requires desktop Publisher still installed**. | Random free web converters rejected due to privacy fears (school directories, internal rosters). | Zero-retention API + **VergeDocs Airgap** VPC Docker + offline desktop bulk converter. |
| 7 | Dev.to / Sysadmin batch migration threads | `.pub` | "LibreOffice headless batch scripts checking only `exit code 0` yield silent failures—empty PDFs or broken layouts on malformed OLE2 `.pub` files." | Headless LibreOffice is brittle, heavy, and silently truncates bad layouts. | Deterministic OLE2 validation + explicit HTTP 422 with quota rollback on corrupt inputs. |
| 8 | Reddit `r/LangChain` & `r/RAG` | `.msg`, `.pst` | Standard document loaders choke on nested `.msg` properties, inline attachments, and disclaimer clutter that pollutes RAG vector embeddings. | Cloud M365 connectors only touch live mailboxes, ignoring offline `.msg`/`.pst` legal archives. | Clean header/body/attachment JSON & Markdown extraction with zero local Outlook dependency. |
| 9 | Reddit `r/n8n` (Code Node workarounds) | `.mdb`, `.pub`, `.mpp`, legacy exports | Engineers write fragile JavaScript/Python Code Nodes inside n8n just to unpack legacy binary files before sending them to OpenAI/Slack/Drive. | No native n8n nodes for legacy binary formats. | 9 ready-to-import n8n workflow JSONs + 1 HTTP Request node (`api.vergedocs.com/v1/extract` or `/v1/convert`). |
| 10 | Reddit `r/MCP` & `r/ClaudeAI` | `.mdb`, `.msg`, `.mpp`, `.xer` | Developers want tightly scoped, read-only MCP tools that return capped, token-safe tables instead of dumping 50k rows into Claude's context window. | No standard MCP server handles 58 legacy binary formats with row caps. | `npx -y vergedocs mcp` with `max_table_rows` cap, `table` filter, and `convert_file`. |
| 11 | LegalTech & eDiscovery RAG threads (`r/LocalLLaMA`, `r/LangChain`) | `.wpd`, `.rtf`, `.xps` | Decades of WordPerfect pleadings and print-to-XPS court records fail in modern PDF-only RAG pipelines; strict privilege requires zero data retention. | Cloud OCR APIs retain logs or lack native `.wpd`/`.xps` support. | Strict zero-retention in-memory processing + **VergeDocs Airgap** (`docker run vergedocs/airgap`) for privileged data. |
| 12 | Research & SaaS backend devs | `.sas7bdat`, `.sav`, `.dta`, `.pages`, `.numbers`, `.key` | Linux web apps & AI pipelines reject customer-uploaded Apple iWork files (`.pages`/`.numbers`/`.key`) and require expensive SAS/SPSS seats for `.sas7bdat`/`.sav`. | Requires macOS build farms or proprietary statistical software licenses. | Native Linux server-side extraction to Markdown, JSON, CSV, and XLSX on one API key. |

---

## Core Messaging Takeaways for VergeDocs

1. **Lead with the exact failure mode, not vague AI hype:** *"Stop bundling a 400 MB JVM (`mpxj`), fighting Linux `mdbtools`, or hitting `UnsupportedFormatException` in MarkItDown/Docling."*
2. **Sell as a complement, not a rip-and-replace:** *"Keep your existing PDF/DOCX loader. Route `.mpp`, `.pub`, `.mdb`, `.xer`, `.vsdx`, `.wpd`, `.msg`, `.sas7bdat`, and `.pages` to VergeDocs."*
3. **Zero-retention + VergeDocs Airgap is a conversion multiplier:** Legal, construction, school-district, and healthcare buyers explicitly reject sketchy free web converters—lead with *"Zero disk retention; air-gapped Docker container (`docker run vergedocs/airgap`) available."*
4. **Capitalize on the Oct 2026 Publisher Retirement wave right now:** Organizations are actively locked out of `.pub` files *today* and Microsoft's PowerShell script fails without Publisher installed.
