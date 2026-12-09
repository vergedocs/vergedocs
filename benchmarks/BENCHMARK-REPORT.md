# VergeDocs Public Parser Accuracy & Latency Benchmark Report

**Published by:** VergeDocs (`vergedocs.com` · `api.vergedocs.com` · `docker run vergedocs/airgap`)  
**Measured On:** `2026-12-09 16:58:02 UTC` · Python `3.12.6` · `Windows 10 (AMD64)`  
**Methodology:** 5 warmup runs + 50 timed in-memory iterations per fixture on the deterministic synthetic enterprise corpus (`./corpus/`).  
**Engine Target:** `airgap-engine/extractors.py`

> **Disclosure:** All latency and completeness numbers below are **directly measured locally** on our open, deterministic synthetic enterprise corpus (`generate_corpus.py`). Competitor parsing latencies are **intentionally omitted** because general PDF-first parsers do not natively support most legacy binary formats shown in the coverage matrix below.

---

## 1. Executive Summary (Measured on Synthetic Enterprise Corpus)

- **Fixtures Verified:** `6 / 6` enterprise formats
- **Structural Invariants Preserved:** `22 / 22` (`100.0%`)
- **Median p50 Parse Latency:** `7.003 ms`
- **Worst-Case p95 Parse Latency:** `33.251 ms`
- **External Binary / JVM / ODBC Dependencies:** `0`

---

## 2. Measured Latency & Structural Completeness

| Fixture | Format | Input Size | Engine | p50 (ms) | p95 (ms) | Mean (ms) | Throughput | Completeness | Preserved Structure |
|---|---|---:|---|---:|---:|---:|---:|:---:|---|
| `construction_schedule.xer` | Primavera P6 (.xer) | 13,370 B | `airgap-engine/extractors.py` | **16.232** | 33.251 | 18.190 | 0.7 MB/s | **5/5 (100.0%)** | 8 WBS, 60 tasks, 65 predecessors, 10 resources |
| `network_architecture.vsdx` | Microsoft Visio (.vsdx) | 4,028 B | `airgap-engine/extractors.py` | **7.265** | 10.752 | 7.775 | 0.5 MB/s | **3/3 (100.0%)** | 2 pages, 18 nodes, 20 graph connectors |
| `financial_ledger.ods` | OpenDocument Calc (.ods) | 3,954 B | `airgap-engine/extractors.py` | **12.008** | 17.725 | 12.628 | 0.3 MB/s | **3/3 (100.0%)** | 3 sheets, 75 rows, 488 typed cells |
| `legal_brief.rtf` | Rich Text Legal Brief (.rtf) | 5,128 B | `airgap-engine/extractors.py` | **6.742** | 7.712 | 6.377 | 0.8 MB/s | **3/3 (100.0%)** | 6 sections, 6-row exhibit table, CP1252/§ escapes |
| `irs_fire_1099.txt` | IRS FIRE Pub 1220 (.txt) | 21,808 B | `airgap-engine/extractors.py` | **5.895** | 9.040 | 6.346 | 3.3 MB/s | **5/5 (100.0%)** | 29×750B records, 25 payees, $201,509.00 tie-out |
| `ediscovery_thread.eml` | RFC 5322 eDiscovery (.eml) | 5,311 B | `airgap-engine/extractors.py` | **6.090** | 8.902 | 6.523 | 0.8 MB/s | **3/3 (100.0%)** | 7 headers, 3 thread turns, 2 MIME attachments |

### Structural Audit Breakdown

- **`construction_schedule.xer`** (`11,623` B Markdown output): PASS WBS Nodes: 8/8 · PASS Tasks Extracted: 60/60 · PASS Predecessors: 65/65 · PASS Resources (RSRC): 10/10 · PASS Critical Schedule Data: Tasks & WBS intact
- **`network_architecture.vsdx`** (`6,706` B Markdown output): PASS Pages: 2/2 · PASS Shapes & Labeled Nodes: 38/38 shapes · PASS Graph Connectors: 20/20
- **`financial_ledger.ods`** (`9,155` B Markdown output): PASS Sheets: 3/3 · PASS Rows: 75/75 · PASS Typed Cells: 488/488
- **`legal_brief.rtf`** (`3,903` B Markdown output): PASS Legal Sections: 6/6 · PASS Exhibit Table Rows: 6/6 · PASS Section Symbol (§): CP1252/§ decoded
- **`irs_fire_1099.txt`** (`5,095` B Markdown output): PASS 750-Byte Fixed Width: 0 length warnings · PASS Payee B-Records: 25/25 · PASS Box 1 Control Tie-Out: $201,509.00 · PASS T/A/B/C/F Record Match: Payer & Payee counts match · PASS Leading-Zero ZIPs: 02108, 07030 preserved
- **`ediscovery_thread.eml`** (`2,296` B Markdown output): PASS RFC 5322 Headers: 6 core headers extracted · PASS Multi-Turn Thread: 3/3 thread messages preserved · PASS MIME Attachments: 2/2 with SHA-256

---

## 3. Enterprise Dark-Format Coverage Matrix (Factual Native Support)

Comparison of documented native parsing support for legacy/proprietary binary enterprise formats across **VergeDocs**, **Microsoft MarkItDown**, **IBM Docling**, **Unstructured**, and **LlamaParse**. *(No competitor latencies are fabricated or estimated.)*

