# VergeDocs 1099 Converter

**Offline IRS Publication 1220 FIRE (750-Byte) to IRS IRIS CSV Converter**

Website: https://vergedocs.com/tools/1099-converter/  
Support: support@vergedocs.com

VergeDocs 1099 Converter translates fixed-width 750-byte IRS Publication 1220 FIRE text files (`T`, `A`, `B`, `C`, `K`, `F` records) into validated IRS IRIS-compatible CSV files and JSON reconciliation tie-out reports **100% locally on your workstation**. Taxpayer SSNs, EINs, and payment totals never leave your machine and never touch a cloud server.

---

## Supported IRS Forms & Records

| Form | Pub. 1220 Return Code | Supported Records | Control Tie-Outs |
|---|---|---|---|
| **1099-NEC** | `NE` | `T`, `A`, `B`, `C`, `K`, `F` | Box 1 (Nonemployee Comp), Box 4 (Federal Tax Withheld), Payee Counts, State `K` Totals |
| **1099-MISC** | `A` | `T`, `A`, `B`, `C`, `K`, `F` | Boxes 1–15 (All Active Amount Codes), Box 4, Payee Counts, State `K` Totals |
| **1099-INT** | `6` | `T`, `A`, `B`, `C`, `K`, `F` | Boxes 1–13 (All Active Amount Codes), Box 4, Payee Counts, State `K` Totals |
| **1099-DIV** | `1` | `T`, `A`, `B`, `C`, `K`, `F` | Boxes 1a–13 (All Active Amount Codes), Box 4, Payee Counts, State `K` Totals |

### Built-In Integrity & Privacy Guarantees

- **100% Offline Execution:** Zero outbound HTTP requests, zero telemetry, and zero license phone-home. Local web UI binds strictly to `127.0.0.1` with strict Content-Security-Policy (`default-src 'none'`).
- **Zero Temporary Files:** All fixed-width parsing, cents reconciliation, and CSV rendering happen strictly in memory. Only the output files you explicitly save are written to disk.
- **Leading-Zero Preservation:** 9-digit TINs/SSNs/EINs, Northeast ZIP codes (`02108`, `07030`, `06103`, `04101`, `02903`), and account numbers are kept as exact text strings — never silently stripped by spreadsheet auto-formatting.
- **Exact Integer-Cents Tie-Out:** Every Payee `B`-record amount is summed in exact integer cents and cross-checked against Payer `C`-record control totals, `K`-record state totals, and `T`/`F` record transmission counts.

---

## Editions & Offline Licensing

| Edition | Price | What's Included |
|---|---|---|
| **Free Preview** | $0 | Full-file Box 1 / Box 4 tie-out validation + IRIS CSV export capped at the **first 3 payees with masked TINs**. |
| **Standard** | **$49 one-time** | 1 workstation, **unlimited payees**, unmasked 9-digit TINs in IRIS CSV, JSON reconciliation report. |
| **Practice / Firm** | **$149 one-time** | Up to 10 workstations across one firm, unlimited payees, **multi-file batch folder conversion**, per-payer tie-out reports. |

Offline keys follow the Ed25519-signed format `vd_1099_v1.<payload>.<sig>` and are verified locally using the embedded VergeDocs Ed25519 public key.

---

## Quick Start

### Install Dependencies

```powershell
python -m pip install -r requirements.txt
```

### 1. Local Desktop UI (127.0.0.1)

```powershell
python app_gui.py
```

Or launch with the optional native Tkinter desktop controller window:

```powershell
python app_gui.py --tk
```

### 2. Command-Line Interface (CLI)

Inspect and reconcile a FIRE file without writing any files:

```powershell
python cli.py inspect path\to\irs_fire_1099.txt
```

Convert in Free Preview mode (first 3 payees, masked TINs):

```powershell
python cli.py convert path\to\irs_fire_1099.txt --out output\iris_preview.csv --report output\tieout.json
```

Convert with a Standard or Practice/Firm offline license key:

```powershell
python cli.py convert path\to\irs_fire_1099.txt --out output\iris_full.csv --report output\tieout.json --license "vd_1099_v1.<payload>.<sig>"
```

Or place your offline license key in `%USERPROFILE%\.vergedocs\1099-converter.lic` (or set `VERGEDOCS_1099_LICENSE`).

Batch-convert a folder of client FIRE files (Practice/Firm license):

```powershell
python cli.py batch path\to\client_fires --out-dir path\to\iris_exports --license-file path\to\firm.lic
```

Check offline license status:

```powershell
python cli.py license-status --license "vd_1099_v1.<payload>.<sig>"
```

---

## Running the Test Suite

```powershell
pytest -v
```

---

## Honest Scope & Legal Notice

- VergeDocs 1099 Converter converts IRS Publication 1220 FIRE 750-byte fixed-width files into IRIS-compatible CSV files and validates internal record control totals (`B` vs `C`, `K`, `T`, `F`).
- It does **not** transmit returns directly to the IRS; you upload the generated IRIS CSV to the official IRS IRIS Taxpayer Portal after reviewing your reconciliation report.
- VergeDocs is an independent software vendor and is not affiliated with, endorsed by, or sponsored by the Internal Revenue Service (IRS).

© 2026 VergeDocs. All rights reserved.
