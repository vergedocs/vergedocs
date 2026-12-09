# VergeDocs Airgap — Enterprise InfoSec & Procurement FAQ (20 Questions)

**Purpose:** Pre-answered vendor security questionnaire for CISO, InfoSec, Privacy, and Third-Party Risk Management (TPRM) reviews of **VergeDocs Airgap** (`vergedocs/airgap`, v1.0.0).  
**Website:** https://vergedocs.com/airgap/ | **Security Contact:** support@vergedocs.com | **Billing & PO:** billing@vergedocs.com  

---

## Section A: Data Residency, Retention & Privacy

### 1. Where is customer data processed and stored?
100% inside the customer's own private VPC, Kubernetes cluster, or on-premises enclave. VergeDocs never receives, hosts, proxies, or accesses any customer documents or extracted outputs. Data residency is governed entirely by where the customer deploys the container.

### 2. Does VergeDocs Airgap retain, cache, or write uploaded documents to disk?
No. All 13 core native parsers (`.xer`, `.vsdx`, `.ods`, `.odt`, `.odp`, `.rtf`, IRS FIRE 1099, `.eml`, `.mbox`, `.docx`, `.xlsx`, `.csv`, `.xps`) process raw bytes strictly in volatile RAM via `io.BytesIO`. When optional external CLI adapters (`WITH_ADAPTERS=1` for `.pub`, `.wpd`, `.mpp`, `.mdb`, `.accdb`, `.pst`) are enabled, each job runs inside an isolated temporary directory under `/tmp` that is unconditionally wiped in a `try/finally` block immediately after extraction. In our Kubernetes manifest, `/tmp` is mounted as an in-memory `emptyDir` (`medium: Memory`), so no document bytes ever touch persistent worker node storage.

### 3. Are filenames, headers, PII, or document contents written to application logs?
No. `server.py` disables Python's default HTTP access logger and emits minimal `stderr` audit records containing only HTTP method, clean route path, HTTP status code, and elapsed milliseconds (e.g., `[vergedocs-airgap] method=POST path=/v1/extract status=200 elapsed_ms=12.40`). Uploaded filenames, query parameters, request headers, document payloads, and extracted text are never logged.

### 4. Does VergeDocs use customer data to train AI models or call external LLM APIs?
No. VergeDocs Airgap performs 100% deterministic, rule-based binary and XML parsing. It contains no LLM weights, no external model API calls, and no telemetry pipeline. Customer documents are never seen by VergeDocs or any AI provider.

### 5. How are sensitive fields like SSNs/TINs handled in tax or financial files?
For IRS Publication 1220 FIRE 1099 files, Taxpayer Identification Numbers (SSNs/EINs) in `B`-records are masked by default (`***-**-1234`) so downstream RAG/search pipelines do not inadvertently index raw TINs. Authorized tax-operations workflows must explicitly opt in per request (`unmask_tin=true` or `X-Unmask-Tin: true`) to receive unmasked values.

---

## Section B: Network Isolation, Encryption & Telemetry

### 6. Does the container make any outbound network connections, telemetry calls, or analytics pings?
Zero. The container requires zero outbound network access and zero DNS resolution at runtime. `VERGEDOCS_TELEMETRY=0` and `DO_NOT_TRACK=1` are set by default. Customers are encouraged to enforce `egress: []` via the included Kubernetes `NetworkPolicy` or Docker `internal: true` networking to verify zero egress at the infrastructure layer.

### 7. How does license verification work without calling home to a license server?
Licenses are cryptographically signed **Ed25519 (RFC 8032)** tokens (`vd_airgap_v1.<base64url_payload>.<base64url_sig>`) containing organization name, tier, `max_cores`, `issued_at`, `expires_at`, and `airgap_only: true`. The container verifies the 64-byte signature 100% offline in memory using the public key supplied via `VERGEDOCS_PUBLIC_KEY` (or mounted read-only secret file). No outbound license check ever occurs.

### 8. How is data encrypted in transit?
VergeDocs Airgap listens on an internal HTTP port (`:8080`) exposed exclusively via a Kubernetes `ClusterIP` service (never a public LoadBalancer). For encryption in transit inside the cluster/VPC, customers terminate TLS 1.2+/1.3 or mutual TLS (mTLS) via their standard service mesh (e.g., Istio, Linkerd, Cilium) or internal VPC ingress/reverse proxy according to organizational PKI policies.

### 9. How is data encrypted at rest?
VergeDocs Airgap stores no customer data at rest. Because all native parsing occurs in RAM and `/tmp` is backed by volatile RAM (`emptyDir: medium: Memory`), there are no persistent volumes, databases, or object buckets to encrypt. License secrets stored in Kubernetes `Secret` objects inherit the cluster's etcd encryption-at-rest (e.g., AWS KMS, Azure Key Vault, GCP Cloud KMS) and can be injected via External Secrets Operator, HashiCorp Vault, or SealedSecrets.

---

## Section C: Subprocessors, Compliance & Legal Posture

### 10. Who are VergeDocs Airgap's data subprocessors?
**None.** Because VergeDocs Airgap runs self-hosted inside your VPC with zero outbound egress, there are zero third-party subprocessors touching your documents or extracted data.

