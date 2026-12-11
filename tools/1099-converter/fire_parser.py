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
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

RECORD_WIDTH = 750
RECORD_WIDTH_CRLF_PAYLOAD = 748

# All 18 payment amount slots in Payee "B" records (1-based pos 55..270, 12 bytes each = 216 bytes)
# Slot H: pos 247..258; Slot J: pos 259..270; Blanks: 271..286; Foreign Ind: 287; Name 1: 288..327; Name 2: 328..367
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
    "H",
    "J",
)

# 18 control total slots in "C" and "K" records (1-based pos 16..339, 18 bytes each)
C_CONTROL_CODES: tuple[str, ...] = B_AMOUNT_CODES

# Per-form (primary reportable amount code, federal tax withheld amount code)
FORM_PRIMARY_WITHHOLDING_CODES: dict[str, tuple[str, str]] = {
    "1099-NEC": ("1", "4"),
    "1099-MISC": ("1", "4"),
    "1099-INT": ("1", "4"),
    "1099-DIV": ("1", "A"),
    "1099-R": ("1", "4"),
    "1099-K": ("1", "4"),
    "1099-B": ("2", "4"),
}

# Exact IRS Pub. 1220 B-record 1-based FATCA Filing Requirement Indicator byte position per form
FORM_FATCA_POSITION: dict[str, int] = {
    "1099-MISC": 548,
    "1099-DIV": 587,
    "1099-INT": 600,
    "1099-B": 619,
}

# IRS Pub. 1220 A-Record Type of Return codes (pos 26-27, stripped uppercase)
# Supported for full IRIS CSV / Exchange XML export:
RETURN_TYPE_MAP: dict[str, str] = {
    "NE": "1099-NEC",
    "A": "1099-MISC",
    "6": "1099-INT",
    "1": "1099-DIV",
    "9": "1099-R",
    "MC": "1099-K",
    "B": "1099-B",
}

# Full IRS Pub. 1220 p.56 Type of Return recognition table (includes recognized but unsupported forms
# so legacy files like 1098 ['3'] or 1099-G ['F'] are accurately identified and blocked from lossy export).
RECOGNIZED_RETURN_TYPE_MAP: dict[str, str] = {
    **RETURN_TYPE_MAP,
    "3": "1098",
    "F": "1099-G",
    "5": "1099-C",
    "S": "1099-S",
    "7": "1099-PATR",
    "2": "1098-E",
    "8": "1098-T",
    "4": "1099-A",
    "D": "1099-OID",
    "Q": "1099-Q",
    "M": "1099-SA",
    "W": "W-2G",
}

FORM_TO_RETURN_TYPE: dict[str, str] = {form: code for code, form in RETURN_TYPE_MAP.items()}

# Official IRS Pub. 1220 Part A, Section 12, Table 1: Participating CF/SF States (32 jurisdictions; MO code 29 removed)
CFSF_CODE_TO_STATE: dict[str, str] = {
    "01": "AL",
    "04": "AZ",
    "05": "AR",
    "06": "CA",
    "07": "CO",
    "08": "CT",
    "10": "DE",
    "11": "DC",
    "13": "GA",
    "15": "HI",
    "16": "ID",
    "18": "IN",
    "20": "KS",
    "22": "LA",
    "23": "ME",
    "24": "MD",
    "25": "MA",
    "26": "MI",
    "27": "MN",
    "28": "MS",
    "30": "MT",
    "31": "NE",
    "34": "NJ",
    "35": "NM",
    "37": "NC",
    "38": "ND",
    "39": "OH",
    "40": "OK",
    "42": "PA",
    "44": "RI",
    "45": "SC",
    "55": "WI",
}

CFSF_STATE_TO_CODE: dict[str, str] = {st: code for code, st in CFSF_CODE_TO_STATE.items()}
CFSF_PARTICIPATING_STATES: frozenset[str] = frozenset(CFSF_CODE_TO_STATE.values())

# Non-CF/SF US states with personal state income tax / direct 1099 filing mandates (MO removed from CF/SF)
NON_CFSF_DIRECT_FILING_STATES: frozenset[str] = frozenset(
    {"IA", "IL", "KY", "MO", "NY", "OR", "UT", "VA", "VT", "WV"}
)
# Non-CF/SF US states without broad personal income tax (still not in CF/SF; verify withholding/local rules)
NON_CFSF_NO_INCOME_TAX_STATES: frozenset[str] = frozenset(
    {"AK", "FL", "NH", "NV", "SD", "TN", "TX", "WA", "WY"}
)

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

# Form-specific mapping from Pub. 1220 Amount Code -> (Official IRS Pub. 5717 IRIS CSV Column Header, Short Box Label)
# Verified against IRS Pub. 1220 p.65 & IRS IRIS Template Formatting Guidelines (TY2025/TY2026).
FORM_BOX_DEFINITIONS: dict[str, dict[str, tuple[str, str]]] = {
    "1099-NEC": {
        "1": ("Box 1 - Nonemployee Compensation", "Box 1 (Nonemployee Compensation)"),
        "3": ("Box 3 - Excess golden parachute payments", "Box 3 (Excess Golden Parachute Payments)"),
        "4": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
    },
    "1099-MISC": {
        "1": ("Box 1 - Rents", "Box 1 (Rents)"),
        "2": ("Box 2 - Royalties", "Box 2 (Royalties)"),
        "3": ("Box 3 - Other income", "Box 3 (Other Income)"),
        "4": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 - Fishing boat proceeds", "Box 5 (Fishing Boat Proceeds)"),
        "6": ("Box 6 - Medical and health care payments", "Box 6 (Medical/Health Payments)"),
        "8": ("Box 8 - Substitute payments in lieu of dividends or interest", "Box 8 (Substitute Payments)"),
        "A": ("Box 9 - Crop insurance proceeds", "Box 9 (Crop Insurance)"),
        "C": ("Box 10 - Gross proceeds paid to an attorney", "Box 10 (Attorney Proceeds)"),
        "F": ("Box 11 - Fish purchased for resale", "Box 11 (Fish Purchased for Resale)"),
        "D": ("Box 12 - Section 409A deferrals", "Box 12 (Section 409A Deferrals)"),
        "E": ("Box 15 - Nonqualified deferred compensation", "Box 15 (Nonqualified Deferred Comp / Sec. 409A)"),
    },
    "1099-INT": {
        "1": ("Box 1 - Interest Income", "Box 1 (Interest Income)"),
        "2": ("Box 2 - Early withdrawal penalty", "Box 2 (Early Withdrawal Penalty)"),
        "3": ("Box 3 - Interest on U.S. Savings Bonds and Treasury obligations", "Box 3 (US Savings Bonds/Treasury)"),
        "4": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 - Investment expenses", "Box 5 (Investment Expenses)"),
        "6": ("Box 6 - Foreign tax paid", "Box 6 (Foreign Tax Paid)"),
        "8": ("Box 8 - Tax-exempt interest", "Box 8 (Tax-Exempt Interest)"),
        "9": ("Box 9 - Specified private activity bond interest", "Box 9 (Private Activity Bond Interest)"),
        "A": ("Box 10 - Market discount", "Box 10 (Market Discount)"),
        "B": ("Box 11 - Bond premium", "Box 11 (Bond Premium)"),
        "E": ("Box 12 - Bond premium on Treasury obligations", "Box 12 (Treasury Bond Premium)"),
        "D": ("Box 13 - Bond premium on tax-exempt bond", "Box 13 (Tax-Exempt Bond Premium)"),
    },
    "1099-DIV": {
        "1": ("Box 1a - Total ordinary dividends", "Box 1a (Ordinary Dividends)"),
        "2": ("Box 1b - Qualified dividends", "Box 1b (Qualified Dividends)"),
        "3": ("Box 2a - Total capital gain distribution", "Box 2a (Capital Gain Distribution)"),
        "6": ("Box 2b - Unrecap. Sec. 1250 gain", "Box 2b (Sec 1250 Gain)"),
        "7": ("Box 2c - Section 1202 gain", "Box 2c (Sec 1202 Gain)"),
        "8": ("Box 2d - Collectibles (28%) gain", "Box 2d (Collectibles Gain)"),
        "H": ("Box 2e - Section 897 ordinary dividends", "Box 2e (Sec 897 Ordinary Dividends)"),
        "J": ("Box 2f - Section 897 capital gain", "Box 2f (Sec 897 Capital Gain)"),
        "9": ("Box 3 - Nondividend distributions", "Box 3 (Nondividend Distributions)"),
        "A": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 - Section 199A dividends", "Box 5 (Sec 199A Dividends)"),
        "B": ("Box 6 - Investment expenses", "Box 6 (Investment Expenses)"),
        "C": ("Box 7 - Foreign tax paid", "Box 7 (Foreign Tax Paid)"),
        "D": ("Box 9 - Cash liquidation distributions", "Box 9 (Cash Liquidation)"),
        "E": ("Box 10 - Noncash liquidation distributions", "Box 10 (Noncash Liquidation)"),
        "F": ("Box 12 - Exempt-interest dividends", "Box 12 (Exempt-Interest Dividends)"),
        "G": ("Box 13 - Specified private activity bond interest dividends", "Box 13 (Private Activity Dividends)"),
    },
    "1099-R": {
        "1": ("Box 1 - Gross distribution", "Box 1 (Gross Distribution)"),
        "2": ("Box 2a - Taxable amount", "Box 2a (Taxable Amount)"),
        "3": ("Box 3 - Capital gain (included in box 2a)", "Box 3 (Capital Gain)"),
        "4": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5 - Employee contributions/Designated Roth contributions or insurance premiums", "Box 5 (Employee Contributions)"),
        "6": ("Box 6 - Net unrealized appreciation in employer's securities", "Box 6 (Net Unrealized Appreciation)"),
        "8": ("Box 8 - Other/Amount", "Box 8 (Other)"),
        "9": ("Box 9b - Total employee contributions", "Box 9b (Total Employee Contributions)"),
        "A": ("Traditional IRA/SEP/SIMPLE or Roth Conversion", "Traditional IRA/SEP/SIMPLE or Roth Conversion"),
        "B": ("Box 10 - Amount allocable to IRR within 5 years", "Box 10 (Amount Allocable to IRR)"),
    },
    "1099-K": {
        "1": ("Box 1a - Gross amount of payment card/third party network transactions", "Box 1a (Gross Payment Transactions)"),
        "2": ("Box 1b - Card Not Present transactions", "Box 1b (Card Not Present)"),
        "4": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 5a - January", "Box 5a (January)"),
        "6": ("Box 5b - February", "Box 5b (February)"),
        "7": ("Box 5c - March", "Box 5c (March)"),
        "8": ("Box 5d - April", "Box 5d (April)"),
        "9": ("Box 5e - May", "Box 5e (May)"),
        "A": ("Box 5f - June", "Box 5f (June)"),
        "B": ("Box 5g - July", "Box 5g (July)"),
        "C": ("Box 5h - August", "Box 5h (August)"),
        "D": ("Box 5i - September", "Box 5i (September)"),
        "E": ("Box 5j - October", "Box 5j (October)"),
        "F": ("Box 5k - November", "Box 5k (November)"),
        "G": ("Box 5l - December", "Box 5l (December)"),
    },
    "1099-B": {
        "2": ("Box 1d - Proceeds", "Box 1d (Proceeds)"),
        "3": ("Box 1e - Cost or other basis", "Box 1e (Cost or Other Basis)"),
        "4": ("Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"),
        "5": ("Box 1g - Wash sale loss disallowed", "Box 1g (Wash Sale Loss Disallowed)"),
        "7": ("Box 13 - Bartering", "Box 13 (Bartering)"),
        "9": ("Box 8 - Profit or (loss) realized in 2025 on closed contracts", "Box 8 (Closed Contracts Profit/Loss)"),
        "A": ("Box 9 - Unrealized profit or (loss) on open contracts\u201412/31/2024", "Box 9 (Unrealized Prior Year)"),
        "B": ("Box 10 - Unrealized profit or (loss) on open contracts\u201412/31/2025", "Box 10 (Unrealized Current Year)"),
        "C": ("Box 11 - Aggregate profit or (loss) on contracts", "Box 11 (Aggregate Profit/Loss)"),
        "D": ("Box 1f - Accrued market discount", "Box 1f (Accrued Market Discount)"),
    },
}

