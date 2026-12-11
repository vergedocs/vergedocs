"""Cycle-3 Final Surgical Polish Regression Tests for VergeDocs 1099 Converter & Wave-1 JS Validator.

Covers:
  - HIGH 1: Exact IRS Pub. 1220 per-form B-record 1-based FATCA indicator positions
            (1099-MISC: 548, 1099-DIV: 587, 1099-INT: 600, 1099-B: 619) on read & write
  - HIGH 2: Form 1099-R Amount Code '9' = Box 9b Total Employee Contributions & CSV box mapping
  - MEDIUM 6: Form 1099-K Filer Type Indicator (pos 547) & Payment Type Indicator (pos 548)
              preserved in render_iris_csv, _render_single_form_batch_csv, and iris_csv_to_fire
  - HIGH H2 / MEDIUM M2 / LOW L9: app_gui.py server-side MSIX Store Mode rendering (zero FOUC,
              strips license chrome & external web link), per-request CSP script nonce (no unsafe-inline),
              frame-ancestors 'none', GET Origin validation (403 on foreign/null), query string route
              stripping, and clean 403 on malformed Origin ports (:99999 / :abc)
  - HIGH 4: site/assets/wave1-tools.js illegal negative/invalid B & C amounts fail tieOutPass &
            increment totalErrors, and T/F record declared count mismatches surface in totalErrors
"""

from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import app_gui  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    FORM_BOX_DEFINITIONS,
    FORM_FATCA_POSITION,
    parse_fire_text,
    render_iris_csv,
)
from iris_exchange import (  # noqa: E402
    _resolve_csv_box_mapping,
    iris_csv_to_fire,
    iris_xml_to_fire,
    render_iris_portal_batches,
    render_iris_xml,
)
from license_gate import ENV_MSIX_STORE  # noqa: E402


def _put(buf: list[str], start_1: int, end_1: int, val: str, *, right: bool = False, fill: str = " ") -> None:
    w = end_1 - start_1 + 1
    s = val.rjust(w, fill) if right else val.ljust(w, fill)
    assert len(s) == w
    buf[start_1 - 1 : end_1] = list(s)


def _fmt_amt(val: int, width: int) -> str:
    return ("-" + str(abs(val)).rjust(width - 1, "0")) if val < 0 else str(val).rjust(width, "0")


