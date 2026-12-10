# Deterministic Extraction of Legacy Enterprise Documents Without Cloud Egress: Architecture & Benchmarks

Most RAG ingestion pipelines optimize for PDF, HTML, and modern Office Open XML (`.docx`, `.xlsx`). The moment an enterprise corpus contains **Primavera P6 schedules (`.xer`)**, **Microsoft Visio topologies (`.vsdx`)**, **IRS Pub. 1220 FIRE 1099 filings**, or **legacy OLE2 / Jet / WordPerfect binary containers (`.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`)**, general-purpose loaders either raise `UnsupportedFormatError`, shell out to headless LibreOffice or JVM subprocesses, or flatten multi-table relational semantics into unreadable prose.

This note documents the pure-Python, zero-external-binary parser design in VergeDocs (`airgap-engine/extractors.py` and `airgap-engine/ole2_parser.py`) and reports the exact latency, completeness, memory, and adversarial hardening measurements captured in `benchmarks/results.json` and `benchmarks/results_60.json`.

---

## 1. Zero-Egress Design Constraints

The extraction engine is built around four invariants for regulated environments (defense/ITAR, legal eDiscovery, tax, healthcare):

1. **Zero network egress (`--network none`):** No remote OCR endpoints, telemetry beacons, or runtime schema downloads.
2. **Zero external binaries (`shutil.which` disabled in benchmark verification):** No LibreOffice, Pandoc, JVM/MPXJ, `mdbtools`, or Windows COM automation.
3. **In-memory execution (`0` temp files):** Bytes enter via `io.BytesIO` or slices and never touch disk during parsing.
4. **Defensive bounds before decompression or traversal:** Zip bombs, entry floods, path traversal, cyclic FAT chains, and encrypted headers fail deterministically with structured `ExtractionError` codes.

---

## 2. Format-by-Format Engineering Breakdown

### 2.1 Primavera P6 `.xer` (Relational `%T`/`%F`/`%R` Streams)

Primavera P6 exports schedules as tab-delimited relational tables encoded inside a plain-text stream:

- `ERMHDR`: File-level version, export timestamp, and currency metadata.
- `%T\t<TABLE>`: Begins a table block (`PROJECT`, `PROJWBS`, `TASK`, `TASKPRED`, `RSRC`, etc.).
- `%F\t<col1>\t<col2>...`: Declares the positional column header vector for that table.
- `%R\t<val1>\t<val2>...`: Emits row records padded to `len(current_fields)`.
- `%E`: End-of-stream marker.

In `extract_xer`, the parser builds a lookup map `wbs_by_id` from `PROJWBS` and resolves each activity's full hierarchical path via `_wbs_path(wbs_id)` with a `seen` cycle-guard so cyclic parent references cannot hang. `TASKPRED` rows resolve numeric `pred_task_id` / `task_id` foreign keys back to human-readable `task_code` identifiers, preserving link type (`FS`, `SS`, `FF`, `SF`) and `lag_hr_cnt`, alongside `target_drtn_hr_cnt` and `total_float_hr_cnt`.

Output is emitted both as typed JSON tables (`PROJECT`, `PROJWBS`, `TASK`, `TASKPRED`) and Markdown tables ready for table-preserving RAG chunking (never splitting mid-row, repeating headers across continuation chunks).

### 2.2 Microsoft Visio `.vsdx` -> Directed Graph & Mermaid Synthesis

Visio `.vsdx` files are OPC ZIP packages (`visio/pages/pages.xml`, `visio/pages/_rels/pages.xml.rels`, and `visio/pages/pageN.xml`). Standard text scrapers concatenate `<Text>` elements in XML document order, losing which connector links which nodes.

`extract_vsdx` preserves the directed graph:

