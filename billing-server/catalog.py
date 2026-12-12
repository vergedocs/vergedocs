"""VergeDocs & MailVeil Billing Catalog — Single Source of Truth for All 19 Commercial SKUs.

Defines every commercial VergeDocs & MailVeil SKU across all 7 product lines, their pricing,
entitlement limits, offline Ed25519 token schemas, Gumroad permalink mappings,
download & activation details, and 1:1 checkout slot mappings.

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
Copyright (c) 2026 MailVeil — https://mailveil.app
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Literal

BillingInterval = Literal["one_time", "month", "year"]
ProductLine = Literal[
    "scan_relay",
    "publisher_rescue",
    "fire_1099",
    "suite",
    "cloud_api",
    "airgap",
    "mailveil",
]

BRAND_NAME = "VergeDocs"
ENV_LEGAL_ENTITY = "VERGEDOCS_LEGAL_ENTITY"
SITE_URL = "https://vergedocs.com"
BILLING_EMAIL = "billing@vergedocs.com"
SUPPORT_EMAIL = "support@vergedocs.com"
COPYRIGHT_LINE = "© 2026 VergeDocs"


def get_legal_entity(override: str | None = None) -> str:
    """Resolve the active legal entity from override or VERGEDOCS_LEGAL_ENTITY (default: VergeDocs)."""
    if override is not None and override.strip():
        return override.strip()
    return os.environ.get(ENV_LEGAL_ENTITY, "").strip() or BRAND_NAME


def format_copyright_line(legal_entity: str | None = None) -> str:
    """Render clean copyright attribution using the configured legal entity."""
    entity = get_legal_entity(legal_entity)
    if entity.lower() == BRAND_NAME.lower():
        return COPYRIGHT_LINE
    return f"© 2026 {entity} ({BRAND_NAME})"


@dataclass(frozen=True)
class SkuSpec:
    """Immutable specification for a single commercial VergeDocs SKU."""

    sku: str
    product_line: ProductLine
    name: str
    description: str
    price_usd: int
    billing_interval: BillingInterval
    tier: str
    token_prefix: str
    license_product_id: str
    stripe_slot: str
    gumroad_slot: str | None = None
    gumroad_permalink: str | None = None
    # Entitlement limits (None = unlimited or not applicable)
    max_copiers: int | None = None
    max_seats: int | None = None
    max_workstations: int | None = None
    max_cores: int | None = None
    monthly_requests: int | None = None
    # License duration in days (None = perpetual)
    default_days_valid: int | None = None
    airgap_only: bool = False
    download_url: str = f"{SITE_URL}/pricing/"
    activation_cli: str = ""
    stripe_lookup_key: str = ""
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def unit_amount_cents(self) -> int:
        return self.price_usd * 100

    @property
    def is_recurring(self) -> bool:
        return self.billing_interval in ("month", "year")

    @property
    def price_display(self) -> str:
        if self.billing_interval == "month":
            return f"${self.price_usd:,} / month"
        if self.billing_interval == "year":
            return f"${self.price_usd:,} / year"
        return f"${self.price_usd:,} one-time"

    def to_stripe_metadata(self) -> dict[str, str]:
        meta: dict[str, str] = {
            "sku": self.sku,
            "product_line": self.product_line,
            "tier": self.tier,
            "token_prefix": self.token_prefix,
            "checkout_slot": self.stripe_slot,
            "billing_interval": self.billing_interval,
        }
        if self.max_copiers is not None:
            meta["max_copiers"] = str(self.max_copiers)
        if self.max_seats is not None:
            meta["max_seats"] = str(self.max_seats)
        if self.max_workstations is not None:
            meta["max_workstations"] = str(self.max_workstations)
        if self.max_cores is not None:
            meta["max_cores"] = str(self.max_cores)
        if self.monthly_requests is not None:
            meta["monthly_requests"] = str(self.monthly_requests)
        meta.update(self.metadata)
        return meta


# ---------------------------------------------------------------------------
# All 19 Commercial VergeDocs & MailVeil SKUs
# ---------------------------------------------------------------------------

SKUS: tuple[SkuSpec, ...] = (
    # --- 1. VergeDocs Scan Relay (4 SKUs) ---
    SkuSpec(
        sku="scan_relay_single",
        product_line="scan_relay",
        name="VergeDocs Scan Relay — Single Site (Up to 3 MFPs)",
        description=(
            "Perpetual offline license for 1 site (up to 3 copiers/MFPs). Fixes M365 SMTP Basic Auth "
            "retirement (535 5.7.139) via local OAuth 2.0 Graph API relay."
        ),
        price_usd=99,
        billing_interval="one_time",
        tier="single",
        token_prefix="vd_relay_v1",
        license_product_id="scan-relay",
        stripe_slot="scan-relay-single-stripe",
        gumroad_slot="scan-relay-single-gumroad",
        gumroad_permalink="vergedocs-scan-relay-single",
        max_copiers=3,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/scan-relay/",
        activation_cli="vergedocs-scan-relay verify-license --key <LICENSE_KEY>",
        stripe_lookup_key="vd_scan_relay_single_usd",
    ),
    SkuSpec(
        sku="scan_relay_office",
        product_line="scan_relay",
        name="VergeDocs Scan Relay — Office (Up to 15 MFPs)",
        description=(
            "Perpetual offline license for up to 15 copiers/MFPs on a local LAN "
            "with zero cloud document relay."
        ),
        price_usd=149,
        billing_interval="one_time",
        tier="office",
        token_prefix="vd_relay_v1",
        license_product_id="scan-relay",
        stripe_slot="scan-relay-multi-stripe",
        gumroad_slot="scan-relay-multi-gumroad",
        gumroad_permalink="vergedocs-scan-relay-office",
        max_copiers=15,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/scan-relay/",
        activation_cli="vergedocs-scan-relay verify-license --key <LICENSE_KEY>",
        stripe_lookup_key="vd_scan_relay_office_usd",
    ),
    SkuSpec(
        sku="scan_relay_multisite",
        product_line="scan_relay",
        name="VergeDocs Scan Relay — Multi-Site (Up to 250 MFPs)",
        description=(
            "Perpetual offline license for up to 250 / Unlimited-class site MFPs across offices or branch LANs."
        ),
        price_usd=290,
        billing_interval="one_time",
        tier="multisite",
        token_prefix="vd_relay_v1",
        license_product_id="scan-relay",
        stripe_slot="scan-relay-msp5-stripe",
        gumroad_slot="scan-relay-msp5-gumroad",
        gumroad_permalink="vergedocs-scan-relay-multisite",
        max_copiers=250,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/scan-relay/",
        activation_cli="vergedocs-scan-relay verify-license --key <LICENSE_KEY>",
        stripe_lookup_key="vd_scan_relay_multisite_usd",
    ),
    SkuSpec(
        sku="scan_relay_msp",
        product_line="scan_relay",
        name="VergeDocs Scan Relay — MSP Unlimited",
        description=(
            "Perpetual offline license for unlimited client sites and MFPs across an MSP portfolio."
        ),
        price_usd=625,
        billing_interval="one_time",
        tier="msp",
        token_prefix="vd_relay_v1",
        license_product_id="scan-relay",
        stripe_slot="scan-relay-msp-unlimited-stripe",
        gumroad_slot="scan-relay-msp-unlimited-gumroad",
        gumroad_permalink="vergedocs-scan-relay-msp",
        max_copiers=None,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/scan-relay/",
        activation_cli="vergedocs-scan-relay verify-license --key <LICENSE_KEY>",
        stripe_lookup_key="vd_scan_relay_msp_usd",
    ),
    # --- 2. VergeDocs Publisher Rescue (3 SKUs) ---
    SkuSpec(
        sku="pub_rescue_solo",
        product_line="publisher_rescue",
        name="VergeDocs Publisher Rescue — Solo",
        description=(
            "Perpetual 1-seat offline bulk Microsoft Publisher (.pub) converter "
            "to PDF, DOCX, and PPTX with CLI batch automation."
        ),
        price_usd=49,
        billing_interval="one_time",
        tier="solo",
        token_prefix="vd_pub_v1",
        license_product_id="publisher-rescue",
        stripe_slot="publisher-rescue-solo-stripe",
        gumroad_slot="publisher-rescue-solo-gumroad",
        gumroad_permalink="vergedocs-pub-rescue-solo",
        max_seats=1,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/publisher-rescue/",
        activation_cli="vergedocs-pub-rescue inspect-license --license <LICENSE_KEY>",
        stripe_lookup_key="vd_pub_rescue_solo_usd",
    ),
    SkuSpec(
        sku="pub_rescue_team",
        product_line="publisher_rescue",
        name="VergeDocs Publisher Rescue — Team (5 Seats)",
        description=(
            "Perpetual 5-seat offline bulk .pub archive converter to PDF, DOCX, and PPTX."
        ),
        price_usd=149,
        billing_interval="one_time",
        tier="team",
        token_prefix="vd_pub_v1",
        license_product_id="publisher-rescue",
        stripe_slot="publisher-rescue-team-stripe",
        gumroad_slot="publisher-rescue-team-gumroad",
        gumroad_permalink="vergedocs-pub-rescue-team",
        max_seats=5,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/publisher-rescue/",
        activation_cli="vergedocs-pub-rescue inspect-license --license <LICENSE_KEY>",
        stripe_lookup_key="vd_pub_rescue_team_usd",
    ),
    SkuSpec(
        sku="pub_rescue_agency",
        product_line="publisher_rescue",
        name="VergeDocs Publisher Rescue — Agency (Unlimited / 25+ Seats)",
        description=(
            "Perpetual unlimited-seat (25+ seats) agency/organization license for offline bulk .pub conversion "
            "and unattended CLI batch pipelines."
        ),
        price_usd=299,
        billing_interval="one_time",
        tier="agency",
        token_prefix="vd_pub_v1",
        license_product_id="publisher-rescue",
        stripe_slot="publisher-rescue-org-stripe",
        gumroad_slot="publisher-rescue-org-gumroad",
        gumroad_permalink="vergedocs-pub-rescue-agency",
        max_seats=0,  # 0 denotes unlimited seats in publisher-rescue license_gate.py
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/publisher-rescue/",
        activation_cli="vergedocs-pub-rescue inspect-license --license <LICENSE_KEY>",
        stripe_lookup_key="vd_pub_rescue_agency_usd",
    ),
    # --- 3. VergeDocs 1099 IRIS Converter (2 SKUs) ---
    SkuSpec(
        sku="fire_1099_standard",
        product_line="fire_1099",
        name="VergeDocs 1099 IRIS Converter — Standard (1 Seat)",
        description=(
            "Perpetual 1-seat offline IRS FIRE Pub. 1220 to IRIS CSV/XML converter "
            "for all 1099 forms with unmasked TINs and Box 1/Box 4 control tie-out."
        ),
        price_usd=49,
        billing_interval="one_time",
        tier="standard",
        token_prefix="vd_1099_v1",
        license_product_id="1099-converter",
        stripe_slot="1099-standard-stripe",
        gumroad_slot="1099-standard-gumroad",
        gumroad_permalink="vergedocs-1099-standard",
        max_workstations=1,
        max_seats=1,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/1099-converter/",
        activation_cli="vergedocs-1099 license-status --license <LICENSE_KEY>",
        stripe_lookup_key="vd_fire_1099_standard_usd",
    ),
    SkuSpec(
        sku="fire_1099_firm",
        product_line="fire_1099",
        name="VergeDocs 1099 IRIS Converter — Practice (5 Seats)",
        description=(
            "Perpetual 5-seat CPA/payroll practice license supporting multi-payer "
            "batch folder conversion across all 1099 forms with zero SSN cloud uploads."
        ),
        price_usd=149,
        billing_interval="one_time",
        tier="firm",
        token_prefix="vd_1099_v1",
        license_product_id="1099-converter",
        stripe_slot="1099-firm-stripe",
        gumroad_slot="1099-firm-gumroad",
        gumroad_permalink="vergedocs-1099-firm",
        max_workstations=5,
        max_seats=5,
        default_days_valid=None,
        download_url=f"{SITE_URL}/tools/1099-converter/",
        activation_cli="vergedocs-1099 license-status --license <LICENSE_KEY>",
        stripe_lookup_key="vd_fire_1099_firm_usd",
    ),
    # --- 4. VergeDocs Studio / Suite (2 SKUs) ---
    SkuSpec(
        sku="suite_solo_annual",
        product_line="suite",
        name="VergeDocs Studio — Solo (Perpetual)",
        description=(
            "Perpetual 1-seat offline multi-format viewer & exporter for .mpp, .xer, .vsdx, "
            ".pub, .mdb/.accdb, .xps, .wpd, .ods, and .pst/.msg."
        ),
        price_usd=29,
        billing_interval="one_time",
        tier="solo",
        token_prefix="vd_suite_v1",
        license_product_id="suite",
        stripe_slot="suite-solo-stripe",
        gumroad_slot="suite-solo-gumroad",
        gumroad_permalink="vergedocs-studio-solo",
        max_seats=1,
        default_days_valid=None,
        download_url=f"{SITE_URL}/pricing/#suite",
        activation_cli="VERGEDOCS_SUITE_LICENSE=<LICENSE_KEY> vergedocs-suite",
        stripe_lookup_key="vd_suite_solo_perpetual_usd",
    ),
    SkuSpec(
        sku="suite_team_annual",
        product_line="suite",
        name="VergeDocs Studio — Team (5 Seats, Perpetual)",
        description=(
            "Perpetual 5-seat offline enterprise document workbench across engineering, "
            "project controls, legal, and operations staff."
        ),
        price_usd=79,
        billing_interval="one_time",
        tier="team",
        token_prefix="vd_suite_v1",
        license_product_id="suite",
        stripe_slot="suite-team-stripe",
        gumroad_slot="suite-team-gumroad",
        gumroad_permalink="vergedocs-studio-team",
        max_seats=5,
        default_days_valid=None,
        download_url=f"{SITE_URL}/pricing/#suite",
        activation_cli="VERGEDOCS_SUITE_LICENSE=<LICENSE_KEY> vergedocs-suite",
        stripe_lookup_key="vd_suite_team_perpetual_usd",
    ),
    # --- 5. VergeDocs Cloud API + MCP (3 SKUs) ---
    SkuSpec(
        sku="api_starter_monthly",
        product_line="cloud_api",
        name="VergeDocs Cloud API + MCP — Starter",
        description=(
            "Monthly zero-retention RAM-only Cloud API & MCP subscription: "
            "2,500 document parses/month across all dark binary formats."
        ),
        price_usd=29,
        billing_interval="month",
        tier="starter",
        token_prefix="vd_api_v1",
        license_product_id="cloud-api",
        stripe_slot="cloud-starter-stripe",
        gumroad_slot=None,
        gumroad_permalink=None,
        monthly_requests=2_500,
        default_days_valid=35,
        download_url=f"{SITE_URL}/pricing/#cloud",
        activation_cli="export VERGEDOCS_API_KEY=<LICENSE_KEY>",
        stripe_lookup_key="vd_api_starter_monthly_usd",
    ),
    SkuSpec(
        sku="api_pro_monthly",
        product_line="cloud_api",
        name="VergeDocs Cloud API + MCP — Pro",
        description=(
            "Monthly zero-retention Cloud API & MCP subscription: "
            "10,000 document parses/month, priority worker queue, up to 50 MiB/file."
        ),
        price_usd=49,
        billing_interval="month",
        tier="pro",
        token_prefix="vd_api_v1",
        license_product_id="cloud-api",
        stripe_slot="cloud-pro-stripe",
        gumroad_slot=None,
        gumroad_permalink=None,
        monthly_requests=10_000,
        default_days_valid=35,
        download_url=f"{SITE_URL}/pricing/#cloud",
        activation_cli="export VERGEDOCS_API_KEY=<LICENSE_KEY>",
        stripe_lookup_key="vd_api_pro_monthly_usd",
    ),
    SkuSpec(
        sku="api_ultra_monthly",
        product_line="cloud_api",
        name="VergeDocs Cloud API + MCP — Ultra / Team",
        description=(
            "Monthly high-volume Cloud API & MCP subscription: "
            "60,000 document parses/month, batch endpoints, up to 100 MiB/file."
        ),
        price_usd=199,
        billing_interval="month",
        tier="ultra",
        token_prefix="vd_api_v1",
        license_product_id="cloud-api",
        stripe_slot="cloud-team-stripe",
        gumroad_slot=None,
        gumroad_permalink=None,
        monthly_requests=60_000,
        default_days_valid=35,
        download_url=f"{SITE_URL}/pricing/#cloud",
        activation_cli="export VERGEDOCS_API_KEY=<LICENSE_KEY>",
        stripe_lookup_key="vd_api_ultra_monthly_usd",
    ),
    # --- 6. VergeDocs Airgap VPC Docker (2 SKUs) ---
    SkuSpec(
        sku="airgap_standard_annual",
        product_line="airgap",
        name="VergeDocs Airgap — Standard VPC (8 Cores)",
        description=(
            "Annual offline Ed25519 license for VergeDocs Airgap self-hosted Docker "
            "(up to 8 vCPU cores across Prod & Staging, zero outbound egress)."
        ),
        price_usd=12_000,
        billing_interval="year",
        tier="standard",
        token_prefix="vd_airgap_v1",
        license_product_id="airgap-engine",
        stripe_slot="airgap-standard-invoice",
        gumroad_slot=None,
        gumroad_permalink=None,
        max_cores=8,
        default_days_valid=365,
        airgap_only=True,
        download_url=f"{SITE_URL}/airgap/",
        activation_cli=(
            "docker run -p 8080:8080 -e VERGEDOCS_LICENSE_KEY=<LICENSE_KEY> "
            "vergedocs/airgap:latest"
        ),
        stripe_lookup_key="vd_airgap_standard_annual_usd",
    ),
    SkuSpec(
        sku="airgap_enterprise_annual",
        product_line="airgap",
        name="VergeDocs Airgap — Enterprise Unlimited",
        description=(
            "Annual offline Ed25519 license for VergeDocs Airgap self-hosted Docker "
            "(unlimited CPU cores & replicas, signed OCI tarball export, zero egress)."
        ),
        price_usd=25_000,
        billing_interval="year",
        tier="enterprise",
        token_prefix="vd_airgap_v1",
        license_product_id="airgap-engine",
        stripe_slot="airgap-enterprise-invoice",
        gumroad_slot=None,
        gumroad_permalink=None,
        max_cores=None,  # Unlimited cores (encoded as high positive cap in Ed25519 claims)
        default_days_valid=365,
        airgap_only=True,
        download_url=f"{SITE_URL}/airgap/",
        activation_cli=(
            "docker run -p 8080:8080 -e VERGEDOCS_LICENSE_KEY=<LICENSE_KEY> "
            "vergedocs/airgap:latest"
        ),
        stripe_lookup_key="vd_airgap_enterprise_annual_usd",
    ),
    # --- 7. MailVeil for Microsoft 365 (3 SKUs) ---
    SkuSpec(
        sku="mailveil_team_25",
        product_line="mailveil",
        name="MailVeil for Microsoft 365 — Team Guard (Up to 25 Seats)",
        description=(
            "Monthly offline-verifiable Ed25519 tenant entitlement (MV1) for up to 25 M365 seats "
            "with in-browser CSV/XLSX/DOCX/PPTX attachment deep-scanning and chunked Excel scanning up to 50,000 cells."
        ),
        price_usd=49,
        billing_interval="month",
        tier="team_25",
        token_prefix="MV1",
        license_product_id="mailveil",
        stripe_slot="mailveil-team-25-stripe",
        gumroad_slot=None,
        gumroad_permalink=None,
        max_seats=25,
        default_days_valid=35,
        download_url="https://mailveil.app/",
        activation_cli="Paste MV1 token in MailVeil Outlook/Excel taskpane -> License Settings",
        stripe_lookup_key="mv_team_25_monthly_usd",
    ),
    SkuSpec(
        sku="mailveil_business_150",
        product_line="mailveil",
        name="MailVeil for Microsoft 365 — Firm Compliance (Up to 150 Seats)",
        description=(
            "Monthly offline-verifiable Ed25519 tenant entitlement (MV1) for up to 150 M365 seats "
            "with attachment deep-scanning, signed managed internal domains, and redacted audit summary export."
        ),
        price_usd=149,
        billing_interval="month",
        tier="business_150",
        token_prefix="MV1",
        license_product_id="mailveil",
        stripe_slot="mailveil-business-150-stripe",
        gumroad_slot=None,
        gumroad_permalink=None,
        max_seats=150,
        default_days_valid=35,
        download_url="https://mailveil.app/",
        activation_cli="Paste MV1 token in MailVeil Outlook/Excel taskpane -> License Settings",
        stripe_lookup_key="mv_business_150_monthly_usd",
    ),
    SkuSpec(
        sku="mailveil_enterprise",
        product_line="mailveil",
        name="MailVeil for Microsoft 365 — Enterprise DLP (Unlimited Seats)",
        description=(
            "Monthly offline-verifiable Ed25519 tenant entitlement (MV1) for unlimited M365 seats "
            "with multi-domain tenant binding, attachment deep-scanning, and chunked Excel scanning up to 100,000 cells."
        ),
        price_usd=499,
        billing_interval="month",
        tier="enterprise_unlimited",
        token_prefix="MV1",
        license_product_id="mailveil",
        stripe_slot="mailveil-enterprise-stripe",
        gumroad_slot=None,
        gumroad_permalink=None,
        max_seats=None,
        default_days_valid=35,
        download_url="https://mailveil.app/",
        activation_cli="Paste MV1 token in MailVeil Outlook/Excel taskpane -> License Settings",
        stripe_lookup_key="mv_enterprise_monthly_usd",
    ),
)

# Lead-capture / evaluation slots on vergedocs.com that intentionally stay empty
# in window.VERGEDOCS_CHECKOUT_URLS so the site opens the Early Access / Eval modal.
LEAD_CAPTURE_SLOTS: dict[str, str] = {
    "cloud-free": "VergeDocs Cloud API — Developer Free sandbox request modal",
    "airgap-eval-request": "VergeDocs Airgap VPC Evaluation offline key request modal",
}

# Primary lookup dictionaries
SKU_BY_ID: dict[str, SkuSpec] = {spec.sku: spec for spec in SKUS}
SKU_BY_STRIPE_SLOT: dict[str, SkuSpec] = {spec.stripe_slot: spec for spec in SKUS}
SKU_BY_GUMROAD_SLOT: dict[str, SkuSpec] = {
    spec.gumroad_slot: spec for spec in SKUS if spec.gumroad_slot
}
SKU_BY_GUMROAD_PERMALINK: dict[str, SkuSpec] = {}
for _spec in SKUS:
    if _spec.gumroad_permalink:
        SKU_BY_GUMROAD_PERMALINK[_spec.gumroad_permalink.lower()] = _spec
    if _spec.gumroad_slot:
        # Also allow Gumroad permalinks matching the slot name or SKU directly
        SKU_BY_GUMROAD_PERMALINK[_spec.gumroad_slot.lower()] = _spec
    SKU_BY_GUMROAD_PERMALINK[_spec.sku.lower()] = _spec

# Wave-1 Gumroad & legacy aliases for VergeDocs Studio / Suite
SKU_BY_GUMROAD_PERMALINK["vergedocs-studio-solo"] = SKU_BY_ID["suite_solo_annual"]
SKU_BY_GUMROAD_PERMALINK["vergedocs-studio-team"] = SKU_BY_ID["suite_team_annual"]
SKU_BY_GUMROAD_PERMALINK["vergedocs-suite-solo"] = SKU_BY_ID["suite_solo_annual"]
SKU_BY_GUMROAD_PERMALINK["vergedocs-suite-team"] = SKU_BY_ID["suite_team_annual"]
SKU_BY_GUMROAD_PERMALINK["suite_solo"] = SKU_BY_ID["suite_solo_annual"]
SKU_BY_GUMROAD_PERMALINK["suite_team"] = SKU_BY_ID["suite_team_annual"]

# Canonical lookup by Stripe lookup_key
SKU_BY_LOOKUP_KEY: dict[str, SkuSpec] = {
    spec.stripe_lookup_key: spec for spec in SKUS if spec.stripe_lookup_key
}
SKU_BY_LOOKUP_KEY["vd_suite_solo_annual_usd"] = SKU_BY_ID["suite_solo_annual"]
SKU_BY_LOOKUP_KEY["vd_suite_team_annual_usd"] = SKU_BY_ID["suite_team_annual"]


def get_sku(identifier: str) -> SkuSpec:
    """Resolve a SKU by canonical SKU ID, Stripe lookup_key, checkout slot, or Gumroad permalink."""
    raw = (identifier or "").strip()
    if not raw:
        raise KeyError("Empty SKU identifier")
    if raw in SKU_BY_ID:
        return SKU_BY_ID[raw]
    if raw in SKU_BY_STRIPE_SLOT:
        return SKU_BY_STRIPE_SLOT[raw]
    if raw in SKU_BY_GUMROAD_SLOT:
        return SKU_BY_GUMROAD_SLOT[raw]
    if raw in SKU_BY_LOOKUP_KEY:
        return SKU_BY_LOOKUP_KEY[raw]
    low = raw.lower()
    if low in SKU_BY_GUMROAD_PERMALINK:
        return SKU_BY_GUMROAD_PERMALINK[low]
    raise KeyError(f"Unknown VergeDocs SKU or checkout slot: {identifier!r}")


def _clean_gumroad_candidate(raw: str) -> str:
    """Normalize a Gumroad permalink/URL by stripping query strings, fragments, and base path."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    cleaned = cleaned.split("?", 1)[0].split("#", 1)[0].strip().strip("/")
    if "/" in cleaned:
        cleaned = cleaned.rsplit("/", 1)[-1].strip()
    return cleaned


