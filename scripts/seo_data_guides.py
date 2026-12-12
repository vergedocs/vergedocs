"""Structured content definitions for the 45 VergeDocs Technical Rescue, Publisher EOL, MCP & RAG Guides."""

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
            "Root Cause (Nov–Dec 2026 Double Pincer)",
            "Error 535 5.7.139 Authentication unsuccessful occurs when M365 disables SMTP Basic Auth, while enabling RejectDirectSend (GA Nov 2026) blocks Direct Send with 550 5.7.68 TenantInboundAttribution; Direct Send not allowed. Microsoft Entra High Volume Email (HVE) is internal-only with a hard 10 MB max message cap — VergeDocs Scan Relay solves all three locally over Microsoft Graph OAuth 2.0.",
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
                "No. VergeDocs Scan Relay is licensed once perpetually ($99 Single Site, $149 Office, $290 Multi-Site for up to 250 MFPs in one organization, or $625 MSP Unlimited) with zero recurring cloud relay fees.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("Open Scan Relay Wizard ($99–$625)", "/tools/scan-relay/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe"),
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
        "lead": "Microsoft Publisher retired in October 2026 and was removed from Microsoft 365 subscriptions. Follow these four steps to inventory and bulk-convert existing `.pub` files offline.",
        "summary_box": (
            "Migration Reality Check",
            "Start by locating archived .pub newsletters, HR forms, and municipal flyers on shared drives. Convert permanent records to PDF, editable text templates to DOCX, and visual flyers to PPTX — strictly offline so internal documents never hit public web converters.",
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
                "Perpetual one-time licenses start at $49 (Solo), $149 (Team), and $299 (Agency) — with zero recurring subscription.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("View Publisher Rescue ($49–$299)", "/tools/publisher-rescue/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-PublisherRescue-1.0.0-win64.exe"),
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
                "Yes. It runs 100% offline on Windows with a perpetual one-time license ($49 Standard / $149 Practice (5 seats / firm)) and zero cloud phone-home.",
            ),
        ],
        "waitlist": True,
        "primary_cta": ("Open Browser 1099 Converter ($49 / $149)", "/tools/1099-converter/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe"),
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
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("VergeDocs vs IBM Docling", "/compare/vergedocs-vs-docling/"),
        "related_links": [
            ("VergeDocs Studio licenses", "/pricing/#suite"),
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
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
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
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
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
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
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
                "Yes. VergeDocs Studio ($29 Solo, $79 Team) provides a local zero-retention desktop workbench for inspecting tables, Markdown, and JSON offline.",
            ),
        ],
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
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
        "primary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
        "secondary_cta": ("Try Live Playground", "/playground/"),
        "related_links": [
            ("VergeDocs vs MarkItDown", "/compare/vergedocs-vs-markitdown/"),
            ("Microsoft Visio (.vsdx) Format Spec", "/formats/ms-visio-vsdx/"),
            ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
        ],
    },
]


# ---------------------------------------------------------------------------
# Expanded Guides (35 additional guides: Publisher EOL, MCP Clients, AI
# Frameworks & Legacy File RAG Engineering -> 45 Total Guides)
# ---------------------------------------------------------------------------

_PUBLISHER_EOL_SPECS: list[dict] = [
    {
        "slug": "publisher-eol-schools-newsletters-migration",
        "audience": "K-12 Districts & Universities",
        "title": "Migrate School .pub Newsletters & Programs After Publisher’s October 2026 Retirement — VergeDocs",
        "description": "Offline bulk migration guide for K-12 schools and universities moving decades of Microsoft Publisher (.pub) newsletters, athletics programs, and certificates to PDF, DOCX, and PPTX.",
        "h1": "Migrate school <code>.pub</code> newsletters &amp; programs after Publisher’s October 2026 retirement.",
        "lead": "School districts and university departments hold decades of `.pub` parent newsletters, graduation programs, and curriculum handouts on shared drives. Because student rosters and IEP/parent contact sheets cannot be uploaded to public web converters, convert entire trees locally with Publisher Rescue.",
        "summary": ("FERPA & Student Privacy First", "Never upload district .pub folders to ad-hoc online converters. Run Publisher Rescue offline on a district Windows workstation to archive layouts to PDF and editable templates to PPTX/DOCX."),
        "source_dir": "S:\\DistrictShare\\Communications",
        "out_dir": "S:\\Migrated\\Communications",
        "target_note": "Archive historical parent newsletters to PDF for immutable records, convert recurring event flyers to PPTX for teachers, and convert syllabus/policy templates to DOCX.",
    },
    {
        "slug": "publisher-eol-municipal-government-forms-archive",
        "audience": "Cities, Counties & Special Districts",
        "title": "Municipal & Government .pub Public Records Archive Guide (Oct 2026 EOL) — VergeDocs",
        "description": "Preserve municipal zoning packets, permit forms, and public notices stored in Microsoft Publisher (.pub) after its October 2026 removal from Microsoft 365.",
        "h1": "Preserve municipal <code>.pub</code> public records &amp; permit forms offline.",
        "lead": "County clerks, parks departments, and public works agencies maintain thousands of `.pub` permit forms, utility inserts, and public meeting packets subject to records-retention laws. Convert folders offline with verifiable CSV audit logs after Publisher’s October 2026 retirement.",
        "summary": ("Records Retention Audit Trail", "Use Publisher Rescue's automatic migration_report.csv to prove every historical .pub file was converted cleanly to archival PDF and editable DOCX/PPTX."),
        "source_dir": "\\\\fileserver\\PublicRecords\\PublisherArchive",
        "out_dir": "D:\\Records_Migrated",
        "target_note": "Target PDF for statutory retention archives, DOCX for editable permit applications, and PPTX for community outreach brochures.",
    },
    {
        "slug": "publisher-eol-nonprofit-church-bulletins-rescue",
        "audience": "Nonprofits, Churches & Civic Groups",
        "title": "Convert Nonprofit & Church .pub Bulletins Offline (Publisher 2026 EOL) — VergeDocs",
        "description": "Keep donor appeals, weekly church bulletins, and event flyers editable after Microsoft Publisher's October 2026 End-of-Life using offline PDF, DOCX, and PPTX conversion.",
        "h1": "Convert nonprofit &amp; church <code>.pub</code> bulletins after Publisher’s October 2026 retirement.",
        "lead": "Churches, charities, and volunteer associations rely heavily on `.pub` templates for weekly bulletins, annual donor reports, and event posters. Convert your entire archive offline in minutes for a flat $49 one-time license — keeping donor addresses strictly off third-party conversion sites.",
        "summary": ("Zero Recurring SaaS Cost", "Publisher Rescue ($49 Solo / $149 Team / $299 Org) runs locally on Windows with zero monthly subscription fees or per-file conversion limits."),
        "source_dir": "D:\\ChurchOffice\\Bulletins_Archive",
        "out_dir": "D:\\ChurchOffice\\Migrated_2026",
        "target_note": "Convert past bulletins to PDF for web posting and active template flyers to PPTX so staff can edit boxes without re-buying desktop publishing suites.",
    },
    {
        "slug": "publisher-eol-sharepoint-onedrive-pub-discovery",
        "audience": "M365 & SharePoint Administrators",
        "title": "Audit SharePoint, OneDrive & File Shares for .pub Files After Publisher’s Retirement — VergeDocs",
        "description": "PowerShell and PnP inventory workflow to locate every Microsoft Publisher (.pub) file across Windows file servers and SharePoint Online after Publisher’s October 2026 retirement.",
        "h1": "Audit network shares &amp; SharePoint for <code>.pub</code> files after Publisher’s retirement.",
        "lead": "Most IT teams underestimate how many `.pub` files sit inside departmental SharePoint document libraries and legacy SMB shares. Run a fast read-only discovery sweep across file servers and SharePoint Online, rank folders by volume and recency, and schedule offline batch conversion.",
        "summary": ("Measure Before Migrating", "Generate a unified CSV of path, byte size, and LastWriteTime across SMB shares and SharePoint libraries before scheduling departmental cutovers."),
        "source_dir": "\\\\nas01\\Departments",
        "out_dir": "D:\\Migration_Staging\\Output",
        "target_note": "Prioritize folders modified in the last 36 months for editable DOCX/PPTX conversion, and archive older folders cleanly to read-only PDF.",
    },
    {
        "slug": "publisher-eol-pub-to-pptx-editable-flyers",
        "audience": "Marketing, Comms & Design Teams",
        "title": "Convert Microsoft Publisher (.pub) Flyers to Editable PowerPoint (.pptx) — VergeDocs",
        "description": "How to migrate visual Microsoft Publisher (.pub) flyers, postcards, and event posters into positioned PowerPoint (.pptx) slide frames offline.",
        "h1": "Convert <code>.pub</code> flyers &amp; posters into editable <code>.pptx</code> decks offline.",
        "lead": "For visual brochures, postcards, and posters, Word DOCX text-flow destroys box placement. Converting `.pub` layouts to PowerPoint `.pptx` preserves slide canvas geometry, positioned text frames, and embedded imagery so non-design staff can keep editing in Microsoft 365.",
        "summary": ("Canvas Parity Over Reflow", "PowerPoint shares Publisher's absolute frame-on-page mental model, making .pptx the cleanest Microsoft 365 successor for flyers and one-pagers."),
        "source_dir": "D:\\Marketing\\Print_Flyers",
        "out_dir": "D:\\Marketing\\PPTX_Templates",
        "target_note": "Export both PDF (archival proof) and PPTX (editable canvas) in a single offline pass so staff can verify typography against the PDF proof.",
    },
    {
        "slug": "publisher-eol-pub-to-docx-reflowable-handbooks",
        "audience": "HR, Legal & Operations Teams",
        "title": "Convert Microsoft Publisher (.pub) Handbooks to Editable Word (.docx) — VergeDocs",
        "description": "Batch-convert multi-page Microsoft Publisher (.pub) policies, employee handbooks, and manuals into clean reflowable Word (.docx) documents offline.",
        "h1": "Convert <code>.pub</code> handbooks &amp; manuals into clean Word <code>.docx</code>.",
        "lead": "Multi-page employee handbooks, SOP manuals, and policy guides created years ago in Microsoft Publisher become painful to maintain as Word replaces Publisher. Publisher Rescue extracts linked story frames in reading order into clean, reflowable `.docx` paragraphs and embedded images.",
        "summary": ("Story-Order Extraction", "Linked Quill text frames are joined sequentially so long multi-page manuals become continuous editable Word prose rather than fragmented text boxes."),
        "source_dir": "D:\\HR\\Handbooks_PUB",
        "out_dir": "D:\\HR\\Handbooks_DOCX",
        "target_note": "Review multi-column callouts against a side-by-side PDF export, then retire the legacy .pub originals to read-only cold storage.",
    },
]

