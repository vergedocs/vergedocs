#!/usr/bin/env python3
"""Deterministic SEO, Format, Comparison & Technical Guide generator for VergeDocs.

Generates 31 static HTML pages strictly inside C:\\work\\vergedocs\\site\\:
  - 1 Hub page:         /formats/index.html
  - 12 Format pages:    /formats/<slug>/index.html
  - 8 Comparison pages: /compare/<slug>/index.html
  - 10 Rescue guides:   /guides/<slug>/index.html
And updates C:\\work\\vergedocs\\site\\sitemap.xml with all 41 canonical URLs.

Brand: VergeDocs (https://vergedocs.com, support@vergedocs.com, billing@vergedocs.com)
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from seo_data_compare import COMPARISONS
from seo_data_formats import FORMATS
from seo_data_guides import GUIDES

BASE_URL = "https://vergedocs.com"
REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"
PUBLISHED_DATE = "2026-12-09"

EXISTING_SITEMAP_URLS: list[tuple[str, str, str]] = [
    ("/", "weekly", "1.0"),
    ("/playground/", "weekly", "0.95"),
    ("/airgap/", "weekly", "0.9"),
    ("/benchmarks/", "weekly", "0.9"),
    ("/pricing/", "weekly", "0.9"),
    ("/tools/scan-relay/", "monthly", "0.85"),
    ("/tools/publisher-rescue/", "monthly", "0.85"),
    ("/tools/1099-converter/", "monthly", "0.85"),
    ("/privacy/", "yearly", "0.4"),
    ("/terms/", "yearly", "0.4"),
]


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def render_inline_code(text: str) -> str:
    """Convert backtick-wrapped spans to <code class="vd-inline-code"> safely."""
    parts = text.split("`")
    out: list[str] = []
    for idx, chunk in enumerate(parts):
        if idx % 2 == 1:
            out.append(f'<code class="vd-inline-code">{esc(chunk)}</code>')
        else:
            out.append(esc(chunk))
    return "".join(out)


def json_ld_script(payload: dict) -> str:
    raw = json.dumps(payload, indent=2, ensure_ascii=False).replace("</", "<\\/")
    return f'  <script type="application/ld+json">\n{raw}\n  </script>'


def render_header(active_path: str = "") -> str:
    nav_items = [
        ("/playground/", "Playground"),
        ("/airgap/", "Airgap VPC"),
        ("/benchmarks/", "Benchmarks"),
        ("/pricing/", "Pricing"),
        ("/tools/scan-relay/", "Scan Relay"),
        ("/tools/publisher-rescue/", "Publisher Rescue"),
        ("/tools/1099-converter/", "1099 Converter"),
    ]
    desktop_links = "\n".join(
        f'          <li><a href="{href}"{" aria-current=\"page\"" if href == active_path else ""}>{esc(label)}</a></li>'
        for href, label in nav_items
    )
    mobile_links = "\n".join(
        [f'        <li><a href="/">Home</a></li>']
        + [
            f'        <li><a href="{href}"{" aria-current=\"page\"" if href == active_path else ""}>{esc(label)}</a></li>'
            for href, label in nav_items
        ]
        + ['        <li><a href="/formats/">Formats &amp; Guides</a></li>']
    )
    return f"""  <header class="vd-header">
    <div class="vd-container vd-nav">
      <a class="vd-brand" href="/">
        <img src="/assets/vergedocs-mark-dark.svg" alt="" width="26" height="26">
        <span>VergeDocs</span>
      </a>
      <nav aria-label="Primary">
        <ul class="vd-nav-links">
{desktop_links}
        </ul>
      </nav>
      <div class="vd-nav-actions">
        <a class="vd-btn vd-btn--outline-light vd-btn--sm" href="/airgap/">Deploy Airgap</a>
        <a class="vd-btn vd-btn--primary vd-btn--sm" href="/pricing/">View Pricing</a>
      </div>
      <button type="button" class="vd-menu-toggle" data-menu-toggle aria-expanded="false" aria-label="Toggle navigation menu">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="M3 5h14M3 10h14M3 15h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>
        </svg>
      </button>
    </div>
    <div class="vd-mobile-menu" data-mobile-menu>
      <ul>
{mobile_links}
      </ul>
      <div class="vd-btn-row" style="margin-top:0;">
        <a class="vd-btn vd-btn--primary vd-btn--sm" href="/pricing/">View Pricing</a>
        <a class="vd-btn vd-btn--outline-light vd-btn--sm" href="/airgap/">Deploy Airgap</a>
      </div>
    </div>
  </header>"""


def render_footer() -> str:
    return """  <footer class="vd-footer">
    <div class="vd-container">
      <div class="vd-footer-grid">
        <div>
          <a class="vd-brand" href="/">
            <img src="/assets/vergedocs-mark-dark.svg" alt="" width="24" height="24">
            <span>VergeDocs</span>
          </a>
          <p class="vd-footer-note">
            Precision document parsing, zero-egress Airgap VPC containers, and local migration tools for legacy enterprise file formats.
          </p>
        </div>
        <div class="vd-footer-col">
          <h4>Platform</h4>
          <ul>
            <li><a href="/playground/">Live Playground</a></li>
            <li><a href="/formats/">Formats &amp; Guides</a></li>
            <li><a href="/pricing/#cloud">Cloud API + MCP</a></li>
            <li><a href="/airgap/">VergeDocs Airgap</a></li>
            <li><a href="/benchmarks/">Benchmarks</a></li>
            <li><a href="/pricing/#suite">VergeDocs Suite</a></li>
            <li><a href="/pricing/">All Pricing</a></li>
          </ul>
        </div>
        <div class="vd-footer-col">
          <h4>Migration Tools</h4>
          <ul>
            <li><a href="/tools/scan-relay/">Scan Relay</a></li>
            <li><a href="/tools/publisher-rescue/">Publisher Rescue</a></li>
            <li><a href="/tools/1099-converter/">1099 Converter</a></li>
          </ul>
        </div>
        <div class="vd-footer-col">
          <h4>Company &amp; Legal</h4>
          <ul>
            <li><a href="/privacy/">Privacy Policy</a></li>
            <li><a href="/terms/">Terms of Service</a></li>
            <li><a href="mailto:support@vergedocs.com">support@vergedocs.com</a></li>
            <li><a href="mailto:billing@vergedocs.com">billing@vergedocs.com</a></li>
          </ul>
        </div>
      </div>
      <div class="vd-footer-bottom">
        <span>&copy; 2026 VergeDocs. All rights reserved.</span>
        <span>vergedocs.com &middot; api.vergedocs.com</span>
      </div>
    </div>
  </footer>"""


def render_document(
    *,
    title: str,
    description: str,
    canonical_path: str,
    og_type: str,
    json_ld_blocks: list[dict],
    body_html: str,
    active_path: str = "",
) -> str:
    canonical = f"{BASE_URL}{canonical_path}"
    ld_html = "\n".join(json_ld_script(b) for b in json_ld_blocks)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="{esc(og_type)}">
  <meta property="og:url" content="{esc(canonical)}">
  <link rel="stylesheet" href="/assets/style.css">
{ld_html}
</head>
<body>
{render_header(active_path)}

  <main>
{body_html}
  </main>

{render_footer()}

  <script src="/assets/app.js" defer></script>
</body>
</html>
"""


