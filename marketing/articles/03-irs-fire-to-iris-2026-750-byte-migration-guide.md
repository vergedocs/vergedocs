---
title: "IRS FIRE to IRIS (Tax Year 2026): Complete 750-Byte Pub. 1220 to Pub. 5717 Migration Guide"
published: true
canonical_url: https://vergedocs.com/blog/irs-fire-to-iris-2026-750-byte-migration-guide/
description: "Exact 1-based IRS Publication 1220 B-record byte positions, per-form FATCA offsets (548/587/600/619), 100-row IRIS Taxpayer Portal batching rules, and offline tie-out verification for Tax Year 2026."
tags: irs, accounting, fintech, python
---

The IRS is retiring the legacy **FIRE** (Filing Information Returns Electronically) system in favor of **IRIS** (Information Returns Intake System) for Tax Year 2026 filings due February 1, 2027.

Thousands of legacy accounting, payroll, and ERP platforms still export fixed-width **750-byte IRS Publication 1220 ASCII files** (`T` / `A` / `B` / `C` / `K` / `F` records). Converting those files to **IRS Publication 5717** IRIS Taxpayer Portal CSVs looks deceptively simple—until subtle byte-offset and tie-out mistakes trigger silent rejections or misfiled tax boxes.

Here is the exact engineering reference we verified directly against IRS Publication 1220 and Publication 5717 while building the offline [VergeDocs 1099 Converter](https://vergedocs.com/tools/1099-converter/).

---

## 1. Exact Payee "B" Record 1-Based Byte Positions (IRS Pub. 1220)

Every record in a FIRE file is **strictly 750 bytes** (decoded 1:1 as Latin-1/ASCII—never multibyte UTF-8, which shifts downstream byte slices).

One of the most common parser bugs in custom scripts is forgetting the **18 payment amount slots** (`55–270`, 12 bytes each = 216 bytes) and the **1-byte Foreign Country Indicator at position 287**, which shifts Payee Name Line 1 by up to 40 bytes if miscounted:

| Field | 1-Based Byte Positions | Length | Notes |
| --- | --- | ---: | --- |
| Record Type | `1` | 1 | Always `B` |
| Payment Year | `2–5` | 4 | e.g., `2026` |
| Corrected Return Indicator | `6` | 1 | `G` / `C` -> IRIS `Y` |
| Name Control | `7–10` | 4 | First 4 alphanumeric chars |
| Type of TIN | `11` | 1 | `1` = EIN (Entity), `2` = SSN/ITIN (Individual) |
| Payee TIN | `12–20` | 9 | Must preserve leading zeros! |
| Payer's Account Number | `21–40` | 20 | Preserve leading zeros |
| Payment Amount Fields `1–9, A–H, J` | `55–270` | 216 | `18 × 12` bytes, right-justified zero-padded cents |
| Foreign Country Indicator | `287` | 1 | `1` if foreign address; blank otherwise |
| First Payee Name Line | `288–327` | 40 | Split into First/Last for `Type of TIN = 2` |
| Second Payee Name Line | `328–367` | 40 | Entity Line 2 only (`Type of TIN = 1`) |
| Payee Mailing Address | `368–407` | 40 | Street address |
| Payee City / State / ZIP | `448–498` | 51 | City `448–487`, State `488–489`, ZIP `490–498` |
| State / Local Income Tax Withheld | `723–746` | 24 | State `723–734`, Local `735–746` |
| Combined Federal/State Code (CFSF) | `747–748` | 2 | 2-digit IRS state code |

---

## 2. The Per-Form FATCA Trap (Positions 548, 587, 600, 619)

Many generic FIRE converters hardcode **position 548** for the FATCA Filing Requirement Indicator across every 1099 form. Under IRS Publication 1220 Part C, that corrupts real filings:

- **Form 1099-MISC:** FATCA = pos **`548`** (Direct Sales = pos `547`)
- **Form 1099-DIV:** FATCA = pos **`587`** *(pos `547–586` is Foreign Country or U.S. Possession!)*
- **Form 1099-INT:** FATCA = pos **`600`** *(pos `547–586` is Foreign Country; `587–599` is CUSIP!)*
- **Form 1099-B:** FATCA = pos **`619`** *(pos `548–555` is Date Sold or Disposed `YYYYMMDD`!)*
- **Form 1099-K:** Pos `547` is **Type of Filer Indicator** (`1`=PSE, `2`=EPF) and pos `548` is **Type of Payment Indicator** (`1`=Card, `2`=Third Party Network)—**neither** is Direct Sales or FATCA!

Reading pos `548` as FATCA on a `1099-B` silently reads the first digit of the sale year (`1999` → `'1'` → false FATCA `"X"`!) while dropping the real FATCA flag at pos `619`.

---

## 3. Amount Code Mappings & Signed Negatives That Break Naive Converters

1. **Form 1099-B signed losses:** Regulated futures contracts and gain/loss slots on `1099-B` allow signed negative values (`-00000125000`), **except Code `4` (Federal Income Tax Withheld)**, which IRS Pub. 1220 strictly forbids from being negative.
2. **Form 1099-DIV withholding is Code `A`, not Code `4`:** On `1099-NEC`, `1099-MISC`, `1099-INT`, `1099-R`, and `1099-B`, federal tax withheld is Amount Code `4`. On **`1099-DIV`**, federal tax withheld is Amount Code **`A`** (pos `163–174`), while `H`/`J` carry Section 897 ordinary dividends and capital gains.
3. **Form 1099-R Amount Code `9`:** Code `9` is **Box 9b (Total Employee Contributions)**—not Box 9a (which is a 2-digit percentage at pos `550–551`).

---

## 4. IRS Pub. 5717 IRIS Taxpayer Portal Batching Rules

When uploading CSVs to the IRS IRIS Taxpayer Portal:

- **Max 100 recipient records per CSV file.**
- **Strict single-bucket isolation:** Every CSV upload must contain **only one `(tax_year, payer_tin, form_type)` combination**. A FIRE file with 2 payers × 40 payees requires **2 separate IRIS CSV files**, not 1.
- **Entity vs. Individual name split:** `Type of TIN = 1` (EIN) populates Business/Entity Name columns; `Type of TIN = 2` (SSN/ITIN) populates Individual First/Middle/Last/Suffix columns without filling Entity Name Line 2.
- **Unused money boxes must be blank (`""`), never `"0.00"`.**
- **Excel leading-zero destruction:** Never open an IRIS CSV directly in Excel and hit Save—Excel strips leading zeros from 9-digit TINs (`012345678` → `12345678`) and Northeast ZIP codes (`02110` → `2110`).

---

## 5. Control Tie-Outs (`T` / `C` / `K` / `F`) Before You File

Before uploading a single row to IRIS, verify **exact integer-cent equality** across:
1. Every Payer `A`-record's sum of `B`-records vs. its `C`-record across **all 18 amount slots** (plus payee count).
2. Every State `K`-record across all 18 amount slots plus State Tax Withheld (pos `707–724`) and Local Tax Withheld (pos `725–742`).
3. Transmission totals: `T`-record payee count (pos `296–303`) and `F`-record payer/payee counts (pos `2–9`, `50–57`).

---

## Try It 100% Offline (Zero SSNs Uploaded)

- **Free In-Browser Zero-Upload Validator:** Test any 750-byte FIRE file directly in your browser with zero network calls at **[vergedocs.com/tools/1099-converter/](https://vergedocs.com/tools/1099-converter/)**.
- **Free Offline Windows Desktop Trial (`.exe`):** Download `VergeDocs-1099Converter-1.0.0-win64.exe` from [GitHub Releases v1.0.0](https://github.com/vergedocs/vergedocs/releases/tag/v1.0.0) (SHA-256 verified) or install via Scoop:
  ```powershell
  scoop bucket add vergedocs https://github.com/vergedocs/scoop-bucket
  scoop install vergedocs/vergedocs-1099
  ```

*Originally published at [vergedocs.com/blog/irs-fire-to-iris-2026-750-byte-migration-guide/](https://vergedocs.com/blog/irs-fire-to-iris-2026-750-byte-migration-guide/).*