for _spec in _PUBLISHER_EOL_SPECS:
    GUIDES.append(
        {
            "slug": _spec["slug"],
            "category": f"Publisher Oct 2026 EOL · {_spec['audience']}",
            "read_time": "5 min migration playbook",
            "title": _spec["title"],
            "description": _spec["description"],
            "h1": _spec["h1"],
            "lead": _spec["lead"],
            "summary_box": _spec["summary"],
            "steps": [
                (
                    "Inventory .pub files and timestamps across source folders",
                    "Run a read-only PowerShell scan to measure file count, total megabytes, and active vs dormant folders.",
                    f"""Get-ChildItem -Path "{_spec['source_dir']}" -Filter "*.pub" -Recurse -ErrorAction SilentlyContinue |
  Select-Object FullName, Length, LastWriteTime |
  Export-Csv -Path "pub_inventory.csv" -NoTypeInformation""",
                ),
                (
                    "Choose the right target format mix (PDF, DOCX, PPTX)",
                    _spec["target_note"],
                    """# Output strategy:
# - PDF:  Fixed archival proof for every historical .pub document
# - PPTX: Visual flyers, bulletins, posters needing positioned boxes
# - DOCX: Text-heavy policies, handbooks, and multi-page manuals""",
                ),
                (
                    "Run Publisher Rescue offline across the entire directory tree",
                    "Execute batch conversion locally on Windows with zero external uploads and generate a compliance CSV audit log.",
                    f"""publisher-rescue convert "{_spec['source_dir']}" \\
  --output "{_spec['out_dir']}" \\
  --formats pdf,docx,pptx \\
  --recursive \\
  --report "{_spec['out_dir']}\\migration_report.csv" """,
                ),
                (
                    "Verify 100% conversion completion and lock legacy originals",
                    "Confirm zero unexpected errors in `migration_report.csv`, spot-check representative files, and mark original `.pub` shares read-only.",
                    f"""python -c '
import csv
rows = list(csv.DictReader(open(r"{_spec['out_dir']}\\migration_report.csv")))
bad = [r for r in rows if r["status"] != "ok"]
print("Converted:", len(rows) - len(bad), "| Failed:", len(bad))
'""",
                ),
            ],
            "checklist": [
                "Full `.pub` file inventory exported prior to migration.",
                "All sensitive internal files converted 100% offline with zero web uploads.",
                "Archival PDFs verified alongside editable `.docx` / `.pptx` copies.",
                "Original `.pub` source tree retained read-only until stakeholder sign-off.",
            ],
            "faqs": [
                (
                    "Does Publisher Rescue require Microsoft Publisher to be installed?",
                    "No. VergeDocs parses OLE2 `.pub` binaries natively without needing an active Microsoft Publisher desktop installation.",
                ),
                (
                    "Can we extract .pub text directly into an internal RAG search index too?",
                    "Yes. Both `vergedocs/airgap` and the VergeDocs Cloud API extract clean story text and Markdown from `.pub` files for enterprise search.",
                ),
                (
                    "What is the licensing cost?",
                    "Perpetual one-time licenses are $49 (Solo), $149 (Team), and $299 (Agency) — zero recurring fees.",
                ),
            ],
            "waitlist": True,
            "primary_cta": ("Get Publisher Rescue ($49–$299)", "/tools/publisher-rescue/"),
            "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-PublisherRescue-1.0.0-win64.exe"),
            "related_links": [
                ("Publisher Oct 2026 EOL Master Playbook", "/guides/microsoft-publisher-october-2026-eol-migration/"),
                ("Microsoft Publisher (.pub) Format Spec", "/formats/ms-publisher-pub/"),
                ("VergeDocs Publisher Rescue", "/tools/publisher-rescue/"),
            ],
        }
    )


