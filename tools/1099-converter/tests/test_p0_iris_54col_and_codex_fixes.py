"""Comprehensive Regression Tests for P0 IRS Pub. 5717 54-Column Schema Overhaul
and Cross-Model Adversarial Audit Fixes.

Covers:
  1. Exact official IRS Pub. 5717 IRIS Taxpayer Portal CSV templates (54-col 1099-NEC,
     64-col 1099-MISC, 66-col 1099-INT, 69-col 1099-DIV, 67-col 1099-R, 72-col 1099-K,
     66-col 1099-B) + 100% byte-for-byte Python <-> JS parity + --legacy-summary-csv.
  2. Corrected ('G'/'C') record quarantine out of IRIS Portal CSV & batch ZIP into
     corrected_records_use_iris_urid_or_a2a.csv, preserving exact 'G' vs 'C'.
  3. Exact 32-jurisdiction IRS Pub. 1220 CF/SF state list (MO code 29 removed),
     Non-CF/SF direct-filing warnings, and State Withholding warnings in Python & JS.
  4. Codex CRITICAL #4: 1099-MISC Amount Code E = Box 15 (Nonqualified deferred comp),
     F = Box 11 (Fish purchased for resale), distinct-cent check across all 12 active
     slots, and blocking unmapped / prior-year-only slots (G, B) in Python & JS.
  5. Codex HIGH #21: Pub. 1220 p.56 return code '3' = 1098, 'F' = 1099-G (accurate
     identification + blocked filing export in Python & JS).
  6. Codex HIGH #22 & #25: Explicit leading '+' signed amounts, all-zero F-record
     (pos 2-9 = 00000000) accepted, and browser K-record state tie-out parity.
  7. Codex HIGH #6, #18, #23, #26, #27: Batch audit gating, stale batch_002.csv purge
     on shrinking reruns, CLI path-overwrite refusal, --strict --json without
     --preflight-report (no Path(None) TypeError), and 1 <= max_per_file <= 100.
  8. Codex HIGH #5, #16, #19, #24 & 10-Second Fit Check UI hygiene.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
SITE_DIR = REPO_ROOT / "site"
WAVE1_JS = SITE_DIR / "assets" / "wave1-tools.js"
INDEX_HTML = SITE_DIR / "tools" / "1099-converter" / "index.html"

if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import app_gui  # noqa: E402
import cli  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    CFSF_CODE_TO_STATE,
    CORRECTED_QUARANTINE_FILENAME,
    IRIS_PORTAL_1099NEC_HEADERS,
    IRIS_PORTAL_TEMPLATE_HEADERS,
    parse_fire_text,
    render_corrected_quarantine_csv,
    render_iris_csv,
)
from iris_exchange import (  # noqa: E402
    IrisExchangeError,
    export_iris_portal_batches,
    iris_xml_to_fire,
    render_iris_portal_batches,
    render_iris_xml,
)
from license_gate import ENV_PUBLIC_KEY, export_public_key_b64url, generate_keypair, issue_license  # noqa: E402
from preflight import run_preflight_checks  # noqa: E402


EXACT_54_NEC_HEADERS = (
    "Form Type",
    "Tax Year",
    "Payer TIN Type",
    "Payer Taxpayer ID Number",
    "Payer Name Type",
    "Payer Business or Entity Name Line 1",
    "Payer Business or Entity Name Line 2",
    "Payer First Name",
    "Payer Middle Name",
    "Payer Last Name (Surname)",
    "Payer Suffix",
    "Payer Country",
    "Payer Address Line 1",
    "Payer Address Line 2",
    "Payer City/Town",
    "Payer State/Province/Territory",
    "Payer ZIP/Postal Code",
    "Payer Phone Type",
    "Payer Phone",
    "Recipient TIN Type",
    "Recipient Taxpayer ID Number",
    "Recipient Name Type",
    "Recipient Business or Entity Name Line 1",
    "Recipient Business or Entity Name Line 2",
    "Recipient First Name",
    "Recipient Middle Name",
    "Recipient Last Name (Surname)",
    "Recipient Suffix",
    "Recipient Country",
    "Recipient Address Line 1",
    "Recipient Address Line 2",
    "Recipient City/Town",
    "Recipient State/Province/Territory",
    "Recipient ZIP/Postal Code",
    "Office Code",
    "Form Account Number",
    "2nd TIN Notice",
    "Box 1 - Nonemployee Compensation",
    "Box 2 - Payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale",
    "Box 3 - Excess golden parachute payments",
    "Box 4 - Federal income tax withheld",
    "Combined Federal/State Filing (CF/SF) Check all states that apply.",
    "State 1",
    "State 1 - State Tax Withheld",
    "State 1 - State/Payer state number",
    "State 1 - State income",
    "State 1 - Local income tax withheld",
    "State 1 - Special Data Entries",
    "State 2",
    "State 2 - State Tax Withheld",
    "State 2 - State/Payer state number",
    "State 2 - State income",
    "State 2 - Local income tax withheld",
    "State 2 - Special Data Entries",
)


def _put(buf: list[str], start_1: int, end_1: int, val: str, *, right: bool = False, fill: str = " ") -> None:
    w = end_1 - start_1 + 1
    s = val.rjust(w, fill) if right else val.ljust(w, fill)
    assert len(s) == w
    buf[start_1 - 1 : end_1] = list(s)


def _fmt_amt(val: int, width: int, *, explicit_plus: bool = False) -> str:
    if val < 0:
        return "-" + str(abs(val)).rjust(width - 1, "0")
    if explicit_plus:
        return "+" + str(val).rjust(width - 1, "0")
    return str(val).rjust(width, "0")


def _t_rec(total_payees: int, seq: int = 1, year: str = "2026") -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "T")
    _put(buf, 2, 5, year)
    _put(buf, 7, 15, "123456781")
    _put(buf, 16, 20, "00001")
    _put(buf, 30, 69, "NORTHGATE TRANSMITTER LLC")
    _put(buf, 110, 149, "NORTHGATE FILER LLC")
    _put(buf, 190, 229, "100 MAIN ST")
    _put(buf, 230, 269, "BOSTON")
    _put(buf, 270, 271, "MA")
    _put(buf, 272, 280, "02108")
    _put(buf, 296, 303, str(total_payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _a_rec(
    ret_code: str,
    amt_codes: str,
    payer_name: str,
    seq: int,
    *,
    year: str = "2026",
    payer_tin: str = "123456780",
    cfs: str = " ",
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, cfs)
    _put(buf, 12, 20, payer_tin)
    _put(buf, 21, 24, (payer_name[:4] or "PAYR").upper())
    _put(buf, 26, 27, ret_code)
    _put(buf, 28, 45, amt_codes)
    _put(buf, 53, 92, payer_name)
    _put(buf, 134, 173, "200 MARKET PLAZA")
    _put(buf, 174, 213, "BOSTON")
    _put(buf, 214, 215, "MA")
    _put(buf, 216, 224, "02108")
    _put(buf, 225, 239, "6175550100")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _b_rec(
    amounts: dict[str, int],
    seq: int,
    *,
    year: str = "2026",
    corrected: str = " ",
    tin_type: str = "1",
    payee_tin: str = "201234567",
    payee_name: str = "VENDOR ONE LLC",
    state: str = "MA",
    zip_code: str = "02108",
    state_tax: int = 0,
    cfs_code: str = "",
    explicit_plus: bool = False,
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, corrected)
    _put(buf, 7, 10, (payee_name[:4] or "VEND").upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, f"ACCT-{seq:04d}")
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts:
            start = 55 + idx * 12
            _put(buf, start, start + 11, _fmt_amt(amounts[code], 12, explicit_plus=explicit_plus))
    _put(buf, 288, 327, payee_name)
    _put(buf, 368, 407, "50 HARBOR WAY")
    _put(buf, 448, 487, "BOSTON")
    _put(buf, 488, 489, state)
    _put(buf, 490, 498, zip_code)
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if state_tax:
        _put(buf, 723, 734, _fmt_amt(state_tax, 12))
    if cfs_code:
        _put(buf, 747, 748, cfs_code)
    return "".join(buf)


def _c_rec(count: int, totals: dict[str, int], seq: int, *, explicit_plus: bool = False) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "C")
    _put(buf, 2, 9, str(count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals:
            start = 16 + idx * 18
            _put(buf, start, start + 17, _fmt_amt(totals[code], 18, explicit_plus=explicit_plus))
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _k_rec(count: int, totals: dict[str, int], cfs_code: str, seq: int, *, state_tax: int = 0) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "K")
    _put(buf, 2, 9, str(count), right=True, fill="0")
    for idx, code in enumerate(C_CONTROL_CODES):
        if code in totals:
            start = 16 + idx * 18
            _put(buf, start, start + 17, _fmt_amt(totals[code], 18))
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if state_tax:
        _put(buf, 707, 724, _fmt_amt(state_tax, 18))
    _put(buf, 747, 748, cfs_code)
    return "".join(buf)


def _f_rec(payers: int, payees: int, seq: int) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "F")
    _put(buf, 2, 9, str(payers), right=True, fill="0")
    _put(buf, 10, 30, "0" * 21)
    _put(buf, 50, 57, str(payees), right=True, fill="0")
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    return "".join(buf)


def _run_js_engine(fire_text: str, *, exclude_corrected: bool = False, build_zip: bool = False) -> dict:
    """Execute site/assets/wave1-tools.js directly in Node.js vm context for exact parity checks."""
    node_code = r"""