### 11. Does VergeDocs hold SOC 2 Type II, ISO 27001, or FedRAMP certifications?
**No — and we state this transparently.** VergeDocs does not currently hold third-party SOC 2 Type II, ISO 27001, or FedRAMP certifications. Because VergeDocs Airgap is customer-hosted, zero-egress software rather than a vendor-hosted SaaS platform, your deployment operates strictly inside your own accredited VPC, GovCloud, or on-premises compliance boundary without transferring customer data to VergeDocs.

### 12. Is a HIPAA Business Associate Agreement (BAA) required for VergeDocs Airgap?
In typical deployments, no — because VergeDocs never receives, hosts, stores, or accesses Protected Health Information (PHI), and the software executes strictly inside the customer's own HIPAA-compliant VPC/enclave with zero outbound network traffic. However, your internal privacy and legal counsel should confirm applicability under your organization's HIPAA policies. Support interactions must never include live PHI (synthetic fixtures only).

### 13. Does deployment impact attorney-client privilege or customer IP ownership?
No. All source files and extracted JSON/Markdown outputs remain exclusively inside your infrastructure and remain 100% customer-owned. Because no documents leave your network boundary and zero third parties have access, privilege and confidentiality chains remain intact.

---

## Section D: Container Security, Supply Chain & Operations

### 14. How is the container hardened against privilege escalation and breakout?
The `vergedocs/airgap` image and provided Kubernetes manifest adhere to Kubernetes **Pod Security Standards: `restricted`**:
- Runs as dedicated unprivileged user `vergedocs` (`UID 10001`, `GID 10001`, `/usr/sbin/nologin`)
- `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `privileged: false`
- `readOnlyRootFilesystem: true` with bounded RAM-only `/tmp` (`256Mi`)
- `capabilities.drop: [ALL]` and `seccompProfile.type: RuntimeDefault`
- `automountServiceAccountToken: false`, `enableServiceLinks: false`, `hostNetwork/hostPID/hostIPC: false`

### 15. What is the runtime dependency footprint and attack surface?
Intentionally minimal. The HTTP server uses Python 3.12's standard library (`ThreadingHTTPServer`) with no web framework dependencies and no JVM in the core image. The sole third-party Python runtime dependency in `requirements.txt` is `cryptography>=42.0.0` (used for RFC 8032 Ed25519 signature verification). Optional system binaries (`libreoffice-writer`, `mdbtools`, `pst-utils`) are excluded by default (`WITH_ADAPTERS=0`) and only included if explicitly built with `WITH_ADAPTERS=1`.

### 16. How can we verify container integrity and deploy into a physically disconnected registry?
For air-gapped and sovereign networks (included in Enterprise Unlimited), VergeDocs delivers reproducible OCI image tarballs accompanied by `SHA256SUMS` digests. Customers verify the SHA-256 hash offline, run internal vulnerability scanners (Trivy, Grype, Clair, Twistlock), load the image into their private internal registry (ECR, ACR, GAR, Harbor, Artifactory), and pin the Kubernetes Deployment manifest by immutable `@sha256:...` digest.

### 17. How does the engine guard against malformed files, zip bombs, or denial-of-service?
- Strict `Content-Length` requirement and configurable maximum payload cap (`VERGEDOCS_MAX_BYTES`, default `100 MiB` licensed / `10 MiB` evaluation) rejected with HTTP `413` prior to processing.
- Concurrency capped via an internal `threading.Semaphore` bound to licensed `max_cores`.
- Kubernetes `resources.limits` constrain CPU, RAM, and ephemeral storage per pod, while `livenessProbe` and `readinessProbe` on `GET /v1/health` automate unhealthy pod recovery.
- Standard-library XML parsers do not fetch external DTDs or network entities.

---

## Section E: Vulnerability Management, Updates & Support

### 18. What are your vulnerability reporting channels and patch SLAs?
Security issues are reported directly to `support@vergedocs.com` (subject: `[SECURITY] <component> — <summary>`). Target response windows:
- **Initial Acknowledgment:** Within **24 hours**
- **Severity Triage & Reproduction:** Within **72 hours**
- **Remediation Targets (Licensed Enterprise):** Critical CVEs (CVSS 9.0–10.0) patched within **72 hours**; High CVEs (CVSS 7.0–8.9) within **14 days**; Medium/Low CVEs bundled into scheduled quarterly container refreshes.

### 19. How are updates delivered and applied without downtime?
Because the container never auto-updates or phones home, customers retain full change-control authority. Updated images (or signed OCI tarballs + SHA-256 checksums for disconnected enclaves) are released quarterly (and out-of-band for Critical/High security fixes). Kubernetes `Deployment` manifests use `RollingUpdate` with `maxUnavailable: 0, maxSurge: 1` and `/v1/health` readiness probes for zero-downtime upgrades.

### 20. What happens if we need technical support — do we ever have to share real customer files?
No. We explicitly instruct customers **never** to send real PII, PHI, live TINs, or confidential production documents to `support@vergedocs.com`. All parser edge-case debugging and troubleshooting use redacted or synthetic test fixtures, container logs (which contain zero filenames/payloads), or `GET /v1/health` / `GET /v1/formats` diagnostic output.

---

*© 2026 VergeDocs. All rights reserved. For custom InfoSec questionnaires or architecture review calls, contact `support@vergedocs.com`.*
