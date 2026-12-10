#!/usr/bin/env python3
"""Generate clean-room Microsoft Store icons and 1366x768 screenshots for all 3 VergeDocs MSIX apps.

Outputs:
  - msix/<app>/assets/{Square44x44Logo,Square71x71Logo,Square150x150Logo,
                       Wide310x150Logo,StoreLogo,StoreIcon300x300,SplashScreen}.png
  - msix/<app>/screenshots/01-*.png .. 03-*.png (1366x768)

Zero external network requests: all icons and UI views are rendered locally via
headless Chromium (Playwright) and normalized via Pillow with clean PNG chunks.
"""
from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import Page, sync_playwright

MSIX_ROOT = Path(__file__).resolve().parent

ICON_SPECS: list[tuple[str, int, int, str]] = [
    ("Square44x44Logo.png", 44, 44, "square"),
    ("Square71x71Logo.png", 71, 71, "square"),
    ("Square150x150Logo.png", 150, 150, "square"),
    ("Wide310x150Logo.png", 310, 150, "wide"),
    ("StoreLogo.png", 50, 50, "square"),
    ("StoreIcon300x300.png", 300, 300, "square"),
    ("SplashScreen.png", 620, 300, "splash"),
]

APP_THEMES: dict[str, dict[str, Any]] = {
    "vergedocs-studio": {
        "name": "VergeDocs Studio",
        "subtitle": "Unified Multi-Format Document Workbench",
        "accent": "#34D399",
        "accent_soft": "rgba(52, 211, 153, 0.16)",
        "accent_dark": "#059669",
        "badge": "19 FORMATS · OFFLINE",
        "glyph": """
          <rect x="20" y="20" width="88" height="88" rx="22" fill="#0D291F" stroke="#2E5A44" stroke-width="2.5"/>
          <path d="M36 42L64 88L92 42H78.5L64 66.2L49.5 42H36Z" fill="#D4DCE0"/>
          <polygon points="64,30 74,47 54,47" fill="#34D399"/>
          <rect x="34" y="88" width="12" height="6" rx="2" fill="#34D399" opacity="0.85"/>
          <rect x="50" y="88" width="12" height="6" rx="2" fill="#D4DCE0" opacity="0.55"/>
          <rect x="66" y="88" width="12" height="6" rx="2" fill="#D4DCE0" opacity="0.35"/>
          <rect x="82" y="88" width="12" height="6" rx="2" fill="#34D399" opacity="0.45"/>
        """,
    },
    "publisher-rescue": {
        "name": "VergeDocs Publisher Rescue",
        "subtitle": "Batch .PUB Archive Migration Workstation",
        "accent": "#F59E0B",
        "accent_soft": "rgba(245, 158, 11, 0.16)",
        "accent_dark": "#B45309",
        "badge": ".PUB MIGRATION · OFFLINE",
        "glyph": """
          <rect x="20" y="20" width="88" height="88" rx="22" fill="#0D291F" stroke="#2E5A44" stroke-width="2.5"/>
          <path d="M34 40C34 36.7 36.7 34 40 34H54L60 41H88C91.3 41 94 43.7 94 47V84C94 87.3 91.3 90 88 90H40C36.7 90 34 87.3 34 84V40Z" fill="#133A2C" stroke="#D4DCE0" stroke-width="2.5"/>
          <path d="M51 66H75M75 66L66 57M75 66L66 75" stroke="#F59E0B" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
          <rect x="42" y="47" width="22" height="8" rx="3" fill="#F59E0B"/>
        """,
    },
    "1099-iris-converter": {
        "name": "VergeDocs 1099 IRIS Converter",
        "subtitle": "IRS FIRE to IRIS Local Tax Workstation",
        "accent": "#38BDF8",
        "accent_soft": "rgba(56, 189, 248, 0.16)",
        "accent_dark": "#0284C7",
        "badge": "FIRE -> IRIS · ZERO UPLOAD",
        "glyph": """
          <rect x="20" y="20" width="88" height="88" rx="22" fill="#0D291F" stroke="#2E5A44" stroke-width="2.5"/>
          <rect x="35" y="34" width="58" height="60" rx="8" fill="#133A2C" stroke="#D4DCE0" stroke-width="2.5"/>
          <line x1="45" y1="49" x2="83" y2="49" stroke="#38BDF8" stroke-width="4" stroke-linecap="round"/>
          <line x1="45" y1="62" x2="73" y2="62" stroke="#D4DCE0" stroke-width="3.5" stroke-linecap="round" opacity="0.85"/>
          <line x1="45" y1="74" x2="67" y2="74" stroke="#D4DCE0" stroke-width="3.5" stroke-linecap="round" opacity="0.55"/>
          <circle cx="82" cy="78" r="14" fill="#081B14" stroke="#38BDF8" stroke-width="3"/>
          <path d="M77 78L80.5 81.5L88 74" stroke="#38BDF8" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
        """,
    },
}


def build_icon_html(app_key: str, width: int, height: int, kind: str) -> str:
    theme = APP_THEMES[app_key]
    accent = theme["accent"]
    glyph = theme["glyph"]

    if kind == "square":
        body = f"""
        <div class="square">
          <svg viewBox="0 0 128 128" width="{width}" height="{height}" xmlns="http://www.w3.org/2000/svg">
            <defs>
              <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#0B241B"/>
                <stop offset="100%" stop-color="#06140F"/>
              </linearGradient>
            </defs>
            <rect width="128" height="128" fill="url(#bg)"/>
            {glyph}
          </svg>
        </div>
        """
    elif kind == "wide":
        body = f"""
        <div class="wide">
          <svg class="emblem" viewBox="0 0 128 128" width="96" height="96" xmlns="http://www.w3.org/2000/svg">
            {glyph}
          </svg>
          <div class="copy">
            <div class="eyebrow">{theme['badge']}</div>
            <div class="title">{theme['name']}</div>
            <div class="sub">{theme['subtitle']}</div>
          </div>
        </div>
        """
    else:  # splash 620x300
        body = f"""
        <div class="splash">
          <svg class="emblem" viewBox="0 0 128 128" width="124" height="124" xmlns="http://www.w3.org/2000/svg">
            {glyph}
          </svg>
          <div class="copy">
            <div class="eyebrow">{theme['badge']}</div>
            <div class="title">{theme['name']}</div>
            <div class="sub">{theme['subtitle']}</div>
            <div class="meta">100% Local Processing · Zero Cloud Uploads · vergedocs.com</div>
          </div>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: linear-gradient(135deg, #0B241B 0%, #081B14 60%, #06140F 100%);
    font-family: "Segoe UI", Inter, -apple-system, BlinkMacSystemFont, sans-serif;
    color: #F6F8F7;
  }}
  .square {{ width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; }}
  .wide {{
    width: 100%; height: 100%;
    display: flex; align-items: center; gap: 14px;
    padding: 0 22px;
    border: 1px solid rgba(212, 220, 224, 0.14);
  }}
  .wide .eyebrow {{
    font-size: 9px; letter-spacing: 0.12em; font-weight: 700;
    color: {accent}; margin-bottom: 4px;
  }}
  .wide .title {{
    font-size: 16px; font-weight: 700; line-height: 1.15; color: #FFFFFF;
  }}
  .wide .sub {{
    font-size: 11px; color: #D4DCE0; margin-top: 4px; line-height: 1.25;
  }}
  .splash {{
    width: 100%; height: 100%;
    display: flex; align-items: center; justify-content: center; gap: 28px;
    padding: 0 44px;
    position: relative;
  }}
  .splash::after {{
    content: "";
    position: absolute; inset: 14px;
    border: 1px solid rgba(212, 220, 224, 0.14);
    border-radius: 14px;
    pointer-events: none;
  }}
  .splash .eyebrow {{
    font-size: 11px; letter-spacing: 0.14em; font-weight: 700;
    color: {accent}; margin-bottom: 8px;
  }}
  .splash .title {{
    font-size: 28px; font-weight: 700; line-height: 1.15; color: #FFFFFF;
  }}
  .splash .sub {{
    font-size: 15px; color: #D4DCE0; margin-top: 8px;
  }}
  .splash .meta {{
    font-size: 11px; color: #8E9CA6; margin-top: 14px;
  }}
</style>
</head>
<body>{body}</body>
</html>"""


