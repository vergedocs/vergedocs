# VergeDocs Airgap — Security Architecture Brief

**Audience:** Chief Information Security Officers (CISOs), CTOs, Cloud Security Architects, Legal & Healthcare Compliance Teams  
**Product:** VergeDocs Airgap (`vergedocs/airgap`, v1.0.0)  
**Website:** https://vergedocs.com/airgap/ | **Security & Engineering:** support@vergedocs.com | **Procurement:** billing@vergedocs.com  

---

## Executive Summary

Regulated organizations building internal AI, RAG, eDiscovery, construction analytics, and tax/financial ETL pipelines routinely encounter proprietary legacy binary formats (`.xer`, `.vsdx`, `.mpp`, `.pub`, `.wpd`, `.mdb`, `.accdb`, `.pst`, `.eml`, `.mbox`, `.rtf`, `.ods`/`.odt`/`.odp`, `.xps`, and IRS FIRE 1099). Sending privileged legal work product, Protected Health Information (PHI), or confidential engineering schedules to third-party SaaS parsing APIs introduces unacceptable data-residency, subprocessor, and breach liabilities.

**VergeDocs Airgap** eliminates third-party data transfer entirely. It ships as a single, self-hosted, non-root OCI container deployed strictly inside your private VPC, Kubernetes cluster, or physically disconnected enclave. Because both document extraction and Ed25519 license verification run 100% offline, **zero bytes of customer data, metadata, or telemetry ever leave your network perimeter**.

---

## 1. Zero-Egress Data Flow Architecture

VergeDocs Airgap is engineered to operate behind a **deny-all egress firewall** (`egress: []` in Kubernetes `NetworkPolicy` or `internal: true` in Docker Compose). It has no outbound HTTP client code in its request or license path, requires no DNS resolution at runtime, and makes zero calls to remote LLMs, CDNs, or licensing servers.

```text
+------------------------------------------------------------------------------+
|                  CUSTOMER PRIVATE VPC / AIR-GAPPED ENCLAVE                   |
|                                                                              |
|  +---------------------------+          +---------------------------------+  |
|  | Internal Apps / RAG / ETL |  HTTP    | vergedocs/airgap Pod (UID 10001)|  |
|  | (Labeled airgap-client)   | -------> | ClusterIP :8080 (No Public IP)  |  |
|  |                           |  POST    |                                 |  |
|  | .xer .vsdx .rtf .eml      | /v1/     |  1. Offline Ed25519 Check (RAM) |  |
|  | .mbox .ods .odt .odp      | extract  |  2. Pure-RAM BytesIO Extraction |  |
|  | .docx .xlsx .xps .fire    |          |     (or RAM tmpfs /tmp sandbox) |  |
|  | (+ optional CLI adapters) | <------- |  3. Deterministic JSON/Markdown |  |
|  +---------------------------+  JSON /  +----------------+----------------+  |
|                                Markdown                  |                   |
|                                                          X  NetworkPolicy    |
|                                                          X  egress: []       |
+----------------------------------------------------------|-------------------+
                                                           | 0 bytes outbound
                                                           v
                                               [ PUBLIC INTERNET / VENDOR ]
                                                 - No license phone-home
                                                 - No telemetry / analytics
                                                 - No external model calls
```

**Enforcement Controls:**
- **Kubernetes Layer:** The included manifest (`k8s/vergedocs-airgap-deployment.yaml`) applies a `NetworkPolicy` with `policyTypes: [Ingress, Egress]` and `egress: []`, blocking 100% of outbound connections at the CNI layer while restricting inbound `:8080` traffic to explicitly labeled internal caller pods.
- **Service Exposure:** Exposed exclusively as a `ClusterIP` service (or `127.0.0.1:8080` in Docker Compose). Customer TLS termination (mTLS service mesh such as Istio/Linkerd, or internal VPC ingress) wraps cluster-internal traffic per your existing network policy.
- **Process Environment:** `VERGEDOCS_TELEMETRY=0` and `DO_NOT_TRACK=1` are baked into the container image and Kubernetes manifest.

---

## 2. Zero-Retention RAM & Ephemeral `tmpfs` Processing

VergeDocs Airgap is strictly stateless and maintains no database, object store, or disk cache:

1. **In-Memory Native Parsing (`io.BytesIO`):** All 13 core native parsers (`.xer`, `.vsdx`, `.ods`, `.odt`, `.odp`, `.rtf`, IRS FIRE 1099 `.fire`/`.txt`, `.eml`, `.mbox`, `.docx`, `.xlsx`, `.csv`, `.xps`) parse raw uploaded bytes directly in memory. Source documents never touch disk.
2. **RAM-Backed Ephemeral Adapter Sandboxes:** When customers opt into the extended image build (`WITH_ADAPTERS=1`) for external CLI bridges (`.pub`, `.wpd`, `.mpp`, `.mdb`, `.accdb`, `.pst`), each invocation creates an isolated `TemporaryDirectory` under `/tmp` that is unconditionally wiped inside a `try/finally` block immediately upon completion. In Kubernetes, `/tmp` is mounted as an `emptyDir` with `medium: Memory` (`sizeLimit: 256Mi`), ensuring transient adapter files exist only in volatile RAM and never touch worker node disks.
3. **Zero Filename, Header, or Payload Logging:** The built-in HTTP handler overrides Python's default access logger (which otherwise logs raw query strings and paths). Structured `stderr` audit lines emit strictly four fields:
   ```text
   [vergedocs-airgap] method=POST path=/v1/extract status=200 elapsed_ms=14.82
   ```
   Filenames (`X-Filename` / multipart `filename`), request headers, query strings, document payloads, and extracted text are never logged.
