# VergeDocs Airgap — Enterprise VPC Annual Order Form

**Order Form Reference:** `VD-AG-2026-____` | **Product:** VergeDocs Airgap (`vergedocs/airgap`)  
**Product URL:** https://vergedocs.com/airgap/ | **Billing & POs:** billing@vergedocs.com | **Support:** support@vergedocs.com  

---

## 1. Parties & Order Metadata

| Field | Customer Details | Vendor Details |
| --- | --- | --- |
| **Legal Name** | `[Customer Legal Name]` | `[VENDOR_LEGAL_ENTITY]` *(DBA VergeDocs)* |
| **Address** | `[Customer Billing Address]` | `[Vendor Business Address — Stamped at Execution]` |
| **Primary Contact** | `[Name, Title, Email]` | Billing & Orders: `billing@vergedocs.com` |
| **Technical / Ops Contact** | `[Name, Email for License Delivery]` | Engineering Support: `support@vergedocs.com` |
| **Customer PO Number** | `[Optional PO #]` | **Effective Date:** `[YYYY-MM-DD]` |
| **Subscription Term** | **12 Months (Annual, Prepaid)** | **Renewal:** Optional Annual Renewal (No Auto-Lock) |

---

## 2. Licensed Tier Selection (Check One)

| Select | Tier | Annual Fee (USD) | Core Entitlements & Included Deliverables |
| :---: | --- | ---: | --- |
| `[ ]` | **Standard VPC** | **$12,000 / year** | • Up to **8 vCPU cores** across production & staging clusters<br>• All native deterministic binary & legacy parsers (`.xer`, `.vsdx`, `.rtf`, `.eml`, `.mbox`, `.ods`/`.odt`/`.odp`, `.docx`, `.xlsx`, `.xps`, IRS FIRE 1099)<br>• Offline **Ed25519 (RFC 8032)** signed license token (`vd_airgap_v1`) — zero egress, zero phone-home<br>• 100 MiB max payload per request; **unlimited document volume** (no per-page metering)<br>• Quarterly container security & parser updates<br>• Email engineering support (`support@vergedocs.com`) |
| `[ ]` | **Enterprise Unlimited** | **$25,000 / year** | • **Unlimited CPU cores** & unlimited cluster replicas (multi-region / GovCloud / disconnected enclaves)<br>• Multi-environment offline Ed25519 license keys (Production / DR / Staging / Enclave)<br>• Signed **OCI tarball export + `SHA256SUMS`** manifest for physically air-gapped registry import<br>• Optional CLI adapter build guidance (`WITH_ADAPTERS=1` for `.pub`, `.wpd`, `.mpp`, `.mdb`, `.accdb`, `.pst`)<br>• Priority parser edge-case fixes & dedicated deployment onboarding<br>• Direct vulnerability patch SLAs (72h Critical / 14d High) & engineering architecture review |

**Total Annual Subscription Fee:** `$____________ USD` *(Taxes, if applicable, excluded; zero overage or per-document fees.)*

---

## 3. Offline License Delivery & Provisioning

1. **Delivery Window:** Within **1 business day** of Order Form execution (or payment / approved PO receipt), Vendor delivers to Customer's Technical Contact:
   - Signed offline Ed25519 license token(s) (`vd_airgap_v1.<payload>.<sig>`) encoding `org`, `tier`, `max_cores`, `issued_at`, `expires_at`, and `airgap_only: true`.
   - Matching Ed25519 public verification key (`VERGEDOCS_PUBLIC_KEY` / PEM).
   - Container pull reference and SHA-256 image digest (plus signed OCI tarball for Enterprise Unlimited).
2. **Zero-Egress Verification:** Customer may verify license tokens 100% offline via `keygen_cli.py verify` and run the container behind a strict deny-all egress firewall (`egress: []`). No usage data or telemetry is reported to Vendor.

---

## 4. Payment Method & Invoicing (Check One)

- `[ ]` **Net-30 Invoice / ACH or Wire Transfer** *(Invoice issued upon execution; payable within 30 days via ACH/Wire; W-9 & remittance details provided with invoice from `billing@vergedocs.com`)*
- `[ ]` **Annual Purchase Order (PO)** *(Attach Customer PO; Net-30 invoicing against PO number listed above)*
- `[ ]` **Stripe Card / Enterprise Invoice Checkout** *(Payable online via Stripe secure invoice link issued by `billing@vergedocs.com`)*

---

## 5. Summary Commercial & Security Terms

- **Self-Hosted Zero-Access Software:** VergeDocs Airgap executes exclusively inside Customer-controlled infrastructure. Vendor has zero access to Customer documents, metadata, or extracted outputs, and acts neither as a hosting provider nor as a data subprocessor for Customer payloads.
- **Compliance & Honest Posture:** Software is licensed for deployment inside Customer's own accredited environments (including HIPAA, Legal, Construction, and GovCloud VPCs). Customer acknowledges Vendor does not represent third-party SOC 2, ISO 27001, or FedRAMP certifications.
- **Governing Terms:** Use of the software is governed by the VergeDocs Terms of Service (`https://vergedocs.com/terms/`) unless superseded by a mutually executed Master Software License Agreement (MSLA). Annual fees are non-refundable once license keys are provisioned, except for material uncured breach.

---

## 6. Execution & Signatures

By signing below, each party agrees to the terms of this Order Form as of the Effective Date.

| **CUSTOMER** | **VENDOR** |
| --- | --- |
| **Organization:** `_______________________________` | **Entity:** `[OPERATING_ENTITY_PLACEHOLDER]` |
| **Signature:** `__________________________________` | **Signature:** `__________________________________` |
| **Printed Name:** `_______________________________` | **Printed Name:** `_______________________________` |
| **Title:** `______________________________________` | **Title:** `______________________________________` |
| **Date:** `_______________________________________` | **Date:** `_______________________________________` |

---

*© 2026 VergeDocs. Return executed PDF or Purchase Order to `billing@vergedocs.com`.*
