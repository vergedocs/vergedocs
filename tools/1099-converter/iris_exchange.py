"""VergeDocs 1099 Converter — Bidirectional IRS Pub. 1220 FIRE <-> IRS IRIS CSV/XML Engine.

Supports bidirectional conversion and validation across all 7 IRS 1099 forms:
    - 1099-NEC  (Type of Return: NE)
    - 1099-MISC (Type of Return: A)
    - 1099-INT  (Type of Return: 6)
    - 1099-DIV  (Type of Return: 1)
    - 1099-R    (Type of Return: 9)
    - 1099-K    (Type of Return: MC)
    - 1099-B    (Type of Return: B)

100% offline in memory with exact integer-cent arithmetic, leading-zero
preservation, and strict TIN/EIN validation.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape as _xml_escape

from fire_parser import (
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    FORM_BOX_DEFINITIONS,
    FORM_TO_RETURN_TYPE,
    RECORD_WIDTH,
    TIN_TYPE_LABELS,
    FireParseResult,
    PayeeRecord,
    PayerRecord,
    format_cents,
    format_currency,
    mask_tin,
    parse_fire_text,
    validate_tin,
)

SUPPORTED_1099_FORMS: tuple[str, ...] = tuple(FORM_TO_RETURN_TYPE.keys())

_TIN_LABEL_TO_CODE: dict[str, str] = {
    "EIN": "1",
    "1": "1",
    "SSN": "2",
    "ITIN": "2",
    "2": "2",
    "UNKNOWN": " ",
    "": " ",
}


class IrisExchangeError(ValueError):
    """Raised when an IRIS CSV or XML payload cannot be converted to valid IRS FIRE."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _dollars_to_cents(raw: str, *, field_label: str = "amount") -> int:
    text = (raw or "").strip().replace("$", "").replace(",", "")
    if not text:
        return 0
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise IrisExchangeError("invalid_amount", f"Invalid decimal amount for {field_label}: {raw!r}") from exc
    cents = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if cents < 0:
        raise IrisExchangeError("negative_amount", f"Negative amount not allowed in Pub. 1220 {field_label}: {raw!r}")
    return cents


def _normalize_tin_digits(raw: str, *, field_label: str) -> str:
    cleaned = (raw or "").strip()
    if "*" in cleaned:
        raise IrisExchangeError(
            "masked_tin_not_allowed",
            f"{field_label} contains masked characters ({cleaned!r}); a licensed unmasked export is required for IRS FIRE filing.",
        )
    digits = cleaned.replace("-", "").replace(" ", "")
    if not digits or len(digits) != 9 or not digits.isdigit():
        raise IrisExchangeError(
            "invalid_tin",
            f"{field_label} must be 9 numeric digits (got {cleaned!r}).",
        )
    return digits


def _put(buf: list[str], start_1based: int, end_1based: int, value: str, *, right: bool = False, fill: str = " ") -> None:
    width = end_1based - start_1based + 1
    clipped = (value or "")[:width]
    formatted = clipped.rjust(width, fill) if right else clipped.ljust(width, fill)
    buf[start_1based - 1 : end_1based] = list(formatted)