1. **Archive Hardening (`_open_zip`):** Before reading any XML payload, `_open_zip` inspects `ZipFile.infolist()` and rejects archives exceeding `2,000` entries (`zip_too_many_entries`), per-entry compression ratios above `150.0` for entries `> 64 KiB` (`zip_bomb_detected`), or total uncompressed size above `100 MiB` (`zip_bomb_detected`).
2. **Page Discovery:** Resolves `Page` elements in `visio/pages/pages.xml` through `pages.xml.rels` relationship IDs (falling back to numeric `visio/pages/page\d+.xml` ordering).
3. **Recursive Shape Walk (`_walk_shapes`):** Collects shape `ID`, `NameU`/`Name`, normalized `<Text>`, `PinX`/`PinY`, `ObjType` (`"2"` marks connectors), and nested `<Shapes>` `parent_id` hierarchy.
4. **Connector Resolution (`<Connect>`):** Reads `FromSheet` (connector shape ID), `ToSheet` (endpoint shape ID), and `FromCell` (`BeginX`/`EndX`) to bind directed `source -> target` pairs and optional edge labels.
5. **Mermaid `flowchart TD` Synthesis:** Emits deterministic `P{page}_S{shape}` node declarations and `src -->|"label"| dst` edges (wrapped in `subgraph P{n}["Page Name"]` for multi-page diagrams), embedded directly in Markdown and `metadata.mermaid_diagram`.

### 2.3 IRS Pub. 1220 FIRE 1099 (Fixed-Width 750-Byte Records + Default TIN Masking)

IRS FIRE files contain fixed-width **750-byte** positional records (`T` Transmitter, `A` Payer, `B` Payee, `C` End of Payer, `K` State Totals, `F` End of Transmission). Common RAG failures here include stripping leading zeros on ZIP codes (`02108`, `07030`), float rounding drift on dollar amounts, and leaking raw SSNs/EINs into vector embeddings.

`extract_fire` addresses all three deterministically:

- **Exact Positional Slicing & `Decimal` Arithmetic:** Amounts in `B` records (`rec[54 + idx*12 : ...]`) and `C`/`K` control totals (`rec[15 + idx*18 : ...]`) are parsed as integer cents via `_parse_cents` into `Decimal("0.01")`, eliminating floating-point drift during control tie-outs.
- **Record & Length Validation:** Flags lines whose length deviates from `748` or `750` bytes (`length_warnings`) and cross-checks `F`-record `declared_payers` / `declared_payees` against actual parsed `A` and `B` record counts.
- **Leading-Zero String Preservation:** Preserves string fields such as 5/9-digit ZIP codes (`02108`, `07030`) without numeric coercion.
- **Default TIN Masking (`unmask_tin=False`):** By default, `_mask_tin` masks all 9-digit TINs before Markdown or JSON emission — `**-***XXXX` for EIN (`tin_type == "1"`) and `***-**-XXXX` for SSN/ITIN — unless a caller explicitly sets `unmask_tin=True`.

### 2.4 Legacy Binary Containers (`ole2_parser.py`, `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`)

Older enterprise archives frequently use binary formats with no XML layer:

- **Pure-Python `[MS-CFB]` OLE2 Container Parser (`airgap-engine/ole2_parser.py`):** Validates the 8-byte signature (`D0 CF 11 E0 A1 B1 1A E1`), little-endian byte order (`0xFFFE`), and sector shifts (`sector_size = 1 << sector_shift`, `mini_sector_size = 1 << mini_sector_shift`). It reconstructs the DIFAT (109 inline header entries + chained DIFAT sectors), FAT, MiniFAT, and Root MiniStream, traverses directory red-black sibling trees (`left_sid`/`right_sid`/`child_sid`) with `visited_sids` cycle guards and `max_steps=131072` chain bounds, and parses `[MS-OLEPS]` `SummaryInformation` / `DocumentSummaryInformation` property sets.
  - **Microsoft Project (`.mpp`):** Identifies `MPP8`/`MPP9`/`MPP11`/`MPP12`/`MPP14` via `Props*` streams, prioritizes `TBkndTask`/`TBkndCons`/`VarData`/`FixedData` streams, and extracts WBS hierarchy, durations, and `FS`/`SS`/`FF`/`SF` predecessor links.
  - **Microsoft Publisher (`.pub`):** Prioritizes `Quill`/`CONTENTS` story streams and inventories `Escher`/`Envelope` layout streams.
