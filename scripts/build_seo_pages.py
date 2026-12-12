#!/usr/bin/env python3
"""Deterministic SEO, Format, Solution, Copier, 1099 & Guide generator for VergeDocs.

Builds static directories and deadline guides in site/ and updates sitemap.xml and llms.txt.

Brand: VergeDocs (https://vergedocs.com, support@vergedocs.com, billing@vergedocs.com)
"""

from __future__ import annotations

from functools import cache
import html
import json
from pathlib import Path
import re
import sys

if not __package__:  # Support both the standalone builder and imports from the test suite.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.seo_deadlines import DEADLINES, Guide
from scripts.seo_data_1099 import GUIDES_1099
from scripts.seo_data_compare import COMPARISONS
from scripts.seo_data_copiers import COPIERS
from scripts.seo_data_formats import FORMATS
from scripts.seo_data_guides import GUIDES
from scripts.seo_data_microtools import MICROTOOLS
from scripts.seo_data_solutions import SOLUTIONS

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
    ("/security/", "weekly", "0.9"),
    ("/roi/", "monthly", "0.85"),
    ("/docs/", "weekly", "0.9"),
    ("/tools/scan-relay/", "monthly", "0.85"),
    ("/tools/publisher-rescue/", "monthly", "0.85"),
    ("/tools/1099-converter/", "monthly", "0.85"),
    ("/tools/iris-error-debugger/", "monthly", "0.85"),
    ("/tools/m365-smtp-fix-generator/", "monthly", "0.85"),
    ("/tools/pub-eol-calculator/", "monthly", "0.85"),
    ("/blog/", "weekly", "0.9"),
    ("/blog/irs-fire-to-iris-2026-750-byte-migration-guide/", "monthly", "0.85"),
    ("/blog/m365-smtp-535-5-7-139-copier-scan-relay-guide/", "monthly", "0.85"),
    ("/blog/deterministic-legacy-document-extraction-benchmarks/", "monthly", "0.85"),
    ("/errors/", "weekly", "0.9"),
    ("/errors/m365-535-5-7-139-smtp-auth-disabled/", "monthly", "0.85"),
    ("/errors/m365-550-5-7-68-direct-send-rejected/", "monthly", "0.85"),
    ("/errors/m365-535-5-7-3-basic-auth-retired/", "monthly", "0.85"),
    ("/errors/m365-scan-attachment-over-3mb-403/", "monthly", "0.85"),
    ("/errors/irs-iris-csv-column-mismatch/", "monthly", "0.85"),
    ("/errors/irs-fire-750-byte-record-length/", "monthly", "0.85"),
    ("/errors/irs-iris-100-return-batch-limit/", "monthly", "0.85"),
    ("/errors/irs-iris-tin-name-control-mismatch/", "monthly", "0.85"),
    ("/errors/microsoft-publisher-eol-oct-2026-migration/", "monthly", "0.85"),
    ("/errors/open-pub-files-without-publisher/", "monthly", "0.85"),
    ("/privacy/", "yearly", "0.4"),
    ("/terms/", "yearly", "0.4"),
]

FORMAT_WIDGET_EXT: dict[str, str] = {
    "ms-project-mpp": "mpp",
    "ms-publisher-pub": "pub",
    "primavera-p6-xer": "xer",
    "ms-visio-vsdx": "vsdx",
    "ms-access-mdb": "mdb",
    "ms-access-accdb": "accdb",
    "outlook-pst": "pst",
    "outlook-msg": "msg",
    "wordperfect-wpd": "wpd",
    "opendocument-ods": "ods",
    "xps-oxps": "xps",
    "irs-fire-1099": "1099",
}


ORGANIZATION = {
    "@type": "Organization",
    "@id": BASE_URL + "/#organization",
    "name": "VergeDocs",
    "url": BASE_URL + "/",
}
WEBSITE = {
    "@type": "WebSite",
    "@id": BASE_URL + "/#website",
    "name": "VergeDocs",
    "url": BASE_URL + "/",
}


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


def render_header(wave_one: bool = False) -> str:
    nav_items = [
        ("/tools/1099-converter/", "1099 Converter"),
        ("/tools/scan-relay/", "Scan Relay"),
        ("/tools/publisher-rescue/", "Publisher Rescue"),
        ("/pricing/#suite", "Studio"),
        ("/errors/", "Free Tools"),
        ("/pricing/", "Pricing"),
    ]
    desktop_links = "\n".join(
        f'          <li><a href="{href}">{esc(label)}</a></li>' for href, label in nav_items
    )
    mobile_items = [("/", "Home")] + nav_items if wave_one else nav_items
    mobile_links = "\n".join(
        f'        <li><a href="{href}">{esc(label)}</a></li>' for href, label in mobile_items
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
        <a class="vd-btn vd-btn--primary vd-btn--sm" href="/pricing/">Free Tools &amp; Pricing</a>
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
        <a class="vd-btn vd-btn--primary vd-btn--sm" href="/pricing/">Free Tools &amp; Pricing</a>
      </div>
    </div>
  </header>"""


def render_footer(wave_one: bool = False) -> str:
    if wave_one:
        return """  <footer class="vd-footer">
    <div class="vd-container">
      <a class="vd-brand" href="/">VergeDocs</a>
      <div class="vd-btn-row">
        <a href="/pricing/">Pricing</a>
        <a href="/privacy/">Privacy</a>
        <a href="/terms/">Terms</a>
        <a href="mailto:support@vergedocs.com">Support</a>
        <span>© 2026 VergeDocs</span>
      </div>
    </div>
  </footer>"""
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
          <h4>Platform &amp; Portals</h4>
          <ul>
            <li><a href="/playground/">Live Playground</a></li>
            <li><a href="/airgap/">VergeDocs Airgap</a></li>
            <li><a href="/security/">Security &amp; Trust</a></li>
            <li><a href="/docs/">Documentation</a></li>
            <li><a href="/roi/">ROI Calculator</a></li>
            <li><a href="/benchmarks/">Benchmarks</a></li>
            <li><a href="/pricing/">All Pricing</a></li>
          </ul>
        </div>
        <div class="vd-footer-col">
          <h4>Solutions &amp; Directories</h4>
          <ul>
            <li><a href="/blog/">Engineering Blog</a></li>
            <li><a href="/formats/">Format Directory</a></li>
            <li><a href="/solutions/">Industry Solutions</a></li>
            <li><a href="/guides/">Technical Guides</a></li>
            <li><a href="/compare/">Parser Comparisons</a></li>
            <li><a href="/copiers/">Copier scan-to-email guides</a></li>
            <li><a href="/1099/">1099 FIRE-to-IRIS Guides</a></li>
          </ul>
        </div>
        <div class="vd-footer-col">
          <h4>Migration Tools &amp; Legal</h4>
          <ul>
            <li><a href="/tools/scan-relay/">Scan Relay</a></li>
            <li><a href="/tools/publisher-rescue/">Publisher Rescue</a></li>
            <li><a href="/tools/1099-converter/">1099 Converter</a></li>
            <li><a href="/privacy/">Privacy Policy</a></li>
            <li><a href="/terms/">Terms of Service</a></li>
            <li><a href="mailto:support@vergedocs.com">support@vergedocs.com</a></li>
            <li><a href="mailto:billing@vergedocs.com">billing@vergedocs.com</a></li>
          </ul>
        </div>
      </div>
      <div class="vd-footer-bottom">
        <span>© 2026 VergeDocs</span>
        <span>vergedocs.com &middot; api.vergedocs.com</span>
      </div>
    </div>
  </footer>"""


def preview(path: str) -> tuple[str, str]:
    """Use the published 1280 × 720 walkthrough posters for social previews."""
    if any(word in path for word in ("1099", "iris", "irs-fire")):
        product, alt = "1099", "VergeDocs 1099 Converter showing FIRE totals and the IRIS CSV preflight check"
    elif any(word in path for word in ("copier", "scan-relay", "m365", "smtp")):
        product, alt = "scan-relay", "VergeDocs Scan Relay showing how copier email reaches Microsoft 365"
    elif any(word in path for word in ("publisher", "pub-eol", "-pub-")):
        product, alt = "publisher-rescue", "VergeDocs Publisher Rescue showing a folder of archived .pub files"
    else:
        product, alt = "playground", "VergeDocs Playground showing a Visio flowchart and extracted text"
    return f"{BASE_URL}/assets/demos/vergedocs-{product}-demo-poster.png", alt


def social_tags(title: str, description: str, path: str, og_type: str) -> str:
    image, alt = preview(path)
    return f"""  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="{esc(og_type)}">
  <meta property="og:url" content="{esc(BASE_URL + path)}">
  <meta property="og:site_name" content="VergeDocs">
  <meta property="og:image" content="{image}">
  <meta property="og:image:width" content="1280">
  <meta property="og:image:height" content="720">
  <meta property="og:image:alt" content="{esc(alt)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
  <meta name="twitter:image" content="{image}">
  <meta name="twitter:image:alt" content="{esc(alt)}">"""


def render_document(
    *,
    title: str,
    description: str,
    canonical_path: str,
    og_type: str,
    json_ld_blocks: list[dict],
    body_html: str,
    wave_one: bool = False,
    extra_scripts: list[str] | None = None,
    extra_stylesheets: list[str] | None = None,
) -> str:
    canonical = f"{BASE_URL}{canonical_path}"
    ld_html = "\n".join(json_ld_script(b) for b in json_ld_blocks)
    scripts_html = "\n".join(["  <script src=\"/assets/app.js\" defer></script>"] + (extra_scripts or []))
    sheets_html = "".join(f'\n  <link rel="stylesheet" href="{esc(href)}">' for href in (extra_stylesheets or []))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
{social_tags(title, description, canonical_path, og_type)}
  <link rel="stylesheet" href="/assets/style.css">
  <link rel="stylesheet" href="/assets/portals.css">{sheets_html}
{ld_html}
</head>
<body>
{render_header(wave_one)}

  <main>
{body_html}
  </main>

{render_footer(wave_one)}

{scripts_html}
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
                "acceptedAnswer": {"@type": "Answer", "text": a.replace("`", "")},
            }
            for q, a in faqs
        ],
    }


