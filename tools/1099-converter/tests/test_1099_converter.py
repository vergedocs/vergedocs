"""Comprehensive pytest suite for VergeDocs 1099 Converter.

Tests:
1. Benchmark corpus (irs_fire_1099.txt): 25 payees, leading-zero ZIPs 02108/07030,
   leading-zero TINs, and $201,509.00 Box 1 tie-out.
2. All four IRS forms (1099-NEC, 1099-MISC, 1099-INT, 1099-DIV), Box 4 federal
   tax withheld tie-out, K-record state totals, multi-payer files, 748+CRLF and
   continuous 750-byte streams.
3. Free 3-payee preview cap with masked TINs.
4. Offline Ed25519 license verification, tamper/expiry rejection, and full unlock.
5. Malformed record error reporting (width, control totals, counts, orphan records).
6. CLI (`cli.py`) and local 127.0.0.1 desktop web UI (`app_gui.py`) end-to-end.
7. Zero leftover temporary files.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

TOOL_DIR = Path(__file__).resolve().parents[1]
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import app_gui  # noqa: E402
import cli  # noqa: E402
import license_gate  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    RETURN_TYPE_MAP,
    parse_fire_file,
    parse_fire_text,
    render_iris_csv,
    validate_tin,
    write_iris_csv,
    write_reconciliation_json,
)
from iris_exchange import (  # noqa: E402
    IrisExchangeError,
    iris_csv_to_fire,
    iris_xml_to_fire,
    render_iris_xml,
)
from license_gate import (  # noqa: E402
    ENV_PUBLIC_KEY,
    FREE_PREVIEW_PAYEE_LIMIT,
    LicenseError,
    export_public_key_b64url,
    generate_keypair,
    issue_license,
    resolve_license_status,
    verify_license,
)

CORPUS_FILE = Path(__file__).resolve().parent / "fixtures" / "irs_fire_1099_pub1220.txt"


# ---------------------------------------------------------------------------
# Helpers to build exact 750-byte synthetic Pub. 1220 records for testing
# ---------------------------------------------------------------------------

def _put(buf: list[str], start_1based: int, end_1based: int, value: str, *, right: bool = False, fill: str = " ") -> None:
    width = end_1based - start_1based + 1
    formatted = value.rjust(width, fill) if right else value.ljust(width, fill)
    assert len(formatted) == width, f"Value {value!r} exceeds width {width}"
    buf[start_1based - 1 : end_1based] = list(formatted)


def _make_t_record(year: str, total_payees: int, seq: int = 1) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "T")
    _put(buf, 2, 5, year)
    _put(buf, 7, 15, "001234567")
    _put(buf, 16, 20, "00001")
    _put(buf, 28, 28, "T")
    _put(buf, 30, 69, "VERGEDOCS SYNTHETIC TRANSMITTER")
    _put(buf, 110, 149, "VERGEDOCS TEST FILER")
    _put(buf, 190, 229, "100 MAIN STREET")
    _put(buf, 230, 269, "BOSTON")
    _put(buf, 270, 271, "MA")
    _put(buf, 272, 280, "02108")
    _put(buf, 296, 303, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _make_a_record(
    year: str,
    payer_tin: str,
    return_type: str,
    amount_codes: str,
    payer_name: str,
    seq: int,
    *,
    cfs: str = " ",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, cfs)
    _put(buf, 12, 20, payer_tin)
    _put(buf, 21, 24, payer_name[:4].upper())
    _put(buf, 26, 27, return_type)
    _put(buf, 28, 45, amount_codes)
    _put(buf, 53, 92, payer_name)
    _put(buf, 134, 173, "200 MARKET PLAZA")
    _put(buf, 174, 213, "HOBOKEN")
    _put(buf, 214, 215, "NJ")
    _put(buf, 216, 224, "07030")
    _put(buf, 225, 239, "2015550100")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _make_b_record(
    year: str,
    tin_type: str,
    payee_tin: str,
    account_no: str,
    payee_name: str,
    city: str,
    state: str,
    zip_code: str,
    amounts_cents: dict[str, int],
    seq: int,
    *,
    payee_name_2: str = "",
    foreign_ind: str = "",
    state_tax_cents: int = 0,
    local_tax_cents: int = 0,
    cfs_code: str = "",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, year)
    _put(buf, 7, 10, payee_name[:4].upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, account_no)
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts_cents:
            start = 55 + idx * 12
            val = amounts_cents[code]
            formatted = ("-" + str(abs(val)).rjust(11, "0")) if val < 0 else str(val).rjust(12, "0")
            _put(buf, start, start + 11, formatted)
    if foreign_ind:
        _put(buf, 287, 287, foreign_ind)
    _put(buf, 288, 327, payee_name)
    if payee_name_2:
        _put(buf, 328, 367, payee_name_2)
    _put(buf, 368, 407, "50 HARBOR WAY")
    _put(buf, 448, 487, city)
    _put(buf, 488, 489, state)
    _put(buf, 490, 498, zip_code)
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if state_tax_cents:
        _put(buf, 723, 734, str(state_tax_cents), right=True, fill="0")
    if local_tax_cents:
        _put(buf, 735, 746, str(local_tax_cents), right=True, fill="0")
    if cfs_code:
        _put(buf, 747, 748, cfs_code)
    return "".join(buf)


def _make_c_record(payee_count: int, totals_cents: dict[str, int], seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "C")
    _put(buf, 2, 9, str(payee_count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals_cents:
            start = 16 + idx * 18
            _put(buf, start, start + 17, str(totals_cents[code]), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _make_k_record(
    payee_count: int,
    totals_cents: dict[str, int],
    state_tax_cents: int,
    local_tax_cents: int,
    cfs_code: str,
    seq: int,
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "K")
    _put(buf, 2, 9, str(payee_count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals_cents:
            start = 16 + idx * 18
            _put(buf, start, start + 17, str(totals_cents[code]), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if state_tax_cents:
        _put(buf, 707, 724, str(state_tax_cents), right=True, fill="0")
    if local_tax_cents:
        _put(buf, 725, 742, str(local_tax_cents), right=True, fill="0")
    _put(buf, 747, 748, cfs_code)
    return "".join(buf)


def _make_f_record(payer_count: int, total_payees: int, seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "F")
    _put(buf, 2, 9, str(payer_count), right=True, fill="0")
    _put(buf, 10, 30, "0" * 21)
    _put(buf, 50, 57, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


# ---------------------------------------------------------------------------
# 1. Benchmark Corpus Tests (irs_fire_1099.txt)
# ---------------------------------------------------------------------------

def test_corpus_fire_parse_and_tie_out():
    assert CORPUS_FILE.is_file(), f"Missing benchmark corpus: {CORPUS_FILE}"
    result = parse_fire_file(CORPUS_FILE)

    assert result.tie_out_passed is True
    assert result.errors == []
    assert result.record_counts == {
        "T": 1,
        "A": 1,
        "B": 25,
        "C": 1,
        "K": 0,
        "F": 1,
        "other": 0,
        "total": 29,
    }
    assert result.total_payees == 25
    assert len(result.payer_groups) == 1

    payer = result.payer_groups[0].payer
    assert payer.form_type == "1099-NEC"
    assert payer.payment_year == "2026"
    assert payer.payer_tin == "000000002"
    assert payer.payer_name_1 == "NORTHGATE SYNTHETIC HOLDINGS LLC"

    # Box 1 exact tie-out: $201,509.00 == $201,509.00
    payer_rep = result.payer_tie_outs[0]
    assert payer_rep["payer_passed"] is True
    assert payer_rep["b_record_count"] == 25
    assert payer_rep["c_record_payee_count"] == 25
    box1 = payer_rep["box_tie_outs"]["1"]
    assert box1["computed_cents"] == 20150900
    assert box1["control_total_cents"] == 20150900
    assert box1["computed_formatted"] == "$201,509.00"
    assert box1["passed"] is True

    # Leading-zero preservation on ZIPs, TINs, and account numbers
    payees = result.payer_groups[0].payees
    assert payees[0].payee_zip == "02108"
    assert payees[0].payee_state == "MA"
    assert payees[0].payee_tin == "000000101"
    assert payees[0].account_number == "VEND-2026-001"
    assert payees[1].payee_zip == "07030"
    assert payees[1].payee_state == "NJ"
    assert payees[1].payee_tin == "000000102"
    assert payees[2].payee_zip == "06103"
    assert payees[8].payee_zip == "04101"
    assert payees[9].payee_zip == "02903"


# ---------------------------------------------------------------------------
# 2. All 4 Form Types, Box 4 Withholding, K-Records, Stream Variants
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("ret_code", "expected_form", "amount_codes", "wh_code", "expected_col"),
    [
        ("NE", "1099-NEC", "14", "4", "Box 1 - Nonemployee Compensation"),
        ("A ", "1099-MISC", "134", "4", "Box 1 - Rents"),
        ("6 ", "1099-INT", "14", "4", "Box 1 - Interest Income"),
        ("1 ", "1099-DIV", "12A", "A", "Box 1a - Total ordinary dividends"),
    ],
)
def test_all_four_form_types_and_box4_tie_out(ret_code, expected_form, amount_codes, wh_code, expected_col):
    lines = [
        _make_t_record("2026", 2, seq=1),
        _make_a_record("2026", "009998888", ret_code, amount_codes, "MERIDIAN PAYER INC", seq=2, cfs="1"),
        _make_b_record(
            "2026",
            "2",
            "001112222",
            "00001234",
            "ALICE CARTER",
            "BOSTON",
            "MA",
            "02108",
            {"1": 150050, wh_code: 36012},
            seq=3,
            state_tax_cents=7500,
            cfs_code="25",
        ),
        _make_b_record(
            "2026",
            "1",
            "003334444",
            "00005678",
            "BEACON LABS LLC",
            "HOBOKEN",
            "NJ",
            "07030",
            {"1": 249950, wh_code: 60000},
            seq=4,
            state_tax_cents=12500,
            cfs_code="25",
        ),
        _make_c_record(2, {"1": 400000, wh_code: 96012}, seq=5),
        _make_k_record(2, {"1": 400000, wh_code: 96012}, state_tax_cents=20000, local_tax_cents=0, cfs_code="25", seq=6),
        _make_f_record(1, 2, seq=7),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", source_name="multi_form.txt")
    assert res.tie_out_passed is True
    assert res.errors == []
    assert res.record_counts["K"] == 1
    assert res.payer_groups[0].payer.form_type == expected_form
    assert res.payer_tie_outs[0]["box_tie_outs"]["1"]["computed_formatted"] == "$4,000.00"
    assert res.payer_tie_outs[0]["box_tie_outs"][wh_code]["computed_formatted"] == "$960.12"
    assert res.payer_tie_outs[0]["state_totals"][0]["passed"] is True

    csv_text, count = render_iris_csv(res, max_payees=None, mask_tins=False)
    assert count == 2
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["Form Type"] == expected_form
    assert rows[0]["Recipient Taxpayer ID Number"] == "001-11-2222"
    assert rows[0]["Recipient First Name"] == "ALICE"
    assert rows[0]["Recipient Last Name (Surname)"] == "CARTER"
    assert rows[0]["Recipient ZIP/Postal Code"] == "02108"
    assert rows[0]["Form Account Number"] == "00001234"
    assert rows[0][expected_col] == "1500.50"
    assert rows[0]["Box 4 - Federal income tax withheld"] == "360.12"
    assert rows[1]["Recipient Business or Entity Name Line 1"] == "BEACON LABS LLC"
    assert rows[1]["Recipient ZIP/Postal Code"] == "07030"


def test_748_byte_crlf_and_continuous_750_stream_variants():
    lines = [
        _make_t_record("2026", 1, seq=1),
        _make_a_record("2026", "001000001", "NE", "1", "STREAM PAYER LLC", seq=2),
        _make_b_record("2026", "1", "002000002", "ACCT-01", "ONE VENDOR LLC", "BOSTON", "MA", "02108", {"1": 50000}, seq=3),
        _make_c_record(1, {"1": 50000}, seq=4),
        _make_f_record(1, 1, seq=5),
    ]
    # Variant A: 748 payload chars + CRLF = 750 bytes/record
    crlf_748 = "\r\n".join(line[:748] for line in lines) + "\r\n"
    res_748 = parse_fire_text(crlf_748, source_name="crlf748.txt")
    assert res_748.tie_out_passed is True
    assert res_748.total_payees == 1

    # Variant B: continuous 750-byte stream with no newlines
    stream_750 = "".join(lines)
    assert len(stream_750) == 5 * 750
    res_stream = parse_fire_text(stream_750, source_name="stream750.dat")
    assert res_stream.tie_out_passed is True
    assert res_stream.total_payees == 1


# ---------------------------------------------------------------------------
# 3. Free Preview Mode (3-Payee Cap + Masked TINs)
# ---------------------------------------------------------------------------

def test_free_preview_caps_at_3_payees_and_masks_tins():
    status = resolve_license_status(force_preview=True)
    assert status.licensed is False
    assert status.mode == "preview"
    assert status.max_payees == FREE_PREVIEW_PAYEE_LIMIT == 3
    assert status.mask_tins is True

    result = parse_fire_file(CORPUS_FILE)
    csv_text, exported = render_iris_csv(result, max_payees=status.max_payees, mask_tins=status.mask_tins)

    assert exported == 3
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 3
    assert rows[0]["Recipient ZIP/Postal Code"] == "02108"
    assert rows[1]["Recipient ZIP/Postal Code"] == "07030"
    assert rows[2]["Recipient ZIP/Postal Code"] == "06103"

    # Zero raw 9-digit TINs anywhere in CSV or sanitized JSON report
    assert "000000002" not in csv_text
    assert "000000101" not in csv_text
    assert "000000102" not in csv_text
    assert "000000103" not in csv_text
    assert rows[0]["Recipient Taxpayer ID Number"] == "**-***0101"
    assert rows[0]["Payer Taxpayer ID Number"] == "**-***0002"

    report = result.to_reconciliation_dict(
        mask_tins=True,
        export_mode="preview",
        license_tier="preview",
        payees_exported=exported,
    )
    assert report["tie_out_passed"] is True
    assert report["export"]["payees_in_file"] == 25
    assert report["export"]["payees_exported"] == 3
    assert report["export"]["preview_truncated"] is True
    assert report["payers"][0]["box_tie_outs"]["1"]["computed_formatted"] == "$201,509.00"
    assert "000000002" not in json.dumps(report)


# ---------------------------------------------------------------------------
# 4. Offline Ed25519 License Verification & Full Unlock
# ---------------------------------------------------------------------------

def test_firm_seat_limit_on_issue_and_verification(monkeypatch):
    priv_pem, pub_pem = generate_keypair()
    with pytest.raises(ValueError, match="at most 5 seats"):
        issue_license(priv_pem, org="Summit CPA Group", tier="firm", seats=6)

    # Simulate a valid signature from an older issuer that permitted ten seats.
    with monkeypatch.context() as legacy:
        legacy.setattr(license_gate, "FIRM_MAX_SEATS", 10)
        token = issue_license(priv_pem, org="Summit CPA Group", tier="firm", seats=10)
    with pytest.raises(LicenseError, match="at most 5 seats") as exc:
        verify_license(token, public_key_input=pub_pem)
    assert exc.value.code == "license_malformed"


def test_ed25519_license_full_unlock_and_security():
    priv_pem, pub_pem = generate_keypair()
    pub_b64 = export_public_key_b64url(pub_pem)

    # Standard perpetual license
    std_token = issue_license(priv_pem, org="Northgate Accounting", tier="standard")
    assert std_token.startswith("vd_1099_v1.")

    status = verify_license(std_token, public_key_input=pub_b64)
    assert status.licensed is True
    assert status.mode == "licensed"
    assert status.tier == "standard"
    assert status.org == "Northgate Accounting"
    assert status.seats == 1
    assert status.max_payees is None
    assert status.mask_tins is False
    assert status.batch_enabled is False

    # Full corpus unlock: all 25 payees, unmasked 9-digit TINs
    result = parse_fire_file(CORPUS_FILE)
    csv_text, exported = render_iris_csv(result, max_payees=status.max_payees, mask_tins=status.mask_tins)
    assert exported == 25
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 25
    assert rows[0]["Payer Taxpayer ID Number"] == "00-0000002"
    assert rows[0]["Recipient Taxpayer ID Number"] == "00-0000101"
    assert rows[24]["Recipient Taxpayer ID Number"] == "00-0000125"
    assert rows[0]["Recipient ZIP/Postal Code"] == "02108"
    assert rows[1]["Recipient ZIP/Postal Code"] == "07030"

    # Practice/Firm license enables batch
    firm_token = issue_license(priv_pem, org="Summit CPA Group", tier="firm", seats=5)
    firm_status = verify_license(firm_token, public_key_input=pub_pem)
    assert firm_status.tier == "firm"
    assert firm_status.seats == 5
    assert firm_status.batch_enabled is True

    # Tampered signature rejected
    parts = std_token.split(".")
    tampered_sig = parts[2][:-2] + ("AA" if parts[2][-2:] != "AA" else "BB")
    with pytest.raises(LicenseError) as exc_sig:
        verify_license(f"{parts[0]}.{parts[1]}.{tampered_sig}", public_key_input=pub_b64)
    assert exc_sig.value.code == "license_invalid_signature"

    # Wrong public key rejected
    _, other_pub = generate_keypair()
    with pytest.raises(LicenseError) as exc_key:
        verify_license(std_token, public_key_input=other_pub)
    assert exc_key.value.code == "license_invalid_signature"

    # Expired token rejected
    past = datetime.now(timezone.utc) - timedelta(days=10)
    expired_token = issue_license(
        priv_pem,
        org="Expired Co",
        tier="standard",
        issued_at=past - timedelta(days=30),
        expires_at=past,
    )
    with pytest.raises(LicenseError) as exc_exp:
        verify_license(expired_token, public_key_input=pub_b64)
    assert exc_exp.value.code == "license_expired"

    # Wrong prefix rejected
    with pytest.raises(LicenseError) as exc_fmt:
        verify_license("vd_other_v1.abc.def", public_key_input=pub_b64)
    assert exc_fmt.value.code == "license_malformed"


# ---------------------------------------------------------------------------
# 5. Malformed Record Error Reporting
# ---------------------------------------------------------------------------

def test_malformed_records_and_control_mismatch_errors():
    # (a) Bad record width
    bad_len = _make_t_record("2026", 1, seq=1)[:740] + "\n"
    res_len = parse_fire_text(bad_len, source_name="short.txt")
    assert res_len.tie_out_passed is False
    codes = {e.code for e in res_len.errors}
    assert "invalid_record_length" in codes
    assert "missing_a_record" in codes
    assert "missing_f_record" in codes

    # (b) Control total off by $0.01 (Box 1) and payee count mismatch
    lines = [
        _make_t_record("2026", 1, seq=1),
        _make_a_record("2026", "001000001", "NE", "14", "MISMATCH PAYER", seq=2),
        _make_b_record("2026", "1", "002000002", "ACC-1", "PAYEE ONE", "BOSTON", "MA", "02108", {"1": 10000, "4": 2400}, seq=3),
        _make_c_record(2, {"1": 10001, "4": 2300}, seq=4),
        _make_f_record(1, 1, seq=5),
    ]
    res_mis = parse_fire_text("\n".join(lines), source_name="mismatch.txt")
    assert res_mis.tie_out_passed is False
    err_codes = [e.code for e in res_mis.errors]
    assert "payee_count_mismatch" in err_codes
    assert err_codes.count("control_total_mismatch") == 2
    assert res_mis.payer_tie_outs[0]["box_tie_outs"]["1"]["delta_cents"] == -1
    assert res_mis.payer_tie_outs[0]["box_tie_outs"]["4"]["delta_cents"] == 100

    # (c) Orphan B record, unknown record type 'Z', non-numeric amount
    bad_b = list(_make_b_record("2026", "1", "002000002", "ACC-1", "PAYEE ONE", "BOSTON", "MA", "02108", {"1": 10000}, seq=2))
    bad_b[54:66] = list("00000012AB00")
    weird_lines = [
        _make_t_record("2026", 1, seq=1),
        "".join(bad_b),
        "Z" + " " * 749,
        _make_a_record("2026", "001000001", "NE", "1", "PAYER", seq=4),
        "".join(bad_b),
        _make_c_record(1, {"1": 10000}, seq=6),
        _make_f_record(1, 1, seq=7),
    ]
    res_weird = parse_fire_text("\n".join(weird_lines), source_name="weird.txt")
    assert res_weird.tie_out_passed is False
    weird_codes = {e.code for e in res_weird.errors}
    assert "orphan_b_record" in weird_codes
    assert "unknown_record_type" in weird_codes
    assert "invalid_numeric_field" in weird_codes


# ---------------------------------------------------------------------------
# 6. CLI End-to-End Tests
# ---------------------------------------------------------------------------

def test_cli_convert_preview_licensed_strict_and_batch(tmp_path, monkeypatch, capsys):
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))

    # (a) Inspect
    rc_insp = cli.main(["inspect", str(CORPUS_FILE)])
    out_insp = capsys.readouterr().out
    assert rc_insp == 0
    assert "$201,509.00" in out_insp
    assert "[PASS]" in out_insp

    # (b) Convert in preview mode
    prev_csv = tmp_path / "preview.csv"
    prev_rep = tmp_path / "preview.json"
    rc_prev = cli.main(["convert", str(CORPUS_FILE), "--out", str(prev_csv), "--report", str(prev_rep), "--preview"])
    assert rc_prev == 0
    with prev_csv.open(encoding="utf-8") as fh:
        prev_rows = list(csv.DictReader(fh))
    assert len(prev_rows) == 3
    assert "000000101" not in prev_csv.read_text(encoding="utf-8")
    rep_data = json.loads(prev_rep.read_text(encoding="utf-8"))
    assert rep_data["export"]["preview_truncated"] is True
    assert rep_data["tie_out_passed"] is True

    # (c) Convert with valid Standard Ed25519 license
    std_key = issue_license(priv_pem, org="Acme Payroll", tier="standard")
    full_csv = tmp_path / "full.csv"
    full_rep = tmp_path / "full.json"
    rc_full = cli.main(
        ["convert", str(CORPUS_FILE), "--out", str(full_csv), "--report", str(full_rep), "--license", std_key]
    )
    assert rc_full == 0
    with full_csv.open(encoding="utf-8") as fh:
        full_rows = list(csv.DictReader(fh))
    assert len(full_rows) == 25
    assert full_rows[0]["Recipient Taxpayer ID Number"] == "00-0000101"
    assert full_rows[0]["Recipient ZIP/Postal Code"] == "02108"
    assert full_rows[1]["Recipient ZIP/Postal Code"] == "07030"

    # (d) --strict aborts without writing CSV on mismatch
    bad_fire = tmp_path / "bad.txt"
    bad_lines = CORPUS_FILE.read_text(encoding="latin-1").splitlines()
    # Corrupt C-record Box 1 total by 1 cent
    bad_lines[27] = bad_lines[27].replace("000000000020150900", "000000000020150901")
    bad_fire.write_text("\r\n".join(bad_lines) + "\r\n", encoding="latin-1")
    strict_csv = tmp_path / "should_not_exist.csv"
    rc_strict = cli.main(["convert", str(bad_fire), "--out", str(strict_csv), "--strict", "--preview"])
    assert rc_strict == 1
    assert not strict_csv.exists()

    # (e) Batch requires Firm tier
    batch_in = tmp_path / "batch_in"
    batch_in.mkdir()
    (batch_in / "client_a.txt").write_bytes(CORPUS_FILE.read_bytes())
    batch_out = tmp_path / "batch_out"

    rc_batch_denied = cli.main(["batch", str(batch_in), "--out-dir", str(batch_out), "--license", std_key])
    assert rc_batch_denied == 2

    firm_key = issue_license(priv_pem, org="Summit CPA Firm", tier="firm")
    rc_batch_ok = cli.main(["batch", str(batch_in), "--out-dir", str(batch_out), "--license", firm_key])
    assert rc_batch_ok == 0
    assert (batch_out / "client_a_iris.csv").is_file()
    assert (batch_out / "client_a_reconciliation.json").is_file()

    # (f) license-status
    capsys.readouterr()
    rc_ls = cli.main(["license-status", "--license", firm_key, "--json"])
    assert rc_ls == 0
    ls_data = json.loads(capsys.readouterr().out)
    assert ls_data["valid"] is True
    assert ls_data["status"]["tier"] == "firm"


# ---------------------------------------------------------------------------
# 7. Localhost Desktop Web UI (127.0.0.1) Tests
# ---------------------------------------------------------------------------

def test_local_web_ui_loopback_and_api():
    priv_pem, pub_pem = generate_keypair()
    server = app_gui.create_server(port=0, public_key=pub_pem)
    host, port = server.server_address
    assert host == "127.0.0.1"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"

    try:
        # GET / HTML & palette + CSP check
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "default-src 'none'" in csp
            html = resp.read().decode("utf-8")
            assert "VergeDocs 1099 Converter" in html
            assert "#081B14" in html
            assert "#34D399" in html
            assert "#D4DCE0" in html

        # GET /api/health
        with urllib.request.urlopen(f"{base}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            assert health["status"] == "ok"
            assert health["bind"] == "127.0.0.1"
            assert health["offline"] is True

        corpus_text = CORPUS_FILE.read_text(encoding="latin-1")
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": server.csrf_token}

        # POST /api/convert (Free Preview)
        req_prev = urllib.request.Request(
            f"{base}/api/convert",
            data=json.dumps({"filename": "irs_fire_1099.txt", "content": corpus_text}).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_prev, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert data["license"]["mode"] == "preview"
            assert data["report"]["tie_out_passed"] is True
            assert data["report"]["export"]["payees_exported"] == 3
            assert len(data["preview_rows"]) == 3
            assert "000000101" not in data["csv"]

        # POST /api/license/verify + POST /api/convert (Licensed)
        valid_key = issue_license(priv_pem, org="Pinecrest CPA", tier="standard")
        req_ver = urllib.request.Request(
            f"{base}/api/license/verify",
            data=json.dumps({"license_key": valid_key}).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_ver, timeout=5) as resp:
            vdata = json.loads(resp.read().decode("utf-8"))
            assert vdata["valid"] is True
            assert vdata["status"]["org"] == "Pinecrest CPA"

        req_full = urllib.request.Request(
            f"{base}/api/convert",
            data=json.dumps(
                {"filename": "irs_fire_1099.txt", "content": corpus_text, "license_key": valid_key}
            ).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_full, timeout=5) as resp:
            fdata = json.loads(resp.read().decode("utf-8"))
            assert fdata["license"]["mode"] == "licensed"
            assert fdata["report"]["export"]["payees_exported"] == 25
            assert len(fdata["preview_rows"]) == 25
            assert "00-0000101" in fdata["csv"]
            assert "02108" in fdata["csv"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


# ---------------------------------------------------------------------------
# 8. Zero Leftover Temp Files Verification
# ---------------------------------------------------------------------------

def test_zero_leftover_temp_files(tmp_path):
    temp_root = Path(tempfile.gettempdir())
    before_temp = {p.name for p in temp_root.iterdir()}

    result = parse_fire_file(CORPUS_FILE)
    out_csv = tmp_path / "iris_out.csv"
    out_json = tmp_path / "tieout.json"
    write_iris_csv(result, out_csv)
    write_reconciliation_json(result, out_json)

    after_temp = {p.name for p in temp_root.iterdir()}
    assert after_temp - before_temp == set()
    # Output directory contains strictly the two explicit files and nothing else
    assert {p.name for p in tmp_path.iterdir()} == {"iris_out.csv", "tieout.json"}


# ---------------------------------------------------------------------------
# 9. All 7 Form Types (incl. 1099-R, 1099-K, 1099-B) + Bidirectional CSV/XML
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ret_code", "expected_form", "amount_codes", "amounts_cents", "expected_col"),
    [
        ("NE", "1099-NEC", "14", {"1": 125000, "4": 30000}, "Box 1 - Nonemployee Compensation"),
        ("A ", "1099-MISC", "134", {"1": 240000, "3": 50000, "4": 12000}, "Box 1 - Rents"),
        ("6 ", "1099-INT", "14", {"1": 45050, "4": 10000}, "Box 1 - Interest Income"),
        ("1 ", "1099-DIV", "12A", {"1": 89000, "2": 45000, "A": 5000}, "Box 1a - Total ordinary dividends"),
        ("9 ", "1099-R", "124", {"1": 520000, "2": 480000, "4": 96000}, "Box 1 - Gross distribution"),
        ("MC", "1099-K", "1245", {"1": 310050, "2": 210000, "4": 0, "5": 25000}, "Box 1a - Gross amount of payment card/third party network transactions"),
        ("B ", "1099-B", "49A", {"4": 15000, "9": 185000, "A": 42550}, "Box 8 - Profit or (loss) realized in 2025 on closed contracts"),
    ],
)
def test_all_seven_forms_bidirectional_fire_csv_and_xml_roundtrip(
    ret_code: str,
    expected_form: str,
    amount_codes: str,
    amounts_cents: dict[str, int],
    expected_col: str,
):
    assert set(RETURN_TYPE_MAP.values()) == {
        "1099-NEC",
        "1099-MISC",
        "1099-INT",
        "1099-DIV",
        "1099-R",
        "1099-K",
        "1099-B",
    }

    t_rec_valid = list(_make_t_record("2026", 1, seq=1))
    t_rec_valid[6:15] = list("123456781")
    lines = [
        "".join(t_rec_valid),
        _make_a_record("2026", "123456780", ret_code, amount_codes, "NORTHBRIDGE CLEARING CORP", seq=2),
        _make_b_record(
            "2026",
            "2",
            "123456780",
            "00099881",
            "JORDAN VALDEZ",
            "BOSTON",
            "MA",
            "02108",
            amounts_cents,
            seq=3,
        ),
        _make_c_record(1, amounts_cents, seq=4),
        _make_f_record(1, 1, seq=5),
    ]
    fire_orig = "\r\n".join(lines) + "\r\n"

    res1 = parse_fire_text(fire_orig, source_name="orig.txt", strict_tin=True)
    assert res1.tie_out_passed is True
    assert res1.errors == []
    assert res1.payer_groups[0].payer.form_type == expected_form

    # Forward: FIRE -> IRIS CSV
    csv_text, csv_cnt = render_iris_csv(res1, mask_tins=False)
    assert csv_cnt == 1
    csv_rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert csv_rows[0]["Form Type"] == expected_form
    assert expected_col in csv_rows[0]

    # Reverse: IRIS CSV -> FIRE 750-byte
    fire_from_csv, res_csv = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    assert res_csv.tie_out_passed is True
    assert res_csv.errors == []
    assert res_csv.payer_groups[0].payer.form_type == expected_form
    assert res_csv.payer_groups[0].payees[0].payee_zip == "02108"
    assert res_csv.payer_groups[0].payees[0].account_number == "00099881"
    for code, cents in amounts_cents.items():
        assert res_csv.payer_groups[0].payees[0].amounts_cents[code] == cents
    for rec in fire_from_csv.splitlines():
        assert len(rec) == 750

    # Forward: FIRE -> IRIS XML (Pub. 5718)
    xml_text, xml_cnt = render_iris_xml(res1, mask_tins=False)
    assert xml_cnt == 1
    assert expected_form in xml_text
    assert "<IRTransmission" in xml_text
    assert 'xmlns="urn:us:gov:treasury:irs:ir"' in xml_text
    assert "<IRSubmission" in xml_text
    assert "<IssuerDetail>" in xml_text
    assert "<RecipientDetail>" in xml_text

    # Reverse: IRIS XML -> FIRE 750-byte
    fire_from_xml, res_xml = iris_xml_to_fire(xml_text, strict_tin=True)
    assert res_xml.tie_out_passed is True
    assert res_xml.errors == []
    assert res_xml.payer_groups[0].payer.form_type == expected_form
    for code, cents in amounts_cents.items():
        assert res_xml.payer_groups[0].payees[0].amounts_cents[code] == cents
    for rec in fire_from_xml.splitlines():
        assert len(rec) == 750


def test_strict_tin_validation_and_pub1220_byte_position_diagnostics():
    # Direct validate_tin checks
    assert validate_tin("123456780", "1", strict=True)[0] is True
    assert validate_tin("001234567", "1", strict=True) == (
        False,
        "invalid_ein_prefix",
        "EIN '001234567' has unassigned IRS campus prefix '00'.",
    )
    assert validate_tin("071234567", "1", strict=True)[1] == "invalid_ein_prefix"
    assert validate_tin("000123456", "2", strict=True)[1] == "invalid_ssn_area"
    assert validate_tin("666123456", "2", strict=True)[1] == "invalid_ssn_area"
    assert validate_tin("123004567", "2", strict=True)[1] == "invalid_ssn_group"
    assert validate_tin("123450000", "2", strict=True)[1] == "invalid_ssn_serial"
    assert validate_tin("912101234", "2", strict=True)[1] == "invalid_itin_range"
    assert validate_tin("912701234", "2", strict=True)[0] is True  # Valid ITIN middle range 70..88
    assert validate_tin("111111111", "1", strict=True)[1] == "invalid_tin_placeholder"
    assert validate_tin("123456789", "2", strict=True)[1] == "invalid_tin_placeholder"

    # Production FIRE file (test_file_indicator=' ') with bad TINs and bad amount field
    t_rec = list(_make_t_record("2026", 1, seq=1))
    t_rec[27] = " "  # Production mode (not 'T')
    t_rec[6:15] = list("071234567")  # Invalid EIN prefix 07 at pos 7-15

    # Invalid Payer TIN '000112222' fails both EIN prefix '00' and SSN area '000'
    a_rec = list(_make_a_record("2026", "000112222", "NE", "1", "PROD PAYER", seq=2))
    b_rec = list(_make_b_record("2026", "2", "666123456", "ACC-1", "BAD SSN", "BOSTON", "MA", "02108", {"1": 10000}, seq=3))
    b_rec[54:66] = list("00000012XY00")  # Non-numeric at pos 55-66
    c_rec = _make_c_record(1, {"1": 20000}, seq=4)
    f_rec = _make_f_record(1, 1, seq=5)

    res = parse_fire_text("\r\n".join(["".join(t_rec), "".join(a_rec), "".join(b_rec), c_rec, f_rec]))
    assert res.tie_out_passed is False
    by_rec_code = {(e.record_type, e.code): e for e in res.errors}
    assert by_rec_code[("T", "invalid_ein_prefix")].byte_range == "7-15"
    assert "pos 7-15" in by_rec_code[("T", "invalid_ein_prefix")].message

    assert by_rec_code[("A", "invalid_tin_digits")].byte_range == "12-20"
    assert "pos 12-20" in by_rec_code[("A", "invalid_tin_digits")].message

    assert by_rec_code[("B", "invalid_ssn_area")].byte_range == "12-20"
    assert "pos 12-20" in by_rec_code[("B", "invalid_ssn_area")].message

    assert by_rec_code[("B", "invalid_numeric_field")].byte_range == "55-66"
    assert "pos 55-66" in by_rec_code[("B", "invalid_numeric_field")].message

    assert by_rec_code[("C", "control_total_mismatch")].byte_range == "16-33"

    # Masked preview CSV cannot be converted back to FIRE
    res_corpus = parse_fire_file(CORPUS_FILE)
    masked_csv, _ = render_iris_csv(res_corpus, max_payees=3, mask_tins=True)
    with pytest.raises(IrisExchangeError) as exc_masked:
        iris_csv_to_fire(masked_csv)
    assert exc_masked.value.code == "masked_tin_not_allowed"


def test_cli_xml_and_to_fire_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    std_key = issue_license(priv_pem, org="Roundtrip CPA", tier="standard")

    xml_out = tmp_path / "iris_out.xml"
    rc_xml = cli.main(
        ["convert", str(CORPUS_FILE), "--to", "iris-xml", "--out", str(xml_out), "--license", std_key]
    )
    assert rc_xml == 0
    assert xml_out.is_file()
    xml_body = xml_out.read_text(encoding="utf-8")
    assert "<IRTransmission" in xml_body
    assert 'xmlns="urn:us:gov:treasury:irs:ir"' in xml_body

    fire_rt = tmp_path / "roundtrip_fire.txt"
    rc_rt = cli.main(["to-fire", str(xml_out), "--out", str(fire_rt), "--license", std_key])
    assert rc_rt == 0
    assert fire_rt.is_file()
    parsed_rt = parse_fire_file(fire_rt)
    assert parsed_rt.tie_out_passed is True
    assert parsed_rt.total_payees == 25
    assert parsed_rt.payer_tie_outs[0]["box_tie_outs"]["1"]["computed_cents"] == 20150900