BASE_SCREENSHOT_CSS = """
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1366px;
    height: 768px;
    overflow: hidden;
    background: #F4F7F5;
    color: #0B1411;
    font-family: "Segoe UI", Inter, -apple-system, BlinkMacSystemFont, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .app {
    width: 1366px;
    height: 768px;
    display: flex;
    flex-direction: column;
    background: #F4F7F5;
  }
  .titlebar {
    height: 52px;
    background: #081B14;
    color: #F6F8F7;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 22px;
    border-bottom: 1px solid rgba(212, 220, 224, 0.14);
    flex-shrink: 0;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .brand-name {
    font-size: 15px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: #FFFFFF;
  }
  .brand-sub {
    font-size: 12px;
    color: #8E9CA6;
    margin-left: 8px;
    padding-left: 12px;
    border-left: 1px solid rgba(212, 220, 224, 0.22);
  }
  .titlebar-right {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    background: rgba(255, 255, 255, 0.08);
    color: #D4DCE0;
    border: 1px solid rgba(212, 220, 224, 0.16);
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
  }
  .win-controls {
    display: flex;
    gap: 10px;
    margin-left: 8px;
    color: #8E9CA6;
    font-size: 13px;
  }
  .win-btn {
    width: 28px;
    height: 24px;
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 4px;
  }
  .body {
    flex: 1;
    display: flex;
    min-height: 0;
  }
  .sidebar {
    width: 256px;
    background: #0D241C;
    color: #D4DCE0;
    padding: 20px 16px;
    display: flex;
    flex-direction: column;
    gap: 20px;
    flex-shrink: 0;
  }
  .nav-group-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #8E9CA6;
    padding: 0 10px;
    margin-bottom: 8px;
  }
  .nav-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 10px 12px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 500;
    color: #D4DCE0;
    margin-bottom: 4px;
  }
  .nav-item.active {
    background: rgba(255, 255, 255, 0.10);
    color: #FFFFFF;
    font-weight: 600;
  }
  .nav-count {
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.09);
    color: #D4DCE0;
  }
  .sidebar-footer {
    margin-top: auto;
    padding: 14px;
    border-radius: 10px;
    background: rgba(8, 27, 20, 0.72);
    border: 1px solid rgba(212, 220, 224, 0.14);
    font-size: 12px;
    line-height: 1.45;
    color: #D4DCE0;
  }
  .main {
    flex: 1;
    padding: 26px 32px;
    display: flex;
    flex-direction: column;
    gap: 20px;
    min-width: 0;
  }
  .header-row {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 20px;
  }
  .page-kicker {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.10em;
    text-transform: uppercase;
    margin-bottom: 5px;
  }
  .page-title {
    font-size: 24px;
    font-weight: 700;
    color: #0B1411;
    letter-spacing: -0.02em;
  }
  .page-desc {
    font-size: 13.5px;
    color: #42544D;
    margin-top: 4px;
  }
  .cta-group {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }
  .btn {
    padding: 10px 18px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    border: 1px solid transparent;
  }
  .btn-primary {
    background: #081B14;
    color: #FFFFFF;
  }
  .btn-secondary {
    background: #FFFFFF;
    color: #0B1411;
    border-color: #CBD5D0;
  }
  .kpi-row {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 16px;
  }
  .kpi {
    background: #FFFFFF;
    border: 1px solid #D8E1DC;
    border-radius: 12px;
    padding: 16px 18px;
  }
  .kpi-label {
    font-size: 12px;
    color: #53665E;
    font-weight: 500;
  }
  .kpi-val {
    font-size: 24px;
    font-weight: 700;
    color: #0B1411;
    margin-top: 6px;
    letter-spacing: -0.02em;
  }
  .kpi-sub {
    font-size: 11.5px;
    color: #53665E;
    margin-top: 4px;
  }
  .card {
    background: #FFFFFF;
    border: 1px solid #D8E1DC;
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }
  .card-head {
    padding: 14px 20px;
    border-bottom: 1px solid #E6ECE9;
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: #FAFDFB;
  }
  .card-title {
    font-size: 14px;
    font-weight: 700;
    color: #0B1411;
  }
  .card-meta {
    font-size: 12px;
    color: #53665E;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  th {
    text-align: left;
    padding: 11px 18px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #53665E;
    background: #F6F8F7;
    border-bottom: 1px solid #E6ECE9;
  }
  td {
    padding: 12px 18px;
    border-bottom: 1px solid #EEF2F0;
    color: #16241E;
    vertical-align: middle;
  }
  tr:last-child td { border-bottom: none; }
  .mono {
    font-family: "Cascadia Code", Consolas, "JetBrains Mono", monospace;
    font-size: 12.2px;
  }
  .tag {
    display: inline-block;
    padding: 3px 9px;
    border-radius: 6px;
    font-size: 11.5px;
    font-weight: 600;
  }
  .tag-ok { background: #E6F8F0; color: #06603F; }
  .tag-warn { background: #FEF3C7; color: #92400E; }
  .tag-info { background: #E0F2FE; color: #075985; }
  .tag-neutral { background: #EDF2F0; color: #2E4239; }
  .bar-bg {
    width: 100%;
    height: 8px;
    background: #E6ECE9;
    border-radius: 999px;
    overflow: hidden;
  }
  .bar-fill {
    height: 100%;
    border-radius: 999px;
  }
  .split-2 {
    display: grid;
    grid-template-columns: 1.25fr 1fr;
    gap: 18px;
    flex: 1;
    min-height: 0;
  }
  .code-pane {
    background: #081B14;
    color: #D4DCE0;
    padding: 18px 20px;
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 12px;
    line-height: 1.58;
    white-space: pre;
    flex: 1;
    overflow: hidden;
  }
  .statusbar {
    height: 32px;
    background: #081B14;
    color: #8E9CA6;
    font-size: 11.5px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 22px;
    flex-shrink: 0;
  }
  .statusbar strong { color: #D4DCE0; font-weight: 600; }
"""


