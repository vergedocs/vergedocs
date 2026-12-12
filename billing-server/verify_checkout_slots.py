#!/usr/bin/env python3
"""VergeDocs Pre-Launch Checkout Slot & Button Honesty Validator.

Fails non-zero if a live production launch build advertises "Buy", "Subscribe",
"PayPal / Gumroad", or direct checkout on any element whose checkout slot URL
is empty, or if any populated checkout URL points to an invalid/unapproved host.

Usage:
    # Strict launch gate (default — fails if any Buy/commercial slot is empty):
    python verify_checkout_slots.py --site-dir ../site

    # Pre-launch check (verifies slot parity, URL format, and runtime relabel guard):
    python verify_checkout_slots.py --site-dir ../site --mode prelaunch

    # Validate against an override checkout-urls.json map:
    python verify_checkout_slots.py --site-dir ../site --checkout-urls checkout-urls.json

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from catalog import (
    LEAD_CAPTURE_SLOTS,
    SKU_BY_GUMROAD_SLOT,
    SKU_BY_STRIPE_SLOT,
    all_checkout_slot_names,
)

CHECKOUT_MAP_RE = re.compile(
    r"VERGEDOCS_CHECKOUT_URLS\s*=\s*window\.VERGEDOCS_CHECKOUT_URLS\s*\|\|\s*\{([^}]+)\}",
    re.DOTALL,
)
CHECKOUT_ENTRY_RE = re.compile(r'"([^"]+)"\s*:\s*"([^"]*)"')

# Labels that advertise immediate purchase / live checkout to a buyer
PURCHASE_LABEL_RE = re.compile(
    r"\b(?:buy|purchase|subscribe|pay\b|paypal|gumroad|checkout|direct\s+invoice|start\s+\w+\s+license)\b",
    re.IGNORECASE,
)

APPROVED_STRIPE_HOSTS: frozenset[str] = frozenset(
    {"buy.stripe.com", "checkout.stripe.com", "invoice.stripe.com"}
)


@dataclass(frozen=True)
class CheckoutElement:
    """Single HTML button/link referencing a data-checkout-slot."""

    file: str
    line: int
    tag: str
    slot: str
    label: str
    product_name: str
    product_price: str
    href: str


@dataclass(frozen=True)
class SlotViolation:
    """Validation failure found during checkout slot verification."""

    code: str
    slot: str
    file: str
    line: int
    detail: str


class _CheckoutHtmlScanner(HTMLParser):
    """Collect all elements with data-checkout-slot and their inner visible text."""

    def __init__(self, rel_path: str) -> None:
        super().__init__(convert_charrefs=True)
        self._rel_path = rel_path
        self.elements: list[CheckoutElement] = []
        self._active: dict[str, Any] | None = None
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if self._active is not None:
            self._depth += 1
            return
        slot = attr_map.get("data-checkout-slot", "").strip()
        if slot:
            line, _ = self.getpos()
            self._active = {
                "file": self._rel_path,
                "line": line,
                "tag": tag.lower(),
                "slot": slot,
                "product_name": attr_map.get("data-product-name", "").strip(),
                "product_price": attr_map.get("data-product-price", "").strip(),
                "href": attr_map.get("href", "").strip(),
                "text_parts": [],
            }
            self._depth = 1

    def handle_data(self, data: str) -> None:
        if self._active is not None:
            self._active["text_parts"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._active is None:
            return
        self._depth -= 1
        if self._depth <= 0:
            label = " ".join("".join(self._active["text_parts"]).split())
            self.elements.append(
                CheckoutElement(
                    file=self._active["file"],
                    line=self._active["line"],
                    tag=self._active["tag"],
                    slot=self._active["slot"],
                    label=label,
                    product_name=self._active["product_name"],
                    product_price=self._active["product_price"],
                    href=self._active["href"],
                )
            )
            self._active = None
            self._depth = 0


def parse_app_js_checkout_urls(app_js_path: Path) -> dict[str, str]:
    """Extract the VERGEDOCS_CHECKOUT_URLS object literal from site/assets/app.js."""
    text = app_js_path.read_text(encoding="utf-8")
    match = CHECKOUT_MAP_RE.search(text)
    if match is None:
        raise ValueError(f"Could not find VERGEDOCS_CHECKOUT_URLS map in {app_js_path}")
    return {slot: url.strip() for slot, url in CHECKOUT_ENTRY_RE.findall(match.group(1))}


def is_valid_provider_checkout_url(slot: str, url: str) -> tuple[bool, str]:
    """Validate that a populated checkout URL uses HTTPS and matches the slot's provider."""
    cleaned = (url or "").strip()
    if not cleaned:
        return False, "Checkout URL is empty."
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return False, f"Checkout URL must use https:// with a valid host (got {cleaned!r})."
    host = (parsed.hostname or "").lower()
    if not parsed.path or parsed.path == "/":
        return False, f"Checkout URL must include a concrete checkout path (got {cleaned!r})."

    if slot in SKU_BY_GUMROAD_SLOT or slot.endswith("-gumroad"):
        if host == "gumroad.com" or host.endswith(".gumroad.com"):
            return True, ""
        return False, f"Gumroad slot {slot!r} must point to *.gumroad.com (got host {host!r})."

    if slot in SKU_BY_STRIPE_SLOT or slot.endswith("-stripe") or slot.endswith("-invoice"):
        if host in APPROVED_STRIPE_HOSTS:
            return True, ""
        return False, f"Stripe slot {slot!r} must point to an approved Stripe host (got {host!r})."

    return True, ""