# Prior-year-only Pub. 1220 amount codes that are NOT valid in current TY2025/TY2026 IRIS filing:
# - 1099-MISC Code 'B' (Excess golden parachute moved to 1099-NEC Box 3 starting TY2025)
# - 1099-MISC Code 'G' (Prior-year Nonemployee compensation, TY2019 & prior only)
PRIOR_YEAR_ONLY_AMOUNT_CODES: dict[str, dict[str, tuple[int, str]]] = {
    "1099-MISC": {
        "B": (2024, "Excess golden parachute payments moved to Form 1099-NEC Box 3 starting Tax Year 2025."),
        "G": (2019, "1099-MISC Amount Code G (Nonemployee Compensation) is only valid for Tax Year 2019 and prior."),
    },
}

# Legacy summary CSV box labels (preserved strictly for --legacy-summary-csv backward compatibility)
LEGACY_FORM_BOX_DEFINITIONS: dict[str, dict[str, str]] = {
    "1099-NEC": {
        "1": "Box 1 Nonemployee Compensation",
        "3": "Box 3 Excess Golden Parachute Payments",
        "4": "Box 4 Federal Income Tax Withheld",
    },
    "1099-MISC": {
        "1": "Box 1 Rents",
        "2": "Box 2 Royalties",
        "3": "Box 3 Other Income",
        "4": "Box 4 Federal Income Tax Withheld",
        "5": "Box 5 Fishing Boat Proceeds",
        "6": "Box 6 Medical and Health Care Payments",
        "8": "Box 8 Substitute Payments in Lieu of Dividends or Interest",
        "A": "Box 9 Crop Insurance Proceeds",
        "C": "Box 10 Gross Proceeds Paid to an Attorney",
        "F": "Box 11 Fish Purchased for Resale",
        "D": "Box 12 Section 409A Deferrals",
        "E": "Box 15 Nonqualified Deferred Compensation",
    },
    "1099-INT": {k: v[0].replace(" - ", " ") for k, v in FORM_BOX_DEFINITIONS["1099-INT"].items()},
    "1099-DIV": {k: v[0].replace(" - ", " ") for k, v in FORM_BOX_DEFINITIONS["1099-DIV"].items()},
    "1099-R": {k: v[0].replace(" - ", " ") for k, v in FORM_BOX_DEFINITIONS["1099-R"].items()},
    "1099-K": {k: v[0].replace(" - ", " ") for k, v in FORM_BOX_DEFINITIONS["1099-K"].items()},
    "1099-B": {k: v[0].replace(" - ", " ") for k, v in FORM_BOX_DEFINITIONS["1099-B"].items()},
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
    """Mask a TIN so only the last 4 digits remain visible (<=4-digit malformed TINs are masked completely)."""
    cleaned = tin.strip()
    if not cleaned:
        return ""
    digits_only = re.sub(r"\D", "", cleaned)
    if len(digits_only) <= 4:
        return "***-**-****"
    last4 = digits_only[-4:]
    if tin_type == "1":
        return f"**-***{last4}"
    if tin_type == "2":
        return f"***-**-{last4}"
    return f"*****{last4}"


_RE_HYPHEN_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-(\d{4})(?!\d)")
_RE_HYPHEN_EIN = re.compile(r"(?<!\d)\d{2}-\d{3}(\d{4})(?!\d)")
_RE_RAW_TIN_8_9 = re.compile(r"(?<!\d)(\d{4,5})(\d{4})(?!\d)")
_RE_TIN_CONTEXT = re.compile(r"\b(?:tin|ssn|ein|itin)\b", re.IGNORECASE)
_RE_NON_TIN_NUM_PREFIX = re.compile(r"(?:zip(?:\s+code)?|seq(?:uence)?(?:\s+number)?|phone|account(?:\s+number)?)\s*[:=#]?\s*['\"]?$", re.IGNORECASE)


def redact_tins_in_text(
    text: str,
    known_tins: Iterable[tuple[str, str]] = (),
) -> str:
    """Redact raw TIN/SSN/EIN values from diagnostic text without corrupting ZIP+4 or sequence numbers."""
    if not text:
        return text
    redacted = text
    has_tin_context = bool(_RE_TIN_CONTEXT.search(redacted))

    # 1. Replace every known TIN from the parsed records first (exact, hyphenated, and stripped forms).
    for raw_tin, tin_type in known_tins:
        cleaned = (raw_tin or "").strip()
        if not cleaned:
            continue
        digits = re.sub(r"\D", "", cleaned)
        masked = mask_tin(cleaned, tin_type)
        if len(digits) <= 4:
            # Redact short malformed TINs only inside TIN-related diagnostic messages in delimited tokens
            # so we never corrupt line numbers or Pub. 1220 byte offsets like 'pos 12-20'.
            if has_tin_context:
                for delim_l, delim_r in (("'", "'"), ('"', '"'), ("(", ")")):
                    redacted = redacted.replace(f"{delim_l}{cleaned}{delim_r}", f"{delim_l}{masked}{delim_r}")
            continue

        if has_tin_context:
            redacted = redacted.replace(cleaned, masked)
        if len(digits) == 9:
            redacted = redacted.replace(f"{digits[:3]}-{digits[3:5]}-{digits[5:]}", mask_tin(digits, "2"))
            redacted = redacted.replace(f"{digits[:2]}-{digits[2:]}", mask_tin(digits, "1"))
            if has_tin_context:
                redacted = redacted.replace(digits, masked)
        elif len(digits) == 8 and has_tin_context:
            redacted = redacted.replace(digits, masked)

    # 2. Catch-all regexes for hyphenated SSNs/EINs (always unambiguous).
    redacted = _RE_HYPHEN_SSN.sub(r"***-**-\1", redacted)
    redacted = _RE_HYPHEN_EIN.sub(r"**-***\1", redacted)

    # 3. Bare 8/9-digit catch-all ONLY in TIN-related diagnostic messages, skipping ZIP+4 / sequence numbers.
    if has_tin_context:
        def _replace_raw_if_not_zip_or_seq(m: re.Match[str]) -> str:
            prefix_window = redacted[max(0, m.start() - 28) : m.start()]
            if _RE_NON_TIN_NUM_PREFIX.search(prefix_window):
                return m.group(0)
            return ("*" * len(m.group(1))) + m.group(2)

        redacted = _RE_RAW_TIN_8_9.sub(_replace_raw_if_not_zip_or_seq, redacted)
    return redacted


_NAME_SUFFIXES: frozenset[str] = frozenset(
    {"JR", "SR", "II", "III", "IV", "V", "PHD", "MD", "ESQ", "CPA"}
)

_BUSINESS_ENTITY_TOKENS: frozenset[str] = frozenset(
    {
        "LLC", "INC", "CORP", "CORPORATION", "LTD", "LP", "LLP", "PLLC", "PC", "PA",
        "CO", "COMPANY", "HOLDINGS", "GROUP", "SERVICES", "PARTNERS", "TRUST",
        "BANK", "ASSOCIATION", "ENTERPRISES", "SYSTEMS", "SOLUTIONS", "LABS",
        "CAPITAL", "PROPERTIES", "MANAGEMENT", "FUND", "FOUNDATION", "INSTITUTE",
    }
)


def split_person_name(
    full_name: str,
    *,
    name_order: str = "first_last",
) -> tuple[str, str, str, str]:
    """Split a Pub. 1220 individual name into (first, middle, last, suffix).

    Comma-delimited ``LAST, FIRST MIDDLE SUFFIX`` is unambiguous regardless of ``name_order``.
    For comma-free multi-token names, ``name_order`` controls interpretation:
      - ``"first_last"`` (default): ``GIVEN [MIDDLE] FAMILY [SUFFIX]``
      - ``"last_first"``: ``FAMILY GIVEN [MIDDLE] [SUFFIX]``
    """
    cleaned = " ".join((full_name or "").strip().split())
    if not cleaned:
        return "", "", "", ""

    # Handle unambiguous "LAST, FIRST MIDDLE SUFFIX"
    if "," in cleaned:
        last_part, rest = [p.strip() for p in cleaned.split(",", 1)]
        rest_tokens = rest.split()
        suffix = ""
        if len(rest_tokens) >= 2 and rest_tokens[-1].rstrip(".").upper() in _NAME_SUFFIXES:
            suffix = rest_tokens.pop().rstrip(".")
        first = rest_tokens[0] if rest_tokens else ""
        middle = " ".join(rest_tokens[1:]) if len(rest_tokens) > 1 else ""
        return first, middle, last_part, suffix

    tokens = cleaned.split()
    suffix = ""
    if len(tokens) >= 3 and tokens[-1].rstrip(".").upper() in _NAME_SUFFIXES:
        suffix = tokens.pop().rstrip(".")

    if len(tokens) == 1:
        return tokens[0], "", "", suffix
    order = (name_order or "first_last").strip().lower().replace("-", "_")
    if order == "last_first":
        if len(tokens) == 2:
            return tokens[1], "", tokens[0], suffix
        if len(tokens) == 3:
            return tokens[1], tokens[2], tokens[0], suffix
        return tokens[1], " ".join(tokens[2:]), tokens[0], suffix

    if len(tokens) == 2:
        return tokens[0], "", tokens[1], suffix
    if len(tokens) == 3:
        return tokens[0], tokens[1], tokens[2], suffix
    return tokens[0], tokens[1], " ".join(tokens[2:]), suffix


def is_individual_name_order_ambiguous(full_name: str) -> bool:
    """Return True if an individual name is comma-free with 2+ name tokens (GIVEN FAMILY vs FAMILY GIVEN)."""
    cleaned = " ".join((full_name or "").strip().split())
    if not cleaned or "," in cleaned:
        return False
    tokens = cleaned.split()
    if len(tokens) >= 3 and tokens[-1].rstrip(".").upper() in _NAME_SUFFIXES:
        tokens = tokens[:-1]
    return len(tokens) >= 2


def is_payer_tin_type_ambiguous(payer: PayerRecord) -> bool:
    """Return True when a 9-digit Payer TIN is syntactically valid as BOTH an EIN and an SSN.

    IRS Pub. 1220 A-records do not carry a Payer TIN Type indicator byte, so any 9-digit TIN
    that passes both EIN and SSN structural validation cannot be proven EIN vs SSN without
    explicit source mapping or operator confirmation.
    """
    tin = (payer.payer_tin or "").strip()
    if len(tin) != 9 or not (tin.isascii() and tin.isdigit()):
        return False
    ein_ok, _, _ = validate_tin(tin, "1", strict=True)
    ssn_ok, _, _ = validate_tin(tin, "2", strict=True)
    return bool(ein_ok and ssn_ok)


def _resolve_payer_tin_type_override(
    payer: PayerRecord,
    override: str | dict[str, str] | None,
) -> str | None:
    """Resolve an explicit operator override ('EIN' or 'SSN') for a PayerRecord, if provided."""
    if override is None:
        return None
    if isinstance(override, str):
        norm = override.strip().upper()
        if norm in {"EIN", "SSN"}:
            return norm
        return None
    if isinstance(override, dict):
        raw_tin = (payer.payer_tin or "").strip()
        for key in (raw_tin, f"{raw_tin[:2]}-{raw_tin[2:]}", f"{raw_tin[:3]}-{raw_tin[3:5]}-{raw_tin[5:]}", str(payer.line_number), "*"):
            val = override.get(key)
            if isinstance(val, str) and val.strip().upper() in {"EIN", "SSN"}:
                return val.strip().upper()
    return None


def infer_payer_tin_type(
    payer: PayerRecord,
    *,
    override: str | dict[str, str] | None = None,
) -> str:
    """Infer Pub. 5717 Payer TIN Type ('EIN' vs 'SSN') from explicit override or Payer A-record TIN/name."""
    explicit = _resolve_payer_tin_type_override(payer, override)
    if explicit is not None:
        return explicit
    tin = (payer.payer_tin or "").strip()
    if len(tin) == 9 and tin.isascii() and tin.isdigit():
        ein_ok, _, _ = validate_tin(tin, "1", strict=True)
        ssn_ok, _, _ = validate_tin(tin, "2", strict=True)
        if not ein_ok and ssn_ok:
            name_tokens = {tok.rstrip(".,") for tok in payer.payer_name_1.upper().split()}
            if not (name_tokens & _BUSINESS_ENTITY_TOKENS):
                return "SSN"
    return "EIN"


def format_iris_tin(raw_tin: str, tin_type_label: str, *, mask_tins: bool = False) -> str:
    """Format a TIN for official IRS Pub. 5717 IRIS Taxpayer Portal CSV upload.

    - Masked: '**-***XXXX' (EIN/QI-EIN), '***-**-XXXX' (SSN/ITIN/ATIN), '*****XXXX' (other).
    - Unmasked: 'XX-XXXXXXX' for EIN/QI-EIN, 'XXX-XX-XXXX' for SSN/ITIN/ATIN, raw 9 digits for UND.
      Non-9-digit values are preserved as-is so downstream sanitization handles malformed inputs safely.
    """
    cleaned = (raw_tin or "").strip()
    if not cleaned:
        return ""
    label = (tin_type_label or "").strip().upper()
    if mask_tins:
        if label in {"EIN", "QI-EIN", "1"}:
            return mask_tin(cleaned, "1")
        if label in {"SSN", "ITIN", "ATIN", "2"}:
            return mask_tin(cleaned, "2")
        return mask_tin(cleaned, "")
    if len(cleaned) == 9 and cleaned.isascii() and cleaned.isdigit():
        if label in {"EIN", "QI-EIN", "1"}:
            return f"{cleaned[:2]}-{cleaned[2:]}"
        if label in {"SSN", "ITIN", "ATIN", "2"}:
            return f"{cleaned[:3]}-{cleaned[3:5]}-{cleaned[5:]}"
        return cleaned
    return cleaned


def is_corrected_payee(payee: PayeeRecord) -> bool:
    """Return True if the B-record carries a Pub. 1220 Correction Indicator ('G' or 'C')."""
    return (payee.corrected_indicator or "").strip().upper() in {"G", "C"}


def format_payer_iris_fields(
    payer: PayerRecord,
    *,
    mask_tins: bool = False,
    hyphenate_tin: bool = False,
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str = "first_last",
) -> dict[str, str]:
    """Build official Pub. 5717 IRIS Payer entity/individual fields."""
    tin_type = infer_payer_tin_type(payer, override=payer_tin_type)
    tin_code = "2" if tin_type == "SSN" else "1"
    if mask_tins:
        tin_out = mask_tin(payer.payer_tin, tin_code)
    elif hyphenate_tin:
        tin_out = format_iris_tin(payer.payer_tin, tin_type, mask_tins=False)
    else:
        tin_out = payer.payer_tin
    if tin_type == "SSN":
        first, middle, last, suffix = split_person_name(payer.payer_name_1, name_order=individual_name_order)
        return {
            "tin_type": "SSN",
            "name_type": "I",
            "tin": tin_out,
            "business_name_1": "",
            "business_name_2": "",
            "first_name": first,
            "middle_name": middle,
            "last_name": last,
            "suffix": suffix,
            "raw_source_name": payer.payer_name_1,
        }
    return {
        "tin_type": "EIN",
        "name_type": "B",
        "tin": tin_out,
        "business_name_1": payer.payer_name_1,
        "business_name_2": payer.payer_name_2,
        "first_name": "",
        "middle_name": "",
        "last_name": "",
        "suffix": "",
        "raw_source_name": payer.payer_name_1,
    }


def format_recipient_iris_fields(
    payee: PayeeRecord,
    *,
    mask_tins: bool = False,
    hyphenate_tin: bool = False,
    individual_name_order: str = "first_last",
) -> dict[str, str]:
    """Build official Pub. 5717 IRIS Recipient entity/individual fields."""
    ttype = (payee.tin_type or "").strip()
    tin_digits = (payee.payee_tin or "").strip()
    if ttype == "2":
        if len(tin_digits) == 9 and tin_digits.isascii() and tin_digits.isdigit() and int(tin_digits[:3]) >= 900:
            tin_label = "ITIN" if hyphenate_tin else "SSN"
        else:
            tin_label = "SSN"
    elif ttype == "1":
        tin_label = "EIN"
    else:
        tin_label = "UND" if hyphenate_tin else TIN_TYPE_LABELS.get(ttype, ttype or "UNKNOWN")

    if mask_tins:
        tin_out = mask_tin(payee.payee_tin, ttype)
    elif hyphenate_tin:
        tin_out = format_iris_tin(payee.payee_tin, tin_label, mask_tins=False)
    else:
        tin_out = payee.payee_tin

    if ttype == "2":
        first, middle, last, suffix = split_person_name(payee.payee_name_1, name_order=individual_name_order)
        return {
            "tin_type": tin_label,
            "name_type": "I",
            "tin": tin_out,
            "business_name_1": "",
            "business_name_2": "",
            "first_name": first,
            "middle_name": middle,
            "last_name": last,
            "suffix": suffix,
            "raw_source_name": payee.payee_name_1,
        }
    return {
        "tin_type": tin_label,
        "name_type": "B",
        "tin": tin_out,
        "business_name_1": payee.payee_name_1,
        "business_name_2": payee.payee_name_2,
        "first_name": "",
        "middle_name": "",
        "last_name": "",
        "suffix": "",
        "raw_source_name": payee.payee_name_1,
    }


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
    if len(tin) != 9 or not (tin.isascii() and tin.isdigit()):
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
    allow_negative: bool = False,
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
    if stripped.startswith("+"):
        rest_pos = stripped[1:].strip()
        if rest_pos and rest_pos.isascii() and rest_pos.isdigit():
            return int(rest_pos)
    if allow_negative and stripped.startswith("-"):
        rest = stripped[1:].strip()
        if rest and rest.isascii() and rest.isdigit():
            return -int(rest)
    if not (stripped.isascii() and stripped.isdigit()):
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
    distribution_code: str = ""
    taxable_amount_not_determined: str = ""
    ira_sep_simple_indicator: str = ""
    total_distribution_indicator: str = ""
    filer_type_indicator: str = ""
    payment_type_indicator: str = ""
    number_of_payment_transactions: str = ""
    merchant_category_code: str = ""
    pse_name: str = ""
    pse_phone: str = ""
    pse_name_and_phone: str = ""
    date_sold_or_disposed: str = ""
    cusip_number: str = ""
    property_description: str = ""
    date_acquired: str = ""
    noncovered_security_indicator: str = ""
    type_of_gain_or_loss_indicator: str = ""
    gross_proceeds_indicator: str = ""
    loss_not_allowed_indicator: str = ""
    form_8949_checkbox: str = ""
    collectibles_indicator: str = ""
    qof_indicator: str = ""
    special_data_entries: str = ""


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
    all_transmitter_tins: list[str] = field(default_factory=list)
    ambiguity_holds: list[dict[str, Any]] = field(default_factory=list)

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

    def collect_known_tins(self) -> list[tuple[str, str]]:
        """Collect all (raw_tin, tin_type) pairs across ALL T (including duplicates), A, and B records."""
        tins: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()

        def _add(raw_tin: str, tin_type: str) -> None:
            cleaned = (raw_tin or "").strip()
            if cleaned and (cleaned, tin_type) not in seen:
                seen.add((cleaned, tin_type))
                tins.append((cleaned, tin_type))

        for t_tin in self.all_transmitter_tins:
            _add(t_tin, "1")
        if self.transmitter and self.transmitter.transmitter_tin.strip():
            _add(self.transmitter.transmitter_tin, "1")
        for grp in self.payer_groups:
            if grp.payer.payer_tin.strip():
                p_type = "2" if infer_payer_tin_type(grp.payer) == "SSN" else "1"
                _add(grp.payer.payer_tin, p_type)
            for payee in grp.payees:
                if payee.payee_tin.strip():
                    _add(payee.payee_tin, payee.tin_type)
        return tins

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
        known_tins = self.collect_known_tins() if mask_tins else []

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
        for idx, p in enumerate(self.payer_tie_outs):
            item = dict(p)
            if mask_tins and item.get("payer_tin"):
                p_type = (
                    "2"
                    if idx < len(self.payer_groups) and infer_payer_tin_type(self.payer_groups[idx].payer) == "SSN"
                    else "1"
                )
                item["payer_tin"] = mask_tin(str(item["payer_tin"]), p_type)
            sanitized_payers.append(item)

        def _issue_dict(issue: ValidationIssue) -> dict[str, Any]:
            d = issue.to_dict()
            if mask_tins:
                d["message"] = redact_tins_in_text(d["message"], known_tins)
            return d

        sanitized_holds: list[dict[str, Any]] = []
        for hold in self.ambiguity_holds:
            h_item = dict(hold)
            if mask_tins and "message" in h_item:
                h_item["message"] = redact_tins_in_text(str(h_item["message"]), known_tins)
            sanitized_holds.append(h_item)

        raw_source_records: list[dict[str, Any]] = []
        for grp in self.payer_groups:
            raw_source_records.append(
                {
                    "record_type": "A",
                    "line": grp.payer.line_number,
                    "payer_index": grp.payer_index,
                    "raw_payer_name_1": grp.payer.payer_name_1,
                    "raw_payer_name_2": grp.payer.payer_name_2,
                    "payer_tin_type_ambiguous": is_payer_tin_type_ambiguous(grp.payer),
                }
            )
            for payee in grp.payees:
                raw_source_records.append(
                    {
                        "record_type": "B",
                        "line": payee.line_number,
                        "payer_index": grp.payer_index,
                        "tin_type": payee.tin_type,
                        "raw_payee_name_1": payee.payee_name_1,
                        "raw_payee_name_2": payee.payee_name_2,
                        "name_order_ambiguous": (
                            payee.tin_type == "2" and is_individual_name_order_ambiguous(payee.payee_name_1)
                        ),
                    }
                )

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
            "errors": [_issue_dict(e) for e in self.errors],
            "warnings": [_issue_dict(w) for w in self.warnings],
            "ambiguity_holds": sanitized_holds,
            "raw_source_records": raw_source_records,
            "export": {
                "mode": export_mode,
                "license_tier": license_tier,
                "payees_in_file": total_payees,
                "payees_exported": exported,
                "tins_masked": mask_tins,
                "preview_truncated": exported < total_payees,
            },
        }


