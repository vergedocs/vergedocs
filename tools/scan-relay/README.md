# VergeDocs Scan Relay

Local on-premises **SMTP-to-Microsoft-365 Graph OAuth 2.0** relay built for office copiers, scanners, and multifunction printers (Ricoh, Konica Minolta, Brother, HP, Xerox, Canon, Kyocera).

Eliminates Exchange Online SMTP Basic Auth (`535 5.7.139 Authentication unsuccessful`) and Direct Send (`550 5.7.68 RejectDirectSend`) failures without routing HIPAA/legal/financial scans through a third-party cloud SMTP server or hitting Microsoft HVE's 10 MB internal-only ceiling.

---

## Architecture

```text
[ Office Copier / MFP ]
     |  Local LAN SMTP (port 2525, IP allowlist + optional local AUTH)
     v
[ VergeDocs Scan Relay ]  <-- Native Windows Service or non-root Linux Docker (10001:10001)
     |  HTTPS OAuth 2.0 Client Credentials + RBAC-scoped Graph Mail.Send & Mail.ReadWrite
     v
[ Microsoft 365 Exchange Online ]  -->  Internal & External Recipients (up to 150 MB)
```

### Core Guarantees

- **Zero External Runtime Dependencies:** Runs on Python 3.10+ standard library (pure-Python RFC 8032 Ed25519 verifier included, with optional `cryptography` acceleration).
- **Zero Cloud Hop & Zero Third-Party BAA:** Scans travel strictly from your LAN copier into local RAM and straight to `https://graph.microsoft.com` inside your own Microsoft 365 tenant.
- **Up to 150 MB Large Scan Support:** Default `max_message_bytes` is **150 MB** (`157286400` bytes, configurable). Uses fast `/v1.0/users/{sender}/sendMail` for scans up to 3 MB and automatically switches to Microsoft Graph chunked `createUploadSession` for large PDF/TIFF attachments up to 150 MB (requires RBAC-scoped `Mail.ReadWrite` alongside `Mail.Send` + `Set-Mailbox -MaxSendSize 150MB` — see [ENTRA-SETUP-GUIDE.md](ENTRA-SETUP-GUIDE.md)).
- **MSP Multi-Tenant Sender-Domain Routing:** Route multiple client sender domains (`clienta.com`, `clientb.com`) to isolated Entra ID tenants with isolated OAuth 2.0 token caches from a single relay host.
- **30-Day Entra Client-Secret Expiration Alerts:** Tracks `secret_expires_at` across default and routed tenants, surfacing warnings on `GET /api/health`, the Admin UI banner, and optional HTTPS Teams/Slack/PSA webhooks.
- **Zero Disk Retention (Default Memory-Only Mode):** Scanned PDFs and TIFFs are parsed strictly in memory with zero disk retention in default mode; an optional local Dead-Letter Queue (DLQ) file is written only when `--dlq-path` (`dlq_path` / `VERGEDOCS_DLQ_PATH`) is explicitly configured.
- **Zero PII Logging:** The local admin dashboard and `/api/health` expose operational counts and copier IPs only — never recipient addresses, subjects, filenames, client secrets, or document contents.

---

## Licensing (One-Time Perpetual Offline Key)

| Tier | Copier Capacity | Price (One-Time) | Monthly Fee |
| --- | --- | --- | --- |
| **Free Trial** | 1 copier (up to 10 test scans/session) | `$0` | `$0` |
| **Single Site** | Up to 3 office copiers / MFPs | `$99` | `$0` |
| **Office** | Up to 15 copiers | `$149` | `$0` |
| **Multi-Site** | Up to 250 copiers (single org) | `$290` | `$0` |
| **MSP Unlimited** | Unlimited client sites & copiers | `$625` | `$0` |

Licenses are offline Ed25519 tokens (`vd_relay_v1.<payload>.<sig>`). Purchase or manage keys at **<https://vergedocs.com/tools/scan-relay/>** or contact **<support@vergedocs.com>**.

---

## Deployment Options

### 1. Official Linux Docker Image (Non-Root `10001:10001`, Read-Only Friendly)

```bash
docker build -t vergedocs-scan-relay:latest .
docker run -d \
  --name vergedocs-scan-relay \
  --restart unless-stopped \
  --read-only \
  --tmpfs /tmp:noexec,nosuid,size=16m \
  -p 2525:2525 \
  -p 127.0.0.1:8090:8090 \
  -v /etc/vergedocs-scan-relay:/data \
  vergedocs-scan-relay:latest
```

Built-in `HEALTHCHECK` polls `http://127.0.0.1:8090/api/health` using Python stdlib (zero curl/wget bloat).

### 2. Native Windows Service Installer (`install-service.ps1`, Zero NSSM)

Run in an elevated PowerShell prompt to register a native Windows Service (`sc.exe` / optional local signed WinSW host) with least-privilege `LocalService` isolation, automatic crash recovery, hardened `icacls` permissions on `relay.json`, and a private-LAN-scoped Firewall rule:

```powershell
.\install-service.ps1 -Action Install `
  -BinaryPath "C:\Program Files\VergeDocs\ScanRelay\vergedocs-scan-relay.exe" `
  -ConfigPath "C:\ProgramData\VergeDocs\ScanRelay\relay.json" `
  -AllowedSubnet "192.168.1.0/24"
```

Check status or uninstall cleanly:

```powershell
.\install-service.ps1 -Action Status
.\install-service.ps1 -Action Uninstall
```

### 3. Direct CLI Quickstart

```powershell
python cli.py init-config --output relay.json
python cli.py serve --config relay.json
```

### Environment Variable Overrides (Optional)

Secrets and tuning parameters can be injected via environment variables instead of storing them in `relay.json`:

- `VERGEDOCS_TENANT_ID`
- `VERGEDOCS_CLIENT_ID`
- `VERGEDOCS_CLIENT_SECRET`
- `VERGEDOCS_DEFAULT_SENDER`
- `VERGEDOCS_SECRET_EXPIRES_AT` (`YYYY-MM-DD` or ISO-8601)
- `VERGEDOCS_ALERT_WEBHOOK_URL` (`https://...`)
- `VERGEDOCS_MAX_MESSAGE_BYTES` (default `157286400` = 150 MB)
- `VERGEDOCS_LICENSE_KEY`
- `VERGEDOCS_DLQ_PATH`

---

## Building a Standalone Windows `.exe` (PyInstaller)

```powershell
python -m pip install --upgrade pyinstaller
python -m PyInstaller `
  --onefile `
  --console `
  --name vergedocs-scan-relay `
  --clean `
  cli.py
```

---

## Running Tests

```powershell
python -m pytest -v
```

---

© 2026 VergeDocs • <https://vergedocs.com/tools/scan-relay/> • <support@vergedocs.com>
