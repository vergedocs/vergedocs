# VergeDocs Airgap

**Self-hosted, zero-egress VPC document extraction engine for proprietary legacy formats.**

VergeDocs Airgap runs 100% inside your private VPC or air-gapped enclave with zero outbound network calls, zero telemetry, zero filename logging, and deterministic RAG-ready JSON + Markdown output.

- **Website:** https://vergedocs.com
- **Docker Image:** `vergedocs/airgap`
- **Copyright:** © 2026 VergeDocs
- **Enterprise Support & Licensing:** support@vergedocs.com

---

## Security & Zero-Egress Posture

| Control | Implementation |
| --- | --- |
| **Zero Outbound Egress** | No phone-home licensing, no telemetry, no remote model calls. Verified via Docker `internal: true` networking. |
| **Offline Cryptography** | Ed25519 asymmetric signatures (`vd_airgap_v1.<payload>.<sig>`) validated 100% offline. |
| **Zero Retention** | All native parsers execute strictly in memory (`io.BytesIO`). Optional CLI adapters run in ephemeral `/tmp` sandboxes wiped unconditionally in `try/finally`. |
| **Zero Filename Logging** | Request logs record only HTTP method, clean route path, status code, and elapsed milliseconds — never filenames, headers, or payloads. |
| **Hardened Runtime** | Multi-stage non-root container (`UID 10001`), compatible with `read_only: true`, `cap_drop: [ALL]`, and `no-new-privileges:true`. |

---

## Quickstart

### 1. Local Evaluation Mode (No License Required)

Test VergeDocs Airgap immediately in watermarked, rate-limited evaluation mode:

```bash
docker build -t vergedocs/airgap:1.0.0 .

docker run --rm -p 127.0.0.1:8080:8080 \
  --read-only \
  --tmpfs /tmp:size=256M,noexec,nosuid \
  --cap-drop=ALL \
  -e VERGEDOCS_EVAL_MODE=1 \
  vergedocs/airgap:1.0.0
```

### 2. Production Air-Gapped VPC Deployment (Docker Compose)

`docker-compose.airgap.yml` attaches the engine to an `internal: true` bridge network that blocks all outbound internet routing:

```bash
export VERGEDOCS_PUBLIC_KEY="<base64url-or-pem-public-key>"
export VERGEDOCS_LICENSE_KEY="vd_airgap_v1.<payload>.<signature>"

docker compose -f docker-compose.airgap.yml up -d
```

To include optional external CLI adapters (`.pub`, `.wpd`, `.mdb`, `.accdb`, `.pst`), build with:

```bash
docker build --build-arg WITH_ADAPTERS=1 -t vergedocs/airgap:1.0.0-full .
```

---

## Offline Ed25519 License Activation

Enterprise licenses are cryptographically signed Ed25519 tokens (`vd_airgap_v1.<base64url_payload>.<base64url_sig>`) containing:

```json
{
  "org": "Acme Defense Systems",
  "tier": "enterprise",
  "max_cores": 32,
  "issued_at": "2026-12-09T00:00:00Z",
  "expires_at": "2027-12-09T00:00:00Z",
  "airgap_only": true
}
```

### Supplying a License

Pass your signed token via environment variable or mounted read-only secret file:

- `VERGEDOCS_LICENSE_KEY` (token string) **or** `VERGEDOCS_LICENSE_FILE` (file path)
- `VERGEDOCS_PUBLIC_KEY` (PEM or compact base64url 32-byte key) **or** `VERGEDOCS_PUBLIC_KEY_FILE` (PEM path)

### Offline CLI Verification

```bash
# Generate an offline Ed25519 keypair (vendor/issuer workflow)
python keygen_cli.py keygen --out-dir ./keys

# Issue a signed airgap license
python keygen_cli.py issue \
  --private-key ./keys/private.pem \
  --org "Acme Defense Systems" \
  --tier enterprise \
  --max-cores 32 \
  --days 365 \
  --out ./vergedocs.lic

# Verify 100% offline
python keygen_cli.py verify \
  --public-key ./keys/public.pem \
  --token ./vergedocs.lic
```

