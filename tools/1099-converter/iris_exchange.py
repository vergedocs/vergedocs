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
import os
import re
import shutil
import tempfile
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
    detect_field_ambiguities,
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

    def __init__(
        self,
        code: str,
        message: str,
        *,
        losses: list[dict[str, Any]] | None = None,
    ) -> None:
        safe_message = redact_tins_in_text(message)
        super().__init__(safe_message)
        self.code = code
        self.message = safe_message
        self.losses: list[dict[str, Any]] = list(losses) if losses else []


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


def analyze_fire_ascii(text: str) -> tuple[str, int, bool]:
    """Return ``(ascii_text, dropped_non_ascii_count, had_clean_transliteration)``.

    Distinguishes clean 1:1 Latin diacritic/punctuation transliteration (e.g. ``José`` -> ``Jose``,
    em-dash -> ``-``) from genuinely unrepresentable characters that drop completely during ASCII
    encoding (e.g. CJK ``中文`` -> ``""`` or Cyrillic).
    """
    if not text:
        return "", 0, False
    out_parts: list[str] = []
    dropped = 0
    transliterated = False
    for ch in text:
        if ord(ch) < 128:
            out_parts.append(ch)
            continue
        mapped = ch.translate(_UNICODE_ASCII_MAP)
        if mapped != ch and mapped.isascii():
            out_parts.append(mapped)
            transliterated = True
            continue
        decomposed = unicodedata.normalize("NFKD", mapped)
        ascii_chunk = decomposed.encode("ascii", "ignore").decode("ascii")
        if ascii_chunk:
            out_parts.append(ascii_chunk)
            transliterated = True
        else:
            dropped += 1
    return "".join(out_parts), dropped, transliterated


def preflight_fire_field(
    value: str,
    width: int,
    *,
    field_name: str,
    record_type: str = "",
    row_index: int | None = None,
    required: bool = False,
    allow_lossy_ascii: bool = False,
) -> tuple[str, list[dict[str, Any]]]:
    """Preflight ASCII representability and fixed width for a single Pub. 1220 destination field.

    Returns ``(safe_ascii_value, field_losses)``.
    Raises ``IrisExchangeError`` when:
      - A required field has non-empty input that becomes empty after ASCII normalization, OR
      - ``allow_lossy_ascii`` is False and any unrepresentable non-ASCII character is dropped
        or the ASCII value exceeds ``width``.
    """
    raw = value or ""
    ascii_val, dropped_count, had_translit = analyze_fire_ascii(raw)
    losses: list[dict[str, Any]] = []

    if dropped_count > 0:
        became_empty = bool(raw.strip()) and not ascii_val.strip()
        losses.append(
            {
                "record_type": record_type,
                "row_index": row_index,
                "field_name": field_name,
                "width": width,
                "reason": "unrepresentable_non_ascii",
                "dropped_chars": dropped_count,
                "became_empty": became_empty,
                "required": required,
                "original_value": redact_tins_in_text(raw),
                "normalized_value": redact_tins_in_text(ascii_val[:width]),
            }
        )
    elif had_translit:
        losses.append(
            {
                "record_type": record_type,
                "row_index": row_index,
                "field_name": field_name,
                "width": width,
                "reason": "non_ascii_transliterated",
                "dropped_chars": 0,
                "became_empty": False,
                "required": required,
                "original_value": redact_tins_in_text(raw),
                "normalized_value": redact_tins_in_text(ascii_val[:width]),
            }
        )

    if len(ascii_val) > width:
        losses.append(
            {
                "record_type": record_type,
                "row_index": row_index,
                "field_name": field_name,
                "width": width,
                "reason": "over_width_truncated",
                "original_length": len(ascii_val),
                "max_width": width,
                "required": required,
                "original_value": redact_tins_in_text(ascii_val),
                "normalized_value": redact_tins_in_text(ascii_val[:width]),
            }
        )

    blocking = [
        item
        for item in losses
        if (item["reason"] == "unrepresentable_non_ascii" and (not allow_lossy_ascii or (required and item.get("became_empty"))))
        or (item["reason"] == "over_width_truncated" and not allow_lossy_ascii)
    ]
    if blocking:
        first = blocking[0]
        if first["reason"] == "unrepresentable_non_ascii":
            code = "unrepresentable_required_field" if (required and first.get("became_empty")) else "unrepresentable_non_ascii"
            msg = (
                f"Field '{field_name}' (record {record_type or '?'}, row {row_index if row_index is not None else '-'}) "
                f"contains {first['dropped_chars']} non-ASCII character(s) that cannot be represented in IRS Pub. 1220 ASCII"
                + (" and normalized to an empty required value." if first.get("became_empty") else ".")
                + ("" if (required and first.get("became_empty")) else " Pass allow_lossy_ascii=True / --allow-lossy to permit lossy conversion.")
            )
        else:
            code = "over_width_truncated"
            msg = (
                f"Field '{field_name}' (record {record_type or '?'}, row {row_index if row_index is not None else '-'}) "
                f"exceeds Pub. 1220 fixed width ({first['original_length']} chars > max {width}). "
                f"Pass allow_lossy_ascii=True / --allow-lossy to permit truncation."
            )
        raise IrisExchangeError(code, msg, losses=losses)

    return ascii_val[:width], losses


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


