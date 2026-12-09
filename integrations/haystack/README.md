# VergeDocs for Haystack v2

Haystack v2 `@component` converter (`VergeDocsConverter`) for deterministic ingestion of legacy enterprise documents — Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument (`.ods`/`.odt`/`.odp`), RTF, `.eml`/`.mbox`, XPS, plus `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst` via **VergeDocs Airgap** or **VergeDocs Cloud API**.

- **Zero mandatory dependencies** — uses `haystack.component` and `haystack.Document` when `haystack-ai` is installed, or runs standalone with a clean `@component` fallback.
- **Normalized Document dicts with provenance** — every emitted document carries `id`, `content`, and `meta` containing SHA-256 hash, byte size, `extraction_mode`, `extracted_at`, `chunk_id`, `section`, and `document_metadata`.
- **Pipeline-ready** — accepts file paths (`str | PathLike`) or `ByteStream` objects and returns `{"documents": [...]}`.

## 3-Line Quickstart

```bash
pip install vergedocs
```

```python
from vergedocs_converter import VergeDocsConverter

converter = VergeDocsConverter()
docs = converter.run(sources=["construction_schedule.xer"])["documents"]
print(len(docs), docs[0]["meta"]["provenance"]["sha256"], docs[0]["meta"]["section"])
```

## Haystack v2 Indexing Pipeline

```python
from haystack import Pipeline
from haystack.document_stores.in_memory import InMemoryDocumentStore
from haystack.components.writers import DocumentWriter
from vergedocs_converter import VergeDocsConverter

store = InMemoryDocumentStore()
pipe = Pipeline()
pipe.add_component("converter", VergeDocsConverter(as_documents=True))
pipe.add_component("writer", DocumentWriter(document_store=store))
pipe.connect("converter.documents", "writer.documents")

pipe.run({
    "converter": {
        "sources": ["network_architecture.vsdx", "irs_fire_1099.txt"],
        "meta": {"pipeline": "enterprise-rag"},
    }
})
```

## Self-Hosted VergeDocs Airgap (Zero-Egress VPC)

```bash
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
```

```python
from vergedocs_converter import VergeDocsConverter

converter = VergeDocsConverter(api_url="http://localhost:8080")
result = converter.run(sources=["master_schedule.mpp"])
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