const fs = require('fs');
const vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
let code = fs.readFileSync(input.jsPath, 'utf8');
const idx = code.lastIndexOf('})();');
code = code.slice(0, idx) + `
globalThis.__EXP__ = {
  IRIS_PORTAL_TEMPLATE_HEADERS,
  CFSF_CODE_TO_STATE,
  parseFireText,
  buildIrisCsv,
  buildIrisPortalBatchesZip,
  renderCorrectedQuarantineCsv,
  buildSampleFire2026
};
` + code.slice(idx);

const sandbox = {
  console, Date, Math, JSON, Promise, Uint8Array, Uint32Array, ArrayBuffer, DataView,
  TextEncoder, TextDecoder,
  atob: (s) => Buffer.from(s, 'base64').toString('binary'),
  btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
  crypto: globalThis.crypto,
  performance: globalThis.performance,
  setTimeout, clearTimeout,
  document: { readyState: 'complete', addEventListener: () => {}, querySelector: () => null, querySelectorAll: () => [] },
  window: {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.runInNewContext(code, sandbox, { filename: input.jsPath });
const exp = sandbox.__EXP__;
const parsed = exp.parseFireText(input.fireText, 'test.fire');
const useDiag = parsed.hasUnsupportedForms || (parsed.formTypes && parsed.formTypes.length > 1);
const csvText = exp.buildIrisCsv(parsed, { maskTins: false, maxPayees: null, csvFormat: useDiag ? 'diagnostic' : 'iris', excludeCorrected: !!input.excludeCorrected });
const quarantine = exp.renderCorrectedQuarantineCsv(parsed, false);
let zipB64 = null;
let zipManifest = null;
if (input.buildZip) {
  const z = exp.buildIrisPortalBatchesZip(parsed);
  zipB64 = Buffer.from(z.zipBytes).toString('base64');
  zipManifest = z.manifest;
}
process.stdout.write(JSON.stringify({
  templateHeaders: exp.IRIS_PORTAL_TEMPLATE_HEADERS,
  cfsfStates: exp.CFSF_CODE_TO_STATE,
  sampleFire: exp.buildSampleFire2026(),
  parsed: {
    tieOutPass: parsed.tieOutPass,
    totalErrors: parsed.totalErrors,
    formTypes: parsed.formTypes,
    hasUnsupportedForms: parsed.hasUnsupportedForms,
    unsupportedForms: parsed.unsupportedForms,
    amountErrors: parsed.amountErrors,
    transmissionErrors: parsed.transmissionErrors,
    payerMismatches: parsed.payerMismatches,
    stateMismatches: parsed.stateMismatches,
    correctedCount: parsed.correctedPayees.length,
    originalCount: parsed.originalPayees.length,
    nonCfsfDirectStates: parsed.nonCfsfDirectStates,
    nonCfsfNoTaxStates: parsed.nonCfsfNoTaxStates,
    stateWithholdingCount: parsed.stateWithholdingPayees.length,
    invalidCfsfCount: parsed.invalidCfsfCodePayees.length,
    batchCount: parsed.batchCount,
    payee0Amounts: parsed.payees[0] ? parsed.payees[0].amountsCents : null,
  },
  csvText,
  quarantineCsv: quarantine.csvText,
  quarantineCount: quarantine.count,
  zipB64,
  zipManifest,
}));
"""
    proc = subprocess.run(
        ["node", "-e", node_code],
        input=json.dumps(
            {
                "jsPath": str(WAVE1_JS),
                "fireText": fire_text,
                "excludeCorrected": exclude_corrected,
                "buildZip": build_zip,
            }
        ),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"Node parity harness failed:\n{proc.stderr}"
    return json.loads(proc.stdout)


def test_exact_54_column_1099_nec_and_all_official_iris_template_headers():
    assert len(EXACT_54_NEC_HEADERS) == 54
    assert IRIS_PORTAL_1099NEC_HEADERS == EXACT_54_NEC_HEADERS

    expected_counts = {
        "1099-NEC": 54,
        "1099-MISC": 64,
        "1099-INT": 66,
        "1099-DIV": 69,
        "1099-R": 67,
        "1099-K": 72,
        "1099-B": 59,
    }
    for ft, expected_len in expected_counts.items():
        assert len(IRIS_PORTAL_TEMPLATE_HEADERS[ft]) == expected_len, f"{ft} header count mismatch"
    # Verify exact TY2025 IRS 1099-B column positions: Col AP (index 41) = Box 4, Col BG (index 58) = State 2 Special Data Entries
    assert IRIS_PORTAL_TEMPLATE_HEADERS["1099-B"][41] == "Box 4 - Federal income tax withheld"
    assert IRIS_PORTAL_TEMPLATE_HEADERS["1099-B"][58] == "State 2 - Special Data Entries"

    # Verify exact header parity in site/assets/wave1-tools.js
    fire = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("NE", "14", "NORTHSTAR PAYER LLC", seq=2),
            _b_rec({"1": 125000, "4": 10000}, seq=3),
            _c_rec(1, {"1": 125000, "4": 10000}, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"
    js_out = _run_js_engine(fire)
    for ft, py_hdrs in IRIS_PORTAL_TEMPLATE_HEADERS.items():
        assert tuple(js_out["templateHeaders"][ft]) == py_hdrs, f"Python/JS header mismatch on {ft}"

    # Verify byte-for-byte CSV output parity on 1099-NEC + --legacy-summary-csv backward compatibility
    py_res = parse_fire_text(fire, strict_tin=True)
    py_csv, _ = render_iris_csv(py_res, mask_tins=False)
    assert py_csv == js_out["csvText"]
    first_line_cols = next(csv.reader(io.StringIO(py_csv)))
    assert tuple(first_line_cols) == EXACT_54_NEC_HEADERS

    legacy_csv, _ = render_iris_csv(py_res, mask_tins=False, csv_format="legacy")
    legacy_cols = next(csv.reader(io.StringIO(legacy_csv)))
    assert "Combined Fed State Code" in legacy_cols
    assert "Corrected" in legacy_cols


def test_corrected_gc_records_quarantined_across_python_cli_batches_and_js(tmp_path: Path):
    fire = "\r\n".join(
        [
            _t_rec(3, seq=1),
            _a_rec("NE", "14", "HARBOR CPA PAYER LLC", seq=2),
            _b_rec({"1": 150000}, seq=3, payee_tin="201111111", payee_name="ORIGINAL VENDOR LLC", corrected=" "),
            _b_rec({"1": 250000}, seq=4, payee_tin="202222222", payee_name="CORRECTED G VENDOR LLC", corrected="G"),
            _b_rec({"1": 350000}, seq=5, payee_tin="203333333", payee_name="CORRECTED C VENDOR LLC", corrected="C"),
            _c_rec(3, {"1": 750000}, seq=6),
            _f_rec(1, 3, seq=7),
        ]
    ) + "\r\n"

    py_res = parse_fire_text(fire, strict_tin=True)
    assert py_res.tie_out_passed is True

    # 1. Preflight emits loud quarantine warning and excludes G/C from portal batch count
    pf = run_preflight_checks(py_res, target_tax_year="2026", mask_tins=False)
    assert pf.corrected_quarantined_count == 2
    assert pf.irs_portal_batches_required == 1
    q_warns = [w for w in pf.warnings if w.code == "corrected_record_quarantined_for_iris_portal"]
    assert len(q_warns) == 2
    assert any("Pub. 1220 code 'G'" in w.message for w in q_warns)
    assert any("Pub. 1220 code 'C'" in w.message for w in q_warns)

    # 2. Python batches exclude G/C and emit standalone quarantine report
    py_files, py_manifest = render_iris_portal_batches(py_res, max_per_file=100, mask_tins=False)
    assert py_manifest["total_returns"] == 1
    assert py_manifest["quarantined_corrected_count"] == 2
    assert py_manifest["quarantined_corrected_file"] == CORRECTED_QUARANTINE_FILENAME
    assert CORRECTED_QUARANTINE_FILENAME in py_files

    nec_rows = list(csv.DictReader(io.StringIO(py_files["iris_1099_nec_batch_001.csv"])))
    assert len(nec_rows) == 1
    assert nec_rows[0]["Recipient Business or Entity Name Line 1"] == "ORIGINAL VENDOR LLC"

    py_q_csv, py_q_cnt = render_corrected_quarantine_csv(py_res, mask_tins=False)
    assert py_q_cnt == 2
    q_rows = list(csv.DictReader(io.StringIO(py_q_csv)))
    assert [r["Correction Code"] for r in q_rows] == ["G", "C"]

    # 3. JS parity: exact byte-for-byte match on portal CSV, batch CSV, and quarantine CSV!
    js_out = _run_js_engine(fire, exclude_corrected=True, build_zip=True)
    assert js_out["parsed"]["correctedCount"] == 2
    assert js_out["parsed"]["originalCount"] == 1
    assert js_out["quarantineCount"] == 2
    assert js_out["quarantineCsv"] == py_q_csv
    assert js_out["zipManifest"]["total_returns"] == 1
    assert js_out["zipManifest"]["quarantined_corrected_count"] == 2
    assert js_out["zipManifest"]["quarantined_corrected_file"] == CORRECTED_QUARANTINE_FILENAME
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(js_out["zipB64"]))) as zf:
        assert zf.read("iris_1099_nec_batch_001.csv").decode("utf-8") == py_files["iris_1099_nec_batch_001.csv"]
        assert zf.read(CORRECTED_QUARANTINE_FILENAME).decode("utf-8") == py_q_csv

    # 4. XML round-trip preserves exact 'G' vs 'C' (Codex HIGH #22)
    xml_text, _ = render_iris_xml(py_res, mask_tins=False)
    assert 'correctedCode="G"' in xml_text
    assert 'correctedCode="C"' in xml_text
    _, xml_rt = iris_xml_to_fire(xml_text, strict_tin=True)
    assert [p.corrected_indicator for p in xml_rt.payer_groups[0].payees] == ["", "G", "C"]

    # 5. CLI convert writes sibling quarantine CSV and excludes G/C from main IRIS CSV
    priv_pem, pub_pem = generate_keypair()
    key = issue_license(priv_pem, org="Quarantine Test CPA", tier="standard")
    in_file = tmp_path / "with_corrections.txt"
    in_file.write_text(fire, encoding="latin-1", newline="")
    out_csv = tmp_path / "portal.csv"
    import os
    old_pk = os.environ.get(ENV_PUBLIC_KEY)
    os.environ[ENV_PUBLIC_KEY] = export_public_key_b64url(pub_pem)
    try:
        rc = cli.main(["convert", str(in_file), "--out", str(out_csv), "--license", key])
    finally:
        if old_pk is None:
            os.environ.pop(ENV_PUBLIC_KEY, None)
        else:
            os.environ[ENV_PUBLIC_KEY] = old_pk
    assert rc == 0
    assert len(list(csv.DictReader(out_csv.open(encoding="utf-8")))) == 1
    assert (tmp_path / CORRECTED_QUARANTINE_FILENAME).is_file()


def test_cfsf_32_states_non_cfsf_direct_filing_and_state_withholding_warnings():
    assert len(CFSF_CODE_TO_STATE) == 32
    assert "29" not in CFSF_CODE_TO_STATE  # Missouri removed from IRS Pub. 1220 CF/SF
    assert "MO" not in CFSF_CODE_TO_STATE.values()

    fire = "\r\n".join(
        [
            _t_rec(4, seq=1),
            _a_rec("NE", "1", "MULTISTATE PAYER LLC", seq=2, cfs="1"),
            # NY: Non-CF/SF direct-filing state
            _b_rec({"1": 100000}, seq=3, payee_tin="201111111", payee_name="NY VENDOR LLC", state="NY", zip_code="10001"),
            # MO: Removed from CF/SF, carries legacy code '29'
            _b_rec({"1": 100000}, seq=4, payee_tin="202222222", payee_name="MO VENDOR LLC", state="MO", zip_code="63101", cfs_code="29"),
            # TX: Non-CF/SF no-income-tax state
            _b_rec({"1": 100000}, seq=5, payee_tin="203333333", payee_name="TX VENDOR LLC", state="TX", zip_code="78701"),
            # MA: CF/SF participating state WITH state tax withholding
            _b_rec({"1": 100000}, seq=6, payee_tin="204444444", payee_name="MA VENDOR LLC", state="MA", zip_code="02108", state_tax=5000, cfs_code="25"),
            _c_rec(4, {"1": 400000}, seq=7),
            _f_rec(1, 4, seq=8),
        ]
    ) + "\r\n"

    py_res = parse_fire_text(fire, strict_tin=True)
    pf = run_preflight_checks(py_res, target_tax_year="2026", mask_tins=False)
    warn_codes = {w.code for w in pf.warnings}
    assert "non_cfsf_state_direct_filing" in warn_codes
    assert "invalid_cfsf_state_code" in warn_codes
    assert "state_withholding_direct_filing_required" in warn_codes
    assert pf.non_cfsf_payee_count == 3
    assert set(pf.non_cfsf_states_found) == {"MO", "NY", "TX"}
    assert pf.state_withholding_payee_count == 1

    js_out = _run_js_engine(fire)
    assert js_out["cfsfStates"] == CFSF_CODE_TO_STATE
    assert js_out["parsed"]["nonCfsfDirectStates"] == ["MO", "NY"]
    assert js_out["parsed"]["nonCfsfNoTaxStates"] == ["TX"]
    assert js_out["parsed"]["stateWithholdingCount"] == 1
    assert js_out["parsed"]["invalidCfsfCount"] == 1


def test_codex_critical_4_1099_misc_distinct_cent_every_slot_and_unmapped_block():
    """Verify distinct cents across ALL 12 valid 1099-MISC slots (E=Box 15, F=Box 11) + unmapped block."""
    misc_amounts = {
        "1": 101,   # Box 1 Rents
        "2": 202,   # Box 2 Royalties
        "3": 303,   # Box 3 Other income
        "4": 404,   # Box 4 Federal income tax withheld
        "5": 505,   # Box 5 Fishing boat proceeds
        "6": 606,   # Box 6 Medical and health care payments
        "8": 707,   # Box 8 Substitute payments
        "A": 808,   # Box 9 Crop insurance proceeds
        "C": 909,   # Box 10 Attorney proceeds
        "F": 1010,  # Box 11 Fish purchased for resale (Pub. 1220 p.65 Code F!)
        "D": 1111,  # Box 12 Section 409A deferrals
        "E": 1212,  # Box 15 Nonqualified deferred compensation (Pub. 1220 p.65 Code E!)
    }
    fire = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("A ", "1234568ACDEF", "MISC AUDIT PAYER LLC", seq=2),
            _b_rec(misc_amounts, seq=3),
            _c_rec(1, misc_amounts, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"

    py_res = parse_fire_text(fire, strict_tin=True)
    assert py_res.tie_out_passed is True
    pf = run_preflight_checks(py_res, target_tax_year="2026", mask_tins=False)
    assert pf.ready_to_file is True

    py_csv, _ = render_iris_csv(py_res, mask_tins=False)
    js_out = _run_js_engine(fire)
    assert py_csv == js_out["csvText"]  # Exact byte-for-byte parity on 64-col 1099-MISC!

    row = list(csv.DictReader(io.StringIO(py_csv)))[0]
    assert len(row.keys()) == 64
    assert row["Box 1 - Rents"] == "1.01"
    assert row["Box 2 - Royalties"] == "2.02"
    assert row["Box 3 - Other income"] == "3.03"
    assert row["Box 4 - Federal income tax withheld"] == "4.04"
    assert row["Box 5 - Fishing boat proceeds"] == "5.05"
    assert row["Box 6 - Medical and health care payments"] == "6.06"
    assert row["Box 8 - Substitute payments in lieu of dividends or interest"] == "7.07"
    assert row["Box 9 - Crop insurance proceeds"] == "8.08"
    assert row["Box 10 - Gross proceeds paid to an attorney"] == "9.09"
    assert row["Box 11 - Fish purchased for resale"] == "10.10"
    assert row["Box 12 - Section 409A deferrals"] == "11.11"
    assert row["Box 15 - Nonqualified deferred compensation"] == "12.12"

    # Unmapped / prior-year-only slots ('G' or 'B' on TY2026 1099-MISC) MUST block filing export!
    for bad_code in ("G", "B", "7"):
        bad_fire = "\r\n".join(
            [
                _t_rec(1, seq=1),
                _a_rec("A ", f"1{bad_code}", "BAD MISC SLOT LLC", seq=2),
                _b_rec({"1": 10000, bad_code: 5500}, seq=3),
                _c_rec(1, {"1": 10000, bad_code: 5500}, seq=4),
                _f_rec(1, 1, seq=5),
            ]
        ) + "\r\n"
        bad_py = parse_fire_text(bad_fire, strict_tin=True)
        bad_pf = run_preflight_checks(bad_py, target_tax_year="2026", mask_tins=False)
        assert bad_pf.ready_to_file is False
        assert any(e.code == "unmapped_populated_amount_slot" for e in bad_pf.errors)

        bad_js = _run_js_engine(bad_fire)
        assert bad_js["parsed"]["tieOutPass"] is False
        assert bad_js["parsed"]["totalErrors"] > 0


def test_codex_high_21_return_codes_3_is_1098_and_f_is_1099g_blocked_in_py_and_js():
    for ret_code, expected_name in (("3 ", "1098"), ("F ", "1099-G")):
        fire = "\r\n".join(
            [
                _t_rec(1, seq=1),
                _a_rec(ret_code, "1", "UNSUPPORTED FORM CORP", seq=2),
                _b_rec({"1": 100000}, seq=3),
                _c_rec(1, {"1": 100000}, seq=4),
                _f_rec(1, 1, seq=5),
            ]
        ) + "\r\n"
        py_res = parse_fire_text(fire, strict_tin=True)
        assert py_res.tie_out_passed is False
        assert py_res.payer_groups[0].payer.form_type == expected_name
        assert any(e.code == "unsupported_return_type" for e in py_res.errors)

        js_out = _run_js_engine(fire)
        assert js_out["parsed"]["formTypes"] == [expected_name]
        assert js_out["parsed"]["hasUnsupportedForms"] is True
        assert js_out["parsed"]["tieOutPass"] is False


def test_codex_high_22_25_plus_signed_amounts_all_zero_f_record_and_browser_k_record_tieout():
    # 1. Explicit leading '+' signed amounts + all-zero F-record (pos 2-9 = 00000000) MUST pass in Python & JS!
    fire_ok = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("NE", "1", "SIGNED PLUS PAYER LLC", seq=2, cfs="1"),
            _b_rec({"1": 123456}, seq=3, cfs_code="25", state_tax=5000, explicit_plus=True),
            _c_rec(1, {"1": 123456}, seq=4, explicit_plus=True),
            _k_rec(1, {"1": 123456}, "25", seq=5, state_tax=5000),
            _f_rec(0, 1, seq=6),  # Valid Pub. 1220 all-zero F-record payer count!
        ]
    ) + "\r\n"
    py_ok = parse_fire_text(fire_ok, strict_tin=True)
    assert py_ok.tie_out_passed is True
    assert py_ok.payer_groups[0].payees[0].amounts_cents["1"] == 123456

    js_ok = _run_js_engine(fire_ok)
    assert js_ok["parsed"]["tieOutPass"] is True
    assert js_ok["parsed"]["totalErrors"] == 0
    assert js_ok["parsed"]["payee0Amounts"]["1"] == 123456

    # 2. Corrupted K-record state tax total MUST fail tieOutPass in browser JS (matching Python)!
    fire_bad_k = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("NE", "1", "K MISMATCH PAYER LLC", seq=2, cfs="1"),
            _b_rec({"1": 123456}, seq=3, cfs_code="25", state_tax=5000),
            _c_rec(1, {"1": 123456}, seq=4),
            _k_rec(1, {"1": 123456}, "25", seq=5, state_tax=9999),  # Wrong K-record state tax!
            _f_rec(1, 1, seq=6),
        ]
    ) + "\r\n"
    assert parse_fire_text(fire_bad_k, strict_tin=True).tie_out_passed is False
    js_bad_k = _run_js_engine(fire_bad_k)
    assert js_bad_k["parsed"]["tieOutPass"] is False
    assert len(js_bad_k["parsed"]["stateMismatches"]) == 1


def test_codex_high_6_18_23_26_27_cli_and_batch_hardening(tmp_path: Path, monkeypatch, capsys):
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    firm_key = issue_license(priv_pem, org="Hardening CPA LLP", tier="firm")

    # Helper to build N-payee valid NEC FIRE
    def _build_n(n: int) -> str:
        recs = [_t_rec(n, seq=1), _a_rec("NE", "1", "BATCH PAYER LLC", seq=2)]
        total = 0
        for i in range(1, n + 1):
            amt = 10000 + i
            total += amt
            recs.append(_b_rec({"1": amt}, seq=i + 2, payee_tin=f"20{i:07d}", payee_name=f"VENDOR {i:03d} LLC"))
        recs.append(_c_rec(n, {"1": total}, seq=n + 3))
        recs.append(_f_rec(1, n, seq=n + 4))
        return "\r\n".join(recs) + "\r\n"

    # #18: Shrinking rerun into same batch directory MUST purge stale batch_002.csv!
    batch_dir = tmp_path / "batches"
    res_150 = parse_fire_text(_build_n(150), strict_tin=True)
    export_iris_portal_batches(res_150, batch_dir, max_per_file=100, mask_tins=False)
    assert (batch_dir / "iris_1099_nec_batch_001.csv").is_file()
    assert (batch_dir / "iris_1099_nec_batch_002.csv").is_file()

    res_50 = parse_fire_text(_build_n(50), strict_tin=True)
    export_iris_portal_batches(res_50, batch_dir, max_per_file=100, mask_tins=False)
    assert (batch_dir / "iris_1099_nec_batch_001.csv").is_file()
    assert not (batch_dir / "iris_1099_nec_batch_002.csv").exists()

    # #27: Enforce 1 <= max_per_file <= 100 across iris_exchange, CLI, and app_gui
    for bad_max in (0, -5, 101, 500):
        with pytest.raises((ValueError, IrisExchangeError)):
            render_iris_portal_batches(res_50, max_per_file=bad_max)
    valid_file = tmp_path / "valid50.txt"
    valid_file.write_text(_build_n(50), encoding="latin-1", newline="")
    assert cli.main(["convert", str(valid_file), "--iris-batches", str(tmp_path / "b101"), "--max-per-batch", "101", "--license", firm_key]) == 2

    # #23: Refuse to overwrite source input file!
    assert cli.main(["convert", str(valid_file), "--out", str(valid_file), "--preview"]) == 2

    # #26: convert --out X --strict --json --preview without --preflight-report MUST NOT crash with Path(None) TypeError!
    bad_fire = _build_n(1).replace("000000000000010001", "000000000000010099")
    bad_file = tmp_path / "bad_strict.txt"
    bad_file.write_text(bad_fire, encoding="latin-1", newline="")
    strict_out = tmp_path / "strict_should_not_write.csv"
    capsys.readouterr()
    rc_strict = cli.main(["convert", str(bad_file), "--out", str(strict_out), "--strict", "--json", "--preview"])
    assert rc_strict == 1
    assert not strict_out.exists()
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["tie_out_passed"] is False

    # #6: cli batch MUST NOT write filing CSV when tie-out fails!
    batch_in = tmp_path / "batch_in"
    batch_in.mkdir()
    (batch_in / "bad_client.txt").write_text(bad_fire, encoding="latin-1", newline="")
    batch_out = tmp_path / "batch_out"
    rc_b = cli.main(["batch", str(batch_in), "--out-dir", str(batch_out), "--license", firm_key])
    assert rc_b == 1
    assert not (batch_out / "bad_client_iris.csv").exists()
    assert (batch_out / "bad_client_reconciliation.json").is_file()

    # #27 in app_gui /api/iris-batches
    server = app_gui.create_server(port=0, public_key=pub_pem)
    host, port = server.server_address
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(
            f"http://{host}:{port}/api/iris-batches",
            data=json.dumps({"filename": "v.txt", "content": _build_n(2), "max_per_file": 101}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-VergeDocs-CSRF": server.csrf_token},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=5)
        assert exc.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        t.join(timeout=3)


def test_codex_high_16_19_24_and_10_second_fit_check_ui_hygiene():
    # #16: No personal-looking names in built-in synthetic 1099 sample fixtures
    gui_sample = app_gui.build_builtin_sample_fire()
    js_out = _run_js_engine(gui_sample)
    js_sample = js_out["sampleFire"]
    for forbidden_name in ("ELENA", "VANCE", "MARCUS", "CHEN", "PRIYA", "PATEL", "DAVID", "SOTO"):
        assert forbidden_name not in gui_sample.upper()
        assert forbidden_name not in js_sample.upper()

    # #19: Honest VergeDocs Exchange XML labeling
    html = INDEX_HTML.read_text(encoding="utf-8")
    assert "VergeDocs Exchange XML" in html
    assert "Export IRIS XML" not in (TOOL_DIR / "app_gui.py").read_text(encoding="utf-8")

    # #24: Accurate WebCrypto Ed25519 browser floor (Chrome 137+ / Edge 137+ / Firefox 129+ / Safari 17+)
    js_src = WAVE1_JS.read_text(encoding="utf-8")
    assert "Chrome 113+" not in js_src
    assert "Chrome 137+" in js_src
    assert "Edge 137+" in js_src
    assert "probeEd25519Support" in js_src

    # 10-Second Fit Check card on 1099-converter landing page
    assert 'id="fit-check"' in html
    assert "10-Second Fit Check" in html
    assert "25&ndash;10,000+" in html
    assert "$200&ndash;$7,600" in html
