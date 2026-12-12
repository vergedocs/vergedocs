"""Regression tests for QA-CRIT-03: Publisher Rescue MSIX Store entitlement & frozen key pinning."""
from __future__ import annotations

import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

import license_gate
from license_gate import (
    DEFAULT_PUBLIC_KEY_B64,
    ENV_MSIX_STORE,
    LICENSED_ALLOWED_FORMATS,
    TRIAL_ALLOWED_FORMATS,
    TRIAL_MAX_FILES,
    LicenseError,
    LicenseGate,
    export_public_key_b64url,
    generate_keypair,
    is_msix_packaged,
    issue_license,
    msix_store_claims,
    verify_windows_store_entitlement,
)


def _install_fake_winrt(
    monkeypatch: pytest.MonkeyPatch,
    *,
    is_active: bool,
    is_trial: bool,
    expiration_date: datetime | None = None,
    return_none_ctx: bool = False,
    return_none_license: bool = False,
) -> None:
    class _FakeAppLicense:
        def __init__(self) -> None:
            self.is_active = is_active
            self.is_trial = is_trial
            self.expiration_date = expiration_date

    class _FakeStoreContext:
        @staticmethod
        def get_default():
            if return_none_ctx:
                return None
            return _FakeStoreContext()

        async def get_app_license_async(self):
            if return_none_license:
                return None
            return _FakeAppLicense()

    fake_store = types.ModuleType("winrt.windows.services.store")
    fake_store.StoreContext = _FakeStoreContext  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "winrt", types.ModuleType("winrt"))
    monkeypatch.setitem(sys.modules, "winrt.windows", types.ModuleType("winrt.windows"))
    monkeypatch.setitem(sys.modules, "winrt.windows.services", types.ModuleType("winrt.windows.services"))
    monkeypatch.setitem(sys.modules, "winrt.windows.services.store", fake_store)


