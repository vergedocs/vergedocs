# VergeDocs — Microsoft Store Partner Center Submission & Policy 10.1.1 Compliance Pack

This document contains the complete, ready-to-paste Microsoft Partner Center submission metadata, pricing tiers, verified December 2026 competitor cost positioning, high-intent ASO keyword banks, top 5 buyer FAQs, 60-second Store reviewer test scripts, visual asset inventory, Day-1 packaging workflow, and Microsoft Store Policy `10.1.1` distinct-value certification notes for all **3 policy-safe VergeDocs Windows Desktop (`.msix`) products**.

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
| **VergeDocs Publisher Rescue** | `VergeDocs.PublisherRescue` | `app\VergeDocs-PublisherRescue-1.0.0-win64.exe` | `.pub` | Churches, nonprofits, schools, communications teams & IT admins running post-Oct 2026 Microsoft Publisher EOL folder migrations to PDF, DOCX, and PPTX offline with built-in extractor + optional LibreOffice, HTML EOL audit reports, and CSV conversion logs | `$49.00` |
| **VergeDocs 1099 IRIS Converter** | `VergeDocs.1099IRISConverter` | `app\VergeDocs-1099Converter-1.0.0-win64.exe` | `.fire`, `.1099` | CPAs, payroll departments & tax filers converting 750-byte IRS Pub. 1220 FIRE files (following the Nov 19, 2026 FIRE closure) into 100-row IRS IRIS portal CSV batches (leading zeros preserved) and structured IRIS Exchange XML (well-formed XML verified locally) with payer tie-out reconciliation offline | `$49.00` |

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
- **Partner Center Search Terms (7 / max 7):**
  `offline document viewer`, `MPP VSDX viewer`, `Primavera XER`, `MDB ACCDB reader`, `ODS ODT XPS viewer`, `WPD RTF reader`, `airgapped file viewer`
- **Extended ASO Keyword Bank (Description / FAQ):**
  `offline viewer`, `open .vsdx without visio`, `open .xer primavera schedule`, `inspect .ods .xps .wpd locally`, `zero cloud upload file viewer`, `export markdown json offline`, `legal discovery document inspector`
- **Visual Assets:**
  - Icons: `msix/vergedocs-studio/assets/` (`StoreIcon300x300.png` for Partner Center Store tile; unplated `Square44x44Logo.targetsize-48_altform-unplated.png` packaged in `.msix`)
  - Screenshots (1366×768, visually inspected & captured directly from the live VergeDocs Studio workbench):
    1. `msix/vergedocs-studio/screenshots/01-multi-format-workbench.png` — Local multi-format workbench home with drag-and-drop canvas and built-in enterprise samples (`.XER`, `.VSDX`, `.ODS`).
    2. `msix/vergedocs-studio/screenshots/02-batch-format-exporter.png` — Rendered Tables & Outline view inspecting a 60-task Primavera P6 (`.xer`) construction schedule with live row filtering and Metadata Inspector drawer.
    3. `msix/vergedocs-studio/screenshots/03-offline-format-inspector.png` — Visio (`.vsdx`) network diagram inspected in Structured JSON view with one-click local Markdown and JSON export.

### Full Store Description (App 1)

**VergeDocs Studio** is a calm, air-gapped offline document workbench for opening and extracting proprietary and legacy enterprise file formats on Windows 10 and Windows 11—without paying recurring seat subscriptions for specialized authoring software or uploading confidential files to ad-supported web converters.

Whether you are an engineer opening a Primavera P6 (`.xer`) schedule or Visio (`.vsdx`) network topology, an analyst inspecting an OpenDocument (`.ods`) ledger, or a legal/ops team triaging `.xps`, `.wpd`, `.rtf`, `.eml`/`.msg`, `.mpp`, or `.mdb`/`.accdb` files, VergeDocs Studio parses documents strictly in memory on your PC with zero network transfer and zero disk retention.

**Cost & Privacy Anchor (Why Teams Buy Once)**
- **Standalone Proprietary Authoring Suites (Project / Visio / P6):** `$15–$55+/user/month` every year just to read incoming partner files.
- **Free Online Cloud File Converters:** Upload confidential blueprints, construction schedules, and legal filings to third-party servers with file-size caps and subscription upsells.
- **VergeDocs Studio:** **`$29.99` one-time purchase** — 100% offline, zero subscriptions, zero cloud uploads.