def detect_field_ambiguities(
    payer_groups: Iterable[PayerGroup],
    *,
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    confirm_inferred_fields: bool = False,
) -> list[dict[str, Any]]:
    """Detect ambiguous Payer TIN types and comma-free individual recipient names requiring operator confirmation.

    Preserves the unmodified raw Pub. 1220 source string on every hold record so CPAs and
    operators can reconcile against authoritative ERP/W-9 records before emitting IRS IRIS CSVs.
    """
    if confirm_inferred_fields:
        return []

    norm_order = (
        individual_name_order.strip().lower().replace("-", "_")
        if isinstance(individual_name_order, str) and individual_name_order.strip()
        else None
    )
    if norm_order not in {None, "first_last", "last_first"}:
        raise ValueError(f"Unsupported individual_name_order: {individual_name_order!r}. Expected 'first_last' or 'last_first'.")

    holds: list[dict[str, Any]] = []
    for grp in payer_groups:
        payer = grp.payer
        explicit_payer_type = _resolve_payer_tin_type_override(payer, payer_tin_type)
        if is_payer_tin_type_ambiguous(payer) and explicit_payer_type is None:
            inferred = infer_payer_tin_type(payer)
            holds.append(
                {
                    "code": "ambiguous_payer_tin_type",
                    "record_type": "A",
                    "line": payer.line_number,
                    "payer_index": grp.payer_index,
                    "field": "Payer TIN Type",
                    "raw_source": payer.payer_name_1,
                    "raw_tin_masked": mask_tin(payer.payer_tin, ""),
                    "inferred_value": inferred,
                    "alternatives": ["EIN", "SSN"],
                    "message": (
                        f"Payer #{grp.payer_index} ({payer.payer_name_1}) on line {payer.line_number} "
                        f"has a 9-digit TIN ({mask_tin(payer.payer_tin, '')}) valid as both EIN and SSN "
                        f"(Pub. 1220 A-record omits Payer TIN Type; heuristic defaulted to {inferred}). "
                        f"Confirm or supply --payer-tin-type EIN|SSN before strict IRIS Portal export."
                    ),
                }
            )
        for payee in grp.payees:
            if (
                (payee.tin_type or "").strip() == "2"
                and is_individual_name_order_ambiguous(payee.payee_name_1)
                and norm_order is None
            ):
                fl = split_person_name(payee.payee_name_1, name_order="first_last")
                lf = split_person_name(payee.payee_name_1, name_order="last_first")
                holds.append(
                    {
                        "code": "ambiguous_recipient_name_order",
                        "record_type": "B",
                        "line": payee.line_number,
                        "payer_index": grp.payer_index,
                        "field": "Recipient Name",
                        "raw_source": payee.payee_name_1,
                        "inferred_value": {"first": fl[0], "middle": fl[1], "last": fl[2], "suffix": fl[3]},
                        "alternatives": {
                            "first_last": {"first": fl[0], "middle": fl[1], "last": fl[2], "suffix": fl[3]},
                            "last_first": {"first": lf[0], "middle": lf[1], "last": lf[2], "suffix": lf[3]},
                        },
                        "message": (
                            f"Individual payee on line {payee.line_number} has comma-free name "
                            f"{payee.payee_name_1!r} (ambiguous between First-Last '{fl[0]} / {fl[2]}' "
                            f"and Last-First '{lf[0]} / {lf[2]}'). Confirm or supply --name-order "
                            f"first-last|last-first before strict IRIS Portal export."
                        ),
                    }
                )
    return holds


