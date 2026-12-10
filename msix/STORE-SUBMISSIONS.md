# VergeDocs — Microsoft Store Partner Center Submission & Policy 10.1.1 Compliance Pack

This document contains the complete, ready-to-paste Microsoft Partner Center submission metadata, pricing tiers, visual asset inventory, Day-1 packaging workflow, and Microsoft Store Policy `10.1.1` distinct-value certification notes for all **3 policy-safe VergeDocs Windows Desktop (`.msix`) products**.

- **Publisher Display Name:** `VergeDocs`
- **Website:** `https://vergedocs.com`
- **Privacy Policy URL:** `https://vergedocs.com/privacy/`
- **Support Contact:** `support@vergedocs.com`
- **Copyright:** `© 2026 VergeDocs`
- **Age Rating (IARC):** `Everyone` (`PEGI 3` / `USK 0` / `ESRB E` — utility software with no user-generated content, no social networking, no ads, and no cloud data collection)
- **Target Platform:** `Windows 10 version 2004 (10.0.19041.0)` and `Windows 11` (`x64`, `Windows.Desktop`, `runFullTrust`)
- **Packaging Model:** GUI-subsystem (`--windowed`) PyInstaller `--onedir` layouts inside `.msix` (zero runtime `%TEMP%\_MEI*` extraction; Store signing covers every binary and DLL), with Policy `10.8.1` / `10.8.2` automatic Store unlock (zero external paywall links or license-key prompts inside MSIX builds).

---

## Day-1 Partner Center Build & Publisher CN / Identity Swap

Before uploading `.msix` packages to Partner Center, apply your exact Partner Center **Publisher CN** and **Identity Name prefix** (or per-app `--identity-name`), then rebuild all 3 packages in one command:

```powershell
# 1. Preview the manifest update without changing files
python msix\update_publisher_id.py "CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX" --identity-prefix "12345YourPublisher" --dry-run

# 2. Apply Partner Center Publisher CN & Identity Prefix across all 3 AppxManifest.xml files & rebuild all 3 .msix packages
python msix\update_publisher_id.py "CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX" --identity-prefix "12345YourPublisher"

# 3. Verify package integrity, Policy 10.1.1 non-overlap, and exact icon/screenshot specs
pytest msix\tests\test_msix_packages.py -v
```

> **Note on Signing:** Microsoft Store automatically signs uploaded `.msix` packages with the Store certificate during ingestion; only the `<Identity Name="..." Publisher="CN=..." />` fields must match Partner Center's reserved Product Identity.

---

## Portfolio Distinctness Matrix (Microsoft Store Policy 10.1.1 Compliance)

VergeDocs intentionally ships **three genuinely distinct, non-overlapping desktop products** instead of fragmented single-format viewers:

| App | Package Identity Name | Wrapped Binary (`--onedir`) | Associated File Types | Primary Persona & Distinct Workflow | List Price |
| --- | --- | --- | --- | --- | ---: |
| **VergeDocs Studio** | `VergeDocs.VergeDocsStudio` | `app\VergeDocs-Suite-1.0.0-win64.exe` | `.ods`, `.odp`, `.odt`, `.wpd`, `.xps`, `.oxps`, `.mpp`, `.xer`, `.vsdx`, `.mdb`, `.accdb`, `.rtf` | Engineers, analysts & offices inspecting legacy project schedules, diagrams, spreadsheets, email chains, and legal filings locally with Rendered Tables, RAG Markdown, and Structured JSON export | `$29.99` |
| **VergeDocs Publisher Rescue** | `VergeDocs.PublisherRescue` | `app\VergeDocs-PublisherRescue-1.0.0-win64.exe` | `.pub` | Communications teams & IT admins running post-Oct 2026 Microsoft Publisher EOL folder migrations to PDF, DOCX, and PPTX offline with built-in extractor + optional LibreOffice and CSV conversion reports | `$49.00` |
| **VergeDocs 1099 IRIS Converter** | `VergeDocs.1099IRISConverter` | `app\VergeDocs-1099Converter-1.0.0-win64.exe` | `.fire`, `.1099` | CPAs, payroll departments & tax filers converting 750-byte IRS Pub. 1220 FIRE files into 100-row IRS IRIS portal CSV batches and structured IRIS Exchange XML (well-formed XML verified locally) with payer tie-out reconciliation offline | `$49.00` |

