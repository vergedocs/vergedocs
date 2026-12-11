<#
.SYNOPSIS
    Native Windows Service Installer for VergeDocs Scan Relay (Zero NSSM).

.DESCRIPTION
    Installs, inspects, restarts, or removes VergeDocs Scan Relay as a hardened
    Windows Service using native Windows Service Control Manager (`sc.exe`) or an
    optional local signed WinSW service host (`winsw.exe` + XML descriptor).

    Security hardening performed automatically:
      - Zero third-party unmaintained service shims (no NSSM)
      - Runs under least-privilege `NT AUTHORITY\LocalService` by default
      - Locks `C:\ProgramData\VergeDocs\ScanRelay` ACLs to SYSTEM, Administrators,
        and the service account so Entra ID secrets in `relay.json` are protected
      - Configures automatic SCM failure recovery (restart after 5s / 15s / 60s)
      - Adds a Windows Defender Firewall inbound rule scoped to Private profile
        and optional printer LAN subnet (`-AllowedSubnet`)

.EXAMPLE
    .\install-service.ps1 -Action Install `
      -BinaryPath "C:\Program Files\VergeDocs\ScanRelay\vergedocs-scan-relay.exe" `
      -ConfigPath "C:\ProgramData\VergeDocs\ScanRelay\relay.json" `
      -AllowedSubnet "192.168.1.0/24"

.EXAMPLE
    .\install-service.ps1 -Action Status

.EXAMPLE
    .\install-service.ps1 -Action Uninstall

.NOTES
    Copyright (c) 2026 VergeDocs. All rights reserved.
    https://vergedocs.com/tools/scan-relay/
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [ValidateSet("Install", "Uninstall", "Status", "Restart")]
    [string]$Action = "Install",

    [Parameter(Mandatory = $false)]
    [string]$ServiceName = "VergeDocsScanRelay",

    [Parameter(Mandatory = $false)]
    [string]$DisplayName = "VergeDocs Scan Relay",

    [Parameter(Mandatory = $false)]
    [string]$BinaryPath = "C:\Program Files\VergeDocs\ScanRelay\vergedocs-scan-relay.exe",

    [Parameter(Mandatory = $false)]
    [string]$ConfigPath = "C:\ProgramData\VergeDocs\ScanRelay\relay.json",

    [Parameter(Mandatory = $false)]
    [string]$WinSWPath = "",

    [Parameter(Mandatory = $false)]
    [string]$SmtpHost = "0.0.0.0",

    [Parameter(Mandatory = $false)]
    [ValidateRange(1, 65535)]
    [int]$SmtpPort = 2525,

    [Parameter(Mandatory = $false)]
    [string]$AdminHost = "127.0.0.1",

    [Parameter(Mandatory = $false)]
    [ValidateRange(1, 65535)]
    [int]$AdminPort = 8090,

    [Parameter(Mandatory = $false)]
    [string]$ServiceAccount = "NT AUTHORITY\LocalService",

    [Parameter(Mandatory = $false)]
    [string]$AllowedSubnet = "LocalSubnet",

    [Parameter(Mandatory = $false)]
    [switch]$SkipFirewall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$FirewallRuleName = "VergeDocs Scan Relay (LAN SMTP TCP $SmtpPort)"

function Assert-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Administrator privileges are required. Re-run PowerShell as Administrator."
    }
}

function Escape-XmlText {
    param([string]$Value)
    return [System.Security.SecurityElement]::Escape($Value)
}

function Set-HardenedConfigAcl {
    param(
        [string]$DirectoryPath,
        [string]$AccountName
    )
    if (-not (Test-Path -LiteralPath $DirectoryPath)) {
        New-Item -ItemType Directory -Path $DirectoryPath -Force | Out-Null
    }
    # Remove inherited broad user access; allow only SYSTEM, Administrators, and the service account
    & icacls.exe $DirectoryPath /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F" "${AccountName}:(OI)(CI)M" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to apply hardened ACLs to $DirectoryPath (icacls exit code $LASTEXITCODE)."
    }
}

function New-WinSWDescriptor {
    param(
        [string]$XmlPath,
        [string]$SvcName,
        [string]$SvcDisplayName,
        [string]$ExePath,
        [string]$CfgPath,
        [string]$BindHost,
        [int]$BindPort,
        [string]$UiHost,
        [int]$UiPort,
        [string]$LogDir
    )
    $argsStr = "serve --config `"$CfgPath`" --smtp-host $BindHost --smtp-port $BindPort --admin-host $UiHost --admin-port $UiPort"
    $xml = @"