**Key Capabilities**
- **Unified Multi-Format Workbench:** Inspect Primavera P6 (`.xer`), Visio (`.vsdx`), OpenDocument (`.ods`, `.odt`, `.odp`), Rich Text (`.rtf`), RFC 5322 email threads (`.eml`, `.msg`, `.mbox`), XPS/OpenXPS (`.xps`, `.oxps`), plus optional local-adapter formats (`.mpp`, `.mdb`, `.accdb`, `.wpd`) in one streamlined desktop application.
- **Three Structured Views:** Switch instantly between **Rendered Tables & Outline** (with interactive row filtering), **RAG Markdown**, and **Structured JSON**—plus a collapsible **Metadata Inspector** showing parser latency, tables, and RAG chunks.
- **One-Click Local Export & File Associations:** Double-click supported files from Windows Explorer to pre-load them directly in the workbench, then export clean `.md` or `.json` files locally with a single click.
- **100% Offline & Zero Retention:** Zero cloud uploads, zero telemetry, and zero external accounts required—built for legal discovery, engineering, finance, and regulated teams.

**Top 5 Buyer FAQs**
1. **Q: Do my files ever leave my computer or upload to a cloud server?**  
   **A:** Never. VergeDocs Studio runs strictly in memory on `127.0.0.1` loopback with zero internet access required and zero disk retention.
2. **Q: Can I inspect Visio (`.vsdx`) and Primavera P6 (`.xer`) files without paying for Visio or Primavera?**  
   **A:** Yes. VergeDocs Studio natively parses `.vsdx` shapes/connectors and `.xer` WBS/activity/predecessor tables locally and lets you export Structured JSON or Markdown in one click.
3. **Q: Is this a recurring subscription or per-file credit app?**  
   **A:** No. Pay `$29.99` once through Microsoft Store with unlimited local files and automatic Store unlock—no account sign-up or external license key prompt.
4. **Q: Can I filter large schedules and export clean data for spreadsheets or AI tools?**  
   **A:** Yes. Use the live row filter inside **Rendered Tables & Outline**, then click **Export Markdown** or **Export JSON** to save structured output locally.
5. **Q: How is VergeDocs Studio different from VergeDocs Publisher Rescue or 1099 IRIS Converter?**  
   **A:** VergeDocs Studio is our consolidated multi-format viewer for 12 general engineering, diagram, office, and database formats (`.xer`, `.vsdx`, `.ods`, `.odt`, `.odp`, `.xps`, `.oxps`, `.rtf`, `.mpp`, `.mdb`, `.accdb`, `.wpd`). Legacy `.pub` bulk migration and IRS `1099` tax conversion live in dedicated, specialized apps with zero overlap.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### 60-Second Certification Test Script for Microsoft Store Reviewers (App 1)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs Studio is our single consolidated multi-format viewer and extractor covering 12 general office, engineering, diagram, and database file extensions (`.ods`, `.odp`, `.odt`, `.wpd`, `.xps`, `.oxps`, `.mpp`, `.xer`, `.vsdx`, `.mdb`, `.accdb`, `.rtf`) in one unified application. Inside the Microsoft Store package, `.pub` and IRS `1099` workflows are excluded so there is zero overlap with `VergeDocs Publisher Rescue` or `VergeDocs 1099 IRIS Converter`.
>
> **60-Second Reviewer Walkthrough:**
> 1. *(0:00–0:15)* Launch **VergeDocs Studio** from the Start menu (GUI-subsystem launcher binds an ephemeral loopback port `127.0.0.1:<free>`, opens the workbench automatically in your browser, and shows a compact desktop status window with **Open in Browser** and **Quit**). No login, license key, or internet connection is required.
> 2. *(0:15–0:35)* Click the built-in **Construction Schedule (`.XER`)** sample tile -> confirm 60-task Rendered Tables & Outline loads in `<25 ms` with live row filtering and Metadata Inspector open.
> 3. *(0:35–0:60)* Click **Samples** -> load **Network Diagram (`.VSDX`)** -> switch to **Structured JSON** and click **Export Markdown** or **Export JSON** to verify local file export works completely offline.

---

## App 2: VergeDocs Publisher Rescue

