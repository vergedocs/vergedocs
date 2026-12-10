# Microsoft 365 `535 5.7.139` Copier Scan-to-Email Guide: Direct Send vs. Entra HVE vs. LAN Graph API Relay

When Microsoft 365 disables SMTP Basic Authentication (via Security Defaults, Conditional Access, or tenant SMTP AUTH retirement), office multifunction printers (MFPs) configured against `smtp.office365.com:587` fail immediately with:

```text
535 5.7.139 Authentication unsuccessful, basic authentication is disabled.
```

Legacy **Ricoh MP**, **Canon imageRUNNER**, **Xerox WorkCentre**, and **Brother** devices often lack OAuth 2.0 SMTP XOAUTH2 firmware — or run older TLS 1.0/1.1 stacks that modern cloud endpoints reject. Before replacing functional hardware, verify the failure in Exchange Online and choose the right remediation architecture.

---

## 1. Confirm the Root Cause in Exchange Online

Run these checks with the `ExchangeOnlineManagement` module before modifying printer settings:

```powershell
Connect-ExchangeOnline

# Check tenant-wide SMTP AUTH policy
Get-TransportConfig | Select-Object SmtpClientAuthenticationDisabled

# Check the specific scanner mailbox override
Get-CASMailbox -Identity "scans@yourdomain.com" | Select-Object SmtpClientAuthenticationDisabled
```

Also inspect **Microsoft Entra ID -> Sign-in logs** for the scanner UPN: conditional access blocks and Security Defaults disable Basic Auth even if `SmtpClientAuthenticationDisabled` is `$false` on the mailbox.

---

## 2. Architecture Comparison: Direct Send vs. Entra HVE vs. LAN Graph API Relay

| Criteria | M365 Direct Send (Port 25) | Entra High Volume Email (HVE) / Connector | On-LAN Graph API OAuth 2.0 Relay (`VergeDocs Scan Relay`) |
|---|---|---|---|
| **Protocol from Copier** | Unauthenticated SMTP on TCP `25` to `<tenant>.mail.protection.outlook.com` | SMTP to Exchange / HVE endpoint | Local LAN SMTP on TCP `2525` (IP/CIDR allowlist + optional local AUTH) |
| **Outbound Cloud Auth** | None (IP / SPF reputation) | Dedicated HVE account / connector cert or IP | HTTPS TLS 1.2+ OAuth 2.0 Client Credentials (`Mail.Send`) |
| **External Recipients** | **No** (internal tenant recipients only) | Depends on connector / HVE policy | **Yes** (native M365 mailbox send, full SPF/DKIM/DMARC alignment) |
| **ISP Port 25 Blocking** | Frequently blocked on SMB/branch circuits | Blocked if relying on port 25 | **Immune** (outbound HTTPS `443` to `graph.microsoft.com`) |
| **Static Public IP Required** | **Yes** (must match SPF `ip4:`) | Yes for IP-based connectors | **No** (works behind dynamic WAN IPs / CGNAT) |
| **Legacy TLS 1.0 / Plain MFP Support** | Fails if Exchange rejects older TLS ciphers | Fails if endpoint enforces TLS 1.2+ | **Yes** (copier talks plain/local LAN SMTP; relay negotiates TLS 1.2+ to Graph) |
| **Attachment Ceiling** | Standard Exchange message limits | Standard HVE limits | Up to **150 MB** (inline `sendMail` `<= 3 MB`; chunked `createUploadSession` above `3 MB`) |
| **Third-Party Cloud Hop** | None | None | **None** (zero disk retention; direct LAN -> Microsoft Graph) |

### When to Choose Each Option

- **Direct Send:** Acceptable only if you have a static WAN IPv4 address, outbound TCP `25` is unblocked, your SPF record authorizes that IP, and users only scan to internal company addresses.
- **Entra HVE / Exchange Connector:** Best for modern cloud apps or newer fleets that support TLS 1.2+ and meet connector IP/certificate hygiene.
- **LAN Graph API OAuth 2.0 Relay:** Best for mixed or legacy copier fleets (Ricoh, Canon, Xerox, Brother, HP, Konica Minolta, Kyocera), branch offices without static WAN IPs, or MSPs standardizing scan-to-email across multiple tenants without monthly third-party SMTP relay fees.

---

## 3. Deploying a Least-Privilege LAN Graph API Relay

A local LAN relay bridges two security zones cleanly: the copier communicates only inside your internal printer VLAN, while the relay authenticates to Microsoft Graph without relaxing tenant Conditional Access.

### Step A: Scope Entra `Mail.Send` to a Single Scanner Mailbox

Never leave application `Mail.Send` unrestricted across the whole tenant. Lock it to `scans@yourdomain.com` using Exchange Online RBAC for Applications:

```powershell
# 1. Create a scope limited to the dedicated scanner mailbox
New-ManagementScope -Name "Scanner Mailbox Only" `
  -RecipientRestrictionFilter "PrimarySmtpAddress -eq 'scans@yourdomain.com'"