def _put(
    buf: list[str],
    start_1based: int,
    end_1based: int,
    value: str,
    *,
    right: bool = False,
    fill: str = " ",
    field_name: str = "",
    record_type: str = "",
    row_index: int | None = None,
    required: bool = False,
    allow_lossy_ascii: bool = False,
    loss_report: list[dict[str, Any]] | None = None,
) -> None:
    width = end_1based - start_1based + 1
    label = field_name or f"pos {start_1based}-{end_1based}"
    clipped, losses = preflight_fire_field(
        value or "",
        width,
        field_name=label,
        record_type=record_type,
        row_index=row_index,
        required=required,
        allow_lossy_ascii=allow_lossy_ascii,
    )
    if loss_report is not None and losses:
        loss_report.extend(losses)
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
            if payee.office_code:
                lines.append(f"          <OfficeCode>{_xml_escape(payee.office_code)}</OfficeCode>")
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
                payee.filer_type_indicator
                or payee.payment_type_indicator
                or payee.number_of_payment_transactions
                or payee.merchant_category_code
                or payee.pse_name_and_phone
                or payee.pse_name
                or payee.pse_phone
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
                if payee.number_of_payment_transactions:
                    lines.append(
                        f"          <NumberOfPaymentTransactions>{_xml_escape(payee.number_of_payment_transactions)}</NumberOfPaymentTransactions>"
                    )
                if payee.merchant_category_code:
                    lines.append(
                        f"          <MerchantCategoryCode>{_xml_escape(payee.merchant_category_code)}</MerchantCategoryCode>"
                    )
                if payee.pse_name_and_phone:
                    lines.append(
                        f"          <PSENameAndPhone>{_xml_escape(payee.pse_name_and_phone)}</PSENameAndPhone>"
                    )
                if payee.pse_name:
                    lines.append(
                        f"          <PSEName>{_xml_escape(payee.pse_name)}</PSEName>"
                    )
                if payee.pse_phone:
                    lines.append(
                        f"          <PSEPhone>{_xml_escape(payee.pse_phone)}</PSEPhone>"
                    )
                lines.append("        </Form1099KDetail>")
            if payer.form_type == "1099-B" and (
                payee.noncovered_security_indicator
                or payee.type_of_gain_or_loss_indicator
                or payee.gross_proceeds_indicator
                or payee.date_sold_or_disposed
                or payee.cusip_number
                or payee.property_description
                or payee.date_acquired
                or payee.loss_not_allowed_indicator
                or payee.form_8949_checkbox
                or payee.collectibles_indicator
                or payee.qof_indicator
            ):
                lines.append("        <Form1099BDetail>")
                if payee.noncovered_security_indicator:
                    lines.append(
                        f"          <NoncoveredSecurityInd>{_xml_escape(payee.noncovered_security_indicator)}</NoncoveredSecurityInd>"
                    )
                if payee.type_of_gain_or_loss_indicator:
                    lines.append(
                        f"          <TypeOfGainOrLossInd>{_xml_escape(payee.type_of_gain_or_loss_indicator)}</TypeOfGainOrLossInd>"
                    )
                if payee.gross_proceeds_indicator:
                    lines.append(
                        f"          <GrossProceedsInd>{_xml_escape(payee.gross_proceeds_indicator)}</GrossProceedsInd>"
                    )
                if payee.date_sold_or_disposed:
                    lines.append(
                        f"          <DateSoldOrDisposed>{_xml_escape(payee.date_sold_or_disposed)}</DateSoldOrDisposed>"
                    )
                if payee.cusip_number:
                    lines.append(
                        f"          <CUSIPNumber>{_xml_escape(payee.cusip_number)}</CUSIPNumber>"
                    )
                if payee.property_description:
                    lines.append(
                        f"          <PropertyDescription>{_xml_escape(payee.property_description)}</PropertyDescription>"
                    )
                if payee.date_acquired:
                    lines.append(
                        f"          <DateAcquired>{_xml_escape(payee.date_acquired)}</DateAcquired>"
                    )
                if payee.loss_not_allowed_indicator:
                    lines.append(
                        f"          <LossNotAllowedInd>{_xml_escape(payee.loss_not_allowed_indicator)}</LossNotAllowedInd>"
                    )
                if payee.form_8949_checkbox:
                    lines.append(
                        f"          <Form8949Checkbox>{_xml_escape(payee.form_8949_checkbox)}</Form8949Checkbox>"
                    )
                if payee.collectibles_indicator:
                    lines.append(
                        f"          <CollectiblesInd>{_xml_escape(payee.collectibles_indicator)}</CollectiblesInd>"
                    )
                if payee.qof_indicator:
                    lines.append(
                        f"          <QOFInd>{_xml_escape(payee.qof_indicator)}</QOFInd>"
                    )
                lines.append("        </Form1099BDetail>")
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
                or payee.special_data_entries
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
                if payee.special_data_entries:
                    lines.append(
                        f"          <SpecialDataEntries>{_xml_escape(payee.special_data_entries)}</SpecialDataEntries>"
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


def _resolve_correction_indicator(
    *,
    explicit_code: str = "",
    raw_value: str = "",
    default_correction_subtype: str | None = None,
    row_label: str = "Return",
) -> str:
    """Resolve Pub. 1220 B-record correction indicator (' ', 'G', or 'C').

    Never silently guesses 'G' for legacy boolean flags like corrected='true' or Corrected='Y';
    requires explicit 'G'/'C' or an explicit caller override via ``default_correction_subtype``.
    """
    exp = (explicit_code or "").strip().upper()
    if exp in {"G", "C"}:
        return exp
    if exp:
        raise IrisExchangeError(
            "invalid_correction_subtype",
            f"{row_label}: invalid correction subtype {exp!r}; expected 'G' (1-step) or 'C' (2-step).",
        )

    raw = (raw_value or "").strip().upper()
    if raw in {"", "N", "NO", "0", "FALSE"}:
        return " "
    if raw in {"G", "C"}:
        return raw
    if raw in {"Y", "YES", "1", "X", "TRUE"}:
        if default_correction_subtype is not None:
            norm_def = default_correction_subtype.strip().upper()
            if norm_def in {"G", "C"}:
                return norm_def
            raise IrisExchangeError(
                "invalid_correction_subtype",
                f"Invalid default_correction_subtype {default_correction_subtype!r}; expected 'G' or 'C'.",
            )
        raise IrisExchangeError(
            "ambiguous_correction_subtype",
            f"{row_label}: legacy boolean correction flag ({raw_value!r}) lacks an explicit IRS Pub. 1220 "
            f"correction subtype ('G' for 1-step or 'C' for 2-step). Provide explicit correctedCode='G'|'C' "
            f"or pass default_correction_subtype / --legacy-correction-subtype before generating FIRE output.",
        )
    raise IrisExchangeError(
        "invalid_correction_subtype",
        f"{row_label}: unrecognized correction indicator {raw_value!r}; expected blank/N, 'G', or 'C'.",
    )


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
    allow_lossy_ascii: bool = False,
    loss_report: list[dict[str, Any]] | None = None,
) -> str:
    """Emit exact 750-byte CRLF-delimited T, A, B, C, (K), F Pub. 1220 records.

    Preflights ASCII representability and fixed field width against every destination field
    before returning records. Raises ``IrisExchangeError`` with field-level ``.losses`` when
    unrepresentable non-ASCII characters or over-width fields are encountered (unless
    ``allow_lossy_ascii=True`` is explicitly passed; required fields that collapse to empty
    string are ALWAYS rejected).
    """
    total_payees = sum(len(g["payees"]) for g in groups)
    seq = 1
    records: list[str] = []
    collected_losses: list[dict[str, Any]] = []

    def _put_checked(
        buf: list[str],
        start_1based: int,
        end_1based: int,
        value: str,
        *,
        field_name: str,
        record_type: str,
        row_index: int | None = None,
        required: bool = False,
        right: bool = False,
        fill: str = " ",
    ) -> None:
        width = end_1based - start_1based + 1
        raw = value or ""
        ascii_val, dropped_count, had_translit = analyze_fire_ascii(raw)
        if dropped_count > 0:
            collected_losses.append(
                {
                    "record_type": record_type,
                    "row_index": row_index,
                    "field_name": field_name,
                    "width": width,
                    "reason": "unrepresentable_non_ascii",
                    "dropped_chars": dropped_count,
                    "became_empty": bool(raw.strip()) and not ascii_val.strip(),
                    "required": required,
                    "original_value": redact_tins_in_text(raw),
                    "normalized_value": redact_tins_in_text(ascii_val[:width]),
                }
            )
        elif had_translit:
            collected_losses.append(
                {
                    "record_type": record_type,
                    "row_index": row_index,
                    "field_name": field_name,
                    "width": width,
                    "reason": "non_ascii_transliterated",
                    "dropped_chars": 0,
                    "became_empty": False,
                    "required": required,
                    "original_value": redact_tins_in_text(raw),
                    "normalized_value": redact_tins_in_text(ascii_val[:width]),
                }
            )
        if len(ascii_val) > width:
            collected_losses.append(
                {
                    "record_type": record_type,
                    "row_index": row_index,
                    "field_name": field_name,
                    "width": width,
                    "reason": "over_width_truncated",
                    "original_length": len(ascii_val),
                    "max_width": width,
                    "required": required,
                    "original_value": redact_tins_in_text(ascii_val),
                    "normalized_value": redact_tins_in_text(ascii_val[:width]),
                }
            )
        clipped = ascii_val[:width]
        formatted = clipped.rjust(width, fill) if right else clipped.ljust(width, fill)
        buf[start_1based - 1 : end_1based] = list(formatted)

    # T record
    t_buf = [" "] * RECORD_WIDTH
    _put_checked(t_buf, 1, 1, "T", field_name="Record Type", record_type="T", row_index=1, required=True)
    _put_checked(t_buf, 2, 5, tax_year, field_name="Payment Year", record_type="T", row_index=1, required=True)
    _put_checked(t_buf, 7, 15, transmitter_tin, field_name="Transmitter TIN", record_type="T", row_index=1, required=True)
    _put_checked(t_buf, 16, 20, tcc or "00001", field_name="TCC", record_type="T", row_index=1, required=True)
    _put_checked(t_buf, 28, 28, "T" if test_file else " ", field_name="Test File Indicator", record_type="T", row_index=1)
    _put_checked(t_buf, 30, 69, transmitter_name.upper(), field_name="Transmitter Name", record_type="T", row_index=1, required=True)
    _put_checked(t_buf, 110, 149, company_name.upper(), field_name="Company Name", record_type="T", row_index=1, required=True)
    _put_checked(t_buf, 190, 229, company_address.upper(), field_name="Company Address", record_type="T", row_index=1)
    _put_checked(t_buf, 230, 269, company_city.upper(), field_name="Company City", record_type="T", row_index=1)
    _put_checked(t_buf, 270, 271, company_state.upper(), field_name="Company State", record_type="T", row_index=1)
    _put_checked(t_buf, 272, 280, company_zip, field_name="Company ZIP", record_type="T", row_index=1)
    _put_checked(t_buf, 296, 303, str(total_payees), field_name="Total Number of Payees", record_type="T", row_index=1, right=True, fill="0")
    _put_checked(t_buf, 500, 507, str(seq), field_name="Record Sequence Number", record_type="T", row_index=1, right=True, fill="0")
    records.append("".join(t_buf))
    seq += 1

    for g_idx, grp in enumerate(groups, start=1):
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
        payer_nc = grp.get("payer_name_control") or re.sub(r"[^A-Z0-9]", "", normalize_fire_ascii(grp["payer_name"]).upper())[:4]
        _put_checked(a_buf, 1, 1, "A", field_name="Record Type", record_type="A", row_index=g_idx, required=True)
        _put_checked(a_buf, 2, 5, grp.get("tax_year") or tax_year, field_name="Payment Year", record_type="A", row_index=g_idx, required=True)
        _put_checked(a_buf, 6, 6, "1" if has_cfs else " ", field_name="CF/SF Indicator", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 12, 20, grp["payer_tin"], field_name="Payer TIN", record_type="A", row_index=g_idx, required=True)
        _put_checked(a_buf, 21, 24, payer_nc, field_name="Payer Name Control", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 26, 27, ret_code, field_name="Type of Return", record_type="A", row_index=g_idx, required=True)
        _put_checked(a_buf, 28, 45, amount_codes_str, field_name="Amount Codes", record_type="A", row_index=g_idx, required=True)
        _put_checked(a_buf, 53, 92, grp["payer_name"].upper(), field_name="Payer Name Line 1", record_type="A", row_index=g_idx, required=True)
        _put_checked(a_buf, 93, 132, grp.get("payer_name_2", "").upper(), field_name="Payer Name Line 2", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 134, 173, grp.get("payer_address", "").upper(), field_name="Payer Address", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 174, 213, grp.get("payer_city", "").upper(), field_name="Payer City", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 214, 215, grp.get("payer_state", "").upper(), field_name="Payer State", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 216, 224, grp.get("payer_zip", ""), field_name="Payer ZIP", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 225, 239, grp.get("payer_phone", ""), field_name="Payer Phone", record_type="A", row_index=g_idx)
        _put_checked(a_buf, 500, 507, str(seq), field_name="Record Sequence Number", record_type="A", row_index=g_idx, right=True, fill="0")
        records.append("".join(a_buf))
        seq += 1

        c_totals: dict[str, int] = {c: 0 for c in C_CONTROL_CODES}
        cfs_buckets: dict[str, list[dict[str, Any]]] = {}

        for p_idx, p in enumerate(payees, start=1):
            b_buf = [" "] * RECORD_WIDTH
            payee_nc = p.get("name_control") or re.sub(r"[^A-Z0-9]", "", normalize_fire_ascii(p["payee_name"]).upper())[:4]
            _put_checked(b_buf, 1, 1, "B", field_name="Record Type", record_type="B", row_index=p_idx, required=True)
            _put_checked(b_buf, 2, 5, p.get("tax_year") or grp.get("tax_year") or tax_year, field_name="Payment Year", record_type="B", row_index=p_idx, required=True)
            _put_checked(b_buf, 6, 6, p.get("corrected", " "), field_name="Corrected Return Indicator", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 7, 10, payee_nc, field_name="Payee Name Control", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 11, 11, p.get("tin_type", " "), field_name="Type of TIN", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 12, 20, p["payee_tin"], field_name="Payee TIN", record_type="B", row_index=p_idx, required=True)
            _put_checked(b_buf, 21, 40, p.get("account_number", ""), field_name="Account Number", record_type="B", row_index=p_idx)
            if p.get("office_code"):
                _put_checked(b_buf, 41, 44, p["office_code"], field_name="Office Code", record_type="B", row_index=p_idx)
            for idx, code in enumerate(B_AMOUNT_CODES):
                val = p["amounts_cents"].get(code, 0)
                c_totals[code] += val
                if val != 0 or code in used_codes_ordered:
                    start = 55 + idx * 12
                    _put_checked(
                        b_buf,
                        start,
                        start + 11,
                        _format_fire_amount(val, 12, field_label=f"B-record Payment Amount {code}"),
                        field_name=f"Payment Amount {code}",
                        record_type="B",
                        row_index=p_idx,
                    )
            if p.get("foreign_country_indicator"):
                _put_checked(b_buf, 287, 287, p["foreign_country_indicator"], field_name="Foreign Country Indicator", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 288, 327, p["payee_name"].upper(), field_name="Payee Name Line 1", record_type="B", row_index=p_idx, required=True)
            _put_checked(b_buf, 328, 367, p.get("payee_name_2", "").upper(), field_name="Payee Name Line 2", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 368, 407, p.get("payee_address", "").upper(), field_name="Payee Address", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 448, 487, p.get("payee_city", "").upper(), field_name="Payee City", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 488, 489, p.get("payee_state", "").upper(), field_name="Payee State", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 490, 498, p.get("payee_zip", ""), field_name="Payee ZIP", record_type="B", row_index=p_idx)
            _put_checked(b_buf, 500, 507, str(seq), field_name="Record Sequence Number", record_type="B", row_index=p_idx, right=True, fill="0")
            if p.get("second_tin_notice"):
                _put_checked(b_buf, 544, 544, p["second_tin_notice"], field_name="Second TIN Notice", record_type="B", row_index=p_idx)
            if form_type == "1099-R":
                if p.get("distribution_code"):
                    _put_checked(b_buf, 545, 546, p["distribution_code"].upper(), field_name="Distribution Code", record_type="B", row_index=p_idx)
                if p.get("taxable_amount_not_determined"):
                    _put_checked(b_buf, 547, 547, p["taxable_amount_not_determined"], field_name="Taxable Amount Not Determined", record_type="B", row_index=p_idx)
                if p.get("ira_sep_simple_indicator"):
                    _put_checked(b_buf, 548, 548, p["ira_sep_simple_indicator"], field_name="IRA/SEP/SIMPLE", record_type="B", row_index=p_idx)
                if p.get("total_distribution_indicator"):
                    _put_checked(b_buf, 549, 549, p["total_distribution_indicator"], field_name="Total Distribution Indicator", record_type="B", row_index=p_idx)
            elif form_type == "1099-K":
                if p.get("filer_type_indicator"):
                    _put_checked(b_buf, 547, 547, p["filer_type_indicator"], field_name="Filer Type Indicator", record_type="B", row_index=p_idx)
                if p.get("payment_type_indicator"):
                    _put_checked(b_buf, 548, 548, p["payment_type_indicator"], field_name="Payment Type Indicator", record_type="B", row_index=p_idx)
                if p.get("number_of_payment_transactions"):
                    _put_checked(b_buf, 549, 561, str(p["number_of_payment_transactions"]), field_name="Number of Payment Transactions", record_type="B", row_index=p_idx, right=True, fill="0")
                if p.get("pse_name_and_phone"):
                    _put_checked(b_buf, 565, 604, p["pse_name_and_phone"].upper(), field_name="PSE Name and Phone", record_type="B", row_index=p_idx)
                if p.get("merchant_category_code"):
                    _put_checked(b_buf, 605, 608, p["merchant_category_code"], field_name="Merchant Category Code", record_type="B", row_index=p_idx)
                if p.get("pse_name") and p.get("pse_name") != p.get("pse_name_and_phone"):
                    _put_checked(b_buf, 609, 648, p["pse_name"].upper(), field_name="PSE Name", record_type="B", row_index=p_idx)
                if p.get("pse_phone"):
                    _put_checked(b_buf, 649, 663, p["pse_phone"], field_name="PSE Phone", record_type="B", row_index=p_idx)
            else:
                if form_type in {"1099-NEC", "1099-MISC"} and p.get("direct_sales"):
                    _put_checked(b_buf, 547, 547, p["direct_sales"], field_name="Direct Sales Indicator", record_type="B", row_index=p_idx)
                if form_type == "1099-B":
                    if p.get("noncovered_security_indicator"):
                        _put_checked(b_buf, 545, 545, p["noncovered_security_indicator"], field_name="Noncovered Security Indicator", record_type="B", row_index=p_idx)
                    if p.get("type_of_gain_or_loss_indicator"):
                        _put_checked(b_buf, 546, 546, p["type_of_gain_or_loss_indicator"], field_name="Type of Gain or Loss Indicator", record_type="B", row_index=p_idx)
                    if p.get("gross_proceeds_indicator"):
                        _put_checked(b_buf, 547, 547, p["gross_proceeds_indicator"], field_name="Gross Proceeds Indicator", record_type="B", row_index=p_idx)
                    if p.get("date_sold_or_disposed"):
                        _put_checked(b_buf, 548, 555, p["date_sold_or_disposed"], field_name="Date Sold or Disposed", record_type="B", row_index=p_idx)
                    if p.get("cusip_number"):
                        _put_checked(b_buf, 556, 568, p["cusip_number"], field_name="CUSIP Number", record_type="B", row_index=p_idx)
                    if p.get("property_description"):
                        _put_checked(b_buf, 569, 607, p["property_description"].upper(), field_name="Description of Property", record_type="B", row_index=p_idx)
                    if p.get("date_acquired"):
                        _put_checked(b_buf, 608, 615, p["date_acquired"], field_name="Date Acquired", record_type="B", row_index=p_idx)
                    if p.get("loss_not_allowed_indicator"):
                        _put_checked(b_buf, 616, 616, p["loss_not_allowed_indicator"], field_name="Loss Not Allowed Indicator", record_type="B", row_index=p_idx)
                    if p.get("form_8949_checkbox"):
                        _put_checked(b_buf, 617, 617, p["form_8949_checkbox"].upper(), field_name="Form 8949 Checkbox", record_type="B", row_index=p_idx)
                    if p.get("collectibles_indicator"):
                        _put_checked(b_buf, 618, 618, p["collectibles_indicator"], field_name="Collectibles Indicator", record_type="B", row_index=p_idx)
                    if p.get("qof_indicator"):
                        _put_checked(b_buf, 620, 620, p["qof_indicator"], field_name="QOF Indicator", record_type="B", row_index=p_idx)
                fatca_pos = FORM_FATCA_POSITION.get(form_type)
                if fatca_pos is not None and p.get("fatca"):
                    _put_checked(b_buf, fatca_pos, fatca_pos, p["fatca"], field_name="FATCA Indicator", record_type="B", row_index=p_idx)
            if p.get("special_data_entries"):
                _put_checked(b_buf, 663, 722, p["special_data_entries"], field_name="Special Data Entries", record_type="B", row_index=p_idx)
            if p.get("state_tax_cents"):
                _put_checked(
                    b_buf,
                    723,
                    734,
                    _format_fire_amount(p["state_tax_cents"], 12, field_label="B-record State Tax Withheld"),
                    field_name="State Tax Withheld",
                    record_type="B",
                    row_index=p_idx,
                )
            if p.get("local_tax_cents"):
                _put_checked(
                    b_buf,
                    735,
                    746,
                    _format_fire_amount(p["local_tax_cents"], 12, field_label="B-record Local Tax Withheld"),
                    field_name="Local Tax Withheld",
                    record_type="B",
                    row_index=p_idx,
                )
            if p.get("combined_fed_state_code"):
                _put_checked(b_buf, 747, 748, p["combined_fed_state_code"], field_name="Combined Fed/State Code", record_type="B", row_index=p_idx)
                cfs_buckets.setdefault(p["combined_fed_state_code"], []).append(p)
            records.append("".join(b_buf))
            seq += 1

        # C record
        c_buf = [" "] * RECORD_WIDTH
        _put_checked(c_buf, 1, 1, "C", field_name="Record Type", record_type="C", row_index=g_idx, required=True)
        _put_checked(c_buf, 2, 9, str(len(payees)), field_name="Number of Payees", record_type="C", row_index=g_idx, right=True, fill="0")
        for idx, code in enumerate(C_CONTROL_CODES):
            tot = c_totals.get(code, 0)
            if tot != 0 or code in used_codes_ordered:
                start = 16 + idx * 18
                _put_checked(
                    c_buf,
                    start,
                    start + 17,
                    _format_fire_amount(tot, 18, field_label=f"C-record Control Total {code}"),
                    field_name=f"Control Total {code}",
                    record_type="C",
                    row_index=g_idx,
                )
        _put_checked(c_buf, 500, 507, str(seq), field_name="Record Sequence Number", record_type="C", row_index=g_idx, right=True, fill="0")
        records.append("".join(c_buf))
        seq += 1

        # Optional K state total records
        for cfs_code in sorted(cfs_buckets.keys()):
            st_payees = cfs_buckets[cfs_code]
            k_buf = [" "] * RECORD_WIDTH
            _put_checked(k_buf, 1, 1, "K", field_name="Record Type", record_type="K", row_index=g_idx, required=True)
            _put_checked(k_buf, 2, 9, str(len(st_payees)), field_name="State Number of Payees", record_type="K", row_index=g_idx, right=True, fill="0")
            for idx, code in enumerate(C_CONTROL_CODES):
                k_tot = sum(sp["amounts_cents"].get(code, 0) for sp in st_payees)
                if k_tot != 0 or code in used_codes_ordered:
                    start = 16 + idx * 18
                    _put_checked(
                        k_buf,
                        start,
                        start + 17,
                        _format_fire_amount(k_tot, 18, field_label=f"K-record Control Total {code}"),
                        field_name=f"State Control Total {code}",
                        record_type="K",
                        row_index=g_idx,
                    )
            _put_checked(k_buf, 500, 507, str(seq), field_name="Record Sequence Number", record_type="K", row_index=g_idx, right=True, fill="0")
            st_tax = sum(sp.get("state_tax_cents", 0) for sp in st_payees)
            loc_tax = sum(sp.get("local_tax_cents", 0) for sp in st_payees)
            if st_tax:
                _put_checked(
                    k_buf,
                    707,
                    724,
                    _format_fire_amount(st_tax, 18, field_label="K-record State Tax Withheld"),
                    field_name="K-record State Tax Withheld",
                    record_type="K",
                    row_index=g_idx,
                )
            if loc_tax:
                _put_checked(
                    k_buf,
                    725,
                    742,
                    _format_fire_amount(loc_tax, 18, field_label="K-record Local Tax Withheld"),
                    field_name="K-record Local Tax Withheld",
                    record_type="K",
                    row_index=g_idx,
                )
            _put_checked(k_buf, 747, 748, cfs_code, field_name="Combined Fed/State Code", record_type="K", row_index=g_idx)
            records.append("".join(k_buf))
            seq += 1

    # F record
    f_buf = [" "] * RECORD_WIDTH
    _put_checked(f_buf, 1, 1, "F", field_name="Record Type", record_type="F", row_index=1, required=True)
    _put_checked(f_buf, 2, 9, str(len(groups)), field_name="Number of A Records", record_type="F", row_index=1, right=True, fill="0")
    _put_checked(f_buf, 10, 30, "0" * 21, field_name="Zero Fill", record_type="F", row_index=1)
    _put_checked(f_buf, 50, 57, str(total_payees), field_name="Total Number of Payees", record_type="F", row_index=1, right=True, fill="0")
    _put_checked(f_buf, 500, 507, str(seq), field_name="Record Sequence Number", record_type="F", row_index=1, right=True, fill="0")
    records.append("".join(f_buf))

    if loss_report is not None and collected_losses:
        loss_report.extend(collected_losses)

    blocking_losses = [
        item
        for item in collected_losses
        if (
            item["reason"] == "unrepresentable_non_ascii"
            and (not allow_lossy_ascii or (item.get("required") and item.get("became_empty")))
        )
        or (item["reason"] == "over_width_truncated" and not allow_lossy_ascii)
    ]
    if blocking_losses:
        first = blocking_losses[0]
        if first["reason"] == "unrepresentable_non_ascii":
            code = "unrepresentable_required_field" if (first.get("required") and first.get("became_empty")) else "unrepresentable_non_ascii"
        else:
            code = "over_width_truncated"
        summary_parts = [
            f"{b['record_type']}[{b['row_index']}].{b['field_name']} ({b['reason']})"
            for b in blocking_losses[:5]
        ]
        raise IrisExchangeError(
            code,
            f"Reverse FIRE preflight rejected {len(blocking_losses)} field(s) due to non-ASCII loss or fixed-width overflow: "
            + ", ".join(summary_parts)
            + ". Pass allow_lossy_ascii=True / --allow-lossy to permit non-empty lossy transliteration/truncation.",
            losses=blocking_losses,
        )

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
    allow_lossy_ascii: bool = False,
    default_correction_subtype: str | None = None,
    loss_report: list[dict[str, Any]] | None = None,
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

        corr_raw = _first_row_val(row, "Corrected", "Correction Code", "Corrected Return Indicator")
        corr_char = _resolve_correction_indicator(
            raw_value=corr_raw,
            default_correction_subtype=default_correction_subtype,
            row_label=f"CSV row {idx}",
        )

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
    losses: list[dict[str, Any]] = []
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
        allow_lossy_ascii=allow_lossy_ascii,
        loss_report=losses,
    )
    if loss_report is not None:
        loss_report.extend(losses)
    parsed = parse_fire_text(fire_text, source_name="iris_csv_converted.txt", strict_tin=strict_tin)
    setattr(parsed, "reverse_field_losses", losses)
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
    allow_lossy_ascii: bool = False,
    default_correction_subtype: str | None = None,
    loss_report: list[dict[str, Any]] | None = None,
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
        for ret_idx, ret_el in enumerate(returns_el, start=1):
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
            b_el = _xml_child_elem(ret_el, "Form1099BDetail")
            ind_el = _xml_child_elem(ret_el, "Indicators")
            st_el = _xml_child_elem(ret_el, "StateLocal")
            cfs_code = _xml_child_text(st_el, "CombinedFedStateCode") if st_el is not None else ""
            st_tax = _dollars_to_cents(_xml_child_text(st_el, "StateTaxWithheld"), field_label="StateTaxWithheld") if st_el is not None else 0
            loc_tax = _dollars_to_cents(_xml_child_text(st_el, "LocalTaxWithheld"), field_label="LocalTaxWithheld") if st_el is not None else 0
            special_data = (
                (_xml_child_text(st_el, "SpecialDataEntries") if st_el is not None else "")
                or _xml_child_text(ret_el, "SpecialDataEntries")
            )

            corr_code_attr = (
                ret_el.attrib.get("correctedCode")
                or ret_el.attrib.get("correctionSubtype")
                or ret_el.attrib.get("correctionCode")
                or ""
            ).strip()
            corr_raw_attr = (ret_el.attrib.get("corrected") or "").strip()
            resolved_corr = _resolve_correction_indicator(
                explicit_code=corr_code_attr,
                raw_value=corr_raw_attr,
                default_correction_subtype=default_correction_subtype,
                row_label=f"{form_type} XML return #{ret_idx}",
            )
            payees.append(
                {
                    "tax_year": grp_year,
                    "corrected": resolved_corr,
                    "name_control": _xml_child_text(rec_el, "NameControl").upper(),
                    "tin_type": tin_code,
                    "payee_tin": r_tin,
                    "account_number": _xml_child_text(rec_el, "AccountNumber"),
                    "office_code": _xml_child_text(rec_el, "OfficeCode"),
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
                    "number_of_payment_transactions": _xml_child_text(k_el, "NumberOfPaymentTransactions") if k_el is not None else "",
                    "merchant_category_code": _xml_child_text(k_el, "MerchantCategoryCode") if k_el is not None else "",
                    "pse_name_and_phone": _xml_child_text(k_el, "PSENameAndPhone") if k_el is not None else "",
                    "pse_name": _xml_child_text(k_el, "PSEName") if k_el is not None else "",
                    "pse_phone": _xml_child_text(k_el, "PSEPhone") if k_el is not None else "",
                    "noncovered_security_indicator": _xml_child_text(b_el, "NoncoveredSecurityInd") if b_el is not None else "",
                    "type_of_gain_or_loss_indicator": _xml_child_text(b_el, "TypeOfGainOrLossInd") if b_el is not None else "",
                    "gross_proceeds_indicator": _xml_child_text(b_el, "GrossProceedsInd") if b_el is not None else "",
                    "date_sold_or_disposed": _iris_date_to_fire_yyyymmdd(_xml_child_text(b_el, "DateSoldOrDisposed")) if b_el is not None else "",
                    "cusip_number": _xml_child_text(b_el, "CUSIPNumber") if b_el is not None else "",
                    "property_description": _xml_child_text(b_el, "PropertyDescription") if b_el is not None else "",
                    "date_acquired": _iris_date_to_fire_yyyymmdd(_xml_child_text(b_el, "DateAcquired")) if b_el is not None else "",
                    "loss_not_allowed_indicator": _xml_child_text(b_el, "LossNotAllowedInd") if b_el is not None else "",
                    "form_8949_checkbox": _xml_child_text(b_el, "Form8949Checkbox").upper() if b_el is not None else "",
                    "collectibles_indicator": _xml_child_text(b_el, "CollectiblesInd") if b_el is not None else "",
                    "qof_indicator": _xml_child_text(b_el, "QOFInd") if b_el is not None else "",
                    "direct_sales": _xml_child_text(ind_el, "DirectSalesInd") if ind_el is not None else "",
                    "second_tin_notice": _xml_child_text(ind_el, "SecondTINNotice") if ind_el is not None else "",
                    "fatca": _xml_child_text(ind_el, "FATCAInd") if ind_el is not None else "",
                    "special_data_entries": special_data,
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

    losses: list[dict[str, Any]] = []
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
        allow_lossy_ascii=allow_lossy_ascii,
        loss_report=losses,
    )
    if loss_report is not None:
        loss_report.extend(losses)
    parsed = parse_fire_text(fire_text, source_name="iris_xml_converted.txt", strict_tin=strict_tin)
    setattr(parsed, "reverse_field_losses", losses)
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
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str = "first_last",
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
                payer_tin_type=payer_tin_type,
                individual_name_order=individual_name_order,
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
            payer_tin_type=payer_tin_type,
            individual_name_order=individual_name_order,
        )
        batch_box_cents += row_cents
        writer.writerow([sanitize_csv_cell(cell) for cell in row])

    return buf.getvalue(), batch_box_cents


