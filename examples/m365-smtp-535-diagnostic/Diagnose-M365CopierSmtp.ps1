<#
.SYNOPSIS
    Read-only diagnostic script for Microsoft 365 copier/scanner SMTP 535 5.7.139 errors.

.DESCRIPTION
    Non-destructive Windows PowerShell diagnostic utility (zero mutations, zero credential
    prompts, zero tenant writes) that helps sysadmins and MSPs pinpoint why legacy MFPs
    (Ricoh, Canon, Xerox, Brother, HP, Konica Minolta, Kyocera) fail with
    "535 5.7.139 Authentication unsuccessful" against Microsoft 365 Exchange Online:

      1. Tests TCP connectivity, SMTP banner, EHLO capabilities, and STARTTLS TLS
         version/cipher negotiation against smtp.office365.com:587.
      2. Resolves MX records for the sender domain and tests TCP:25 + STARTTLS
         reachability for Direct Send (detects ISP/firewall port-25 blocking).
      3. Inspects DNS MX, SPF, DKIM (selector1/selector2), and DMARC records.
      4. Optionally performs read-only inspection of Exchange Online tenant and
         mailbox SmtpClientAuthenticationDisabled settings when the
         ExchangeOnlineManagement module is already loaded and connected.
      5. Classifies the exact root cause of 535 5.7.139 and prints a side-by-side
         remediation matrix (Direct Send vs. Entra HVE vs. local Graph OAuth 2.0 relay).

.PARAMETER SenderDomain
    The email domain used by the copier/scanner (e.g., contoso.com).
    Automatically inferred from -SenderEmail if omitted.

.PARAMETER SenderEmail
    Optional scanner mailbox address (e.g., scans@contoso.com). Used to infer
    SenderDomain and for optional read-only Get-CASMailbox inspection.

.PARAMETER CopierWanIp
    Optional public/WAN IPv4 address of the office where the copier resides.
    Checked against the domain SPF record for Direct Send readiness.

.PARAMETER DkimSelectors
    DKIM selector names to inspect (default: selector1, selector2).

.PARAMETER TimeoutSeconds
    TCP/TLS network probe timeout in seconds (default: 6).

.PARAMETER CheckExchangeOnline
    Perform optional read-only Exchange Online checks (Get-TransportConfig and
    Get-CASMailbox) if ExchangeOnlineManagement is already loaded in this session.
    Never modifies tenant configuration.

.PARAMETER Json
    Output structured JSON instead of formatted console tables (useful for RMM/ticketing).

.EXAMPLE
    .\Diagnose-M365CopierSmtp.ps1 -SenderDomain contoso.com

.EXAMPLE
    .\Diagnose-M365CopierSmtp.ps1 -SenderEmail scans@contoso.com -CopierWanIp 203.0.113.10 -CheckExchangeOnline

.NOTES
    License: MIT
    Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/scan-relay/)
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SenderDomain,

    [Parameter(Mandatory = $false)]
    [string]$SenderEmail,

    [Parameter(Mandatory = $false)]
    [string]$CopierWanIp,

    [Parameter(Mandatory = $false)]
    [string[]]$DkimSelectors = @("selector1", "selector2"),

    [Parameter(Mandatory = $false)]
    [ValidateRange(1, 30)]
    [int]$TimeoutSeconds = 6,

    [Parameter(Mandatory = $false)]
    [switch]$CheckExchangeOnline,

    [Parameter(Mandatory = $false)]
    [switch]$Json
)

$ErrorActionPreference = "Stop"

function Resolve-EffectiveDomain {
    param(
        [string]$Domain,
        [string]$Email
    )
    if (-not [string]::IsNullOrWhiteSpace($Domain)) {
        return $Domain.Trim().ToLowerInvariant()
    }
    if (-not [string]::IsNullOrWhiteSpace($Email) -and $Email.Contains("@")) {
        $parts = $Email.Trim().Split("@")
        if ($parts.Length -eq 2 -and -not [string]::IsNullOrWhiteSpace($parts[1])) {
            return $parts[1].ToLowerInvariant()
        }
    }
    throw "Provide either -SenderDomain (e.g., contoso.com) or -SenderEmail (e.g., scans@contoso.com)."
}