4. **Sensitive Field Masking by Default:** For IRS Publication 1220 FIRE 1099 files, Taxpayer Identification Numbers (SSNs/EINs) in `B`-records are masked by default (`***-**-1234`) to prevent accidental PII ingestion into RAG vector stores unless an authorized workflow explicitly passes `unmask_tin=true`.
5. **Bounded Payload & Concurrency Limits:** Requests require `Content-Length` and enforce a hard ceiling (`VERGEDOCS_MAX_BYTES`, default `100 MiB` licensed) before allocation. Concurrent extraction is bounded by a thread semaphore capped to the licensed `max_cores` ceiling.

---

## 3. Offline Ed25519 (RFC 8032) Cryptographic Licensing

Enterprise commercial licenses are verified 100% locally with asymmetric **Ed25519 (RFC 8032)** cryptography:

- **Token Format:** `vd_airgap_v1.<base64url_canonical_json_payload>.<base64url_ed25519_sig>`
- **Signed Claims:** `org`, `tier`, `max_cores`, `issued_at`, `expires_at`, and `airgap_only: true`, serialized as canonical sorted JSON (`sort_keys=True, separators=(",", ":")`) prior to signing.
- **Verification Mechanics:** On startup and per-request authorization, the container verifies the 64-byte Ed25519 signature against the customer-configured public key (`VERGEDOCS_PUBLIC_KEY` or `VERGEDOCS_PUBLIC_KEY_FILE`), validates `airgap_only == true`, checks `expires_at`, and applies a 300-second clock-skew tolerance on `issued_at`.
- **Zero Phone-Home:** No license server exists. Even if the container has zero network routes, valid tokens authorize immediately.
- **Independent Auditability:** Security teams can inspect and cryptographically verify any token offline prior to deployment using the bundled CLI (`python keygen_cli.py verify --public-key ./public.pem --token ./vergedocs.lic`) and monitor live license metadata via `GET /v1/health`.

---

## 4. Container Hardening, Supply Chain & SHA-256 Reproducibility

| Security Control | Implementation in `vergedocs/airgap` & Kubernetes Manifest |
| --- | --- |
| **Minimal Runtime Surface** | Built on Python 3.12 stdlib `ThreadingHTTPServer` — zero web framework bloat, zero JVM in core image, single third-party Python package (`cryptography>=42.0.0`). |
| **Multi-Stage Build** | Dependency compilation isolated in `builder` stage; clean `python:3.12-slim` runtime stage with no pip cache or build toolchains. |
| **Non-Root Execution** | Dedicated unprivileged account `vergedocs` (`UID 10001`, `GID 10001`, `/usr/sbin/nologin`); `runAsNonRoot: true`, `allowPrivilegeEscalation: false`. |
| **Immutable Root Filesystem** | `readOnlyRootFilesystem: true`; only `/tmp` is writable via bounded RAM `emptyDir` (`256Mi`). |
| **Kernel Hardening** | `capabilities.drop: [ALL]`, `seccompProfile: RuntimeDefault`, `automountServiceAccountToken: false`, `hostNetwork/hostPID/hostIPC: false`. |
| **Pod Security Standards** | Namespace enforces Kubernetes `restricted` PSS (`enforce`, `audit`, `warn`). |
| **Disconnected Import & SHA-256** | Enterprise Unlimited includes signed OCI tarball exports with published `SHA256SUMS` manifests so customers can verify digests offline, run internal Trivy/Grype scans, and push to private registries (ECR, ACR, GAR, Harbor, Artifactory) pinned by `@sha256:...`. |

---

## 5. Regulated Environment Deployment Notes (HIPAA, Legal, Construction & GovCloud)

### Honest Compliance Posture (No Fabricated Certifications)
VergeDocs believes regulated buyers deserve direct, verifiable facts rather than inflated compliance badges:
- **Current Third-Party Attestations:** VergeDocs does **not** currently hold third-party SOC 2 Type II, ISO 27001, HITRUST, or FedRAMP authorizations.
- **Why Customer-Hosted Airgap Simplifies Procurement:** Because VergeDocs Airgap is self-hosted software executing exclusively inside your accredited VPC/cluster with zero outbound egress and zero vendor access to customer documents, **VergeDocs never receives, stores, processes, or transmits your data**. Your deployment inherits the existing physical, network, IAM, KMS, and audit compliance boundary of your own AWS GovCloud, Azure Government, HIPAA-eligible VPC, or on-premises enclave.

### Sector-Specific Fit
- **Healthcare / HIPAA:** Because no Protected Health Information (PHI) ever leaves the covered entity's or business associate's VPC and VergeDocs has zero access to PHI during runtime, VergeDocs does not act as a cloud data processor for extracted payloads. (Customer InfoSec/Legal makes the final determination regarding BAA necessity under internal policy.)
- **Legal AI & eDiscovery:** Preserves attorney-client privilege and work-product confidentiality by parsing `.eml`, `.mbox`, `.rtf`, `.wpd`, `.pst`, and Office archives strictly within firm-controlled infrastructure with zero third-party AI training exposure.
- **Construction Tech & Defense Infrastructure:** Extracts Primavera P6 `.xer`, Visio `.vsdx`, and MS Project `.mpp` schedules locally inside CUI-segmented or air-gapped networks without exposing proprietary project schedules or critical-path claims data.

---

*© 2026 VergeDocs. All rights reserved. For technical architecture reviews or evaluation keys, contact `support@vergedocs.com` or visit `https://vergedocs.com/airgap/`.*
