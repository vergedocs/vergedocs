# VergeDocs Windows 64-bit Releases (v1.0.0)

Standalone, single-file Windows 64-bit (`.exe`) executables for VergeDocs' local-first desktop and CLI utilities. Zero installer required, zero telemetry, and offline Ed25519 license verification.

> **Note:** Pre-built `.exe` binaries are excluded from Git tracking via `.gitignore` (`releases/*.exe`) and distributed through GitHub Releases and [vergedocs.com](https://vergedocs.com). Checksums in [`SHA256SUMS.txt`](./SHA256SUMS.txt) are tracked in-repo for independent verification.

---

## Release Artifacts

| Executable | Product | Size | SHA-256 |
| --- | --- | ---: | --- |
| `VergeDocs-ScanRelay-1.0.0-win64.exe` | Local SMTP-to-Microsoft 365 Graph OAuth 2.0 Copier Relay | 12.11 MB (12,693,378 B) | `ca3eb68725a4278eb1842bd59a653d80ab957403490cd56ff786e7990d91f708` |
| `VergeDocs-PublisherRescue-1.0.0-win64.exe` | Offline Bulk Microsoft Publisher (`.pub`) Converter | 13.66 MB (14,328,047 B) | `a179855d33730d20ae8d1b82735c75a6929f1c84ee7bd03970cd5878e7a9c92f` |
| `VergeDocs-1099Converter-1.0.0-win64.exe` | Offline IRS Pub. 1220 FIRE 750-Byte to IRIS CSV Converter | 14.11 MB (14,799,264 B) | `2a9760d20aefdaab26fb6423bf3ccd83a5720262117c0e9b8675f30b6bca7151` |

---

## Verify Checksums (Windows PowerShell)

```powershell
Get-FileHash .\VergeDocs-*.exe -Algorithm SHA256 | Format-Table Algorithm, Hash, Path -AutoSize
```

Compare each hash against [`SHA256SUMS.txt`](./SHA256SUMS.txt).

---

## Quick Start

### 1. VergeDocs Scan Relay (`VergeDocs-ScanRelay-1.0.0-win64.exe`)
```powershell
.\VergeDocs-ScanRelay-1.0.0-win64.exe --version
.\VergeDocs-ScanRelay-1.0.0-win64.exe init-config --output relay.json
.\VergeDocs-ScanRelay-1.0.0-win64.exe serve --config relay.json
```

### 2. VergeDocs Publisher Rescue (`VergeDocs-PublisherRescue-1.0.0-win64.exe`)
Requires a local LibreOffice installation (`soffice`). Zero cloud uploads.
```powershell
.\VergeDocs-PublisherRescue-1.0.0-win64.exe check-engine --json
.\VergeDocs-PublisherRescue-1.0.0-win64.exe convert .\pub_archive .\migrated --format pdf
.\VergeDocs-PublisherRescue-1.0.0-win64.exe gui
```

### 3. VergeDocs 1099 Converter (`VergeDocs-1099Converter-1.0.0-win64.exe`)
100% offline. Zero SSN/TIN network uploads.
```powershell
.\VergeDocs-1099Converter-1.0.0-win64.exe inspect .\irs_fire_1099.txt --json
.\VergeDocs-1099Converter-1.0.0-win64.exe convert .\irs_fire_1099.txt --out .\iris_ready.csv --report .\tie_out.json
.\VergeDocs-1099Converter-1.0.0-win64.exe gui
```

---

© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com
