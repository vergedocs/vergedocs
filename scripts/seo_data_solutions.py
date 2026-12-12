"""Structured content definitions for the 6 VergeDocs Industry Vertical Solution Pages."""

from __future__ import annotations

SOLUTIONS: list[dict] = [
    {
        "slug": "legal-ediscovery",
        "industry": "Legal & eDiscovery",
        "category": "Legal Tech · Zero-Egress VPC",
        "title": "Legal & eDiscovery Document Parsing (.pst, .msg, .wpd, .rtf) — VergeDocs",
        "description": "Extract privileged Outlook (.pst/.msg) mail archives, Corel WordPerfect (.wpd) briefs, and .rtf pleadings into thread-aware Markdown and JSON inside a zero-egress Airgap VPC.",
        "h1": "Privileged eDiscovery & legacy legal archives — parsed with zero cloud egress.",
        "lead": "Litigation holds, M&A data rooms, and municipal records mix custodian `.pst` mailboxes, standalone `.msg` exhibits, and 30 years of Corel WordPerfect `.wpd` and `.rtf` filings. VergeDocs Airgap decodes them strictly inside your firm's VPC or private enclave with zero external API calls.",
        "metrics": {
            "Core Legal Formats": ".pst, .ost, .msg, .eml, .wpd, .rtf, .xps",
            "Privilege Posture": "Zero-Egress Airgap VPC · 0 Payload Logging",
            "Chain of Custody": "SHA-256 Attachment & Thread Digests",
            "Measured Latency": "5.94 ms p50 (.rtf) · 3.16 ms p50 (.eml)",
        },
        "pain_points": [
            (
                "Attorney-Client Privilege vs. SaaS Parsers",
                "Sending unredacted custodian `.pst` exports or `.wpd` draft briefs to third-party cloud OCR/extraction APIs creates outside-counsel data-handling risk. `vergedocs/airgap` runs inside your private Kubernetes or Docker subnet with outbound internet blocked.",
            ),
            (
                "Broken Statutory Symbols in Legacy WordPerfect",
                "Generic converters turn WordPerfect multi-byte character sets into mojibake, corrupting `§`, `¶`, and em-dashes in case citations. VergeDocs preserves UTF-8 statutory notation cleanly for downstream legal search.",
            ),
            (
                "Flattened Email Threads Lose Custodian Context",
                "Converting `.msg` or `.pst` archives into flat text blobs strips `From`, `To`, `CC`, UTC timestamps, folder paths, and attachment SHA-256 hashes needed for privilege logs and date-range filtering.",
            ),
        ],
        "workflow_steps": [
            (
                "Hash source evidence and stage inside your legal enclave",
                "Record SHA-256 checksums of custodian `.pst` containers and legacy `.wpd` shares, then route extraction requests exclusively to your internal `vergedocs/airgap` endpoint.",
                """# Launch zero-egress Airgap container for legal ingestion
docker run -d --name vergedocs-legal-airgap -p 127.0.0.1:8080:8080 \\
  --read-only --cap-drop=ALL --security-opt=no-new-privileges:true \\
  -e VERGEDOCS_LICENSE_KEY="$VERGEDOCS_LICENSE_KEY" \\
  vergedocs/airgap:latest""",
            ),
            (
                "Extract thread-ordered Markdown, RFC 5322 headers, and attachment manifests",
                "POST `.pst`, `.msg`, `.eml`, `.wpd`, or `.rtf` files to `/v1/extract` in memory. Receive clean section chunks with folder, sender, timestamp, and attachment digest metadata.",
                """import requests

with open("custodian_2025.pst", "rb") as fh:
    res = requests.post(
        "http://127.0.0.1:8080/v1/extract",
        files={"file": ("custodian_2025.pst", fh)},
        data={"chunk_size": "1500"},
        timeout=60,
    ).json()

print("Messages:", res["metadata"].get("messages_count"))
print("Chunks ready for vector store:", len(res["chunks"]))""",
            ),
            (
                "Evaluate .eml and .rtf extraction locally in the browser or MIT Open Core",
                "Test RFC 5322 thread splitting and attachment SHA-256 digests with synthetic eDiscovery data inside `/playground/` or via `pip install vergedocs`.",
                """pip install vergedocs
vergedocs extract custodian_thread.eml --json --out thread_audit.json""",
            ),
        ],
        "recommended_formats": [
            ("Outlook Archive (.pst)", "/formats/outlook-pst/"),
            ("Outlook Message (.msg)", "/formats/outlook-msg/"),
            ("WordPerfect (.wpd)", "/formats/wordperfect-wpd/"),
        ],
        "faqs": [
            (
                "Does VergeDocs Airgap log email subjects, filenames, or custodian names?",
                "No. By architecture, VergeDocs Airgap runs strictly in volatile RAM, suppresses filenames and document payloads from logs, and never writes uploaded bytes to persistent storage.",
            ),
            (
                "Can paralegals inspect individual .pst, .msg, or .wpd files without running Docker?",
                "Yes. VergeDocs Studio provides a standalone offline desktop viewer and exporter for Windows and Linux workstations.",
            ),
            (
                "Are password-protected .pst or .wpd exhibits bypassed?",
                "No. Encrypted files are reported cleanly in structured error metadata without attempting password cracking.",
            ),
        ],
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("Review Security Architecture", "/security/"),
        "related_links": [
            ("Extract Outlook .pst Offline", "/guides/extract-outlook-pst-ediscovery-markdown/"),
            ("Convert WordPerfect .wpd Archives", "/guides/convert-wordperfect-wpd-legal-archives/"),
            ("Security & Zero-Egress Posture", "/security/"),
        ],
    },
    {
        "slug": "construction-scheduling",
        "industry": "Construction, Engineering & Capital Projects",
        "category": "Capital Projects · Schedule Intelligence",
        "title": "Construction & EPC Schedule Parsing (.mpp, .xer, .vsdx) — VergeDocs",
        "description": "Extract Microsoft Project (.mpp) and Oracle Primavera P6 (.xer) WBS trees, critical path float, and Visio (.vsdx) engineering topologies into JSON and RAG Markdown without Windows COM or JVM.",
        "h1": "Decode Primavera P6 (.xer) & MS Project (.mpp) schedules without Windows COM or JVM.",
        "lead": "Owner-operators, EPC firms, and construction-claims teams review hundreds of subcontractor `.xer`, `.mpp`, and Visio `.vsdx` files every month. VergeDocs normalizes WBS hierarchies, driving predecessors, total float, and engineering diagrams into deterministic JSON and Markdown.",
        "metrics": {
            "Schedule Formats": ".mpp, .mpt, .xer, .vsdx, .vsd, .ods",
            "Measured Speed": "2.56 ms p50 (.xer) · 3.31 ms p50 (.vsdx)",
            "Runtime Dependencies": "0 JVM · 0 Windows COM · 0 Wine",
            "Schema Parity": "Normalized WBS, Float, Critical & Predecessors",
        },
        "pain_points": [
            (
                "Subcontractor Format Fragmentation (.xer vs .mpp)",
                "General contractors submit Primavera P6 `.xer` exports while specialty trades submit Microsoft Project `.mpp` schedules. VergeDocs normalizes both into structured task, WBS, and predecessor tables.",
            ),
            (
                "Broken Server-Side WINPROJ.EXE Automation",
                "Automating desktop Microsoft Project via COM fails in Linux containers and hangs on modal dialogs. VergeDocs Airgap parses `.mpp` OLE2 streams natively inside Linux Docker.",
            ),
            (
                "300 MB JVM Footprint Just to Read Schedules",
                "Shipping a Java runtime and MPXJ bridge inside Python AI microservices slows cold starts and complicates dependency management. VergeDocs Open Core parses `.xer` and `.vsdx` in pure Python/Node stdlib.",
            ),
        ],
        "workflow_steps": [
            (
                "Parse Primavera P6 (.xer) and Visio (.vsdx) natively in Open Core",
                "Run `pip install vergedocs` (or `npx vergedocs`) to extract `PROJWBS`, `TASK`, `TASKPRED`, `RSRC`, and Visio directed edges with zero external packages.",
                """from vergedocs import extract_file

xer = extract_file("substation_schedule.xer")
print("Tasks:", xer["metadata"]["task_count"], "Critical:", xer["metadata"]["critical_task_count"])

vsdx = extract_file("single_line_diagram.vsdx")
print("Edges:", vsdx["metadata"]["connector_count"])""",
            ),
            (
                "Add binary .mpp and .mdb project controls via Airgap Docker",
                "Deploy `vergedocs/airgap` inside your project-controls VPC to parse `.mpp` and Access `.mdb` cost databases on Linux without Windows licensing.",
                """curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@substation_upgrade.mpp" \\
  -F "chunk_size=1500" > mpp_parsed.json""",
            ),
            (
                "Index WBS-aware chunks into your schedule Q&A copilot",
                "Use `chunks` from VergeDocs output so every task retains its parent WBS path, duration, total float, and predecessor links inside vector search.",
                """# Export RAG-ready Markdown directly for project controls review
vergedocs extract substation_schedule.xer --markdown > schedule_brief.md""",
            ),
        ],
        "recommended_formats": [
            ("Primavera P6 (.xer)", "/formats/primavera-p6-xer/"),
            ("Microsoft Project (.mpp)", "/formats/ms-project-mpp/"),
            ("Microsoft Visio (.vsdx)", "/formats/ms-visio-vsdx/"),
        ],
        "faqs": [
            (
                "Can VergeDocs compare baseline vs monthly update .xer schedules?",
                "Yes. Because VergeDocs outputs deterministic JSON tables (`TASK`, `TASKPRED`, `PROJWBS`) keyed by `task_code` and `wbs_id`, Python diff scripts can track float erosion and logic changes across monthly updates.",
            ),
            (
                "Does .vsdx extraction preserve connector labels and direction?",
                "Yes. `FromSheet -> ToSheet` directed relationships and edge labels are extracted alongside shape coordinates and multi-page hierarchy.",
            ),
            (
                "Can project engineers test a .xer file before writing code?",
                "Yes. Drop any `.xer` file into `/playground/` to inspect parsed WBS tables, critical tasks, and Markdown locally in the browser.",
            ),
        ],
        "primary_cta": ("Try .xer in Playground", "/playground/"),
        "secondary_cta": ("VergeDocs vs MPXJ", "/compare/vergedocs-vs-mpxj/"),
        "related_links": [
            ("Extract P6 .xer Critical Path in Python", "/guides/extract-primavera-p6-xer-critical-path-python/"),
            ("Parse .mpp Without Windows COM", "/guides/parse-ms-project-mpp-without-windows-com/"),
            ("Normalize .xer & .mpp Schemas", "/guides/primavera-xer-vs-ms-project-mpp-schema-normalization/"),
        ],
    },
    {
        "slug": "healthcare-hipaa-rag",
        "industry": "Healthcare & Clinical Operations",
        "category": "Healthcare IT · Zero-Egress & M365",
        "title": "Healthcare & Clinical RAG + Scan-to-Email Infrastructure — VergeDocs",
        "description": "Keep PHI strictly inside your VPC with zero-egress Airgap parsing for Access (.mdb/.accdb), Visio (.vsdx), Publisher (.pub), and local M365 Scan Relay for clinic MFPs.",
        "h1": "Keep clinical archives, Access DBs & clinic scans inside your own perimeter.",
        "lead": "Hospitals, clinics, and health-tech vendors manage decades of legacy Access `.mdb`/`.accdb` registries, Visio facility/HL7 diagrams, `.pub` patient handouts, and M365 `535 5.7.139` scanner outages. VergeDocs runs entirely on your own infrastructure so patient and operational data never transits external SaaS relays.",
        "metrics": {
            "Clinical Formats": ".mdb, .accdb, .vsdx, .pub, .ods, .xps, .msg",
            "PHI / Data Flow": "100% VPC-Local or Workstation-Local (0 External Calls)",
            "Copier / Fax Fix": "On-Prem Scan Relay (Direct to Your M365 Tenant)",
            "Compliance Posture": "Self-Hosted Software · BAA-Free Local Execution",
        },
        "pain_points": [
            (
                "Clinical MFPs Failing M365 Basic Auth (`535 5.7.139`)",
                "Referral desks and medical-records rooms rely on older Ricoh, HP, and Xerox MFPs for Scan-to-Email. Routing scanned patient records through third-party cloud SMTP relays expands compliance scope; VergeDocs Scan Relay runs locally on your LAN.",
            ),
            (
                "Legacy Access Clinical Registries on Linux Servers",
                "Departmental `.mdb` and `.accdb` tracking databases lock structured patient/device logs inside binary Jet/ACE pages that Linux AI workers cannot query via ODBC.",
            ),
            (
                "October 2026 Publisher EOL for Patient Education Flyers",
                "Outpatient clinics store hundreds of multilingual `.pub` care instructions and intake forms. Publisher Rescue converts entire folders offline into accessible PDF and editable DOCX.",
            ),
        ],
        "workflow_steps": [
            (
                "Deploy VergeDocs Airgap inside your healthcare VPC",
                "Run `vergedocs/airgap` with `--read-only` and deny-all egress NetworkPolicies so clinical operations data never leaves your controlled cluster.",
                """# Kubernetes / Docker zero-egress deployment check
docker run -d --name vergedocs-hipaa-airgap -p 127.0.0.1:8080:8080 \\
  --read-only --cap-drop=ALL \\
  -e VERGEDOCS_LICENSE_KEY="$VERGEDOCS_LICENSE_KEY" \\
  vergedocs/airgap:latest""",
            ),
            (
                "Restore clinic Scan-to-Email without third-party SMTP clouds",
                "Run VergeDocs Scan Relay on an internal Windows/Linux host, restrict `allowed_client_ips` to clinic MFP subnets, and forward directly to your Microsoft 365 tenant via OAuth 2.0 Graph.",
                """# Point clinic MFPs to local Scan Relay :2525 (0 cloud middlemen)
# Relay authenticates to Entra ID Mail.Send scoped strictly to clinic-scans@healthorg.example""",
            ),
            (
                "Convert patient .pub handouts offline after Publisher’s retirement",
                "Run Publisher Rescue on a local admin workstation to convert clinical `.pub` libraries to PDF and DOCX without uploading files to external websites.",
                """publisher-rescue convert "D:\\Clinic_Handouts" --output "D:\\Migrated_Handouts" --formats pdf,docx --recursive""",
            ),
        ],
        "recommended_formats": [
            ("Microsoft Access (.accdb)", "/formats/ms-access-accdb/"),
            ("Microsoft Publisher (.pub)", "/formats/ms-publisher-pub/"),
            ("XPS / OXPS Spools (.xps)", "/formats/xps-oxps/"),
        ],
        "faqs": [
            (
                "Does VergeDocs require a BAA for Airgap or desktop tools?",
                "VergeDocs Airgap, Scan Relay, Publisher Rescue, and 1099 Converter are self-hosted software running strictly on your own hardware or VPC — VergeDocs never receives, hosts, or accesses your data.",
            ),
            (
                "Does Scan Relay store scanned patient PDFs on disk?",
                "No. Scan Relay processes MIME attachments in memory and immediately discards them once Microsoft Graph returns HTTP 202 Accepted.",
            ),
            (
                "Can we migrate legacy .mdb clinical logs into DuckDB or SQLite on Linux?",
                "Yes. VergeDocs Airgap extracts typed tables from `.mdb` and `.accdb` directly over HTTP JSON for immediate SQLite/DuckDB loading.",
            ),
        ],
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("Explore Scan Relay", "/tools/scan-relay/"),
        "related_links": [
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
            ("Query Access DBs on Linux Docker", "/guides/query-legacy-access-mdb-accdb-linux-docker/"),
            ("MSP & IT Scan Relay Solution", "/solutions/msp-copier-scan-relay/"),
        ],
    },
    {
        "slug": "defense-itar-airgap",
        "industry": "Defense, Aerospace & Regulated Infrastructure",
        "category": "SCIF / ITAR · Disconnected Enclaves",
        "title": "Defense, ITAR & Disconnected Enclave Document Parsing — VergeDocs",
        "description": "Zero-egress, offline-licensed Docker container (vergedocs/airgap) with embedded Ed25519 verification and signed OCI tarballs for SCIF, FedRAMP boundary, and OT enclaves.",
        "h1": "Zero-egress document parsing built for ITAR, SCIF & disconnected enclaves.",
        "lead": "Classified networks, defense primes, utilities, and OT environments cannot permit outbound license heartbeats, telemetry beacons, or SaaS API uploads. VergeDocs Airgap ships as a deterministic, non-root Linux container verified by offline Ed25519 cryptographic keys.",
        "metrics": {
            "Outbound Network Calls": "0 (Works under --network=none)",
            "License Verification": "Embedded Ed25519 Public Key (Offline)",
            "Supported Formats": "19 Total Formats (.mpp, .xer, .vsdx, .pst, .mdb, .wpd...)",
            "Hardened Container": "Read-Only RootFS · UID 10001 · cap_drop ALL",
        },
        "pain_points": [
            (
                "License Phone-Home Breaks Disconnected Enclaves",
                "Most enterprise parsers fail startup or expire after 24 hours if they cannot reach a vendor SaaS licensing server. VergeDocs Airgap validates signed `vd_airgap_v1` tokens strictly in memory.",
            ),
            (
                "Massive Multi-Gigabyte OCR Containers Fail Airgap Security Audits",
                "Containers bundling LibreOffice, Poppler, JDK, and unpinned HuggingFace model weights expand CVE surface area. VergeDocs ships lean deterministic parsers with minimal system surface.",
            ),
            (
                "Engineering Topologies & Program Schedules Locked in Binaries",
                "Program schedules (`.mpp`, `.xer`), network/architecture diagrams (`.vsdx`), and legacy subsystem tables (`.mdb`, `.xps`) must stay inside the enclave while feeding internal mission AI.",
            ),
        ],
        "workflow_steps": [
            (
                "Import signed OCI container tarball into your private registry",
                "Enterprise Unlimited Airgap licenses include signed OCI image tarballs and SHA-256 manifests for sneakernet transfer across air-gapped security boundaries.",
                """# Verify SHA-256 manifest and load OCI tarball inside disconnected enclave
sha256sum -c vergedocs-airgap-oci.sha256
docker load -i vergedocs-airgap-oci.tar""",
            ),
            (
                "Run under strict deny-all Kubernetes NetworkPolicy and read-only FS",
                "Mount your offline Ed25519 license token via Kubernetes Secret and enforce zero egress at the CNI layer.",
                """docker run -d --name vergedocs-enclave \\
  --network=internal-enclave --read-only \\
  --user 10001:10001 --cap-drop=ALL \\
  --security-opt=no-new-privileges:true \\
  -e VERGEDOCS_LICENSE_KEY="$VERGEDOCS_LICENSE_KEY" \\
  vergedocs/airgap:latest""",
            ),
            (
                "Verify health, license posture, and deterministic extraction",
                "Confirm `airgap_mode: true` and `license_verified: true` on `/v1/health` before connecting internal RAG indexers.",
                """curl -s http://127.0.0.1:8080/v1/health
# {"status":"ok","airgap_mode":true,"license_verified":true,"formats_count":19}""",
            ),
        ],
        "recommended_formats": [
            ("Microsoft Project (.mpp)", "/formats/ms-project-mpp/"),
            ("Microsoft Visio (.vsdx)", "/formats/ms-visio-vsdx/"),
            ("Primavera P6 (.xer)", "/formats/primavera-p6-xer/"),
        ],
        "faqs": [
            (
                "Does VergeDocs Airgap download any model weights or schemas at runtime?",
                "Never. Every parser and schema validator is compiled/packaged inside the container image with zero runtime downloads.",
            ),
            (
                "How is annual renewal handled in a physically disconnected SCIF?",
                "We issue a new offline Ed25519-signed license string via your procurement contact; swap the environment variable or Kubernetes Secret with zero network connectivity required.",
            ),
            (
                "Can we run Open Core MIT formats without a commercial license first?",
                "Yes. `pip install vergedocs` and `npx vergedocs` provide 13 native formats under MIT with zero network dependencies, and `vergedocs/airgap` supports local `VERGEDOCS_EVAL_MODE=1` evaluation.",
            ),
        ],
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("Ed25519 License Architecture", "/guides/ed25519-offline-airgap-license-verification/"),
        "related_links": [
            ("Kubernetes Zero-Egress NetworkPolicy", "/guides/kubernetes-networkpolicy-zero-egress-document-parser/"),
            ("Ed25519 Offline License Guide", "/guides/ed25519-offline-airgap-license-verification/"),
            ("Security & Trust Center", "/security/"),
        ],
    },
    {
        "slug": "accounting-tax-1099",
        "industry": "Accounting, CPA Firms & Payroll Operations",
        "category": "Tax Compliance · IRS FIRE to IRIS",
        "title": "CPA & Payroll 1099 FIRE-to-IRIS Conversion & Audit — VergeDocs",
        "description": "Validate 750-byte IRS Publication 1220 FIRE files, verify Box 1 control tie-outs to the exact cent, preserve leading-zero ZIPs/TINs, and convert offline to IRS IRIS CSV/XML.",
        "h1": "IRS FIRE-to-IRIS 1099 conversion & reconciliation — zero SSN cloud uploads.",
        "lead": "Legacy ERPs, municipal finance suites, and property-management software still emit fixed-width 750-byte IRS Publication 1220 FIRE `.txt` files even as the IRS transitions filers to IRIS. VergeDocs 1099 Converter validates and converts your batches strictly on your local workstation.",
        "metrics": {
            "Supported Forms": "1099-NEC, MISC, INT, DIV, R, K, B, S, C, Q",
            "SSN / TIN Privacy": "100% Workstation-Local (0 Bytes Uploaded)",
            "Math Verification": "Exact Integer-Cent B-to-C Control Tie-Out",
            "Pricing": "$49 Standard · $149 Practice (5 seats / firm) (One-Time)",
        },
        "pain_points": [
            (
                "Excel Strips Leading Zeros From TINs & Northeast ZIPs",
                "Opening a CSV or fixed-width export in Excel silently turns `01851` into `1851` and `012345678` into an 8-digit TIN, causing immediate IRS IRIS schema rejections.",
            ),
            (
                "Third-Party Web Converters Violate CPA Firm WISPs",
                "Uploading unencrypted recipient names, SSNs, and EINs to browser SaaS utilities exposes sensitive taxpayer PII outside your firm's Written Information Security Plan.",
            ),
            (
                "Silent Penny Variances Between B-Records and C-Records",
                "Legacy ERP truncation bugs cause Payee B-Record sums to drift from Payer C-Record totals. VergeDocs computes exact integer-cent reconciliation before export.",
            ),
        ],
        "workflow_steps": [
            (
                "Test synthetic FIRE files in the browser or MIT Open Core CLI",
                "Verify 750-byte record structure and integer-cent tie-outs locally in `/playground/` or via `pip install vergedocs` (which masks TINs by default for safe engineering audits).",
                """pip install vergedocs
vergedocs extract sample_fire_1099_nec.txt --json --out fire_audit.json""",
            ),
            (
                "Run VergeDocs 1099 Converter offline for production IRIS exports",
                "For real taxpayer batches requiring unmasked 9-digit TINs and quoted ZIP strings, convert locally on Windows with zero internet egress.",
                """# Workstation-local conversion checklist:
# 1. Load 750-byte Pub. 1220 .txt file
# 2. Confirm PASS on Box 1–18 B-Record == C-Record integer-cent tie-out
# 3. Export IRIS Taxpayer Portal CSV or A2A XML with quoted "0xxxx" ZIPs""",
            ),
            (
                "Resolve form-specific mappings and IRIS rejection codes",
                "Consult our 18 form-by-form FIRE-to-IRIS field mappings and Pub. 1220 rejection-code guides under `/1099/` before submitting.",
                """# Quick CSV audit check: confirm zero truncated 5-digit ZIP codes
python -c 'import csv; r=list(csv.DictReader(open("iris_export.csv"))); print(sum(len(x["RecipientZIP"])<5 for x in r))'""",
            ),
        ],
        "recommended_formats": [
            ("IRS FIRE Pub. 1220", "/formats/irs-fire-1099/"),
            ("OpenDocument (.ods)", "/formats/opendocument-ods/"),
            ("MS Access (.accdb)", "/formats/ms-access-accdb/"),
        ],
        "faqs": [
            (
                "Why does VergeDocs 1099 Converter cost $49 one-time instead of per-form?",
                "Accounting teams shouldn't pay per-recipient SaaS tolls just to translate a file their own ERP already generated. Pay once ($49 Standard or $149 Practice (5 seats / firm)) and convert unlimited filings locally.",
            ),
            (
                "Does it handle Combined Federal/State Filing (CF/SF) K-Records?",
                "Yes. K-Record state totals and state payer codes are parsed, reconciled, and mapped cleanly during FIRE-to-IRIS conversion.",
            ),
            (
                "Can we validate files before purchasing?",
                "Yes — test synthetic data in `/playground/` (100% browser-local) or audit structure with MIT Open Core `vergedocs`.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("Get 1099 Converter ($49 / $149)", "/tools/1099-converter/"),
        "secondary_cta": ("Browse 18 1099 & IRIS Guides", "/1099/"),
        "related_links": [
            ("1099-NEC FIRE-to-IRIS Mapping", "/1099/1099-nec-fire-to-iris-mapping/"),
            ("B-Record TIN & Name Control Rejections", "/1099/fire-b-record-tin-name-control-rejection/"),
            ("IRS FIRE to IRIS Walkthrough", "/guides/irs-fire-to-iris-1099-conversion-guide/"),
        ],
    },
    {
        "slug": "msp-copier-scan-relay",
        "industry": "Managed Service Providers (MSPs) & Enterprise IT",
        "category": "Microsoft 365 · SMTP 535 5.7.139 Fix",
        "title": "MSP & IT Fleet Scan-to-Email Rescue for M365 SMTP 535 5.7.139 — VergeDocs",
        "description": "Eliminate Exchange Online 535 5.7.139 Basic Auth scan failures across Ricoh, Canon, HP, Xerox, Konica Minolta, Brother, and Kyocera fleets with local OAuth 2.0 Graph relays.",
        "h1": "Restore Scan-to-Email across every client copier fleet — zero monthly SaaS tax.",
        "lead": "Microsoft 365's retirement of SMTP Basic Auth (`535 5.7.139`) bricks Scan-to-Email on thousands of perfectly functional office MFPs. Instead of paying per-tenant monthly SMTP2GO/SendGrid fees or weakening Conditional Access, MSPs deploy VergeDocs Scan Relay locally on each client LAN.",
        "metrics": {
            "Copier Compatibility": "Ricoh, Canon, HP, Xerox, Konica, Brother, Kyocera, Sharp+",
            "Auth Upstream": "Entra ID OAuth 2.0 + Microsoft Graph Mail.Send",
            "LAN Security": "Strict Copier Static IP Allowlist · 0 Attachment Disk Storage",
            "MSP Pricing": "$99 Single Site · $149 Office · $290 Multi-Site · $625 MSP Unlimited",
        },
        "pain_points": [
            (
                "Recurring Per-Client SMTP SaaS Subscriptions",
                "Cloud SMTP relays charge monthly recurring fees per client or message tier and route sensitive HR/legal scans through third-party servers. Scan Relay is a one-time perpetual license with zero middleman.",
            ),
            (
                "Legacy Firmware Cannot Speak OAuth 2.0 or TLS 1.3",
                "Older Ricoh MP, Xerox WorkCentre, and Konica Minolta bizhub devices have reached firmware EOL and only speak plain LAN SMTP or TLS 1.0. Scan Relay bridges the LAN hop cleanly to modern Graph TLS 1.3.",
            ),
            (
                "Direct Send Port 25 Blocks & Anti-Spoofing Rejections",
                "ISP outbound port 25 filtering, dynamic WAN IPs, and external-recipient limitations break Exchange Online Direct Send across small-office clients.",
            ),
        ],
        "workflow_steps": [
            (
                "Create a scoped Entra ID App Registration per client tenant",
                "Register an Entra app with Graph `Mail.Send` and lock it via Exchange Application RBAC (`New-ManagementRoleAssignment`) strictly to `scans@clientdomain.com`.",
                """New-ServicePrincipal -AppId "<APP_ID>" -ObjectId "<ENTERPRISE_OBJECT_ID>"
New-ManagementRoleAssignment -App "<APP_ID>" -Role "Application Mail.Send" \\
  -CustomResourceScope "scans@clientdomain.com" """,
            ),
            (
                "Deploy Scan Relay as a lightweight Windows Service or Linux container",
                "Run Scan Relay on an existing on-prem server, Hyper-V/VMware guest, or tiny Linux host with `allowed_client_ips` restricted to copier static IPs.",
                """# Verify local relay listener and test delivery before touching the MFP
python -c 'import smtplib; s=smtplib.SMTP("192.168.10.15",2525); s.sendmail("scans@client.com",["it@client.com"],"Subject: OK\\r\\n\\r\\nGraph relay ready")'""",
            ),
            (
                "Re-point client copier web consoles using brand-specific instructions",
                "Follow our 30 brand-and-model rescue guides under `/copiers/` for Ricoh Web Image Monitor, Canon Remote UI, HP EWS, Xerox CentreWare, and Kyocera Command Center RX.",
                """# Standard MFP LAN SMTP settings:
# SMTP Server: 192.168.10.15 (local Scan Relay host)
# Port:        2525
# Auth:        Disabled on LAN hop (enforced via IP allowlist on relay)""",
            ),
        ],
        "recommended_formats": [
            ("XPS / OXPS Spools (.xps)", "/formats/xps-oxps/"),
            ("Outlook Message (.msg)", "/formats/outlook-msg/"),
            ("Microsoft Publisher (.pub)", "/formats/ms-publisher-pub/"),
        ],
        "faqs": [
            (
                "Which Scan Relay license fits an MSP managing 20+ SMB clients?",
                "Multi-Site ($290 one-time) covers up to 250 MFPs within one organization, while MSP Unlimited ($625 one-time) covers unlimited client sites permanently with zero recurring fees.",
            ),
            (
                "Does Scan Relay require opening inbound firewall ports from the internet?",
                "No. All connections to Microsoft Graph are outbound HTTPS (`443`) from your local relay host. Port `2525` stays strictly inside the client's printer/server VLAN.",
            ),
            (
                "How does Scan Relay compare to SMTP2GO?",
                "See our side-by-side breakdown at `/compare/vergedocs-vs-smtp2go-scan-relay/`.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("Get Scan Relay ($99–$625)", "/tools/scan-relay/"),
        "secondary_cta": ("Browse 30 Copier Brand Guides", "/copiers/"),
        "related_links": [
            ("Browse All 30 Copier Brand Guides", "/copiers/"),
            ("Scan Relay vs SMTP2GO", "/compare/vergedocs-vs-smtp2go-scan-relay/"),
            ("Fix M365 535 5.7.139 Walkthrough", "/guides/fix-microsoft-365-535-5-7-139-copier-scan/"),
        ],
    },
]
