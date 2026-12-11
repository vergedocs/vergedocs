"""Automated verification suite for the IRS Pub. 1220 FIRE 2026 Synthetic Test Generator.

Validates every generated form against VergeDocs' strict FIRE parser
(`tools/1099-converter/fire_parser.py`) and IRS IRIS Pre-Flight validator
(`tools/1099-converter/preflight.py`).

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLE_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXAMPLE_DIR.parents[1]
CONVERTER_DIR = REPO_ROOT / "tools" / "1099-converter"

for p in (str(EXAMPLE_DIR), str(CONVERTER_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import fire_parser  # noqa: E402
import generate_fire_2026 as gen  # noqa: E402
import preflight  # noqa: E402


@pytest.mark.parametrize("form_type", gen.ALL_FORMS)
def test_every_form_parses_and_passes_preflight_cleanly(form_type: str) -> None:
    """Every one of the 7 1099 forms must parse with 0 errors and pass IRIS preflight."""
    raw = gen.generate_fire_text(forms=[form_type], payees_per_payer=6, tax_year="2026", include_cfs=True)
    lines = raw.splitlines()
    assert len(lines) >= 9  # T + A + 6B + C + >=1K + F
    assert all(len(line) == 750 for line in lines)

    parsed = fire_parser.parse_fire_text(raw, source_name=f"{form_type}.fire", strict_tin=True)
    assert parsed.errors == [], f"{form_type} parser errors: {[e.to_dict() for e in parsed.errors]}"
    assert parsed.tie_out_passed is True
    assert len(parsed.payer_groups) == 1
    assert parsed.payer_groups[0].payer.form_type == form_type
    assert parsed.total_payees == 6

    report = preflight.run_preflight_checks(parsed, target_tax_year="2026")
    assert report.errors == [], f"{form_type} preflight errors: {[e.to_dict() for e in report.errors]}"
    assert report.ready_to_file is True

    # Ensure IRIS CSV rendering succeeds for every form
    csv_text, exported = fire_parser.render_iris_csv(parsed)
    assert exported == 6
    assert form_type in csv_text


def test_exact_per_form_fatca_positions_verified() -> None:
    """Verify exact Pub. 1220 B-record FATCA byte offsets for MISC/DIV/INT/B."""
    expected_positions = {
        "1099-MISC": 548,
        "1099-DIV": 587,
        "1099-INT": 600,
        "1099-B": 619,
    }
    for form_type, expected_pos in expected_positions.items():
        raw = gen.generate_fire_text(forms=[form_type], payees_per_payer=4, include_cfs=False)
        b_lines = [ln for ln in raw.splitlines() if ln.startswith("B")]
        assert b_lines[0][expected_pos - 1] == "1", f"{form_type} missing FATCA '1' at 1-based pos {expected_pos}"

        parsed = fire_parser.parse_fire_text(raw, strict_tin=True)
        assert parsed.errors == []
        assert parsed.payer_groups[0].payees[0].fatca_indicator == "1"


def test_1099b_signed_negative_losses_with_positive_code4_withholding() -> None:
    """1099-B must include signed negative losses with strictly positive Code '4' withholding."""
    raw = gen.generate_fire_text(forms=["1099-B"], payees_per_payer=6, include_cfs=True)
    parsed = fire_parser.parse_fire_text(raw, strict_tin=True)
    assert parsed.errors == []
    assert parsed.tie_out_passed is True

    payees = parsed.payer_groups[0].payees
    assert any(p.amounts_cents["9"] < 0 for p in payees), "Expected signed negative 1099-B Box 8 loss"
    assert any(p.amounts_cents["C"] < 0 for p in payees), "Expected signed negative 1099-B Box 11 aggregate loss"
    assert all(p.amounts_cents["4"] >= 0 for p in payees), "Code 4 Federal Withholding must never be negative"
    assert any(p.amounts_cents["4"] > 0 for p in payees), "Expected positive Code 4 Federal Withholding"

    report = preflight.run_preflight_checks(parsed, target_tax_year="2026")
    assert report.ready_to_file is True
    assert report.errors == []


def test_1099k_filer_and_payment_indicators_at_pos_547_548() -> None:
    """1099-K must populate Pub. 1220 pos 547 Filer Type and pos 548 Payment Type indicators."""
    raw = gen.generate_fire_text(forms=["1099-K"], payees_per_payer=6, include_cfs=True)
    b_lines = [ln for ln in raw.splitlines() if ln.startswith("B")]
    assert {ln[546] for ln in b_lines} == {"1", "2"}
    assert {ln[547] for ln in b_lines} == {"1", "2"}

    parsed = fire_parser.parse_fire_text(raw, strict_tin=True)
    assert parsed.errors == []
    payees = parsed.payer_groups[0].payees
    assert {p.filer_type_indicator for p in payees} == {"1", "2"}
    assert {p.payment_type_indicator for p in payees} == {"1", "2"}


def test_1099r_distribution_flags_and_box9b_code9() -> None:
    """1099-R must populate pos 545-549 distribution indicators and Code 9 Box 9b."""
    raw = gen.generate_fire_text(forms=["1099-R"], payees_per_payer=4, include_cfs=False)
    parsed = fire_parser.parse_fire_text(raw, strict_tin=True)
    assert parsed.errors == []
    payees = parsed.payer_groups[0].payees
    assert all(p.distribution_code == "7" for p in payees)
    assert any(p.amounts_cents["9"] > 0 for p in payees)
    assert any(p.ira_sep_simple_indicator == "1" for p in payees)
    assert any(p.total_distribution_indicator == "1" for p in payees)


def test_all_forms_multi_payer_and_synthetic_tin_safety() -> None:
    """All 7 forms + --multi-payer must tie out cleanly and use strictly 000/666/900-free synthetic TINs."""
    raw = gen.generate_fire_text(forms=list(gen.ALL_FORMS), payees_per_payer=4, multi_payer=True, include_cfs=True)
    parsed = fire_parser.parse_fire_text(raw, strict_tin=True)
    assert parsed.errors == []
    assert parsed.tie_out_passed is True
    assert len(parsed.payer_groups) == 8  # 7 forms + 1 extra payer
    assert parsed.total_payees == 32

    report = preflight.run_preflight_checks(parsed, target_tax_year="2026")
    assert report.ready_to_file is True
    assert report.errors == []

    # Verify all generated TINs avoid 000/666/900-999 SSN prefixes and use valid synthetic prefixes
    for grp in parsed.payer_groups:
        assert grp.payer.payer_tin[:2] in fire_parser.VALID_EIN_PREFIXES
        for payee in grp.payees:
            if payee.tin_type == "2":
                area = int(payee.payee_tin[:3])
                assert area == 555
                assert area not in (0, 666) and area < 900
            else:
                assert payee.payee_tin[:2] in fire_parser.VALID_EIN_PREFIXES


def test_continuous_750_byte_stream_and_cli_execution(tmp_path: Path) -> None:
    """Verify continuous un-delimited 750-byte stream and CLI invocation."""
    stream = gen.generate_fire_text(forms=["1099-NEC", "1099-B"], payees_per_payer=3, line_ending="none")
    assert "\n" not in stream and "\r" not in stream
    assert len(stream) % 750 == 0
    parsed_stream = fire_parser.parse_fire_text(stream, strict_tin=True)
    assert parsed_stream.errors == []
    assert parsed_stream.tie_out_passed is True

    out_file = tmp_path / "cli_all_2026.fire"
    proc = subprocess.run(
        [
            sys.executable,
            str(EXAMPLE_DIR / "generate_fire_2026.py"),
            "--form",
            "all",
            "--payees",
            "3",
            "--multi-payer",
            "--out",
            str(out_file),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert out_file.exists()
    parsed_cli = fire_parser.parse_fire_file(out_file, strict_tin=True)
    assert parsed_cli.errors == []
    assert parsed_cli.tie_out_passed is True
    assert preflight.run_preflight_checks(parsed_cli, target_tax_year="2026").ready_to_file is True
