# VergeDocs — Microsoft Store Partner Center Submission & Policy 10.1.1 Compliance Pack

This document contains the complete, ready-to-paste Microsoft Partner Center submission metadata, pricing tiers, visual asset inventory, Day-1 packaging workflow, and Microsoft Store Policy `10.1.1` distinct-value certification notes for all **3 policy-safe VergeDocs Windows Desktop (`.msix`) products**.

- **Publisher Display Name:** `VergeDocs`
- **Website:** `https://vergedocs.com`
- **Privacy Policy URL:** `https://vergedocs.com/privacy/`
- **Support Contact:** `support@vergedocs.com`
- **Copyright:** `© 2026 VergeDocs`
- **Age Rating (IARC):** `Everyone` (`PEGI 3` / `USK 0` / `ESRB E` — utility software with no user-generated content, no social networking, no ads, and no cloud data collection)
- **Target Platform:** `Windows 10 version 2004 (10.0.19041.0)` and `Windows 11` (`x64`, `Windows.Desktop`, `runFullTrust`)

---

## Day-1 Partner Center Build & Publisher CN Swap

Before uploading `.msix` packages to Partner Center, replace the placeholder Publisher CN (`CN=REPLACE-WITH-PARTNER-CENTER-PUBLISHER-ID`) with the exact Publisher ID issued on your Partner Center **Account settings → Organization profile → Legal info / Product Identity** page, then rebuild all 3 packages in one command:

```powershell
# 1. Preview the manifest update without changing files
python msix\update_publisher_id.py "CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX" --dry-run

# 2. Apply Partner Center Publisher CN across all 3 AppxManifest.xml files & rebuild all 3 .msix packages
python msix\update_publisher_id.py "CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX"

# 3. Verify package integrity, Policy 10.1.1 non-overlap, and exact icon/screenshot specs
pytest msix\tests\test_msix_packages.py -v
```

> **Note on Signing:** Microsoft Store automatically signs uploaded `.msix` packages with the Store certificate during ingestion; only the `<Identity Name="..." Publisher="CN=..." />` fields must match Partner Center's reserved Product Identity.

---

## Portfolio Distinctness Matrix (Microsoft Store Policy 10.1.1 Compliance)

VergeDocs intentionally ships **three genuinely distinct, non-overlapping desktop products** instead of fragmented single-format viewers:

| App | Package Identity Name | Wrapped Binary | Associated File Types | Primary Persona & Distinct Workflow | List Price |
| --- | --- | --- | --- | --- | ---: |
| **VergeDocs Studio** | `VergeDocs.VergeDocsStudio` | `VergeDocs-Suite-1.0.0-win64.exe` | `.ods`, `.odp`, `.odt`, `.wpd`, `.xps`, `.oxps`, `.mpp`, `.xer`, `.vsdx`, `.mdb`, `.accdb`, `.rtf` | Engineers, analysts & offices opening and batch-exporting 19 legacy/binary formats into Markdown, CSV, JSON, and HTML offline | `$19.99` |
| **VergeDocs Publisher Rescue** | `VergeDocs.PublisherRescue` | `VergeDocs-PublisherRescue-1.0.0-win64.exe` | `.pub` | Communications teams & IT admins running post-Oct 2026 Microsoft Publisher EOL folder audits & batch `.pub` archive migrations to PDF/DOCX/HTML/IDML | `$49.00` |
| **VergeDocs 1099 IRIS Converter** | `VergeDocs.1099IRISConverter` | `VergeDocs-1099Converter-1.0.0-win64.exe` | `.fire`, `.1099` | CPAs, payroll departments & tax filers converting 750-byte IRS Pub. 1220 FIRE files into 100-row IRS IRIS portal CSV batches and IRIS A2A XML offline | `$49.00` |

**Zero overlap guarantee:**
- **Zero shared file extensions** across the 3 apps (`12` vs `1` vs `2`, pairwise intersection = `∅`).
- **Three independent compiled executables** with distinct parsing engines, UI workflows, domain terminology, icons, and 1366×768 Storefront screenshots.

