"""Regression tests for QA-CRIT-02: 1099 Converter MSIX WinRT diagnostic banner."""
from __future__ import annotations

import json
import sys
import threading
import types
import urllib.request
from unittest import mock

import pytest

import app_gui
import license_gate


def _get_json(url: str, *, csrf_token: str | None = None) -> dict:
    headers = {"X-VergeDocs-CSRF": csrf_token} if csrf_token else {}
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_html(url: str) -> str:
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.read().decode("utf-8")


def test_msix_missing_winrt_shows_diagnostic_banner_instead_of_silent_lockout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QA-CRIT-02: When MSIX-packaged and winrt cannot be imported, show a clear diagnostic banner."""
    monkeypatch.setenv(license_gate.ENV_MSIX_STORE, "1")
    monkeypatch.setattr(
        app_gui,
        "get_windows_store_runtime_error",
        lambda: "Windows Store entitlement runtime (winrt.windows.services.store) could not be loaded (ModuleNotFoundError: No module named 'winrt').",
    )

    server = app_gui.create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"
    try:
        html_body = _get_html(f"{base}/")
        assert 'id="storeDiagnosticBanner" class="banner banner-error" role="alert"' in html_body
        assert "Microsoft Store License Verification Error:" in html_body
        assert "winrt.windows.services.store" in html_body
        assert "support@vergedocs.com" in html_body
        # Policy 10.8 still enforced (zero web purchase chrome)
        assert "$49" not in html_body
        assert "$149" not in html_body
        assert 'id="licenseDrawer"' not in html_body

        boot = _get_json(f"{base}/api/bootstrap", csrf_token=server.csrf_token)
        assert boot["license"]["licensed"] is False
        assert boot["msix_store"] is False
        assert boot["store_runtime_error"] is not None
        assert "winrt.windows.services.store" in boot["store_runtime_error"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.mark.parametrize("state", ["active", "inactive", "trial", "failed"])
def test_msix_store_context_requires_verified_entitlement(
    state: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When WinRT StoreContext verifies an active non-trial license, banner stays hidden and Store tier unlocks."""
    monkeypatch.delenv(license_gate.ENV_MSIX_STORE, raising=False)

    class _FakeLicense:
        is_active = state != "inactive"
        is_trial = state == "trial"
        expiration_date = None

    class _FakeStoreContext:
        @staticmethod
        def get_default():
            return _FakeStoreContext()

        async def get_app_license_async(self):
            if state == "failed":
                raise RuntimeError("Store offline")
            return _FakeLicense()

    fake_store_mod = types.ModuleType("winrt.windows.services.store")
    fake_store_mod.StoreContext = _FakeStoreContext  # type: ignore[attr-defined]
    fake_winrt = types.ModuleType("winrt")
    fake_windows = types.ModuleType("winrt.windows")
    fake_services = types.ModuleType("winrt.windows.services")

    monkeypatch.setitem(sys.modules, "winrt", fake_winrt)
    monkeypatch.setitem(sys.modules, "winrt.windows", fake_windows)
    monkeypatch.setitem(sys.modules, "winrt.windows.services", fake_services)
    monkeypatch.setitem(sys.modules, "winrt.windows.services.store", fake_store_mod)

    with (
        mock.patch.object(license_gate, "_get_win32_package_full_name", return_value="VergeDocs.1099IRISConverter_1.0.0.0_x64__8wekyb3d8bbwe"),
        mock.patch.object(license_gate, "get_current_package_family_name", return_value="VergeDocs.1099IRISConverter_8wekyb3d8bbwe"),
    ):
        server = app_gui.create_server(port=0)
        host, port = server.server_address
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://{host}:{port}"
        try:
            html_body = _get_html(f"{base}/")
            if state != "active":
                assert "Verification Unavailable" in html_body.split("<script")[0]
                assert "Unlimited" not in html_body.split("<script")[0]
                boot = _get_json(f"{base}/api/bootstrap", csrf_token=server.csrf_token)
                assert not boot["license"]["licensed"]
                assert boot["store_runtime_error"]
                return
            assert 'id="storeDiagnosticBanner" class="banner banner-error hidden"' in html_body
            assert "Microsoft Store Edition &middot; Unlimited" in html_body

            boot = _get_json(f"{base}/api/bootstrap", csrf_token=server.csrf_token)
            assert boot["license"]["licensed"] is True
            assert boot["license"]["tier"] == "store"
            assert boot["msix_store"] is True
            assert boot["store_runtime_error"] is None
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
