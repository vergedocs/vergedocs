"""Cycle-3 Final Surgical Polish Regression Tests for VergeDocs Airgap Engine (FIRE & Redactor).

Covers:
  - HIGH 3 (extractors.py):
      * Strict 1:1 latin-1 decoding for IRS FIRE payloads preserving exact 750-byte offsets
        even when records contain multibyte UTF-8 sequences
      * Explicit validation['amount_errors'] & tie_out_passed=False on disallowed negative
        amounts (1099-B Code 4 withholding, negative 1099-NEC) and non-numeric amount garbage
      * tie_out_passed=False on missing T record, missing F record, duplicate C record for
        same payer, or orphan B record before any A record
  - HIGH 5 (redactor.py):
      * Word-boundary TIN column detection: 'routing', 'accounting', 'destination', 'rating'
        are NEVER falsely redacted
      * Respects _enabled_types: under profile='hipaa' (EIN/TIN disabled), EINs and
        transmitter_tin are NOT redacted while SSNs ARE redacted
      * re.subn exact audit counting: 0 replacements -> 0 count, N replacements -> N count
"""

from __future__ import annotations

import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import extractors  # noqa: E402
import redactor  # noqa: E402


def _put_bytes(buf: bytearray, pos1: int, data: bytes, width: int, *, right: bool = False, fill: bytes = b" ") -> None:
    clipped = data[:width]
    pad = fill * (width - len(clipped))
    placed = (pad + clipped) if right else (clipped + pad)
    buf[pos1 - 1 : pos1 - 1 + width] = placed


def _fmt_amt_bytes(cents: int, width: int) -> bytes:
    if cents < 0:
        return ("-" + str(abs(cents)).rjust(width - 1, "0")).encode("ascii")
    return str(cents).rjust(width, "0").encode("ascii")


def _build_fire_bytes(
    *,
    ret_code: bytes = b"NE",
    payee_name_bytes: bytes = b"JANE DOE",
    b_raw_slots: dict[int, bytes] | None = None,
    c_raw_slots: dict[int, bytes] | None = None,
    include_t: bool = True,
    include_f: bool = True,
    duplicate_c: bool = False,
    orphan_b_before_a: bool = False,
) -> bytes:
    b_raw_slots = b_raw_slots if b_raw_slots is not None else {0: _fmt_amt_bytes(100000, 12)}
    c_raw_slots = c_raw_slots if c_raw_slots is not None else {0: _fmt_amt_bytes(100000, 18)}

    t = bytearray(b" " * 750)
    _put_bytes(t, 1, b"T", 1)
    _put_bytes(t, 2, b"2026", 4)
    _put_bytes(t, 7, b"123456781", 9)
    _put_bytes(t, 16, b"00001", 5)
    _put_bytes(t, 30, b"TEST TRANSMITTER", 40)
    _put_bytes(t, 296, b"2" if orphan_b_before_a else b"1", 8, right=True, fill=b"0")

    a = bytearray(b" " * 750)
    _put_bytes(a, 1, b"A", 1)
    _put_bytes(a, 2, b"2026", 4)
    _put_bytes(a, 12, b"123456780", 9)
    _put_bytes(a, 26, ret_code, 2)
    _put_bytes(a, 53, b"ACME PAYER LLC", 40)
    _put_bytes(a, 174, b"BOSTON", 40)
    _put_bytes(a, 214, b"MA", 2)
    _put_bytes(a, 216, b"02108", 9)

    b = bytearray(b" " * 750)
    _put_bytes(b, 1, b"B", 1)
    _put_bytes(b, 2, b"2026", 4)
    _put_bytes(b, 11, b"2", 1)
    _put_bytes(b, 12, b"234567891", 9)
    _put_bytes(b, 21, b"ACC-001", 20)
    for idx, raw_val in b_raw_slots.items():
        _put_bytes(b, 55 + idx * 12, raw_val, 12)
    _put_bytes(b, 288, payee_name_bytes, 40)
    _put_bytes(b, 368, b"100 MAIN ST", 40)
    _put_bytes(b, 448, b"BOSTON", 40)
    _put_bytes(b, 488, b"MA", 2)
    _put_bytes(b, 490, b"02108", 9)

    c = bytearray(b" " * 750)
    _put_bytes(c, 1, b"C", 1)
    _put_bytes(c, 2, b"1", 8, right=True, fill=b"0")
    for idx, raw_val in c_raw_slots.items():
        _put_bytes(c, 16 + idx * 18, raw_val, 18)

    f = bytearray(b" " * 750)
    _put_bytes(f, 1, b"F", 1)
    _put_bytes(f, 2, b"1", 8, right=True, fill=b"0")
    _put_bytes(f, 50, b"2" if orphan_b_before_a else b"1", 8, right=True, fill=b"0")

    recs: list[bytes] = []
    if include_t:
        recs.append(bytes(t))
    if orphan_b_before_a:
        recs.append(bytes(b))
    recs.append(bytes(a))
    recs.append(bytes(b))
    recs.append(bytes(c))
    if duplicate_c:
        recs.append(bytes(c))
    if include_f:
        recs.append(bytes(f))
    return b"\r\n".join(recs) + b"\r\n"


