# VergeDocs Publisher Rescue

**Offline bulk Microsoft Publisher (`.pub`) desktop & CLI converter for the October 2026 Microsoft Publisher End-of-Life.**

- **Website:** https://vergedocs.com/tools/publisher-rescue/
- **Support:** support@vergedocs.com
- **Execution Model:** 100% offline on your local machine using local LibreOffice (`soffice`). Zero cloud uploads. Zero license phone-home.

---

## Honest Conversion Scope & Fidelity

VergeDocs Publisher Rescue converts local folders of Microsoft Publisher (`.pub`) files into **PDF**, **DOCX**, and **PPTX** using your local LibreOffice (`soffice`) installation:

| Output Format | Best Use Case | Honest Fidelity Expectations |
| :--- | :--- | :--- |
| **PDF** | Long-term archival copies of newsletters, brochures, flyers, forms | Preserves fixed page layouts best for permanent, searchable archives. |
| **DOCX** | Recovering editable text and images for Microsoft Word | Layout fidelity depends on source `.pub` complexity; free-form print frames reflow into Word flow layout. |
| **PPTX** | Slide-based flyers, posters, and announcements | Layout fidelity depends on source `.pub` complexity; multi-layer Publisher effects or custom fonts may require minor touch-ups. |

> **Zero Uploads:** Your files stay strictly on your local computer or internal file share. Every conversion runs through local `soffice --headless --convert-to` with an isolated per-file temporary profile (`-env:UserInstallation=...`) that is automatically cleaned up after every file.

---

## Free Trial & Offline Perpetual Licenses

| Tier | Price | Seats | What's Included |
| :--- | :--- | :--- | :--- |
| **Free Trial** | $0 | 1 | Converts the **first 3 `.pub` files as PDF** so you can verify local conversion quality on your archive. |
| **Solo** | $49 one-time | 1 workstation | Unlimited bulk folder conversions, **PDF + DOCX + PPTX**, CSV audit report, CLI + Desktop GUI. |
| **Team** | $149 one-time | Up to 5 workstations | Everything in Solo for departments, schools, churches, and nonprofits migrating shared drives. |
| **Agency** | $299 one-time | Unlimited org seats | Site-wide offline license for municipalities, districts, agencies, and unattended CLI file-server batches. |

Licenses are cryptographically signed offline **Ed25519** tokens (`vd_pub_v1.<payload>.<sig>`). Verification happens locally with **zero outbound network requests**.

---

## Prerequisites

1. **Python 3.10+** (for running from source; standalone Windows `.exe` builds bundle Python — see [`build_spec.md`](./build_spec.md)).
2. **Local LibreOffice** installed on your workstation (`soffice` / `soffice.exe`).
3. Python dependency:

```powershell
cd C:\work\vergedocs\tools\publisher-rescue
pip install -r requirements.txt
```

---

## Quickstart

### 1. Check Local LibreOffice

```powershell
python cli.py check-engine
```

### 2. Free Trial Conversion (First 3 `.pub` Files to PDF)

```powershell
python cli.py convert D:\Archive\Publisher D:\Archive\Migrated --format pdf
```

Preview without running LibreOffice (`--dry-run`):

```powershell
python cli.py convert D:\Archive\Publisher D:\Archive\Migrated --format pdf --dry-run
```

### 3. Licensed Bulk Folder Conversion (Unlimited Files + PDF / DOCX / PPTX)

```powershell
python cli.py convert D:\Archive\Publisher D:\Archive\Migrated ^
  --format pdf,docx,pptx ^
  --license D:\Keys\vergedocs-publisher-rescue.key ^
  --batch
```

You can also install the console script via editable install (`pip install -e .`) and invoke:

```powershell
vergedocs-pub-rescue convert D:\Archive\Publisher D:\Archive\Migrated --format pdf
```

### 4. Inspect an Offline License Key

```powershell
python cli.py inspect-license --license D:\Keys\vergedocs-publisher-rescue.key
```

### 5. Launch the Desktop GUI

```powershell
python app_gui.py
# or:
python cli.py gui
```

---

## Folder Tree Mirroring & `conversion-report.csv`

Subfolder hierarchies are mirrored automatically:

```text
Input:  D:\Archive\Publisher\2021\Newsletters\spring.pub
Output: D:\Archive\Migrated\2021\Newsletters\spring.pdf
```

Corrupted or 0-byte `.pub` files are skipped gracefully without aborting the batch. Every run writes `conversion-report.csv` in the output directory with the following columns:

- `source_relative_path`
- `source_bytes`
- `target_format`
- `output_relative_path`
- `status` (`converted`, `dry_run`, `skipped_corrupt`, `skipped_trial_limit`, `skipped_exists`, `failed`, `timeout`)
- `duration_ms`
- `engine`
- `message`

---

## Running Tests

```powershell
cd C:\work\vergedocs\tools\publisher-rescue
pytest -v
```

---

© 2026 VergeDocs · https://vergedocs.com/tools/publisher-rescue/ · support@vergedocs.com
