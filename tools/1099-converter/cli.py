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
    redact_tins_in_text,
    write_iris_csv,
    write_reconciliation_json,
)
from iris_exchange import (
    IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    IrisExchangeError,
    export_iris_portal_batches,
    iris_csv_to_fire,
    iris_xml_to_fire,
    normalize_fire_ascii,
    write_iris_xml,
)
from license_gate import (
    LicenseError,
    LicenseStatus,
    resolve_license_status,
)
from preflight import (
    DEFAULT_TARGET_TAX_YEAR,
    run_preflight_checks,
    write_preflight_report,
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
    known_tins = result.collect_known_tins() if status.mask_tins else []
    for err in result.errors:
        msg = redact_tins_in_text(err.message, known_tins) if status.mask_tins else err.message
        print(f"  [ERROR] Line {err.line} ({err.code}): {msg}")
    for warn in result.warnings:
        msg = redact_tins_in_text(warn.message, known_tins) if status.mask_tins else warn.message
        print(f"  [WARN]  Line {warn.line} ({warn.code}): {msg}")


def _cmd_convert(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: Input file not found: {input_path}", file=sys.stderr)
        return 2

    if not args.out and not args.iris_batches and not args.preflight_report:
        print(
            "Error: Provide at least one output target: --out, --iris-batches, or --preflight-report.",
            file=sys.stderr,
        )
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

    result = parse_fire_file(input_path, strict_tin=True if getattr(args, "strict_tin", False) else None)
    target_year = getattr(args, "target_tax_year", DEFAULT_TARGET_TAX_YEAR)
    max_per_batch = getattr(args, "max_per_batch", IRIS_PORTAL_DEFAULT_MAX_PER_FILE)

    preflight_obj = None
    preflight_dict: dict | None = None
    if args.preflight_report or args.strict:
        preflight_obj = run_preflight_checks(
            result,
            target_tax_year=target_year,
            mask_tins=status.mask_tins,
            max_per_batch=max_per_batch,
        )
        preflight_dict = preflight_obj.to_dict()
        if args.preflight_report:
            write_preflight_report(preflight_obj, args.preflight_report)

    if args.strict and (not result.tie_out_passed or (preflight_obj is not None and not preflight_obj.ready_to_file)):
        if args.json:
            payload = result.to_reconciliation_dict(
                mask_tins=status.mask_tins,
                export_mode=status.mode,
                license_tier=status.tier,
                payees_exported=0,
            )
            if preflight_dict is not None:
                payload["preflight"] = preflight_dict
            payload["aborted_strict"] = True
            print(json.dumps(payload, indent=2))
        else:
            _print_reconciliation_summary(result, status, exported_count=0)
            if preflight_obj is not None and not preflight_obj.ready_to_file:
                print(
                    f"Aborted (--strict): IRS pre-flight validation failed ({len(preflight_obj.errors)} error(s)).",
                    file=sys.stderr,
                )
            else:
                print("Aborted (--strict): input file failed reconciliation checks.", file=sys.stderr)
        return 1

    exported_count = 0
    out_path: Path | None = None
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        to_fmt = getattr(args, "to", "iris-csv")
        if to_fmt == "iris-xml":
            exported_count = write_iris_xml(
                result,
                out_path,
                max_payees=status.max_payees,
                mask_tins=status.mask_tins,
            )
        else:
            exported_count = write_iris_csv(
                result,
                out_path,
                max_payees=status.max_payees,
                mask_tins=status.mask_tins,
            )

    batch_manifest: dict | None = None
    if args.iris_batches:
        batch_manifest = export_iris_portal_batches(
            result,
            args.iris_batches,
            max_per_file=max_per_batch,
            mask_tins=status.mask_tins,
            max_payees=status.max_payees,
            target_tax_year=target_year,
        )
        if not args.out:
            exported_count = int(batch_manifest["total_returns"])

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
        if out_path is not None:
            payload["output_csv"] = str(out_path)
        if batch_manifest is not None:
            payload["iris_batches"] = batch_manifest
            payload["iris_batches_dir"] = str(Path(args.iris_batches))
        if preflight_dict is not None:
            payload["preflight"] = preflight_dict
            payload["preflight_report"] = str(Path(args.preflight_report))
        print(json.dumps(payload, indent=2))
    else:
        _print_reconciliation_summary(result, status, exported_count=exported_count)
        if out_path is not None:
            print(f"IRIS CSV Saved:  {out_path}")
        if batch_manifest is not None:
            print(
                f"IRIS Batches:    {batch_manifest['total_batches']} file(s) "
                f"(<= {max_per_batch}/file) -> {args.iris_batches}"
            )
        if preflight_dict is not None:
            pf_tag = "READY TO FILE" if preflight_dict["ready_to_file"] else "ACTION REQUIRED"
            print(
                f"IRS Pre-Flight:  [{pf_tag}] "
                f"({preflight_dict['error_count']} error(s), {preflight_dict['warning_count']} warning(s)) "
                f"-> {args.preflight_report}"
            )
        if args.report:
            print(f"Tie-Out Report:  {args.report}")

    return 0 if result.tie_out_passed else 1


def _cmd_inspect(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: Input file not found: {input_path}", file=sys.stderr)
        return 2

    result = parse_fire_file(input_path, strict_tin=True if getattr(args, "strict_tin", False) else None)
    try:
        status = resolve_license_status(
            token=args.license,
            license_file=args.license_file,
            force_preview=True if not (args.license or args.license_file) else False,
        )
    except LicenseError as exc:
        print(f"License Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    preflight_dict: dict | None = None
    if getattr(args, "preflight_report", None):
        preflight = run_preflight_checks(
            result,
            target_tax_year=getattr(args, "target_tax_year", DEFAULT_TARGET_TAX_YEAR),
            mask_tins=status.mask_tins,
        )
        write_preflight_report(preflight, args.preflight_report)
        preflight_dict = preflight.to_dict()

    if args.json:
        report = result.to_reconciliation_dict(
            mask_tins=status.mask_tins,
            export_mode=status.mode,
            license_tier=status.tier,
            payees_exported=0,
        )
        if preflight_dict is not None:
            report["preflight"] = preflight_dict
            report["preflight_report"] = str(Path(args.preflight_report))
        print(json.dumps(report, indent=2))
    else:
        _print_reconciliation_summary(result, status)
        if preflight_dict is not None:
            pf_tag = "READY TO FILE" if preflight_dict["ready_to_file"] else "ACTION REQUIRED"
            print(
                f"IRS Pre-Flight:  [{pf_tag}] "
                f"({preflight_dict['error_count']} error(s), {preflight_dict['warning_count']} warning(s)) "
                f"-> {args.preflight_report}"
            )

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


def _cmd_to_fire(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: Input file not found: {input_path}", file=sys.stderr)
        return 2

    try:
        status = resolve_license_status(
            token=getattr(args, "license", None),
            license_file=getattr(args, "license_file", None),
            force_preview=getattr(args, "preview", False),
        )
    except LicenseError as exc:
        if args.json:
            print(json.dumps({"ok": False, "code": exc.code, "error": exc.message}, indent=2))
        else:
            print(f"License Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    if not status.licensed:
        err_msg = (
            "Reverse IRIS-to-FIRE conversion requires an active offline license (Standard or Practice/Firm) "
            "or the Microsoft Store edition. Free Preview mode cannot generate unmasked IRS FIRE files."
        )
        if args.json:
            print(json.dumps({"ok": False, "code": "license_required", "error": err_msg}, indent=2))
        else:
            print(f"License Required: {err_msg}", file=sys.stderr)
        return 2

    raw_text = input_path.read_text(encoding="utf-8-sig")
    fmt = args.from_format
    if fmt == "auto":
        fmt = "xml" if (input_path.suffix.lower() == ".xml" or raw_text.lstrip().startswith("<")) else "csv"

    strict_tin = True if args.strict_tin else None
    try:
        if fmt == "xml":
            fire_text, result = iris_xml_to_fire(raw_text, strict_tin=strict_tin)
        else:
            fire_text, result = iris_csv_to_fire(
                raw_text,
                transmitter_tin=args.transmitter_tin,
                tcc=args.tcc,
                transmitter_name=args.transmitter_name,
                test_file=args.test_file,
                strict_tin=strict_tin,
            )
    except IrisExchangeError as exc:
        if args.json:
            print(json.dumps({"ok": False, "code": exc.code, "error": exc.message}, indent=2))
        else:
            print(f"Conversion Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    safe_fire_text = normalize_fire_ascii(fire_text)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(safe_fire_text.encode("latin-1"))

    if args.json:
        rep = result.to_reconciliation_dict(
            mask_tins=status.mask_tins,
            export_mode=status.mode,
            license_tier=status.tier,
        )
        rep["output_fire"] = str(out_path)
        print(json.dumps(rep, indent=2))
    else:
        print(f"Wrote Pub. 1220 FIRE file: {out_path} ({result.total_payees} payees, tie_out={'PASS' if result.tie_out_passed else 'FAIL'})")
    return 0 if result.tie_out_passed else 1


def _cmd_gui(args: argparse.Namespace) -> int:
    from app_gui import run_gui

    init_file = Path(args.file) if getattr(args, "file", None) else None
    return run_gui(port=args.port, open_browser=not args.no_browser, use_tk=args.tk, initial_file=init_file)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vergedocs-1099",
        description="VergeDocs 1099 Converter — Offline IRS Pub. 1220 FIRE 750-Byte to IRIS CSV Converter.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="Convert a 750-byte IRS FIRE file to IRIS CSV/XML or 100-row IRIS Portal batches.")
    p_conv.add_argument("input", help="Path to input 750-byte IRS FIRE .txt file.")
    p_conv.add_argument("--out", default=None, help="Output path for single IRIS CSV or XML file.")
    p_conv.add_argument("--to", choices=["iris-csv", "iris-xml"], default="iris-csv", help="Output format (default: iris-csv).")
    p_conv.add_argument("--iris-batches", dest="iris_batches", default=None, help="Output directory for auto-split <=100-row IRS IRIS Portal CSV batches + batch_manifest.json.")
    p_conv.add_argument("--max-per-batch", dest="max_per_batch", type=int, default=IRIS_PORTAL_DEFAULT_MAX_PER_FILE, help="Max returns per IRIS Portal CSV batch (default: 100).")
    p_conv.add_argument("--preflight-report", dest="preflight_report", default=None, help="Optional output path for IRS IRIS Pre-Flight report (.json or .md).")
    p_conv.add_argument("--target-tax-year", dest="target_tax_year", default=DEFAULT_TARGET_TAX_YEAR, help="Target Tax Year for IRS IRIS pre-flight validation (default: 2026).")
    p_conv.add_argument("--report", help="Optional output path for JSON reconciliation tie-out report.")
    p_conv.add_argument("--license", help="Offline Ed25519 license key (vd_1099_v1.<payload>.<sig>).")
    p_conv.add_argument("--license-file", help="Path to file containing offline license key.")
    p_conv.add_argument("--preview", action="store_true", help="Force Free Preview mode (3 payees, masked TINs).")
    p_conv.add_argument("--strict", action="store_true", help="Abort without writing output if tie-out fails.")
    p_conv.add_argument("--strict-tin", action="store_true", help="Enforce strict IRS EIN/SSN/ITIN prefix & digit checks.")
    p_conv.add_argument("--json", action="store_true", help="Print reconciliation summary as JSON.")
    p_conv.set_defaults(func=_cmd_convert)

    p_insp = sub.add_parser("inspect", help="Validate and tie-out a FIRE file without writing CSV.")
    p_insp.add_argument("input", help="Path to input 750-byte IRS FIRE .txt file.")
    p_insp.add_argument("--license", help="Optional license key to unmask payer TIN in JSON output.")
    p_insp.add_argument("--license-file", help="Path to file containing offline license key.")
    p_insp.add_argument("--strict-tin", action="store_true", help="Enforce strict IRS EIN/SSN/ITIN prefix & digit checks.")
    p_insp.add_argument("--preflight-report", dest="preflight_report", default=None, help="Optional output path for IRS IRIS Pre-Flight report (.json or .md).")
    p_insp.add_argument("--target-tax-year", dest="target_tax_year", default=DEFAULT_TARGET_TAX_YEAR, help="Target Tax Year for IRS IRIS pre-flight validation (default: 2026).")
    p_insp.add_argument("--json", action="store_true", help="Print reconciliation report as JSON.")
    p_insp.set_defaults(func=_cmd_inspect)

    p_to_fire = sub.add_parser("to-fire", help="Convert IRS IRIS CSV or XML back into 750-byte Pub. 1220 FIRE.")
    p_to_fire.add_argument("input", help="Path to input IRIS CSV or XML file.")
    p_to_fire.add_argument("--out", required=True, help="Output path for 750-byte Pub. 1220 FIRE .txt file.")
    p_to_fire.add_argument("--from", dest="from_format", choices=["auto", "csv", "xml"], default="auto")
    p_to_fire.add_argument("--transmitter-tin", default="000000001", help="9-digit Transmitter TIN (for CSV input).")
    p_to_fire.add_argument("--tcc", default="00001", help="5-character IRS TCC (for CSV input).")
    p_to_fire.add_argument("--transmitter-name", default="VERGEDOCS FILER", help="Transmitter name (for CSV input).")
    p_to_fire.add_argument("--test-file", action="store_true", default=False, help="Mark T-record as test transmission (default: production).")
    p_to_fire.add_argument("--strict-tin", action="store_true", help="Enforce strict IRS EIN/SSN/ITIN prefix & digit checks.")
    p_to_fire.add_argument("--license", help="Offline Ed25519 license key (vd_1099_v1.<payload>.<sig>).")
    p_to_fire.add_argument("--license-file", help="Path to file containing offline license key.")
    p_to_fire.add_argument("--preview", action="store_true", help="Force Free Preview mode (blocked for to-fire).")
    p_to_fire.add_argument("--json", action="store_true", help="Print generated FIRE tie-out summary as JSON.")
    p_to_fire.set_defaults(func=_cmd_to_fire)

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
    p_gui.add_argument("file", nargs="?", default=None, help="Optional FIRE file (.txt/.fire/.1099) to pre-load.")
    p_gui.add_argument("--port", type=int, default=0, help="Local TCP port on 127.0.0.1 (0 = auto).")
    p_gui.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser.")
    p_gui.add_argument("--tk", action="store_true", help="Show the Tkinter desktop controller window.")
    p_gui.set_defaults(func=_cmd_gui)

    return parser


_KNOWN_SUBCOMMANDS = frozenset({"convert", "inspect", "to-fire", "batch", "license-status", "gui"})


def main(argv: list[str] | None = None) -> int:
    effective_argv = sys.argv[1:] if argv is None else list(argv)

    # Double-clicking the executable (0 args) or opening a .fire/.1099/.txt file (1 existing file arg)
    # launches the local desktop GUI automatically instead of exiting with argparse error code 2.
    if len(effective_argv) == 0:
        from app_gui import run_gui

        return run_gui(port=0, open_browser=True)
    if (
        len(effective_argv) == 1
        and not effective_argv[0].startswith("-")
        and effective_argv[0] not in _KNOWN_SUBCOMMANDS
        and Path(effective_argv[0]).is_file()
    ):
        from app_gui import run_gui

        return run_gui(port=0, open_browser=True, initial_file=Path(effective_argv[0]))

    parser = build_parser()
    args = parser.parse_args(effective_argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