function Read-SmtpMultilineResponse {
    param(
        [System.IO.StreamReader]$Reader
    )
    $lines = New-Object System.Collections.Generic.List[string]
    while ($true) {
        $line = $Reader.ReadLine()
        if ($null -eq $line) {
            break
        }
        $lines.Add($line)
        # Final SMTP response line has a space after the 3-digit status code (e.g., "250 OK")
        if ($line.Length -ge 4 -and $line[3] -eq ' ') {
            break
        }
        if ($line.Length -lt 4) {
            break
        }
    }
    return $lines.ToArray()
}

function Test-SmtpStartTlsEndpoint {
    param(
        [string]$TargetHost,
        [int]$Port,
        [int]$TimeoutSec
    )

    $result = [ordered]@{
        host                  = $TargetHost
        port                  = $Port
        tcp_reachable         = $false
        banner                = ""
        supports_starttls     = $false
        auth_mechanisms       = @()
        tls_negotiated        = $false
        tls_protocol          = ""
        cipher_algorithm      = ""
        cipher_strength       = 0
        hash_algorithm        = ""
        cert_subject          = ""
        cert_not_after        = ""
        error                 = ""
    }

    $tcp = $null
    $sslStream = $null
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $connectTask = $tcp.ConnectAsync($TargetHost, $Port)
        if (-not $connectTask.Wait($TimeoutSec * 1000)) {
            $result.error = "TCP connection timed out after ${TimeoutSec}s (likely blocked by ISP or outbound firewall)."
            return [PSCustomObject]$result
        }
        if (-not $tcp.Connected) {
            $result.error = "TCP connection failed."
            return [PSCustomObject]$result
        }

        $result.tcp_reachable = $true
        $netStream = $tcp.GetStream()
        $netStream.ReadTimeout = $TimeoutSec * 1000
        $netStream.WriteTimeout = $TimeoutSec * 1000

        $encoding = [System.Text.Encoding]::ASCII
        $reader = New-Object System.IO.StreamReader($netStream, $encoding, $false, 4096, $true)
        $writer = New-Object System.IO.StreamWriter($netStream, $encoding, 4096, $true)
        $writer.NewLine = "`r`n"
        $writer.AutoFlush = $true

        $bannerLines = Read-SmtpMultilineResponse -Reader $reader
        if ($bannerLines.Length -gt 0) {
            $result.banner = $bannerLines[0]
        }

        $writer.WriteLine("EHLO diag.local")
        $ehloLines = Read-SmtpMultilineResponse -Reader $reader
        foreach ($ln in $ehloLines) {
            if ($ln -match "STARTTLS") {
                $result.supports_starttls = $true
            }
            if ($ln -match "^250[- ]AUTH\s+(.+)$") {
                $mechs = $Matches[1].Trim().Split(" ", [System.StringSplitOptions]::RemoveEmptyEntries)
                $result.auth_mechanisms = $mechs
            }
        }

        if ($result.supports_starttls) {
            $writer.WriteLine("STARTTLS")
            $tlsResp = Read-SmtpMultilineResponse -Reader $reader
            if ($tlsResp.Length -gt 0 -and $tlsResp[0].StartsWith("220")) {
                $sslStream = New-Object System.Net.Security.SslStream($netStream, $false)
                # Let the OS Schannel stack negotiate the highest mutually supported TLS version (TLS 1.2 / 1.3)
                $sslStream.AuthenticateAsClient($TargetHost)

                $result.tls_negotiated = $true
                $result.tls_protocol = $sslStream.SslProtocol.ToString()
                $result.cipher_algorithm = $sslStream.CipherAlgorithm.ToString()
                $result.cipher_strength = [int]$sslStream.CipherStrength
                $result.hash_algorithm = $sslStream.HashAlgorithm.ToString()
                if ($null -ne $sslStream.RemoteCertificate) {
                    $cert2 = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($sslStream.RemoteCertificate)
                    $result.cert_subject = $cert2.Subject
                    $result.cert_not_after = $cert2.NotAfter.ToString("yyyy-MM-dd")
                }

                # Issue post-TLS EHLO to inspect advertised AUTH mechanisms over TLS
                $tlsReader = New-Object System.IO.StreamReader($sslStream, $encoding, $false, 4096, $true)
                $tlsWriter = New-Object System.IO.StreamWriter($sslStream, $encoding, 4096, $true)
                $tlsWriter.NewLine = "`r`n"
                $tlsWriter.AutoFlush = $true
                $tlsWriter.WriteLine("EHLO diag.local")
                $tlsEhlo = Read-SmtpMultilineResponse -Reader $tlsReader
                foreach ($ln in $tlsEhlo) {
                    if ($ln -match "^250[- ]AUTH\s+(.+)$") {
                        $mechs = $Matches[1].Trim().Split(" ", [System.StringSplitOptions]::RemoveEmptyEntries)
                        $result.auth_mechanisms = $mechs
                    }
                }
                $tlsWriter.WriteLine("QUIT")
            }
            else {
                $result.error = "STARTTLS command did not return 220 Ready."
            }
        }
        else {
            $writer.WriteLine("QUIT")
        }
    }
    catch {
        $result.error = $_.Exception.Message
    }
    finally {
        if ($null -ne $sslStream) { $sslStream.Dispose() }
        if ($null -ne $tcp) { $tcp.Dispose() }
    }

    return [PSCustomObject]$result
}

