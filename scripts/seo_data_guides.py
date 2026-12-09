"""Structured content definitions for the 10 VergeDocs Technical Rescue & Migration Guides."""

from __future__ import annotations

GUIDES: list[dict] = [
    {
        "slug": "fix-microsoft-365-535-5-7-139-copier-scan",
        "category": "Microsoft 365 · IT & MSP Rescue",
        "read_time": "6 min technical guide",
        "title": "How to Fix Microsoft 365 Error 535 5.7.139 on Legacy Copiers & Scanners — VergeDocs",
        "description": "Step-by-step IT admin guide to resolve Exchange Online SMTP AUTH 535 5.7.139 errors on Ricoh, HP, Xerox, Canon, and Konica Minolta MFPs using a local OAuth 2.0 Graph relay.",
        "h1": "Fix Microsoft 365 <code>535 5.7.139</code> on legacy copiers and scanners.",
        "lead": "Exchange Online's retirement of SMTP Basic Authentication breaks Scan-to-Email across older Ricoh, HP, Xerox, Konica Minolta, Brother, and Canon MFPs that cannot speak OAuth 2.0. Here is how to diagnose `535 5.7.139` and restore scanning permanently with a local LAN-to-Microsoft-Graph relay.",
        "summary_box": (
            "Root Cause",
            "Error 535 5.7.139 Authentication unsuccessful, basic authentication is disabled occurs when a copier submits a plain username/password to smtp.office365.com:587 after Security Defaults, Conditional Access, or tenant SMTP AUTH retirement blocks Basic Auth.",
        ),
        "steps": [
            (
                "Confirm the exact SMTP rejection in copier logs or PowerShell",
                "Verify whether the failure is tenant-wide Basic Auth disablement (`535 5.7.139`), MFA enforcement, or a stale App Password. Avoid weakening Conditional Access policies just to keep a single copier alive.",
                """# Quick Exchange Online verification (ExchangeOnlineManagement module)
Get-TransportConfig | Select-Object SmtpClientAuthenticationDisabled
Get-CASMailbox -Identity "scans@yourdomain.com" | Select-Object SmtpClientAuthenticationDisabled""",
            ),
            (
                "Create a scoped Microsoft Entra ID App Registration (Mail.Send)",
                "In Microsoft Entra admin center, register an application (e.g., `VergeDocs-Scan-Relay`), grant Application permission `Mail.Send` on Microsoft Graph, grant admin consent, and create a client secret. Restrict the app to ONLY the single scanner mailbox using Exchange RBAC for Applications.",
                """# Scope the Entra app strictly to the dedicated scanner mailbox (least privilege)
New-ServicePrincipal -AppId "<ENTRA_APP_ID>" -ObjectId "<ENTERPRISE_APP_OBJECT_ID>"
New-ManagementRoleAssignment -App "<ENTRA_APP_ID>" \\
  -Role "Application Mail.Send" \\
  -CustomResourceScope "scans@yourdomain.com" """,
            ),
            (
                "Deploy a local LAN SMTP-to-Graph relay (Windows Service, Linux, or Docker)",
                "Run VergeDocs Scan Relay on any existing internal Windows Server, Linux VM, or Docker host. Lock `allowed_client_ips` strictly to your copier static IPs so unauthorized workstations cannot use the relay.",
                """# relay.json (local LAN listener -> Microsoft Graph OAuth 2.0)
{
  "listen_host": "0.0.0.0",
  "listen_port": 2525,
  "allowed_client_ips": ["192.168.10.41", "192.168.10.42"],
  "tenant_id": "<YOUR_TENANT_ID>",
  "client_id": "<YOUR_APP_CLIENT_ID>",
  "client_secret": "<YOUR_CLIENT_SECRET>",
  "sender_mailbox": "scans@yourdomain.com"
}""",
            ),
            (
                "Re-point the copier web console to your local relay IP and test",
                "Open the MFP web admin panel (Web Image Monitor, Embedded Web Server, or CentreWare), set SMTP Server to your local relay host IP, set Port to `2525`, disable external SMTP Auth on the LAN hop, and send a test scan.",
                """# Test local relay delivery from the same subnet before touching the copier
python -c '
import smtplib
with smtplib.SMTP("192.168.10.15", 2525, timeout=10) as s:
    s.sendmail("scans@yourdomain.com", ["it-admin@yourdomain.com"],
               "Subject: Scan Relay Test\\r\\n\\r\\nOAuth 2.0 Graph handoff OK.")
print("Relay accepted message")
'""",
            ),
        ],
        "checklist": [
            "Copier assigned a static LAN IP (or DHCP reservation) listed in `allowed_client_ips`.",
            "Entra ID app scoped with Exchange Application RBAC to ONLY `scans@yourdomain.com`.",
            "Local firewall allows TCP `2525` strictly from the printer VLAN — never exposed to the public internet.",
            "Zero scanned PDF attachments persisted to disk after Graph API HTTP 202 acceptance.",
            "Test scan confirmed in recipient mailbox with valid SPF/DKIM/DMARC pass (native M365 send).",
        ],
        "faqs": [
            (
                "Why not just use Microsoft 365 Direct Send on port 25?",
                "Direct Send requires a static public IP, breaks if you need to scan to external recipients, frequently gets blocked by ISP outbound port 25 filtering, and increasingly faces stricter Exchange Online anti-spoofing policies.",
            ),
            (
                "Will this work on 10-year-old Ricoh, Konica Minolta, or HP copiers that only support TLS 1.0 or plain LAN SMTP?",
                "Yes. Because the legacy copier only talks to VergeDocs Scan Relay over your isolated local LAN, the relay handles modern TLS 1.3 and OAuth 2.0 token negotiation with Microsoft Graph.",
            ),
            (
                "Does Scan Relay charge a monthly subscription per copier?",
                "No. VergeDocs Scan Relay is licensed once perpetually ($99 Single Site, $249 Multi-Site, or $399–$625 for MSPs) with zero recurring cloud relay fees.",
            ),
        ],
        "primary_cta": ("View VergeDocs Scan Relay", "/tools/scan-relay/"),
        "secondary_cta": ("Scan Relay vs SMTP2GO", "/compare/vergedocs-vs-smtp2go-scan-relay/"),
        "related_links": [
            ("VergeDocs Scan Relay vs SMTP2GO", "/compare/vergedocs-vs-smtp2go-scan-relay/"),
            ("VergeDocs Scan Relay Product Page", "/tools/scan-relay/"),
            ("All Pricing & Licenses", "/pricing/#tools"),
        ],
    },
    {
        "slug": "microsoft-publisher-october-2026-eol-migration",
        "category": "Microsoft 365 · October 2026 EOL",
        "read_time": "7 min migration playbook",
        "title": "Microsoft Publisher October 2026 End-of-Life: Offline Bulk .pub Migration Guide — VergeDocs",
        "description": "Complete migration playbook for the October 2026 Microsoft Publisher End-of-Life: inventory .pub shares, pick PDF vs DOCX vs PPTX targets, and bulk-convert folders offline.",
        "h1": "Microsoft Publisher October 2026 EOL: Bulk-migrate <code>.pub</code> archives offline.",
        "lead": "Microsoft Publisher reaches End-of-Life in October 2026 and will be removed from Microsoft 365 subscriptions — meaning existing `.pub` files will no longer open in Office. Follow this repeatable 4-step inventory and offline bulk-conversion playbook before the cutoff.",
        "summary_box": (
            "Migration Reality Check",
            "Do not wait until October 2026 to discover 4,000 buried .pub newsletters, HR forms, and municipal flyers on shared drives. Convert permanent records to PDF, editable text templates to DOCX, and visual flyers to PPTX — strictly offline so internal documents never hit public web converters.",
        ),
        "steps": [
            (
                "Inventory every .pub file across file shares and SharePoint exports",
                "Before converting anything, run a read-only PowerShell audit across shared network drives to count files, total gigabytes, and last-modified timestamps.",
                """# Read-only PowerShell inventory of all .pub files on a network share
Get-ChildItem -Path "\\\\fileserver\\SharedDocs" -Filter "*.pub" -Recurse -ErrorAction SilentlyContinue |
  Select-Object FullName, Length, LastWriteTime |
  Export-Csv -Path "pub_inventory_2026.csv" -NoTypeInformation

# Print quick summary count
(Import-Csv "pub_inventory_2026.csv").Count""",
            ),
            (
                "Map each folder to the right archival target (PDF vs DOCX vs PPTX)",
                "Pick the right target format up front to set realistic staff expectations: use PDF for fixed-layout historical archives, DOCX for text-heavy handbooks and policies that need Word editing, and PPTX for visual flyers, posters, and church/school bulletins.",
                """# Recommended folder-to-format mapping:
# /Archive/Newsletters_2014_2024/  -> PDF  (exact fixed-page preservation)
# /HR/Employee_Handbooks/          -> DOCX (reflowable Word text + embedded images)
# /Communications/Event_Flyers/    -> PPTX (positioned visual frames on slides)""",
            ),
            (
                "Run offline recursive folder conversion with audit reporting",
                "Use VergeDocs Publisher Rescue locally on a Windows workstation or file-migration VM to convert entire directory trees with zero cloud uploads and an automatic CSV audit log.",
                """# Offline CLI batch conversion (0 outbound network requests)
publisher-rescue convert "D:\\Archive\\Communications" \\
  --output "D:\\Migrated\\Communications" \\
  --formats pdf,docx,pptx \\
  --recursive \\
  --report "D:\\Migrated\\migration_report.csv" """,
            ),
            (
                "Verify spot samples and index converted archives for enterprise search",
                "Check `migration_report.csv` for any password-protected or corrupt OLE2 files, verify 5–10 representative documents with department owners, and optionally index story text via VergeDocs Airgap for internal RAG.",
                """# Verify zero failed files in the migration CSV audit report
python -c '
import csv
rows = list(csv.DictReader(open("D:/Migrated/migration_report.csv")))
failed = [r for r in rows if r["status"] != "ok"]
print(f"Total: {len(rows)} | Succeeded: {len(rows)-len(failed)} | Failed: {len(failed)}")
'""",
            ),
        ],
        "checklist": [
            "Complete `.pub` inventory exported from all file shares, SharePoint sites, and OneDrive folders.",
            "Original `.pub` source folders kept read-only as a cold backup until department sign-off.",
            "Sensitive HR, municipal, or donor `.pub` files converted strictly offline (zero third-party web upload sites).",
            "Spot-check complex multi-column flyers in PDF and PPTX before retiring Publisher seats.",
            "`migration_report.csv` archived alongside the converted folder for IT compliance sign-off.",
        ],
        "faqs": [
            (
                "Why shouldn't staff upload .pub files to free online conversion websites?",
                "Organization `.pub` folders routinely contain internal HR forms, donor lists, student rosters, and proprietary price sheets. Free web converters upload those files to unknown external servers and rarely support recursive folder batches.",
            ),
            (
                "Will Publisher Rescue preserve exact column wraps when converting to DOCX?",
                "PDF preserves fixed print geometry best. DOCX intentionally reflows story text, headings, tables, and embedded images into clean editable Word paragraphs so staff can maintain documents going forward without wrestling broken text boxes.",
            ),
            (
                "What does Publisher Rescue cost for a school, church, or enterprise team?",
                "Perpetual one-time licenses start at $49 (Solo), $149 (Team), and $299 (Organization Unlimited) — with zero recurring subscription.",
            ),
        ],
        "primary_cta": ("View Publisher Rescue ($49–$299)", "/tools/publisher-rescue/"),
        "secondary_cta": ("Publisher (.pub) Format Spec", "/formats/ms-publisher-pub/"),
        "related_links": [
            ("Microsoft Publisher (.pub) Format Spec", "/formats/ms-publisher-pub/"),
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("VergeDocs Publisher Rescue Page", "/tools/publisher-rescue/"),
        ],
    },
    {
        "slug": "irs-fire-to-iris-1099-conversion-guide",
        "category": "Tax & Payroll · IRS Pub. 1220",
        "read_time": "6 min technical guide",
        "title": "IRS FIRE Publication 1220 to IRIS 1099 Conversion Guide (Zero SSN Uploads) — VergeDocs",
        "description": "How CPAs, controllers, and payroll engineers validate 750-byte IRS FIRE 1099 files and convert them to IRS IRIS CSV/XML offline without Excel leading-zero bugs or cloud PII leaks.",
        "h1": "Convert IRS FIRE 750-byte 1099 files to IRIS locally — zero SSN uploads.",
        "lead": "Legacy ERP and accounting systems still emit fixed-width IRS Publication 1220 FIRE `.txt` batches even as the IRS migrates filers to the IRIS portal. This guide walks through local 750-byte record verification, Box 1 control tie-outs, leading-zero safety, and offline IRIS export.",
        "summary_box": (
            "Critical Compliance Rule",
            "Never open raw 1099 files in Excel (it strips leading zeros from TINs and ZIP codes like 01851) and never upload taxpayer SSNs to ad-hoc online file converters. Run validation and conversion strictly on your workstation.",
        ),
        "steps": [
            (
                "Verify fixed 750-byte record geometry and T/A/B/C/F sequence",
                "Every logical line in a valid IRS Pub. 1220 FIRE file must be exactly 750 bytes (excluding CR/LF) and begin with a valid record indicator (`T` Transmitter, `A` Payer, `B` Payee, `C` End of Payer, optional `K` State, `F` End of Transmission).",
                """# Zero-dependency local structural audit using MIT-licensed VergeDocs CLI
pip install vergedocs
vergedocs extract irs_fire_1099_nec.txt --json --out fire_audit.json

# Note: CLI masks TINs by default (***-**-XXXX) so audit JSON is safe to inspect""",
            ),
            (
                "Reconcile exact integer-cent B-Record sums against C-Record totals",
                "Floating-point math causes penny rounding errors on large 1099 runs. Verify that the exact integer-cent sum of every Payee B-Record Box 1 amount equals the Payer C-Record control total before touching IRIS.",
                """# Inspect reconciliation tie-out from VergeDocs output
python -c '
import json
doc = json.load(open("fire_audit.json"))
m = doc["metadata"]
print("Records:", m["record_counts"])
print("Box 1 Total USD:", m["box_1_total_usd"])
print("Control Tie-Out Passed:", m["control_tie_out_passed"])
'""",
            ),
            (
                "Convert offline to IRS IRIS CSV/XML with leading zeros intact",
                "For actual IRS IRIS Taxpayer Portal uploads (which require unmasked 9-digit TINs), run VergeDocs 1099 Converter locally on your Windows workstation so SSNs and EINs never traverse any external network.",
                """# Workstation-local FIRE -> IRIS conversion (0 bytes transmitted)
# 1. Launch VergeDocs 1099 Converter (or CLI)
# 2. Select Pub. 1220 input file -> confirms 750-byte width + C-Record tie-out
# 3. Export IRIS CSV / XML with text-quoted ZIPs ("01851") and 9-digit TINs""",
            ),
            (
                "Archive the tie-out report and purge working copies per your WISP",
                "Save the control reconciliation report in your tax workpapers, upload the generated IRIS CSV directly into the official IRS IRIS portal, and delete temporary exports according to your firm's Written Information Security Plan.",
                """# Verify zero truncated ZIP codes (< 5 digits) in exported IRIS CSV
python -c '
import csv
rows = list(csv.DictReader(open("iris_1099_nec_export.csv", encoding="utf-8", newline="")))
bad_zips = [r for r in rows if len(r.get("RecipientZIP", "").strip()) < 5]
print("Truncated ZIPs found:", len(bad_zips))
'""",
            ),
        ],
        "checklist": [
            "Every record confirmed at exact 750-byte width (`T`, `A`, `B`, `C`, `F`).",
            "Sum of Payee B-Record amounts matches Payer C-Record control totals to the exact cent.",
            "Northeast ZIP codes (`0xxxx`) and 9-digit TINs preserved strictly as strings — never auto-formatted by Excel.",
            "Zero taxpayer SSNs uploaded to third-party web converters or AI chat windows.",
            "Test file verified cleanly in `/playground/` (using synthetic test data) or local VergeDocs 1099 Converter.",
        ],
        "faqs": [
            (
                "Can I test the FIRE parser safely before buying VergeDocs 1099 Converter?",
                "Yes. Open `/playground/` and click the built-in synthetic IRS FIRE 1099 sample (or test your own file 100% locally in your browser — zero uploads) to see live tie-out verification and leading-zero preservation.",
            ),
            (
                "Why does the Open Core CLI mask TINs while 1099 Converter exports full TINs?",
                "The MIT Open Core CLI is designed for engineering audits and RAG pipelines, so it masks SSNs/EINs (`***-**-XXXX`) by default to prevent accidental PII leaks into vector indexes. VergeDocs 1099 Converter is built for local CPA/payroll IRIS filing where unmasked TINs are required locally.",
            ),
            (
                "Does VergeDocs 1099 Converter work on air-gapped accounting workstations?",
                "Yes. It runs 100% offline on Windows with a perpetual one-time license ($49 Standard / $149 Firm Unlimited) and zero cloud phone-home.",
            ),
        ],
        "primary_cta": ("View 1099 Converter ($49 / $149)", "/tools/1099-converter/"),
        "secondary_cta": ("Test FIRE Sample in Playground", "/playground/"),
        "related_links": [
            ("IRS FIRE 1099 Format Spec", "/formats/irs-fire-1099/"),
            ("VergeDocs 1099 Converter Page", "/tools/1099-converter/"),
            ("Public Parser Benchmarks", "/benchmarks/"),
        ],
    },
    {
        "slug": "air-gapped-rag-document-ingestion-vpc",
        "category": "Security & Architecture · Zero Egress",
        "read_time": "8 min architecture guide",
        "title": "Air-Gapped RAG Document Ingestion Inside a Private VPC (Zero Egress) — VergeDocs",
        "description": "Reference architecture for ingesting .mpp, .xer, .vsdx, .pub, .mdb, .pst, and .wpd files into an internal RAG pipeline inside a disconnected VPC with zero internet egress.",
        "h1": "Build a zero-egress RAG document ingestion pipeline inside your private VPC.",
        "lead": "Defense contractors, hospitals, law firms, and critical-infrastructure operators cannot route proprietary schedules, network topologies, or mail archives through third-party SaaS document APIs. Here is a hardened, zero-egress container pattern using `vergedocs/airgap` with offline Ed25519 license verification.",
        "summary_box": (
            "Architectural Honesty",
            "VergeDocs does not claim third-party SOC 2 or FedRAMP SaaS certifications because VergeDocs Airgap is self-hosted software — your documents never leave your own VPC, Kubernetes cluster, or disconnected enclave.",
        ),
        "steps": [
            (
                "Isolate the extraction container on an internal-only Docker/K8s network",
                "Deploy `vergedocs/airgap` with `internal: true` networking (or a Kubernetes `NetworkPolicy` denying all egress), a read-only root filesystem, non-root UID `10001`, and all Linux capabilities dropped.",
                """# docker-compose.airgap.yml (zero internet egress)
services:
  vergedocs-airgap:
    image: vergedocs/airgap:latest
    read_only: true
    user: "10001:10001"
    cap_drop: ["ALL"]
    security_opt: ["no-new-privileges:true"]
    environment:
      VERGEDOCS_LICENSE_KEY: "${VERGEDOCS_LICENSE_KEY}"
    networks:
      - rag-internal

networks:
  rag-internal:
    internal: true""",
            ),
            (
                "Verify offline Ed25519 license status and airgap posture",
                "Query `GET /v1/health` from an internal RAG worker pod. The container verifies the signed `vd_airgap_v1.<payload>.<sig>` token purely in memory using an embedded Ed25519 public key — zero outbound license phone-home.",
                """# From inside your internal VPC network
curl -s http://vergedocs-airgap:8080/v1/health | jq .
# Expected fields: status=ok, airgap_mode=true, license_verified=true, formats_count=19""",
            ),
            (
                "Stream files to POST /v1/extract and index section-aware chunks",
                "Submit `.mpp`, `.xer`, `.vsdx`, `.pub`, `.mdb`/`.accdb`, `.pst`/`.msg`, `.wpd`, `.ods`, or `.xps` payloads in memory. VergeDocs returns deterministic `markdown`, typed `tables`, `metadata`, and `chunks` ready for your internal embedding model and vector store.",
                """import requests

with open("substation_upgrade.mpp", "rb") as fh:
    res = requests.post(
        "http://vergedocs-airgap:8080/v1/extract",
        files={"file": ("substation_upgrade.mpp", fh)},
        data={"chunk_size": "1500"},
        timeout=30,
    )
res.raise_for_status()
payload = res.json()
for chunk in payload["chunks"]:
    # Upsert chunk["text"] + payload["metadata"] into internal Qdrant / pgvector
    print(chunk["index"], chunk["section"])""",
            ),
            (
                "Audit zero-retention and zero-egress invariants continuously",
                "Confirm via container logs and VPC Flow Logs that `vergedocs/airgap` writes zero bytes to persistent volumes, logs zero document filenames or payloads, and initiates zero outbound TCP/UDP connections.",
                """# Confirm zero outbound sockets / clean read-only container state
docker inspect vergedocs-airgap --format '{{.HostConfig.ReadonlyRootfs}}'
# Output: true""",
            ),
        ],
        "checklist": [
            "Container runs with `--read-only`, `cap_drop: [ALL]`, non-root user, and `internal: true` / deny-all egress NetworkPolicy.",
            "Offline Ed25519 license key injected via Kubernetes Secret or Vault — never baked into images.",
            "Scanned PDFs routed to local Docling/OCR container; legacy enterprise binaries routed to `vergedocs/airgap`.",
            "VPC Flow Logs verified at 0 outbound egress bytes from the extraction subnet.",
            "Signed OCI tarball export used for physically air-gapped (SCIF / disconnected) image import.",
        ],
        "faqs": [
            (
                "Does VergeDocs Airgap require an internet connection for license renewals or telemetry?",
                "No. Licenses are offline Ed25519-signed tokens verified against an embedded public key. There is zero telemetry and zero phone-home code in the container.",
            ),
            (
                "How do disconnected enclaves pull the container image?",
                "Airgap Enterprise Unlimited ($25,000/yr) includes signed OCI tarball exports with SHA-256 verification manifests so security teams can scan and import images into private registries offline.",
            ),
            (
                "Can our team evaluate VergeDocs Airgap locally before procurement?",
                "Yes. Launch `docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap` or request an offline evaluation key on `/airgap/`.",
            ),
        ],
        "primary_cta": ("Explore VergeDocs Airgap", "/airgap/"),
        "secondary_cta": ("VergeDocs vs IBM Docling", "/compare/vergedocs-vs-docling/"),
        "related_links": [
            ("VergeDocs Airgap VPC Overview", "/airgap/"),
            ("VergeDocs vs LlamaParse", "/compare/vergedocs-vs-llamaparse/"),
            ("VergeDocs vs IBM Docling", "/compare/vergedocs-vs-docling/"),
        ],
    },
    {
        "slug": "extract-primavera-p6-xer-critical-path-python",
        "category": "Capital Projects · Python Engineering",
        "read_time": "5 min code walkthrough",
        "title": "How to Extract Primavera P6 (.xer) Critical Path & WBS in Python — VergeDocs",
        "description": "Parse Oracle Primavera P6 (.xer) schedules in pure Python with zero JVM dependencies. Extract WBS hierarchies, TASKPRED predecessors, and zero-float critical activities in ~2.5 ms.",
        "h1": "Extract Primavera P6 (<code>.xer</code>) critical path and WBS in pure Python.",
        "lead": "Construction analytics, delay-claim reviews, and capital-project RAG assistants need clean access to Primavera P6 `TASK`, `PROJWBS`, and `TASKPRED` tables. Here is how to extract zero-float critical activities and predecessor chains in Python with zero JVM or external dependencies.",
        "summary_box": (
            "Zero-Dependency Performance",
            "MIT-licensed vergedocs parses Primavera P6 .xer exports strictly in Python stdlib (2.56 ms median p50 on our 60-task / 65-predecessor benchmark fixture) with 5/5 structural invariants verified.",
        ),
        "steps": [
            (
                "Install zero-dependency VergeDocs Open Core",
                "Install `vergedocs` into any Python 3.10+ virtualenv — zero transitive packages, zero JDK, zero JPype.",
                """pip install vergedocs

# Confirm native .xer support in the local engine
vergedocs formats""",
            ),
            (
                "Extract structured tables and filter zero-float critical activities",
                "Call `extract_file()` to decode `ERMHDR`, `%T`, `%F`, and `%R` sections into typed dictionaries and locate all driving critical-path tasks (`total_float_hr_cnt <= 0`).",
                """from vergedocs import extract_file

doc = extract_file("construction_schedule.xer")
meta = doc["metadata"]
print(f"Tasks: {meta['task_count']} | Critical: {meta['critical_task_count']}")

task_table = next(t for t in doc["tables"] if t["name"] == "TASK")
cols = task_table["columns"]
float_idx = cols.index("total_float_hr_cnt")
code_idx = cols.index("task_code")
name_idx = cols.index("task_name")

critical = [
    (row[code_idx], row[name_idx], row[float_idx])
    for row in task_table["rows"]
    if row[float_idx] is not None and float(row[float_idx]) <= 0.0
]
for code, name, flt in critical[:10]:
    print(f"[CRITICAL] {code}: {name} (float={flt}h)")""",
            ),
            (
                "Export clean RAG-ready Markdown or section chunks for LLM Q&A",
                "Instead of stuffing raw tab-delimited `.xer` lines into a prompt, pass VergeDocs' pre-formatted `markdown` or `chunks` directly to your vector store or agent.",
                """# CLI export to Markdown for instant review or indexing
vergedocs extract construction_schedule.xer --markdown > schedule_summary.md

# Or export full structured JSON (tables + metadata + chunks)
vergedocs extract construction_schedule.xer --json --out schedule_parsed.json""",
            ),
            (
                "Validate predecessor chains against WBS milestones",
                "Join `TASKPRED` (`pred_task_id` -> `task_id`, `pred_type` such as `PR_FS`, and `lag_hr_cnt`) against `TASK` to detect out-of-sequence progress or open-ended activities during monthly schedule reviews.",
                """pred_table = next((t for t in doc["tables"] if t["name"] == "TASKPRED"), None)
if pred_table:
    print(f"Predecessor links parsed: {len(pred_table['rows'])}")
    print("Columns:", pred_table["columns"])""",
            ),
        ],
        "checklist": [
            "Verified `ERMHDR` version header and Windows-1252 / UTF-8 character decoding without mojibake.",
            "Zero-float and negative-float tasks separated from completed activities (`TK_Complete`).",
            "Predecessor relationships (`TASKPRED`) preserved alongside WBS node names (`PROJWBS`).",
            "Output verified in < 5 ms locally with zero JVM overhead.",
        ],
        "faqs": [
            (
                "Does this work with large multi-thousand-activity Primavera P6 schedules?",
                "Yes. Because the parser runs in a single linear pass over `%T`/`%F`/`%R` streams without spawning external processes, even multi-megabyte `.xer` schedules parse rapidly in RAM.",
            ),
            (
                "Can I run the exact same .xer extraction from Node.js or TypeScript?",
                "Yes. Run `npx vergedocs extract schedule.xer --json` or import `{ extractFile } from 'vergedocs'` in Node.js 18+ with zero npm dependencies.",
            ),
            (
                "How do I inspect a .xer file quickly without writing code?",
                "Drop it into the VergeDocs Live Playground at `/playground/` — it parses 100% locally inside your browser tab.",
            ),
        ],
        "primary_cta": ("Try .xer in Live Playground", "/playground/"),
        "secondary_cta": ("Primavera P6 (.xer) Format Spec", "/formats/primavera-p6-xer/"),
        "related_links": [
            ("Primavera P6 (.xer) Format Spec", "/formats/primavera-p6-xer/"),
            ("VergeDocs vs MPXJ", "/compare/vergedocs-vs-mpxj/"),
            ("Parse .mpp Without Windows COM", "/guides/parse-ms-project-mpp-without-windows-com/"),
        ],
    },
    {
        "slug": "parse-ms-project-mpp-without-windows-com",
        "category": "Project Schedules · Linux & Docker",
        "read_time": "6 min engineering guide",
        "title": "How to Parse Microsoft Project (.mpp) Files on Linux Without Windows COM — VergeDocs",
        "description": "Eliminate fragile Windows WINPROJ.EXE COM automation and JVM bloat. Parse binary Microsoft Project (.mpp) schedules in Linux Docker containers via VergeDocs Airgap.",
        "h1": "Parse Microsoft Project (<code>.mpp</code>) files on Linux without Windows COM.",
        "lead": "Automating `win32com.client.Dispatch('MSProject.Application')` on a Windows VM breaks on modal dialog popups, license prompts, and single-threaded UI locks — and cannot run in Linux Kubernetes pods. Here is how to move `.mpp` ingestion to a clean, zero-COM Linux container.",
        "summary_box": (
            "Why COM Automation Breaks in Production",
            "Microsoft explicitly advises against server-side Office COM automation. Unattended WINPROJ.EXE processes hang on macro warnings, corrupt files, and session-0 isolation limits.",
        ),
        "steps": [
            (
                "Start VergeDocs Airgap on any Linux Docker or Kubernetes host",
                "Run `vergedocs/airgap` as a stateless HTTP extraction service inside your cluster. No Windows nodes, no Wine, no Office desktop licenses, and no JVM required.",
                """# Local evaluation mode (or supply offline VERGEDOCS_LICENSE_KEY)
docker run -d --name vergedocs-airgap -p 8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

curl -s http://127.0.0.1:8080/v1/health""",
            ),
            (
                "Replace win32com scripts with a clean HTTP or CLI call",
                "Point the zero-dependency `vergedocs` Python CLI at your local container via `VERGEDOCS_URL`, or POST multipart files directly from Python/Go/TypeScript.",
                """# Option A: Python CLI pointed at self-hosted Airgap
pip install vergedocs
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract substation_upgrade.mpp --json --out tasks.json

# Option B: Direct HTTP multipart request
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@substation_upgrade.mpp" \\
  -F "chunk_size=1500" > tasks.json""",
            ),
            (
                "Consume typed WBS, float, critical path, and predecessor columns",
                "Every response returns normalized task tables alongside Markdown summaries, so downstream BI dashboards and LLM assistants share one deterministic source of truth.",
                """import json

doc = json.load(open("tasks.json"))
tasks = next(t for t in doc["tables"] if t["name"] == "tasks")
print("Columns:", tasks["columns"])
for row in tasks["rows"][:5]:
    print(row)""",
            ),
            (
                "Decommission the legacy Windows COM worker VM",
                "Once parallel validation against your historical `.mpp` archive confirms parity on task counts, WBS codes, and critical milestones, retire the Windows COM host and run extraction strictly inside your Linux Kubernetes deployment.",
                """# Confirm Linux container runs cleanly under strict read-only + zero-egress policy
docker ps --filter name=vergedocs-airgap --format "table {{.Names}}\\t{{.Status}}" """,
            ),
        ],
        "checklist": [
            "Zero `WINPROJ.EXE` or Windows Server nodes required in the ingestion tier.",
            "Tested across your archive's MPP versions (MPP9–MPP14 / Project 2000–2024).",
            "WBS indentation, durations, total float, and predecessor strings verified in JSON output.",
            "Container memory and request timeouts bounded (`100 MiB` max payload on Standard VPC).",
        ],
        "faqs": [
            (
                "Do I need Microsoft Project installed on the server running VergeDocs Airgap?",
                "No. VergeDocs Airgap parses `.mpp` OLE2 binary structures natively inside Linux without Microsoft Project or Windows.",
            ),
            (
                "Can I parse .mpp schedules from the VergeDocs Cloud API instead of hosting Docker?",
                "Yes. If your compliance policy allows ephemeral zero-retention TLS 1.3 cloud requests, `api.vergedocs.com` exposes the same extraction interface without hosting a container.",
            ),
            (
                "What if my organization receives both .mpp and Primavera .xer schedules from subcontractors?",
                "Both `.mpp` and `.xer` normalize into the same structured JSON/Markdown schema through VergeDocs, making cross-contractor schedule analytics seamless.",
            ),
        ],
        "primary_cta": ("Deploy VergeDocs Airgap", "/airgap/"),
        "secondary_cta": ("MS Project (.mpp) Format Spec", "/formats/ms-project-mpp/"),
        "related_links": [
            ("MS Project (.mpp) Format Spec", "/formats/ms-project-mpp/"),
            ("VergeDocs vs MPXJ", "/compare/vergedocs-vs-mpxj/"),
            ("Extract P6 XER Critical Path in Python", "/guides/extract-primavera-p6-xer-critical-path-python/"),
        ],
    },
    {
        "slug": "extract-outlook-pst-ediscovery-markdown",
        "category": "Legal & eDiscovery · Mail Archives",
        "read_time": "6 min legal-tech guide",
        "title": "Extract Outlook (.pst) Archives to eDiscovery Markdown & JSON Offline — VergeDocs",
        "description": "Process attorney-client privileged Outlook (.pst) and (.msg) email archives into thread-ordered Markdown, RFC 5322 headers, and SHA-256 attachment inventories inside a zero-egress VPC.",
        "h1": "Extract Outlook (<code>.pst</code>) archives into eDiscovery Markdown offline.",
        "lead": "Litigation holds, regulatory productions, and internal investigations often dump custodian mail as binary `.pst` archives. This guide shows how legal-engineering teams extract folder trees, clean email threads, and hashed attachment manifests strictly inside an isolated VPC.",
        "summary_box": (
            "Privilege & Chain-of-Custody Safeguard",
            "Privileged custodian mail should never transit public SaaS extraction APIs. VergeDocs Airgap parses .pst and .msg files strictly in volatile RAM with zero disk retention and zero filename logging.",
        ),
        "steps": [
            (
                "Hash the source .pst evidence file prior to extraction",
                "Maintain defensible eDiscovery chain-of-custody by recording the immutable SHA-256 digest of the source `.pst` container before running any ingestion job.",
                """# Record evidentiary hash of the original custodian .pst archive
sha256sum custodian_inbox_2025.pst > custodian_inbox_2025.pst.sha256""",
            ),
            (
                "Launch zero-egress VergeDocs Airgap in your legal VPC",
                "Run `vergedocs/airgap` with `--read-only` and blocked internet egress so privileged correspondence stays strictly inside your controlled enclave.",
                """docker run -d --name vergedocs-airgap -p 8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap""",
            ),
            (
                "Extract folder hierarchy, headers, threads, and attachment manifests",
                "Submit the `.pst` (or individual `.msg` exhibits) to `/v1/extract`. VergeDocs decodes ANSI and Unicode MS-PST B-trees into structured message tables and section-aware Markdown chunks.",
                """curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@custodian_inbox_2025.pst" \\
  -F "chunk_size=1500" > custodian_extracted.json""",
            ),
            (
                "Index thread-aware chunks with sender/date/folder metadata filters",
                "Store `folder`, `from`, `to`, `date_utc`, `subject`, and attachment SHA-256 hashes as structured metadata alongside every vector chunk so attorneys can filter by custodian, date range, and privilege tags.",
                """import json

doc = json.load(open("custodian_extracted.json"))
print("Folders:", doc["metadata"]["folders_count"])
print("Messages:", doc["metadata"]["messages_count"])
print("Attachments:", doc["metadata"]["attachments_count"])""",
            ),
        ],
        "checklist": [
            "Source `.pst` SHA-256 digest recorded before extraction.",
            "Extraction executed inside zero-egress `vergedocs/airgap` container (no third-party cloud uploads).",
            "Message folder paths, UTC timestamps, and `From`/`To`/`CC` headers preserved as structured metadata.",
            "Attachment filenames, sizes, and SHA-256 hashes logged for downstream exhibit review.",
            "Zero raw `.pst` copies left in container temporary directories (`--read-only` verified).",
        ],
        "faqs": [
            (
                "Does VergeDocs handle both .pst archives and individual .msg / .eml files?",
                "Yes. `.eml` is supported natively in MIT Open Core (and `/playground/`), while binary `.pst` and `.msg` are supported in VergeDocs Airgap, Cloud API, and Suite.",
            ),
            (
                "Can I test RFC 5322 email thread parsing in the browser right now?",
                "Yes. Open `/playground/` and click the eDiscovery `.eml` thread sample to inspect header extraction, multi-turn thread splitting, and attachment SHA-256 digests 100% locally.",
            ),
            (
                "Does VergeDocs Airgap log email subjects or participant addresses?",
                "No. By architecture, VergeDocs Airgap suppresses filename and payload content from server logs.",
            ),
        ],
        "primary_cta": ("Deploy Airgap VPC", "/airgap/"),
        "secondary_cta": ("Outlook (.pst) Format Spec", "/formats/outlook-pst/"),
        "related_links": [
            ("Outlook Archive (.pst) Format Spec", "/formats/outlook-pst/"),
            ("Outlook Message (.msg) Format Spec", "/formats/outlook-msg/"),
            ("Convert WordPerfect Legal Archives", "/guides/convert-wordperfect-wpd-legal-archives/"),
        ],
    },
    {
        "slug": "convert-wordperfect-wpd-legal-archives",
        "category": "Legal & Government · Legacy Archives",
        "read_time": "6 min migration guide",
        "title": "Convert Corel WordPerfect (.wpd) Legal Archives to UTF-8 Markdown & JSON — VergeDocs",
        "description": "How law firms, courts, and government records teams extract clean UTF-8 text, statutory §/¶ symbols, and tables from legacy Corel WordPerfect (.wpd) 5.x–X9 archives offline.",
        "h1": "Convert WordPerfect (<code>.wpd</code>) legal archives without losing citations.",
        "lead": "Legal precedent libraries, real-estate deeds, and municipal records often span 30 years of Corel WordPerfect `.wpd` files. Here is how to inventory, decode `\\xFFWPC` binaries cleanly on Linux, preserve `§` and `¶` symbols, and feed decades of legal work product into internal search.",
        "summary_box": (
            "Citation Preservation Matters",
            "WordPerfect encodes statutory symbols (§, ¶) and typographic quotes using custom multi-byte character-set planes rather than ASCII. Proper decoding prevents broken legal citations in downstream RAG search.",
        ),
        "steps": [
            (
                "Verify valid \\xFFWPC magic headers across legacy archive folders",
                "Historical legal shares frequently mix `.wpd`, `.wp`, `.doc`, and `.rtf` files — sometimes with missing extensions. Inspect the first 4 bytes (`FF 57 50 43`) to identify genuine WordPerfect binaries reliably.",
                """# Identify all WordPerfect binaries by magic header (0xFF 'W' 'P' 'C')
python -c '
from pathlib import Path
hits = []
for p in Path("legal_archive").rglob("*"):
    if p.is_file() and p.read_bytes()[:4] == b"\\xffWPC":
        hits.append(str(p))
print(f"Verified WordPerfect binaries: {len(hits)}")
'""",
            ),
            (
                "Start zero-egress VergeDocs Airgap to decode .wpd archives locally",
                "Run `vergedocs/airgap` on your internal server or VPC — zero Corel desktop seats, zero Windows print drivers, and zero outbound document uploads.",
                """docker run -d --name vergedocs-airgap -p 8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap""",
            ),
            (
                "Batch-extract UTF-8 Markdown, tables, and section chunks",
                "Iterate over verified `.wpd` files and write clean UTF-8 Markdown and structured JSON sidecars ready for DMS migration or private legal AI indexing.",
                """import json, pathlib, requests

for wpd in pathlib.Path("legal_archive").rglob("*.wpd"):
    with wpd.open("rb") as fh:
        r = requests.post(
            "http://127.0.0.1:8080/v1/extract",
            files={"file": (wpd.name, fh)},
            data={"chunk_size": "1500"},
            timeout=30,
        )
    r.raise_for_status()
    data = r.json()
    wpd.with_suffix(".md").write_text(data["markdown"], encoding="utf-8")""",
            ),
            (
                "Spot-check statutory symbols (§ / ¶), footnotes, and exhibit tables",
                "Validate a sample of WP 5.1 (DOS-era) and WP 6+/X9 briefs to confirm clean UTF-8 rendering of `§`, `¶`, em-dashes, and caption tables before ingesting into your vector store.",
                """# Verify UTF-8 statutory section symbols survived extraction cleanly
grep -rn "§" legal_archive/*.md | head -n 5""",
            ),
        ],
        "checklist": [
            "Files verified by `FF 57 50 43` (`\\xFFWPC`) magic bytes, catching extensionless legacy `.wp` files.",
            "Both WP 5.x and WP 6.x–X9 archives tested in your sample batch.",
            "Statutory symbols (`§`, `¶`), footnotes, and exhibit tables preserved in clean UTF-8 Markdown.",
            "Confidential client pleadings processed strictly offline via `vergedocs/airgap`.",
        ],
        "faqs": [
            (
                "Does VergeDocs also parse legacy legal .rtf briefs?",
                "Yes. Native `.rtf` parsing (preserving CP1252 escapes like `§`, sections, and exhibit tables at `5.94 ms` median p50) is included directly in MIT Open Core (`pip install vergedocs`).",
            ),
            (
                "Why not use headless LibreOffice for 50,000 .wpd files?",
                "Headless `soffice` requires managing profile locks, produces visual PDFs/DOCX that still need a second RAG parser, and ships a 1.5 GB GUI footprint. VergeDocs Airgap handles concurrent HTTP requests directly in RAM and emits RAG-ready Markdown and chunks in one step.",
            ),
            (
                "Are password-protected WordPerfect documents cracked by VergeDocs?",
                "No. VergeDocs flags encrypted `.wpd` files cleanly in error metadata without attempting password breaking.",
            ),
        ],
        "primary_cta": ("Deploy Airgap VPC", "/airgap/"),
        "secondary_cta": ("WordPerfect (.wpd) Format Spec", "/formats/wordperfect-wpd/"),
        "related_links": [
            ("WordPerfect (.wpd) Format Spec", "/formats/wordperfect-wpd/"),
            ("VergeDocs vs LibreOffice Headless", "/compare/vergedocs-vs-libreoffice-headless/"),
            ("Extract Outlook PST for eDiscovery", "/guides/extract-outlook-pst-ediscovery-markdown/"),
        ],
    },
    {
        "slug": "query-legacy-access-mdb-accdb-linux-docker",
        "category": "Legacy Databases · Linux & Docker",
        "read_time": "6 min engineering guide",
        "title": "How to Query Legacy Microsoft Access (.mdb / .accdb) Files on Linux Docker — VergeDocs",
        "description": "Extract tables, schemas, and rows from Jet (.mdb) and ACE (.accdb) Microsoft Access databases inside Linux Docker containers without Windows ODBC drivers or JVM.",
        "h1": "Query legacy Access (<code>.mdb</code> / <code>.accdb</code>) databases in Linux Docker.",
        "lead": "Trying to read Microsoft Access `.mdb` or `.accdb` databases from a Linux Python container usually dead-ends in Windows-only ACE ODBC drivers, broken `unixODBC` configs, or Java UCanAccess JVM bridges. Here is how to extract typed schemas and load them into SQLite, Parquet, or RAG pipelines cleanly on Linux.",
        "summary_box": (
            "Zero ODBC, Zero Wine, Zero JVM",
            "Inspect the 19-byte file header to distinguish Jet (.mdb) from ACE (.accdb), then stream the file to vergedocs/airgap on Linux to receive typed JSON table arrays ready for SQLite, DuckDB, or vector search.",
        ),
        "steps": [
            (
                "Identify Jet (.mdb) vs ACE (.accdb) binary header signature",
                "Both formats start with `00 01 00 00` followed by `Standard Jet DB` or `Standard ACE DB` at byte offset `0x04`.",
                """# Inspect Jet vs ACE signature in pure Python
python -c '
for fname in ["plant_asset_registry.mdb", "clinical_trial_sites.accdb"]:
    try:
        hdr = open(fname, "rb").read(24)
        print(fname, "->", hdr[4:19].decode("ascii", errors="replace"))
    except FileNotFoundError:
        pass
'""",
            ),
            (
                "Run VergeDocs Airgap on Linux Docker",
                "Start the stateless `vergedocs/airgap` container on your Linux host or Kubernetes cluster — no `mdbtools` version skew, no `unixODBC`, and no JVM.",
                """docker run -d --name vergedocs-airgap -p 8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap""",
            ),
            (
                "Extract all user tables as typed JSON and materialize into SQLite or DuckDB",
                "Once extracted via `POST /v1/extract`, every user table is returned with explicit column names and typed row values that load into SQLite or DuckDB in a few lines of Python.",
                """import requests, sqlite3

with open("plant_asset_registry.mdb", "rb") as fh:
    doc = requests.post(
        "http://127.0.0.1:8080/v1/extract",
        files={"file": ("plant_asset_registry.mdb", fh)},
        timeout=30,
    ).json()

conn = sqlite3.connect("migrated_assets.sqlite")
for tbl in doc["tables"]:
    cols = tbl["columns"]
    placeholders = ",".join("?" for _ in cols)
    col_defs = ",".join(f'"{c}"' for c in cols)
    conn.execute(f'CREATE TABLE IF NOT EXISTS "{tbl["name"]}" ({col_defs})')
    conn.executemany(
        f'INSERT INTO "{tbl["name"]}" VALUES ({placeholders})',
        tbl["rows"],
    )
conn.commit()
print(f"Loaded {len(doc['tables'])} Access tables into SQLite on Linux.")""",
            ),
            (
                "Feed Markdown summaries into internal AI search",
                "Alongside SQLite/DuckDB analytics, VergeDocs simultaneously emits section-aware Markdown chunks so engineers can ask natural-language questions over archived departmental Access databases.",
                """# Inspect generated Markdown chunks for RAG indexing
print(f"Generated {len(doc['chunks'])} RAG chunks from Access database.")""",
            ),
        ],
        "checklist": [
            "Zero Windows ODBC drivers, Access Runtime installers, or JVM dependencies in your Linux image.",
            "System catalog tables (`MSys*`) filtered out cleanly from user table exports.",
            "UTF-16LE / compressed Unicode strings verified on `.accdb` text columns.",
            "Extracted tables validated against row counts before retiring legacy Access shares.",
        ],
        "faqs": [
            (
                "Can this pipeline handle both Access 97–2003 (.mdb) and Access 2007–2024 (.accdb)?",
                "Yes. VergeDocs Airgap supports Jet 3.x/4.0 `.mdb` and ACE 12–16 `.accdb` files through the same `/v1/extract` endpoint.",
            ),
            (
                "Does VergeDocs modify or lock the original Access database file?",
                "Never. Files are read strictly in read-only memory buffers — zero `.ldb`/`.laccdb` lock files are ever created.",
            ),
            (
                "Can I inspect .mdb or .accdb files locally on a Windows or Mac desktop?",
                "Yes. VergeDocs Suite ($79/yr Solo, $199/yr Team) provides a local zero-retention desktop workbench for inspecting tables, Markdown, and JSON offline.",
            ),
        ],
        "primary_cta": ("Deploy Airgap VPC", "/airgap/"),
        "secondary_cta": ("MS Access (.accdb) Format Spec", "/formats/ms-access-accdb/"),
        "related_links": [
            ("Microsoft Access (.mdb) Format Spec", "/formats/ms-access-mdb/"),
            ("Microsoft Access (.accdb) Format Spec", "/formats/ms-access-accdb/"),
            ("VergeDocs vs Apache Tika", "/compare/vergedocs-vs-apache-tika/"),
        ],
    },
    {
        "slug": "mcp-server-legacy-enterprise-documents",
        "category": "AI Agents · Model Context Protocol",
        "read_time": "5 min integration guide",
        "title": "Connect Claude Desktop & Cursor to Legacy Enterprise Documents via MCP — VergeDocs",
        "description": "Set up VergeDocs' zero-dependency stdio MCP server in 60 seconds so Claude Desktop and Cursor can read Primavera .xer, Visio .vsdx, MS Project .mpp, Access, Outlook, and IRS FIRE files.",
        "h1": "Give AI agents an MCP server for legacy enterprise documents.",
        "lead": "AI coding assistants and desktop agents can read code and Markdown natively — but stall the moment an engineer points them at a Primavera `.xer` schedule, a Visio `.vsdx` diagram, an `.ods` ledger, or a Microsoft Project `.mpp` plan. VergeDocs ships a built-in zero-dependency stdio MCP server in both Python and Node.js.",
        "summary_box": (
            "Two MCP Tools, Zero External Dependencies",
            "The VergeDocs MCP server speaks standard JSON-RPC 2.0 over stdio and exposes list_formats and extract_document — running 100% locally for 13 Open Core formats, or bridging seamlessly to a self-hosted VergeDocs Airgap container for all 19 formats.",
        ),
        "steps": [
            (
                "Configure Claude Desktop with `npx vergedocs mcp` (zero install)",
                "Add the `vergedocs` entry to your `claude_desktop_config.json`. Node.js 18+ runs the zero-dependency stdio MCP server directly with no manual build step.",
                """{
  "mcpServers": {
    "vergedocs": {
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"]
    }
  }
}""",
            ),
            (
                "Configure Cursor (`.cursor/mcp.json`) with Python CLI + optional local Airgap",
                "Install `pip install vergedocs` and optionally set `VERGEDOCS_URL=http://127.0.0.1:8080` to unlock `.mpp`, `.pub`, `.mdb`/`.accdb`, `.pst`/`.msg`, and `.wpd` against your local Airgap Docker container.",
                """{
  "mcpServers": {
    "vergedocs": {
      "command": "vergedocs",
      "args": ["mcp"],
      "env": {
        "VERGEDOCS_URL": "http://127.0.0.1:8080"
      }
    }
  }
}""",
            ),
            (
                "Verify MCP tool discovery (`list_formats` and `extract_document`)",
                "Restart Claude Desktop or reload Cursor MCP servers and ask the agent to list supported formats or inspect a local file in your repository.",
                """# Example agent prompts once VergeDocs MCP is connected:
# 1. "Use vergedocs to extract benchmarks/corpus/construction_schedule.xer
#     and list all zero-float critical path activities."
# 2. "Read network_architecture.vsdx with vergedocs and draw a Mermaid
#     diagram of every directed connector edge."
# 3. "Audit irs_fire_1099.txt with vergedocs and confirm the Box 1 tie-out." """,
            ),
            (
                "Keep sensitive documents strictly local inside your network",
                "When parsing the 13 Open Core formats (or pointing `VERGEDOCS_URL` at a local `vergedocs/airgap` container), document parsing happens strictly on your own machine or VPC — and IRS FIRE 1099 TINs are masked automatically before the extracted text enters the model context.",
                """# Start local VergeDocs Airgap for private .mpp / .pub / .mdb / .pst / .wpd MCP access
docker run -d --name vergedocs-airgap -p 127.0.0.1:8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap""",
            ),
        ],
        "checklist": [
            "Zero third-party dependencies in both `vergedocs mcp` (Python) and `npx vergedocs mcp` (Node.js).",
            "Local Open Core formats (`.xer`, `.vsdx`, `.ods`, `.xps`, `.eml`, `.rtf`, IRS FIRE) work with zero API key.",
            "`VERGEDOCS_URL` bound strictly to `127.0.0.1:8080` or private VPC address for Airgap binary formats.",
            "Default TIN masking active on IRS FIRE 1099 extractions before content enters LLM context.",
        ],
        "faqs": [
            (
                "Do I need a paid VergeDocs API key to use the MCP server?",
                "No. The MIT-licensed Python and Node.js packages include the stdio MCP server and all 13 native Open Core formats completely free with zero API key.",
            ),
            (
                "What tools does the VergeDocs MCP server expose?",
                "It exposes `list_formats` (reports locally available and Airgap/Cloud formats) and `extract_document` (returns structured metadata, typed tables, RAG Markdown, and chunks).",
            ),
            (
                "Does the MCP server send my local files to vergedocs.com?",
                "No. Native Open Core formats parse 100% locally in process. Files are only sent over HTTP if you explicitly configure `VERGEDOCS_URL` (e.g., to your own local Airgap Docker container or Cloud API).",
            ),
        ],
        "primary_cta": ("Deploy Airgap VPC", "/airgap/"),
        "secondary_cta": ("Try Live Playground", "/playground/"),
        "related_links": [
            ("VergeDocs vs MarkItDown", "/compare/vergedocs-vs-markitdown/"),
            ("Microsoft Visio (.vsdx) Format Spec", "/formats/ms-visio-vsdx/"),
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
        ],
    },
]