# 2. Register the Entra enterprise app Service Principal in Exchange Online
New-ServicePrincipal -AppId "<CLIENT_ID>" -ObjectId "<ENTERPRISE_APP_OBJECT_ID>" `
  -DisplayName "VergeDocs Scan Relay"

# 3. Assign Application Mail.Send strictly to that scope
New-ManagementRoleAssignment -App "<CLIENT_ID>" `
  -Role "Application Mail.Send" `
  -CustomResourceScope "Scanner Mailbox Only"
```

### Step B: Configure the Local Listener & Firewall

Bind the relay on an internal Windows Server, Linux VM, or workstation (`0.0.0.0:2525`) and restrict inbound TCP `2525` at the host firewall strictly to your copier subnet/IPs — never expose port `2525` to the public internet.

In `VergeDocs Scan Relay` (`https://vergedocs.com/tools/scan-relay/`):
- **Entra Credentials:** Paste `Tenant ID`, `Client ID`, and `Client Secret` (or inject via `VERGEDOCS_TENANT_ID`, `VERGEDOCS_CLIENT_ID`, `VERGEDOCS_CLIENT_SECRET`), set `Default Sender Mailbox` to `scans@yourdomain.com`, and enable `Always send as Default Sender Mailbox` to normalize legacy copier `MAIL FROM` strings (e.g., `scanner@local`).
- **Copier Allowlist:** Add each MFP's static LAN IP or VLAN CIDR (e.g., `192.168.20.0/24`).
- **Zero Disk Retention & Zero PII Logging:** Scans stay strictly in RAM (`sendMail` up to 3 MB, Graph `createUploadSession` in 3.2 MiB chunks up to 150 MB) and operational logs record only timestamps, copier IP, attachment count, and payload KB.

### Step C: Verify From the Subnet Before Touching the Copier

```python
import smtplib

with smtplib.SMTP("192.168.1.10", 2525, timeout=10) as s:
    s.sendmail(
        "scans@yourdomain.com",
        ["it-admin@yourdomain.com"],
        "Subject: LAN Graph Relay Test\r\n\r\nOAuth 2.0 Graph handoff OK.",
    )
```

---

## 4. Fleet Menu Paths (Ricoh, Canon, Xerox, Brother)

Point **SMTP Server** to your local relay host LAN IP, **Port** to `2525`, and **SSL/TLS** to `Off`/`None` for the LAN leg:

| Vendor | Admin Console | Exact Navigation Path | LAN Auth & TLS Setting |
|---|---|---|---|
| **Ricoh** (MP / IM C) | Web Image Monitor | `Device Management -> Configuration -> E-mail` | `SMTP Authentication: Off` (IP allowlist) · `Use Secure Connection (SSL): Off` |
| **Canon** (imageRUNNER / i-SENSYS) | Remote UI | `Settings/Registration -> Function Settings -> Send -> E-Mail/I-Fax Settings -> Communication Settings` | Uncheck `SMTP Authentication (SMTP AUTH)` · `Allow TLS (SMTP TX): Off` |
| **Xerox** (WorkCentre / VersaLink / AltaLink) | CentreWare / EWS | `Properties -> Connectivity -> Setup -> SMTP` (or `Apps -> Email -> Setup`) | `SMTP Authentication: None` · `Connection Security: None` |
| **Brother** (MFC-L / HL-L / DCP-L) | Web Based Management | `Network -> Protocol -> SMTP / Scan to E-mail Server` | `Server Authentication Method: None` · `SSL/TLS: None` |

For model-by-model guides across **30 copier and MFP series** (including HP, Konica Minolta, Kyocera, Sharp, Toshiba, Lexmark, and Epson), see **`https://vergedocs.com/copiers/`**.

---

## 5. Fast Error Triage

- **`535 5.7.139` still appears after changes:** The copier is still pointing at `smtp.office365.com` (cached DNS, secondary profile, or Scan-to-Email address book override). Confirm the active profile points to the relay LAN IP on port `2525`.
- **`550 5.7.1 Client IP not authorized`:** The copier's DHCP lease changed or is NATted behind a different gateway IP. Assign a static IP/reservation and add it to the relay's allowlist.
- **`554 5.7.0 ... ErrorAccessDenied` from Microsoft Graph:** `Mail.Send` was granted as a *Delegated* permission instead of an *Application* permission, admin consent was not granted, or the Exchange RBAC `New-ManagementRoleAssignment` scope excludes the `Default Sender Mailbox`.

---

- **30-Model Copier Diagnostic Directory:** <https://vergedocs.com/copiers/>
- **VergeDocs Scan Relay (One-Time Perpetual License):** <https://vergedocs.com/tools/scan-relay/>

*© 2026 VergeDocs · <https://vergedocs.com> · <support@vergedocs.com>*