- **WordPerfect (`.wpd`):** Validates `\xFFWPC` magic bytes, inspects the 16-bit `encryption_key` at offset `12` (failing immediately with `encrypted_document` HTTP `422` if non-zero), skips variable-length `0xC1..0xCF` and `0xD0+` formatting packets, and decodes `0xC0` extended character tuples (`CP1252` and WP typographic charset 4).
- **Microsoft Access (`.mdb` / `.accdb`):** Validates `Standard Jet DB\x00` / `Standard ACE DB\x00` headers, determines 2 KB vs. 4 KB page size, scans up to 4,096 pages classifying `tdef`, `data`, `index_intermediate`, `index_leaf`, and `usage_map` pages, and extracts schema/record runs without ODBC or `mdbtools`.

---

## 3. Verified Benchmark Results

All numbers below are taken directly from **`benchmarks/results.json`** (`2026-12-09 16:58:02 UTC`) and **`benchmarks/results_60.json`** (`2026-12-09 16:58:03 UTC`), executed on **Python `3.12.6` / `Windows 10 (AMD64)`** targeting `airgap-engine/extractors.py` with `extractors.shutil.which` mocked to `None` (verifying `0` external binaries).

### 3.1 Deep Structural Enterprise Corpus (`benchmarks/results.json`)

Methodology: **5 warmup runs + 50 timed in-memory iterations** per fixture.

- **Fixtures Verified:** `6 / 6`
- **Structural Invariants Preserved:** `22 / 22` (`100.0%`)
- **Median p50 Parse Latency:** `7.003 ms`
- **Worst-Case p95 Parse Latency:** `33.251 ms`

| Fixture | Format | Input Size | Output MD | p50 (ms) | p95 (ms) | Mean (ms) | Throughput | Invariants | Verified Structure |
|---|---|---:|---:|---:|---:|---:|---:|:---:|---|
| `construction_schedule.xer` | Primavera P6 (`.xer`) | 13,370 B | 11,623 B | **16.232** | 33.251 | 18.190 | 0.7 MB/s | **5/5** | 8 WBS, 60 tasks, 65 predecessors, 10 resources |
| `network_architecture.vsdx` | MS Visio (`.vsdx`) | 4,028 B | 6,706 B | **7.265** | 10.752 | 7.775 | 0.49 MB/s | **3/3** | 2 pages, 18 labeled nodes (38 shapes), 20 connectors |
| `financial_ledger.ods` | OpenDocument Calc (`.ods`) | 3,954 B | 9,155 B | **12.008** | 17.725 | 12.628 | 0.3 MB/s | **3/3** | 3 sheets, 75 rows, 488 typed cells |
| `legal_brief.rtf` | Rich Text (`.rtf`) | 5,128 B | 3,903 B | **6.742** | 7.712 | 6.377 | 0.77 MB/s | **3/3** | 6 sections, 6-row exhibit table, CP1252/`§` escapes |
| `irs_fire_1099.txt` | IRS FIRE Pub 1220 | 21,808 B | 5,095 B | **5.895** | 9.040 | 6.346 | 3.28 MB/s | **5/5** | 29×750B records, 25 payees, `$201,509.00` tie-out, ZIPs `02108`/`07030` |
| `ediscovery_thread.eml` | RFC 5322 (`.eml`) | 5,311 B | 2,296 B | **6.090** | 8.902 | 6.523 | 0.78 MB/s | **3/3** | 7 headers, 3 thread turns, 2 MIME attachments w/ SHA-256 |

### 3.2 60-Fixture Multi-Format & Adversarial Corpus (`benchmarks/results_60.json`)

Corpus: `60` total fixtures (`42` clean across all 19 supported formats + `.msg`; `18` adversarial/malformed).

