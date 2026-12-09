# VergeDocs Airgap — CSA Consensus Assessments Initiative Questionnaire (CAIQ v4)

**Product:** VergeDocs Airgap (`vergedocs/airgap`, v1.0.0)  
**Architecture:** Customer-Hosted, Zero-Egress, Zero-Retention OCI Container  
**Website:** https://vergedocs.com/airgap/ | **Security:** `support@vergedocs.com` | **Billing:** `billing@vergedocs.com`

> **Shared Responsibility & Transparency Disclosure:** VergeDocs Airgap is packaged software deployed strictly inside the customer's private VPC, Kubernetes cluster, or air-gapped enclave. VergeDocs does not operate a hosted cloud plane for customer documents and does **not** hold third-party SOC 2 Type II, ISO 27001, or FedRAMP authorizations. Controls marked *Customer-Managed* reside in the customer's host cloud/cluster boundary (supported by our Terraform and Helm templates).

---

| Control ID | CSA CCM v4 Domain | Question / Control Objective | Status | VergeDocs Airgap Control Implementation |
| --- | --- | --- | --- | --- |
| **A&A-01** | Audit & Assurance | Are independent third-party audit attestations (SOC 2 / ISO 27001) held by the vendor? | **No (Disclosed)** | VergeDocs does not currently hold SOC 2 Type II, ISO 27001, or FedRAMP certifications. Self-hosted zero-egress execution keeps 100% of customer data inside the customer's already-audited VPC/enclave. |
| **AIS-01** | Application & Interface Security | Is application input validated and bounded prior to parsing? | **Yes** | `server.py` enforces `Content-Length` validation before reading request bodies, rejects payloads above `VERGEDOCS_MAX_BYTES` (`100 MiB` licensed / `10 MiB` eval) with HTTP `413`, and bounds `chunk_size` (`200`–`32000`). |
| **AIS-04** | Application & Interface Security | Are secure coding and minimal dependency practices enforced? | **Yes** | Uses Python 3.12 stdlib `ThreadingHTTPServer` (zero web framework dependencies) plus a single Python runtime package (`cryptography>=42.0.0`); XML parsers avoid external DTD/network entity resolution. |
| **BCR-01** | Business Continuity | Can the service run without dependency on external vendor infrastructure? | **Yes** | 100% immune to vendor outages. Document extraction and Ed25519 license verification operate offline with zero external network dependencies. |
| **CCC-01** | Change Control & Configuration | Do customers retain change control over upgrades and configuration? | **Yes** | Zero auto-update or phone-home mechanisms. Customers pin immutable `@sha256:...` digests and roll out updates via `RollingUpdate` (`maxUnavailable: 0`). |
| **CEK-01** | Cryptography, Encryption & Key Management | Are cryptographic algorithms industry-standard for license/token verification? | **Yes** | Uses **Ed25519 (RFC 8032)** asymmetric signatures (`vd_airgap_v1.<payload>.<sig>`) verified in memory against `VERGEDOCS_PUBLIC_KEY`. |
| **CEK-03** | Cryptography, Encryption & Key Management | Are secrets and cluster storage encrypted with customer-managed keys? | **Customer-Managed (Supported)** | Kubernetes `Secret` objects inherit cluster etcd KMS encryption; `enterprise/terraform/aws-eks/` provisions a rotating KMS CMK for EKS `secrets` and EBS `gp3` volumes. |
| **DCS-01** | Datacenter Security | Where are physical compute and storage resources hosted? | **Customer-Managed** | Hosted entirely in the customer's chosen AWS, Azure, GCP, GovCloud, or on-premises datacenter. VergeDocs operates no data-plane servers. |
| **DSP-01** | Data Security & Privacy Lifecycle | Are customer files retained, cached, or logged on disk? | **Yes (Zero Retention)** | Native parsers run purely in RAM (`io.BytesIO`). Optional CLI adapters (`WITH_ADAPTERS=1`) use `/tmp` `TemporaryDirectory` wiped in `try/finally` on a RAM `emptyDir` (`medium: Memory`). |
| **DSP-04** | Data Security & Privacy Lifecycle | Are sensitive personal identifiers minimized by default? | **Yes** | IRS FIRE 1099 `B`-record TINs (SSNs/EINs) are masked (`***-**-1234`) by default unless `unmask_tin=true` is explicitly passed. |
| **DSP-07** | Data Security & Privacy Lifecycle | Is customer data ever used for vendor AI model training? | **No (Guaranteed)** | Deterministic rule-based parsing only; zero LLMs, zero telemetry, zero outbound data transmission. |
| **GRC-02** | Governance, Risk & Compliance | Does the vendor use subprocessors to process customer payloads? | **No (Zero Subprocessors)** | Zero third-party subprocessors access customer documents or outputs. |
| **HRS-04** | Human Resources | Do vendor personnel ever have access to production customer payloads? | **No** | Vendor has zero network path or administrative access into customer VPC/enclave deployments. |
| **IAM-02** | Identity & Access Management | Does the container run with least privilege and non-root identity? | **Yes** | Runs as unprivileged user `vergedocs` (`UID/GID 10001`), `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `automountServiceAccountToken: false`. |
| **IPY-01** | Interoperability & Portability | Are outputs deterministic and standards-based for internal pipelines? | **Yes** | Returns structured JSON and Markdown chunks over standard HTTP/1.1 (`GET /v1/health`, `GET /v1/formats`, `POST /v1/extract`). |
| **IVS-01** | Infrastructure & Virtualization Security | Is outbound network egress technically blocked at infrastructure layers? | **Yes** | Enforced via Kubernetes `NetworkPolicy` (`egress: []`), Docker `--network none` (`install-airgap.sh`), AWS VPC with zero IGW/NAT, and Azure AKS `outbound_type = "none"`. |
| **IVS-06** | Infrastructure & Virtualization Security | Is the container root filesystem immutable? | **Yes** | `readOnlyRootFilesystem: true` in Kubernetes/Helm and `--read-only` in Docker; only bounded RAM `/tmp` is writable. |
| **LOG-01** | Logging & Monitoring | Do application logs protect against accidental PII/filename exposure? | **Yes** | Stdlib access logging is overridden; `stderr` audit lines record strictly `[vergedocs-airgap] method=... path=... status=... elapsed_ms=...` with zero filenames, headers, or payloads. |
| **SEF-01** | Security Incident Management | How are security vulnerabilities reported and triaged? | **Yes** | Report to `support@vergedocs.com` (`[SECURITY]`). Target SLA: 24h acknowledgment, 72h triage, 72h Critical / 14d High patch release for licensed enterprise customers. |
| **STA-01** | Supply Chain & Transparency | Is a machine-readable SBOM and artifact checksum provided? | **Yes** | CycloneDX 1.5 SBOM (`enterprise/sbom/vergedocs-airgap-sbom.cdx.json`) generated by `generate_sbom.py`, plus `SHA256SUMS` checksum verification in `install-airgap.sh`. |
| **TVM-01** | Threat & Vulnerability Management | Can customers scan container images internally before deployment? | **Yes** | Multi-stage `python:3.12-slim` image and offline OCI tarballs support internal Trivy/Grype scanning and digest pinning (`@sha256:...`). |
| **UEM-01** | Universal Endpoint Management | Does the appliance require endpoint agents or outbound telemetry daemons? | **No** | `VERGEDOCS_TELEMETRY=0` and `DO_NOT_TRACK=1` enforced; zero background beacons or endpoint agents. |

---

*© 2026 VergeDocs — https://vergedocs.com/airgap/ — `support@vergedocs.com`*
