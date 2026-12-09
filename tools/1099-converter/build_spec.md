# VergeDocs 1099 Converter — Windows Single-File Packaging Spec

This document describes how to build clean, reproducible, offline single-file Windows executables (`.exe`) for **VergeDocs 1099 Converter** using PyInstaller, strictly from `C:\work\vergedocs\tools\1099-converter\`.

---

## Prerequisites

1. Python 3.11 or 3.12 (64-bit Windows)
2. Clean virtual environment inside the tool workspace (never mix unrelated packages):

```powershell
cd C:\work\vergedocs\tools\1099-converter
python -m venv .venv-build
.\.venv-build\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller pytest
```

3. Run the full test suite and confirm 100% pass before packaging:

```powershell
pytest -v
```

---

## Build Targets

### Target 1: Desktop GUI Executable (`VergeDocs-1099-Converter.exe`)

Packages the zero-dependency localhost (`127.0.0.1`) web UI + Tkinter controller window into a single self-contained Windows `.exe`:

```powershell
cd C:\work\vergedocs\tools\1099-converter
.\.venv-build\Scripts\pyinstaller.exe `
  --onefile `
  --noconsole `
  --clean `
  --name VergeDocs-1099-Converter `
  --hidden-import cryptography.hazmat.primitives.asymmetric.ed25519 `
  --hidden-import cryptography.hazmat.backends.openssl `
  --hidden-import fire_parser `
  --hidden-import license_gate `
  --exclude-module urllib3 `
  --exclude-module requests `
  --exclude-module httpx `
  app_gui.py
```

Output: `C:\work\vergedocs\tools\1099-converter\dist\VergeDocs-1099-Converter.exe`

### Target 2: CLI Executable (`vergedocs-1099.exe`)

Packages the command-line tool (`convert`, `inspect`, `batch`, `license-status`, `gui`) for accountants, payroll scripts, and automated workflows:

```powershell
cd C:\work\vergedocs\tools\1099-converter
.\.venv-build\Scripts\pyinstaller.exe `
  --onefile `
  --console `
  --clean `
  --name vergedocs-1099 `
  --hidden-import cryptography.hazmat.primitives.asymmetric.ed25519 `
  --hidden-import cryptography.hazmat.backends.openssl `
  --hidden-import fire_parser `
  --hidden-import license_gate `
  --hidden-import app_gui `
  --exclude-module urllib3 `
  --exclude-module requests `
  --exclude-module httpx `
  cli.py
```

Output: `C:\work\vergedocs\tools\1099-converter\dist\vergedocs-1099.exe`

> Note: Explicitly excluding `urllib3`, `requests`, and `httpx` keeps binary size lean and reinforces the zero-outbound-network architecture.

---

## Post-Build Verification Checklist

1. **Smoke test the CLI binary offline** (with Windows Firewall outbound blocked or network disconnected):

```powershell
.\dist\vergedocs-1099.exe --version
.\dist\vergedocs-1099.exe inspect C:\work\vergedocs\benchmarks\corpus\irs_fire_1099.txt
.\dist\vergedocs-1099.exe convert C:\work\vergedocs\benchmarks\corpus\irs_fire_1099.txt `
  --out .\dist\smoke_preview.csv `
  --report .\dist\smoke_report.json
```

2. **Verify Free Preview cap & TIN masking:** Confirm `smoke_preview.csv` contains 1 header row + 3 payee rows and zero raw 9-digit TINs.
3. **Verify zero leftover temp files:** Delete `smoke_preview.csv` and `smoke_report.json`; confirm no temporary FIRE files remain in `%TEMP%`.
4. **Generate SHA-256 release checksums:**

```powershell
Get-FileHash .\dist\VergeDocs-1099-Converter.exe, .\dist\vergedocs-1099.exe -Algorithm SHA256 |
  Format-Table Algorithm, Hash, Path -AutoSize > .\dist\SHA256SUMS.txt
```

5. **Code signing (recommended prior to public distribution):**
   Sign both `.exe` artifacts with an Authenticode certificate using `signtool.exe` (with RFC 3161 timestamping) so Windows SmartScreen displays verified publisher provenance.
6. **Clean build artifacts before committing:**
   Remove `.venv-build\`, `build\`, `*.spec`, and test outputs so only clean source files remain in the repository.

---

© 2026 VergeDocs · https://vergedocs.com/tools/1099-converter/ · support@vergedocs.com
