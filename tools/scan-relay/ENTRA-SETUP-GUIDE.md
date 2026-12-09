# VergeDocs Scan Relay — 5-Minute Microsoft 365 Entra & Copier Setup Guide

This guide walks IT administrators through replacing retired Exchange Online SMTP Basic Auth (`535 5.7.139`) with Microsoft Graph OAuth 2.0 Client Credentials and pointing office MFPs to your local VergeDocs Scan Relay.

**Zero monthly relay fees. Zero third-party cloud hops. Zero disk retention.**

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

---

## Step 2: Grant `Mail.Send` Permission & Create a Client Secret (1 Minute)

1. In your new app registration, open **API permissions** → **Add a permission**.
2. Select **Microsoft Graph** → **Application permissions** (not Delegated).
3. Search for and check **`Mail.Send`**, then click **Add permissions**.
4. Click **Grant admin consent for \<Your Organization\>** and confirm until the status shows a green check mark.
5. Open **Certificates & secrets** → **Client secrets** → **New client secret**.
6. Add a description (e.g., `Scan Relay On-Prem`) and expiration period, click **Add**, and immediately copy the secret **Value** (not the Secret ID).

---

## Step 3: *(Recommended)* Scope `Mail.Send` to Your Scanner Mailbox Only

By default, Graph application permission `Mail.Send` can send as any mailbox in the tenant. Restrict the app to a single dedicated scanner mailbox (e.g., `scans@yourdomain.com`) using Exchange Online RBAC for Applications:

```powershell
# Run in ExchangeOnlineManagement PowerShell module
Connect-ExchangeOnline

# 1. Create a mail-enabled security group containing ONLY your scanner mailbox(es)
#    or scope directly to a single mailbox via a custom management scope:
New-ManagementScope -Name "VergeDocs Scanner Mailbox Only" `
  -RecipientRestrictionFilter "PrimarySmtpAddress -eq 'scans@yourdomain.com'"

# 2. Register the Entra enterprise app's Service Principal in Exchange Online
#    (Use the Enterprise Application Object ID and Application Client ID)
New-ServicePrincipal -AppId "<CLIENT_ID>" -ObjectId "<ENTERPRISE_APP_OBJECT_ID>" `
  -DisplayName "VergeDocs Scan Relay"

# 3. Assign Application Mail.Send strictly to that scope
New-ManagementRoleAssignment -App "<CLIENT_ID>" `
  -Role "Application Mail.Send" `
  -CustomResourceScope "VergeDocs Scanner Mailbox Only"
```

---

## Step 4: Configure VergeDocs Scan Relay (1 Minute)

1. Start the relay:
   ```powershell
   vergedocs-scan-relay serve --config relay.json
   ```
   *(To listen on your LAN interface so copiers can connect, set `"host": "0.0.0.0"` in `relay.json` or pass `--smtp-host 0.0.0.0`, and allow TCP port `2525` in Windows Defender Firewall for your private LAN subnet only.)*
2. Open **`http://127.0.0.1:8090`** in your browser.
3. In the **Microsoft 365 Entra** tab:
   - Paste **Tenant ID**, **Client ID**, and **Client Secret Value**.
   - Set **Default Sender Mailbox (UPN)** to `scans@yourdomain.com`.
   - Check **Always send as Default Sender Mailbox** (recommended — overrides legacy copier `MAIL FROM` addresses such as `scanner@local`).
   - Click **Save Entra Settings**, then **Test Graph Token**.
4. In the **Copier Allowlist** tab:
   - Add each copier's static LAN IP (e.g., `192.168.1.42`) or your printer VLAN CIDR (e.g., `192.168.20.0/24`).
   - Click **Save Copier Settings**.
5. In the **Overview** tab:
   - Enter your own email address and click **Send Test Scan** to confirm an in-memory PDF arrives cleanly in Microsoft 365.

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

- **Copier gets `550 5.7.1 Client IP not authorized`:** Add the copier's exact IPv4 address or VLAN subnet to **Copier Allowlist** and click **Save Copier Settings**.
- **Copier gets `554 5.7.0 ... ErrorAccessDenied`:** Confirm `Mail.Send` is added as an **Application** permission (not Delegated) and **Admin Consent** has been granted in Entra ID.
- **Copier cannot connect at all:** Verify `smtp.host` is `0.0.0.0` (or the server's LAN IP, not `127.0.0.1`) and Windows Firewall permits inbound TCP `2525` from your LAN subnet.
- **Free Trial cap reached (10 test scans):** Paste your offline Ed25519 key (`vd_relay_v1.<payload>.<sig>`) under **Offline License** in `http://127.0.0.1:8090` — takes effect immediately with zero restart and zero phone-home.

---

© 2026 VergeDocs • <https://vergedocs.com/tools/scan-relay/> • <support@vergedocs.com>
