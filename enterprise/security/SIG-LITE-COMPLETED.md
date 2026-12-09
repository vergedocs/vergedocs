# VergeDocs Airgap — Standardized Information Gathering (SIG Lite) Questionnaire

**Vendor / Product:** VergeDocs / **VergeDocs Airgap** (`vergedocs/airgap`, v1.0.0)  
**Deployment Model:** Self-Hosted, Customer-Controlled OCI Container (Private VPC / Kubernetes / Physically Air-Gapped Enclave)  
**Website:** https://vergedocs.com/airgap/ | **Security Contact:** `support@vergedocs.com` | **Procurement:** `billing@vergedocs.com`  
**Document Version:** 2026.1

> **Scope & Transparency Note:** VergeDocs Airgap is **not** a multi-tenant vendor SaaS. The software executes exclusively inside the customer's own infrastructure behind a deny-all egress boundary (`egress: []` / `--network none`). VergeDocs never receives, hosts, stores, logs, or transmits customer documents or extracted text. VergeDocs does **not** currently hold third-party SOC 2 Type II, ISO 27001, HITRUST, or FedRAMP attestations, and explicitly discloses that posture below.

---

## Domain A — Enterprise Risk Management & Governance

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| A.1 | Information security governance & policy | Yes | Written security policy (`SECURITY.md`), architectural threat brief (`enterprise/SECURITY-ARCHITECTURE-BRIEF.md`), and strict clean-room engineering controls govern all VergeDocs Airgap releases. |
| A.2 | Third-party certifications (SOC 2 / ISO 27001 / FedRAMP) | **No (Disclosed)** | VergeDocs does **not** hold third-party SOC 2 Type II, ISO 27001, or FedRAMP certifications. Because VergeDocs Airgap is self-hosted zero-egress software, customer deployments inherit the customer's own accredited VPC, GovCloud, or enclave controls. |
| A.3 | Fourth-party / subprocessor usage for customer payloads | **None** | Zero subprocessors. No cloud APIs, external LLM providers, CDNs, analytics endpoints, or remote license servers exist in the data or control path. |
| A.4 | Customer data ownership & residency | 100% Customer | All inputs and deterministic JSON/Markdown outputs remain inside the customer's network perimeter at all times. |

---

## Domain B — Security Policy & Organizational Security

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| B.1 | Security contact & coordinated disclosure | Yes | Dedicated security intake at `support@vergedocs.com` (`[SECURITY] <component> — <summary>`). Initial acknowledgment within **24 hours**; severity triage within **72 hours**. |
| B.2 | Support data handling policy | Yes | Customers are strictly prohibited from sending live PII, PHI, TINs, or confidential documents for support. Troubleshooting uses synthetic fixtures and payload-free status logs (`/v1/health`, `/v1/formats`). |

---

## Domain C — Asset, Data & Information Management (Zero-Retention)

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| C.1 | Data classification & retention | Zero Retention | VergeDocs Airgap is stateless with no database, object store, or persistent volume. All 13 native parsers process raw bytes strictly in volatile RAM (`io.BytesIO`). |
| C.2 | Temporary file handling for optional adapters | Ephemeral RAM | When built with `WITH_ADAPTERS=1` (`.pub`, `.wpd`, `.mpp`, `.mdb`, `.accdb`, `.pst`), each job runs in a per-request `tempfile.TemporaryDirectory` under `/tmp` wiped unconditionally inside a `try/finally` block. Kubernetes mounts `/tmp` as `emptyDir: { medium: Memory }`; Docker uses `--tmpfs /tmp:rw,noexec,nosuid,nodev`. |
| C.3 | PII / Tax ID (TIN) minimization | Yes | For IRS Publication 1220 FIRE 1099 files, `B`-record SSNs/EINs are masked by default (`***-**-1234`) unless an authorized workflow explicitly passes `unmask_tin=true` or `X-Unmask-Tin: true`. |
| C.4 | Media sanitization / disposal | N/A (Stateless) | No customer data is written to persistent disks or volumes; pod termination releases volatile memory immediately. |

---

## Domain D — Access Control & Authentication

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| D.1 | Network-level caller authorization | Customer / K8s CNI | Exposed solely as Kubernetes `ClusterIP :8080` (never public `LoadBalancer`). Included `NetworkPolicy` restricts inbound `:8080` strictly to pods labeled `vergedocs.com/airgap-client: "true"`. |
| D.2 | Service account & RBAC least privilege | Yes | Kubernetes `ServiceAccount` sets `automountServiceAccountToken: false`; container requires zero Kubernetes API permissions. |
| D.3 | Administrative access / vendor backdoors | None | No vendor SSH keys, remote management agents, update daemons, or administrative login backdoors exist in `vergedocs/airgap`. |