def test_env_msix_store_never_unlocks_paid_claims_and_disabled_when_frozen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QA-CRIT-03(a): Setting VERGEDOCS_MSIX_STORE=1 MUST NOT unlock paid claims."""
    monkeypatch.setenv(ENV_MSIX_STORE, "1")

    # Allowed for Policy 10.8 UI rendering in unfrozen pytest only
    assert is_msix_packaged() is True

    # Claims MUST stay Free Trial (3 files, PDF only)
    claims = LicenseGate().get_claims()
    assert claims.is_licensed is False
    assert claims.mode == "trial"
    assert claims.tier == "trial"
    assert claims.max_files == TRIAL_MAX_FILES
    assert claims.allowed_formats == TRIAL_ALLOWED_FORMATS
    assert claims.cli_batch_enabled is False

    # Direct msix_store_claims() fails closed without verified StoreContext
    with pytest.raises(LicenseError) as exc_unverified:
        msix_store_claims()
    assert exc_unverified.value.code == "store_entitlement_unverified"

    # Frozen production binary disables ENV_MSIX_STORE even for is_msix_packaged()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert is_msix_packaged() is False
    assert LicenseGate().get_claims().is_licensed is False


def test_frozen_build_ignores_env_public_key_and_key_file_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QA-CRIT-03(b): Compiled production binaries always pin DEFAULT_PUBLIC_KEY_B64."""
    assert DEFAULT_PUBLIC_KEY_B64 == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"

    priv_pem, pub_pem = generate_keypair()
    forged_token = issue_license(priv_pem, holder="Attacker Org", tier="agency")
    attacker_pub_b64 = export_public_key_b64url(pub_pem)
    attacker_pub_file = tmp_path / "attacker_pub.pem"
    attacker_pub_file.write_bytes(pub_pem)

    # 1. Frozen build ignores VERGEDOCS_PUB_PUBLIC_KEY
    monkeypatch.setenv("VERGEDOCS_PUB_PUBLIC_KEY", attacker_pub_b64)
    monkeypatch.delenv("VERGEDOCS_PUB_PUBLIC_KEY_FILE", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    gate_env_key = LicenseGate(license_token=forged_token)
    assert gate_env_key._public_key == DEFAULT_PUBLIC_KEY_B64
    with pytest.raises(LicenseError) as exc1:
        gate_env_key.get_claims()
    assert exc1.value.code == "license_invalid_signature"

    # 2. Frozen build also ignores VERGEDOCS_PUB_PUBLIC_KEY_FILE
    monkeypatch.delenv("VERGEDOCS_PUB_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("VERGEDOCS_PUB_PUBLIC_KEY_FILE", str(attacker_pub_file))

    gate_env_file = LicenseGate(license_token=forged_token)
    assert gate_env_file._public_key == DEFAULT_PUBLIC_KEY_B64
    with pytest.raises(LicenseError) as exc2:
        gate_env_file.get_claims()
    assert exc2.value.code == "license_invalid_signature"

    for override in ({"public_key": pub_pem}, {"public_key_file": attacker_pub_file}):
        with pytest.raises(LicenseError):
            LicenseGate(license_token=forged_token, **override).get_claims()
    with pytest.raises(LicenseError):
        license_gate.verify_license(forged_token, pub_pem)
    monkeypatch.setenv("VERGEDOCS_PUB_LICENSE_KEY", forged_token)
    monkeypatch.setenv("VERGEDOCS_PUB_LICENSE_FILE", str(tmp_path / "missing"))
    assert LicenseGate(use_stored_license=False).get_claims().mode == "trial"



@pytest.mark.parametrize(
    "case_name,kwargs",
    [
        ("trial_active", {"is_active": True, "is_trial": True}),
        ("inactive_nontrial", {"is_active": False, "is_trial": False}),
        ("inactive_trial", {"is_active": False, "is_trial": True}),
        (
            "expired_nontrial",
            {
                "is_active": True,
                "is_trial": False,
                "expiration_date": datetime.now(timezone.utc) - timedelta(hours=2),
            },
        ),
        ("none_context", {"is_active": True, "is_trial": False, "return_none_ctx": True}),
        ("none_license", {"is_active": True, "is_trial": False, "return_none_license": True}),
    ],
)
def test_store_context_unpaid_or_trial_stays_free_trial(
    monkeypatch: pytest.MonkeyPatch,
    case_name: str,
    kwargs: dict,
) -> None:
    """QA-CRIT-03(c): Unpaid, trial, inactive, or expired StoreContext MUST stay Free Trial."""
    _ = case_name
    _install_fake_winrt(monkeypatch, **kwargs)

    with mock.patch.object(
        license_gate,
        "_get_win32_package_full_name",
        return_value="VergeDocs.PublisherRescue_1.0.0.0_x64__8wekyb3d8bbwe",
    ):
        assert verify_windows_store_entitlement() is None
        claims = LicenseGate().get_claims()
        assert claims.is_licensed is False
        assert claims.mode == "trial"
        assert claims.tier == "trial"
        assert claims.max_files == TRIAL_MAX_FILES
        assert claims.allowed_formats == TRIAL_ALLOWED_FORMATS


def test_store_context_active_nontrial_unlocks_paid_claims_only_inside_msix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QA-CRIT-03(c): Active non-trial StoreContext unlocks paid claims inside real MSIX, never outside."""
    future_exp = datetime.now(timezone.utc) + timedelta(days=365)
    _install_fake_winrt(monkeypatch, is_active=True, is_trial=False, expiration_date=future_exp)

    # Outside real Win32 MSIX package -> MUST fail closed
    with mock.patch.object(license_gate, "_get_win32_package_full_name", return_value=None):
        assert verify_windows_store_entitlement() is None
        assert LicenseGate().get_claims().is_licensed is False

    # Inside real Win32 MSIX package -> unlocks full paid Store claims
    with mock.patch.object(
        license_gate,
        "_get_win32_package_full_name",
        return_value="VergeDocs.PublisherRescue_1.0.0.0_x64__8wekyb3d8bbwe",
    ):
        claims = LicenseGate().get_claims()
        assert claims.is_licensed is True
        assert claims.mode == "licensed"
        assert claims.tier == "store"
        assert claims.max_files is None
        assert claims.allowed_formats == LICENSED_ALLOWED_FORMATS
        assert claims.cli_batch_enabled is True
        assert claims.algorithm == "windows-store-context"