**Zero overlap guarantee:**
- **Zero shared file extensions** across the 3 apps (`12` vs `1` vs `2`, pairwise intersection = `∅`).
- **Policy 10.1.1 runtime isolation:** When packaged as Microsoft Store MSIX, `VergeDocs Studio` automatically hides `.pub` and IRS `1099` tabs/samples so there is zero workflow overlap with `VergeDocs Publisher Rescue` or `VergeDocs 1099 IRIS Converter`.
- **Three independent compiled `--onedir` GUI executables** with distinct parsing engines, UI workflows, domain terminology, icons, and real 1366×768 application screenshots.

---

## App 1: VergeDocs Studio

- **Store Title:** `VergeDocs Studio`
- **Package Identity Name:** `VergeDocs.VergeDocsStudio`
- **Compiled Package:** `msix/dist/VergeDocs-Studio-1.0.0-x64.msix`
- **Category:** `Productivity` → `Utilities & tools`
- **Pricing Tier:** `$29.99` (one-time purchase; full offline capabilities unlocked automatically with no external license prompt)
- **Short Description (94 chars / max 100):**
  > Open and inspect legacy project, diagram, spreadsheet, email, and office files 100% offline.
- **Search Keywords (7 / max 7):**
  `MPP viewer`, `VSDX converter`, `MDB ACCDB reader`, `ODS ODT viewer`, `XPS WPD reader`, `Primavera XER`, `offline viewer`
- **Visual Assets:**
  - Icons: `msix/vergedocs-studio/assets/` (`StoreIcon300x300.png` for Partner Center Store tile; unplated `Square44x44Logo.targetsize-48_altform-unplated.png` packaged in `.msix`)
  - Screenshots (1366×768, captured directly from the live VergeDocs Studio workbench):
    1. `msix/vergedocs-studio/screenshots/01-multi-format-workbench.png` — Local multi-format workbench home with drag-and-drop canvas and built-in enterprise samples (`.XER`, `.VSDX`, `.ODS`, `.RTF`, `.EML`).
    2. `msix/vergedocs-studio/screenshots/02-batch-format-exporter.png` — Rendered Tables & Outline view inspecting a 60-task Primavera P6 (`.xer`) construction schedule with live row filtering and Metadata Inspector drawer.
    3. `msix/vergedocs-studio/screenshots/03-offline-format-inspector.png` — Visio (`.vsdx`) network diagram inspected in Structured JSON view with one-click local Markdown and JSON export.

### Full Store Description (App 1)

**VergeDocs Studio** is a calm, local-first offline document workbench for inspecting proprietary and legacy enterprise file formats on Windows 10 and Windows 11.

Instead of installing a dozen single-purpose viewers or uploading confidential engineering schedules, diagrams, ledgers, and legal filings to cloud websites, VergeDocs Studio parses files strictly in memory on your PC with zero network transfer and zero disk retention.

**Key Capabilities**
- **Unified Multi-Format Workbench:** Inspect Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), OpenDocument (`.ods`, `.odt`, `.odp`), Rich Text (`.rtf`), RFC 5322 email threads (`.eml`, `.msg`, `.mbox`), XPS/OpenXPS (`.xps`, `.oxps`), plus optional local-adapter formats (`.mpp`, `.mdb`, `.accdb`, `.wpd`) in one streamlined desktop application.
- **Three Structured Views:** Switch instantly between **Rendered Tables & Outline** (with interactive row filtering), **RAG Markdown**, and **Structured JSON**—plus a collapsible **Metadata Inspector** showing parser latency, tables, and RAG chunks.
- **One-Click Local Export & File Associations:** Double-click supported files from Windows Explorer to pre-load them directly in the workbench, then export clean `.md` or `.json` files locally with a single click.
- **100% Offline & Zero Retention:** Zero cloud uploads, zero telemetry, and zero external accounts required—built for legal discovery, engineering, finance, and regulated teams.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### Certification Notes for Microsoft Store Reviewers (App 1)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs Studio is our single consolidated multi-format viewer and extractor covering 12 general office, engineering, diagram, and database file extensions (`.ods`, `.odp`, `.odt`, `.wpd`, `.xps`, `.oxps`, `.mpp`, `.xer`, `.vsdx`, `.mdb`, `.accdb`, `.rtf`) in one unified application. Inside the Microsoft Store package, `.pub` and IRS `1099` workflows are excluded so there is zero overlap with `VergeDocs Publisher Rescue` or `VergeDocs 1099 IRIS Converter`.
>
> **Testing Instructions:** Launch VergeDocs Studio from the Start menu (runs a GUI-subsystem local workbench on an ephemeral loopback port `127.0.0.1:<free>`, opens your default browser automatically, and shows a compact desktop status window with **Open in Browser** and **Quit** controls). Click any built-in sample tile (e.g., Construction Schedule `.XER` or Network Diagram `.VSDX`) or double-click a supported file to inspect it offline. No login, license key, or network connection is required.

