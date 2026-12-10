# VergeDocs Scoop Bucket

Official [Scoop](https://scoop.sh) manifests for VergeDocs standalone Windows 64-bit desktop and CLI utilities (`v1.0.0`). Every executable runs 100% offline with zero telemetry and verifies against the SHA-256 hashes published in `releases/SHA256SUMS.txt`.

## Install via Scoop

```powershell
scoop bucket add vergedocs https://github.com/vergedocs/scoop-vergedocs
scoop install vergedocs/vergedocs-1099
scoop install vergedocs/vergedocs-publisher-rescue
scoop install vergedocs/vergedocs-scan-relay
scoop install vergedocs/vergedocs-suite
```

## Included Packages

| Scoop Package | Command Shim | Free Offline Trial Scope | Download Artifact |
| --- | --- | --- | --- |
| `vergedocs-1099` | `vergedocs-1099` | 3 payees (FIRE &harr; IRIS CSV/XML) | `VergeDocs-1099Converter-1.0.0-win64.exe` |
| `vergedocs-publisher-rescue` | `vergedocs-publisher-rescue` | 3 PDFs (`.pub` bulk migration) | `VergeDocs-PublisherRescue-1.0.0-win64.exe` |
| `vergedocs-scan-relay` | `vergedocs-scan-relay` | 10 scans &amp; 1 copier (LAN Graph relay) | `VergeDocs-ScanRelay-1.0.0-win64.exe` |
| `vergedocs-suite` | `vergedocs-suite` | 5 batch files (19 enterprise formats) | `VergeDocs-Suite-1.0.0-win64.exe` |

## Verify Checksums

Compare any downloaded executable against [GitHub Releases v1.0.0](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) or `releases/SHA256SUMS.txt`:

```powershell
Get-FileHash .\VergeDocs-*.exe -Algorithm SHA256
```

&copy; 2026 VergeDocs &middot; https://vergedocs.com &middot; support@vergedocs.com
