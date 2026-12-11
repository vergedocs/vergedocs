"""Pass-3 Adversarial Regression Suite — Annihilates Codex Findings #3, #7, #10, #18, #20, #22, #23, #24, #28, and #31 (1099).

Every test asserts the exact Codex adversarial recheck procedure across Python, CLI,
and site/assets/wave1-tools.js + site/tools/1099-converter/index.html.
"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
from playwright.sync_api import sync_playwright

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
SITE_DIR = REPO_ROOT / "site"
WAVE1_JS = SITE_DIR / "assets" / "wave1-tools.js"
INDEX_HTML = SITE_DIR / "tools" / "1099-converter" / "index.html"

if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import cli  # noqa: E402
import license_gate  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    CORRECTED_QUARANTINE_FILENAME,
    IRIS_PORTAL_1099B_HEADERS,
    IRIS_PORTAL_TEMPLATE_HEADERS,
    detect_field_ambiguities,
    get_iris_portal_headers,
    parse_fire_text,
    render_iris_csv,
)
from iris_exchange import (  # noqa: E402
    IrisExchangeError,
    _put as exchange_put,
    export_iris_portal_batches,
    iris_csv_to_fire,
    iris_xml_to_fire,
    render_iris_portal_batches,
    render_iris_xml,
)
from license_gate import (  # noqa: E402
    ENV_MSIX_STORE,
    ENV_PUBLIC_KEY,
    EXPECTED_MSIX_PACKAGE_FAMILY,
    LicenseError,
    export_public_key_b64url,
    generate_keypair,
    issue_license,
    issue_store_receipt,
    msix_store_status,
    resolve_license_status,
)
from preflight import run_preflight_checks  # noqa: E402


def _put(buf: list[str], start_1: int, end_1: int, val: str, *, right: bool = False, fill: str = " ") -> None:
    w = end_1 - start_1 + 1
    s = val.rjust(w, fill) if right else val.ljust(w, fill)
    assert len(s) == w
    buf[start_1 - 1 : end_1] = list(s)


def _fmt_amt(val: int, width: int) -> str:
    if val < 0:
        return "-" + str(abs(val)).rjust(width - 1, "0")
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
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "A")
    _put(buf, 2, 5, year)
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
    office_code: str = "",
    extra_slices: dict[tuple[int, int], str] | None = None,
) -> str:
    buf = [" "] * 750
    _put(buf, 1, 1, "B")
    _put(buf, 2, 5, year)
    _put(buf, 6, 6, corrected)
    _put(buf, 7, 10, (payee_name[:4] or "VEND").upper())
    _put(buf, 11, 11, tin_type)
    _put(buf, 12, 20, payee_tin)
    _put(buf, 21, 40, f"ACCT-{seq:04d}")
    if office_code:
        _put(buf, 41, 44, office_code)
    for idx, code in enumerate(B_AMOUNT_CODES):
        if code in amounts:
            start = 55 + idx * 12
            _put(buf, start, start + 11, _fmt_amt(amounts[code], 12))
    _put(buf, 288, 327, payee_name)
    _put(buf, 368, 407, "50 HARBOR WAY")
    _put(buf, 448, 487, "BOSTON")
    _put(buf, 488, 489, state)
    _put(buf, 490, 498, zip_code)
    _put(buf, 500, 507, str(seq), right=True, fill="0")
    if extra_slices:
        for (s1, e1), val in extra_slices.items():
            _put(buf, s1, e1, val)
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


def _run_node_eval(js_snippet: str, payload: dict) -> dict:
    harness = f"""