def plan_iris_portal_batch_filenames(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
) -> list[str]:
    """Deterministically compute every output filename that ``export_iris_portal_batches`` will write.

    Includes all ``iris_*_batch_*.csv`` members, ``corrected_records_use_iris_urid_or_a2a.csv`` (when
    corrected records exist), and ``batch_manifest.json``. Performs zero filesystem I/O.
    """
    if isinstance(max_per_file, bool) or not isinstance(max_per_file, int) or max_per_file <= 0 or max_per_file > IRIS_PORTAL_MAX_PER_FILE:
        raise ValueError(
            f"max_per_file must be an integer between 1 and {IRIS_PORTAL_MAX_PER_FILE} "
            f"(IRS IRIS Taxpayer Portal hard CSV limit; got {max_per_file!r})."
        )
    _, all_pairs = _normalize_batch_records(records, max_payees=max_payees)
    original_pairs: list[tuple[PayerRecord, PayeeRecord]] = []
    has_corrected = False
    for payer, payee in all_pairs:
        if is_corrected_payee(payee):
            has_corrected = True
        else:
            original_pairs.append((payer, payee))

    buckets: dict[tuple[str, str, str], int] = {}
    form_bucket_counts: dict[str, int] = {}
    for payer, payee in original_pairs:
        eff_year = (payee.payment_year or payer.payment_year or target_tax_year).strip()
        p_tin = (payer.payer_tin or "").strip()
        form_type = (payer.form_type or payee.form_type or "UNKNOWN").strip().upper()
        key = (eff_year, p_tin, form_type)
        if key not in buckets:
            buckets[key] = 0
            form_bucket_counts[form_type] = form_bucket_counts.get(form_type, 0) + 1
        buckets[key] += 1

    planned: list[str] = []
    form_group_seq: dict[str, int] = {}
    for (eff_year, _p_tin, form_type), count in buckets.items():
        slug = _form_filename_slug(form_type)
        chunk_count = (count + max_per_file - 1) // max_per_file
        form_group_seq[form_type] = form_group_seq.get(form_type, 0) + 1
        grp_seq = form_group_seq[form_type]
        multi_bucket_for_form = form_bucket_counts.get(form_type, 1) > 1
        for idx in range(1, chunk_count + 1):
            if multi_bucket_for_form:
                safe_year = re.sub(r"[^0-9A-Za-z]", "", eff_year) or "yr"
                planned.append(f"iris_{slug}_{safe_year}_p{grp_seq:02d}_batch_{idx:03d}.csv")
            else:
                planned.append(f"iris_{slug}_batch_{idx:03d}.csv")
    if has_corrected:
        planned.append(CORRECTED_QUARANTINE_FILENAME)
    planned.append("batch_manifest.json")
    return planned


