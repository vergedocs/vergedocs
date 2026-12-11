# VergeDocs Scan Relay — 5-Minute Microsoft 365 Entra & Copier Setup Guide

This guide walks IT administrators and MSPs through replacing Exchange Online SMTP Basic Auth (`535 5.7.139`) and Direct Send (`550 5.7.68 RejectDirectSend`) with Microsoft Graph OAuth 2.0 Client Credentials and pointing office MFPs to your local VergeDocs Scan Relay.

**Zero third-party cloud hops. Zero third-party BAA required. Up to 150 MB scans (internal & external). Zero disk retention.**

---

## Step 1: Register an App in Microsoft Entra ID (2 Minutes)

1. Sign in to the **Microsoft Entra admin center** (<https://entra.microsoft.com>) as a Global Administrator or Application Administrator.
2. Go to **Identity** → **Applications** → **App registrations** → **New registration**.
3. Configure:
   - **Name:** `VergeDocs Scan Relay`
   - **Supported account types:** *Accounts in this organizational directory only (Single tenant)*
   - **Redirect URI:** Leave blank.
4. Click **Register**.
5. On the **Overview** page, copy:
   - **Directory (tenant) ID**
   - **Application (client) ID**
6. Open **Enterprise applications** → search for `VergeDocs Scan Relay` → copy its **Object ID** *(needed in Step 3 for Exchange Online RBAC scoping — this is different from the App Registration Object ID)*.

---

## Step 2: Grant `Mail.Send` + `Mail.ReadWrite` & Create a Client Secret (1 Minute)

> **Why BOTH `Mail.Send` AND `Mail.ReadWrite`?**
> - Microsoft Graph's inline `/sendMail` endpoint handles scans up to **3 MB** using `Mail.Send` alone.
> - Multi-page PDF/TIFF scans **over 3 MB (up to 150 MB)** require Microsoft Graph draft creation (`POST /users/{sender}/messages`) and chunked `createUploadSession`, which Microsoft Graph strictly restricts to **`Mail.ReadWrite`**. Without `Mail.ReadWrite`, any scan over 3 MB fails with **`HTTP 403 ErrorAccessDenied`**.
> - **Step 3 below uses Exchange Online RBAC for Applications to lock BOTH `Mail.Send` and `Mail.ReadWrite` strictly to your single dedicated scanner mailbox** (e.g. `scans@yourdomain.com`), guaranteeing the app cannot read or send from any employee, executive, or clinical mailbox.

1. In your app registration, open **API permissions** → **Add a permission**.
2. Select **Microsoft Graph** → **Application permissions** *(not Delegated)*.
3. Search for and check **BOTH**:
   - **`Mail.Send`**
   - **`Mail.ReadWrite`** *(required for >3 MB upload-session scans up to 150 MB)*
4. Click **Add permissions**, then click **Grant admin consent for \<Your Organization\>** and confirm both show green check marks.
5. Open **Certificates & secrets** → **Client secrets** → **New client secret**.
6. Add a description (e.g., `Scan Relay On-Prem`), choose an expiration period (e.g., 12 or 24 months), click **Add**, and record:
   - The secret **Value** *(not the Secret ID)*
   - The **Expires** date (`YYYY-MM-DD`) so Scan Relay can trigger your **30-day secret-expiration alert** automatically.

---

## Step 3: *(Mandatory for Least Privilege / HIPAA)* Scope RBAC & Raise Mailbox Send Limit to 150 MB

Restrict BOTH `Application Mail.Send` and `Application Mail.ReadWrite` strictly to your single dedicated scanner mailbox (`scans@yourdomain.com`), and raise Exchange Online's default 35 MB `MaxSendSize` to **150 MB** so large color scans never bounce:

```powershell
# Run in ExchangeOnlineManagement PowerShell module (v3+)
Connect-ExchangeOnline

$ClientId      = "<APPLICATION_CLIENT_ID>"
$ObjectId      = "<ENTERPRISE_APP_OBJECT_ID>"   # From Enterprise Applications -> Overview
$ScannerMailbox = "scans@yourdomain.com"

# 1. Create a strict management scope matching ONLY the dedicated scanner mailbox
New-ManagementScope -Name "VergeDocs Scanner Mailbox Only" `
  -RecipientRestrictionFilter "PrimarySmtpAddress -eq '$ScannerMailbox'"

# 2. Register the Entra Enterprise Application's Service Principal in Exchange Online
New-ServicePrincipal -AppId $ClientId -ObjectId $ObjectId `
  -DisplayName "VergeDocs Scan Relay"

# 3. Assign BOTH Application Mail.Send AND Application Mail.ReadWrite strictly to that single mailbox
New-ManagementRoleAssignment -App $ClientId `
  -Role "Application Mail.Send" `
  -CustomResourceScope "VergeDocs Scanner Mailbox Only"

New-ManagementRoleAssignment -App $ClientId `
  -Role "Application Mail.ReadWrite" `
  -CustomResourceScope "VergeDocs Scanner Mailbox Only"

# 4. Raise Exchange Online mailbox send ceiling from 35 MB default to 150 MB
Set-Mailbox -Identity $ScannerMailbox -MaxSendSize 150MB

# 5. Verify least-privilege scoping (Allowed = True ONLY for $ScannerMailbox; False for every other user)
Test-ServicePrincipalAuthorization -Identity $ClientId -Resource $ScannerMailbox |
  Format-Table RoleName, Allowed, ScopeName
```

*(Auditor proof: run `Test-ServicePrincipalAuthorization -Identity $ClientId -Resource ceo@yourdomain.com` to confirm `Allowed = False` for every non-scanner mailbox in the tenant.)*

---

## Step 4: Configure & Run VergeDocs Scan Relay (1 Minute)

### Option A: Native Windows Service (Zero NSSM)

Install cleanly as a least-privilege Windows Service with hardened ACLs on `relay.json` and a private-LAN-scoped Firewall rule:

```powershell
# Run in an elevated PowerShell prompt (uses native sc.exe or local signed WinSW — zero NSSM)
.\install-service.ps1 -Action Install `
  -BinaryPath "C:\Program Files\VergeDocs\ScanRelay\vergedocs-scan-relay.exe" `
  -ConfigPath "C:\ProgramData\VergeDocs\ScanRelay\relay.json" `
  -AllowedSubnet "192.168.1.0/24"
```

### Option B: Linux / Proxmox Docker Container (Non-Root `10001:10001`)

```bash
docker build -t vergedocs-scan-relay:latest .
docker run -d --name vergedocs-scan-relay --restart unless-stopped \
  --read-only --tmpfs /tmp:noexec,nosuid,size=16m \
  -p 2525:2525 -p 127.0.0.1:8090:8090 \
  -v /etc/vergedocs-scan-relay:/data \
  vergedocs-scan-relay:latest
```

### Complete Initial Setup in Local Admin Console

1. Open **`http://127.0.0.1:8090`** in your browser.
2. In the **Microsoft 365 Entra** tab:
   - Paste **Tenant ID**, **Client ID**, and **Client Secret Value**.
   - Set **Default Sender Mailbox (UPN)** to `scans@yourdomain.com`.
   - Set **Client Secret Expiration Date (`YYYY-MM-DD`)** to enable 30-day expiration banners on `/api/health` and the Admin UI, plus an optional HTTPS Teams/Slack/PSA **Expiry Alert Webhook URL**.
   - Check **Always send as Default Sender Mailbox** *(recommended — overrides legacy copier `MAIL FROM` addresses such as `scanner@local`)*.
   - Click **Save Entra Settings**, then **Test Graph Token**.
3. In the **Copier Allowlist** tab:
   - Add each copier's static LAN IP (e.g., `192.168.1.42`) or your printer VLAN CIDR (e.g., `192.168.20.0/24`).
   - Click **Save Copier Settings**.
4. In the **Overview** tab:
   - Enter your email address and click **Send Test Scan** to confirm an in-memory PDF arrives cleanly in Microsoft 365.

---

## Optional: MSP Multi-Tenant Sender-Domain Routing

Run **one** VergeDocs Scan Relay host for multiple client tenants by mapping each client's `sender_domain` under `graph.tenant_routes` in `relay.json` (or via `POST /api/config/tenants`):

```json
{
  "smtp": {
    "host": "0.0.0.0",
    "port": 2525,
    "allowed_ips": ["127.0.0.1", "10.20.0.0/16"],
    "max_message_bytes": 157286400
  },
  "graph": {
    "secret_expiry_warn_days": 30,
    "alert_webhook_url": "https://hooks.example.com/services/msp-alerts",
    "tenant_routes": {
      "clinic-alpha.com": {
        "tenant_id": "11111111-1111-1111-1111-111111111111",
        "client_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "client_secret": "<CLIENT_A_SECRET>",
        "default_sender": "scans@clinic-alpha.com",
        "force_default_sender": true,
        "secret_expires_at": "2027-06-30"
      },
      "lawfirm-beta.com": {
        "tenant_id": "22222222-2222-2222-2222-222222222222",
        "client_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "client_secret": "<CLIENT_B_SECRET>",
        "default_sender": "scans@lawfirm-beta.com",
        "force_default_sender": true,
        "secret_expires_at": "2027-07-15"
      }
    }
  }
}
```

Each tenant route gets an isolated OAuth 2.0 token cache and independent 30-day secret-expiration monitoring on `GET /api/health`.

---

## Step 5: Point Your Copier / MFP to VergeDocs Scan Relay (1 Minute)

Enter your local relay server's LAN IP (for example `192.168.1.10`) and port **`2525`** on each copier's web admin panel:

| Setting | Value |
| --- | --- |
| **SMTP Server** | `<LAN IP of VergeDocs Scan Relay server>` (e.g., `192.168.1.10`) |
| **SMTP Port** | `2525` |
| **Encryption / SSL / STARTTLS** | `Off` / `None` (traffic stays on your internal LAN; relay uses HTTPS TLS 1.2+ to Microsoft Graph) |
| **SMTP Authentication** | `Off` (IP allowlist enforced) — *or* `PLAIN` / `LOGIN` if you configured optional local credentials |
| **From / Sender Email** | `scans@yourdomain.com` |

### Quick Vendor Menu Paths

- **Ricoh (Web Image Monitor):** *Device Management → Configuration → Email → SMTP Server Name & Port (`2525`) → SMTP Authentication: Off*
- **Konica Minolta (Web Connection):** *Network → Email Setting → Email TX (SMTP) → SMTP Server Address & Port (`2525`) → SSL/TLS: Off*
- **Brother (Web Based Management):** *Network → Protocol → SMTP → Advanced Settings → Server Address, Port (`2525`), SSL/TLS: None*
- **HP LaserJet / Enterprise (EWS):** *Scan/Digital Send → Email Setup → Outgoing Email Profiles → SMTP Server & Port (`2525`), Unencrypted*
- **Xerox AltaLink / VersaLink (EWS):** *Apps → Email → Setup → SMTP Server (`<LAN IP>`), Port (`2525`), Connection Security: None*

---

## Troubleshooting

- **Scans >3 MB fail with `HTTP 403 ErrorAccessDenied`:** Confirm **`Mail.ReadWrite`** is granted alongside **`Mail.Send`** as an **Application** permission in Entra ID with Admin Consent, and that Step 3's Exchange RBAC `New-ManagementRoleAssignment` assigns **both** `Application Mail.Send` and `Application Mail.ReadWrite` to your scanner mailbox scope.
- **Large scans (35–150 MB) bounce with `ErrorMessageSizeExceeded`:** Run `Set-Mailbox -Identity "scans@yourdomain.com" -MaxSendSize 150MB` in Exchange Online PowerShell (Exchange defaults to 35 MB). Note that external recipients (e.g., Gmail) may enforce their own 25–35 MB inbound limit.
- **Copier gets `550 5.7.1 Client IP not authorized`:** Add the copier's exact IPv4 address or VLAN subnet to **Copier Allowlist** and click **Save Copier Settings**.
- **Copier cannot connect at all:** Verify `smtp.host` is `0.0.0.0` (or the server's LAN IP, not `127.0.0.1`) and Windows Firewall permits inbound TCP `2525` from your LAN subnet.
- **30-day secret expiration warning on `/api/health`:** Create a new client secret in Entra ID, paste it into the **Microsoft 365 Entra** tab (or `relay.json`), update `secret_expires_at`, and click **Save Entra Settings** (zero restart required).
- **Free Trial cap reached (10 test scans):** Paste your offline Ed25519 key (`vd_relay_v1.<payload>.<sig>`) under **Offline License** in `http://127.0.0.1:8090` — takes effect immediately with zero restart and zero phone-home.

---

© 2026 VergeDocs • <https://vergedocs.com/tools/scan-relay/> • <support@vergedocs.com>