---

## Domain E — Cryptography & Offline Ed25519 Licensing

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| E.1 | License signing & verification algorithm | Asymmetric Ed25519 | Commercial tokens (`vd_airgap_v1.<base64url_payload>.<base64url_sig>`) use **Ed25519 (RFC 8032)** via Python `cryptography>=42.0.0`. Verification runs 100% offline in memory against `VERGEDOCS_PUBLIC_KEY` / `VERGEDOCS_PUBLIC_KEY_FILE`. |
| E.2 | License claim enforcement | Yes | Validates 64-byte signature, `airgap_only == true` scope claim, `issued_at` (with 300s clock-skew tolerance), `expires_at`, and `max_cores` concurrency cap (`threading.Semaphore`). |
| E.3 | Encryption in transit | Customer TLS / mTLS | Internal container listens on `:8080` behind `ClusterIP` or `127.0.0.1`. Customers wrap cluster traffic with TLS 1.2+/1.3 or mutual TLS (Istio, Linkerd, Cilium, internal ingress). |
| E.4 | Encryption at rest | KMS / Zero-Data | Zero customer data stored at rest. License `Secret` objects inherit cluster `etcd` KMS encryption (e.g., AWS KMS CMK in `enterprise/terraform/aws-eks/`). |

---

## Domain F — Network Security & Zero-Egress Isolation

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| F.1 | Outbound internet / telemetry connections | **Zero (Disabled)** | `VERGEDOCS_TELEMETRY=0` and `DO_NOT_TRACK=1` are baked into the image and manifests. No outbound HTTP client exists in `airgap-engine/server.py`. |
| F.2 | Infrastructure egress enforcement | Yes | Helm/K8s `NetworkPolicy` enforces `egress: []`; offline Docker script enforces `--network none`; AWS/Azure Terraform modules enforce zero IGW/NAT and `outbound_type = "none"`. |
| F.3 | Verification tooling | Yes | `enterprise/offline/verify-airgap-egress.sh` automates verification of `/v1/health`, `/v1/extract`, blocked DNS (`getaddrinfo`), and blocked external TCP/IMDS sockets. |

---

## Domain G — Application Security, Containers & Supply Chain

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| G.1 | Container hardening posture | PSS `restricted` | Runs as non-root `vergedocs` (`UID/GID 10001`), `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `privileged: false`, `capabilities.drop: ["ALL"]`, `seccompProfile: RuntimeDefault`, `hostNetwork/hostPID/hostIPC: false`. |
| G.2 | Minimal runtime footprint | Yes | Python 3.12 stdlib `ThreadingHTTPServer` with a single third-party Python package (`cryptography>=42.0.0`); multi-stage `Dockerfile` strips pip cache and build tools. |
| G.3 | Software Bill of Materials (SBOM) | CycloneDX 1.5 | Generated by `enterprise/sbom/generate_sbom.py` at `enterprise/sbom/vergedocs-airgap-sbom.cdx.json` with SHA-256 module hashes and SPDX licenses. |
| G.4 | Integrity & air-gapped delivery | SHA-256 | Offline OCI tarballs ship with `SHA256SUMS` digests (`enterprise/offline/install-airgap.sh` enforces `sha256sum -c` prior to `docker load`). |
| G.5 | DoS & parser safety controls | Yes | Mandatory `Content-Length` pre-check (`VERGEDOCS_MAX_BYTES`, default `100 MiB`), bounded worker semaphore (`max_cores`), Kubernetes resource limits, and stdlib XML parsing without external DTD/network entity resolution. |

---

## Domain H — Logging, Monitoring, Vulnerability Management & Continuity

| # | SIG Lite Control Area | Response | Technical & Operational Evidence |
| --- | --- | --- | --- |
| H.1 | Audit logging without PII leakage | Yes | `VergeDocsRequestHandler.log_message()` suppresses stdlib default logs and writes strictly 4 fields to `stderr`: `method`, `path`, `status`, `elapsed_ms`. Filenames, headers, query parameters, and document payloads are never logged. |
| H.2 | Vulnerability patch SLAs | Yes (Licensed) | Critical CVEs (CVSS 9.0–10.0): **72 hours**; High CVEs (CVSS 7.0–8.9): **14 days**; Medium/Low CVEs: quarterly container refreshes. Zero auto-updates; customers control image rollout via `RollingUpdate` (`maxUnavailable: 0, maxSurge: 1`). |
| H.3 | Availability & health checks | Yes | Startup, readiness, and liveness probes on `GET /v1/health`; HPA scales replicas horizontally (`2`–`10` default). |

---

*© 2026 VergeDocs. Completed accurately against `vergedocs/airgap` v1.0.0.*