| Format | Enterprise Domain | VergeDocs | Microsoft MarkItDown | IBM Docling | Unstructured | LlamaParse |
|---|---|---|---|---|---|---|
| `.mpp / .mpt` | Microsoft Project Schedules | **Native (WBS, Tasks, Float, Critical Path)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `.pub` | Microsoft Publisher Archives | **Native (Text, Layout, PDF/DOCX/IDML)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `.mdb / .accdb` | Microsoft Access Databases | **Native (Schemas & Tables, Zero ODBC/JVM)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `.xer` | Oracle Primavera P6 Schedules | **Native (PROJECT/WBS/TASK/TASKPRED/RSRC)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `.wpd` | Corel WordPerfect Pleadings | **Native (Multi-section Text & Formatting)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `.vsd / .vsdx` | Microsoft Visio Diagrams | **Native (Pages, Nodes & Graph Connectors)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `.pst / .msg` | Outlook Archives & Messages | **Native (Both .pst & .msg + Attachments)** | .msg only (no .pst) | Unsupported | .msg only (no .pst) | Unsupported |
| `.ods` | OpenDocument Spreadsheets | **Native (Multi-sheet Typed Tables)** | Unsupported (XLSX/XLS) | Unsupported (XLSX only) | Via LibreOffice | Supported (Cloud) |
| `.xps / .oxps` | Microsoft XPS Print Archives | **Native (Fixed-page Text & Layout)** | Unsupported | Unsupported | Unsupported | Unsupported |
| `IRS FIRE Pub 1220` | 750-Byte Fixed-Width 1099 | **Native (T/A/B/C/F + Control Tie-Out)** | Unsupported | Unsupported | Unsupported | Unsupported |

---

## 4. Reproduce Locally in 5 Seconds

```bash
python generate_corpus.py
python run_benchmark.py
```

All synthetic test fixtures use 100% fictional company names, zero-PII dummy TINs (`000000001`–`000000125`), and deterministic timestamps so every run is byte-for-byte reproducible.

---

*© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com*

---

## 5. 60-Fixture Real-World & Adversarial Corpus Benchmark

**Measured On:** `2026-12-09 16:58:03 UTC` · Corpus: `./corpus_60/` (`60` fixtures: `42` clean across all 19 formats + `.msg`, `18` adversarial)

- **Clean Multi-Format Accuracy:** `42 / 42` (`100.0%`)
- **Adversarial Zero-Crash / Graceful-Rejection Rate:** `18 / 18` (`100.0%`, `0` unhandled crashes)
- **Aggregate Latency:** `p50 = 0.499 ms` · `p95 = 4.555 ms` · `mean = 1.282 ms`
- **Peak RSS Memory Delta:** `2.148 MB` (`psutil`)
- **Leftover Temp Files:** `0`

### Adversarial Fixture Handling Summary

| Fixture | Category / Type | Expected | Actual | Error Code | p50 (ms) |
|---|---|---|---|---|---:|
| `43_adv_corrupt_header.mpp` | `mpp` | `reject_gracefully` | `rejected` | `parse_error` | 0.073 |
| `44_adv_corrupt_header.pub` | `pub` | `reject_gracefully` | `rejected` | `parse_error` | 0.046 |
| `45_adv_corrupt_header.mdb` | `mdb` | `reject_gracefully` | `rejected` | `parse_error` | 0.034 |
| `46_adv_truncated.accdb` | `accdb` | `reject_gracefully` | `rejected` | `parse_error` | 0.030 |
| `47_adv_corrupt_header.wpd` | `wpd` | `reject_gracefully` | `rejected` | `parse_error` | 0.038 |
| `48_adv_corrupt_header.pst` | `pst` | `reject_gracefully` | `rejected` | `parse_error` | 0.030 |
| `49_adv_encrypted.wpd` | `wpd` | `reject_gracefully` | `rejected` | `encrypted_document` | 0.052 |
| `50_adv_zip_bomb.vsdx.adv_bin` | `vsdx` | `reject_gracefully` | `rejected` | `zip_bomb_detected` | 0.072 |
| `51_adv_zip_too_many_entries.docx.adv_bin` | `docx` | `reject_gracefully` | `rejected` | `zip_too_many_entries` | 10.737 |
| `52_adv_zip_path_traversal.zip.adv_bin` | `zip_batch` | `reject_gracefully` | `rejected` | `path_traversal_detected` | 0.099 |
| `53_adv_malformed_ole2_fat.mpp` | `mpp` | `reject_gracefully` | `rejected` | `parse_error` | 0.088 |
| `54_adv_malformed_zip.docx.adv_bin` | `docx` | `reject_gracefully` | `rejected` | `invalid_archive` | 0.036 |
| `55_adv_malformed_xer.xer` | `xer` | `reject_gracefully` | `rejected` | `parse_error` | 0.025 |
| `56_adv_malformed_fire.fire` | `fire` | `reject_gracefully` | `rejected` | `parse_error` | 0.027 |
| `57_adv_malformed_rtf.rtf` | `rtf` | `reject_gracefully` | `rejected` | `parse_error` | 0.021 |
| `58_adv_deeply_nested_xml.docx` | `docx` | `safe_no_crash` | `ok` | `-` | 0.565 |
| `59_adv_invalid_utf8_unicode.csv` | `csv` | `safe_no_crash` | `ok` | `-` | 0.392 |
| `60_adv_truncated_ods.ods.adv_bin` | `ods` | `reject_gracefully` | `rejected` | `parse_error` | 0.056 |

*© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com*
