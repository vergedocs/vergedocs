#!/usr/bin/env python3
"""VergeDocs 1-Command Idempotent Stripe Catalog Provisioner (Zero External SDK).

Uses Python stdlib urllib.request against the Stripe REST API to idempotently
create or update all 16 VergeDocs commercial Products, Prices, and Payment Links,
and outputs the exact `window.VERGEDOCS_CHECKOUT_URLS` map ready to drop straight
into `site/assets/app.js`.

Usage:
    # Preview full API plan + checkout-urls.json with ZERO network calls:
    python setup_stripe_catalog.py --dry-run

    # Provision live Stripe Products, Prices & Payment Links idempotently:
    STRIPE_SECRET_KEY=sk_live_... python setup_stripe_catalog.py --out checkout-urls.json

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from catalog import (
    LEAD_CAPTURE_SLOTS,
    SKUS,
    SITE_URL,
    SkuSpec,
    get_legal_entity,
)

STRIPE_API_BASE = "https://api.stripe.com/v1"
DEFAULT_GUMROAD_STORE_BASE = "https://vergedocs.gumroad.com/l"
CHECKOUT_SLOT_RE = re.compile(r'data-checkout-slot="([^"]+)"')


class StripeApiError(Exception):
    """Raised when a Stripe REST API call returns a non-2xx response."""


class StripeRestClient:
    """Minimal zero-dependency Stripe REST API client using urllib.request."""

    def __init__(
        self,
        secret_key: str,
        *,
        api_base: str = STRIPE_API_BASE,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._secret_key = secret_key.strip()
        self._api_base = api_base.rstrip("/")
        self._timeout = timeout_seconds

    def _auth_header(self) -> str:
        token = base64.b64encode(f"{self._secret_key}:".encode("utf-8")).decode("ascii")
        return f"Basic {token}"

    @staticmethod
    def _flatten_form_params(
        data: dict[str, Any], prefix: str = ""
    ) -> list[tuple[str, str]]:
        """Encode nested dicts/lists into Stripe's bracketed form-urlencoded format."""
        pairs: list[tuple[str, str]] = []
        for key, value in data.items():
            if value is None:
                continue
            full_key = f"{prefix}[{key}]" if prefix else str(key)
            if isinstance(value, dict):
                pairs.extend(StripeRestClient._flatten_form_params(value, full_key))
            elif isinstance(value, (list, tuple)):
                for idx, item in enumerate(value):
                    item_key = f"{full_key}[{idx}]"
                    if isinstance(item, dict):
                        pairs.extend(StripeRestClient._flatten_form_params(item, item_key))
                    else:
                        pairs.append((item_key, StripeRestClient._stringify(item)))
            else:
                pairs.append((full_key, StripeRestClient._stringify(value)))
        return pairs

    @staticmethod
    def _stringify(val: Any) -> str:
        if isinstance(val, bool):
            return "true" if val else "false"
        return str(val)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        url = f"{self._api_base}/{path.lstrip('/')}"
        headers = {
            "Authorization": self._auth_header(),
            "User-Agent": "VergeDocs-Billing-Setup/1.0",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        body: bytes | None = None
        if params:
            encoded_pairs = urllib.parse.urlencode(self._flatten_form_params(params))
            if method.upper() == "GET":
                url = f"{url}?{encoded_pairs}"
            else:
                body = encoded_pairs.encode("utf-8")
                headers["Content-Type"] = "application/x-www-form-urlencoded"

        parsed_url = urllib.parse.urlparse(url)
        if parsed_url.scheme.lower() != "https" or not parsed_url.netloc:
            raise StripeApiError(
                f"Refusing non-HTTPS Stripe API URL scheme: {parsed_url.scheme!r}"
            )
        req = urllib.request.Request(url, data=body, method=method.upper(), headers=headers)
        opener = urllib.request.OpenerDirector()
        for handler in (
            urllib.request.HTTPSHandler(),
            urllib.request.HTTPDefaultErrorHandler(),
            urllib.request.HTTPErrorProcessor(),
            urllib.request.UnknownHandler(),
        ):
            opener.add_handler(handler)
        try:
            with opener.open(req, timeout=self._timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:600]
            raise StripeApiError(
                f"Stripe {method.upper()} {path} failed with HTTP {exc.code}: {err_body}"
            ) from exc
        except Exception as exc:
            raise StripeApiError(f"Stripe request failed: {exc}") from exc

    def list_all(self, path: str, *, extra_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Paginate through a Stripe list endpoint."""
        items: list[dict[str, Any]] = []
        starting_after: str | None = None
        while True:
            query: dict[str, Any] = {"limit": 100}
            if extra_params:
                query.update(extra_params)
            if starting_after:
                query["starting_after"] = starting_after
            page = self.request("GET", path, params=query)
            batch = page.get("data", [])
            items.extend(batch)
            if not page.get("has_more") or not batch:
                break
            starting_after = batch[-1]["id"]
        return items


def build_product_payload(spec: SkuSpec) -> dict[str, Any]:
    return {
        "name": spec.name,
        "description": spec.description,
        "active": True,
        "url": spec.download_url,
        "metadata": spec.to_stripe_metadata(),
    }


def build_price_payload(spec: SkuSpec, product_id: str, *, transfer_lookup_key: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "product": product_id,
        "currency": "usd",
        "unit_amount": spec.unit_amount_cents,
        "lookup_key": spec.stripe_lookup_key,
        "metadata": spec.to_stripe_metadata(),
    }
    if transfer_lookup_key and spec.stripe_lookup_key:
        payload["transfer_lookup_key"] = True
    if spec.is_recurring:
        payload["recurring"] = {"interval": spec.billing_interval}
    return payload


def build_payment_link_payload(spec: SkuSpec, price_id: str) -> dict[str, Any]:
    link_metadata = dict(spec.to_stripe_metadata())
    link_metadata["price_id"] = price_id
    payload: dict[str, Any] = {
        "line_items": [{"price": price_id, "quantity": 1}],
        "metadata": link_metadata,
        "allow_promotion_codes": True,
        "after_completion": {
            "type": "redirect",
            "redirect": {"url": f"{SITE_URL}/pricing/?checkout=success&sku={spec.sku}"},
        },
        "custom_fields": [
            {
                "key": "organization",
                "label": {"type": "custom", "custom": "Company / Organization (for license key)"},
                "type": "text",
                "optional": True,
            }
        ],
    }
    if spec.product_line == "mailveil":
        fields = [("tenantdomains", "Tenant domains (comma-separated)")]
        if spec.max_seats is not None:
            fields.append(("assignedseats", "Assigned mailbox emails (comma-separated)"))
        for key, label in fields:
            payload["custom_fields"].append({
                "key": key, "label": {"type": "custom", "custom": label},
                "type": "text", "optional": False,
            })
    # Recurring subscriptions carry SKU metadata forward to renewal invoices;
    # one-time links intentionally do NOT enable invoice_creation (prevents double-issuing).
    if spec.is_recurring:
        payload["subscription_data"] = {"metadata": spec.to_stripe_metadata()}
    return payload


def _payment_link_matches_price(link: dict[str, Any], price_id: str) -> bool:
    """Return True only if an active Payment Link matches price_id via metadata or line_items."""
    meta = link.get("metadata") if isinstance(link.get("metadata"), dict) else {}
    if str(meta.get("price_id") or "").strip() == price_id:
        return True
    line_items = link.get("line_items")
    items: list[Any] = []
    if isinstance(line_items, dict) and isinstance(line_items.get("data"), list):
        items = line_items["data"]
    elif isinstance(line_items, list):
        items = line_items
    for item in items:
        if not isinstance(item, dict):
            continue
        item_price = item.get("price")
        if isinstance(item_price, str) and item_price == price_id:
            return True
        if isinstance(item_price, dict) and item_price.get("id") == price_id:
            return True
    return False


def discover_site_checkout_slots(site_dir: Path) -> list[str]:
    """Scan all HTML files under `site_dir` and return sorted unique `data-checkout-slot` keys."""
    if not site_dir.is_dir():
        return []
    found: set[str] = set()
    for html_file in site_dir.rglob("*.html"):
        text = html_file.read_text(encoding="utf-8", errors="ignore")
        for match in CHECKOUT_SLOT_RE.findall(text):
            found.add(match.strip())
    return sorted(found)


def build_checkout_urls_map(
    stripe_urls_by_slot: dict[str, str],
    *,
    gumroad_base_url: str = DEFAULT_GUMROAD_STORE_BASE,
    include_gumroad_urls: bool = False,
) -> dict[str, str]:
    """Assemble the exact `window.VERGEDOCS_CHECKOUT_URLS` slot mapping."""
    mapping: dict[str, str] = {}

    # 1. Preserve lead-capture / free-sandbox modal slots as empty strings
    for slot in LEAD_CAPTURE_SLOTS:
        mapping[slot] = ""

    # 2. Populate every commercial Stripe slot and optional Gumroad slot
    base = gumroad_base_url.rstrip("/")
    for spec in SKUS:
        mapping[spec.stripe_slot] = stripe_urls_by_slot.get(spec.stripe_slot, "")
        if spec.gumroad_slot:
            if include_gumroad_urls and spec.gumroad_permalink:
                mapping[spec.gumroad_slot] = f"{base}/{spec.gumroad_permalink}"
            else:
                mapping[spec.gumroad_slot] = ""

    return mapping


def render_app_js_snippet(checkout_urls: dict[str, str]) -> str:
    """Render drop-in JavaScript snippet for `site/assets/app.js`."""
    body = json.dumps(checkout_urls, indent=2)
    return f"window.VERGEDOCS_CHECKOUT_URLS = {body};"


def plan_or_apply_stripe_catalog(
    *,
    dry_run: bool = True,
    secret_key: str = "",
    gumroad_base_url: str = DEFAULT_GUMROAD_STORE_BASE,
    include_gumroad_urls: bool = False,
    site_dir: Path | None = None,
) -> dict[str, Any]:
    """Plan (--dry-run) or execute live idempotent Stripe catalog provisioning."""
    actions: list[dict[str, Any]] = []
    stripe_urls_by_slot: dict[str, str] = {}

    if dry_run:
        for spec in SKUS:
            preview_prod_id = f"prod_dryrun_{spec.sku}"
            preview_price_id = f"price_dryrun_{spec.sku}"
            preview_url = f"https://buy.stripe.com/dryrun_{spec.stripe_slot}"
            actions.append(
                {
                    "sku": spec.sku,
                    "stripe_slot": spec.stripe_slot,
                    "gumroad_slot": spec.gumroad_slot,
                    "price_display": spec.price_display,
                    "product_action": "ensure_product",
                    "product_payload": build_product_payload(spec),
                    "price_action": "ensure_price",
                    "price_payload": build_price_payload(spec, preview_prod_id),
                    "payment_link_action": "ensure_payment_link",
                    "payment_link_payload": build_payment_link_payload(spec, preview_price_id),
                    "payment_link_url": preview_url,
                }
            )
            stripe_urls_by_slot[spec.stripe_slot] = preview_url
    else:
        if not secret_key.strip():
            raise ValueError(
                "STRIPE_SECRET_KEY is required when running without --dry-run."
            )
        client = StripeRestClient(secret_key)

        existing_products = client.list_all("/products", extra_params={"active": True})
        product_by_sku: dict[str, dict[str, Any]] = {}
        for prod in existing_products:
            meta = prod.get("metadata") if isinstance(prod.get("metadata"), dict) else {}
            if meta.get("sku"):
                product_by_sku.setdefault(str(meta["sku"]), prod)

        existing_prices = client.list_all("/prices", extra_params={"active": True})
        price_by_lookup: dict[str, dict[str, Any]] = {}
        for price in existing_prices:
            lk = price.get("lookup_key")
            if lk:
                price_by_lookup.setdefault(str(lk), price)

        existing_links = client.list_all("/payment_links", extra_params={"active": True})
        links_by_sku: dict[str, list[dict[str, Any]]] = {}
        for link in existing_links:
            meta = link.get("metadata") if isinstance(link.get("metadata"), dict) else {}
            if meta.get("sku"):
                # Stripe returns newest-first: preserve ALL active links per SKU in newest-first order
                links_by_sku.setdefault(str(meta["sku"]), []).append(link)

        for spec in SKUS:
            prod_payload = build_product_payload(spec)
            existing_prod = product_by_sku.get(spec.sku)
            if existing_prod:
                product = client.request(
                    "POST", f"/products/{existing_prod['id']}", params=prod_payload
                )
                product_action = "updated"
            else:
                product = client.request(
                    "POST",
                    "/products",
                    params=prod_payload,
                    idempotency_key=f"vd-prod-{spec.sku}-v1",
                )
                product_action = "created"

            price_payload = build_price_payload(spec, product["id"])
            existing_price = price_by_lookup.get(spec.stripe_lookup_key)
            existing_currency = str(existing_price.get("currency") or "").lower() if existing_price else ""
            existing_rec = existing_price.get("recurring") if existing_price else None
            existing_interval = (
                str(existing_rec.get("interval") or "").lower()
                if isinstance(existing_rec, dict)
                else None
            )
            expected_interval = spec.billing_interval if spec.is_recurring else None

            if (
                existing_price
                and existing_price.get("product") == product["id"]
                and existing_price.get("unit_amount") == spec.unit_amount_cents
                and existing_currency == "usd"
                and existing_interval == expected_interval
            ):
                price = existing_price
                price_action = "reused"
            else:
                price = client.request(
                    "POST",
                    "/prices",
                    params=price_payload,
                    idempotency_key=f"vd-price-{spec.sku}-{spec.unit_amount_cents}-{expected_interval or 'one_time'}-v1",
                )
                price_action = "created"

            sku_links = links_by_sku.get(spec.sku, [])
            deactivated_link_ids: list[str] = []
            matched_link: dict[str, Any] | None = None
            if price_action == "reused":
                for cand in sku_links:
                    if cand.get("url") and _payment_link_matches_price(cand, str(price["id"])):
                        matched_link = cand
                        break

            if matched_link is not None:
                link = matched_link
                link_action = "reused"
                for stale in sku_links:
                    stale_id = str(stale.get("id") or "")
                    if stale_id and stale_id != str(matched_link.get("id") or ""):
                        client.request(
                            "POST",
                            f"/payment_links/{stale_id}",
                            params={"active": False},
                        )
                        deactivated_link_ids.append(stale_id)
            else:
                for stale in sku_links:
                    stale_id = str(stale.get("id") or "")
                    if stale_id:
                        client.request(
                            "POST",
                            f"/payment_links/{stale_id}",
                            params={"active": False},
                        )
                        deactivated_link_ids.append(stale_id)
                link_payload = build_payment_link_payload(spec, price["id"])
                link = client.request(
                    "POST",
                    "/payment_links",
                    params=link_payload,
                    idempotency_key=f"vd-plink-{spec.sku}-{price['id']}-v1",
                )
                link_action = "created"

            stripe_urls_by_slot[spec.stripe_slot] = str(link["url"])
            action_entry: dict[str, Any] = {
                "sku": spec.sku,
                "stripe_slot": spec.stripe_slot,
                "gumroad_slot": spec.gumroad_slot,
                "price_display": spec.price_display,
                "product_id": product["id"],
                "product_action": product_action,
                "price_id": price["id"],
                "price_action": price_action,
                "payment_link_id": link["id"],
                "payment_link_action": link_action,
                "payment_link_url": link["url"],
            }
            if deactivated_link_ids:
                action_entry["deactivated_payment_link_id"] = deactivated_link_ids[0]
                action_entry["deactivated_payment_link_ids"] = deactivated_link_ids
            actions.append(action_entry)

    checkout_urls = build_checkout_urls_map(
        stripe_urls_by_slot,
        gumroad_base_url=gumroad_base_url,
        include_gumroad_urls=include_gumroad_urls,
    )

    site_slots: list[str] = []
    missing_site_slots: list[str] = []
    if site_dir is not None and site_dir.is_dir():
        site_slots = discover_site_checkout_slots(site_dir)
        missing_site_slots = [s for s in site_slots if s not in checkout_urls]

    return {
        "dry_run": dry_run,
        "legal_entity": get_legal_entity(),
        "sku_count": len(SKUS),
        "total_checkout_slots": len(checkout_urls),
        "site_slots_discovered": len(site_slots),
        "missing_site_slots": missing_site_slots,
        "actions": actions,
        "checkout_urls": checkout_urls,
        "app_js_snippet": render_app_js_snippet(checkout_urls),
    }


def main(argv: list[str] | None = None) -> int:
    default_site = Path(__file__).resolve().parent.parent / "site"
    parser = argparse.ArgumentParser(
        prog="setup_stripe_catalog.py",
        description="Idempotently provision all 16 VergeDocs Stripe Products, Prices & Payment Links.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview the full Stripe API plan and checkout-urls.json with zero network calls.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute live idempotent Stripe Products, Prices & Payment Links provisioning (requires STRIPE_SECRET_KEY).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write checkout-urls.json.",
    )
    parser.add_argument(
        "--js-out",
        type=Path,
        default=None,
        help="Optional path to write drop-in window.VERGEDOCS_CHECKOUT_URLS JS snippet.",
    )
    parser.add_argument(
        "--include-gumroad-urls",
        action="store_true",
        help="Populate Gumroad slots with https://vergedocs.gumroad.com/l/<permalink>.",
    )
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=default_site if default_site.is_dir() else None,
        help="Path to vergedocs site/ directory to verify 1:1 data-checkout-slot coverage.",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit full machine-readable JSON output.",
    )
    args = parser.parse_args(argv)

    if args.dry_run and args.apply:
        print("Error: Cannot pass both --dry-run and --apply.", file=sys.stderr)
        return 2

    # Safe default: dry-run unless --apply is explicitly passed (never mutates live Stripe by accident)
    dry_run = not bool(args.apply)
    secret_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not dry_run and not secret_key:
        print(
            "Error: STRIPE_SECRET_KEY environment variable is required with --apply (omit --apply or pass --dry-run to preview).",
            file=sys.stderr,
        )
        return 2

    result = plan_or_apply_stripe_catalog(
        dry_run=dry_run,
        secret_key=secret_key,
        include_gumroad_urls=args.include_gumroad_urls,
        site_dir=args.site_dir,
    )

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(result["checkout_urls"], indent=2) + "\n", encoding="utf-8"
        )
    if args.js_out is not None:
        args.js_out.parent.mkdir(parents=True, exist_ok=True)
        args.js_out.write_text(result["app_js_snippet"] + "\n", encoding="utf-8")

    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        mode = "DRY-RUN (0 network calls)" if result["dry_run"] else "LIVE STRIPE SYNC"
        print(f"VergeDocs Stripe Catalog Provisioner — {mode}")
        print(f"SKUs processed:        {result['sku_count']}")
        print(f"Checkout slots mapped: {result['total_checkout_slots']}")
        if result["site_slots_discovered"]:
            print(
                f"Site slot coverage:    {result['site_slots_discovered'] - len(result['missing_site_slots'])}"
                f"/{result['site_slots_discovered']} (missing: {len(result['missing_site_slots'])})"
            )
        print("")
        for act in result["actions"]:
            print(
                f"  - {act['sku']:<26} {act['price_display']:<16} "
                f"slot={act['stripe_slot']} -> {act['payment_link_url']}"
            )
        print("")
        print("Drop-in snippet for site/assets/app.js:")
        print(result["app_js_snippet"])

    if result["missing_site_slots"]:
        print(
            f"ERROR: Unmapped site checkout slots: {result['missing_site_slots']}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