_CP1252_1TO1_TABLE: tuple[str, ...] = tuple(
    bytes([b]).decode("cp1252") if b not in (0x81, 0x8D, 0x8F, 0x90, 0x9D) else chr(b)
    for b in range(256)
)

_RE_CSV_NUMERIC = re.compile(r"\A-?\d+(?:\.\d+)?\Z")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@")
_RE_CSV_LEADING_WS_CTRL = re.compile(r"\A[\s\x00-\x1f\ufeff]+")


def decode_fire_bytes(raw_bytes: bytes) -> str:
    """Decode IRS Pub. 1220 FIRE bytes 1:1 using Windows-1252 (with Latin-1 fallback for undefined C1 bytes).

    Guarantees len(decoded) == len(raw_bytes) so 750-byte fixed-width offsets never shift,
    while achieving exact parity with browser/WHATWG TextDecoder('iso-8859-1').
    """
    if not raw_bytes:
        return ""
    if raw_bytes.isascii():
        return raw_bytes.decode("ascii")
    tbl = _CP1252_1TO1_TABLE
    return "".join(tbl[b] for b in raw_bytes)


def sanitize_csv_cell(value: str) -> str:
    """Neutralize CSV/Excel formula injection payloads without corrupting legitimate numeric values."""
    if not value:
        return ""
    if _RE_CSV_NUMERIC.match(value):
        return value
    first = value[0]
    if first in ("=", "+", "-", "@", "\t", "\r", "\n"):
        return "'" + value
    stripped = _RE_CSV_LEADING_WS_CTRL.sub("", value)
    if stripped and stripped[0] in _CSV_FORMULA_PREFIXES:
        return "'" + value
    return value