def render_breadcrumbs(crumbs: list[tuple[str, str | None]]) -> str:
    items: list[str] = []
    for idx, (label, href) in enumerate(crumbs):
        if idx > 0:
            items.append('<span class="vd-breadcrumb-sep" aria-hidden="true">/</span>')
        if href:
            items.append(f'<a href="{esc(href)}">{esc(label)}</a>')
        else:
            items.append(f'<span aria-current="page">{esc(label)}</span>')
    return f'        <nav class="vd-breadcrumb" aria-label="Breadcrumb">{"".join(items)}</nav>'


def breadcrumb_ld(crumbs: list[tuple[str, str | None]], current_path: str) -> dict:
    elements = []
    for pos, (label, href) in enumerate(crumbs, start=1):
        url = f"{BASE_URL}{href or current_path}"
        elements.append(
            {
                "@type": "ListItem",
                "position": pos,
                "name": label,
                "item": url,
            }
        )
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": elements,
    }


def faq_ld(faqs: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in faqs
        ],
    }


def render_faqs_section(faqs: list[tuple[str, str]], eyebrow: str = "Technical FAQ") -> str:
    items = []
    for idx, (q, a) in enumerate(faqs):
        open_attr = " open" if idx == 0 else ""
        items.append(
            f"""          <details class="vd-faq-item"{open_attr}>
            <summary>{esc(q)}</summary>
            <div class="vd-faq-body"><p>{render_inline_code(a)}</p></div>
          </details>"""
        )
    items_html = "\n".join(items)
    return f"""    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">{esc(eyebrow)}</span>
          <h2 class="vd-h2">Frequently asked engineering questions.</h2>
        </div>
        <div class="vd-faq-list">
{items_html}
        </div>
      </div>
    </section>"""