def test_fire_strict_latin1_decoding_preserves_750_byte_offsets():
    # Embed valid UTF-8 2-byte sequence b"\xc3\x89" (É) inside the 40-byte Payee Name field,
    # keeping exact 750-byte record length. UTF-8 decoding would shrink it to 749 chars and
    # shift city/state/ZIP off by 1 byte; strict latin-1 keeps every offset exact!
    raw = _build_fire_bytes(payee_name_bytes=b"CAF\xc3\x89 CONSULTING")
    assert len(raw.splitlines()[2]) == 750
    res = extractors.extract_fire(raw, unmask_tin=True)
    val = res["metadata"]["validation"]
    assert val["length_warnings"] == []
    assert val["tie_out_passed"] is True
    row = dict(zip(res["tables"][0]["columns"], res["tables"][0]["rows"][0]))
    assert row["City"] == "BOSTON"
    assert row["State"] == "MA"
    assert row["ZIP"] == "02108"


def test_fire_disallowed_negative_and_garbage_amounts_fail_tie_out():
    # (a) 1099-B negative Code 4 withholding in B and C -> amount_errors + tie_out_passed=False
    bad_b4 = _build_fire_bytes(
        ret_code=b"B ",
        b_raw_slots={1: _fmt_amt_bytes(100000, 12), 3: _fmt_amt_bytes(-5000, 12)},
        c_raw_slots={1: _fmt_amt_bytes(100000, 18), 3: _fmt_amt_bytes(-5000, 18)},
    )
    res_b4 = extractors.extract_fire(bad_b4)
    val_b4 = res_b4["metadata"]["validation"]
    assert val_b4["tie_out_passed"] is False
    assert len(val_b4["amount_errors"]) >= 2

    # (b) Negative 1099-NEC Box 1 -> amount_errors + tie_out_passed=False
    bad_nec = _build_fire_bytes(
        ret_code=b"NE",
        b_raw_slots={0: _fmt_amt_bytes(-10000, 12)},
        c_raw_slots={0: _fmt_amt_bytes(-10000, 18)},
    )
    res_nec = extractors.extract_fire(bad_nec)
    val_nec = res_nec["metadata"]["validation"]
    assert val_nec["tie_out_passed"] is False
    assert len(val_nec["amount_errors"]) >= 2

    # (c) Non-numeric garbage in amount field -> amount_errors + tie_out_passed=False
    bad_garbage = _build_fire_bytes(
        ret_code=b"NE",
        b_raw_slots={0: b"00000ABCDEFG"},
        c_raw_slots={0: b"000000000000000000"},
    )
    res_g = extractors.extract_fire(bad_garbage)
    val_g = res_g["metadata"]["validation"]
    assert val_g["tie_out_passed"] is False
    assert any("non-numeric" in e for e in val_g["amount_errors"])