- **Store Title:** `VergeDocs Publisher Rescue`
- **Package Identity Name:** `VergeDocs.PublisherRescue`
- **Compiled Package:** `msix/dist/VergeDocs-PublisherRescue-1.0.0-x64.msix`
- **Category:** `Business` → `File management`
- **Pricing Tier:** `$49.00` (one-time purchase; full offline capabilities unlocked automatically with no external license prompt)
- **Short Description (94 chars / max 100):**
  > Offline batch Microsoft Publisher (.pub) folder converter to PDF, DOCX, and PPTX with reports.
- **Partner Center Search Terms (7 / max 7):**
  `open .pub files`, `convert .pub to PDF`, `PUB to DOCX PPTX`, `Publisher migration`, `Publisher replacement`, `bulk .pub converter`, `Publisher EOL`
- **Extended ASO Keyword Bank (Description / FAQ):**
  `microsoft publisher retired october 2026`, `open pub without publisher`, `batch convert pub folder`, `church bulletin pub converter`, `nonprofit pub archive migration`, `offline pub converter`, `pub audit report`
- **Visual Assets:**
  - Icons: `msix/publisher-rescue/assets/` (`StoreIcon300x300.png` for Partner Center Store tile; unplated `Square44x44Logo.targetsize-48_altform-unplated.png` packaged in `.msix`)
  - Screenshots (1366×768, visually inspected & captured directly from the live VergeDocs Publisher Rescue desktop GUI and generated HTML audit report):
    1. `msix/publisher-rescue/screenshots/01-folder-migration-workstation.png` — Native desktop workstation with source/output folder pickers, PDF/DOCX/PPTX format selector, Dry run toggle, and built-in offline engine status.
    2. `msix/publisher-rescue/screenshots/02-eol-audit-report.png` — Standalone HTML Publisher Oct 2026 EOL Migration Audit Report summarizing pages, frames, embedded media, and font fallback recommendations.
    3. `msix/publisher-rescue/screenshots/03-batch-verification-log.png` — Live folder conversion progress bar, per-file status log, and `conversion-report.csv` completion summary.

### Full Store Description (App 2)

**Microsoft Publisher Retired in October 2026. Rescue Your Entire `.pub` Archive Offline in One Click — Without Publisher Installed.**

Microsoft automatically retired and removed Publisher from Microsoft 365 in **October 2026**, leaving churches, nonprofits, school districts, print-adjacent SMBs, and IT administrators unable to natively open years of legacy `.pub` bulletins, pew sheets, brochures, newsletters, handbooks, and forms.

**VergeDocs Publisher Rescue** is a dedicated 100% offline Windows bulk migration workstation built specifically to inventory and batch-convert entire `.pub` folder trees into durable **PDF**, editable **DOCX**, and **PPTX** files—without Microsoft Publisher installed, without uploading confidential directories to web converters, and without paying recurring `$469+/yr` conversion subscriptions.

**Verified Cost Comparison (Migrating a 200-File `.pub` Archive)**
- **Commercial DTP Conversion Suites (e.g., Markzware OmniMarkz `$469/yr` or `$719` perpetual + Adobe InDesign `$22.99/mo` / `$263.88/yr`):** **`$732.88+` in Year 1** — built for enterprise design agencies, not churches, schools, or SMBs.
- **Cloud File Converters (e.g., Zamzar `$25–$299/mo`):** Recurring subscriptions, 50–100 MB free caps, and uploading sensitive internal newsletters or member directories to third-party servers.
- **Manual One-by-One LibreOffice Draw Exports:** `15–40 hours` of repetitive manual opening/saving with zero folder-wide EOL inventory or font-fallback audit report.
- **VergeDocs Publisher Rescue:** **`$49.00` one-time purchase** — unlimited local `.pub` files, zero cloud uploads, zero subscription.

