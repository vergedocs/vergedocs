#!/usr/bin/env python3
"""Synthetic IRS Publication 1220 FIRE 750-Byte Test File Generator (Tax Year 2026).

Generates deterministic, 100% synthetic, IRS Pub. 1220-compliant 750-byte fixed-width
FIRE test files across ALL 7 major 1099 forms so tax engineers, ERP developers, and
CPAs can safely test IRS IRIS CSV/XML migrations without real SSNs or EINs:

  - 1099-NEC  (Type 'NE') — Box 1 Nonemployee Comp, Box 4 Federal Withholding, Direct Sales (pos 547)
  - 1099-MISC (Type 'A')  — Rents, Royalties, Other, Attorney Proceeds, FATCA at pos 548
  - 1099-INT  (Type '6')  — Interest, Penalty, US Savings Bonds, Tax-Exempt, FATCA at pos 600
  - 1099-DIV  (Type '1')  — Ordinary/Qualified Divs, Cap Gain, Sec 199A, Code 'A' Withholding, FATCA at pos 587
  - 1099-R    (Type '9')  — Gross/Taxable Distribution, Code '9' Box 9b, Dist/IRA/Total flags (pos 545-549)
  - 1099-B    (Type 'B')  — Proceeds, Basis, signed negative closed/aggregate losses + positive Code '4' withholding, FATCA at pos 619
  - 1099-K    (Type 'MC') — Gross Card/TPN, CNP, monthly 5a-5l breakdown, Filer/Payment indicators (pos 547-548)

Features:
  - Zero runtime dependencies (Python 3.10+ stdlib only)
  - Exact 750-byte fixed-width records (T, A, B, C, optional Combined Fed/State K, F)
  - Exact integer-cent C/K/T/F control tie-outs across all 18 amount slots (1..9, A..G, H, J)
  - Strictly synthetic TINs using valid IRS EIN campus prefixes and 555-area SSNs
    (000/666/900-999-free, zero repeated/sequential placeholders)
  - Preserves leading-zero ZIP codes (e.g., 02108, 07030) and account numbers

License: MIT
Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from pathlib import Path

RECORD_WIDTH = 750

# All 18 IRS Pub. 1220 payment amount / control total slots in exact byte order
AMOUNT_CODES: tuple[str, ...] = (
    "1", "2", "3", "4", "5", "6", "7", "8", "9",
    "A", "B", "C", "D", "E", "F", "G", "H", "J",
)

# Exact IRS Pub. 1220 A-Record Type of Return (pos 26-27, left-justified 2 bytes)
FORM_RETURN_TYPE_CODE: dict[str, str] = {
    "1099-NEC": "NE",
    "1099-MISC": "A",
    "1099-INT": "6",
    "1099-DIV": "1",
    "1099-R": "9",
    "1099-B": "B",
    "1099-K": "MC",
}

ALL_FORMS: tuple[str, ...] = tuple(FORM_RETURN_TYPE_CODE.keys())

# Exact IRS Pub. 1220 B-record 1-based FATCA Filing Requirement Indicator byte position per form
FORM_FATCA_POSITION: dict[str, int] = {
    "1099-MISC": 548,
    "1099-DIV": 587,
    "1099-INT": 600,
    "1099-B": 619,
}

# Active A-record Amount Codes declared per form
FORM_AMOUNT_CODES: dict[str, str] = {
    "1099-NEC": "14",
    "1099-MISC": "12346C",
    "1099-INT": "12348",
    "1099-DIV": "1235A",
    "1099-R": "1249",
    "1099-B": "2349C",
    "1099-K": "12456789ABCDEFG",
}

# IRS Pub. 1220 Combined Federal/State 2-digit codes paired with valid US states & synthetic cities
CFS_LOCATIONS: tuple[tuple[str, str, str, str], ...] = (
    ("04", "AZ", "PHOENIX", "85004"),
    ("06", "CA", "SACRAMENTO", "95814"),
    ("08", "CO", "DENVER", "80202"),
    ("09", "CT", "HARTFORD", "06103"),   # Leading-zero ZIP
    ("25", "MA", "BOSTON", "02108"),     # Leading-zero ZIP
    ("34", "NJ", "HOBOKEN", "07030"),    # Leading-zero ZIP
    ("37", "NC", "RALEIGH", "27601"),
    ("41", "OR", "PORTLAND", "97204"),
)

# Valid IRS EIN campus prefixes used strictly for synthetic test payer/business TINs
SYNTHETIC_EIN_PREFIXES: tuple[str, ...] = ("20", "22", "35", "45", "82", "84", "86", "88")

# Safe synthetic individual/business name components (100% fictional)
SYNTHETIC_FIRST_NAMES: tuple[str, ...] = (
    "ALEX", "JORDAN", "MORGAN", "CASEY", "RILEY", "QUINN",
    "AVERY", "DEVON", "HARPER", "ROWAN", "SKYLER", "ELLIS",
)
SYNTHETIC_LAST_NAMES: tuple[str, ...] = (
    "MERCER", "VANCE", "HOLLIS", "BENNETT", "SUTTON", "MARLOWE",
    "KELLER", "PRESCOTT", "HAYES", "WHITMAN", "CARSON", "DELGADO",
)
SYNTHETIC_BUSINESS_ROOTS: tuple[str, ...] = (
    "CEDAR RIDGE", "NORTHSTAR", "GRANITE PEAK", "SILVERBROOK",
    "IRONWOOD", "CLEARWATER", "SUMMIT LINE", "BLUEBIRD",
    "HARBORVIEW", "PINECREST", "COPPERFIELD", "REDWOOD",
)
SYNTHETIC_BUSINESS_SUFFIXES: tuple[str, ...] = (
    "ADVISORS LLC", "LOGISTICS INC", "ENGINEERING PC", "SERVICES LLC",
    "CAPITAL PARTNERS", "ANALYTICS CORP", "SUPPLY CO", "CONSULTING LLC",
)
SYNTHETIC_STREETS: tuple[str, ...] = (
    "100 OAKRIDGE AVE", "240 MARKET ST STE 400", "515 RIVERFRONT BLVD",
    "880 PINEHURST DR", "1220 INDUSTRIAL PKWY", "410 MAPLEWOOD LN",
    "735 COMMERCE WAY", "950 HARBOR VIEW RD",
)


@dataclass(frozen=True)
class SyntheticPayerSpec:
    payer_name_1: str
    payer_name_2: str
    payer_tin: str
    name_control: str
    address: str
    city: str
    state: str
    zip_code: str
    phone: str
    form_type: str


def _put(buf: list[str], pos_1based: int, value: str, width: int, *, right: bool = False, fill: str = " ") -> None:
    """Write a fixed-width ASCII field into a 750-char record buffer at 1-based position."""
    clean = value.encode("ascii", errors="ignore").decode("ascii")
    clipped = clean[:width]
    padded = clipped.rjust(width, fill) if right else clipped.ljust(width, fill)
    start = pos_1based - 1
    buf[start : start + width] = list(padded)


def _format_amount_cents(cents: int, width: int) -> str:
    """Format signed or unsigned integer cents into a fixed-width Pub. 1220 numeric slot."""
    if cents < 0:
        return "-" + str(abs(cents)).rjust(width - 1, "0")
    return str(cents).rjust(width, "0")


def _synthetic_ein(seq: int) -> str:
    """Generate a clearly synthetic, IRS-valid 9-digit EIN (no 000/900 prefixes or placeholders)."""
    prefix = SYNTHETIC_EIN_PREFIXES[seq % len(SYNTHETIC_EIN_PREFIXES)]
    # Middle digits '01'..'89' + 5-digit sequence starting at 10001 -> never all-zero or repeated
    body = f"{(seq % 89) + 1:02d}{10001 + (seq * 73) % 88000:05d}"
    return f"{prefix}{body}"


def _synthetic_ssn(seq: int) -> str:
    """Generate a clearly synthetic 555-area 9-digit SSN (000/666/900-999-free, valid IRS/SSA format)."""
    # Area 555 is a conventional synthetic/fictional prefix that passes strict IRS/SSA area rules
    # (not 000, not 666, not 900-999). Group 11..89 (never 00), serial 1001..9899 (never 0000).
    group = 11 + (seq % 79)
    serial = 1001 + (seq * 137) % 8899
    tin = f"555{group:02d}{serial:04d}"
    if tin == "555555555":
        tin = "555555556"
    return tin


def _name_control(name: str) -> str:
    """Derive a 4-character IRS Name Control from a business or individual name."""
    letters = "".join(ch for ch in name.upper() if ch.isalnum())
    return (letters[:4] or "TEST").ljust(4)


def _build_t_record(
    *,
    tax_year: str,
    total_payees: int,
    test_indicator: str,
    seq_no: int,
) -> str:
    buf = [" "] * RECORD_WIDTH
    _put(buf, 1, "T", 1)
    _put(buf, 2, tax_year, 4)
    _put(buf, 6, " ", 1)
    _put(buf, 7, "200110001", 9)  # Synthetic Transmitter EIN
    _put(buf, 16, "55T01", 5)     # Synthetic TCC
    _put(buf, 28, test_indicator, 1)
    _put(buf, 29, " ", 1)
    _put(buf, 30, "NORTHSTAR TAX DATA TRANSMISSIONS LLC", 40)
    _put(buf, 70, "SYNTHETIC QA SANDBOX", 40)
    _put(buf, 110, "NORTHSTAR TAX DATA TRANSMISSIONS LLC", 40)
    _put(buf, 150, "", 40)
    _put(buf, 190, "100 OAKRIDGE AVE STE 200", 40)
    _put(buf, 230, "BOSTON", 40)
    _put(buf, 270, "MA", 2)
    _put(buf, 272, "02108", 9)    # Preserves leading zero
    _put(buf, 296, str(total_payees), 8, right=True, fill="0")
    _put(buf, 304, "QA TAX ENGINEERING DESK", 40)
    _put(buf, 344, "6175550100", 15)
    _put(buf, 359, "tax-qa@example.com", 50)
    _put(buf, 500, str(seq_no), 8, right=True, fill="0")
    return "".join(buf)


def _build_a_record(
    spec: SyntheticPayerSpec,
    *,
    tax_year: str,
    include_cfs: bool,
    seq_no: int,
) -> str:
    buf = [" "] * RECORD_WIDTH
    _put(buf, 1, "A", 1)
    _put(buf, 2, tax_year, 4)
    _put(buf, 6, "1" if include_cfs else " ", 1)
    _put(buf, 12, spec.payer_tin, 9)
    _put(buf, 21, spec.name_control, 4)
    _put(buf, 25, " ", 1)
    _put(buf, 26, FORM_RETURN_TYPE_CODE[spec.form_type], 2)
    _put(buf, 28, FORM_AMOUNT_CODES[spec.form_type], 18)
    _put(buf, 52, " ", 1)
    _put(buf, 53, spec.payer_name_1, 40)
    _put(buf, 93, spec.payer_name_2, 40)
    _put(buf, 133, "0", 1)
    _put(buf, 134, spec.address, 40)
    _put(buf, 174, spec.city, 40)
    _put(buf, 214, spec.state, 2)
    _put(buf, 216, spec.zip_code, 9)
    _put(buf, 225, spec.phone, 15)
    _put(buf, 500, str(seq_no), 8, right=True, fill="0")
    return "".join(buf)


def _generate_payee_amounts(form_type: str, payee_idx: int, rng: random.Random) -> dict[str, int]:
    """Generate realistic, form-accurate integer-cent amounts for one Payee B-record."""
    amounts: dict[str, int] = {code: 0 for code in AMOUNT_CODES}

    if form_type == "1099-NEC":
        amounts["1"] = rng.randint(150_000, 4_850_000)
        amounts["4"] = (amounts["1"] * 24) // 100 if payee_idx % 3 == 0 else 0

    elif form_type == "1099-MISC":
        amounts["1"] = rng.randint(120_000, 1_800_000)  # Box 1 Rents
        if payee_idx % 2 == 0:
            amounts["2"] = rng.randint(15_000, 240_000)  # Box 2 Royalties
        if payee_idx % 3 == 1:
            amounts["3"] = rng.randint(60_000, 350_000)  # Box 3 Other Income
        if payee_idx % 4 == 0:
            amounts["6"] = rng.randint(85_000, 420_000)  # Box 6 Medical/Health
        if payee_idx % 5 == 0:
            amounts["C"] = rng.randint(250_000, 950_000) # Box 10 Attorney Proceeds
        amounts["4"] = rng.randint(10_000, 85_000) if payee_idx % 3 == 0 else 0

    elif form_type == "1099-INT":
        amounts["1"] = rng.randint(12_500, 625_000)      # Box 1 Interest
        if payee_idx % 3 == 0:
            amounts["2"] = rng.randint(1_500, 18_000)    # Box 2 Early Withdrawal Penalty
        if payee_idx % 2 == 0:
            amounts["3"] = rng.randint(5_000, 145_000)   # Box 3 US Savings/Treasury
        if payee_idx % 4 == 0:
            amounts["8"] = rng.randint(8_000, 95_000)    # Box 8 Tax-Exempt Interest
        amounts["4"] = (amounts["1"] * 24) // 100 if payee_idx % 4 == 1 else 0

    elif form_type == "1099-DIV":
        ordinary = rng.randint(45_000, 1_450_000)
        amounts["1"] = ordinary                           # Box 1a Ordinary Dividends
        amounts["2"] = int(ordinary * 0.72)               # Box 1b Qualified Dividends
        if payee_idx % 2 == 0:
            amounts["3"] = rng.randint(12_000, 220_000)   # Box 2a Cap Gain Distribution
        if payee_idx % 3 == 0:
            amounts["5"] = rng.randint(6_000, 85_000)     # Box 5 Sec 199A Dividends
        # Pub. 1220 1099-DIV Federal Income Tax Withheld is Code 'A' (NOT Code '4')
        amounts["A"] = (ordinary * 24) // 100 if payee_idx % 3 == 0 else 0

    elif form_type == "1099-R":
        gross = rng.randint(250_000, 4_200_000)
        amounts["1"] = gross                              # Box 1 Gross Distribution
        amounts["2"] = int(gross * 0.85)                  # Box 2a Taxable Amount
        amounts["4"] = (gross * 20) // 100                # Box 4 Federal Tax Withheld
        if payee_idx % 2 == 0:
            amounts["9"] = rng.randint(50_000, 400_000)   # Code '9' = Box 9b Total Employee Contributions

    elif form_type == "1099-B":
        proceeds = rng.randint(180_000, 3_600_000)
        basis = rng.randint(160_000, 3_800_000)
        amounts["2"] = proceeds                           # Box 1d Proceeds
        amounts["3"] = basis                              # Box 1e Cost or Other Basis
        # Code '4' Federal Income Tax Withheld MUST always be >= 0 (never negative)
        amounts["4"] = rng.randint(12_500, 95_000) if (payee_idx == 0 or payee_idx % 2 == 0) else 0
        # Include deterministic signed negative losses on Box 8 (Code '9') & Box 11 (Code 'C')
        # so parsers & tie-out engines are tested against IRS Pub. 1220 negative 1099-B fields.
        if payee_idx == 0 or payee_idx % 2 == 0:
            loss = -rng.randint(35_000, 425_000)
            amounts["9"] = loss                           # Box 8 Closed Contracts Profit/Loss (negative)
            amounts["C"] = loss - rng.randint(5_000, 45_000)  # Box 11 Aggregate Profit/Loss (negative)
        else:
            gain = rng.randint(25_000, 290_000)
            amounts["9"] = gain
            amounts["C"] = gain + rng.randint(2_500, 25_000)

    elif form_type == "1099-K":
        monthly_codes = ("5", "6", "7", "8", "9", "A", "B", "C", "D", "E", "F", "G")
        total_gross = 0
        for m_code in monthly_codes:
            m_val = rng.randint(45_000, 310_000)
            amounts[m_code] = m_val
            total_gross += m_val
        amounts["1"] = total_gross                        # Box 1a Gross = exact sum of Boxes 5a-5l
        amounts["2"] = int(total_gross * 0.65)            # Box 1b Card Not Present
        amounts["4"] = (total_gross * 24) // 100 if payee_idx % 3 == 0 else 0

    else:
        raise ValueError(f"Unsupported form type: {form_type}")

    return amounts


def _build_b_record(
    *,
    form_type: str,
    tax_year: str,
    payee_idx: int,
    global_payee_seq: int,
    include_cfs: bool,
    seq_no: int,
    rng: random.Random,
) -> tuple[str, dict[str, int], int, int, str]:
    buf = [" "] * RECORD_WIDTH
    use_entity = (payee_idx % 2 == 1) and form_type != "1099-R"

    if use_entity:
        tin_type = "1"
        payee_tin = _synthetic_ein(global_payee_seq + 500)
        root = SYNTHETIC_BUSINESS_ROOTS[global_payee_seq % len(SYNTHETIC_BUSINESS_ROOTS)]
        suffix = SYNTHETIC_BUSINESS_SUFFIXES[(global_payee_seq // 2) % len(SYNTHETIC_BUSINESS_SUFFIXES)]
        name_1 = f"{root} {suffix}"
        name_2 = f"ATTN ACCOUNTS RECEIVABLE #{payee_idx + 1}"
        name_ctrl = _name_control(root)
    else:
        tin_type = "2"
        payee_tin = _synthetic_ssn(global_payee_seq + 100)
        first = SYNTHETIC_FIRST_NAMES[global_payee_seq % len(SYNTHETIC_FIRST_NAMES)]
        last = SYNTHETIC_LAST_NAMES[(global_payee_seq * 3 + 1) % len(SYNTHETIC_LAST_NAMES)]
        name_1 = f"{first} {last}"
        name_2 = ""
        name_ctrl = _name_control(last)

    cfs_code, state, city, zip_code = CFS_LOCATIONS[global_payee_seq % len(CFS_LOCATIONS)]
    street = SYNTHETIC_STREETS[global_payee_seq % len(SYNTHETIC_STREETS)]
    # Leading-zero account number to verify CSV export never strips leading zeros
    acct_num = f"000{form_type.replace('1099-', '')[:3]}{global_payee_seq + 1:06d}"

    amounts = _generate_payee_amounts(form_type, payee_idx, rng)
    state_tax = rng.randint(5_000, 45_000) if (include_cfs and payee_idx % 2 == 0) else 0
    local_tax = rng.randint(1_000, 9_500) if (include_cfs and payee_idx % 4 == 0) else 0
    emitted_cfs = cfs_code if include_cfs else ""

    _put(buf, 1, "B", 1)
    _put(buf, 2, tax_year, 4)
    _put(buf, 6, " ", 1)  # Original return (not corrected)
    _put(buf, 7, name_ctrl, 4)
    _put(buf, 11, tin_type, 1)
    _put(buf, 12, payee_tin, 9)
    _put(buf, 21, acct_num, 20)
    _put(buf, 41, f"OF{payee_idx % 9 + 1:02d}", 4)

    for idx, code in enumerate(AMOUNT_CODES):
        start_pos = 55 + idx * 12
        _put(buf, start_pos, _format_amount_cents(amounts[code], 12), 12)

    _put(buf, 287, " ", 1)  # Domestic US payee
    _put(buf, 288, name_1, 40)
    _put(buf, 328, name_2, 40)
    _put(buf, 368, street, 40)
    _put(buf, 448, city, 40)
    _put(buf, 488, state, 2)
    _put(buf, 490, zip_code, 9)
    _put(buf, 500, str(seq_no), 8, right=True, fill="0")

    # Second TIN Notice on occasional payee
    if payee_idx % 5 == 4:
        _put(buf, 544, "2", 1)

    # Exact form-specific IRS Pub. 1220 special data entries (pos 545-662)
    if form_type == "1099-R":
        _put(buf, 545, "7 ", 2)                         # Distribution Code 7 (Normal distribution)
        _put(buf, 547, "1" if payee_idx % 3 == 0 else " ", 1)  # Taxable amount not determined
        _put(buf, 548, "1" if payee_idx % 2 == 0 else " ", 1)  # IRA/SEP/SIMPLE indicator
        _put(buf, 549, "1" if payee_idx % 2 == 1 else " ", 1)  # Total distribution indicator
    elif form_type == "1099-K":
        # Pub. 1220 1099-K: pos 547 = Type of Filer (1=PSE, 2=EPF), pos 548 = Type of Payment (1=Card, 2=TPN)
        _put(buf, 547, "1" if payee_idx % 2 == 0 else "2", 1)
        _put(buf, 548, "1" if payee_idx % 3 != 0 else "2", 1)
    else:
        if form_type == "1099-NEC" and payee_idx % 4 == 3:
            _put(buf, 547, "1", 1)  # Direct sales >= $5,000
        fatca_pos = FORM_FATCA_POSITION.get(form_type)
        if fatca_pos is not None and (payee_idx == 0 or payee_idx % 3 == 0):
            # Mark FATCA Filing Requirement Indicator at exact per-form Pub. 1220 offset
            _put(buf, fatca_pos, "1", 1)

    _put(buf, 723, _format_amount_cents(state_tax, 12), 12)
    _put(buf, 735, _format_amount_cents(local_tax, 12), 12)
    _put(buf, 747, emitted_cfs, 2)

    return "".join(buf), amounts, state_tax, local_tax, emitted_cfs


def _build_c_record(payee_count: int, totals: dict[str, int], *, seq_no: int) -> str:
    buf = [" "] * RECORD_WIDTH
    _put(buf, 1, "C", 1)
    _put(buf, 2, str(payee_count), 8, right=True, fill="0")
    for idx, code in enumerate(AMOUNT_CODES):
        start_pos = 16 + idx * 18
        _put(buf, start_pos, _format_amount_cents(totals.get(code, 0), 18), 18)
    _put(buf, 500, str(seq_no), 8, right=True, fill="0")
    return "".join(buf)


def _build_k_record(
    *,
    cfs_code: str,
    payee_count: int,
    totals: dict[str, int],
    state_tax_total: int,
    local_tax_total: int,
    seq_no: int,
) -> str:
    buf = [" "] * RECORD_WIDTH
    _put(buf, 1, "K", 1)
    _put(buf, 2, str(payee_count), 8, right=True, fill="0")
    for idx, code in enumerate(AMOUNT_CODES):
        start_pos = 16 + idx * 18
        _put(buf, start_pos, _format_amount_cents(totals.get(code, 0), 18), 18)
    _put(buf, 500, str(seq_no), 8, right=True, fill="0")
    _put(buf, 707, _format_amount_cents(state_tax_total, 18), 18)
    _put(buf, 725, _format_amount_cents(local_tax_total, 18), 18)
    _put(buf, 747, cfs_code, 2)
    return "".join(buf)


def _build_f_record(payer_count: int, total_payees: int, *, seq_no: int) -> str:
    buf = [" "] * RECORD_WIDTH
    _put(buf, 1, "F", 1)
    _put(buf, 2, str(payer_count), 8, right=True, fill="0")
    _put(buf, 10, "0" * 21, 21)
    _put(buf, 50, str(total_payees), 8, right=True, fill="0")
    _put(buf, 500, str(seq_no), 8, right=True, fill="0")
    return "".join(buf)


def _make_payer_specs(forms: list[str], *, multi_payer: bool) -> list[SyntheticPayerSpec]:
    specs: list[SyntheticPayerSpec] = []
    payer_list = list(forms)
    if multi_payer and len(payer_list) == 1:
        # Repeat the single requested form across 2 distinct payers
        payer_list = [payer_list[0], payer_list[0]]
    elif multi_payer and len(payer_list) > 1:
        # Duplicate the first form so multi-form runs also test multiple payers per form
        payer_list = payer_list + [payer_list[0]]

    for idx, form_type in enumerate(payer_list):
        root = SYNTHETIC_BUSINESS_ROOTS[idx % len(SYNTHETIC_BUSINESS_ROOTS)]
        suffix = SYNTHETIC_BUSINESS_SUFFIXES[idx % len(SYNTHETIC_BUSINESS_SUFFIXES)]
        _cfs, state, city, zip_code = CFS_LOCATIONS[idx % len(CFS_LOCATIONS)]
        specs.append(
            SyntheticPayerSpec(
                payer_name_1=f"{root} {suffix}",
                payer_name_2=f"SYNTHETIC PAYER #{idx + 1} ({form_type})",
                payer_tin=_synthetic_ein(idx + 10),
                name_control=_name_control(root),
                address=SYNTHETIC_STREETS[idx % len(SYNTHETIC_STREETS)],
                city=city,
                state=state,
                zip_code=zip_code,
                phone=f"800555{1100 + idx:04d}",
                form_type=form_type,
            )
        )
    return specs


def generate_fire_text(
    *,
    forms: list[str] | None = None,
    payees_per_payer: int = 5,
    multi_payer: bool = False,
    tax_year: str = "2026",
    include_cfs: bool = True,
    mark_test_file: bool = False,
    line_ending: str = "crlf",
    seed: int = 2026,
) -> str:
    """Generate a complete 750-byte IRS Pub. 1220 FIRE transmission in memory."""
    if payees_per_payer < 1:
        raise ValueError("payees_per_payer must be >= 1")
    if len(tax_year) != 4 or not tax_year.isdigit():
        raise ValueError(f"tax_year must be a 4-digit year, got {tax_year!r}")

    selected_forms = list(ALL_FORMS) if not forms else [f.upper() for f in forms]
    for f in selected_forms:
        if f not in FORM_RETURN_TYPE_CODE:
            raise ValueError(f"Unsupported form {f!r}. Supported: {', '.join(ALL_FORMS)}")

    rng = random.Random(seed)
    payer_specs = _make_payer_specs(selected_forms, multi_payer=multi_payer)
    total_payees = len(payer_specs) * payees_per_payer

    records: list[str] = []
    seq = 1
    records.append(
        _build_t_record(
            tax_year=tax_year,
            total_payees=total_payees,
            test_indicator="T" if mark_test_file else " ",
            seq_no=seq,
        )
    )
    seq += 1

    global_payee_seq = 0
    for spec in payer_specs:
        records.append(_build_a_record(spec, tax_year=tax_year, include_cfs=include_cfs, seq_no=seq))
        seq += 1

        c_totals: dict[str, int] = {code: 0 for code in AMOUNT_CODES}
        cfs_buckets: dict[str, dict[str, object]] = {}

        for p_idx in range(payees_per_payer):
            b_rec, amounts, state_tax, local_tax, cfs_code = _build_b_record(
                form_type=spec.form_type,
                tax_year=tax_year,
                payee_idx=p_idx,
                global_payee_seq=global_payee_seq,
                include_cfs=include_cfs,
                seq_no=seq,
                rng=rng,
            )
            records.append(b_rec)
            seq += 1
            global_payee_seq += 1

            for code, val in amounts.items():
                c_totals[code] += val

            if include_cfs and cfs_code:
                bucket = cfs_buckets.setdefault(
                    cfs_code,
                    {
                        "count": 0,
                        "totals": {code: 0 for code in AMOUNT_CODES},
                        "state_tax": 0,
                        "local_tax": 0,
                    },
                )
                bucket["count"] = int(bucket["count"]) + 1
                b_totals = bucket["totals"]
                assert isinstance(b_totals, dict)
                for code, val in amounts.items():
                    b_totals[code] += val
                bucket["state_tax"] = int(bucket["state_tax"]) + state_tax
                bucket["local_tax"] = int(bucket["local_tax"]) + local_tax

        records.append(_build_c_record(payees_per_payer, c_totals, seq_no=seq))
        seq += 1

        if include_cfs:
            for cfs_code in sorted(cfs_buckets):
                bucket = cfs_buckets[cfs_code]
                b_totals = bucket["totals"]
                assert isinstance(b_totals, dict)
                records.append(
                    _build_k_record(
                        cfs_code=cfs_code,
                        payee_count=int(bucket["count"]),
                        totals=b_totals,
                        state_tax_total=int(bucket["state_tax"]),
                        local_tax_total=int(bucket["local_tax"]),
                        seq_no=seq,
                    )
                )
                seq += 1

    records.append(_build_f_record(len(payer_specs), total_payees, seq_no=seq))

    # Defensive assertion: every single record is strictly 750 ASCII characters
    for idx, rec in enumerate(records, start=1):
        if len(rec) != RECORD_WIDTH:
            raise RuntimeError(f"Internal error: record #{idx} has length {len(rec)} != {RECORD_WIDTH}")

    if line_ending == "crlf":
        return "\r\n".join(records) + "\r\n"
    if line_ending == "lf":
        return "\n".join(records) + "\n"
    if line_ending == "none":
        return "".join(records)
    raise ValueError(f"Unsupported line_ending {line_ending!r}; expected 'crlf', 'lf', or 'none'.")


def generate_fire_file(output_path: str | Path, **kwargs: object) -> Path:
    """Generate a synthetic FIRE file and write it to output_path (ASCII/Latin-1)."""
    text = generate_fire_text(**kwargs)  # type: ignore[arg-type]
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(text.encode("latin-1"))
    return dest


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="generate_fire_2026.py",
        description=(
            "Generate 100% synthetic, IRS Pub. 1220-compliant 750-byte FIRE test files "
            "across all 7 1099 forms (1099-NEC, MISC, INT, DIV, R, B, K) with zero real PII."
        ),
    )
    parser.add_argument(
        "--form",
        default="all",
        help="Form type to generate: 'all' or one/comma-separated list of " + ", ".join(ALL_FORMS),
    )
    parser.add_argument(
        "--payees",
        type=int,
        default=5,
        help="Number of synthetic Payee 'B' records per payer (default: 5).",
    )
    parser.add_argument(
        "--multi-payer",
        action="store_true",
        help="Emit multiple Payer 'A' groups (2 payers for single-form runs; extra payer for multi-form).",
    )
    parser.add_argument(
        "--tax-year",
        default="2026",
        help="4-digit payment/tax year written to T, A, and B records (default: 2026).",
    )
    parser.add_argument(
        "--no-cfs",
        action="store_true",
        help="Omit Combined Federal/State 'K' records.",
    )
    parser.add_argument(
        "--mark-test",
        action="store_true",
        help="Set the T-record Test File Indicator ('T') at pos 28.",
    )
    parser.add_argument(
        "--line-ending",
        choices=("crlf", "lf", "none"),
        default="crlf",
        help="Record delimiter: 'crlf' (default), 'lf', or 'none' (continuous 750-byte stream).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=2026,
        help="Deterministic PRNG seed (default: 2026).",
    )
    parser.add_argument(
        "--out",
        default="synthetic_fire_2026.txt",
        help="Output file path (use '-' to write to stdout).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.form.strip().lower() == "all":
        forms = list(ALL_FORMS)
    else:
        forms = [part.strip().upper() for part in args.form.split(",") if part.strip()]

    text = generate_fire_text(
        forms=forms,
        payees_per_payer=args.payees,
        multi_payer=args.multi_payer,
        tax_year=args.tax_year,
        include_cfs=not args.no_cfs,
        mark_test_file=args.mark_test,
        line_ending=args.line_ending,
        seed=args.seed,
    )

    if args.out == "-":
        sys.stdout.write(text)
        return 0

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(text.encode("latin-1"))
    rec_count = len(text.splitlines()) if args.line_ending != "none" else len(text) // RECORD_WIDTH
    print(
        f"Generated {out_path} ({rec_count} records x 750B, forms={','.join(forms)}, "
        f"payees/payer={args.payees}, multi_payer={args.multi_payer}, cfs={not args.no_cfs})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
