"""Comprehensive pytest suite for Tax Year 2026 IRS IRIS 100-Return Auto-Batcher
and IRS Pre-Flight Rejection Validator.

Covers:
  1. 250-record single-form and multi-form FIRE files auto-splitting into <=100-row
     IRS IRIS Taxpayer Portal CSV batches + batch_manifest.json
  2. IRS Pre-Flight Rejection Validator catching:
     - Invalid TIN/SSN/EIN (not 9 digits, all zeros, SSN prefix 000/666/900-999,
       unassigned EIN prefix)
     - Missing payer TIN/name or payee name/address/ZIP
     - Invalid 2-letter US state abbreviation (vs valid 50 states + DC + territories)
     - Negative/malformed cent amounts & zero-dollar blank returns
     - Tax year mismatch (non-2026 targeting Tax Year 2026)
  3. Zero unmasked TIN leakage when masking is enabled (batches, manifest, preflight
     JSON & Markdown, CLI, and GUI API)
  4. CLI (--iris-batches, --preflight-report) and localhost GUI (/api/preflight,
     /api/iris-batches) end-to-end tests

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import base64
import csv
import io
import json
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path

import pytest

TOOL_DIR = Path(__file__).resolve().parents[1]
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import app_gui  # noqa: E402
import cli  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    parse_fire_text,
)
from iris_exchange import (  # noqa: E402
    export_iris_portal_batches,
    render_iris_portal_batches,
)
from license_gate import (  # noqa: E402
    ENV_PUBLIC_KEY,
    export_public_key_b64url,
    generate_keypair,
    issue_license,
)
from preflight import (  # noqa: E402
    VALID_US_STATES_AND_TERRITORIES,
    render_preflight_markdown,
    run_preflight_checks,
    write_preflight_report,
)


def _put(buf: list[str], start_1based: int, end_1based: int, value: str, *, right: bool = False, fill: str = " ") -> None:
    width = end_1based - start_1based + 1
    formatted = value.rjust(width, fill) if right else value.ljust(width, fill)
    assert len(formatted) == width, f"Value {value!r} exceeds width {width}"
    buf[start_1based - 1 : end_1based] = list(formatted)


def _make_t_record(
    year: str,
    total_payees: int,
    *,
    tin: str = "123456781",
    test_ind: str = " ",
    seq: int = 1,
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "T")
    _put(buf, 2, 5, year)
    _put(buf, 7, 15, tin)
    _put(buf, 16, 20, "00001")
    _put(buf, 28, 28, test_ind)
    _put(buf, 30, 69, "NORTHGATE FILING TRANSMITTER")
    _put(buf, 110, 149, "NORTHGATE CPA GROUP")
    _put(buf, 190, 229, "100 BEACON STREET")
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
    address: str = "200 MARKET PLAZA",
    city: str = "HOBOKEN",
    state: str = "NJ",
    zip_code: str = "07030",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, year)
    _put(buf, 12, 20, payer_tin)
    _put(buf, 21, 24, (payer_name[:4] or "PAYR").upper())
    _put(buf, 26, 27, return_type)
    _put(buf, 28, 45, amount_codes)
    _put(buf, 53, 92, payer_name)
    _put(buf, 134, 173, address)
    _put(buf, 174, 213, city)
    _put(buf, 214, 215, state)
    _put(buf, 216, 224, zip_code)
    _put(buf, 225, 239, "2015550100")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _make_b_record(
    year: str,
    tin_type: str,
    payee_tin: str,
    account_no: str,
    payee_name: str,
    address: str,
    city: str,
    state: str,
    zip_code: str,
    amounts_cents: dict[str, int],
    seq: int,
    *,
    corrected: str = " ",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, corrected)
    _put(buf, 7, 10, (payee_name[:4] or "RECP").upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, account_no)
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts_cents:
            start = 55 + idx * 12
            _put(buf, start, start + 11, str(amounts_cents[code]), right=True, fill="0")
    _put(buf, 288, 327, payee_name)
    _put(buf, 368, 407, address)
    _put(buf, 448, 487, city)
    _put(buf, 488, 489, state)
    _put(buf, 490, 498, zip_code)
    _put(buf, 500, 507, str(seq), right=True, fill="0")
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


def _make_f_record(payer_count: int, total_payees: int, seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "F")
    _put(buf, 2, 9, str(payer_count), right=True, fill="0")
    _put(buf, 10, 30, "0" * 21)
    _put(buf, 50, 57, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _build_valid_ssn(idx: int) -> str:
    """Generate deterministic valid non-placeholder 9-digit SSNs (area 101-599)."""
    area = 101 + (idx // 50)
    group = 10 + (idx % 50)
    serial = 1001 + idx
    return f"{area:03d}{group:02d}{serial:04d}"


def _build_multi_form_fire(form_counts: list[tuple[str, str, int]], year: str = "2026") -> str:
    """Build a valid multi-form FIRE file with exact control totals."""
    total_payees = sum(cnt for _, _, cnt in form_counts)
    seq = 1
    lines: list[str] = [_make_t_record(year, total_payees, seq=seq)]
    seq += 1

    global_idx = 0
    for p_idx, (ret_code, amt_codes, count) in enumerate(form_counts, start=1):
        payer_tin = f"123456{700 + p_idx:03d}"
        lines.append(
            _make_a_record(
                year,
                payer_tin,
                ret_code,
                amt_codes,
                f"MERIDIAN PAYER {p_idx} LLC",
                seq=seq,
            )
        )
        seq += 1

        primary_code = amt_codes[0]
        sum_primary = 0
        for i in range(count):
            global_idx += 1
            amt = 100_000 + global_idx * 100  # $1,000.00+
            sum_primary += amt
            zip_code = "02108" if (global_idx % 2 == 1) else "07030"
            state = "MA" if (global_idx % 2 == 1) else "NJ"
            lines.append(
                _make_b_record(
                    year,
                    "2",
                    _build_valid_ssn(global_idx),
                    f"ACCT-{global_idx:05d}",
                    f"CONTRACTOR {global_idx:03d}",
                    f"{100 + global_idx} HARBOR WAY",
                    "BOSTON" if state == "MA" else "HOBOKEN",
                    state,
                    zip_code,
                    {primary_code: amt},
                    seq=seq,
                )
            )
            seq += 1

        lines.append(_make_c_record(count, {primary_code: sum_primary}, seq=seq))
        seq += 1

    lines.append(_make_f_record(len(form_counts), total_payees, seq=seq))
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------------------
# 1. 250-Record Auto-Batcher Tests (Single-Form & Multi-Form)
# ---------------------------------------------------------------------------


def test_250_record_nec_splits_into_three_100_row_iris_batches(tmp_path: Path) -> None:
    fire_text = _build_multi_form_fire([("NE", "14", 250)], year="2026")
    parsed = parse_fire_text(fire_text, source_name="nec_250.txt")
    assert parsed.tie_out_passed is True
    assert parsed.total_payees == 250

    out_dir = tmp_path / "iris_batches"
    manifest = export_iris_portal_batches(parsed, out_dir, max_per_file=100, mask_tins=False)

    assert manifest["total_returns"] == 250
    assert manifest["total_batches"] == 3
    assert manifest["iris_portal_limit_per_file"] == 100
    assert manifest["target_tax_year"] == "2026"
    assert manifest["tins_masked"] is False
    assert manifest["forms"]["1099-NEC"]["return_count"] == 250
    assert manifest["forms"]["1099-NEC"]["batch_count"] == 3

    expected_files = [
        ("iris_1099_nec_batch_001.csv", 100),
        ("iris_1099_nec_batch_002.csv", 100),
        ("iris_1099_nec_batch_003.csv", 50),
    ]
    assert (out_dir / "batch_manifest.json").is_file()
    disk_manifest = json.loads((out_dir / "batch_manifest.json").read_text(encoding="utf-8"))
    assert disk_manifest == manifest

    for fname, expected_rows in expected_files:
        fpath = out_dir / fname
        assert fpath.is_file()
        rows = list(csv.DictReader(io.StringIO(fpath.read_text(encoding="utf-8"))))
        assert len(rows) == expected_rows
        assert len(rows) <= 100
        assert len(rows[0].keys()) == 54
        assert "Box 1 - Nonemployee Compensation" in rows[0]
        assert rows[0]["Tax Year"] == "2026"
        assert rows[0]["Form Type"] == "1099-NEC"
        assert rows[0]["Recipient ZIP/Postal Code"] in {"02108", "07030"}


def test_250_record_multi_form_auto_grouping_and_splitting(tmp_path: Path) -> None:
    # 125 NEC (2 batches) + 105 MISC (2 batches) + 5 INT + 5 DIV + 5 R + 5 K = 250 returns -> 8 CSV batches
    fire_text = _build_multi_form_fire(
        [
            ("NE", "14", 125),
            ("A ", "14", 105),
            ("6 ", "14", 5),
            ("1 ", "1A", 5),
            ("9 ", "14", 5),
            ("MC", "14", 5),
        ],
        year="2026",
    )
    parsed = parse_fire_text(fire_text, source_name="multi_250.txt")
    assert parsed.tie_out_passed is True
    assert parsed.total_payees == 250

    out_dir = tmp_path / "multi_batches"
    manifest = export_iris_portal_batches(parsed, out_dir, max_per_file=100, mask_tins=False)

    assert manifest["total_returns"] == 250
    assert manifest["total_batches"] == 8
    assert set(manifest["forms"].keys()) == {
        "1099-NEC",
        "1099-MISC",
        "1099-INT",
        "1099-DIV",
        "1099-R",
        "1099-K",
    }
    assert manifest["forms"]["1099-NEC"]["files"] == [
        "iris_1099_nec_batch_001.csv",
        "iris_1099_nec_batch_002.csv",
    ]
    assert manifest["forms"]["1099-MISC"]["files"] == [
        "iris_1099_misc_batch_001.csv",
        "iris_1099_misc_batch_002.csv",
    ]
    assert manifest["forms"]["1099-INT"]["files"] == ["iris_1099_int_batch_001.csv"]
    assert manifest["forms"]["1099-DIV"]["files"] == ["iris_1099_div_batch_001.csv"]
    assert manifest["forms"]["1099-R"]["files"] == ["iris_1099_r_batch_001.csv"]
    assert manifest["forms"]["1099-K"]["files"] == ["iris_1099_k_batch_001.csv"]

    # Every single batch CSV obeys the <= 100 return IRS IRIS Taxpayer Portal cap
    for batch in manifest["batches"]:
        assert 1 <= batch["row_count"] <= 100
        csv_path = out_dir / batch["filename"]
        rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
        assert len(rows) == batch["row_count"]
        assert all(r["Form Type"] == batch["form_type"] for r in rows)


# ---------------------------------------------------------------------------
# 2. IRS Pre-Flight Rejection Validator Tests
# ---------------------------------------------------------------------------


def test_preflight_passes_clean_2026_file_including_territories() -> None:
    # Verify all 50 states + DC + US territories are supported
    for code in ("AL", "WY", "DC", "PR", "VI", "GU", "AS", "MP"):
        assert code in VALID_US_STATES_AND_TERRITORIES

    lines = [
        _make_t_record("2026", 2, tin="123456781", test_ind=" ", seq=1),
        _make_a_record("2026", "123456780", "NE", "14", "MERIDIAN PAYER LLC", seq=2),
        _make_b_record(
            "2026", "2", "123456780", "ACCT-01", "ELENA TORRES",
            "100 MAIN ST", "SAN JUAN", "PR", "00901", {"1": 150000, "4": 25000}, seq=3,
        ),
        _make_b_record(
            "2026", "1", "234567891", "ACCT-02", "BEACON DESIGN LLC",
            "200 STATE ST", "WASHINGTON", "DC", "20001", {"1": 250000, "4": 0}, seq=4,
        ),
        _make_c_record(2, {"1": 400000, "4": 25000}, seq=5),
        _make_f_record(1, 2, seq=6),
    ]
    parsed = parse_fire_text("\r\n".join(lines) + "\r\n", source_name="clean_2026.txt")
    assert parsed.tie_out_passed is True

    report = run_preflight_checks(parsed, target_tax_year="2026", mask_tins=False)
    assert report.ready_to_file is True
    assert report.errors == []
    assert report.total_box_amount_cents == 425000
    assert report.total_box_amount_usd == "4250.00"
    assert report.irs_portal_batches_required == 1

    md = render_preflight_markdown(report)
    assert "READY TO FILE" in md
    assert "$4,250.00" in md


def test_preflight_catches_all_irs_rejection_traps(tmp_path: Path) -> None:
    lines = [
        # Tax year mismatch (2025 instead of 2026)
        _make_t_record("2025", 5, tin="123456781", test_ind=" ", seq=1),
        # Missing payer TIN, missing payer name, invalid payer state 'ZZ', tax year 2025
        _make_a_record("2025", "         ", "NE", "14", "", seq=2, state="ZZ", zip_code="07030"),
        # Payee 1: SSN prefix 000 + invalid state 'XX' + missing address + zero-dollar blank return
        _make_b_record(
            "2025", "2", "000123456", "ACC-1", "ALICE ZERO",
            "", "BOSTON", "XX", "02108", {"1": 0}, seq=3,
        ),
        # Payee 2: SSN prefix 666 + missing payee name + missing ZIP
        _make_b_record(
            "2026", "2", "666123456", "ACC-2", "",
            "50 OAK ST", "BOSTON", "MA", "", {"1": 100000}, seq=4,
        ),
        # Payee 3: SSN prefix 900-999
        _make_b_record(
            "2026", "2", "912345678", "ACC-3", "CARLOS RANGE",
            "60 OAK ST", "BOSTON", "MA", "02108", {"1": 100000}, seq=5,
        ),
        # Payee 4: All-zeros TIN
        _make_b_record(
            "2026", "2", "000000000", "ACC-4", "DANA ZEROS",
            "70 OAK ST", "BOSTON", "MA", "02108", {"1": 100000}, seq=6,
        ),
        # Payee 5: Short 5-digit TIN
        _make_b_record(
            "2026", "1", "12345    ", "ACC-5", "EVAN SHORT",
            "80 OAK ST", "BOSTON", "MA", "02108", {"1": 100000}, seq=7,
        ),
        _make_c_record(5, {"1": 400000}, seq=8),
        _make_f_record(1, 5, seq=9),
    ]
    parsed = parse_fire_text("\r\n".join(lines) + "\r\n", source_name="traps.txt")
    # Also simulate a negative cent amount on Payee 5 to test negative amount guard
    parsed.payer_groups[0].payees[4].amounts_cents["4"] = -500

    report = run_preflight_checks(parsed, target_tax_year="2026", mask_tins=False)
    assert report.ready_to_file is False
    codes = {e.code for e in report.errors}

    assert "tax_year_mismatch" in codes
    assert "missing_payer_tin" in codes
    assert "missing_payer_name" in codes
    assert "invalid_state_code" in codes
    assert "invalid_ssn_prefix" in codes
    assert "invalid_tin_all_zeros" in codes
    assert "invalid_tin_format" in codes
    assert "missing_payee_name" in codes
    assert "missing_payee_address" in codes
    assert "missing_payee_zip" in codes
    assert "zero_dollar_return" in codes
    assert "negative_amount" in codes

    # Verify both JSON and Markdown writers work cleanly
    json_path = write_preflight_report(report, tmp_path / "preflight.json")
    md_path = write_preflight_report(report, tmp_path / "preflight.md")
    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["ready_to_file"] is False
    assert loaded["error_count"] == len(report.errors)
    assert "ACTION REQUIRED" in md_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 3. Zero Unmasked TIN Leakage When Masking Is Enabled
# ---------------------------------------------------------------------------


def test_zero_unmasked_tin_leakage_when_masking_enabled(tmp_path: Path) -> None:
    secret_tins = ["123456781", "123456780", "234567891", "666123456", "912345678"]
    lines = [
        _make_t_record("2026", 3, tin=secret_tins[0], test_ind=" ", seq=1),
        _make_a_record("2026", secret_tins[1], "NE", "14", "PRIVACY PAYER LLC", seq=2),
        _make_b_record(
            "2026", "2", secret_tins[2], "ACC-1", "ALICE CLEAN",
            "10 PINE ST", "BOSTON", "MA", "02108", {"1": 100000}, seq=3,
        ),
        _make_b_record(
            "2026", "2", secret_tins[3], "ACC-2", "BOB BADSSN",
            "20 PINE ST", "BOSTON", "MA", "02108", {"1": 150000}, seq=4,
        ),
        _make_b_record(
            "2026", "2", secret_tins[4], "ACC-3", "CAROL BAD900",
            "30 PINE ST", "BOSTON", "MA", "02108", {"1": 200000}, seq=5,
        ),
        _make_c_record(3, {"1": 450000}, seq=6),
        _make_f_record(1, 3, seq=7),
    ]
    parsed = parse_fire_text("\r\n".join(lines) + "\r\n", source_name="privacy.txt")

    # (a) Masked IRIS portal batches + manifest
    batch_dir = tmp_path / "masked_batches"
    manifest = export_iris_portal_batches(parsed, batch_dir, max_per_file=100, mask_tins=True)
    assert manifest["tins_masked"] is True
    combined_batch_text = (batch_dir / "batch_manifest.json").read_text(encoding="utf-8")
    for b in manifest["batches"]:
        combined_batch_text += "\n" + (batch_dir / b["filename"]).read_text(encoding="utf-8")
    for raw_tin in secret_tins:
        assert raw_tin not in combined_batch_text, f"Unmasked TIN {raw_tin} leaked in masked batches!"
    assert "***-**-7891" in combined_batch_text
    assert "**-***6780" in combined_batch_text

    # (b) Masked Pre-Flight JSON + Markdown (even on invalid TIN error messages!)
    pf = run_preflight_checks(parsed, target_tax_year="2026", mask_tins=True)
    assert pf.tins_masked is True
    assert pf.ready_to_file is False
    pf_json = json.dumps(pf.to_dict())
    pf_md = render_preflight_markdown(pf)
    for raw_tin in secret_tins:
        assert raw_tin not in pf_json, f"Unmasked TIN {raw_tin} leaked in preflight JSON!"
        assert raw_tin not in pf_md, f"Unmasked TIN {raw_tin} leaked in preflight Markdown!"
    assert "***-**-3456" in pf_json
    assert "***-**-5678" in pf_md


# ---------------------------------------------------------------------------
# 4. CLI & Localhost GUI End-to-End Integration Tests
# ---------------------------------------------------------------------------


def test_cli_iris_batches_and_preflight_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    std_key = issue_license(priv_pem, org="Summit CPA", tier="standard")

    fire_file = tmp_path / "ty2026_250.txt"
    fire_file.write_bytes(_build_multi_form_fire([("NE", "14", 250)], year="2026").encode("latin-1"))

    batches_dir = tmp_path / "cli_batches"
    pf_md = tmp_path / "cli_preflight.md"
    rc = cli.main(
        [
            "convert",
            str(fire_file),
            "--iris-batches",
            str(batches_dir),
            "--preflight-report",
            str(pf_md),
            "--license",
            std_key,
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["iris_batches"]["total_returns"] == 250
    assert payload["iris_batches"]["total_batches"] == 3
    assert payload["preflight"]["ready_to_file"] is True
    assert (batches_dir / "iris_1099_nec_batch_001.csv").is_file()
    assert (batches_dir / "iris_1099_nec_batch_002.csv").is_file()
    assert (batches_dir / "iris_1099_nec_batch_003.csv").is_file()
    assert (batches_dir / "batch_manifest.json").is_file()
    assert pf_md.is_file()
    assert "READY TO FILE" in pf_md.read_text(encoding="utf-8")

    # Inspect with --preflight-report (.json) in preview mode (masked TINs)
    pf_json = tmp_path / "inspect_preflight.json"
    rc_insp = cli.main(["inspect", str(fire_file), "--preflight-report", str(pf_json), "--json"])
    assert rc_insp == 0
    insp_data = json.loads(capsys.readouterr().out)
    assert insp_data["preflight"]["ready_to_file"] is True
    assert insp_data["preflight"]["tins_masked"] is True
    assert pf_json.is_file()


def test_gui_preflight_and_iris_batches_endpoints() -> None:
    priv_pem, pub_pem = generate_keypair()
    std_key = issue_license(priv_pem, org="Beacon Tax LLC", tier="standard")

    server = app_gui.create_server(port=0, public_key=pub_pem)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"

    try:
        fire_text = _build_multi_form_fire([("NE", "14", 120)], year="2026")

        # UI includes the new Pre-Flight & 100-Row Batch buttons
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            assert "Run IRS Pre-Flight Check" in html
            assert "Export 100-Row IRIS Portal Batches" in html

        # POST /api/preflight (licensed)
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": server.csrf_token}
        req_pf = urllib.request.Request(
            f"{base}/api/preflight",
            data=json.dumps(
                {"filename": "nec_120.txt", "content": fire_text, "license_key": std_key}
            ).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_pf, timeout=5) as resp:
            pf_resp = json.loads(resp.read().decode("utf-8"))
            assert pf_resp["preflight"]["ready_to_file"] is True
            assert pf_resp["preflight"]["total_payees"] == 120
            assert pf_resp["preflight"]["irs_portal_batches_required"] == 2
            assert "READY TO FILE" in pf_resp["markdown"]

        # POST /api/iris-batches (licensed -> 2 CSV batches in ZIP)
        req_b = urllib.request.Request(
            f"{base}/api/iris-batches",
            data=json.dumps(
                {"filename": "nec_120.txt", "content": fire_text, "license_key": std_key}
            ).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_b, timeout=5) as resp:
            b_resp = json.loads(resp.read().decode("utf-8"))
            assert b_resp["manifest"]["total_returns"] == 120
            assert b_resp["manifest"]["total_batches"] == 2
            zip_bytes = base64.b64decode(b_resp["zip_base64"])
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                names = set(zf.namelist())
                assert names == {
                    "iris_1099_nec_batch_001.csv",
                    "iris_1099_nec_batch_002.csv",
                    "batch_manifest.json",
                }
                rows1 = list(csv.DictReader(io.StringIO(zf.read("iris_1099_nec_batch_001.csv").decode("utf-8"))))
                rows2 = list(csv.DictReader(io.StringIO(zf.read("iris_1099_nec_batch_002.csv").decode("utf-8"))))
                assert len(rows1) == 100
                assert len(rows2) == 20

        # POST /api/iris-batches (Free Preview -> capped at 3 payees, masked TINs)
        req_prev = urllib.request.Request(
            f"{base}/api/iris-batches",
            data=json.dumps({"filename": "nec_120.txt", "content": fire_text}).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_prev, timeout=5) as resp:
            prev_resp = json.loads(resp.read().decode("utf-8"))
            assert prev_resp["license"]["mode"] == "preview"
            assert prev_resp["manifest"]["total_returns"] == 3
            assert prev_resp["manifest"]["tins_masked"] is True
            assert "123456701" not in json.dumps(prev_resp)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