def _xml_tag_safe(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", name.replace(" ", "").replace("-", ""))
    return cleaned or "Item"


# ---------------------------------------------------------------------------
# FIRE -> IRIS XML Renderer
# ---------------------------------------------------------------------------


def render_iris_xml(
    result: FireParseResult,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
) -> tuple[str, int]:
    """Render parsed IRS Pub. 1220 FIRE records into an IRS IRIS-compatible XML transmission."""
    lines: list[str] = ['<?xml version="1.0" encoding="UTF-8"?>']
    tx = result.transmitter
    tax_year = tx.payment_year if tx else (result.payer_groups[0].payer.payment_year if result.payer_groups else "2026")
    t_tin = (
        mask_tin(tx.transmitter_tin, "1") if (tx and mask_tins) else (tx.transmitter_tin if tx else "")
    )
    t_test = "true" if (tx and tx.test_file_indicator == "T") else "false"

    lines.append(
        f'<IRSHubTransmission xmlns="urn:us:gov:treasury:irs:iris" '
        f'schemaVersion="1.0" taxYear="{_xml_escape(tax_year)}" testFile="{t_test}">'
    )
    lines.append("  <Transmitter>")
    lines.append(f"    <TransmitterTIN>{_xml_escape(t_tin)}</TransmitterTIN>")
    lines.append(f"    <TCC>{_xml_escape(tx.tcc if tx else '')}</TCC>")
    lines.append(f"    <TransmitterName>{_xml_escape(tx.transmitter_name if tx else '')}</TransmitterName>")
    lines.append(f"    <CompanyName>{_xml_escape(tx.company_name if tx else '')}</CompanyName>")
    lines.append(f"    <CompanyAddress>{_xml_escape(tx.company_address if tx else '')}</CompanyAddress>")
    lines.append(f"    <CompanyCity>{_xml_escape(tx.company_city if tx else '')}</CompanyCity>")
    lines.append(f"    <CompanyState>{_xml_escape(tx.company_state if tx else '')}</CompanyState>")
    lines.append(f"    <CompanyZIP>{_xml_escape(tx.company_zip if tx else '')}</CompanyZIP>")
    lines.append("  </Transmitter>")

    exported = 0
    for group in result.payer_groups:
        if max_payees is not None and exported >= max_payees:
            break
        payer = group.payer
        p_tin = mask_tin(payer.payer_tin, "1") if mask_tins else payer.payer_tin
        form_defs = FORM_BOX_DEFINITIONS.get(payer.form_type, {})
        form_tag = _xml_tag_safe(f"Form{payer.form_type}")

        lines.append(
            f'  <PayerGroup formType="{_xml_escape(payer.form_type)}" '
            f'returnTypeCode="{_xml_escape(payer.return_type_code)}" '
            f'taxYear="{_xml_escape(payer.payment_year or tax_year)}" '
            f'amountCodes="{_xml_escape(payer.amount_codes)}">'
        )
        lines.append("    <Payer>")
        lines.append(f"      <TIN>{_xml_escape(p_tin)}</TIN>")
        lines.append(f"      <NameControl>{_xml_escape(payer.payer_name_control)}</NameControl>")
        lines.append(f"      <Name1>{_xml_escape(payer.payer_name_1)}</Name1>")
        if payer.payer_name_2:
            lines.append(f"      <Name2>{_xml_escape(payer.payer_name_2)}</Name2>")
        lines.append(f"      <Address>{_xml_escape(payer.payer_address)}</Address>")
        lines.append(f"      <City>{_xml_escape(payer.payer_city)}</City>")
        lines.append(f"      <State>{_xml_escape(payer.payer_state)}</State>")
        lines.append(f"      <ZIP>{_xml_escape(payer.payer_zip)}</ZIP>")
        if payer.payer_phone:
            lines.append(f"      <Phone>{_xml_escape(payer.payer_phone)}</Phone>")
        lines.append("    </Payer>")
        lines.append("    <Returns>")

        active_set = set(payer.amount_codes)
        for payee in group.payees:
            if max_payees is not None and exported >= max_payees:
                break
            r_tin = mask_tin(payee.payee_tin, payee.tin_type) if mask_tins else payee.payee_tin
            tin_label = TIN_TYPE_LABELS.get(payee.tin_type, "UNKNOWN")
            corr = "true" if payee.corrected_indicator.upper() in {"G", "C", "1", "X", "TRUE"} else "false"
            lines.append(f'      <{form_tag} corrected="{corr}">')
            lines.append("        <Recipient>")
            lines.append(f"          <TINType>{_xml_escape(tin_label)}</TINType>")
            lines.append(f"          <TIN>{_xml_escape(r_tin)}</TIN>")
            lines.append(f"          <NameControl>{_xml_escape(payee.name_control)}</NameControl>")
            lines.append(f"          <Name1>{_xml_escape(payee.payee_name_1)}</Name1>")
            if payee.payee_name_2:
                lines.append(f"          <Name2>{_xml_escape(payee.payee_name_2)}</Name2>")
            lines.append(f"          <Address>{_xml_escape(payee.payee_address)}</Address>")
            lines.append(f"          <City>{_xml_escape(payee.payee_city)}</City>")
            lines.append(f"          <State>{_xml_escape(payee.payee_state)}</State>")
            lines.append(f"          <ZIP>{_xml_escape(payee.payee_zip)}</ZIP>")
            lines.append(f"          <AccountNumber>{_xml_escape(payee.account_number)}</AccountNumber>")
            lines.append("        </Recipient>")
            lines.append("        <Amounts>")
            for code in B_AMOUNT_CODES:
                cents = payee.amounts_cents.get(code, 0)
                if cents != 0 or code in active_set:
                    header_name = form_defs.get(code, (f"Amount Code {code}", ""))[0]
                    lines.append(
                        f'          <Amount code="{_xml_escape(code)}" box="{_xml_escape(header_name)}">'
                        f"{format_cents(cents)}</Amount>"
                    )
            lines.append("        </Amounts>")
            if (
                payee.state_tax_withheld_cents
                or payee.local_tax_withheld_cents
                or payee.combined_fed_state_code
            ):
                lines.append("        <StateLocal>")
                if payee.combined_fed_state_code:
                    lines.append(
                        f"          <CombinedFedStateCode>{_xml_escape(payee.combined_fed_state_code)}</CombinedFedStateCode>"
                    )
                if payee.state_tax_withheld_cents:
                    lines.append(
                        f"          <StateTaxWithheld>{format_cents(payee.state_tax_withheld_cents)}</StateTaxWithheld>"
                    )
                if payee.local_tax_withheld_cents:
                    lines.append(
                        f"          <LocalTaxWithheld>{format_cents(payee.local_tax_withheld_cents)}</LocalTaxWithheld>"
                    )
                lines.append("        </StateLocal>")
            lines.append(f"      </{form_tag}>")
            exported += 1

        lines.append("    </Returns>")
        lines.append("  </PayerGroup>")

    lines.append("</IRSHubTransmission>")
    return "\n".join(lines) + "\n", exported


def write_iris_xml(
    result: FireParseResult,
    output_path: str | Path,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
) -> int:
    """Write IRS IRIS XML directly to output_path without temp files."""
    xml_text, exported = render_iris_xml(result, max_payees=max_payees, mask_tins=mask_tins)
    Path(output_path).write_text(xml_text, encoding="utf-8")
    return exported


# ---------------------------------------------------------------------------
# Reverse Pipeline: IRS IRIS CSV / XML -> IRS Pub. 1220 FIRE 750-Byte Records
# ---------------------------------------------------------------------------


def _build_fire_records_from_groups(
    *,
    tax_year: str,
    transmitter_tin: str,
    tcc: str,
    transmitter_name: str,
    company_name: str,
    company_address: str,
    company_city: str,
    company_state: str,
    company_zip: str,
    test_file: bool,
    groups: list[dict[str, Any]],
) -> str:
    """Emit exact 750-byte CRLF-delimited T, A, B, C, (K), F Pub. 1220 records."""
    total_payees = sum(len(g["payees"]) for g in groups)
    seq = 1
    records: list[str] = []

    # T record
    t_buf = [" "] * RECORD_WIDTH
    _put(t_buf, 1, 1, "T")
    _put(t_buf, 2, 5, tax_year)
    _put(t_buf, 7, 15, transmitter_tin)
    _put(t_buf, 16, 20, tcc or "00001")
    _put(t_buf, 28, 28, "T" if test_file else " ")
    _put(t_buf, 30, 69, transmitter_name.upper())
    _put(t_buf, 110, 149, company_name.upper())
    _put(t_buf, 190, 229, company_address.upper())
    _put(t_buf, 230, 269, company_city.upper())
    _put(t_buf, 270, 271, company_state.upper())
    _put(t_buf, 272, 280, company_zip)
    _put(t_buf, 296, 303, str(total_payees), right=True, fill="0")
    _put(t_buf, 500, 507, str(seq), right=True, fill="0")
    records.append("".join(t_buf))
    seq += 1

    for grp in groups:
        form_type = grp["form_type"]
        ret_code = FORM_TO_RETURN_TYPE.get(form_type)
        if not ret_code:
            raise IrisExchangeError("unsupported_form", f"Unsupported 1099 form type: {form_type!r}")
        payees: list[dict[str, Any]] = grp["payees"]

        used_codes: list[str] = []
        for p in payees:
            for code, cents in p["amounts_cents"].items():
                if cents != 0 and code not in used_codes:
                    used_codes.append(code)
        if not used_codes:
            default_code = next(iter(FORM_BOX_DEFINITIONS.get(form_type, {"1": None}).keys()), "1")
            used_codes = [default_code]
        used_codes_ordered = [c for c in B_AMOUNT_CODES if c in used_codes]
        amount_codes_str = "".join(used_codes_ordered)

        has_cfs = any(bool(p.get("combined_fed_state_code")) for p in payees)

        # A record
        a_buf = [" "] * RECORD_WIDTH
        _put(a_buf, 1, 1, "A")
        _put(a_buf, 2, 5, grp.get("tax_year") or tax_year)
        _put(a_buf, 6, 6, "1" if has_cfs else " ")
        _put(a_buf, 12, 20, grp["payer_tin"])
        _put(a_buf, 21, 24, grp.get("payer_name_control") or re.sub(r"[^A-Z0-9]", "", grp["payer_name"].upper())[:4])
        _put(a_buf, 26, 27, ret_code)
        _put(a_buf, 28, 45, amount_codes_str)
        _put(a_buf, 53, 92, grp["payer_name"].upper())
        _put(a_buf, 93, 132, grp.get("payer_name_2", "").upper())
        _put(a_buf, 134, 173, grp.get("payer_address", "").upper())
        _put(a_buf, 174, 213, grp.get("payer_city", "").upper())
        _put(a_buf, 214, 215, grp.get("payer_state", "").upper())
        _put(a_buf, 216, 224, grp.get("payer_zip", ""))
        _put(a_buf, 225, 239, grp.get("payer_phone", ""))
        _put(a_buf, 500, 507, str(seq), right=True, fill="0")
        records.append("".join(a_buf))
        seq += 1

        c_totals: dict[str, int] = {c: 0 for c in C_CONTROL_CODES}
        cfs_buckets: dict[str, list[dict[str, Any]]] = {}

        for p in payees:
            b_buf = [" "] * RECORD_WIDTH
            _put(b_buf, 1, 1, "B")
            _put(b_buf, 2, 5, p.get("tax_year") or grp.get("tax_year") or tax_year)
            _put(b_buf, 6, 6, p.get("corrected", " "))
            _put(b_buf, 7, 10, p.get("name_control") or re.sub(r"[^A-Z0-9]", "", p["payee_name"].upper())[:4])
            _put(b_buf, 11, 11, p.get("tin_type", " "))
            _put(b_buf, 12, 20, p["payee_tin"])
            _put(b_buf, 21, 40, p.get("account_number", ""))
            for idx, code in enumerate(B_AMOUNT_CODES):
                val = p["amounts_cents"].get(code, 0)
                c_totals[code] += val
                if val != 0 or code in used_codes_ordered:
                    start = 55 + idx * 12
                    _put(b_buf, start, start + 11, str(val), right=True, fill="0")
            _put(b_buf, 248, 287, p["payee_name"].upper())
            _put(b_buf, 288, 327, p.get("payee_name_2", "").upper())
            _put(b_buf, 368, 407, p.get("payee_address", "").upper())
            _put(b_buf, 448, 487, p.get("payee_city", "").upper())
            _put(b_buf, 488, 489, p.get("payee_state", "").upper())
            _put(b_buf, 490, 498, p.get("payee_zip", ""))
            _put(b_buf, 500, 507, str(seq), right=True, fill="0")
            if p.get("second_tin_notice"):
                _put(b_buf, 544, 544, p["second_tin_notice"])
            if p.get("direct_sales"):
                _put(b_buf, 547, 547, p["direct_sales"])
            if p.get("fatca"):
                _put(b_buf, 548, 548, p["fatca"])
            if p.get("state_tax_cents"):
                _put(b_buf, 723, 734, str(p["state_tax_cents"]), right=True, fill="0")
            if p.get("local_tax_cents"):
                _put(b_buf, 735, 746, str(p["local_tax_cents"]), right=True, fill="0")
            if p.get("combined_fed_state_code"):
                _put(b_buf, 747, 748, p["combined_fed_state_code"])
                cfs_buckets.setdefault(p["combined_fed_state_code"], []).append(p)
            records.append("".join(b_buf))
            seq += 1

        # C record
        c_buf = [" "] * RECORD_WIDTH
        _put(c_buf, 1, 1, "C")
        _put(c_buf, 2, 9, str(len(payees)), right=True, fill="0")
        for idx, code in enumerate(C_CONTROL_CODES):
            tot = c_totals.get(code, 0)
            if tot != 0 or code in used_codes_ordered:
                start = 16 + idx * 18
                _put(c_buf, start, start + 17, str(tot), right=True, fill="0")
        _put(c_buf, 500, 507, str(seq), right=True, fill="0")
        records.append("".join(c_buf))
        seq += 1

        # Optional K state total records
        for cfs_code in sorted(cfs_buckets.keys()):
            st_payees = cfs_buckets[cfs_code]
            k_buf = [" "] * RECORD_WIDTH
            _put(k_buf, 1, 1, "K")
            _put(k_buf, 2, 9, str(len(st_payees)), right=True, fill="0")
            for idx, code in enumerate(C_CONTROL_CODES):
                k_tot = sum(sp["amounts_cents"].get(code, 0) for sp in st_payees)
                if k_tot != 0 or code in used_codes_ordered:
                    start = 16 + idx * 18
                    _put(k_buf, start, start + 17, str(k_tot), right=True, fill="0")
            _put(k_buf, 500, 507, str(seq), right=True, fill="0")
            st_tax = sum(sp.get("state_tax_cents", 0) for sp in st_payees)
            loc_tax = sum(sp.get("local_tax_cents", 0) for sp in st_payees)
            if st_tax:
                _put(k_buf, 707, 724, str(st_tax), right=True, fill="0")
            if loc_tax:
                _put(k_buf, 725, 742, str(loc_tax), right=True, fill="0")
            _put(k_buf, 747, 748, cfs_code)
            records.append("".join(k_buf))
            seq += 1

    # F record
    f_buf = [" "] * RECORD_WIDTH
    _put(f_buf, 1, 1, "F")
    _put(f_buf, 2, 9, str(len(groups)), right=True, fill="0")
    _put(f_buf, 10, 30, "0" * 21)
    _put(f_buf, 50, 57, str(total_payees), right=True, fill="0")
    _put(f_buf, 500, 507, str(seq), right=True, fill="0")
    records.append("".join(f_buf))

    return "\r\n".join(records) + "\r\n"


def _resolve_csv_box_mapping(form_type: str, headers: list[str]) -> dict[str, str]:
    """Map CSV column headers to Pub. 1220 B-record amount codes for a given form type."""
    mapping: dict[str, str] = {}
    defs = FORM_BOX_DEFINITIONS.get(form_type, {})
    header_by_code = {hdr.lower(): code for code, (hdr, _lbl) in defs.items()}

    for col in headers:
        low = col.strip().lower()
        if low in header_by_code:
            mapping[col] = header_by_code[low]
            continue
        m_generic = re.match(r"^payment\s+amount\s+code\s+([1-9a-g])$", low, re.IGNORECASE)
        if m_generic:
            mapping[col] = m_generic.group(1).upper()
            continue
        # Match prefix like "Box 1a ..." or "Box 4 ..."
        for code, (hdr, _lbl) in defs.items():
            box_prefix = hdr.split(" ", 2)[:2]
            if len(box_prefix) == 2 and low.startswith(" ".join(box_prefix).lower()):
                mapping[col] = code
                break
    return mapping


def iris_csv_to_fire(
    csv_text: str,
    *,
    transmitter_tin: str = "000000001",
    tcc: str = "00001",
    transmitter_name: str = "VERGEDOCS FILER",
    test_file: bool = True,
    strict_tin: bool | None = None,
) -> tuple[str, FireParseResult]:
    """Convert an IRS IRIS CSV back into validated 750-byte IRS Pub. 1220 FIRE records."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise IrisExchangeError("empty_csv", "IRIS CSV input is empty or missing header row.")

    rows = list(reader)
    if not rows:
        raise IrisExchangeError("no_payee_rows", "IRIS CSV contains header row only and zero payee rows.")

    t_tin = _normalize_tin_digits(transmitter_tin, field_label="Transmitter TIN")
    if strict_tin or (strict_tin is None and not test_file):
        t_ok, t_code, t_msg = validate_tin(t_tin, "1", strict=True)
        if not t_ok:
            raise IrisExchangeError(t_code, t_msg)

    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    headers = list(reader.fieldnames)
    box_map_cache: dict[str, dict[str, str]] = {}

    for idx, row in enumerate(rows, start=2):
        tax_year = (row.get("Tax Year") or "2026").strip()
        form_type = (row.get("Form Type") or "").strip().upper()
        if form_type not in FORM_TO_RETURN_TYPE:
            raise IrisExchangeError(
                "unsupported_form",
                f"Row {idx}: unsupported Form Type {form_type!r}. Supported: {', '.join(SUPPORTED_1099_FORMS)}.",
            )

        payer_tin = _normalize_tin_digits(row.get("Payer TIN", ""), field_label=f"Row {idx} Payer TIN")
        payee_tin = _normalize_tin_digits(row.get("Recipient TIN", ""), field_label=f"Row {idx} Recipient TIN")
        tin_type_raw = (row.get("Recipient TIN Type") or "").strip().upper()
        tin_type_code = _TIN_LABEL_TO_CODE.get(tin_type_raw, " ")

        if strict_tin or (strict_tin is None and not test_file):
            p_ok, p_code, p_msg = validate_tin(payer_tin, "1", strict=True)
            if not p_ok:
                raise IrisExchangeError(p_code, f"Row {idx} Payer TIN: {p_msg}")
            r_ok, r_code, r_msg = validate_tin(payee_tin, tin_type_code.strip(), strict=True)
            if not r_ok:
                raise IrisExchangeError(r_code, f"Row {idx} Recipient TIN: {r_msg}")

        payer_name = (row.get("Payer Name") or "").strip()
        if not payer_name:
            raise IrisExchangeError("missing_payer_name", f"Row {idx}: missing Payer Name.")
        payee_name = (row.get("Recipient Name") or "").strip()
        if not payee_name:
            raise IrisExchangeError("missing_payee_name", f"Row {idx}: missing Recipient Name.")

        if form_type not in box_map_cache:
            box_map_cache[form_type] = _resolve_csv_box_mapping(form_type, headers)
        box_map = box_map_cache[form_type]

        amounts_cents: dict[str, int] = {}
        for col_name, amt_code in box_map.items():
            raw_val = row.get(col_name, "")
            if raw_val and raw_val.strip():
                amounts_cents[amt_code] = _dollars_to_cents(raw_val, field_label=f"Row {idx} {col_name}")

        gkey = (tax_year, form_type, payer_tin)
        if gkey not in grouped:
            grouped[gkey] = {
                "tax_year": tax_year,
                "form_type": form_type,
                "payer_tin": payer_tin,
                "payer_name": payer_name,
                "payer_name_2": (row.get("Payer Name Line 2") or "").strip(),
                "payer_address": (row.get("Payer Address") or "").strip(),
                "payer_city": (row.get("Payer City") or "").strip(),
                "payer_state": (row.get("Payer State") or "").strip(),
                "payer_zip": (row.get("Payer ZIP Code") or "").strip(),
                "payer_phone": (row.get("Payer Phone") or "").strip(),
                "payees": [],
            }

        corr_raw = (row.get("Corrected Return Indicator") or "").strip().upper()
        corr_char = "G" if corr_raw in {"G", "C", "1", "X", "TRUE", "YES"} else " "
        grouped[gkey]["payees"].append(
            {
                "tax_year": tax_year,
                "corrected": corr_char,
                "name_control": (row.get("Recipient Name Control") or "").strip().upper(),
                "tin_type": tin_type_code,
                "payee_tin": payee_tin,
                "account_number": (row.get("Account Number") or "").strip(),
                "payee_name": payee_name,
                "payee_name_2": (row.get("Recipient Name Line 2") or "").strip(),
                "payee_address": (row.get("Recipient Address") or "").strip(),
                "payee_city": (row.get("Recipient City") or "").strip(),
                "payee_state": (row.get("Recipient State") or "").strip(),
                "payee_zip": (row.get("Recipient ZIP Code") or "").strip(),
                "amounts_cents": amounts_cents,
                "direct_sales": "1" if (row.get("Direct Sales Indicator") or "").strip().upper() in {"X", "1", "TRUE"} else "",
                "second_tin_notice": "2" if (row.get("Second TIN Notice") or "").strip().upper() in {"X", "2", "TRUE"} else "",
                "fatca": "1" if (row.get("FATCA Filing Requirement") or "").strip().upper() in {"X", "1", "TRUE"} else "",
                "state_tax_cents": _dollars_to_cents(row.get("State Income Tax Withheld", ""), field_label=f"Row {idx} State Tax"),
                "local_tax_cents": _dollars_to_cents(row.get("Local Income Tax Withheld", ""), field_label=f"Row {idx} Local Tax"),
                "combined_fed_state_code": (row.get("Combined Fed State Code") or "").strip(),
            }
        )

    first_grp = next(iter(grouped.values()))
    fire_text = _build_fire_records_from_groups(
        tax_year=first_grp["tax_year"],
        transmitter_tin=t_tin,
        tcc=tcc,
        transmitter_name=transmitter_name,
        company_name=first_grp["payer_name"],
        company_address=first_grp["payer_address"],
        company_city=first_grp["payer_city"],
        company_state=first_grp["payer_state"],
        company_zip=first_grp["payer_zip"],
        test_file=test_file,
        groups=list(grouped.values()),
    )
    parsed = parse_fire_text(fire_text, source_name="iris_csv_converted.txt", strict_tin=strict_tin)
    return fire_text, parsed


def _xml_child_text(parent: ET.Element, tag_local: str) -> str:
    for child in parent:
        local = child.tag.rsplit("}", 1)[-1]
        if local == tag_local:
            return (child.text or "").strip()
    return ""


def _xml_child_elem(parent: ET.Element, tag_local: str) -> ET.Element | None:
    for child in parent:
        local = child.tag.rsplit("}", 1)[-1]
        if local == tag_local:
            return child
    return None


def iris_xml_to_fire(
    xml_text: str,
    *,
    strict_tin: bool | None = None,
) -> tuple[str, FireParseResult]:
    """Convert an IRS IRIS XML transmission back into validated 750-byte Pub. 1220 FIRE records."""
    if not xml_text or not xml_text.strip():
        raise IrisExchangeError("empty_xml", "IRIS XML input is empty.")
    lowered = xml_text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise IrisExchangeError("unsafe_xml", "XML DTD/ENTITY declarations are rejected for security.")

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise IrisExchangeError("invalid_xml", f"Malformed IRIS XML: {exc}") from exc

    tax_year = (root.attrib.get("taxYear") or "2026").strip()
    test_file = root.attrib.get("testFile", "true").strip().lower() in {"1", "true", "yes"}

    tx_el = _xml_child_elem(root, "Transmitter")
    t_tin_raw = _xml_child_text(tx_el, "TransmitterTIN") if tx_el is not None else "000000001"
    t_tin = _normalize_tin_digits(t_tin_raw or "000000001", field_label="TransmitterTIN")
    tcc = _xml_child_text(tx_el, "TCC") if tx_el is not None else "00001"
    tx_name = _xml_child_text(tx_el, "TransmitterName") if tx_el is not None else "VERGEDOCS FILER"
    comp_name = _xml_child_text(tx_el, "CompanyName") if tx_el is not None else tx_name
    comp_addr = _xml_child_text(tx_el, "CompanyAddress") if tx_el is not None else ""
    comp_city = _xml_child_text(tx_el, "CompanyCity") if tx_el is not None else ""
    comp_state = _xml_child_text(tx_el, "CompanyState") if tx_el is not None else ""
    comp_zip = _xml_child_text(tx_el, "CompanyZIP") if tx_el is not None else ""

    groups: list[dict[str, Any]] = []
    for child in root:
        if child.tag.rsplit("}", 1)[-1] != "PayerGroup":
            continue
        form_type = (child.attrib.get("formType") or "").strip().upper()
        if form_type not in FORM_TO_RETURN_TYPE:
            raise IrisExchangeError("unsupported_form", f"Unsupported PayerGroup formType: {form_type!r}")
        grp_year = (child.attrib.get("taxYear") or tax_year).strip()

        payer_el = _xml_child_elem(child, "Payer")
        if payer_el is None:
            raise IrisExchangeError("missing_payer", "PayerGroup missing <Payer> element.")
        p_tin = _normalize_tin_digits(_xml_child_text(payer_el, "TIN"), field_label="Payer TIN")

        returns_el = _xml_child_elem(child, "Returns")
        if returns_el is None:
            raise IrisExchangeError("missing_returns", "PayerGroup missing <Returns> element.")

        payees: list[dict[str, Any]] = []
        for ret_el in returns_el:
            rec_el = _xml_child_elem(ret_el, "Recipient")
            if rec_el is None:
                raise IrisExchangeError("missing_recipient", "Return element missing <Recipient>.")
            r_tin = _normalize_tin_digits(_xml_child_text(rec_el, "TIN"), field_label="Recipient TIN")
            tin_label = _xml_child_text(rec_el, "TINType").upper()
            tin_code = _TIN_LABEL_TO_CODE.get(tin_label, " ")

            amounts_cents: dict[str, int] = {}
            amts_el = _xml_child_elem(ret_el, "Amounts")
            if amts_el is not None:
                for amt_el in amts_el:
                    code = (amt_el.attrib.get("code") or "").strip().upper()
                    if code in B_AMOUNT_CODES and (amt_el.text or "").strip():
                        amounts_cents[code] = _dollars_to_cents(amt_el.text or "", field_label=f"Amount code {code}")

            st_el = _xml_child_elem(ret_el, "StateLocal")
            cfs_code = _xml_child_text(st_el, "CombinedFedStateCode") if st_el is not None else ""
            st_tax = _dollars_to_cents(_xml_child_text(st_el, "StateTaxWithheld"), field_label="StateTaxWithheld") if st_el is not None else 0
            loc_tax = _dollars_to_cents(_xml_child_text(st_el, "LocalTaxWithheld"), field_label="LocalTaxWithheld") if st_el is not None else 0

            corr_flag = ret_el.attrib.get("corrected", "false").strip().lower() in {"1", "true", "yes", "g", "c"}
            payees.append(
                {
                    "tax_year": grp_year,
                    "corrected": "G" if corr_flag else " ",
                    "name_control": _xml_child_text(rec_el, "NameControl").upper(),
                    "tin_type": tin_code,
                    "payee_tin": r_tin,
                    "account_number": _xml_child_text(rec_el, "AccountNumber"),
                    "payee_name": _xml_child_text(rec_el, "Name1"),
                    "payee_name_2": _xml_child_text(rec_el, "Name2"),
                    "payee_address": _xml_child_text(rec_el, "Address"),
                    "payee_city": _xml_child_text(rec_el, "City"),
                    "payee_state": _xml_child_text(rec_el, "State").upper(),
                    "payee_zip": _xml_child_text(rec_el, "ZIP"),
                    "amounts_cents": amounts_cents,
                    "state_tax_cents": st_tax,
                    "local_tax_cents": loc_tax,
                    "combined_fed_state_code": cfs_code,
                }
            )

        if not payees:
            raise IrisExchangeError("empty_returns", "PayerGroup <Returns> contains zero payee returns.")

        groups.append(
            {
                "tax_year": grp_year,
                "form_type": form_type,
                "payer_tin": p_tin,
                "payer_name_control": _xml_child_text(payer_el, "NameControl").upper(),
                "payer_name": _xml_child_text(payer_el, "Name1"),
                "payer_name_2": _xml_child_text(payer_el, "Name2"),
                "payer_address": _xml_child_text(payer_el, "Address"),
                "payer_city": _xml_child_text(payer_el, "City"),
                "payer_state": _xml_child_text(payer_el, "State").upper(),
                "payer_zip": _xml_child_text(payer_el, "ZIP"),
                "payer_phone": _xml_child_text(payer_el, "Phone"),
                "payees": payees,
            }
        )

    if not groups:
        raise IrisExchangeError("missing_payer_groups", "IRIS XML contains zero <PayerGroup> elements.")

    fire_text = _build_fire_records_from_groups(
        tax_year=tax_year,
        transmitter_tin=t_tin,
        tcc=tcc,
        transmitter_name=tx_name,
        company_name=comp_name,
        company_address=comp_addr,
        company_city=comp_city,
        company_state=comp_state,
        company_zip=comp_zip,
        test_file=test_file,
        groups=groups,
    )
    parsed = parse_fire_text(fire_text, source_name="iris_xml_converted.txt", strict_tin=strict_tin)
    return fire_text, parsed


# ---------------------------------------------------------------------------
# IRS IRIS Taxpayer Portal 100-Return Auto-Batcher (Tax Year 2026)
# ---------------------------------------------------------------------------

IRIS_PORTAL_DEFAULT_MAX_PER_FILE = 100

IRIS_PORTAL_BASE_HEADERS: tuple[str, ...] = (
    "Tax Year",
    "Form Type",
    "Corrected Return Indicator",
    "Payer TIN",
    "Payer Name",
    "Payer Name Line 2",
    "Payer Address",
    "Payer City",
    "Payer State",
    "Payer ZIP Code",
    "Payer Phone",
    "Recipient TIN Type",
    "Recipient TIN",
    "Recipient Name Control",
    "Recipient Name",
    "Recipient Name Line 2",
    "Recipient Address",
    "Recipient City",
    "Recipient State",
    "Recipient ZIP Code",
    "Account Number",
)

IRIS_PORTAL_EXTRA_HEADERS: tuple[str, ...] = (
    "Direct Sales Indicator",
    "Second TIN Notice",
    "FATCA Filing Requirement",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code",
)


def _form_filename_slug(form_type: str) -> str:
    """Convert a form type like '1099-NEC' to '1099_nec'."""
    slug = re.sub(r"[^a-z0-9]+", "_", form_type.strip().lower()).strip("_")
    return slug or "1099"


def _normalize_batch_records(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_payees: int | None = None,
) -> tuple[str, list[tuple[PayerRecord, PayeeRecord]]]:
    if isinstance(records, FireParseResult):
        source_name = records.source_name
        pairs = records.all_payees
    else:
        source_name = "<records>"
        pairs = list(records)
    if max_payees is not None:
        pairs = pairs[: max(0, int(max_payees))]
    return source_name, pairs


def _render_single_form_batch_csv(
    form_type: str,
    batch_pairs: list[tuple[PayerRecord, PayeeRecord]],
    *,
    mask_tins: bool = False,
    default_tax_year: str = "2026",
) -> tuple[str, int]:
    """Render one <=100-row Tax Year 2026 IRIS CSV for a single 1099 form type."""
    defs = FORM_BOX_DEFINITIONS.get(form_type, {})
    if defs:
        box_columns = [(code, header) for code, (header, _lbl) in defs.items()]
    else:
        box_columns = [("1", "Payment Amount Code 1"), ("4", "Payment Amount Code 4")]

    headers = list(IRIS_PORTAL_BASE_HEADERS) + [hdr for _code, hdr in box_columns] + list(IRIS_PORTAL_EXTRA_HEADERS)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(headers)

    batch_box_cents = 0
    for payer, payee in batch_pairs:
        payer_tin_out = mask_tin(payer.payer_tin, "1") if mask_tins else payer.payer_tin
        payee_tin_out = mask_tin(payee.payee_tin, payee.tin_type) if mask_tins else payee.payee_tin

        row = [
            payee.payment_year or payer.payment_year or default_tax_year,
            payer.form_type,
            payee.corrected_indicator,
            payer_tin_out,
            payer.payer_name_1,
            payer.payer_name_2,
            payer.payer_address,
            payer.payer_city,
            payer.payer_state,
            payer.payer_zip,
            payer.payer_phone,
            TIN_TYPE_LABELS.get(payee.tin_type, payee.tin_type),
            payee_tin_out,
            payee.name_control,
            payee.payee_name_1,
            payee.payee_name_2,
            payee.payee_address,
            payee.payee_city,
            payee.payee_state,
            payee.payee_zip,
            payee.account_number,
        ]

        active_set = set(payer.amount_codes)
        for code, _hdr in box_columns:
            val_cents = payee.amounts_cents.get(code, 0)
            if val_cents > 0:
                batch_box_cents += val_cents
            if val_cents != 0 or code in active_set:
                row.append(format_cents(val_cents))
            else:
                row.append("")

        row.extend(
            [
                "X" if payee.direct_sales_indicator == "1" else "",
                "X" if payee.second_tin_notice == "2" else "",
                "X" if payee.fatca_indicator == "1" else "",
                format_cents(payee.state_tax_withheld_cents) if payee.state_tax_withheld_cents else "",
                format_cents(payee.local_tax_withheld_cents) if payee.local_tax_withheld_cents else "",
                payee.combined_fed_state_code,
            ]
        )
        writer.writerow(row)

    return buf.getvalue(), batch_box_cents


def render_iris_portal_batches(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
) -> tuple[dict[str, str], dict[str, Any]]:
    """Group returns by 1099 form type and split into <=100-row IRIS Portal CSVs in memory.

    Returns ``(csv_files_by_name, manifest_dict)``. Zero temporary files are created.
    """
    if max_per_file <= 0:
        raise ValueError("max_per_file must be a positive integer.")

    source_name, all_pairs = _normalize_batch_records(records, max_payees=max_payees)

    by_form: dict[str, list[tuple[PayerRecord, PayeeRecord]]] = {}
    for payer, payee in all_pairs:
        form_type = (payer.form_type or payee.form_type or "UNKNOWN").strip().upper()
        by_form.setdefault(form_type, []).append((payer, payee))

    csv_files: dict[str, str] = {}
    batch_entries: list[dict[str, Any]] = []
    forms_summary: dict[str, dict[str, Any]] = {}
    grand_total_cents = 0

    for form_type, pairs in by_form.items():
        slug = _form_filename_slug(form_type)
        chunks = [pairs[i : i + max_per_file] for i in range(0, len(pairs), max_per_file)]
        form_filenames: list[str] = []
        form_total_cents = 0

        for idx, chunk in enumerate(chunks, start=1):
            filename = f"iris_{slug}_batch_{idx:03d}.csv"
            csv_text, batch_cents = _render_single_form_batch_csv(
                form_type,
                chunk,
                mask_tins=mask_tins,
                default_tax_year=target_tax_year,
            )
            csv_files[filename] = csv_text
            form_filenames.append(filename)
            form_total_cents += batch_cents
            grand_total_cents += batch_cents

            digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
            chunk_years = sorted(
                {(payee.payment_year or payer.payment_year or target_tax_year) for payer, payee in chunk}
            )
            batch_entries.append(
                {
                    "filename": filename,
                    "form_type": form_type,
                    "batch_index": idx,
                    "batch_count_for_form": len(chunks),
                    "row_count": len(chunk),
                    "tax_years": chunk_years,
                    "total_box_amount_cents": batch_cents,
                    "total_box_amount_usd": format_cents(batch_cents),
                    "total_box_amount_formatted": format_currency(batch_cents),
                    "sha256": digest,
                }
            )

        forms_summary[form_type] = {
            "return_count": len(pairs),
            "batch_count": len(chunks),
            "files": form_filenames,
            "total_box_amount_cents": form_total_cents,
            "total_box_amount_usd": format_cents(form_total_cents),
            "total_box_amount_formatted": format_currency(form_total_cents),
        }

    manifest: dict[str, Any] = {
        "product": "VergeDocs 1099 Converter",
        "version": "1.0.0",
        "source_file": source_name,
        "target_tax_year": target_tax_year,
        "iris_portal_limit_per_file": max_per_file,
        "tins_masked": mask_tins,
        "total_returns": len(all_pairs),
        "total_batches": len(batch_entries),
        "total_box_amount_cents": grand_total_cents,
        "total_box_amount_usd": format_cents(grand_total_cents),
        "total_box_amount_formatted": format_currency(grand_total_cents),
        "forms": forms_summary,
        "batches": batch_entries,
    }
    return csv_files, manifest


def export_iris_portal_batches(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    out_dir: str | Path,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    *,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
) -> dict[str, Any]:
    """Export IRS IRIS Taxpayer Portal <=100-row CSV batches + batch_manifest.json to out_dir."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    csv_files, manifest = render_iris_portal_batches(
        records,
        max_per_file=max_per_file,
        mask_tins=mask_tins,
        max_payees=max_payees,
        target_tax_year=target_tax_year,
    )

    for filename, csv_text in csv_files.items():
        (target_dir / filename).write_text(csv_text, encoding="utf-8", newline="")

    manifest_path = target_dir / "batch_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def render_iris_portal_batches_zip(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
) -> tuple[bytes, dict[str, Any]]:
    """Package all <=100-row IRIS Portal CSV batches + batch_manifest.json into an in-memory ZIP."""
    csv_files, manifest = render_iris_portal_batches(
        records,
        max_per_file=max_per_file,
        mask_tins=mask_tins,
        max_payees=max_payees,
        target_tax_year=target_tax_year,
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, csv_text in csv_files.items():
            zf.writestr(filename, csv_text.encode("utf-8"))
        zf.writestr("batch_manifest.json", (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return buf.getvalue(), manifest
