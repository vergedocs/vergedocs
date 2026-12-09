# VergeDocs Windows 64-bit Releases (v1.0.0)

Standalone, single-file Windows 64-bit (`.exe`) executables for VergeDocs' local-first desktop and CLI utilities. Zero installer required, zero telemetry, and offline Ed25519 license verification.

> **Note:** Pre-built `.exe` binaries are excluded from Git tracking via `.gitignore` (`releases/*.exe`) and distributed through GitHub Releases and [vergedocs.com](https://vergedocs.com). Checksums in [`SHA256SUMS.txt`](./SHA256SUMS.txt) are tracked in-repo for independent verification.

---

## Release Artifacts

| Executable | Product | Size | SHA-256 |
| --- | --- | ---: | --- |
| `VergeDocs-ScanRelay-1.0.0-win64.exe` | Local SMTP-to-Microsoft 365 Graph OAuth 2.0 Copier Relay (with DLQ & Copier Templates) | 12.36 MB (12,959,230 B) | `69dfbef892f83a58891c4f37bd5f91dcca55016450d66d55aa2f53536d961ee` |
| `VergeDocs-PublisherRescue-1.0.0-win64.exe` | Offline Bulk Microsoft Publisher (`.pub`) Converter & Oct 2026 EOL Audit Report | 13.83 MB (14,500,532 B) | `6b61481133226136b67e9f49e2a03c8bbf0af59257671d49be34069986d1cd18` |
| `VergeDocs-1099Converter-1.0.0-win64.exe` | Offline Bidirectional IRS Pub. 1220 FIRE <-> IRIS CSV/XML Converter (7 Forms) | 14.58 MB (15,291,774 B) | `71d67c896b95bd8d58cba767f71274c42aa580fe3f2e6457c1446ed60f504e79` |
| `VergeDocs-Suite-1.0.0-win64.exe` | Zero-Retention Commercial File Viewer Workbench & 19-Format Batch Exporter | 11.78 MB (12,353,133 B) | `51de7a75c87dc896e6a2bb508993a61e30b83d652483d52e5d2ce3621a280e25` |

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
.\VergeDocs-ScanRelay-1.0.0-win64.exe copier-template ricoh --relay-host 192.168.1.50
.\VergeDocs-ScanRelay-1.0.0-win64.exe serve --config relay.json
```

### 2. VergeDocs Publisher Rescue (`VergeDocs-PublisherRescue-1.0.0-win64.exe`)
Requires a local LibreOffice installation (`soffice`). Zero cloud uploads.
```powershell
.\VergeDocs-PublisherRescue-1.0.0-win64.exe check-engine --json
.\VergeDocs-PublisherRescue-1.0.0-win64.exe audit .\pub_archive --out .\eol_audit.html
.\VergeDocs-PublisherRescue-1.0.0-win64.exe convert .\pub_archive .\migrated --format pdf --audit-html .\eol_audit.html
.\VergeDocs-PublisherRescue-1.0.0-win64.exe gui
```

### 3. VergeDocs 1099 Converter (`VergeDocs-1099Converter-1.0.0-win64.exe`)
100% offline. Zero SSN/TIN network uploads. Supports 1099-NEC, 1099-MISC, 1099-INT, 1099-DIV, 1099-R, 1099-K, and 1099-B.
```powershell
.\VergeDocs-1099Converter-1.0.0-win64.exe inspect .\irs_fire_1099.txt --json
.\VergeDocs-1099Converter-1.0.0-win64.exe convert .\irs_fire_1099.txt --out .\iris_ready.csv --report .\tie_out.json
.\VergeDocs-1099Converter-1.0.0-win64.exe convert .\irs_fire_1099.txt --to iris-xml --out .\iris_ready.xml
.\VergeDocs-1099Converter-1.0.0-win64.exe to-fire .\iris_ready.xml --out .\roundtrip_fire.txt
.\VergeDocs-1099Converter-1.0.0-win64.exe gui
```

### 4. VergeDocs Suite (`VergeDocs-Suite-1.0.0-win64.exe`)
100% local, zero-retention commercial document workbench and 19-format batch exporter.
```powershell
.\VergeDocs-Suite-1.0.0-win64.exe --version
.\VergeDocs-Suite-1.0.0-win64.exe formats
.\VergeDocs-Suite-1.0.0-win64.exe batch-export .\docs_in .\docs_out --formats md,csv,json,html
.\VergeDocs-Suite-1.0.0-win64.exe serve --port 8085
```

---

© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com