def render_related_section(related_links: list[tuple[str, str]]) -> str:
    cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">Related Reference</span>
            <h3 class="vd-h3">{esc(label)}</h3>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="{esc(href)}">Read reference &rarr;</a>
            </div>
          </article>"""
        for label, href in related_links
    )
    return f"""    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Continue Exploring</span>
          <h2 class="vd-h2">Related formats, comparisons, and rescue guides.</h2>
        </div>
        <div class="vd-grid-3">
{cards}
        </div>
      </div>
    </section>"""


def render_bottom_cta(
    *,
    eyebrow: str,
    heading: str,
    lead: str,
    primary_cta: tuple[str, str],
    secondary_cta: tuple[str, str],
) -> str:
    return f"""    <section class="vd-section vd-section--cypress">
      <div class="vd-container">
        <div class="vd-section-head vd-section-head--center" style="margin-bottom:0;">
          <span class="vd-eyebrow">{esc(eyebrow)}</span>
          <h2 class="vd-h2">{esc(heading)}</h2>
          <p class="vd-lead">{esc(lead)}</p>
          <div class="vd-btn-row" style="justify-content:center;">
            <a class="vd-btn vd-btn--primary" href="{esc(primary_cta[1])}">{esc(primary_cta[0])}</a>
            <a class="vd-btn vd-btn--outline-light" href="{esc(secondary_cta[1])}">{esc(secondary_cta[0])}</a>
          </div>
        </div>
      </div>
    </section>"""


# ---------------------------------------------------------------------------
# 1. Hub Page (/formats/index.html)
# ---------------------------------------------------------------------------


def build_hub_page() -> str:
    canonical_path = "/formats/"
    title = "Formats, Comparisons & Technical Rescue Guides — VergeDocs"
    description = (
        "Complete technical directory of VergeDocs native enterprise format specs (.mpp, .xer, .vsdx, .pub, "
        ".mdb, .accdb, .pst, .msg, .wpd, .ods, .xps, IRS FIRE 1099), parser comparisons, and IT rescue guides."
    )

    format_cards = "\n".join(
        f"""          <article class="vd-card">
            <div class="vd-card-meta-row">
              <span class="vd-pill-mono">{esc(f['ext'])}</span>
              <span class="vd-pill-muted">{esc(f['category'])}</span>
            </div>
            <h3 class="vd-h3">{esc(f['short_name'])}</h3>
            <p>{esc(f['description'])}</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/formats/{esc(f['slug'])}/">View format spec &rarr;</a>
            </div>
          </article>"""
        for f in FORMATS
    )

    compare_cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">{esc(c['category'])}</span>
            <h3 class="vd-h3">VergeDocs vs {esc(c['competitor'])}</h3>
            <p>{esc(c['description'])}</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/compare/{esc(c['slug'])}/">Read comparison &rarr;</a>
            </div>
          </article>"""
        for c in COMPARISONS
    )

    guide_cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">{esc(g['category'])}</span>
            <h3 class="vd-h3">{esc(g['title'].replace(' — VergeDocs', ''))}</h3>
            <p>{esc(g['description'])}</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/guides/{esc(g['slug'])}/">Open technical guide &rarr;</a>
            </div>
          </article>"""
        for g in GUIDES
    )

    crumbs = [("Home", "/"), ("Formats & Guides", None)]
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>Technical Reference Directory · 30 Deep Guides</span>
        <h1 class="vd-h1">Enterprise Formats, Comparisons &amp; Rescue Guides.</h1>
        <p class="vd-lead">
          Binary file specifications, honest head-to-head parser comparisons, and step-by-step migration playbooks for the proprietary formats that break standard AI pipelines and IT fleets.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="#formats">12 Format Specs</a>
          <a class="vd-btn vd-btn--outline-light" href="#comparisons">8 Comparisons</a>
          <a class="vd-btn vd-btn--outline-light" href="#guides">10 Rescue Guides</a>
        </div>
        <div class="vd-hero-meta">
          <span><strong>Open Core:</strong> 13 Native Formats (MIT)</span>
          <span><strong>Airgap VPC:</strong> 19 Total Formats · 0 Egress</span>
          <span><strong>Desktop Tools:</strong> Scan Relay · Publisher Rescue · 1099</span>
        </div>
      </div>
    </section>

    <section id="formats" class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">01 · Binary &amp; Structured Format Specifications</span>
          <h2 class="vd-h2">12 legacy enterprise formats, decoded deterministically.</h2>
          <p class="vd-lead">
            Exact magic headers, container structures, RAG failure modes, CLI/Docker examples, and structured JSON schemas for each supported format.
          </p>
        </div>
        <div class="vd-grid-3">
{format_cards}
        </div>
      </div>
    </section>

    <section id="comparisons" class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">02 · Honest Head-to-Head Comparisons</span>
          <h2 class="vd-h2">Where each tool shines — and where VergeDocs fits.</h2>
          <p class="vd-lead">
            Straightforward engineering trade-offs with zero fabricated competitor benchmarks. Use PDF OCR tools where they shine, and VergeDocs where deterministic legacy parsing and zero-egress VPC execution matter.
          </p>
        </div>
        <div class="vd-grid-2">
{compare_cards}
        </div>
      </div>
    </section>

    <section id="guides" class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">03 · Error Resolution &amp; Migration Playbooks</span>
          <h2 class="vd-h2">10 step-by-step enterprise rescue guides.</h2>
          <p class="vd-lead">
            Copy-paste commands, PowerShell/Python checklists, and zero-cloud compliance architectures for urgent 2026 migrations and air-gapped AI pipelines.
          </p>
        </div>
        <div class="vd-grid-2">
{guide_cards}
        </div>
      </div>
    </section>

{render_bottom_cta(
    eyebrow="Test Locally or Deploy Offline",
    heading="Try client-side parsing in your browser or launch VergeDocs Airgap.",
    lead="Inspect Primavera .xer, IRS FIRE 1099, and .eml threads locally with zero uploads, or deploy vergedocs/airgap inside your private VPC.",
    primary_cta=("Try Live Playground", "/playground/"),
    secondary_cta=("Deploy Airgap VPC", "/airgap/"),
)}"""

    collection_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": f"{BASE_URL}{canonical_path}",
        "isPartOf": {"@type": "WebSite", "name": "VergeDocs", "url": BASE_URL},
    }

    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld, breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 2. Format Pages (/formats/<slug>/index.html)