<service>
  <id>$(Escape-XmlText $SvcName)</id>
  <name>$(Escape-XmlText $SvcDisplayName)</name>
  <description>Local LAN SMTP-to-Microsoft 365 Graph OAuth 2.0 copier relay (zero cloud hop, up to 150 MB).</description>
  <executable>$(Escape-XmlText $ExePath)</executable>
  <arguments>$(Escape-XmlText $argsStr)</arguments>
  <startmode>Automatic</startmode>
  <stoptimeout>15 sec</stoptimeout>
  <onfailure action="restart" delay="5 sec" />
  <onfailure action="restart" delay="15 sec" />
  <onfailure action="restart" delay="60 sec" />
  <resetfailure>1 day</resetfailure>
  <logpath>$(Escape-XmlText $LogDir)</logpath>
  <log mode="roll-by-size">
    <sizeThreshold>10240</sizeThreshold>
    <keepFiles>5</keepFiles>
  </log>
</service>
"@
    Set-Content -LiteralPath $XmlPath -Value $xml -Encoding UTF8
}

function Invoke-ScChecked {
    param([string[]]$Arguments)
    $output = & sc.exe @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "sc.exe $($Arguments -join ' ') failed (exit $LASTEXITCODE): $output"
    }
    return $output
}

function Install-ScanRelayService {
    Assert-Administrator

    if (-not (Test-Path -LiteralPath $BinaryPath)) {
        throw "Scan Relay binary not found at '$BinaryPath'. Deploy vergedocs-scan-relay.exe first or pass -BinaryPath."
    }

    $configDir = Split-Path -Path $ConfigPath -Parent
    $logDir = Join-Path $configDir "logs"
    if (-not (Test-Path -LiteralPath $logDir)) {
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    }

    if (-not (Test-Path -LiteralPath $ConfigPath)) {
        Write-Host "Initializing starter config at $ConfigPath..."
        & $BinaryPath init-config --output $ConfigPath
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to initialize starter config at $ConfigPath."
        }
    }

    Set-HardenedConfigAcl -DirectoryPath $configDir -AccountName $ServiceAccount

    $existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($null -ne $existing) {
        Write-Host "Stopping existing service '$ServiceName'..."
        if ($existing.Status -ne "Stopped") {
            Stop-Service -Name $ServiceName -Force
            $existing.WaitForStatus("Stopped", [TimeSpan]::FromSeconds(15))
        }
        Invoke-ScChecked -Arguments @("delete", $ServiceName) | Out-Null
        Start-Sleep -Seconds 2
    }

    if (-not [string]::IsNullOrWhiteSpace($WinSWPath)) {
        if (-not (Test-Path -LiteralPath $WinSWPath)) {
            throw "WinSW executable not found at '$WinSWPath'."
        }
        $svcDir = Split-Path -Path $WinSWPath -Parent
        $hostExe = Join-Path $svcDir "$ServiceName.exe"
        $hostXml = Join-Path $svcDir "$ServiceName.xml"
        if ($WinSWPath -ne $hostExe) {
            Copy-Item -LiteralPath $WinSWPath -Destination $hostExe -Force
        }
        New-WinSWDescriptor -XmlPath $hostXml -SvcName $ServiceName -SvcDisplayName $DisplayName `
            -ExePath $BinaryPath -CfgPath $ConfigPath -BindHost $SmtpHost -BindPort $SmtpPort `
            -UiHost $AdminHost -UiPort $AdminPort -LogDir $logDir

        Write-Host "Registering native Windows Service via signed WinSW host ($hostExe)..."
        & $hostExe install
        if ($LASTEXITCODE -ne 0) {
            throw "WinSW service installation failed with exit code $LASTEXITCODE."
        }
        Invoke-ScChecked -Arguments @("config", $ServiceName, "obj=", $ServiceAccount) | Out-Null
    } else {
        $binCommand = "`"$BinaryPath`" serve --config `"$ConfigPath`" --smtp-host $SmtpHost --smtp-port $SmtpPort --admin-host $AdminHost --admin-port $AdminPort"
        Write-Host "Registering native Windows Service via sc.exe ($ServiceName)..."
        Invoke-ScChecked -Arguments @(
            "create", $ServiceName,
            "binPath=", $binCommand,
            "DisplayName=", $DisplayName,
            "start=", "auto",
            "obj=", $ServiceAccount
        ) | Out-Null
    }

    Invoke-ScChecked -Arguments @(
        "description", $ServiceName,
        "VergeDocs Scan Relay: local LAN SMTP-to-Microsoft 365 Graph OAuth 2.0 copier relay (zero cloud hop, up to 150 MB)."
    ) | Out-Null

    # Configure automatic crash recovery: restart after 5s, 15s, 60s; reset failure counter daily
    Invoke-ScChecked -Arguments @(
        "failure", $ServiceName,
        "reset=", "86400",
        "actions=", "restart/5000/restart/15000/restart/60000"
    ) | Out-Null
    Invoke-ScChecked -Arguments @("failureflag", $ServiceName, "1") | Out-Null

    if (-not $SkipFirewall) {
        Write-Host "Configuring Windows Defender Firewall rule '$FirewallRuleName' (Private profile, RemoteAddress=$AllowedSubnet)..."
        Remove-NetFirewallRule -DisplayName $FirewallRuleName -ErrorAction SilentlyContinue
        New-NetFirewallRule `
            -DisplayName $FirewallRuleName `
            -Direction Inbound `
            -Action Allow `
            -Protocol TCP `
            -LocalPort $SmtpPort `
            -RemoteAddress $AllowedSubnet `
            -Profile Private,Domain `
            -Description "Allow office copiers/MFPs on the local LAN to reach VergeDocs Scan Relay." | Out-Null
    }

    Write-Host "Starting service '$ServiceName'..."
    Start-Service -Name $ServiceName
    Write-Host "VergeDocs Scan Relay service installed and started."
    Write-Host "  SMTP Listener : ${SmtpHost}:${SmtpPort}"
    Write-Host "  Admin Console : http://${AdminHost}:${AdminPort}/"
    Write-Host "  Health Check  : http://${AdminHost}:${AdminPort}/api/health"
}