_MCP_CLIENT_SPECS: list[dict] = [
    {
        "slug": "mcp-setup-claude-desktop-legacy-files",
        "client": "Claude Desktop",
        "config_path": "%APPDATA%\\Claude\\claude_desktop_config.json (Windows) or ~/Library/Application Support/Claude/claude_desktop_config.json (macOS)",
        "title": "Set Up VergeDocs MCP Server in Claude Desktop (.mpp, .xer, .vsdx, 1099) — VergeDocs",
        "description": "Connect Claude Desktop to Primavera .xer, Visio .vsdx, MS Project .mpp, Access, Outlook, and IRS FIRE files in 60 seconds using the zero-dependency VergeDocs MCP server.",
        "h1": "Connect <code>Claude Desktop</code> to legacy enterprise files via MCP.",
        "lead": "Claude Desktop reads PDFs and code natively, but stalls on Primavera `.xer` schedules, Visio `.vsdx` diagrams, `.ods` spreadsheets, and IRS FIRE files. Wire `npx -y vergedocs mcp` into `claude_desktop_config.json` in one minute with zero API keys.",
        "snippet": """{
  "mcpServers": {
    "vergedocs": {
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"],
      "env": {
        "VERGEDOCS_URL": "http://127.0.0.1:8080"
      }
    }
  }
}""",
    },
    {
        "slug": "mcp-setup-cursor-ide-engineering-docs",
        "client": "Cursor IDE",
        "config_path": ".cursor/mcp.json (project-scoped) or ~/.cursor/mcp.json (global)",
        "title": "Configure VergeDocs MCP in Cursor IDE for .xer, .vsdx & .mpp Specs — VergeDocs",
        "description": "Add VergeDocs stdio MCP tools to Cursor (.cursor/mcp.json) so coding agents can inspect Visio architecture diagrams, Primavera schedules, and Access schemas directly.",
        "h1": "Configure VergeDocs MCP in <code>Cursor IDE</code> for architecture &amp; schedule files.",
        "lead": "Engineering repositories often store Visio `.vsdx` network topologies, `.xer` project schedules, or `.ods` test matrices right next to source code. Adding VergeDocs to `.cursor/mcp.json` lets Cursor Composer read them deterministically.",
        "snippet": """{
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
    },
    {
        "slug": "mcp-setup-windsurf-cascade-enterprise-formats",
        "client": "Windsurf (Cascade)",
        "config_path": "~/.codeium/windsurf/mcp_config.json",
        "title": "Configure VergeDocs MCP Server in Windsurf Cascade — VergeDocs",
        "description": "Enable Windsurf Cascade to parse legacy enterprise files (.xer, .vsdx, .ods, .xps, .mpp, .pst) natively via VergeDocs zero-dependency stdio MCP.",
        "h1": "Enable legacy file parsing in <code>Windsurf Cascade</code> via VergeDocs MCP.",
        "lead": "Windsurf's Cascade agent supports standard stdio MCP servers through `mcp_config.json`. Attach VergeDocs once so engineers can query schedules, diagrams, and mail archives without leaving the editor.",
        "snippet": """{
  "mcpServers": {
    "vergedocs": {
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"]
    }
  }
}""",
    },
    {
        "slug": "mcp-setup-vscode-copilot-mcp-json",
        "client": "VS Code Copilot Agent Mode",
        "config_path": ".vscode/mcp.json (workspace) or VS Code User Settings mcp.servers",
        "title": "Add VergeDocs MCP Server to VS Code Copilot (.vscode/mcp.json) — VergeDocs",
        "description": "Configure .vscode/mcp.json so GitHub Copilot Agent Mode in VS Code can inspect .xer, .vsdx, .mpp, .mdb, and IRS FIRE files locally.",
        "h1": "Add VergeDocs MCP to <code>VS Code Copilot</code> Agent Mode.",
        "lead": "VS Code's native `.vscode/mcp.json` schema supports stdio `servers` blocks checked directly into team repos. Add VergeDocs so every developer in the workspace gains deterministic extraction for 13 Open Core formats (or all 19 via Airgap).",
        "snippet": """{
  "servers": {
    "vergedocs": {
      "type": "stdio",
      "command": "npx",
      "args": ["-y", "vergedocs", "mcp"]
    }
  }
}""",
    },
    {
        "slug": "mcp-setup-cline-autonomous-file-parsing",
        "client": "Cline",
        "config_path": "Cline MCP Servers settings (cline_mcp_settings.json)",
        "title": "Connect Cline to VergeDocs MCP Server for Legacy Formats — VergeDocs",
        "description": "Wire VergeDocs into Cline's cline_mcp_settings.json so autonomous coding and ops tasks can read .xer, .vsdx, .ods, .eml, and Airgap .mpp/.mdb files.",
        "h1": "Connect <code>Cline</code> to legacy enterprise documents via VergeDocs MCP.",
        "lead": "When Cline investigates incident tickets or infrastructure migrations involving `.vsdx` topology diagrams, `.eml` escalation threads, or `.mdb` tables, VergeDocs MCP supplies structured JSON and Markdown in a single tool call.",
        "snippet": """{
  "mcpServers": {
    "vergedocs": {
      "command": "vergedocs",
      "args": ["mcp"],
      "disabled": false,
      "autoApprove": ["list_formats"]
    }
  }
}""",
    },
    {
        "slug": "mcp-setup-airgap-vpc-remote-bridge",
        "client": "Local MCP + Zero-Egress Airgap",
        "config_path": "VERGEDOCS_URL pointing to private Airgap container (http://127.0.0.1:8080 or internal VPC ALB)",
        "title": "Bridge MCP Clients to Zero-Egress VergeDocs Airgap Docker — VergeDocs",
        "description": "Unlock all 19 enterprise formats (.mpp, .pub, .mdb, .accdb, .pst, .msg, .wpd) in Claude, Cursor, and VS Code while keeping files inside your private Airgap container.",
        "h1": "Bridge local MCP clients to zero-egress <code>VergeDocs Airgap</code>.",
        "lead": "MIT Open Core handles 13 formats directly inside the stdio MCP process. Setting `VERGEDOCS_URL` to your local or VPC-hosted `vergedocs/airgap` container transparently extends the same `extract_document` MCP tool to `.mpp`, `.pub`, `.mdb`, `.accdb`, `.pst`, `.msg`, and `.wpd`.",
        "snippet": """# 1. Start local Airgap container on loopback only
docker run -d --name vergedocs-airgap -p 127.0.0.1:8080:8080 \\
  --read-only -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap

# 2. Point MCP env VERGEDOCS_URL=http://127.0.0.1:8080
VERGEDOCS_URL=http://127.0.0.1:8080 vergedocs mcp""",
    },
]

