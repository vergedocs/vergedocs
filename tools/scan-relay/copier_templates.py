"""VergeDocs Scan Relay — Built-in Office Copier & MFP Configuration Template Generator.

Generates vendor-specific LAN Scan-to-Email SMTP configuration templates for:
    - Ricoh
    - Canon
    - Brother
    - HP
    - Xerox
    - Konica Minolta
    - Kyocera

All templates point the copier's local SMTP client to the on-premises
VergeDocs Scan Relay listener so Microsoft 365 Graph OAuth 2.0 handles
Exchange Online delivery without SMTP Basic Auth (535 5.7.139).

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class _VendorSpec:
    id: str
    display_name: str
    admin_console: str
    navigation_path: str
    auth_mode_ip_only: str
    auth_mode_local_auth: str
    tls_setting_label: str
    tls_recommended_value: str
    notes: str
    steps: tuple[str, ...]


_VENDOR_SPECS: dict[str, _VendorSpec] = {
    "ricoh": _VendorSpec(
        id="ricoh",
        display_name="Ricoh",
        admin_console="Web Image Monitor",
        navigation_path="Device Management -> Configuration -> E-mail",
        auth_mode_ip_only="SMTP Authentication: Off",
        auth_mode_local_auth="SMTP Authentication: On (PLAIN / LOGIN)",
        tls_setting_label="SMTP Connection Security / SSL",
        tls_recommended_value="Off (Local LAN Relay handles TLS to Microsoft 365)",
        notes="Set Reception Protocol to Off if Scan-to-Email only; add this server's LAN IP under SMTP Server Name.",
        steps=(
            "Open the copier's Web Image Monitor in a browser and sign in as Administrator.",
            "Navigate to Device Management -> Configuration -> E-mail.",
            "Set SMTP Server Name to the VergeDocs Scan Relay LAN IP and SMTP Port No. to the configured port.",
            "Set Use Secure Connection (SSL) to Off for the local LAN hop.",
            "Configure SMTP Authentication according to your relay settings, then click OK.",
            "Send a test scan from Scanner -> E-mail to verify Graph delivery.",
        ),
    ),
    "canon": _VendorSpec(
        id="canon",
        display_name="Canon",
        admin_console="imageRUNNER ADVANCE Remote UI",
        navigation_path="Settings/Registration -> Function Settings -> Send -> E-Mail/I-Fax Settings -> Communication Settings",
        auth_mode_ip_only="SMTP Authentication (SMTP AUTH): Unchecked",
        auth_mode_local_auth="SMTP Authentication (SMTP AUTH): Checked",
        tls_setting_label="Allow TLS (SMTP TX)",
        tls_recommended_value="Off (or Optional without Require TLS)",
        notes="Confirm E-Mail Address matches your Microsoft 365 Default Sender UPN or enable Force Default Sender in Scan Relay.",
        steps=(
            "Open the Canon Remote UI and log in with System Manager credentials.",
            "Go to Settings/Registration -> Function Settings -> Send -> E-Mail/I-Fax Settings.",
            "Enter the VergeDocs Scan Relay LAN IP in SMTP Server and update the SMTP TX port.",
            "Leave POP Authentication Before Sending unchecked and set TLS for SMTP TX to Off.",
            "Set SMTP Authentication per your relay policy and save changes.",
            "Restart network settings if prompted and run a Scan and Send test.",
        ),
    ),
    "brother": _VendorSpec(
        id="brother",
        display_name="Brother",
        admin_console="Web Based Management",
        navigation_path="Network -> Protocol -> SMTP / Scan to E-mail Server",
        auth_mode_ip_only="Server Authentication Method: None",
        auth_mode_local_auth="Server Authentication Method: SMTP-AUTH",
        tls_setting_label="SSL/TLS",
        tls_recommended_value="None (Plain local LAN hop to VergeDocs Scan Relay)",
        notes="Under Scan -> Scan to E-mail Server, verify the Device E-mail Address and Port match your Scan Relay config.",
        steps=(
            "Open Brother Web Based Management using the device's IP address.",
            "Click Network -> Protocol -> Advanced Settings -> SMTP (or Scan to E-mail Server).",
            "Enter the VergeDocs Scan Relay LAN IP as Server Address and set the custom SMTP Port.",
            "Set SSL/TLS to None for the internal LAN connection to the relay.",
            "Select None or SMTP-AUTH matching your Scan Relay configuration and click Submit.",
            "Click Test E-mail Send/Receive Configuration to confirm delivery.",
        ),
    ),
    "hp": _VendorSpec(
        id="hp",
        display_name="HP",
        admin_console="HP Embedded Web Server (EWS)",
        navigation_path="Scan/Digital Send -> E-mail Setup -> Outgoing E-mail Profiles",
        auth_mode_ip_only="Server does not require authentication",
        auth_mode_local_auth="Server requires authentication (Use custom credentials)",
        tls_setting_label="Always use secure connection (SSL/TLS)",
        tls_recommended_value="Unchecked (Local LAN hop; Microsoft Graph uses HTTPS TLS 1.2+)",
        notes="On HP FutureSmart MFPs, edit the default Outgoing E-mail Profile under Scan/Digital Send.",
        steps=(
            "Open HP Embedded Web Server (EWS) and sign in as Administrator.",
            "Navigate to Scan/Digital Send -> E-mail Setup -> Outgoing E-mail Profiles.",
            "Edit or create a profile with SMTP Server set to the VergeDocs Scan Relay LAN IP and Port.",
            "Uncheck 'Always use secure connection (SSL/TLS)' for the local LAN relay leg.",
            "Configure SMTP authentication and Default From Address, then click Save and Test.",
        ),
    ),
    "xerox": _VendorSpec(
        id="xerox",
        display_name="Xerox",
        admin_console="CentreWare / Embedded Web Server",
        navigation_path="Properties -> Connectivity -> Setup -> SMTP",
        auth_mode_ip_only="SMTP Authentication: None",
        auth_mode_local_auth="SMTP Authentication: Device / System Credentials (PLAIN/LOGIN)",
        tls_setting_label="Connection Encryption",
        tls_recommended_value="No Encryption (Local LAN Relay)",
        notes="On AltaLink/VersaLink devices, also check Properties -> Apps -> Email -> Setup -> From Field.",
        steps=(
            "Sign in as Admin on the Xerox Embedded Web Server / CentreWare Internet Services.",
            "Go to Properties -> Connectivity -> Setup -> SMTP (Required Information).",
            "Set SMTP Server Address (IPv4) to the VergeDocs Scan Relay LAN IP and Port to the relay port.",
            "Set Connection Encryption to No Encryption for local LAN delivery.",
            "Set Authentication mode and Device Email Address, then click Apply.",
            "Run a Scan to Email test job from the MFP touch panel.",
        ),
    ),
    "konica_minolta": _VendorSpec(
        id="konica_minolta",
        display_name="Konica Minolta",
        admin_console="bizhub Web Connection",
        navigation_path="Network -> E-mail Setting -> E-mail TX (SMTP)",
        auth_mode_ip_only="SMTP Authentication: OFF",
        auth_mode_local_auth="SMTP Authentication: ON",
        tls_setting_label="SSL/TLS Setting",
        tls_recommended_value="None (Disable STARTTLS on local LAN relay)",
        notes="Ensure Scan to E-mail TX is ON and Administrator E-mail Address is populated under System Settings.",
        steps=(
            "Open bizhub Web Connection and switch to Administrator Mode.",
            "Navigate to Network -> E-mail Setting -> E-mail TX (SMTP).",
            "Set E-mail TX (SMTP) to ON and enter the VergeDocs Scan Relay LAN IP and Port Number.",
            "Set SSL/TLS Setting to None for the local LAN connection.",
            "Configure SMTP Authentication and Connection Timeout (60s recommended), then click OK.",
        ),
    ),
    "kyocera": _VendorSpec(
        id="kyocera",
        display_name="Kyocera",
        admin_console="Command Center RX",
        navigation_path="Function Settings -> E-mail -> SMTP",
        auth_mode_ip_only="Authentication Protocol: Off",
        auth_mode_local_auth="Authentication Protocol: On (SMTP Auth)",
        tls_setting_label="SMTP Security",
        tls_recommended_value="Off (Local LAN Relay)",
        notes="Set Sender Address under Function Settings -> E-mail to match your Microsoft 365 mailbox UPN.",
        steps=(
            "Log in to Kyocera Command Center RX as Admin.",
            "Open Function Settings -> E-mail -> SMTP Settings.",
            "Set SMTP Protocol to On, SMTP Server Name to the VergeDocs Scan Relay LAN IP, and enter the Port.",
            "Set SMTP Security (SSL/TLS / STARTTLS) to Off for the LAN hop.",
            "Set Authentication Protocol and Sender Address, click Submit, and press Test.",
        ),
    ),
}

_VENDOR_ALIASES: dict[str, str] = {
    "ricoh": "ricoh",
    "canon": "canon",
    "brother": "brother",
    "hp": "hp",
    "hewlett-packard": "hp",
    "hewlett_packard": "hp",
    "xerox": "xerox",
    "konica_minolta": "konica_minolta",
    "konica-minolta": "konica_minolta",
    "konicaminolta": "konica_minolta",
    "konica": "konica_minolta",
    "km": "konica_minolta",
    "kyocera": "kyocera",
}

SUPPORTED_VENDORS: tuple[str, ...] = tuple(_VENDOR_SPECS.keys())


def normalize_vendor_id(vendor: str) -> str:
    key = (vendor or "").strip().lower().replace(" ", "_")
    resolved = _VENDOR_ALIASES.get(key)
    if resolved is None:
        raise ValueError(
            f"Unsupported copier vendor {vendor!r}. Supported: {', '.join(SUPPORTED_VENDORS)}."
        )
    return resolved


def generate_copier_template(
    vendor: str,
    *,
    relay_host: str = "192.168.1.50",
    smtp_port: int = 2525,
    sender_address: str = "scans@yourdomain.com",
    auth_enabled: bool = False,
    auth_username: str = "",
    max_message_mb: int = 35,
) -> dict[str, Any]:
    """Generate a ready-to-apply SMTP configuration template for an office copier/MFP."""
    vid = normalize_vendor_id(vendor)
    spec = _VENDOR_SPECS[vid]
    host = (relay_host or "127.0.0.1").strip()
    port = int(smtp_port)
    sender = (sender_address or "scans@yourdomain.com").strip()
    auth_label = spec.auth_mode_local_auth if auth_enabled else spec.auth_mode_ip_only
    user_val = auth_username.strip() if auth_enabled and auth_username.strip() else "(Not required — IP allowlist)"

    fields = [
        {"setting": "SMTP Server / Hostname", "value": host, "note": "LAN IP of host running VergeDocs Scan Relay"},
        {"setting": "SMTP Port", "value": str(port), "note": "Matches smtp.port in relay.json"},
        {"setting": spec.tls_setting_label, "value": spec.tls_recommended_value, "note": "Outbound Graph hop is always TLS 1.2+"},
        {"setting": "Authentication Mode", "value": auth_label, "note": "Configure under Copier Allowlist tab"},
        {"setting": "SMTP Username", "value": user_val, "note": "Only used when local SMTP AUTH is enabled"},
        {"setting": "Sender / From Email", "value": sender, "note": "Microsoft 365 mailbox with Mail.Send permission"},
        {"setting": "Max E-mail / Attachment Size", "value": f"{max_message_mb} MB", "note": "Attachments >3 MB auto-chunk via Graph"},
    ]

    txt_lines = [
        f"=== VergeDocs Scan Relay — {spec.display_name} Configuration Template ===",
        f"Admin Portal : {spec.admin_console}",
        f"Menu Path    : {spec.navigation_path}",
        "",
    ]
    for f in fields:
        txt_lines.append(f"{f['setting']:<30}: {f['value']}")
    txt_lines.append("")
    txt_lines.append("Setup Steps:")
    for idx, step in enumerate(spec.steps, start=1):
        txt_lines.append(f"  {idx}. {step}")
    txt_lines.append("")
    txt_lines.append(f"Notes: {spec.notes}")

    return {
        "vendor": spec.id,
        "display_name": spec.display_name,
        "admin_console": spec.admin_console,
        "navigation_path": spec.navigation_path,
        "relay_host": host,
        "smtp_port": port,
        "sender_address": sender,
        "auth_enabled": bool(auth_enabled),
        "fields": fields,
        "steps": list(spec.steps),
        "notes": spec.notes,
        "text_template": "\n".join(txt_lines),
    }


def generate_all_copier_templates(
    *,
    relay_host: str = "192.168.1.50",
    smtp_port: int = 2525,
    sender_address: str = "scans@yourdomain.com",
    auth_enabled: bool = False,
    auth_username: str = "",
    max_message_mb: int = 35,
) -> list[dict[str, Any]]:
    """Generate configuration templates for all 7 supported copier/MFP brands."""
    return [
        generate_copier_template(
            vid,
            relay_host=relay_host,
            smtp_port=smtp_port,
            sender_address=sender_address,
            auth_enabled=auth_enabled,
            auth_username=auth_username,
            max_message_mb=max_message_mb,
        )
        for vid in SUPPORTED_VENDORS
    ]
