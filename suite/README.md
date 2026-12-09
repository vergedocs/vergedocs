# VergeDocs Suite

**Top-8 Commercial File Viewer Workbench** (`$79/yr` Solo · `$199/yr` 5-Seat Team)

VergeDocs Suite is a local, zero-retention commercial document viewer for inspecting legacy and proprietary enterprise files (`.mpp`, `.pub`, `.vsdx`, `.mdb`, `.pst/.msg`, `.xer`, `.wpd`, `.ods/.xps`, plus `.rtf`, `.eml`, and IRS FIRE `1099`) directly in the browser without uploading files to third-party clouds.

## Key Capabilities

- **Zero-Retention In-Memory Parsing:** Native parsers execute strictly in memory via the deterministic VergeDocs extraction core (`../airgap-engine/extractors.py`). Filenames and document payloads are never logged or written to disk.
- **Top-8 Commercial Formats Workbench:** Calm, canvas-first interface with format switcher pills, instant drag-and-drop, and 1-click loading for all 6 synthetic enterprise corpus samples.
- **3-Mode Preview & Export:** Switch cleanly between **Rendered Tables & Outline**, **RAG Markdown**, and **Structured JSON**, with a collapsible Metadata Inspector and 1-click Markdown / JSON exports.
- **Upgrade Path:** Need unattended batch APIs or air-gapped Docker VPC deployment? Upgrade to **VergeDocs Airgap** at [vergedocs.com](https://vergedocs.com).

## Quick Start

```bash
python server.py
```

Open `http://127.0.0.1:8085` in your browser.

### Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `VERGEDOCS_SUITE_HOST` | `127.0.0.1` | Local interface bind address |
| `VERGEDOCS_SUITE_PORT` | `8085` | Local HTTP port |
| `VERGEDOCS_SUITE_MAX_BYTES` | `26214400` | Maximum in-memory upload size in bytes (25 MiB) |

## API Endpoints

- `GET /` — VergeDocs Suite web workbench
- `GET /api/health` — Local server health and zero-retention posture
- `GET /api/formats` — Top-8 commercial format groups and live engine availability
- `GET /api/samples` — Built-in synthetic enterprise sample catalog
- `GET /api/samples/<id>` — In-memory preview of a built-in enterprise sample
- `POST /api/preview` — Preview an uploaded document (`multipart/form-data`, raw binary with `X-Filename`, or JSON `{"sample": "<id>"}`)

## Running Tests

```bash
python -m pytest -v
```

---

&copy; 2026 VergeDocs · [vergedocs.com](https://vergedocs.com) · [support@vergedocs.com](mailto:support@vergedocs.com)
