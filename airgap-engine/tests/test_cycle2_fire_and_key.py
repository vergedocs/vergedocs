"""Cycle-2 Audit Repair Regression Tests for VergeDocs Airgap Engine (FIRE & Embedded Public Key).

Covers:
  - C1: Exact B-record offsets pos 287 Foreign Indicator, pos 288-327 Name 1, pos 328-367 Name 2
  - H7: Signed negative 1099-B losses preserved in _parse_cents and B/C/K tie-outs
  - H7: Continuous un-delimited 750-byte FIRE stream support
  - H7: Per-slot B-vs-C, B-vs-K, and C/T payee count reconciliation tie-outs
  - H7: iris_rows excludes Box 4 / DIV Code A federal withholding from Total Payments,
        emits blank "" for unused boxes, infers actual Payer TIN type (EIN vs SSN),
        and emits unhyphenated 9-digit TINs when unmasked
  - H3: Embedded PRODUCTION_PUBLIC_KEY_B64URL fallback in LicenseManager._resolve_public_key()
        (overridable via VERGEDOCS_PUBLIC_KEY / VERGEDOCS_PUBLIC_KEY_FILE)
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[1]
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import extractors  # noqa: E402
import license_manager  # noqa: E402


def _put(buf: list[str], pos1: int, val: str, width: int, *, right: bool = False, fill: str = " ") -> None:
    s = val.rjust(width, fill) if right else val.ljust(width, fill)
    buf[pos1 - 1 : pos1 - 1 + width] = list(s[:width])


def _fmt_amt(cents: int, width: int) -> str:
    return ("-" + str(abs(cents)).rjust(width - 1, "0")) if cents < 0 else str(cents).rjust(width, "0")


def _build_fire(
    *,
    ret_code: str = "NE",
    payer_tin: str = "123456780",
    payer_name: str = "ACME PAYER LLC",
    payee_name_1: str = "GLOBAL REIT TRUST",
    payee_name_2: str = "ATTN TAX DESK",
    foreign_ind: str = "1",
    b_amounts: dict[int, int] | None = None,
    c_amounts: dict[int, int] | None = None,
    k_amounts: dict[int, int] | None = None,
    c_payees: int = 1,
    t_payees: int = 1,
    state_tax: int = 0,
    k_state_tax: int = 0,
    cfs_code: str = "",
    continuous: bool = False,
) -> bytes:
    b_amounts = b_amounts if b_amounts is not None else {0: 150000, 3: 30000}
    c_amounts = c_amounts if c_amounts is not None else dict(b_amounts)

    t = [" "] * 750
    _put(t, 1, "T", 1)
    _put(t, 2, "2026", 4)
    _put(t, 7, "123456781", 9)
    _put(t, 16, "00001", 5)
    _put(t, 30, "TEST TRANSMITTER", 40)
    _put(t, 296, str(t_payees), 8, right=True, fill="0")

    a = [" "] * 750
    _put(a, 1, "A", 1)
    _put(a, 2, "2026", 4)
    _put(a, 12, payer_tin, 9)
    _put(a, 26, ret_code, 2)
    _put(a, 53, payer_name, 40)
    _put(a, 174, "BOSTON", 40)
    _put(a, 214, "MA", 2)
    _put(a, 216, "02108", 9)

    b = [" "] * 750
    _put(b, 1, "B", 1)
    _put(b, 2, "2026", 4)
    _put(b, 11, "2", 1)
    _put(b, 12, "234567891", 9)
    _put(b, 21, "ACC-001", 20)
    for idx, val in b_amounts.items():
        _put(b, 55 + idx * 12, _fmt_amt(val, 12), 12)
    _put(b, 287, foreign_ind, 1)
    _put(b, 288, payee_name_1, 40)
    _put(b, 328, payee_name_2, 40)
    _put(b, 368, "100 MAIN ST", 40)
    _put(b, 448, "BOSTON", 40)
    _put(b, 488, "MA", 2)
    _put(b, 490, "02108", 9)
    if state_tax:
        _put(b, 723, str(state_tax), 12, right=True, fill="0")
    if cfs_code:
        _put(b, 747, cfs_code, 2)

    c = [" "] * 750
    _put(c, 1, "C", 1)
    _put(c, 2, str(c_payees), 8, right=True, fill="0")
    for idx, val in c_amounts.items():
        _put(c, 16 + idx * 18, _fmt_amt(val, 18), 18)

    records = ["".join(t), "".join(a), "".join(b), "".join(c)]

    if k_amounts is not None and cfs_code:
        k = [" "] * 750
        _put(k, 1, "K", 1)
        _put(k, 2, "1", 8, right=True, fill="0")
        for idx, val in k_amounts.items():
            _put(k, 16 + idx * 18, _fmt_amt(val, 18), 18)
        if k_state_tax:
            _put(k, 707, str(k_state_tax), 18, right=True, fill="0")
        _put(k, 747, cfs_code, 2)
        records.append("".join(k))

    f = [" "] * 750
    _put(f, 1, "F", 1)
    _put(f, 2, "1", 8, right=True, fill="0")
    _put(f, 50, "1", 8, right=True, fill="0")
    records.append("".join(f))

    if continuous:
        return "".join(records).encode("ascii")
    return ("\r\n".join(records) + "\r\n").encode("ascii")


def test_c1_fire_offsets_287_288_328_and_iris_rows_rules():
    # Sole-prop SSN payer ('071234567', no business suffix), Box 1 = $1,500.00, Box 4 = $300.00
    raw = _build_fire(
        ret_code="NE",
        payer_tin="071234567",
        payer_name="JORDAN SMITH",
        payee_name_1="GLOBAL REIT TRUST",
        payee_name_2="ATTN TAX DESK",
        foreign_ind="1",
        b_amounts={0: 150000, 3: 30000},
        state_tax=0,
    )
    res = extractors.extract_fire(raw, unmask_tin=True)
    tbl = res["tables"][0]
    cols = tbl["columns"]
    row = dict(zip(cols, tbl["rows"][0]))

    # Exact pos 287 / 288-327 / 328-367 (no leading '1' bleeding into Payee Name!)
    assert row["Foreign Country Indicator"] == "1"
    assert row["Payee Name"] == "GLOBAL REIT TRUST ATTN TAX DESK"
    assert not row["Payee Name"].startswith("1")

    # Payer TIN type inferred as SSN; unmasked TINs are unhyphenated 9-digit strings
    assert row["Payer TIN Type"] == "SSN"
    assert row["Payer TIN"] == "071234567"
    assert row["Payee TIN"] == "234567891"

    # Box 4 withholding MUST NOT be summed into Total Payments!
    assert row["Amount 1"] == "1500.00"
    assert row["Federal Tax Withheld"] == "300.00"
    assert row["Total Payments"] == "1500.00"
    # Unused state tax emits blank "", not "0.00"
    assert row["State Tax Withheld"] == ""
    assert res["metadata"]["validation"]["tie_out_passed"] is True


def test_h7_signed_negative_1099b_and_continuous_750_stream():
    # 1099-B: Proceeds (slot 1 / code 2) = $1,000.00, Closed Contracts Loss (slot 8 / code 9) = -$425.50
    raw = _build_fire(
        ret_code="B ",
        b_amounts={1: 100000, 8: -42550},
        c_amounts={1: 100000, 8: -42550},
        foreign_ind=" ",
        continuous=True,
    )
    assert b"\n" not in raw and b"\r" not in raw and len(raw) % 750 == 0
    assert extractors._looks_like_irs_fire(raw) is True

    res = extractors.extract_document(raw, filename="brokerage_stream.dat", unmask_tin=True)
    assert res["format"] == "fire"
    val = res["metadata"]["validation"]
    assert val["tie_out_passed"] is True
    assert val["b_vs_c_passed"] is True
    tbl = res["tables"][0]
    row = dict(zip(tbl["columns"], tbl["rows"][0]))
    # Unused Amount 1 is blank "", Total Payments = 1000.00 - 425.50 = 574.50
    assert row["Amount 1"] == ""
    assert row["Total Payments"] == "574.50"


def test_h7_per_slot_b_vs_c_b_vs_k_and_ct_payee_count_tie_outs():
    # (a) B vs C slot mismatch -> b_vs_c_passed = False
    bad_c = _build_fire(b_amounts={0: 150000}, c_amounts={0: 150001})
    res_bad_c = extractors.extract_fire(bad_c)
    assert res_bad_c["metadata"]["validation"]["b_vs_c_passed"] is False
    assert res_bad_c["metadata"]["validation"]["tie_out_passed"] is False
    assert "1" in res_bad_c["metadata"]["validation"]["payer_tie_outs"][0]["slot_mismatches"]

    # (b) B vs K slot mismatch -> b_vs_k_passed = False
    bad_k = _build_fire(
        b_amounts={0: 150000},
        c_amounts={0: 150000},
        k_amounts={0: 149999},
        cfs_code="25",
    )
    res_bad_k = extractors.extract_fire(bad_k)
    assert res_bad_k["metadata"]["validation"]["b_vs_c_passed"] is True
    assert res_bad_k["metadata"]["validation"]["b_vs_k_passed"] is False
    assert res_bad_k["metadata"]["validation"]["tie_out_passed"] is False

    # (c) T-record and C-record payee count mismatch detected
    bad_cnt = _build_fire(b_amounts={0: 150000}, c_amounts={0: 150000}, c_payees=2, t_payees=3)
    res_bad_cnt = extractors.extract_fire(bad_cnt)
    assert res_bad_cnt["metadata"]["validation"]["t_record_payee_match"] is False
    assert res_bad_cnt["metadata"]["validation"]["c_record_payee_match"] is False
    assert res_bad_cnt["metadata"]["validation"]["tie_out_passed"] is False


def test_h3_embedded_production_public_key_fallback_and_override(monkeypatch: pytest.MonkeyPatch):
    assert license_manager.PRODUCTION_PUBLIC_KEY_B64URL == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    monkeypatch.delenv("VERGEDOCS_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("VERGEDOCS_PUBLIC_KEY_FILE", raising=False)

    # Default fallback returns embedded production public key (never None!)
    lm_default = license_manager.LicenseManager(license_token="vd_airgap_v1.e30.AAAA", eval_mode=False)
    assert lm_default._public_key == license_manager.PRODUCTION_PUBLIC_KEY_B64URL

    # Overridable via VERGEDOCS_PUBLIC_KEY env var
    priv_pem, pub_pem = license_manager.generate_keypair()
    pub_b64 = license_manager.export_public_key_b64url(pub_pem)
    token = license_manager.issue_license(priv_pem, org="Override Org", tier="enterprise", max_cores=8)
    monkeypatch.setenv("VERGEDOCS_PUBLIC_KEY", pub_b64)
    lm_override = license_manager.LicenseManager(license_token=token, eval_mode=False)
    claims = lm_override.get_claims()
    assert claims.org == "Override Org"
    assert claims.tier == "enterprise"