def wrap_app_shell(
    app_key: str,
    window_sub: str,
    badge_text: str,
    sidebar_html: str,
    main_html: str,
    status_left: str,
    status_right: str,
) -> str:
    theme = APP_THEMES[app_key]
    accent = theme["accent"]
    glyph = theme["glyph"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>{BASE_SCREENSHOT_CSS}</style>
</head>
<body>
<div class="app">
  <header class="titlebar">
    <div class="brand">
      <svg viewBox="0 0 128 128" width="28" height="28" xmlns="http://www.w3.org/2000/svg">{glyph}</svg>
      <span class="brand-name">{theme['name']}</span>
      <span class="brand-sub">{window_sub}</span>
    </div>
    <div class="titlebar-right">
      <span class="pill"><span class="dot" style="background:{accent};"></span>{badge_text}</span>
      <div class="win-controls">
        <span class="win-btn">&minus;</span>
        <span class="win-btn">&#9633;</span>
        <span class="win-btn">&times;</span>
      </div>
    </div>
  </header>
  <div class="body">
    <aside class="sidebar">{sidebar_html}</aside>
    <main class="main">{main_html}</main>
  </div>
  <footer class="statusbar">
    <div>{status_left}</div>
    <div>{status_right}</div>
  </footer>
</div>
</body>
</html>"""


def get_screenshots_spec() -> dict[str, list[tuple[str, str]]]:
    # -------------------------------------------------------------------------
    # APP 1: VergeDocs Studio (Unified Multi-Format Document Workbench)
    # -------------------------------------------------------------------------
    studio_01 = wrap_app_shell(
        app_key="vergedocs-studio",
        window_sub="Bridge_Rehab_Schedule_2027.mpp",
        badge_text="100% Offline · Zero Telemetry",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Open Workspace</div>
            <div class="nav-item active"><span>Bridge_Rehab_Schedule.mpp</span><span class="nav-count">MPP</span></div>
            <div class="nav-item"><span>Q4_Budget_Forecast.ods</span><span class="nav-count">ODS</span></div>
            <div class="nav-item"><span>Plant_Network_Map.vsdx</span><span class="nav-count">VSDX</span></div>
            <div class="nav-item"><span>Asset_Registry_2026.accdb</span><span class="nav-count">ACCDB</span></div>
            <div class="nav-item"><span>Permit_Submission.xps</span><span class="nav-count">XPS</span></div>
          </div>
          <div>
            <div class="nav-group-label">Views</div>
            <div class="nav-item active"><span>Schedule &amp; WBS Grid</span></div>
            <div class="nav-item"><span>Structured JSON / MD</span></div>
            <div class="nav-item"><span>Batch Export Queue</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#34D399;">Unified 19-Format Engine</strong><br>
            Opens .mpp, .xer, .vsdx, .ods, .odp, .odt, .wpd, .xps, .mdb, .accdb, .rtf locally.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#059669;">Multi-Format Document Workbench</div>
              <div class="page-title">Bridge_Rehab_Schedule_2027.mpp</div>
              <div class="page-desc">Meridian Civil Engineering · 412 tasks · 18 milestones · Parsed locally in 118 ms</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">More options</div>
              <div class="btn btn-primary">Export Clean Bundle</div>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi"><div class="kpi-label">Parsed Format</div><div class="kpi-val">MS Project</div><div class="kpi-sub">Binary MPP v16 · Valid</div></div>
            <div class="kpi"><div class="kpi-label">Active Tasks</div><div class="kpi-val">412</div><div class="kpi-sub">29 critical-path items</div></div>
            <div class="kpi"><div class="kpi-label">Schedule Window</div><div class="kpi-val">18 mo</div><div class="kpi-sub">Jan 2027 &ndash; Jun 2028</div></div>
            <div class="kpi"><div class="kpi-label">Network Egress</div><div class="kpi-val" style="color:#059669;">0 bytes</div><div class="kpi-sub">Local-only sandbox</div></div>
          </div>
          <div class="card" style="flex:1;">
            <div class="card-head">
              <span class="card-title">Work Breakdown Structure &amp; Critical Path</span>
              <span class="card-meta">Showing 6 of 412 tasks · Ready for CSV, JSON, Markdown, or HTML export</span>
            </div>
            <table>
              <thead>
                <tr><th>WBS</th><th>Task Name</th><th>Start</th><th>Finish</th><th>Duration</th><th>Status</th></tr>
              </thead>
              <tbody>
                <tr><td class="mono">1.1</td><td><strong>Geotechnical Pier Core Sampling</strong></td><td class="mono">2027-01-12</td><td class="mono">2027-02-04</td><td class="mono">18d</td><td><span class="tag tag-ok">Complete</span></td></tr>
                <tr><td class="mono">1.2</td><td><strong>Temporary Cofferdam Installation</strong></td><td class="mono">2027-02-05</td><td class="mono">2027-03-19</td><td class="mono">31d</td><td><span class="tag tag-warn">Critical Path</span></td></tr>
                <tr><td class="mono">2.1</td><td><strong>Deck Girder Fabrication &amp; QA</strong></td><td class="mono">2027-03-22</td><td class="mono">2027-05-28</td><td class="mono">49d</td><td><span class="tag tag-warn">Critical Path</span></td></tr>
                <tr><td class="mono">2.2</td><td><strong>Seismic Bearing Assembly Delivery</strong></td><td class="mono">2027-04-14</td><td class="mono">2027-05-11</td><td class="mono">20d</td><td><span class="tag tag-neutral">Scheduled</span></td></tr>
                <tr><td class="mono">3.1</td><td><strong>Southbound Span Closure &amp; Pour</strong></td><td class="mono">2027-06-01</td><td class="mono">2027-07-16</td><td class="mono">34d</td><td><span class="tag tag-warn">Critical Path</span></td></tr>
                <tr><td class="mono">3.2</td><td><strong>Load Rating Certification Sign-Off</strong></td><td class="mono">2027-07-19</td><td class="mono">2027-07-23</td><td class="mono">5d</td><td><span class="tag tag-ok">Milestone</span></td></tr>
              </tbody>
            </table>
          </div>
        """,
        status_left="<strong>VergeDocs Studio v1.0.0</strong> &middot; Local File Associations: .ods .odp .odt .wpd .xps .oxps .mpp .xer .vsdx .mdb .accdb .rtf",
        status_right="Zero cloud transfer &middot; vergedocs.com",
    )

    studio_02 = wrap_app_shell(
        app_key="vergedocs-studio",
        window_sub="Batch Multi-Format Exporter",
        badge_text="19 Formats · Local Queue",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Workbench</div>
            <div class="nav-item"><span>Document Viewer</span></div>
            <div class="nav-item active"><span>Batch Export Queue</span><span class="nav-count">84</span></div>
            <div class="nav-item"><span>Format Capabilities</span><span class="nav-count">19</span></div>
          </div>
          <div>
            <div class="nav-group-label">Output Formats</div>
            <div class="nav-item active"><span>Markdown (.md)</span><span class="nav-count">ON</span></div>
            <div class="nav-item active"><span>Structured JSON (.json)</span><span class="nav-count">ON</span></div>
            <div class="nav-item"><span>Clean CSV (.csv)</span><span class="nav-count">ON</span></div>
            <div class="nav-item"><span>Standalone HTML (.html)</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#34D399;">AI &amp; Archive Ready</strong><br>
            Deterministic schema output for RAG pipelines, audits, and cold archives.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#059669;">High-Speed Local Batch Conversion</div>
              <div class="page-title">Mixed Legacy Folder Export (84 Files)</div>
              <div class="page-desc">Source: D:\\Engineering_Archive\\2024-2026 &rarr; Output: D:\\Clean_Exports\\</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Change Output Folder</div>
              <div class="btn btn-primary">Run Local Batch</div>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi"><div class="kpi-label">Queued Documents</div><div class="kpi-val">84</div><div class="kpi-sub">9 legacy extensions detected</div></div>
            <div class="kpi"><div class="kpi-label">Converted</div><div class="kpi-val" style="color:#059669;">84 / 84</div><div class="kpi-sub">100% deterministic pass</div></div>
            <div class="kpi"><div class="kpi-label">Elapsed Time</div><div class="kpi-val">4.8 s</div><div class="kpi-sub">17.5 files/sec on CPU</div></div>
            <div class="kpi"><div class="kpi-label">Artifacts Written</div><div class="kpi-val">252</div><div class="kpi-sub">MD + JSON + CSV outputs</div></div>
          </div>
          <div class="card" style="flex:1;">
            <div class="card-head">
              <span class="card-title">Multi-Format Conversion Queue</span>
              <span class="card-meta">Single unified desktop suite &mdash; zero Office or Visio license required</span>
            </div>
            <table>
              <thead>
                <tr><th>Source Document</th><th>Format</th><th>Extracted Structure</th><th>Progress</th><th>Result</th></tr>
              </thead>
              <tbody>
                <tr><td class="mono">Master_Turnaround_P6.xer</td><td><span class="tag tag-neutral">Primavera XER</span></td><td>1,240 activities, 42 calendars</td><td style="width:170px;"><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td><td><span class="tag tag-ok">Exported</span></td></tr>
                <tr><td class="mono">Substation_OneLine_v4.vsdx</td><td><span class="tag tag-neutral">Visio VSDX</span></td><td>6 pages, 318 shapes, 412 links</td><td><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td><td><span class="tag tag-ok">Exported</span></td></tr>
                <tr><td class="mono">Fleet_Maintenance_2025.accdb</td><td><span class="tag tag-neutral">Access ACCDB</span></td><td>14 tables, 18,420 rows</td><td><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td><td><span class="tag tag-ok">Exported</span></td></tr>
                <tr><td class="mono">Regional_Tariffs_Q3.ods</td><td><span class="tag tag-neutral">OpenDoc ODS</span></td><td>9 sheets, 4,110 cells</td><td><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td><td><span class="tag tag-ok">Exported</span></td></tr>
                <tr><td class="mono">Municipal_Agreement_1999.wpd</td><td><span class="tag tag-neutral">WordPerfect WPD</span></td><td>28 pages, clean headings</td><td><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td><td><span class="tag tag-ok">Exported</span></td></tr>
                <tr><td class="mono">Inspection_Packet_09.oxps</td><td><span class="tag tag-neutral">OpenXPS OXPS</span></td><td>16 fixed pages, vector text</td><td><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td><td><span class="tag tag-ok">Exported</span></td></tr>
              </tbody>
            </table>
          </div>
        """,
        status_left="<strong>Batch Completed</strong> &middot; 84 source files &rarr; 252 structured files &middot; SHA-256 manifest saved",
        status_right="VergeDocs Studio &middot; Offline Engine",
    )

    studio_03 = wrap_app_shell(
        app_key="vergedocs-studio",
        window_sub="Structured Inspector — Plant_Network_Map.vsdx",
        badge_text="Structured JSON & Markdown",
        sidebar_html="""
          <div>
            <div class="nav-group-label">VSDX Diagram Tree</div>
            <div class="nav-item active"><span>Page 1: Core Ring</span><span class="nav-count">64</span></div>
            <div class="nav-item"><span>Page 2: SCADA VLANs</span><span class="nav-count">48</span></div>
            <div class="nav-item"><span>Page 3: DMZ Firewalls</span><span class="nav-count">31</span></div>
            <div class="nav-item"><span>Page 4: Backup Uplinks</span><span class="nav-count">22</span></div>
          </div>
          <div>
            <div class="nav-group-label">Schema Panels</div>
            <div class="nav-item active"><span>Nodes &amp; Connectors</span></div>
            <div class="nav-item"><span>Metadata &amp; Layers</span></div>
            <div class="nav-item"><span>Validation Summary</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#34D399;">Zero External Calls</strong><br>
            Safe for air-gapped networks, legal discovery, and regulated engineering records.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#059669;">Binary &amp; Diagram Structure Inspector</div>
              <div class="page-title">Plant_Network_Map.vsdx &rarr; Structured Graph</div>
              <div class="page-desc">Inspect extracted topology tables side-by-side with deterministic JSON output</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Copy Markdown</div>
              <div class="btn btn-primary">Save JSON Graph</div>
            </div>
          </div>
          <div class="split-2">
            <div class="card">
              <div class="card-head">
                <span class="card-title">Extracted Connectors (Page 1: Core Ring)</span>
                <span class="card-meta">64 shapes · 78 directed links</span>
              </div>
              <table>
                <thead><tr><th>From Node</th><th>To Node</th><th>Link Label</th><th>Layer</th></tr></thead>
                <tbody>
                  <tr><td class="mono">CORE-SW-01</td><td class="mono">FW-EDGE-A</td><td>10GbE Trunk</td><td><span class="tag tag-ok">Primary</span></td></tr>
                  <tr><td class="mono">CORE-SW-01</td><td class="mono">CORE-SW-02</td><td>40GbE MLAG</td><td><span class="tag tag-ok">Primary</span></td></tr>
                  <tr><td class="mono">CORE-SW-02</td><td class="mono">SCADA-GW-01</td><td>VLAN 140</td><td><span class="tag tag-info">OT Zone</span></td></tr>
                  <tr><td class="mono">FW-EDGE-A</td><td class="mono">DMZ-PROXY-01</td><td>TLS 1.3 Only</td><td><span class="tag tag-neutral">DMZ</span></td></tr>
                  <tr><td class="mono">SCADA-GW-01</td><td class="mono">PLC-LINE-04</td><td>Modbus/TCP</td><td><span class="tag tag-info">OT Zone</span></td></tr>
                  <tr><td class="mono">CORE-SW-02</td><td class="mono">HIST-DB-01</td><td>Read Replica</td><td><span class="tag tag-neutral">Archive</span></td></tr>
                </tbody>
              </table>
            </div>
            <div class="card">
              <div class="card-head">
                <span class="card-title">Deterministic JSON Payload</span>
                <span class="card-meta">UTF-8 · Schema v1.0</span>
              </div>
              <div class="code-pane">{
  "format": "visio_vsdx",
  "source_file": "Plant_Network_Map.vsdx",
  "offline_verified": true,
  "pages": 4,
  "active_page": {
    "name": "Core Ring",
    "shapes": 64,
    "connectors": [
      {
        "source": "CORE-SW-01",
        "target": "FW-EDGE-A",
        "label": "10GbE Trunk",
        "layer": "Primary"
      },
      {
        "source": "CORE-SW-02",
        "target": "SCADA-GW-01",
        "label": "VLAN 140",
        "layer": "OT Zone"
      }
    ]
  }
}</div>
            </div>
          </div>
        """,
        status_left="<strong>Inspector Ready</strong> &middot; Extracted 4 pages, 165 shapes, 204 connectors in 62 ms",
        status_right="VergeDocs Studio &middot; 100% Local",
    )

    # -------------------------------------------------------------------------
    # APP 2: VergeDocs Publisher Rescue (.PUB Folder Migration Workstation)
    # -------------------------------------------------------------------------
    pub_01 = wrap_app_shell(
        app_key="publisher-rescue",
        window_sub="Post-EOL Folder Migration Workstation",
        badge_text="Publisher EOL Rescue · Local",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Migration Workflow</div>
            <div class="nav-item active"><span>1. Scan .PUB Archive</span><span class="nav-count">148</span></div>
            <div class="nav-item"><span>2. EOL Risk Audit</span><span class="nav-count">12</span></div>
            <div class="nav-item"><span>3. Batch Convert</span></div>
            <div class="nav-item"><span>4. Verification Log</span></div>
          </div>
          <div>
            <div class="nav-group-label">Target Formats</div>
            <div class="nav-item active"><span>Print-Ready PDF</span><span class="nav-count">ON</span></div>
            <div class="nav-item active"><span>Editable DOCX</span><span class="nav-count">ON</span></div>
            <div class="nav-item"><span>Web HTML5 Archive</span></div>
            <div class="nav-item"><span>InDesign IDML</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#F59E0B;">Oct 2026 Publisher EOL</strong><br>
            Preserves folder hierarchy, scans embedded fonts, and migrates entire .pub archives offline.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#B45309;">Batch .PUB Folder Migration Workstation</div>
              <div class="page-title">Redwood Community Press &mdash; .PUB Archive</div>
              <div class="page-desc">Scanned 148 Microsoft Publisher files across 9 department folders · Local engine ready</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Generate Audit HTML</div>
              <div class="btn btn-primary">Migrate 148 Files Now</div>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi"><div class="kpi-label">Discovered .PUB Files</div><div class="kpi-val">148</div><div class="kpi-sub">1.84 GB total archive</div></div>
            <div class="kpi"><div class="kpi-label">Total Pages</div><div class="kpi-val">1,426</div><div class="kpi-sub">Newsletters, flyers, forms</div></div>
            <div class="kpi"><div class="kpi-label">Font Warnings</div><div class="kpi-val" style="color:#B45309;">12</div><div class="kpi-sub">Substitutions flagged pre-run</div></div>
            <div class="kpi"><div class="kpi-label">Local Engine</div><div class="kpi-val" style="color:#059669;">Ready</div><div class="kpi-sub">Offline LibreOffice bridge</div></div>
          </div>
          <div class="card" style="flex:1;">
            <div class="card-head">
              <span class="card-title">Folder Tree &amp; Migration Queue</span>
              <span class="card-meta">Preserves relative subdirectories &middot; Non-destructive (read-only on source .pub)</span>
            </div>
            <table>
              <thead>
                <tr><th>Folder / File</th><th>Pages</th><th>Size</th><th>Target Outputs</th><th>Pre-Flight Check</th></tr>
              </thead>
              <tbody>
                <tr><td class="mono">Newsletters/Spring_2026_Bulletin.pub</td><td class="mono">16</td><td class="mono">24.2 MB</td><td>PDF + DOCX</td><td><span class="tag tag-ok">Clean</span></td></tr>
                <tr><td class="mono">Brochures/Annual_Donor_TriFold.pub</td><td class="mono">2</td><td class="mono">11.8 MB</td><td>PDF + DOCX</td><td><span class="tag tag-warn">1 Legacy Font</span></td></tr>
                <tr><td class="mono">Events/Autumn_Gala_Program.pub</td><td class="mono">24</td><td class="mono">41.5 MB</td><td>PDF + DOCX</td><td><span class="tag tag-ok">Clean</span></td></tr>
                <tr><td class="mono">HR_Forms/Employee_Handbook_2025.pub</td><td class="mono">38</td><td class="mono">19.4 MB</td><td>PDF + DOCX</td><td><span class="tag tag-ok">Clean</span></td></tr>
                <tr><td class="mono">Facilities/Campus_Wayfinding_Poster.pub</td><td class="mono">1</td><td class="mono">33.0 MB</td><td>PDF + DOCX</td><td><span class="tag tag-warn">CMYK Profile</span></td></tr>
                <tr><td class="mono">Templates/Monthly_Flyer_Master.pub</td><td class="mono">4</td><td class="mono">6.7 MB</td><td>PDF + DOCX</td><td><span class="tag tag-ok">Clean</span></td></tr>
              </tbody>
            </table>
          </div>
        """,
        status_left="<strong>VergeDocs Publisher Rescue v1.0.0</strong> &middot; Source directory mounted read-only &middot; .pub association active",
        status_right="Zero cloud upload &middot; vergedocs.com",
    )

    pub_02 = wrap_app_shell(
        app_key="publisher-rescue",
        window_sub="Oct 2026 EOL Readiness & Risk Audit Report",
        badge_text="Audit Report · 148 Files",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Migration Workflow</div>
            <div class="nav-item"><span>1. Scan .PUB Archive</span><span class="nav-count">148</span></div>
            <div class="nav-item active"><span>2. EOL Risk Audit</span><span class="nav-count">12</span></div>
            <div class="nav-item"><span>3. Batch Convert</span></div>
            <div class="nav-item"><span>4. Verification Log</span></div>
          </div>
          <div>
            <div class="nav-group-label">Risk Categories</div>
            <div class="nav-item active"><span>All Findings</span><span class="nav-count">12</span></div>
            <div class="nav-item"><span>Missing Fonts</span><span class="nav-count">7</span></div>
            <div class="nav-item"><span>Linked Assets</span><span class="nav-count">3</span></div>
            <div class="nav-item"><span>Legacy PUB 98-2002</span><span class="nav-count">2</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#F59E0B;">Executive Audit Export</strong><br>
            Produces standalone HTML &amp; CSV migration scorecards for IT and leadership sign-off.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#B45309;">Publisher End-of-Life Readiness Audit</div>
              <div class="page-title">Department Migration Scorecard</div>
              <div class="page-desc">Identify broken links, legacy PUB versions, and font risks before converting archives</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Export CSV Inventory</div>
              <div class="btn btn-primary">Save Standalone HTML Report</div>
            </div>
          </div>
          <div class="split-2">
            <div class="card">
              <div class="card-head">
                <span class="card-title">Archive Readiness by Department</span>
                <span class="card-meta">92% ready for 1-click unattended migration</span>
              </div>
              <table>
                <thead><tr><th>Department Folder</th><th>Files</th><th>Ready</th><th>Attention</th><th>Readiness</th></tr></thead>
                <tbody>
                  <tr><td><strong>Communications</strong></td><td class="mono">46</td><td class="mono">43</td><td class="mono">3</td><td style="width:140px;"><div class="bar-bg"><div class="bar-fill" style="width:93%;background:#10B981;"></div></div></td></tr>
                  <tr><td><strong>Events &amp; Outreach</strong></td><td class="mono">34</td><td class="mono">31</td><td class="mono">3</td><td><div class="bar-bg"><div class="bar-fill" style="width:91%;background:#10B981;"></div></div></td></tr>
                  <tr><td><strong>Operations &amp; Safety</strong></td><td class="mono">28</td><td class="mono">28</td><td class="mono">0</td><td><div class="bar-bg"><div class="bar-fill" style="width:100%;background:#10B981;"></div></div></td></tr>
                  <tr><td><strong>Human Resources</strong></td><td class="mono">22</td><td class="mono">20</td><td class="mono">2</td><td><div class="bar-bg"><div class="bar-fill" style="width:91%;background:#10B981;"></div></div></td></tr>
                  <tr><td><strong>Legacy Archive (2004-2012)</strong></td><td class="mono">18</td><td class="mono">14</td><td class="mono">4</td><td><div class="bar-bg"><div class="bar-fill" style="width:78%;background:#F59E0B;"></div></div></td></tr>
                </tbody>
              </table>
            </div>
            <div class="card">
              <div class="card-head">
                <span class="card-title">Actionable Pre-Flight Findings</span>
                <span class="card-meta">12 advisories across 148 files</span>
              </div>
              <table>
                <thead><tr><th>File</th><th>Finding</th></tr></thead>
                <tbody>
                  <tr><td class="mono">Annual_Donor_TriFold.pub</td><td><span class="tag tag-warn">Font: Gill Sans MT</span></td></tr>
                  <tr><td class="mono">Campus_Wayfinding.pub</td><td><span class="tag tag-warn">CMYK Spot Ink</span></td></tr>
                  <tr><td class="mono">Catalog_2008_v2.pub</td><td><span class="tag tag-info">PUB 2003 Format</span></td></tr>
                  <tr><td class="mono">Volunteer_Map_2024.pub</td><td><span class="tag tag-warn">External TIFF Link</span></td></tr>
                  <tr><td class="mono">Board_Packet_2011.pub</td><td><span class="tag tag-info">PUB 2007 Format</span></td></tr>
                </tbody>
              </table>
            </div>
          </div>
        """,
        status_left="<strong>EOL Audit Complete</strong> &middot; 136 files zero-warning &middot; 12 advisories logged for review",
        status_right="VergeDocs Publisher Rescue &middot; Offline",
    )

    pub_03 = wrap_app_shell(
        app_key="publisher-rescue",
        window_sub="Batch Verification & Checksum Manifest",
        badge_text="148 / 148 Migrated",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Migration Workflow</div>
            <div class="nav-item"><span>1. Scan .PUB Archive</span><span class="nav-count">148</span></div>
            <div class="nav-item"><span>2. EOL Risk Audit</span><span class="nav-count">12</span></div>
            <div class="nav-item"><span>3. Batch Convert</span><span class="nav-count">100%</span></div>
            <div class="nav-item active"><span>4. Verification Log</span><span class="nav-count">PASS</span></div>
          </div>
          <div>
            <div class="nav-group-label">Deliverables</div>
            <div class="nav-item active"><span>PDF Archive (148)</span></div>
            <div class="nav-item"><span>DOCX Archive (148)</span></div>
            <div class="nav-item"><span>SHA-256 Receipt</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#F59E0B;">Audit-Grade Handoff</strong><br>
            Every converted PDF and DOCX is verified for non-zero pages and hashed with SHA-256.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#059669;">Migration Completed &amp; Verified</div>
              <div class="page-title">148 of 148 .PUB Files Migrated Successfully</div>
              <div class="page-desc">Output directory: D:\\Migrated_Archive_2026\\ · Zero errors · Full audit log written</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Open Output Folder</div>
              <div class="btn btn-primary">Export Verification Receipt</div>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi"><div class="kpi-label">Success Rate</div><div class="kpi-val" style="color:#059669;">100%</div><div class="kpi-sub">148 / 148 converted</div></div>
            <div class="kpi"><div class="kpi-label">Outputs Generated</div><div class="kpi-val">296</div><div class="kpi-sub">148 PDF + 148 DOCX</div></div>
            <div class="kpi"><div class="kpi-label">Total Runtime</div><div class="kpi-val">2m 14s</div><div class="kpi-sub">4 local worker threads</div></div>
            <div class="kpi"><div class="kpi-label">Integrity Manifest</div><div class="kpi-val">SHA-256</div><div class="kpi-sub">migration_manifest.json</div></div>
          </div>
          <div class="card" style="flex:1;">
            <div class="card-head">
              <span class="card-title">Verified Output Manifest</span>
              <span class="card-meta">Original .pub files untouched · All outputs verified readable</span>
            </div>
            <table>
              <thead>
                <tr><th>Source .PUB</th><th>PDF Output</th><th>DOCX Output</th><th>Pages</th><th>SHA-256 (Prefix)</th><th>Status</th></tr>
              </thead>
              <tbody>
                <tr><td class="mono">Spring_2026_Bulletin.pub</td><td class="mono">Spring_2026_Bulletin.pdf</td><td class="mono">Spring_2026_Bulletin.docx</td><td class="mono">16</td><td class="mono">8a4c91f2e0d4...</td><td><span class="tag tag-ok">Verified</span></td></tr>
                <tr><td class="mono">Annual_Donor_TriFold.pub</td><td class="mono">Annual_Donor_TriFold.pdf</td><td class="mono">Annual_Donor_TriFold.docx</td><td class="mono">2</td><td class="mono">3f19b82a7c11...</td><td><span class="tag tag-ok">Verified</span></td></tr>
                <tr><td class="mono">Autumn_Gala_Program.pub</td><td class="mono">Autumn_Gala_Program.pdf</td><td class="mono">Autumn_Gala_Program.docx</td><td class="mono">24</td><td class="mono">d04e671c5b89...</td><td><span class="tag tag-ok">Verified</span></td></tr>
                <tr><td class="mono">Employee_Handbook_2025.pub</td><td class="mono">Employee_Handbook_2025.pdf</td><td class="mono">Employee_Handbook_2025.docx</td><td class="mono">38</td><td class="mono">7c22aa91f304...</td><td><span class="tag tag-ok">Verified</span></td></tr>
                <tr><td class="mono">Campus_Wayfinding_Poster.pub</td><td class="mono">Campus_Wayfinding_Poster.pdf</td><td class="mono">Campus_Wayfinding_Poster.docx</td><td class="mono">1</td><td class="mono">91e04c52ab78...</td><td><span class="tag tag-ok">Verified</span></td></tr>
                <tr><td class="mono">Monthly_Flyer_Master.pub</td><td class="mono">Monthly_Flyer_Master.pdf</td><td class="mono">Monthly_Flyer_Master.docx</td><td class="mono">4</td><td class="mono">5b6d8810cf92...</td><td><span class="tag tag-ok">Verified</span></td></tr>
              </tbody>
            </table>
          </div>
        """,
        status_left="<strong>Verification Passed</strong> &middot; 296 output files verified &middot; Zero data sent to cloud",
        status_right="VergeDocs Publisher Rescue &middot; v1.0.0",
    )

    # -------------------------------------------------------------------------
    # APP 3: VergeDocs 1099 IRIS Converter (IRS FIRE -> IRIS Tax Workstation)
    # -------------------------------------------------------------------------
    iris_01 = wrap_app_shell(
        app_key="1099-iris-converter",
        window_sub="Tax Year 2026 IRS FIRE -> IRIS Workstation",
        badge_text="Zero Cloud SSN Upload · Local",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Filing Pipeline</div>
            <div class="nav-item active"><span>1. Inspect FIRE File</span><span class="nav-count">342</span></div>
            <div class="nav-item"><span>2. Tie-Out Totals</span><span class="nav-count">OK</span></div>
            <div class="nav-item"><span>3. IRIS CSV &amp; XML</span><span class="nav-count">4</span></div>
            <div class="nav-item"><span>4. Round-Trip Check</span></div>
          </div>
          <div>
            <div class="nav-group-label">Supported Forms (7)</div>
            <div class="nav-item active"><span>1099-NEC</span><span class="nav-count">218</span></div>
            <div class="nav-item"><span>1099-MISC</span><span class="nav-count">74</span></div>
            <div class="nav-item"><span>1099-INT / DIV</span><span class="nav-count">50</span></div>
            <div class="nav-item"><span>1099-R / K / B</span><span class="nav-count">0</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#38BDF8;">100% Air-Gapped Privacy</strong><br>
            SSNs, EINs, and recipient pay totals never leave your Windows PC.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#0284C7;">IRS Pub. 1220 FIRE &rarr; IRIS Conversion</div>
              <div class="page-title">TY2026_Northstar_1099_FIRE.fire</div>
              <div class="page-desc">750-byte fixed-width Pub. 1220 file verified &middot; Ready for 100-row IRIS portal CSV batches &amp; IRIS XML</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Export Tie-Out JSON</div>
              <div class="btn btn-primary">Generate IRIS Batches</div>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi"><div class="kpi-label">FIRE Record Layout</div><div class="kpi-val">750 B</div><div class="kpi-sub">T / A / B / C / F valid</div></div>
            <div class="kpi"><div class="kpi-label">Payee 'B' Records</div><div class="kpi-val">342</div><div class="kpi-sub">Across 3 form types</div></div>
            <div class="kpi"><div class="kpi-label">IRIS Portal Splits</div><div class="kpi-val">4 CSVs</div><div class="kpi-sub">Max 100 rows per file</div></div>
            <div class="kpi"><div class="kpi-label">SSN Cloud Exposure</div><div class="kpi-val" style="color:#0284C7;">None</div><div class="kpi-sub">Offline local memory only</div></div>
          </div>
          <div class="card" style="flex:1;">
            <div class="card-head">
              <span class="card-title">Parsed Payee 'B' Records (TIN Masked in Preview)</span>
              <span class="card-meta">Tax Year 2026 · Payer: Northstar Logistics Inc. (EIN **-***4812)</span>
            </div>
            <table>
              <thead>
                <tr><th>Seq</th><th>Form</th><th>Recipient Name</th><th>Masked TIN</th><th>State</th><th>Box 1 / Gross</th><th>Validation</th></tr>
              </thead>
              <tbody>
                <tr><td class="mono">0001</td><td><span class="tag tag-info">1099-NEC</span></td><td><strong>Cascade Freight LLC</strong></td><td class="mono">**-***8921</td><td class="mono">WA</td><td class="mono">$48,750.00</td><td><span class="tag tag-ok">IRIS Ready</span></td></tr>
                <tr><td class="mono">0002</td><td><span class="tag tag-info">1099-NEC</span></td><td><strong>Summit Dispatch Services</strong></td><td class="mono">**-***3410</td><td class="mono">OR</td><td class="mono">$31,200.00</td><td><span class="tag tag-ok">IRIS Ready</span></td></tr>
                <tr><td class="mono">0003</td><td><span class="tag tag-info">1099-NEC</span></td><td><strong>Clearwater Maintenance Co</strong></td><td class="mono">***-**-6104</td><td class="mono">ID</td><td class="mono">$14,980.50</td><td><span class="tag tag-ok">IRIS Ready</span></td></tr>
                <tr><td class="mono">0004</td><td><span class="tag tag-neutral">1099-MISC</span></td><td><strong>Harbor Commercial Leasing</strong></td><td class="mono">**-***7745</td><td class="mono">WA</td><td class="mono">$62,400.00</td><td><span class="tag tag-ok">IRIS Ready</span></td></tr>
                <tr><td class="mono">0005</td><td><span class="tag tag-neutral">1099-INT</span></td><td><strong>Pacific Note Holders Trust</strong></td><td class="mono">**-***1198</td><td class="mono">CO</td><td class="mono">$8,425.15</td><td><span class="tag tag-ok">IRIS Ready</span></td></tr>
                <tr><td class="mono">0006</td><td><span class="tag tag-info">1099-NEC</span></td><td><strong>Ironwood Safety Consulting</strong></td><td class="mono">***-**-9023</td><td class="mono">UT</td><td class="mono">$22,600.00</td><td><span class="tag tag-ok">IRIS Ready</span></td></tr>
              </tbody>
            </table>
          </div>
        """,
        status_left="<strong>VergeDocs 1099 IRIS Converter v1.0.0</strong> &middot; Tax Year 2026 IRS IRIS schema &middot; .fire / .1099 associations active",
        status_right="Zero SSN uploads &middot; vergedocs.com",
    )

    iris_02 = wrap_app_shell(
        app_key="1099-iris-converter",
        window_sub="Automated Payer Control Totals & Tie-Out",
        badge_text="Control Totals Matched",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Filing Pipeline</div>
            <div class="nav-item"><span>1. Inspect FIRE File</span><span class="nav-count">342</span></div>
            <div class="nav-item active"><span>2. Tie-Out Totals</span><span class="nav-count">OK</span></div>
            <div class="nav-item"><span>3. IRIS CSV &amp; XML</span><span class="nav-count">4</span></div>
            <div class="nav-item"><span>4. Round-Trip Check</span></div>
          </div>
          <div>
            <div class="nav-group-label">Reconciliation Checks</div>
            <div class="nav-item active"><span>C-Record Control Sum</span><span class="nav-count">0.00</span></div>
            <div class="nav-item"><span>F-Record End Count</span><span class="nav-count">PASS</span></div>
            <div class="nav-item"><span>TIN Format &amp; State</span><span class="nav-count">PASS</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#38BDF8;">Penny-Exact Tie-Out</strong><br>
            Reconciles every FIRE 'C' control total against generated IRIS CSV and XML sums before filing.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#0284C7;">CPA &amp; Payroll Tie-Out Reconciliation</div>
              <div class="page-title">FIRE Source vs. IRIS Output Control Totals</div>
              <div class="page-desc">Zero-variance check across all 342 recipients &middot; Variance: $0.00 across every box</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Print Sign-Off PDF</div>
              <div class="btn btn-primary">Save Tie-Out Report</div>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi"><div class="kpi-label">FIRE Control Total</div><div class="kpi-val">$2,841,920</div><div class="kpi-sub">From Pub. 1220 'C' records</div></div>
            <div class="kpi"><div class="kpi-label">IRIS Output Total</div><div class="kpi-val">$2,841,920</div><div class="kpi-sub">Sum of 4 CSV + 1 XML</div></div>
            <div class="kpi"><div class="kpi-label">Net Variance</div><div class="kpi-val" style="color:#059669;">$0.00</div><div class="kpi-sub">Penny-exact match</div></div>
            <div class="kpi"><div class="kpi-label">Federal Withheld</div><div class="kpi-val">$18,450</div><div class="kpi-sub">Box 4 verified exact</div></div>
          </div>
          <div class="card" style="flex:1;">
            <div class="card-head">
              <span class="card-title">Form-by-Form Control Reconciliation</span>
              <span class="card-meta">Ready for CPA workpaper attachment</span>
            </div>
            <table>
              <thead>
                <tr><th>Form Type</th><th>Payees</th><th>FIRE 'C' Total</th><th>IRIS Batch Sum</th><th>Variance</th><th>Batch Files</th><th>Status</th></tr>
              </thead>
              <tbody>
                <tr><td><strong>1099-NEC (Box 1)</strong></td><td class="mono">218</td><td class="mono">$1,964,310.00</td><td class="mono">$1,964,310.00</td><td class="mono">$0.00</td><td class="mono">3 CSVs (100/100/18)</td><td><span class="tag tag-ok">Matched</span></td></tr>
                <tr><td><strong>1099-MISC (Box 1 Rents)</strong></td><td class="mono">74</td><td class="mono">$712,840.00</td><td class="mono">$712,840.00</td><td class="mono">$0.00</td><td class="mono">1 CSV (74 rows)</td><td><span class="tag tag-ok">Matched</span></td></tr>
                <tr><td><strong>1099-INT (Box 1 Interest)</strong></td><td class="mono">32</td><td class="mono">$94,210.45</td><td class="mono">$94,210.45</td><td class="mono">$0.00</td><td class="mono">1 CSV (32 rows)</td><td><span class="tag tag-ok">Matched</span></td></tr>
                <tr><td><strong>1099-DIV (Box 1a Ord.)</strong></td><td class="mono">18</td><td class="mono">$70,560.00</td><td class="mono">$70,560.00</td><td class="mono">$0.00</td><td class="mono">1 CSV (18 rows)</td><td><span class="tag tag-ok">Matched</span></td></tr>
                <tr><td><strong>Federal Tax Withheld</strong></td><td class="mono">14</td><td class="mono">$18,450.00</td><td class="mono">$18,450.00</td><td class="mono">$0.00</td><td class="mono">Included in all</td><td><span class="tag tag-ok">Matched</span></td></tr>
              </tbody>
            </table>
          </div>
        """,
        status_left="<strong>Reconciliation Passed</strong> &middot; All T/A/B/C/K/F record control totals reconciled to $0.00",
        status_right="VergeDocs 1099 IRIS Converter &middot; Offline",
    )

    iris_03 = wrap_app_shell(
        app_key="1099-iris-converter",
        window_sub="IRIS Portal 100-Row CSV & IRIS XML Validator",
        badge_text="Schema Validated · TY2026",
        sidebar_html="""
          <div>
            <div class="nav-group-label">Filing Pipeline</div>
            <div class="nav-item"><span>1. Inspect FIRE File</span><span class="nav-count">342</span></div>
            <div class="nav-item"><span>2. Tie-Out Totals</span><span class="nav-count">OK</span></div>
            <div class="nav-item active"><span>3. IRIS CSV &amp; XML</span><span class="nav-count">PASS</span></div>
            <div class="nav-item"><span>4. Round-Trip Check</span></div>
          </div>
          <div>
            <div class="nav-group-label">Generated Files</div>
            <div class="nav-item active"><span>1099NEC_batch_01.csv</span><span class="nav-count">100</span></div>
            <div class="nav-item"><span>1099NEC_batch_02.csv</span><span class="nav-count">100</span></div>
            <div class="nav-item"><span>1099NEC_batch_03.csv</span><span class="nav-count">18</span></div>
            <div class="nav-item"><span>TY2026_IRIS_A2A.xml</span><span class="nav-count">XML</span></div>
          </div>
          <div class="sidebar-footer">
            <strong style="color:#38BDF8;">Portal &amp; A2A Ready</strong><br>
            Outputs both 100-row IRIS Taxpayer Portal CSVs and IRS IRIS A2A XML schemas locally.
          </div>
        """,
        main_html="""
          <div class="header-row">
            <div>
              <div class="page-kicker" style="color:#0284C7;">IRS IRIS Output &amp; Schema Validation</div>
              <div class="page-title">IRIS CSV Batches &amp; A2A XML Ready for Filing</div>
              <div class="page-desc">Automatically split into IRS-compliant 100-row CSV files plus validated IRIS XML transmission</div>
            </div>
            <div class="cta-group">
              <div class="btn btn-secondary">Verify Round-Trip to FIRE</div>
              <div class="btn btn-primary">Open Filing Folder</div>
            </div>
          </div>
          <div class="split-2">
            <div class="card">
              <div class="card-head">
                <span class="card-title">Generated IRS IRIS Deliverables</span>
                <span class="card-meta">All files written strictly to local disk</span>
              </div>
              <table>
                <thead><tr><th>Output Artifact</th><th>Rows</th><th>Format</th><th>Schema Check</th></tr></thead>
                <tbody>
                  <tr><td class="mono">1099NEC_batch_01.csv</td><td class="mono">100</td><td>IRIS Portal CSV</td><td><span class="tag tag-ok">Valid</span></td></tr>
                  <tr><td class="mono">1099NEC_batch_02.csv</td><td class="mono">100</td><td>IRIS Portal CSV</td><td><span class="tag tag-ok">Valid</span></td></tr>
                  <tr><td class="mono">1099NEC_batch_03.csv</td><td class="mono">18</td><td>IRIS Portal CSV</td><td><span class="tag tag-ok">Valid</span></td></tr>
                  <tr><td class="mono">1099MISC_batch_01.csv</td><td class="mono">74</td><td>IRIS Portal CSV</td><td><span class="tag tag-ok">Valid</span></td></tr>
                  <tr><td class="mono">1099INT_DIV_batch_01.csv</td><td class="mono">50</td><td>IRIS Portal CSV</td><td><span class="tag tag-ok">Valid</span></td></tr>
                  <tr><td class="mono">TY2026_IRIS_A2A.xml</td><td class="mono">342</td><td>IRIS A2A XML</td><td><span class="tag tag-ok">XSD Valid</span></td></tr>
                </tbody>
              </table>
            </div>
            <div class="card">
              <div class="card-head">
                <span class="card-title">IRS IRIS XML Preview (TIN Redacted)</span>
                <span class="card-meta">UTF-8 · Bidirectional Round-Trip Verified</span>
              </div>
              <div class="code-pane">&lt;IRStructuredTransmission taxYear="2026"&gt;
  &lt;TransmitterHeader&gt;
    &lt;EntityName&gt;Northstar Logistics Inc.&lt;/EntityName&gt;
    &lt;FormCount&gt;342&lt;/FormCount&gt;
    &lt;SubmissionChannel&gt;IRIS-A2A&lt;/SubmissionChannel&gt;
  &lt;/TransmitterHeader&gt;
  &lt;Form1099NECGroup count="218"&gt;
    &lt;Form1099NECRecord seq="1"&gt;
      &lt;RecipientName&gt;Cascade Freight LLC&lt;/RecipientName&gt;
      &lt;RecipientTIN&gt;**-***8921&lt;/RecipientTIN&gt;
      &lt;NonemployeeCompAmt&gt;48750.00&lt;/NonemployeeCompAmt&gt;
      &lt;StateCd&gt;WA&lt;/StateCd&gt;
    &lt;/Form1099NECRecord&gt;
  &lt;/Form1099NECGroup&gt;
&lt;/IRStructuredTransmission&gt;</div>
            </div>
          </div>
        """,
        status_left="<strong>Schema Validated</strong> &middot; 5 IRIS CSV batches + 1 IRIS A2A XML verified &middot; Zero network calls",
        status_right="VergeDocs 1099 IRIS Converter &middot; v1.0.0",
    )

    return {
        "vergedocs-studio": [
            ("01-multi-format-workbench.png", studio_01),
            ("02-batch-format-exporter.png", studio_02),
            ("03-offline-format-inspector.png", studio_03),
        ],
        "publisher-rescue": [
            ("01-folder-migration-workstation.png", pub_01),
            ("02-eol-audit-report.png", pub_02),
            ("03-batch-verification-log.png", pub_03),
        ],
        "1099-iris-converter": [
            ("01-fire-to-iris-workstation.png", iris_01),
            ("02-tie-out-reconciliation.png", iris_02),
            ("03-iris-xml-schema-validator.png", iris_03),
        ],
    }