---

## API Reference & `curl` Examples

### Health Check

```bash
curl -s http://127.0.0.1:8080/v1/health | python -m json.tool
```

### Format Catalog

```bash
curl -s http://127.0.0.1:8080/v1/formats | python -m json.tool
```

### Extract via `multipart/form-data`

```bash
curl -s -X POST http://127.0.0.1:8080/v1/extract \
  -F "file=@schedule.xer" \
  -F "chunk_size=1500"
```

### Extract via Raw Binary Body + `X-Filename`

```bash
curl -s -X POST http://127.0.0.1:8080/v1/extract \
  -H "Content-Type: application/octet-stream" \
  -H "X-Filename: architecture.vsdx" \
  --data-binary @architecture.vsdx
```

### Extract IRS FIRE Fixed-Width 1099 (Masked by Default)

```bash
# Default: TINs masked (***-**-1234) for safe RAG indexing + IRIS-ready CSV rows
curl -s -X POST http://127.0.0.1:8080/v1/extract \
  -F "file=@irs_1099_filing.fire"

# Authorized tax-ops workflow: unmask TINs explicitly
curl -s -X POST http://127.0.0.1:8080/v1/extract \
  -F "file=@irs_1099_filing.fire" \
  -F "unmask_tin=true"
```

---

## Supported Formats

### Native Deterministic Parsers (Zero External Binaries)

- **Primavera P6 `.xer`** — `%T`/`%F`/`%R` parser (`PROJECT`, `PROJWBS`, `TASK`, `TASKPRED`) with WBS path resolution and schedule Markdown tables
- **Microsoft Visio `.vsdx`** — OPC XML parser extracting pages, shape labels, group hierarchy, and connector edges
- **OpenDocument `.ods`, `.odt`, `.odp`** — Spreadsheets, structured text documents, and slide decks with speaker notes
- **Rich Text `.rtf`** — Deterministic state-machine parser preserving headings, Unicode/hex escapes, paragraphs, and RTF tables
- **IRS FIRE 1099 `.fire` / `.txt`** — Pub. 1220 750-byte `T`/`A`/`B`/`C`/`K`/`F` records, masked/unmasked TINs, control total verification, and IRIS-ready CSV rows
- **Email `.eml`, `.mbox`** — Headers, text/HTML body extraction, and SHA-256 attachment manifests
- **Office `.docx`, `.xlsx`, `.csv`, `.xps`** — Pure-ZIP XML and delimited parsers

### Legacy Binary Formats — Pure-Python Native + Optional CLI Adapters (`WITH_ADAPTERS=1`)

All 6 legacy binary formats work out-of-the-box via VergeDocs pure-Python binary parsers (`vergedocs-native-*`) and automatically upgrade to full system CLI engines (`vergedocs-adapter-*`) when installed:

- **`.mpp` (Microsoft Project)** — Pure-Python OLE2 CFBF parser (properties, task/WBS strings, stream manifest) + optional MPXJ CLI / `/opt/mpxj/mpxj-cli.jar` bridge (`default-jre-headless`)
- **`.pub` (Microsoft Publisher)** — Pure-Python OLE2 CFBF parser (`Quill`/`CONTENTS` story text, SummaryInformation, stream manifest) + optional LibreOffice Draw/Writer (`soffice`)
- **`.wpd` (WordPerfect)** — Pure-Python `\xFFWPC` WP 5.x/6.x/10+ binary header + prefix/document area text parser + optional LibreOffice Writer (`soffice`)
- **`.mdb`, `.accdb` (Microsoft Access)** — Pure-Python Jet 3/4 & ACE page header, catalog table & UTF-16LE/ASCII record scanner + optional `mdbtools` (`mdb-tables` / `mdb-export`)
- **`.pst` (Outlook Personal Storage)** — Pure-Python `!BDN` ANSI/Unicode header + RFC822/MIME message & folder extractor + optional `libpst` (`readpst`)

`GET /v1/formats` reports `"available": true` for all 19 formats, transparently distinguishing the active `vergedocs-native-*` engine vs `vergedocs-adapter-*` engine and live capabilities.
