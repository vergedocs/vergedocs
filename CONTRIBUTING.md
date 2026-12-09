# Contributing to VergeDocs

Thank you for your interest in contributing to VergeDocs. We welcome contributions to the MIT-licensed open-core packages (`packages/python/`, `packages/node/`) and the public synthetic benchmark suite (`benchmarks/`).

---

## Core Engineering Principles

Every parser, utility, and benchmark fixture in VergeDocs Open Core must satisfy five invariants:

1. **Zero External Runtime Dependencies:**
   - Python open-core (`packages/python/`) uses **Python 3.10+ standard library only** (`dependencies = []` in `pyproject.toml`).
   - Node.js open-core (`packages/node/`) uses **Node.js 18+ built-ins only** (no npm runtime dependencies).
2. **Strict In-Memory Execution & Zero Retention:**
   - Parse from `bytes` / `io.BytesIO` (Python) or `Buffer` / `Uint8Array` (Node). Never write uploaded documents to temporary files, caches, or logs.
3. **Deterministic Output:**
   - Identical input bytes must produce byte-for-byte identical `markdown`, `tables`, `metadata`, and `chunks` across platforms and Python/Node runs. Avoid nondeterministic dict/set ordering or wall-clock timestamps inside extracted content.
4. **Defensive Parsing on Untrusted Inputs:**
   - Guard against malformed archives, zip bombs, deeply nested XML, truncated binary streams, invalid character encodings, and control-character injection. Raise typed `ExtractionError` / `UnsupportedFormatError` with clear error codes rather than unhandled tracebacks.
5. **100% Synthetic, Zero-PII Test Data:**
   - Never commit real customer schedules, emails, legal briefs, or taxpayer filings. Every fixture in `benchmarks/corpus/` and `tests/` must be procedurally generated with fictional entities and dummy identifiers (e.g., TINs `000000001`–`000000125`).

---

## Adding a Deterministic Format Parser

### 1. Implement the Extractor

- **Python (`packages/python/vergedocs/extractors.py`):**
  - Implement a pure in-memory extractor returning the standard normalized payload:
    - `format`: canonical short identifier (e.g., `"xer"`, `"vsdx"`, `"ods"`)
    - `markdown`: clean, section-structured RAG-ready Markdown
    - `tables`: list of structured `{name, columns, rows}` objects
    - `metadata`: typed summary metrics (counts, headers, control totals)
    - `chunks`: deterministic section-aware chunks built via `build_chunks(markdown, chunk_size=...)`
  - Register file extensions and magic-byte / signature detection in the format dispatch table and format catalog.
- **Node.js (`packages/node/src/extractors.js`):**
  - For text/binary formats that can be parsed cleanly in zero-dependency JavaScript, add a matching extractor and register it in `packages/node/src/index.js` and `packages/node/src/mcp.js`.

### 2. Add Unit Tests

- **Python:** Add positive, edge-case, and malformed-input tests in `packages/python/tests/test_vergedocs_pkg.py`.
- **Node.js:** Add corresponding tests in `packages/node/test/vergedocs.test.js`.
- Verify both CLI (`vergedocs extract`, `vergedocs formats`) and stdio MCP (`extract_document`, `list_formats`) paths handle the new format cleanly.

### 3. Add a Synthetic Benchmark Fixture & Structural Invariants

We measure both **speed (p50/p95 ms)** and **structural completeness (invariants)** so parsers cannot trade fidelity for throughput:

1. Add a deterministic fixture generator to [`benchmarks/generate_corpus.py`](benchmarks/generate_corpus.py) using fixed seeds, fictional names, and deterministic timestamps, and record expected ground-truth counts in `benchmarks/corpus/manifest.json`.
2. Add structural invariant assertions (e.g., exact WBS/task/connector/row/tie-out counts) to [`benchmarks/run_benchmark.py`](benchmarks/run_benchmark.py).
3. Regenerate and verify `100%` structural invariants locally:

```bash
cd benchmarks
python generate_corpus.py
python run_benchmark.py
```

---

## Running the Local Test Suites

Run all relevant suites before opening a pull request:

```bash
# Python Open-Core SDK, CLI & MCP server
cd packages/python && python -m pytest -v

# Node.js Open-Core SDK, CLI & MCP server
cd packages/node && npm test

# Public Benchmark Suite (regenerate corpus + verify invariants)
cd benchmarks && python generate_corpus.py && python run_benchmark.py
```

If you have access to commercial module development:

```bash
# Airgap VPC Engine
cd airgap-engine && python -m pytest -v

# Local Viewer Suite
cd suite && python -m pytest -v
```

---

## Pull Request Checklist

- [ ] Zero new external runtime dependencies added to `packages/python/` or `packages/node/`
- [ ] All parsing executes strictly in memory with no disk temp files or payload logging
- [ ] Unit tests cover valid files, encoding edge cases, and corrupted/truncated inputs
- [ ] New format PRs include a deterministic synthetic fixture and structural invariants in `benchmarks/`
- [ ] All test suites pass cleanly locally
- [ ] No real PII, secrets, credentials, or proprietary customer files included anywhere in the diff

---

## Licensing of Contributions

By submitting a pull request to open-core directories (`packages/python/`, `packages/node/`, `benchmarks/`, or top-level documentation), you agree that your contributions will be licensed under the **MIT License** in [`LICENSE`](LICENSE).

Questions or design proposals? Open a GitHub issue or reach out to [`dev@vergedocs.com`](mailto:dev@vergedocs.com).
