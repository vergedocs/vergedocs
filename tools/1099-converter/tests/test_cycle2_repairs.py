"""Cycle-2 Audit Repair Regression Tests for VergeDocs 1099 Converter.

Covers every verified finding across:
  - gui_main.py & app_gui.py (default Tk controller + Quit button, built-in sample,
    Export IRIS XML endpoint & UI, strict Host+port, CSRF token, JSON Content-Type)
  - fire_parser.py (Pub 1220 1099-B/MISC/R amount codes, pos 547/548 scoping incl.
    1099-K filer/payment indicators, Individual vs Entity IRIS columns, Foreign Country
    Indicator round-trip, 1099-B Code 4 negative rejection, multi-form 1099-R columns,
    duplicate T-record TIN redaction, <=4-digit TIN full mask, ZIP+4/sequence preservation)
  - iris_exchange.py (1099-R SecondTINNotice preservation, cent overflow IrisExchangeError,
    TIN redaction in IrisExchangeError, truthful schemaProfile/a2aXsdValidated metadata)
  - license_gate.py (firm default seats == 5)

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import csv
import http.client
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
import gui_main  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    FORM_BOX_DEFINITIONS,
    ValidationIssue,
    mask_tin,
    parse_fire_text,
    redact_tins_in_text,
    render_iris_csv,
)
from iris_exchange import (  # noqa: E402
    VERGEDOCS_XML_SCHEMA_PROFILE,
    IrisExchangeError,
    iris_csv_to_fire,
    iris_xml_to_fire,
    render_iris_xml,
)
from license_gate import (  # noqa: E402
    generate_keypair,
    issue_license,
    verify_license,
)
from preflight import run_preflight_checks  # noqa: E402


def _put(buf: list[str], start_1: int, end_1: int, val: str, *, right: bool = False, fill: str = " ") -> None:
    w = end_1 - start_1 + 1
    s = val.rjust(w, fill) if right else val.ljust(w, fill)
    assert len(s) == w
    buf[start_1 - 1 : end_1] = list(s)


def _fmt_amt(val: int, width: int) -> str:
    return ("-" + str(abs(val)).rjust(width - 1, "0")) if val < 0 else str(val).rjust(width, "0")


def _t_rec(year: str, total_payees: int, *, tin: str = "123456781", test_ind: str = " ", seq: int = 1) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "T")
    _put(buf, 2, 5, year)
    _put(buf, 7, 15, tin)
    _put(buf, 16, 20, "00001")
    _put(buf, 28, 28, test_ind)
    _put(buf, 30, 69, "VERGEDOCS TRANSMITTER")
    _put(buf, 110, 149, "VERGEDOCS FILER")
    _put(buf, 190, 229, "100 MAIN ST")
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
    amt_codes: str,
    name1: str,
    seq: int,
    *,
    name2: str = "",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, year)
    _put(buf, 12, 20, payer_tin)
    _put(buf, 21, 24, name1[:4].upper())
    _put(buf, 26, 27, ret_code)
    _put(buf, 28, 45, amt_codes)
    _put(buf, 53, 92, name1)
    if name2:
        _put(buf, 93, 132, name2)
    _put(buf, 134, 173, "200 MARKET PLAZA")
    _put(buf, 174, 213, "HOBOKEN")
    _put(buf, 214, 215, "NJ")
    _put(buf, 216, 224, "07030")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _b_rec(
    year: str,
    tin_type: str,
    payee_tin: str,
    name1: str,
    amounts: dict[str, int],
    seq: int,
    *,
    name2: str = "",
    foreign_ind: str = "",
    pos544: str = "",
    pos545_546: str = "",
    pos547: str = "",
    pos548: str = "",
    pos549: str = "",
    city: str = "BOSTON",
    state: str = "MA",
    zip_code: str = "02108",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, year)
    _put(buf, 7, 10, name1[:4].upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, f"ACCT-{seq:03d}")
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts:
            start = 55 + idx * 12
            _put(buf, start, start + 11, _fmt_amt(amounts[code], 12))
    if foreign_ind:
        _put(buf, 287, 287, foreign_ind)
    _put(buf, 288, 327, name1)
    if name2:
        _put(buf, 328, 367, name2)
    _put(buf, 368, 407, "50 HARBOR WAY")
    _put(buf, 448, 487, city)
    _put(buf, 488, 489, state)
    _put(buf, 490, 498, zip_code)
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if pos544:
        _put(buf, 544, 544, pos544)
    if pos545_546:
        _put(buf, 545, 546, pos545_546)
    if pos547:
        _put(buf, 547, 547, pos547)
    if pos548:
        _put(buf, 548, 548, pos548)
    if pos549:
        _put(buf, 549, 549, pos549)
    return "".join(buf)


def _c_rec(count: int, totals: dict[str, int], seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "C")
    _put(buf, 2, 9, str(count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals:
            start = 16 + idx * 18
            _put(buf, start, start + 17, _fmt_amt(totals[code], 18))
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _f_rec(payers: int, payees: int, seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "F")
    _put(buf, 2, 9, str(payers), right=True, fill="0")
    _put(buf, 10, 30, "0" * 21)
    _put(buf, 50, 57, str(payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


# ---------------------------------------------------------------------------
# 1. gui_main.py Tk Default & app_gui.py Built-in Sample, Export XML, M1 Security
# ---------------------------------------------------------------------------


def test_gui_main_defaults_to_tk_and_respects_disable_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls: list[dict] = []
    monkeypatch.setattr(gui_main, "run_gui", lambda **kw: calls.append(kw) or 0)
    monkeypatch.delenv("VERGEDOCS_NO_TK", raising=False)

    assert gui_main.main([]) == 0
    assert calls[-1]["use_tk"] is True

    sample = tmp_path / "client.fire"
    sample.write_text("x", encoding="utf-8")
    assert gui_main.main([str(sample)]) == 0
    assert calls[-1]["use_tk"] is True
    assert calls[-1]["initial_file"] == sample

    assert gui_main.main(["--no-tk"]) == 0
    assert calls[-1]["use_tk"] is False

    monkeypatch.setenv("VERGEDOCS_NO_TK", "1")
    assert gui_main.main([]) == 0
    assert calls[-1]["use_tk"] is False


def test_app_gui_builtin_sample_export_xml_and_strict_localhost_security():
    priv_pem, pub_pem = generate_keypair()
    std_key = issue_license(priv_pem, org="Review Firm LLC", tier="standard")

    server = app_gui.create_server(port=0, public_key=pub_pem)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"

    try:
        # 1. HTML includes Built-In Sample button, Export VergeDocs Exchange XML button, and embedded CSRF token
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            assert "Load Built-In Sample FIRE File" in html
            assert "Export VergeDocs Exchange XML" in html
            assert server.csrf_token in html

        # 2. Missing Host header MUST be rejected (403) via raw HTTP/1.0 connection
        conn = http.client.HTTPConnection(host, port, timeout=5)
        conn.putrequest("GET", "/api/health", skip_host=True)
        conn.endheaders()
        raw_resp = conn.getresponse()
        assert raw_resp.status == 403
        conn.close()

        # 3. Wrong port in Host header MUST be rejected (403)
        wrong_port = port + 1 if port < 65000 else port - 1
        req_wrong_port = urllib.request.Request(
            f"{base}/api/health",
            headers={"Host": f"127.0.0.1:{wrong_port}"},
            method="GET",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_wp:
            urllib.request.urlopen(req_wrong_port, timeout=5)
        assert exc_wp.value.code == 403

        # 4. Missing CSRF token rejected (403) on /api/bootstrap and all POST routes
        for method, path in (
            ("GET", "/api/bootstrap"),
            ("GET", "/api/sample"),
            ("POST", "/api/convert"),
            ("POST", "/api/export-xml"),
            ("POST", "/api/license"),
            ("POST", "/api/license/clear"),
        ):
            req = urllib.request.Request(
                f"{base}{path}",
                data=b"{}" if method == "POST" else None,
                headers={"Content-Type": "application/json"} if method == "POST" else {},
                method=method,
            )
            with pytest.raises(urllib.error.HTTPError) as exc_csrf:
                urllib.request.urlopen(req, timeout=5)
            assert exc_csrf.value.code == 403, f"Expected 403 without CSRF on {method} {path}"

        # 5. Non-JSON Content-Type rejected (415) on POST routes
        req_ct = urllib.request.Request(
            f"{base}/api/convert",
            data=b"filename=a.txt",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-VergeDocs-CSRF": server.csrf_token,
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_ct:
            urllib.request.urlopen(req_ct, timeout=5)
        assert exc_ct.value.code == 415

        # 6. GET /api/sample returns valid multi-payee Pub 1220 sample passing tie-out & preflight
        req_sample = urllib.request.Request(
            f"{base}/api/sample",
            headers={"X-VergeDocs-CSRF": server.csrf_token},
            method="GET",
        )
        with urllib.request.urlopen(req_sample, timeout=5) as resp:
            sdata = json.loads(resp.read().decode("utf-8"))
        parsed_sample = parse_fire_text(sdata["content"], source_name=sdata["filename"], strict_tin=True)
        assert parsed_sample.tie_out_passed is True
        assert parsed_sample.total_payees == 5
        pf_sample = run_preflight_checks(parsed_sample, target_tax_year="2026", mask_tins=False)
        assert pf_sample.ready_to_file is True

        # 7. POST /api/export-xml returns well-formed XML + truthful schema metadata
        req_xml = urllib.request.Request(
            f"{base}/api/export-xml",
            data=json.dumps(
                {"filename": sdata["filename"], "content": sdata["content"], "license_key": std_key}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-VergeDocs-CSRF": server.csrf_token},
            method="POST",
        )
        with urllib.request.urlopen(req_xml, timeout=5) as resp:
            xdata = json.loads(resp.read().decode("utf-8"))
        assert xdata["well_formed"] is True
        assert xdata["schema_profile"] == VERGEDOCS_XML_SCHEMA_PROFILE
        assert xdata["a2a_xsd_validated"] is False
        assert xdata["exported_payees"] == 5
        assert xdata["validation_summary"]["return_count"] == 5
        root = ET.fromstring(xdata["xml"])
        assert root.attrib["schemaProfile"] == VERGEDOCS_XML_SCHEMA_PROFILE
        assert root.attrib["a2aXsdValidated"] == "false"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


# ---------------------------------------------------------------------------
# 2. Exact IRS Pub 1220 Amount Codes & Pos 547/548 Form-Specific Scoping
# ---------------------------------------------------------------------------


def test_exact_pub1220_amount_code_tables_for_1099b_misc_r():
    b_defs = FORM_BOX_DEFINITIONS["1099-B"]
    assert "8" not in b_defs
    assert "Box 13" in b_defs["7"][0] and "Bartering" in b_defs["7"][0]
    assert "Box 8" in b_defs["9"][0]
    assert "Box 9" in b_defs["A"][0]
    assert "Box 10" in b_defs["B"][0]
    assert "Box 11" in b_defs["C"][0]

    m_defs = FORM_BOX_DEFINITIONS["1099-MISC"]
    assert "9" not in m_defs
    assert "B" not in m_defs  # Excess golden parachute moved to 1099-NEC Box 3 in TY2025+
    assert "G" not in m_defs  # Prior-year NEC (TY2019 & prior only)
    assert "Box 9" in m_defs["A"][0] and "Crop" in m_defs["A"][0]
    assert "Box 10" in m_defs["C"][0] and "attorney" in m_defs["C"][0].lower()
    assert "Box 11" in m_defs["F"][0] and "Fish" in m_defs["F"][0]
    assert "Box 12" in m_defs["D"][0] and "409A" in m_defs["D"][0]
    assert "Box 15" in m_defs["E"][0] and "Nonqualified" in m_defs["E"][0]

    r_defs = FORM_BOX_DEFINITIONS["1099-R"]
    assert "IRA" in r_defs["A"][0] and "Roth" in r_defs["A"][0]
    assert "Box 10" in r_defs["B"][0] and "IRR" in r_defs["B"][0]


def test_pos_547_548_scoping_across_nec_k_misc_and_1099r_second_tin_notice():
    lines = [
        _t_rec("2026", 3, seq=1),
        # 1099-NEC: pos 547 = direct sales, pos 548 MUST NOT be read as FATCA
        _a_rec("2026", "123456780", "NE", "1", "ALPHA PAYER LLC", seq=2),
        _b_rec("2026", "2", "234567891", "ALICE NEC", {"1": 100000}, seq=3, pos547="1", pos548="1"),
        _c_rec(1, {"1": 100000}, seq=4),
        # 1099-K: pos 547 = filer_type_indicator, pos 548 = payment_type_indicator (NEVER direct_sales/fatca!)
        _a_rec("2026", "123456780", "MC", "1", "MERCHANT SETTLEMENT INC", seq=5),
        _b_rec("2026", "1", "345678901", "CAFE MERCHANT LLC", {"1": 500000}, seq=6, pos547="2", pos548="1"),
        _c_rec(1, {"1": 500000}, seq=7),
        # 1099-R: has BOTH Form1099RDetail AND pos 544 SecondTINNotice='2'
        _a_rec("2026", "123456780", "9 ", "14", "RETIREMENT CUSTODIAN INC", seq=8),
        _b_rec(
            "2026", "2", "234567892", "MARIA RETIREE", {"1": 300000, "4": 60000}, seq=9,
            pos544="2", pos545_546="7A", pos547="1", pos548="1", pos549="1",
        ),
        _c_rec(1, {"1": 300000, "4": 60000}, seq=10),
        _f_rec(3, 3, seq=11),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True

    nec_p = res.payer_groups[0].payees[0]
    assert nec_p.direct_sales_indicator == "1"
    assert nec_p.fatca_indicator == ""

    k_p = res.payer_groups[1].payees[0]
    assert k_p.direct_sales_indicator == ""
    assert k_p.fatca_indicator == ""
    assert k_p.filer_type_indicator == "2"
    assert k_p.payment_type_indicator == "1"

    r_p = res.payer_groups[2].payees[0]
    assert r_p.second_tin_notice == "2"
    assert r_p.distribution_code == "7A"

    # XML round-trip MUST preserve BOTH 1099-R SecondTINNotice AND 1099-K filer/payment indicators!
    xml_text, _ = render_iris_xml(res, mask_tins=False)
    assert "<Form1099RDetail>" in xml_text
    assert "<SecondTINNotice>2</SecondTINNotice>" in xml_text
    assert "<Form1099KDetail>" in xml_text
    assert "<FilerTypeInd>2</FilerTypeInd>" in xml_text
    assert "<PaymentTypeInd>1</PaymentTypeInd>" in xml_text

    _, res_rt = iris_xml_to_fire(xml_text, strict_tin=True)
    assert res_rt.tie_out_passed is True
    assert res_rt.payer_groups[1].payees[0].filer_type_indicator == "2"
    assert res_rt.payer_groups[1].payees[0].payment_type_indicator == "1"
    assert res_rt.payer_groups[2].payees[0].second_tin_notice == "2"
    assert res_rt.payer_groups[2].payees[0].distribution_code == "7A"

    # Mixed-form single-file IRS Portal CSV MUST be refused (Codex #3); non-portal diagnostic CSV preserves 1099-R columns
    with pytest.raises(ValueError, match="Mixed form types"):
        render_iris_csv(res, mask_tins=False)
    csv_text, _ = render_iris_csv(res, mask_tins=False, csv_format="diagnostic")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert "Box 7 - Distribution code(s)" in rows[0]
    assert rows[0]["Box 7 - Distribution code(s)"] == ""
    assert rows[1]["Box 7 - Distribution code(s)"] == ""
    assert rows[2]["Box 7 - Distribution code(s)"] == "7A"
    assert rows[2]["IRA/SEP/SIMPLE"] == "Y"
    assert rows[2]["2nd TIN Notice"] == "Y"


# ---------------------------------------------------------------------------
# 3. H6.3 Individual vs Entity Columns, H6.4 Foreign Indicator, H6.6 1099-B Code 4
# ---------------------------------------------------------------------------


def test_individual_vs_entity_columns_and_foreign_indicator_roundtrip():
    lines = [
        _t_rec("2026", 2, seq=1),
        # Sole-proprietor SSN Payer with middle name, suffix, and name2
        _a_rec("2026", "071234567", "NE", "1", "ROBERT Q VANCE JR", seq=2, name2="DBA VANCE STUDIO"),
        _b_rec(
            "2026", "2", "234567891", "JANE M DOE III", {"1": 120000}, seq=3,
            name2="SHOULD NOT APPEAR IN BIZ2", foreign_ind="1", city="TORONTO", state="", zip_code="",
        ),
        _b_rec(
            "2026", "1", "345678901", "BEACON LABS LLC", {"1": 230000}, seq=4,
            name2="SUITE 400",
        ),
        _c_rec(2, {"1": 350000}, seq=5),
        _f_rec(1, 2, seq=6),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True

    csv_text, _ = render_iris_csv(res, mask_tins=False)
    rows = list(csv.DictReader(io.StringIO(csv_text)))

    # Sole-prop Payer SSN: clean split into First/Middle/Last/Suffix, blank Business Line 2
    assert rows[0]["Payer TIN Type"] == "SSN"
    assert rows[0]["Payer Name Type"] == "I"
    assert rows[0]["Payer Business or Entity Name Line 1"] == ""
    assert rows[0]["Payer Business or Entity Name Line 2"] == ""
    assert rows[0]["Payer First Name"] == "ROBERT"
    assert rows[0]["Payer Middle Name"] == "Q"
    assert rows[0]["Payer Last Name (Surname)"] == "VANCE"
    assert rows[0]["Payer Suffix"] == "JR"

    # Individual SSN recipient: blank Business Line 2, Foreign Country reflected via blank Recipient Country
    assert rows[0]["Recipient Business or Entity Name Line 2"] == ""
    assert rows[0]["Recipient First Name"] == "JANE"
    assert rows[0]["Recipient Middle Name"] == "M"
    assert rows[0]["Recipient Last Name (Surname)"] == "DOE"
    assert rows[0]["Recipient Suffix"] == "III"
    assert rows[0]["Recipient Country"] == ""

    # Entity EIN recipient: preserves Business Line 2, US domestic Recipient Country
    assert rows[1]["Recipient Business or Entity Name Line 1"] == "BEACON LABS LLC"
    assert rows[1]["Recipient Business or Entity Name Line 2"] == "SUITE 400"
    assert rows[1]["Recipient Country"] == "US"

    # Foreign Country Indicator survives CSV -> FIRE round-trip!
    _, res_rt = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    assert res_rt.tie_out_passed is True
    assert res_rt.payer_groups[0].payees[0].foreign_country_indicator == "1"
    assert res_rt.payer_groups[0].payees[1].foreign_country_indicator == ""


def test_1099_b_forbids_negative_code_4_withholding_everywhere():
    # Parser rejects negative Code 4 in B-record and C-record
    lines = [
        _t_rec("2026", 1, seq=1),
        _a_rec("2026", "123456780", "B ", "249", "APEX BROKERAGE LLC", seq=2),
        _b_rec("2026", "2", "234567891", "DAVID CHEN", {"2": 100000, "4": -5000, "9": -25000}, seq=3),
        _c_rec(1, {"2": 100000, "4": -5000, "9": -25000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is False
    assert any(e.code == "invalid_numeric_field" and "4" in e.field_name for e in res.errors)
    # Whereas negative Box 8 (Code 9) is still allowed!
    assert res.payer_groups[0].payees[0].amounts_cents["9"] == -25000

    # Preflight rejects negative Code 4 on 1099-B
    clean_lines = [
        _t_rec("2026", 1, seq=1),
        _a_rec("2026", "123456780", "B ", "249", "APEX BROKERAGE LLC", seq=2),
        _b_rec("2026", "2", "234567891", "DAVID CHEN", {"2": 100000, "4": 5000, "9": -25000}, seq=3),
        _c_rec(1, {"2": 100000, "4": 5000, "9": -25000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res_ok = parse_fire_text("\r\n".join(clean_lines) + "\r\n", strict_tin=True)
    res_ok.payer_groups[0].payees[0].amounts_cents["4"] = -5000
    pf = run_preflight_checks(res_ok, target_tax_year="2026", mask_tins=False)
    assert pf.ready_to_file is False
    assert any(e.code == "negative_amount" and "4" in e.field for e in pf.errors)

    # iris_csv_to_fire & iris_xml_to_fire reject negative Code 4 on 1099-B
    csv_bad = (
        "Tax Year,Form Type,Corrected,Payer TIN Type,Payer TIN,Payer Business or Entity Name Line 1,"
        "Payer Address,Payer City,Payer State,Payer ZIP Code,"
        "Recipient TIN Type,Recipient TIN,Recipient First Name,Recipient Last Name,"
        "Recipient Address,Recipient City,Recipient State,Recipient ZIP Code,"
        "Account Number,Box 1d Proceeds,Box 4 Federal Income Tax Withheld\n"
        "2026,1099-B,N,EIN,123456780,APEX BROKERAGE LLC,100 Main St,Boston,MA,02108,"
        "SSN,234567891,DAVID,CHEN,50 Oak St,Boston,MA,02108,ACC-1,1000.00,-50.00\n"
    )
    with pytest.raises(IrisExchangeError) as exc_csv:
        iris_csv_to_fire(csv_bad, transmitter_tin="123456781", strict_tin=True)
    assert exc_csv.value.code == "negative_amount"

    xml_text, _ = render_iris_xml(parse_fire_text("\r\n".join(clean_lines) + "\r\n", strict_tin=True))
    xml_bad = xml_text.replace('>50.00</Amount>', '>-50.00</Amount>')
    with pytest.raises(IrisExchangeError) as exc_xml:
        iris_xml_to_fire(xml_bad, strict_tin=True)
    assert exc_xml.value.code == "negative_amount"


# ---------------------------------------------------------------------------
# 4. Cent Overflow Error, M2 Trial Redaction, and M6 Firm Default Seats == 5
# ---------------------------------------------------------------------------


def test_cent_amount_overflow_raises_iris_exchange_error():
    csv_overflow = (
        "Tax Year,Form Type,Corrected,Payer TIN Type,Payer TIN,Payer Business or Entity Name Line 1,"
        "Payer Address,Payer City,Payer State,Payer ZIP Code,"
        "Recipient TIN Type,Recipient TIN,Recipient First Name,Recipient Last Name,"
        "Recipient Address,Recipient City,Recipient State,Recipient ZIP Code,"
        "Account Number,Box 1 Nonemployee Compensation\n"
        "2026,1099-NEC,N,EIN,123456780,BIG PAYER LLC,100 Main St,Boston,MA,02108,"
        "SSN,234567891,ALICE,JONES,50 Oak St,Boston,MA,02108,ACC-1,99999999999.99\n"
    )
    with pytest.raises(IrisExchangeError) as exc:
        iris_csv_to_fire(csv_overflow, transmitter_tin="123456781", strict_tin=True)
    assert exc.value.code == "amount_overflow"


def test_m2_redaction_duplicate_t_records_short_tins_errors_and_zip4_preservation():
    # (a) <=4-digit malformed TINs masked completely (never exposing digits!)
    assert mask_tin("1234", "2") == "***-**-****"
    assert mask_tin("98", "1") == "***-**-****"
    assert "1234" not in mask_tin("1234", "2")

    # (b) Duplicate T-records: first T-record's invalid TIN must STILL be collected & redacted
    lines = [
        _t_rec("2026", 1, tin="071112222", seq=1),  # invalid EIN prefix 07, overwritten by T #2
        _t_rec("2026", 1, tin="123456781", seq=2),
        _a_rec("2026", "123456780", "NE", "1", "TEST PAYER LLC", seq=3),
        _b_rec("2026", "2", "1234     ", "SHORT TIN PAYEE", {"1": 100000}, seq=4, zip_code="021081234"),
        _c_rec(1, {"1": 100000}, seq=5),
        _f_rec(1, 1, seq=6),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    # Add a non-TIN diagnostic mentioning a 9-digit ZIP+4 and an 8-digit sequence number
    res.warnings.append(
        ValidationIssue(
            line=4,
            record_type="B",
            code="zip_diag",
            message="Domestic Payee ZIP '021081234' sequence number 00000004 verified.",
            severity="warning",
        )
    )
    rep = res.to_reconciliation_dict(mask_tins=True)
    rep_json = json.dumps(rep)
    assert "071112222" not in rep_json
    assert "'1234'" not in rep_json
    assert "***-**-****" in rep_json
    # ZIP+4 and sequence number in non-TIN diagnostic must NOT be corrupted!
    assert "021081234" in rep_json
    assert "00000004" in rep_json

    # (c) Direct redact_tins_in_text preserves ZIP+4 / sequence numbers in non-TIN diagnostics
    non_tin = redact_tins_in_text("Domestic Payee ZIP '021081234' sequence 00000012")
    assert non_tin == "Domestic Payee ZIP '021081234' sequence 00000012"

    # (d) IrisExchangeError masks raw TINs automatically
    with pytest.raises(IrisExchangeError) as exc_tin:
        iris_csv_to_fire(
            "Tax Year,Form Type,Payer TIN,Payer Business or Entity Name Line 1,Recipient TIN Type,Recipient TIN,Recipient First Name,Recipient Last Name,Box 1 Nonemployee Compensation\n"
            "2026,1099-NEC,123456780,TEST LLC,SSN,666123456,ALICE,JONES,100.00\n",
            transmitter_tin="123456781",
            strict_tin=True,
        )
    assert "666123456" not in exc_tin.value.message
    assert "666123456" not in str(exc_tin.value)


def test_tk_launcher_has_open_in_browser_and_quit_button(monkeypatch: pytest.MonkeyPatch):
    created_buttons: list[tuple[str, object]] = []
    shutdown_called = threading.Event()

    class FakeWidget:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs
            if "text" in kwargs and "command" in kwargs:
                created_buttons.append((kwargs["text"], kwargs["command"]))

        def pack(self, *args, **kwargs):
            return self

    class FakeRoot:
        def __init__(self):
            self.destroyed = False
            self.protocols: dict[str, object] = {}

        def title(self, *_a): pass
        def configure(self, **_kw): pass
        def geometry(self, *_a): pass
        def resizable(self, *_a): pass
        def protocol(self, name, fn): self.protocols[name] = fn
        def destroy(self): self.destroyed = True

        def mainloop(self):
            # Simulate user clicking "Quit VergeDocs 1099"
            for label, cmd in created_buttons:
                if "Quit" in label and callable(cmd):
                    cmd()
                    break

    fake_tk = mock.MagicMock()
    fake_tk.Tk = FakeRoot
    fake_tk.Label = FakeWidget
    fake_tk.Frame = FakeWidget
    fake_tk.Button = FakeWidget

    fake_server = mock.MagicMock()
    fake_server.shutdown.side_effect = lambda: shutdown_called.set()

    monkeypatch.setitem(sys.modules, "tkinter", fake_tk)
    app_gui.launch_tk_launcher("http://127.0.0.1:54321/", fake_server)
    labels = [lbl for lbl, _ in created_buttons]
    assert "Open in Browser" in labels
    assert "Quit VergeDocs 1099" in labels
    assert shutdown_called.wait(timeout=2.0)


def test_m6_firm_default_seats_matches_catalog_5():
    priv_pem, pub_pem = generate_keypair()
    firm_token = issue_license(priv_pem, org="Five Seat CPA LLC", tier="firm")
    status = verify_license(firm_token, public_key_input=pub_pem)
    assert status.tier == "firm"
    assert status.seats == 5
    assert status.batch_enabled is True
