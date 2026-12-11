"""VergeDocs Scan Relay — Local Web Admin & Setup Dashboard.

Zero-dependency, zero-CDN local administration console on 127.0.0.1:8090.
Styled with the VergeDocs Deep Sovereign Pine & Brushed Silver palette:
    - Deep Sovereign Pine : #081B14
    - Deep Cypress        : #103226
    - Forest Steel        : #2E5A44
    - Emerald Signal      : #34D399
    - Brushed Silver      : #D4DCE0
    - Mineral White       : #F6F8F7

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import datetime as _dt
import hmac
import json
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from config import evaluate_secret_expiries
from copier_templates import generate_all_copier_templates, generate_copier_template
from dlq import DeadLetterQueue
from graph_sender import (
    GraphConfig,
    GraphMailSender,
    GraphSenderError,
    HttpTransport,
    RelayMessage,
    ScanAttachment,
    TenantRoute,
    dispatch_expiry_webhook,
    normalize_domain,
)
from license_gate import PURCHASE_URL, SUPPORT_EMAIL, TIERS
from smtp_relay import SmtpRelayServer


APP_VERSION = "1.0.0"
MAX_API_BODY_BYTES = 64 * 1024

# Minimal valid single-page PDF generated strictly in memory for the "Send Test Scan" button.
TEST_SCAN_PDF_BYTES = (
    b"%PDF-1.4\n"
    b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
    b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
    b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
    b"/Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
    b"4 0 obj << /Length 76 >> stream\n"
    b"BT /F1 16 Tf 72 720 Td (VergeDocs Scan Relay - Test Scan Verified) Tj ET\n"
    b"endstream endobj\n"
    b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
    b"xref\n0 6\n0000000000 65535 f \n"
    b"0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
    b"0000000241 00000 n \n0000000368 00000 n \n"
    b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n438\n%%EOF\n"
)


DASHBOARD_HTML = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="vergedocs-csrf" content="__VERGEDOCS_CSRF_TOKEN__" />
<title>VergeDocs Scan Relay — Local Admin</title>
<style>
  :root {{
    --pine: #081B14;
    --cypress: #103226;
    --steel: #2E5A44;
    --emerald: #34D399;
    --silver: #D4DCE0;
    --mineral: #F6F8F7;
    --ink: #0B1F17;
    --muted: #4B6359;
    --white: #FFFFFF;
    --danger: #DC2626;
    --warn: #D97706;
    --radius: 10px;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--mineral);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }}
  header {{
    background: var(--pine);
    color: var(--white);
    border-bottom: 1px solid var(--steel);
  }}
  .header-inner {{
    max-width: 1080px;
    margin: 0 auto;
    padding: 18px 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .brand-mark {{
    width: 34px;
    height: 34px;
    border-radius: 8px;
    background: var(--cypress);
    border: 1px solid var(--steel);
    display: grid;
    place-items: center;
    font-weight: 700;
    color: var(--emerald);
    letter-spacing: -0.03em;
    font-size: 14px;
  }}
  .brand-title {{
    font-size: 16px;
    font-weight: 650;
    letter-spacing: -0.01em;
  }}
  .brand-sub {{
    font-size: 12px;
    color: var(--silver);
  }}
  .header-pills {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }}
  .pill {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 6px 12px;
    border-radius: 999px;
    background: var(--cypress);
    border: 1px solid var(--steel);
    font-size: 12px;
    color: var(--silver);
  }}
  .dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--emerald);
    display: inline-block;
  }}
  .container {{
    max-width: 1080px;
    margin: 0 auto;
    padding: 24px;
  }}
  .banner {{
    background: var(--cypress);
    color: var(--white);
    border: 1px solid var(--steel);
    border-radius: var(--radius);
    padding: 14px 18px;
    margin-bottom: 20px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    flex-wrap: wrap;
  }}
  .banner-text {{
    font-size: 13.5px;
    color: var(--silver);
  }}
  .banner-text strong {{
    color: var(--white);
  }}
  .banner-warn {{
    background: #FFFBEB;
    color: #92400E;
    border: 1px solid #F59E0B;
  }}
  .banner-warn .banner-text {{
    color: #92400E;
  }}
  .banner-warn .banner-text strong {{
    color: #78350F;
  }}
  .banner-danger {{
    background: #FEF2F2;
    color: #991B1B;
    border: 1px solid #DC2626;
  }}
  .banner-danger .banner-text {{
    color: #991B1B;
  }}
  .banner-danger .banner-text strong {{
    color: #7F1D1D;
  }}
  .tabs {{
    display: inline-flex;
    background: var(--white);
    border: 1px solid var(--silver);
    border-radius: var(--radius);
    padding: 4px;
    gap: 4px;
    margin-bottom: 22px;
    flex-wrap: wrap;
  }}
  .tab-btn {{
    border: none;
    background: transparent;
    color: var(--muted);
    padding: 8px 16px;
    border-radius: 7px;
    font-size: 13.5px;
    font-weight: 550;
    cursor: pointer;
    transition: background 0.15s, color 0.15s;
  }}
  .tab-btn.active {{
    background: var(--pine);
    color: var(--white);
  }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 14px;
    margin-bottom: 20px;
  }}
  .card {{
    background: var(--white);
    border: 1px solid var(--silver);
    border-radius: var(--radius);
    padding: 20px;
    margin-bottom: 18px;
  }}
  .kpi-label {{
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 6px;
  }}
  .kpi-value {{
    font-size: 28px;
    font-weight: 700;
    color: var(--pine);
    letter-spacing: -0.02em;
  }}
  .kpi-meta {{
    font-size: 12px;
    color: var(--muted);
    margin-top: 4px;
  }}
  h2 {{
    margin: 0 0 6px;
    font-size: 16px;
    color: var(--pine);
  }}
  p.desc {{
    margin: 0 0 16px;
    font-size: 13.5px;
    color: var(--muted);
  }}
  .row {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 14px;
    margin-bottom: 14px;
  }}
  label {{
    display: block;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--pine);
    margin-bottom: 5px;
  }}
  input[type="text"], input[type="password"], input[type="email"], textarea {{
    width: 100%;
    padding: 9px 12px;
    border: 1px solid var(--silver);
    border-radius: 7px;
    font-size: 13.5px;
    font-family: inherit;
    color: var(--ink);
    background: var(--mineral);
  }}
  textarea {{
    min-height: 92px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12.5px;
  }}
  input:focus, textarea:focus {{
    outline: 2px solid var(--steel);
    border-color: var(--steel);
    background: var(--white);
  }}
  .checkbox-row {{
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 8px 0;
    font-size: 13.5px;
    color: var(--ink);
  }}
  .actions {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    margin-top: 14px;
  }}
  .btn {{
    padding: 9px 16px;
    border-radius: 7px;
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    border: 1px solid transparent;
  }}
  .btn-primary {{
    background: var(--pine);
    color: var(--white);
  }}
  .btn-primary:hover {{
    background: var(--cypress);
  }}
  .btn-secondary {{
    background: var(--white);
    color: var(--pine);
    border-color: var(--steel);
  }}
  .btn-secondary:hover {{
    background: var(--mineral);
  }}
  .btn-emerald {{
    background: var(--emerald);
    color: var(--pine);
  }}
  .status-msg {{
    margin-top: 12px;
    font-size: 13px;
    padding: 10px 12px;
    border-radius: 7px;
    display: none;
  }}
  .status-msg.ok {{
    display: block;
    background: #ECFDF5;
    border: 1px solid #A7F3D0;
    color: #065F46;
  }}
  .status-msg.err {{
    display: block;
    background: #FEF2F2;
    border: 1px solid #FECACA;
    color: #991B1B;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }}
  th, td {{
    text-align: left;
    padding: 10px 10px;
    border-bottom: 1px solid var(--silver);
  }}
  th {{
    font-size: 11.5px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }}
  .badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
  }}
  .badge-ok {{ background: #ECFDF5; color: #065F46; }}
  .badge-err {{ background: #FEF2F2; color: #991B1B; }}
  .badge-warn {{ background: #FFFBEB; color: #92400E; }}
  .steps {{
    list-style: none;
    padding: 0;
    margin: 0 0 18px;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 10px;
  }}
  .steps li {{
    background: var(--mineral);
    border: 1px solid var(--silver);
    border-radius: 8px;
    padding: 12px;
    font-size: 12.5px;
  }}
  .steps strong {{
    display: block;
    color: var(--pine);
    margin-bottom: 4px;
  }}
  footer {{
    max-width: 1080px;
    margin: 12px auto 32px;
    padding: 0 24px;
    font-size: 12px;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
  }}
  footer a {{ color: var(--steel); text-decoration: none; }}
</style>
</head>
<body>
<header>
  <div class="header-inner">
    <div class="brand">
      <div class="brand-mark">VD</div>
      <div>
        <div class="brand-title">VergeDocs Scan Relay</div>
        <div class="brand-sub">On-Premises SMTP to Microsoft 365 Graph Bridge &bull; v{APP_VERSION}</div>
      </div>
    </div>
    <div class="header-pills">
      <span class="pill"><span class="dot"></span><span id="pill-smtp">Listening...</span></span>
      <span class="pill" id="pill-tier">Free Trial</span>
    </div>
  </div>
</header>

<main class="container">
  <div class="banner" id="license-banner">
    <div class="banner-text" id="license-banner-text">Loading license status...</div>
    <button class="btn btn-emerald" id="btn-manage-license" type="button">Manage License</button>
  </div>

  <div class="banner banner-warn" id="secret-expiry-banner" style="display:none;" role="alert">
    <div class="banner-text" id="secret-expiry-banner-text"></div>
    <button class="btn btn-secondary" id="btn-open-entra-expiry" type="button">Review Entra Secrets</button>
  </div>

  <nav class="tabs" role="tablist">
    <button class="tab-btn active" data-tab="overview" type="button">Overview</button>
    <button class="tab-btn" data-tab="copiers" type="button">Copier Allowlist</button>
    <button class="tab-btn" data-tab="templates" type="button">Copier Templates</button>
    <button class="tab-btn" data-tab="dlq" type="button">Dead-Letter Queue</button>
    <button class="tab-btn" data-tab="entra" type="button">Microsoft 365 Entra</button>
    <button class="tab-btn" data-tab="license" type="button">Offline License</button>
  </nav>

  <section id="panel-overview" class="panel active">
    <div class="kpi-grid">
      <div class="card">
        <div class="kpi-label">Delivered Scans</div>
        <div class="kpi-value" id="kpi-delivered">0</div>
        <div class="kpi-meta" id="kpi-attachments">0 attachments relayed</div>
      </div>
      <div class="card">
        <div class="kpi-label">Failed / Rejected</div>
        <div class="kpi-value" id="kpi-rejected">0</div>
        <div class="kpi-meta" id="kpi-rejected-detail">IP / Auth / Graph / License</div>
      </div>
      <div class="card">
        <div class="kpi-label">Active Copiers</div>
        <div class="kpi-value" id="kpi-copiers">0</div>
        <div class="kpi-meta" id="kpi-copier-cap">Session copier count</div>
      </div>
      <div class="card">
        <div class="kpi-label">Relay Uptime</div>
        <div class="kpi-value" id="kpi-uptime">0s</div>
        <div class="kpi-meta">Memory-only default &bull; Zero PII</div>
      </div>
    </div>

    <div class="card">
      <h2>Send Test Scan</h2>
      <p class="desc">Generates an in-memory PDF test scan and relays it through your Microsoft 365 Graph configuration without writing any file to disk.</p>
      <div class="row">
        <div>
          <label for="test-recipient">Recipient Email Address</label>
          <input id="test-recipient" type="email" placeholder="you@yourdomain.com" />
        </div>
      </div>
      <div class="actions">
        <button class="btn btn-primary" id="btn-send-test-scan" type="button">Send Test Scan</button>
        <button class="btn btn-secondary" id="btn-verify-oauth-overview" type="button">Verify OAuth Token</button>
      </div>
      <div id="test-scan-msg" class="status-msg"></div>
    </div>

    <div class="card">
      <h2>Live Zero-PII Delivery Log</h2>
      <p class="desc">Operational telemetry only. No recipient addresses, subjects, filenames, or scanned document bytes are logged or persisted to disk.</p>
      <table>
        <thead>
          <tr>
            <th>Time</th>
            <th>Copier IP</th>
            <th>Attachments</th>
            <th>Size (KB)</th>
            <th>Status</th>
            <th>Outcome</th>
          </tr>
        </thead>
        <tbody id="events-tbody">
          <tr><td colspan="6" style="color:var(--muted);">No scans relayed yet in this session.</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section id="panel-copiers" class="panel">
    <div class="card">
      <h2>Authorized Office Copiers &amp; MFPs</h2>
      <p class="desc">Only IPv4/IPv6 addresses or CIDR subnets listed below may connect to the local SMTP listener. Point Ricoh, Konica Minolta, Brother, HP, or Xerox devices to this server's LAN IP and port.</p>
      <div>
        <label for="allowlist-input">Allowed Copier IPs / CIDR Subnets (one per line)</label>
        <textarea id="allowlist-input" placeholder="127.0.0.1&#10;192.168.1.42&#10;192.168.1.0/24"></textarea>
      </div>
      <div class="row" style="margin-top:14px;">
        <div>
          <label for="smtp-auth-user">Optional Local SMTP Username</label>
          <input id="smtp-auth-user" type="text" placeholder="Leave blank for IP-only allowlist" />
        </div>
        <div>
          <label for="smtp-auth-pass">Optional Local SMTP Password</label>
          <input id="smtp-auth-pass" type="password" placeholder="Leave blank to keep unchanged" />
        </div>
      </div>
      <div class="actions">
        <button class="btn btn-primary" id="btn-save-allowlist" type="button">Save Copier Settings</button>
      </div>
      <div id="allowlist-msg" class="status-msg"></div>
    </div>
  </section>

  <section id="panel-templates" class="panel">
    <div class="card">
      <h2>Copier Configuration Template Generator</h2>
      <p class="desc">Generate ready-to-apply LAN SMTP settings for Ricoh, Canon, Brother, HP, Xerox, Konica Minolta, and Kyocera MFPs.</p>
      <div class="row">
        <div>
          <label for="tpl-vendor">Copier / MFP Brand</label>
          <select id="tpl-vendor" style="width:100%;padding:9px 12px;border:1px solid var(--silver);border-radius:7px;background:var(--mineral);font-size:13.5px;">
            <option value="ricoh">Ricoh (Web Image Monitor)</option>
            <option value="canon">Canon (imageRUNNER Remote UI)</option>
            <option value="brother">Brother (Web Based Management)</option>
            <option value="hp">HP (Embedded Web Server)</option>
            <option value="xerox">Xerox (CentreWare / EWS)</option>
            <option value="konica_minolta">Konica Minolta (bizhub Web Connection)</option>
            <option value="kyocera">Kyocera (Command Center RX)</option>
          </select>
        </div>
        <div>
          <label for="tpl-host">Relay LAN IP / Hostname</label>
          <input id="tpl-host" type="text" value="192.168.1.50" />
        </div>
      </div>
      <div class="actions">
        <button class="btn btn-primary" id="btn-load-template" type="button">Generate Template</button>
      </div>
      <pre id="tpl-output" style="margin-top:14px;background:var(--pine);color:var(--mineral);padding:14px;border-radius:8px;font-size:12px;overflow-x:auto;white-space:pre-wrap;">Select a copier brand and click Generate Template.</pre>
    </div>
  </section>

  <section id="panel-dlq" class="panel">
    <div class="card">
      <h2>Persistent Dead-Letter Queue (DLQ)</h2>
      <p class="desc">Failed Microsoft Graph deliveries queued for manual or API retry. Zero-PII inspection: only copier IP, timestamps, counts, and error codes are displayed.</p>
      <div class="actions" style="margin-bottom:14px;">
        <button class="btn btn-primary" id="btn-retry-all-dlq" type="button">Retry All Pending</button>
        <button class="btn btn-secondary" id="btn-refresh-dlq" type="button">Refresh Queue</button>
        <button class="btn btn-secondary" id="btn-purge-dlq" type="button">Purge Delivered</button>
      </div>
      <div id="dlq-msg" class="status-msg"></div>
      <table>
        <thead>
          <tr><th>ID</th><th>Copier IP</th><th>Attempts</th><th>Size (KB)</th><th>Status</th><th>Error</th><th>Action</th></tr>
        </thead>
        <tbody id="dlq-tbody">
          <tr><td colspan="7" style="color:var(--muted);">No queued failures in DLQ.</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section id="panel-entra" class="panel">
    <div class="card">
      <h2>Microsoft 365 Entra ID Setup (5 Minutes)</h2>
      <p class="desc">Replaces retired Exchange Online SMTP Basic Auth (<code>535 5.7.139</code>) and Direct Send (<code>550 5.7.68</code>) with OAuth 2.0 Client Credentials and RBAC-scoped Microsoft Graph <code>Mail.Send</code> + <code>Mail.ReadWrite</code> (for &gt;3 MB scans up to 150 MB).</p>
      <ol class="steps">
        <li><strong>1. Register App</strong>Entra Admin Center &rarr; App registrations &rarr; New registration (Single tenant).</li>
        <li><strong>2. Add Mail.Send + Mail.ReadWrite</strong>API permissions &rarr; Microsoft Graph &rarr; Application &rarr; <code>Mail.Send</code> &amp; <code>Mail.ReadWrite</code>.</li>
        <li><strong>3. Scope via Exchange RBAC</strong>Lock both roles strictly to your single scanner mailbox + run <code>Set-Mailbox -MaxSendSize 150MB</code>.</li>
        <li><strong>4. Save &amp; Track Expiry</strong>Paste Tenant ID, Client ID, Secret, Sender UPN, and Secret Expiration Date below.</li>
      </ol>
      <div class="row">
        <div>
          <label for="entra-tenant">Directory (Tenant) ID</label>
          <input id="entra-tenant" type="text" placeholder="00000000-0000-0000-0000-000000000000" />
        </div>
        <div>
          <label for="entra-client">Application (Client) ID</label>
          <input id="entra-client" type="text" placeholder="00000000-0000-0000-0000-000000000000" />
        </div>
      </div>
      <div class="row">
        <div>
          <label for="entra-secret">Client Secret Value</label>
          <input id="entra-secret" type="password" placeholder="Paste new secret (leave blank to keep stored secret)" />
        </div>
        <div>
          <label for="entra-sender">Default Sender Mailbox (UPN)</label>
          <input id="entra-sender" type="email" placeholder="scans@yourdomain.com" />
        </div>
      </div>
      <div class="row">
        <div>
          <label for="entra-secret-expires">Client Secret Expiration Date (30-Day Alert)</label>
          <input id="entra-secret-expires" type="text" placeholder="YYYY-MM-DD (e.g., 2027-06-30)" />
        </div>
        <div>
          <label for="entra-alert-webhook">Optional Expiry Alert Webhook (HTTPS Teams/Slack/PSA)</label>
          <input id="entra-alert-webhook" type="text" placeholder="https://hooks.example.com/..." />
        </div>
      </div>
      <label class="checkbox-row">
        <input id="entra-force-sender" type="checkbox" />
        Always send as Default Sender Mailbox (overrides copier <code>MAIL FROM</code>)
      </label>
      <label class="checkbox-row">
        <input id="entra-save-sent" type="checkbox" />
        Save relayed scans in the mailbox's Sent Items folder
      </label>
      <div class="actions">
        <button class="btn btn-primary" id="btn-save-graph" type="button">Save Entra Settings</button>
        <button class="btn btn-secondary" id="btn-test-graph-entra" type="button">Test Graph Token</button>
        <button class="btn btn-secondary" id="btn-check-expiry-webhook" type="button">Test Expiry Alert</button>
      </div>
      <div id="entra-msg" class="status-msg"></div>
    </div>

    <div class="card">
      <h2>Multi-Tenant Sender-Domain Routing (MSP)</h2>
      <p class="desc">Map client sender domains (e.g. <code>clienta.com</code>) to isolated Microsoft 365 tenants on one relay host. Each tenant gets its own isolated OAuth 2.0 token cache and 30-day secret-expiry monitoring.</p>
      <table>
        <thead>
          <tr><th>Sender Domain</th><th>Default Sender</th><th>Tenant ID</th><th>Secret Stored</th><th>Secret Expires</th></tr>
        </thead>
        <tbody id="tenants-tbody">
          <tr><td colspan="5" style="color:var(--muted);">No multi-tenant routes configured (using default tenant).</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section id="panel-license" class="panel">
    <div class="card">
      <h2>Offline Ed25519 License</h2>
      <p class="desc">One-time perpetual license verified 100% locally with Ed25519. Zero monthly relay fees and zero phone-home telemetry.</p>
      <table style="margin-bottom:16px;">
        <thead>
          <tr><th>Tier</th><th>Copier Capacity</th><th>One-Time Price</th></tr>
        </thead>
        <tbody>
          <tr><td>Single Site</td><td>Up to 3 copiers / MFPs</td><td>$99</td></tr>
          <tr><td>Office</td><td>Up to 15 copiers</td><td>$149</td></tr>
          <tr><td>Multi-Site</td><td>Up to 250 copiers</td><td>$290</td></tr>
          <tr><td>MSP Unlimited</td><td>Unlimited copiers</td><td>$625</td></tr>
        </tbody>
      </table>
      <div>
        <label for="license-key-input">License Key (<code>vd_relay_v1.&lt;payload&gt;.&lt;sig&gt;</code>)</label>
        <textarea id="license-key-input" placeholder="vd_relay_v1...."></textarea>
      </div>
      <div class="actions">
        <button class="btn btn-primary" id="btn-activate-license" type="button">Activate Offline License</button>
        <a class="btn btn-secondary" href="{PURCHASE_URL}" target="_blank" rel="noopener">Get License Key</a>
      </div>
      <div id="license-msg" class="status-msg"></div>
    </div>
  </section>
</main>

<footer>
  <span>&copy; 2026 VergeDocs &bull; Local On-Premises Scan Relay</span>
  <span><a href="{PURCHASE_URL}" target="_blank" rel="noopener">{PURCHASE_URL}</a> &bull; <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a></span>
</footer>

<script nonce="__VERGEDOCS_CSP_NONCE__">
let initialLoaded = false;
const CSRF_TOKEN = (document.querySelector('meta[name="vergedocs-csrf"]') || {{}}).content || '';

function esc(val) {{
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}}

function selectTab(name) {{
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.panel').forEach(p => p.classList.toggle('active', p.id === 'panel-' + name));
}}

function showMsg(id, ok, text) {{
  const el = document.getElementById(id);
  el.className = 'status-msg ' + (ok ? 'ok' : 'err');
  el.textContent = text;
}}

function formatUptime(sec) {{
  if (sec < 60) return sec + 's';
  const m = Math.floor(sec / 60);
  if (m < 60) return m + 'm ' + (sec % 60) + 's';
  const h = Math.floor(m / 60);
  return h + 'h ' + (m % 60) + 'm';
}}

function badgeClass(status) {{
  const s = String(status || '');
  if (s === 'delivered') return 'badge badge-ok';
  if (s.startsWith('rejected')) return 'badge badge-warn';
  return 'badge badge-err';
}}

async function refreshStatus() {{
  try {{
    const res = await fetch('/api/status', {{ cache: 'no-store' }});
    const data = await res.json();
    const s = data.stats;
    const lic = data.license;
    const smtp = data.smtp;
    const graph = data.graph;

    document.getElementById('pill-smtp').textContent = 'SMTP ' + smtp.host + ':' + smtp.port;
    document.getElementById('pill-tier').textContent = lic.tier_label;
    document.getElementById('license-banner-text').innerHTML =
      '<strong>' + esc(lic.tier_label) + ':</strong> ' + esc(lic.banner);

    const exp = data.secret_expiry || {{}};
    const expBanner = document.getElementById('secret-expiry-banner');
    if (exp && exp.warning) {{
      expBanner.style.display = 'flex';
      expBanner.className = 'banner ' + (exp.expired ? 'banner-danger' : 'banner-warn');
      document.getElementById('secret-expiry-banner-text').innerHTML =
        '<strong>' + (exp.expired ? 'Entra Secret Expired: ' : 'Entra Secret Expiring Soon: ') + '</strong>' + esc(exp.message || '');
    }} else {{
      expBanner.style.display = 'none';
    }}

    const tenantsTbody = document.getElementById('tenants-tbody');
    const tenantRoutes = (graph && graph.tenant_routes) || [];
    if (!tenantRoutes.length) {{
      tenantsTbody.innerHTML = '<tr><td colspan="5" style="color:var(--muted);">No multi-tenant routes configured (using default tenant).</td></tr>';
    }} else {{
      tenantsTbody.innerHTML = tenantRoutes.map(tr =>
        '<tr>' +
        '<td><code>' + esc(tr.sender_domain) + '</code></td>' +
        '<td>' + esc(tr.default_sender || '—') + '</td>' +
        '<td><code>' + esc(tr.tenant_id || '—') + '</code></td>' +
        '<td>' + (tr.has_client_secret ? '<span class="badge badge-ok">Stored</span>' : '<span class="badge badge-warn">Missing</span>') + '</td>' +
        '<td>' + esc(tr.secret_expires_at || 'Untracked') + '</td>' +
        '</tr>'
      ).join('');
    }}

    document.getElementById('kpi-delivered').textContent = s.total_delivered;
    document.getElementById('kpi-attachments').textContent = s.total_attachments + ' attachments (' + Math.round(s.total_bytes_relayed / 1024) + ' KB)';
    const rejected = s.total_failed + s.total_rejected_ip + s.total_rejected_auth + s.total_rejected_license + s.total_rejected_size;
    document.getElementById('kpi-rejected').textContent = rejected;
    document.getElementById('kpi-rejected-detail').textContent =
      'Failed ' + s.total_failed + ' • IP ' + s.total_rejected_ip + ' • Auth ' + s.total_rejected_auth + ' • Lic ' + s.total_rejected_license;
    document.getElementById('kpi-copiers').textContent = lic.active_copiers;
    document.getElementById('kpi-copier-cap').textContent =
      lic.max_copiers === null ? 'Unlimited copiers' : 'Cap: ' + lic.max_copiers + ' copier(s)';
    document.getElementById('kpi-uptime').textContent = formatUptime(s.uptime_seconds);

    const tbody = document.getElementById('events-tbody');
    if (!s.recent_events || s.recent_events.length === 0) {{
      tbody.innerHTML = '<tr><td colspan="6" style="color:var(--muted);">No scans relayed yet in this session.</td></tr>';
    }} else {{
      tbody.innerHTML = s.recent_events.map(ev =>
        '<tr>' +
        '<td>' + esc(ev.timestamp_utc) + '</td>' +
        '<td><code>' + esc(ev.copier_ip) + '</code></td>' +
        '<td>' + esc(ev.attachment_count) + '</td>' +
        '<td>' + esc(ev.payload_kb) + '</td>' +
        '<td><span class="' + badgeClass(ev.status) + '">' + esc(ev.status) + '</span></td>' +
        '<td>' + esc(ev.detail) + '</td>' +
        '</tr>'
      ).join('');
    }}

    if (!initialLoaded) {{
      initialLoaded = true;
      document.getElementById('allowlist-input').value = (smtp.allowed_ips || []).join('\\n');
      document.getElementById('smtp-auth-user').value = smtp.auth_username || '';
      document.getElementById('entra-tenant').value = graph.tenant_id || '';
      document.getElementById('entra-client').value = graph.client_id || '';
      document.getElementById('entra-sender').value = graph.default_sender || '';
      document.getElementById('entra-secret-expires').value = graph.secret_expires_at || '';
      document.getElementById('entra-alert-webhook').value = graph.alert_webhook_url || '';
      document.getElementById('entra-force-sender').checked = !!graph.force_default_sender;
      document.getElementById('entra-save-sent').checked = !!graph.save_to_sent_items;
      if (graph.default_sender && !document.getElementById('test-recipient').value) {{
        document.getElementById('test-recipient').value = graph.default_sender;
      }}
      if (graph.has_client_secret) {{
        document.getElementById('entra-secret').placeholder = 'Stored (leave blank to keep existing secret)';
      }}
    }}
  }} catch (e) {{
    console.error(e);
  }}
}}

async function postJson(url, payload) {{
  const res = await fetch(url, {{
    method: 'POST',
    headers: {{
      'Content-Type': 'application/json',
      'X-VergeDocs-CSRF': CSRF_TOKEN
    }},
    body: JSON.stringify(payload)
  }});
  const data = await res.json();
  return {{ status: res.status, data }};
}}

async function saveAllowlist() {{
  const lines = document.getElementById('allowlist-input').value
    .split(/\\r?\\n|,/)
    .map(s => s.trim())
    .filter(Boolean);
  const auth_username = document.getElementById('smtp-auth-user').value.trim();
  const auth_password = document.getElementById('smtp-auth-pass').value;
  const r = await postJson('/api/config/allowlist', {{ allowed_ips: lines, auth_username, auth_password }});
  showMsg('allowlist-msg', !!r.data.ok, r.data.message || r.data.error || 'Updated.');
  refreshStatus();
}}

async function saveGraphConfig() {{
  const payload = {{
    tenant_id: document.getElementById('entra-tenant').value.trim(),
    client_id: document.getElementById('entra-client').value.trim(),
    client_secret: document.getElementById('entra-secret').value,
    default_sender: document.getElementById('entra-sender').value.trim(),
    secret_expires_at: document.getElementById('entra-secret-expires').value.trim(),
    alert_webhook_url: document.getElementById('entra-alert-webhook').value.trim(),
    force_default_sender: document.getElementById('entra-force-sender').checked,
    save_to_sent_items: document.getElementById('entra-save-sent').checked
  }};
  const r = await postJson('/api/config/graph', payload);
  if (r.data.ok) document.getElementById('entra-secret').value = '';
  showMsg('entra-msg', !!r.data.ok, r.data.message || r.data.error || 'Saved.');
  refreshStatus();
}}

async function checkExpiryWebhook() {{
  showMsg('entra-msg', true, 'Checking Entra secret expiration & alert webhook...');
  const r = await postJson('/api/alerts/check-expiry', {{ send_webhook: true }});
  const msg = (r.data.webhook && r.data.webhook.reason)
    ? ((r.data.secret_expiry && r.data.secret_expiry.message ? r.data.secret_expiry.message + ' — ' : '') + r.data.webhook.reason)
    : (r.data.message || r.data.error || 'Checked.');
  showMsg('entra-msg', !!r.data.ok, msg);
  refreshStatus();
}}

async function testGraphToken(targetId) {{
  showMsg(targetId, true, 'Contacting Microsoft Entra ID OAuth 2.0 endpoint...');
  const r = await postJson('/api/test-token', {{}});
  showMsg(targetId, !!r.data.ok, r.data.message || r.data.error || 'Done.');
}}

async function sendTestScan() {{
  const recipient = document.getElementById('test-recipient').value.trim();
  showMsg('test-scan-msg', true, 'Relaying in-memory test PDF scan...');
  const r = await postJson('/api/test-scan', {{ recipient }});
  showMsg('test-scan-msg', !!r.data.ok, r.data.message || r.data.error || 'Done.');
  refreshStatus();
}}

async function activateLicense() {{
  const license_key = document.getElementById('license-key-input').value.trim();
  const r = await postJson('/api/license', {{ license_key }});
  showMsg('license-msg', !!r.data.ok, r.data.message || r.data.error || 'Updated.');
  refreshStatus();
}}

async function loadCopierTemplate() {{
  const vendor = document.getElementById('tpl-vendor').value;
  const host = encodeURIComponent(document.getElementById('tpl-host').value.trim() || '192.168.1.50');
  const res = await fetch('/api/copier-templates?vendor=' + encodeURIComponent(vendor) + '&relay_host=' + host, {{ cache: 'no-store' }});
  const data = await res.json();
  document.getElementById('tpl-output').textContent = data.template ? data.template.text_template : (data.error || 'Unable to generate template.');
}}

async function refreshDlq() {{
  const res = await fetch('/api/dlq', {{ cache: 'no-store' }});
  const data = await res.json();
  const tbody = document.getElementById('dlq-tbody');
  if (!data.entries || data.entries.length === 0) {{
    tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);">No queued failures in DLQ.</td></tr>';
    return;
  }}
  tbody.innerHTML = data.entries.map(item =>
    '<tr>' +
    '<td><code>' + esc(item.id) + '</code></td>' +
    '<td><code>' + esc(item.copier_ip) + '</code></td>' +
    '<td>' + esc(item.attempts) + '</td>' +
    '<td>' + esc(item.payload_kb) + '</td>' +
    '<td><span class="badge badge-warn">' + esc(item.status) + '</span></td>' +
    '<td>' + esc(item.error) + '</td>' +
    '<td><button class="btn btn-secondary dlq-retry-btn" type="button" data-dlq-id="' + esc(item.id) + '">Retry</button></td>' +
    '</tr>'
  ).join('');
}}

async function retryDlqId(id) {{
  const r = await postJson('/api/dlq/retry', {{ id }});
  showMsg('dlq-msg', !!r.data.ok, r.data.ok ? ('Retried ' + id + ' successfully.') : (r.data.error || 'Retry failed.'));
  refreshDlq();
  refreshStatus();
}}

async function retryAllDlq() {{
  const r = await postJson('/api/dlq/retry', {{ all: true }});
  showMsg('dlq-msg', !!r.data.ok, 'Delivered ' + (r.data.delivered || 0) + ' of ' + (r.data.attempted || 0) + ' queued scan(s).');
  refreshDlq();
  refreshStatus();
}}

async function purgeDlq() {{
  const r = await postJson('/api/dlq/purge', {{}});
  showMsg('dlq-msg', !!r.data.ok, r.data.message || r.data.error || 'Purged delivered DLQ items.');
  refreshDlq();
  refreshStatus();
}}

document.getElementById('btn-manage-license').addEventListener('click', () => selectTab('license'));
document.getElementById('btn-open-entra-expiry').addEventListener('click', () => selectTab('entra'));
document.querySelectorAll('.tab-btn').forEach(btn => {{
  btn.addEventListener('click', () => selectTab(btn.dataset.tab));
}});
document.getElementById('btn-send-test-scan').addEventListener('click', sendTestScan);
document.getElementById('btn-verify-oauth-overview').addEventListener('click', () => testGraphToken('test-scan-msg'));
document.getElementById('btn-save-allowlist').addEventListener('click', saveAllowlist);
document.getElementById('tpl-vendor').addEventListener('change', loadCopierTemplate);
document.getElementById('btn-load-template').addEventListener('click', loadCopierTemplate);
document.getElementById('btn-retry-all-dlq').addEventListener('click', retryAllDlq);
document.getElementById('btn-refresh-dlq').addEventListener('click', refreshDlq);
document.getElementById('btn-purge-dlq').addEventListener('click', purgeDlq);
document.getElementById('btn-save-graph').addEventListener('click', saveGraphConfig);
document.getElementById('btn-test-graph-entra').addEventListener('click', () => testGraphToken('entra-msg'));
document.getElementById('btn-check-expiry-webhook').addEventListener('click', checkExpiryWebhook);
document.getElementById('btn-activate-license').addEventListener('click', activateLicense);
document.getElementById('dlq-tbody').addEventListener('click', (evt) => {{
  const btn = evt.target.closest('.dlq-retry-btn');
  if (!btn || !btn.dataset.dlqId) return;
  retryDlqId(btn.dataset.dlqId);
}});

refreshStatus();
refreshDlq();
setInterval(refreshStatus, 5000);
</script>
</body>
</html>
"""