---

## App 1: VergeDocs Studio

- **Store Title:** `VergeDocs Studio`
- **Package Identity Name:** `VergeDocs.VergeDocsStudio`
- **Compiled Package:** `msix/dist/VergeDocs-Studio-1.0.0-x64.msix`
- **Category:** `Productivity` → `Utilities & tools`
- **Pricing Tier:** `$19.99` (one-time purchase; optional commercial trial configured in Partner Center if desired)
- **Short Description (92 chars / max 100):**
  > Open and batch-export 19 legacy office, project, diagram, and database formats 100% offline.
- **Search Keywords (7 / max 7):**
  `MPP viewer`, `VSDX converter`, `MDB ACCDB reader`, `ODS ODT viewer`, `XPS WPD reader`, `Primavera XER`, `offline converter`
- **Visual Assets:**
  - Icons: `msix/vergedocs-studio/assets/` (`StoreIcon300x300.png` for Store tile)
  - Screenshots (1366×768):
    1. `msix/vergedocs-studio/screenshots/01-multi-format-workbench.png` — Multi-format document workbench displaying an opened Microsoft Project (`.mpp`) schedule locally.
    2. `msix/vergedocs-studio/screenshots/02-batch-format-exporter.png` — High-speed local batch queue exporting 84 mixed legacy documents to Markdown, JSON, and CSV.
    3. `msix/vergedocs-studio/screenshots/03-offline-format-inspector.png` — Structured Visio (`.vsdx`) topology table paired with deterministic JSON payload output.

### Full Store Description (App 1)

**VergeDocs Studio** is an all-in-one offline document workbench and batch exporter for proprietary and legacy enterprise file formats on Windows 10 and Windows 11.

Instead of installing a dozen single-purpose viewers or uploading confidential engineering schedules, databases, and archives to cloud websites, VergeDocs Studio opens and extracts **19 document, schedule, diagram, and database formats** strictly on your local PC with zero network transfer and zero telemetry.

**Key Capabilities**
- **Unified Multi-Format Workbench:** Inspect Microsoft Project (`.mpp`), Primavera P6 (`.xer`), Visio (`.vsdx`), Microsoft Access (`.mdb`, `.accdb`), OpenDocument (`.ods`, `.odp`, `.odt`), WordPerfect (`.wpd`), XPS/OpenXPS (`.xps`, `.oxps`), and Rich Text (`.rtf`) in one streamlined desktop application.
- **Deterministic Batch Export:** Convert entire folders of mixed legacy files into clean **Markdown (`.md`)**, **CSV (`.csv`)**, **structured JSON (`.json`)**, and **standalone HTML (`.html`)** ready for archiving, spreadsheets, or AI/RAG pipelines.
- **100% Offline & Air-Gap Safe:** Zero cloud uploads, zero telemetry, and zero external accounts required—built for legal discovery, civil engineering, manufacturing, and regulated environments.
- **No Proprietary Suite Licenses Required:** Extract schedules, diagram connectors, and database tables without needing separate Microsoft Project, Visio, or legacy WordPerfect installations.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### Certification Notes for Microsoft Store Reviewers (App 1)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs Studio is our single consolidated multi-format viewer and batch exporter covering 12 general office, engineering, diagram, and database file extensions (`.ods`, `.odp`, `.odt`, `.wpd`, `.xps`, `.oxps`, `.mpp`, `.xer`, `.vsdx`, `.mdb`, `.accdb`, `.rtf`) in one unified application. It replaces fragmented single-format viewers and shares zero file-type associations or workflows with our two specialized migration utilities (`VergeDocs Publisher Rescue` for `.pub` EOL folder migrations and `VergeDocs 1099 IRIS Converter` for IRS tax filing conversion).
>
> **Testing Instructions:** Launch VergeDocs Studio from the Start menu (runs locally via `VergeDocs-Suite-1.0.0-win64.exe` with `runFullTrust` solely to read user-selected local files and write exported outputs to user-selected folders). No login or network connection is required.

