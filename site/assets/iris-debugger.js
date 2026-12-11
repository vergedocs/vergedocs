/* VergeDocs — IRS 2026 IRIS Rejection-Code Debugger & CSV Pre-Flight Validator
 * 100% Client-Side RAM Engine · Zero Network Requests During Analysis
 * © 2026 VergeDocs — https://vergedocs.com
 */

(function () {
  "use strict";

  var VALID_US_STATES = {
    AL: 1, AK: 1, AZ: 1, AR: 1, CA: 1, CO: 1, CT: 1, DE: 1, FL: 1, GA: 1,
    HI: 1, ID: 1, IL: 1, IN: 1, IA: 1, KS: 1, KY: 1, LA: 1, ME: 1, MD: 1,
    MA: 1, MI: 1, MN: 1, MS: 1, MO: 1, MT: 1, NE: 1, NV: 1, NH: 1, NJ: 1,
    NM: 1, NY: 1, NC: 1, ND: 1, OH: 1, OK: 1, OR: 1, PA: 1, RI: 1, SC: 1,
    SD: 1, TN: 1, TX: 1, UT: 1, VT: 1, VA: 1, WA: 1, WV: 1, WI: 1, WY: 1,
    DC: 1, PR: 1, VI: 1, GU: 1, AS: 1, MP: 1, AA: 1, AE: 1, AP: 1
  };

  var IRIS_ERROR_DB = [
    {
      code: "IRIS-CSV-001",
      category: "file",
      severity: "blocking",
      portalMessage: "File uploaded must be in CSV format",
      summary: "Excel saved a compressed .xlsx ZIP container (PK\\x03\\x04) or UTF-16 tab file renamed to .csv.",
      rule: "IRS IRIS Portal Upload Gate — Raw MIME & Binary Magic Header Check",
      column: "File Container",
      rootCause: "Renaming an Excel .xlsx workbook to .csv or choosing 'Unicode Text' writes a ZIP archive header (PK 0x50 0x4B) or UTF-16 BOM instead of comma-separated UTF-8 text.",
      fix: "Export directly as raw UTF-8 CSV (.csv) without opening or re-saving in Excel, or generate a spec-locked CSV directly from your Pub 1220 FIRE file in VergeDocs 1099 Converter."
    },
    {
      code: "IRIS-CSV-002",
      category: "portal",
      severity: "blocking",
      portalMessage: "File exceeds the maximum 100 records per CSV upload",
      summary: "IRS IRIS Taxpayer Portal enforces a hard 100-payee ceiling per single CSV file.",
      rule: "IRS Pub. 5717 — IRIS Taxpayer Portal CSV Batch Limit (<= 100 records)",
      column: "Total Data Rows",
      rootCause: "Submitting 101+ payees in one CSV triggers immediate portal rejection. Only A2A XML transmitters can exceed 100 forms in one transmission.",
      fix: "Split the CSV into separate 100-row files, repeating the exact IRIS header row at line 1 of every batch (e.g., 240 payees = 3 batches: 100 + 100 + 40)."
    },
    {
      code: "IRIS-TIN-003",
      category: "tin-zip",
      severity: "blocking",
      portalMessage: "Recipient or Payer TIN must be a valid 9-digit SSN/EIN (dashed or raw 9 digits)",
      summary: "Excel stripped a leading zero (8 digits), invalid punctuation/spacing remained, or an all-zero placeholder was entered.",
      rule: "IRS TY2025/2026 IRIS Template — 9-Digit TIN (XXXXXXXXX, XX-XXXXXXX, or XXX-XX-XXXX)",
      column: "Recipient Taxpayer ID Number / Payer Taxpayer ID Number",
      rootCause: "Numeric auto-formatting in Excel converts '012345678' to 8-digit '12345678'. Misplaced dashes, spaces, or all-zero placeholders ('000000000') fail schema validation.",
      fix: "Restore any stripped leading zero as raw text (9 digits) or use official IRS dashed format (XX-XXXXXXX for EIN, XXX-XX-XXXX for SSN) without re-saving in Excel."
    },
    {
      code: "IRIS-ZIP-004",
      category: "tin-zip",
      severity: "blocking",
      portalMessage: "Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits",
      summary: "Excel truncated leading zeros on MA, NJ, CT, NH, ME, VT, RI, or PR ZIP codes (e.g. 02138 -> 2138).",
      rule: "IRS IRIS Schema — Recipient_ZIP_Code (5, 9, or 12 digits, no hyphens)",
      column: "Recipient_ZIP",
      rootCause: "Opening a CSV in Excel interprets '02138' as integer 2138, causing immediate IRIS rejection on every Northeast vendor.",
      fix: "Remove hyphens from ZIP+4 codes and zero-pad 4-digit US ZIPs back to 5 digits (e.g., '02138') in a plain-text UTF-8 editor or VergeDocs 1099 Converter."
    },
    {
      code: "IRIS-ENC-005",
      category: "file",
      severity: "warning",
      portalMessage: "Invalid UTF-8 encoding or missing/corrupted UTF-8 BOM",
      summary: "Legacy Windows-1252 smart quotes, accented payee names, or corrupted byte sequences.",
      rule: "IRS IRIS Portal — Clean UTF-8 Character Encoding (No Windows-1252 High Bytes)",
      column: "Byte Stream / Encoding",
      rootCause: "ERP exports encoded in ANSI / Windows-1252 emit invalid UTF-8 bytes (0x80-0x9F) for curly quotes, em-dashes, or accented surnames.",
      fix: "Re-encode the file strictly as clean UTF-8 (without stray ANSI bytes) and normalize curly quotes/dashes to plain ASCII."
    },
    {
      code: "IRIS-HDR-006",
      category: "schema",
      severity: "blocking",
      portalMessage: "CSV header row does not match IRS IRIS template specification",
      summary: "Missing, renamed, reordered, or extra columns compared to the official IRS IRIS CSV template.",
      rule: "IRS IRIS Portal — Exact Template Header Contract (Row 1)",
      column: "Row 1 Header",
      rootCause: "Adding notes columns, renaming 'Box 1' headers, or exporting an accounting report instead of the exact IRIS form template breaks column mapping.",
      fix: "Start from the exact IRS IRIS form template headers (Form_Type, Tax_Year, Payer_TIN, Recipient_TIN, Recipient_Name, Address, City, State, ZIP, Box1_Amount, FATCA, Sequence) with zero extra columns."
    },
    {
      code: "IRIS-FAT-007",
      category: "schema",
      severity: "blocking",
      portalMessage: "FATCA filing requirement indicator invalid or shifted column",
      summary: "FATCA indicator contains 'TRUE'/'Yes' or shifted due to an unquoted comma in an earlier column.",
      rule: "IRS IRIS Schema — FATCA Indicator (Blank, 'X', '0', or '1' only)",
      column: "FATCA_Indicator",
      rootCause: "Unquoted commas inside company names (e.g., 'Apex Supply, LLC') shift all downstream columns right by one cell, landing text or numbers inside the FATCA column.",
      fix: "Wrap any text field containing a comma in double quotes and set FATCA strictly to blank (for standard domestic payees) or 'X' / '1' when applicable."
    },
    {
      code: "IRIS-TYR-008",
      category: "schema",
      severity: "blocking",
      portalMessage: "Tax Year is missing, non-numeric, or invalid for IRIS schema",
      summary: "2-digit year ('26'), blank year, or out-of-window tax year value.",
      rule: "IRS IRIS Schema — 4-Digit Tax Year (2022–2026)",
      column: "Tax_Year",
      rootCause: "Date formatting in spreadsheets turns '2026' into '26' or '01/01/2026', failing 4-digit integer schema validation.",
      fix: "Populate Tax_Year strictly as a 4-digit year string (e.g., '2026') on every data row."
    },
    {
      code: "IRIS-STA-009",
      category: "tin-zip",
      severity: "blocking",
      portalMessage: "Recipient State Code invalid or does not match USPS 2-letter table",
      summary: "Full state names ('California'), lowercase codes, or unrecognized abbreviations.",
      rule: "IRS Pub. 5717 — 2-Letter Uppercase USPS State/Territory Code",
      column: "Recipient_State",
      rootCause: "Vendor masters frequently store 'Mass.', 'Calif', 'Texas', or trailing whitespace instead of strict 2-character USPS abbreviations.",
      fix: "Normalize every domestic Recipient_State value to a valid uppercase 2-letter USPS code (e.g., MA, CA, TX, NY, PR)."
    },
    {
      code: "IRIS-AMT-010",
      category: "schema",
      severity: "blocking",
      portalMessage: "Monetary amount contains currency symbols, commas, or invalid negative format",
      summary: "Dollar signs ('$4,500.00'), thousands commas, or negative values ('-$120.00' / '(120.00)').",
      rule: "IRS IRIS Schema — Unsigned Decimal Amount (e.g., 4500.00)",
      column: "Box1_Amount / Payment Columns",
      rootCause: "Accounting-formatted currency strings include '$', ',', or parentheses for credits, which IRIS rejects as non-numeric.",
      fix: "Format all Box amounts as plain non-negative decimals with two decimal places and no '$' or commas (e.g., 4500.00)."
    },
    {
      code: "IRIS-DUP-011",
      category: "portal",
      severity: "blocking",
      portalMessage: "Duplicate Payee Sequence / Account Number detected in submission",
      summary: "Two rows share the same Payee Sequence or identical Payer + Recipient TIN + Account Number key.",
      rule: "IRS IRIS Portal — Unique Record Sequence / Account Number per Batch",
      column: "Sequence_Number / Account_Number",
      rootCause: "Merging two ERP exports without re-sequencing creates duplicate sequence IDs or accidental double-filing of the same contractor.",
      fix: "Deduplicate repeated payees or assign distinct Account Numbers and strictly sequential Payee Sequence numbers (1..N)."
    },
    {
      code: "IRIS-PAY-012",
      category: "portal",
      severity: "blocking",
      portalMessage: "Payer TIN / Transmitter Control Code (TCC) mismatch — legacy FIRE TCC rejected",
      summary: "Attempting to file in IRIS using a retired IRS FIRE TCC after Nov 19, 2026.",
      rule: "IRS IRIS Transition Rule — Dedicated IRIS TCC Required (FIRE TCCs Void)",
      column: "Transmitter / TCC",
      rootCause: "IRS FIRE permanently closed on November 19, 2026 and legacy FIRE TCCs do not migrate into the IRIS Taxpayer Portal or A2A channel.",
      fix: "Apply for a free IRIS Taxpayer Portal TCC at irs.gov/iris (approval typically takes 2–4 weeks) and pair it with validated IRIS CSV batches."
    },
    {
      code: "IRIS-NAM-013",
      category: "schema",
      severity: "warning",
      portalMessage: "Recipient Name contains prohibited characters or exceeds 40-character field width",
      summary: "Embedded newlines, tabs, ampersand issues, or truncated names over 40 characters.",
      rule: "IRS IRIS Schema — Payee Name Character Set & 40-Char Limit",
      column: "Recipient_Name",
      rootCause: "Copy-pasting vendor records from PDFs or CRMs injects line breaks, control characters, or overly long DBA strings.",
      fix: "Trim whitespace, remove control characters/newlines, and keep each Recipient Name line within 40 clean ASCII characters."
    },
    {
      code: "IRIS-COR-014",
      category: "portal",
      severity: "warning",
      portalMessage: "Corrected return indicator requires Original Receipt ID & Record Sequence",
      summary: "Marking a CSV row as Corrected without referencing the original IRIS Receipt ID.",
      rule: "IRS IRIS Corrections — Original Receipt ID Linkage Required",
      column: "Corrected_Indicator",
      rootCause: "Uploading a corrected 1099 CSV without linking it to the accepted IRIS Receipt ID causes the portal to treat it as an invalid orphan correction.",
      fix: "Submit corrections using the IRIS Portal correction workflow linked to the original accepted Receipt ID, or set Corrected_Indicator blank for original filings."
    },
    {
      code: "IRIS-CFS-015",
      category: "portal",
      severity: "warning",
      portalMessage: "Combined Federal/State Filing (CF/SF) state code unsupported for form type",
      summary: "Selecting CF/SF forwarding for a state that does not participate in CF/SF for 1099-NEC.",
      rule: "IRS Pub. 5717 — CF/SF Participating State Matrix",
      column: "CF_SF_State",
      rootCause: "Several states require direct state portal uploads for 1099-NEC even when they participate in CF/SF for 1099-MISC.",
      fix: "Verify your state's TY 2026 CF/SF participation table before enabling CF/SF columns, and file non-participating states directly."
    },
    {
      code: "IRIS-EMP-016",
      category: "file",
      severity: "warning",
      portalMessage: "Trailing empty rows or malformed CRLF line endings detected in CSV",
      summary: "Blank comma-only lines (',,,,,,,,,') left at the bottom of Excel-edited CSV files.",
      rule: "IRS IRIS Portal — Clean EOF Without Empty Delimiter Rows",
      column: "End of File",
      rootCause: "Deleting rows in Excel clears cell contents without deleting the row range, writing blank rows full of commas at EOF that fail required-field checks.",
      fix: "Strip trailing empty rows and normalize line endings cleanly before uploading to irs.gov/iris."
    }
  ];

  var SAMPLE_BROKEN_CSV = [
    "Form_Type,Tax_Year,Payer_TIN,Recipient_TIN,Recipient_Name,Recipient_Address,Recipient_City,Recipient_State,Recipient_ZIP,Box1_Amount,FATCA_Indicator,Sequence_Number",
    "1099-NEC,2026,842910451,48219034,Harborview Electrical LLC,142 Beacon St,Boston,MA,2138,14250.00,,1",
    "1099-NEC,2026,842910451,12-3456789,Summit Mechanical Services,880 Oak Ave,Newark,NJ,7102,$8,400.00,,2",
    "1099-NEC,26,842910451,391048271,Redwood Drafting & Design,410 Pine Rd,Sacramento,Calif,95814,-450.00,TRUE,3",
    "1099-NEC,2026,842910451,618293045,Northstar Logistics Consulting Group International LLC,215 River Blvd,Austin,TX,78701,22600.00,,3",
    "1099-NEC,2026,842910451,000000000,,901 Cedar Way,Denver,CO,80202,3150.50,,5",
    "1099-NEC,2026,842910451,739182645,Granite Peak Engineering,55 Main St,Manchester,NH,03101,9800.00,,6",
    ",,,,,,,,,,,"
  ].join("\r\n");

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /* RFC 4180 compliant CSV parser (pure client-side) */
  function parseCsvText(text) {
    var rows = [];
    var row = [];
    var field = "";
    var inQuotes = false;
    var i = 0;
    var len = text.length;

    while (i < len) {
      var ch = text.charAt(i);
      if (inQuotes) {
        if (ch === '"') {
          if (i + 1 < len && text.charAt(i + 1) === '"') {
            field += '"';
            i += 2;
          } else {
            inQuotes = false;
            i += 1;
          }
        } else {
          field += ch;
          i += 1;
        }
      } else {
        if (ch === '"' && field.length === 0) {
          inQuotes = true;
          i += 1;
        } else if (ch === ",") {
          row.push(field);
          field = "";
          i += 1;
        } else if (ch === "\r") {
          row.push(field);
          rows.push(row);
          row = [];
          field = "";
          if (i + 1 < len && text.charAt(i + 1) === "\n") {
            i += 2;
          } else {
            i += 1;
          }
        } else if (ch === "\n") {
          row.push(field);
          rows.push(row);
          row = [];
          field = "";
          i += 1;
        } else {
          field += ch;
          i += 1;
        }
      }
    }
    if (field.length > 0 || row.length > 0) {
      row.push(field);
      rows.push(row);
    }
    return rows;
  }

  function normalizeHeaderName(raw) {
    return String(raw == null ? "" : raw)
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
  }

  function findColumnIndex(headers, patterns, excludePatterns) {
    var excludes = Array.isArray(excludePatterns) ? excludePatterns : [];
    for (var p = 0; p < patterns.length; p++) {
      var rx = patterns[p];
      for (var i = 0; i < headers.length; i++) {
        var norm = normalizeHeaderName(headers[i]);
        if (!norm) continue;
        var excluded = false;
        for (var e = 0; e < excludes.length; e++) {
          if (excludes[e].test(norm)) {
            excluded = true;
            break;
          }
        }
        if (excluded) continue;
        if (rx.test(norm)) return i;
      }
    }
    return -1;
  }

  function maskTinValue(rawVal, hintType) {
    var s = String(rawVal == null ? "" : rawVal).trim();
    if (!s || s === "(blank)") return "(blank)";
    /* Idempotent if value was already masked */
    if (/^\*{2,}/.test(s)) return s;
    var digits = s.replace(/\D/g, "");
    if (digits.length === 0) {
      return s.length > 24 ? (s.slice(0, 24) + "...") : s;
    }
    if (digits.length <= 4) {
      return "**** (" + digits.length + " digit" + (digits.length === 1 ? "" : "s") + ")";
    }
    var last4 = digits.slice(-4);
    var upperHint = String(hintType || "").trim().toUpperCase();
    if (/^[0-9]{3}-[0-9]{2}-[0-9]{4}$/.test(s)) {
      return "***-**-" + last4;
    }
    if (/^[0-9]{2}-[0-9]{7}$/.test(s)) {
      return "**-***" + last4;
    }
    if (/^[0-9]{9}$/.test(s)) {
      if (upperHint === "EIN" || upperHint === "1") return "**-***" + last4;
      if (upperHint === "SSN" || upperHint === "ITIN" || upperHint === "ATIN" || upperHint === "2") return "***-**-" + last4;
      return "***-**-" + last4;
    }
    if (/^[0-9]{8}$/.test(s)) {
      return "****" + last4 + " (8 digits)";
    }
    /* Preserve non-digit punctuation shape while masking every digit except the last 4 */
    var digitsToMask = digits.length - 4;
    var maskedSoFar = 0;
    var out = "";
    for (var i = 0; i < s.length; i++) {
      var ch = s.charAt(i);
      if (ch >= "0" && ch <= "9") {
        if (maskedSoFar < digitsToMask) {
          out += "*";
          maskedSoFar++;
        } else {
          out += ch;
        }
      } else {
        out += ch;
      }
    }
    return out;
  }

  function validateIrisTin(rawVal, tinTypeHint) {
    var val = String(rawVal == null ? "" : rawVal).trim();
    var digits = val.replace(/\D/g, "");
    var upperType = String(tinTypeHint || "").trim().toUpperCase();
    var isRaw9 = /^[0-9]{9}$/.test(val);
    var isEinDashed = /^[0-9]{2}-[0-9]{7}$/.test(val);
    var isSsnDashed = /^[0-9]{3}-[0-9]{2}-[0-9]{4}$/.test(val);
    var isPlaceholder = digits === "000000000" || digits === "999999999";

    if (!val) {
      return {
        ok: false,
        kind: "blank",
        digits: "",
        masked: "(blank)"
      };
    }
    if (/^[0-9]{8}$/.test(val)) {
      return {
        ok: false,
        kind: "stripped_zero",
        digits: digits,
        masked: maskTinValue(val, upperType)
      };
    }
    if ((isRaw9 || isEinDashed || isSsnDashed) && !isPlaceholder) {
      if ((upperType === "EIN" || upperType === "1") && isSsnDashed) {
        return {
          ok: false,
          kind: "dash_mismatch_ein",
          digits: digits,
          masked: maskTinValue(val, "EIN")
        };
      }
      if ((upperType === "SSN" || upperType === "ITIN" || upperType === "ATIN" || upperType === "2") && isEinDashed) {
        return {
          ok: false,
          kind: "dash_mismatch_ssn",
          digits: digits,
          masked: maskTinValue(val, "SSN")
        };
      }
      return {
        ok: true,
        kind: "valid",
        digits: digits,
        masked: maskTinValue(val, upperType)
      };
    }
    return {
      ok: false,
      kind: isPlaceholder ? "placeholder" : "invalid",
      digits: digits,
      masked: maskTinValue(val, upperType)
    };
  }

  function isTinColumnName(colName) {
    var norm = normalizeHeaderName(colName);
    if (/(?:^|_)type$/.test(norm)) return false;
    return /(?:tin|ssn|ein|taxpayer_id)/.test(norm);
  }

  function analyzeCsvBytes(uint8, fileName) {
    var t0 = performance.now();
    var issues = [];
    var checks = [];
    var hasUtf8Bom = uint8.length >= 3 && uint8[0] === 0xEF && uint8[1] === 0xBB && uint8[2] === 0xBF;
    var isZipContainer = uint8.length >= 4 && uint8[0] === 0x50 && uint8[1] === 0x4B && uint8[2] === 0x03 && uint8[3] === 0x04;
    var isUtf16 = uint8.length >= 2 && ((uint8[0] === 0xFF && uint8[1] === 0xFE) || (uint8[0] === 0xFE && uint8[1] === 0xFF));

    if (isZipContainer) {
      issues.push({
        row: 1,
        column: "File Container",
        code: "IRIS-CSV-001",
        severity: "blocking",
        rule: "File uploaded must be in CSV format (PK\\x03\\x04 Excel ZIP signature detected)",
        found: "PK ZIP / .xlsx binary",
        fix: "Export as plain UTF-8 .csv — do not rename an .xlsx workbook to .csv."
      });
      checks.push({
        status: "fail",
        title: "IRIS-CSV-001: Binary Excel/ZIP Container Detected",
        detail: "File starts with PK\\x03\\x04 (.xlsx ZIP archive). IRS IRIS will immediately reject with 'File uploaded must be in CSV format'."
      });
      return {
        fileName: fileName,
        totalRows: 0,
        batchesNeeded: 0,
        blockingCount: 1,
        warningCount: 0,
        checks: checks,
        issues: issues,
        elapsedMs: Math.max(1, Math.round(performance.now() - t0))
      };
    }

    var encodingWarning = false;
    var decodedText = "";
    if (isUtf16) {
      encodingWarning = true;
      issues.push({
        row: 1,
        column: "Encoding",
        code: "IRIS-ENC-005",
        severity: "blocking",
        rule: "UTF-16 BOM detected — IRS IRIS requires clean UTF-8 CSV",
        found: "UTF-16 BOM",
        fix: "Save as UTF-8 CSV (comma-delimited), not Excel 'Unicode Text'."
      });
      decodedText = new TextDecoder("utf-16le", { fatal: false }).decode(uint8);
    } else {
      try {
        decodedText = new TextDecoder("utf-8", { fatal: true }).decode(hasUtf8Bom ? uint8.subarray(3) : uint8);
      } catch (e) {
        encodingWarning = true;
        decodedText = new TextDecoder("windows-1252", { fatal: false }).decode(uint8);
        issues.push({
          row: 1,
          column: "Encoding",
          code: "IRIS-ENC-005",
          severity: "warning",
          rule: "Invalid UTF-8 byte sequence (ANSI / Windows-1252 characters detected)",
          found: "Non-UTF-8 bytes",
          fix: "Convert file encoding to clean UTF-8 and replace smart quotes with plain ASCII."
        });
      }
    }

    checks.push({
      status: encodingWarning ? "warn" : "pass",
      title: encodingWarning ? "Encoding Check: Non-Standard Bytes Flagged" : "UTF-8 CSV Container Valid",
      detail: encodingWarning
        ? "File contains non-UTF-8 bytes or UTF-16 BOM. Re-save as clean UTF-8 CSV before uploading to irs.gov/iris."
        : (hasUtf8Bom ? "Clean UTF-8 with BOM detected (valid plain CSV container)." : "Clean plain UTF-8 CSV detected (no binary .xlsx PK signature).")
    });

    var rows = parseCsvText(decodedText);
    if (rows.length === 0) {
      issues.push({
        row: 1,
        column: "File",
        code: "IRIS-HDR-006",
        severity: "blocking",
        rule: "Empty CSV file — header row and at least 1 payee record required",
        found: "0 bytes",
        fix: "Export a valid IRS IRIS CSV containing row 1 headers and 1–100 payee rows."
      });
      return {
        fileName: fileName,
        totalRows: 0,
        batchesNeeded: 0,
        blockingCount: issues.length,
        warningCount: 0,
        checks: checks,
        issues: issues,
        elapsedMs: Math.max(1, Math.round(performance.now() - t0))
      };
    }

    var headers = rows[0];
    var expectedCols = headers.length;
    var EXCLUDE_TYPE_COL = [/(?:^|_)type$/];
    var colIdx = {
      formType: findColumnIndex(headers, [/^form_?type$/, /^form$/]),
      taxYear: findColumnIndex(headers, [/^tax_?year$/, /^year$/, /^ty$/]),
      payerTinType: findColumnIndex(headers, [/^payer_?tin_?type$/, /^payer_?taxpayer_?id(?:entification)?_?type$/, /^filer_?tin_?type$/]),
      payerTin: findColumnIndex(
        headers,
        [
          /^payer_?taxpayer_?id(?:entification)?_?(?:number|num|no)?$/,
          /^payer_?tin$/,
          /^payer_?ein$/,
          /^filer_?tin$/,
          /^payer_?id$/
        ],
        EXCLUDE_TYPE_COL
      ),
      recipTinType: findColumnIndex(headers, [/^recipient_?tin_?type$/, /^payee_?tin_?type$/, /^recipient_?taxpayer_?id(?:entification)?_?type$/]),
      recipTin: findColumnIndex(
        headers,
        [
          /^recipient_?taxpayer_?id(?:entification)?_?(?:number|num|no)?$/,
          /^recipient_?tin$/,
          /^payee_?tin$/,
          /^recipient_?ssn$/,
          /^payee_?ssn$/,
          /^ssn$/,
          /^tin$/
        ],
        EXCLUDE_TYPE_COL
      ),
      recipName: findColumnIndex(
        headers,
        [
          /^recipient_?business_?name(?:_?line_?1)?$/,
          /^recipient_?name(?:_?line_?1)?$/,
          /^recipient_?last_?name$/,
          /^recipient_?first_?name$/,
          /^payee_?name(?:_?line_?1)?$/,
          /^business_?name$/,
          /^name$/
        ],
        EXCLUDE_TYPE_COL
      ),
      state: findColumnIndex(headers, [/^recipient_?state(?:_?code)?$/, /^payee_?state(?:_?code)?$/, /^state(?:_?code)?$/]),
      zip: findColumnIndex(
        headers,
        [
          /^recipient_?zip(?:_?postal)?_?(?:code)?$/,
          /^payee_?zip(?:_?postal)?_?(?:code)?$/,
          /^zip_?postal_?code$/,
          /^postal_?code$/,
          /^zip(?:_?code)?$/
        ]
      ),
      amount: findColumnIndex(headers, [/^box_?1(?:_|$)/, /nonemployee/, /compensation/, /^box1_?amount$/, /^amount$/, /_amount$/]),
      fatca: findColumnIndex(headers, [/fatca/]),
      seq: findColumnIndex(headers, [/^sequence(?:_?num(?:ber)?)?$/, /^seq(?:_?num)?$/, /^account_?num(?:ber)?$/, /^record_?id$/])
    };

    var missingCore = [];
    if (colIdx.recipTin === -1) missingCore.push("Recipient_TIN");
    if (colIdx.recipName === -1) missingCore.push("Recipient_Name");
    if (colIdx.zip === -1) missingCore.push("Recipient_ZIP");
    if (colIdx.amount === -1) missingCore.push("Box1_Amount");

    if (missingCore.length > 0) {
      issues.push({
        row: 1,
        column: "Row 1 Header",
        code: "IRIS-HDR-006",
        severity: "blocking",
        rule: "CSV header row missing required IRS IRIS columns: " + missingCore.join(", "),
        found: headers.slice(0, 5).join(", "),
        fix: "Use the official IRS IRIS CSV template headers (Form_Type, Tax_Year, Payer_TIN, Recipient_TIN, Recipient_Name, Recipient_State, Recipient_ZIP, Box1_Amount, FATCA_Indicator, Sequence_Number)."
      });
      checks.push({
        status: "fail",
        title: "IRIS-HDR-006: Missing Required Header Columns",
        detail: "Could not locate: " + missingCore.join(", ") + "."
      });
    } else {
      checks.push({
        status: "pass",
        title: "Header Schema Matched (" + expectedCols + " columns)",
        detail: "Located core IRIS columns: TIN, Payee Name, State/ZIP, and Payment Box."
      });
    }

    var dataRows = 0;
    var emptyRows = 0;
    var seenSeq = {};
    var seenTinAmt = {};

    for (var r = 1; r < rows.length; r++) {
      var cells = rows[r];
      var rowNum = r + 1;
      var allBlank = true;
      for (var c = 0; c < cells.length; c++) {
        if (cells[c].trim() !== "") {
          allBlank = false;
          break;
        }
      }
      if (allBlank) {
        emptyRows += 1;
        issues.push({
          row: rowNum,
          column: "Entire Row",
          code: "IRIS-EMP-016",
          severity: "warning",
          rule: "Trailing empty / comma-only row detected (Excel blank range artifact)",
          found: "(blank commas)",
          fix: "Delete trailing empty rows before uploading to the IRS IRIS Portal."
        });
        continue;
      }

      dataRows += 1;

      if (cells.length !== expectedCols) {
        issues.push({
          row: rowNum,
          column: "Column Alignment",
          code: "IRIS-FAT-007",
          severity: "blocking",
          rule: "Column count mismatch (" + cells.length + " cols vs " + expectedCols + " header cols) — likely unquoted comma or currency comma shifting FATCA/amount fields",
          found: cells.length + " columns",
          fix: "Remove commas from dollar amounts (e.g., 8400.00) and wrap text fields with commas in double quotes."
        });
      }

      /* Tax Year */
      if (colIdx.taxYear !== -1 && colIdx.taxYear < cells.length) {
        var ty = cells[colIdx.taxYear].trim();
        if (!/^(202[2-6])$/.test(ty)) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.taxYear] || "Tax_Year",
            code: "IRIS-TYR-008",
            severity: "blocking",
            rule: "Tax Year must be a 4-digit valid IRIS filing year (e.g., 2026)",
            found: ty || "(blank)",
            fix: "Replace '" + (ty || "") + "' with 4-digit year '2026'."
          });
        }
      }

      /* Payer TIN Type (if present) */
      var payerTinTypeVal = "";
      if (colIdx.payerTinType !== -1 && colIdx.payerTinType < cells.length) {
        payerTinTypeVal = cells[colIdx.payerTinType].trim();
        if (payerTinTypeVal && !/^(EIN|SSN|ITIN|ATIN|1|2)$/i.test(payerTinTypeVal)) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.payerTinType] || "Payer TIN Type",
            code: "IRIS-HDR-006",
            severity: "blocking",
            rule: "Payer TIN Type must be 'EIN' or 'SSN' (per IRS IRIS template)",
            found: payerTinTypeVal,
            fix: "Set Payer TIN Type to 'EIN' (business) or 'SSN' (sole proprietor)."
          });
        }
      }

      /* Payer TIN (supports both dashed XX-XXXXXXX / XXX-XX-XXXX and raw 9 digits; ALWAYS masked in issues/reports) */
      if (colIdx.payerTin !== -1 && colIdx.payerTin < cells.length) {
        var ptinRaw = cells[colIdx.payerTin].trim();
        var ptinCheck = validateIrisTin(ptinRaw, payerTinTypeVal || "EIN");
        if (!ptinCheck.ok) {
          var ptinRule = "Payer TIN/EIN must be 9 numeric digits or standard IRS dashed format (XX-XXXXXXX / XXX-XX-XXXX)";
          var ptinFix = "Enter a valid 9-digit EIN/SSN (raw 9 digits or dashed XX-XXXXXXX / XXX-XX-XXXX).";
          if (ptinCheck.kind === "stripped_zero") {
            ptinRule = "Payer TIN has 8 digits — Excel stripped a leading zero";
            ptinFix = "Pad leading zero back to 9 digits (0" + ptinCheck.masked.replace(/\s*\(8 digits\)$/, "") + ") and store as text.";
          } else if (ptinCheck.kind === "dash_mismatch_ein") {
            ptinRule = "Payer TIN uses SSN-style dashes (XXX-XX-XXXX) while Payer TIN Type is EIN";
            ptinFix = "Format EIN as XX-XXXXXXX or raw 9 digits without spaces.";
          } else if (ptinCheck.kind === "dash_mismatch_ssn") {
            ptinRule = "Payer TIN uses EIN-style dashes (XX-XXXXXXX) while Payer TIN Type is SSN";
            ptinFix = "Format SSN as XXX-XX-XXXX or raw 9 digits without spaces.";
          } else if (ptinCheck.kind === "placeholder") {
            ptinRule = "Payer TIN cannot be an all-zero or all-nine placeholder";
          }
          issues.push({
            row: rowNum,
            column: headers[colIdx.payerTin] || "Payer_TIN",
            code: "IRIS-TIN-003",
            severity: "blocking",
            rule: ptinRule,
            found: ptinCheck.masked,
            fix: ptinFix
          });
        }
      }

      /* Recipient TIN Type (if present) */
      var recipTinTypeVal = "";
      if (colIdx.recipTinType !== -1 && colIdx.recipTinType < cells.length) {
        recipTinTypeVal = cells[colIdx.recipTinType].trim();
        if (recipTinTypeVal && !/^(EIN|SSN|ITIN|ATIN|1|2)$/i.test(recipTinTypeVal)) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.recipTinType] || "Recipient TIN Type",
            code: "IRIS-HDR-006",
            severity: "blocking",
            rule: "Recipient TIN Type must be 'EIN', 'SSN', 'ITIN', or 'ATIN'",
            found: recipTinTypeVal,
            fix: "Set Recipient TIN Type to 'EIN' or 'SSN' matching Form W-9."
          });
        }
      }

      /* Recipient TIN (supports both dashed and raw 9 digits; ALWAYS masked before constructing issue/HTML) */
      var rtinDigits = "";
      var rtinMasked = "";
      if (colIdx.recipTin !== -1 && colIdx.recipTin < cells.length) {
        var rtinRaw = cells[colIdx.recipTin].trim();
        var rtinCheck = validateIrisTin(rtinRaw, recipTinTypeVal);
        rtinDigits = rtinCheck.ok ? rtinCheck.digits : "";
        rtinMasked = rtinCheck.masked;
        if (!rtinCheck.ok) {
          if (rtinCheck.kind === "stripped_zero") {
            issues.push({
              row: rowNum,
              column: headers[colIdx.recipTin] || "Recipient_TIN",
              code: "IRIS-TIN-003",
              severity: "blocking",
              rule: "Recipient TIN has 8 digits — Excel stripped a leading zero",
              found: rtinCheck.masked,
              fix: "Pad leading zero back to 9 digits (0" + rtinCheck.masked.replace(/\s*\(8 digits\)$/, "") + ") and store column as text."
            });
          } else if (rtinCheck.kind === "dash_mismatch_ein") {
            issues.push({
              row: rowNum,
              column: headers[colIdx.recipTin] || "Recipient_TIN",
              code: "IRIS-TIN-003",
              severity: "blocking",
              rule: "Recipient TIN uses SSN dashes (XXX-XX-XXXX) while Recipient TIN Type is EIN",
              found: rtinCheck.masked,
              fix: "Format EIN as XX-XXXXXXX or raw 9 digits (no spaces)."
            });
          } else if (rtinCheck.kind === "dash_mismatch_ssn") {
            issues.push({
              row: rowNum,
              column: headers[colIdx.recipTin] || "Recipient_TIN",
              code: "IRIS-TIN-003",
              severity: "blocking",
              rule: "Recipient TIN uses EIN dashes (XX-XXXXXXX) while Recipient TIN Type is SSN",
              found: rtinCheck.masked,
              fix: "Format SSN as XXX-XX-XXXX or raw 9 digits (no spaces)."
            });
          } else {
            var suggestedTin = rtinCheck.digits.length === 9 && rtinCheck.kind !== "placeholder"
              ? "Reformat as 9 digits or official dashed EIN (XX-XXXXXXX) / SSN (XXX-XX-XXXX) — last 4: " + rtinCheck.digits.slice(-4) + "."
              : "Enter valid 9-digit SSN/EIN (raw 9 digits or official dashed format, no placeholders).";
            issues.push({
              row: rowNum,
              column: headers[colIdx.recipTin] || "Recipient_TIN",
              code: "IRIS-TIN-003",
              severity: "blocking",
              rule: rtinCheck.kind === "placeholder"
                ? "Recipient TIN cannot be an all-zero or all-nine placeholder"
                : "Recipient TIN must be 9 numeric digits or standard IRS dashed format (XX-XXXXXXX / XXX-XX-XXXX)",
              found: rtinCheck.masked,
              fix: suggestedTin
            });
          }
        }
      }

      /* Recipient Name */
      if (colIdx.recipName !== -1 && colIdx.recipName < cells.length) {
        var rname = cells[colIdx.recipName].trim();
        if (!rname) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.recipName] || "Recipient_Name",
            code: "IRIS-NAM-013",
            severity: "blocking",
            rule: "Recipient Name is blank (required by IRS IRIS schema)",
            found: "(blank)",
            fix: "Populate legal Payee / Business Name from Form W-9."
          });
        } else if (rname.length > 40) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.recipName] || "Recipient_Name",
            code: "IRIS-NAM-013",
            severity: "warning",
            rule: "Recipient Name exceeds 40 characters (" + rname.length + " chars) — may truncate on IRIS",
            found: rname.slice(0, 32) + "...",
            fix: "Abbreviate or split overflow into Name Line 2 (<= 40 chars)."
          });
        }
      }

      /* State */
      if (colIdx.state !== -1 && colIdx.state < cells.length) {
        var st = cells[colIdx.state].trim();
        if (!VALID_US_STATES[st]) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.state] || "Recipient_State",
            code: "IRIS-STA-009",
            severity: "blocking",
            rule: "Recipient State must be an uppercase 2-letter USPS code",
            found: st || "(blank)",
            fix: st.toUpperCase().indexOf("CAL") === 0 ? "Replace with 'CA'." : "Replace with valid 2-letter uppercase USPS state code (e.g., MA, NY, CA)."
          });
        }
      }

      /* ZIP */
      if (colIdx.zip !== -1 && colIdx.zip < cells.length) {
        var zip = cells[colIdx.zip].trim();
        if (/^[0-9]{4}$/.test(zip)) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.zip] || "Recipient_ZIP",
            code: "IRIS-ZIP-004",
            severity: "blocking",
            rule: "Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits (Excel stripped leading zero)",
            found: zip,
            fix: "Pad leading zero to 5 digits: '0" + zip + "'."
          });
        } else if (!/^([0-9]{5}|[0-9]{9}|[0-9]{12})$/.test(zip)) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.zip] || "Recipient_ZIP",
            code: "IRIS-ZIP-004",
            severity: "blocking",
            rule: "Recipient ZIP/Postal Code must be exactly 5, 9 or 12 numeric digits",
            found: zip || "(blank)",
            fix: "Strip hyphens and enter 5 or 9 numeric digits (e.g., 02138)."
          });
        }
      }

      /* Amount */
      if (colIdx.amount !== -1 && colIdx.amount < cells.length) {
        var amt = cells[colIdx.amount].trim();
        if (amt !== "" && !/^[0-9]+(\.[0-9]{1,2})?$/.test(amt)) {
          var isNeg = amt.indexOf("-") !== -1 || (amt.indexOf("(") !== -1 && amt.indexOf(")") !== -1);
          var cleanedAmt = amt.replace(/[$,\s()]/g, "").replace(/^-/, "");
          issues.push({
            row: rowNum,
            column: headers[colIdx.amount] || "Box1_Amount",
            code: "IRIS-AMT-010",
            severity: "blocking",
            rule: isNeg
              ? "Negative monetary amount rejected by IRS IRIS schema"
              : "Monetary amount contains currency symbols or commas",
            found: amt,
            fix: isNeg
              ? "IRS 1099 boxes cannot be negative — net credits or issue a Corrected return (0.00)."
              : "Format as plain decimal without '$' or commas (e.g., " + (cleanedAmt || "0.00") + ")."
          });
        }
      }

      /* FATCA */
      if (colIdx.fatca !== -1 && colIdx.fatca < cells.length) {
        var fatca = cells[colIdx.fatca].trim();
        if (fatca !== "" && !/^(X|x|0|1)$/.test(fatca)) {
          issues.push({
            row: rowNum,
            column: headers[colIdx.fatca] || "FATCA_Indicator",
            code: "IRIS-FAT-007",
            severity: "blocking",
            rule: "FATCA indicator must be blank, 'X', '0', or '1' (invalid value or shifted column)",
            found: fatca,
            fix: "Replace '" + fatca + "' with 'X' (if FATCA applies) or leave blank."
          });
        }
      }

      /* Sequence / Duplicate Detection */
      if (colIdx.seq !== -1 && colIdx.seq < cells.length) {
        var seqVal = cells[colIdx.seq].trim();
        if (seqVal) {
          if (seenSeq[seqVal]) {
            issues.push({
              row: rowNum,
              column: headers[colIdx.seq] || "Sequence_Number",
              code: "IRIS-DUP-011",
              severity: "blocking",
              rule: "Duplicate Payee Sequence '" + seqVal + "' (already used on row " + seenSeq[seqVal] + ")",
              found: seqVal,
              fix: "Assign a unique sequential number (e.g., " + dataRows + ") or remove duplicate payee."
            });
          } else {
            seenSeq[seqVal] = rowNum;
          }
        }
      } else if (rtinDigits && /^[0-9]{9}$/.test(rtinDigits)) {
        if (seenTinAmt[rtinDigits]) {
          issues.push({
            row: rowNum,
            column: (colIdx.recipTin !== -1 && headers[colIdx.recipTin]) ? headers[colIdx.recipTin] : "Recipient_TIN",
            code: "IRIS-DUP-011",
            severity: "warning",
            rule: "Duplicate Recipient TIN detected (also on row " + seenTinAmt[rtinDigits] + ") — ensure distinct Account Numbers",
            found: rtinMasked || maskTinValue(rtinDigits),
            fix: "Combine payments for the same vendor or populate unique Account Numbers."
          });
        } else {
          seenTinAmt[rtinDigits] = rowNum;
        }
      }
    }

    var batchesNeeded = dataRows > 0 ? Math.ceil(dataRows / 100) : 0;
    if (dataRows > 100) {
      issues.unshift({
        row: 1,
        column: "Total Rows",
        code: "IRIS-CSV-002",
        severity: "blocking",
        rule: "File exceeds the maximum 100 records per IRS IRIS Taxpayer Portal CSV upload (" + dataRows + " payees found)",
        found: dataRows + " rows",
        fix: "Split into " + batchesNeeded + " separate 100-row CSV batches (repeating the header row in each)."
      });
      checks.push({
        status: "fail",
        title: "IRIS-CSV-002: Exceeds 100-Row Portal Limit (" + dataRows + " Payees)",
        detail: "Must be split into " + batchesNeeded + " validated 100-row portal CSV batches."
      });
    } else {
      checks.push({
        status: "pass",
        title: "Portal Batch Limit Passed (" + dataRows + " / 100 Rows)",
        detail: "Fits inside a single IRS IRIS Taxpayer Portal CSV upload."
      });
    }

    var blockingCount = 0;
    var warningCount = 0;
    for (var k = 0; k < issues.length; k++) {
      if (issues[k].severity === "blocking") blockingCount++;
      else warningCount++;
    }

    checks.push({
      status: blockingCount > 0 ? "fail" : (warningCount > 0 ? "warn" : "pass"),
      title: blockingCount > 0
        ? blockingCount + " Blocking IRIS Rejection(s) Caught"
        : (warningCount > 0 ? warningCount + " Non-Blocking Warning(s) Found" : "Zero Schema Rejections Found"),
      detail: blockingCount > 0
        ? "Fix all blocking errors below before uploading to irs.gov/iris."
        : (emptyRows > 0 ? "Clean up trailing blank rows for safest upload." : "All inspected TINs, ZIPs, States, Tax Years, and amounts satisfy IRIS rules.")
    });

    return {
      fileName: fileName,
      totalRows: dataRows,
      batchesNeeded: batchesNeeded,
      blockingCount: blockingCount,
      warningCount: warningCount,
      checks: checks,
      issues: issues,
      elapsedMs: Math.max(1, Math.round(performance.now() - t0))
    };
  }

  function buildComplianceReportHtml(result) {
    var nowStr = new Date().toISOString().slice(0, 19).replace("T", " ") + " UTC";
    var rowsHtml = result.issues.length === 0
      ? '<tr><td colspan="6" style="padding:14px;color:#0E5A3C;font-weight:600;">PASS — Zero blocking errors or warnings detected.</td></tr>'
      : result.issues.map(function (iss) {
          var badgeBg = iss.severity === "blocking" ? "#FEE4E2" : "#FEF0C7";
          var badgeColor = iss.severity === "blocking" ? "#B42318" : "#93500A";
          var safeFound = isTinColumnName(iss.column) ? maskTinValue(iss.found) : iss.found;
          return [
            "<tr>",
            "<td>Row " + escHtml(iss.row) + "</td>",
            "<td><code>" + escHtml(iss.column) + "</code></td>",
            '<td><span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:' + badgeBg + ";color:" + badgeColor + ';">' + escHtml(iss.code) + "</span></td>",
            "<td>" + escHtml(iss.rule) + "</td>",
            "<td><code>" + escHtml(safeFound) + "</code></td>",
            "<td>" + escHtml(iss.fix) + "</td>",
            "</tr>"
          ].join("");
        }).join("\n");

    return [
      "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
      "<title>IRS IRIS Pre-Flight Compliance Check Report — " + escHtml(result.fileName) + "</title>",
      "<style>",
      "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#F6F8F7;color:#0B1411;margin:0;padding:32px;line-height:1.55;}",
      ".wrap{max-width:980px;margin:0 auto;background:#fff;border:1px solid #CBD5D0;border-radius:12px;overflow:hidden;}",
      ".head{background:#081B14;color:#F6F8F7;padding:24px 28px;}",
      ".head h1{margin:6px 0 4px;font-size:22px;}",
      ".eyebrow{font-family:monospace;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:#34D399;}",
      ".meta{font-size:13px;color:#D4DCE0;margin:0;}",
      ".body{padding:24px 28px;}",
      ".privacy-note{background:#EEF7F2;border:1px solid #A8DEC2;border-radius:8px;padding:10px 14px;font-size:12.5px;color:#0E5A3C;margin-bottom:18px;}",
      ".kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:22px;}",
      ".kpi{background:#F6F8F7;border:1px solid #CBD5D0;border-radius:8px;padding:12px 14px;}",
      ".kpi span{display:block;font-size:11px;font-family:monospace;text-transform:uppercase;color:#42544D;}",
      ".kpi strong{display:block;font-size:20px;font-family:monospace;color:#081B14;margin-top:4px;}",
      "table{width:100%;border-collapse:collapse;font-size:13px;}",
      "th,td{padding:10px 12px;border-bottom:1px solid #CBD5D0;text-align:left;vertical-align:top;}",
      "th{background:#F6F8F7;font-family:monospace;font-size:11px;text-transform:uppercase;color:#081B14;}",
      ".foot{padding:16px 28px;background:#F6F8F7;border-top:1px solid #CBD5D0;font-size:12px;color:#42544D;display:flex;justify-content:space-between;}",
      "</style></head><body><div class='wrap'>",
      "<div class='head'><div class='eyebrow'>VergeDocs · Local IRS IRIS Pre-Flight Compliance Report</div>",
      "<h1>File Audit: " + escHtml(result.fileName) + "</h1>",
      "<p class='meta'>Generated locally on " + escHtml(nowStr) + " · 0 bytes uploaded to any external server · TINs/SSNs masked</p></div>",
      "<div class='body'>",
      "<div class='privacy-note'><strong>PII Protection Enabled:</strong> All Payer and Recipient TIN/SSN/EIN values are automatically masked (last 4 digits only, e.g. <code>***-**-6789</code> / <code>**-***6789</code>) before report generation so this file can be shared safely in support tickets.</div>",
      "<div class='kpis'>",
      "<div class='kpi'><span>Payee Rows</span><strong>" + result.totalRows + "</strong></div>",
      "<div class='kpi'><span>Blocking Errors</span><strong>" + result.blockingCount + "</strong></div>",
      "<div class='kpi'><span>Warnings</span><strong>" + result.warningCount + "</strong></div>",
      "<div class='kpi'><span>IRIS Batches</span><strong>" + result.batchesNeeded + "</strong></div>",
      "</div><table><thead><tr><th>Row</th><th>Column</th><th>Rule Code</th><th>IRS Rule Violated</th><th>Found Value (TINs Masked)</th><th>Suggested Fix</th></tr></thead><tbody>",
      rowsHtml,
      "</tbody></table></div>",
      "<div class='foot'><span>Generated by VergeDocs IRIS Error Debugger (vergedocs.com/tools/iris-error-debugger/)</span><span>&copy; 2026 VergeDocs</span></div>",
      "</div></body></html>"
    ].join("");
  }

  function initValidator() {
    var root = document.querySelector("[data-iris-validator]");
    if (!root) return;

    var dropEl = root.querySelector("[data-iris-drop]");
    var fileInput = root.querySelector("[data-iris-file]");
    var sampleBtn = root.querySelector("[data-iris-sample]");
    var statusEl = root.querySelector("[data-iris-file-status]");
    var kpisEl = root.querySelector("[data-iris-kpis]");
    var checksEl = root.querySelector("[data-iris-checks]");
    var batchNoteEl = root.querySelector("[data-iris-batch-note]");
    var issuesWrap = root.querySelector("[data-iris-issues-wrap]");
    var timingEl = root.querySelector("[data-iris-timing]");
    var downloadBtn = root.querySelector("[data-iris-download-report]");
    var sevBtns = root.querySelectorAll("[data-iris-sev-filter]");

    var lastResult = null;
    var activeSev = "all";
    var irisRequestId = 0;

    function renderIssues() {
      if (!lastResult) return;
      var filtered = lastResult.issues.filter(function (iss) {
        return activeSev === "all" || iss.severity === activeSev;
      });

      if (lastResult.issues.length === 0) {
        issuesWrap.innerHTML = '<div class="vd-iris-clean-banner">PASS &mdash; Zero IRS IRIS rejections or warnings detected across ' + lastResult.totalRows + ' payee rows. Ready for irs.gov/iris upload.</div>';
        return;
      }

      if (filtered.length === 0) {
        issuesWrap.innerHTML = '<div class="vd-iris-empty">No ' + escHtml(activeSev) + ' issues in this file.</div>';
        return;
      }

      var rowsHtml = filtered.map(function (iss) {
        var pillCls = iss.severity === "blocking" ? "vd-w1-status-pill--fail" : "vd-w1-status-pill--warn";
        var rowCls = iss.severity === "blocking" ? ' class="is-row-error"' : "";
        return [
          "<tr" + rowCls + ">",
          "<td><strong>Row " + escHtml(iss.row) + "</strong></td>",
          "<td><code>" + escHtml(iss.column) + "</code></td>",
          '<td><span class="vd-w1-status-pill ' + pillCls + '">' + escHtml(iss.code) + "</span></td>",
          '<td class="vd-w1-cell-wrap">' + escHtml(iss.rule) + "</td>",
          '<td><span class="vd-iris-issue-val">' + escHtml(iss.found) + "</span></td>",
          '<td class="vd-w1-cell-wrap">' + escHtml(iss.fix) + "</td>",
          "</tr>"
        ].join("");
      }).join("");

      issuesWrap.innerHTML = [
        '<div class="vd-table-wrap" tabindex="0">',
        '  <table class="vd-w1-table">',
        "    <thead><tr>",
        "      <th>Row</th><th>Column</th><th>Rule Code</th><th>IRS Rule Violated</th><th>Found</th><th>Suggested Fix</th>",
        "    </tr></thead>",
        "    <tbody>" + rowsHtml + "</tbody>",
        "  </table>",
        "</div>"
      ].join("");
    }

    function renderResult(res) {
      lastResult = res;
      if (statusEl) {
        statusEl.textContent = "Audited " + res.fileName + " (" + res.totalRows + " payee rows) locally in " + res.elapsedMs + " ms — 0 bytes uploaded.";
      }
      if (batchNoteEl) {
        batchNoteEl.textContent = res.blockingCount > 0
          ? res.blockingCount + " blocking rejection(s) must be resolved"
          : "All file-level IRIS gates passed";
      }
      if (timingEl) {
        timingEl.textContent = "Validated " + res.fileName + " locally in " + res.elapsedMs + " ms · 0 network requests";
      }

      kpisEl.innerHTML = [
        '<div class="vd-w1-kpi"><span class="vd-w1-kpi-label">Payee Rows Parsed</span><span class="vd-w1-kpi-val">' + res.totalRows + '</span><span class="vd-w1-kpi-sub">Data lines (excl. header)</span></div>',
        '<div class="vd-w1-kpi"><span class="vd-w1-kpi-label">Blocking Rejections</span><span class="vd-w1-kpi-val" style="color:' + (res.blockingCount > 0 ? "#B42318" : "#0E5A3C") + ';">' + res.blockingCount + '</span><span class="vd-w1-kpi-sub">' + (res.blockingCount > 0 ? "Will fail IRIS portal upload" : "Ready for IRIS upload") + '</span></div>',
        '<div class="vd-w1-kpi"><span class="vd-w1-kpi-label">Warnings</span><span class="vd-w1-kpi-val">' + res.warningCount + '</span><span class="vd-w1-kpi-sub">Encoding / truncation / EOF</span></div>',
        '<div class="vd-w1-kpi"><span class="vd-w1-kpi-label">100-Row Batches</span><span class="vd-w1-kpi-val">' + res.batchesNeeded + '</span><span class="vd-w1-kpi-sub">IRIS Portal max 100/file</span></div>'
      ].join("");

      checksEl.innerHTML = res.checks.map(function (chk) {
        var mod = chk.status === "pass" ? "pass" : (chk.status === "warn" ? "warn" : "fail");
        var label = chk.status === "pass" ? "PASS" : (chk.status === "warn" ? "WARN" : "FAIL");
        return [
          '<div class="vd-w1-audit-item vd-w1-audit-item--' + mod + '">',
          '  <span class="vd-w1-status-pill vd-w1-status-pill--' + mod + '">' + label + "</span>",
          '  <div class="vd-w1-audit-text">',
          '    <span class="vd-w1-audit-title">' + escHtml(chk.title) + "</span>",
          '    <span class="vd-w1-audit-detail">' + escHtml(chk.detail) + "</span>",
          "  </div>",
          "</div>"
        ].join("");
      }).join("");

      if (downloadBtn) {
        downloadBtn.disabled = false;
      }

      renderIssues();
    }

    function runSample() {
      irisRequestId++;
      var bytes = new TextEncoder().encode(SAMPLE_BROKEN_CSV);
      renderResult(analyzeCsvBytes(bytes, "sample_broken_ty2026_1099nec.csv"));
    }

    function handleFile(file) {
      if (!file) return;
      var reqId = ++irisRequestId;
      lastResult = null;
      if (downloadBtn) downloadBtn.disabled = true;
      if (statusEl) statusEl.textContent = "Reading " + file.name + " locally...";
      var reader = new FileReader();
      reader.onload = function () {
        if (reqId !== irisRequestId) return;
        var bytes = new Uint8Array(reader.result);
        renderResult(analyzeCsvBytes(bytes, file.name));
      };
      reader.onerror = function () {
        if (reqId !== irisRequestId) return;
        if (statusEl) statusEl.textContent = "Could not read " + file.name + " in browser.";
      };
      reader.readAsArrayBuffer(file);
    }

    if (sampleBtn) {
      sampleBtn.addEventListener("click", runSample);
    }

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files[0]) {
          handleFile(fileInput.files[0]);
        }
      });
    }

    if (dropEl) {
      ["dragenter", "dragover"].forEach(function (evName) {
        dropEl.addEventListener(evName, function (e) {
          e.preventDefault();
          dropEl.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (evName) {
        dropEl.addEventListener(evName, function (e) {
          e.preventDefault();
          dropEl.classList.remove("is-dragover");
        });
      });
      dropEl.addEventListener("drop", function (e) {
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
          handleFile(e.dataTransfer.files[0]);
        }
      });
    }

    sevBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeSev = btn.getAttribute("data-iris-sev-filter") || "all";
        sevBtns.forEach(function (b) {
          b.classList.toggle("is-active", b === btn);
        });
        renderIssues();
      });
    });

    if (downloadBtn) {
      downloadBtn.addEventListener("click", function () {
        if (!lastResult) return;
        var html = buildComplianceReportHtml(lastResult);
        var blob = new Blob([html], { type: "text/html;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "vergedocs-iris-compliance-report.html";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      });
    }

    /* Auto-load realistic broken sample on initial page render so visitors see immediate value */
    runSample();
  }

  function initErrorDatabase() {
    var grid = document.querySelector("[data-iris-db-grid]");
    if (!grid) return;

    var searchInput = document.querySelector("[data-iris-search]");
    var catBtns = document.querySelectorAll("[data-iris-cat]");
    var countEl = document.querySelector("[data-iris-db-count]");

    var activeCat = "all";
    var query = "";
    var expandedCode = IRIS_ERROR_DB[0].code;

    function renderDb() {
      var q = query.trim().toLowerCase();
      var matches = IRIS_ERROR_DB.filter(function (item) {
        if (activeCat !== "all" && item.category !== activeCat) return false;
        if (!q) return true;
        var hay = [
          item.code,
          item.portalMessage,
          item.summary,
          item.rule,
          item.column,
          item.rootCause,
          item.fix
        ].join(" ").toLowerCase();
        return hay.indexOf(q) !== -1;
      });

      if (countEl) {
        countEl.textContent = "Showing " + matches.length + " of " + IRIS_ERROR_DB.length + " errors";
      }

      if (matches.length === 0) {
        grid.innerHTML = '<div class="vd-iris-empty" style="grid-column:1/-1;">No matching IRS IRIS rejection codes found for "' + escHtml(query) + '". Try searching "CSV", "ZIP", "TIN", "100", or "FATCA".</div>';
        return;
      }

      grid.innerHTML = matches.map(function (item) {
        var isOpen = expandedCode === item.code;
        var sevCls = item.severity === "blocking" ? "vd-iris-sev--blocking" : "vd-iris-sev--warning";
        var sevTxt = item.severity === "blocking" ? "Blocking" : "Warning";
        return [
          '<button type="button" class="vd-iris-err-card' + (isOpen ? " is-expanded" : "") + '" data-iris-code="' + escHtml(item.code) + '" aria-expanded="' + (isOpen ? "true" : "false") + '">',
          '  <div class="vd-iris-err-top">',
          '    <span class="vd-iris-code">' + escHtml(item.code) + "</span>",
          '    <span class="vd-iris-sev ' + sevCls + '">' + sevTxt + "</span>",
          "  </div>",
          '  <p class="vd-iris-err-msg">"' + escHtml(item.portalMessage) + '"</p>',
          '  <p class="vd-iris-err-summary">' + escHtml(item.summary) + "</p>",
          '  <div class="vd-iris-err-detail"' + (isOpen ? "" : " hidden") + ">",
          "    <p><strong>Affected Field:</strong> <code>" + escHtml(item.column) + "</code> &middot; <strong>Spec:</strong> " + escHtml(item.rule) + "</p>",
          "    <p><strong>Root Cause:</strong> " + escHtml(item.rootCause) + "</p>",
          '    <div class="vd-iris-fix-box"><strong>Exact Fix:</strong> ' + escHtml(item.fix) + "</div>",
          "  </div>",
          '  <span class="vd-iris-toggle-hint">' + (isOpen ? "Hide remediation details −" : "Click to inspect root cause & exact fix +") + "</span>",
          "</button>"
        ].join("");
      }).join("");
    }

    grid.addEventListener("click", function (e) {
      var card = e.target.closest("[data-iris-code]");
      if (!card) return;
      var code = card.getAttribute("data-iris-code");
      expandedCode = expandedCode === code ? "" : code;
      renderDb();
    });

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        query = searchInput.value || "";
        renderDb();
      });
    }

    catBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeCat = btn.getAttribute("data-iris-cat") || "all";
        catBtns.forEach(function (b) {
          b.classList.toggle("is-active", b === btn);
        });
        renderDb();
      });
    });

    renderDb();
  }

  if (typeof window !== "undefined") {
    window.VergeDocsIrisDebugger = {
      analyzeCsvBytes: analyzeCsvBytes,
      buildComplianceReportHtml: buildComplianceReportHtml,
      maskTinValue: maskTinValue,
      validateIrisTin: validateIrisTin
    };
  }

  initValidator();
  initErrorDatabase();
})();