function Uninstall-ScanRelayService {
    Assert-Administrator

    $existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($null -ne $existing) {
        if ($existing.Status -ne "Stopped") {
            Stop-Service -Name $ServiceName -Force
            $existing.WaitForStatus("Stopped", [TimeSpan]::FromSeconds(15))
        }
        Invoke-ScChecked -Arguments @("delete", $ServiceName) | Out-Null
        Write-Host "Removed Windows Service '$ServiceName'."
    } else {
        Write-Host "Service '$ServiceName' is not installed."
    }

    if (-not $SkipFirewall) {
        Remove-NetFirewallRule -DisplayName $FirewallRuleName -ErrorAction SilentlyContinue
        Write-Host "Removed firewall rule '$FirewallRuleName' (if present)."
    }
}

function Show-ScanRelayStatus {
    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($null -eq $svc) {
        Write-Host "Service '$ServiceName' is NOT installed."
        return
    }
    $svc | Format-Table Name, Status, StartType, DisplayName -AutoSize
    try {
        $health = Invoke-RestMethod -Uri "http://${AdminHost}:${AdminPort}/api/health" -TimeoutSec 3
        Write-Host "Health endpoint (/api/health):"
        $health | ConvertTo-Json -Depth 4
    } catch {
        Write-Warning "Could not reach http://${AdminHost}:${AdminPort}/api/health: $($_.Exception.Message)"
    }
}

switch ($Action) {
    "Install"   { Install-ScanRelayService }
    "Uninstall" { Uninstall-ScanRelayService }
    "Status"    { Show-ScanRelayStatus }
    "Restart"   {
        Assert-Administrator
        Restart-Service -Name $ServiceName -Force
        Show-ScanRelayStatus
    }
}
