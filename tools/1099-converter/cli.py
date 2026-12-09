"""VergeDocs 1099 Converter — Offline Command-Line Interface.

Usage:
    vergedocs-1099 convert <input.txt> --out <iris.csv> [--report <report.json>]
    vergedocs-1099 inspect <input.txt> [--json]
    vergedocs-1099 batch <input_dir> --out-dir <output_dir> --license <key>
    vergedocs-1099 license-status [--license <key>]
    vergedocs-1099 gui [--port 0] [--no-browser] [--tk]

100% offline. Zero SSN/TIN network uploads. Zero temporary files.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from fire_parser import (
    FireParseResult,
    format_currency,
    parse_fire_file,
    write_iris_csv,
    write_reconciliation_json,
)
from license_gate import (
    LicenseError,
    LicenseStatus,
    resolve_license_status,
)

VERSION = "1.0.0"


def _print_reconciliation_summary(
    result: FireParseResult,
    status: LicenseStatus,
    *,
    exported_count: int | None = None,
) -> None:
    rc = result.record_counts
    print(f"VergeDocs 1099 Converter v{VERSION} (100% Offline)")
    print(f"Source File:     {result.source_name}")
    print(
        f"Records Parsed:  T:{rc['T']}  A:{rc['A']}  B:{rc['B']}  "
        f"C:{rc['C']}  K:{rc['K']}  F:{rc['F']}  (Total: {rc['total']})"
    )
    print(
        f"License Mode:    {status.mode.upper()} "
        f"(tier={status.tier}, org={status.org}, tins_masked={status.mask_tins})"
    )
    for payer in result.payer_tie_outs:
        print(
            f"Payer #{payer['payer_index']}:       {payer['form_type']} "
            f"| {payer['payer_name']} | Payees B={payer['b_record_count']} vs C={payer['c_record_payee_count']}"
        )
        for code, box in payer["box_tie_outs"].items():
            tag = "PASS" if box["passed"] else "FAIL"
            print(
                f"  - {box['box_label']}: "
                f"Sum(B)={box['computed_formatted']} vs C={box['control_total_formatted']} [{tag}]"
            )
    if exported_count is not None:
        print(
            f"Exported Rows:   {exported_count} of {result.total_payees} payee(s)"
            + (" (Free Preview cap: first 3 payees, masked TINs)" if status.mode == "preview" else "")
        )
    overall = "PASS" if result.tie_out_passed else "FAIL"
    print(f"Control Tie-Out: [{overall}] ({len(result.errors)} error(s), {len(result.warnings)} warning(s))")
    for err in result.errors:
        print(f"  [ERROR] Line {err.line} ({err.code}): {err.message}")
    for warn in result.warnings:
        print(f"  [WARN]  Line {warn.line} ({warn.code}): {warn.message}")


def _cmd_convert(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: Input file not found: {input_path}", file=sys.stderr)
        return 2

    try:
        status = resolve_license_status(
            token=args.license,
            license_file=args.license_file,
            force_preview=args.preview,
        )
    except LicenseError as exc:
        print(f"License Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    result = parse_fire_file(input_path)

    if args.strict and not result.tie_out_passed:
        _print_reconciliation_summary(result, status, exported_count=0)
        print("Aborted (--strict): input file failed reconciliation checks.", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    exported_count = write_iris_csv(
        result,
        out_path,
        max_payees=status.max_payees,
        mask_tins=status.mask_tins,
    )

    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_reconciliation_json(
            result,
            report_path,
            mask_tins=status.mask_tins,
            export_mode=status.mode,
            license_tier=status.tier,
            payees_exported=exported_count,
        )

    if args.json:
        payload = result.to_reconciliation_dict(
            mask_tins=status.mask_tins,
            export_mode=status.mode,
            license_tier=status.tier,
            payees_exported=exported_count,
        )
        payload["output_csv"] = str(out_path)
        print(json.dumps(payload, indent=2))
    else:
        _print_reconciliation_summary(result, status, exported_count=exported_count)
        print(f"IRIS CSV Saved:  {out_path}")
        if args.report:
            print(f"Tie-Out Report:  {args.report}")

    return 0 if result.tie_out_passed else 1


def _cmd_inspect(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: Input file not found: {input_path}", file=sys.stderr)
        return 2

    result = parse_fire_file(input_path)
    try:
        status = resolve_license_status(
            token=args.license,
            license_file=args.license_file,
            force_preview=True if not (args.license or args.license_file) else False,
        )
    except LicenseError as exc:
        print(f"License Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        report = result.to_reconciliation_dict(
            mask_tins=status.mask_tins,
            export_mode=status.mode,
            license_tier=status.tier,
            payees_exported=0,
        )
        print(json.dumps(report, indent=2))
    else:
        _print_reconciliation_summary(result, status)

    return 0 if result.tie_out_passed else 1


def _cmd_batch(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    if not input_dir.is_dir():
        print(f"Error: Input directory not found: {input_dir}", file=sys.stderr)
        return 2

    try:
        status = resolve_license_status(
            token=args.license,
            license_file=args.license_file,
        )
    except LicenseError as exc:
        print(f"License Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    if not status.batch_enabled:
        print(
            "Batch folder conversion requires a VergeDocs 1099 Converter Practice/Firm ($149) license.",
            file=sys.stderr,
        )
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    fire_files = sorted(p for p in input_dir.glob(args.glob) if p.is_file())
    if not fire_files:
        print(f"No files matched {args.glob!r} in {input_dir}", file=sys.stderr)
        return 1

    batch_summary = []
    any_failed = False
    for fpath in fire_files:
        result = parse_fire_file(fpath)
        csv_out = out_dir / f"{fpath.stem}_iris.csv"
        rep_out = out_dir / f"{fpath.stem}_reconciliation.json"
        exported = write_iris_csv(
            result,
            csv_out,
            max_payees=status.max_payees,
            mask_tins=status.mask_tins,
        )
        report = write_reconciliation_json(
            result,
            rep_out,
            mask_tins=status.mask_tins,
            export_mode=status.mode,
            license_tier=status.tier,
            payees_exported=exported,
        )
        if not result.tie_out_passed:
            any_failed = True
        batch_summary.append(
            {
                "file": fpath.name,
                "payees_exported": exported,
                "tie_out_passed": result.tie_out_passed,
                "errors": len(result.errors),
                "csv": str(csv_out),
                "report": str(rep_out),
            }
        )
        if not args.json:
            tag = "PASS" if result.tie_out_passed else "FAIL"
            box1_total = sum(
                p["box_tie_outs"].get("1", {}).get("computed_cents", 0)
                for p in report["payers"]
            )
            print(
                f"[{tag}] {fpath.name}: {exported} payees, "
                f"Box 1={format_currency(box1_total)} -> {csv_out.name}"
            )

    if args.json:
        print(json.dumps({"license": status.to_dict(), "files": batch_summary}, indent=2))

    return 1 if any_failed else 0


def _cmd_license_status(args: argparse.Namespace) -> int:
    try:
        status = resolve_license_status(
            token=args.license,
            license_file=args.license_file,
        )
    except LicenseError as exc:
        if args.json:
            print(json.dumps({"valid": False, "code": exc.code, "error": exc.message}, indent=2))
        else:
            print(f"License Invalid [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"valid": True, "status": status.to_dict()}, indent=2))
    else:
        print(f"Mode:          {status.mode}")
        print(f"Tier:          {status.tier}")
        print(f"Organization:  {status.org}")
        print(f"Seats:         {status.seats}")
        print(f"Payee Limit:   {'Unlimited' if status.max_payees is None else status.max_payees}")
        print(f"TIN Masking:   {'Masked (Preview)' if status.mask_tins else 'Unmasked (Full IRIS)'}")
        print(f"Batch Mode:    {'Enabled' if status.batch_enabled else 'Disabled (Firm tier only)'}")
        print(f"Verification:  Offline ({status.algorithm}, 0 network calls)")
    return 0


def _cmd_gui(args: argparse.Namespace) -> int:
    from app_gui import run_gui

    return run_gui(port=args.port, open_browser=not args.no_browser, use_tk=args.tk)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vergedocs-1099",
        description="VergeDocs 1099 Converter — Offline IRS Pub. 1220 FIRE 750-Byte to IRIS CSV Converter.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="Convert a 750-byte IRS FIRE file to IRIS CSV.")
    p_conv.add_argument("input", help="Path to input 750-byte IRS FIRE .txt file.")
    p_conv.add_argument("--out", required=True, help="Output path for IRIS CSV file.")
    p_conv.add_argument("--report", help="Optional output path for JSON reconciliation tie-out report.")
    p_conv.add_argument("--license", help="Offline Ed25519 license key (vd_1099_v1.<payload>.<sig>).")
    p_conv.add_argument("--license-file", help="Path to file containing offline license key.")
    p_conv.add_argument("--preview", action="store_true", help="Force Free Preview mode (3 payees, masked TINs).")
    p_conv.add_argument("--strict", action="store_true", help="Abort without writing CSV if tie-out fails.")
    p_conv.add_argument("--json", action="store_true", help="Print reconciliation summary as JSON.")
    p_conv.set_defaults(func=_cmd_convert)

    p_insp = sub.add_parser("inspect", help="Validate and tie-out a FIRE file without writing CSV.")
    p_insp.add_argument("input", help="Path to input 750-byte IRS FIRE .txt file.")
    p_insp.add_argument("--license", help="Optional license key to unmask payer TIN in JSON output.")
    p_insp.add_argument("--license-file", help="Path to file containing offline license key.")
    p_insp.add_argument("--json", action="store_true", help="Print reconciliation report as JSON.")
    p_insp.set_defaults(func=_cmd_inspect)

    p_batch = sub.add_parser("batch", help="Batch-convert a folder of FIRE files (Practice/Firm tier).")
    p_batch.add_argument("input_dir", help="Directory containing FIRE .txt files.")
    p_batch.add_argument("--out-dir", required=True, help="Directory for output IRIS CSV and JSON reports.")
    p_batch.add_argument("--glob", default="*.txt", help="File glob pattern (default: *.txt).")
    p_batch.add_argument("--license", help="Offline Practice/Firm Ed25519 license key.")
    p_batch.add_argument("--license-file", help="Path to file containing offline license key.")
    p_batch.add_argument("--json", action="store_true", help="Print batch summary as JSON.")
    p_batch.set_defaults(func=_cmd_batch)

    p_lic = sub.add_parser("license-status", help="Verify an offline license key and display tier capabilities.")
    p_lic.add_argument("--license", help="Offline Ed25519 license key.")
    p_lic.add_argument("--license-file", help="Path to file containing offline license key.")
    p_lic.add_argument("--json", action="store_true", help="Print license status as JSON.")
    p_lic.set_defaults(func=_cmd_license_status)

    p_gui = sub.add_parser("gui", help="Launch the local 127.0.0.1 desktop web/Tkinter UI.")
    p_gui.add_argument("--port", type=int, default=0, help="Local TCP port on 127.0.0.1 (0 = auto).")
    p_gui.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser.")
    p_gui.add_argument("--tk", action="store_true", help="Show the Tkinter desktop controller window.")
    p_gui.set_defaults(func=_cmd_gui)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