def scan_site_checkout_elements(site_dir: Path) -> list[CheckoutElement]:
    """Scan all HTML files under site_dir and return every data-checkout-slot element."""
    found: list[CheckoutElement] = []
    for html_file in sorted(site_dir.rglob("*.html")):
        rel = html_file.relative_to(site_dir).as_posix()
        scanner = _CheckoutHtmlScanner(rel)
        scanner.feed(html_file.read_text(encoding="utf-8", errors="replace"))
        scanner.close()
        found.extend(scanner.elements)
    return found


def verify_checkout_slots(
    site_dir: Path,
    *,
    mode: str = "launch",
    checkout_urls_override: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Validate site checkout slots and return a structured verification report.

    In ``mode="launch"`` (production gate), fails if ANY commercial slot is empty
    or if ANY HTML button advertises Buy/Subscribe/PayPal/Gumroad/Checkout for an
    empty slot.

    In ``mode="prelaunch"``, validates catalog parity, populated URL safety, and
    confirms ``site/assets/app.js`` contains the runtime honest-relabeling guard.
    """
    mode_norm = (mode or "launch").strip().lower()
    if mode_norm not in ("launch", "prelaunch"):
        raise ValueError(f"Unsupported mode: {mode!r} (expected 'launch' or 'prelaunch')")

    app_js_path = site_dir / "assets" / "app.js"
    if not app_js_path.is_file():
        raise FileNotFoundError(f"Missing frontend checkout map script: {app_js_path}")

    app_js_text = app_js_path.read_text(encoding="utf-8")
    checkout_urls = (
        dict(checkout_urls_override)
        if checkout_urls_override is not None
        else parse_app_js_checkout_urls(app_js_path)
    )
    known_slots = set(all_checkout_slot_names())
    elements = scan_site_checkout_elements(site_dir)
    violations: list[SlotViolation] = []

    # 1. Verify runtime honest-relabeling guard exists in app.js
    has_honest_label = (
        "Lock Launch Price" in app_js_text
        or "Reserve Launch Access (Early Jan)" in app_js_text
    )
    if not has_honest_label or "syncCheckoutSlots" not in app_js_text:
        violations.append(
            SlotViolation(
                code="missing_runtime_relabel_guard",
                slot="*",
                file="assets/app.js",
                line=1,
                detail="site/assets/app.js is missing the runtime honest-relabeling guard (syncCheckoutSlots).",
            )
        )

    # 2. Validate every populated checkout URL for HTTPS & provider host integrity
    for slot, url in sorted(checkout_urls.items()):
        if slot not in known_slots:
            violations.append(
                SlotViolation(
                    code="unknown_checkout_slot_in_map",
                    slot=slot,
                    file="assets/app.js",
                    line=1,
                    detail=f"Checkout map contains unknown slot {slot!r} not in catalog.py.",
                )
            )
        if url:
            ok, reason = is_valid_provider_checkout_url(slot, url)
            if not ok:
                violations.append(
                    SlotViolation(
                        code="invalid_checkout_url",
                        slot=slot,
                        file="assets/app.js",
                        line=1,
                        detail=reason,
                    )
                )

    # 3. Validate every HTML element referencing data-checkout-slot
    for el in elements:
        if el.slot not in known_slots:
            violations.append(
                SlotViolation(
                    code="unknown_html_slot",
                    slot=el.slot,
                    file=el.file,
                    line=el.line,
                    detail=f"HTML references unknown checkout slot {el.slot!r}.",
                )
            )
            continue

        if el.slot not in checkout_urls:
            violations.append(
                SlotViolation(
                    code="slot_missing_from_checkout_map",
                    slot=el.slot,
                    file=el.file,
                    line=el.line,
                    detail=f"Slot {el.slot!r} is missing from VERGEDOCS_CHECKOUT_URLS.",
                )
            )
            continue

        url = (checkout_urls.get(el.slot) or "").strip()
        is_lead_slot = el.slot in LEAD_CAPTURE_SLOTS

        if mode_norm == "launch":
            if not url and PURCHASE_LABEL_RE.search(el.label):
                violations.append(
                    SlotViolation(
                        code="buy_button_with_empty_slot",
                        slot=el.slot,
                        file=el.file,
                        line=el.line,
                        detail=(
                            f"Launch build advertises purchase label {el.label!r} "
                            f"for empty checkout slot {el.slot!r}."
                        ),
                    )
                )
            elif not url and not is_lead_slot:
                violations.append(
                    SlotViolation(
                        code="empty_commercial_slot_in_launch",
                        slot=el.slot,
                        file=el.file,
                        line=el.line,
                        detail=f"Commercial slot {el.slot!r} has an empty checkout URL in launch mode.",
                    )
                )

    # 4. In launch mode, also ensure every commercial slot in catalog.py is populated
    if mode_norm == "launch":
        for slot in sorted(known_slots - set(LEAD_CAPTURE_SLOTS.keys())):
            if not (checkout_urls.get(slot) or "").strip():
                if not any(v.slot == slot and v.code in ("buy_button_with_empty_slot", "empty_commercial_slot_in_launch") for v in violations):
                    violations.append(
                        SlotViolation(
                            code="empty_commercial_slot_in_launch",
                            slot=slot,
                            file="assets/app.js",
                            line=1,
                            detail=f"Commercial catalog slot {slot!r} is empty in VERGEDOCS_CHECKOUT_URLS.",
                        )
                    )

    populated_count = sum(1 for k, v in checkout_urls.items() if k not in LEAD_CAPTURE_SLOTS and v.strip())
    commercial_total = len(known_slots - set(LEAD_CAPTURE_SLOTS.keys()))

    return {
        "ok": len(violations) == 0,
        "mode": mode_norm,
        "site_dir": str(site_dir),
        "html_elements_checked": len(elements),
        "commercial_slots_populated": populated_count,
        "commercial_slots_total": commercial_total,
        "violation_count": len(violations),
        "violations": [asdict(v) for v in violations],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_checkout_slots",
        description="Validate VergeDocs checkout slots and fail non-zero if a launch build advertises Buy on empty slots.",
    )
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "site",
        help="Path to the VergeDocs static site directory.",
    )
    parser.add_argument(
        "--mode",
        choices=("launch", "prelaunch"),
        default="launch",
        help="Validation mode: 'launch' (default, fails on any empty Buy/commercial slot) or 'prelaunch'.",
    )
    parser.add_argument(
        "--checkout-urls",
        type=Path,
        default=None,
        help="Optional JSON file overriding VERGEDOCS_CHECKOUT_URLS from site/assets/app.js.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report to stdout.",
    )
    args = parser.parse_args(argv)

    override: dict[str, str] | None = None
    if args.checkout_urls is not None:
        raw = json.loads(args.checkout_urls.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            sys.stderr.write("ERROR: --checkout-urls must contain a JSON object.\n")
            return 2
        override = {str(k): str(v) for k, v in raw.items()}

    report = verify_checkout_slots(
        args.site_dir,
        mode=args.mode,
        checkout_urls_override=override,
    )

    if args.json:
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        status_label = "PASS" if report["ok"] else "FAIL"
        sys.stdout.write(
            f"[verify_checkout_slots] {status_label} (mode={report['mode']}, "
            f"populated={report['commercial_slots_populated']}/{report['commercial_slots_total']}, "
            f"elements={report['html_elements_checked']}, violations={report['violation_count']})\n"
        )
        for v in report["violations"]:
            sys.stdout.write(
                f"  - [{v['code']}] {v['file']}:{v['line']} ({v['slot']}): {v['detail']}\n"
            )

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