def resolve_sku_from_gumroad(
    *,
    product_permalink: str = "",
    permalink: str = "",
    sku: str = "",
    product_name: str = "",
) -> SkuSpec:
    """Resolve a VergeDocs SKU from a Gumroad Ping webhook payload."""
    for candidate in (sku, product_permalink, permalink):
        cleaned = _clean_gumroad_candidate(candidate)
        if not cleaned:
            continue
        try:
            return get_sku(cleaned)
        except KeyError:
            pass

    # Fallback: normalize common Gumroad permalink variants (hyphens vs underscores)
    for candidate in (product_permalink, permalink):
        norm = _clean_gumroad_candidate(candidate).lower().replace("_", "-")
        if not norm:
            continue
        for spec in SKUS:
            if spec.gumroad_permalink and spec.gumroad_permalink.lower() == norm:
                return spec
            if spec.sku.replace("_", "-") == norm:
                return spec

    raise KeyError(
        f"Unable to map Gumroad sale to a VergeDocs SKU "
        f"(permalink={product_permalink or permalink!r}, sku={sku!r}, product_name={product_name!r})"
    )


def all_checkout_slot_names() -> list[str]:
    """Return all checkout slot keys managed for vergedocs.com (Stripe, Gumroad, and Lead slots)."""
    slots: list[str] = list(LEAD_CAPTURE_SLOTS.keys())
    for spec in SKUS:
        if spec.stripe_slot not in slots:
            slots.append(spec.stripe_slot)
        if spec.gumroad_slot and spec.gumroad_slot not in slots:
            slots.append(spec.gumroad_slot)
    return slots


def catalog_summary() -> list[dict[str, Any]]:
    """Return JSON-serializable summary of all commercial SKUs."""
    return [
        {
            "sku": s.sku,
            "product_line": s.product_line,
            "name": s.name,
            "price_usd": s.price_usd,
            "billing_interval": s.billing_interval,
            "tier": s.tier,
            "token_prefix": s.token_prefix,
            "stripe_slot": s.stripe_slot,
            "gumroad_slot": s.gumroad_slot,
            "gumroad_permalink": s.gumroad_permalink,
        }
        for s in SKUS
    ]
