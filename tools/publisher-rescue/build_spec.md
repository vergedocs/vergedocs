# VergeDocs Publisher Rescue — Windows PyInstaller Packaging Specification

This document describes clean-room Windows `.exe` packaging for **VergeDocs Publisher Rescue** strictly from the neutral build directory:

```text
C:\work\vergedocs\tools\publisher-rescue\
```

---

## 1. Clean-Room Build Prerequisites

- Windows 10/11 (x64)
- Clean Python 3.12 virtual environment created inside `C:\work\vergedocs\tools\publisher-rescue\.venv-build\`
- `cryptography>=42.0.0`
- `pyinstaller>=6.10.0`
- Local LibreOffice installed on the test workstation for smoke verification (LibreOffice is **not** embedded inside the `.exe`; the desktop and CLI tools detect the user's local `soffice.exe` automatically)

### Setup Build Virtual Environment

```powershell
cd C:\work\vergedocs\tools\publisher-rescue
python -m venv .venv-build
.\.venv-build\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller pytest
```

---

## 2. Public Verification Key Injection (Never Bundle Private Keys)

1. Generate the release Ed25519 signing keypair on an offline release workstation using `license_gate.generate_keypair()`.
2. Store the **private key** exclusively in offline cold storage / hardware-backed secrets vault — **never** place any `.pem` private key under `C:\work\vergedocs\`.
3. Export the compact 32-byte base64url **public key** via `license_gate.export_public_key_b64url(public_pem)` and set `DEFAULT_PUBLIC_KEY_B64` in `license_gate.py` prior to running PyInstaller.

---

## 3. PyInstaller Build Commands

### A. Desktop GUI Executable (`VergeDocs-Publisher-Rescue.exe`)

Windowed single-file Windows binary (no background console window):

```powershell
cd C:\work\vergedocs\tools\publisher-rescue
pyinstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name "VergeDocs-Publisher-Rescue" ^
  --collect-submodules cryptography ^
  --distpath "C:\work\vergedocs\tools\publisher-rescue\dist" ^
  --workpath "C:\work\vergedocs\tools\publisher-rescue\build\gui" ^
  --specpath "C:\work\vergedocs\tools\publisher-rescue\build" ^
  app_gui.py
```

### B. CLI Executable (`vergedocs-pub-rescue.exe`)

Console single-file Windows binary for IT scripts and unattended file-server migrations:

```powershell
cd C:\work\vergedocs\tools\publisher-rescue
pyinstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --console ^
  --name "vergedocs-pub-rescue" ^
  --collect-submodules cryptography ^
  --distpath "C:\work\vergedocs\tools\publisher-rescue\dist" ^
  --workpath "C:\work\vergedocs\tools\publisher-rescue\build\cli" ^
  --specpath "C:\work\vergedocs\tools\publisher-rescue\build" ^
  cli.py
```

---

## 4. Reference Combined `.spec` File (`publisher_rescue.spec`)

For reproducible release builds, save the following spec under `C:\work\vergedocs\tools\publisher-rescue\build\publisher_rescue.spec` and run `pyinstaller --clean build\publisher_rescue.spec`:

```python
# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(r"C:\work\vergedocs\tools\publisher-rescue")

gui_a = Analysis(
    [str(ROOT / "app_gui.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=["cryptography.hazmat.backends.openssl"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["pytest", "unittest"],
    noarchive=False,
)
gui_pyz = PYZ(gui_a.pure)
gui_exe = EXE(
    gui_pyz,
    gui_a.scripts,
    gui_a.binaries,
    gui_a.datas,
    [],
    name="VergeDocs-Publisher-Rescue",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

cli_a = Analysis(
    [str(ROOT / "cli.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=["cryptography.hazmat.backends.openssl"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["pytest", "unittest", "tkinter"],
    noarchive=False,
)
cli_pyz = PYZ(cli_a.pure)
cli_exe = EXE(
    cli_pyz,
    cli_a.scripts,
    cli_a.binaries,
    cli_a.datas,
    [],
    name="vergedocs-pub-rescue",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
```

---

## 5. Release Verification & Integrity Checklist

Before publishing any `.zip` or `.exe` release artifact:

1. **Unit & Integration Suite:** Run `pytest -v` in `C:\work\vergedocs\tools\publisher-rescue\` and confirm 100% pass.
2. **CLI Smoke Test:**
   ```powershell
   .\dist\vergedocs-pub-rescue.exe check-engine --json
   .\dist\vergedocs-pub-rescue.exe inspect-license --json
   ```
3. **Zero Path / Metadata Leakage:** Build strictly from `C:\work\vergedocs\tools\publisher-rescue\` (avoid personal user-profile paths in PyInstaller `pathex` or traceback frames). Verify strings inside `dist\` contain only neutral `C:\work\vergedocs\...` or relative paths and `VergeDocs` branding.
4. **SHA-256 Checksums:**
   ```powershell
   Get-FileHash .\dist\VergeDocs-Publisher-Rescue.exe, .\dist\vergedocs-pub-rescue.exe -Algorithm SHA256 |
     Format-Table -AutoSize
   ```
5. **Authenticode Signing (Optional / Recommended for Release):** Sign both `.exe` binaries with a VergeDocs code-signing certificate and RFC 3161 timestamp server before upload.
6. **Distribution Bundle:** Package `VergeDocs-Publisher-Rescue.exe`, `vergedocs-pub-rescue.exe`, `README.md`, and `SHA256SUMS.txt` into `VergeDocs-Publisher-Rescue-v1.0.0-win64.zip`.

---

© 2026 VergeDocs · https://vergedocs.com/tools/publisher-rescue/ · support@vergedocs.com