def test_fire_missing_t_or_f_duplicate_c_and_orphan_b_fail_tie_out():
    res_no_t = extractors.extract_fire(_build_fire_bytes(include_t=False))
    assert res_no_t["metadata"]["validation"]["tie_out_passed"] is False

    res_no_f = extractors.extract_fire(_build_fire_bytes(include_f=False))
    assert res_no_f["metadata"]["validation"]["tie_out_passed"] is False

    res_dup_c = extractors.extract_fire(_build_fire_bytes(duplicate_c=True))
    assert res_dup_c["metadata"]["validation"]["tie_out_passed"] is False
    assert any("duplicate" in e.lower() for e in res_dup_c["metadata"]["validation"]["structure_errors"])

    res_orphan_b = extractors.extract_fire(_build_fire_bytes(orphan_b_before_a=True))
    assert res_orphan_b["metadata"]["validation"]["tie_out_passed"] is False
    assert any("orphan" in e.lower() for e in res_orphan_b["metadata"]["validation"]["structure_errors"])


def test_redactor_word_boundary_columns_hipaa_respect_and_subn_counts():
    # (a) 'routing', 'accounting', 'destination', 'rating' MUST NOT be falsely redacted!
    md_false = "Routing 123456789, Accounting 234567890, Destination 345678901, Rating 456789012"
    tables_false = [
        {
            "name": "bank_info",
            "columns": ["routing", "accounting", "destination", "rating"],
            "rows": [["123456789", "234567890", "345678901", "456789012"]],
        }
    ]
    out_md, out_tbls, _, audit = redactor.redact_extraction_payload(
        md_false, tables_false, {}, profile="strict"
    )
    assert out_md == md_false
    assert out_tbls[0]["rows"][0] == ["123456789", "234567890", "345678901", "456789012"]
    assert audit["total_redactions"] == 0

    # (b) Under profile='hipaa', EIN and transmitter_tin MUST NOT be redacted; SSN MUST be redacted!
    md_hipaa = "Tx 123456781 Payer EIN 987654321 Payee SSN 555667777 and again 555667777; ref 155566777799"
    tables_hipaa = [
        {
            "name": "iris_1099_payees",
            "columns": ["Payer TIN Type", "Payer TIN", "Payee TIN Type", "Payee TIN"],
            "rows": [["EIN", "987654321", "SSN/ITIN", "555667777"]],
        }
    ]
    meta_hipaa = {"transmitter": {"transmitter_tin": "123456781"}}
    h_md, h_tbls, h_meta, h_audit = redactor.redact_extraction_payload(
        md_hipaa, tables_hipaa, meta_hipaa, profile="hipaa"
    )
    # EIN & transmitter_tin untouched under hipaa
    assert "123456781" in h_md
    assert "987654321" in h_md
    assert h_tbls[0]["rows"][0][1] == "987654321"
    assert h_meta["transmitter"]["transmitter_tin"] == "123456781"
    # SSN redacted twice in markdown + once in table = 3 exact replacements!
    # Substring inside 12-digit '155566777799' is NOT replaced and adds 0 count!
    assert h_md.count("[SSN_1]") == 2
    assert "155566777799" in h_md
    assert h_tbls[0]["rows"][0][3] == "[SSN_1]"
    assert h_audit["by_type"] == {"SSN": 3}
    assert h_audit["total_redactions"] == 3

    # (c) Zero-replacement substring check: TIN only exists inside a longer 12-digit number in markdown
    md_sub = "Order 9911122233399 only"
    tables_sub = [{"name": "t", "columns": ["SSN"], "rows": [["111222333"]]}]
    s_md, s_tbls, _, s_audit = redactor.redact_extraction_payload(
        md_sub, tables_sub, {}, profile="hipaa"
    )
    assert s_md == md_sub
    assert s_tbls[0]["rows"][0][0] == "[SSN_1]"
    # Only the 1 table cell replacement was made (0 in markdown -> total == 1, NOT 2!)
    assert s_audit["total_redactions"] == 1
    assert s_audit["by_type"] == {"SSN": 1}