---

## App 2: VergeDocs Publisher Rescue

- **Store Title:** `VergeDocs Publisher Rescue`
- **Package Identity Name:** `VergeDocs.PublisherRescue`
- **Compiled Package:** `msix/dist/VergeDocs-PublisherRescue-1.0.0-x64.msix`
- **Category:** `Business` → `File management`
- **Pricing Tier:** `$49.00` (one-time purchase; full offline capabilities unlocked automatically with no external license prompt)
- **Short Description (94 chars / max 100):**
  > Offline batch Microsoft Publisher (.pub) folder converter to PDF, DOCX, and PPTX with reports.
- **Search Keywords (7 / max 7):**
  `PUB converter`, `Publisher migration`, `PUB to PDF`, `PUB to DOCX`, `PUB to PPTX`, `Publisher EOL`, `batch PUB tool`
- **Visual Assets:**
  - Icons: `msix/publisher-rescue/assets/` (`StoreIcon300x300.png` for Partner Center Store tile; unplated `Square44x44Logo.targetsize-48_altform-unplated.png` packaged in `.msix`)
  - Screenshots (1366×768, captured directly from the live VergeDocs Publisher Rescue desktop GUI and generated audit report):
    1. `msix/publisher-rescue/screenshots/01-folder-migration-workstation.png` — Native desktop workstation with source/output folder pickers, PDF/DOCX/PPTX format selector, Dry run toggle, and built-in offline engine status.
    2. `msix/publisher-rescue/screenshots/02-eol-audit-report.png` — Standalone HTML Publisher Oct 2026 EOL Migration Audit Report summarizing pages, frames, embedded media, and font fallback recommendations.
    3. `msix/publisher-rescue/screenshots/03-batch-verification-log.png` — Live folder conversion progress bar, per-file status log, and `conversion-report.csv` completion summary.

### Full Store Description (App 2)

**VergeDocs Publisher Rescue** is a dedicated offline migration workstation purpose-built to rescue and convert Microsoft Publisher (`.pub`) files and folders following Microsoft Publisher's October 2026 End-of-Life.

Designed for communications teams, nonprofits, schools, print shops, and IT administrators inheriting archives of `.pub` newsletters, brochures, handbooks, and forms, Publisher Rescue automates folder-level conversion locally without uploading sensitive documents to third-party servers.

**Key Capabilities**
- **Works Out of the Box Offline:** Includes a built-in pure-Python offline `.pub` extractor that writes real **PDF**, **DOCX**, and **PPTX** files immediately—and automatically upgrades to full DTP layout rendering whenever local **LibreOffice (`soffice`)** is installed.
- **Non-Destructive Folder Mirroring:** Recursively converts entire folder trees (or a single double-clicked `.pub` file) while keeping original `.pub` files untouched and mirroring your exact subdirectory structure in the output folder.
- **Dry-Run Mode, EOL Audit Report & Corrupt-File Safety:** Preview every discovered `.pub` file before converting, click **Generate EOL Audit Report (.html)** to produce a standalone HTML Oct 2026 migration audit (pages, frames, embedded media, and font fallbacks), skip 0-byte or corrupted containers gracefully without aborting the batch, and write a structured `conversion-report.csv` audit log.
- **Live Progress & Output Folder Inspection:** Monitor per-file conversion timing and status in the built-in progress console, cancel cleanly between files, and open your mirrored output directory directly from the workstation.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### Certification Notes for Microsoft Store Reviewers (App 2)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs Publisher Rescue is a specialized bulk folder-migration utility exclusively for Microsoft Publisher (`.pub`) archives. Unlike `VergeDocs Studio` (general document viewer/extractor), Publisher Rescue orchestrates recursive `.pub` directory tree preservation, PDF/DOCX/PPTX batch conversion (via built-in offline extractor or optional local LibreOffice), HTML EOL Migration Audit Reports, and `conversion-report.csv` logging. It associates exclusively with `.pub` and has zero overlap with our other apps.
>
> **Testing Instructions:** Launch `VergeDocs Publisher Rescue` from the Start menu or double-click any `.pub` file (opens the native desktop GUI directly with zero console window). Select a source folder (or pre-loaded `.pub` file), choose an output folder and format (`PDF`, `DOCX`, or `PPTX`), and click **Convert Folder** (or click **Generate EOL Audit Report (.html)** to inspect pages, frames, media, and font fallbacks). Works 100% offline out-of-the-box even without LibreOffice installed; no account, license key, or internet access is required.