---

## App 2: VergeDocs Publisher Rescue

- **Store Title:** `VergeDocs Publisher Rescue`
- **Package Identity Name:** `VergeDocs.PublisherRescue`
- **Compiled Package:** `msix/dist/VergeDocs-PublisherRescue-1.0.0-x64.msix`
- **Category:** `Business` → `File management`
- **Pricing Tier:** `$49.00` (one-time purchase)
- **Short Description (95 chars / max 100):**
  > Batch-migrate Microsoft Publisher (.pub) folders to PDF, DOCX, HTML, or IDML with EOL auditing.
- **Search Keywords (7 / max 7):**
  `PUB converter`, `Publisher migration`, `PUB to PDF`, `PUB to DOCX`, `PUB to IDML`, `Publisher EOL`, `batch PUB tool`
- **Visual Assets:**
  - Icons: `msix/publisher-rescue/assets/` (`StoreIcon300x300.png` for Store tile)
  - Screenshots (1366×768):
    1. `msix/publisher-rescue/screenshots/01-folder-migration-workstation.png` — Recursive `.pub` folder scanner and migration queue preserving directory hierarchy.
    2. `msix/publisher-rescue/screenshots/02-eol-audit-report.png` — Interactive Publisher End-of-Life readiness scorecard flagging legacy fonts, CMYK profiles, and linked assets.
    3. `msix/publisher-rescue/screenshots/03-batch-verification-log.png` — Post-migration verification log with page-count validation and SHA-256 checksum manifest.

### Full Store Description (App 2)

**VergeDocs Publisher Rescue** is a dedicated offline migration workstation purpose-built to rescue, audit, and convert Microsoft Publisher (`.pub`) archives following Microsoft Publisher's October 2026 End-of-Life.

Designed for communications teams, nonprofits, schools, print shops, and IT administrators inheriting hundreds or thousands of `.pub` newsletters, brochures, handbooks, and forms, Publisher Rescue automates folder-level migration without uploading sensitive publications to third-party servers.

**Key Capabilities**
- **Non-Destructive Folder Migration:** Recursively scan entire shared drives or department folders while keeping original `.pub` files untouched and preserving your exact subdirectory tree.
- **Post-EOL Readiness & Risk Audit:** Generate a standalone HTML and CSV readiness scorecard before converting—flagging missing legacy fonts, external linked assets, and older PUB 98–2007 format versions.
- **Multi-Target Local Conversion:** Batch-export `.pub` archives to **print-ready PDF**, **editable DOCX**, **HTML5 web archives**, and **IDML** using a local LibreOffice engine (`soffice`) with zero cloud uploads.
- **Audit-Grade Verification Manifest:** Automatically verify non-zero output pages and write a SHA-256 `migration_manifest.json` receipt for compliance and IT sign-off.

**System Requirement**
- Requires a local LibreOffice (`soffice`) installation for `.pub` layout rendering (includes a built-in one-click engine check).

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### Certification Notes for Microsoft Store Reviewers (App 2)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs Publisher Rescue is a specialized bulk folder-migration and post-EOL compliance auditing workstation exclusively for Microsoft Publisher (`.pub`) archives. Unlike `VergeDocs Studio` (general document viewer/extractor), Publisher Rescue orchestrates recursive `.pub` directory tree preservation, pre-flight font/link EOL risk reporting, local LibreOffice rendering pipelines, and SHA-256 migration verification manifests. It associates exclusively with `.pub` and has zero overlap with our other apps.
>
> **Testing Instructions:** Launch `VergeDocs Publisher Rescue` (wraps `VergeDocs-PublisherRescue-1.0.0-win64.exe` with `runFullTrust` to invoke local LibreOffice `soffice` and scan user-selected archive folders). Built-in pre-flight audit and engine check work offline with no account or internet access required.

---

## App 3: VergeDocs 1099 IRIS Converter