class AdminServer:
    """Local HTTP administration dashboard server (default 127.0.0.1:8090)."""

    def __init__(
        self,
        relay_server: SmtpRelayServer,
        graph_sender: GraphMailSender,
        *,
        host: str = "127.0.0.1",
        port: int = 8090,
        dlq: Optional[DeadLetterQueue] = None,
        on_config_saved: Optional[Callable[[], None]] = None,
        on_license_updated: Optional[Callable[[str], None]] = None,
        now_fn: Optional[Callable[[], _dt.datetime]] = None,
        webhook_transport: Optional[HttpTransport] = None,
    ) -> None:
        self.relay_server = relay_server
        self.graph_sender = graph_sender
        self.host = host
        self.port = port
        self.dlq: DeadLetterQueue = dlq or getattr(relay_server, "dlq", None) or DeadLetterQueue()
        if getattr(relay_server, "dlq", None) is None:
            relay_server.dlq = self.dlq
        self._on_config_saved = on_config_saved
        self._on_license_updated = on_license_updated
        self._now_fn = now_fn
        self._webhook_transport = webhook_transport
        self._csrf_token = secrets.token_urlsafe(32)
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._bound_port = port

    @property
    def bound_port(self) -> int:
        return self._bound_port

    @property
    def csrf_token(self) -> str:
        return self._csrf_token

    def allowed_hosts(self) -> set[str]:
        p = self._bound_port
        hosts = {
            f"127.0.0.1:{p}",
            f"localhost:{p}",
            f"[::1]:{p}",
        }
        if p == 80:
            hosts.update({"127.0.0.1", "localhost", "[::1]"})
        bind_h = (self.host or "").strip().lower()
        if bind_h and bind_h not in {"0.0.0.0", "::", "127.0.0.1", "localhost", "::1"}:
            hosts.add(f"{bind_h}:{p}")
        return hosts

    def allowed_origins(self) -> set[str]:
        return {f"http://{h}" for h in self.allowed_hosts()}

    def _evaluate_secret_expiry(self) -> dict[str, Any]:
        now_dt = self._now_fn() if self._now_fn is not None else None
        return evaluate_secret_expiries(self.graph_sender.config, now=now_dt)

    def build_health_payload(self) -> dict[str, Any]:
        smtp_cfg = self.relay_server.config
        graph_cfg = self.graph_sender.config
        expiry = self._evaluate_secret_expiry()
        dlq_summary = self.dlq.summary()
        stats = self.relay_server.stats.snapshot()
        health_status = "ok"
        if expiry.get("expired"):
            health_status = "expired"
        elif expiry.get("warning"):
            health_status = "warning"
        return {
            "ok": True,
            "status": health_status,
            "version": APP_VERSION,
            "uptime_seconds": stats["uptime_seconds"],
            "smtp": {
                "host": smtp_cfg.host,
                "port": self.relay_server.bound_port,
                "max_message_bytes": smtp_cfg.max_message_bytes,
            },
            "graph_configured": graph_cfg.is_configured(),
            "tenant_route_count": len(graph_cfg.tenant_routes),
            "secret_expiry": expiry,
            "dlq_pending": dlq_summary["pending_count"],
        }

    def build_status_payload(self) -> dict[str, Any]:
        smtp_cfg = self.relay_server.config
        graph_cfg = self.graph_sender.config
        expiry = self._evaluate_secret_expiry()
        redacted_routes = [
            {
                "sender_domain": route.sender_domain or domain,
                "tenant_id": route.tenant_id,
                "client_id": route.client_id,
                "has_client_secret": bool(route.client_secret),
                "default_sender": route.default_sender,
                "force_default_sender": route.force_default_sender,
                "save_to_sent_items": route.save_to_sent_items,
                "secret_expires_at": route.secret_expires_at,
                "label": route.label,
                "configured": route.is_configured(),
            }
            for domain, route in sorted(graph_cfg.tenant_routes.items())
        ]
        return {
            "version": APP_VERSION,
            "smtp": {
                "host": smtp_cfg.host,
                "port": self.relay_server.bound_port,
                "hostname": smtp_cfg.hostname,
                "allowed_ips": self.relay_server.allowlist.entries(),
                "auth_required": smtp_cfg.auth_required,
                "auth_username": smtp_cfg.auth_username,
                "max_message_bytes": smtp_cfg.max_message_bytes,
            },
            "graph": {
                "tenant_id": graph_cfg.tenant_id,
                "client_id": graph_cfg.client_id,
                "has_client_secret": bool(graph_cfg.client_secret),
                "default_sender": graph_cfg.default_sender,
                "force_default_sender": graph_cfg.force_default_sender,
                "save_to_sent_items": graph_cfg.save_to_sent_items,
                "secret_expires_at": graph_cfg.secret_expires_at,
                "secret_expiry_warn_days": graph_cfg.secret_expiry_warn_days,
                "alert_webhook_url": graph_cfg.alert_webhook_url,
                "configured": graph_cfg.is_configured(),
                "tenant_routes": redacted_routes,
            },
            "secret_expiry": expiry,
            "license": self.relay_server.license_gate.status_dict(),
            "stats": self.relay_server.stats.snapshot(),
            "dlq": self.dlq.summary(),
            "tiers": [
                {
                    "code": t.code,
                    "label": t.label,
                    "price_usd": t.price_usd,
                    "max_copiers": t.max_copiers,
                }
                for t in TIERS.values()
                if t.code != "trial"
            ],
        }

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        admin = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Silence default stderr access logs to avoid leaking local URLs/metadata.
                return

            def _send_security_headers(self, *, csp_nonce: Optional[str] = None) -> None:
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                if csp_nonce:
                    csp = (
                        f"default-src 'self'; script-src 'nonce-{csp_nonce}'; "
                        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                        "form-action 'self'; object-src 'none'"
                    )
                else:
                    csp = "default-src 'none'; frame-ancestors 'none'"
                self.send_header("Content-Security-Policy", csp)

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _validate_host_and_origin(self) -> bool:
                raw_host = (self.headers.get("Host") or "").strip().lower()
                if not raw_host or raw_host not in admin.allowed_hosts():
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Forbidden Host header."})
                    return False
                raw_origin = self.headers.get("Origin")
                if raw_origin is not None:
                    norm_origin = raw_origin.strip().lower()
                    if norm_origin == "null" or norm_origin not in admin.allowed_origins():
                        self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Forbidden Origin header."})
                        return False
                return True

            def _validate_csrf(self) -> bool:
                supplied = (self.headers.get("X-VergeDocs-CSRF") or "").strip()
                if not supplied or not hmac.compare_digest(supplied, admin.csrf_token):
                    self._send_json(
                        HTTPStatus.FORBIDDEN,
                        {"ok": False, "error": "Missing or invalid X-VergeDocs-CSRF token."},
                    )
                    return False
                return True

            def _read_json_body(self) -> Optional[dict[str, Any]]:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid Content-Length"})
                    return None
                if length < 0 or length > MAX_API_BODY_BYTES:
                    self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"ok": False, "error": "Request body too large"})
                    return None
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON body"})
                    return None
                if not isinstance(parsed, dict):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Expected JSON object"})
                    return None
                return parsed

            def do_GET(self) -> None:  # noqa: N802
                if not self._validate_host_and_origin():
                    return
                parsed = urlparse(self.path)
                path = parsed.path
                query = parse_qs(parsed.query, keep_blank_values=False)
                if path in ("/", "/index.html"):
                    csp_nonce = secrets.token_urlsafe(16)
                    rendered = (
                        DASHBOARD_HTML
                        .replace("__VERGEDOCS_CSRF_TOKEN__", admin.csrf_token)
                        .replace("__VERGEDOCS_CSP_NONCE__", csp_nonce)
                    )
                    body = rendered.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self._send_security_headers(csp_nonce=csp_nonce)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, admin.build_health_payload())
                    return

                if path == "/api/status":
                    self._send_json(HTTPStatus.OK, admin.build_status_payload())
                    return

                if path == "/api/dlq":
                    include_delivered = query.get("include_delivered", ["0"])[0].lower() in {"1", "true", "yes"}
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "summary": admin.dlq.summary(),
                            "entries": admin.dlq.list_entries(include_delivered=include_delivered),
                        },
                    )
                    return

                if path == "/api/copier-templates":
                    smtp_cfg = admin.relay_server.config
                    graph_cfg = admin.graph_sender.config
                    relay_host = query.get("relay_host", ["192.168.1.50"])[0]
                    try:
                        smtp_port = int(query.get("smtp_port", [str(admin.relay_server.bound_port or smtp_cfg.port)])[0])
                    except ValueError:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid smtp_port"})
                        return
                    sender = query.get("sender", [graph_cfg.default_sender or "scans@yourdomain.com"])[0]
                    vendor = query.get("vendor", [None])[0]
                    if vendor:
                        try:
                            tpl = generate_copier_template(
                                vendor,
                                relay_host=relay_host,
                                smtp_port=smtp_port,
                                sender_address=sender,
                                auth_enabled=smtp_cfg.auth_required,
                                auth_username=smtp_cfg.auth_username,
                            )
                        except ValueError as exc:
                            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                            return
                        self._send_json(HTTPStatus.OK, {"ok": True, "template": tpl})
                        return
                    templates = generate_all_copier_templates(
                        relay_host=relay_host,
                        smtp_port=smtp_port,
                        sender_address=sender,
                        auth_enabled=smtp_cfg.auth_required,
                        auth_username=smtp_cfg.auth_username,
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "templates": templates})
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

            def do_POST(self) -> None:  # noqa: N802
                if not self._validate_host_and_origin():
                    return
                if not self._validate_csrf():
                    return
                path = self.path.split("?", 1)[0]
                data = self._read_json_body()
                if data is None:
                    return

                if path == "/api/config/allowlist":
                    raw_ips = data.get("allowed_ips", [])
                    if not isinstance(raw_ips, list):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "allowed_ips must be a list"})
                        return
                    auth_user = data.get("auth_username")
                    auth_pass = data.get("auth_password")
                    new_pass = None
                    if isinstance(auth_user, str) and not auth_user.strip():
                        new_pass = ""
                    elif isinstance(auth_pass, str) and auth_pass:
                        new_pass = auth_pass

                    raw_max_bytes = data.get("max_message_bytes")
                    max_bytes_val: Optional[int] = None
                    if raw_max_bytes is not None:
                        if isinstance(raw_max_bytes, bool) or not isinstance(raw_max_bytes, int):
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "max_message_bytes must be an integer."},
                            )
                            return
                        max_bytes_val = raw_max_bytes

                    try:
                        cleaned = admin.relay_server.update_allowlist_and_auth(
                            [str(x) for x in raw_ips],
                            auth_username=str(auth_user) if auth_user is not None else None,
                            auth_password=new_pass,
                            max_message_bytes=max_bytes_val,
                        )
                    except ValueError as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Invalid IP/CIDR entry: {exc}"})
                        return

                    if admin._on_config_saved:
                        admin._on_config_saved()
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "allowed_ips": cleaned,
                            "max_message_bytes": admin.relay_server.config.max_message_bytes,
                            "message": f"Saved {len(cleaned)} allowlist entry(ies).",
                        },
                    )
                    return

                if path == "/api/config/graph":
                    cur = admin.graph_sender.config
                    new_secret = str(data.get("client_secret", "")) or cur.client_secret
                    new_warn_days = cur.secret_expiry_warn_days
                    if "secret_expiry_warn_days" in data:
                        raw_warn = data.get("secret_expiry_warn_days")
                        if isinstance(raw_warn, bool) or not isinstance(raw_warn, int) or raw_warn < 1:
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "secret_expiry_warn_days must be an integer >= 1."},
                            )
                            return
                        new_warn_days = raw_warn
                    updated = GraphConfig(
                        tenant_id=str(data.get("tenant_id", cur.tenant_id)).strip(),
                        client_id=str(data.get("client_id", cur.client_id)).strip(),
                        client_secret=new_secret,
                        default_sender=str(data.get("default_sender", cur.default_sender)).strip(),
                        force_default_sender=bool(data.get("force_default_sender", cur.force_default_sender)),
                        save_to_sent_items=bool(data.get("save_to_sent_items", cur.save_to_sent_items)),
                        timeout_seconds=cur.timeout_seconds,
                        max_retries=cur.max_retries,
                        base_backoff_seconds=cur.base_backoff_seconds,
                        inline_attachment_limit_bytes=cur.inline_attachment_limit_bytes,
                        upload_chunk_bytes=cur.upload_chunk_bytes,
                        max_attachment_bytes=cur.max_attachment_bytes,
                        secret_expires_at=str(data.get("secret_expires_at", cur.secret_expires_at)).strip(),
                        secret_expiry_warn_days=new_warn_days,
                        alert_webhook_url=str(data.get("alert_webhook_url", cur.alert_webhook_url)).strip(),
                        tenant_routes=dict(cur.tenant_routes),
                    )
                    admin.graph_sender.update_config(updated)
                    if admin._on_config_saved:
                        admin._on_config_saved()
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "secret_expiry": admin._evaluate_secret_expiry(),
                            "message": "Microsoft 365 Entra configuration saved.",
                        },
                    )
                    return

                if path == "/api/config/tenants":
                    cur = admin.graph_sender.config
                    action = str(data.get("action", "upsert")).strip().lower()
                    domain = normalize_domain(str(data.get("sender_domain", "")))
                    if not domain or "." not in domain:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "Valid sender_domain (e.g. clienta.com) is required."},
                        )
                        return
                    next_routes = dict(cur.tenant_routes)
                    if action == "delete":
                        removed = next_routes.pop(domain, None) is not None
                        msg = f"Removed tenant route for {domain}." if removed else f"No tenant route found for {domain}."
                    else:
                        existing = next_routes.get(domain)
                        secret_val = str(data.get("client_secret", "")) or (
                            existing.client_secret if existing else ""
                        )
                        save_sent_raw = data.get("save_to_sent_items", existing.save_to_sent_items if existing else None)
                        next_routes[domain] = TenantRoute(
                            sender_domain=domain,
                            tenant_id=str(data.get("tenant_id", existing.tenant_id if existing else "")).strip(),
                            client_id=str(data.get("client_id", existing.client_id if existing else "")).strip(),
                            client_secret=secret_val,
                            default_sender=str(data.get("default_sender", existing.default_sender if existing else "")).strip(),
                            force_default_sender=bool(
                                data.get("force_default_sender", existing.force_default_sender if existing else False)
                            ),
                            save_to_sent_items=None if save_sent_raw is None else bool(save_sent_raw),
                            secret_expires_at=str(
                                data.get("secret_expires_at", existing.secret_expires_at if existing else "")
                            ).strip(),
                            label=str(data.get("label", existing.label if existing else "")).strip(),
                        )
                        msg = f"Saved multi-tenant route for {domain}."
                    updated = GraphConfig(
                        tenant_id=cur.tenant_id,
                        client_id=cur.client_id,
                        client_secret=cur.client_secret,
                        default_sender=cur.default_sender,
                        force_default_sender=cur.force_default_sender,
                        save_to_sent_items=cur.save_to_sent_items,
                        timeout_seconds=cur.timeout_seconds,
                        max_retries=cur.max_retries,
                        base_backoff_seconds=cur.base_backoff_seconds,
                        inline_attachment_limit_bytes=cur.inline_attachment_limit_bytes,
                        upload_chunk_bytes=cur.upload_chunk_bytes,
                        max_attachment_bytes=cur.max_attachment_bytes,
                        secret_expires_at=cur.secret_expires_at,
                        secret_expiry_warn_days=cur.secret_expiry_warn_days,
                        alert_webhook_url=cur.alert_webhook_url,
                        tenant_routes=next_routes,
                    )
                    admin.graph_sender.update_config(updated)
                    if admin._on_config_saved:
                        admin._on_config_saved()
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "tenant_route_count": len(next_routes),
                            "secret_expiry": admin._evaluate_secret_expiry(),
                            "message": msg,
                        },
                    )
                    return

                if path == "/api/alerts/check-expiry":
                    evaluation = admin._evaluate_secret_expiry()
                    send_webhook = bool(data.get("send_webhook", True))
                    webhook_res: Optional[dict[str, Any]] = None
                    if send_webhook and evaluation.get("warning") and admin.graph_sender.config.alert_webhook_url:
                        webhook_res = dispatch_expiry_webhook(
                            admin.graph_sender.config.alert_webhook_url,
                            evaluation,
                            transport=admin._webhook_transport,
                        )
                    elif send_webhook and not evaluation.get("warning"):
                        webhook_res = {"ok": True, "sent": False, "reason": "No expiring secrets within warning window."}
                    elif send_webhook:
                        webhook_res = {"ok": True, "sent": False, "reason": "No alert_webhook_url configured."}
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True if webhook_res is None else bool(webhook_res.get("ok", True)),
                            "secret_expiry": evaluation,
                            "webhook": webhook_res,
                        },
                    )
                    return

                if path == "/api/license":
                    key = str(data.get("license_key", "")).strip()
                    info = admin.relay_server.license_gate.update_license_key(key)
                    if info.valid and admin._on_license_updated:
                        admin._on_license_updated(key)
                    if info.valid and admin._on_config_saved:
                        admin._on_config_saved()
                    status_code = HTTPStatus.OK if info.valid else HTTPStatus.BAD_REQUEST
                    self._send_json(
                        status_code,
                        {
                            "ok": info.valid,
                            "message": (
                                f"Activated {info.tier.label} license offline."
                                if info.valid
                                else info.reason
                            ),
                            "license": admin.relay_server.license_gate.status_dict(),
                        },
                    )
                    return

                if path == "/api/test-token":
                    result = admin.graph_sender.test_connection()
                    code = HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_GATEWAY
                    self._send_json(code, result)
                    return

                if path == "/api/test-scan":
                    recipient = str(data.get("recipient", "")).strip() or admin.graph_sender.config.default_sender.strip()
                    if not recipient or "@" not in recipient:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "Enter a valid recipient email address for the test scan."},
                        )
                        return

                    check = admin.relay_server.license_gate.check_and_record_scan("127.0.0.1", is_test_scan=True)
                    if not check.allowed:
                        admin.relay_server.stats.record_rejected_license("127.0.0.1", check.reason)
                        self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": check.reason})
                        return

                    test_msg = RelayMessage(
                        mail_from=admin.graph_sender.config.default_sender or recipient,
                        rcpt_to=[recipient],
                        subject="VergeDocs Scan Relay — Test Scan Verified",
                        body_text=(
                            "Your local VergeDocs Scan Relay successfully delivered this in-memory "
                            "PDF test scan via Microsoft 365 Graph OAuth 2.0."
                        ),
                        attachments=[
                            ScanAttachment(
                                filename="vergedocs-test-scan.pdf",
                                content_type="application/pdf",
                                data=TEST_SCAN_PDF_BYTES,
                            )
                        ],
                    )
                    try:
                        send_res = admin.graph_sender.send_mail(test_msg)
                    except GraphSenderError as exc:
                        admin.relay_server.stats.record_failed(
                            "127.0.0.1",
                            1,
                            len(TEST_SCAN_PDF_BYTES),
                            f"Test scan failed (HTTP {exc.status_code})" if exc.status_code else "Test scan failed",
                        )
                        self._send_json(
                            HTTPStatus.BAD_GATEWAY,
                            {"ok": False, "error": str(exc)},
                        )
                        return

                    admin.relay_server.stats.record_delivered(
                        "127.0.0.1",
                        1,
                        len(TEST_SCAN_PDF_BYTES),
                        upload_mode=send_res.upload_mode,
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "message": f"Test scan relayed via Microsoft Graph ({send_res.upload_mode}).",
                        },
                    )
                    return

                if path == "/api/dlq/retry":
                    entry_id = str(data.get("id", "")).strip()
                    if entry_id:
                        res = admin.dlq.retry_entry(
                            entry_id,
                            admin.graph_sender.send_mail,
                            stats=admin.relay_server.stats,
                        )
                        if not res.get("found", True):
                            self._send_json(HTTPStatus.NOT_FOUND, res)
                            return
                        if res.get("already_delivered"):
                            self._send_json(HTTPStatus.CONFLICT, res)
                            return
                        status_code = HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_GATEWAY
                        self._send_json(status_code, res)
                        return

                    res_all = admin.dlq.retry_all(
                        admin.graph_sender.send_mail,
                        stats=admin.relay_server.stats,
                    )
                    self._send_json(HTTPStatus.OK, res_all)
                    return

                if path == "/api/dlq/purge":
                    include_all = bool(data.get("all", False))
                    raw_hours = data.get("older_than_hours")
                    older_than_hours: Optional[float] = None
                    if raw_hours is not None:
                        if isinstance(raw_hours, bool) or not isinstance(raw_hours, (int, float)) or raw_hours < 0:
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "older_than_hours must be a non-negative number."},
                            )
                            return
                        older_than_hours = float(raw_hours)
                    removed = admin.dlq.purge(include_all=include_all, older_than_hours=older_than_hours)
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "purged": removed,
                            "summary": admin.dlq.summary(),
                            "message": f"Purged {removed} DLQ item(s).",
                        },
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

        return _Handler

    def start(self) -> None:
        if self._httpd is not None:
            return
        self._httpd = ThreadingHTTPServer((self.host, self.port), self._make_handler())
        self._bound_port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="vergedocs-admin-ui",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