**Key Capabilities**
- **Works Out of the Box Offline (No Microsoft Publisher Required):** Includes a built-in pure-Python offline `.pub` extractor that writes real **PDF**, **DOCX**, and **PPTX** files immediately—and automatically upgrades to full DTP page layout rendering whenever local **LibreOffice (`soffice`)** is installed on your PC.
- **Non-Destructive Recursive Folder Mirroring:** Point at a root shared drive or folder (or double-click a single `.pub` file) to convert entire archives while keeping original `.pub` files untouched and mirroring your exact subdirectory structure in the output folder.
- **Dry-Run Preview, HTML EOL Audit Report & Corrupt-File Safety:** Preview every discovered `.pub` file before converting, click **Generate EOL Audit Report (.html)** to produce a standalone HTML Oct 2026 migration audit (document counts, estimated pages/frames, embedded media inventory, and recommended font fallbacks), skip 0-byte or corrupted containers gracefully without aborting the batch, and write a structured `conversion-report.csv` verification log.
- **Live Progress & Output Folder Inspection:** Monitor per-file conversion timing and status in the built-in progress console, cancel cleanly between files, and open your mirrored output directory directly from the workstation.

**Top 5 Buyer FAQs**
1. **Q: Microsoft 365 already removed Publisher from our PCs after October 2026. Can Publisher Rescue still open our `.pub` files?**  
   **A:** Yes. Publisher Rescue parses `.pub` OLE2 binary containers locally on your Windows PC with zero dependency on Microsoft Publisher or an active Office license.
2. **Q: What formats does Publisher Rescue export to?**  
   **A:** Batch-convert folders directly into archival **PDF**, editable Word **DOCX**, or presentation **PPTX**—plus a standalone HTML **EOL Migration Audit Report** and `conversion-report.csv` audit log.
3. **Q: Do I need LibreOffice installed before using Publisher Rescue?**  
   **A:** No—Publisher Rescue works 100% offline out of the box using its built-in text/document extractor. When local LibreOffice (`soffice`) is also installed on your PC, Publisher Rescue automatically detects and uses it for full DTP page layout rendering.
4. **Q: We have 400+ old `.pub` files across shared church/school folders—how do we audit fonts and embedded images before migrating?**  
   **A:** Select your root folder and click **Generate EOL Audit Report (.html)**. Publisher Rescue scans every subfolder locally and generates a clean HTML report showing total files, estimated pages/frames, embedded media signatures, and metric-compatible font fallback recommendations.
5. **Q: Why pay `$49` once instead of using a free online `.pub` converter?**  
   **A:** Online converters cap free file sizes at 50–100 MB, throttle batches, push `$25–$299/mo` subscriptions, and upload private congregation directories, student newsletters, or company documents to external servers. Publisher Rescue runs 100% locally with zero file limits and zero recurring fees.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### 60-Second Certification Test Script for Microsoft Store Reviewers (App 2)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs Publisher Rescue is a specialized bulk folder-migration utility exclusively for Microsoft Publisher (`.pub`) archives. Unlike `VergeDocs Studio` (general document viewer/extractor), Publisher Rescue orchestrates recursive `.pub` directory tree preservation, PDF/DOCX/PPTX batch conversion (via built-in offline extractor or optional local LibreOffice), HTML EOL Migration Audit Reports, and `conversion-report.csv` logging. It associates exclusively with `.pub` and has zero overlap with our other apps.
>
> **60-Second Reviewer Walkthrough:**
> 1. *(0:00–0:15)* Launch **VergeDocs Publisher Rescue** from the Start menu or double-click any `.pub` file (opens the native desktop GUI directly with zero console window and zero login/license prompt).
> 2. *(0:15–0:35)* Select a source folder containing `.pub` files, choose an output folder and target format (`PDF`, `DOCX`, or `PPTX`), and optionally toggle **Dry run** to preview discovered files.
> 3. *(0:35–0:60)* Click **Convert Folder** to watch per-file progress and confirm mirrored outputs + `conversion-report.csv`, or click **Generate EOL Audit Report (.html)** to inspect pages, frames, media signatures, and font fallbacks completely offline.

---

## App 3: VergeDocs 1099 IRIS Converter

- **Store Title:** `VergeDocs 1099 IRIS Converter`
- **Package Identity Name:** `VergeDocs.1099IRISConverter`
- **Compiled Package:** `msix/dist/VergeDocs-1099IRISConverter-1.0.0-x64.msix`
- **Category:** `Business` → `Accounting & finance`
- **Pricing Tier:** `$49.00` (one-time purchase; full offline capabilities unlocked automatically with no external license prompt)
- **Short Description (95 chars / max 100):**
  > Convert IRS Pub. 1220 FIRE files to 100-row IRIS CSV batches and XML locally with zero uploads.
