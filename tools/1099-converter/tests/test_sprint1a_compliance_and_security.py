"""Sprint 1A IRS Compliance, OpSec, Security, and MSIX Regression Tests.

Validates:
1. Official IRS Pub. 1220 B-record offsets: 18 amount slots (1..9, A..G, H=247-258,
   J=259-270), blanks 271-286, Foreign Indicator 287, Name 1 288-327, Name 2 328-367,
   plus C-record H/J tie-outs and K-record tie-outs across ALL 18 slots.
2. Pub. 1220 form-specific mappings: 1099-DIV (5/A/H/J, no 4), 1099-MISC (9/A/C/D/E, no B),
   1099-R (Box 7 dist code 545-546, 547/548/549 indicators never leaking to direct_sales/fatca),
   1099-B (signed negative loss amounts in B/C/K and preflight).
3. Official IRS Pub. 5717 IRIS Taxpayer Portal CSV (split entity/individual names,
   blank unused optional boxes, Corrected=Y/N, strict (tax_year, payer_tin, form_type)
   batching) and Pub. 5718 XML (urn:us:gov:treasury:irs:ir, <IRTransmission>/<IRSubmission>,
   <IssuerDetail>/<RecipientDetail>, quote attribute escaping, strict TIN validation).
4. Zero raw 8-digit, 9-digit, or hyphenated TIN leakage when mask_tins=True across
   reconciliation JSON, preflight JSON, Markdown, CSV, CLI stdout, and GUI JSON.
5. Pre-flight fixes: valid IRS ITINs, sole-prop Payer SSNs, $0 direct sales on NEC/MISC,
   missing domestic payer_city, and CLI --strict aborting on preflight failures.
6. CLI to-fire (--test-file default False, Unicode transliteration, license enforcement),
   word-boundary _resolve_csv_box_mapping, and 0-arg / file-path GUI auto-launch + gui_main.
7. app_gui.py: dynamic form columns (1099-B/1099-DIV), single batch build in /api/iris-batches,
   Host/Origin DNS rebinding protection, %LOCALAPPDATA% license persistence, .1099 file input,
   MSIX Store auto-unlock (Policy 10.8), and unified Ed25519 production public key.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import csv
import io
import json
import sys
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import pytest

TOOL_DIR = Path(__file__).resolve().parents[1]
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import app_gui  # noqa: E402
import cli  # noqa: E402
import gui_main  # noqa: E402
import iris_exchange  # noqa: E402
import license_gate  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    FORM_BOX_DEFINITIONS,
    parse_fire_text,
    render_iris_csv,
)
from iris_exchange import (  # noqa: E402
    IrisExchangeError,
    _resolve_csv_box_mapping,
    iris_csv_to_fire,
    iris_xml_to_fire,
    render_iris_portal_batches,
    render_iris_xml,
)
from license_gate import (  # noqa: E402
    DEFAULT_PUBLIC_KEY_B64URL,
    ENV_MSIX_STORE,
    ENV_PUBLIC_KEY,
    default_license_file_path,
    export_public_key_b64url,
    generate_keypair,
    is_msix_packaged,
    issue_license,
    resolve_license_status,
)
from preflight import (  # noqa: E402
    render_preflight_markdown,
    run_preflight_checks,
)


def _put(buf: list[str], start_1based: int, end_1based: int, value: str, *, right: bool = False, fill: str = " ") -> None:
    width = end_1based - start_1based + 1
    formatted = value.rjust(width, fill) if right else value.ljust(width, fill)
    assert len(formatted) == width
    buf[start_1based - 1 : end_1based] = list(formatted)


def _fmt_amt(val: int, width: int) -> str:
    if val < 0:
        return "-" + str(abs(val)).rjust(width - 1, "0")
    return str(val).rjust(width, "0")


def _t_rec(year: str, total_payees: int, *, tin: str = "123456781", test_ind: str = " ", seq: int = 1) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "T")
    _put(buf, 2, 5, year)
    _put(buf, 7, 15, tin)
    _put(buf, 16, 20, "00001")
    _put(buf, 28, 28, test_ind)
    _put(buf, 30, 69, "VERGEDOCS TRANSMITTER")
    _put(buf, 110, 149, "VERGEDOCS FILER")
    _put(buf, 190, 229, "100 MAIN STREET")
    _put(buf, 230, 269, "BOSTON")
    _put(buf, 270, 271, "MA")
    _put(buf, 272, 280, "02108")
    _put(buf, 296, 303, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _a_rec(
    year: str,
    payer_tin: str,
    ret_code: str,
    amount_codes: str,
    payer_name_1: str,
    seq: int,
    *,
    payer_name_2: str = "",
    address: str = "200 MARKET PLAZA",
    city: str = "HOBOKEN",
    state: str = "NJ",
    zip_code: str = "07030",
    cfs: str = " ",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, cfs)
    _put(buf, 12, 20, payer_tin)
    _put(buf, 21, 24, (payer_name_1[:4] or "PAYR").upper())
    _put(buf, 26, 27, ret_code)
    _put(buf, 28, 45, amount_codes)
    _put(buf, 53, 92, payer_name_1)
    if payer_name_2:
        _put(buf, 93, 132, payer_name_2)
    _put(buf, 134, 173, address)
    _put(buf, 174, 213, city)
    _put(buf, 214, 215, state)
    _put(buf, 216, 224, zip_code)
    _put(buf, 225, 239, "2015550100")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _b_rec(
    year: str,
    tin_type: str,
    payee_tin: str,
    payee_name_1: str,
    amounts: dict[str, int],
    seq: int,
    *,
    payee_name_2: str = "",
    foreign_ind: str = "",
    corrected: str = " ",
    account_no: str = "ACCT-001",
    address: str = "50 HARBOR WAY",
    city: str = "BOSTON",
    state: str = "MA",
    zip_code: str = "02108",
    direct_sales: str = "",
    fatca: str = "",
    dist_code: str = "",
    taxable_not_det: str = "",
    ira_sep_simple: str = "",
    total_dist: str = "",
    state_tax: int = 0,
    cfs_code: str = "",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, corrected)
    _put(buf, 7, 10, (payee_name_1[:4] or "RECP").upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, account_no)
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts:
            start = 55 + idx * 12
            _put(buf, start, start + 11, _fmt_amt(amounts[code], 12))
    if foreign_ind:
        _put(buf, 287, 287, foreign_ind)
    _put(buf, 288, 327, payee_name_1)
    if payee_name_2:
        _put(buf, 328, 367, payee_name_2)
    _put(buf, 368, 407, address)
    _put(buf, 448, 487, city)
    _put(buf, 488, 489, state)
    _put(buf, 490, 498, zip_code)
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if dist_code:
        _put(buf, 545, 546, dist_code)
    if taxable_not_det:
        _put(buf, 547, 547, taxable_not_det)
    elif direct_sales:
        _put(buf, 547, 547, direct_sales)
    if ira_sep_simple:
        _put(buf, 548, 548, ira_sep_simple)
    elif fatca:
        _put(buf, 548, 548, fatca)
    if total_dist:
        _put(buf, 549, 549, total_dist)
    if state_tax:
        _put(buf, 723, 734, str(state_tax), right=True, fill="0")
    if cfs_code:
        _put(buf, 747, 748, cfs_code)
    return "".join(buf)


def _c_rec(payee_count: int, totals: dict[str, int], seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "C")
    _put(buf, 2, 9, str(payee_count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals:
            start = 16 + idx * 18
            _put(buf, start, start + 17, _fmt_amt(totals[code], 18))
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _k_rec(payee_count: int, totals: dict[str, int], cfs_code: str, seq: int, *, state_tax: int = 0) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "K")
    _put(buf, 2, 9, str(payee_count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals:
            start = 16 + idx * 18
            _put(buf, start, start + 17, _fmt_amt(totals[code], 18))
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if state_tax:
        _put(buf, 707, 724, str(state_tax), right=True, fill="0")
    _put(buf, 747, 748, cfs_code)
    return "".join(buf)


def _f_rec(payer_count: int, total_payees: int, seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "F")
    _put(buf, 2, 9, str(payer_count), right=True, fill="0")
    _put(buf, 10, 30, "0" * 21)
    _put(buf, 50, 57, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


# ---------------------------------------------------------------------------
# 1. Unified Public Key & Pub. 1220 B-Record 287/288/328 + H/J + K-Record
# ---------------------------------------------------------------------------


def test_unified_production_ed25519_public_key():
    assert DEFAULT_PUBLIC_KEY_B64URL == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    assert len(DEFAULT_PUBLIC_KEY_B64URL) == 43


def test_pub1220_b_record_offsets_287_288_328_and_hj_and_k_record_tieouts():
    assert B_AMOUNT_CODES == (
        "1", "2", "3", "4", "5", "6", "7", "8", "9",
        "A", "B", "C", "D", "E", "F", "G", "H", "J",
    )
    assert C_CONTROL_CODES == B_AMOUNT_CODES

    # 1099-DIV with slots 1, 5 (Sec 199A), A (Box 4 Fed Withheld), H (Box 2e Sec 897 Ord), J (Box 2f Sec 897 Cap)
    amounts = {"1": 500000, "5": 120000, "A": 75000, "H": 45000, "J": 22500}
    b_line = _b_rec(
        "2026", "1", "234567891", "GLOBAL REIT TRUST",
        amounts, seq=3, payee_name_2="ATTN TAX DESK", foreign_ind="1",
        city="TORONTO", state="", zip_code="", cfs_code="25",
    )
    # Verify exact 1-based byte positions in the 750-byte record
    assert b_line[246:258] == "000000045000"  # H at pos 247-258
    assert b_line[258:270] == "000000022500"  # J at pos 259-270
    assert b_line[270:286] == " " * 16        # Blanks at pos 271-286
    assert b_line[286] == "1"                 # Foreign Country Indicator at pos 287
    assert b_line[287:327].strip() == "GLOBAL REIT TRUST"  # Name 1 at pos 288-327
    assert b_line[327:367].strip() == "ATTN TAX DESK"      # Name 2 at pos 328-367

    lines = [
        _t_rec("2026", 1, seq=1),
        _a_rec("2026", "123456780", "1 ", "15AHJ", "VANGUARD TEST FUND INC", seq=2, cfs="1"),
        b_line,
        _c_rec(1, amounts, seq=4),
        _k_rec(1, amounts, "25", seq=5),
        _f_rec(1, 1, seq=6),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True
    assert res.errors == []

    payee = res.payer_groups[0].payees[0]
    assert payee.foreign_country_indicator == "1"
    assert payee.payee_name_1 == "GLOBAL REIT TRUST"
    assert payee.payee_name_2 == "ATTN TAX DESK"
    assert payee.amounts_cents["H"] == 45000
    assert payee.amounts_cents["J"] == 22500
    assert res.payer_tie_outs[0]["box_tie_outs"]["H"]["passed"] is True
    assert res.payer_tie_outs[0]["box_tie_outs"]["J"]["passed"] is True
    assert res.payer_tie_outs[0]["state_totals"][0]["passed"] is True

    # Corrupt ONLY slot J in K-record -> K-record tie-out MUST fail (reconciles all slots 1..9, A..J)
    bad_k = _k_rec(1, {**amounts, "J": 22501}, "25", seq=5)
    res_bad_k = parse_fire_text("\r\n".join([lines[0], lines[1], lines[2], lines[3], bad_k, lines[5]]), strict_tin=True)
    assert res_bad_k.tie_out_passed is False
    assert any(e.code == "state_total_mismatch" for e in res_bad_k.errors)

    # Roundtrip via CSV -> FIRE must preserve exact 247-270 / 287 / 288-327 / 328-367 offsets!
    csv_text, _ = render_iris_csv(res, mask_tins=False)
    fire_rt, res_rt = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    assert res_rt.tie_out_passed is True
    b_rt = [ln for ln in fire_rt.splitlines() if ln.startswith("B")][0]
    assert b_rt[246:258] == "000000045000"
    assert b_rt[258:270] == "000000022500"
    assert b_rt[287:327].strip() == "GLOBAL REIT TRUST"
    assert b_rt[327:367].strip() == "ATTN TAX DESK"


# ---------------------------------------------------------------------------
# 2. Form-Specific Pub. 1220 Mappings (DIV, MISC, R, B)
# ---------------------------------------------------------------------------


def test_div_and_misc_pub1220_amount_code_mappings():
    div = FORM_BOX_DEFINITIONS["1099-DIV"]
    assert "4" not in div
    assert "Box 5" in div["5"][0] and "199A" in div["5"][0]
    assert "Box 4" in div["A"][0] and "withheld" in div["A"][0].lower()
    assert "Box 2e" in div["H"][0] and "897" in div["H"][0]
    assert "Box 2f" in div["J"][0] and "897" in div["J"][0]

    misc = FORM_BOX_DEFINITIONS["1099-MISC"]
    assert "9" not in misc
    assert "B" not in misc  # Excess golden parachute moved to 1099-NEC Box 3 in TY2025+
    assert "G" not in misc  # Prior-year NEC (TY2019 & prior only)
    assert "Box 9" in misc["A"][0] and "Crop" in misc["A"][0]
    assert "Box 10" in misc["C"][0] and "attorney" in misc["C"][0].lower()
    assert "Box 11" in misc["F"][0] and "Fish" in misc["F"][0]
    assert "Box 12" in misc["D"][0] and "409A" in misc["D"][0]
    assert "Box 15" in misc["E"][0] and "Nonqualified" in misc["E"][0]

    # Word-boundary CSV box mapping: Box 10 must NEVER overwrite Box 1!
    mapped = _resolve_csv_box_mapping(
        "1099-MISC",
        ["Box 1 - Rents", "Box 10 - Gross proceeds paid to an attorney", "Box 10 Custom Label"],
    )
    assert mapped["Box 1 - Rents"] == "1"
    assert mapped["Box 10 - Gross proceeds paid to an attorney"] == "C"
    assert mapped["Box 10 Custom Label"] == "C"


def test_1099_r_indicators_extracted_and_not_mapped_to_direct_sales_or_fatca():
    lines = [
        _t_rec("2026", 1, seq=1),
        _a_rec("2026", "123456780", "9 ", "124", "RETIREMENT TRUST CORP", seq=2),
        _b_rec(
            "2026", "2", "234567891", "MARIA LOPEZ",
            {"1": 250000, "2": 250000, "4": 50000}, seq=3,
            dist_code="7A", taxable_not_det="1", ira_sep_simple="1", total_dist="1",
        ),
        _c_rec(1, {"1": 250000, "2": 250000, "4": 50000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True
    payee = res.payer_groups[0].payees[0]
    assert payee.distribution_code == "7A"
    assert payee.taxable_amount_not_determined == "1"
    assert payee.ira_sep_simple_indicator == "1"
    assert payee.total_distribution_indicator == "1"
    assert payee.direct_sales_indicator == ""
    assert payee.fatca_indicator == ""

    # Verify CSV and XML round-trip preserve 1099-R indicators
    csv_text, _ = render_iris_csv(res, mask_tins=False)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows[0].keys()) == 67
    assert rows[0]["Box 7 - Distribution code(s)"] == "7A"
    assert rows[0]["Box 2b - Taxable amount not determined"] == "Y"
    assert rows[0]["IRA/SEP/SIMPLE"] == "Y"
    assert rows[0]["Box 2b - Total distribution"] == "Y"

    _, res_csv = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    p_csv = res_csv.payer_groups[0].payees[0]
    assert p_csv.distribution_code == "7A"
    assert p_csv.taxable_amount_not_determined == "1"
    assert p_csv.ira_sep_simple_indicator == "1"
    assert p_csv.total_distribution_indicator == "1"
    assert p_csv.direct_sales_indicator == ""
    assert p_csv.fatca_indicator == ""

    xml_text, _ = render_iris_xml(res, mask_tins=False)
    _, res_xml = iris_xml_to_fire(xml_text, strict_tin=True)
    p_xml = res_xml.payer_groups[0].payees[0]
    assert p_xml.distribution_code == "7A"
    assert p_xml.taxable_amount_not_determined == "1"
    assert p_xml.ira_sep_simple_indicator == "1"
    assert p_xml.total_distribution_indicator == "1"


def test_1099_b_signed_negative_loss_amounts_in_parser_preflight_and_roundtrip():
    amounts = {"2": 100000, "3": 150000, "7": -42550, "A": -42550}
    lines = [
        _t_rec("2026", 1, seq=1),
        _a_rec("2026", "123456780", "B ", "237A", "APEX BROKERAGE LLC", seq=2),
        _b_rec("2026", "2", "234567891", "DAVID CHEN", amounts, seq=3),
        _c_rec(1, amounts, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True
    assert res.errors == []
    assert res.payer_groups[0].payees[0].amounts_cents["7"] == -42550
    assert res.payer_groups[0].payees[0].amounts_cents["A"] == -42550

    pf = run_preflight_checks(res, target_tax_year="2026", mask_tins=False)
    assert pf.ready_to_file is True
    assert pf.errors == []

    # Roundtrip negative loss through official 59-col Portal CSV (Box 9 / Code A), legacy CSV, and Exchange XML
    csv_text, _ = render_iris_csv(res, mask_tins=False)
    _, res_csv = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    assert res_csv.tie_out_passed is True
    assert res_csv.payer_groups[0].payees[0].amounts_cents["A"] == -42550

    legacy_csv, _ = render_iris_csv(res, mask_tins=False, csv_format="legacy")
    _, res_legacy = iris_csv_to_fire(legacy_csv, transmitter_tin="123456781", strict_tin=True)
    assert res_legacy.tie_out_passed is True
    assert res_legacy.payer_groups[0].payees[0].amounts_cents["7"] == -42550
    assert res_legacy.payer_groups[0].payees[0].amounts_cents["A"] == -42550

    xml_text, _ = render_iris_xml(res, mask_tins=False)
    _, res_xml = iris_xml_to_fire(xml_text, strict_tin=True)
    assert res_xml.tie_out_passed is True
    assert res_xml.payer_groups[0].payees[0].amounts_cents["7"] == -42550
    assert res_xml.payer_groups[0].payees[0].amounts_cents["A"] == -42550


# ---------------------------------------------------------------------------
# 3. Pub. 5717 IRIS CSV & Pub. 5718 IRIS XML Compliance
# ---------------------------------------------------------------------------


def test_pub5717_iris_csv_names_blank_boxes_corrected_yn_and_strict_batching():
    # Two separate payers and two tax years -> MUST NEVER mix into one IRIS CSV batch!
    lines = [
        _t_rec("2026", 3, seq=1),
        _a_rec("2026", "123456780", "NE", "14", "ALPHA SERVICES LLC", seq=2, payer_name_2="SUITE 200"),
        _b_rec(
            "2026", "2", "234567891", "JANE M DOE JR",
            {"1": 150000, "4": 0}, seq=3, payee_name_2="DBA JANE STUDIO", corrected="G",
        ),
        _b_rec(
            "2026", "1", "345678901", "OMEGA CONSULTING LLC",
            {"1": 250000, "4": 10000}, seq=4, corrected=" ",
        ),
        _c_rec(2, {"1": 400000, "4": 10000}, seq=5),
        _a_rec("2025", "223456780", "NE", "1", "BETA PARTNERS INC", seq=6),
        _b_rec(
            "2025", "2", "334567891", "SAMUEL RIVERS",
            {"1": 90000}, seq=7, corrected="C",
        ),
        _c_rec(1, {"1": 90000}, seq=8),
        _f_rec(2, 3, seq=9),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True

    csv_text, _ = render_iris_csv(res, mask_tins=False)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows[0].keys()) == 54
    # Row 0: Individual SSN recipient, Box 4 unused -> "" (NOT "0.00")
    assert rows[0]["Payer TIN Type"] == "EIN"
    assert rows[0]["Payer Business or Entity Name Line 1"] == "ALPHA SERVICES LLC"
    assert rows[0]["Payer Business or Entity Name Line 2"] == "SUITE 200"
    assert rows[0]["Recipient TIN Type"] == "SSN"
    assert rows[0]["Recipient Name Type"] == "I"
    assert rows[0]["Recipient Business or Entity Name Line 1"] == ""
    assert rows[0]["Recipient Business or Entity Name Line 2"] == ""
    assert rows[0]["Recipient First Name"] == "JANE"
    assert rows[0]["Recipient Middle Name"] == "M"
    assert rows[0]["Recipient Last Name (Surname)"] == "DOE"
    assert rows[0]["Recipient Suffix"] == "JR"
    assert rows[0]["Box 1 - Nonemployee Compensation"] == "1500.00"
    assert rows[0]["Box 4 - Federal income tax withheld"] == ""

    # Row 1: Entity EIN recipient
    assert rows[1]["Recipient TIN Type"] == "EIN"
    assert rows[1]["Recipient Name Type"] == "B"
    assert rows[1]["Recipient Business or Entity Name Line 1"] == "OMEGA CONSULTING LLC"
    assert rows[1]["Recipient First Name"] == ""
    assert rows[1]["Box 4 - Federal income tax withheld"] == "100.00"

    # Legacy summary CSV preserves exact 'G' vs 'C' correction codes
    legacy_csv, _ = render_iris_csv(res, mask_tins=False, csv_format="legacy")
    lrows = list(csv.DictReader(io.StringIO(legacy_csv)))
    assert lrows[0]["Corrected"] == "G"
    assert lrows[1]["Corrected"] == "N"
    assert lrows[2]["Corrected"] == "C"

    # Batching MUST quarantine 'G' and 'C' corrections out of portal CSVs AND keep original returns strictly bucketed!
    csv_files, manifest = render_iris_portal_batches(res, max_per_file=100, mask_tins=False)
    assert manifest["total_returns"] == 1
    assert manifest["total_batches"] == 1
    assert manifest["quarantined_corrected_count"] == 2
    assert manifest["quarantined_corrected_file"] == "corrected_records_use_iris_urid_or_a2a.csv"
    assert "corrected_records_use_iris_urid_or_a2a.csv" in csv_files
    qrows = list(csv.DictReader(io.StringIO(csv_files["corrected_records_use_iris_urid_or_a2a.csv"])))
    assert [r["Correction Code"] for r in qrows] == ["G", "C"]
    for fname, content in csv_files.items():
        if fname == "corrected_records_use_iris_urid_or_a2a.csv":
            continue
        brows = list(csv.DictReader(io.StringIO(content)))
        assert len({(r["Tax Year"], r["Payer Taxpayer ID Number"], r["Form Type"]) for r in brows}) == 1


def test_pub5718_xml_attribute_quote_escaping_and_strict_tin_validation():
    lines = [
        _t_rec("2026", 1, seq=1),
        _a_rec("2026", "123456780", "NE", "1", 'ACME "QUOTED" & CO LLC', seq=2),
        _b_rec("2026", "2", "234567891", 'ALICE "ACE" O\'NEIL', {"1": 100000}, seq=3),
        _c_rec(1, {"1": 100000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    # Force an attribute value containing quotes to confirm _xml_attr escapes '"' properly
    res.payer_groups[0].payer.amount_codes = '1"4'
    xml_text, _ = render_iris_xml(res, mask_tins=False)
    assert 'xmlns="urn:us:gov:treasury:irs:ir"' in xml_text
    assert 'amountCodes="1&quot;4"' in xml_text
    # Must parse as strictly valid XML without error
    root = ET.fromstring(xml_text)
    assert root.tag.endswith("IRTransmission")

    # Strict TIN validation in iris_xml_to_fire rejects invalid SSN 666123456
    bad_xml = xml_text.replace("234567891", "666123456")
    with pytest.raises(IrisExchangeError) as exc:
        iris_xml_to_fire(bad_xml, strict_tin=True)
    assert exc.value.code == "invalid_ssn_area"


# ---------------------------------------------------------------------------
# 4. Zero Raw SSN/TIN Redaction Leakage When mask_tins=True
# ---------------------------------------------------------------------------


def test_zero_raw_8_or_9_digit_or_hyphenated_tin_leakage_everywhere(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    raw_8digit = "44556677"
    raw_9digit_bad = "666778899"
    raw_9digit_good = "234567891"
    raw_payer = "123456780"
    raw_tx = "123456781"

    lines = [
        _t_rec("2026", 3, tin=raw_tx, test_ind=" ", seq=1),
        _a_rec("2026", raw_payer, "NE", "1", "PRIVACY FIRM LLC", seq=2),
        _b_rec("2026", "2", raw_9digit_good, "CLEAN PAYEE", {"1": 100000}, seq=3),
        _b_rec("2026", "2", raw_9digit_bad, "BAD SSN PAYEE", {"1": 100000}, seq=4),
        _b_rec("2026", "2", f"{raw_8digit} ", "SHORT TIN PAYEE", {"1": 100000}, seq=5),
        _c_rec(3, {"1": 300000}, seq=6),
        _f_rec(1, 3, seq=7),
    ]
    fire_text = "\r\n".join(lines) + "\r\n"
    fire_file = tmp_path / "leak_check.txt"
    fire_file.write_bytes(fire_text.encode("latin-1"))

    parsed = parse_fire_text(fire_text, source_name="leak_check.txt")
    # Also test a hyphenated SSN embedded inside a ValidationIssue message
    from fire_parser import ValidationIssue

    parsed.warnings.append(
        ValidationIssue(line=4, record_type="B", code="test_hyphen", message="Ref SSN 234-56-7891 and EIN 12-3456780")
    )

    secrets = [raw_8digit, raw_9digit_bad, raw_9digit_good, raw_payer, raw_tx, "234-56-7891", "12-3456780"]

    # 1. Masked reconciliation JSON
    rec_json = json.dumps(parsed.to_reconciliation_dict(mask_tins=True))
    # 2. Masked preflight JSON & Markdown
    pf = run_preflight_checks(parsed, target_tax_year="2026", mask_tins=True)
    pf_json = json.dumps(pf.to_dict())
    pf_md = render_preflight_markdown(pf)
    # 3. Masked CSV
    csv_text, _ = render_iris_csv(parsed, max_payees=3, mask_tins=True)
    # 4. Masked CLI stdout (inspect in preview mode)
    cli.main(["inspect", str(fire_file)])
    cli_stdout = capsys.readouterr().out
    # 5. Masked GUI JSON (/api/convert, /api/preflight, /api/iris-batches)
    _, pub_pem = generate_keypair()
    server = app_gui.create_server(port=0, public_key=pub_pem)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://{host}:{port}"
        gui_payloads = []
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": server.csrf_token}
        for ep in ("/api/convert", "/api/preflight", "/api/iris-batches"):
            req = urllib.request.Request(
                f"{base}{ep}",
                data=json.dumps({"filename": "leak_check.txt", "content": fire_text}).encode("utf-8"),
                headers=csrf_hdr,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                gui_payloads.append(resp.read().decode("utf-8"))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    all_surfaces = {
        "reconciliation_json": rec_json,
        "preflight_json": pf_json,
        "preflight_md": pf_md,
        "iris_csv": csv_text,
        "cli_stdout": cli_stdout,
        "gui_convert": gui_payloads[0],
        "gui_preflight": gui_payloads[1],
        "gui_batches": gui_payloads[2],
    }
    for surface_name, text in all_surfaces.items():
        for secret in secrets:
            assert secret not in text, f"Raw TIN {secret!r} leaked in {surface_name}!"


# ---------------------------------------------------------------------------
# 5. Pre-Flight False Rejections & CLI --strict / to-fire / GUI Auto-Launch
# ---------------------------------------------------------------------------


def test_preflight_allows_valid_itins_sole_prop_payer_ssn_and_direct_sales_and_checks_payer_city():
    # Valid ITINs (group 50, 70, 90, 94) + Sole-Proprietor Payer SSN (071234567) + $0 direct sales
    lines = [
        _t_rec("2026", 3, tin="123456781", test_ind=" ", seq=1),
        _a_rec("2026", "071234567", "NE", "1", "JORDAN SMITH", seq=2, city="BOSTON", state="MA", zip_code="02108"),
        _b_rec("2026", "2", "912501234", "ITIN FIFTY", {"1": 100000}, seq=3),
        _b_rec("2026", "2", "912701234", "ITIN SEVENTY", {"1": 150000}, seq=4),
        _b_rec("2026", "2", "912941234", "DIRECT SALES REP", {"1": 0}, seq=5, direct_sales="1"),
        _c_rec(3, {"1": 250000}, seq=6),
        _f_rec(1, 3, seq=7),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True
    pf = run_preflight_checks(res, target_tax_year="2026", mask_tins=False)
    assert pf.ready_to_file is True, f"Unexpected preflight errors: {pf.errors}"

    # Missing domestic payer_city MUST fail preflight
    lines_no_city = [
        _t_rec("2026", 1, tin="123456781", test_ind=" ", seq=1),
        _a_rec("2026", "123456780", "NE", "1", "NO CITY LLC", seq=2, city="", state="NJ", zip_code="07030"),
        _b_rec("2026", "2", "234567891", "ALICE JONES", {"1": 100000}, seq=3),
        _c_rec(1, {"1": 100000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res_nc = parse_fire_text("\r\n".join(lines_no_city) + "\r\n", strict_tin=True)
    assert res_nc.tie_out_passed is True  # Math is valid, but preflight catches missing payer city!
    pf_nc = run_preflight_checks(res_nc, target_tax_year="2026", mask_tins=False)
    assert pf_nc.ready_to_file is False
    assert any(e.code == "missing_payer_city" for e in pf_nc.errors)


def test_cli_strict_aborts_on_preflight_failure_and_to_fire_defaults_license_unicode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    std_key = issue_license(priv_pem, org="Strict Test CPA", tier="standard")

    # (a) Valid math (tie_out_passed=True) but invalid state 'ZZ' (preflight.ready_to_file=False)
    bad_pf_lines = [
        _t_rec("2026", 1, tin="123456781", test_ind=" ", seq=1),
        _a_rec("2026", "123456780", "NE", "1", "STRICT PAYER LLC", seq=2),
        _b_rec("2026", "2", "234567891", "ALICE JONES", {"1": 100000}, seq=3, state="ZZ"),
        _c_rec(1, {"1": 100000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    bad_pf_file = tmp_path / "bad_pf.txt"
    bad_pf_file.write_bytes(("\r\n".join(bad_pf_lines) + "\r\n").encode("latin-1"))
    out_csv = tmp_path / "must_not_write.csv"
    rc = cli.main(["convert", str(bad_pf_file), "--out", str(out_csv), "--strict", "--license", std_key])
    assert rc == 1
    assert not out_csv.exists()

    # (b) to-fire enforces license (preview -> exit 2)
    unicode_csv = tmp_path / "unicode_iris.csv"
    unicode_csv.write_text(
        "Tax Year,Form Type,Corrected,Payer TIN Type,Payer TIN,Payer Business or Entity Name Line 1,"
        "Payer Address,Payer City,Payer State,Payer ZIP Code,"
        "Recipient TIN Type,Recipient TIN,Recipient First Name,Recipient Last Name,"
        "Recipient Address,Recipient City,Recipient State,Recipient ZIP Code,"
        "Account Number,Box 1 Nonemployee Compensation\n"
        "2026,1099-NEC,N,EIN,123456780,North\u2014Bridge \u201cLabs\u201d LLC,"
        "100 Main St,Boston,MA,02108,"
        "SSN,234567891,Jos\u00e9,O\u2019Brien,"
        "50 Oak Rd,Boston,MA,02108,ACC-1,1250.00\n",
        encoding="utf-8",
    )
    fire_out = tmp_path / "prod_out.txt"
    rc_unlic = cli.main(
        ["to-fire", str(unicode_csv), "--out", str(fire_out), "--transmitter-tin", "123456781", "--preview"]
    )
    assert rc_unlic == 2
    assert not fire_out.exists()

    # (c) to-fire with license succeeds, defaults --test-file to False (production), and transliterates Unicode
    rc_ok = cli.main(
        ["to-fire", str(unicode_csv), "--out", str(fire_out), "--transmitter-tin", "123456781", "--license", std_key]
    )
    assert rc_ok == 0
    raw_lines = fire_out.read_bytes().decode("latin-1").splitlines()
    assert raw_lines[0][27] == " "  # Production mode by default (NOT 'T')
    parsed = parse_fire_text("\r\n".join(raw_lines) + "\r\n", strict_tin=True)
    assert parsed.tie_out_passed is True
    assert parsed.payer_groups[0].payer.payer_name_1 == 'NORTH-BRIDGE "LABS" LLC'
    assert parsed.payer_groups[0].payees[0].payee_name_1 == "JOSE O'BRIEN"


def test_cli_zero_args_and_file_arg_and_gui_main_auto_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sample_fire = tmp_path / "sample.1099"
    sample_fire.write_text("dummy", encoding="utf-8")

    calls: list[dict] = []

    def fake_run_gui(**kwargs):
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(app_gui, "run_gui", fake_run_gui)
    monkeypatch.setattr(gui_main, "run_gui", fake_run_gui)

    assert cli.main([]) == 0
    assert calls[-1] == {"port": 0, "open_browser": True}

    assert cli.main([str(sample_fire)]) == 0
    assert calls[-1] == {"port": 0, "open_browser": True, "initial_file": sample_fire}

    monkeypatch.delenv("VERGEDOCS_NO_TK", raising=False)
    assert gui_main.main([str(sample_fire), "--no-browser"]) == 0
    assert calls[-1] == {"port": 0, "open_browser": False, "use_tk": True, "initial_file": sample_fire}

    assert gui_main.main([str(sample_fire), "--no-browser", "--no-tk"]) == 0
    assert calls[-1] == {"port": 0, "open_browser": False, "use_tk": False, "initial_file": sample_fire}


# ---------------------------------------------------------------------------
# 6. app_gui.py: Dynamic Columns, Single Batch Build, DNS Rebinding, Persistence, MSIX
# ---------------------------------------------------------------------------


def test_gui_host_origin_dns_rebinding_dynamic_columns_single_batch_and_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    priv_pem, pub_pem = generate_keypair()
    std_key = issue_license(priv_pem, org="Persisted CPA", tier="standard")
    lic_path = tmp_path / "VergeDocs" / "1099-converter.lic"

    # Also verify default_license_file_path honors %LOCALAPPDATA%\VergeDocs\1099-converter.lic on Windows
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    if sys.platform == "win32":
        assert default_license_file_path() == tmp_path / "VergeDocs" / "1099-converter.lic"

    # Prepare a 1099-B file to verify dynamic columns + initial_file preloading
    fire_1099b = "\r\n".join(
        [
            _t_rec("2026", 1, seq=1),
            _a_rec("2026", "123456780", "B ", "234", "APEX BROKERAGE LLC", seq=2),
            _b_rec("2026", "2", "234567891", "DAVID CHEN", {"2": 185000, "3": 140000, "4": 12000}, seq=3),
            _c_rec(1, {"2": 185000, "3": 140000, "4": 12000}, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"
    preload_file = tmp_path / "brokerage.1099"
    preload_file.write_bytes(fire_1099b.encode("latin-1"))

    server = app_gui.create_server(
        port=0,
        public_key=pub_pem,
        license_file_path=lic_path,
        persist_license=True,
        initial_file=preload_file,
    )
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"

    try:
        # 1. HTML includes .1099 in fileInput accept attribute
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            assert 'accept=".txt,.fire,.1099,.dat,text/plain"' in html

        # 2. DNS rebinding blocked on bad Host header and bad Origin header (403)
        req_bad_host = urllib.request.Request(
            f"{base}/api/convert",
            data=b"{}",
            headers={"Content-Type": "application/json", "Host": "evil.example:8080"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_host:
            urllib.request.urlopen(req_bad_host, timeout=5)
        assert exc_host.value.code == 403

        req_bad_origin = urllib.request.Request(
            f"{base}/api/convert",
            data=b"{}",
            headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_origin:
            urllib.request.urlopen(req_bad_origin, timeout=5)
        assert exc_origin.value.code == 403

        # 3. Verify license persists to lic_path and /api/bootstrap reloads it + preloaded .1099 file
        csrf_hdr = {
            "Content-Type": "application/json",
            "Origin": base,
            "X-VergeDocs-CSRF": server.csrf_token,
        }
        req_ver = urllib.request.Request(
            f"{base}/api/license/verify",
            data=json.dumps({"license_key": std_key}).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_ver, timeout=5) as resp:
            vdata = json.loads(resp.read().decode("utf-8"))
            assert vdata["valid"] is True
            assert vdata["persisted"] is True
        assert lic_path.is_file()
        assert lic_path.read_text(encoding="utf-8").strip() == std_key

        req_boot = urllib.request.Request(
            f"{base}/api/bootstrap",
            headers={"X-VergeDocs-CSRF": server.csrf_token},
            method="GET",
        )
        with urllib.request.urlopen(req_boot, timeout=5) as resp:
            boot = json.loads(resp.read().decode("utf-8"))
            assert boot["license"]["licensed"] is True
            assert boot["license"]["org"] == "Persisted CPA"
            assert boot["initial_file"]["filename"] == "brokerage.1099"

        # 4. Dynamic 1099-B columns in /api/convert (Box 1d Proceeds instead of hardcoded Box 1!)
        req_conv = urllib.request.Request(
            f"{base}/api/convert",
            data=json.dumps({"filename": "brokerage.1099", "content": fire_1099b}).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_conv, timeout=5) as resp:
            cdata = json.loads(resp.read().decode("utf-8"))
            assert cdata["license"]["licensed"] is True  # Loaded from persisted key!
            assert "1d" in cdata["amount_columns"]["primary_label"]
            assert cdata["amount_columns"]["primary_total_cents"] == 185000
            assert cdata["amount_columns"]["withholding_total_cents"] == 12000
            assert cdata["preview_rows"][0]["primary_amount"] == "$1,850.00"
            assert cdata["preview_rows"][0]["withholding_amount"] == "$120.00"

        # 5. /api/iris-batches builds IRIS batches strictly ONCE (no duplicate call!)
        with mock.patch.object(
            app_gui, "render_iris_portal_batches", wraps=iris_exchange.render_iris_portal_batches
        ) as spy_batches:
            req_b = urllib.request.Request(
                f"{base}/api/iris-batches",
                data=json.dumps({"filename": "brokerage.1099", "content": fire_1099b}).encode("utf-8"),
                headers=csrf_hdr,
                method="POST",
            )
            with urllib.request.urlopen(req_b, timeout=5) as resp:
                bdata = json.loads(resp.read().decode("utf-8"))
                assert bdata["manifest"]["total_batches"] == 1
            assert spy_batches.call_count == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_msix_store_auto_unlock_and_policy_10_8_compliance(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    # Codex HIGH #10: Packaging alone (ENV_MSIX_STORE=1 or GetCurrentPackageFullName()==0)
    # MUST NEVER grant paid entitlement; unpurchased MSIX retains Free Preview masking & 3-row limits!
    monkeypatch.setenv(ENV_MSIX_STORE, "1")
    assert is_msix_packaged() is True
    status = resolve_license_status()
    assert status.licensed is False
    assert status.msix_store is False
    assert status.max_payees == 3
    assert status.mask_tins is True
    assert status.batch_enabled is False

    # Policy 10.8: GUI still strips $49/$149 web-purchase links in MSIX Store package while enforcing preview limits
    server = app_gui.create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"
    try:
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            assert "$49" not in html
            assert "$149" not in html
        req_boot = urllib.request.Request(
            f"{base}/api/bootstrap",
            headers={"X-VergeDocs-CSRF": server.csrf_token},
            method="GET",
        )
        with urllib.request.urlopen(req_boot, timeout=5) as resp:
            boot = json.loads(resp.read().decode("utf-8"))
            assert boot["msix_store"] is False
            assert boot["license"]["licensed"] is False
            assert boot["license"]["mask_tins"] is True
            assert boot["license"]["max_payees"] == 3
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    # (b) Win32 GetCurrentPackageFullName returning 0 detects packaging ONLY (still NOT licensed!)
    monkeypatch.delenv(ENV_MSIX_STORE, raising=False)
    missing_lic = tmp_path / "missing.lic"
    fake_kernel32 = mock.MagicMock()
    fake_kernel32.GetCurrentPackageFullName.return_value = 0
    fake_windll = mock.MagicMock()
    fake_windll.kernel32 = fake_kernel32
    with (
        mock.patch.object(license_gate, "default_license_file_path", return_value=missing_lic),
        mock.patch.object(license_gate, "_legacy_license_file_path", return_value=missing_lic),
        mock.patch.object(license_gate.os, "name", "nt"),
        mock.patch.object(license_gate.ctypes, "windll", fake_windll, create=True),
    ):
        assert is_msix_packaged() is True
        unpurchased = resolve_license_status()
        assert unpurchased.licensed is False
        assert unpurchased.mask_tins is True
        assert unpurchased.max_payees == 3

    # (c) Vendor-signed Ed25519 offline Store receipt bound to product & package family DOES unlock Store tier!
    priv_pem, pub_pem = generate_keypair()
    receipt = license_gate.issue_store_receipt(
        priv_pem,
        package_family_name=license_gate.EXPECTED_MSIX_PACKAGE_FAMILY,
        org="Verified Store Customer",
    )
    verified = resolve_license_status(
        store_receipt=receipt,
        public_key=pub_pem,
        expected_package_family=license_gate.EXPECTED_MSIX_PACKAGE_FAMILY,
    )
    assert verified.licensed is True
    assert verified.tier == "store"
    assert verified.msix_store is True
    assert verified.mask_tins is False
    assert verified.max_payees is None
    assert verified.batch_enabled is True
