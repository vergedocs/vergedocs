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
import unicodedata
import xml.etree.ElementTree as ET
from xml.parsers import expat
import zipfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape as _raw_xml_escape
from xml.sax.saxutils import quoteattr as _xml_quoteattr

from fire_parser import (
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    CFSF_STATE_TO_CODE,
    CORRECTED_QUARANTINE_FILENAME,
    FORM_BOX_DEFINITIONS,
    FORM_FATCA_POSITION,
    FORM_TO_RETURN_TYPE,
    IRIS_CSV_BASE_HEADERS,
    IRIS_CSV_EXTRA_HEADERS_1099K,
    IRIS_CSV_EXTRA_HEADERS_1099R,
    IRIS_CSV_EXTRA_HEADERS_DEFAULT,
    IRIS_PORTAL_TEMPLATE_HEADERS,
    LEGACY_FORM_BOX_DEFINITIONS,
    RECORD_WIDTH,
    TIN_TYPE_LABELS,
    FireParseResult,
    PayeeRecord,
    PayerRecord,
    build_iris_csv_row,
    build_iris_portal_csv_row,
    format_cents,
    format_currency,
    format_payer_iris_fields,
    format_recipient_iris_fields,
    get_iris_portal_headers,
    infer_payer_tin_type,
    is_corrected_payee,
    mask_tin,
    parse_fire_text,
    redact_tins_in_text,
    render_corrected_quarantine_csv,
    sanitize_csv_cell,
    select_iris_extra_headers,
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
    """Raised when an IRIS CSV or XML payload cannot be converted to valid IRS FIRE.

    Automatically redacts any raw SSN/EIN/TIN values from diagnostic error messages.
    """

    def __init__(self, code: str, message: str) -> None:
        safe_message = redact_tins_in_text(message)
        super().__init__(safe_message)
        self.code = code
        self.message = safe_message


_UNICODE_ASCII_MAP = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u00a0": " ",
        "\u2026": "...",
        "\u2022": "-",
        "\u00b7": "-",
    }
)


def normalize_fire_ascii(text: str) -> str:
    """Transliterate Unicode punctuation and diacritics into clean IRS Pub. 1220 ASCII."""
    if not text:
        return ""
    translated = text.translate(_UNICODE_ASCII_MAP)
    decomposed = unicodedata.normalize("NFKD", translated)
    return decomposed.encode("ascii", "ignore").decode("ascii")


def _format_fire_amount(val: int, width: int, *, field_label: str = "amount") -> str:
    """Format an integer cent amount for fixed-width Pub. 1220 slots (leftmost '-' if negative).

    Raises IrisExchangeError on overflow instead of silently right-truncating digits.
    """
    if val < 0:
        formatted = "-" + str(abs(val)).rjust(width - 1, "0")
    else:
        formatted = str(val).rjust(width, "0")
    if len(formatted) > width:
        raise IrisExchangeError(
            "amount_overflow",
            f"{field_label} cent amount ({val}) exceeds Pub. 1220 {width}-byte fixed-width capacity.",
        )
    return formatted


def _dollars_to_cents(raw: str, *, field_label: str = "amount", allow_negative: bool = False) -> int:
    text = (raw or "").strip().replace("$", "").replace(",", "")
    if not text:
        return 0
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise IrisExchangeError("invalid_amount", f"Invalid decimal amount for {field_label}: {raw!r}") from exc
    cents = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if cents < 0 and not allow_negative:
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
        shown = mask_tin(cleaned) if cleaned else "<blank>"
        raise IrisExchangeError(
            "invalid_tin",
            f"{field_label} must be 9 numeric digits (got {shown!r}, length {len(digits)}).",
        )
    return digits


def _put(buf: list[str], start_1based: int, end_1based: int, value: str, *, right: bool = False, fill: str = " ") -> None:
    width = end_1based - start_1based + 1
    ascii_val = normalize_fire_ascii(value or "")
    clipped = ascii_val[:width]
    formatted = clipped.rjust(width, fill) if right else clipped.ljust(width, fill)
    buf[start_1based - 1 : end_1based] = list(formatted)


