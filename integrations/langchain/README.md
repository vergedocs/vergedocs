# VergeDocs for LangChain

Drop-in LangChain document loader for the legacy enterprise formats that break standard RAG loaders — Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument (`.ods`/`.odt`/`.odp`), RTF, `.eml`/`.mbox`, XPS, plus `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst` via **VergeDocs Airgap** or **VergeDocs Cloud API**.

- **Zero mandatory dependencies** — uses `langchain_core.documents.Document` automatically when installed, or falls back cleanly to a duck-typed `@dataclass Document(page_content, metadata)`.
- **Deterministic section-aware chunking** — preserves Markdown tables, WBS hierarchies, Visio graph edges, and IRS 1099 control totals without LLM OCR calls.
- **Local-first or Airgap VPC** — runs 100% offline with `pip install vergedocs`, or routes to your self-hosted `docker run vergedocs/airgap` container over HTTP.

## 3-Line Quickstart

```bash
pip install vergedocs
```

```python
from vergedocs_loader import VergeDocsLoader

docs = VergeDocsLoader("construction_schedule.xer").load()
print(len(docs), docs[0].metadata["section"], docs[0].page_content[:120])
```

## Streaming / Lazy Loading & Multi-File Ingestion

```python
from vergedocs_loader import VergeDocsLoader

loader = VergeDocsLoader(
    ["construction_schedule.xer", "network_architecture.vsdx", "irs_fire_1099.txt"],
    mode="chunks",     # "chunks" (default) or "single" for full-document Markdown
    chunk_size=1500,   # target section-aware chunk size in characters
)

for doc in loader.lazy_load():
    print(doc.metadata["filename"], doc.metadata["chunk_id"], doc.metadata["format"])
```

## Self-Hosted VergeDocs Airgap (Zero-Egress VPC)

Point `VergeDocsLoader` at your local or VPC `vergedocs/airgap` container (or set `VERGEDOCS_URL=http://localhost:8080`) to extract all 19 enterprise formats including `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst`:

```bash
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
```

```python
from vergedocs_loader import VergeDocsLoader

docs = VergeDocsLoader(
    "master_schedule.mpp",
    api_url="http://localhost:8080",
).load()
```

For VergeDocs Cloud API, pass `api_key="vd_live_..."` (or set `VERGEDOCS_API_KEY`):

```python
docs = VergeDocsLoader("archive.pst", api_key="vd_live_...").load()
```

## Metadata Attached to Each Document

| Field | Description |
|---|---|
| `source` | Original file path |
| `filename` | Basename of the file |
| `format` | Canonical detected format (`xer`, `vsdx`, `fire`, `ods`, `mpp`, etc.) |
| `media_type` | MIME type |
| `engine` | Extraction engine identifier |
| `chunk_id` / `chunk_index` | Deterministic chunk ID (`chunk_0001`, ...) and 0-based index (`mode="chunks"`) |
| `section` | Nearest Markdown heading for the chunk (`mode="chunks"`) |
| `table_count` / `chunk_count` | Number of extracted structured tables and chunks |
| `document_metadata` | Structured format-specific metadata (e.g. `task_count`, `connector_count`, `payee_count`) |

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