function Get-DnsRecordStrings {
    param(
        [string]$Name,
        [string]$Type
    )
    $cmd = Get-Command -Name "Resolve-DnsName" -ErrorAction SilentlyContinue
    if ($null -eq $cmd) {
        return @()
    }
    try {
        $records = Resolve-DnsName -Name $Name -Type $Type -ErrorAction Stop
        $values = New-Object System.Collections.Generic.List[string]
        foreach ($r in $records) {
            if ($Type -eq "MX" -and $r.NameExchange) {
                $values.Add("$($r.Preference):$($r.NameExchange)")
            }
            elseif ($Type -eq "TXT" -and $r.Strings) {
                $values.Add(($r.Strings -join ""))
            }
            elseif ($Type -eq "CNAME" -and $r.NameHost) {
                $values.Add($r.NameHost)
            }
        }
        return $values.ToArray()
    }
    catch {
        return @()
    }
}

function Get-DomainMailDnsReport {
    param(
        [string]$Domain,
        [string[]]$Selectors,
        [string]$WanIp
    )

    $mxRaw = Get-DnsRecordStrings -Name $Domain -Type "MX"
    $mxHosts = @()
    $primaryMx = ""
    $usesExoMx = $false
    if ($mxRaw.Length -gt 0) {
        $sortedMx = $mxRaw | Sort-Object { [int]($_.Split(":")[0]) }
        $mxHosts = @($sortedMx | ForEach-Object { $_.Split(":")[1] })
        $primaryMx = $mxHosts[0]
        foreach ($h in $mxHosts) {
            if ($h -like "*.mail.protection.outlook.com") {
                $usesExoMx = $true
            }
        }
    }

    $txtRecords = Get-DnsRecordStrings -Name $Domain -Type "TXT"
    $spfRecord = ($txtRecords | Where-Object { $_ -match "^v=spf1\b" } | Select-Object -First 1)
    if ($null -eq $spfRecord) { $spfRecord = "" }

    $spfIncludesM365 = ($spfRecord -match "include:spf\.protection\.outlook\.com")
    $spfIncludesCopierIp = $false
    if (-not [string]::IsNullOrWhiteSpace($WanIp) -and -not [string]::IsNullOrWhiteSpace($spfRecord)) {
        $escapedIp = [regex]::Escape($WanIp.Trim())
        $spfIncludesCopierIp = ($spfRecord -match "ip4:${escapedIp}(\b|/)")
    }

    $dkimStatus = [ordered]@{}
    foreach ($sel in $Selectors) {
        $qname = "${sel}._domainkey.${Domain}"
        $cname = Get-DnsRecordStrings -Name $qname -Type "CNAME"
        $txt = Get-DnsRecordStrings -Name $qname -Type "TXT"
        if ($cname.Length -gt 0) {
            $dkimStatus[$sel] = "CNAME -> $($cname[0])"
        }
        elseif ($txt.Length -gt 0) {
            $dkimStatus[$sel] = "TXT present"
        }
        else {
            $dkimStatus[$sel] = "Not found"
        }
    }

    $dmarcRaw = Get-DnsRecordStrings -Name "_dmarc.${Domain}" -Type "TXT"
    $dmarcRecord = ($dmarcRaw | Where-Object { $_ -match "^v=DMARC1\b" } | Select-Object -First 1)
    if ($null -eq $dmarcRecord) { $dmarcRecord = "" }
    $dmarcPolicy = "none/missing"
    if ($dmarcRecord -match "\bp=([a-zA-Z]+)") {
        $dmarcPolicy = $Matches[1].ToLowerInvariant()
    }

    return [PSCustomObject][ordered]@{
        domain                  = $Domain
        mx_hosts                = $mxHosts
        primary_mx              = $primaryMx
        uses_exchange_online_mx = $usesExoMx
        spf_record              = $spfRecord
        spf_includes_m365       = $spfIncludesM365
        copier_wan_ip_checked   = $WanIp
        spf_includes_copier_ip  = $spfIncludesCopierIp
        dkim                    = $dkimStatus
        dmarc_record            = $dmarcRecord
        dmarc_policy            = $dmarcPolicy
    }
}