def _xml_tag_safe(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", name.replace(" ", "").replace("-", ""))
    return cleaned or "Item"


_RE_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")


def _xml_escape(val: str, entities: dict[str, str] | None = None) -> str:
    """Escape XML text after stripping illegal XML 1.0 control characters."""
    cleaned = _RE_XML_ILLEGAL.sub("", val or "")
    if entities:
        return _raw_xml_escape(cleaned, entities)
    return _raw_xml_escape(cleaned)


def _xml_attr(val: str) -> str:
    """Return a double-quoted, properly escaped XML attribute literal (escaping &, <, >, \", ')."""
    escaped = _xml_escape(val or "", {'"': "&quot;", "'": "&apos;"})
    return f'"{escaped}"'


# ---------------------------------------------------------------------------
# FIRE -> VergeDocs IRIS Exchange XML Renderer (Pub. 5718-aligned structure)
# Note: Structured local exchange XML — NOT an IRS A2A XSD-validated envelope.
# ---------------------------------------------------------------------------

IRS_IR_NAMESPACE = "urn:us:gov:treasury:irs:ir"
VERGEDOCS_XML_SCHEMA_PROFILE = "vergedocs-iris-exchange-v1"


def render_iris_xml(
    result: FireParseResult,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
) -> tuple[str, int]:
    """Render parsed IRS Pub. 1220 FIRE records into structured VergeDocs IRIS Exchange XML.

    Uses Pub. 5718-aligned element naming for local interchange and round-trip FIRE
    reconstruction; explicitly marks `schemaProfile="vergedocs-iris-exchange-v1"` and
    `a2aXsdValidated="false"` rather than claiming official IRS A2A XSD validation.
    """
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!-- VergeDocs IRIS Exchange XML (Pub. 5718-aligned exchange structure; not IRS A2A XSD-validated) -->",
    ]
    tx = result.transmitter
    tax_year = tx.payment_year if tx else (result.payer_groups[0].payer.payment_year if result.payer_groups else "2026")
    t_tin = (
        mask_tin(tx.transmitter_tin, "1") if (tx and mask_tins) else (tx.transmitter_tin if tx else "")
    )
    is_test = bool(tx and tx.test_file_indicator == "T")
    t_test = "true" if is_test else "false"
    test_cd = "T" if is_test else "P"

    lines.append(
        f"<IRTransmission xmlns={_xml_quoteattr(IRS_IR_NAMESPACE)} "
        f'schemaVersion="1.0" schemaProfile={_xml_attr(VERGEDOCS_XML_SCHEMA_PROFILE)} '
        f'a2aXsdValidated="false" taxYear={_xml_attr(tax_year)} testFile={_xml_attr(t_test)}>'
    )
    lines.append("  <IRTransmissionManifest>")
    lines.append(f"    <TaxYr>{_xml_escape(tax_year)}</TaxYr>")
    lines.append(f"    <TestCd>{test_cd}</TestCd>")
    lines.append("    <TransmitterDetail>")
    lines.append(f"      <TIN>{_xml_escape(t_tin)}</TIN>")
    lines.append(f"      <TCC>{_xml_escape(tx.tcc if tx else '')}</TCC>")
    lines.append(f"      <TransmitterName>{_xml_escape(tx.transmitter_name if tx else '')}</TransmitterName>")
    lines.append(f"      <CompanyName>{_xml_escape(tx.company_name if tx else '')}</CompanyName>")
    lines.append(f"      <Address>{_xml_escape(tx.company_address if tx else '')}</Address>")
    lines.append(f"      <City>{_xml_escape(tx.company_city if tx else '')}</City>")
    lines.append(f"      <State>{_xml_escape(tx.company_state if tx else '')}</State>")
    lines.append(f"      <ZIP>{_xml_escape(tx.company_zip if tx else '')}</ZIP>")
    lines.append("    </TransmitterDetail>")
    lines.append("  </IRTransmissionManifest>")

    exported = 0
    for group in result.payer_groups:
        if max_payees is not None and exported >= max_payees:
            break
        payer = group.payer
        payer_fields = format_payer_iris_fields(payer, mask_tins=mask_tins)
        form_defs = FORM_BOX_DEFINITIONS.get(payer.form_type, {})
        form_tag = _xml_tag_safe(f"Form{payer.form_type}")

        lines.append(
            f"  <IRSubmission formType={_xml_attr(payer.form_type)} "
            f"returnTypeCode={_xml_attr(payer.return_type_code)} "
            f"taxYear={_xml_attr(payer.payment_year or tax_year)} "
            f"amountCodes={_xml_attr(payer.amount_codes)}>"
        )
        lines.append("    <IssuerDetail>")
        lines.append(f"      <TINType>{_xml_escape(payer_fields['tin_type'])}</TINType>")
        lines.append(f"      <TIN>{_xml_escape(payer_fields['tin'])}</TIN>")
        lines.append(f"      <NameControl>{_xml_escape(payer.payer_name_control)}</NameControl>")
        if payer_fields["business_name_1"]:
            lines.append(f"      <BusinessNameLine1Txt>{_xml_escape(payer_fields['business_name_1'])}</BusinessNameLine1Txt>")
        if payer_fields["business_name_2"]:
            lines.append(f"      <BusinessNameLine2Txt>{_xml_escape(payer_fields['business_name_2'])}</BusinessNameLine2Txt>")
        if payer_fields["first_name"]:
            lines.append(f"      <PersonFirstNm>{_xml_escape(payer_fields['first_name'])}</PersonFirstNm>")
        if payer_fields["middle_name"]:
            lines.append(f"      <PersonMiddleNm>{_xml_escape(payer_fields['middle_name'])}</PersonMiddleNm>")
        if payer_fields["last_name"]:
            lines.append(f"      <PersonLastNm>{_xml_escape(payer_fields['last_name'])}</PersonLastNm>")
        if payer_fields["suffix"]:
            lines.append(f"      <SuffixNm>{_xml_escape(payer_fields['suffix'])}</SuffixNm>")
        lines.append(f"      <Address>{_xml_escape(payer.payer_address)}</Address>")
        lines.append(f"      <City>{_xml_escape(payer.payer_city)}</City>")
        lines.append(f"      <State>{_xml_escape(payer.payer_state)}</State>")
        lines.append(f"      <ZIP>{_xml_escape(payer.payer_zip)}</ZIP>")
        if payer.payer_phone:
            lines.append(f"      <Phone>{_xml_escape(payer.payer_phone)}</Phone>")
        lines.append("    </IssuerDetail>")
        lines.append("    <Returns>")

        for payee in group.payees:
            if max_payees is not None and exported >= max_payees:
                break
            rec_fields = format_recipient_iris_fields(payee, mask_tins=mask_tins)
            corr_code = payee.corrected_indicator.strip().upper()
            corr = "true" if corr_code in {"G", "C"} else "false"
            corr_attr = f" correctedCode={_xml_attr(corr_code)}" if corr_code in {"G", "C"} else ""
            lines.append(f"      <{form_tag} corrected={_xml_attr(corr)}{corr_attr}>")
            lines.append("        <RecipientDetail>")
            lines.append(f"          <TINType>{_xml_escape(rec_fields['tin_type'])}</TINType>")
            lines.append(f"          <TIN>{_xml_escape(rec_fields['tin'])}</TIN>")
            lines.append(f"          <NameControl>{_xml_escape(payee.name_control)}</NameControl>")
            if rec_fields["business_name_1"]:
                lines.append(
                    f"          <BusinessNameLine1Txt>{_xml_escape(rec_fields['business_name_1'])}</BusinessNameLine1Txt>"
                )
            if rec_fields["business_name_2"]:
                lines.append(
                    f"          <BusinessNameLine2Txt>{_xml_escape(rec_fields['business_name_2'])}</BusinessNameLine2Txt>"
                )
            if rec_fields["first_name"]:
                lines.append(f"          <PersonFirstNm>{_xml_escape(rec_fields['first_name'])}</PersonFirstNm>")
            if rec_fields["middle_name"]:
                lines.append(f"          <PersonMiddleNm>{_xml_escape(rec_fields['middle_name'])}</PersonMiddleNm>")
            if rec_fields["last_name"]:
                lines.append(f"          <PersonLastNm>{_xml_escape(rec_fields['last_name'])}</PersonLastNm>")
            if rec_fields["suffix"]:
                lines.append(f"          <SuffixNm>{_xml_escape(rec_fields['suffix'])}</SuffixNm>")
            if payee.foreign_country_indicator:
                lines.append(
                    f"          <ForeignCountryInd>{_xml_escape(payee.foreign_country_indicator)}</ForeignCountryInd>"
                )
            lines.append(f"          <Address>{_xml_escape(payee.payee_address)}</Address>")
            lines.append(f"          <City>{_xml_escape(payee.payee_city)}</City>")
            lines.append(f"          <State>{_xml_escape(payee.payee_state)}</State>")
            lines.append(f"          <ZIP>{_xml_escape(payee.payee_zip)}</ZIP>")
            lines.append(f"          <AccountNumber>{_xml_escape(payee.account_number)}</AccountNumber>")
            lines.append("        </RecipientDetail>")
            lines.append("        <Amounts>")
            for code in B_AMOUNT_CODES:
                cents = payee.amounts_cents.get(code, 0)
                if cents != 0:
                    header_name = form_defs.get(code, (f"Amount Code {code}", ""))[0]
                    lines.append(
                        f"          <Amount code={_xml_attr(code)} box={_xml_attr(header_name)}>"
                        f"{format_cents(cents)}</Amount>"
                    )
            lines.append("        </Amounts>")
            if payer.form_type == "1099-R" and (
                payee.distribution_code
                or payee.taxable_amount_not_determined
                or payee.ira_sep_simple_indicator
                or payee.total_distribution_indicator
            ):
                lines.append("        <Form1099RDetail>")
                if payee.distribution_code:
                    lines.append(
                        f"          <DistributionCode>{_xml_escape(payee.distribution_code)}</DistributionCode>"
                    )
                if payee.taxable_amount_not_determined:
                    lines.append(
                        f"          <TaxableAmountNotDetermined>{_xml_escape(payee.taxable_amount_not_determined)}</TaxableAmountNotDetermined>"
                    )
                if payee.ira_sep_simple_indicator:
                    lines.append(
                        f"          <IRASEPSIMPLEInd>{_xml_escape(payee.ira_sep_simple_indicator)}</IRASEPSIMPLEInd>"
                    )
                if payee.total_distribution_indicator:
                    lines.append(
                        f"          <TotalDistributionInd>{_xml_escape(payee.total_distribution_indicator)}</TotalDistributionInd>"
                    )
                lines.append("        </Form1099RDetail>")
            if payer.form_type == "1099-K" and (
                payee.filer_type_indicator or payee.payment_type_indicator
            ):
                lines.append("        <Form1099KDetail>")
                if payee.filer_type_indicator:
                    lines.append(
                        f"          <FilerTypeInd>{_xml_escape(payee.filer_type_indicator)}</FilerTypeInd>"
                    )
                if payee.payment_type_indicator:
                    lines.append(
                        f"          <PaymentTypeInd>{_xml_escape(payee.payment_type_indicator)}</PaymentTypeInd>"
                    )
                lines.append("        </Form1099KDetail>")
            if payee.direct_sales_indicator or payee.second_tin_notice or payee.fatca_indicator:
                lines.append("        <Indicators>")
                if payee.direct_sales_indicator:
                    lines.append(
                        f"          <DirectSalesInd>{_xml_escape(payee.direct_sales_indicator)}</DirectSalesInd>"
                    )
                if payee.second_tin_notice:
                    lines.append(
                        f"          <SecondTINNotice>{_xml_escape(payee.second_tin_notice)}</SecondTINNotice>"
                    )
                if payee.fatca_indicator:
                    lines.append(f"          <FATCAInd>{_xml_escape(payee.fatca_indicator)}</FATCAInd>")
                lines.append("        </Indicators>")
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
        lines.append("  </IRSubmission>")

    lines.append("</IRTransmission>")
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
            if p.get("office_code"):
                _put(b_buf, 41, 44, p["office_code"])
            for idx, code in enumerate(B_AMOUNT_CODES):
                val = p["amounts_cents"].get(code, 0)
                c_totals[code] += val
                if val != 0 or code in used_codes_ordered:
                    start = 55 + idx * 12
                    _put(
                        b_buf,
                        start,
                        start + 11,
                        _format_fire_amount(val, 12, field_label=f"B-record Payment Amount {code}"),
                    )
            if p.get("foreign_country_indicator"):
                _put(b_buf, 287, 287, p["foreign_country_indicator"])
            _put(b_buf, 288, 327, p["payee_name"].upper())
            _put(b_buf, 328, 367, p.get("payee_name_2", "").upper())
            _put(b_buf, 368, 407, p.get("payee_address", "").upper())
            _put(b_buf, 448, 487, p.get("payee_city", "").upper())
            _put(b_buf, 488, 489, p.get("payee_state", "").upper())
            _put(b_buf, 490, 498, p.get("payee_zip", ""))
            _put(b_buf, 500, 507, str(seq), right=True, fill="0")
            if p.get("second_tin_notice"):
                _put(b_buf, 544, 544, p["second_tin_notice"])
            if form_type == "1099-R":
                if p.get("distribution_code"):
                    _put(b_buf, 545, 546, p["distribution_code"].upper())
                if p.get("taxable_amount_not_determined"):
                    _put(b_buf, 547, 547, p["taxable_amount_not_determined"])
                if p.get("ira_sep_simple_indicator"):
                    _put(b_buf, 548, 548, p["ira_sep_simple_indicator"])
                if p.get("total_distribution_indicator"):
                    _put(b_buf, 549, 549, p["total_distribution_indicator"])
            elif form_type == "1099-K":
                if p.get("filer_type_indicator"):
                    _put(b_buf, 547, 547, p["filer_type_indicator"])
                if p.get("payment_type_indicator"):
                    _put(b_buf, 548, 548, p["payment_type_indicator"])
                if p.get("number_of_payment_transactions"):
                    _put(b_buf, 549, 561, str(p["number_of_payment_transactions"]), right=True, fill="0")
                if p.get("merchant_category_code"):
                    _put(b_buf, 605, 608, p["merchant_category_code"])
                if p.get("pse_name"):
                    _put(b_buf, 609, 648, p["pse_name"].upper())
                if p.get("pse_phone"):
                    _put(b_buf, 649, 663, p["pse_phone"])
            else:
                if form_type in {"1099-NEC", "1099-MISC"} and p.get("direct_sales"):
                    _put(b_buf, 547, 547, p["direct_sales"])
                if form_type == "1099-B":
                    if p.get("date_sold_or_disposed"):
                        _put(b_buf, 548, 555, p["date_sold_or_disposed"])
                    if p.get("cusip_number"):
                        _put(b_buf, 556, 568, p["cusip_number"])
                    if p.get("property_description"):
                        _put(b_buf, 569, 607, p["property_description"].upper())
                    if p.get("date_acquired"):
                        _put(b_buf, 608, 615, p["date_acquired"])
                fatca_pos = FORM_FATCA_POSITION.get(form_type)
                if fatca_pos is not None and p.get("fatca"):
                    _put(b_buf, fatca_pos, fatca_pos, p["fatca"])
            if p.get("state_tax_cents"):
                _put(
                    b_buf,
                    723,
                    734,
                    _format_fire_amount(p["state_tax_cents"], 12, field_label="B-record State Tax Withheld"),
                )
            if p.get("local_tax_cents"):
                _put(
                    b_buf,
                    735,
                    746,
                    _format_fire_amount(p["local_tax_cents"], 12, field_label="B-record Local Tax Withheld"),
                )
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
                _put(
                    c_buf,
                    start,
                    start + 17,
                    _format_fire_amount(tot, 18, field_label=f"C-record Control Total {code}"),
                )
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
                    _put(
                        k_buf,
                        start,
                        start + 17,
                        _format_fire_amount(k_tot, 18, field_label=f"K-record Control Total {code}"),
                    )
            _put(k_buf, 500, 507, str(seq), right=True, fill="0")
            st_tax = sum(sp.get("state_tax_cents", 0) for sp in st_payees)
            loc_tax = sum(sp.get("local_tax_cents", 0) for sp in st_payees)
            if st_tax:
                _put(
                    k_buf,
                    707,
                    724,
                    _format_fire_amount(st_tax, 18, field_label="K-record State Tax Withheld"),
                )
            if loc_tax:
                _put(
                    k_buf,
                    725,
                    742,
                    _format_fire_amount(loc_tax, 18, field_label="K-record Local Tax Withheld"),
                )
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