def render_faq_list(faqs: list[tuple[str, str]], expand_first: bool = True) -> str:
    items = []
    for idx, (q, a) in enumerate(faqs):
        open_attr = " open" if expand_first and idx == 0 else ""
        items.append(
            f"""          <details class="vd-faq-item"{open_attr}>
            <summary>{esc(q)}</summary>
            <div class="vd-faq-body"><p>{render_inline_code(a)}</p></div>
          </details>"""
        )
    items_html = "\n".join(items)
    return f"""        <div class="vd-faq-list">
{items_html}
        </div>"""


def render_faqs_section(faqs: list[tuple[str, str]], eyebrow: str = "Technical FAQ") -> str:
    return f"""    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">{esc(eyebrow)}</span>
          <h2 class="vd-h2">Frequently asked engineering questions.</h2>
        </div>
{render_faq_list(faqs)}
      </div>
    </section>"""


def render_related_section(related_links: list[tuple[str, str]]) -> str:
    cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">Related Reference</span>
            <h3 class="vd-h3">{esc(label)}</h3>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="{esc(href)}">{'Studio · $29 Solo / $79 Team' if href == '/pricing/#suite' else 'Read reference &rarr;'}</a>
            </div>
          </article>"""
        for label, href in related_links
    )
    return f"""    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Continue Exploring</span>
          <h2 class="vd-h2">Related formats, solutions, and rescue guides.</h2>
        </div>
        <div class="vd-grid-3">
{cards}
        </div>
      </div>
    </section>"""


def render_inline_waitlist(
    *,
    input_id: str,
    slot: str,
    product: str,
    price: str,
    label_html: str,
    indent: str = "          ",
    submit_label: str = "Lock Launch Price",
) -> str:
    return (
        f'{indent}<form class="vd-inline-waitlist" data-inline-waitlist data-slot="{esc(slot)}" data-product="{esc(product)}" data-price="{esc(price)}" novalidate>\n'
        f'{indent}  <span class="vd-inline-waitlist-label">{label_html}</span>\n'
        f'{indent}  <div class="vd-inline-waitlist-row">\n'
        f'{indent}    <label class="sr-only" for="{esc(input_id)}">Work email address</label>\n'
        f'{indent}    <input id="{esc(input_id)}" type="email" name="email" class="vd-inline-waitlist-input" required autocomplete="email" placeholder="you@company.com">\n'
        f'{indent}    <button type="submit" class="vd-btn vd-btn--primary vd-btn--sm" data-inline-waitlist-submit>{esc(submit_label)}</button>\n'
        f'{indent}  </div>\n'
        f'{indent}  <p class="vd-inline-waitlist-msg" data-inline-waitlist-msg role="status" aria-live="polite" hidden></p>\n'
        f'{indent}</form>'
    )


def render_tool_waitlist(entry: dict, indent: str) -> str:
    waitlist = entry.get("waitlist")
    if not waitlist:
        return ""
    if isinstance(waitlist, dict):
        slot = waitlist["slot"]
        product = waitlist["product"]
        label = waitlist["label"]
        price = waitlist["price"]
        note = waitlist.get("note", "Free Pre-LLC Early Access alert — no payment or subscription created.")
        submit_label = waitlist.get("button", "Request Early Access")
        return "\n" + render_inline_waitlist(
            input_id="launch-email",
            slot=slot,
            product=product,
            price=price,
            label_html=f"<strong>{esc(label)} · {esc(price)}</strong> — {esc(note)}",
            indent=indent,
            submit_label=submit_label,
        )
    tools = {
        "/tools/1099-converter/": ("1099-standard-stripe", "1099 IRIS Converter — Standard", "1099 Standard", "$49"),
        "/tools/publisher-rescue/": ("publisher-rescue-solo-stripe", "Publisher Rescue — Solo", "Publisher Rescue Solo", "$49"),
        "/tools/scan-relay/": ("scan-relay-single-stripe", "Scan Relay — Single Site (Up to 3 MFPs)", "Scan Relay Single Site", "$99"),
    }
    slot, product, label, price = tools[entry["primary_cta"][1]]
    return "\n" + render_inline_waitlist(
        input_id="launch-email", slot=slot, product=f"VergeDocs {product}", price=f"{price} one-time",
        label_html=f"<strong>{label} · {price} one-time</strong> — Get an email when licenses open.",
        indent=indent,
    )


def render_bottom_cta(
    *,
    eyebrow: str,
    heading: str,
    lead: str,
    primary_cta: tuple[str, str],
    secondary_cta: tuple[str, str],
    studio: bool = False,
) -> str:
    lead_html = esc(lead)
    if studio and "/pricing/#suite" in (primary_cta[1], secondary_cta[1]):
        heading = "Open legacy files locally with VergeDocs Studio."
        lead_html = ('View and export individual files across 14 formats, or <a href="/pricing/#tools">'
                     'compare migration tools</a> for 1099 files, copier scans and Publisher archives.')
    return f"""    <section class="vd-section vd-section--cypress">
      <div class="vd-container">
        <div class="vd-section-head vd-section-head--center" style="margin-bottom:0;">
          <span class="vd-eyebrow">{esc(eyebrow)}</span>
          <h2 class="vd-h2">{esc(heading)}</h2>
          <p class="vd-lead">{lead_html}</p>
          <div class="vd-btn-row" style="justify-content:center;">
            <a class="vd-btn vd-btn--primary" href="{esc(primary_cta[1])}">{esc(primary_cta[0])}</a>
            <a class="vd-btn vd-btn--outline-light" href="{esc(secondary_cta[1])}">{esc(secondary_cta[0])}</a>
          </div>
        </div>
      </div>
    </section>"""


def collection_ld_doc(title: str, description: str, canonical_path: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": f"{BASE_URL}{canonical_path}",
        "isPartOf": WEBSITE,
        "publisher": ORGANIZATION,
    }


def tech_article_ld(title: str, description: str, canonical_path: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "@id": f"{BASE_URL}{canonical_path}#article",
        "mainEntityOfPage": {"@type": "WebPage", "@id": BASE_URL + canonical_path},
        "image": preview(canonical_path)[0],
        "headline": title,
        "description": description,
        "datePublished": PUBLISHED_DATE,
        "dateModified": PUBLISHED_DATE,
        "url": f"{BASE_URL}{canonical_path}",
        "author": ORGANIZATION,
        "publisher": ORGANIZATION,
    }


# ---------------------------------------------------------------------------
# 1. Formats Hub (/formats/index.html) & 12 Format Pages (/formats/<slug>/)
# ---------------------------------------------------------------------------


def directory_count(hub: str, entries: list[dict]) -> int:
    return len(entries) + sum(g.path.startswith(f"/{hub}/") for g in DEADLINES)


def build_hub_page() -> str:
    canonical_path = "/formats/"
    title = "Formats, Comparisons, Solutions & Rescue Guides — VergeDocs"
    description = (
        "Complete technical directory of VergeDocs native enterprise format specs (.mpp, .xer, .vsdx, .pub, "
        ".mdb, .accdb, .pst, .msg, .wpd, .ods, .xps, IRS FIRE 1099), industry solutions, copier guides, and 1099 mappings."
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
        for g in GUIDES[:12]
    )

    crumbs = [("Home", "/"), ("Formats & Specs", None)]
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>Technical Reference Directory &middot; {len(FORMATS) + len(COMPARISONS) + len(GUIDES) + len(SOLUTIONS) + len(COPIERS) + len(GUIDES_1099) + len(DEADLINES)} Reference Guides</span>
        <h1 class="vd-h1">Enterprise Formats, Comparisons &amp; Rescue Directories.</h1>
        <p class="vd-lead">
          Binary file specifications, honest head-to-head parser comparisons, industry blueprints, copier M365 SMTP rescue guides, and IRS 1099 FIRE-to-IRIS playbooks.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="#formats">12 Format Specs</a>
          <a class="vd-btn vd-btn--outline-light" href="/solutions/">6 Vertical Solutions</a>
          <a class="vd-btn vd-btn--outline-light" href="/guides/">All {directory_count('guides', GUIDES)} Technical Guides</a>
        </div>
        <div class="vd-hero-meta">
          <span><strong>Copiers:</strong> <a href="/copiers/" style="color:var(--vd-emerald);text-decoration:underline;">{len(COPIERS)} Brand Guides</a></span>
          <span><strong>IRS 1099:</strong> <a href="/1099/" style="color:var(--vd-emerald);text-decoration:underline;">{directory_count('1099', GUIDES_1099)} FIRE/IRIS Guides</a></span>
          <span><strong>Comparisons:</strong> <a href="/compare/" style="color:var(--vd-emerald);text-decoration:underline;">{directory_count('compare', COMPARISONS)} Head-to-Head</a></span>
        </div>
      </div>
    </section>

    <section id="formats" class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">01 &middot; Binary &amp; Structured Format Specifications</span>
          <h2 class="vd-h2">{len(FORMATS)} legacy enterprise formats, decoded deterministically.</h2>
          <p class="vd-lead">
            Exact magic headers, container structures, interactive format inspectors, RAG failure modes, and CLI/Docker examples.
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
          <span class="vd-eyebrow">02 &middot; Honest Head-to-Head Comparisons</span>
          <h2 class="vd-h2">Where each tool shines — and where VergeDocs fits.</h2>
          <p class="vd-lead">
            Straightforward engineering trade-offs with zero fabricated competitor benchmarks.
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
          <span class="vd-eyebrow">03 &middot; Featured Error Resolution &amp; Migration Playbooks</span>
          <h2 class="vd-h2">Featured enterprise rescue guides.</h2>
          <p class="vd-lead">
            Explore Publisher October 2026 EOL migrations, MCP client configs, AI framework wrappers, and air-gapped VPC blueprints.
          </p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--pine" href="/guides/">Browse All {directory_count('guides', GUIDES)} Technical Guides &rarr;</a>
          </div>
        </div>
        <div class="vd-grid-2">
{guide_cards}
        </div>
      </div>
    </section>

{render_bottom_cta(
    eyebrow="Offline Desktop Suite & Live Playground",
    heading="Open legacy formats locally with VergeDocs Studio or test in the browser.",
    lead="Inspect 14 legacy formats 100% offline with VergeDocs Studio ($29–$79 one-time, 30-day money-back guarantee), or test .xer, IRS FIRE 1099, and .eml locally in the Live Playground.",
    primary_cta=("Explore VergeDocs Studio & Tools", "/pricing/#suite"),
    secondary_cta=("Download Studio Free Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-Suite-1.0.0-win64.exe"),
)}"""

    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld_doc(title, description, canonical_path), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


