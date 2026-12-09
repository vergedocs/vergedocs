# Security Policy

VergeDocs is engineered for regulated legal, defense, healthcare, construction, and financial environments where document confidentiality, deterministic parsing, and zero data egress are non-negotiable.

---

## Reporting a Vulnerability

If you discover a security vulnerability in any VergeDocs SDK, CLI, MCP server, Airgap container, or desktop tool, please report it responsibly via email rather than opening a public GitHub issue:

- **Security Contact:** [`support@vergedocs.com`](mailto:support@vergedocs.com)
- **Subject Line:** `[SECURITY] <component> — <short summary>`

### What to Include

- Affected component and version (e.g., `packages/python` 0.1.0, `airgap-engine` 1.0.0, `tools/scan-relay`)
- Minimal proof-of-concept or synthetic test fixture reproducing the issue (please **do not** send real PII, live TINs, or confidential customer files)
- Expected vs. actual behavior and impact assessment (e.g., parser crash, zip bomb / XML entity expansion, memory exhaustion, license bypass, header leakage)

### Response Targets

| Milestone | Target Window |
|---|---|
| Initial acknowledgment | Within **24 hours** |
| Severity triage & reproduction | Within **72 hours** |
| Fix & coordinated disclosure timeline | Based on severity (critical issues prioritized immediately) |

We support coordinated disclosure and will not pursue legal action against researchers conducting good-faith security testing on local instances or synthetic inputs.

---

## Zero-Retention Architecture Guarantee

Every VergeDocs extraction path is designed to keep sensitive documents strictly transient:

1. **In-Memory Native Parsing (`io.BytesIO` / `Buffer`):** All 13 open-core native parsers (`.xer`, `.vsdx`, `.ods`, `.odt`, `.odp`, `.rtf`, IRS FIRE 1099, `.eml`, `.mbox`, `.docx`, `.xlsx`, `.csv`, `.xps`) parse raw bytes directly in memory. Source files are never written to disk, cached, or spooled.
2. **Ephemeral Adapter Sandboxes (`WITH_ADAPTERS=1`):** When optional external CLI adapters (`.pub`, `.wpd`, `.mdb`, `.accdb`, `.pst`) are enabled in VergeDocs Airgap, each invocation runs in an isolated temporary directory under `/tmp` that is unconditionally wiped inside a `try/finally` block immediately after extraction completes.
3. **Zero Filename, Header, or Payload Logging:** `airgap-engine/server.py` and `suite/server.py` log only HTTP method, clean route path, status code, and elapsed milliseconds — never uploaded filenames, request headers, document bodies, or extracted text.
4. **PII-Safe Defaults for IRS FIRE 1099:** Taxpayer Identification Numbers (SSNs/EINs) in Pub. 1220 FIRE `B`-records are masked by default (`***-**-1234`) unless explicitly unmasked for authorized tax-ops workflows (`unmask_tin=true` or licensed `1099-converter` export).
5. **Local-Only UI Binding:** Local desktop interfaces (`suite`, `tools/scan-relay`, `tools/1099-converter`) bind strictly to `127.0.0.1` with restrictive Content-Security-Policy headers and zero third-party script CDNs.

---

## Zero-Egress & Container Hardening (VergeDocs Airgap)

The self-hosted `vergedocs/airgap` VPC appliance is built for air-gapped and sovereign enclaves:

- **Zero Outbound Network Calls:** No license phone-home, no analytics, no telemetry (`VERGEDOCS_TELEMETRY=0`, `DO_NOT_TRACK=1`), and no remote model calls.
- **Network-Layer Enforcement:** [`airgap-engine/docker-compose.airgap.yml`](airgap-engine/docker-compose.airgap.yml) defines an `internal: true` Docker bridge network (`airgap_net`) that blocks outbound internet routing at the container network boundary.
- **Minimal Attack Surface:** Built on Python's standard library `ThreadingHTTPServer` with a multi-stage `python:3.12-slim` image, non-root service account (`UID 10001` / `GID 10001`), `read_only: true` root filesystem, `cap_drop: [ALL]`, `no-new-privileges:true`, and a bounded `noexec,nosuid,nodev` `/tmp` tmpfs.
- **Bounded Inputs:** Configurable maximum request payload enforcement (`VERGEDOCS_MAX_BYTES`, default `100 MiB` licensed / `10 MiB` evaluation).

---

## Offline Ed25519 Cryptographic Verification

Commercial VergeDocs licenses are verified **100% offline** using asymmetric **Ed25519 (RFC 8032)** signatures with zero network calls:

- **Token Structure:** `<prefix>.<base64url_canonical_json_payload>.<base64url_ed25519_sig>`
  - Airgap VPC: `vd_airgap_v1.<payload>.<sig>`
  - Desktop Tools: `vd_relay_v1`, `vd_pub_v1`, `vd_1099_v1`
- **Signed Claims (Airgap):** `org`, `tier`, `max_cores`, `issued_at`, `expires_at`, and `airgap_only: true`, serialized as sorted canonical JSON (`sort_keys=True, separators=(",", ":")`) prior to signing.
- **Verification Controls:** Strict 64-byte Ed25519 signature verification against `VERGEDOCS_PUBLIC_KEY` / `VERGEDOCS_PUBLIC_KEY_FILE`, scope validation (`airgap_only == true`), expiration enforcement, and a bounded 300-second clock-skew tolerance on `issued_at`.
- **Offline Audit CLI:** Operators can independently inspect and cryptographically verify any license token offline before deployment:

```bash
python airgap-engine/keygen_cli.py verify \
  --public-key ./public.pem \
  --token ./vergedocs.lic
```

---

## Release Binary Verification

Standalone Windows release executables are accompanied by SHA-256 digests in [`releases/SHA256SUMS.txt`](releases/SHA256SUMS.txt). Always verify checksums before running binaries in production:

```powershell
Get-FileHash .\VergeDocs-ScanRelay-1.0.0-win64.exe -Algorithm SHA256
```

```bash
sha256sum -c releases/SHA256SUMS.txt
```
