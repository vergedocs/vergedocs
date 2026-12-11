"""WCAG 2.1 AA Accessibility (axe-core) + Core Web Vitals Audit for VergeDocs.

Runs Playwright Chromium + real `axe-core` (via `axe-playwright-python`) across
all 9 VergeDocs commercial/conversion money pages:
  1. /
  2. /pricing/
  3. /tools/1099-converter/
  4. /tools/publisher-rescue/
  5. /tools/scan-relay/
  6. /airgap/
  7. /tools/iris-error-debugger/
  8. /tools/m365-smtp-fix-generator/
  9. /tools/pub-eol-calculator/

Verifies per page:
  - 0 WCAG 2.0 / 2.1 A & AA violations via axe-core (color-contrast, labels,
    alt text, landmarks, headings, ARIA, button/link names, etc.)
  - Visible keyboard focus ring on Tab navigation
  - Core Web Vitals & transfer budgets (LCP <= 2500ms, DOM load <= 2000ms,
    total transfer weight <= 500 KB, 0 console/page/HTTP>=400 errors)

Copyright (c) 2026 VergeDocs
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import threading
from pathlib import Path
from typing import Any

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"

MONEY_PAGES: tuple[str, ...] = (
    "/",
    "/pricing/",
    "/tools/1099-converter/",
    "/tools/publisher-rescue/",
    "/tools/scan-relay/",
    "/airgap/",
    "/tools/iris-error-debugger/",
    "/tools/m365-smtp-fix-generator/",
    "/tools/pub-eol-calculator/",
)

AXE_WCAG_AA_OPTIONS: dict[str, Any] = {
    "runOnly": {
        "type": "tag",
        "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
    },
    "resultTypes": ["violations"],
}

MAX_TRANSFER_BYTES = 500 * 1024  # 500 KB static transfer budget
MAX_DOM_LOAD_MS = 2000.0
MAX_LCP_MS = 2500.0


class _QuietHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


@pytest.fixture(scope="module")
def site_base_url():
    handler = functools.partial(_QuietHTTPHandler, directory=str(SITE_DIR))
    server = _ThreadingTCPServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        try:
            yield br
        finally:
            br.close()


def _format_violations(path: str, violations: list[dict[str, Any]]) -> str:
    lines = [f"WCAG 2.1 A/AA violations on {path} ({len(violations)} rules):"]
    for v in violations:
        nodes = v.get("nodes", [])
        sample_targets = [", ".join(n.get("target", [])) for n in nodes[:4]]
        sample_summary = nodes[0].get("failureSummary", "").replace("\n", " | ") if nodes else ""
        lines.append(
            f"  - [{v.get('impact', 'unknown')}] {v.get('id')}: {v.get('help')} "
            f"({len(nodes)} nodes; targets={sample_targets}; detail={sample_summary[:220]})"
        )
    return "\n".join(lines)


@pytest.mark.parametrize("path", MONEY_PAGES)
@pytest.mark.parametrize(
    "viewport",
    [
        pytest.param({"width": 1280, "height": 800}, id="desktop"),
        pytest.param({"width": 390, "height": 844}, id="mobile"),
    ],
)
def test_wcag_21_aa_axe_core_zero_violations(
    browser, site_base_url: str, path: str, viewport: dict[str, int]
) -> None:
    """Every money page must pass axe-core WCAG 2.0/2.1 A & AA with ZERO violations on desktop and mobile."""
    context = browser.new_context(viewport=viewport)
    page = context.new_page()
    try:
        resp = page.goto(f"{site_base_url}{path}", wait_until="networkidle")
        assert resp is not None and resp.status == 200
        # Ensure main landmark and single h1 exist semantically
        assert page.locator("main").count() >= 1, f"{path}: missing <main> landmark"
        assert page.locator("h1").count() == 1, f"{path}: expected exactly 1 <h1>"

        axe = Axe()
        results = axe.run(page, options=AXE_WCAG_AA_OPTIONS)
        violations = results.response.get("violations", [])
        assert len(violations) == 0, _format_violations(path, violations)
    finally:
        context.close()


@pytest.mark.parametrize("path", MONEY_PAGES)
def test_keyboard_focus_visibility(browser, site_base_url: str, path: str) -> None:
    """Tabbing across interactive elements must move focus and show a visible focus ring."""
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    try:
        resp = page.goto(f"{site_base_url}{path}", wait_until="networkidle")
        assert resp is not None and resp.status == 200

        focused_tags: list[str] = []
        missing_focus_ring: list[str] = []

        for _ in range(8):
            page.keyboard.press("Tab")
            info = page.evaluate(
                """() => {
                    const el = document.activeElement;
                    if (!el || el === document.body) return null;
                    const cs = window.getComputedStyle(el);
                    const hasOutline = cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth || '0') > 0;
                    const hasShadow = cs.boxShadow && cs.boxShadow !== 'none';
                    const hasBorderFocus = cs.borderColor && cs.borderWidth && parseFloat(cs.borderWidth) >= 2;
                    return {
                        tag: el.tagName.toLowerCase(),
                        text: (el.innerText || el.getAttribute('aria-label') || el.id || '').trim().slice(0, 40),
                        hasOutline,
                        hasShadow,
                        outline: cs.outline,
                        boxShadow: cs.boxShadow,
                        visible: hasOutline || hasShadow
                    };
                }"""
            )
            if info is None:
                continue
            focused_tags.append(info["tag"])
            if not info["visible"]:
                missing_focus_ring.append(
                    f"<{info['tag']}> '{info['text']}' (outline={info['outline']!r}, shadow={info['boxShadow']!r})"
                )

        assert len(focused_tags) >= 3, f"{path}: expected >=3 keyboard-focusable controls"
        assert not missing_focus_ring, (
            f"{path}: interactive elements lack visible keyboard focus indicator: {missing_focus_ring}"
        )
    finally:
        context.close()


@pytest.mark.parametrize("path", MONEY_PAGES)
def test_core_web_vitals_and_transfer_budget(browser, site_base_url: str, path: str) -> None:
    """Every money page must meet CWV LCP, DOM load, transfer weight, and zero-error budgets."""
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    bad_responses: list[str] = []
    total_bytes = 0

    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    def _on_response(resp) -> None:
        nonlocal total_bytes
        if resp.status >= 400:
            bad_responses.append(f"{resp.status} {resp.url}")
        try:
            total_bytes += len(resp.body())
        except Exception:
            pass

    page.on("response", _on_response)

    # Install LCP PerformanceObserver before navigation
    page.add_init_script(
        """() => {
            window.__vd_lcp = 0;
            try {
                new PerformanceObserver((list) => {
                    const entries = list.getEntries();
                    if (entries.length) {
                        window.__vd_lcp = entries[entries.length - 1].startTime;
                    }
                }).observe({ type: 'largest-contentful-paint', buffered: true });
            } catch (e) {}
        }"""
    )

    try:
        resp = page.goto(f"{site_base_url}{path}", wait_until="networkidle")
        assert resp is not None and resp.status == 200
        page.wait_for_timeout(150)

        metrics = page.evaluate(
            """() => {
                const nav = performance.getEntriesByType('navigation')[0];
                return {
                    domContentLoaded: nav ? nav.domContentLoadedEventEnd : 0,
                    loadEventEnd: nav ? nav.loadEventEnd : 0,
                    lcp: window.__vd_lcp || 0
                };
            }"""
        )

        assert not console_errors, f"{path}: console errors: {console_errors}"
        assert not page_errors, f"{path}: page errors: {page_errors}"
        assert not bad_responses, f"{path}: failed HTTP resources: {bad_responses}"
        assert total_bytes <= MAX_TRANSFER_BYTES, (
            f"{path}: total transfer {total_bytes} bytes exceeds {MAX_TRANSFER_BYTES} byte budget"
        )
        assert metrics["domContentLoaded"] <= MAX_DOM_LOAD_MS, (
            f"{path}: domContentLoaded {metrics['domContentLoaded']:.1f}ms > {MAX_DOM_LOAD_MS}ms"
        )
        assert metrics["lcp"] <= MAX_LCP_MS, (
            f"{path}: LCP {metrics['lcp']:.1f}ms > {MAX_LCP_MS}ms"
        )
    finally:
        context.close()