- **Clean Multi-Format Accuracy:** `42 / 42` (`100.0%`)
- **Adversarial Zero-Crash / Graceful-Rejection Rate:** `18 / 18` (`100.0%`, `0` unhandled crashes)
- **Aggregate Latency:** `p50 = 0.499 ms` · `p95 = 4.555 ms` · `mean = 1.282 ms`
- **Peak RSS Memory Delta (`psutil`):** `2.148 MB`
- **Leftover Temp Files:** `0`

Selected clean binary & structured fixture latencies from `results_60.json`:

| Fixture | Format | Input Bytes | Chunks | p50 (ms) | p95 (ms) | Status |
|---|---|---:|---:|---:|---:|---|
| `01_schedule_substation.xer` | `xer` | 846 | 5 | 0.531 | 0.663 | `ok` |
| `02_schedule_northwind_40tasks.xer` | `xer` | 5,527 | 11 | 10.250 | 11.811 | `ok` |
| `04_topology_single.vsdx` | `vsdx` | 1,086 | 5 | 0.525 | 2.137 | `ok` |
| `14_fire_1099_nec.fire` | `fire` | 4,512 | 4 | 0.398 | 0.505 | `ok` |
| `28_substation_mpp14.mpp` | `mpp` | 3,584 | 5 | 0.794 | 2.696 | `ok` |
| `31_q4_bulletin.pub` | `pub` | 3,584 | 5 | 0.531 | 1.071 | `ok` |
| `33_assets_jet4.mdb` | `mdb` | 12,288 | 5 | 0.823 | 1.105 | `ok` |
| `35_compliance_ace12.accdb` | `accdb` | 12,288 | 5 | 1.017 | 1.394 | `ok` |
| `37_legal_filing_wp6.wpd` | `wpd` | 149 | 4 | 0.293 | 0.374 | `ok` |
| `39_ediscovery_unicode.pst` | `pst` | 1,054 | 6 | 1.689 | 1.875 | `ok` |

Adversarial fixtures (`18 / 18` handled cleanly without crashes):

| Fixture | Attack / Fault Class | Actual Status | Error Code | p50 (ms) |
|---|---|---|---|---:|
| `49_adv_encrypted.wpd` | Encrypted WordPerfect binary | `rejected` | `encrypted_document` | 0.052 |
| `50_adv_zip_bomb.vsdx.adv_bin` | High-ratio compressed Visio payload | `rejected` | `zip_bomb_detected` | 0.072 |
| `51_adv_zip_too_many_entries.docx.adv_bin` | Archive entry-count flood (`>2000`) | `rejected` | `zip_too_many_entries` | 10.737 |
| `52_adv_zip_path_traversal.zip.adv_bin` | `../` path traversal in batch ZIP | `rejected` | `path_traversal_detected` | 0.099 |
| `53_adv_malformed_ole2_fat.mpp` | Corrupted OLE2 FAT sector chain | `rejected` | `parse_error` | 0.088 |
| `54_adv_malformed_zip.docx.adv_bin` | Invalid ZIP container | `rejected` | `invalid_archive` | 0.036 |
| `55_adv_malformed_xer.xer` | Malformed Primavera XER stream | `rejected` | `parse_error` | 0.025 |
| `56_adv_malformed_fire.fire` | Malformed IRS FIRE stream | `rejected` | `parse_error` | 0.027 |
| `58_adv_deeply_nested_xml.docx` | Deeply nested XML elements | `ok` | `-` | 0.565 |
| `59_adv_invalid_utf8_unicode.csv` | Invalid UTF-8 byte sequences | `ok` | `-` | 0.392 |

---

## 4. Reproduce Locally

```bash
cd benchmarks
python generate_corpus.py
python run_benchmark.py
python generate_corpus_60.py
python run_corpus_60_benchmark.py
```

- **Zero-upload browser parser:** <https://vergedocs.com/playground/>
- **Full benchmark report:** <https://vergedocs.com/benchmarks/>
- **Source repository:** <https://github.com/vergedocs/vergedocs>

---

*© 2026 VergeDocs · <https://vergedocs.com> · <support@vergedocs.com>*
