"""Automated syntax & read-only safety tests for Diagnose-M365CopierSmtp.ps1.

Validates:
  1. Zero PowerShell parse errors via
     `[System.Management.Automation.Language.Parser]::ParseFile(...)`.
  2. Zero destructive/mutating PowerShell cmdlets (`Set-`, `Remove-`, `Disable-`,
     `Enable-`, `Clear-`, `Stop-`, `Restart-`, `Uninstall-`, `Invoke-Expression`, `iex`)
     across the full AST `CommandAst` tree AND static regex audit.
  3. Presence of all required diagnostic checks (smtp.office365.com:587, MX Direct Send,
     SPF/MX/DKIM/DMARC, optional Exchange Online SmtpClientAuthenticationDisabled,
     535 5.7.139 classifier, and Direct Send / HVE / Graph OAuth2 remediation matrix).

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/scan-relay/)
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

EXAMPLE_DIR = Path(__file__).resolve().parent
PS_SCRIPT = EXAMPLE_DIR / "Diagnose-M365CopierSmtp.ps1"

FORBIDDEN_CMDLET_PREFIXES = (
    "set-",
    "remove-",
    "disable-",
    "enable-",
    "clear-",
    "stop-",
    "restart-",
    "uninstall-",
    "invoke-expression",
    "iex",
)


def _find_powershell() -> str | None:
    for candidate in ("powershell", "pwsh"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def test_powershell_ast_parse_zero_errors_and_zero_destructive_cmdlets() -> None:
    """Parse script with official PowerShell Language Parser and audit every CommandAst."""
    ps_exe = _find_powershell()
    assert ps_exe is not None, "Neither 'powershell' nor 'pwsh' found on PATH"

    ps_audit = r"""
    param([string]$ScriptPath)
    $tokens = $null
    $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($ScriptPath, [ref]$tokens, [ref]$errors)
    $cmds = @()
    $cmdAsts = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.CommandAst] }, $true)
    foreach ($c in $cmdAsts) {
        $name = $c.GetCommandName()
        if ($name) { $cmds += $name }
    }
    $errList = @()
    foreach ($e in $errors) {
        $errList += "$($e.Extent.StartLineNumber): $($e.Message)"
    }
    [PSCustomObject]@{
        error_count = $errors.Count
        errors      = $errList
        commands    = ($cmds | Select-Object -Unique)
    } | ConvertTo-Json -Depth 4
    """

    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-Command", f"& {{ {ps_audit} }} -ScriptPath '{PS_SCRIPT}'"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"PowerShell parser invocation failed: {proc.stderr}"

    parsed = json.loads(proc.stdout)
    assert parsed["error_count"] == 0, f"PowerShell syntax errors: {parsed['errors']}"

    commands = parsed.get("commands") or []
    if isinstance(commands, str):
        commands = [commands]
    assert len(commands) > 0, "Expected AST to contain diagnostic cmdlets"

    destructive = [
        cmd
        for cmd in commands
        if any(cmd.lower().startswith(prefix) for prefix in FORBIDDEN_CMDLET_PREFIXES)
    ]
    assert destructive == [], f"Destructive/mutating cmdlets are forbidden in read-only script: {destructive}"


def test_static_text_has_no_destructive_cmdlets_and_covers_all_requirements() -> None:
    """Static verification of read-only safety and diagnostic coverage."""
    source = PS_SCRIPT.read_text(encoding="utf-8")

    # Ensure zero accidental destructive cmdlet calls anywhere in code lines
    code_lines = [ln for ln in source.splitlines() if not ln.lstrip().startswith("#")]
    code_body = "\n".join(code_lines)
    forbidden_rx = re.compile(r"\b(?:Set|Remove|Disable|Enable|Clear|Stop|Restart|Uninstall)-[A-Za-z0-9]+\b")
    assert forbidden_rx.findall(code_body) == [], "Found mutating PowerShell cmdlet in script body"

    # Verify required diagnostic coverage
    for token in (
        "smtp.office365.com",
        "587",
        "STARTTLS",
        "SslStream",
        "Resolve-DnsName",
        "v=spf1",
        "_domainkey",
        "_dmarc",
        "Get-TransportConfig",
        "Get-CASMailbox",
        "SmtpClientAuthenticationDisabled",
        "535 5.7.139",
        "Direct Send",
        "Entra HVE",
        "Graph OAuth 2.0",
        "https://vergedocs.com/tools/scan-relay/",
    ):
        assert token in source, f"Missing expected diagnostic element: {token}"


def test_script_requires_domain_or_email_cleanly() -> None:
    """Running without -SenderDomain or -SenderEmail exits non-zero with a helpful message (no network)."""
    ps_exe = _find_powershell()
    assert ps_exe is not None

    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS_SCRIPT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    combined = (proc.stdout + proc.stderr).lower()
    assert "senderdomain" in combined or "senderemail" in combined