# Non-monetary Box-prefixed columns in official IRS Pub. 5717 IRIS CSV templates that must NEVER
# be mistaken for Pub. 1220 monetary Payment Amount slots by prefix matching.
_NON_MONETARY_BOX_HEADERS_LOWER: frozenset[str] = frozenset(
    {
        "box 2 - payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale",
        "box 7 - direct sales of $5,000 or more of consumer products to a recipient for resale",
        "box 7 - foreign country or u.s. territory",
        "box 14 - tax-exempt and tax credit bond cusip no.",
        "box 8 - foreign country or u.s. possession",
        "box 2b - taxable amount not determined",
        "box 2b taxable amount not determined",
        "box 2b - total distribution",
        "box 2b total distribution",
        "box 7 - distribution code(s)",
        "box 7 distribution code",
        "box 7 ira/sep/simple",
        "box 8 - other/percentage",
        "box 9a - your percentage of total distribution",
        "box 11 - 1st year of designated roth contributions",
        "box 13 - date of payment",
        "box 2 - merchant category code",
        "box 3 - number of payment transactions",
        "box 1a - description of property",
        "box 1b - date acquired",
        "box 1c - date sold or disposed",
    }
)


def _resolve_csv_box_mapping(form_type: str, headers: list[str]) -> dict[str, str]:
    """Map official IRS IRIS CSV or legacy summary CSV headers to Pub. 1220 B-record amount codes."""
    mapping: dict[str, str] = {}
    defs = FORM_BOX_DEFINITIONS.get(form_type, {})
    legacy_defs = LEGACY_FORM_BOX_DEFINITIONS.get(form_type, {})
    header_by_code: dict[str, str] = {}
    for code, (hdr, _lbl) in defs.items():
        header_by_code[hdr.lower()] = code
        header_by_code[hdr.replace(" - ", " ").lower()] = code
    for code, lhdr in legacy_defs.items():
        header_by_code[lhdr.lower()] = code

    for col in headers:
        low = col.strip().lower()
        if low in _NON_MONETARY_BOX_HEADERS_LOWER:
            continue
        if low in header_by_code:
            mapping[col] = header_by_code[low]
            continue
        m_generic = re.match(r"^payment\s+amount\s+code\s+([1-9a-hj])$", low, re.IGNORECASE)
        if m_generic:
            mapping[col] = m_generic.group(1).upper()
            continue
        # Match word-bounded prefix like "Box 1 ..." or "Box 1a - ..." without colliding Box 10 with Box 1
        for code, (hdr, _lbl) in defs.items():
            box_prefix = hdr.split(" ", 2)[:2]
            if len(box_prefix) == 2 and box_prefix[0].lower() == "box":
                pat = r"^" + re.escape(box_prefix[0].lower()) + r"\s+" + re.escape(box_prefix[1].lower()) + r"(?:\s*-|\b)"
                if re.match(pat, low):
                    mapping[col] = code
                    break
    return mapping