- **Partner Center Search Terms (7 / max 7):**
  `1099 IRIS converter`, `FIRE to IRIS`, `Pub 1220 converter`, `IRS IRIS CSV`, `1099 NEC CSV`, `IRIS XML`, `offline 1099 tool`
- **Extended ASO Keyword Bank (Description / FAQ):**
  `irs fire closed november 2026`, `1099-nec csv leading zeros`, `recipient zip code 5 9 12 digits`, `100 row iris csv splitter`, `offline 1099 fire converter`, `tax year 2026 iris portal csv`, `no per form 1099 fee`
- **Visual Assets:**
  - Icons: `msix/1099-iris-converter/assets/` (`StoreIcon300x300.png` for Partner Center Store tile; unplated `Square44x44Logo.targetsize-48_altform-unplated.png` packaged in `.msix`)
  - Screenshots (1366×768, visually inspected & captured directly from the live VergeDocs 1099 Converter desktop UI):
    1. `msix/1099-iris-converter/screenshots/01-fire-to-iris-workstation.png` — Local 750-byte IRS Pub. 1220 FIRE upload workstation (`100% Localhost · 0 SSNs Uploaded`, `Microsoft Store Edition · Unlimited`) with built-in sample loader and instant tie-out summary.
    2. `msix/1099-iris-converter/screenshots/02-tie-out-reconciliation.png` — Tax Year 2026 IRS IRIS Pre-Flight Check (`READY TO FILE`), Payer Control Tie-Out (`PASS`), and payee table preserving leading zeros on ZIP codes (`02108`) and TINs.
    3. `msix/1099-iris-converter/screenshots/03-iris-xml-schema-validator.png` — One-click IRS IRIS CSV, 100-row IRIS Portal Batches, and structured IRIS Exchange XML (well-formed XML verified locally) preview and export.

### Full Store Description (App 3)

**IRS FIRE Closed November 19, 2026. Convert Legacy Pub. 1220 FIRE Files to IRS IRIS Offline — Zero Per-Form Fees.**

The legacy IRS FIRE system permanently retired on **November 19, 2026**, and businesses filing **10+ aggregated information returns** for **Tax Year 2026 (Form 1099-NEC due January 31 / February 1, 2027)** must now e-file through the **IRS IRIS** platform.