def _split_fire_records(raw_text: str) -> tuple[list[tuple[int, str]], bool]:
    """Split a FIRE text payload into (1-based line_number, record_text) tuples.

    Supports:
    - Line-delimited records (CRLF, LF, CR, or mixed), where each line is 750 chars (or 748 + CRLF).
    - Continuous un-delimited 750-byte blocks with no newlines (or a single trailing EOF newline).
    - Strictly splits ONLY on CR/LF (never on Unicode NEL U+0085, VT, FF, LS, PS).
    """
    if not raw_text:
        return [], False

    has_newlines = "\n" in raw_text or "\r" in raw_text
    if not has_newlines and len(raw_text) >= RECORD_WIDTH and len(raw_text) % RECORD_WIDTH == 0:
        records: list[tuple[int, str]] = []
        for idx in range(0, len(raw_text), RECORD_WIDTH):
            records.append((idx // RECORD_WIDTH + 1, raw_text[idx : idx + RECORD_WIDTH]))
        return records, False

    # Normalize CRLF and bare CR to LF without touching U+0085 / VT / FF
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.endswith("\n"):
        normalized = normalized[:-1]
    lines = normalized.split("\n")

    # Continuous 750-byte mainframe block saved with a single trailing newline at EOF
    if len(lines) == 1 and len(lines[0]) > RECORD_WIDTH and len(lines[0]) % RECORD_WIDTH == 0:
        blob = lines[0]
        records = [
            (idx // RECORD_WIDTH + 1, blob[idx : idx + RECORD_WIDTH])
            for idx in range(0, len(blob), RECORD_WIDTH)
        ]
        return records, False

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
    all_transmitter_tins: list[str] = []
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
                all_transmitter_tins.append(t_tin)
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
            form_type = RECOGNIZED_RETURN_TYPE_MAP.get(
                raw_return_type, f"UNKNOWN({raw_return_type or 'BLANK'})"
            )
            if raw_return_type not in RETURN_TYPE_MAP:
                supported_desc = ", ".join(f"{k} ({v})" for k, v in RETURN_TYPE_MAP.items())
                recognized_note = (
                    f" (recognized Pub. 1220 form {form_type}, not supported for IRIS CSV export)"
                    if raw_return_type in RECOGNIZED_RETURN_TYPE_MAP
                    else ""
                )
                errors.append(
                    ValidationIssue(
                        line=line_no,
                        record_type="A",
                        code="unsupported_return_type",
                        message=(
                            f"Unsupported A-record Type of Return {raw_return_type!r} at pos 26-27{recognized_note}. "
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
            # Payers may file with either an EIN or a sole-proprietor SSN/ITIN.
            a_ok, a_code, a_msg = validate_tin(payer_tin, "", strict=enforce_strict_a)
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
                    # IRS Pub. 1220: signed negative losses are permitted on 1099-B non-withholding slots,
                    # NEVER on Code '4' (Federal Income Tax Withheld).
                    allow_neg_slot = current_group.payer.form_type == "1099-B" and code != "4"
                    amounts_cents[code] = _parse_int_field(
                        raw_amt,
                        line_number=line_no,
                        record_type="B",
                        field_name=f"Payment Amount {code}",
                        errors=errors,
                        allow_negative=allow_neg_slot,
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
            # Official IRS Pub. 1220 B-record offsets:
            # 55-270: 18 Payment Amount slots (1..9, A..G, H, J)
            # 271-286: Blanks
            # 287: Foreign Country Indicator
            # 288-327: First Payee Name Line (40 bytes)
            # 328-367: Second Payee Name Line (40 bytes)
            foreign_ind = _slice1(line, 287, 287).strip()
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

            ft = current_group.payer.form_type
            direct_sales_ind = ""
            fatca_ind = ""
            dist_code = ""
            taxable_not_det = ""
            ira_sep_simple = ""
            total_dist = ""
            filer_type_ind = ""
            payment_type_ind = ""
            num_payment_tx = ""
            merchant_cat_code = ""
            pse_name = ""
            pse_phone = ""
            pse_name_and_phone = ""
            date_sold = ""
            cusip_num = ""
            prop_desc = ""
            date_acq = ""
            noncovered_sec = ""
            gain_loss_type = ""
            gross_proceeds_ind = ""
            loss_not_allowed_ind = ""
            form_8949_box = ""
            collectibles_ind = ""
            qof_ind = ""
            special_data = _slice1(line, 663, 722).strip()

            if ft == "1099-R":
                dist_code = _slice1(line, 545, 546).strip()
                taxable_not_det = _slice1(line, 547, 547).strip()
                ira_sep_simple = _slice1(line, 548, 548).strip()
                total_dist = _slice1(line, 549, 549).strip()
            elif ft == "1099-K":
                # IRS Pub. 1220 pp.106-107 1099-K: pos 547 = Filer Type, 548 = Payment Type,
                # 549-561 = Number of Payment Transactions, 565-604 = PSE Name & Phone (official),
                # 605-608 = MCC, plus legacy compat 609-648 = PSE Name, 649-663 = PSE Phone.
                filer_type_ind = _slice1(line, 547, 547).strip()
                payment_type_ind = _slice1(line, 548, 548).strip()
                raw_tx_cnt = _slice1(line, 549, 561).strip()
                if raw_tx_cnt.isascii() and raw_tx_cnt.isdigit():
                    num_payment_tx = str(int(raw_tx_cnt)) if int(raw_tx_cnt) > 0 else ""
                else:
                    num_payment_tx = raw_tx_cnt
                pse_name_and_phone = _slice1(line, 565, 604).strip()
                merchant_cat_code = _slice1(line, 605, 608).strip()
                pse_name = _slice1(line, 609, 648).strip() or pse_name_and_phone
                pse_phone = _slice1(line, 649, 663).strip()
            else:
                if ft in {"1099-NEC", "1099-MISC"}:
                    direct_sales_ind = _slice1(line, 547, 547).strip()
                if ft == "1099-B":
                    # IRS Pub. 1220 pp.95-97 Form 1099-B B-record nonmonetary fields
                    noncovered_sec = _slice1(line, 545, 545).strip()
                    gain_loss_type = _slice1(line, 546, 546).strip()
                    gross_proceeds_ind = _slice1(line, 547, 547).strip()
                    date_sold = _slice1(line, 548, 555).strip()
                    cusip_num = _slice1(line, 556, 568).strip()
                    prop_desc = _slice1(line, 569, 607).strip()
                    date_acq = _slice1(line, 608, 615).strip()
                    loss_not_allowed_ind = _slice1(line, 616, 616).strip()
                    form_8949_box = _slice1(line, 617, 617).strip()
                    collectibles_ind = _slice1(line, 618, 618).strip()
                    qof_ind = _slice1(line, 620, 620).strip()
                fatca_pos = FORM_FATCA_POSITION.get(ft)
                if fatca_pos is not None:
                    fatca_ind = _slice1(line, fatca_pos, fatca_pos).strip()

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
                payee_name_1=_slice1(line, 288, 327).strip(),
                payee_name_2=_slice1(line, 328, 367).strip(),
                payee_address=_slice1(line, 368, 407).strip(),
                payee_city=_slice1(line, 448, 487).strip(),
                payee_state=payee_state,
                payee_zip=payee_zip,
                sequence_number=_slice1(line, 500, 507).strip(),
                second_tin_notice=_slice1(line, 544, 544).strip(),
                direct_sales_indicator=direct_sales_ind,
                fatca_indicator=fatca_ind,
                state_tax_withheld_cents=state_tax,
                local_tax_withheld_cents=local_tax,
                combined_fed_state_code=_slice1(line, 747, 748).strip(),
                distribution_code=dist_code,
                taxable_amount_not_determined=taxable_not_det,
                ira_sep_simple_indicator=ira_sep_simple,
                total_distribution_indicator=total_dist,
                filer_type_indicator=filer_type_ind,
                payment_type_indicator=payment_type_ind,
                number_of_payment_transactions=num_payment_tx,
                merchant_category_code=merchant_cat_code,
                pse_name=pse_name,
                pse_phone=pse_phone,
                pse_name_and_phone=pse_name_and_phone,
                date_sold_or_disposed=date_sold,
                cusip_number=cusip_num,
                property_description=prop_desc,
                date_acquired=date_acq,
                noncovered_security_indicator=noncovered_sec,
                type_of_gain_or_loss_indicator=gain_loss_type,
                gross_proceeds_indicator=gross_proceeds_ind,
                loss_not_allowed_indicator=loss_not_allowed_ind,
                form_8949_checkbox=form_8949_box,
                collectibles_indicator=collectibles_ind,
                qof_indicator=qof_ind,
                special_data_entries=special_data,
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
                    allow_neg_c = current_group.payer.form_type == "1099-B" and code != "4"
                    c_totals[code] = _parse_int_field(
                        raw_tot,
                        line_number=line_no,
                        record_type="C",
                        field_name=f"Control Total {code}",
                        errors=errors,
                        allow_negative=allow_neg_c,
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
                    allow_neg_k = current_group.payer.form_type == "1099-B" and code != "4"
                    k_totals[code] = _parse_int_field(
                        raw_tot,
                        line_number=line_no,
                        record_type="K",
                        field_name=f"State Control Total {code}",
                        errors=errors,
                        allow_negative=allow_neg_k,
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
        # Always include form's primary & federal withholding codes, plus any declared or non-zero slot (1..9, A..G, H, J).
        active_codes: list[str] = []
        default_pair = FORM_PRIMARY_WITHHOLDING_CODES.get(payer.form_type, ("1", "4"))
        for code in default_pair:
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

        # Validate K-record State Totals across ALL 18 control slots (1..9, A..G, H, J)
        state_tie_outs: list[dict[str, Any]] = []
        for k_rec in group.state_totals:
            matching_payees = [
                p for p in group.payees if p.combined_fed_state_code == k_rec.combined_fed_state_code
            ]
            k_count_match = len(matching_payees) == k_rec.payee_count
            k_computed_totals: dict[str, int] = {
                code: sum(p.amounts_cents.get(code, 0) for p in matching_payees)
                for code in C_CONTROL_CODES
            }
            k_box_tie_outs: dict[str, dict[str, Any]] = {}
            k_mismatched_boxes: list[str] = []
            for code in C_CONTROL_CODES:
                comp_val = k_computed_totals[code]
                ctrl_val = k_rec.control_totals_cents.get(code, 0)
                if comp_val != 0 or ctrl_val != 0 or code in active_codes:
                    box_label = form_boxes.get(code, (f"Amount Code {code}", f"Amount Code {code}"))[1]
                    k_tie = BoxTieOut(
                        code=code,
                        box_label=box_label,
                        computed_cents=comp_val,
                        control_total_cents=ctrl_val,
                    )
                    k_box_tie_outs[code] = k_tie.to_dict()
                    if not k_tie.passed:
                        k_mismatched_boxes.append(
                            f"{box_label} {format_currency(comp_val)} vs {format_currency(ctrl_val)}"
                        )
            k_box1_computed = k_computed_totals["1"]
            k_box1_control = k_rec.control_totals_cents.get("1", 0)
            k_state_tax_computed = sum(p.state_tax_withheld_cents for p in matching_payees)
            k_local_tax_computed = sum(p.local_tax_withheld_cents for p in matching_payees)
            k_passed = (
                k_count_match
                and len(k_mismatched_boxes) == 0
                and k_state_tax_computed == k_rec.state_tax_withheld_cents
                and k_local_tax_computed == k_rec.local_tax_withheld_cents
            )
            if not k_passed:
                all_payers_passed = False
                mismatch_detail = "; ".join(k_mismatched_boxes) if k_mismatched_boxes else (
                    f"Box 1 {format_currency(k_box1_computed)} vs {format_currency(k_box1_control)}"
                )
                errors.append(
                    ValidationIssue(
                        line=k_rec.line_number,
                        record_type="K",
                        code="state_total_mismatch",
                        message=(
                            f"K-record state code {k_rec.combined_fed_state_code!r} tie-out failed: "
                            f"payees {len(matching_payees)} vs {k_rec.payee_count}, "
                            f"{mismatch_detail}, "
                            f"State Tax {format_currency(k_state_tax_computed)} vs {format_currency(k_rec.state_tax_withheld_cents)}, "
                            f"Local Tax {format_currency(k_local_tax_computed)} vs {format_currency(k_rec.local_tax_withheld_cents)}."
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
                    "box_tie_outs": k_box_tie_outs,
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
        # IRS Pub. 1220 p.141: F-record pos 2-9 (Number of A Records) may be all zeros when not used.
        if end_record.payer_count != 0 and end_record.payer_count != actual_total_payers:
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

    ambiguity_holds = detect_field_ambiguities(payer_groups)
    for hold in ambiguity_holds:
        warnings.append(
            ValidationIssue(
                line=int(hold["line"]),
                record_type=str(hold["record_type"]),
                code=str(hold["code"]),
                message=str(hold["message"]),
                severity="warning",
                field_name=str(hold["field"]),
            )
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
        all_transmitter_tins=all_transmitter_tins,
        ambiguity_holds=ambiguity_holds,
    )


def parse_fire_file(file_path: str | Path, *, strict_tin: bool | None = None) -> FireParseResult:
    """Read and parse a local IRS Pub. 1220 FIRE file without creating temp files."""
    path = Path(file_path)
    raw_bytes = path.read_bytes()
    # IRS Pub. 1220 files are ASCII / Windows-1252; decode 1:1 so byte lengths match char lengths exactly.
    raw_text = decode_fire_bytes(raw_bytes)
    return parse_fire_text(raw_text, source_name=path.name, strict_tin=strict_tin)


# ---------------------------------------------------------------------------
# Official IRS Pub. 5717 IRIS Taxpayer Portal CSV Schemas (TY2025 / TY2026)
# Verified verbatim against irs.gov/pub/irs-efile/ty2025-template-formatting-guidelines.zip
# ---------------------------------------------------------------------------

CORRECTED_QUARANTINE_FILENAME = "corrected_records_use_iris_urid_or_a2a.csv"

IRIS_PORTAL_PAYER_HEADERS: tuple[str, ...] = (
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
)

IRIS_PORTAL_RECIPIENT_HEADERS: tuple[str, ...] = (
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
)

IRIS_PORTAL_1099K_FILER_HEADERS: tuple[str, ...] = (
    "Form Type",
    "Tax Year",
    "Filer TIN Type",
    "Filer Taxpayer ID Number",
    "Filer Name Type",
    "Filer Business or Entity Name Line 1",
    "Filer Business or Entity Name Line 2",
    "Filer First Name",
    "Filer Middle Name",
    "Filer Last Name (Surname)",
    "Filer Suffix",
    "Filer Country",
    "Filer Address Line 1",
    "Filer Address Line 2",
    "Filer City/Town",
    "Filer State/Province/Territory",
    "Filer ZIP/Postal Code",
    "Filer Phone Type",
    "Filer Phone",
)

IRIS_PORTAL_1099K_PAYEE_HEADERS: tuple[str, ...] = (
    "Payee TIN Type",
    "Payee Taxpayer ID Number",
    "Payee Name Type",
    "Payee Business or Entity Name Line 1",
    "Payee Business or Entity Name Line 2",
    "Payee First Name",
    "Payee Middle Name",
    "Payee Last Name (Surname)",
    "Payee Suffix",
    "Payee Country",
    "Payee Address Line 1",
    "Payee Address Line 2",
    "Payee City/Town",
    "Payee State/Province/Territory",
    "Payee ZIP/Postal Code",
)

IRIS_PORTAL_STATE_HEADERS: tuple[str, ...] = (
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

# Exact 54-column IRS IRIS Taxpayer Portal Form 1099-NEC CSV headers (Cols A..BB)
IRIS_PORTAL_1099NEC_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_PAYER_HEADERS
    + IRIS_PORTAL_RECIPIENT_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "2nd TIN Notice",
        "Box 1 - Nonemployee Compensation",
        "Box 2 - Payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale",
        "Box 3 - Excess golden parachute payments",
        "Box 4 - Federal income tax withheld",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

# Exact 64-column IRS IRIS Taxpayer Portal Form 1099-MISC CSV headers (Cols A..BL)
IRIS_PORTAL_1099MISC_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_PAYER_HEADERS
    + IRIS_PORTAL_RECIPIENT_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "FATCA Filing Requirements",
        "2nd TIN Notice",
        "Box 1 - Rents",
        "Box 2 - Royalties",
        "Box 3 - Other income",
        "Box 4 - Federal income tax withheld",
        "Box 5 - Fishing boat proceeds",
        "Box 6 - Medical and health care payments",
        "Box 7 - Direct sales of $5,000 or more of consumer products to a recipient for resale",
        "Box 8 - Substitute payments in lieu of dividends or interest",
        "Box 9 - Crop insurance proceeds",
        "Box 10 - Gross proceeds paid to an attorney",
        "Box 11 - Fish purchased for resale",
        "Box 12 - Section 409A deferrals",
        "Box 15 - Nonqualified deferred compensation",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

# Exact 66-column IRS IRIS Taxpayer Portal Form 1099-INT CSV headers (Cols A..BN)
IRIS_PORTAL_1099INT_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_PAYER_HEADERS
    + IRIS_PORTAL_RECIPIENT_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "FATCA Filing Requirements",
        "2nd TIN Notice",
        "Payer\u2019s RTN",
        "Box 1 - Interest Income",
        "Box 2 - Early withdrawal penalty",
        "Box 3 - Interest on U.S. Savings Bonds and Treasury obligations",
        "Box 4 - Federal income tax withheld",
        "Box 5 - Investment expenses",
        "Box 6 - Foreign tax paid",
        "Box 7 - Foreign country or U.S. territory",
        "Box 8 - Tax-exempt interest",
        "Box 9 - Specified private activity bond interest",
        "Box 10 - Market discount",
        "Box 11 - Bond premium",
        "Box 12 - Bond premium on Treasury obligations",
        "Box 13 - Bond premium on tax-exempt bond",
        "Box 14 - Tax-exempt and tax credit bond CUSIP no.",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

# Exact 69-column IRS IRIS Taxpayer Portal Form 1099-DIV CSV headers (Cols A..BQ)
IRIS_PORTAL_1099DIV_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_PAYER_HEADERS
    + IRIS_PORTAL_RECIPIENT_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "FATCA Filing Requirements",
        "2nd TIN Notice",
        "Box 1a - Total ordinary dividends",
        "Box 1b - Qualified dividends",
        "Box 2a - Total capital gain distribution",
        "Box 2b - Unrecap. Sec. 1250 gain",
        "Box 2c - Section 1202 gain",
        "Box 2d - Collectibles (28%) gain",
        "Box 2e - Section 897 ordinary dividends",
        "Box 2f - Section 897 capital gain",
        "Box 3 - Nondividend distributions",
        "Box 4 - Federal income tax withheld",
        "Box 5 - Section 199A dividends",
        "Box 6 - Investment expenses",
        "Box 7 - Foreign tax paid",
        "Box 8 - Foreign country or U.S. possession",
        "Box 9 - Cash liquidation distributions",
        "Box 10 - Noncash liquidation distributions",
        "Box 12 - Exempt-interest dividends",
        "Box 13 - Specified private activity bond interest dividends",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

# Exact 67-column IRS IRIS Taxpayer Portal Form 1099-R CSV headers (Cols A..BO)
IRIS_PORTAL_1099R_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_PAYER_HEADERS
    + IRIS_PORTAL_RECIPIENT_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "FATCA Filing Requirements",
        "Box 1 - Gross distribution",
        "Box 2a - Taxable amount",
        "Box 2b - Taxable amount not determined",
        "Box 2b - Total distribution",
        "Box 3 - Capital gain (included in box 2a)",
        "Box 4 - Federal income tax withheld",
        "Box 5 - Employee contributions/Designated Roth contributions or insurance premiums",
        "Box 6 - Net unrealized appreciation in employer's securities",
        "Box 7 - Distribution code(s)",
        "IRA/SEP/SIMPLE",
        "Box 8 - Other/Amount",
        "Box 8 - Other/Percentage",
        "Box 9a - Your percentage of total distribution",
        "Box 9b - Total employee contributions",
        "Box 10 - Amount allocable to IRR within 5 years",
        "Box 11 - 1st year of designated Roth contributions",
        "Box 13 - Date of Payment",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

# Exact 72-column IRS IRIS Taxpayer Portal Form 1099-K CSV headers (Cols A..BT)
IRIS_PORTAL_1099K_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_1099K_FILER_HEADERS
    + IRIS_PORTAL_1099K_PAYEE_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "2nd TIN Notice",
        "Check to indicate if FILER is a (an)",
        "Check to indicate transactions reported are",
        "Payment Settlement Entity (PSE) Name Line 1",
        "Domestic or International Payment Settlement Entity (PSE) Phone Number",
        "Payment Settlement Entity (PSE) Phone Number International Number",
        "Box 1a - Gross amount of payment card/third party network transactions",
        "Box 1b - Card Not Present transactions",
        "Box 2 - Merchant category code",
        "Box 3 - Number of payment transactions",
        "Box 4 - Federal income tax withheld",
        "Box 5a - January",
        "Box 5b - February",
        "Box 5c - March",
        "Box 5d - April",
        "Box 5e - May",
        "Box 5f - June",
        "Box 5g - July",
        "Box 5h - August",
        "Box 5i - September",
        "Box 5j - October",
        "Box 5k - November",
        "Box 5l - December",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

# Exact 59-column IRS IRIS Taxpayer Portal Form 1099-B CSV headers (Cols A..BG)
# Verified verbatim against irs.gov/pub/irs-efile/ty2025-template-formatting-guidelines.zip
# (Col AP = Box 4 - Federal income tax withheld; Col BG = State 2 - Special Data Entries)
IRIS_PORTAL_1099B_HEADERS: tuple[str, ...] = (
    IRIS_PORTAL_PAYER_HEADERS
    + IRIS_PORTAL_RECIPIENT_HEADERS
    + (
        "Office Code",
        "Form Account Number",
        "FATCA Filing Requirements",
        "2nd TIN Notice",
        "1099-B Form Type",
        "CUSIP Number",
        "Box 1a - Description of property",
        "Box 4 - Federal income tax withheld",
        "Box 8 - Profit or (loss) realized in 2025 on closed contracts",
        "Box 9 - Unrealized profit or (loss) on open contracts\u201412/31/2024",
        "Box 10 - Unrealized profit or (loss) on open contracts\u201412/31/2025",
        "Box 11 - Aggregate profit or (loss) on contracts",
    )
    + IRIS_PORTAL_STATE_HEADERS
)

IRIS_PORTAL_TEMPLATE_HEADERS: dict[str, tuple[str, ...]] = {
    "1099-NEC": IRIS_PORTAL_1099NEC_HEADERS,
    "1099-MISC": IRIS_PORTAL_1099MISC_HEADERS,
    "1099-INT": IRIS_PORTAL_1099INT_HEADERS,
    "1099-DIV": IRIS_PORTAL_1099DIV_HEADERS,
    "1099-R": IRIS_PORTAL_1099R_HEADERS,
    "1099-K": IRIS_PORTAL_1099K_HEADERS,
    "1099-B": IRIS_PORTAL_1099B_HEADERS,
}

# Legacy summary CSV header columns (kept strictly for --legacy-summary-csv backward compatibility)
IRIS_CSV_BASE_HEADERS: tuple[str, ...] = (
    "Tax Year",
    "Form Type",
    "Corrected",
    "Payer TIN Type",
    "Payer TIN",
    "Payer Business or Entity Name Line 1",
    "Payer Business or Entity Name Line 2",
    "Payer First Name",
    "Payer Middle Name",
    "Payer Last Name",
    "Payer Suffix",
    "Payer Address",
    "Payer City",
    "Payer State",
    "Payer ZIP Code",
    "Payer Phone",
    "Recipient TIN Type",
    "Recipient TIN",
    "Recipient Name Control",
    "Recipient Business or Entity Name Line 1",
    "Recipient Business or Entity Name Line 2",
    "Recipient First Name",
    "Recipient Middle Name",
    "Recipient Last Name",
    "Recipient Suffix",
    "Foreign Country Indicator",
    "Recipient Address",
    "Recipient City",
    "Recipient State",
    "Recipient ZIP Code",
    "Account Number",
)

IRIS_CSV_EXTRA_HEADERS_DEFAULT: tuple[str, ...] = (
    "Direct Sales Indicator",
    "Second TIN Notice",
    "FATCA Filing Requirement",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code",
)

IRIS_CSV_EXTRA_HEADERS_1099R: tuple[str, ...] = (
    "Box 7 Distribution Code",
    "Box 2b Taxable Amount Not Determined",
    "Box 7 IRA/SEP/SIMPLE",
    "Box 2b Total Distribution",
    "Second TIN Notice",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code",
)

IRIS_CSV_EXTRA_HEADERS_1099K: tuple[str, ...] = (
    "Filer Type Indicator",
    "Payment Type Indicator",
    "Second TIN Notice",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code",
)

IRIS_CSV_EXTRA_HEADERS_MIXED_1099R: tuple[str, ...] = (
    "Direct Sales Indicator",
    "FATCA Filing Requirement",
    "Box 7 Distribution Code",
    "Box 2b Taxable Amount Not Determined",
    "Box 7 IRA/SEP/SIMPLE",
    "Box 2b Total Distribution",
    "Second TIN Notice",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code",
)


def _select_box_columns(
    payer_groups: Iterable[PayerGroup],
    *,
    legacy: bool = False,
) -> list[tuple[str, str]]:
    """Determine ordered (amount_code, csv_column_header) pairs for CSV export."""
    form_types = []
    for g in payer_groups:
        if g.payer.form_type not in form_types:
            form_types.append(g.payer.form_type)

    if len(form_types) == 1 and form_types[0] in FORM_BOX_DEFINITIONS:
        if legacy:
            ldefs = LEGACY_FORM_BOX_DEFINITIONS[form_types[0]]
            return [(code, hdr) for code, hdr in ldefs.items()]
        defs = FORM_BOX_DEFINITIONS[form_types[0]]
        return [(code, header) for code, (header, _label) in defs.items()]

    seen_codes: list[str] = []
    for g in payer_groups:
        defs = FORM_BOX_DEFINITIONS.get(g.payer.form_type, {})
        for code in defs:
            if code not in seen_codes:
                seen_codes.append(code)
    if not seen_codes:
        seen_codes = ["1", "4"]
    return [(code, f"Payment Amount Code {code}") for code in seen_codes]


def select_iris_extra_headers(form_types: Iterable[str]) -> tuple[str, ...]:
    """Select trailing indicator headers for legacy summary CSV exports."""
    ft_set = {ft for ft in form_types if ft}
    if ft_set == {"1099-R"}:
        return IRIS_CSV_EXTRA_HEADERS_1099R
    if ft_set == {"1099-K"}:
        return IRIS_CSV_EXTRA_HEADERS_1099K
    has_r = "1099-R" in ft_set
    has_k = "1099-K" in ft_set
    if not has_r and not has_k:
        return IRIS_CSV_EXTRA_HEADERS_DEFAULT
    cols: list[str] = ["Direct Sales Indicator", "FATCA Filing Requirement"]
    if has_r:
        cols.extend(
            [
                "Box 7 Distribution Code",
                "Box 2b Taxable Amount Not Determined",
                "Box 7 IRA/SEP/SIMPLE",
                "Box 2b Total Distribution",
            ]
        )
    if has_k:
        cols.extend(["Filer Type Indicator", "Payment Type Indicator"])
    cols.extend(
        [
            "Second TIN Notice",
            "State Income Tax Withheld",
            "Local Income Tax Withheld",
            "Combined Fed State Code",
        ]
    )
    return tuple(cols)


def get_iris_portal_headers(
    form_types: Iterable[str],
    *,
    allow_diagnostic_mixed: bool = False,
) -> tuple[str, ...]:
    """Return exact official IRS Pub. 5717 IRIS Taxpayer Portal CSV headers for a single form type.

    IRS IRIS Taxpayer Portal strictly requires one CSV template per form type. Mixed-form inputs
    (e.g., 1099-NEC + 1099-MISC) raise ``ValueError`` by default so callers route them through
    per-form Portal Batch exports (``render_iris_portal_batches`` / ``--iris-batches`` / Portal ZIP).
    Pass ``allow_diagnostic_mixed=True`` ONLY for explicitly labeled non-portal diagnostic CSVs.
    """
    unique: list[str] = []
    for ft in form_types:
        if ft and ft not in unique:
            unique.append(ft)
    if len(unique) == 1 and unique[0] in IRIS_PORTAL_TEMPLATE_HEADERS:
        return IRIS_PORTAL_TEMPLATE_HEADERS[unique[0]]

    if not allow_diagnostic_mixed:
        if len(unique) > 1:
            raise ValueError(
                f"Mixed form types ({', '.join(unique)}) cannot be exported as a single IRS IRIS Taxpayer Portal CSV. "
                f"Use per-form Portal Batches (--iris-batches / render_iris_portal_batches / Portal Batch ZIP) to emit "
                f"separate official per-form CSVs, or use csv_format='diagnostic'/'legacy' for a non-portal summary."
            )
        bad = unique[0] if unique else "<none>"
        raise ValueError(
            f"Form type {bad!r} has no verified IRS IRIS Taxpayer Portal CSV template. "
            f"Supported forms: {', '.join(IRIS_PORTAL_TEMPLATE_HEADERS.keys())}."
        )

    # Non-portal diagnostic multi-form summary headers (NEVER for direct IRS IRIS Portal upload)
    seen_codes: list[str] = []
    for ft in unique:
        for code in FORM_BOX_DEFINITIONS.get(ft, {}):
            if code not in seen_codes:
                seen_codes.append(code)
    if not seen_codes:
        seen_codes = ["1", "4"]

    middle: list[str] = [
        "Office Code",
        "Form Account Number",
        "FATCA Filing Requirements",
        "2nd TIN Notice",
        "Direct Sales Indicator",
    ]
    middle.extend(f"Payment Amount Code {code}" for code in seen_codes)
    if "1099-R" in unique:
        middle.extend(
            [
                "Box 7 - Distribution code(s)",
                "Box 2b - Taxable amount not determined",
                "IRA/SEP/SIMPLE",
                "Box 2b - Total distribution",
            ]
        )
    if "1099-K" in unique:
        middle.extend(
            [
                "Check to indicate if FILER is a (an)",
                "Check to indicate transactions reported are",
                "Box 2 - Merchant category code",
                "Box 3 - Number of payment transactions",
            ]
        )
    return IRIS_PORTAL_PAYER_HEADERS + IRIS_PORTAL_RECIPIENT_HEADERS + tuple(middle) + IRIS_PORTAL_STATE_HEADERS


def _format_fire_yyyymmdd_to_iris_date(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[4:6]}/{s[6:8]}/{s[0:4]}"
    return s


def _map_1099k_filer_type_to_iris(code: str) -> str:
    c = (code or "").strip().upper()
    if c == "1":
        return "P"
    if c == "2":
        return "E"
    return c


def _map_1099k_payment_type_to_iris(code: str) -> str:
    c = (code or "").strip().upper()
    if c == "1":
        return "P"
    if c == "2":
        return "T"
    return c


def _infer_1099b_form_type(payee: PayeeRecord) -> str:
    if any(payee.amounts_cents.get(c, 0) != 0 for c in ("9", "A", "B", "C")):
        return "R"
    if payee.amounts_cents.get("7", 0) != 0 and payee.amounts_cents.get("2", 0) == 0:
        return "B"
    return "S"


def _resolve_cfsf_and_state1(payee: PayeeRecord) -> tuple[str, str]:
    """Resolve official IRIS CF/SF 2-letter state list and State 1 2-letter abbreviation."""
    cfs_code = (payee.combined_fed_state_code or "").strip()
    cfs_state = CFSF_CODE_TO_STATE.get(cfs_code, "")
    has_state_data = bool(
        payee.state_tax_withheld_cents
        or payee.local_tax_withheld_cents
        or cfs_state
    )
    if not has_state_data:
        return cfs_state, ""
    if cfs_state:
        return cfs_state, cfs_state
    if not payee.foreign_country_indicator.strip():
        st = (payee.payee_state or "").strip().upper()
        if len(st) == 2 and st.isalpha():
            return "", st
    return "", ""


def build_iris_portal_csv_row(
    payer: PayerRecord,
    payee: PayeeRecord,
    headers: Iterable[str],
    *,
    mask_tins: bool = False,
    default_tax_year: str = "2026",
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str = "first_last",
) -> tuple[list[str], int]:
    """Build one exact official IRS Pub. 5717 IRIS Taxpayer Portal CSV row.

    Returns ``(row_values, row_box_sum_cents)``.
    """
    payer_fields = format_payer_iris_fields(
        payer,
        mask_tins=mask_tins,
        hyphenate_tin=True,
        payer_tin_type=payer_tin_type,
        individual_name_order=individual_name_order,
    )
    rec_fields = format_recipient_iris_fields(
        payee,
        mask_tins=mask_tins,
        hyphenate_tin=True,
        individual_name_order=individual_name_order,
    )
    ft = payer.form_type
    tax_year = payee.payment_year or payer.payment_year or default_tax_year
    payer_is_foreign = bool(payer.foreign_entity_indicator.strip())
    rec_is_foreign = bool(payee.foreign_country_indicator.strip())
    payer_country = "" if payer_is_foreign else "US"
    rec_country = "" if rec_is_foreign else "US"
    payer_phone_clean = payer.payer_phone.strip()
    payer_phone_type = ("I" if payer_is_foreign else "D") if payer_phone_clean else ""

    cfsf_states, state1 = _resolve_cfsf_and_state1(payee)
    state1_tax = format_cents(payee.state_tax_withheld_cents) if payee.state_tax_withheld_cents else ""
    local1_tax = format_cents(payee.local_tax_withheld_cents) if payee.local_tax_withheld_cents else ""

    # Compute exact form box sum in cents across active Pub. 1220 definitions for this form
    defs = FORM_BOX_DEFINITIONS.get(ft, {})
    row_box_cents = 0
    box_values_by_header: dict[str, str] = {}
    box_values_by_code: dict[str, str] = {}
    for code, (hdr, _lbl) in defs.items():
        val_cents = payee.amounts_cents.get(code, 0)
        if val_cents != 0:
            row_box_cents += val_cents
            formatted = format_cents(val_cents)
            box_values_by_header[hdr] = formatted
            box_values_by_code[code] = formatted
        else:
            box_values_by_header[hdr] = ""
            box_values_by_code[code] = ""

    is_r = ft == "1099-R"
    is_k = ft == "1099-K"
    is_b = ft == "1099-B"

    values: dict[str, str] = {
        "Form Type": ft,
        "Tax Year": tax_year,
        # Payer (standard forms)
        "Payer TIN Type": payer_fields["tin_type"],
        "Payer Taxpayer ID Number": payer_fields["tin"],
        "Payer Name Type": payer_fields["name_type"],
        "Payer Business or Entity Name Line 1": payer_fields["business_name_1"],
        "Payer Business or Entity Name Line 2": payer_fields["business_name_2"],
        "Payer First Name": payer_fields["first_name"],
        "Payer Middle Name": payer_fields["middle_name"],
        "Payer Last Name (Surname)": payer_fields["last_name"],
        "Payer Suffix": payer_fields["suffix"],
        "Payer Country": payer_country,
        "Payer Address Line 1": payer.payer_address,
        "Payer Address Line 2": "",
        "Payer City/Town": payer.payer_city,
        "Payer State/Province/Territory": payer.payer_state,
        "Payer ZIP/Postal Code": payer.payer_zip,
        "Payer Phone Type": payer_phone_type,
        "Payer Phone": payer_phone_clean,
        # Filer (1099-K)
        "Filer TIN Type": payer_fields["tin_type"],
        "Filer Taxpayer ID Number": payer_fields["tin"],
        "Filer Name Type": payer_fields["name_type"],
        "Filer Business or Entity Name Line 1": payer_fields["business_name_1"],
        "Filer Business or Entity Name Line 2": payer_fields["business_name_2"],
        "Filer First Name": payer_fields["first_name"],
        "Filer Middle Name": payer_fields["middle_name"],
        "Filer Last Name (Surname)": payer_fields["last_name"],
        "Filer Suffix": payer_fields["suffix"],
        "Filer Country": payer_country,
        "Filer Address Line 1": payer.payer_address,
        "Filer Address Line 2": "",
        "Filer City/Town": payer.payer_city,
        "Filer State/Province/Territory": payer.payer_state,
        "Filer ZIP/Postal Code": payer.payer_zip,
        "Filer Phone Type": payer_phone_type,
        "Filer Phone": payer_phone_clean,
        # Recipient (standard forms)
        "Recipient TIN Type": rec_fields["tin_type"],
        "Recipient Taxpayer ID Number": rec_fields["tin"],
        "Recipient Name Type": rec_fields["name_type"],
        "Recipient Business or Entity Name Line 1": rec_fields["business_name_1"],
        "Recipient Business or Entity Name Line 2": rec_fields["business_name_2"],
        "Recipient First Name": rec_fields["first_name"],
        "Recipient Middle Name": rec_fields["middle_name"],
        "Recipient Last Name (Surname)": rec_fields["last_name"],
        "Recipient Suffix": rec_fields["suffix"],
        "Recipient Country": rec_country,
        "Recipient Address Line 1": payee.payee_address,
        "Recipient Address Line 2": "",
        "Recipient City/Town": payee.payee_city,
        "Recipient State/Province/Territory": payee.payee_state,
        "Recipient ZIP/Postal Code": payee.payee_zip,
        # Payee (1099-K)
        "Payee TIN Type": rec_fields["tin_type"],
        "Payee Taxpayer ID Number": rec_fields["tin"],
        "Payee Name Type": rec_fields["name_type"],
        "Payee Business or Entity Name Line 1": rec_fields["business_name_1"],
        "Payee Business or Entity Name Line 2": rec_fields["business_name_2"],
        "Payee First Name": rec_fields["first_name"],
        "Payee Middle Name": rec_fields["middle_name"],
        "Payee Last Name (Surname)": rec_fields["last_name"],
        "Payee Suffix": rec_fields["suffix"],
        "Payee Country": rec_country,
        "Payee Address Line 1": payee.payee_address,
        "Payee Address Line 2": "",
        "Payee City/Town": payee.payee_city,
        "Payee State/Province/Territory": payee.payee_state,
        "Payee ZIP/Postal Code": payee.payee_zip,
        # Shared metadata & checkboxes
        "Office Code": payee.office_code,
        "Form Account Number": payee.account_number,
        "2nd TIN Notice": "Y" if payee.second_tin_notice == "2" else "N",
        "FATCA Filing Requirements": "Y" if (not is_r and not is_k and payee.fatca_indicator == "1") else "N",
        "Direct Sales Indicator": "Y" if (ft in {"1099-NEC", "1099-MISC"} and payee.direct_sales_indicator == "1") else "N",
        # 1099-NEC Box 2 Direct Sales checkbox
        "Box 2 - Payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale": (
            "Y" if (ft == "1099-NEC" and payee.direct_sales_indicator == "1") else "N"
        ),
        # 1099-MISC Box 7 Direct Sales checkbox
        "Box 7 - Direct sales of $5,000 or more of consumer products to a recipient for resale": (
            "Y" if (ft == "1099-MISC" and payee.direct_sales_indicator == "1") else "N"
        ),
        # 1099-R indicators
        "Box 2b - Taxable amount not determined": "Y" if (is_r and payee.taxable_amount_not_determined == "1") else "N",
        "Box 2b - Total distribution": "Y" if (is_r and payee.total_distribution_indicator == "1") else "N",
        "Box 7 - Distribution code(s)": payee.distribution_code if is_r else "",
        "IRA/SEP/SIMPLE": "Y" if (is_r and payee.ira_sep_simple_indicator == "1") else "N",
        # 1099-K indicators & nonmonetary fields
        "Check to indicate if FILER is a (an)": _map_1099k_filer_type_to_iris(payee.filer_type_indicator) if is_k else "",
        "Check to indicate transactions reported are": _map_1099k_payment_type_to_iris(payee.payment_type_indicator) if is_k else "",
        "Payment Settlement Entity (PSE) Name Line 1": (payee.pse_name[:35] if is_k else ""),
        "Domestic or International Payment Settlement Entity (PSE) Phone Number": (
            ("I" if payer_is_foreign else "D") if (is_k and payee.pse_phone) else ""
        ),
        "Payment Settlement Entity (PSE) Phone Number International Number": payee.pse_phone if is_k else "",
        "Box 2 - Merchant category code": payee.merchant_category_code if is_k else "",
        "Box 3 - Number of payment transactions": payee.number_of_payment_transactions if is_k else "",
        # 1099-B nonmonetary fields
        "1099-B Form Type": _infer_1099b_form_type(payee) if is_b else "",
        "CUSIP Number": payee.cusip_number[:9] if is_b else "",
        "Box 1a - Description of property": payee.property_description if is_b else "",
        "Box 1b - Date acquired": _format_fire_yyyymmdd_to_iris_date(payee.date_acquired) if is_b else "",
        "Box 1c - Date sold or disposed": _format_fire_yyyymmdd_to_iris_date(payee.date_sold_or_disposed) if is_b else "",
        # State & CF/SF columns
        "Combined Federal/State Filing (CF/SF) Check all states that apply.": cfsf_states,
        "State 1": state1,
        "State 1 - State Tax Withheld": state1_tax,
        "State 1 - State/Payer state number": "",
        "State 1 - State income": "",
        "State 1 - Local income tax withheld": local1_tax,
        "State 1 - Special Data Entries": "",
        "State 2": "",
        "State 2 - State Tax Withheld": "",
        "State 2 - State/Payer state number": "",
        "State 2 - State income": "",
        "State 2 - Local income tax withheld": "",
        "State 2 - Special Data Entries": "",
    }
    values.update(box_values_by_header)
    for code, formatted in box_values_by_code.items():
        values[f"Payment Amount Code {code}"] = formatted

    header_list = list(headers)
    row = [values.get(col, "") for col in header_list]
    return row, row_box_cents


def build_iris_csv_row(
    payer: PayerRecord,
    payee: PayeeRecord,
    box_columns: list[tuple[str, str]],
    *,
    mask_tins: bool = False,
    default_tax_year: str = "2026",
    include_1099r_cols: bool = False,
    include_1099k_cols: bool = False,
    include_mixed_1099r_cols: bool = False,
    extra_headers: Iterable[str] | None = None,
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str = "first_last",
) -> tuple[list[str], int]:
    """Build one legacy summary CSV row (--legacy-summary-csv) and return (row_values, row_box_sum_cents)."""
    payer_fields = format_payer_iris_fields(
        payer,
        mask_tins=mask_tins,
        hyphenate_tin=False,
        payer_tin_type=payer_tin_type,
        individual_name_order=individual_name_order,
    )
    rec_fields = format_recipient_iris_fields(
        payee,
        mask_tins=mask_tins,
        hyphenate_tin=False,
        individual_name_order=individual_name_order,
    )
    corr_code = payee.corrected_indicator.strip().upper()
    corrected_val = corr_code if corr_code in {"G", "C"} else "N"

    row: list[str] = [
        payee.payment_year or payer.payment_year or default_tax_year,
        payer.form_type,
        corrected_val,
        payer_fields["tin_type"],
        payer_fields["tin"],
        payer_fields["business_name_1"],
        payer_fields["business_name_2"],
        payer_fields["first_name"],
        payer_fields["middle_name"],
        payer_fields["last_name"],
        payer_fields["suffix"],
        payer.payer_address,
        payer.payer_city,
        payer.payer_state,
        payer.payer_zip,
        payer.payer_phone,
        rec_fields["tin_type"],
        rec_fields["tin"],
        payee.name_control,
        rec_fields["business_name_1"],
        rec_fields["business_name_2"],
        rec_fields["first_name"],
        rec_fields["middle_name"],
        rec_fields["last_name"],
        rec_fields["suffix"],
        payee.foreign_country_indicator,
        payee.payee_address,
        payee.payee_city,
        payee.payee_state,
        payee.payee_zip,
        payee.account_number,
    ]

    row_box_cents = 0
    for code, _hdr in box_columns:
        val_cents = payee.amounts_cents.get(code, 0)
        if val_cents != 0:
            row_box_cents += val_cents
            row.append(format_cents(val_cents))
        else:
            row.append("")

    is_1099r_row = payer.form_type == "1099-R"
    is_1099k_row = payer.form_type == "1099-K"

    if extra_headers is not None:
        resolved_extra = tuple(extra_headers)
    elif include_mixed_1099r_cols:
        resolved_extra = IRIS_CSV_EXTRA_HEADERS_MIXED_1099R
    elif include_1099r_cols:
        resolved_extra = IRIS_CSV_EXTRA_HEADERS_1099R
    elif include_1099k_cols:
        resolved_extra = IRIS_CSV_EXTRA_HEADERS_1099K
    else:
        resolved_extra = IRIS_CSV_EXTRA_HEADERS_DEFAULT

    extra_values: dict[str, str] = {
        "Direct Sales Indicator": "X" if (not is_1099r_row and not is_1099k_row and payee.direct_sales_indicator == "1") else "",
        "FATCA Filing Requirement": "X" if (not is_1099r_row and not is_1099k_row and payee.fatca_indicator == "1") else "",
        "Box 7 Distribution Code": payee.distribution_code if is_1099r_row else "",
        "Box 2b Taxable Amount Not Determined": "Y" if (is_1099r_row and payee.taxable_amount_not_determined == "1") else "",
        "Box 7 IRA/SEP/SIMPLE": "Y" if (is_1099r_row and payee.ira_sep_simple_indicator == "1") else "",
        "Box 2b Total Distribution": "Y" if (is_1099r_row and payee.total_distribution_indicator == "1") else "",
        "Filer Type Indicator": payee.filer_type_indicator if is_1099k_row else "",
        "Payment Type Indicator": payee.payment_type_indicator if is_1099k_row else "",
        "Second TIN Notice": "X" if payee.second_tin_notice == "2" else "",
        "State Income Tax Withheld": format_cents(payee.state_tax_withheld_cents) if payee.state_tax_withheld_cents else "",
        "Local Income Tax Withheld": format_cents(payee.local_tax_withheld_cents) if payee.local_tax_withheld_cents else "",
        "Combined Fed State Code": payee.combined_fed_state_code,
    }
    row.extend(extra_values.get(col, "") for col in resolved_extra)
    return row, row_box_cents


def render_corrected_quarantine_csv(
    records: FireParseResult | Iterable[tuple[PayerRecord, PayeeRecord]],
    *,
    mask_tins: bool = False,
    default_tax_year: str = "2026",
) -> tuple[str, int]:
    """Render quarantined Corrected ('G'/'C') B-records into a standalone CPA report CSV.

    IRS IRIS Taxpayer Portal strictly forbids uploading Corrected 1099s via CSV — they must
    be corrected in-portal using the original return's URID or submitted via IRS A2A XML.
    Preserves the exact Pub. 1220 correction indicator ('G' vs 'C').
    """
    pairs = records.all_payees if isinstance(records, FireParseResult) else list(records)
    corrected_pairs = [(p, b) for p, b in pairs if is_corrected_payee(b)]

    headers = [
        "Source Line",
        "Correction Code",
        "Action Required",
        "Form Type",
        "Tax Year",
        "Payer TIN Type",
        "Payer Taxpayer ID Number",
        "Payer Name",
        "Recipient TIN Type",
        "Recipient Taxpayer ID Number",
        "Recipient Name",
        "Form Account Number",
        "Recipient State/Province/Territory",
        "Recipient ZIP/Postal Code",
        "Primary Box Amount",
        "Federal Income Tax Withheld",
        "State Tax Withheld",
        "All Populated Boxes",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(headers)

    for payer, payee in corrected_pairs:
        pf = format_payer_iris_fields(payer, mask_tins=mask_tins, hyphenate_tin=True)
        rf = format_recipient_iris_fields(payee, mask_tins=mask_tins, hyphenate_tin=True)
        corr_code = payee.corrected_indicator.strip().upper()
        p_code, w_code = FORM_PRIMARY_WITHHOLDING_CODES.get(payer.form_type, ("1", "4"))
        p_amt = format_cents(payee.amounts_cents.get(p_code, 0)) if payee.amounts_cents.get(p_code, 0) else ""
        w_amt = format_cents(payee.amounts_cents.get(w_code, 0)) if payee.amounts_cents.get(w_code, 0) else ""
        st_amt = format_cents(payee.state_tax_withheld_cents) if payee.state_tax_withheld_cents else ""
        defs = FORM_BOX_DEFINITIONS.get(payer.form_type, {})
        populated = "; ".join(
            f"{defs.get(c, (f'Code {c}', f'Code {c}'))[1]}={format_cents(v)}"
            for c, v in payee.amounts_cents.items()
            if v != 0
        )
        row = [
            str(payee.line_number),
            corr_code,
            "QUARANTINED: IRS IRIS Portal forbids CSV corrections — correct in-portal via Original URID or IRS A2A XML",
            payer.form_type,
            payee.payment_year or payer.payment_year or default_tax_year,
            pf["tin_type"],
            pf["tin"],
            payer.payer_name_1,
            rf["tin_type"],
            rf["tin"],
            payee.payee_name_1,
            payee.account_number,
            payee.payee_state,
            payee.payee_zip,
            p_amt,
            w_amt,
            st_amt,
            populated,
        ]
        writer.writerow([sanitize_csv_cell(cell) for cell in row])

    return buf.getvalue(), len(corrected_pairs)


def render_iris_csv(
    result: FireParseResult,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
    csv_format: str = "iris",
    exclude_corrected: bool = False,
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    strict_ambiguity: bool = False,
    confirm_inferred_fields: bool = False,
) -> tuple[str, int]:
    """Render an IRS IRIS Taxpayer Portal (Pub. 5717) CSV string in memory.

    - ``csv_format="iris"`` (DEFAULT): exact official IRS IRIS Taxpayer Portal CSV template
      (54 columns for Form 1099-NEC, 64 for 1099-MISC, 66 for 1099-INT, 69 for 1099-DIV,
      67 for 1099-R, 72 for 1099-K, 59 for TY2025 1099-B) with hyphenated TINs and leading zeros
      preserved. Rejects mixed-form inputs (use per-form Portal Batches instead).
    - ``csv_format="diagnostic"``: explicitly non-portal combined diagnostic CSV (allows mixed forms).
    - ``csv_format="legacy"``: compact legacy summary CSV layout (--legacy-summary-csv).
    - ``exclude_corrected=True``: excludes 'G'/'C' corrected records from the portal CSV upload batch.
    - ``strict_ambiguity=True``: refuses to emit guessed payer TIN type or comma-free individual name
      splits until explicit overrides or ``confirm_inferred_fields=True`` are supplied.

    Returns ``(csv_text, exported_payee_count)``.
    """
    if csv_format not in {"iris", "legacy", "diagnostic"}:
        raise ValueError(f"Unsupported csv_format: {csv_format!r}. Expected 'iris', 'diagnostic', or 'legacy'.")

    if strict_ambiguity:
        unresolved = detect_field_ambiguities(
            result.payer_groups,
            payer_tin_type=payer_tin_type,
            individual_name_order=individual_name_order,
            confirm_inferred_fields=confirm_inferred_fields,
        )
        if unresolved:
            first = unresolved[0]
            raise ValueError(
                f"Strict portal export held due to {len(unresolved)} unresolved field ambiguity issue(s). "
                f"First: {first['message']}"
            )

    eff_name_order = individual_name_order or "first_last"

    pairs = result.all_payees
    if exclude_corrected:
        pairs = [(p, b) for p, b in pairs if not is_corrected_payee(b)]

    if csv_format == "legacy":
        box_columns = _select_box_columns(result.payer_groups, legacy=True)
        form_types = {g.payer.form_type for g in result.payer_groups}
        extra_headers = select_iris_extra_headers(form_types)
        headers = list(IRIS_CSV_BASE_HEADERS) + [hdr for _code, hdr in box_columns] + list(extra_headers)

        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(headers)

        exported = 0
        for payer, payee in pairs:
            if max_payees is not None and exported >= max_payees:
                break
            row, _ = build_iris_csv_row(
                payer,
                payee,
                box_columns,
                mask_tins=mask_tins,
                extra_headers=extra_headers,
                payer_tin_type=payer_tin_type,
                individual_name_order=eff_name_order,
            )
            writer.writerow([sanitize_csv_cell(cell) for cell in row])
            exported += 1
        return buf.getvalue(), exported

    # Official IRS Pub. 5717 IRIS Taxpayer Portal CSV (strictly single-form) or explicit diagnostic CSV
    form_types_ordered: list[str] = []
    source_groups_for_forms = [p for p, _b in pairs] if pairs else [g.payer for g in result.payer_groups]
    for p in source_groups_for_forms:
        if p.form_type not in form_types_ordered:
            form_types_ordered.append(p.form_type)
    portal_headers = get_iris_portal_headers(
        form_types_ordered or ["1099-NEC"],
        allow_diagnostic_mixed=(csv_format == "diagnostic"),
    )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(list(portal_headers))

    exported = 0
    for payer, payee in pairs:
        if max_payees is not None and exported >= max_payees:
            break
        row, _ = build_iris_portal_csv_row(
            payer,
            payee,
            portal_headers,
            mask_tins=mask_tins,
            payer_tin_type=payer_tin_type,
            individual_name_order=eff_name_order,
        )
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
        exported += 1

    return buf.getvalue(), exported


def write_iris_csv(
    result: FireParseResult,
    output_path: str | Path,
    *,
    max_payees: int | None = None,
    mask_tins: bool = False,
    csv_format: str = "iris",
    exclude_corrected: bool = False,
    quarantine_output_path: str | Path | None = None,
    payer_tin_type: str | dict[str, str] | None = None,
    individual_name_order: str | None = None,
    strict_ambiguity: bool = False,
    confirm_inferred_fields: bool = False,
) -> int:
    """Write IRS IRIS CSV directly to output_path without creating intermediate temp files.

    When ``exclude_corrected=True`` and corrected ('G'/'C') records exist, optionally writes
    the quarantined records report to ``quarantine_output_path``.
    """
    csv_text, exported = render_iris_csv(
        result,
        max_payees=max_payees,
        mask_tins=mask_tins,
        csv_format=csv_format,
        exclude_corrected=exclude_corrected,
        payer_tin_type=payer_tin_type,
        individual_name_order=individual_name_order,
        strict_ambiguity=strict_ambiguity,
        confirm_inferred_fields=confirm_inferred_fields,
    )
    Path(output_path).write_text(csv_text, encoding="utf-8", newline="")
    if exclude_corrected and quarantine_output_path is not None:
        q_csv, q_count = render_corrected_quarantine_csv(result, mask_tins=mask_tins)
        if q_count > 0:
            Path(quarantine_output_path).write_text(q_csv, encoding="utf-8", newline="")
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
