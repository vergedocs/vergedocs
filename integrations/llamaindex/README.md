# VergeDocs for LlamaIndex

Drop-in LlamaIndex `BaseReader` for legacy enterprise files that general PDF parsers drop or corrupt — Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument (`.ods`/`.odt`/`.odp`), RTF, `.eml`/`.mbox`, XPS, plus `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst` via **VergeDocs Airgap** or **VergeDocs Cloud API**.

- **Zero mandatory dependencies** — returns native `llama_index.core.schema.Document` instances when `llama-index-core` is installed, or a clean duck-typed `@dataclass Document(text, metadata, doc_id)` fallback with `.id_` and `.get_content()`.
- **Two indexing modes** — `mode="chunks"` (default, 1 Document per deterministic section-aware chunk) or `mode="single"` (1 Document containing the full extracted Markdown).
- **`SimpleDirectoryReader` ready** — register directly in `file_extractor` for seamless folder ingestion.

## 3-Line Quickstart

```bash
pip install vergedocs
```

```python
from vergedocs_reader import VergeDocsReader

docs = VergeDocsReader().load_data("network_architecture.vsdx")
print(len(docs), docs[0].doc_id, docs[0].metadata["section"])
```

## Single-Document Mode & `extra_info`

```python
from vergedocs_reader import VergeDocsReader

reader = VergeDocsReader(mode="single", chunk_size=1500)
docs = reader.load_data(
    "irs_fire_1099.txt",
    extra_info={"department": "tax_ops", "tax_year": 2026},
)
```

## Drop-In `SimpleDirectoryReader` Usage

```python
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from vergedocs_reader import VergeDocsReader

vd_reader = VergeDocsReader(mode="chunks")

documents = SimpleDirectoryReader(
    input_dir="./enterprise_docs",
    file_extractor={
        ".xer": vd_reader,
        ".vsdx": vd_reader,
        ".ods": vd_reader,
        ".odt": vd_reader,
        ".odp": vd_reader,
        ".rtf": vd_reader,
        ".xps": vd_reader,
    },
).load_data()

index = VectorStoreIndex.from_documents(documents)
```

## Self-Hosted VergeDocs Airgap / Cloud API

```bash
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
```

```python
from vergedocs_reader import VergeDocsReader

reader = VergeDocsReader(api_url="http://localhost:8080")
docs = reader.load_data("project_plan.mpp")
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