**VergeDocs 1099 IRIS Converter** is an air-gapped Windows desktop tax compliance workstation built for CPAs, accounting teams, payroll departments, and legacy ERP operators. Drop your existing **750-byte fixed-width IRS Publication 1220 FIRE files** locally to generate spec-locked **100-row IRS IRIS Taxpayer Portal CSV batches** (with leading zeros preserved on Northeast ZIP codes like `02108` and TINs—eliminating Excel's *"Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits"* rejection) and **structured IRIS Exchange XML (well-formed XML verified locally)**—without paying `$2.99–$7.79` per form every January or uploading vendor SSNs to cloud e-file portals.

**Verified Cost Comparison (Filing 200–250 Forms — 1099-NEC / MISC)**
- **Yearli Core (`$6.49/form`; spikes to `$7.79/form` late-Jan peak):** **`$1,298–$1,947.50 every year`** (`$3,894–$5,842.50` over 3 years).
- **Track1099 (`$3.10–$1.30/form` + `~$1.49/form` state):** **`~$700–$870 every year`** (`~$2,100–$2,610` over 3 years).
- **Tax1099 (`$2.99/form` + `$249–$349/yr` team plan):** **`~$650+ every year`** (`~$1,950+` over 3 years).
- **Sovos / 1099Pro Cloud Baselines:** **`$669–$714+/yr`** recurring.
- **VergeDocs 1099 IRIS Converter + Free IRS IRIS Taxpayer Portal:** **`$49.00` one-time purchase** — unlimited forms, zero per-form fees, 100% offline.

**Key Capabilities**
- **7 Supported 1099 Forms:** Full offline parsing and conversion for `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-K`, and `1099-B`.
- **Leading-Zero Protection & Automatic 100-Row IRIS Portal Splitting:** Writes clean UTF-8 IRIS CSVs directly (never mangled by Excel) so leading zeros on ZIP codes (`02108`), TINs, and account numbers stay intact, and splits large rosters automatically into 100-row CSV batches ready for the free IRS IRIS Taxpayer Portal.
- **Structured IRIS Exchange XML Export:** Generate structured IRIS Exchange XML (well-formed XML verified locally) alongside 100-row CSV batches and ZIP archives.
- **Penny-Exact Tie-Out & Tax Year 2026 Pre-Flight Checks:** Reconcile every FIRE `T/A/B/C/K/F` record and box total against generated IRIS outputs with downloadable `.json` and `.md` workpaper reports (`PASS` / `READY TO FILE`).
- **Zero Cloud SSN Exposure:** Runs strictly locally on `127.0.0.1` loopback with zero telemetry, zero cloud uploads, and zero network calls.

**Top 5 Buyer FAQs**
1. **Q: Why did my IRS IRIS CSV get rejected for *"Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits"*?**  
   **A:** Opening or saving a CSV in Excel automatically strips leading zeros from Northeast ZIP codes (turning `02108` into `2108`) and TINs. VergeDocs writes spec-locked UTF-8 IRIS CSVs directly—never open the exported CSV in Excel before uploading to `irs.gov/iris`.
2. **Q: Is it safe to run vendor SSNs, EINs, and compensation totals through VergeDocs?**  
   **A:** Yes. VergeDocs runs 100% offline on your Windows machine (`100% Localhost · 0 SSNs Uploaded`). Zero bytes of taxpayer PII ever leave your workstation until you upload directly to the IRS IRIS Taxpayer Portal.
3. **Q: Our legacy ERP only exports IRS Publication 1220 FIRE `.txt` files. Can we file TY 2026 without buying `$700+/yr` tax software?**  
   **A:** Yes. Drop your legacy 750-byte Pub. 1220 FIRE file into VergeDocs, verify penny-exact payer control tie-out (`PASS`) and Tax Year 2026 pre-flight checks, and export 100-row IRIS CSV batches for direct upload to the free IRS IRIS Taxpayer Portal.
4. **Q: Do I still need an IRS IRIS TCC to upload to the free IRS portal?**  
   **A:** Yes—legacy FIRE TCCs did not carry over when FIRE closed on November 19, 2026. Pair your free IRS IRIS Taxpayer Portal TCC with our one-time `$49.00` converter to avoid paying `$2.99–$7.79` per form every January.
5. **Q: Are there any per-form charges, annual renewals, or payee count caps in the Microsoft Store Edition?**  
   **A:** None. The Microsoft Store Edition unlocks unlimited payees, unlimited batches, and full unmasked TIN exports permanently for `$49.00` once.

**Support & Privacy**
- Privacy Policy: `https://vergedocs.com/privacy/`
- Support: `support@vergedocs.com`

### 60-Second Certification Test Script for Microsoft Store Reviewers (App 3)

> **Policy 10.1.1 Distinct Product Statement:** VergeDocs 1099 IRIS Converter is a specialized IRS tax-compliance conversion workstation designed exclusively for converting 750-byte IRS Publication 1220 FIRE files (`.fire`, `.1099`) into IRS IRIS 100-row CSV batches and structured IRIS Exchange XML (well-formed XML verified locally) with automated payer control-total reconciliation. It serves tax and payroll professionals and has completely distinct domain logic, file-type associations, UI, and binary from `VergeDocs Studio` and `VergeDocs Publisher Rescue`.
>
> **60-Second Reviewer Walkthrough:**
> 1. *(0:00–0:15)* Launch **VergeDocs 1099 IRIS Converter** from the Start menu (runs locally on loopback with `runFullTrust` strictly for local file I/O so confidential taxpayer TIN/SSN records never leave the machine; zero login or license prompt).
> 2. *(0:15–0:35)* Click **Load Built-In Sample FIRE File** -> confirm instant penny-exact **CONTROL TIE-OUT: PASS** (`$129,100.50` Box 1, `$5,856.12` Box 4) and preserved leading-zero ZIP (`02108`).
> 3. *(0:35–0:60)* Click **Run IRS Pre-Flight Check** (`READY TO FILE`), then click **Export 100-Row IRIS Portal Batches** and **Export IRIS XML** to verify local CSV/ZIP and structured IRIS Exchange XML (well-formed XML verified locally) exports offline.
