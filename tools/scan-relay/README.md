# VergeDocs Scan Relay

Local on-premises **SMTP-to-Microsoft-365 Graph OAuth 2.0** relay built for office copiers, scanners, and multifunction printers (Ricoh, Konica Minolta, Brother, HP, Xerox, Canon, Kyocera).

Eliminates Exchange Online SMTP Basic Auth failures (`535 5.7.139 Authentication unsuccessful`) without paying recurring monthly cloud relay fees or sending confidential scans through a third-party server.

---

## Architecture

```text
[ Office Copier / MFP ]
     |  Local LAN SMTP (port 2525, IP allowlist + optional local AUTH)
     v
[ VergeDocs Scan Relay ]  <-- Runs on-prem (Windows/Linux), zero disk retention
     |  HTTPS OAuth 2.0 Client Credentials + Microsoft Graph Mail.Send
     v
[ Microsoft 365 Exchange Online ]  -->  Recipient Inbox
```

### Core Guarantees

- **Zero External Runtime Dependencies:** Runs on Python 3.10+ standard library (pure-Python RFC 8032 Ed25519 verifier included, with optional `cryptography` acceleration).
- **Zero Disk Retention (Default Memory-Only Mode):** Scanned PDFs and TIFFs are parsed strictly in memory and streamed directly to Microsoft Graph with zero disk retention in default memory-only mode; an optional local Dead-Letter Queue (DLQ) file is written only when `--dlq-path` (`dlq_path` / `VERGEDOCS_DLQ_PATH`) is explicitly configured, and delivered/aged DLQ items can be purged anytime via the Admin UI or `POST /api/dlq/purge`.
- **Zero PII Logging:** The local admin dashboard tracks operational counts and copier IPs only — never recipient addresses, subjects, filenames, or document contents.
- **Zero Cloud Hop & Zero Phone-Home:** Scans travel directly from your LAN to `https://graph.microsoft.com`. Offline Ed25519 license verification makes zero external license-check requests.
- **Large Scan Support:** Uses fast `/v1.0/users/{sender}/sendMail` for scans up to 3 MB (respecting `save_to_sent_items`) and automatically switches to Microsoft Graph chunked `createUploadSession` for large multi-page PDF/TIFF attachments up to 150 MB (note: Microsoft Graph's draft `/send` endpoint always saves large upload-session messages to Sent Items).

---

## Licensing (One-Time Perpetual Offline Key)

| Tier | Copier Capacity | Price (One-Time) | Monthly Fee |
| --- | --- | --- | --- |
| **Free Trial** | 1 copier (up to 10 test scans/session) | `$0` | `$0` |
| **Single Site** | Up to 3 office copiers / MFPs | `$99` | `$0` |
| **Office** | Up to 15 copiers | `$149` | `$0` |
| **Multi-Site** | Up to 250 copiers | `$290` | `$0` |
| **MSP Unlimited** | Unlimited copiers | `$625` | `$0` |

Licenses are offline Ed25519 tokens (`vd_relay_v1.<payload>.<sig>`). Purchase or manage keys at **<https://vergedocs.com/tools/scan-relay/>** or contact **<support@vergedocs.com>**.

---

## 5-Minute Quickstart

1. **Generate a starter config:**
   ```powershell
   cd C:\work\vergedocs\tools\scan-relay
   python cli.py init-config --output relay.json
   ```
2. **Start the relay and local Admin Dashboard:**
   ```powershell
   python cli.py serve --config relay.json
   ```
3. **Open the local setup console:**
   - Browse to `http://127.0.0.1:8090`
   - Complete the **Microsoft 365 Entra** tab (see [ENTRA-SETUP-GUIDE.md](ENTRA-SETUP-GUIDE.md))
   - Add your copier LAN IP(s) or subnet under **Copier Allowlist**
   - Click **Send Test Scan** to verify end-to-end delivery
4. **Point your copier/MFP at this server's LAN IP on port `2525`**.

### Environment Variable Overrides (Optional)

Secrets can be injected via environment variables instead of storing them in `relay.json`:

- `VERGEDOCS_TENANT_ID`
- `VERGEDOCS_CLIENT_ID`
- `VERGEDOCS_CLIENT_SECRET`
- `VERGEDOCS_DEFAULT_SENDER`
- `VERGEDOCS_LICENSE_KEY`

### CLI Commands

```powershell
# Start SMTP listener + local Admin UI
vergedocs-scan-relay serve --config relay.json

# Generate starter configuration
vergedocs-scan-relay init-config --output relay.json

# Verify Microsoft 365 Entra OAuth 2.0 credentials
vergedocs-scan-relay test-graph --config relay.json

# Offline-verify an Ed25519 license key
vergedocs-scan-relay verify-license --key vd_relay_v1.<payload>.<sig>
```

---

## Building a Standalone Windows `.exe` (PyInstaller)

Run strictly inside `C:\work\vergedocs\tools\scan-relay\`:

```powershell
cd C:\work\vergedocs\tools\scan-relay
python -m pip install --upgrade pyinstaller
python -m PyInstaller `
  --onefile `
  --console `
  --name vergedocs-scan-relay `
  --clean `
  cli.py
```

The standalone executable is generated at:
`C:\work\vergedocs\tools\scan-relay\dist\vergedocs-scan-relay.exe`

Run it directly on any Windows server without installing Python:

```powershell
.\dist\vergedocs-scan-relay.exe serve --config relay.json
```

To run unattended in the background on Windows Server, register `vergedocs-scan-relay.exe serve --config C:\ProgramData\VergeDocs\relay.json` as a Windows Service using **NSSM** or **Task Scheduler** (Run whether user is logged on or not).

---

## Running Tests

```powershell
cd C:\work\vergedocs\tools\scan-relay
python -m pytest -v
```

---

© 2026 VergeDocs • <https://vergedocs.com/tools/scan-relay/> • <support@vergedocs.com>
