# IRS Pub. 1220 FIRE 2026 Synthetic Test File Generator

A standalone, zero-dependency Python 3.10+ CLI that generates realistic, **100% synthetic** IRS Publication 1220 750-byte fixed-width FIRE test files across **all 7 major 1099 forms** — so tax engineers, ERP teams, and CPAs can safely test **Tax Year 2026 FIRE-to-IRIS migrations** without exposing real SSNs or EINs.

## Why This Exists

The IRS FIRE system retires ahead of the Tax Year 2026 / January 2027 IRS IRIS transition. Testing fixed-width-to-IRIS converters with live production payroll or vendor files risks leaking sensitive TINs. This generator creates deterministic, spec-compliant synthetic fixtures that exercise the exact edge cases that break naive parsers:

- **All 7 1099 Forms:** `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-B`, and `1099-K`
- **Exact Per-Form FATCA Byte Offsets:** `1099-MISC` (pos `548`), `1099-DIV` (pos `587`), `1099-INT` (pos `600`), `1099-B` (pos `619`)
- **Signed Negative `1099-B` Losses + Positive Code `4` Withholding:** Tests signed negative Box 8 / Box 11 contract losses alongside positive federal withholding
- **`1099-K` Indicators:** Populates Type of Filer (pos `547`) and Type of Payment (pos `548`) plus exact monthly `5a`–`5l` totals matching Box `1a`
- **`1099-R` Special Fields:** Populates Box 7 Distribution Code (`545–546`), Taxable Amount Not Determined (`547`), IRA/SEP/SIMPLE (`548`), Total Distribution (`549`), and Amount Code `9` (Box 9b)
- **Exact Integer-Cent Tie-Outs:** `T`, `A`, `B`, `C`, Combined Federal/State `K`, and `F` records tie out to the exact cent across all 18 Pub. 1220 amount slots (`1..9`, `A..G`, `H`, `J`)
- **Safe Synthetic TINs & Leading-Zero Preservation:** Uses valid synthetic IRS EIN campus prefixes and `555`-area SSNs (`000`/`666`/`900–999`-free) plus leading-zero East Coast ZIP codes (`02108`, `06103`, `07030`) and account numbers

## Quick Start

Requires Python 3.10+ with **zero external packages**.

```bash
# Generate a multi-form test file covering all 7 1099 forms (5 payees per payer)
python generate_fire_2026.py --form all --payees 5 --out sample_all_2026.fire

# Generate a single-form 1099-B file with signed negative losses & multiple payers
python generate_fire_2026.py --form 1099-B --payees 25 --multi-payer --out sample_1099b.fire

# Generate a continuous un-delimited 750-byte mainframe stream (no CRLF/LF)
python generate_fire_2026.py --form 1099-NEC,1099-K --payees 10 --line-ending none --out stream_750b.fire
```

### CLI Options

| Flag | Default | Description |
| --- | --- | --- |
| `--form` | `all` | `all`, or comma-separated subset of `1099-NEC,1099-MISC,1099-INT,1099-DIV,1099-R,1099-B,1099-K` |
| `--payees N` | `5` | Number of synthetic Payee `B` records per Payer `A` group |
| `--multi-payer` | `false` | Emit multiple Payer `A` groups in one transmission |
| `--tax-year YYYY` | `2026` | 4-digit payment year written to `T`, `A`, and `B` records |
| `--no-cfs` | `false` | Omit Combined Federal/State `K` records |
| `--mark-test` | `false` | Set `T` Test File Indicator at T-record pos `28` |
| `--line-ending` | `crlf` | `crlf`, `lf`, or `none` (continuous 750-byte blocks) |
| `--seed INT` | `2026` | Deterministic PRNG seed |
| `--out PATH` | `synthetic_fire_2026.txt` | Output file path (`-` for stdout) |

## Run Verification Tests

Validates every generated form against VergeDocs' strict Pub. 1220 FIRE parser and IRS IRIS Pre-Flight validator:

```bash
python -m pytest -v test_generator.py
```

## Convert & Validate Offline with VergeDocs 1099 Converter

Ready to convert real or synthetic FIRE files into IRS IRIS Taxpayer Portal CSV (auto-batched at 100 returns/CSV) or IRIS A2A XML with 100% offline tie-out verification and zero TIN uploads?

- **Browser Zero-Upload Validator & Info:** [vergedocs.com/tools/1099-converter/](https://vergedocs.com/tools/1099-converter/)
- **Direct Windows `.exe` Release (v1.0.0, SHA-256 Verified):** [github.com/vergedocs/vergedocs/releases/tag/v1.0.0](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0)
- **Install via Scoop (Windows):**

```powershell
scoop bucket add vergedocs https://github.com/vergedocs/scoop-vergedocs
scoop install vergedocs/vergedocs-1099
```

---

MIT License · © 2026 VergeDocs