for _mcp in _MCP_CLIENT_SPECS:
    GUIDES.append(
        {
            "slug": _mcp["slug"],
            "category": f"MCP Client Setup · {_mcp['client']}",
            "read_time": "4 min setup guide",
            "title": _mcp["title"],
            "description": _mcp["description"],
            "h1": _mcp["h1"],
            "lead": _mcp["lead"],
            "summary_box": (
                "Zero-Dependency Stdio MCP",
                f"Configure {_mcp['config_path']} with zero external packages. Open Core works offline for 13 formats; set VERGEDOCS_URL for all 19 formats via Airgap.",
            ),
            "steps": [
                (
                    "Ensure Python 3.10+ or Node.js 18+ is available",
                    "Use `pip install vergedocs` for Python environments or `npx -y vergedocs mcp` for zero-install Node.js setups.",
                    """pip install vergedocs
# Or verify Node.js npx zero-install runner:
npx -y vergedocs formats""",
                ),
                (
                    f"Add VergeDocs to {_mcp['client']} MCP configuration",
                    f"Edit `{_mcp['config_path']}` and add the server definition below.",
                    _mcp["snippet"],
                ),
                (
                    "Verify `list_formats` and `extract_document` tool discovery",
                    f"Reload {_mcp['client']} and verify the agent sees both `list_formats` and `extract_document` tools.",
                    """# Prompt your agent:
# "Call list_formats on the vergedocs MCP server, then extract
#  sample_schedule.xer and list critical path activities." """,
                ),
                (
                    "Enforce local privacy and PII masking defaults",
                    "Keep `VERGEDOCS_URL` bound to `127.0.0.1` or an internal VPC host; IRS FIRE 1099 TINs are automatically masked (`***-**-XXXX`) before entering LLM context.",
                    """# Confirm local stdio MCP JSON-RPC handshake directly
echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | vergedocs mcp""",
                ),
            ],
            "checklist": [
                f"`{_mcp['config_path']}` valid JSON with no trailing commas.",
                "`list_formats` tool visible inside MCP client tool inspector.",
                "Local Open Core formats parse with zero external network traffic.",
                "Optional `VERGEDOCS_URL` points to loopback/VPC Airgap for `.mpp`/`.pst`/`.mdb`.",
            ],
            "faqs": [
                (
                    f"Does {_mcp['client']} need a paid VergeDocs API key to run MCP?",
                    "No. All 13 MIT Open Core formats run locally for free with zero API key.",
                ),
                (
                    "What happens if I pass an .mpp or .pst file without setting VERGEDOCS_URL?",
                    "The MCP tool returns a clear structured message explaining that `.mpp`/`.pst`/`.mdb`/`.pub`/`.wpd` require a local Airgap container or VergeDocs Cloud API URL.",
                ),
                (
                    "Where can I inspect full MCP tool schemas?",
                    "See `/docs/` for complete `list_formats` and `extract_document` JSON-RPC schemas.",
                ),
            ],
            "primary_cta": ("Read Full MCP Docs", "/docs/"),
            "secondary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
            "related_links": [
                ("Master MCP Setup Guide", "/guides/mcp-server-legacy-enterprise-documents/"),
                ("Documentation Portal", "/docs/"),
                ("Live Browser Playground", "/playground/"),
            ],
        }
    )


_AI_FRAMEWORK_SPECS: list[dict] = [
    {
        "slug": "ai-framework-langchain-legacy-document-loader",
        "framework": "LangChain",
        "title": "LangChain Custom DocumentLoader for .mpp, .xer, .vsdx & .ods — VergeDocs",
        "description": "Drop-in LangChain BaseLoader wrapping VergeDocs Open Core and Airgap Docker to emit section-aware Documents from .xer, .vsdx, .mpp, .pst, and .ods files.",
        "h1": "Build a <code>LangChain</code> loader for legacy enterprise documents.",
        "lead": "LangChain community loaders rely on heavy LibreOffice or Poppler binaries and drop `.xer`, `.mpp`, `.vsdx`, and IRS FIRE files. Wrap `vergedocs.extract_file()` (or your Airgap HTTP endpoint) in a 15-line `BaseLoader` to yield clean `Document` chunks with typed metadata.",
        "code": """from langchain_core.documents import Document
from langchain_core.document_loaders import BaseLoader
from vergedocs import extract_file

class VergeDocsLoader(BaseLoader):
    def __init__(self, path: str, chunk_size: int = 1500):
        self.path = path
        self.chunk_size = chunk_size

    def lazy_load(self):
        parsed = extract_file(self.path, chunk_size=self.chunk_size)
        for ch in parsed["chunks"]:
            yield Document(
                page_content=ch["text"],
                metadata={"source": self.path, "section": ch["section"], "format": parsed["format"]},
            )""",
    },
    {
        "slug": "ai-framework-llamaindex-dark-format-reader",
        "framework": "LlamaIndex",
        "title": "LlamaIndex BaseReader for .xer, .vsdx, .mpp & .pst Files — VergeDocs",
        "description": "Integrate VergeDocs deterministic parsers into LlamaIndex pipelines alongside LlamaParse or local vector indexes without JVM or ODBC.",
        "h1": "Add a deterministic <code>LlamaIndex</code> reader for dark enterprise formats.",
        "lead": "Pair your PDF OCR stack with a lightweight LlamaIndex `BaseReader` backed by VergeDocs so `.xer` schedules, `.vsdx` topologies, `.ods` ledgers, and Airgap `.mpp`/`.pst` archives enter `VectorStoreIndex` with section metadata intact.",
        "code": """from llama_index.core.readers.base import BaseReader
from llama_index.core.schema import Document
from vergedocs import extract_file

class VergeDocsReader(BaseReader):
    def load_data(self, file, extra_info=None):
        res = extract_file(str(file))
        base_meta = dict(extra_info or {}, format=res["format"])
        return [
            Document(text=ch["text"], metadata={**base_meta, "section": ch["section"]})
            for ch in res["chunks"]
        ]""",
    },
    {
        "slug": "ai-framework-crewai-schedule-analysis-agents",
        "framework": "CrewAI",
        "title": "CrewAI Schedule & Diagram Analysis Tool (.xer, .mpp, .vsdx) — VergeDocs",
        "description": "Equip CrewAI project-control and architecture agents with a deterministic VergeDocs extraction tool for Primavera .xer, MS Project .mpp, and Visio .vsdx files.",
        "h1": "Equip <code>CrewAI</code> agents with .xer, .mpp &amp; .vsdx parsing tools.",
        "lead": "Multi-agent CrewAI workflows stall when a schedule-analyst or infrastructure-reviewer agent encounters binary `.mpp`, `.xer`, or `.vsdx` artifacts. Expose VergeDocs as a single `@tool` returning clean Markdown and critical-path metadata.",
        "code": """from crewai.tools import tool
from vergedocs import extract_file

@tool("extract_legacy_document")
def extract_legacy_document(file_path: str) -> str:
    \"\"\"Extract Primavera .xer, Visio .vsdx, .ods, or .eml into structured Markdown.\"\"\"
    res = extract_file(file_path)
    return res["markdown"]""",
    },
    {
        "slug": "ai-framework-autogen-ediscovery-agents",
        "framework": "Microsoft AutoGen",
        "title": "Microsoft AutoGen eDiscovery & Legacy File Tools (Zero Egress) — VergeDocs",
        "description": "Register VergeDocs Airgap and Open Core extractors as typed AutoGen function tools for private .pst, .msg, .wpd, .rtf, and .eml review.",
        "h1": "Wire zero-egress legacy parsing into <code>Microsoft AutoGen</code>.",
        "lead": "AutoGen research and compliance agents operating inside private VPCs can call VergeDocs Airgap over internal HTTP to inspect `.pst`, `.msg`, `.wpd`, and `.mdb` exhibits without ever leaving your corporate perimeter.",
        "code": """import requests

def extract_airgap_document(file_path: str) -> str:
    with open(file_path, "rb") as fh:
        r = requests.post(
            "http://vergedocs-airgap:8080/v1/extract",
            files={"file": (file_path, fh)},
            timeout=30,
        )
    r.raise_for_status()
    return r.json()["markdown"]""",
    },
    {
        "slug": "ai-framework-haystack-airgap-rag-pipeline",
        "framework": "deepset Haystack",
        "title": "deepset Haystack Zero-Egress Converter Component — VergeDocs",
        "description": "Build a custom Haystack 2.x @component wrapping VergeDocs Open Core and Airgap Docker to ingest .xer, .vsdx, .mpp, and .wpd files into Qdrant or OpenSearch.",
        "h1": "Build a zero-egress <code>Haystack</code> converter component.",
        "lead": "Haystack 2.x pipelines make it straightforward to route files by extension: send `.pdf` to your OCR node and route `.xer`, `.vsdx`, `.mpp`, `.mdb`, `.pst`, and `.wpd` to a VergeDocs `@component` running locally or inside Airgap VPC.",
        "code": """from haystack import component, Document
from vergedocs import extract_file

@component
class VergeDocsConverter:
    @component.output_types(documents=list[Document])
    def run(self, paths: list[str]):
        docs = []
        for p in paths:
            res = extract_file(p)
            docs.append(Document(content=res["markdown"], meta={"path": p, "format": res["format"]}))
        return {"documents": docs}""",
    },
    {
        "slug": "ai-framework-openai-agents-sdk-function-tools",
        "framework": "OpenAI Agents SDK",
        "title": "OpenAI Agents SDK Function Tools for Legacy Files — VergeDocs",
        "description": "Expose deterministic VergeDocs extractors as @function_tool callbacks in the OpenAI Agents SDK while masking IRS FIRE TINs automatically.",
        "h1": "Add legacy format <code>@function_tool</code> support to OpenAI Agents SDK.",
        "lead": "Wrap `vergedocs` in a typed `@function_tool` so agents built with the OpenAI Agents SDK can inspect `.xer` schedules, `.vsdx` graphs, `.ods` workbooks, and TIN-masked IRS FIRE batches reliably.",
        "code": """from agents import function_tool
from vergedocs import extract_file

@function_tool
def parse_enterprise_file(file_path: str) -> dict:
    \"\"\"Parse .xer, .vsdx, .ods, .xps, .eml, .rtf, or FIRE 1099 into metadata + markdown.\"\"\"
    res = extract_file(file_path)
    return {"format": res["format"], "metadata": res["metadata"], "markdown": res["markdown"]}""",
    },
    {
        "slug": "ai-framework-dify-custom-knowledge-extractor",
        "framework": "Dify",
        "title": "Dify Knowledge Pipeline Integration with VergeDocs Airgap — VergeDocs",
        "description": "Connect self-hosted Dify workflows and knowledge ETL pipelines to VergeDocs Airgap HTTP endpoints for .mpp, .xer, .vsdx, .pub, and .pst ingestion.",
        "h1": "Integrate <code>VergeDocs Airgap</code> into self-hosted Dify workflows.",
        "lead": "Organizations self-hosting Dify inside private VPCs can call `http://vergedocs-airgap:8080/v1/extract` from Dify HTTP Request / custom tool nodes to transform `.mpp`, `.xer`, `.vsdx`, `.pub`, and `.mdb` uploads into clean Markdown chunks.",
        "code": """# Call VergeDocs Airgap from a Dify custom tool or ETL pre-processor
curl -s -X POST http://vergedocs-airgap:8080/v1/extract \\
  -F "file=@engineering_topology.vsdx" \\
  -F "chunk_size=1500" | jq -r '.markdown'""",
    },
]