def _first_row_val(row: dict[str, Any], *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def _extract_csv_payer_name(row: dict[str, Any]) -> tuple[str, str]:
    biz1 = _first_row_val(
        row,
        "Payer Business or Entity Name Line 1",
        "Filer Business or Entity Name Line 1",
    )
    biz2 = _first_row_val(
        row,
        "Payer Business or Entity Name Line 2",
        "Filer Business or Entity Name Line 2",
        "Payer Name Line 2",
    )
    if biz1:
        return biz1, biz2
    parts = [
        _first_row_val(row, "Payer First Name", "Filer First Name"),
        _first_row_val(row, "Payer Middle Name", "Filer Middle Name"),
        _first_row_val(row, "Payer Last Name (Surname)", "Filer Last Name (Surname)", "Payer Last Name"),
        _first_row_val(row, "Payer Suffix", "Filer Suffix"),
    ]
    person = " ".join(p for p in parts if p).strip()
    if person:
        return person, ""
    return _first_row_val(row, "Payer Name"), biz2


def _extract_csv_recipient_name(row: dict[str, Any]) -> tuple[str, str]:
    biz1 = _first_row_val(
        row,
        "Recipient Business or Entity Name Line 1",
        "Payee Business or Entity Name Line 1",
    )
    biz2 = _first_row_val(
        row,
        "Recipient Business or Entity Name Line 2",
        "Payee Business or Entity Name Line 2",
        "Recipient Name Line 2",
    )
    if biz1:
        return biz1, biz2
    parts = [
        _first_row_val(row, "Recipient First Name", "Payee First Name"),
        _first_row_val(row, "Recipient Middle Name", "Payee Middle Name"),
        _first_row_val(row, "Recipient Last Name (Surname)", "Payee Last Name (Surname)", "Recipient Last Name"),
        _first_row_val(row, "Recipient Suffix", "Payee Suffix"),
    ]
    person = " ".join(p for p in parts if p).strip()
    if person:
        return person, ""
    return _first_row_val(row, "Recipient Name"), biz2


def _iris_date_to_fire_yyyymmdd(raw: str) -> str:
    s = (raw or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if m:
        return f"{m.group(3)}{int(m.group(1)):02d}{int(m.group(2)):02d}"
    return s


def _parse_1099k_filer_type_from_csv(val: str) -> str:
    up = (val or "").strip().upper()
    if up in {"P", "1"} or "PSE" in up:
        return "1"
    if up in {"E", "2"} or "EPF" in up:
        return "2"
    return up[:1]


def _parse_1099k_payment_type_from_csv(val: str) -> str:
    up = (val or "").strip().upper()
    if up in {"P", "1"} or "CARD" in up:
        return "1"
    if up in {"T", "2"} or "THIRD" in up:
        return "2"
    return up[:1]


def _parse_cfsf_code_from_row(row: dict[str, Any]) -> str:
    legacy = (row.get("Combined Fed State Code") or "").strip()
    if legacy:
        return legacy
    iris_cfsf = _first_row_val(
        row,
        "Combined Federal/State Filing (CF/SF) Check all states that apply.",
        "Combined Federal/State Filing",
    )
    if not iris_cfsf:
        return ""
    first_tok = iris_cfsf.replace('"', "").split(",")[0].strip().upper()
    if len(first_tok) == 2 and first_tok.isdigit():
        return first_tok
    return CFSF_STATE_TO_CODE.get(first_tok, "")


def iris_csv_to_fire(
    csv_text: str,
    *,
    transmitter_tin: str = "000000001",
    tcc: str = "00001",
    transmitter_name: str = "VERGEDOCS FILER",
    test_file: bool = False,
    strict_tin: bool | None = None,
) -> tuple[str, FireParseResult]:
    """Convert an official IRS IRIS Portal CSV (or legacy summary CSV) back into 750-byte Pub. 1220 FIRE records."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise IrisExchangeError("empty_csv", "IRIS CSV input is empty or missing header row.")

    rows = list(reader)
    if not rows:
        raise IrisExchangeError("no_payee_rows", "IRIS CSV contains header row only and zero payee rows.")

    tin_cols_check = (
        "Payer Taxpayer ID Number",
        "Filer Taxpayer ID Number",
        "Payer TIN",
        "Recipient Taxpayer ID Number",
        "Payee Taxpayer ID Number",
        "Recipient TIN",
    )
    # Reject masked preview CSVs immediately before validating transmitter defaults.
    for idx, row in enumerate(rows, start=2):
        for col in tin_cols_check:
            val = (row.get(col) or "").strip()
            if "*" in val:
                raise IrisExchangeError(
                    "masked_tin_not_allowed",
                    f"Row {idx} {col} contains masked characters ({val!r}); a licensed unmasked export is required for IRS FIRE filing.",
                )

    t_tin = _normalize_tin_digits(transmitter_tin, field_label="Transmitter TIN")
    enforce_strict = bool(strict_tin) if strict_tin is not None else (not test_file)
    if enforce_strict:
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

        raw_payer_tin = _first_row_val(row, "Payer Taxpayer ID Number", "Filer Taxpayer ID Number", "Payer TIN")
        raw_payee_tin = _first_row_val(row, "Recipient Taxpayer ID Number", "Payee Taxpayer ID Number", "Recipient TIN")
        payer_tin = _normalize_tin_digits(raw_payer_tin, field_label=f"Row {idx} Payer TIN")
        payee_tin = _normalize_tin_digits(raw_payee_tin, field_label=f"Row {idx} Recipient TIN")
        tin_type_raw = _first_row_val(row, "Recipient TIN Type", "Payee TIN Type").upper()
        tin_type_code = _TIN_LABEL_TO_CODE.get(tin_type_raw, " ")

        if enforce_strict:
            p_ok, p_code, p_msg = validate_tin(payer_tin, "", strict=True)
            if not p_ok:
                raise IrisExchangeError(p_code, f"Row {idx} Payer TIN: {p_msg}")
            r_ok, r_code, r_msg = validate_tin(payee_tin, tin_type_code.strip(), strict=True)
            if not r_ok:
                raise IrisExchangeError(r_code, f"Row {idx} Recipient TIN: {r_msg}")

        payer_name, payer_name_2 = _extract_csv_payer_name(row)
        if not payer_name:
            raise IrisExchangeError("missing_payer_name", f"Row {idx}: missing Payer Name.")
        payee_name, payee_name_2 = _extract_csv_recipient_name(row)
        if not payee_name:
            raise IrisExchangeError("missing_payee_name", f"Row {idx}: missing Recipient Name.")

        if form_type not in box_map_cache:
            box_map_cache[form_type] = _resolve_csv_box_mapping(form_type, headers)
        box_map = box_map_cache[form_type]

        amounts_cents: dict[str, int] = {}
        for col_name, amt_code in box_map.items():
            raw_val = row.get(col_name, "")
            if raw_val and raw_val.strip():
                # 1099-B permits negative losses on non-withholding slots only (NEVER Code '4').
                allow_neg_slot = form_type == "1099-B" and amt_code != "4"
                amounts_cents[amt_code] = _dollars_to_cents(
                    raw_val,
                    field_label=f"Row {idx} {col_name}",
                    allow_negative=allow_neg_slot,
                )

        gkey = (tax_year, form_type, payer_tin)
        if gkey not in grouped:
            grouped[gkey] = {
                "tax_year": tax_year,
                "form_type": form_type,
                "payer_tin": payer_tin,
                "payer_name": payer_name,
                "payer_name_2": payer_name_2,
                "payer_address": _first_row_val(row, "Payer Address Line 1", "Filer Address Line 1", "Payer Address"),
                "payer_city": _first_row_val(row, "Payer City/Town", "Filer City/Town", "Payer City"),
                "payer_state": _first_row_val(
                    row, "Payer State/Province/Territory", "Filer State/Province/Territory", "Payer State"
                ),
                "payer_zip": _first_row_val(row, "Payer ZIP/Postal Code", "Filer ZIP/Postal Code", "Payer ZIP Code"),
                "payer_phone": _first_row_val(row, "Payer Phone", "Filer Phone"),
                "payees": [],
            }

        corr_raw = _first_row_val(row, "Corrected", "Correction Code", "Corrected Return Indicator").upper()
        if corr_raw == "C":
            corr_char = "C"
        elif corr_raw in {"Y", "YES", "G", "1", "X", "TRUE"}:
            corr_char = "G"
        else:
            corr_char = " "

        foreign_raw = _first_row_val(row, "Foreign Country Indicator").upper()
        rec_country = _first_row_val(row, "Recipient Country", "Payee Country").upper()
        if foreign_raw in {"1", "Y", "YES", "TRUE", "X"}:
            foreign_ind = "1"
        elif ("Recipient Country" in row or "Payee Country" in row) and rec_country != "US":
            foreign_ind = "1"
        else:
            foreign_ind = ""

        direct_sales_raw = _first_row_val(
            row,
            "Box 2 - Payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale",
            "Box 7 - Direct sales of $5,000 or more of consumer products to a recipient for resale",
            "Direct Sales Indicator",
        ).upper()
        second_tin_raw = _first_row_val(row, "2nd TIN Notice", "Second TIN Notice").upper()
        fatca_raw = _first_row_val(row, "FATCA Filing Requirements", "FATCA Filing Requirement").upper()
        tax_not_det_raw = _first_row_val(
            row, "Box 2b - Taxable amount not determined", "Box 2b Taxable Amount Not Determined"
        ).upper()
        ira_raw = _first_row_val(row, "IRA/SEP/SIMPLE", "Box 7 IRA/SEP/SIMPLE").upper()
        tot_dist_raw = _first_row_val(row, "Box 2b - Total distribution", "Box 2b Total Distribution").upper()
        dist_code = _first_row_val(row, "Box 7 - Distribution code(s)", "Box 7 Distribution Code").upper()

        filer_type_raw = _first_row_val(
            row,
            "Check to indicate if FILER is a (an)",
            "Filer Type Indicator",
            "Type of Filer Indicator",
        )
        payment_type_raw = _first_row_val(
            row,
            "Check to indicate transactions reported are",
            "Payment Type Indicator",
            "Type of Payment Indicator",
        )

        st_tax_raw = _first_row_val(row, "State 1 - State Tax Withheld", "State Income Tax Withheld")
        loc_tax_raw = _first_row_val(row, "State 1 - Local income tax withheld", "Local Income Tax Withheld")

        grouped[gkey]["payees"].append(
            {
                "tax_year": tax_year,
                "corrected": corr_char,
                "name_control": (row.get("Recipient Name Control") or "").strip().upper(),
                "tin_type": tin_type_code,
                "payee_tin": payee_tin,
                "account_number": _first_row_val(row, "Form Account Number", "Account Number"),
                "office_code": _first_row_val(row, "Office Code"),
                "foreign_country_indicator": foreign_ind,
                "payee_name": payee_name,
                "payee_name_2": payee_name_2,
                "payee_address": _first_row_val(row, "Recipient Address Line 1", "Payee Address Line 1", "Recipient Address"),
                "payee_city": _first_row_val(row, "Recipient City/Town", "Payee City/Town", "Recipient City"),
                "payee_state": _first_row_val(
                    row, "Recipient State/Province/Territory", "Payee State/Province/Territory", "Recipient State"
                ),
                "payee_zip": _first_row_val(
                    row, "Recipient ZIP/Postal Code", "Payee ZIP/Postal Code", "Recipient ZIP Code"
                ),
                "amounts_cents": amounts_cents,
                "direct_sales": "1" if direct_sales_raw in {"X", "1", "Y", "YES", "TRUE"} else "",
                "second_tin_notice": "2" if second_tin_raw in {"X", "2", "Y", "YES", "TRUE"} else "",
                "fatca": "1" if fatca_raw in {"X", "1", "Y", "YES", "TRUE"} else "",
                "distribution_code": dist_code,
                "taxable_amount_not_determined": "1" if tax_not_det_raw in {"Y", "YES", "1", "X", "TRUE"} else "",
                "ira_sep_simple_indicator": "1" if ira_raw in {"Y", "YES", "1", "X", "TRUE"} else "",
                "total_distribution_indicator": "1" if tot_dist_raw in {"Y", "YES", "1", "X", "TRUE"} else "",
                "filer_type_indicator": _parse_1099k_filer_type_from_csv(filer_type_raw) if form_type == "1099-K" else "",
                "payment_type_indicator": _parse_1099k_payment_type_from_csv(payment_type_raw) if form_type == "1099-K" else "",
                "number_of_payment_transactions": _first_row_val(row, "Box 3 - Number of payment transactions") if form_type == "1099-K" else "",
                "merchant_category_code": _first_row_val(row, "Box 2 - Merchant category code") if form_type == "1099-K" else "",
                "pse_name": _first_row_val(row, "Payment Settlement Entity (PSE) Name Line 1") if form_type == "1099-K" else "",
                "pse_phone": _first_row_val(row, "Payment Settlement Entity (PSE) Phone Number International Number") if form_type == "1099-K" else "",
                "date_sold_or_disposed": _iris_date_to_fire_yyyymmdd(_first_row_val(row, "Box 1c - Date sold or disposed")) if form_type == "1099-B" else "",
                "cusip_number": _first_row_val(row, "CUSIP Number") if form_type == "1099-B" else "",
                "property_description": _first_row_val(row, "Box 1a - Description of property") if form_type == "1099-B" else "",
                "date_acquired": _iris_date_to_fire_yyyymmdd(_first_row_val(row, "Box 1b - Date acquired")) if form_type == "1099-B" else "",
                "state_tax_cents": _dollars_to_cents(st_tax_raw, field_label=f"Row {idx} State Tax"),
                "local_tax_cents": _dollars_to_cents(loc_tax_raw, field_label=f"Row {idx} Local Tax"),
                "combined_fed_state_code": _parse_cfsf_code_from_row(row),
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


def _xml_first_elem(parent: ET.Element | None, *tag_locals: str) -> ET.Element | None:
    if parent is None:
        return None
    for tag in tag_locals:
        found = _xml_child_elem(parent, tag)
        if found is not None:
            return found
    return None


def _extract_xml_party_name(el: ET.Element) -> tuple[str, str]:
    biz1 = _xml_child_text(el, "BusinessNameLine1Txt") or _xml_child_text(el, "Name1")
    biz2 = _xml_child_text(el, "BusinessNameLine2Txt") or _xml_child_text(el, "Name2")
    if biz1:
        return biz1, biz2
    parts = [
        _xml_child_text(el, "PersonFirstNm"),
        _xml_child_text(el, "PersonMiddleNm"),
        _xml_child_text(el, "PersonLastNm"),
        _xml_child_text(el, "SuffixNm"),
    ]
    person = " ".join(p for p in parts if p).strip()
    return person, biz2


def safe_parse_xml(xml_text: str | bytes) -> ET.Element:
    """Parse XML strictly in memory with expat parser-level DTD/ENTITY rejection across all encodings."""

    class _UnsafeXmlError(Exception):
        pass

    def _forbid_dtd(*_args: Any, **_kwargs: Any) -> None:
        raise _UnsafeXmlError("XML DTD/ENTITY declarations are rejected for security.")

    tb = ET.TreeBuilder()
    if isinstance(xml_text, str):
        payload = xml_text.encode("utf-8")
        parser = expat.ParserCreate(encoding="utf-8", namespace_separator="}")
    else:
        payload = xml_text
        parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = _forbid_dtd
    parser.EntityDeclHandler = _forbid_dtd
    parser.UnparsedEntityDeclHandler = _forbid_dtd
    parser.ExternalEntityRefHandler = _forbid_dtd
    parser.NotationDeclHandler = _forbid_dtd

    def _clark(name: str) -> str:
        if "}" in name:
            ns, local = name.rsplit("}", 1)
            return f"{{{ns}}}{local}"
        return name

    def _start(tag: str, attrs: dict[str, str]) -> None:
        tb.start(_clark(tag), {_clark(k): v for k, v in attrs.items()})

    def _end(tag: str) -> None:
        tb.end(_clark(tag))

    parser.StartElementHandler = _start
    parser.EndElementHandler = _end
    parser.CharacterDataHandler = tb.data

    try:
        parser.Parse(payload, True)
        root = tb.close()
    except _UnsafeXmlError as exc:
        raise IrisExchangeError("unsafe_xml", str(exc)) from exc
    except expat.ExpatError as exc:
        raise IrisExchangeError("invalid_xml", f"Malformed IRIS XML: {exc}") from exc
    if root is None:
        raise IrisExchangeError("empty_xml", "IRIS XML input is empty.")
    return root


def iris_xml_to_fire(
    xml_text: str,
    *,
    strict_tin: bool | None = None,
) -> tuple[str, FireParseResult]:
    """Convert an IRS Pub. 5718 (or legacy) IRIS XML transmission back into validated 750-byte Pub. 1220 FIRE records."""
    if not xml_text or not xml_text.strip():
        raise IrisExchangeError("empty_xml", "IRIS XML input is empty.")
    root = safe_parse_xml(xml_text)

    manifest_el = _xml_child_elem(root, "IRTransmissionManifest")
    tax_year = (
        root.attrib.get("taxYear")
        or (_xml_child_text(manifest_el, "TaxYr") if manifest_el is not None else "")
        or "2026"
    ).strip()
    test_cd = _xml_child_text(manifest_el, "TestCd").upper() if manifest_el is not None else ""
    if "testFile" in root.attrib:
        test_file = root.attrib.get("testFile", "false").strip().lower() in {"1", "true", "yes", "t"}
    elif test_cd:
        test_file = test_cd == "T"
    else:
        test_file = False

    enforce_strict = bool(strict_tin) if strict_tin is not None else (not test_file)

    tx_el = _xml_first_elem(manifest_el, "TransmitterDetail")
    if tx_el is None:
        tx_el = _xml_first_elem(root, "TransmitterDetail", "Transmitter")
    t_tin_raw = (
        (_xml_child_text(tx_el, "TIN") or _xml_child_text(tx_el, "TransmitterTIN"))
        if tx_el is not None
        else "000000001"
    )
    t_tin = _normalize_tin_digits(t_tin_raw or "000000001", field_label="TransmitterTIN")
    if enforce_strict:
        t_ok, t_code, t_msg = validate_tin(t_tin, "1", strict=True)
        if not t_ok:
            raise IrisExchangeError(t_code, f"Transmitter TIN: {t_msg}")

    tcc = _xml_child_text(tx_el, "TCC") if tx_el is not None else "00001"
    tx_name = _xml_child_text(tx_el, "TransmitterName") if tx_el is not None else "VERGEDOCS FILER"
    comp_name = _xml_child_text(tx_el, "CompanyName") if tx_el is not None else tx_name
    comp_addr = (
        (_xml_child_text(tx_el, "Address") or _xml_child_text(tx_el, "CompanyAddress"))
        if tx_el is not None
        else ""
    )
    comp_city = (
        (_xml_child_text(tx_el, "City") or _xml_child_text(tx_el, "CompanyCity"))
        if tx_el is not None
        else ""
    )
    comp_state = (
        (_xml_child_text(tx_el, "State") or _xml_child_text(tx_el, "CompanyState"))
        if tx_el is not None
        else ""
    )
    comp_zip = (
        (_xml_child_text(tx_el, "ZIP") or _xml_child_text(tx_el, "CompanyZIP"))
        if tx_el is not None
        else ""
    )

    groups: list[dict[str, Any]] = []
    for child in root:
        local_tag = child.tag.rsplit("}", 1)[-1]
        if local_tag not in {"IRSubmission", "PayerGroup"}:
            continue
        form_type = (child.attrib.get("formType") or "").strip().upper()
        if form_type not in FORM_TO_RETURN_TYPE:
            raise IrisExchangeError("unsupported_form", f"Unsupported IRSubmission formType: {form_type!r}")
        grp_year = (child.attrib.get("taxYear") or tax_year).strip()

        payer_el = _xml_first_elem(child, "IssuerDetail", "Payer")
        if payer_el is None:
            raise IrisExchangeError("missing_payer", "IRSubmission missing <IssuerDetail> element.")
        p_tin = _normalize_tin_digits(_xml_child_text(payer_el, "TIN"), field_label="Payer TIN")
        if enforce_strict:
            p_ok, p_code, p_msg = validate_tin(p_tin, "", strict=True)
            if not p_ok:
                raise IrisExchangeError(p_code, f"Issuer/Payer TIN: {p_msg}")

        payer_name_1, payer_name_2 = _extract_xml_party_name(payer_el)

        returns_el = _xml_child_elem(child, "Returns")
        if returns_el is None:
            raise IrisExchangeError("missing_returns", "IRSubmission missing <Returns> element.")

        payees: list[dict[str, Any]] = []
        for ret_el in returns_el:
            rec_el = _xml_first_elem(ret_el, "RecipientDetail", "Recipient")
            if rec_el is None:
                raise IrisExchangeError("missing_recipient", "Return element missing <RecipientDetail>.")
            r_tin = _normalize_tin_digits(_xml_child_text(rec_el, "TIN"), field_label="Recipient TIN")
            tin_label = _xml_child_text(rec_el, "TINType").upper()
            tin_code = _TIN_LABEL_TO_CODE.get(tin_label, " ")
            if enforce_strict:
                r_ok, r_code, r_msg = validate_tin(r_tin, tin_code.strip(), strict=True)
                if not r_ok:
                    raise IrisExchangeError(r_code, f"Recipient TIN: {r_msg}")

            rec_name_1, rec_name_2 = _extract_xml_party_name(rec_el)

            amounts_cents: dict[str, int] = {}
            amts_el = _xml_child_elem(ret_el, "Amounts")
            if amts_el is not None:
                for amt_el in amts_el:
                    code = (amt_el.attrib.get("code") or "").strip().upper()
                    if code in B_AMOUNT_CODES and (amt_el.text or "").strip():
                        # 1099-B permits negative losses on non-withholding slots only (NEVER Code '4').
                        allow_neg_slot = form_type == "1099-B" and code != "4"
                        amounts_cents[code] = _dollars_to_cents(
                            amt_el.text or "",
                            field_label=f"Amount code {code}",
                            allow_negative=allow_neg_slot,
                        )

            r_el = _xml_child_elem(ret_el, "Form1099RDetail")
            k_el = _xml_child_elem(ret_el, "Form1099KDetail")
            ind_el = _xml_child_elem(ret_el, "Indicators")
            st_el = _xml_child_elem(ret_el, "StateLocal")
            cfs_code = _xml_child_text(st_el, "CombinedFedStateCode") if st_el is not None else ""
            st_tax = _dollars_to_cents(_xml_child_text(st_el, "StateTaxWithheld"), field_label="StateTaxWithheld") if st_el is not None else 0
            loc_tax = _dollars_to_cents(_xml_child_text(st_el, "LocalTaxWithheld"), field_label="LocalTaxWithheld") if st_el is not None else 0

            corr_code_attr = (ret_el.attrib.get("correctedCode") or "").strip().upper()
            corr_flag = ret_el.attrib.get("corrected", "false").strip().lower() in {"1", "true", "yes", "y", "g", "c"}
            if corr_code_attr in {"G", "C"}:
                resolved_corr = corr_code_attr
            elif corr_flag:
                resolved_corr = "G"
            else:
                resolved_corr = " "
            payees.append(
                {
                    "tax_year": grp_year,
                    "corrected": resolved_corr,
                    "name_control": _xml_child_text(rec_el, "NameControl").upper(),
                    "tin_type": tin_code,
                    "payee_tin": r_tin,
                    "account_number": _xml_child_text(rec_el, "AccountNumber"),
                    "foreign_country_indicator": _xml_child_text(rec_el, "ForeignCountryInd"),
                    "payee_name": rec_name_1,
                    "payee_name_2": rec_name_2,
                    "payee_address": _xml_child_text(rec_el, "Address"),
                    "payee_city": _xml_child_text(rec_el, "City"),
                    "payee_state": _xml_child_text(rec_el, "State").upper(),
                    "payee_zip": _xml_child_text(rec_el, "ZIP"),
                    "amounts_cents": amounts_cents,
                    "distribution_code": _xml_child_text(r_el, "DistributionCode").upper() if r_el is not None else "",
                    "taxable_amount_not_determined": _xml_child_text(r_el, "TaxableAmountNotDetermined") if r_el is not None else "",
                    "ira_sep_simple_indicator": _xml_child_text(r_el, "IRASEPSIMPLEInd") if r_el is not None else "",
                    "total_distribution_indicator": _xml_child_text(r_el, "TotalDistributionInd") if r_el is not None else "",
                    "filer_type_indicator": _xml_child_text(k_el, "FilerTypeInd") if k_el is not None else "",
                    "payment_type_indicator": _xml_child_text(k_el, "PaymentTypeInd") if k_el is not None else "",
                    "direct_sales": _xml_child_text(ind_el, "DirectSalesInd") if ind_el is not None else "",
                    "second_tin_notice": _xml_child_text(ind_el, "SecondTINNotice") if ind_el is not None else "",
                    "fatca": _xml_child_text(ind_el, "FATCAInd") if ind_el is not None else "",
                    "state_tax_cents": st_tax,
                    "local_tax_cents": loc_tax,
                    "combined_fed_state_code": cfs_code,
                }
            )

        if not payees:
            raise IrisExchangeError("empty_returns", "IRSubmission <Returns> contains zero payee returns.")

        groups.append(
            {
                "tax_year": grp_year,
                "form_type": form_type,
                "payer_tin": p_tin,
                "payer_name_control": _xml_child_text(payer_el, "NameControl").upper(),
                "payer_name": payer_name_1,
                "payer_name_2": payer_name_2,
                "payer_address": _xml_child_text(payer_el, "Address"),
                "payer_city": _xml_child_text(payer_el, "City"),
                "payer_state": _xml_child_text(payer_el, "State").upper(),
                "payer_zip": _xml_child_text(payer_el, "ZIP"),
                "payer_phone": _xml_child_text(payer_el, "Phone"),
                "payees": payees,
            }
        )

    if not groups:
        raise IrisExchangeError("missing_payer_groups", "IRIS XML contains zero <IRSubmission> elements.")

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
IRIS_PORTAL_MAX_PER_FILE = 100

IRIS_PORTAL_BASE_HEADERS: tuple[str, ...] = IRIS_CSV_BASE_HEADERS
IRIS_PORTAL_EXTRA_HEADERS: tuple[str, ...] = IRIS_CSV_EXTRA_HEADERS_DEFAULT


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
    csv_format: str = "iris",
) -> tuple[str, int]:
    """Render one <=100-row official IRS Pub. 5717 IRIS CSV for a single (tax_year, payer_tin, form_type) batch."""
    if csv_format == "legacy":
        ldefs = LEGACY_FORM_BOX_DEFINITIONS.get(form_type, {})
        if ldefs:
            box_columns = [(code, header) for code, header in ldefs.items()]
        else:
            box_columns = [("1", "Payment Amount Code 1"), ("4", "Payment Amount Code 4")]
        extra_headers = select_iris_extra_headers({form_type})
        headers = list(IRIS_CSV_BASE_HEADERS) + [hdr for _code, hdr in box_columns] + list(extra_headers)
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(headers)

        batch_box_cents = 0
        for payer, payee in batch_pairs:
            row, row_cents = build_iris_csv_row(
                payer,
                payee,
                box_columns,
                mask_tins=mask_tins,
                default_tax_year=default_tax_year,
                extra_headers=extra_headers,
            )
            batch_box_cents += row_cents
            writer.writerow([sanitize_csv_cell(cell) for cell in row])
        return buf.getvalue(), batch_box_cents

    portal_headers = get_iris_portal_headers([form_type])
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(list(portal_headers))

    batch_box_cents = 0
    for payer, payee in batch_pairs:
        row, row_cents = build_iris_portal_csv_row(
            payer,
            payee,
            portal_headers,
            mask_tins=mask_tins,
            default_tax_year=default_tax_year,
        )
        batch_box_cents += row_cents
        writer.writerow([sanitize_csv_cell(cell) for cell in row])

    return buf.getvalue(), batch_box_cents


def render_iris_portal_batches(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
    csv_format: str = "iris",
) -> tuple[dict[str, str], dict[str, Any]]:
    """Group original returns strictly by (tax_year, payer_tin, form_type) and split into <=100-row IRIS Portal CSVs.

    Automatically quarantines Corrected ('G'/'C') returns into ``corrected_records_use_iris_urid_or_a2a.csv``
    because IRS IRIS Taxpayer Portal strictly forbids CSV uploads of Corrected 1099s.

    Returns ``(csv_files_by_name, manifest_dict)``. Zero temporary files are created.
    """
    if isinstance(max_per_file, bool) or not isinstance(max_per_file, int) or max_per_file <= 0 or max_per_file > IRIS_PORTAL_MAX_PER_FILE:
        raise ValueError(
            f"max_per_file must be an integer between 1 and {IRIS_PORTAL_MAX_PER_FILE} "
            f"(IRS IRIS Taxpayer Portal hard CSV limit; got {max_per_file!r})."
        )

    source_name, all_pairs = _normalize_batch_records(records, max_payees=max_payees)

    # Partition original returns (eligible for IRIS CSV upload) vs Corrected ('G'/'C') returns (quarantined)
    original_pairs: list[tuple[PayerRecord, PayeeRecord]] = []
    corrected_pairs: list[tuple[PayerRecord, PayeeRecord]] = []
    for payer, payee in all_pairs:
        if is_corrected_payee(payee):
            corrected_pairs.append((payer, payee))
        else:
            original_pairs.append((payer, payee))

    # Strictly bucket original returns by (tax_year, payer_tin, form_type) so separate payers/years NEVER mix.
    buckets: dict[tuple[str, str, str], list[tuple[PayerRecord, PayeeRecord]]] = {}
    form_bucket_counts: dict[str, int] = {}
    for payer, payee in original_pairs:
        eff_year = (payee.payment_year or payer.payment_year or target_tax_year).strip()
        p_tin = (payer.payer_tin or "").strip()
        form_type = (payer.form_type or payee.form_type or "UNKNOWN").strip().upper()
        key = (eff_year, p_tin, form_type)
        if key not in buckets:
            buckets[key] = []
            form_bucket_counts[form_type] = form_bucket_counts.get(form_type, 0) + 1
        buckets[key].append((payer, payee))

    csv_files: dict[str, str] = {}
    batch_entries: list[dict[str, Any]] = []
    forms_summary: dict[str, dict[str, Any]] = {}
    grand_total_cents = 0
    form_group_seq: dict[str, int] = {}

    for (eff_year, p_tin, form_type), pairs in buckets.items():
        slug = _form_filename_slug(form_type)
        chunks = [pairs[i : i + max_per_file] for i in range(0, len(pairs), max_per_file)]
        form_group_seq[form_type] = form_group_seq.get(form_type, 0) + 1
        grp_seq = form_group_seq[form_type]
        multi_bucket_for_form = form_bucket_counts.get(form_type, 1) > 1

        payer_sample = pairs[0][0]
        p_tin_code = "2" if infer_payer_tin_type(payer_sample) == "SSN" else "1"
        p_tin_display = mask_tin(p_tin, p_tin_code) if mask_tins else p_tin

        form_entry = forms_summary.setdefault(
            form_type,
            {
                "return_count": 0,
                "batch_count": 0,
                "files": [],
                "total_box_amount_cents": 0,
                "total_box_amount_usd": "0.00",
                "total_box_amount_formatted": "$0.00",
            },
        )

        for idx, chunk in enumerate(chunks, start=1):
            if multi_bucket_for_form:
                safe_year = re.sub(r"[^0-9A-Za-z]", "", eff_year) or "yr"
                filename = f"iris_{slug}_{safe_year}_p{grp_seq:02d}_batch_{idx:03d}.csv"
            else:
                filename = f"iris_{slug}_batch_{idx:03d}.csv"
            csv_text, batch_cents = _render_single_form_batch_csv(
                form_type,
                chunk,
                mask_tins=mask_tins,
                default_tax_year=target_tax_year,
                csv_format=csv_format,
            )
            csv_files[filename] = csv_text
            form_entry["files"].append(filename)
            form_entry["return_count"] += len(chunk)
            form_entry["batch_count"] += 1
            form_entry["total_box_amount_cents"] += batch_cents
            grand_total_cents += batch_cents

            digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
            batch_entries.append(
                {
                    "filename": filename,
                    "form_type": form_type,
                    "tax_year": eff_year,
                    "tax_years": [eff_year],
                    "payer_tin": p_tin_display,
                    "payer_name": payer_sample.payer_name_1,
                    "batch_index": idx,
                    "batch_count_for_form": len(chunks),
                    "row_count": len(chunk),
                    "total_box_amount_cents": batch_cents,
                    "total_box_amount_usd": format_cents(batch_cents),
                    "total_box_amount_formatted": format_currency(batch_cents),
                    "sha256": digest,
                }
            )

    for form_entry in forms_summary.values():
        tot_cents = form_entry["total_box_amount_cents"]
        form_entry["total_box_amount_usd"] = format_cents(tot_cents)
        form_entry["total_box_amount_formatted"] = format_currency(tot_cents)

    quarantine_file: str | None = None
    if corrected_pairs:
        q_csv, _q_cnt = render_corrected_quarantine_csv(
            corrected_pairs,
            mask_tins=mask_tins,
            default_tax_year=target_tax_year,
        )
        csv_files[CORRECTED_QUARANTINE_FILENAME] = q_csv
        quarantine_file = CORRECTED_QUARANTINE_FILENAME

    manifest: dict[str, Any] = {
        "product": "VergeDocs 1099 Converter",
        "version": "1.0.0",
        "source_file": source_name,
        "target_tax_year": target_tax_year,
        "csv_format": csv_format,
        "iris_portal_limit_per_file": max_per_file,
        "tins_masked": mask_tins,
        "total_returns": len(original_pairs),
        "total_source_returns": len(all_pairs),
        "quarantined_corrected_count": len(corrected_pairs),
        "quarantined_corrected_file": quarantine_file,
        "total_batches": len(batch_entries),
        "total_box_amount_cents": grand_total_cents,
        "total_box_amount_usd": format_cents(grand_total_cents),
        "total_box_amount_formatted": format_currency(grand_total_cents),
        "forms": forms_summary,
        "batches": batch_entries,
    }
    return csv_files, manifest


def package_iris_batches_zip(csv_files: dict[str, str], manifest: dict[str, Any]) -> bytes:
    """Package already-rendered IRIS batch CSVs (+ quarantine report if any) + batch_manifest.json into an in-memory ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, csv_text in csv_files.items():
            zf.writestr(filename, csv_text.encode("utf-8"))
        zf.writestr("batch_manifest.json", (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return buf.getvalue()


def export_iris_portal_batches(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    out_dir: str | Path,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    *,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
    csv_format: str = "iris",
) -> dict[str, Any]:
    """Export IRS IRIS Taxpayer Portal <=100-row CSV batches + batch_manifest.json to out_dir.

    Purges stale ``iris_*_batch_*.csv`` / quarantine / manifest files from ``out_dir`` before writing
    so shrinking reruns can never leave obsolete batch CSVs beside a newer manifest.
    """
    csv_files, manifest = render_iris_portal_batches(
        records,
        max_per_file=max_per_file,
        mask_tins=mask_tins,
        max_payees=max_payees,
        target_tax_year=target_tax_year,
        csv_format=csv_format,
    )

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    # Purge stale prior-run batch artifacts so shrinking reruns never leave obsolete CSVs behind
    for stale in target_dir.glob("iris_*_batch_*.csv"):
        if stale.is_file():
            stale.unlink()
    stale_q = target_dir / CORRECTED_QUARANTINE_FILENAME
    if stale_q.is_file():
        stale_q.unlink()
    stale_m = target_dir / "batch_manifest.json"
    if stale_m.is_file():
        stale_m.unlink()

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
    csv_format: str = "iris",
) -> tuple[bytes, dict[str, Any]]:
    """Package all <=100-row IRIS Portal CSV batches + batch_manifest.json into an in-memory ZIP."""
    csv_files, manifest = render_iris_portal_batches(
        records,
        max_per_file=max_per_file,
        mask_tins=mask_tins,
        max_payees=max_payees,
        target_tax_year=target_tax_year,
        csv_format=csv_format,
    )
    return package_iris_batches_zip(csv_files, manifest), manifest