function Get-ExchangeOnlineSmtpReadOnly {
    param(
        [string]$MailboxIdentity,
        [switch]$Requested
    )

    $exo = [ordered]@{
        checked                                  = $false
        module_available                         = $false
        tenant_smtp_client_auth_disabled         = $null
        mailbox_smtp_client_auth_disabled        = $null
        mailbox_checked                          = ""
        note                                     = ""
    }

    $getTransport = Get-Command -Name "Get-TransportConfig" -ErrorAction SilentlyContinue
    $getCasMailbox = Get-Command -Name "Get-CASMailbox" -ErrorAction SilentlyContinue

    if ($null -eq $getTransport) {
        if ($Requested) {
            $exo.note = "ExchangeOnlineManagement session not active in this shell. Run Connect-ExchangeOnline first (read-only checks only)."
        }
        else {
            $exo.note = "Skipped (pass -CheckExchangeOnline after Connect-ExchangeOnline for read-only tenant/mailbox checks)."
        }
        return [PSCustomObject]$exo
    }

    $exo.module_available = $true
    if (-not $Requested) {
        $exo.note = "Exchange Online cmdlets detected; pass -CheckExchangeOnline to query read-only SMTP AUTH flags."
        return [PSCustomObject]$exo
    }

    try {
        $tc = Get-TransportConfig -ErrorAction Stop
        $exo.checked = $true
        $exo.tenant_smtp_client_auth_disabled = [bool]$tc.SmtpClientAuthenticationDisabled
    }
    catch {
        $exo.note = "Get-TransportConfig failed (ensure an active Connect-ExchangeOnline session): $($_.Exception.Message)"
        return [PSCustomObject]$exo
    }

    if (-not [string]::IsNullOrWhiteSpace($MailboxIdentity) -and $null -ne $getCasMailbox) {
        try {
            $cas = Get-CASMailbox -Identity $MailboxIdentity -ErrorAction Stop
            $exo.mailbox_checked = $MailboxIdentity
            $exo.mailbox_smtp_client_auth_disabled = $cas.SmtpClientAuthenticationDisabled
        }
        catch {
            $exo.note = "Mailbox lookup failed for ${MailboxIdentity}: $($_.Exception.Message)"
        }
    }

    return [PSCustomObject]$exo
}