for _fw in _AI_FRAMEWORK_SPECS:
    GUIDES.append(
        {
            "slug": _fw["slug"],
            "category": f"AI Frameworks · {_fw['framework']}",
            "read_time": "5 min integration guide",
            "title": _fw["title"],
            "description": _fw["description"],
            "h1": _fw["h1"],
            "lead": _fw["lead"],
            "summary_box": (
                "Zero Dependency Conflicts",
                f"Because vergedocs Open Core uses Python stdlib only, installing it into your {_fw['framework']} environment introduces zero transitive dependency or Pydantic version conflicts.",
            ),
            "steps": [
                (
                    f"Install VergeDocs alongside {_fw['framework']}",
                    "Add `vergedocs` to `requirements.txt` or `pyproject.toml` with zero extra system libraries.",
                    """pip install vergedocs""",
                ),
                (
                    f"Create the {_fw['framework']} extractor wrapper",
                    "Drop in the typed wrapper below to emit clean Markdown and section-aware chunks.",
                    _fw["code"],
                ),
                (
                    "Extend to binary Airgap formats (.mpp, .pub, .mdb, .pst, .wpd)",
                    "Set `VERGEDOCS_URL=http://vergedocs-airgap:8080` in your worker environment or call `/v1/extract` directly inside your private VPC.",
                    """export VERGEDOCS_URL="http://127.0.0.1:8080"
vergedocs extract substation_upgrade.mpp --markdown | head -n 20""",
                ),
                (
                    "Validate deterministic output in CI before production indexing",
                    "Test your loader against synthetic `.xer`, `.vsdx`, and `.ods` fixtures so schema regressions fail fast in pytest.",
                    """python -c 'from vergedocs import extract_file; print("Loader ready")'""",
                ),
            ],
            "checklist": [
                "Zero Poppler, LibreOffice, or JVM packages required in worker Dockerfiles.",
                "Section-aware `chunks` and `metadata` preserved for hybrid vector + metadata filtering.",
                "PII masking verified for IRS FIRE 1099 payloads before LLM prompt injection.",
                "Private VPC Airgap routing verified for `.mpp`, `.pst`, `.mdb`, `.pub`, and `.wpd`.",
            ],
            "faqs": [
                (
                    f"Will installing vergedocs break my existing {_fw['framework']} dependencies?",
                    "No. `vergedocs` has zero third-party runtime dependencies and introduces zero version pins.",
                ),
                (
                    "Does VergeDocs call an LLM during extraction?",
                    "No. Every parser is 100% deterministic — identical input bytes always produce identical JSON and Markdown.",
                ),
                (
                    "Where can I inspect sample JSON schemas?",
                    "Visit `/docs/` or test files interactively inside `/playground/`.",
                ),
            ],
            "primary_cta": ("Explore API & SDK Docs", "/docs/"),
            "secondary_cta": ("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
            "related_links": [
                ("VergeDocs vs LlamaParse", "/compare/vergedocs-vs-llamaparse/"),
                ("VergeDocs vs Unstructured", "/compare/vergedocs-vs-unstructured/"),
                ("Air-Gapped RAG VPC Architecture", "/guides/air-gapped-rag-document-ingestion-vpc/"),
            ],
        }
    )


_RAG_ENG_SPECS: list[dict] = [
    {
        "slug": "visio-vsdx-directed-graph-rag-mermaid",
        "category": "Diagrams & Topology · Visio .vsdx",
        "title": "Extract Visio (.vsdx) Directed Graphs & Mermaid Diagrams for RAG — VergeDocs",
        "description": "Parse Microsoft Visio (.vsdx) multi-page XML archives into FromSheet -> ToSheet directed edge lists and Mermaid graphs without Windows Visio.",
        "h1": "Extract Visio (<code>.vsdx</code>) directed graphs &amp; Mermaid topologies.",
        "lead": "Flattening Visio `.vsdx` diagrams to PDF or OCR destroys the arrow directions connecting firewalls, substations, and microservices. VergeDocs parses OPC `visio/pages/page*.xml` directly at `3.31 ms` p50 to emit `FromSheet -> ToSheet` edges.",
        "summary": ("Topology Over OCR", "Reading XML Connect elements preserves exact source-to-target flow directions and connector labels that vision OCR models routinely misread."),
        "code1": """pip install vergedocs\nvergedocs extract network_architecture.vsdx --json --out graph.json""",
        "code2": """import json\ndoc = json.load(open("graph.json"))\nfor tbl in doc["tables"]:\n    if tbl["name"] == "edges":\n        for src, dst, label in tbl["rows"][:10]:\n            print(f"{src} --> |{label}| {dst}")""",
    },
    {
        "slug": "extract-xps-oxps-fixed-page-archives",
        "category": "Fixed-Page Print Archives · XPS / OXPS",
        "title": "Extract Windows XPS & OXPS (.xps / .oxps) Print Archives on Linux — VergeDocs",
        "description": "Decode Microsoft XPS and OpenXPS (.xps/.oxps) OPC archives into clean reading-order text, Markdown, and chunks on Linux without Windows XPS Viewer.",
        "h1": "Parse Windows <code>.xps</code> &amp; <code>.oxps</code> print archives on Linux.",
        "lead": "ERP report servers, CAD plotters, and legacy Windows print-to-file workflows leave millions of `.xps` and `.oxps` documents unusable on macOS and Linux. VergeDocs decodes FixedDocumentSequence XML glyphs in pure Python at `3.79 ms` median p50.",
        "summary": ("Zero Windows Print Drivers", "Extract reading-order text and multi-page structure from .xps and .oxps archives natively inside Linux containers."),
        "code1": """pip install vergedocs\nvergedocs extract erp_audit_report.xps --markdown > report.md""",
        "code2": """from vergedocs import extract_file\ndoc = extract_file("erp_audit_report.oxps")\nprint("Pages:", doc["metadata"]["page_count"])""",
    },
    {
        "slug": "parse-opendocument-ods-odt-odp-zero-libreoffice",
        "category": "OpenDocument · Zero LibreOffice",
        "title": "Parse OpenDocument (.ods, .odt, .odp) Without LibreOffice — VergeDocs",
        "description": "Extract typed spreadsheets (.ods), text documents (.odt), and slides (.odp) in 5 ms using Python stdlib — eliminating 1.5 GB headless LibreOffice containers.",
        "h1": "Parse OpenDocument (<code>.ods</code> / <code>.odt</code> / <code>.odp</code>) with zero LibreOffice.",
        "lead": "Most ingestion stacks shell out to `soffice --headless` just to read `.ods` spreadsheets or `.odt` reports, adding 1.5 GB of GUI libraries and profile-lock crashes. VergeDocs parses ISO/IEC 26300 `content.xml` directly in RAM in `5.02 ms` p50.",
        "summary": ("1.5 GB Image Savings", "Replace fragile soffice subprocess pools with deterministic in-memory ZIP/XML extraction across .ods, .odt, and .odp."),
        "code1": """pip install vergedocs\nvergedocs extract treasury_ledger.ods --json --out ledger.json""",
        "code2": """from vergedocs import extract_file\ndoc = extract_file("treasury_ledger.ods")\nfor tbl in doc["tables"]:\n    print(tbl["name"], len(tbl["rows"]), "rows")""",
    },
    {
        "slug": "chunking-project-schedules-for-vector-rag",
        "category": "RAG Engineering · Schedule Chunking",
        "title": "WBS-Aware Chunking for Primavera .xer & MS Project .mpp Schedules — VergeDocs",
        "description": "Why fixed 512-token text splitting destroys Gantt schedule Q&A, and how WBS-grouped chunking preserves critical path and predecessor context.",
        "h1": "Chunk <code>.mpp</code> &amp; <code>.xer</code> project schedules without breaking WBS context.",
        "lead": "Splitting a project schedule blindly every 500 tokens detaches tasks from their parent WBS phase and strips predecessor IDs. VergeDocs groups task rows under WBS headings with explicit duration, total float, and predecessor metadata per chunk.",
        "summary": ("Structure-First RAG", "Every chunk generated by VergeDocs carries its parent WBS section header so LLM answers cite exact task codes and float."),
        "code1": """vergedocs extract construction_schedule.xer --chunk-size 1500 --json --out chunks.json""",
        "code2": """import json\ndoc = json.load(open("chunks.json"))\nfor c in doc["chunks"][:3]:\n    print(c["section"], "->", len(c["text"]), "chars")""",
    },
    {
        "slug": "extract-outlook-msg-attachments-and-headers",
        "category": "eDiscovery · Outlook .msg",
        "title": "Batch-Extract Outlook (.msg) Email Exhibits & Attachment SHA-256 Hashes — VergeDocs",
        "description": "Parse standalone Outlook .msg OLE2 files into clean UTF-8 Markdown, RFC headers, and attachment manifests inside a zero-egress container.",
        "h1": "Batch-extract Outlook <code>.msg</code> exhibits &amp; attachment digests offline.",
        "lead": "Litigation productions and compliance audits often deliver thousands of loose `.msg` files exported from Outlook. VergeDocs Airgap decodes OLE2 `__substg1.0_*` properties cleanly on Linux without Outlook desktop or Windows MAPI.",
        "summary": ("Zero MAPI Dependencies", "Decode ANSI and Unicode .msg streams cleanly in Linux Docker containers while recording attachment hashes for chain-of-custody."),
        "code1": """curl -s -X POST http://127.0.0.1:8080/v1/extract -F "file=@exhibit_042.msg" > msg.json""",
        "code2": """import json\ndoc = json.load(open("msg.json"))\nprint(doc["metadata"].get("subject"), doc["metadata"].get("attachments_count"))""",
    },
    {
        "slug": "parse-legacy-rtf-court-filings-python",
        "category": "Legal & Legacy Text · RTF",
        "title": "Parse Legacy CP1252 .rtf Court Filings & Statutory Symbols in Python — VergeDocs",
        "description": "Extract clean UTF-8 Markdown and tables from legacy Rich Text Format (.rtf) legal filings while preserving §, ¶, and typographic escapes in ~6 ms.",
        "h1": "Decode legacy <code>.rtf</code> legal filings &amp; statutory symbols cleanly.",
        "lead": "Decades of court filings, medical transcriptions, and contract redlines live in `.rtf` files containing `\\'a7` (`§`), `\\'b6` (`¶`), and nested table control words. VergeDocs Open Core parses `.rtf` cleanly in pure Python (`5.94 ms` median p50).",
        "summary": ("Pure-Python RTF Engine", "Preserves statutory section symbols, headings, and exhibit tables without Pandoc or LibreOffice subprocesses."),
        "code1": """pip install vergedocs\nvergedocs extract appellate_brief.rtf --markdown > brief.md""",
        "code2": """from vergedocs import extract_file\ndoc = extract_file("appellate_brief.rtf")\nprint("§ preserved:", "§" in doc["markdown"])""",
    },
    {
        "slug": "zero-dependency-python-rag-container-alpine",
        "category": "DevOps & Docker · Lean Images",
        "title": "Shrink Python RAG Containers by Eliminating Poppler, LibreOffice & JVM — VergeDocs",
        "description": "Build sub-150 MB Python RAG ingestion microservices using zero-dependency VergeDocs Open Core and slim Airgap sidecars.",
        "h1": "Shrink Python RAG containers by removing Poppler, LibreOffice &amp; JVM.",
        "lead": "Bloated 3–5 GB ingestion images slow Kubernetes autoscaling and fail CVE scanners due to hundreds of unused OS packages. Offloading legacy formats to zero-dependency `vergedocs` keeps Python workers lean and deterministic.",
        "summary": ("Minimal CVE Footprint", "Zero C-extension compilation, zero JDK, and zero LibreOffice packages inside your Python RAG worker image."),
        "code1": """# Minimal Dockerfile with zero OS binary dependencies
FROM python:3.12-slim
RUN pip install --no-cache-dir vergedocs""",
        "code2": """docker build -t rag-worker-slim . && docker images rag-worker-slim""",
    },
    {
        "slug": "ed25519-offline-airgap-license-verification",
        "category": "Security Architecture · Cryptography",
        "title": "How Offline Ed25519 License Verification Works in VergeDocs Airgap — VergeDocs",
        "description": "Technical deep-dive into VergeDocs Airgap's offline Ed25519 signed license token (vd_airgap_v1) enabling true zero-egress VPC and SCIF deployments.",
        "h1": "Offline <code>Ed25519</code> license verification inside zero-egress enclaves.",
        "lead": "True airgap software cannot phone home to a SaaS licensing server. VergeDocs Airgap embeds an Ed25519 public key inside the container and verifies `vd_airgap_v1.<payload>.<sig>` tokens strictly in RAM.",
        "summary": ("Zero Phone-Home Cryptography", "Verify entitlement tier, seat/VPC scope, and expiration locally in sub-millisecond memory with zero outbound sockets."),
        "code1": """docker run --rm --network=none -e VERGEDOCS_LICENSE_KEY="$VD_KEY" vergedocs/airgap""",
        "code2": """# Verify health inside isolated bridge network
curl -s http://127.0.0.1:8080/v1/health | jq '{airgap_mode, license_verified}'""",
    },
    {
        "slug": "kubernetes-networkpolicy-zero-egress-document-parser",
        "category": "Kubernetes · Zero-Trust Security",
        "title": "Harden Document Parsers with Deny-All Kubernetes NetworkPolicies — VergeDocs",
        "description": "Production Kubernetes Deployment and NetworkPolicy YAML for running vergedocs/airgap with zero egress, read-only rootfs, and non-root securityContext.",
        "h1": "Harden <code>vergedocs/airgap</code> with deny-all Kubernetes NetworkPolicies.",
        "lead": "Regulated security teams verify airgap claims at the CNI layer, not in vendor brochures. Apply a strict `egress: []` `NetworkPolicy` alongside `readOnlyRootFilesystem: true` and `runAsNonRoot: true`.",
        "summary": ("Defense-in-Depth Manifest", "Verify zero-egress enforcement directly inside Kubernetes with Calico/Cilium NetworkPolicies and dropped Linux capabilities."),
        "code1": """apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: vergedocs-zero-egress
spec:
  podSelector:
    matchLabels:
      app: vergedocs-airgap
  policyTypes: ["Egress"]
  egress: []""",
        "code2": """kubectl apply -f vergedocs-zero-egress.yaml && kubectl get netpol""",
    },
    {
        "slug": "hybrid-pdf-ocr-plus-vergedocs-router",
        "category": "Pipeline Architecture · Hybrid Routing",
        "title": "Build a Hybrid Document Router: PDF OCR + VergeDocs Dark Formats — VergeDocs",
        "description": "Route scanned PDFs to Docling or LlamaParse while routing .mpp, .xer, .vsdx, .pub, .mdb, .pst, .wpd, .ods, and .xps to VergeDocs deterministically.",
        "h1": "Route scanned PDFs to OCR &amp; legacy binaries to <code>VergeDocs</code>.",
        "lead": "No single parser wins at every file type. The cleanest enterprise ingestion architecture routes visual/scanned PDFs to an OCR engine and routes proprietary binary and structured formats to VergeDocs.",
        "summary": ("Best Tool Per Format", "Eliminate unsupported-extension dead letters by dispatching by file magic header and extension before chunking."),
        "code1": """from pathlib import Path
from vergedocs import extract_file

OPENCORE_EXTS = {".xer", ".vsdx", ".ods", ".odt", ".odp", ".xps", ".oxps", ".eml", ".rtf"}""",
        "code2": """def route_file(path: str):
    if Path(path).suffix.lower() in OPENCORE_EXTS:
        return extract_file(path)
    return {"route": "airgap_or_pdf_ocr", "path": path}""",
    },
    {
        "slug": "sanitize-1099-tin-pii-before-llm-indexing",
        "category": "Data Privacy · PII Redaction",
        "title": "Mask Taxpayer TINs & SSNs in IRS FIRE Files Before AI Indexing — VergeDocs",
        "description": "How VergeDocs Open Core automatically masks 9-digit SSNs and EINs (***-**-XXXX) when extracting IRS FIRE 1099 files for engineering audits and AI agents.",
        "h1": "Automatically mask 1099 <code>TIN</code> PII before LLM indexing.",
        "lead": "Feeding raw tax batches into vector databases or agent prompts risks permanent SSN leakage. VergeDocs Open Core masks payee TINs (`***-**-6789` / `**-***6789`) by default while preserving Box 1 control tie-outs — and when you need actual unmasked IRS IRIS CSV/ZIP filing after the Nov 19, 2026 FIRE closure, VergeDocs 1099 Converter runs 100% locally in your Mac or Windows browser.",
        "summary": ("Safe by Default", "Keep full unmasked SSNs strictly inside local VergeDocs 1099 Converter filings (Mac/Windows browser or .exe, $49/$149 once) while masking TINs automatically in AI and CLI pipelines."),
        "code1": """pip install vergedocs\nvergedocs extract sample_fire_1099.txt --markdown | grep -E "\\*\\*\\*-\\*\\*" """,
        "code2": """from vergedocs import extract_file\ndoc = extract_file("sample_fire_1099.txt")\nprint("Control tie-out:", doc["metadata"]["control_tie_out_passed"])""",
        "primary_cta": ("Open 1099 IRIS Converter ($49 / $149)", "/tools/1099-converter/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe"),
        "related_links": [
            ("VergeDocs 1099 IRIS Converter (Mac & Windows)", "/tools/1099-converter/"),
            ("All 18 IRS 1099 FIRE-to-IRIS Guides", "/1099/"),
            ("IRS FIRE 1099 Format Spec", "/formats/irs-fire-1099/"),
        ],
    },
    {
        "slug": "migrate-access-mdb-accdb-to-duckdb-parquet",
        "category": "Data Engineering · Access to Parquet",
        "title": "Migrate Microsoft Access (.mdb / .accdb) Tables to DuckDB & Parquet on Linux — VergeDocs",
        "description": "Extract Jet (.mdb) and ACE (.accdb) tables via VergeDocs Airgap on Linux and materialize them into DuckDB and Apache Parquet analytics files.",
        "h1": "Migrate Access (<code>.mdb</code> / <code>.accdb</code>) to DuckDB &amp; Parquet on Linux.",
        "lead": "Retiring departmental Access databases into modern Lakehouse or DuckDB tables normally stalls on Windows-only ODBC drivers. Extract typed JSON tables from VergeDocs Airgap on Linux and write Parquet directly.",
        "summary": ("Linux Lakehouse Path", "Skip Windows Access Runtime completely and land legacy departmental tables straight into DuckDB or Parquet."),
        "code1": """curl -s -X POST http://127.0.0.1:8080/v1/extract -F "file=@assets.accdb" > access.json""",
        "code2": """import duckdb, json, pandas as pd
doc = json.load(open("access.json"))
for tbl in doc["tables"]:
    df = pd.DataFrame(tbl["rows"], columns=tbl["columns"])
    df.to_parquet(f"{tbl['name']}.parquet", index=False)""",
    },
    {
        "slug": "primavera-xer-vs-ms-project-mpp-schema-normalization",
        "category": "Capital Projects · Data Modeling",
        "title": "Normalize Primavera .xer & MS Project .mpp Schedules Into One Schema — VergeDocs",
        "description": "Unify subcontractor Primavera P6 (.xer) and Microsoft Project (.mpp) schedules into one consistent JSON task, WBS, and float analytics schema.",
        "h1": "Unify <code>.xer</code> &amp; <code>.mpp</code> subcontractor schedules into one schema.",
        "lead": "Owner-operators receive `.xer` schedules from civil contractors and `.mpp` schedules from MEP subcontractors. VergeDocs extracts normalized WBS codes, durations, total float, and predecessor dependencies across both formats.",
        "summary": ("Cross-Contractor Analytics", "Run one portfolio delay and float-erosion query across mixed .xer and .mpp project submissions."),
        "code1": """vergedocs extract civil_schedule.xer --json --out civil.json\nVERGEDOCS_URL=http://127.0.0.1:8080 vergedocs extract mep_schedule.mpp --json --out mep.json""",
        "code2": """import json\nfor fn in ("civil.json", "mep.json"):\n    d = json.load(open(fn))\n    print(fn, d["format"], d["metadata"])""",
    },
    {
        "slug": "audit-legacy-ole2-compound-files-magic-bytes",
        "category": "Forensics & IT Inventory · OLE2",
        "title": "Classify Legacy OLE2 Binaries (.mpp, .pub, .msg, .vsd) by Magic Bytes & CLSID — VergeDocs",
        "description": "Identify misnamed or extensionless OLE2 Compound Files (.mpp, .pub, .msg, .vsd) vs Jet/ACE (.mdb/.accdb) and WordPerfect (.wpd) during IT share audits.",
        "h1": "Classify legacy binaries by magic header &amp; <code>OLE2</code> CLSID.",
        "lead": "Decades-old file servers often contain files missing extensions or saved with wrong suffixes. Inspecting the first 20 bytes and OLE2 root CLSID cleanly routes `.mpp`, `.pub`, `.msg`, `.mdb`, `.accdb`, and `.wpd` files — letting IT teams bulk-rescue retired Oct 2026 Microsoft Publisher `.pub` archives offline with Publisher Rescue.",
        "summary": ("Deterministic Triage & Publisher Rescue", "Route files by byte-level magic signatures rather than trusting brittle filename extensions alone, then bulk-convert discovered .pub archives offline with VergeDocs Publisher Rescue ($49–$299 one-time)."),
        "code1": """python -c '
from pathlib import Path
for p in Path("archive").rglob("*"):
    if p.is_file():
        hdr = p.read_bytes()[:20]
        if hdr.startswith(b"\\xd0\\xcf\\x11\\xe0"):
            print("OLE2:", p)
        elif hdr.startswith(b"\\xffWPC"):
            print("WordPerfect:", p)
'""",
        "code2": """# Confirm Jet/ACE Access signatures at offset 0x04
python -c 'print(open("db.accdb", "rb").read(20)[4:19])'""",
        "primary_cta": ("View Publisher Rescue ($49–$299)", "/tools/publisher-rescue/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-PublisherRescue-1.0.0-win64.exe"),
        "related_links": [
            ("VergeDocs Publisher Rescue (Bulk .pub Converter)", "/tools/publisher-rescue/"),
            ("Microsoft Publisher (.pub) Format Spec", "/formats/ms-publisher-pub/"),
            ("Formats & Specs Directory", "/formats/"),
        ],
    },
    {
        "slug": "nodejs-typescript-legacy-document-extraction",
        "category": "Node.js & TypeScript · Zero Deps",
        "title": "Parse .xer, .vsdx, .ods & .eml in Node.js 18+ With Zero npm Dependencies — VergeDocs",
        "description": "Use the MIT-licensed vergedocs npm package in Node.js and TypeScript backends to parse legacy enterprise files with zero transitive dependencies.",
        "h1": "Extract legacy formats in <code>Node.js</code> &amp; TypeScript with zero npm deps.",
        "lead": "TypeScript APIs and MCP tooling shouldn't require spawning Python subprocesses or installing native C++ bindings. `npm install vergedocs` ships pure Node.js 18+ ESM/CLI extractors with zero external dependencies.",
        "summary": ("Zero Supply-Chain Bloat", "Zero third-party npm packages means instant `npm ci` installs and minimal `package-lock.json` audit surface."),
        "code1": """npm install vergedocs\nnpx vergedocs extract construction_schedule.xer --json""",
        "code2": """import { extractFile } from "vergedocs";
const result = await extractFile("network_architecture.vsdx");
console.log(result.format, result.metadata);""",
    },
    {
        "slug": "vergedocs-cloud-api-vs-airgap-compliance-matrix",
        "category": "Architecture Decision · Cloud vs Airgap",
        "title": "VergeDocs Cloud API vs Airgap VPC: Honest Compliance Matrix — VergeDocs",
        "description": "Compare VergeDocs zero-retention Cloud API (api.vergedocs.com) against self-hosted zero-egress Airgap VPC Docker (vergedocs/airgap) and Desktop Tools.",
        "h1": "Choose Ephemeral <code>Cloud API</code> vs Zero-Egress <code>Airgap VPC</code>.",
        "lead": "Every VergeDocs deployment tier publishes clear data-handling boundaries. Use ephemeral TLS 1.3 Cloud API endpoints for rapid prototyping and non-restricted docs, or deploy `vergedocs/airgap` inside your VPC when data must never leave your perimeter.",
        "summary": ("Clear Data Boundaries", "Never guess where bytes travel: Cloud API parses strictly in volatile RAM; Airgap Docker runs with zero internet egress inside your VPC."),
        "code1": """# Cloud API (ephemeral in-memory TLS 1.3)
curl -s -X POST https://api.vergedocs.com/v1/extract \\
  -H "Authorization: Bearer $VERGEDOCS_API_KEY" \\
  -F "file=@schedule.xer" """,
        "code2": """# Airgap VPC (zero outbound egress, offline Ed25519 license)
curl -s -X POST http://127.0.0.1:8080/v1/extract \\
  -F "file=@schedule.mpp" """,
    },
]

for _rag in _RAG_ENG_SPECS:
    GUIDES.append(
        {
            "slug": _rag["slug"],
            "category": _rag["category"],
            "read_time": "5 min engineering guide",
            "title": _rag["title"],
            "description": _rag["description"],
            "h1": _rag["h1"],
            "lead": _rag["lead"],
            "summary_box": _rag["summary"],
            "steps": [
                (
                    "Install or start the appropriate VergeDocs runtime",
                    "Use zero-dependency MIT Open Core (`pip install vergedocs` / `npm install vergedocs`) or launch `vergedocs/airgap` for proprietary binary formats.",
                    _rag["code1"],
                ),
                (
                    "Execute deterministic extraction and inspect structured output",
                    "Verify metadata, typed tables, and section-aware Markdown chunks directly from stdout or JSON.",
                    _rag["code2"],
                ),
                (
                    "Integrate into your production RAG or migration workflow",
                    "Pass `chunks` directly to your embedding pipeline while retaining `metadata` fields for filtered search.",
                    """# Benchmark corpus validation & invariants check
vergedocs formats""",
                ),
            ],
            "checklist": [
                "Verified zero unnecessary OS dependencies (no JVM, Windows COM, or LibreOffice).",
                "Structured `metadata`, `tables`, and `chunks` confirmed in JSON output.",
                "Deployment boundary (Open Core local vs Cloud ephemeral vs Airgap zero-egress) matched to data classification.",
            ],
            "faqs": [
                (
                    "Is extraction 100% deterministic?",
                    "Yes. Identical input bytes always produce identical structured JSON, tables, and Markdown chunks.",
                ),
                (
                    "Can I test supported formats in the browser first?",
                    "Yes. Visit `/playground/` to test local client-side parsing with zero uploads.",
                ),
                (
                    "Where can I verify published latency and invariant benchmarks?",
                    "See `/benchmarks/` for reproducible methodology and measured median/p95 timings.",
                ),
            ],
            "primary_cta": _rag.get("primary_cta", ("Read Technical Docs", "/docs/")),
            "secondary_cta": _rag.get("secondary_cta", ("Explore Free Tools & Pricing", "/pricing/")),
            "related_links": _rag.get(
                "related_links",
                [
                    ("Formats & Specs Directory", "/formats/"),
                    ("Security & Trust Center", "/security/"),
                    ("Public Parser Benchmarks", "/benchmarks/"),
                ],
            ),
        }
    )