---

## App 3: VergeDocs 1099 IRIS Converter

- **Store Title:** `VergeDocs 1099 IRIS Converter`
- **Package Identity Name:** `VergeDocs.1099IRISConverter`
- **Compiled Package:** `msix/dist/VergeDocs-1099IRISConverter-1.0.0-x64.msix`
- **Category:** `Business` → `Accounting & finance`
- **Pricing Tier:** `$49.00` (one-time purchase; full offline capabilities unlocked automatically with no external license prompt)
- **Short Description (95 chars / max 100):**
  > Convert IRS Pub. 1220 FIRE files to 100-row IRIS CSV batches and XML locally with zero uploads.
- **Search Keywords (7 / max 7):**
  `IRS IRIS converter`, `1099 FIRE to IRIS`, `Pub 1220 converter`, `1099 NEC CSV`, `IRIS XML`, `offline 1099 tool`, `tax filing`
- **Visual Assets:**
  - Icons: `msix/1099-iris-converter/assets/` (`StoreIcon300x300.png` for Partner Center Store tile; unplated `Square44x44Logo.targetsize-48_altform-unplated.png` packaged in `.msix`)
  - Screenshots (1366×768, captured directly from the live VergeDocs 1099 Converter desktop UI):
    1. `msix/1099-iris-converter/screenshots/01-fire-to-iris-workstation.png` — Local 750-byte IRS Pub. 1220 FIRE upload workstation with TIN-masked privacy guarantee and built-in sample loader.
    2. `msix/1099-iris-converter/screenshots/02-tie-out-reconciliation.png` — Payer control-total tie-out summary, preflight checks, and TIN-masked payee inspection table.
    3. `msix/1099-iris-converter/screenshots/03-iris-xml-schema-validator.png` — IRIS Taxpayer Portal 100-row CSV batch preview and one-click IRIS CSV / ZIP / structured IRIS Exchange XML (well-formed XML verified locally) export.

### Full Store Description (App 3)

**VergeDocs 1099 IRIS Converter** is an air-gapped Windows desktop tax compliance workstation built for CPAs, accounting firms, payroll departments, and ERP administrators transitioning from the retiring IRS FIRE system to the mandatory IRS IRIS filing platform for Tax Year 2026 / 2027 filing.

Convert legacy **750-byte fixed-width IRS Publication 1220 FIRE files** into **IRS IRIS Taxpayer Portal 100-row CSV batches** and **structured IRIS Exchange XML (well-formed XML verified locally)** strictly on your local workstation so recipient SSNs, EINs, and compensation totals never touch an external cloud server.

**Key Capabilities**
- **7 Supported 1099 Forms:** Full offline parsing and conversion for `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-K`, and `1099-B`.
- **Automatic 100-Row IRIS Portal Splitting:** Automatically splits large payee rosters into compliant 100-row CSV batch files matching IRS IRIS Taxpayer Portal upload limits.
- **Structured IRIS Exchange XML Export:** Generate structured IRIS Exchange XML (well-formed XML verified locally) alongside 100-row CSV batches and ZIP archives.
- **Penny-Exact Tie-Out & Preflight Checks:** Reconcile every FIRE `T/A/B/C/K/F` record and box total against generated IRIS outputs with zero-variance workpaper reports and preflight validation.
- **Zero Cloud SSN Exposure:** 100% offline local execution with zero telemetry, zero network calls, and TIN masking in on-screen previews.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### Certification Notes for Microsoft Store Reviewers (App 3)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs 1099 IRIS Converter is a specialized IRS tax-compliance conversion workstation designed exclusively for converting 750-byte IRS Publication 1220 FIRE files (`.fire`, `.1099`) into IRS IRIS 100-row CSV batches and structured IRIS Exchange XML (well-formed XML verified locally) with automated payer control-total reconciliation. It serves tax and payroll professionals and has completely distinct domain logic, file-type associations, UI, and binary from `VergeDocs Studio` and `VergeDocs Publisher Rescue`.
>
> **Testing Instructions:** Launch `VergeDocs 1099 IRIS Converter` from the Start menu (runs locally on loopback with `runFullTrust` strictly for local file I/O so confidential taxpayer TIN/SSN records never leave the machine). Click the built-in sample button or open a local test FIRE file to inspect tie-out totals and export IRIS CSV/XML offline. No account, license key, or network connection is required.