function Get-RootCauseFindings {
    param(
        [PSCustomObject]$Smtp587,
        [PSCustomObject]$DirectSend25,
        [PSCustomObject]$DnsReport,
        [PSCustomObject]$ExoReport
    )

    $findings = New-Object System.Collections.Generic.List[PSCustomObject]

    # 1. Core 535 5.7.139 SMTP AUTH / Basic Auth classification
    if ($ExoReport.checked -and $ExoReport.tenant_smtp_client_auth_disabled -eq $true -and $ExoReport.mailbox_smtp_client_auth_disabled -ne $false) {
        $findings.Add([PSCustomObject]@{
            code     = "EXO_TENANT_SMTP_AUTH_DISABLED"
            severity = "CRITICAL"
            summary  = "Tenant SmtpClientAuthenticationDisabled is True and mailbox has no explicit override — Exchange Online rejects AUTH LOGIN with 535 5.7.139."
        })
    }
    elseif ($ExoReport.checked -and $ExoReport.mailbox_smtp_client_auth_disabled -eq $true) {
        $findings.Add([PSCustomObject]@{
            code     = "EXO_MAILBOX_SMTP_AUTH_DISABLED"
            severity = "CRITICAL"
            summary  = "Mailbox SmtpClientAuthenticationDisabled is True — Exchange Online rejects AUTH LOGIN with 535 5.7.139."
        })
    }
    else {
        $findings.Add([PSCustomObject]@{
            code     = "M365_BASIC_AUTH_RETIREMENT_535_5_7_139"
            severity = "HIGH"
            summary  = "Exchange Online SMTP AUTH Basic Auth is blocked by Security Defaults, Conditional Access, or Microsoft's Basic Auth retirement; legacy copiers sending AUTH LOGIN receive 535 5.7.139."
        })
    }

    # 2. Port 587 / TLS posture
    if (-not $Smtp587.tcp_reachable) {
        $findings.Add([PSCustomObject]@{
            code     = "PORT_587_BLOCKED"
            severity = "HIGH"
            summary  = "Outbound TCP 587 to smtp.office365.com could not be reached from this host ($($Smtp587.error))."
        })
    }
    elseif ($Smtp587.tls_negotiated) {
        $findings.Add([PSCustomObject]@{
            code     = "TLS_1_2_OR_HIGHER_REQUIRED"
            severity = "INFO"
            summary  = "smtp.office365.com:587 negotiated $($Smtp587.tls_protocol) ($($Smtp587.cipher_algorithm) $($Smtp587.cipher_strength)-bit). Older MFPs stuck on TLS 1.0/1.1 fail before authentication."
        })
    }

    # 3. Direct Send port 25 & SPF posture
    if ($null -ne $DirectSend25 -and -not $DirectSend25.tcp_reachable) {
        $findings.Add([PSCustomObject]@{
            code     = "DIRECT_SEND_PORT_25_BLOCKED"
            severity = "HIGH"
            summary  = "Outbound TCP 25 to MX $($DirectSend25.host) is blocked or unreachable — Direct Send will fail from this network."
        })
    }
    if ([string]::IsNullOrWhiteSpace($DnsReport.spf_record)) {
        $findings.Add([PSCustomObject]@{
            code     = "MISSING_SPF_RECORD"
            severity = "MEDIUM"
            summary  = "No SPF TXT record found for $($DnsReport.domain); Direct Send messages risk spam quarantine or rejection."
        })
    }
    elseif (-not [string]::IsNullOrWhiteSpace($DnsReport.copier_wan_ip_checked) -and -not $DnsReport.spf_includes_copier_ip) {
        $findings.Add([PSCustomObject]@{
            code     = "SPF_MISSING_COPIER_WAN_IP"
            severity = "MEDIUM"
            summary  = "Copier WAN IP $($DnsReport.copier_wan_ip_checked) is not authorized in SPF ($($DnsReport.spf_record)); Direct Send will fail SPF alignment."
        })
    }

    if ([string]::IsNullOrWhiteSpace($DnsReport.dmarc_record)) {
        $findings.Add([PSCustomObject]@{
            code     = "MISSING_DMARC_RECORD"
            severity = "LOW"
            summary  = "No DMARC TXT record found at _dmarc.$($DnsReport.domain)."
        })
    }

    return $findings.ToArray()
}