const fs = require('fs');
const vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
let code = fs.readFileSync(input.jsPath, 'utf8');
const idx = code.lastIndexOf('}})();');
code = code.slice(0, idx) + `
globalThis.__EXP__ = {{
  IRIS_PORTAL_TEMPLATE_HEADERS,
  getIrisPortalHeaders,
  parseFireText,
  buildIrisCsv,
  buildIrisPortalBatchesZip,
  detectFieldAmbiguities,
  probeEd25519Support,
  splitPersonName
}};
` + code.slice(idx);
const sandbox = {{
  console, Date, Math, JSON, Promise, Uint8Array, Uint32Array, ArrayBuffer, DataView,
  TextEncoder, TextDecoder,
  atob: (s) => Buffer.from(s, 'base64').toString('binary'),
  btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
  crypto: globalThis.crypto,
  performance: globalThis.performance,
  setTimeout, clearTimeout,
  document: {{ readyState: 'complete', addEventListener: () => {{}}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null }},
  window: {{}},
}};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.runInNewContext(code, sandbox, {{ filename: input.jsPath }});
const exp = sandbox.__EXP__;
(async () => {{
  {js_snippet}
}})().catch((err) => {{ console.error(err && err.stack || err); process.exit(1); }});
"""
    payload_with_path = dict(payload, jsPath=str(WAVE1_JS))
    proc = subprocess.run(
        ["node", "-e", harness],
        input=json.dumps(payload_with_path),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"Node harness failed:\n{proc.stderr}"
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# Finding #3: Official 59-column TY2025 1099-B (A..BG) + Mixed-Form Routing
# ---------------------------------------------------------------------------


def test_codex_3_official_59col_1099b_and_mixed_form_routing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # 1. Exact 59-column TY2025 IRS 1099-B template (A..BG), Col AP (index 41) = Box 4
    assert len(IRIS_PORTAL_1099B_HEADERS) == 59
    assert IRIS_PORTAL_1099B_HEADERS[0] == "Form Type"
    assert IRIS_PORTAL_1099B_HEADERS[38] == "1099-B Form Type"
    assert IRIS_PORTAL_1099B_HEADERS[39] == "CUSIP Number"
    assert IRIS_PORTAL_1099B_HEADERS[40] == "Box 1a - Description of property"
    assert IRIS_PORTAL_1099B_HEADERS[41] == "Box 4 - Federal income tax withheld"  # Column AP!
    assert IRIS_PORTAL_1099B_HEADERS[42] == "Box 8 - Profit or (loss) realized in 2025 on closed contracts"
    assert IRIS_PORTAL_1099B_HEADERS[45] == "Box 11 - Aggregate profit or (loss) on contracts"
    assert IRIS_PORTAL_1099B_HEADERS[58] == "State 2 - Special Data Entries"  # Column BG!
    for forbidden_col in ("Box 1b - Date acquired", "Box 1c - Date sold or disposed", "Box 1d - Proceeds", "Box 13 - Bartering"):
        assert forbidden_col not in IRIS_PORTAL_1099B_HEADERS

    # 2. Mixed 1099-NEC + 1099-MISC FIRE input MUST NOT emit a generic 12-payment-code single-file "portal CSV"
    mixed_fire = "\r\n".join(
        [
            _t_rec(2, seq=1),
            _a_rec("NE", "14", "MIXED PAYER LLC", seq=2),
            _b_rec({"1": 150000, "4": 10000}, seq=3, payee_tin="201111111", payee_name="NEC VENDOR LLC"),
            _c_rec(1, {"1": 150000, "4": 10000}, seq=4),
            _a_rec("A ", "134", "MIXED PAYER LLC", seq=5),
            _b_rec({"1": 250000, "3": 50000, "4": 5000}, seq=6, payee_tin="202222222", payee_name="MISC VENDOR LLC"),
            _c_rec(1, {"1": 250000, "3": 50000, "4": 5000}, seq=7),
            _f_rec(2, 2, seq=8),
        ]
    ) + "\r\n"

    res_mixed = parse_fire_text(mixed_fire, strict_tin=True)
    assert res_mixed.tie_out_passed is True

    with pytest.raises(ValueError, match="Mixed form types"):
        get_iris_portal_headers(["1099-NEC", "1099-MISC"])
    with pytest.raises(ValueError, match="Mixed form types"):
        render_iris_csv(res_mixed, mask_tins=False, csv_format="iris")

    # Portal batches route each form into its own official per-form CSV (54-col NEC, 64-col MISC)
    batch_files, manifest = render_iris_portal_batches(res_mixed, mask_tins=False)
    assert set(batch_files.keys()) == {"iris_1099_nec_batch_001.csv", "iris_1099_misc_batch_001.csv"}
    nec_hdrs = next(csv.reader(io.StringIO(batch_files["iris_1099_nec_batch_001.csv"])))
    misc_hdrs = next(csv.reader(io.StringIO(batch_files["iris_1099_misc_batch_001.csv"])))
    assert len(nec_hdrs) == 54
    assert len(misc_hdrs) == 64
    assert all("Payment Amount Code" not in h for h in nec_hdrs + misc_hdrs)

    # CLI refuses single-file portal CSV on mixed forms (exit 2) without writing file
    mixed_path = tmp_path / "mixed.txt"
    mixed_path.write_text(mixed_fire, encoding="latin-1", newline="")
    bad_out = tmp_path / "mixed_portal.csv"
    assert cli.main(["convert", str(mixed_path), "--out", str(bad_out), "--preview"]) == 2
    assert not bad_out.exists()

    # Exact JS parity on 59-col 1099-B AND mixed-form portal CSV rejection
    js_out = _run_node_eval(
        """
        const parsed = exp.parseFireText(input.mixedFire, 'mixed.txt');
        let mixedError = null;
        try {
          exp.buildIrisCsv(parsed, { maskTins: false, csvFormat: 'iris' });
        } catch (e) {
          mixedError = String(e.message || e);
        }
        const z = exp.buildIrisPortalBatchesZip(parsed);
        process.stdout.write(JSON.stringify({
          bHeaders: exp.IRIS_PORTAL_TEMPLATE_HEADERS['1099-B'],
          mixedError,
          zipBatches: z.manifest.batches.map(b => b.filename)
        }));
        """,
        {"mixedFire": mixed_fire},
    )
    assert tuple(js_out["bHeaders"]) == IRIS_PORTAL_1099B_HEADERS
    assert js_out["mixedError"] is not None and "Mixed form types" in js_out["mixedError"]
    assert set(js_out["zipBatches"]) == {"iris_1099_nec_batch_001.csv", "iris_1099_misc_batch_001.csv"}


# ---------------------------------------------------------------------------
# Finding #7: Lossless 1099-B & 1099-K Nonmonetary Fields in Exchange XML
# ---------------------------------------------------------------------------


def test_codex_7_1099b_and_1099k_nonmonetary_xml_roundtrip():
    # 1099-B with March 21, 2025 sale date + all Pub. 1220 pp.95-97 nonmonetary fields
    b_extra = {
        (545, 545): "1",            # Noncovered security indicator
        (546, 546): "2",            # Long-term gain/loss
        (547, 547): "1",            # Gross proceeds indicator
        (548, 555): "20250321",     # Date sold or disposed = March 21, 2025
        (556, 568): "037833100",    # CUSIP
        (569, 607): "100 SH ACME EQUITY",
        (608, 615): "20240115",     # Date acquired
        (616, 616): "1",            # Loss not allowed indicator
        (617, 617): "D",            # Form 8949 checkbox D
        (618, 618): "1",            # Collectibles indicator
        (619, 619): "1",            # FATCA
        (620, 620): "1",            # QOF indicator
        (663, 722): "BROKER LOT 99",
    }
    fire_b = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("B ", "2345D", "BROKERAGE CLEARING LLC", seq=2),
            _b_rec(
                {"2": 185000, "3": 140000, "4": 12000, "5": 3500, "D": 1500},
                seq=3,
                payee_tin="201234567",
                payee_name="INVESTOR ONE LLC",
                office_code="0042",
                extra_slices=b_extra,
            ),
            _c_rec(1, {"2": 185000, "3": 140000, "4": 12000, "5": 3500, "D": 1500}, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"

    res_b = parse_fire_text(fire_b, strict_tin=True)
    assert res_b.tie_out_passed is True
    xml_b, _ = render_iris_xml(res_b, mask_tins=False)
    assert "<Form1099BDetail>" in xml_b
    assert "<DateSoldOrDisposed>20250321</DateSoldOrDisposed>" in xml_b
    assert "<DateAcquired>20240115</DateAcquired>" in xml_b
    assert "<CUSIPNumber>037833100</CUSIPNumber>" in xml_b
    assert "<Form8949Checkbox>D</Form8949Checkbox>" in xml_b

    _, rt_b = iris_xml_to_fire(xml_b, strict_tin=True)
    assert rt_b.tie_out_passed is True
    pb = rt_b.payer_groups[0].payees[0]
    assert pb.date_sold_or_disposed == "20250321"
    assert pb.date_acquired == "20240115"
    assert pb.cusip_number == "037833100"
    assert pb.property_description == "100 SH ACME EQUITY"
    assert pb.noncovered_security_indicator == "1"
    assert pb.type_of_gain_or_loss_indicator == "2"
    assert pb.gross_proceeds_indicator == "1"
    assert pb.loss_not_allowed_indicator == "1"
    assert pb.form_8949_checkbox == "D"
    assert pb.collectibles_indicator == "1"
    assert pb.fatca_indicator == "1"
    assert pb.qof_indicator == "1"
    assert pb.office_code == "0042"
    assert pb.special_data_entries == "BROKER LOT 99"

    # 1099-K with MCC 5411 + payment tx count + PSE/EPF + monthly gross amounts
    k_extra = {
        (547, 547): "1",                      # PSE
        (548, 548): "2",                      # Third Party Network
        (549, 561): "0000000001284",          # 1,284 payment transactions
        (565, 604): "MERCHANT PAY CO 8005550199",
        (605, 608): "5411",                   # MCC 5411 (Grocery Stores)
        (663, 722): "SETTLEMENT BATCH A",
    }
    k_amts = {"1": 500000, "2": 200000, "4": 10000, "5": 100000, "6": 150000, "G": 250000}
    fire_k = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("MC", "12456G", "PAYMENT SETTLEMENT INC", seq=2),
            _b_rec(k_amts, seq=3, payee_tin="209876543", payee_name="CORNER MARKET LLC", extra_slices=k_extra),
            _c_rec(1, k_amts, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"

    res_k = parse_fire_text(fire_k, strict_tin=True)
    assert res_k.tie_out_passed is True
    xml_k, _ = render_iris_xml(res_k, mask_tins=False)
    assert "<Form1099KDetail>" in xml_k
    assert "<MerchantCategoryCode>5411</MerchantCategoryCode>" in xml_k
    assert "<NumberOfPaymentTransactions>1284</NumberOfPaymentTransactions>" in xml_k

    _, rt_k = iris_xml_to_fire(xml_k, strict_tin=True)
    assert rt_k.tie_out_passed is True
    pk = rt_k.payer_groups[0].payees[0]
    assert pk.merchant_category_code == "5411"
    assert pk.number_of_payment_transactions == "1284"
    assert pk.filer_type_indicator == "1"
    assert pk.payment_type_indicator == "2"
    assert pk.pse_name_and_phone == "MERCHANT PAY CO 8005550199"
    assert pk.special_data_entries == "SETTLEMENT BATCH A"
    assert pk.amounts_cents["5"] == 100000
    assert pk.amounts_cents["6"] == 150000
    assert pk.amounts_cents["G"] == 250000


# ---------------------------------------------------------------------------
# Finding #10: Store Entitlement Verification (Fail-Closed in MSIX / Release)
# ---------------------------------------------------------------------------


def test_codex_10_store_entitlement_never_auto_unlocks_and_requires_verified_proof(monkeypatch: pytest.MonkeyPatch):
    # 1. Setting ENV_MSIX_STORE=1 or running in MSIX without verified purchase MUST retain Free Preview!
    monkeypatch.setenv(ENV_MSIX_STORE, "1")
    st_env = resolve_license_status()
    assert st_env.licensed is False
    assert st_env.mask_tins is True
    assert st_env.max_payees == 3
    assert st_env.batch_enabled is False

    # 2. Direct msix_store_status() without verified proof MUST fail closed
    with pytest.raises(LicenseError) as exc_unverified:
        msix_store_status()
    assert exc_unverified.value.code == "store_entitlement_unverified"

    # 3. Frozen PyInstaller build ignores ENV_MSIX_STORE AND ENV_PUBLIC_KEY
    priv_pem, pub_pem = generate_keypair()
    forged_key = issue_license(priv_pem, org="Forged Env Key Org", tier="firm")
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    with mock.patch.object(sys, "frozen", True, create=True):
        assert license_gate.is_msix_packaged() is False  # env hint disabled in frozen release builds!
        with pytest.raises(LicenseError) as exc_frozen:
            resolve_license_status(token=forged_key)
        assert exc_frozen.value.code == "license_invalid_signature"

    # 4. Vendor-signed Ed25519 Store receipt bound to wrong package family MUST be rejected
    bad_pkg_receipt = issue_store_receipt(
        priv_pem,
        package_family_name="OtherVendor.WrongApp_1234567890abc",
        org="Wrong Package Customer",
    )
    with pytest.raises(LicenseError) as exc_pkg:
        resolve_license_status(
            store_receipt=bad_pkg_receipt,
            public_key=pub_pem,
            expected_package_family=EXPECTED_MSIX_PACKAGE_FAMILY,
        )
    assert exc_pkg.value.code == "license_wrong_package_family"

    # 5. Valid Ed25519 Store receipt bound to expected package family unlocks Store tier
    good_receipt = issue_store_receipt(
        priv_pem,
        package_family_name=EXPECTED_MSIX_PACKAGE_FAMILY,
        org="Verified Store Buyer",
    )
    st_ok = resolve_license_status(
        store_receipt=good_receipt,
        public_key=pub_pem,
        expected_package_family=EXPECTED_MSIX_PACKAGE_FAMILY,
    )
    assert st_ok.licensed is True
    assert st_ok.tier == "store"
    assert st_ok.mask_tins is False
    assert st_ok.max_payees is None
    assert st_ok.batch_enabled is True


# ---------------------------------------------------------------------------
# Finding #18: Atomic Batch Rerun Staging + Recursive Subdir Stem Collisions
# ---------------------------------------------------------------------------


def test_codex_18_atomic_batch_staging_and_recursive_collision_freedom(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def _build_n(n: int, base_amt: int = 10000) -> str:
        recs = [_t_rec(n, seq=1), _a_rec("NE", "1", "ATOMIC PAYER LLC", seq=2)]
        total = 0
        for i in range(1, n + 1):
            amt = base_amt + i
            total += amt
            recs.append(_b_rec({"1": amt}, seq=i + 2, payee_tin=f"20{i:07d}", payee_name=f"VENDOR {i:03d} LLC"))
        recs.append(_c_rec(n, {"1": total}, seq=n + 3))
        recs.append(_f_rec(1, n, seq=n + 4))
        return "\r\n".join(recs) + "\r\n"

    # 1. Populate batch_dir with a 150-row (2-batch) export + an unrelated user file
    batch_dir = tmp_path / "batches"
    export_iris_portal_batches(parse_fire_text(_build_n(150, 10000), strict_tin=True), batch_dir, max_per_file=100)
    b1_orig = (batch_dir / "iris_1099_nec_batch_001.csv").read_text(encoding="utf-8")
    b2_orig = (batch_dir / "iris_1099_nec_batch_002.csv").read_text(encoding="utf-8")
    manifest_orig = (batch_dir / "batch_manifest.json").read_text(encoding="utf-8")
    user_note = batch_dir / "unrelated_cpa_notes.txt"
    user_note.write_text("KEEP ME", encoding="utf-8")

    # 2. Simulate failing 2nd write during a rerun -> MUST leave entire previous export 100% intact!
    real_write_text = Path.write_text
    write_calls = {"n": 0}

    def _flaky_write(self: Path, data: str, *args, **kwargs):
        if ".vergedocs_batch_stage_" in str(self):
            write_calls["n"] += 1
            if write_calls["n"] == 2:
                raise OSError("Simulated disk full on second write")
        return real_write_text(self, data, *args, **kwargs)

    with mock.patch.object(Path, "write_text", _flaky_write):
        with pytest.raises(OSError, match="Simulated disk full"):
            export_iris_portal_batches(parse_fire_text(_build_n(120, 20000), strict_tin=True), batch_dir, max_per_file=100)

    # Previous export + unrelated user file are completely untouched, and staging dir is cleaned up!
    assert (batch_dir / "iris_1099_nec_batch_001.csv").read_text(encoding="utf-8") == b1_orig
    assert (batch_dir / "iris_1099_nec_batch_002.csv").read_text(encoding="utf-8") == b2_orig
    assert (batch_dir / "batch_manifest.json").read_text(encoding="utf-8") == manifest_orig
    assert user_note.read_text(encoding="utf-8") == "KEEP ME"
    assert [p for p in batch_dir.iterdir() if p.name.startswith(".vergedocs_batch_stage_")] == []

    # 2b. Simulate an I/O failure on the SECOND final os.replace (after batch 001 already swapped!)
    #     Rollback MUST restore Generation 1 across batch 001, batch 002, and batch_manifest.json!
    real_replace = os.replace
    csv_replace_calls = {"n": 0}

    def _failing_second_final_replace(src, dst):
        if Path(dst).name.endswith(".csv"):
            csv_replace_calls["n"] += 1
            if csv_replace_calls["n"] == 2:
                raise OSError("Simulated I/O failure during second final replacement")
        return real_replace(src, dst)

    monkeypatch.setattr(iris_exchange.os, "replace", _failing_second_final_replace)
    with pytest.raises(OSError, match="Simulated I/O failure during second final replacement"):
        export_iris_portal_batches(parse_fire_text(_build_n(120, 44400), strict_tin=True), batch_dir, max_per_file=100)
    monkeypatch.setattr(iris_exchange.os, "replace", real_replace)

    assert (batch_dir / "iris_1099_nec_batch_001.csv").read_text(encoding="utf-8") == b1_orig
    assert (batch_dir / "iris_1099_nec_batch_002.csv").read_text(encoding="utf-8") == b2_orig
    assert (batch_dir / "batch_manifest.json").read_text(encoding="utf-8") == manifest_orig
    assert user_note.read_text(encoding="utf-8") == "KEEP ME"
    assert not (batch_dir / ".vergedocs_batch_commit.json").exists()
    assert [p for p in batch_dir.iterdir() if p.name.startswith(".vergedocs_batch_")] == []

    # 3. Successful shrinking rerun removes ONLY stale file owned by previous manifest (keeps unrelated file!)
    export_iris_portal_batches(parse_fire_text(_build_n(50, 30000), strict_tin=True), batch_dir, max_per_file=100)
    assert (batch_dir / "iris_1099_nec_batch_001.csv").is_file()
    assert not (batch_dir / "iris_1099_nec_batch_002.csv").exists()
    assert user_note.read_text(encoding="utf-8") == "KEEP ME"

    # 4. Recursive conversion: unit_a/file.txt AND unit/a/file.txt MUST NOT collide!
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    firm_key = issue_license(priv_pem, org="Recursive Test CPA", tier="firm")

    in_root = tmp_path / "rec_in"
    (in_root / "unit_a").mkdir(parents=True)
    (in_root / "unit" / "a").mkdir(parents=True)
    (in_root / "unit_a" / "file.txt").write_text(_build_n(1, 11100), encoding="latin-1", newline="")
    (in_root / "unit" / "a" / "file.txt").write_text(_build_n(1, 22200), encoding="latin-1", newline="")

    out_root = tmp_path / "rec_out"
    rc = cli.main(["batch", str(in_root), "--out-dir", str(out_root), "--glob", "**/*.txt", "--license", firm_key])
    assert rc == 0
    csv_1 = out_root / "unit_a" / "file_iris.csv"
    csv_2 = out_root / "unit" / "a" / "file_iris.csv"
    assert csv_1.is_file() and csv_2.is_file()
    rows_1 = list(csv.DictReader(csv_1.open(encoding="utf-8")))
    rows_2 = list(csv.DictReader(csv_2.open(encoding="utf-8")))
    assert rows_1[0]["Box 1 - Nonemployee Compensation"] == "111.01"
    assert rows_2[0]["Box 1 - Nonemployee Compensation"] == "222.01"


# ---------------------------------------------------------------------------
# Finding #20: Payer TIN Type & Comma-Free Individual Name Order Ambiguities
# ---------------------------------------------------------------------------


def test_codex_20_ambiguous_payer_tin_and_surname_first_name_holds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Payer TIN 123456780 passes BOTH strict EIN and strict SSN syntax checks;
    # Recipient "FAMILY GIVEN" is comma-free multi-token individual (TIN type 2).
    fire = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("NE", "1", "HARBOR ADVISORS", seq=2, payer_tin="123456780"),
            _b_rec({"1": 150000}, seq=3, tin_type="2", payee_tin="234567891", payee_name="FAMILY GIVEN"),
            _c_rec(1, {"1": 150000}, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"

    res = parse_fire_text(fire, strict_tin=True)
    hold_codes = {h["code"] for h in res.ambiguity_holds}
    assert hold_codes == {"ambiguous_payer_tin_type", "ambiguous_recipient_name_order"}
    # Unmodified raw source string preserved in holds & reconciliation dict
    name_hold = [h for h in res.ambiguity_holds if h["code"] == "ambiguous_recipient_name_order"][0]
    assert name_hold["raw_source"] == "FAMILY GIVEN"
    rec_dict = res.to_reconciliation_dict()
    assert any(r.get("raw_payee_name_1") == "FAMILY GIVEN" for r in rec_dict["raw_source_records"])

    # Strict portal export holds until operator confirms or supplies explicit mapping
    with pytest.raises(ValueError, match="unresolved field ambiguity"):
        render_iris_csv(res, mask_tins=False, strict_ambiguity=True)

    # Explicit operator override (--payer-tin-type SSN --name-order last-first) resolves holds & emits exact fields
    csv_overridden, _ = render_iris_csv(
        res,
        mask_tins=False,
        payer_tin_type="SSN",
        individual_name_order="last_first",
        strict_ambiguity=True,
    )
    row = list(csv.DictReader(io.StringIO(csv_overridden)))[0]
    assert row["Payer TIN Type"] == "SSN"
    assert row["Payer Name Type"] == "I"
    assert row["Recipient First Name"] == "GIVEN"
    assert row["Recipient Last Name (Surname)"] == "FAMILY"

    # CLI --strict holds without overrides (exit 1), succeeds with explicit overrides (exit 0)
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    key = issue_license(priv_pem, org="Ambiguity CPA", tier="standard")
    in_file = tmp_path / "ambig.txt"
    in_file.write_text(fire, encoding="latin-1", newline="")
    out_blocked = tmp_path / "blocked.csv"
    assert cli.main(["convert", str(in_file), "--out", str(out_blocked), "--strict", "--license", key]) == 1
    assert not out_blocked.exists()

    out_ok = tmp_path / "confirmed.csv"
    rc_ok = cli.main([
        "convert", str(in_file), "--out", str(out_ok), "--strict",
        "--payer-tin-type", "SSN", "--name-order", "last-first", "--license", key,
    ])
    assert rc_ok == 0
    cli_row = list(csv.DictReader(out_ok.open(encoding="utf-8")))[0]
    assert cli_row["Payer TIN Type"] == "SSN"
    assert cli_row["Recipient First Name"] == "GIVEN"
    assert cli_row["Recipient Last Name (Surname)"] == "FAMILY"

    # Exact JS parity
    js_out = _run_node_eval(
        """
        const parsed = exp.parseFireText(input.fire, 'ambig.txt');
        const holds = parsed.ambiguityHolds.map(h => h.code).sort();
        const csv = exp.buildIrisCsv(parsed, {
          maskTins: false, csvFormat: 'iris', payerTinType: 'SSN', nameOrder: 'last_first', strictAmbiguity: true
        });
        process.stdout.write(JSON.stringify({ holds, csv }));
        """,
        {"fire": fire},
    )
    assert js_out["holds"] == ["ambiguous_payer_tin_type", "ambiguous_recipient_name_order"]
    assert js_out["csv"] == csv_overridden


# ---------------------------------------------------------------------------
# Finding #22: Legacy corrected="true" Without Explicit Subtype ('G' or 'C')
# ---------------------------------------------------------------------------


def test_codex_22_legacy_boolean_corrected_rejected_without_explicit_subtype():
    fire_orig = "\r\n".join(
        [
            _t_rec(1, seq=1),
            _a_rec("NE", "1", "CORR TEST PAYER LLC", seq=2),
            _b_rec({"1": 100000}, seq=3, corrected="C"),
            _c_rec(1, {"1": 100000}, seq=4),
            _f_rec(1, 1, seq=5),
        ]
    ) + "\r\n"
    res = parse_fire_text(fire_orig, strict_tin=True)
    xml_explicit, _ = render_iris_xml(res, mask_tins=False)
    assert 'corrected="true" correctedCode="C"' in xml_explicit

    # Explicit correctedCode="C" survives intact
    _, rt_c = iris_xml_to_fire(xml_explicit, strict_tin=True)
    assert rt_c.payer_groups[0].payees[0].corrected_indicator == "C"

    # Strip correctedCode so only legacy boolean corrected="true" remains -> MUST NOT default to 'G'!
    legacy_xml = xml_explicit.replace(' correctedCode="C"', "")
    with pytest.raises(IrisExchangeError) as exc_xml:
        iris_xml_to_fire(legacy_xml, strict_tin=True)
    assert exc_xml.value.code == "ambiguous_correction_subtype"

    # Explicit caller override succeeds and emits requested subtype
    _, rt_override = iris_xml_to_fire(legacy_xml, strict_tin=True, default_correction_subtype="C")
    assert rt_override.payer_groups[0].payees[0].corrected_indicator == "C"

    # Legacy CSV with boolean Corrected="Y" also raises ambiguous_correction_subtype unless explicitly overridden
    legacy_csv, _ = render_iris_csv(res, mask_tins=False, csv_format="legacy")
    ambig_csv = legacy_csv.replace(",C,", ",Y,", 1)
    with pytest.raises(IrisExchangeError) as exc_csv:
        iris_csv_to_fire(ambig_csv, transmitter_tin="123456781", strict_tin=True)
    assert exc_csv.value.code == "ambiguous_correction_subtype"


# ---------------------------------------------------------------------------
# Finding #23: Unified CLI Planned-Output Path Collision Registry
# ---------------------------------------------------------------------------


def test_codex_23_cli_unified_planned_output_collision_detection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    key = issue_license(priv_pem, org="Collision CPA", tier="standard")

    fire = "\r\n".join(
        [
            _t_rec(2, seq=1),
            _a_rec("NE", "1", "COLLISION PAYER LLC", seq=2),
            _b_rec({"1": 100000}, seq=3, payee_tin="201111111", payee_name="ORIG LLC", corrected=" "),
            _b_rec({"1": 200000}, seq=4, payee_tin="202222222", payee_name="CORR LLC", corrected="G"),
            _c_rec(2, {"1": 300000}, seq=5),
            _f_rec(1, 2, seq=6),
        ]
    ) + "\r\n"
    in_file = tmp_path / "input_src.txt"
    in_file.write_text(fire, encoding="latin-1", newline="")

    # 1. --report colliding with planned batch_manifest.json inside --iris-batches
    bdir1 = tmp_path / "b1"
    pf1 = tmp_path / "pf1.json"
    rc1 = cli.main([
        "convert", str(in_file),
        "--iris-batches", str(bdir1),
        "--report", str(bdir1 / "batch_manifest.json"),
        "--preflight-report", str(pf1),
        "--license", key,
    ])
    assert rc1 == 2
    assert not bdir1.exists()
    assert not pf1.exists()

    # 2. --report colliding with auto-generated quarantine CSV next to --out
    out2 = tmp_path / "o2" / "portal.csv"
    rc2 = cli.main([
        "convert", str(in_file),
        "--out", str(out2),
        "--report", str(out2.parent / CORRECTED_QUARANTINE_FILENAME),
        "--license", key,
    ])
    assert rc2 == 2
    assert not out2.exists()
    assert not (out2.parent / CORRECTED_QUARANTINE_FILENAME).exists()

    # 3. --out colliding with planned batch member CSV inside --iris-batches
    bdir3 = tmp_path / "b3"
    rc3 = cli.main([
        "convert", str(in_file),
        "--iris-batches", str(bdir3),
        "--out", str(bdir3 / "iris_1099_nec_batch_001.csv"),
        "--license", key,
    ])
    assert rc3 == 2
    assert not bdir3.exists()


# ---------------------------------------------------------------------------
# Finding #24: Browser Ed25519 importKey + verify KAT Probe & Purchase Banner
# ---------------------------------------------------------------------------


def test_codex_24_ed25519_probe_tests_verify_and_updates_purchase_banner():
    # 1. Real Node WebCrypto passes both importKey + verify KAT (valid=true, tampered=false)
    ok_res = _run_node_eval(
        """
        const probe = await exp.probeEd25519Support();
        process.stdout.write(JSON.stringify(probe));
        """,
        {},
    )
    assert ok_res["supported"] is True
    assert ok_res["verified"] is True

    # 2. Browser where importKey succeeds but verify() fails (NotSupportedError) MUST return supported=false!
    fail_res = _run_node_eval(
        """
        const origSubtle = crypto.subtle;
        sandbox.crypto = {
          subtle: {
            importKey: (...a) => origSubtle.importKey(...a),
            verify: () => Promise.reject(Object.assign(new Error('Ed25519 verify unsupported'), { name: 'NotSupportedError' }))
          }
        };
        const probe = await exp.probeEd25519Support();
        process.stdout.write(JSON.stringify(probe));
        """,
        {},
    )
    assert fail_res["supported"] is False
    assert fail_res["verified"] is False
    assert "Windows Desktop App" in fail_res["reason"]

    # 3. Real Playwright check: when subtle.verify fails, the banner right above $49/$149 buy controls becomes visible!
    from test_browser_webcrypto_unlock import _LocalSiteServer

    with _LocalSiteServer(SITE_DIR) as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.add_init_script(
            """
            (() => {
              const origVerify = crypto.subtle.verify.bind(crypto.subtle);
              crypto.subtle.verify = function (alg, ...rest) {
                const name = typeof alg === 'string' ? alg : (alg && alg.name);
                if (name === 'Ed25519') {
                  return Promise.reject(Object.assign(new Error('Unsupported Ed25519 verify'), { name: 'NotSupportedError' }));
                }
                return origVerify(alg, ...rest);
              };
            })();
            """
        )
        page.goto(f"{srv.base_url}/tools/1099-converter/", wait_until="networkidle")
        notice = page.locator("[data-w1-ed25519-purchase-notice]")
        notice.wait_for(state="visible", timeout=5000)
        assert notice.get_attribute("data-probe-state") == "unsupported"
        assert "Windows Desktop App" in notice.inner_text()
        assert page.locator("#converter-pricing").get_attribute("data-ed25519-supported") == "false"
        browser.close()


# ---------------------------------------------------------------------------
# Finding #28: Reverse Export Non-ASCII & Over-Width Preflight Diagnostics
# ---------------------------------------------------------------------------


def test_codex_28_reverse_export_rejects_unrepresentable_non_ascii_and_over_width(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # 1. Direct _put rejects over-width ("ABCDE" into 4-char field) by default
    buf = [" "] * 10
    with pytest.raises(IrisExchangeError) as exc_w:
        exchange_put(buf, 1, 4, "ABCDE", field_name="TestField")
    assert exc_w.value.code == "over_width_truncated"
    assert exc_w.value.losses[0]["original_length"] == 5
    assert exc_w.value.losses[0]["max_width"] == 4

    # 2. CJK required Payee Name ("中文") normalizing to empty string MUST be rejected even with allow_lossy_ascii=True
    base_csv_hdr = (
        "Tax Year,Form Type,Corrected,Payer TIN Type,Payer TIN,Payer Business or Entity Name Line 1,"
        "Payer Address,Payer City,Payer State,Payer ZIP Code,"
        "Recipient TIN Type,Recipient TIN,Recipient Business or Entity Name Line 1,"
        "Recipient Address,Recipient City,Recipient State,Recipient ZIP Code,"
        "Account Number,Box 1 Nonemployee Compensation\n"
    )
    cjk_only_csv = (
        base_csv_hdr
        + "2026,1099-NEC,N,EIN,123456780,ACME PAYER LLC,100 Main St,Boston,MA,02108,"
        "EIN,201234567,中文,50 Oak Rd,Boston,MA,02108,ACC-1,1250.00\n"
    )
    with pytest.raises(IrisExchangeError) as exc_cjk:
        iris_csv_to_fire(cjk_only_csv, transmitter_tin="123456781", strict_tin=True)
    assert exc_cjk.value.code == "unrepresentable_required_field"
    assert exc_cjk.value.losses[0]["field_name"] == "Payee Name Line 1"

    with pytest.raises(IrisExchangeError) as exc_cjk_lossy:
        iris_csv_to_fire(cjk_only_csv, transmitter_tin="123456781", strict_tin=True, allow_lossy_ascii=True)
    assert exc_cjk_lossy.value.code == "unrepresentable_required_field"

    # 3. Over-width 45-char Payee Name (>40 chars) & mixed CJK rejected by default, permitted with --allow-lossy + loss report
    over_name = "A" * 45
    over_csv = (
        base_csv_hdr
        + f"2026,1099-NEC,N,EIN,123456780,ACME PAYER LLC,100 Main St,Boston,MA,02108,"
        f"EIN,201234567,{over_name},50 Oak Rd,Boston,MA,02108,ACC-1,1250.00\n"
    )
    with pytest.raises(IrisExchangeError) as exc_over:
        iris_csv_to_fire(over_csv, transmitter_tin="123456781", strict_tin=True)
    assert exc_over.value.code == "over_width_truncated"
    assert any(l["field_name"] == "Payee Name Line 1" and l["max_width"] == 40 for l in exc_over.value.losses)

    losses: list[dict] = []
    fire_lossy, parsed_lossy = iris_csv_to_fire(
        over_csv,
        transmitter_tin="123456781",
        strict_tin=True,
        allow_lossy_ascii=True,
        loss_report=losses,
    )
    assert parsed_lossy.tie_out_passed is True
    assert any(l["reason"] == "over_width_truncated" and l["field_name"] == "Payee Name Line 1" for l in losses)
    assert len(fire_lossy.splitlines()[0]) == 750

    # CLI to-fire rejects by default (exit 2), succeeds with --allow-lossy (exit 0)
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv(ENV_PUBLIC_KEY, export_public_key_b64url(pub_pem))
    key = issue_license(priv_pem, org="Lossy CPA", tier="standard")
    in_csv = tmp_path / "over.csv"
    in_csv.write_text(over_csv, encoding="utf-8")
    out_fire = tmp_path / "out_fire.txt"
    assert cli.main(["to-fire", str(in_csv), "--out", str(out_fire), "--transmitter-tin", "123456781", "--license", key]) == 2
    assert not out_fire.exists()
    assert cli.main(["to-fire", str(in_csv), "--out", str(out_fire), "--transmitter-tin", "123456781", "--allow-lossy", "--license", key]) == 0
    assert out_fire.is_file()


# ---------------------------------------------------------------------------
# Finding #31 (1099 Page) & Brand Privacy Check
# ---------------------------------------------------------------------------


def test_codex_31_1099_entitlement_clarity_and_zero_brand_leaks():
    html = INDEX_HTML.read_text(encoding="utf-8")
    assert "Free Preview = 3 masked rows" in html
    assert "100-row portal ZIP splitting" in html
    assert "recursive CLI multi-folder batch automation" in html
    assert "unlimited seats per firm" in html.lower()
    assert "data-w1-ed25519-purchase-notice" in html

    # Zero personal name / legacy brand leaks across our owned production files
    banned_tokens = tuple(bytes.fromhex(h).decode("ascii") for h in ("74796c6572", "65766572666f726d6174", "6c65647563"))
    for owned in (
        INDEX_HTML,
        WAVE1_JS,
        TOOL_DIR / "fire_parser.py",
        TOOL_DIR / "iris_exchange.py",
        TOOL_DIR / "license_gate.py",
        TOOL_DIR / "cli.py",
        TOOL_DIR / "preflight.py",
    ):
        txt_lower = owned.read_text(encoding="utf-8").lower()
        for banned in banned_tokens:
            assert banned not in txt_lower, f"Personal/legacy brand token found in {owned}"