def _t_rec(total_payees: int, seq: int = 1) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "T")
    _put(buf, 2, 5, "2026")
    _put(buf, 7, 15, "123456781")
    _put(buf, 16, 20, "00001")
    _put(buf, 30, 69, "VERGEDOCS TRANSMITTER")
    _put(buf, 110, 149, "VERGEDOCS FILER")
    _put(buf, 190, 229, "100 MAIN ST")
    _put(buf, 230, 269, "BOSTON")
    _put(buf, 270, 271, "MA")
    _put(buf, 272, 280, "02108")
    _put(buf, 296, 303, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _a_rec(ret_code: str, amt_codes: str, payer_name: str, seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, "2026")
    _put(buf, 12, 20, "123456780")
    _put(buf, 21, 24, payer_name[:4].upper())
    _put(buf, 26, 27, ret_code)
    _put(buf, 28, 45, amt_codes)
    _put(buf, 53, 92, payer_name)
    _put(buf, 134, 173, "200 MARKET PLAZA")
    _put(buf, 174, 213, "HOBOKEN")
    _put(buf, 214, 215, "NJ")
    _put(buf, 216, 224, "07030")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _b_rec(
    amounts: dict[str, int],
    seq: int,
    *,
    payee_name: str = "ALICE JOHNSON",
    payee_tin: str = "234567891",
    tin_type: str = "2",
    extra_pos: dict[int, str] | None = None,
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, "2026")
    _put(buf, 7, 10, payee_name[:4].upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, f"ACCT-{seq:03d}")
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts:
            start = 55 + idx * 12
            _put(buf, start, start + 11, _fmt_amt(amounts[code], 12))
    _put(buf, 288, 327, payee_name)
    _put(buf, 368, 407, "50 HARBOR WAY")
    _put(buf, 448, 487, "BOSTON")
    _put(buf, 488, 489, "MA")
    _put(buf, 490, 498, "02108")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    for pos1, val in (extra_pos or {}).items():
        _put(buf, pos1, pos1 + len(val) - 1, val)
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
# 1. Exact IRS Pub. 1220 Per-Form FATCA Byte Positions (Read & Write)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "form_type,ret_code,amt_code,fatca_pos",
    [
        ("1099-MISC", "A ", "1", 548),
        ("1099-DIV", "1 ", "1", 587),
        ("1099-INT", "6 ", "1", 600),
        ("1099-B", "B ", "2", 619),
    ],
)
def test_fatca_per_form_exact_byte_positions_read_and_write(
    form_type: str, ret_code: str, amt_code: str, fatca_pos: int
):
    assert FORM_FATCA_POSITION[form_type] == fatca_pos

    # (a) Reading at exact per-form position succeeds; pos 548 on DIV/INT/B is NOT read as FATCA
    if fatca_pos != 548:
        decoy_lines = [
            _t_rec(1, seq=1),
            _a_rec(ret_code, amt_code, "FATCA DECOY CORP", seq=2),
            _b_rec({amt_code: 100000}, seq=3, extra_pos={548: "1"}),
            _c_rec(1, {amt_code: 100000}, seq=4),
            _f_rec(1, 1, seq=5),
        ]
        decoy_res = parse_fire_text("\r\n".join(decoy_lines) + "\r\n", strict_tin=True)
        assert decoy_res.tie_out_passed is True
        assert decoy_res.payer_groups[0].payees[0].fatca_indicator == ""

    real_lines = [
        _t_rec(1, seq=1),
        _a_rec(ret_code, amt_code, "FATCA EXACT CORP", seq=2),
        _b_rec({amt_code: 100000}, seq=3, extra_pos={fatca_pos: "1"}),
        _c_rec(1, {amt_code: 100000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res = parse_fire_text("\r\n".join(real_lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True
    assert res.payer_groups[0].payees[0].fatca_indicator == "1"

    # (b) CSV -> FIRE round-trip writes '1' at exact per-form byte offset and leaves 548 blank for DIV/INT/B
    csv_text, _ = render_iris_csv(res, mask_tins=False)
    fire_from_csv, rt_csv = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    assert rt_csv.tie_out_passed is True
    assert rt_csv.payer_groups[0].payees[0].fatca_indicator == "1"
    b_line_csv = [ln for ln in fire_from_csv.splitlines() if ln.startswith("B")][0]
    assert b_line_csv[fatca_pos - 1] == "1"
    if fatca_pos != 548:
        assert b_line_csv[548 - 1] == " "

    # (c) XML -> FIRE round-trip writes '1' at exact per-form byte offset and leaves 548 blank for DIV/INT/B
    xml_text, _ = render_iris_xml(res, mask_tins=False)
    fire_from_xml, rt_xml = iris_xml_to_fire(xml_text, strict_tin=True)
    assert rt_xml.tie_out_passed is True
    assert rt_xml.payer_groups[0].payees[0].fatca_indicator == "1"
    b_line_xml = [ln for ln in fire_from_xml.splitlines() if ln.startswith("B")][0]
    assert b_line_xml[fatca_pos - 1] == "1"
    if fatca_pos != 548:
        assert b_line_xml[548 - 1] == " "


# ---------------------------------------------------------------------------
# 2. Form 1099-R Amount Code '9' = Box 9b Total Employee Contributions
# ---------------------------------------------------------------------------


def test_1099r_amount_code_9_is_box_9b_and_roundtrips():
    hdr, lbl = FORM_BOX_DEFINITIONS["1099-R"]["9"]
    assert hdr == "Box 9b - Total employee contributions"
    assert lbl == "Box 9b (Total Employee Contributions)"

    mapped = _resolve_csv_box_mapping("1099-R", ["Tax Year", "Box 9b - Total employee contributions"])
    assert mapped["Box 9b - Total employee contributions"] == "9"

    lines = [
        _t_rec(1, seq=1),
        _a_rec("9 ", "19", "RETIREMENT TRUST INC", seq=2),
        _b_rec({"1": 250000, "9": 45000}, seq=3, extra_pos={545: "7"}),
        _c_rec(1, {"1": 250000, "9": 45000}, seq=4),
        _f_rec(1, 1, seq=5),
    ]
    res = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res.tie_out_passed is True
    csv_text, _ = render_iris_csv(res, mask_tins=False)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["Box 9b - Total employee contributions"] == "450.00"

    _, rt = iris_csv_to_fire(csv_text, transmitter_tin="123456781", strict_tin=True)
    assert rt.tie_out_passed is True
    assert rt.payer_groups[0].payees[0].amounts_cents["9"] == 45000


# ---------------------------------------------------------------------------
# 3. Form 1099-K Filer Type & Payment Type Indicators in CSV & Portal Batches
# ---------------------------------------------------------------------------


def test_1099k_filer_and_payment_type_indicators_roundtrip_csv_and_batches():
    lines = [
        _t_rec(2, seq=1),
        _a_rec("MC", "1", "CARD NETWORK INC", seq=2),
        _b_rec({"1": 800000}, seq=3, payee_name="ALPHA CAFE LLC", payee_tin="345678901", tin_type="1", extra_pos={547: "2", 548: "1"}),
        _c_rec(1, {"1": 800000}, seq=4),
        _a_rec("NE", "1", "CONSULTING PAYER LLC", seq=5),
        _b_rec({"1": 120000}, seq=6, payee_name="BOB BUILDER", payee_tin="234567892", tin_type="2", extra_pos={547: "1"}),
        _c_rec(1, {"1": 120000}, seq=7),
        _f_rec(2, 2, seq=8),
    ]
    res_mixed = parse_fire_text("\r\n".join(lines) + "\r\n", strict_tin=True)
    assert res_mixed.tie_out_passed is True

    # (a) Mixed-form single-file IRS Portal CSV MUST be refused (Codex #3); diagnostic CSV preserves 1099-K indicators
    with pytest.raises(ValueError, match="Mixed form types"):
        render_iris_csv(res_mixed, mask_tins=False)
    csv_mixed, _ = render_iris_csv(res_mixed, mask_tins=False, csv_format="diagnostic")
    rows_mixed = list(csv.DictReader(io.StringIO(csv_mixed)))
    assert rows_mixed[0]["Check to indicate if FILER is a (an)"] == "E"
    assert rows_mixed[0]["Check to indicate transactions reported are"] == "P"
    assert rows_mixed[1]["Check to indicate if FILER is a (an)"] == ""
    assert rows_mixed[1]["Check to indicate transactions reported are"] == ""
    assert rows_mixed[1]["Direct Sales Indicator"] == "Y"

    _, rt_mixed = iris_csv_to_fire(csv_mixed, transmitter_tin="123456781", strict_tin=True)
    assert rt_mixed.tie_out_passed is True
    assert rt_mixed.payer_groups[0].payees[0].filer_type_indicator == "2"
    assert rt_mixed.payer_groups[0].payees[0].payment_type_indicator == "1"

    # (b) Single-form 1099-K portal batch CSV preserves Filer/Payment indicators and round-trips
    csv_files, manifest = render_iris_portal_batches(res_mixed, mask_tins=False)
    k_batch_csv = csv_files[manifest["forms"]["1099-K"]["files"][0]]
    k_rows = list(csv.DictReader(io.StringIO(k_batch_csv)))
    assert len(k_rows[0].keys()) == 72
    assert k_rows[0]["Check to indicate if FILER is a (an)"] == "E"
    assert k_rows[0]["Check to indicate transactions reported are"] == "P"
    fire_k, rt_k = iris_csv_to_fire(k_batch_csv, transmitter_tin="123456781", strict_tin=True)
    assert rt_k.tie_out_passed is True
    b_line_k = [ln for ln in fire_k.splitlines() if ln.startswith("B")][0]
    assert b_line_k[547 - 1] == "2"
    assert b_line_k[548 - 1] == "1"


# ---------------------------------------------------------------------------
# 4. app_gui.py MSIX Server-Side Stripping, Per-Request Nonce CSP, Origin/Query
# ---------------------------------------------------------------------------


def test_app_gui_msix_server_side_render_and_hardened_csp_origin_routing(monkeypatch: pytest.MonkeyPatch):
    # (a) MSIX Store Mode strips license UI & external link server-side and shows #msixStorePill immediately
    monkeypatch.setenv(ENV_MSIX_STORE, "1")
    msix_html = app_gui._render_ui_html(msix_store=True, csrf_token="tok", script_nonce="nonce123")
    assert 'id="licenseToggleBtn"' not in msix_html
    assert 'id="licenseDrawer"' not in msix_html
    assert "vergedocs.com/tools/1099-converter/" not in msix_html
    assert "Free Preview (3 Payees)" not in msix_html
    assert 'id="msixStorePill" class="pill"' in msix_html
    assert '<script nonce="nonce123">' in msix_html

    # (b) Live HTTP server checks: per-request CSP nonce, no unsafe-inline in script-src,
    #     frame-ancestors 'none', GET Origin validation, query stripping, malformed port -> 403
    server = app_gui.create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://{host}:{port}"

    try:
        # 1. Two GET / requests get distinct CSP nonces matching their <script nonce="..."> tags
        nonces: list[str] = []
        for url in (f"{base}/", f"{base}/?v=2026&tab=home", f"{base}/index.html?x=1"):
            with urllib.request.urlopen(url, timeout=5) as resp:
                assert resp.status == 200
                csp = resp.headers.get("Content-Security-Policy", "")
                body = resp.read().decode("utf-8")
                assert "frame-ancestors 'none'" in csp
                m_script = re.search(r"script-src\s+([^;]+)", csp)
                assert m_script is not None
                script_src = m_script.group(1)
                assert "'unsafe-inline'" not in script_src
                m_nonce = re.search(r"'nonce-([^']+)'", script_src)
                assert m_nonce is not None
                nonce_val = m_nonce.group(1)
                assert f'<script nonce="{nonce_val}">' in body
                assert 'id="licenseToggleBtn"' not in body
                assert 'id="licenseDrawer"' not in body
                assert "vergedocs.com/tools/1099-converter/" not in body
                nonces.append(nonce_val)
        assert len(set(nonces)) == len(nonces)

        # 2. GET /api/health?check=1 works with query string stripped
        with urllib.request.urlopen(f"{base}/api/health?check=1", timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["status"] == "ok"

        # 3. Foreign Origin, Origin: null, and malformed ports on GET MUST return 403 (never 200 or 500!)
        for bad_origin in (
            "https://evil.example",
            "null",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:abc",
        ):
            req = urllib.request.Request(
                f"{base}/api/health",
                headers={"Origin": bad_origin},
                method="GET",
            )
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(req, timeout=5)
            assert exc.value.code == 403, f"Expected 403 for Origin={bad_origin!r}, got {exc.value.code}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        monkeypatch.delenv(ENV_MSIX_STORE, raising=False)


# ---------------------------------------------------------------------------
# 5. site/assets/wave1-tools.js FIRE Validator Amount & T/F Count Checks
# ---------------------------------------------------------------------------


def test_wave1_tools_js_amount_errors_and_tf_counts():
    js_path = REPO_ROOT / "site" / "assets" / "wave1-tools.js"
    assert js_path.is_file()

    # Syntax check first
    chk = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr

    # Run parseFireText in a lightweight Node VM sandbox to verify Cycle-3 fixes directly
    runner = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
const instrumented = src.replace(
  "init1099Validator();\n  }",
  "globalThis.__parseFireText = parseFireText; globalThis.__buildSampleFire2026 = buildSampleFire2026; }"
);
const sandbox = {
  console,
  performance: { now: () => 0 },
  document: { querySelector: () => null, addEventListener: () => {} },
  window: {},
  TextDecoder
};
sandbox.globalThis = sandbox;
vm.runInNewContext(instrumented + "\nif (typeof globalThis.__parseFireText !== 'function') { /* locate inside IIFE */ }", sandbox);

// Extract parseFireText directly by exposing it from the IIFE cleanly
const exposed = src.replace(
  /function buildMaskedIrisCsv\([^)]*\)/,
  "globalThis.__parseFireText = parseFireText; globalThis.__buildSampleFire2026 = buildSampleFire2026;\n  $&"
);
const ctx = {
  console,
  performance: { now: () => 0 },
  document: { querySelector: () => null, addEventListener: () => {} },
  window: {},
  TextDecoder
};
ctx.globalThis = ctx;
vm.runInNewContext(exposed, ctx);

const parseFireText = ctx.__parseFireText;
const buildSample = ctx.__buildSampleFire2026;

function makeRec(len, placements) {
  const arr = Array(len).fill(" ");
  for (const [pos1, w, val, pad, right] of placements) {
    let s = String(val);
    const ch = pad || " ";
    s = right ? s.padStart(w, ch) : s.padEnd(w, ch);
    s = s.slice(0, w);
    for (let i = 0; i < w; i++) arr[pos1 - 1 + i] = s[i];
  }
  return arr.join("");
}

// 1. Sample file has 0 amountErrors, 0 transmissionErrors, tieOutPass === true
const sampleParsed = parseFireText(buildSample(), "sample.txt");

// 2. Illegal negative 1099-B Code 4 withholding in BOTH B and C records -> tieOutPass=false, totalErrors>0
const bad1099B = [
  makeRec(750, [[1,1,"T"],[2,4,"2026"],[7,9,"123456781"],[296,8,"1","0",true]]),
  makeRec(750, [[1,1,"A"],[2,4,"2026"],[12,9,"123456780"],[26,2,"B "],[53,40,"BROKERAGE LLC"]]),
  makeRec(750, [[1,1,"B"],[2,4,"2026"],[11,1,"2"],[12,9,"234567891"],[67,12,"000000100000"],[91,12,"-00000005000"],[288,40,"ALICE SMITH"],[488,2,"MA"],[490,9,"02108"]]),
  makeRec(750, [[1,1,"C"],[2,8,"1","0",true],[34,18,"000000000000100000"],[70,18,"-00000000000005000"]]),
  makeRec(750, [[1,1,"F"],[2,8,"1","0",true],[50,8,"1","0",true]])
].join("\n");
const parsedBad1099B = parseFireText(bad1099B, "bad1099b.txt");

// 3. T-record & F-record declared count mismatches -> transmissionErrors & totalErrors & tieOutPass=false
const badTF = [
  makeRec(750, [[1,1,"T"],[2,4,"2026"],[7,9,"123456781"],[296,8,"9","0",true]]),
  makeRec(750, [[1,1,"A"],[2,4,"2026"],[12,9,"123456780"],[26,2,"NE"],[53,40,"PAYER LLC"]]),
  makeRec(750, [[1,1,"B"],[2,4,"2026"],[11,1,"2"],[12,9,"234567891"],[55,12,"000000100000"],[288,40,"ALICE SMITH"],[488,2,"MA"],[490,9,"02108"]]),
  makeRec(750, [[1,1,"C"],[2,8,"1","0",true],[16,18,"000000000000100000"]]),
  makeRec(750, [[1,1,"F"],[2,8,"3","0",true],[50,8,"7","0",true]])
].join("\n");
const parsedBadTF = parseFireText(badTF, "badtf.txt");

console.log(JSON.stringify({
  sample: {
    tieOutPass: sampleParsed.tieOutPass,
    amountErrors: sampleParsed.amountErrors.length,
    transmissionErrors: sampleParsed.transmissionErrors.length
  },
  bad1099B: {
    tieOutPass: parsedBad1099B.tieOutPass,
    amountErrors: parsedBad1099B.amountErrors,
    totalErrors: parsedBad1099B.totalErrors
  },
  badTF: {
    tieOutPass: parsedBadTF.tieOutPass,
    transmissionErrors: parsedBadTF.transmissionErrors,
    totalErrors: parsedBadTF.totalErrors
  }
}));
"""
    proc = subprocess.run(["node", "-e", runner, str(js_path)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)

    assert out["sample"]["tieOutPass"] is True
    assert out["sample"]["amountErrors"] == 0
    assert out["sample"]["transmissionErrors"] == 0

    assert out["bad1099B"]["tieOutPass"] is False
    assert len(out["bad1099B"]["amountErrors"]) >= 2  # both B-record and C-record Code 4 flagged!
    assert out["bad1099B"]["totalErrors"] >= 2

    assert out["badTF"]["tieOutPass"] is False
    assert len(out["badTF"]["transmissionErrors"]) == 3  # T payees + F payers + F payees!
    assert out["badTF"]["totalErrors"] == 3