# ---------------------------------------------------------------------------


def build_format_page(fmt: dict) -> str:
    canonical_path = f"/formats/{fmt['slug']}/"
    crumbs = [("Home", "/"), ("Formats & Guides", "/formats/"), (fmt["short_name"], None)]

    spec_items = "\n".join(
        f"""          <div class="vd-spec-item">
            <span class="vd-spec-label">{esc(k)}</span>
            <span class="vd-spec-val{" vd-spec-val--accent" if k in ("Magic Header", "Measured Benchmark", "Record Width") else ""}">{esc(v)}</span>
          </div>"""
        for k, v in fmt["specs"].items()
    )

    fail_cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">Failure Mode 0{idx}</span>
            <h3 class="vd-h3">{esc(heading)}</h3>
            <p>{render_inline_code(body)}</p>
          </article>"""
        for idx, (heading, body) in enumerate(fmt["why_rag_fails"], start=1)
    )

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container vd-hero-grid">
        <div>
{render_breadcrumbs(crumbs)}
          <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>{esc(fmt['category'])} &middot; {esc(fmt['tier_badge'])}</span>
          <h1 class="vd-h1">{esc(fmt['h1'])}</h1>
          <p class="vd-lead">{render_inline_code(fmt['lead'])}</p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--primary" href="{esc(fmt['primary_cta'][1])}">{esc(fmt['primary_cta'][0])} &rarr;</a>
            <a class="vd-btn vd-btn--outline-light" href="{esc(fmt['secondary_cta'][1])}">{esc(fmt['secondary_cta'][0])}</a>
          </div>
        </div>

        <div class="vd-spec-grid" aria-label="Binary and container specification summary">
{spec_items}
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Why Standard RAG Parsers Fail</span>
          <h2 class="vd-h2">What breaks when you feed {esc(fmt['ext'])} into generic loaders.</h2>
          <p class="vd-lead">
            PDF-first ingestion stacks assume visual pages or plain XML. Proprietary enterprise formats require structure-aware binary and record-level decoding.
          </p>
        </div>
        <div class="vd-grid-3">
{fail_cards}
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--dark">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Working CLI, API &amp; Airgap Examples</span>
          <h2 class="vd-h2">Extract {esc(fmt['ext'])} into deterministic JSON &amp; Markdown.</h2>
          <p class="vd-lead">{render_inline_code(fmt['code_tabs_note'])}</p>
        </div>
        <div class="vd-grid-2">
          <div class="vd-code-box">
            <div class="vd-code-head">
              <span>CLI / Docker / HTTP Extraction</span>
              <button type="button" class="vd-copy-btn" data-copy-target="#fmt-cmd-code">Copy</button>
            </div>
            <pre id="fmt-cmd-code"><code>{esc(fmt['code_snippet'])}</code></pre>
          </div>
          <div class="vd-code-box">
            <div class="vd-code-head">
              <span>Structured JSON Output Example</span>
              <button type="button" class="vd-copy-btn" data-copy-target="#fmt-json-code">Copy</button>
            </div>
            <pre id="fmt-json-code"><code>{esc(fmt['json_example'])}</code></pre>
          </div>
        </div>
      </div>
    </section>

{render_faqs_section(fmt['faqs'])}
{render_related_section(fmt['related_links'])}
{render_bottom_cta(
    eyebrow="Honest Deployment Boundaries",
    heading="Run locally in Open Core, ephemerally in Cloud API, or 100% offline in Airgap VPC.",
    lead="VergeDocs clearly separates zero-retention cloud requests from zero-egress self-hosted Docker containers verified with offline Ed25519 keys.",
    primary_cta=fmt["primary_cta"],
    secondary_cta=fmt["secondary_cta"],
)}"""

    software_ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": f"VergeDocs {fmt['short_name']} Extractor",
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Linux, Windows, macOS, Docker",
        "url": f"{BASE_URL}{canonical_path}",
        "description": fmt["description"],
        "publisher": {"@type": "Organization", "name": "VergeDocs", "url": BASE_URL},
        "offers": {
            "@type": "Offer",
            "price": "0",
            "priceCurrency": "USD",
            "description": "MIT Open Core SDK/CLI available free; Commercial Airgap VPC and standalone desktop tools available.",
        },
    }

    return render_document(
        title=fmt["title"],
        description=fmt["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[software_ld, faq_ld(fmt["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 3. Comparison Pages (/compare/<slug>/index.html)
# ---------------------------------------------------------------------------


def build_compare_page(cmp: dict) -> str:
    canonical_path = f"/compare/{cmp['slug']}/"
    crumbs = [("Home", "/"), ("Formats & Guides", "/formats/#comparisons"), (f"vs {cmp['competitor']}", None)]

    comp_bullets = "\n".join(f"              <li>{render_inline_code(item)}</li>" for item in cmp["competitor_shines"])
    vd_bullets = "\n".join(f"              <li>{render_inline_code(item)}</li>" for item in cmp["vergedocs_wins"])

    rows_html = "\n".join(
        f"""              <tr>
                <td><strong>{esc(dim)}</strong></td>
                <td>{render_inline_code(vd_val)}</td>
                <td>{render_inline_code(comp_val)}</td>
              </tr>"""
        for dim, vd_val, comp_val in cmp["table_rows"]
    )

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>{esc(cmp['category'])}</span>
        <h1 class="vd-h1">{esc(cmp['h1'])}</h1>
        <p class="vd-lead">{render_inline_code(cmp['lead'])}</p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="{esc(cmp['primary_cta'][1])}">{esc(cmp['primary_cta'][0])} &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="{esc(cmp['secondary_cta'][1])}">{esc(cmp['secondary_cta'][0])}</a>
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Fair Engineering Trade-Offs</span>
          <h2 class="vd-h2">Where {esc(cmp['competitor'])} shines vs. where VergeDocs wins.</h2>
          <p class="vd-lead">
            Every tool in an enterprise document stack has a clear lane. Here is an honest breakdown so your team chooses the right architecture without marketing spin.
          </p>
        </div>
        <div class="vd-grid-2">
          <article class="vd-card">
            <span class="vd-card-tag">Where {esc(cmp['competitor'])} Shines</span>
            <h3 class="vd-h3">Choose {esc(cmp['competitor'])} when:</h3>
            <ul class="vd-list">
{comp_bullets}
            </ul>
          </article>
          <article class="vd-card vd-card--featured">
            <span class="vd-card-tag">Where VergeDocs Wins</span>
            <h3 class="vd-h3">Choose VergeDocs when:</h3>
            <ul class="vd-list">
{vd_bullets}
            </ul>
          </article>
        </div>
        <div class="vd-callout" style="margin-top:28px;">
          <strong>Architecture Takeaway:</strong> {render_inline_code(cmp['architecture_note'])}
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Feature &amp; Architecture Matrix</span>
          <h2 class="vd-h2">VergeDocs vs {esc(cmp['competitor'])} side by side.</h2>
          <p class="vd-lead">
            Competitor latencies are intentionally omitted rather than guessed; VergeDocs latencies reference our reproducible open benchmark corpus (<a href="/benchmarks/" style="color:var(--vd-steel);text-decoration:underline;">view methodology</a>).
          </p>
        </div>
        <div class="vd-table-wrap">
          <table class="vd-table">
            <thead>
              <tr>
                <th>Dimension</th>
                <th>VergeDocs</th>
                <th>{esc(cmp['competitor'])}</th>
              </tr>
            </thead>
            <tbody>
{rows_html}
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--dark">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Implementation Snippet</span>
          <h2 class="vd-h2">Drop-in example for production pipelines.</h2>
        </div>
        <div class="vd-code-box" style="max-width:860px;">
          <div class="vd-code-head">
            <span>VergeDocs Reference Snippet</span>
            <button type="button" class="vd-copy-btn" data-copy-target="#cmp-code">Copy</button>
          </div>
          <pre id="cmp-code"><code>{esc(cmp['code_snippet'])}</code></pre>
        </div>
      </div>
    </section>

{render_faqs_section(cmp['faqs'])}
{render_related_section(cmp['related_links'])}
{render_bottom_cta(
    eyebrow="Verify With Your Own Files",
    heading="Inspect real extraction output or evaluate VergeDocs Airgap offline.",
    lead="Zero credit card required for the browser Playground or MIT Open Core CLI. Offline Ed25519 Airgap keys available for private VPC pilots.",
    primary_cta=cmp["primary_cta"],
    secondary_cta=cmp["secondary_cta"],
)}"""

    article_ld = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": cmp["title"],
        "description": cmp["description"],
        "datePublished": PUBLISHED_DATE,
        "dateModified": PUBLISHED_DATE,
        "url": f"{BASE_URL}{canonical_path}",
        "author": {"@type": "Organization", "name": "VergeDocs", "url": BASE_URL},
        "publisher": {"@type": "Organization", "name": "VergeDocs", "url": BASE_URL},
    }

    return render_document(
        title=cmp["title"],
        description=cmp["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[article_ld, faq_ld(cmp["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 4. Technical Rescue & Migration Guides (/guides/<slug>/index.html)
# ---------------------------------------------------------------------------


def build_guide_page(guide: dict) -> str:
    canonical_path = f"/guides/{guide['slug']}/"
    short_crumb = guide["slug"].replace("-", " ").title()
    crumbs = [("Home", "/"), ("Formats & Guides", "/formats/#guides"), (short_crumb, None)]

    step_blocks = []
    for idx, (st_title, st_body, st_code) in enumerate(guide["steps"], start=1):
        code_id = f"guide-step-{idx}"
        step_blocks.append(
            f"""          <li class="vd-step-card">
            <div class="vd-step-head">
              <span class="vd-step-num">0{idx}</span>
              <h3 class="vd-h3">{esc(st_title)}</h3>
            </div>
            <p>{render_inline_code(st_body)}</p>
            <div class="vd-code-box">
              <div class="vd-code-head">
                <span>Step 0{idx} Command / Config</span>
                <button type="button" class="vd-copy-btn" data-copy-target="#{code_id}">Copy</button>
              </div>
              <pre id="{code_id}"><code>{esc(st_code)}</code></pre>
            </div>
          </li>"""
        )
    steps_html = "\n".join(step_blocks)

    checklist_items = "\n".join(
        f"            <li>{render_inline_code(item)}</li>" for item in guide["checklist"]
    )

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>{esc(guide['category'])} &middot; {esc(guide['read_time'])}</span>
        <h1 class="vd-h1">{guide['h1']}</h1>
        <p class="vd-lead">{render_inline_code(guide['lead'])}</p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="{esc(guide['primary_cta'][1])}">{esc(guide['primary_cta'][0])} &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="{esc(guide['secondary_cta'][1])}">{esc(guide['secondary_cta'][0])}</a>
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-callout" style="margin-bottom:40px;max-width:860px;">
          <strong>{esc(guide['summary_box'][0])}:</strong> {esc(guide['summary_box'][1])}
        </div>

        <div class="vd-section-head">
          <span class="vd-eyebrow">Step-by-Step Procedure</span>
          <h2 class="vd-h2">Implementation walkthrough &amp; commands.</h2>
        </div>
        <ol class="vd-step-list" style="max-width:860px;">
{steps_html}
        </ol>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Production Readiness</span>
          <h2 class="vd-h2">Verification &amp; troubleshooting checklist.</h2>
        </div>
        <div class="vd-card" style="max-width:860px;">
          <ul class="vd-list" style="margin-top:0;">
{checklist_items}
          </ul>
        </div>
      </div>
    </section>

{render_faqs_section(guide['faqs'])}
{render_related_section(guide['related_links'])}
{render_bottom_cta(
    eyebrow="Ready to Deploy",
    heading="Run cleanly on your own hardware or private VPC.",
    lead="Need purchase-order invoicing, offline Ed25519 Airgap keys, or volume desktop licenses? Reach billing@vergedocs.com directly.",
    primary_cta=guide["primary_cta"],
    secondary_cta=guide["secondary_cta"],
)}"""

    article_ld = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": guide["title"],
        "description": guide["description"],
        "datePublished": PUBLISHED_DATE,
        "dateModified": PUBLISHED_DATE,
        "url": f"{BASE_URL}{canonical_path}",
        "author": {"@type": "Organization", "name": "VergeDocs", "url": BASE_URL},
        "publisher": {"@type": "Organization", "name": "VergeDocs", "url": BASE_URL},
    }

    return render_document(
        title=guide["title"],
        description=guide["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[article_ld, faq_ld(guide["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 5. Sitemap Builder (41 Canonical URLs)
# ---------------------------------------------------------------------------


def build_sitemap_xml() -> tuple[str, int]:
    entries: list[tuple[str, str, str]] = list(EXISTING_SITEMAP_URLS)
    entries.append(("/formats/", "weekly", "0.9"))
    for fmt in FORMATS:
        entries.append((f"/formats/{fmt['slug']}/", "monthly", "0.8"))
    for cmp in COMPARISONS:
        entries.append((f"/compare/{cmp['slug']}/", "monthly", "0.8"))
    for guide in GUIDES:
        entries.append((f"/guides/{guide['slug']}/", "monthly", "0.85"))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for path, changefreq, priority in entries:
        lines.extend(
            [
                "  <url>",
                f"    <loc>{BASE_URL}{path}</loc>",
                f"    <changefreq>{changefreq}</changefreq>",
                f"    <priority>{priority}</priority>",
                "  </url>",
            ]
        )
    lines.append("</urlset>\n")
    return "\n".join(lines), len(entries)


def write_page(rel_path: str, content: str) -> Path:
    target = SITE_DIR / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
    return target


def main() -> None:
    generated: list[Path] = []

    # 1. Hub page
    generated.append(write_page("formats/index.html", build_hub_page()))

    # 2. 12 Format pages
    for fmt in FORMATS:
        generated.append(write_page(f"formats/{fmt['slug']}/index.html", build_format_page(fmt)))

    # 3. 8 Comparison pages
    for cmp in COMPARISONS:
        generated.append(write_page(f"compare/{cmp['slug']}/index.html", build_compare_page(cmp)))

    # 4. 10 Technical rescue guides
    for guide in GUIDES:
        generated.append(write_page(f"guides/{guide['slug']}/index.html", build_guide_page(guide)))

    # 5. Update sitemap.xml
    sitemap_xml, url_count = build_sitemap_xml()
    sitemap_path = SITE_DIR / "sitemap.xml"
    sitemap_path.write_text(sitemap_xml, encoding="utf-8", newline="\n")

    print(f"Generated {len(generated)} HTML pages inside {SITE_DIR}")
    print(f"  - 1 hub page (/formats/)")
    print(f"  - {len(FORMATS)} format pages (/formats/<slug>/)")
    print(f"  - {len(COMPARISONS)} comparison pages (/compare/<slug>/)")
    print(f"  - {len(GUIDES)} technical guide pages (/guides/<slug>/)")
    print(f"Updated {sitemap_path} with {url_count} canonical URLs.")


if __name__ == "__main__":
    main()