def build_format_page(fmt: dict) -> str:
    canonical_path = f"/formats/{fmt['slug']}/"
    widget_ext = FORMAT_WIDGET_EXT[fmt["slug"]]
    crumbs = [("Home", "/"), ("Formats & Specs", "/formats/"), (fmt["short_name"], None)]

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
          </div>{render_tool_waitlist(fmt, '          ')}
        </div>

        <div class="vd-spec-grid" aria-label="Binary and container specification summary">
{spec_items}
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Interactive Format Inspector</span>
          <h2 class="vd-h2">Inspect live {esc(fmt['short_name'])} extraction output.</h2>
          <p class="vd-lead">
            Preview structured metadata, table schemas, and RAG-ready Markdown output for {esc(fmt['ext'])} locally in your browser &mdash; or open the full <a href="/playground/" style="color:var(--vd-steel);text-decoration:underline;font-weight:600;">zero-upload Live Playground</a>.
          </p>
        </div>
        <div class="vd-format-widget" data-format="{esc(widget_ext)}"></div>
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
    eyebrow="100% Local Offline Execution",
    heading="Inspect and export legacy enterprise files offline — zero cloud uploads.",
    lead="Start with a free offline Windows trial or browser preview. One-time perpetual licenses backed by our 30-day money-back guarantee.",
    primary_cta=fmt["primary_cta"],
    secondary_cta=fmt["secondary_cta"],
)}"""

    software_ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "@id": f"{BASE_URL}{canonical_path}#software",
        "name": f"VergeDocs {fmt['short_name']} Extractor",
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Linux, Windows, macOS, Docker",
        "url": f"{BASE_URL}{canonical_path}",
        "description": fmt["description"],
        "publisher": ORGANIZATION,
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
        json_ld_blocks=[tech_article_ld(fmt["title"], fmt["description"], canonical_path),
                        software_ld, faq_ld(fmt["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
        extra_scripts=['  <script src="/assets/format-widget.js" defer></script>'],
    )


# ---------------------------------------------------------------------------
# 2. Comparisons Hub (/compare/) & 8 Comparison Pages (/compare/<slug>/)
# ---------------------------------------------------------------------------


def build_compare_hub_page() -> str:
    canonical_path = "/compare/"
    title = "VergeDocs comparisons for document parsing and migration"
    description = (
        "Compare options for IRS 1099 preparation, Publisher recovery, Microsoft 365 copier email "
        "and document parsing with tools such as Apache Tika, LlamaParse and Unstructured."
    )
    crumbs = [("Home", "/"), ("Comparisons", None)]
    cards = "\n".join(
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
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>Architecture Trade-Offs &middot; {directory_count('compare', COMPARISONS)} Comparisons</span>
        <h1 class="vd-h1">Honest head-to-head parser &amp; relay comparisons.</h1>
        <p class="vd-lead">
          Every document stack has clear lanes. Compare VergeDocs against PDF OCR engines, JVM libraries, LibreOffice subprocesses, and cloud SMTP relays without marketing spin.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="/benchmarks/">View Public Benchmarks &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="/formats/">Explore Format Specs</a>
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-grid-2">
{cards}
        </div>
      </div>
    </section>

{render_bottom_cta(
    eyebrow="Reproducible Benchmarks",
    heading="Verify extraction invariants on your own files.",
    lead="Test Primavera .xer, IRS FIRE 1099, and .eml locally in the Playground or run our open benchmark corpus.",
    primary_cta=("Try Live Playground", "/playground/"),
    secondary_cta=("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
)}"""
    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld_doc(title, description, canonical_path), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


def build_compare_page(cmp: dict) -> str:
    canonical_path = f"/compare/{cmp['slug']}/"
    crumbs = [("Home", "/"), ("Comparisons", "/compare/"), (f"vs {cmp['competitor']}", None)]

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
        </div>{render_tool_waitlist(cmp, '        ')}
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
    studio=True,
)}"""

    return render_document(
        title=cmp["title"],
        description=cmp["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[tech_article_ld(cmp["title"], cmp["description"], canonical_path), faq_ld(cmp["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 3. Guides Hub (/guides/) & 45 Technical Guides (/guides/<slug>/)
# ---------------------------------------------------------------------------


def build_guides_hub_page() -> str:
    canonical_path = "/guides/"
    title = f"Technical Rescue, Publisher EOL, MCP & RAG Guides ({directory_count('guides', GUIDES)}) — VergeDocs"
    description = (
        "Step-by-step guides to Publisher recovery, Microsoft 365 copier email, "
        "MCP clients, AI framework integrations and private document retrieval."
    )
    crumbs = [("Home", "/"), ("Technical Guides", None)]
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
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>Engineering Playbooks &middot; {directory_count('guides', GUIDES)} Guides</span>
        <h1 class="vd-h1">Technical Rescue, Publisher EOL &amp; MCP Setup Guides.</h1>
        <p class="vd-lead">
          Copy-paste commands, MCP client configs, AI framework loaders, and zero-egress compliance architectures for 2026 enterprise migrations.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="/docs/">View API &amp; MCP Docs &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="/formats/">Format Directory</a>
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-grid-2">
{guide_cards}
        </div>
      </div>
    </section>

{render_bottom_cta(
    eyebrow="Specialized Directories",
    heading="Need copier settings or IRS 1099 box mappings?",
    lead="Browse 30 brand/model M365 SMTP rescue guides or IRS FIRE-to-IRIS mapping & rejection guides.",
    primary_cta=("30 Copier Rescue Guides", "/copiers/"),
    secondary_cta=("IRS 1099 Guides", "/1099/"),
)}"""
    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld_doc(title, description, canonical_path), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


def build_guide_page(guide: dict) -> str:
    calculator = ""
    if guide.get("waitlist") and guide["primary_cta"][1] == "/tools/publisher-rescue/":
        calculator = '\n          <a class="vd-btn vd-btn--outline-light" href="/tools/pub-eol-calculator/">Calculate Publisher Migration Costs (Free)</a>'
    canonical_path = f"/guides/{guide['slug']}/"
    short_crumb = guide["slug"].replace("-", " ").title()
    crumbs = [("Home", "/"), ("Technical Guides", "/guides/"), (short_crumb, None)]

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
          <a class="vd-btn vd-btn--outline-light" href="{esc(guide['secondary_cta'][1])}">{esc(guide['secondary_cta'][0])}</a>{calculator}
        </div>{render_tool_waitlist(guide, '        ')}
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
    studio=True,
)}"""

    return render_document(
        title=guide["title"],
        description=guide["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[tech_article_ld(guide["title"], guide["description"], canonical_path), faq_ld(guide["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 4. Solutions Hub (/solutions/) & 6 Vertical Solution Pages (/solutions/<slug>/)
# ---------------------------------------------------------------------------


def build_solutions_hub_page() -> str:
    canonical_path = "/solutions/"
    title = "Industry Solutions — Legal, Construction, Healthcare, Defense, Tax & MSP — VergeDocs"
    description = (
        "Sector-specific document parsing, zero-egress Airgap VPCs, and local migration blueprints for Legal eDiscovery, "
        "Construction Scheduling, Healthcare, Defense ITAR, Accounting/1099, and MSP Copier Fleets."
    )
    crumbs = [("Home", "/"), ("Industry Solutions", None)]
    cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">{esc(s['category'])}</span>
            <h3 class="vd-h3">{esc(s['industry'])}</h3>
            <p>{esc(s['description'])}</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/solutions/{esc(s['slug'])}/">View vertical blueprint &rarr;</a>
            </div>
          </article>"""
        for s in SOLUTIONS
    )
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>Industry Vertical Blueprints &middot; {len(SOLUTIONS)} Sectors</span>
        <h1 class="vd-h1">Legacy document infrastructure tailored to your compliance posture.</h1>
        <p class="vd-lead">
          See how legal, capital-project, healthcare, defense, CPA, and MSP engineering teams deploy VergeDocs with clear data boundaries.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="/security/">Review Security Posture &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="/roi/">Calculate ROI</a>
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-grid-2">
{cards}
        </div>
      </div>
    </section>

