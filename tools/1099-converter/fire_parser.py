"""IRS Publication 1220 FIRE 750-Byte Fixed-Width Parser & IRIS CSV Exporter.

Supports T, A, B, C, K, and F records for Forms 1099-NEC, 1099-MISC, 1099-INT,
and 1099-DIV. Performs exact integer-cents control tie-outs, preserves leading
zeros on TINs, ZIP codes, and account numbers, and exports IRS IRIS-compatible
CSV plus a structured JSON reconciliation report — 100% locally in memory with
zero network calls and zero temporary files.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

RECORD_WIDTH = 750
RECORD_WIDTH_CRLF_PAYLOAD = 748

# 16 payment amount slots in Payee "B" records (1-based pos 55..246, 12 bytes each)
B_AMOUNT_CODES: tuple[str, ...] = (
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "A",
    "B",
    "C",
    "D",
    "E",
    "F",
    "G",
)

# 18 control total slots in "C" and "K" records (1-based pos 16..339, 18 bytes each)
C_CONTROL_CODES: tuple[str, ...] = B_AMOUNT_CODES + ("H", "J")

# IRS Pub. 1220 A-Record Type of Return codes (pos 26-27, stripped uppercase)
RETURN_TYPE_MAP: dict[str, str] = {
    "NE": "1099-NEC",
    "A": "1099-MISC",
    "6": "1099-INT",
    "1": "1099-DIV",
    "9": "1099-R",
    "MC": "1099-K",
    "B": "1099-B",
}

FORM_TO_RETURN_TYPE: dict[str, str] = {form: code for code, form in RETURN_TYPE_MAP.items()}

# Official IRS 2-digit EIN campus prefixes
VALID_EIN_PREFIXES: frozenset[str] = frozenset(
    {
        *(f"{n:02d}" for n in range(1, 7)),
        *(f"{n:02d}" for n in range(10, 17)),
        *(f"{n:02d}" for n in range(20, 28)),
        *(f"{n:02d}" for n in range(30, 49)),
        *(f"{n:02d}" for n in range(50, 69)),
        *(f"{n:02d}" for n in range(71, 78)),
        *(f"{n:02d}" for n in range(80, 89)),
        *(f"{n:02d}" for n in range(90, 96)),
        "98",
        "99",
    }
)

VALID_ITIN_MIDDLE_DIGITS: frozenset[int] = frozenset(
    set(range(50, 66)) | set(range(70, 89)) | {90, 91, 92} | set(range(94, 100))
)

# Form-specific mapping from Pub. 1220 Amount Code -> (IRIS CSV Column Header, Short Box Label)
FORM_BOX_DEFINITIONS: dict[str, dict[str, tuple[str, str]]] = {
    "1099-NEC": {
        "1": ("Box 1 Nonemployee Compensation", "Box 1 (Nonemployee Compensation)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
    },
    "1099-MISC": {
        "1": ("Box 1 Rents", "Box 1 (Rents)"),
        "2": ("Box 2 Royalties", "Box 2 (Royalties)"),
        "3": ("Box 3 Other Income", "Box 3 (Other Income)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 Fishing Boat Proceeds", "Box 5 (Fishing Boat Proceeds)"),
        "6": ("Box 6 Medical and Health Care Payments", "Box 6 (Medical/Health Payments)"),
        "8": ("Box 8 Substitute Payments in Lieu of Dividends or Interest", "Box 8 (Substitute Payments)"),
        "A": ("Box 9 Crop Insurance Proceeds", "Box 9 (Crop Insurance)"),
        "B": ("Box 10 Gross Proceeds Paid to an Attorney", "Box 10 (Attorney Proceeds)"),
        "F": ("Box 11 Fish Purchased for Resale", "Box 11 (Fish Purchased for Resale)"),
        "C": ("Box 12 Section 409A Deferrals", "Box 12 (Section 409A Deferrals)"),
        "D": ("Box 14 Excess Golden Parachute Payments", "Box 14 (Golden Parachute)"),
        "E": ("Box 15 Nonqualified Deferred Compensation", "Box 15 (Nonqualified Deferred Comp)"),
    },
    "1099-INT": {
        "1": ("Box 1 Interest Income", "Box 1 (Interest Income)"),
        "2": ("Box 2 Early Withdrawal Penalty", "Box 2 (Early Withdrawal Penalty)"),
        "3": ("Box 3 Interest on US Savings Bonds and Treasury Obligations", "Box 3 (US Savings Bonds/Treasury)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 Investment Expenses", "Box 5 (Investment Expenses)"),
        "6": ("Box 6 Foreign Tax Paid", "Box 6 (Foreign Tax Paid)"),
        "8": ("Box 8 Tax-Exempt Interest", "Box 8 (Tax-Exempt Interest)"),
        "9": ("Box 9 Specified Private Activity Bond Interest", "Box 9 (Private Activity Bond Interest)"),
        "A": ("Box 10 Market Discount", "Box 10 (Market Discount)"),
        "B": ("Box 11 Bond Premium", "Box 11 (Bond Premium)"),
        "E": ("Box 12 Bond Premium on Treasury Obligations", "Box 12 (Treasury Bond Premium)"),
        "D": ("Box 13 Bond Premium on Tax-Exempt Bond", "Box 13 (Tax-Exempt Bond Premium)"),
    },
    "1099-DIV": {
        "1": ("Box 1a Total Ordinary Dividends", "Box 1a (Ordinary Dividends)"),
        "2": ("Box 1b Qualified Dividends", "Box 1b (Qualified Dividends)"),
        "3": ("Box 2a Total Capital Gain Distribution", "Box 2a (Capital Gain Distribution)"),
        "6": ("Box 2b Unrecaptured Sec 1250 Gain", "Box 2b (Sec 1250 Gain)"),
        "7": ("Box 2c Section 1202 Gain", "Box 2c (Sec 1202 Gain)"),
        "8": ("Box 2d Collectibles 28 Pct Gain", "Box 2d (Collectibles Gain)"),
        "5": ("Box 2f Section 897 Capital Gain", "Box 2f (Sec 897 Capital Gain)"),
        "9": ("Box 3 Nondividend Distributions", "Box 3 (Nondividend Distributions)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
        "A": ("Box 5 Section 199A Dividends", "Box 5 (Sec 199A Dividends)"),
        "B": ("Box 6 Investment Expenses", "Box 6 (Investment Expenses)"),
        "C": ("Box 7 Foreign Tax Paid", "Box 7 (Foreign Tax Paid)"),
        "D": ("Box 9 Cash Liquidation Distributions", "Box 9 (Cash Liquidation)"),
        "E": ("Box 10 Noncash Liquidation Distributions", "Box 10 (Noncash Liquidation)"),
        "F": ("Box 12 Exempt-Interest Dividends", "Box 12 (Exempt-Interest Dividends)"),
        "G": ("Box 13 Specified Private Activity Bond Interest Dividends", "Box 13 (Private Activity Dividends)"),
    },
    "1099-R": {
        "1": ("Box 1 Gross Distribution", "Box 1 (Gross Distribution)"),
        "2": ("Box 2a Taxable Amount", "Box 2a (Taxable Amount)"),
        "3": ("Box 3 Capital Gain", "Box 3 (Capital Gain)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 Employee Contributions", "Box 5 (Employee Contributions)"),
        "6": ("Box 6 Net Unrealized Appreciation", "Box 6 (Net Unrealized Appreciation)"),
        "8": ("Box 8 Other", "Box 8 (Other)"),
        "9": ("Box 9a Total Employee Contributions", "Box 9a (Total Employee Contributions)"),
        "A": ("Box 10 Amount Allocable to IRR Within 5 Years", "Box 10 (Amount Allocable to IRR)"),
    },
    "1099-K": {
        "1": ("Box 1a Gross Amount of Payment Card/Third Party Network Transactions", "Box 1a (Gross Payment Transactions)"),
        "2": ("Box 1b Card Not Present Transactions", "Box 1b (Card Not Present)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5a January", "Box 5a (January)"),
        "6": ("Box 5b February", "Box 5b (February)"),
        "7": ("Box 5c March", "Box 5c (March)"),
        "8": ("Box 5d April", "Box 5d (April)"),
        "9": ("Box 5e May", "Box 5e (May)"),
        "A": ("Box 5f June", "Box 5f (June)"),
        "B": ("Box 5g July", "Box 5g (July)"),
        "C": ("Box 5h August", "Box 5h (August)"),
        "D": ("Box 5i September", "Box 5i (September)"),
        "E": ("Box 5j October", "Box 5j (October)"),
        "F": ("Box 5k November", "Box 5k (November)"),
        "G": ("Box 5l December", "Box 5l (December)"),
    },
    "1099-B": {
        "2": ("Box 1d Proceeds", "Box 1d (Proceeds)"),
        "3": ("Box 1e Cost or Other Basis", "Box 1e (Cost or Other Basis)"),
        "4": ("Box 4 Federal Income Tax Withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 1g Wash Sale Loss Disallowed", "Box 1g (Wash Sale Loss Disallowed)"),
        "7": ("Box 8 Profit or Loss Realized on Closed Contracts", "Box 8 (Closed Contracts Profit/Loss)"),
        "8": ("Box 9 Unrealized Profit or Loss Prior Year", "Box 9 (Unrealized Prior Year)"),
        "9": ("Box 10 Unrealized Profit or Loss Current Year", "Box 10 (Unrealized Current Year)"),
        "A": ("Box 11 Aggregate Profit or Loss on Contracts", "Box 11 (Aggregate Profit/Loss)"),
        "B": ("Box 13 Bartering", "Box 13 (Bartering)"),
        "D": ("Box 1f Accrued Market Discount", "Box 1f (Accrued Market Discount)"),
    },
}

TIN_TYPE_LABELS: dict[str, str] = {
    "1": "EIN",
    "2": "SSN",
    "": "UNKNOWN",
}


def format_cents(cents: int) -> str:
    """Format an integer cent amount as a plain decimal string (e.g. '201509.00')."""
    negative = cents < 0
    abs_cents = abs(cents)
    dollars = abs_cents // 100
    rem = abs_cents % 100
    prefix = "-" if negative else ""
    return f"{prefix}{dollars}.{rem:02d}"


def format_currency(cents: int) -> str:
    """Format an integer cent amount with comma grouping (e.g. '$201,509.00')."""
    negative = cents < 0
    abs_cents = abs(cents)
    dollars = abs_cents // 100
    rem = abs_cents % 100
    prefix = "-$" if negative else "$"
    return f"{prefix}{dollars:,}.{rem:02d}"


def mask_tin(tin: str, tin_type: str = "") -> str:
    """Mask a 9-digit TIN so only the last 4 digits remain visible."""
    cleaned = tin.strip()
    if not cleaned:
        return ""
    last4 = cleaned[-4:] if len(cleaned) >= 4 else cleaned
    if tin_type == "1":
        return f"**-***{last4}"
    if tin_type == "2":
        return f"***-**-{last4}"
    return f"*****{last4}"


def validate_tin(
    raw_tin: str,
    tin_type: str = "",
    *,
    strict: bool = True,
) -> tuple[bool, str, str]:
    """Validate a 9-digit TIN/EIN/SSN/ITIN against IRS structural and digit rules.

    Returns (is_valid, error_code, detail_message).
    """
    tin = (raw_tin or "").strip()
    if len(tin) != 9 or not tin.isdigit():
        return (
            False,
            "invalid_tin_format",
            f"TIN must be exactly 9 numeric digits (got {tin!r}, length {len(tin)}).",
        )

    if len(set(tin)) == 1:
        return (
            False,
            "invalid_tin_placeholder",
            f"TIN {tin!r} is an invalid repeated-digit placeholder.",
        )

    if tin in {"123456789", "987654321"}:
        return (
            False,
            "invalid_tin_placeholder",
            f"TIN {tin!r} is an invalid sequential placeholder.",
        )

    if not strict:
        return True, "", ""

    ttype = (tin_type or "").strip()
    if ttype == "1":
        prefix = tin[:2]
        if prefix not in VALID_EIN_PREFIXES:
            return (
                False,
                "invalid_ein_prefix",
                f"EIN {tin!r} has unassigned IRS campus prefix {prefix!r}.",
            )
        if tin[2:] == "0000000":
            return False, "invalid_ein_serial", f"EIN {tin!r} cannot have all-zero suffix."
        return True, "", ""

    if ttype == "2":
        area = int(tin[:3])
        group = int(tin[3:5])
        serial = int(tin[5:])
        if area == 0 or area == 666:
            return (
                False,
                "invalid_ssn_area",
                f"SSN/ITIN {tin!r} has invalid area number {tin[:3]!r}.",
            )
        if area >= 900:
            if group not in VALID_ITIN_MIDDLE_DIGITS:
                return (
                    False,
                    "invalid_itin_range",
                    f"ITIN {tin!r} has invalid 4th-5th digit range {tin[3:5]!r}.",
                )
        elif group == 0:
            return False, "invalid_ssn_group", f"SSN {tin!r} cannot have group '00'."
        if serial == 0:
            return False, "invalid_ssn_serial", f"SSN/ITIN {tin!r} cannot have serial '0000'."
        return True, "", ""

    # Unknown TIN type: accept if valid as either EIN or SSN/ITIN
    ein_ok, _, _ = validate_tin(tin, "1", strict=True)
    ssn_ok, _, _ = validate_tin(tin, "2", strict=True)
    if ein_ok or ssn_ok:
        return True, "", ""
    return (
        False,
        "invalid_tin_digits",
        f"TIN {tin!r} failed strict IRS EIN prefix and SSN/ITIN digit validation.",
    )


def _slice1(record: str, start_1based: int, end_1based: int) -> str:
    """Extract an inclusive 1-based Pub. 1220 field slice."""
    return record[start_1based - 1 : end_1based]


def _parse_int_field(
    raw: str,
    *,
    line_number: int,
    record_type: str,
    field_name: str,
    errors: list[ValidationIssue],
    allow_blank: bool = True,
    byte_start: int | None = None,
    byte_end: int | None = None,
) -> int:
    pos_note = f" (pos {byte_start}-{byte_end})" if byte_start and byte_end else ""
    stripped = raw.strip()
    if not stripped:
        if not allow_blank:
            errors.append(
                ValidationIssue(
                    line=line_number,
                    record_type=record_type,
                    code="missing_numeric_field",
                    message=f"Required numeric field '{field_name}'{pos_note} is blank.",
                    byte_start=byte_start,
                    byte_end=byte_end,
                    field_name=field_name,
                )
            )
        return 0
    if not stripped.isdigit():
        errors.append(
            ValidationIssue(
                line=line_number,
                record_type=record_type,
                code="invalid_numeric_field",
                message=f"Field '{field_name}'{pos_note} contains non-numeric characters: {stripped!r}.",
                byte_start=byte_start,
                byte_end=byte_end,
                field_name=field_name,
            )
        )
        return 0
    return int(stripped)


@dataclass(frozen=True)
class ValidationIssue:
    """Structured parser error or warning tied to a specific line, record, and Pub. 1220 byte range."""

    line: int
    record_type: str
    code: str
    message: str
    severity: str = "error"
    byte_start: int | None = None
    byte_end: int | None = None
    field_name: str = ""

    @property
    def byte_range(self) -> str:
        if self.byte_start is None:
            return ""
        if self.byte_end is None or self.byte_end == self.byte_start:
            return str(self.byte_start)
        return f"{self.byte_start}-{self.byte_end}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "record_type": self.record_type,
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
            "byte_start": self.byte_start,
            "byte_end": self.byte_end,
            "byte_range": self.byte_range,
            "field_name": self.field_name,
        }


@dataclass
class TransmitterRecord:
    line_number: int
    payment_year: str
    prior_year_indicator: str
    transmitter_tin: str
    tcc: str
    test_file_indicator: str
    foreign_entity_indicator: str
    transmitter_name: str
    company_name: str
    company_address: str
    company_city: str
    company_state: str
    company_zip: str
    total_payees: int
    contact_name: str
    contact_phone: str
    contact_email: str
    sequence_number: str


@dataclass
class PayerRecord:
    line_number: int
    payment_year: str
    combined_fed_state_indicator: str
    payer_tin: str
    payer_name_control: str
    last_filing_indicator: str
    return_type_code: str
    form_type: str
    amount_codes: str
    foreign_entity_indicator: str
    payer_name_1: str
    payer_name_2: str
    transfer_agent_indicator: str
    payer_address: str
    payer_city: str
    payer_state: str
    payer_zip: str
    payer_phone: str
    sequence_number: str


@dataclass
class PayeeRecord:
    line_number: int
    payer_index: int
    form_type: str
    payment_year: str
    corrected_indicator: str
    name_control: str
    tin_type: str
    payee_tin: str
    account_number: str
    office_code: str
    amounts_cents: dict[str, int]
    foreign_country_indicator: str
    payee_name_1: str
    payee_name_2: str
    payee_address: str
    payee_city: str
    payee_state: str
    payee_zip: str
    sequence_number: str
    second_tin_notice: str
    direct_sales_indicator: str
    fatca_indicator: str
    state_tax_withheld_cents: int
    local_tax_withheld_cents: int
    combined_fed_state_code: str


@dataclass
class ControlRecord:
    line_number: int
    payee_count: int
    control_totals_cents: dict[str, int]
    sequence_number: str


@dataclass
class StateTotalRecord:
    line_number: int
    payee_count: int
    control_totals_cents: dict[str, int]
    state_tax_withheld_cents: int
    local_tax_withheld_cents: int
    combined_fed_state_code: str
    sequence_number: str


@dataclass
class EndRecord:
    line_number: int
    payer_count: int
    total_payees: int
    sequence_number: str


@dataclass
class PayerGroup:
    payer_index: int
    payer: PayerRecord
    payees: list[PayeeRecord] = field(default_factory=list)
    control: ControlRecord | None = None
    state_totals: list[StateTotalRecord] = field(default_factory=list)


@dataclass
class BoxTieOut:
    code: str
    box_label: str
    computed_cents: int
    control_total_cents: int

    @property
    def delta_cents(self) -> int:
        return self.computed_cents - self.control_total_cents

    @property
    def passed(self) -> bool:
        return self.computed_cents == self.control_total_cents

    def to_dict(self) -> dict[str, Any]:
        return {
            "amount_code": self.code,
            "box_label": self.box_label,
            "computed_cents": self.computed_cents,
            "control_total_cents": self.control_total_cents,
            "computed_dollars": format_cents(self.computed_cents),
            "control_total_dollars": format_cents(self.control_total_cents),
            "computed_formatted": format_currency(self.computed_cents),
            "control_total_formatted": format_currency(self.control_total_cents),
            "delta_cents": self.delta_cents,
            "passed": self.passed,
        }


@dataclass
class FireParseResult:
    """Complete parsed representation and reconciliation results of a FIRE file."""

    source_name: str
    transmitter: TransmitterRecord | None
    payer_groups: list[PayerGroup]
    end_record: EndRecord | None
    record_counts: dict[str, int]
    errors: list[ValidationIssue]
    warnings: list[ValidationIssue]
    payer_tie_outs: list[dict[str, Any]]
    transmission_checks: dict[str, Any]
    tie_out_passed: bool

    @property
    def all_payees(self) -> list[tuple[PayerRecord, PayeeRecord]]:
        rows: list[tuple[PayerRecord, PayeeRecord]] = []
        for group in self.payer_groups:
            for payee in group.payees:
                rows.append((group.payer, payee))
        return rows

    @property
    def total_payees(self) -> int:
        return sum(len(g.payees) for g in self.payer_groups)

    def to_reconciliation_dict(
        self,
        *,
        mask_tins: bool = False,
        export_mode: str = "licensed",
        license_tier: str = "standard",
        payees_exported: int | None = None,
    ) -> dict[str, Any]:
        total_payees = self.total_payees
        exported = total_payees if payees_exported is None else min(payees_exported, total_payees)

        transmitter_dict: dict[str, Any] | None = None
        if self.transmitter is not None:
            t_tin = (
                mask_tin(self.transmitter.transmitter_tin, "1")
                if mask_tins
                else self.transmitter.transmitter_tin
            )
            transmitter_dict = {
                "payment_year": self.transmitter.payment_year,
                "transmitter_tin": t_tin,
                "tcc": self.transmitter.tcc,
                "test_file": self.transmitter.test_file_indicator == "T",
                "transmitter_name": self.transmitter.transmitter_name,
                "company_name": self.transmitter.company_name,
                "company_city": self.transmitter.company_city,
                "company_state": self.transmitter.company_state,
                "company_zip": self.transmitter.company_zip,
                "declared_total_payees": self.transmitter.total_payees,
            }

        sanitized_payers: list[dict[str, Any]] = []
        for p in self.payer_tie_outs:
            item = dict(p)
            if mask_tins and item.get("payer_tin"):
                item["payer_tin"] = mask_tin(str(item["payer_tin"]), "1")
            sanitized_payers.append(item)

        return {
            "product": "VergeDocs 1099 Converter",
            "version": "1.0.0",
            "source_file": self.source_name,
            "offline_verified": True,
            "tie_out_passed": self.tie_out_passed,
            "record_counts": dict(self.record_counts),
            "transmitter": transmitter_dict,
            "payers": sanitized_payers,
            "transmission_checks": dict(self.transmission_checks),
            "errors": [e.to_dict() for e in self.errors],
            "warnings": [w.to_dict() for w in self.warnings],
            "export": {
                "mode": export_mode,
                "license_tier": license_tier,
                "payees_in_file": total_payees,
                "payees_exported": exported,
                "tins_masked": mask_tins,
                "preview_truncated": exported < total_payees,
            },
        }


def _split_fire_records(raw_text: str) -> tuple[list[tuple[int, str]], bool]:
    """Split a FIRE text payload into (1-based line_number, record_text) tuples.

    Supports:
    - Line-delimited records (CRLF or LF), where each line is 750 chars (or 748 + CRLF).
    - Continuous un-delimited 750-byte blocks with no newlines.
    """
    if not raw_text:
        return [], False

    has_newlines = "\n" in raw_text or "\r" in raw_text
    if not has_newlines and len(raw_text) >= RECORD_WIDTH and len(raw_text) % RECORD_WIDTH == 0:
        records: list[tuple[int, str]] = []
        for idx in range(0, len(raw_text), RECORD_WIDTH):
            records.append((idx // RECORD_WIDTH + 1, raw_text[idx : idx + RECORD_WIDTH]))
        return records, False

    lines = raw_text.splitlines()
    # Ignore trailing empty lines only if strictly empty at EOF? Better: check each line.
    records = [(idx + 1, line) for idx, line in enumerate(lines)]
    return records, True


def parse_fire_text(
    raw_text: str,
    *,
    source_name: str = "<memory>",
    strict_tin: bool | None = None,
) -> FireParseResult:
    """Parse an IRS Pub. 1220 FIRE 750-byte fixed-width string completely in memory."""
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    record_counts: dict[str, int] = {"T": 0, "A": 0, "B": 0, "C": 0, "K": 0, "F": 0, "other": 0, "total": 0}

    records, is_line_delimited = _split_fire_records(raw_text)
    if not records:
        errors.append(
            ValidationIssue(
                line=1,
                record_type="",
                code="empty_file",
                message="Input FIRE file is empty.",
            )
        )
        return FireParseResult(
            source_name=source_name,
            transmitter=None,
            payer_groups=[],
            end_record=None,
            record_counts=record_counts,
            errors=errors,
            warnings=warnings,
            payer_tie_outs=[],
            transmission_checks={},
            tie_out_passed=False,
        )

    transmitter: TransmitterRecord | None = None
    payer_groups: list[PayerGroup] = []
    current_group: PayerGroup | None = None
    end_record: EndRecord | None = None

    for line_no, raw_line in records:
        record_counts["total"] += 1
        if not raw_line:
            record_counts["other"] += 1
            errors.append(
                ValidationIssue(
                    line=line_no,
                    record_type="",
                    code="empty_record",
                    message=f"Line {line_no} is empty; expected a 750-byte FIRE record.",
                )
            )
            continue

        rec_type = raw_line[0]
        rec_len = len(raw_line)

        if rec_len == RECORD_WIDTH:
            line = raw_line
        elif is_line_delimited and rec_len == RECORD_WIDTH_CRLF_PAYLOAD:
            # Standard IRS Pub. 1220 748 payload bytes + 2-byte CRLF = 750 bytes total
            line = raw_line + "  "
        else:
            errors.append(
                ValidationIssue(
                    line=line_no,
                    record_type=rec_type,
                    code="invalid_record_length",
                    message=(
                        f"Line {line_no} ({rec_type!r} record, pos 1-{RECORD_WIDTH}) has length {rec_len}; "
                        f"expected {RECORD_WIDTH} bytes (or {RECORD_WIDTH_CRLF_PAYLOAD} bytes + CRLF)."
                    ),
                    byte_start=1,
                    byte_end=RECORD_WIDTH,
                    field_name="Record Length",
                )
            )
            # Pad short lines only so downstream diagnostics can still report structural context
            line = raw_line.ljust(RECORD_WIDTH) if rec_len < RECORD_WIDTH else raw_line[:RECORD_WIDTH]

        if rec_type == "T":
            record_counts["T"] += 1
            if transmitter is not None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="T",
                        code="duplicate_t_record",
                        message="Multiple Transmitter 'T' records found in a single FIRE file (pos 1).",
                        byte_start=1,
                        byte_end=1,
                        field_name="Record Type",
                    )
                )
            t_test_ind = _slice1(line, 28, 28).strip()
            t_tin = _slice1(line, 7, 15).strip()
            if t_tin:
                enforce_strict_t = strict_tin if strict_tin is not None else (t_test_ind != "T")
                t_ok, t_code, t_msg = validate_tin(t_tin, "1", strict=enforce_strict_t)
                if not t_ok:
                    mapped_code = "invalid_transmitter_tin" if t_code == "invalid_tin_format" else t_code
                    errors.append(
                        ValidationIssue(
                            line=line_no,
                            record_type="T",
                            code=mapped_code,
                            message=f"T-record Transmitter TIN (pos 7-15): {t_msg}",
                            byte_start=7,
                            byte_end=15,
                            field_name="Transmitter TIN",
                        )
                    )
            transmitter = TransmitterRecord(
                line_number=line_no,
                payment_year=_slice1(line, 2, 5).strip(),
                prior_year_indicator=_slice1(line, 6, 6).strip(),
                transmitter_tin=t_tin,
                tcc=_slice1(line, 16, 20).strip(),
                test_file_indicator=t_test_ind,
                foreign_entity_indicator=_slice1(line, 29, 29).strip(),
                transmitter_name=(_slice1(line, 30, 69).strip() + " " + _slice1(line, 70, 109).strip()).strip(),
                company_name=(_slice1(line, 110, 149).strip() + " " + _slice1(line, 150, 189).strip()).strip(),
                company_address=_slice1(line, 190, 229).strip(),
                company_city=_slice1(line, 230, 269).strip(),
                company_state=_slice1(line, 270, 271).strip(),
                company_zip=_slice1(line, 272, 280).strip(),
                total_payees=_parse_int_field(
                    _slice1(line, 296, 303),
                    line_number=line_no,
                    record_type="T",
                    field_name="Total Number of Payees",
                    errors=errors,
                    byte_start=296,
                    byte_end=303,
                ),
                contact_name=_slice1(line, 304, 343).strip(),
                contact_phone=_slice1(line, 344, 358).strip(),
                contact_email=_slice1(line, 359, 408).strip(),
                sequence_number=_slice1(line, 500, 507).strip(),
            )

        elif rec_type == "A":
            record_counts["A"] += 1
            if current_group is not None and current_group.control is None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="A",
                        code="missing_c_record",
                        message=f"Payer #{current_group.payer_index} ended without a Control 'C' record.",
                        byte_start=1,
                        byte_end=1,
                        field_name="Record Type",
                    )
                )
            raw_return_type = _slice1(line, 26, 27).strip().upper()
            form_type = RETURN_TYPE_MAP.get(raw_return_type, f"UNKNOWN({raw_return_type or 'BLANK'})")
            if raw_return_type not in RETURN_TYPE_MAP:
                supported_desc = ", ".join(f"{k} ({v})" for k, v in RETURN_TYPE_MAP.items())
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="A",
                        code="unsupported_return_type",
                        message=(
                            f"Unsupported A-record Type of Return {raw_return_type!r} at pos 26-27. "
                            f"Supported codes: {supported_desc}."
                        ),
                        byte_start=26,
                        byte_end=27,
                        field_name="Type of Return",
                    )
                )
            payer_tin = _slice1(line, 12, 20).strip()
            is_test_file = transmitter is not None and transmitter.test_file_indicator == "T"
            enforce_strict_a = strict_tin if strict_tin is not None else (not is_test_file)
            a_ok, a_code, a_msg = validate_tin(payer_tin, "1", strict=enforce_strict_a)
            if not a_ok:
                mapped_a_code = "invalid_payer_tin" if a_code == "invalid_tin_format" else a_code
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="A",
                        code=mapped_a_code,
                        message=f"A-record Payer TIN on line {line_no} (pos 12-20): {a_msg}",
                        byte_start=12,
                        byte_end=20,
                        field_name="Payer TIN",
                    )
                )
            payer = PayerRecord(
                line_number=line_no,
                payment_year=_slice1(line, 2, 5).strip(),
                combined_fed_state_indicator=_slice1(line, 6, 6).strip(),
                payer_tin=payer_tin,
                payer_name_control=_slice1(line, 21, 24).strip(),
                last_filing_indicator=_slice1(line, 25, 25).strip(),
                return_type_code=raw_return_type,
                form_type=form_type,
                amount_codes=_slice1(line, 28, 45).strip().upper(),
                foreign_entity_indicator=_slice1(line, 52, 52).strip(),
                payer_name_1=_slice1(line, 53, 92).strip(),
                payer_name_2=_slice1(line, 93, 132).strip(),
                transfer_agent_indicator=_slice1(line, 133, 133).strip(),
                payer_address=_slice1(line, 134, 173).strip(),
                payer_city=_slice1(line, 174, 213).strip(),
                payer_state=_slice1(line, 214, 215).strip(),
                payer_zip=_slice1(line, 216, 224).strip(),
                payer_phone=_slice1(line, 225, 239).strip(),
                sequence_number=_slice1(line, 500, 507).strip(),
            )
            current_group = PayerGroup(payer_index=len(payer_groups) + 1, payer=payer)
            payer_groups.append(current_group)

        elif rec_type == "B":
            record_counts["B"] += 1
            if current_group is None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="B",
                        code="orphan_b_record",
                        message=f"Payee 'B' record at line {line_no} appeared before any Payer 'A' record.",
                    )
                )
                continue
            if current_group.control is not None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="B",
                        code="b_after_c_record",
                        message=f"Payee 'B' record at line {line_no} appeared after Payer Control 'C' record.",
                    )
                )

            payee_tin_type = _slice1(line, 11, 11).strip()
            payee_tin = _slice1(line, 12, 20).strip()
            is_test_file = transmitter is not None and transmitter.test_file_indicator == "T"
            enforce_strict_b = strict_tin if strict_tin is not None else (not is_test_file)
            b_ok, b_code, b_msg = validate_tin(payee_tin, payee_tin_type, strict=enforce_strict_b)
            if not b_ok:
                mapped_b_code = "invalid_payee_tin" if b_code == "invalid_tin_format" else b_code
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="B",
                        code=mapped_b_code,
                        message=f"B-record Payee TIN on line {line_no} (pos 12-20): {b_msg}",
                        byte_start=12,
                        byte_end=20,
                        field_name="Payee TIN",
                    )
                )

            amounts_cents: dict[str, int] = {}
            for idx, code in enumerate(B_AMOUNT_CODES):
                start_pos = 55 + idx * 12
                end_pos = start_pos + 11
                raw_amt = _slice1(line, start_pos, end_pos)
                if raw_amt.strip():
                    amounts_cents[code] = _parse_int_field(
                        raw_amt,
                        line_number=line_no,
                        record_type="B",
                        field_name=f"Payment Amount {code}",
                        errors=errors,
                        byte_start=start_pos,
                        byte_end=end_pos,
                    )
                else:
                    amounts_cents[code] = 0

            state_tax = _parse_int_field(
                _slice1(line, 723, 734),
                line_number=line_no,
                record_type="B",
                field_name="State Income Tax Withheld",
                errors=errors,
                byte_start=723,
                byte_end=734,
            )
            local_tax = _parse_int_field(
                _slice1(line, 735, 746),
                line_number=line_no,
                record_type="B",
                field_name="Local Income Tax Withheld",
                errors=errors,
                byte_start=735,
                byte_end=746,
            )

            payee_zip = _slice1(line, 490, 498).strip()
            payee_state = _slice1(line, 488, 489).strip()
            foreign_ind = _slice1(line, 247, 247).strip()
            if not foreign_ind and payee_zip and (not payee_zip.isdigit() or len(payee_zip) not in (5, 9)):
                warnings.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="B",
                        code="unusual_zip_code",
                        message=f"Domestic Payee ZIP {payee_zip!r} on line {line_no} (pos 490-498) is not 5 or 9 digits.",
                        severity="warning",
                        byte_start=490,
                        byte_end=498,
                        field_name="Payee ZIP Code",
                    )
                )

            payee = PayeeRecord(
                line_number=line_no,
                payer_index=current_group.payer_index,
                form_type=current_group.payer.form_type,
                payment_year=_slice1(line, 2, 5).strip(),
                corrected_indicator=_slice1(line, 6, 6).strip(),
                name_control=_slice1(line, 7, 10).strip(),
                tin_type=_slice1(line, 11, 11).strip(),
                payee_tin=payee_tin,
                account_number=_slice1(line, 21, 40).strip(),
                office_code=_slice1(line, 41, 44).strip(),
                amounts_cents=amounts_cents,
                foreign_country_indicator=foreign_ind,
                payee_name_1=_slice1(line, 248, 287).strip(),
                payee_name_2=_slice1(line, 288, 327).strip(),
                payee_address=_slice1(line, 368, 407).strip(),
                payee_city=_slice1(line, 448, 487).strip(),
                payee_state=payee_state,
                payee_zip=payee_zip,
                sequence_number=_slice1(line, 500, 507).strip(),
                second_tin_notice=_slice1(line, 544, 544).strip(),
                direct_sales_indicator=_slice1(line, 547, 547).strip(),
                fatca_indicator=_slice1(line, 548, 548).strip(),
                state_tax_withheld_cents=state_tax,
                local_tax_withheld_cents=local_tax,
                combined_fed_state_code=_slice1(line, 747, 748).strip(),
            )
            current_group.payees.append(payee)

        elif rec_type == "C":
            record_counts["C"] += 1
            if current_group is None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="C",
                        code="orphan_c_record",
                        message=f"Control 'C' record at line {line_no} appeared without a preceding 'A' record.",
                    )
                )
                continue
            if current_group.control is not None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="C",
                        code="duplicate_c_record",
                        message=f"Duplicate Control 'C' record at line {line_no} for Payer #{current_group.payer_index}.",
                    )
                )
            c_payees = _parse_int_field(
                _slice1(line, 2, 9),
                line_number=line_no,
                record_type="C",
                field_name="Number of Payees",
                errors=errors,
                allow_blank=False,
                byte_start=2,
                byte_end=9,
            )
            c_totals: dict[str, int] = {}
            for idx, code in enumerate(C_CONTROL_CODES):
                start_pos = 16 + idx * 18
                end_pos = start_pos + 17
                raw_tot = _slice1(line, start_pos, end_pos)
                if raw_tot.strip():
                    c_totals[code] = _parse_int_field(
                        raw_tot,
                        line_number=line_no,
                        record_type="C",
                        field_name=f"Control Total {code}",
                        errors=errors,
                        byte_start=start_pos,
                        byte_end=end_pos,
                    )
                else:
                    c_totals[code] = 0
            current_group.control = ControlRecord(
                line_number=line_no,
                payee_count=c_payees,
                control_totals_cents=c_totals,
                sequence_number=_slice1(line, 500, 507).strip(),
            )

        elif rec_type == "K":
            record_counts["K"] += 1
            if current_group is None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="K",
                        code="orphan_k_record",
                        message=f"State Total 'K' record at line {line_no} appeared without a preceding 'A' record.",
                    )
                )
                continue
            k_payees = _parse_int_field(
                _slice1(line, 2, 9),
                line_number=line_no,
                record_type="K",
                field_name="State Number of Payees",
                errors=errors,
                allow_blank=False,
                byte_start=2,
                byte_end=9,
            )
            k_totals: dict[str, int] = {}
            for idx, code in enumerate(C_CONTROL_CODES):
                start_pos = 16 + idx * 18
                end_pos = start_pos + 17
                raw_tot = _slice1(line, start_pos, end_pos)
                if raw_tot.strip():
                    k_totals[code] = _parse_int_field(
                        raw_tot,
                        line_number=line_no,
                        record_type="K",
                        field_name=f"State Control Total {code}",
                        errors=errors,
                        byte_start=start_pos,
                        byte_end=end_pos,
                    )
                else:
                    k_totals[code] = 0
            k_state_tax = _parse_int_field(
                _slice1(line, 707, 724),
                line_number=line_no,
                record_type="K",
                field_name="State Income Tax Withheld Total",
                errors=errors,
                byte_start=707,
                byte_end=724,
            )
            k_local_tax = _parse_int_field(
                _slice1(line, 725, 742),
                line_number=line_no,
                record_type="K",
                field_name="Local Income Tax Withheld Total",
                errors=errors,
                byte_start=725,
                byte_end=742,
            )
            cfs_code = _slice1(line, 747, 748).strip()
            current_group.state_totals.append(
                StateTotalRecord(
                    line_number=line_no,
                    payee_count=k_payees,
                    control_totals_cents=k_totals,
                    state_tax_withheld_cents=k_state_tax,
                    local_tax_withheld_cents=k_local_tax,
                    combined_fed_state_code=cfs_code,
                    sequence_number=_slice1(line, 500, 507).strip(),
                )
            )

        elif rec_type == "F":
            record_counts["F"] += 1
            if end_record is not None:
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="F",
                        code="duplicate_f_record",
                        message="Multiple End of Transmission 'F' records found.",
                    )
                )
            f_payers = _parse_int_field(
                _slice1(line, 2, 9),
                line_number=line_no,
                record_type="F",
                field_name="Number of A Records",
                errors=errors,
                allow_blank=False,
                byte_start=2,
                byte_end=9,
            )
            f_payees = _parse_int_field(
                _slice1(line, 50, 57),
                line_number=line_no,
                record_type="F",
                field_name="Total Number of Payees",
                errors=errors,
                byte_start=50,
                byte_end=57,
            )
            end_record = EndRecord(
                line_number=line_no,
                payer_count=f_payers,
                total_payees=f_payees,
                sequence_number=_slice1(line, 500, 507).strip(),
            )

        else:
            record_counts["other"] += 1
            errors.append(
                ValidationIssue(
                    line=line_no,
                    record_type=rec_type,
                    code="unknown_record_type",
                    message=f"Unknown FIRE record type {rec_type!r} at line {line_no}.",
                )
            )

    # Structural completeness checks
    if transmitter is None:
        errors.append(
            ValidationIssue(
                line=1,
                record_type="T",
                code="missing_t_record",
                message="Missing required Transmitter 'T' record.",
            )
        )
    if not payer_groups:
        errors.append(
            ValidationIssue(
                line=1,
                record_type="A",
                code="missing_a_record",
                message="Missing required Payer 'A' record.",
            )
        )
    if end_record is None:
        errors.append(
            ValidationIssue(
                line=len(records),
                record_type="F",
                code="missing_f_record",
                message="Missing required End of Transmission 'F' record.",
            )
        )

    # Per-payer reconciliation & tie-out math
    payer_tie_outs: list[dict[str, Any]] = []
    all_payers_passed = True

    for group in payer_groups:
        payer = group.payer
        form_boxes = FORM_BOX_DEFINITIONS.get(payer.form_type, {})
        actual_b_count = len(group.payees)

        if group.control is None:
            all_payers_passed = False
            errors.append(
                ValidationIssue(
                    line=payer.line_number,
                    record_type="C",
                    code="missing_c_record",
                    message=f"Payer #{group.payer_index} ({payer.payer_name_1}) is missing a Control 'C' record.",
                )
            )
            c_payee_count = None
            c_totals = {code: 0 for code in C_CONTROL_CODES}
        else:
            c_payee_count = group.control.payee_count
            c_totals = group.control.control_totals_cents
            if c_payee_count != actual_b_count:
                all_payers_passed = False
                errors.append(
                    ValidationIssue(
                        line=group.control.line_number,
                        record_type="C",
                        code="payee_count_mismatch",
                        message=(
                            f"Payer #{group.payer_index} C-record (pos 2-9) declares {c_payee_count} payees, "
                            f"but {actual_b_count} B-records were parsed."
                        ),
                        byte_start=2,
                        byte_end=9,
                        field_name="Number of Payees",
                    )
                )

        # Compute exact sum of B-record amounts for every slot
        computed_totals: dict[str, int] = {code: 0 for code in B_AMOUNT_CODES}
        for payee in group.payees:
            for code in B_AMOUNT_CODES:
                computed_totals[code] += payee.amounts_cents.get(code, 0)

        # Determine which codes to report in box_tie_outs:
        # Always include Box 1 ('1') and Box 4 ('4'), plus any declared amount code or non-zero slot.
        active_codes: list[str] = []
        for code in ("1", "4"):
            if code not in active_codes:
                active_codes.append(code)
        for ch in payer.amount_codes:
            if ch in B_AMOUNT_CODES and ch not in active_codes:
                active_codes.append(ch)
        for code in B_AMOUNT_CODES:
            if (computed_totals[code] != 0 or c_totals.get(code, 0) != 0) and code not in active_codes:
                active_codes.append(code)

        box_tie_outs_dict: dict[str, dict[str, Any]] = {}
        payer_boxes_passed = group.control is not None
        for code in active_codes:
            box_label = form_boxes.get(code, (f"Amount Code {code}", f"Amount Code {code}"))[1]
            tie = BoxTieOut(
                code=code,
                box_label=box_label,
                computed_cents=computed_totals[code],
                control_total_cents=c_totals.get(code, 0),
            )
            box_tie_outs_dict[code] = tie.to_dict()
            if group.control is not None and not tie.passed:
                payer_boxes_passed = False
                all_payers_passed = False
                c_idx = C_CONTROL_CODES.index(code)
                c_start = 16 + c_idx * 18
                c_end = c_start + 17
                errors.append(
                    ValidationIssue(
                        line=group.control.line_number,
                        record_type="C",
                        code="control_total_mismatch",
                        message=(
                            f"Payer #{group.payer_index} {box_label} (C-record pos {c_start}-{c_end}) tie-out failed: "
                            f"Sum(B)={format_currency(tie.computed_cents)} vs "
                            f"C-record={format_currency(tie.control_total_cents)} "
                            f"(delta {format_currency(tie.delta_cents)})."
                        ),
                        byte_start=c_start,
                        byte_end=c_end,
                        field_name=f"Control Total {code}",
                    )
                )

        # Validate K-record State Totals if present
        state_tie_outs: list[dict[str, Any]] = []
        for k_rec in group.state_totals:
            matching_payees = [
                p for p in group.payees if p.combined_fed_state_code == k_rec.combined_fed_state_code
            ]
            k_count_match = len(matching_payees) == k_rec.payee_count
            k_box1_computed = sum(p.amounts_cents.get("1", 0) for p in matching_payees)
            k_box1_control = k_rec.control_totals_cents.get("1", 0)
            k_state_tax_computed = sum(p.state_tax_withheld_cents for p in matching_payees)
            k_local_tax_computed = sum(p.local_tax_withheld_cents for p in matching_payees)
            k_passed = (
                k_count_match
                and k_box1_computed == k_box1_control
                and k_state_tax_computed == k_rec.state_tax_withheld_cents
                and k_local_tax_computed == k_rec.local_tax_withheld_cents
            )
            if not k_passed:
                all_payers_passed = False
                errors.append(
                    ValidationIssue(
                        line=k_rec.line_number,
                        record_type="K",
                        code="state_total_mismatch",
                        message=(
                            f"K-record state code {k_rec.combined_fed_state_code!r} tie-out failed: "
                            f"payees {len(matching_payees)} vs {k_rec.payee_count}, "
                            f"Box 1 {format_currency(k_box1_computed)} vs {format_currency(k_box1_control)}, "
                            f"State Tax {format_currency(k_state_tax_computed)} vs {format_currency(k_rec.state_tax_withheld_cents)}."
                        ),
                    )
                )
            state_tie_outs.append(
                {
                    "combined_fed_state_code": k_rec.combined_fed_state_code,
                    "b_payee_count": len(matching_payees),
                    "k_payee_count": k_rec.payee_count,
                    "box_1_computed_cents": k_box1_computed,
                    "box_1_control_cents": k_box1_control,
                    "state_tax_computed_cents": k_state_tax_computed,
                    "state_tax_control_cents": k_rec.state_tax_withheld_cents,
                    "local_tax_computed_cents": k_local_tax_computed,
                    "local_tax_control_cents": k_rec.local_tax_withheld_cents,
                    "passed": k_passed,
                }
            )

        payer_passed = (
            group.control is not None
            and c_payee_count == actual_b_count
            and payer_boxes_passed
            and all(st["passed"] for st in state_tie_outs)
        )
        payer_tie_outs.append(
            {
                "payer_index": group.payer_index,
                "tax_year": payer.payment_year,
                "form_type": payer.form_type,
                "return_type_code": payer.return_type_code,
                "payer_name": payer.payer_name_1,
                "payer_tin": payer.payer_tin,
                "payer_name_control": payer.payer_name_control,
                "amount_codes": payer.amount_codes,
                "b_record_count": actual_b_count,
                "c_record_payee_count": c_payee_count,
                "payee_count_match": c_payee_count == actual_b_count,
                "box_tie_outs": box_tie_outs_dict,
                "state_totals": state_tie_outs,
                "payer_passed": payer_passed,
            }
        )

    # Transmission-level tie-outs (T & F records)
    actual_total_payers = len(payer_groups)
    actual_total_payees = sum(len(g.payees) for g in payer_groups)

    t_payee_match = True
    if transmitter is not None and transmitter.total_payees != actual_total_payees:
        t_payee_match = False
        errors.append(
            ValidationIssue(
                line=transmitter.line_number,
                record_type="T",
                code="t_payee_count_mismatch",
                message=(
                    f"T-record declares {transmitter.total_payees} total payees, "
                    f"but {actual_total_payees} B-records were parsed."
                ),
            )
        )

    f_payer_match = True
    f_payee_match = True
    if end_record is not None:
        if end_record.payer_count != actual_total_payers:
            f_payer_match = False
            errors.append(
                ValidationIssue(
                    line=end_record.line_number,
                    record_type="F",
                    code="f_payer_count_mismatch",
                    message=(
                        f"F-record declares {end_record.payer_count} Payer 'A' records, "
                        f"but {actual_total_payers} were parsed."
                    ),
                )
            )
        if end_record.total_payees != 0 and end_record.total_payees != actual_total_payees:
            f_payee_match = False
            errors.append(
                ValidationIssue(
                    line=end_record.line_number,
                    record_type="F",
                    code="f_payee_count_mismatch",
                    message=(
                        f"F-record declares {end_record.total_payees} total payees, "
                        f"but {actual_total_payees} B-records were parsed."
                    ),
                )
            )

    transmission_checks = {
        "actual_payers": actual_total_payers,
        "actual_payees": actual_total_payees,
        "t_declared_payees": transmitter.total_payees if transmitter else None,
        "t_payee_count_match": t_payee_match,
        "f_declared_payers": end_record.payer_count if end_record else None,
        "f_payer_count_match": f_payer_match,
        "f_declared_payees": end_record.total_payees if end_record else None,
        "f_payee_count_match": f_payee_match,
    }

    tie_out_passed = (
        len(errors) == 0
        and all_payers_passed
        and t_payee_match
        and f_payer_match
        and f_payee_match
        and actual_total_payers > 0
    )

    return FireParseResult(
        source_name=source_name,
        transmitter=transmitter,
        payer_groups=payer_groups,
        end_record=end_record,
        record_counts=record_counts,
        errors=errors,
        warnings=warnings,
        payer_tie_outs=payer_tie_outs,
        transmission_checks=transmission_checks,
        tie_out_passed=tie_out_passed,
    )


def parse_fire_file(file_path: str | Path, *, strict_tin: bool | None = None) -> FireParseResult:
    """Read and parse a local IRS Pub. 1220 FIRE file without creating temp files."""
    path = Path(file_path)
    raw_bytes = path.read_bytes()
    # IRS Pub. 1220 files are ASCII / Latin-1; decode with latin-1 so byte lengths match char lengths 1:1.
    raw_text = raw_bytes.decode("latin-1")
    return parse_fire_text(raw_text, source_name=path.name, strict_tin=strict_tin)


def _select_box_columns(payer_groups: Iterable[PayerGroup]) -> list[tuple[str, str]]:
    """Determine ordered (amount_code, csv_column_header) pairs for IRIS CSV export."""
    form_types = []
    for g in payer_groups:
        if g.payer.form_type not in form_types:
            form_types.append(g.payer.form_type)

    if len(form_types) == 1 and form_types[0] in FORM_BOX_DEFINITIONS:
        defs = FORM_BOX_DEFINITIONS[form_types[0]]
        return [(code, header) for code, (header, _label) in defs.items()]

    # Multi-form batch: preserve every box code used across forms with canonical headers
    seen_codes: list[str] = []
    for g in payer_groups:
        defs = FORM_BOX_DEFINITIONS.get(g.payer.form_type, {})
        for code in defs:
            if code not in seen_codes:
                seen_codes.append(code)
    if not seen_codes:
        seen_codes = ["1", "4"]
    return [(code, f"Payment Amount Code {code}") for code in seen_codes]


def render_iris_csv(
    result: FireParseResult,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
) -> tuple[str, int]:
    """Render an IRS IRIS-compatible CSV string in memory.

    Returns (csv_text, exported_payee_count).
    Preserves all leading zeros on TINs, ZIP codes, and account numbers.
    """
    box_columns = _select_box_columns(result.payer_groups)

    base_headers = [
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
    ]
    extra_headers = [
        "Direct Sales Indicator",
        "Second TIN Notice",
        "FATCA Filing Requirement",
        "State Income Tax Withheld",
        "Local Income Tax Withheld",
        "Combined Fed State Code",
    ]
    headers = base_headers + [hdr for _code, hdr in box_columns] + extra_headers

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(headers)

    exported = 0
    for payer, payee in result.all_payees:
        if max_payees is not None and exported >= max_payees:
            break

        payer_tin_out = mask_tin(payer.payer_tin, "1") if mask_tins else payer.payer_tin
        payee_tin_out = mask_tin(payee.payee_tin, payee.tin_type) if mask_tins else payee.payee_tin

        row = [
            payee.payment_year or payer.payment_year,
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
        exported += 1

    return buf.getvalue(), exported


def write_iris_csv(
    result: FireParseResult,
    output_path: str | Path,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
) -> int:
    """Write IRS IRIS CSV directly to output_path without creating intermediate temp files."""
    csv_text, exported = render_iris_csv(result, max_payees=max_payees, mask_tins=mask_tins)
    Path(output_path).write_text(csv_text, encoding="utf-8", newline="")
    return exported


def write_reconciliation_json(
    result: FireParseResult,
    output_path: str | Path,
    *,
    mask_tins: bool = False,
    export_mode: str = "licensed",
    license_tier: str = "standard",
    payees_exported: int | None = None,
) -> dict[str, Any]:
    """Write the JSON reconciliation tie-out report directly to output_path."""
    report = result.to_reconciliation_dict(
        mask_tins=mask_tins,
        export_mode=export_mode,
        license_tier=license_tier,
        payees_exported=payees_exported,
    )
    Path(output_path).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