- **Store Title:** `VergeDocs 1099 IRIS Converter`
- **Package Identity Name:** `VergeDocs.1099IRISConverter`
- **Compiled Package:** `msix/dist/VergeDocs-1099IRISConverter-1.0.0-x64.msix`
- **Category:** `Business` → `Accounting & finance`
- **Pricing Tier:** `$49.00` (one-time purchase)
- **Short Description (95 chars / max 100):**
  > Convert IRS Pub. 1220 FIRE files to 100-row IRIS CSV batches and XML locally with zero uploads.
- **Search Keywords (7 / max 7):**
  `IRS IRIS converter`, `1099 FIRE to IRIS`, `Pub 1220 converter`, `1099 NEC CSV`, `IRIS XML`, `offline 1099 tool`, `tax filing`
- **Visual Assets:**
  - Icons: `msix/1099-iris-converter/assets/` (`StoreIcon300x300.png` for Store tile)
  - Screenshots (1366×768):
    1. `msix/1099-iris-converter/screenshots/01-fire-to-iris-workstation.png` — Local 750-byte IRS Pub. 1220 FIRE parser with TIN-masked payee preview and offline privacy indicator.
    2. `msix/1099-iris-converter/screenshots/02-tie-out-reconciliation.png` — Penny-exact Payer Control Total ('C' record) tie-out reconciliation across 1099-NEC, MISC, INT, and DIV.
    3. `msix/1099-iris-converter/screenshots/03-iris-xml-schema-validator.png` — Auto-split 100-row IRS IRIS Taxpayer Portal CSV batches and validated IRIS A2A XML output.

### Full Store Description (App 3)

**VergeDocs 1099 IRIS Converter** is an air-gapped Windows desktop tax compliance workstation built for CPAs, accounting firms, payroll departments, and ERP administrators transitioning from the retiring IRS FIRE system to the mandatory IRS IRIS filing platform for Tax Year 2026 / 2027 filing.

Convert legacy **750-byte fixed-width IRS Publication 1220 FIRE files** into **IRS IRIS Taxpayer Portal 100-row CSV batches** and **IRS IRIS A2A XML**—plus round-trip back to FIRE—strictly on your local workstation so recipient SSNs, EINs, and compensation totals never touch an external cloud server.

**Key Capabilities**
- **7 Supported 1099 Forms:** Full bidirectional parsing and conversion for `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-K`, and `1099-B`.
- **Automatic 100-Row IRIS Portal Splitting:** Automatically splits large payee rosters into compliant 100-row CSV batch files matching IRS IRIS Taxpayer Portal upload limits.
- **IRIS A2A XML & Round-Trip Verification:** Generate schema-structured IRIS XML transmissions and run bidirectional `IRIS -> FIRE` round-trip validation checks.
- **Penny-Exact Tie-Out Reports:** Reconcile every FIRE `T/A/B/C/K/F` record and box total against generated IRIS outputs with zero-variance JSON workpaper reports.
- **Zero Cloud SSN Exposure:** 100% offline local execution with zero telemetry, zero network calls, and TIN masking in on-screen previews.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### Certification Notes for Microsoft Store Reviewers (App 3)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs 1099 IRIS Converter is a specialized IRS tax-compliance conversion workstation designed exclusively for converting 750-byte IRS Publication 1220 FIRE files (`.fire`, `.1099`) into IRS IRIS 100-row CSV batches and IRIS XML with automated payer control-total reconciliation. It serves tax and payroll professionals and has completely distinct domain logic, file-type associations, UI, and binary from `VergeDocs Studio` and `VergeDocs Publisher Rescue`.
>
> **Testing Instructions:** Launch `VergeDocs 1099 IRIS Converter` (wraps `VergeDocs-1099Converter-1.0.0-win64.exe` with `runFullTrust` for strictly local file I/O so confidential taxpayer TIN/SSN records never leave the machine). No account, API key, or network connection is required to inspect or convert local test FIRE files.