def render_iris_portal_batches(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
    csv_format: str = "iris",
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    strict_ambiguity: bool = False,
    confirm_inferred_fields: bool = False,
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

    if strict_ambiguity and isinstance(records, FireParseResult):
        unresolved = detect_field_ambiguities(
            records.payer_groups,
            payer_tin_type=payer_tin_type,
            individual_name_order=individual_name_order,
            confirm_inferred_fields=confirm_inferred_fields,
        )
        if unresolved:
            raise ValueError(
                f"Strict portal batch export held due to {len(unresolved)} unresolved field ambiguity issue(s). "
                f"First: {unresolved[0]['message']}"
            )

    eff_name_order = individual_name_order or "first_last"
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
        p_tin_code = "2" if infer_payer_tin_type(payer_sample, override=payer_tin_type) == "SSN" else "1"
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
                payer_tin_type=payer_tin_type,
                individual_name_order=eff_name_order,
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

    managed_files = sorted(list(csv_files.keys()) + ["batch_manifest.json"])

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
        "managed_files": managed_files,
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


def _extract_previous_manifest_owned_files(target_dir: Path) -> set[str]:
    """Read prior ``batch_manifest.json`` (if present) and return single-segment filenames it owned."""
    manifest_path = target_dir / "batch_manifest.json"
    if not manifest_path.is_file():
        return set()
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return set()
    if not isinstance(data, dict):
        return set()

    candidates: set[str] = set()
    for mf in data.get("managed_files") or []:
        if isinstance(mf, str):
            candidates.add(mf)
    for b in data.get("batches") or []:
        if isinstance(b, dict) and isinstance(b.get("filename"), str):
            candidates.add(b["filename"])
    q_file = data.get("quarantined_corrected_file")
    if isinstance(q_file, str) and q_file:
        candidates.add(q_file)

    safe: set[str] = set()
    for name in candidates:
        # Strictly reject path traversal or subdirectories; only single-segment basenames inside target_dir
        if name and Path(name).name == name and "/" not in name and "\\" not in name and name not in {".", ".."}:
            safe.add(name)
    return safe


_COMMIT_JOURNAL_FILENAME = ".vergedocs_batch_commit.json"


def _recover_interrupted_batch_commit(target_dir: Path) -> None:
    """Recover from a previously interrupted multi-file batch swap using the commit journal."""
    journal_path = target_dir / _COMMIT_JOURNAL_FILENAME
    if not journal_path.is_file():
        return
    try:
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
    except Exception:
        journal = None
    if isinstance(journal, dict):
        backup_dir_name = str(journal.get("backup_dir") or "").strip()
        backup_dir = (target_dir / backup_dir_name) if backup_dir_name else None
        if journal.get("state") == "swapping" and backup_dir is not None and backup_dir.is_dir():
            # Roll back any partially swapped files back to Generation 1
            for name in journal.get("targets", []):
                if not isinstance(name, str) or "/" in name or "\\" in name or name in {".", ".."}:
                    continue
                bak = backup_dir / name
                dst = target_dir / name
                if bak.is_file():
                    os.replace(bak, dst)
                elif dst.is_file() and name not in set(journal.get("preexisting", [])):
                    dst.unlink(missing_ok=True)
        if backup_dir is not None and backup_dir.is_dir():
            shutil.rmtree(backup_dir, ignore_errors=True)
    journal_path.unlink(missing_ok=True)


def export_iris_portal_batches(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    out_dir: str | Path,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    *,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
    csv_format: str = "iris",
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    strict_ambiguity: bool = False,
    confirm_inferred_fields: bool = False,
) -> dict[str, Any]:
    """Atomically stage, journal, and swap IRS IRIS Taxpayer Portal <=100-row CSV batches + batch_manifest.json.

    Stages the ENTIRE replacement batch set in a sibling staging directory, snapshots any preexisting
    destination files into a sibling rollback directory with a durable commit journal, then swaps all
    CSVs and ``batch_manifest.json``. If ANY write or ``os.replace`` fails mid-commit (e.g. during the
    second file replacement), every already-swapped file is rolled back immediately so readers never
    observe mixed generations; an interrupted hard kill is likewise recovered on the next invocation.
    """
    csv_files, manifest = render_iris_portal_batches(
        records,
        max_per_file=max_per_file,
        mask_tins=mask_tins,
        max_payees=max_payees,
        target_tax_year=target_tax_year,
        csv_format=csv_format,
        payer_tin_type=payer_tin_type,
        individual_name_order=individual_name_order,
        strict_ambiguity=strict_ambiguity,
        confirm_inferred_fields=confirm_inferred_fields,
    )

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    _recover_interrupted_batch_commit(target_dir)

    prev_owned = _extract_previous_manifest_owned_files(target_dir)
    new_owned = set(csv_files.keys()) | {"batch_manifest.json"}
    journal_path = target_dir / _COMMIT_JOURNAL_FILENAME

    stage_dir = Path(tempfile.mkdtemp(prefix=".vergedocs_batch_stage_", dir=str(target_dir)))
    backup_dir = Path(tempfile.mkdtemp(prefix=".vergedocs_batch_backup_", dir=str(target_dir)))
    try:
        # Phase 1: Stage ALL replacement files completely before mutating target_dir.
        staged_items: list[tuple[str, Path, Path]] = []
        for filename, csv_text in csv_files.items():
            staged_path = stage_dir / filename
            staged_path.write_text(csv_text, encoding="utf-8", newline="")
            staged_items.append((filename, staged_path, target_dir / filename))

        staged_manifest = stage_dir / "batch_manifest.json"
        staged_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        staged_items.append(("batch_manifest.json", staged_manifest, target_dir / "batch_manifest.json"))

        # Phase 1b: Snapshot all existing target files into backup_dir & persist commit journal.
        preexisting: list[str] = []
        for filename, _, final_path in staged_items:
            if final_path.is_file():
                shutil.copy2(final_path, backup_dir / filename)
                preexisting.append(filename)

        journal_payload = {
            "state": "swapping",
            "backup_dir": backup_dir.name,
            "targets": [filename for filename, _, _ in staged_items],
            "preexisting": preexisting,
        }
        journal_tmp = stage_dir / _COMMIT_JOURNAL_FILENAME
        journal_tmp.write_text(json.dumps(journal_payload, indent=2) + "\n", encoding="utf-8")
        os.replace(journal_tmp, journal_path)

        # Phase 2: Swap all CSVs and manifest; roll back ALL prior swaps on any failure!
        swapped_names: list[str] = []
        try:
            for filename, staged_path, final_path in staged_items:
                os.replace(staged_path, final_path)
                swapped_names.append(filename)
        except Exception:
            preexisting_set = set(preexisting)
            for filename in reversed(swapped_names):
                dst = target_dir / filename
                bak = backup_dir / filename
                if filename in preexisting_set and bak.is_file():
                    shutil.copy2(bak, dst)
                elif filename not in preexisting_set:
                    dst.unlink(missing_ok=True)
            journal_path.unlink(missing_ok=True)
            raise

        # Phase 3: Commit succeeded — remove journal, backup, and ONLY stale previous-manifest files.
        journal_path.unlink(missing_ok=True)
        for stale_name in sorted(prev_owned - new_owned):
            stale_path = target_dir / stale_name
            if stale_path.is_file():
                stale_path.unlink()
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)
        shutil.rmtree(backup_dir, ignore_errors=True)

    return manifest


def render_iris_portal_batches_zip(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    max_per_file: int = IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    mask_tins: bool = False,
    max_payees: int | None = None,
    target_tax_year: str = "2026",
    csv_format: str = "iris",
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    strict_ambiguity: bool = False,
    confirm_inferred_fields: bool = False,
) -> tuple[bytes, dict[str, Any]]:
    """Package all <=100-row IRIS Portal CSV batches + batch_manifest.json into an in-memory ZIP."""
    csv_files, manifest = render_iris_portal_batches(
        records,
        max_per_file=max_per_file,
        mask_tins=mask_tins,
        max_payees=max_payees,
        target_tax_year=target_tax_year,
        csv_format=csv_format,
        payer_tin_type=payer_tin_type,
        individual_name_order=individual_name_order,
        strict_ambiguity=strict_ambiguity,
        confirm_inferred_fields=confirm_inferred_fields,
    )
    return package_iris_batches_zip(csv_files, manifest), manifest