def save_clean_png(raw_png: bytes, out_path: Path, expected_size: tuple[int, int]) -> None:
    """Normalize PNG via Pillow to exact dimensions and strip any auxiliary metadata."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(BytesIO(raw_png)) as im:
        img = im.convert("RGBA")
        if img.size != expected_size:
            img = img.resize(expected_size, Image.Resampling.LANCZOS)
        # Re-create fresh image buffer to guarantee zero stray PNG tEXt/iTXt chunks
        clean = Image.new("RGBA", expected_size)
        clean.paste(img, (0, 0))
        clean.save(out_path, format="PNG", optimize=True)


def render_html_to_png(page: Page, html: str, width: int, height: int, out_path: Path) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.set_content(html, wait_until="load")
    raw = page.screenshot(type="png", full_page=False)
    save_clean_png(raw, out_path, (width, height))


def generate_all(apps: list[str] | None = None) -> list[Path]:
    selected = apps or list(APP_THEMES.keys())
    screenshots = get_screenshots_spec()
    generated: list[Path] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(device_scale_factor=1)
        page = context.new_page()

        for app_key in selected:
            assets_dir = MSIX_ROOT / app_key / "assets"
            shots_dir = MSIX_ROOT / app_key / "screenshots"

            for filename, width, height, kind in ICON_SPECS:
                html = build_icon_html(app_key, width, height, kind)
                out_path = assets_dir / filename
                render_html_to_png(page, html, width, height, out_path)
                generated.append(out_path)

            for filename, html in screenshots[app_key]:
                out_path = shots_dir / filename
                render_html_to_png(page, html, 1366, 768, out_path)
                generated.append(out_path)

        browser.close()

    return generated


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate clean-room icons and 1366x768 screenshots for VergeDocs MSIX apps."
    )
    parser.add_argument(
        "--app",
        action="append",
        choices=list(APP_THEMES.keys()),
        help="Optional app key(s) to generate (default: all 3 apps).",
    )
    args = parser.parse_args()
    paths = generate_all(args.app)
    print(f"Generated {len(paths)} clean-room visual assets under {MSIX_ROOT}")
    for p in paths:
        with Image.open(p) as im:
            print(f"  {p.relative_to(MSIX_ROOT).as_posix():56s} {im.size[0]}x{im.size[1]} ({p.stat().st_size:,} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