{render_bottom_cta(
    eyebrow="Evaluate Offline or Estimate Savings",
    heading="Compare costs for local document processing.",
    lead="Estimate infrastructure costs or compare one-time Studio licenses for desktop use.",
    primary_cta=("Open ROI Calculator", "/roi/"),
    secondary_cta=("Studio · $29 Solo / $79 Team", "/pricing/#suite"),
)}"""
    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld_doc(title, description, canonical_path), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


def build_solution_page(sol: dict) -> str:
    canonical_path = f"/solutions/{sol['slug']}/"
    crumbs = [("Home", "/"), ("Industry Solutions", "/solutions/"), (sol["industry"], None)]

    spec_items = "\n".join(
        f"""          <div class="vd-spec-item">
            <span class="vd-spec-label">{esc(k)}</span>
            <span class="vd-spec-val">{esc(v)}</span>
          </div>"""
        for k, v in sol["metrics"].items()
    )

    pain_cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">Operational Bottleneck 0{idx}</span>
            <h3 class="vd-h3">{esc(heading)}</h3>
            <p>{render_inline_code(body)}</p>
          </article>"""
        for idx, (heading, body) in enumerate(sol["pain_points"], start=1)
    )

    step_blocks = []
    for idx, (st_title, st_body, st_code) in enumerate(sol["workflow_steps"], start=1):
        code_id = f"sol-step-{idx}"
        step_blocks.append(
            f"""          <li class="vd-step-card">
            <div class="vd-step-head">
              <span class="vd-step-num">0{idx}</span>
              <h3 class="vd-h3">{esc(st_title)}</h3>
            </div>
            <p>{render_inline_code(st_body)}</p>
            <div class="vd-code-box">
              <div class="vd-code-head">
                <span>Reference Command</span>
                <button type="button" class="vd-copy-btn" data-copy-target="#{code_id}">Copy</button>
              </div>
              <pre id="{code_id}"><code>{esc(st_code)}</code></pre>
            </div>
          </li>"""
        )
    steps_html = "\n".join(step_blocks)

    fmt_cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">Core Format</span>
            <h3 class="vd-h3">{esc(label)}</h3>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="{esc(href)}">Inspect format spec &rarr;</a>
            </div>
          </article>"""
        for label, href in sol["recommended_formats"]
    )

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container vd-hero-grid">
        <div>
{render_breadcrumbs(crumbs)}
          <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>{esc(sol['category'])}</span>
          <h1 class="vd-h1">{esc(sol['h1'])}</h1>
          <p class="vd-lead">{render_inline_code(sol['lead'])}</p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--primary" href="{esc(sol['primary_cta'][1])}">{esc(sol['primary_cta'][0])} &rarr;</a>
            <a class="vd-btn vd-btn--outline-light" href="{esc(sol['secondary_cta'][1])}">{esc(sol['secondary_cta'][0])}</a>
          </div>{render_tool_waitlist(sol, '          ')}
        </div>
        <div class="vd-spec-grid" aria-label="Sector deployment profile">
{spec_items}
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Why Generic Pipelines Stall</span>
          <h2 class="vd-h2">Domain challenges solved for {esc(sol['industry'])}.</h2>
        </div>
        <div class="vd-grid-3">
{pain_cards}
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Deployment Blueprint</span>
          <h2 class="vd-h2">Three steps to production inside your perimeter.</h2>
        </div>
        <ol class="vd-step-list" style="max-width:860px;">
{steps_html}
        </ol>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Recommended Format Specifications</span>
          <h2 class="vd-h2">Key formats for {esc(sol['industry'])}.</h2>
        </div>
        <div class="vd-grid-3">
{fmt_cards}
        </div>
      </div>
    </section>

{render_faqs_section(sol['faqs'])}
{render_related_section(sol['related_links'])}
{render_bottom_cta(
    eyebrow="Deploy With Confidence",
    heading="Start locally or request an offline Airgap VPC pilot.",
    lead="Review our Security & Trust Center or compute TCO inside the interactive ROI Calculator.",
    primary_cta=sol["primary_cta"],
    secondary_cta=sol["secondary_cta"],
    studio=True,
)}"""

    return render_document(
        title=sol["title"],
        description=sol["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[tech_article_ld(sol["title"], sol["description"], canonical_path), faq_ld(sol["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 5. Copiers Hub (/copiers/) & 30 Brand/Model M365 SMTP Rescue Pages (/copiers/<slug>/)
# ---------------------------------------------------------------------------


@cache
def product_ld(slug: str) -> dict:
    """Use the authored product page as the source of software IDs and prices."""
    page = (SITE_DIR / "tools" / slug / "index.html").read_text(encoding="utf-8")
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    app, = (node for node in map(json.loads, blocks) if node["@type"] == "SoftwareApplication")
    return app


def offer_summary(slug: str, separator: str = ", ") -> str:
    return separator.join(f"{offer['name']} ${offer['price']}" for offer in product_ld(slug)["offers"])


def build_copiers_hub_page() -> str:
    canonical_path = "/copiers/"
    title = f"Microsoft 365 scan to email for {len(COPIERS)} copier models | VergeDocs"
    description = (
        "Find your copier’s SMTP menu, interpret its job report and compare Microsoft 365 "
        "delivery settings for errors 535 5.7.139 and 550 5.7.68."
    )
    crumbs = [("Home", "/"), ("Copier Scan Rescue", None)]
    faqs = [
        ("Which address should I allow for a network scanner?",
         "Identify the system that opens the SMTP connection. A standalone copier usually sends from its own network interface. A capture application may send from a workstation or server."),
        ("Can I use Scan Relay on a network that mandates STARTTLS?",
         "The example listener accepts plaintext SMTP on a restricted LAN. If policy requires encrypted transport from the scanner, use a TLS-capable endpoint. Graph HTTPS protects only the onward connection."),
    ]
    cards = "\n".join(
        f"""          <article class="vd-card">
            <div class="vd-card-meta-row">
              <span class="vd-pill-mono">{esc(c['brand'])}</span>
              <span class="vd-pill-muted">535 &amp; 550 Fix</span>
            </div>
            <h3 class="vd-h3">{esc(c['family'])}</h3>
            <p>{esc(c['topic'])}.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/copiers/{esc(c['slug'])}/">Open model fix &rarr;</a>
            </div>
          </article>"""
        for c in COPIERS
    )
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>Microsoft 365 mail diagnostics &middot; {len(COPIERS)} Model Guides</span>
        <h1 class="vd-h1">Fix Microsoft 365 <code>535 5.7.139</code> &amp; <code>550 5.7.68</code> across every office copier fleet.</h1>
        <p class="vd-lead">Match the controller and firmware to a guide below. Start with the job report, then compare the saved SMTP fields with a working route.</p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--outline-light" href="/tools/m365-smtp-fix-generator/">Free M365 SMTP fix generator</a>
          <a class="vd-btn vd-btn--primary" href="/tools/scan-relay/">Open Scan Relay Wizard ($99&ndash;$625) &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe">Download Free Windows Trial (.exe)</a>
          <a class="vd-btn vd-btn--outline-light" href="/tools/m365-smtp-fix-generator/">Generate an M365 SMTP Fix (Free)</a>
        </div>
{render_inline_waitlist(
    input_id="wl-copiers-hub-email",
    slot="scan-relay-single-stripe",
    product="VergeDocs Scan Relay",
    price="$99–$625 one-time",
    label_html="<strong>Early Jan 2027 Launch Alert:</strong> Lock $99 Single Site / $149 Office / $625 MSP one-time pricing.",
    indent="        ",
)}
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-callout" style="margin-bottom:32px;">
          <strong>Which route failed?</strong> Read the <a href="/blog/m365-smtp-535-5-7-139-copier-scan-relay-guide/">Microsoft 365 copier troubleshooting guide</a> to distinguish rejected credentials from blocked Direct Send.
        </div>
        <div class="vd-grid-3">
{cards}
        </div>
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head"><h2 class="vd-h2">Choosing a scan route</h2></div>
{render_faq_list(faqs, expand_first=False)}
      </div>
    </section>
{render_bottom_cta(
    eyebrow="One-Time Perpetual License · 30-Day Money-Back Guarantee",
    heading="Plan a local Scan Relay deployment.",
    lead="Single Site ($99, 3 MFPs), Office ($149, 15 MFPs), Multi-Site ($290, 250 MFPs), or MSP Unlimited ($625) — runs strictly on your LAN with free 10-scan Windows trial.",
    primary_cta=("Open Scan Relay Diagnostic Wizard", "/tools/scan-relay/"),
    secondary_cta=("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe"),
)}"""
    models = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Microsoft 365 copier guides",
        "numberOfItems": len(COPIERS),
        "itemListElement": [
            {"@type": "ListItem", "position": position, "name": c["family"],
             "url": f"{BASE_URL}/copiers/{c['slug']}/"}
            for position, c in enumerate(COPIERS, start=1)
        ],
    }
    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld_doc(title, description, canonical_path), breadcrumb_ld(crumbs, canonical_path),
                        product_ld("scan-relay"), faq_ld(faqs), models],
        body_html=body_html,
    )


def build_copier_page(copier: dict) -> str:
    slug = copier["slug"]
    canonical_path = f"/copiers/{slug}/"
    model = copier["model"]
    title = f"{model} scan to email for Microsoft 365 | VergeDocs"
    port = copier["port"]
    description = f"{copier['topic']}. Configure {model} for a local SMTP relay on TCP {port}."
    crumbs = [("Home", "/"), ("Copier Scan Rescue", "/copiers/"), (model, None)]
    generator = f"/tools/m365-smtp-fix-generator/?brand={slug.split('-')[0]}"
    subnet = f"10.42.{copier['subnet']}"
    host, client = f"{subnet}.10", f"{subnet}.41"
    sender = copier["sender"]
    settings = [host, str(port), "Off for this isolated LAN only", "None · source IP restricted", sender]
    config = {
        "smtp": {"host": host, "port": port, "allowed_ips": [client]},
        "graph": {"default_sender": sender, "force_default_sender": True},
    }
    faqs = copier["faqs"]

    def rows(pairs):
        return "\n".join(f"              <tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in pairs)

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container vd-hero-grid">
        <div>
{render_breadcrumbs(crumbs)}
          <span class="vd-eyebrow">Microsoft 365 · Scan to email</span>
          <h1 class="vd-h1">{esc(model)} scan to email</h1>
          <p class="vd-lead">{esc(copier['lead'])}</p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--outline-light" href="{esc(generator)}">Free M365 SMTP fix generator</a>
            <a class="vd-btn vd-btn--primary" href="/tools/scan-relay/">Open Scan Relay Wizard ($99–$625) &rarr;</a>
            <a class="vd-btn vd-btn--outline-light" href="https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe">Download Free Windows Trial (.exe)</a>
            <a class="vd-btn vd-btn--outline-light" href="{esc(generator)}">Generate an M365 SMTP Fix (Free)</a>
          </div>
{render_inline_waitlist(
    input_id=f"wl-copier-{copier['slug']}-email",
    slot="scan-relay-single-stripe",
    product=f"VergeDocs Scan Relay ({copier['brand']})",
    price="$99–$625 one-time",
    label_html="<strong>Early Jan 2027 Launch Alert:</strong> Lock $99 Single Site / $149 Office / $625 MSP one-time pricing.",
    indent="          ",
)}
        </div>

        <div class="vd-spec-grid" aria-label="Copier diagnostic summary">
          <div class="vd-spec-item">
            <span class="vd-spec-label">Model family</span>
            <span class="vd-spec-val">{esc(copier['family'])}</span>
          </div>
          <div class="vd-spec-item">
            <span class="vd-spec-label">Admin path</span>
            <span class="vd-spec-val">{esc(copier['menu'])}</span>
          </div>
          <div class="vd-spec-item">
            <span class="vd-spec-label">Example route</span>
            <span class="vd-spec-val">{client} → {host} · TCP {port}</span>
          </div>
        </div>
      </div>
    </section>
    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head"><h2 class="vd-h2">{esc(copier['topic'])}</h2></div>
        <div class="vd-table-wrap">
          <table class="vd-table">
            <thead><tr><th scope="col">Result</th><th scope="col">What to check</th></tr></thead>
            <tbody>
{rows(copier['diagnostics'])}
            </tbody>
          </table>
        </div>
        <p>Check the installed firmware against the model-specific manual. See the <a href="{esc(copier['reference'])}">reference for {esc(model.split()[0])} administrators</a>. Related models may use different labels or codes.</p>
      </div>
    </section>
    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head"><h2 class="vd-h2">{esc(model)} mail settings</h2></div>
        <p>{esc(copier['menu'])}</p>
        <p>Use these example values only on an isolated network that permits unencrypted SMTP. If the device requires TLS, keep that policy and use a compatible encrypted endpoint.</p>
        <div class="vd-table-wrap">
          <table class="vd-table">
            <thead><tr><th scope="col">Control</th><th scope="col">Example value</th></tr></thead>
            <tbody>
{rows(zip(copier['controls'], settings, strict=True))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head"><h2 class="vd-h2">Scan Relay configuration for {esc(model)}</h2></div>
        <p>Merge these fields into <code>relay.json</code> after configuring Graph in the wizard. Replace {host} with the listener interface, {client} with the reserved source and {esc(sender)} with your authorized mailbox.</p>
        <div class="vd-code-box">
          <div class="vd-code-head">
            <span>{esc(model)} · relay.json</span>
            <button type="button" class="vd-copy-btn" data-copy-target="#copier-step-3">Copy</button>
          </div>
          <pre id="copier-step-3"><code>{html.escape(json.dumps(config, indent=2), quote=False)}</code></pre>
        </div>
        <p>Restrict TCP {port} to {client}. Scan Relay sends through Microsoft Graph over HTTPS 443. For <a href="https://learn.microsoft.com/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365">direct submission</a> to smtp.office365.com on 587, check STARTTLS and TLS 1.2 or later.</p>
      </div>
    </section>
    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head"><h2 class="vd-h2">{esc(model)} questions</h2></div>
{render_faq_list(faqs, expand_first=False)}
      </div>
    </section>
    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head"><h2 class="vd-h2">Microsoft 365 delivery</h2></div>
        <p>For 535 5.7.139 or 550 5.7.68, <a href="/blog/m365-smtp-535-5-7-139-copier-scan-relay-guide/">compare SMTP authentication and Direct Send failures</a>.</p>
        <p><a href="/tools/scan-relay/#scan-relay-pricing">VergeDocs Scan Relay for Windows and Linux</a> · {esc(offer_summary("scan-relay", " · "))}</p>
        <p><a href="/solutions/msp-copier-scan-relay/">Fleet deployment</a> · <a href="/copiers/">All copier guides</a></p>
      </div>
    </section>"""
    app = product_ld("scan-relay")
    article = tech_article_ld(title, description, canonical_path)
    article.update(dateModified="2026-12-12", about={"@id": app["@id"]}, citation=[copier["reference"]])
    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[article, breadcrumb_ld(crumbs, canonical_path), app, faq_ld(faqs)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 6. 1099 Hub (/1099/) & 18 IRS Form/Rejection Guides (/1099/<slug>/)
# ---------------------------------------------------------------------------


def build_1099_hub_page() -> str:
    canonical_path = "/1099/"
    title = f"IRS 1099 FIRE-to-IRIS Mappings & Rejection Guides ({directory_count('1099', GUIDES_1099)}) — VergeDocs"
    description = (
        "IRS FIRE closed Nov 19, 2026 (TY 2026 1099-NEC due Feb 1, 2027). Complete field-mapping and rejection guides "
        "for converting IRS Publication 1220 750-byte FIRE files into IRS IRIS CSV/XML offline on Mac & Windows."
    )
    crumbs = [("Home", "/"), ("IRS 1099 FIRE-to-IRIS", None)]
    cards = "\n".join(
        f"""          <article class="vd-card">
            <div class="vd-card-meta-row">
              <span class="vd-pill-mono">{esc(g['form_code'])}</span>
              <span class="vd-pill-muted">{esc(g['kind'])}</span>
            </div>
            <h3 class="vd-h3">{esc(g['title'].replace(' — VergeDocs', ''))}</h3>
            <p>{esc(g['key_boxes'])}</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/1099/{esc(g['slug'])}/">Open 1099 guide &rarr;</a>
            </div>
          </article>"""
        for g in GUIDES_1099
    )
    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>IRS FIRE Closed Nov 19, 2026 &middot; TY 2026 1099-NEC Due Feb 1, 2027 &middot; {directory_count('1099', GUIDES_1099)} Guides</span>
        <h1 class="vd-h1">IRS 1099 FIRE-to-IRIS Form Mappings &amp; Rejection Rescue.</h1>
        <p class="vd-lead">
          <strong>IRS FIRE permanently closed November 19, 2026</strong> (TY 2026 1099-NEC due <strong>Feb 1, 2027</strong>). Validate 750-byte Publication 1220 files, eliminate Excel's exact IRIS rejection (<code>"Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits"</code>), and unlock unlimited unmasked 100-row IRIS CSV/ZIP export <strong>100% natively in your Mac or Windows browser</strong> (zero <code>.exe</code> required) or via the offline Windows app&mdash;<strong>$49 / $149 once</strong> instead of Yearli's <strong>$7.79/form</strong> peak fees or Sovos <strong>$669+/yr</strong>.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="/tools/1099-converter/">Open Browser 1099 Converter ($49 / $149) &rarr;</a>
          <a class="vd-btn vd-btn--outline-light" href="https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe">Download Free Windows Trial (.exe)</a>
          <a class="vd-btn vd-btn--outline-light" href="/tools/iris-error-debugger/">Validate an Existing IRIS CSV (Free)</a>
        </div>
{render_inline_waitlist(
    input_id="wl-1099-hub-email",
    slot="1099-standard-stripe",
    product="VergeDocs 1099 IRIS Converter",
    price="$49–$149 one-time",
    label_html="<strong>Early Jan 2027 Launch Alert:</strong> Lock $49 Standard / $149 Practice (5 seats / firm) before filing week.",
    indent="        ",
)}
      </div>
    </section>

    <section class="vd-section">
      <div class="vd-container">
        <div class="vd-callout" style="margin-bottom:32px;">
          <strong>IRS FIRE Retired Nov 19, 2026 &middot; Mac &amp; Windows Browser-Native Unlock:</strong> Opening CSVs in Excel strips leading zeros from Northeast ZIPs and triggers <code>"Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits"</code>. Convert directly in browser RAM (zero <code>.exe</code> install, zero SSN uploads) or via Windows <code>.exe</code> for <strong>$49 Standard / $149 Practice one-time</strong> vs. Yearli up to <strong>$7.79/form</strong> peak ($1,947/yr for 250 forms) or Sovos <strong>$669+/yr</strong>.
        </div>
        <div class="vd-grid-3">
{cards}
        </div>
      </div>
    </section>

{render_bottom_cta(
    eyebrow="Zero Taxpayer PII Cloud Uploads · 30-Day Money-Back Guarantee",
    heading="Convert unlimited 1099 filings locally on Mac or Windows.",
    lead="$49 Standard or $149 Practice one-time license (vs. Yearli $7.79/form peak or Sovos $669+/yr). Unlock 100% locally in your browser (zero .exe required) or download the Windows trial.",
    primary_cta=("Open Browser 1099 Converter ($49)", "/tools/1099-converter/"),
    secondary_cta=("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe"),
)}"""
    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[collection_ld_doc(title, description, canonical_path), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


def build_1099_page(item: dict) -> str:
    canonical_path = f"/1099/{item['slug']}/"
    crumbs = [("Home", "/"), ("IRS 1099 FIRE-to-IRIS", "/1099/"), (item["form_code"], None)]

    map_rows = "\n".join(
        f"""              <tr>
                <td><span class="vd-pill-mono">{esc(pos)}</span></td>
                <td>{render_inline_code(fire_def)}</td>
                <td>{render_inline_code(iris_def)}</td>
              </tr>"""
        for pos, fire_def, iris_def in item["mapping_rows"]
    )

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container vd-hero-grid">
        <div>
{render_breadcrumbs(crumbs)}
          <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>{esc(item['category'])}</span>
          <h1 class="vd-h1">{item['h1']}</h1>
          <p class="vd-lead">{render_inline_code(item['lead'])}</p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--primary" href="{esc(item['primary_cta'][1])}">{esc(item['primary_cta'][0])} &rarr;</a>
            <a class="vd-btn vd-btn--outline-light" href="{esc(item['secondary_cta'][1])}">{esc(item['secondary_cta'][0])}</a>
            <a class="vd-btn vd-btn--outline-light" href="/tools/iris-error-debugger/">Validate an Existing IRIS CSV (Free)</a>
          </div>
{render_inline_waitlist(
    input_id=f"wl-1099-{item['slug']}-email",
    slot="1099-standard-stripe",
    product=f"VergeDocs 1099 IRIS Converter ({item['form_code']})",
    price="$49–$149 one-time",
    label_html="<strong>Early Jan 2027 Launch Alert:</strong> Lock $49 Standard / $149 Practice (5 seats / firm) before filing week.",
    indent="          ",
)}
        </div>

        <div class="vd-spec-grid" aria-label="IRS 1099 field summary">
          <div class="vd-spec-item">
            <span class="vd-spec-label">Scope / Form</span>
            <span class="vd-spec-val vd-spec-val--accent">{esc(item['form_code'])}</span>
          </div>
          <div class="vd-spec-item">
            <span class="vd-spec-label">Pub. 1220 Spec</span>
            <span class="vd-spec-val">{esc(item['pub1220_type'])}</span>
          </div>
          <div class="vd-spec-item" style="grid-column:span 2;">
            <span class="vd-spec-label">Primary Boxes &amp; Validation Rules</span>
            <span class="vd-spec-val">{esc(item['key_boxes'])}</span>
          </div>
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Pub. 1220 &rarr; IRIS Mapping Reference</span>
          <h2 class="vd-h2">Exact byte offsets and IRIS field targets.</h2>
        </div>
        <div class="vd-table-wrap">
          <table class="vd-table">
            <thead>
              <tr>
                <th>Record / Position</th>
                <th>IRS FIRE Pub. 1220</th>
                <th>IRS IRIS CSV / XML Target</th>
              </tr>
            </thead>
            <tbody>
{map_rows}
            </tbody>
          </table>
        </div>
        <div class="vd-callout" style="margin-top:28px;">
          <strong>Common Filing Pitfall:</strong> {render_inline_code(item['pitfall'])}
        </div>
        <div class="vd-callout" style="margin-top:16px;">
          <strong>IRS FIRE Closed Nov 19, 2026 (TY 2026 1099-NEC Due Feb 1, 2027):</strong> Stop Excel from triggering <code>"Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits"</code> and skip Yearli's <strong>$7.79/form</strong> peak pricing or Sovos <strong>$669+/yr</strong>. <a href="/tools/1099-converter/" style="color:var(--vd-steel);text-decoration:underline;font-weight:600;">VergeDocs 1099 Converter ($49 / $149 once)</a> unlocks <strong>100% browser-native on Mac &amp; Windows</strong> (zero <code>.exe</code> required, WebCrypto Ed25519 offline) or runs via our standalone <a href="https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe" style="color:var(--vd-steel);text-decoration:underline;font-weight:600;">free Windows trial (.exe)</a>.
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--dark">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Local Pre-Filing Verification</span>
          <h2 class="vd-h2">Verify geometry and control tie-outs offline.</h2>
        </div>
        <div class="vd-code-box" style="max-width:860px;">
          <div class="vd-code-head">
            <span>Workstation Local Audit Command</span>
            <button type="button" class="vd-copy-btn" data-copy-target="#code-1099">Copy</button>
          </div>
          <pre id="code-1099"><code>{esc(item['code_snippet'])}</code></pre>
        </div>
      </div>
    </section>

{render_faqs_section(item['faqs'])}
{render_related_section(item['related_links'])}
{render_bottom_cta(
    eyebrow="100% Offline Mac & Windows Browser + .exe · 30-Day Money-Back Guarantee",
    heading="Never upload taxpayer SSNs to third-party conversion websites.",
    lead="IRS FIRE closed Nov 19, 2026. Convert fixed-width 750-byte Pub. 1220 batches into validated 100-row IRIS CSV/ZIP locally in your browser (zero .exe required) or Windows app for $49 / $149 once — vs. Yearli $7.79/form peak or Sovos $669+/yr.",
    primary_cta=item["primary_cta"],
    secondary_cta=item["secondary_cta"],
)}"""

    return render_document(
        title=item["title"],
        description=item["description"],
        canonical_path=canonical_path,
        og_type="article",
        json_ld_blocks=[tech_article_ld(item["title"], item["description"], canonical_path), faq_ld(item["faqs"]), breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


# ---------------------------------------------------------------------------
# 6b. Free Browser-Local Micro-Tools Hub + 6 Micro-Tool Pages
# ---------------------------------------------------------------------------


def build_tools_hub_page() -> str:
    canonical_path = "/tools/"
    canonical = BASE_URL + canonical_path
    title = "Free Browser-Local Redaction, Privacy & Migration Tools | VergeDocs"
    description = (
        "Run 100% browser-local redaction, HIPAA Safe Harbor scanning, PCI-DSS Luhn scrubbing, "
        "log anonymization, FOIA risk triage, and IRS/M365 diagnostics with zero uploads."
    )
    crumbs: list[tuple[str, str | None]] = [("Home", "/"), ("Free Browser Tools", None)]

    micro_cards = "\n".join(
        f"""          <article class="vd-card">
            <span class="vd-card-tag">{esc(t['badge'])}</span>
            <h3 class="vd-h3">{esc(t['short_name'])}</h3>
            <p>{esc(t['llms_summary'])}</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/{esc(t['slug'])}/">Open {esc(t['short_name'])} &rarr;</a>
            </div>
          </article>"""
        for t in MICROTOOLS
    )

    waitlist_html = render_inline_waitlist(
        input_id="wl-tools-hub-email",
        slot="suite-solo-stripe",
        product="VergeDocs Studio Solo",
        price="$29 Solo / $79 Team one-time",
        label_html="<strong>VergeDocs Pre-LLC Early Access</strong> &mdash; Join the waitlist for offline desktop redaction &amp; multi-format parsing (no payment created).",
        indent="        ",
        submit_label="Request Early Access",
    )

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>100% Browser-Local &middot; Zero Data Uploads &middot; Strict CSP</span>
        <h1 class="vd-h1">Free browser-local redaction &amp; troubleshooting tools.</h1>
        <p class="vd-lead">
          Every utility below executes strictly inside your local browser memory with zero network uploads. Mask SSNs and EINs, check HIPAA 18 Safe Harbor identifiers, scrub Luhn-valid cards, anonymize support logs, triage FOIA risk, or sanitize JSON secrets offline.
        </p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="#redaction-tools">Browse 6 Redaction Tools</a>
          <a class="vd-btn vd-btn--outline-light" href="/playground/">Open Multi-Format Playground</a>
        </div>
{waitlist_html}
      </div>
    </section>

    <section id="redaction-tools" class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">6 Browser-Local Micro-Tools &middot; 0 Bytes Uploaded</span>
          <h2 class="vd-h2">PII Redaction, Compliance &amp; Log Sanitization Tools.</h2>
          <p class="vd-lead">Deterministic client-side tools built for accounting, healthcare, payments, legal, and engineering teams.</p>
        </div>
        <div class="vd-grid-3">
{micro_cards}
        </div>
      </div>
    </section>

    <section id="troubleshooting-tools" class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">3 Diagnostic Validators &amp; Calculators</span>
          <h2 class="vd-h2">IRS IRIS, Microsoft 365 &amp; Publisher Migration Utilities.</h2>
        </div>
        <div class="vd-grid-3">
          <article class="vd-card">
            <span class="vd-card-tag">IRS IRIS 1099</span>
            <h3 class="vd-h3">IRIS CSV Error Debugger</h3>
            <p>Validate local 1099 CSV headers, encoding, ZIP leading zeros, TIN formatting, and 100-row portal limits with masked reports.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/iris-error-debugger/">Open IRIS Error Debugger &rarr;</a>
            </div>
          </article>
          <article class="vd-card">
            <span class="vd-card-tag">Microsoft 365 SMTP</span>
            <h3 class="vd-h3">M365 SMTP Fix Generator</h3>
            <p>Diagnose copier scan-to-email failures (535 5.7.139, 550 5.7.68) by brand and generate an actionable remediation checklist.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/m365-smtp-fix-generator/">Open M365 Fix Generator &rarr;</a>
            </div>
          </article>
          <article class="vd-card">
            <span class="vd-card-tag">Publisher EOL</span>
            <h3 class="vd-h3">Publisher Migration Calculator</h3>
            <p>Estimate archive conversion effort and rebuild cost ahead of Microsoft Publisher&apos;s retirement.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/pub-eol-calculator/">Open Migration Calculator &rarr;</a>
            </div>
          </article>
        </div>
      </div>
    </section>

    <section id="migration-products" class="vd-section">
      <div class="vd-container">
        <div class="vd-section-head">
          <span class="vd-eyebrow">Desktop &amp; Local Infrastructure</span>
          <h2 class="vd-h2">Full Local Migration &amp; Multi-Format Tools.</h2>
        </div>
        <div class="vd-grid-3">
          <article class="vd-card">
            <span class="vd-card-tag">Local 1099 Filing Prep</span>
            <h3 class="vd-h3">1099 FIRE-to-IRIS Converter</h3>
            <p>Convert 750-byte IRS FIRE exports into validated 100-row IRIS CSV/ZIP batches locally with zero SSN uploads.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/1099-converter/">Open 1099 Converter &rarr;</a>
            </div>
          </article>
          <article class="vd-card">
            <span class="vd-card-tag">LAN Graph Relay</span>
            <h3 class="vd-h3">Microsoft 365 Scan Relay</h3>
            <p>Bridge legacy office copiers to Microsoft 365 via Microsoft Graph on Windows or Linux without cloud SMTP fees.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/scan-relay/">Open Scan Relay &rarr;</a>
            </div>
          </article>
          <article class="vd-card">
            <span class="vd-card-tag">Offline .pub Recovery</span>
            <h3 class="vd-h3">Publisher Rescue</h3>
            <p>Inspect .pub text in browser RAM or batch-convert Publisher folders to PDF, DOCX, and PPTX locally on Windows.</p>
            <div class="vd-card-links">
              <a class="vd-link-arrow" href="/tools/publisher-rescue/">Open Publisher Rescue &rarr;</a>
            </div>
          </article>
        </div>
      </div>
    </section>"""

    software_ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "@id": canonical + "#software",
        "name": "VergeDocs Free Browser-Local Redaction & Compliance Tools",
        "applicationCategory": "BusinessApplication",
        "operatingSystem": "Web Browser (macOS, Windows, Linux)",
        "url": canonical,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        "description": description,
        "publisher": ORGANIZATION,
    }
    collection_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": canonical + "#webpage",
        "url": canonical,
        "name": title,
        "description": description,
        "isPartOf": WEBSITE,
        "publisher": ORGANIZATION,
        "mainEntity": {"@id": canonical + "#software"},
    }

    return render_document(
        title=title,
        description=description,
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[software_ld, collection_ld, breadcrumb_ld(crumbs, canonical_path)],
        body_html=body_html,
    )


def build_microtool_page(tool: dict) -> str:
    slug = tool["slug"]
    canonical_path = f"/tools/{slug}/"
    canonical = BASE_URL + canonical_path
    image, _ = preview(canonical_path)
    crumbs: list[tuple[str, str | None]] = [
        ("Home", "/"),
        ("Free Browser Tools", "/tools/"),
        (tool["short_name"], None),
    ]

    wl = tool["waitlist"]
    waitlist_html = render_inline_waitlist(
        input_id=f"wl-{slug}-email",
        slot=wl["slot"],
        product=wl["product"],
        price=wl["price"],
        label_html=f"<strong>{esc(wl['label'])} &middot; {esc(wl['price'])}</strong> &mdash; {esc(wl['note'])}",
        indent="          ",
        submit_label=wl["button"],
    )

    other_links = "\n".join(
        f'          <a class="vd-btn vd-btn--outline vd-btn--sm" href="/tools/{esc(other["slug"])}/">{esc(other["short_name"])}</a>'
        for other in MICROTOOLS
        if other["slug"] != slug
    )
    cta_label, cta_href = tool["cta_primary"]

    body_html = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container vd-hero-grid">
        <div>
{render_breadcrumbs(crumbs)}
          <span class="vd-eyebrow"><span class="vd-eyebrow-dot"></span>{esc(tool['eyebrow'])}</span>
          <h1 class="vd-h1">{esc(tool['h1'])}</h1>
          <p class="vd-lead">{esc(tool['lead'])}</p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--primary" href="#tool-workspace">Use Tool Now</a>
            <a class="vd-btn vd-btn--outline-light" href="/tools/">All Free Tools</a>
          </div>
{waitlist_html}
          <div class="vd-hero-meta">
            <span><strong>Network Egress:</strong> 0 Bytes Sent</span>
            <span><strong>Engine:</strong> Pure Browser RAM</span>
            <span><strong>Cost:</strong> Free &middot; No Signup</span>
          </div>
        </div>

        <div class="vd-code-box">
          <div class="vd-code-head">
            <span>{esc(tool['preview_title'])}</span>
          </div>
          <pre tabindex="0"><code>{esc(tool['preview_code'])}</code></pre>
        </div>
      </div>
    </section>

    <section id="tool-workspace" class="vd-section">
      <div class="vd-container">
        <div class="vd-mt-shell">
          <div class="vd-mt-head">
            <div>
              <span class="vd-mt-head-eyebrow">{esc(tool['workspace_eyebrow'])}</span>
              <h2 class="vd-mt-head-title">{esc(tool['workspace_title'])}</h2>
            </div>
            <span class="vd-badge-emerald">0 Bytes Transmitted</span>
          </div>
          <div class="vd-mt-body">
{tool['workspace_html']}
          </div>
        </div>
      </div>
    </section>

    <section class="vd-section vd-section--white">
      <div class="vd-container">
        <div class="vd-cta-band" style="margin-top:0;">
          <span class="vd-eyebrow" style="margin-bottom:10px;"><span class="vd-eyebrow-dot"></span>Pre-LLC Early Access &middot; Zero-Egress Document Tooling</span>
          <h2>{esc(tool['cta_heading'])}</h2>
          <p>{esc(tool['cta_body'])}</p>
          <div class="vd-btn-row">
            <a class="vd-btn vd-btn--primary" href="{esc(cta_href)}">{esc(cta_label)} &rarr;</a>
            <button type="button" class="vd-btn vd-btn--outline-light" data-waitlist-slot="{esc(wl['slot'])}" data-product-name="{esc(wl['product'])}" data-product-price="{esc(wl['price'])}" data-context-note="From {esc(tool['short_name'])}">Request Early Access</button>
          </div>
        </div>
      </div>
    </section>

{render_faqs_section(tool['faqs'], eyebrow=f"{tool['short_name']} FAQ")}

    <aside class="vd-container vd-section--tight" aria-label="Other free browser-local tools">
      <div class="vd-btn-row">
        <strong>Other free tools</strong>
        <a class="vd-btn vd-btn--outline vd-btn--sm" href="/tools/">All Tools Hub</a>
{other_links}
      </div>
    </aside>"""

    software_ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "@id": canonical + "#software",
        "name": tool["app_name"],
        "applicationCategory": tool["category"],
        "operatingSystem": "Web Browser (macOS, Windows, Linux)",
        "url": canonical,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        "description": tool["description"],
        "publisher": ORGANIZATION,
    }
    webpage_ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical + "#webpage",
        "url": canonical,
        "name": tool["title"],
        "description": tool["description"],
        "image": image,
        "isPartOf": WEBSITE,
        "publisher": ORGANIZATION,
        "mainEntity": {"@id": canonical + "#software"},
    }

    return render_document(
        title=tool["title"],
        description=tool["description"],
        canonical_path=canonical_path,
        og_type="website",
        json_ld_blocks=[software_ld, webpage_ld, breadcrumb_ld(crumbs, canonical_path), faq_ld(tool["faqs"])],
        body_html=body_html,
        extra_stylesheets=["/assets/tools/microtools.css"],
        extra_scripts=[f'  <script src="/assets/tools/{slug}.js" defer></script>'],
    )


# ---------------------------------------------------------------------------
# 7. Sitemap Builder (Deduplicated Unique Canonical URLs)
# ---------------------------------------------------------------------------


# Deadline guides share the existing site shell and checkout behavior.
DEADLINE_TOOLS = {
    "tax": ("1099 IRIS Converter", "1099-standard-stripe", "$49", "1099-converter", "iris-validator", "iris-error-debugger", "csv-validator", "Check an IRIS CSV"),
    "practice": ("1099 Practice", "1099-firm-stripe", "$149", "1099-converter", "iris-validator", "iris-error-debugger", "csv-validator", "Check an IRIS CSV"),
    "scan": ("Scan Relay", "scan-relay-single-stripe", "$99", "scan-relay", "fleet-diagnostic", "m365-smtp-fix-generator", "fix-generator", "Generate a copier fix"),
    "pub": ("Publisher Rescue", "publisher-rescue-solo-stripe", "$49", "publisher-rescue", "pub-inspector", "pub-eol-calculator", "eol-calculator", "Estimate migration time"),
}


def deadline_blocks(body: str) -> str:
    blocks = []
    heading = ""
    for block in body.strip().split("\n\n"):
        if block.startswith("# "):
            heading = esc(block[2:])
            blocks.append(f"<h2>{heading}</h2>")
        elif block.startswith("~~~"):
            blocks.append(f'<div class="vd-code-box"><pre tabindex="0"><code>{esc(block[3:])}</code></pre></div>')
        elif "|" in block:
            header, *rows = [line.split("|") for line in block.splitlines()]
            if any(len(row) != len(header) for row in rows):
                raise ValueError(f"Inconsistent columns in {heading}")
            columns = "".join(f'<th scope="col">{esc(label)}</th>' for label in header)
            values = "\n".join(
                "<tr>" + "".join(f"<td>{esc(value)}</td>" for value in row) + "</tr>"
                for row in rows
            )
            blocks.append(f'<div class="vd-table-wrap" tabindex="0" role="region" aria-label="{heading}">'
                          f'<table class="vd-table" style="min-width:560px"><thead><tr>{columns}</tr></thead>\n<tbody>{values}</tbody></table></div>')
        else:
            blocks.append(f"<p>{esc(block)}</p>")
    return "\n          ".join(blocks)


def build_deadline_page(guide: Guide) -> str:
    name, slot, price, tool, widget, utility, anchor, action = DEADLINE_TOOLS[guide.topic]
    tool_label = "1099 IRIS Converter" if guide.topic == "practice" else name
    hub = guide.path.split("/")[1]
    label = {"1099": "1099 guides", "guides": "Guides", "compare": "Comparisons", "errors": "Error guides"}[hub]
    crumbs = [("Home", "/"), (label, f"/{hub}/"), (guide.title, None)]
    season = {"scan": "Microsoft 365 · December 2026", "pub": "Publisher retirement · October 2026"}.get(
        guide.topic, "IRS IRIS · 2026 tax year · 2027 filing season")
    form = render_inline_waitlist(
        input_id="launch-email", slot=slot, product=f"VergeDocs {name}", price=f"{price} one-time",
        label_html=f"<strong>{name} · {price}</strong> &nbsp; Join the launch waitlist.",
    )
    references = "\n".join(f'<li><a href="{esc(url)}">{esc(text)}</a></li>' for text, url in guide.sources)
    title = f"{guide.title} | VergeDocs"
    article = tech_article_ld(title, guide.lead, guide.path)
    article.update(
        datePublished="2026-12-12", dateModified="2026-12-12",
        about={"@id": product_ld(tool)["@id"]},
        citation=[url for _, url in guide.sources],
    )
    body = f"""    <section class="vd-hero vd-hero--compact">
      <div class="vd-container">
{render_breadcrumbs(crumbs)}
        <span class="vd-eyebrow">{season}</span>
        <h1 class="vd-h1" style="max-width:26ch;overflow-wrap:anywhere">{esc(guide.title)}</h1>
        <p class="vd-lead">{esc(guide.lead)}</p>
        <div class="vd-btn-row">
          <a class="vd-btn vd-btn--primary" href="/tools/{tool}/#{widget}">Open {tool_label}</a>
          <a class="vd-btn vd-btn--outline-light" href="/tools/{utility}/#{anchor}">{action} · Free</a>
        </div>
{form}
      </div>
    </section>
    <section class="vd-section">
      <div class="vd-container vd-article-layout">
        <article class="vd-article-body" style="overflow-wrap:anywhere">
          {deadline_blocks(guide.body)}
        </article>
        <aside class="vd-article-aside">
          <div class="vd-toc-card">
            <h3>Reference material</h3>
            <ul class="vd-toc-list">{references}</ul>
          </div>
          <div class="vd-toc-card">
            <h3>VergeDocs tools</h3>
            <ul class="vd-toc-list">
              <li><a href="/tools/{tool}/">{name} overview</a></li>
              <li><a href="/tools/{utility}/">{action}</a></li>
            </ul>
            <div class="vd-btn-row">
              <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" data-checkout-slot="{slot}" data-product-name="VergeDocs {name}" data-product-price="{price} one-time">Get {name} · {price}</button>
            </div>
          </div>
        </aside>
      </div>
    </section>"""
    return render_document(title=title, description=guide.lead,
                           canonical_path=guide.path, og_type="article", wave_one=True,
                           json_ld_blocks=[article, breadcrumb_ld(crumbs, guide.path)], body_html=body)


def deadline_links(hub: str, page: str) -> str:
    guides = [g for g in DEADLINES if g.path.startswith(f"/{hub}/")
              or (hub == "copiers" and g.topic == "scan")
              or (hub == "1099" and g.topic in ("tax", "practice"))]
    links = "\n".join(f'          <li><a href="{g.path}">{esc(g.title)}</a></li>' for g in guides)
    section = f"""    <section class="vd-section vd-section--white">
      <div class="vd-container vd-prose">
        <h2>2026–2027 deadline guides and comparisons</h2>
        <ul>
{links}
        </ul>
      </div>
    </section>
"""
    return page.replace("  </main>", section + "  </main>")


def sitemap_entries() -> list[tuple[str, str, str]]:
    entries: list[tuple[str, str, str]] = list(EXISTING_SITEMAP_URLS)
    entries.append(("/tools/", "weekly", "0.9"))
    for tool in MICROTOOLS:
        entries.append((f"/tools/{tool['slug']}/", "monthly", "0.85"))
    entries.append(("/formats/", "weekly", "0.9"))
    for fmt in FORMATS:
        entries.append((f"/formats/{fmt['slug']}/", "monthly", "0.8"))
    entries.append(("/compare/", "weekly", "0.85"))
    for cmp in COMPARISONS:
        entries.append((f"/compare/{cmp['slug']}/", "monthly", "0.8"))
    entries.append(("/guides/", "weekly", "0.9"))
    for guide in GUIDES:
        entries.append((f"/guides/{guide['slug']}/", "monthly", "0.85"))
    entries.append(("/solutions/", "weekly", "0.9"))
    for sol in SOLUTIONS:
        entries.append((f"/solutions/{sol['slug']}/", "monthly", "0.85"))
    entries.append(("/copiers/", "weekly", "0.9"))
    for copier in COPIERS:
        entries.append((f"/copiers/{copier['slug']}/", "monthly", "0.8"))
    entries.append(("/1099/", "weekly", "0.9"))
    for g1099 in GUIDES_1099:
        entries.append((f"/1099/{g1099['slug']}/", "monthly", "0.8"))

    entries.extend((g.path, "monthly", "0.85") for g in DEADLINES)
    if len({path for path, _, _ in entries}) != len(entries):
        raise ValueError("Duplicate sitemap URL")
    return entries


def build_sitemap_xml() -> tuple[str, int]:
    entries = sitemap_entries()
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


def build_llms_txt() -> str:
    """Keep curated starting points short and index each canonical guide once."""
    lines = [
        "# VergeDocs",
        "",
        "> VergeDocs builds local tools for IRS 1099 preparation, Microsoft 365 copier email, "
        "Publisher recovery and legacy document parsing.",
    ]

    def section(heading: str):
        lines.extend(["", f"## {heading}", ""])

    def link(path: str, label: str, summary: str = ""):
        lines.append(f"- [{label}]({BASE_URL}{path})" + (f" — {summary}" if summary else ""))

    section("Products and pricing")
    link("/", "VergeDocs", "Compare local tools, browser previews and Windows trials.")
    products = {
        "1099-converter": "Convert 750-byte FIRE records into IRS IRIS CSV batches locally. Filing is separate.",
        "scan-relay": "Route copier SMTP mail to Microsoft 365 through Microsoft Graph from a Windows or Linux host.",
        "publisher-rescue": "Recover .pub text in the browser or convert folders to PDF, DOCX and PPTX on Windows.",
    }
    for slug, summary in products.items():
        link(f"/tools/{slug}/", product_ld(slug)["name"], f"{summary} {offer_summary(slug)} (one-time).")
    link("/pricing/", "VergeDocs Studio and pricing",
         "Compare the 14-format viewer ($29 Solo or $79 Team), migration licenses, trial limits and Cloud API plans.")

    section("Free troubleshooting tools")
    link("/tools/", "Free browser-local tools directory",
         "Browse all zero-upload redaction, compliance, and migration troubleshooting utilities.")
    link("/tools/iris-error-debugger/", "IRIS CSV error debugger", "Check local CSVs for upload errors.")
    link("/tools/m365-smtp-fix-generator/", "Microsoft 365 SMTP fix generator",
         "Select a copier brand and error code for diagnostics and a checklist.")
    link("/tools/pub-eol-calculator/", "Publisher migration calculator", "Estimate archive conversion work.")
    for tool in MICROTOOLS:
        link(f"/tools/{tool['slug']}/", tool["short_name"], tool["llms_summary"])

    section("2026–2027 deadline guides and comparisons")
    for guide in DEADLINES:
        link(guide.path, guide.title, guide.lead)

    section("Microsoft 365 copier guides")
    link("/copiers/", "Copier scan-to-email directory", "Match a model family to the SMTP settings on its controller.")
    for copier in sorted(COPIERS, key=lambda item: item["model"].casefold()):
        link(f"/copiers/{copier['slug']}/", copier["model"], copier["topic"] + ".")

    section("Developer and deployment resources")
    link("/docs/", "Developer documentation", "REST API, Python and Node SDKs, CLI and MCP server.")
    link("/playground/", "Browser playground", "Inspect files locally and preview Markdown, tables and JSON chunks.")
    link("/airgap/", "VergeDocs Airgap", "Self-host document parsing in a private network.")
    link("/benchmarks/", "Parser benchmarks", "Review structural checks, fixture results and concurrency tests.")
    link("/roi/", "Cost calculator", "Compare per-page and self-hosted processing costs.")
    link("/security/", "Trust Center", "Review the component inventory and data handling.")

    deadlines = {g.path for g in DEADLINES}
    entries = sitemap_entries()
    directories = {
        "errors": "Error guides",
        "blog": "Engineering articles",
        "1099": "1099 FIRE to IRIS mappings",
        "formats": "File formats",
        "compare": "Comparisons",
        "solutions": "Industry solutions",
        "guides": "Technical guides",
    }
    for hub, heading in directories.items():
        section(heading)
        link(f"/{hub}/", "Browse " + heading.lower() if hub != "1099" else "Browse 1099 mappings")
        for path, _, _ in entries:
            if path.startswith(f"/{hub}/") and path != f"/{hub}/" and path not in deadlines:
                page = (SITE_DIR / path.lstrip("/") / "index.html").read_text(encoding="utf-8")
                title = html.unescape(page.split("<title>", 1)[1].split("</title>", 1)[0])
                link(path, title.removesuffix(" — VergeDocs"))

    section("Contact and policies")
    link("/privacy/", "Privacy policy")
    link("/terms/", "Terms of service")
    link("/sitemap.xml", "XML sitemap")
    lines.extend(["- Support and technical questions — support@vergedocs.com",
                  "- Billing and purchase orders — billing@vergedocs.com", "", "© 2026 VergeDocs", ""])
    return "\n".join(lines)


def write_page(rel_path: str, content: str) -> Path:
    target = SITE_DIR / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
    return target


def main() -> None:
    generated: list[Path] = []

    # 1. Formats hub + 12 format pages
    generated.append(write_page("formats/index.html", build_hub_page()))
    for fmt in FORMATS:
        generated.append(write_page(f"formats/{fmt['slug']}/index.html", build_format_page(fmt)))

    # 2. Compare hub + 8 comparison pages
    generated.append(write_page("compare/index.html", deadline_links("compare", build_compare_hub_page())))
    for cmp in COMPARISONS:
        generated.append(write_page(f"compare/{cmp['slug']}/index.html", build_compare_page(cmp)))

    # 3. Guides hub + 45 technical guides
    generated.append(write_page("guides/index.html", deadline_links("guides", build_guides_hub_page())))
    for guide in GUIDES:
        generated.append(write_page(f"guides/{guide['slug']}/index.html", build_guide_page(guide)))

    # 4. Solutions hub + 6 vertical solution pages
    generated.append(write_page("solutions/index.html", build_solutions_hub_page()))
    for sol in SOLUTIONS:
        generated.append(write_page(f"solutions/{sol['slug']}/index.html", build_solution_page(sol)))

    # 5. Copiers hub + 30 brand/model M365 SMTP rescue pages
    generated.append(write_page("copiers/index.html", deadline_links("copiers", build_copiers_hub_page())))
    for copier in COPIERS:
        generated.append(write_page(f"copiers/{copier['slug']}/index.html", build_copier_page(copier)))

    # 6. 1099 hub + 18 FIRE-to-IRIS mapping & rejection guides
    generated.append(write_page("1099/index.html", deadline_links("1099", build_1099_hub_page())))
    for g1099 in GUIDES_1099:
        generated.append(write_page(f"1099/{g1099['slug']}/index.html", build_1099_page(g1099)))

    for guide in DEADLINES:
        generated.append(write_page(guide.path.lstrip("/") + "index.html", build_deadline_page(guide)))

    # 6b. Tools hub + 6 browser-local redaction & sanitization micro-tools
    generated.append(write_page("tools/index.html", build_tools_hub_page()))
    for tool in MICROTOOLS:
        generated.append(write_page(f"tools/{tool['slug']}/index.html", build_microtool_page(tool)))

    # 7. Publish discovery files after rendering the pages they describe.
    write_page("llms.txt", build_llms_txt())
    sitemap_xml, url_count = build_sitemap_xml()
    sitemap_path = SITE_DIR / "sitemap.xml"
    sitemap_path.write_text(sitemap_xml, encoding="utf-8", newline="\n")

    indexnow_key_src = REPO_ROOT / "scripts" / "indexnow_key.txt"
    if indexnow_key_src.is_file():
        key_val = indexnow_key_src.read_text(encoding="utf-8").strip()
        if key_val:
            (SITE_DIR / f"{key_val}.txt").write_text(key_val, encoding="utf-8", newline="\n")

    print(f"Generated {len(generated)} HTML pages inside {SITE_DIR}")
    print(f"  - Formats:     1 hub + {len(FORMATS)} format pages ({1 + len(FORMATS)})")
    print(f"  - Compare:     1 hub + {len(COMPARISONS)} comparison pages ({1 + len(COMPARISONS)})")
    print(f"  - Guides:      1 hub + {len(GUIDES)} guide pages ({1 + len(GUIDES)})")
    print(f"  - Solutions:   1 hub + {len(SOLUTIONS)} vertical pages ({1 + len(SOLUTIONS)})")
    print(f"  - Copiers:     1 hub + {len(COPIERS)} brand/model pages ({1 + len(COPIERS)})")
    print(f"  - 1099:        1 hub + {len(GUIDES_1099)} 1099/IRIS pages ({1 + len(GUIDES_1099)})")
    print(f"  - Deadline guides: {len(DEADLINES)}")
    print(f"  - Micro-tools: 1 hub + {len(MICROTOOLS)} browser-local tool pages ({1 + len(MICROTOOLS)})")
    print(f"Updated {sitemap_path} with {url_count} unique canonical URLs.")


if __name__ == "__main__":
    main()
