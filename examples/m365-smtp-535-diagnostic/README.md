# Microsoft 365 Copier SMTP `535 5.7.139` Diagnostic (Read-Only PowerShell)

A **100% read-only, non-destructive** Windows PowerShell diagnostic script for sysadmins and MSPs troubleshooting legacy multifunction copiers/scanners (Ricoh, Canon, Xerox, Brother, HP, Konica Minolta, Kyocera) failing with:

```text
535 5.7.139 Authentication unsuccessful, SmtpClientAuthentication is disabled for the Tenant / Mailbox
```

Zero tenant mutations (`0` `Set-*`, `Remove-*`, or `Disable-*` cmdlets), zero credential prompts, and optional `-Json` output for RMM / ticketing automation.

## What It Checks

1. **TCP + STARTTLS / TLS Cipher Probe (`smtp.office365.com:587`)** — Verifies outbound port 587 connectivity, SMTP 220 banner, `EHLO` capabilities (`STARTTLS`, `AUTH` mechanisms), negotiated TLS protocol (`Tls12`/`Tls13`), cipher strength, and certificate validity.
2. **Direct Send MX Probe (`<tenant-mx>:25`)** — Resolves your domain's primary MX host and probes TCP port 25 + `STARTTLS` to detect ISP/firewall port-25 blocking immediately.
3. **DNS Mail Authentication Audit** — Inspects `MX` (`*.mail.protection.outlook.com`), `SPF` (`include:spf.protection.outlook.com` + optional `-CopierWanIp` match), `DKIM` (`selector1`/`selector2`), and `DMARC` policy (`p=none|quarantine|reject`).
4. **Optional Read-Only Exchange Online Policy Check** — If `ExchangeOnlineManagement` is already loaded and connected in your shell and you pass `-CheckExchangeOnline`, reads `Get-TransportConfig` and `Get-CASMailbox` `SmtpClientAuthenticationDisabled` flags without changing anything.
5. **Exact `535 5.7.139` Root-Cause Classifier & Remediation Matrix** — Classifies why the copier failed and compares **Direct Send**, **Microsoft Entra HVE**, and a **Local LAN Graph OAuth 2.0 Relay**.

## Usage

```powershell
# Basic domain check (no Exchange Online login required)
.\Diagnose-M365CopierSmtp.ps1 -SenderDomain contoso.com

# Check SPF authorization for an office WAN IP + inspect Exchange Online flags (read-only)
.\Diagnose-M365CopierSmtp.ps1 -SenderEmail scans@contoso.com -CopierWanIp 203.0.113.10 -CheckExchangeOnline

# Export structured JSON for an MSP ticket or RMM audit
.\Diagnose-M365CopierSmtp.ps1 -SenderDomain contoso.com -Json > smtp-diag.json
```

## Run Syntax & Read-Only Safety Tests

Verifies zero PowerShell syntax errors via `[System.Management.Automation.Language.Parser]::ParseFile(...)` and audits the full AST to prove zero destructive cmdlets exist:

```bash
python -m pytest -v test_ps_syntax.py
```

## Fixing Legacy Copiers Permanently Without Replacing Hardware

If your fleet includes older MFPs that will never receive Microsoft OAuth 2.0 firmware updates (and outbound port 25 Direct Send is blocked or restricted), **VergeDocs Scan Relay** runs on your LAN (`:2525`, strict IP/CIDR allowlist, zero disk retention) and forwards scans outbound over HTTPS `443` via Microsoft Graph `Mail.Send` with Exchange RBAC mailbox scoping:

- **Product Guide & Architecture:** [vergedocs.com/tools/scan-relay/](https://vergedocs.com/tools/scan-relay/)
- **30 Model-by-Model Copier Menu Guides (Ricoh, Canon, Xerox, Brother, HP, Konica, Kyocera):** [vergedocs.com/copiers/](https://vergedocs.com/copiers/)
- **Free Offline Trial `.exe` (v1.0.0, 10 scans & 1 copier, SHA-256 verified):** [github.com/vergedocs/vergedocs/releases/tag/v1.0.0](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0)
- **Install via Scoop (Windows):**

```powershell
scoop bucket add vergedocs https://github.com/vergedocs/scoop-vergedocs
scoop install vergedocs/vergedocs-scan-relay
```

---

MIT License · © 2026 VergeDocs
