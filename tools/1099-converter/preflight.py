"""VergeDocs 1099 Converter — IRS IRIS Pre-Flight Rejection Validator (Tax Year 2026).

Runs deterministic, 100% offline IRS IRIS pre-flight checks on parsed IRS
Publication 1220 FIRE records before export or portal upload, catching the most
common IRS rejection traps:
  1. Invalid TIN/SSN/EIN (not 9 digits, all zeros/placeholders, unassigned EIN
     campus prefix, invalid SSN area prefix 000 / 666 / 900-999, zero group/serial)
  2. Missing Payer TIN/name or missing Payee name, street address, city, or ZIP
  3. Invalid 2-letter US state/territory abbreviation (50 states + DC + territories)
  4. Negative or malformed cent amounts and zero-dollar blank returns
  5. Tax year mismatch against the target IRS IRIS filing year (default: 2026)

Produces both a structured JSON dictionary (`PreflightReport.to_dict()`) and a
human-readable Markdown report (`render_preflight_markdown()`). Never leaks raw
unmasked TINs when `mask_tins=True`.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fire_parser import (
    B_AMOUNT_CODES,
    CFSF_CODE_TO_STATE,
    CFSF_PARTICIPATING_STATES,
    CORRECTED_QUARANTINE_FILENAME,
    FORM_BOX_DEFINITIONS,
    NON_CFSF_DIRECT_FILING_STATES,
    NON_CFSF_NO_INCOME_TAX_STATES,
    PRIOR_YEAR_ONLY_AMOUNT_CODES,
    VALID_EIN_PREFIXES,
    VALID_ITIN_MIDDLE_DIGITS,
    FireParseResult,
    PayeeRecord,
    PayerRecord,
    detect_field_ambiguities,
    format_cents,
    format_currency,
    is_corrected_payee,
    mask_tin,
    redact_tins_in_text,
)

VERSION = "1.0.0"
DEFAULT_TARGET_TAX_YEAR = "2026"
IRIS_PORTAL_MAX_RETURNS_PER_CSV = 100

# All 50 US states + District of Columbia + US territories + Armed Forces postal codes
VALID_US_STATES_AND_TERRITORIES: frozenset[str] = frozenset(
    {
        # 50 US States
        "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
        "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
        "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
        "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
        "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
        # District of Columbia
        "DC",
        # US Territories & Freely Associated States (IRS Pub. 1220 / USPS)
        "AS", "FM", "GU", "MH", "MP", "PR", "PW", "VI",
        # US Armed Forces Mail (APO/FPO/DPO)
        "AA", "AE", "AP",
    }
)


@dataclass(frozen=True)
class PreflightIssue:
    """Single deterministic IRS pre-flight error or warning."""

    line: int
    record_type: str
    code: str
    field: str
    message: str
    severity: str = "error"  # "error" | "warning"
    form_type: str = ""
    payer_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "record_type": self.record_type,
            "code": self.code,
            "field": self.field,
            "message": self.message,
            "severity": self.severity,
            "form_type": self.form_type,
            "payer_index": self.payer_index,
        }


@dataclass
class PreflightReport:
    """Complete IRS IRIS Pre-Flight Validation Report."""

    source_file: str
    target_tax_year: str
    ready_to_file: bool
    errors: list[PreflightIssue] = field(default_factory=list)
    warnings: list[PreflightIssue] = field(default_factory=list)
    total_payers: int = 0
    total_payees: int = 0
    total_box_amount_cents: int = 0
    forms_summary: dict[str, dict[str, Any]] = field(default_factory=dict)
    irs_portal_batches_required: int = 0
    tins_masked: bool = False
    corrected_quarantined_count: int = 0
    non_cfsf_payee_count: int = 0
    non_cfsf_states_found: list[str] = field(default_factory=list)
    state_withholding_payee_count: int = 0
    ambiguity_holds: list[dict[str, Any]] = field(default_factory=list)
    unresolved_ambiguity_count: int = 0

    @property
    def total_box_amount_usd(self) -> str:
        return format_cents(self.total_box_amount_cents)

    @property
    def total_box_amount_formatted(self) -> str:
        return format_currency(self.total_box_amount_cents)

    def to_dict(self) -> dict[str, Any]:
        return {
            "product": "VergeDocs 1099 Converter",
            "version": VERSION,
            "source_file": self.source_file,
            "target_tax_year": self.target_tax_year,
            "ready_to_file": self.ready_to_file,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "total_payers": self.total_payers,
            "total_payees": self.total_payees,
            "total_box_amount_cents": self.total_box_amount_cents,
            "total_box_amount_usd": self.total_box_amount_usd,
            "total_box_amount_formatted": self.total_box_amount_formatted,
            "irs_portal_batches_required": self.irs_portal_batches_required,
            "tins_masked": self.tins_masked,
            "corrected_quarantined_count": self.corrected_quarantined_count,
            "non_cfsf_payee_count": self.non_cfsf_payee_count,
            "non_cfsf_states_found": list(self.non_cfsf_states_found),
            "state_withholding_payee_count": self.state_withholding_payee_count,
            "unresolved_ambiguity_count": self.unresolved_ambiguity_count,
            "ambiguity_holds": list(self.ambiguity_holds),
            "forms_summary": dict(self.forms_summary),
            "errors": [e.to_dict() for e in self.errors],
            "warnings": [w.to_dict() for w in self.warnings],
        }


def _display_tin(raw_tin: str, tin_type: str, *, mask_tins: bool) -> str:
    cleaned = (raw_tin or "").strip()
    if not cleaned:
        return "<blank>"
    if mask_tins:
        return mask_tin(cleaned, tin_type)
    return cleaned


def _check_tin_preflight(
    raw_tin: str,
    tin_type: str,
    *,
    role_label: str,
    mask_tins: bool,
) -> tuple[bool, str, str]:
    """Validate a 9-digit TIN/SSN/EIN strictly for IRS IRIS production filing."""
    tin = (raw_tin or "").strip()
    shown = _display_tin(tin, tin_type, mask_tins=mask_tins)

    if not tin:
        return False, "missing_tin", f"{role_label} TIN is missing."
    if len(tin) != 9 or not tin.isdigit():
        return (
            False,
            "invalid_tin_format",
            f"{role_label} TIN ({shown}) must be exactly 9 numeric digits (length {len(tin)}).",
        )
    if tin == "000000000":
        return False, "invalid_tin_all_zeros", f"{role_label} TIN ({shown}) cannot be all zeros."
    if len(set(tin)) == 1:
        return (
            False,
            "invalid_tin_placeholder",
            f"{role_label} TIN ({shown}) is a repeated-digit placeholder.",
        )
    if tin in {"123456789", "987654321"}:
        return (
            False,
            "invalid_tin_placeholder",
            f"{role_label} TIN ({shown}) is a sequential placeholder.",
        )

    ttype = (tin_type or "").strip()
    if ttype == "1":
        prefix = tin[:2]
        if prefix not in VALID_EIN_PREFIXES:
            return (
                False,
                "invalid_ein_prefix",
                f"{role_label} EIN ({shown}) has unassigned IRS campus prefix.",
            )
        if tin[2:] == "0000000":
            return (
                False,
                "invalid_ein_serial",
                f"{role_label} EIN ({shown}) cannot have an all-zero suffix.",
            )
        return True, "", ""

    if ttype == "2":
        area = int(tin[:3])
        group = int(tin[3:5])
        serial = int(tin[5:])
        if area == 0 or area == 666:
            return (
                False,
                "invalid_ssn_prefix",
                f"{role_label} SSN/ITIN ({shown}) has invalid IRS/SSA area prefix (000 or 666).",
            )
        if area >= 900:
            if group not in VALID_ITIN_MIDDLE_DIGITS:
                return (
                    False,
                    "invalid_ssn_prefix",
                    f"{role_label} ITIN ({shown}) has invalid IRS ITIN group range (must be 50-65, 70-88, 90-92, or 94-99).",
                )
        elif group == 0:
            return (
                False,
                "invalid_ssn_group",
                f"{role_label} SSN ({shown}) cannot have group '00'.",
            )
        if serial == 0:
            return (
                False,
                "invalid_ssn_serial",
                f"{role_label} SSN/ITIN ({shown}) cannot have serial '0000'.",
            )
        return True, "", ""

    # Unknown TIN type: must pass either strict EIN or strict SSN rules
    ein_ok, _, _ = _check_tin_preflight(tin, "1", role_label=role_label, mask_tins=mask_tins)
    ssn_ok, _, _ = _check_tin_preflight(tin, "2", role_label=role_label, mask_tins=mask_tins)
    if ein_ok or ssn_ok:
        return True, "", ""
    return (
        False,
        "invalid_tin_digits",
        f"{role_label} TIN ({shown}) failed strict IRS EIN/SSN prefix validation.",
    )


def _validate_payer(
    payer: PayerRecord,
    *,
    payer_index: int,
    target_tax_year: str,
    mask_tins: bool,
    errors: list[PreflightIssue],
    warnings: list[PreflightIssue],
) -> None:
    # 1. Tax year mismatch
    if target_tax_year and payer.payment_year != target_tax_year:
        errors.append(
            PreflightIssue(
                line=payer.line_number,
                record_type="A",
                code="tax_year_mismatch",
                field="Payment Year",
                message=(
                    f"Payer #{payer_index} payment year is {payer.payment_year!r}, "
                    f"expected Tax Year {target_tax_year} for IRS IRIS filing."
                ),
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    # 2. Payer TIN (accepts both EIN and valid sole-proprietor SSN/ITIN)
    if not payer.payer_tin.strip():
        errors.append(
            PreflightIssue(
                line=payer.line_number,
                record_type="A",
                code="missing_payer_tin",
                field="Payer TIN",
                message=f"Payer #{payer_index} is missing a 9-digit Payer TIN.",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )
    else:
        ok, code, msg = _check_tin_preflight(
            payer.payer_tin, "", role_label=f"Payer #{payer_index}", mask_tins=mask_tins
        )
        if not ok:
            errors.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code=code,
                    field="Payer TIN",
                    message=msg,
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )

    # 3. Payer Name
    if not payer.payer_name_1.strip():
        errors.append(
            PreflightIssue(
                line=payer.line_number,
                record_type="A",
                code="missing_payer_name",
                field="Payer Name",
                message=f"Payer #{payer_index} is missing required Payer Name.",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    # 4. Payer Address / City / State / ZIP (domestic)
    if not payer.foreign_entity_indicator.strip():
        if not payer.payer_address.strip():
            errors.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code="missing_payer_address",
                    field="Payer Address",
                    message=f"Payer #{payer_index} is missing required street address.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        if not payer.payer_city.strip():
            errors.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code="missing_payer_city",
                    field="Payer City",
                    message=f"Payer #{payer_index} is missing required city.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        p_state = payer.payer_state.strip().upper()
        if not p_state or p_state not in VALID_US_STATES_AND_TERRITORIES:
            errors.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code="invalid_state_code",
                    field="Payer State",
                    message=(
                        f"Payer #{payer_index} has invalid 2-letter US state/territory code "
                        f"{payer.payer_state!r}."
                    ),
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        p_zip = payer.payer_zip.strip()
        if not p_zip:
            errors.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code="missing_payer_zip",
                    field="Payer ZIP Code",
                    message=f"Payer #{payer_index} is missing required US ZIP code.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        elif not p_zip.isdigit() or len(p_zip) not in (5, 9):
            errors.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code="invalid_zip_code",
                    field="Payer ZIP Code",
                    message=f"Payer #{payer_index} domestic ZIP code {p_zip!r} must be 5 or 9 numeric digits.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
    else:
        if not payer.payer_address.strip():
            warnings.append(
                PreflightIssue(
                    line=payer.line_number,
                    record_type="A",
                    code="missing_foreign_payer_address",
                    field="Payer Address",
                    message=f"Foreign Payer #{payer_index} has a blank street address.",
                    severity="warning",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )


def _validate_payee(
    payer: PayerRecord,
    payee: PayeeRecord,
    *,
    payer_index: int,
    target_tax_year: str,
    mask_tins: bool,
    errors: list[PreflightIssue],
    warnings: list[PreflightIssue],
) -> int:
    """Validate a single B-record Payee and return its total box amount in cents."""
    # 1. Tax year mismatch
    eff_year = (payee.payment_year or payer.payment_year or "").strip()
    if target_tax_year and eff_year != target_tax_year:
        errors.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code="tax_year_mismatch",
                field="Payment Year",
                message=(
                    f"Payee on line {payee.line_number} has payment year {eff_year!r}, "
                    f"expected Tax Year {target_tax_year}."
                ),
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    # 2. Payee TIN
    ok, code, msg = _check_tin_preflight(
        payee.payee_tin,
        payee.tin_type,
        role_label=f"Payee (line {payee.line_number})",
        mask_tins=mask_tins,
    )
    if not ok:
        errors.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code=code,
                field="Recipient TIN",
                message=msg,
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    # 3. Required Payee identity & address fields
    if not payee.payee_name_1.strip():
        errors.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code="missing_payee_name",
                field="Recipient Name",
                message=f"Payee on line {payee.line_number} is missing required Recipient Name.",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    if not payee.payee_address.strip():
        errors.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code="missing_payee_address",
                field="Recipient Address",
                message=f"Payee on line {payee.line_number} is missing required street address.",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    is_foreign = bool(payee.foreign_country_indicator.strip())
    if not is_foreign:
        if not payee.payee_city.strip():
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="missing_payee_city",
                    field="Recipient City",
                    message=f"Payee on line {payee.line_number} is missing required city.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        st = payee.payee_state.strip().upper()
        if not st or st not in VALID_US_STATES_AND_TERRITORIES:
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="invalid_state_code",
                    field="Recipient State",
                    message=(
                        f"Payee on line {payee.line_number} has invalid 2-letter US state/territory "
                        f"abbreviation {payee.payee_state!r}."
                    ),
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        z = payee.payee_zip.strip()
        if not z:
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="missing_payee_zip",
                    field="Recipient ZIP Code",
                    message=f"Payee on line {payee.line_number} is missing required US ZIP code.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        elif not z.isdigit() or len(z) not in (5, 9):
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="invalid_zip_code",
                    field="Recipient ZIP Code",
                    message=f"Payee on line {payee.line_number} domestic ZIP code {z!r} must be 5 or 9 numeric digits.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )

    # 4. Amounts check: negative/malformed cents and zero-dollar blank returns
    payee_box_sum = 0
    has_non_zero_amount = False
    for code_key in B_AMOUNT_CODES:
        raw_val = payee.amounts_cents.get(code_key, 0)
        if not isinstance(raw_val, int) or isinstance(raw_val, bool):
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="malformed_amount",
                    field=f"Payment Amount {code_key}",
                    message=f"Payee on line {payee.line_number} has malformed cent amount in slot {code_key}: {raw_val!r}.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
            continue
        if raw_val < 0:
            # IRS Pub. 1220: signed negative losses are permitted on 1099-B non-withholding slots,
            # NEVER on Code '4' (Federal Income Tax Withheld).
            if payer.form_type == "1099-B" and code_key != "4":
                has_non_zero_amount = True
                payee_box_sum += raw_val
                continue
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="negative_amount",
                    field=f"Payment Amount {code_key}",
                    message=(
                        f"Payee on line {payee.line_number} has negative amount "
                        f"{format_currency(raw_val)} in amount slot {code_key}."
                    ),
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
            continue
        if raw_val > 0:
            has_non_zero_amount = True
            payee_box_sum += raw_val

        # Block silent data loss: any populated source slot must map to a valid destination box for this form/year
        if raw_val != 0 and payer.form_type in FORM_BOX_DEFINITIONS:
            allowed_slots = FORM_BOX_DEFINITIONS[payer.form_type]
            if code_key not in allowed_slots:
                prior_info = PRIOR_YEAR_ONLY_AMOUNT_CODES.get(payer.form_type, {}).get(code_key)
                if prior_info is not None:
                    detail = prior_info[1]
                else:
                    detail = (
                        f"Pub. 1220 Payment Amount slot '{code_key}' has no valid IRS IRIS CSV destination "
                        f"on Form {payer.form_type}."
                    )
                errors.append(
                    PreflightIssue(
                        line=payee.line_number,
                        record_type="B",
                        code="unmapped_populated_amount_slot",
                        field=f"Payment Amount {code_key}",
                        message=(
                            f"Payee on line {payee.line_number} has {format_currency(raw_val)} in unmapped "
                            f"slot '{code_key}': {detail}"
                        ),
                        form_type=payer.form_type,
                        payer_index=payer_index,
                    )
                )

    for tax_field, tax_val in (
        ("State Income Tax Withheld", payee.state_tax_withheld_cents),
        ("Local Income Tax Withheld", payee.local_tax_withheld_cents),
    ):
        if not isinstance(tax_val, int) or isinstance(tax_val, bool):
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="malformed_amount",
                    field=tax_field,
                    message=f"Payee on line {payee.line_number} has malformed {tax_field}: {tax_val!r}.",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        elif tax_val < 0:
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="negative_amount",
                    field=tax_field,
                    message=f"Payee on line {payee.line_number} has negative {tax_field} ({format_currency(tax_val)}).",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        elif tax_val > 0:
            has_non_zero_amount = True

    # 5. IRS IRIS Portal Corrections Quarantine Check ('G'/'C' strictly forbidden in IRIS CSV uploads)
    corr_code = payee.corrected_indicator.strip().upper()
    is_corrected = corr_code in {"G", "C"}
    if is_corrected:
        warnings.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code="corrected_record_quarantined_for_iris_portal",
                field="Corrected Return Indicator",
                message=(
                    f"Payee on line {payee.line_number} is a Corrected return (Pub. 1220 code '{corr_code}'). "
                    f"IRS IRIS Taxpayer Portal strictly FORBIDS uploading Corrected 1099s via CSV — correct "
                    f"in-portal using the Original URID or via IRS A2A XML. Automatically excluded from IRIS "
                    f"upload batches and quarantined to {CORRECTED_QUARANTINE_FILENAME}."
                ),
                severity="warning",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    # 6. Non-CF/SF State Direct-Filing & State Withholding Warnings (IRS Pub. 1220 Table 1: 32 CF/SF states)
    if not is_foreign:
        st = payee.payee_state.strip().upper()
        if st in VALID_US_STATES_AND_TERRITORIES and st not in CFSF_PARTICIPATING_STATES:
            if st in NON_CFSF_DIRECT_FILING_STATES:
                mo_note = " (Missouri was removed from CF/SF)" if st == "MO" else ""
                warnings.append(
                    PreflightIssue(
                        line=payee.line_number,
                        record_type="B",
                        code="non_cfsf_state_direct_filing",
                        field="Recipient State",
                        message=(
                            f"Payee on line {payee.line_number} is in {st}, which does NOT participate in IRS "
                            f"Combined Federal/State Filing (CF/SF){mo_note}. File Form {payer.form_type} "
                            f"directly with the {st} state tax agency."
                        ),
                        severity="warning",
                        form_type=payer.form_type,
                        payer_index=payer_index,
                    )
                )
            elif st in NON_CFSF_NO_INCOME_TAX_STATES:
                warnings.append(
                    PreflightIssue(
                        line=payee.line_number,
                        record_type="B",
                        code="non_cfsf_state_direct_filing",
                        field="Recipient State",
                        message=(
                            f"Payee on line {payee.line_number} is in {st} (non-CF/SF state; no broad personal "
                            f"state income tax — verify any local/withholding filing requirements)."
                        ),
                        severity="warning",
                        form_type=payer.form_type,
                        payer_index=payer_index,
                    )
                )
            else:
                warnings.append(
                    PreflightIssue(
                        line=payee.line_number,
                        record_type="B",
                        code="non_cfsf_state_direct_filing",
                        field="Recipient State",
                        message=(
                            f"Payee on line {payee.line_number} is in jurisdiction {st}, which does NOT "
                            f"participate in IRS CF/SF. Verify direct local/territory filing requirements."
                        ),
                        severity="warning",
                        form_type=payer.form_type,
                        payer_index=payer_index,
                    )
                )

    if isinstance(payee.state_tax_withheld_cents, int) and not isinstance(payee.state_tax_withheld_cents, bool) and payee.state_tax_withheld_cents > 0:
        st_lbl = payee.payee_state.strip().upper() or "state"
        warnings.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code="state_withholding_direct_filing_required",
                field="State Income Tax Withheld",
                message=(
                    f"Payee on line {payee.line_number} reports {format_currency(payee.state_tax_withheld_cents)} "
                    f"in State Income Tax Withheld ({st_lbl}). IRS CF/SF does NOT satisfy state withholding "
                    f"reconciliation/direct-filing mandates — file directly with the {st_lbl} state tax agency."
                ),
                severity="warning",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    cfs_code = payee.combined_fed_state_code.strip()
    if cfs_code and cfs_code not in CFSF_CODE_TO_STATE:
        removed_note = " (Code 29 = Missouri, which was removed from CF/SF)" if cfs_code == "29" else ""
        warnings.append(
            PreflightIssue(
                line=payee.line_number,
                record_type="B",
                code="invalid_cfsf_state_code",
                field="Combined Fed/State Code",
                message=(
                    f"Payee on line {payee.line_number} has non-participating CF/SF code {cfs_code!r}"
                    f"{removed_note}. Only the 32 IRS Pub. 1220 Table 1 CF/SF states are forwarded by IRS IRIS."
                ),
                severity="warning",
                form_type=payer.form_type,
                payer_index=payer_index,
            )
        )

    is_direct_sales_return = (
        payer.form_type in {"1099-NEC", "1099-MISC"}
        and payee.direct_sales_indicator.strip() == "1"
    )
    if not has_non_zero_amount and not is_direct_sales_return:
        if is_corrected:
            warnings.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="zero_dollar_corrected_return",
                    field="Payment Amounts",
                    message=(
                        f"Corrected return on line {payee.line_number} reports $0.00 across all boxes "
                        "(permitted for void/zero-out corrections; verify intent)."
                    ),
                    severity="warning",
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )
        else:
            errors.append(
                PreflightIssue(
                    line=payee.line_number,
                    record_type="B",
                    code="zero_dollar_return",
                    field="Payment Amounts",
                    message=(
                        f"Payee on line {payee.line_number} is a zero-dollar blank return ($0.00 across all boxes). "
                        "IRS IRIS rejects original returns with zero reportable amounts."
                    ),
                    form_type=payer.form_type,
                    payer_index=payer_index,
                )
            )

    return payee_box_sum


def _redact_parser_message(msg: str, result: FireParseResult, *, mask_tins: bool) -> str:
    """Ensure parser-originated messages never expose raw 8/9-digit or hyphenated TINs when masking is enabled."""
    if not mask_tins:
        return msg
    return redact_tins_in_text(msg, result.collect_known_tins())


def run_preflight_checks(
    result: FireParseResult,
    *,
    target_tax_year: str = DEFAULT_TARGET_TAX_YEAR,
    mask_tins: bool = False,
    max_per_batch: int = IRIS_PORTAL_MAX_RETURNS_PER_CSV,
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    confirm_inferred_fields: bool = False,
    require_ambiguity_confirmation: bool = False,
) -> PreflightReport:
    """Execute full deterministic IRS IRIS pre-flight validation on a parsed FIRE result."""
    errors: list[PreflightIssue] = []
    warnings: list[PreflightIssue] = []

    # 1. Propagate structural/tie-out/numeric errors already detected by the FIRE parser
    #    (skip duplicate TIN errors because preflight runs unified strict TIN validation below)
    tin_codes_handled_by_preflight = {
        "invalid_transmitter_tin",
        "invalid_payer_tin",
        "invalid_payee_tin",
        "invalid_tin_format",
        "invalid_tin_placeholder",
        "invalid_ein_prefix",
        "invalid_ein_serial",
        "invalid_ssn_area",
        "invalid_ssn_group",
        "invalid_ssn_serial",
        "invalid_itin_range",
        "invalid_tin_digits",
    }
    for perr in result.errors:
        if perr.code in tin_codes_handled_by_preflight:
            continue
        errors.append(
            PreflightIssue(
                line=perr.line,
                record_type=perr.record_type,
                code=perr.code,
                field=perr.field_name or "FIRE Record",
                message=_redact_parser_message(perr.message, result, mask_tins=mask_tins),
                severity="error",
            )
        )

    # 2. Transmitter checks
    tx = result.transmitter
    if tx is not None:
        if target_tax_year and tx.payment_year != target_tax_year:
            errors.append(
                PreflightIssue(
                    line=tx.line_number,
                    record_type="T",
                    code="tax_year_mismatch",
                    field="Payment Year",
                    message=(
                        f"Transmitter T-record payment year is {tx.payment_year!r}, "
                        f"expected Tax Year {target_tax_year} for IRS IRIS filing."
                    ),
                )
            )
        if tx.test_file_indicator.strip().upper() == "T":
            warnings.append(
                PreflightIssue(
                    line=tx.line_number,
                    record_type="T",
                    code="test_file_indicator_set",
                    field="Test File Indicator",
                    message=(
                        "Transmitter T-record has Test File Indicator 'T' set. "
                        "Clear 'T' before submitting a live production return to the IRS."
                    ),
                    severity="warning",
                )
            )
        if tx.transmitter_tin.strip():
            t_ok, t_code, t_msg = _check_tin_preflight(
                tx.transmitter_tin, "1", role_label="Transmitter", mask_tins=mask_tins
            )
            if not t_ok:
                errors.append(
                    PreflightIssue(
                        line=tx.line_number,
                        record_type="T",
                        code=t_code,
                        field="Transmitter TIN",
                        message=t_msg,
                    )
                )

    # 3. Per-payer and per-payee checks + totals
    total_box_amount_cents = 0
    forms_counts: dict[str, int] = {}
    forms_amounts: dict[str, int] = {}
    bucket_counts: dict[tuple[str, str, str], int] = {}
    corrected_quarantined_count = 0
    non_cfsf_payee_count = 0
    non_cfsf_states_set: set[str] = set()
    state_withholding_payee_count = 0

    for grp in result.payer_groups:
        _validate_payer(
            grp.payer,
            payer_index=grp.payer_index,
            target_tax_year=target_tax_year,
            mask_tins=mask_tins,
            errors=errors,
            warnings=warnings,
        )
        form = grp.payer.form_type
        forms_counts.setdefault(form, 0)
        forms_amounts.setdefault(form, 0)

        for payee in grp.payees:
            payee_sum = _validate_payee(
                grp.payer,
                payee,
                payer_index=grp.payer_index,
                target_tax_year=target_tax_year,
                mask_tins=mask_tins,
                errors=errors,
                warnings=warnings,
            )
            total_box_amount_cents += payee_sum
            forms_counts[form] += 1
            forms_amounts[form] += payee_sum

            if is_corrected_payee(payee):
                corrected_quarantined_count += 1
            else:
                eff_yr = (payee.payment_year or grp.payer.payment_year or target_tax_year).strip()
                bkey = (eff_yr, grp.payer.payer_tin.strip(), form)
                bucket_counts[bkey] = bucket_counts.get(bkey, 0) + 1

            if not payee.foreign_country_indicator.strip():
                st_up = payee.payee_state.strip().upper()
                if st_up in VALID_US_STATES_AND_TERRITORIES and st_up not in CFSF_PARTICIPATING_STATES:
                    non_cfsf_payee_count += 1
                    non_cfsf_states_set.add(st_up)
            if isinstance(payee.state_tax_withheld_cents, int) and not isinstance(payee.state_tax_withheld_cents, bool) and payee.state_tax_withheld_cents > 0:
                state_withholding_payee_count += 1

    if result.total_payees == 0:
        errors.append(
            PreflightIssue(
                line=1,
                record_type="B",
                code="no_payee_records",
                field="Payee Records",
                message="No Payee 'B' records found in input file.",
            )
        )

    batch_limit = max(1, int(max_per_batch))
    forms_batches: dict[str, int] = {form: 0 for form in forms_counts}
    for (_yr, _ptin, form), bcnt in bucket_counts.items():
        if bcnt > 0:
            forms_batches[form] = forms_batches.get(form, 0) + math.ceil(bcnt / batch_limit)

    forms_summary: dict[str, dict[str, Any]] = {}
    total_batches_required = 0
    for form, cnt in forms_counts.items():
        batches = forms_batches.get(form, 0)
        total_batches_required += batches
        forms_summary[form] = {
            "return_count": cnt,
            "batches_required": batches,
            "total_box_amount_cents": forms_amounts[form],
            "total_box_amount_usd": format_cents(forms_amounts[form]),
            "total_box_amount_formatted": format_currency(forms_amounts[form]),
        }

    if total_batches_required > 1:
        warnings.append(
            PreflightIssue(
                line=1,
                record_type="FILE",
                code="iris_portal_batch_split_required",
                field="IRIS Portal CSV Limit",
                message=(
                    f"File requires {total_batches_required} IRIS Taxpayer Portal CSV uploads "
                    f"(max {batch_limit} returns per CSV per payer/year/form). Use --iris-batches to auto-split."
                ),
                severity="warning",
            )
        )

    ambiguity_holds = detect_field_ambiguities(
        result.payer_groups,
        payer_tin_type=payer_tin_type,
        individual_name_order=individual_name_order,
        confirm_inferred_fields=confirm_inferred_fields,
    )
    for hold in ambiguity_holds:
        issue = PreflightIssue(
            line=int(hold["line"]),
            record_type=str(hold["record_type"]),
            code=str(hold["code"]),
            field=str(hold["field"]),
            message=str(hold["message"]),
            severity="error" if require_ambiguity_confirmation else "warning",
            payer_index=hold.get("payer_index"),
        )
        if require_ambiguity_confirmation:
            errors.append(issue)
        else:
            warnings.append(issue)

    if mask_tins:
        known_tins = result.collect_known_tins()
        errors = [
            PreflightIssue(
                line=e.line,
                record_type=e.record_type,
                code=e.code,
                field=e.field,
                message=redact_tins_in_text(e.message, known_tins),
                severity=e.severity,
                form_type=e.form_type,
                payer_index=e.payer_index,
            )
            for e in errors
        ]
        warnings = [
            PreflightIssue(
                line=w.line,
                record_type=w.record_type,
                code=w.code,
                field=w.field,
                message=redact_tins_in_text(w.message, known_tins),
                severity=w.severity,
                form_type=w.form_type,
                payer_index=w.payer_index,
            )
            for w in warnings
        ]
        ambiguity_holds = [
            {
                **h,
                "message": redact_tins_in_text(str(h.get("message", "")), known_tins),
            }
            for h in ambiguity_holds
        ]

    ready_to_file = len(errors) == 0 and result.total_payees > 0

    return PreflightReport(
        source_file=result.source_name,
        target_tax_year=target_tax_year,
        ready_to_file=ready_to_file,
        errors=errors,
        warnings=warnings,
        total_payers=len(result.payer_groups),
        total_payees=result.total_payees,
        total_box_amount_cents=total_box_amount_cents,
        forms_summary=forms_summary,
        irs_portal_batches_required=total_batches_required,
        tins_masked=mask_tins,
        corrected_quarantined_count=corrected_quarantined_count,
        non_cfsf_payee_count=non_cfsf_payee_count,
        non_cfsf_states_found=sorted(non_cfsf_states_set),
        state_withholding_payee_count=state_withholding_payee_count,
        ambiguity_holds=ambiguity_holds,
        unresolved_ambiguity_count=len(ambiguity_holds),
    )


def render_preflight_markdown(report: PreflightReport) -> str:
    """Render a clean, human-readable Markdown IRS IRIS Pre-Flight Report."""
    status_badge = "READY TO FILE" if report.ready_to_file else "ACTION REQUIRED (BLOCKERS FOUND)"
    non_cfsf_summary = (
        f"`{report.non_cfsf_payee_count}` payee(s) in `{', '.join(report.non_cfsf_states_found)}`"
        if report.non_cfsf_payee_count
        else "`0` (all payees in CF/SF participating states or foreign)"
    )
    lines: list[str] = [
        "# IRS IRIS Pre-Flight Validation Report",
        "",
        f"- **Status:** `{status_badge}`",
        f"- **Source File:** `{report.source_file}`",
        f"- **Target Tax Year:** `{report.target_tax_year}`",
        f"- **Payers / Returns:** `{report.total_payers}` payer(s), `{report.total_payees}` return(s)",
        f"- **Total Box Amount (USD):** `{report.total_box_amount_formatted}` (`${report.total_box_amount_usd}`)",
        f"- **IRIS Portal CSV Batches Required (<=100/file):** `{report.irs_portal_batches_required}`",
        f"- **Quarantined Corrected ('G'/'C') Returns:** `{report.corrected_quarantined_count}` (excluded from IRIS CSV upload; use IRIS URID or A2A XML)",
        f"- **Non-CF/SF State Payees:** {non_cfsf_summary}",
        f"- **State Tax Withholding Payees:** `{report.state_withholding_payee_count}` (direct state filing required)",
        f"- **Errors / Warnings:** `{len(report.errors)}` error(s), `{len(report.warnings)}` warning(s)",
        f"- **TIN Masking:** `{'Masked' if report.tins_masked else 'Unmasked'}`",
        "",
    ]

    if report.forms_summary:
        lines.extend(
            [
                "## Form Summary",
                "",
                "| Form Type | Returns | IRIS Portal Batches (<=100) | Total Box Amount |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for form, stats in report.forms_summary.items():
            lines.append(
                f"| {form} | {stats['return_count']} | {stats['batches_required']} | {stats['total_box_amount_formatted']} |"
            )
        lines.append("")

    if report.errors:
        lines.extend(
            [
                f"## Blocking Errors ({len(report.errors)})",
                "",
                "| Line | Record | Code | Field | Detail |",
                "| ---: | :---: | --- | --- | --- |",
            ]
        )
        for err in report.errors:
            safe_msg = err.message.replace("|", "\\|")
            lines.append(
                f"| {err.line} | `{err.record_type}` | `{err.code}` | {err.field} | {safe_msg} |"
            )
        lines.append("")
    else:
        lines.extend(["## Blocking Errors (0)", "", "No IRS IRIS pre-flight blockers detected.", ""])

    if report.warnings:
        lines.extend(
            [
                f"## Warnings ({len(report.warnings)})",
                "",
                "| Line | Record | Code | Field | Detail |",
                "| ---: | :---: | --- | --- | --- |",
            ]
        )
        for warn in report.warnings:
            safe_msg = warn.message.replace("|", "\\|")
            lines.append(
                f"| {warn.line} | `{warn.record_type}` | `{warn.code}` | {warn.field} | {safe_msg} |"
            )
        lines.append("")

    lines.extend(
        [
            "---",
            "Generated 100% offline by VergeDocs 1099 Converter (https://vergedocs.com/tools/1099-converter/).",
            "Independent utility — not affiliated with or endorsed by the IRS.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_preflight_report(report: PreflightReport, output_path: str | Path) -> Path:
    """Write pre-flight report as Markdown (.md) or JSON (default / .json)."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() in {".md", ".markdown"}:
        path.write_text(render_preflight_markdown(report), encoding="utf-8")
    else:
        path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path