function Get-RemediationMatrix {
    return @(
        [PSCustomObject]@{
            Option          = "1. Direct Send (MX Port 25)"
            ExternalMail    = "No (internal only)"
            LegacyMfpCompat = "Requires unblocked port 25 + static WAN IP"
            AuthModel       = "Unauthenticated IP/SPF trust"
            KeyTradeoff     = "Blocked by many ISPs; anti-spoofing restrictions tightening in Exchange Online."
        }
        [PSCustomObject]@{
            Option          = "2. Microsoft Entra HVE"
            ExternalMail    = "Internal focus / app bulk"
            LegacyMfpCompat = "Needs TLS 1.2+ and supported auth flow"
            AuthModel       = "Dedicated HVE account / connector"
            KeyTradeoff     = "Rate limits, preview/licensing nuances, and older MFP TLS/firmware gaps."
        }
        [PSCustomObject]@{
            Option          = "3. Local LAN Graph OAuth 2.0 Relay"
            ExternalMail    = "Yes (internal & external)"
            LegacyMfpCompat = "Any copier (LAN SMTP :2525, IP allowlist)"
            AuthModel       = "Entra App + Graph Mail.Send + Exchange RBAC"
            KeyTradeoff     = "Zero port 25/587 needed; outbound HTTPS 443 only; works on legacy Ricoh/Canon/Xerox/Brother MFPs."
        }
    )
}

# --- Main Read-Only Execution ---
$domain = Resolve-EffectiveDomain -Domain $SenderDomain -Email $SenderEmail
$dnsReport = Get-DomainMailDnsReport -Domain $domain -Selectors $DkimSelectors -WanIp $CopierWanIp
$smtp587 = Test-SmtpStartTlsEndpoint -TargetHost "smtp.office365.com" -Port 587 -TimeoutSec $TimeoutSeconds

$directSend25 = $null
if (-not [string]::IsNullOrWhiteSpace($dnsReport.primary_mx)) {
    $directSend25 = Test-SmtpStartTlsEndpoint -TargetHost $dnsReport.primary_mx -Port 25 -TimeoutSec $TimeoutSeconds
}

$exoReport = Get-ExchangeOnlineSmtpReadOnly -MailboxIdentity $SenderEmail -Requested:$CheckExchangeOnline
$findings = Get-RootCauseFindings -Smtp587 $smtp587 -DirectSend25 $directSend25 -DnsReport $dnsReport -ExoReport $exoReport
$matrix = Get-RemediationMatrix

$fullReport = [PSCustomObject][ordered]@{
    tool                = "Diagnose-M365CopierSmtp.ps1"
    read_only           = $true
    timestamp_utc       = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
    sender_domain       = $domain
    smtp_office365_587  = $smtp587
    direct_send_mx_25   = $directSend25
    dns                 = $dnsReport
    exchange_online     = $exoReport
    root_cause_findings = $findings
    remediation_matrix  = $matrix
    references          = [ordered]@{
        scan_relay   = "https://vergedocs.com/tools/scan-relay/"
        copier_guide = "https://vergedocs.com/copiers/"
    }
}

if ($Json) {
    $fullReport | ConvertTo-Json -Depth 6
    exit 0
}

Write-Host ""
Write-Host "=== Microsoft 365 Copier SMTP 535 5.7.139 Diagnostic (Read-Only) ===" -ForegroundColor Cyan
Write-Host "Domain: $domain  |  UTC: $($fullReport.timestamp_utc)"
Write-Host ""

Write-Host "[1] smtp.office365.com:587 Connectivity & TLS" -ForegroundColor Yellow
Write-Host "    TCP Reachable : $($smtp587.tcp_reachable)"
Write-Host "    STARTTLS      : $($smtp587.supports_starttls)  |  TLS Negotiated: $($smtp587.tls_negotiated) ($($smtp587.tls_protocol) / $($smtp587.cipher_algorithm) $($smtp587.cipher_strength)-bit)"
Write-Host "    AUTH Offered  : $(($smtp587.auth_mechanisms -join ', '))"
if ($smtp587.error) { Write-Host "    Error         : $($smtp587.error)" -ForegroundColor Red }
Write-Host ""

Write-Host "[2] Direct Send MX Port 25 Probe" -ForegroundColor Yellow
if ($null -ne $directSend25) {
    Write-Host "    Primary MX    : $($directSend25.host):25"
    Write-Host "    TCP Reachable : $($directSend25.tcp_reachable)  |  STARTTLS: $($directSend25.supports_starttls) ($($directSend25.tls_protocol))"
    if ($directSend25.error) { Write-Host "    Error         : $($directSend25.error)" -ForegroundColor Red }
}
else {
    Write-Host "    Primary MX    : Not resolved (DNS unavailable or no MX record)."
}
Write-Host ""

Write-Host "[3] DNS Mail Authentication (MX / SPF / DKIM / DMARC)" -ForegroundColor Yellow
Write-Host "    Exchange MX   : $($dnsReport.uses_exchange_online_mx) ($(($dnsReport.mx_hosts -join ', ')))"
Write-Host "    SPF           : $(if ($dnsReport.spf_record) { $dnsReport.spf_record } else { '<missing>' })"
foreach ($key in $dnsReport.dkim.Keys) {
    Write-Host "    DKIM ($key): $($dnsReport.dkim[$key])"
}
Write-Host "    DMARC         : $(if ($dnsReport.dmarc_record) { "$($dnsReport.dmarc_record) (policy=$($dnsReport.dmarc_policy))" } else { '<missing>' })"
Write-Host ""

Write-Host "[4] Exchange Online Read-Only Policy Check" -ForegroundColor Yellow
Write-Host "    Checked       : $($exoReport.checked)"
if ($exoReport.checked) {
    Write-Host "    Tenant SmtpClientAuthenticationDisabled  : $($exoReport.tenant_smtp_client_auth_disabled)"
    if ($exoReport.mailbox_checked) {
        Write-Host "    Mailbox ($($exoReport.mailbox_checked)) Disabled : $($exoReport.mailbox_smtp_client_auth_disabled)"
    }
}
elseif ($exoReport.note) {
    Write-Host "    Note          : $($exoReport.note)"
}
Write-Host ""

Write-Host "[5] 535 5.7.139 Root-Cause Classification" -ForegroundColor Yellow
foreach ($f in $findings) {
    Write-Host "    [$($f.severity)] $($f.code): $($f.summary)"
}
Write-Host ""

Write-Host "[6] Remediation Matrix" -ForegroundColor Yellow
$matrix | Format-Table -AutoSize | Out-String | Write-Host

Write-Host "Need a local LAN Graph OAuth 2.0 relay for legacy MFPs? https://vergedocs.com/tools/scan-relay/" -ForegroundColor Green
Write-Host "Copier model menu guides (Ricoh/Canon/Xerox/Brother/HP): https://vergedocs.com/copiers/" -ForegroundColor Green
