"""Structured content definitions for the 18 VergeDocs IRS 1099 FIRE-to-IRIS & Rejection Guides."""

from __future__ import annotations

FORM_1099_SPECS: list[dict] = [
    {
        "slug": "1099-nec-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-NEC",
        "pub1220_type": "Type of Return: NE (A-Record pos 26–27)",
        "key_boxes": "Box 1 Nonemployee Compensation (Amount Code 1) · Box 4 Federal Income Tax Withheld (Amount Code 4)",
        "title": "Convert 1099-NEC IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Exact IRS Publication 1220 A/B/C record field mapping for Form 1099-NEC (Type Code NE) to IRS IRIS CSV and XML with local integer-cent tie-out and zero SSN cloud uploads.",
        "h1": "Form <code>1099-NEC</code>: Convert IRS FIRE Pub. 1220 (<code>NE</code>) to IRIS offline.",
        "lead": "Form 1099-NEC uses Type of Return `NE` in A-Record positions 26–27 and stores Nonemployee Compensation in Payment Amount 1 (B-Record positions 55–66) in whole cents. VergeDocs 1099 Converter validates Box 1 and Box 4 C-Record totals to the exact cent and exports IRIS CSV/XML locally.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = NE", "IRIS FormType = 1099NEC"),
            ("A-Record pos 28–45", "Amount Codes (1, 2, 4)", "Box 1 Nonemployee Comp, Box 2 Direct Sales ($5k+), Box 4 Fed Tax Withheld"),
            ("B-Record pos 55–66", "Payment Amount 1 (12 digits, cents)", "Box1_NonemployeeComp (decimal dollars, e.g. 12450.00)"),
            ("B-Record pos 91–102", "Payment Amount 4 (12 digits, cents)", "Box4_FederalTaxWithheld (decimal dollars)"),
            ("B-Record pos 12–20", "Payee TIN (9 digits, zero-padded)", "RecipientTIN (preserved as 9-char string)"),
            ("B-Record pos 534–542", "Payee ZIP Code (9 chars)", "RecipientZIP (text-quoted e.g. \"01851\")"),
        ],
        "pitfall": "Opening exported 1099-NEC CSVs in Excel converts leading-zero SSNs (`012345678`) and Northeast ZIPs (`01851`) into 8-digit or 4-digit integers, causing immediate IRIS portal validation failure.",
        "code_snippet": """# Local structural & Box 1 tie-out audit (MIT Open Core masks TINs by default)
pip install vergedocs
vergedocs extract fire_1099_nec.txt --json --out nec_audit.json

# Verify exact integer-cent C-Record tie-out
python -c 'import json; d=json.load(open("nec_audit.json")); print(d["metadata"]["box_1_total_usd"], d["metadata"]["control_tie_out_passed"])'""",
    },
    {
        "slug": "1099-misc-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-MISC",
        "pub1220_type": "Type of Return: A (A-Record pos 26–27)",
        "key_boxes": "Box 1 Rents · Box 2 Royalties · Box 3 Other Income · Box 6 Medical · Box 10 Gross Proceeds Paid to an Attorney",
        "title": "Convert 1099-MISC IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Map IRS Publication 1220 Type of Return A (1099-MISC) across Amount Codes 1–9 and A–E into validated IRIS CSV/XML on your local workstation.",
        "h1": "Form <code>1099-MISC</code>: Map Pub. 1220 Type <code>A</code> boxes to IRIS locally.",
        "lead": "Unlike 1099-NEC, Form 1099-MISC spans 14+ active payment buckets across B-Record Payment Amounts 1–9 and A–E. Misaligned A-Record Amount Codes silently shift Rents into Royalties or Attorney Proceeds. VergeDocs reconciles every active box code against C-Record totals before IRIS export.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = A", "IRIS FormType = 1099MISC"),
            ("B-Record pos 55–66", "Amount Code 1 (Rents)", "Box1_Rents"),
            ("B-Record pos 67–78", "Amount Code 2 (Royalties)", "Box2_Royalties"),
            ("B-Record pos 79–90", "Amount Code 3 (Other Income)", "Box3_OtherIncome"),
            ("B-Record pos 115–126", "Amount Code 6 (Medical & Health Care)", "Box6_MedicalHealthCarePayments"),
            ("B-Record pos 163–174", "Amount Code A (Gross Proceeds Attorney)", "Box10_GrossProceedsAttorney"),
        ],
        "pitfall": "Legacy ERP exports sometimes leave nonemployee compensation in 1099-MISC Amount Code 7 (which moved to 1099-NEC). Verify A-Record Amount Codes before converting.",
        "code_snippet": """# Confirm 1099-MISC record counts and multi-box tie-outs locally
vergedocs extract fire_1099_misc.txt --markdown""",
    },
    {
        "slug": "1099-int-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-INT",
        "pub1220_type": "Type of Return: 6 (A-Record pos 26–27)",
        "key_boxes": "Box 1 Interest Income · Box 3 Interest on U.S. Savings Bonds · Box 8 Tax-Exempt Interest",
        "title": "Convert 1099-INT IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Translate IRS Publication 1220 Type Code 6 (Form 1099-INT) fixed-width batches to IRS IRIS CSV/XML locally with FATCA checkbox and CUSIP preservation.",
        "h1": "Form <code>1099-INT</code>: Convert FIRE Type <code>6</code> interest filings to IRIS.",
        "lead": "Banks, credit unions, and corporate treasury teams emit Form 1099-INT (`Type of Return = 6`) with interest income, early withdrawal penalties, bond premiums, and tax-exempt interest. VergeDocs translates all 1099-INT amount fields and FATCA flags offline without exposing depositor TINs.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = 6", "IRIS FormType = 1099INT"),
            ("B-Record pos 55–66", "Amount Code 1 (Interest Income)", "Box1_InterestIncome"),
            ("B-Record pos 79–90", "Amount Code 3 (US Savings Bonds/Treas)", "Box3_InterestUSSavingsBonds"),
            ("B-Record pos 91–102", "Amount Code 4 (Fed Tax Withheld)", "Box4_FederalTaxWithheld"),
            ("B-Record pos 139–150", "Amount Code 8 (Tax-Exempt Interest)", "Box8_TaxExemptInterest"),
            ("B-Record pos 550", "FATCA Filing Requirement Indicator", "FATCA_FilingIndicator"),
        ],
        "pitfall": "Truncated 13-character CUSIPs or missing Box 8/9 tax-exempt vs private-activity bond splits trigger IRS IRIS schema errors.",
        "code_snippet": """# Audit 750-byte 1099-INT geometry and C-Record interest totals
vergedocs extract fire_1099_int.txt --json --out int_audit.json""",
    },
    {
        "slug": "1099-div-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-DIV",
        "pub1220_type": "Type of Return: 1 (A-Record pos 26–27)",
        "key_boxes": "Box 1a Total Ordinary Dividends · Box 1b Qualified Dividends · Box 2a Total Capital Gain · Box 7 Foreign Tax Paid",
        "title": "Convert 1099-DIV IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Convert IRS FIRE Publication 1220 Form 1099-DIV (Type Code 1) files to IRIS CSV and XML locally while validating Qualified <= Ordinary dividend constraints.",
        "h1": "Form <code>1099-DIV</code>: Convert FIRE Type <code>1</code> dividends to IRIS offline.",
        "lead": "Fund administrators and closely held S/C-corps exporting Form 1099-DIV (`Type of Return = 1`) must reconcile Box 1a Ordinary Dividends against Box 1b Qualified Dividends and Box 5 Section 199A dividends. VergeDocs validates every C-Record sum and cross-box rule locally.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = 1", "IRIS FormType = 1099DIV"),
            ("B-Record pos 55–66", "Amount Code 1 (Total Ordinary Div)", "Box1a_TotalOrdinaryDividends"),
            ("B-Record pos 67–78", "Amount Code 2 (Qualified Dividends)", "Box1b_QualifiedDividends"),
            ("B-Record pos 79–90", "Amount Code 3 (Total Capital Gain)", "Box2a_TotalCapitalGainDistr"),
            ("B-Record pos 127–138", "Amount Code 7 (Section 199A Div)", "Box5_Section199ADividends"),
            ("B-Record pos 163–174", "Amount Code A (Foreign Tax Paid)", "Box7_ForeignTaxPaid"),
        ],
        "pitfall": "IRIS rejects 1099-DIV submissions whenever Box 1b Qualified Dividends exceeds Box 1a Total Ordinary Dividends by even $0.01.",
        "code_snippet": """# Verify 1099-DIV totals & 750-byte width before IRIS upload
vergedocs extract fire_1099_div.txt --json --out div_audit.json""",
    },
    {
        "slug": "1099-r-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-R",
        "pub1220_type": "Type of Return: 9 (A-Record pos 26–27)",
        "key_boxes": "Box 1 Gross Distribution · Box 2a Taxable Amount · Box 4 Federal Tax Withheld · Box 7 Distribution Code(s)",
        "title": "Convert 1099-R IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Map Form 1099-R (Pub 1220 Type Code 9) gross distributions, Box 7 distribution codes, IRA/SEP/SIMPLE indicators, and state K-records to IRS IRIS locally.",
        "h1": "Form <code>1099-R</code>: Convert FIRE Type <code>9</code> retirement filings to IRIS.",
        "lead": "Pension administrators and payroll teams filing Form 1099-R (`Type of Return = 9`) depend on accurate Box 7 Distribution Codes (positions 545–546), IRA/SEP/SIMPLE flags, and Box 2b Taxable-Not-Determined indicators. VergeDocs converts all special 1099-R B-Record positions cleanly offline.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = 9", "IRIS FormType = 1099R"),
            ("B-Record pos 55–66", "Amount Code 1 (Gross Distribution)", "Box1_GrossDistribution"),
            ("B-Record pos 67–78", "Amount Code 2 (Taxable Amount)", "Box2a_TaxableAmount"),
            ("B-Record pos 91–102", "Amount Code 4 (Fed Tax Withheld)", "Box4_FederalTaxWithheld"),
            ("B-Record pos 545–546", "Distribution Code (e.g. 7, G, Q)", "Box7_DistributionCode"),
            ("B-Record pos 548", "IRA/SEP/SIMPLE Indicator", "IRA_SEP_SIMPLE_Indicator"),
        ],
        "pitfall": "Dropping trailing blank/alpha characters in Box 7 Distribution Code positions 545–546 or misaligning the IRA/SEP/SIMPLE indicator causes IRS IRIS rejection.",
        "code_snippet": """# Audit 1099-R control totals and record geometry locally
vergedocs extract fire_1099_r.txt --markdown""",
    },
    {
        "slug": "1099-k-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-K",
        "pub1220_type": "Type of Return: MC (A-Record pos 26–27)",
        "key_boxes": "Box 1a Gross Amount · Box 1b Card Not Present · Box 3 Transactions · Boxes 5a–5l Monthly Amounts",
        "title": "Convert 1099-K IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Map Form 1099-K (Type Code MC) payment card and third-party network transactions, 12 monthly buckets (5a–5l), and PSE indicators into IRS IRIS CSV/XML locally.",
        "h1": "Form <code>1099-K</code>: Map Pub. 1220 Type <code>MC</code> monthly buckets to IRIS.",
        "lead": "Payment Settlement Entities (PSEs) and marketplace platforms filing Form 1099-K (`Type of Return = MC`) must reconcile Box 1a Gross Amount against the exact sum of monthly Boxes 5a through 5l (January–December). VergeDocs checks monthly-to-annual tie-outs offline.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = MC", "IRIS FormType = 1099K"),
            ("B-Record pos 55–66", "Amount Code 1 (Gross Amount)", "Box1a_GrossPaymentAmount"),
            ("B-Record pos 67–78", "Amount Code 2 (Card Not Present)", "Box1b_CardNotPresent"),
            ("B-Record pos 79–222", "Amount Codes 3–E (Jan–Dec 5a–5l)", "Box5a_Jan through Box5l_Dec"),
            ("B-Record pos 547", "PSE / Electronic Payment Fac Indicator", "FilerType_PSE_EPF"),
            ("B-Record pos 548", "Transactions Reported (Card / 3rd Party)", "TransactionType_Indicator"),
        ],
        "pitfall": "If the sum of Boxes 5a–5l differs from Box 1a by even 1 cent due to ERP rounding, IRIS flags an immediate cross-field math rejection.",
        "code_snippet": """# Validate 1099-K record counts and monthly vs Box 1a sums
vergedocs extract fire_1099_k.txt --json --out k_audit.json""",
    },
    {
        "slug": "1099-b-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-B",
        "pub1220_type": "Type of Return: B (A-Record pos 26–27)",
        "key_boxes": "Box 1d Proceeds · Box 1e Cost or Other Basis · Box 1g Wash Sale Loss Disallowed · Box 2 Short/Long Term",
        "title": "Convert 1099-B IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Convert broker/barter Form 1099-B (Pub 1220 Type Code B) proceeds, cost basis, wash sale adjustments, and CUSIP/date fields into IRS IRIS CSV/XML locally.",
        "h1": "Form <code>1099-B</code>: Convert FIRE Type <code>B</code> broker filings to IRIS.",
        "lead": "Broker-dealers and employee equity administrators reporting Form 1099-B (`Type of Return = B`) handle covered vs. noncovered security flags, acquisition/sale dates, wash sale adjustments, and negative gain/loss fields. VergeDocs translates B-Record offsets locally with zero client PII egress.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = B", "IRIS FormType = 1099B"),
            ("B-Record pos 55–66", "Amount Code 2 (Proceeds)", "Box1d_Proceeds"),
            ("B-Record pos 67–78", "Amount Code 3 (Cost or Other Basis)", "Box1e_CostOrBasis"),
            ("B-Record pos 91–102", "Amount Code 5 (Wash Sale Loss Disallowed)", "Box1g_WashSaleLossDisallowed"),
            ("B-Record pos 544", "Type of Gain or Loss (Short/Long/Ordinary)", "Box2_GainOrLossType"),
            ("B-Record pos 555–562", "Date Sold or Disposed (YYYYMMDD)", "Box1c_DateSold"),
        ],
        "pitfall": "ISO-8859-1 or unformatted `MMDDYY` legacy dates instead of `YYYYMMDD` / `YYYY-MM-DD` cause IRIS schema validation failures on Box 1b/1c.",
        "code_snippet": """# Inspect 1099-B FIRE record counts and control totals
vergedocs extract fire_1099_b.txt --json --out b_audit.json""",
    },
    {
        "slug": "1099-s-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-S",
        "pub1220_type": "Type of Return: S (A-Record pos 26–27)",
        "key_boxes": "Box 1 Date of Closing · Box 2 Gross Proceeds · Box 3 Property Address/Legal Desc · Box 6 Buyer's Part of Real Estate Tax",
        "title": "Convert 1099-S IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Convert real estate Form 1099-S (Pub 1220 Type Code S) closing proceeds, transferor property descriptions, and foreign person indicators to IRS IRIS locally.",
        "h1": "Form <code>1099-S</code>: Convert FIRE Type <code>S</code> real estate filings to IRIS.",
        "lead": "Title companies, escrow agents, and closing attorneys generate Form 1099-S (`Type of Return = S`) from legacy closing suites that only emit 750-byte FIRE text files. VergeDocs preserves property descriptions, closing dates, and Seller SSNs strictly on your local workstation.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = S", "IRIS FormType = 1099S"),
            ("B-Record pos 55–66", "Amount Code 2 (Gross Proceeds)", "Box2_GrossProceeds"),
            ("B-Record pos 91–102", "Amount Code 5 (Buyer Real Estate Tax)", "Box6_BuyerRealEstateTax"),
            ("B-Record pos 544–551", "Date of Closing (YYYYMMDD)", "Box1_DateOfClosing"),
            ("B-Record pos 552–590", "Address or Legal Description", "Box3_PropertyDescription"),
            ("B-Record pos 591", "Foreign Transferor Indicator", "Box5_ForeignPersonIndicator"),
        ],
        "pitfall": "Escrow closing packages contain seller SSNs and home addresses — never upload raw 1099-S FIRE files to web-based converters.",
        "code_snippet": """# Audit 1099-S gross proceeds control tie-out locally
vergedocs extract fire_1099_s.txt --markdown""",
    },
    {
        "slug": "1099-c-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-C",
        "pub1220_type": "Type of Return: 5 (A-Record pos 26–27)",
        "key_boxes": "Box 1 Date of Identifiable Event · Box 2 Amount of Debt Discharged · Box 3 Interest Included · Box 6 Identifiable Event Code",
        "title": "Convert 1099-C IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Map Form 1099-C Cancellation of Debt (Type Code 5) event codes (A–H), discharged principal, and fair market value into IRS IRIS CSV/XML offline.",
        "h1": "Form <code>1099-C</code>: Convert FIRE Type <code>5</code> debt cancellation to IRIS.",
        "lead": "Lenders, credit unions, and debt servicers reporting Form 1099-C (`Type of Return = 5`) must supply valid Identifiable Event Codes (`A`–`H`), Box 2 Discharged Amount, and Box 7 Fair Market Value when applicable. VergeDocs validates and converts batches locally.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = 5", "IRIS FormType = 1099C"),
            ("B-Record pos 55–66", "Amount Code 2 (Debt Discharged)", "Box2_AmountOfDebtDischarged"),
            ("B-Record pos 67–78", "Amount Code 3 (Interest Included)", "Box3_InterestIncluded"),
            ("B-Record pos 115–126", "Amount Code 7 (Fair Market Value)", "Box7_FairMarketValue"),
            ("B-Record pos 547", "Identifiable Event Code (A–H)", "Box6_IdentifiableEventCode"),
            ("B-Record pos 548–555", "Date of Identifiable Event (YYYYMMDD)", "Box1_DateOfIdentifiableEvent"),
        ],
        "pitfall": "IRIS rejects 1099-C filings if Box 3 Interest exceeds Box 2 Total Debt Discharged or if Event Code is blank.",
        "code_snippet": """# Check 1099-C record geometry and Box 2 C-Record totals
vergedocs extract fire_1099_c.txt --json --out c_audit.json""",
    },
    {
        "slug": "1099-q-fire-to-iris-mapping",
        "kind": "Form Mapping",
        "form_code": "1099-Q",
        "pub1220_type": "Type of Return: Q (A-Record pos 26–27)",
        "key_boxes": "Box 1 Gross Distribution · Box 2 Earnings · Box 3 Basis · Box 4 Trustee-to-Trustee Transfer · Box 5 Private/State 529/Coverdell",
        "title": "Convert 1099-Q IRS FIRE (Pub 1220) to IRIS CSV/XML Offline — VergeDocs",
        "description": "Convert Form 1099-Q 529 Plan and Coverdell ESA distributions (Pub 1220 Type Code Q) to IRS IRIS CSV/XML offline with Box 1 = Box 2 + Box 3 validation.",
        "h1": "Form <code>1099-Q</code>: Convert FIRE Type <code>Q</code> education distributions to IRIS.",
        "lead": "State 529 administrators and custodians emitting Form 1099-Q (`Type of Return = Q`) must verify that Box 1 Gross Distribution reconciles cleanly against Box 2 Earnings plus Box 3 Basis alongside Box 5 plan type indicators. VergeDocs validates and converts offline.",
        "mapping_rows": [
            ("A-Record pos 26–27", "Type of Return = Q", "IRIS FormType = 1099Q"),
            ("B-Record pos 55–66", "Amount Code 1 (Gross Distribution)", "Box1_GrossDistribution"),
            ("B-Record pos 67–78", "Amount Code 2 (Earnings)", "Box2_Earnings"),
            ("B-Record pos 79–90", "Amount Code 3 (Basis)", "Box3_Basis"),
            ("B-Record pos 547", "Trustee-to-Trustee Transfer Indicator", "Box4_TrusteeToTrustee"),
            ("B-Record pos 548", "Type of Tuition/Plan (Private/State/ESA)", "Box5_ProgramType"),
        ],
        "pitfall": "Rounding drift where Box 2 + Box 3 differs from Box 1 by $0.01 triggers IRS cross-check errors on 1099-Q submissions.",
        "code_snippet": """# Audit 1099-Q records locally before IRIS conversion
vergedocs extract fire_1099_q.txt --markdown""",
    },
    {
        "slug": "fire-t-record-tcc-transmitter-mismatch",
        "kind": "Rejection Rescue",
        "form_code": "T-Record / TCC",
        "pub1220_type": "T-Record positions 2–48 (Transmitter Control Code)",
        "key_boxes": "5-Char FIRE TCC vs IRIS A2A TCC vs IRIS Taxpayer Portal Login",
        "title": "Fix IRS FIRE T-Record TCC & IRIS Transmitter Control Code Rejections — VergeDocs",
        "description": "Resolve IRS IRIS & FIRE Transmitter Control Code (TCC) rejections: understand why legacy FIRE TCCs fail in IRIS A2A and how to map T-Record transmitter metadata cleanly.",
        "h1": "Fix IRS <code>T-Record</code> TCC &amp; IRIS Transmitter Control Code rejections.",
        "lead": "One of the most frequent migration failures occurs when teams paste a legacy 5-character FIRE TCC from T-Record positions 44–48 into the IRS IRIS A2A API, or omit transmitter contact fields required by IRIS CSV/XML. Here is how to resolve TCC and T-Record header mismatches.",
        "mapping_rows": [
            ("T-Record pos 2–5", "Payment Year (YYYY)", "TaxYear in IRIS Submission Header"),
            ("T-Record pos 6", "Prior Year Data Indicator (P/blank)", "PriorYearIndicator"),
            ("T-Record pos 7–15", "Transmitter TIN (9 digits)", "TransmitterTIN"),
            ("T-Record pos 44–48", "FIRE Transmitter Control Code (TCC)", "Apply separately for IRIS TCC (if using A2A); Taxpayer Portal CSV uses your login"),
            ("T-Record pos 49–128", "Company Name / Mailing Address", "TransmitterBusinessName / Address"),
        ],
        "pitfall": "FIRE TCCs are NOT automatically valid for IRS IRIS Application-to-Application (A2A) XML submission — and the IRIS Taxpayer Portal web CSV upload does not require an A2A TCC at all.",
        "code_snippet": """# Inspect T-Record metadata in MIT Open Core (TIN masked safely)
vergedocs extract fire_batch.txt --json | python -c '
import json, sys
d = json.load(sys.stdin)
print(d["metadata"].get("transmitter", {}))
'""",
    },
    {
        "slug": "fire-b-record-tin-name-control-rejection",
        "kind": "Rejection Rescue",
        "form_code": "B-Record TIN / Name Control",
        "pub1220_type": "B-Record pos 7–10 (Name Control) & pos 11–20 (TIN)",
        "key_boxes": "Type of TIN (1=EIN, 2=SSN/ITIN) · 4-Char Name Control · CP2100 / B-Notice Prevention",
        "title": "Fix IRS B-Record TIN, Type Indicator & Name Control Rejections — VergeDocs",
        "description": "Prevent IRS IRIS rejections and CP2100 B-Notices caused by swapped TIN Type indicators (1 vs 2), stripped leading zeros, and malformed 4-character B-Record Name Controls.",
        "h1": "Fix IRS <code>B-Record</code> TIN, TIN Type &amp; Name Control rejections.",
        "lead": "IRIS validates every recipient's 9-digit TIN, TIN Type indicator (`1` for EIN, `2` for SSN/ITIN/ATIN), and 4-character Name Control immediately upon upload. Swapping `1` and `2` or losing a leading zero on an SSN triggers instant recipient-level rejection.",
        "mapping_rows": [
            ("B-Record pos 7–10", "Payee Name Control (4 uppercase chars)", "Must match first 4 chars of Individual Last Name or Business Name"),
            ("B-Record pos 11", "Type of TIN Indicator (1 or 2)", "1 = EIN (Business), 2 = SSN/ITIN (Individual); blank triggers errors"),
            ("B-Record pos 12–20", "Payee TIN (9 digits, no hyphens)", "Must remain 9 chars string (preserve leading 0s)"),
            ("B-Record pos 248–287", "First Payee Name Line (40 chars)", "Individual or Entity legal name matching IRS/SSA records"),
        ],
        "pitfall": "Putting an LLC's SSN with TIN Type `1`, or stripping hyphens inconsistently so a 9-digit TIN becomes 8 digits, immediately fails IRIS schema validation.",
        "code_snippet": """# Check for malformed record lengths or missing TIN Type in local audit
pip install vergedocs
vergedocs extract fire_batch.txt --json --out audit.json""",
    },
    {
        "slug": "fire-payee-b-amount-scaling-cents-tieout",
        "kind": "Rejection Rescue",
        "form_code": "B-Record Amount Scaling",
        "pub1220_type": "B-Record pos 55–246 (12-digit zero-filled integer cents)",
        "key_boxes": "Right-Justified Zero-Filled Cents · Negative/Refund Signs · Exact Integer-Cent Tie-Out",
        "title": "Fix IRS FIRE Payee B-Record Amount Scaling & Cent Tie-Out Errors — VergeDocs",
        "description": "Fix 100x scaling mistakes, decimal-point shifts, and floating-point penny variances in IRS Pub 1220 Payee B-Record 12-digit payment fields when migrating to IRIS.",
        "h1": "Fix Payee <code>B-Record</code> amount scaling (100x cents) &amp; tie-out errors.",
        "lead": "IRS Publication 1220 stores every dollar field as a 12-digit right-justified, zero-filled integer in cents (e.g., `$1,250.50` = `000000125050`), whereas IRS IRIS CSV/XML expects decimal dollars (`1250.50`). Dividing with binary floating-point or misreading column offsets causes 100x errors or penny variances.",
        "mapping_rows": [
            ("Pub. 1220 B-Record", "000000125050 (12 chars, implied 2 decimals)", "IRIS: 1250.50 (exact integer-cent division by 100)"),
            ("Pub. 1220 C-Record", "18-digit zero-filled control total (cents)", "Must equal exact sum of preceding B-Records"),
            ("Float Math Hazard", "float(raw) / 100.0 -> 1250.4999999", "Use exact integer cents (divmod(cents, 100))"),
        ],
        "pitfall": "Custom ERP scripts that mistakenly insert a literal `.` into a 12-byte FIRE field or skip trailing zeros (`1250.5` instead of `1250.50`) fail both Pub 1220 and IRIS schema checks.",
        "code_snippet": """# Exact integer-cent formatting without binary floats
python -c '
cents = 125050
dollars, rem = divmod(cents, 100)
print(f"{dollars}.{rem:02d}")
'""",
    },
    {
        "slug": "fire-state-cfsf-k-record-codes",
        "kind": "Rejection Rescue",
        "form_code": "K-Record / CF-SF",
        "pub1220_type": "A-Record pos 6, B-Record pos 749–750, K-Record State Totals",
        "key_boxes": "Combined Federal/State Filing (CF/SF) · 2-Digit IRS State Codes · K-Record Reconciliation",
        "title": "Fix IRS FIRE Combined Federal/State (CF/SF) K-Record Code Errors — VergeDocs",
        "description": "Map Combined Federal/State Filing (CF/SF) indicator codes, B-Record positions 749–750, and K-Record state control totals accurately when converting FIRE files to IRS IRIS.",
        "h1": "Fix IRS Combined Federal/State (<code>CF/SF</code>) &amp; <code>K-Record</code> code errors.",
        "lead": "States participating in the IRS Combined Federal/State Filing (CF/SF) program require matching state codes in A-Record position 6, B-Record positions 749–750, and summarizing `K` State Total records. Missing `K` records or invalid numeric state codes cause full-file rejections.",
        "mapping_rows": [
            ("A-Record pos 6", "Combined Federal/State Filer Indicator (1 or blank)", "IRIS CF/SF State Participation Flag"),
            ("B-Record pos 749–750", "Combined Federal/State Code (2 digits, e.g. 04=AZ, 06=CA)", "IRIS StatePostalCode (e.g. AZ, CA)"),
            ("K-Record pos 2–9", "Number of Payees in State", "State Payee Control Count"),
            ("K-Record pos 749–750", "State Code matching B-Record", "Reconciles state-level withholding & gross totals"),
        ],
        "pitfall": "Legacy ERPs occasionally write 2-letter postal abbreviations (`CA`) into B-Record positions 749–750 instead of the 2-digit IRS numeric CF/SF code (`06`), breaking both FIRE and automated converters.",
        "code_snippet": """# Audit B-Record and K-Record counts inside your local FIRE file
vergedocs extract fire_with_state_k.txt --json --out state_audit.json""",
    },
    {
        "slug": "fire-c-record-f-record-control-totals-error",
        "kind": "Rejection Rescue",
        "form_code": "C-Record & F-Record",
        "pub1220_type": "C-Record (End of Payer) & F-Record (End of Transmission)",
        "key_boxes": "Payee Count Mismatch · Payer Count Mismatch · Cross-Payer Control Contamination",
        "title": "Fix IRS FIRE C-Record & F-Record Control Total Reconciliation Errors — VergeDocs",
        "description": "Diagnose and fix C-Record End-of-Payer and F-Record End-of-Transmission payee counts and amount sum mismatches before converting Pub 1220 files to IRIS.",
        "h1": "Fix IRS FIRE <code>C-Record</code> &amp; <code>F-Record</code> control total mismatches.",
        "lead": "Every Payer `A` block must close with a `C` End-of-Payer record summarizing total `B` payees and exact payment cents, and every file must close with an `F` End-of-Transmission record counting all `A` payers. Editing a single `B` line manually in Notepad breaks these control totals immediately.",
        "mapping_rows": [
            ("C-Record pos 2–9", "Number of Payees (8 digits, zero-filled)", "Must equal exact count of B-Records under preceding A-Record"),
            ("C-Record pos 16–321", "Control Totals 1–9, A–G (18 digits each, cents)", "Must equal exact integer-cent sum of corresponding B-Record columns"),
            ("F-Record pos 2–9", "Number of A-Records (8 digits)", "Must equal total Payer A-Records in transmission"),
        ],
        "pitfall": "Manually deleting a voided payee line in a text editor without decrementing the C-Record payee count and subtracting their payment cents guarantees rejection.",
        "code_snippet": """# Automatically detect B-to-C variance to the exact cent
vergedocs extract fire_edited.txt --json | python -c '
import json, sys
m = json.load(sys.stdin)["metadata"]
print("Tie-out passed:", m["control_tie_out_passed"], "| Counts:", m["record_counts"])
'""",
    },
    {
        "slug": "fire-a-record-amount-codes-header-mismatch",
        "kind": "Rejection Rescue",
        "form_code": "A-Record Amount Codes",
        "pub1220_type": "A-Record pos 28–45 (Amount Codes) vs B-Record Amount Slots",
        "key_boxes": "Active Payment Code Positions · Blank vs Zero Padding · Multi-Box Ordering",
        "title": "Fix IRS FIRE A-Record Amount Codes Header Mismatches — VergeDocs",
        "description": "Understand how A-Record positions 28–45 declare which B-Record Payment Amount fields are active, and fix shifted box mappings before IRIS conversion.",
        "h1": "Fix <code>A-Record</code> Amount Codes header mismatches in Pub. 1220.",
        "lead": "In IRS Publication 1220, A-Record positions 28–45 list the left-justified Amount Codes (e.g., `14` for Box 1 + Box 4) present in the Payer's `B` records. If an ERP writes non-zero cents into a B-Record slot whose Amount Code was omitted from the `A` header, downstream parsers misread or reject the column.",
        "mapping_rows": [
            ("A-Record pos 28–45", "Left-justified Amount Codes (e.g. 124)", "Declares active Payment Amount slots in B-Records and C-Record"),
            ("B-Record pos 55–246", "16 fixed 12-byte Payment Amount fields", "Each slot corresponds to Amount Code 1..9, A..G"),
            ("C-Record pos 16–321", "16 fixed 18-byte Control Total fields", "Must mirror every non-zero B-Record slot"),
        ],
        "pitfall": "Some legacy accounting exports hardcode `1` in A-Record position 28 even when Box 4 federal withholding is populated in B-Record slot 4 — causing Box 4 withholding to be silently dropped unless audited.",
        "code_snippet": """# Inspect every parsed Amount Code and non-zero column locally
vergedocs extract fire_batch.txt --markdown""",
    },
    {
        "slug": "fire-750-byte-record-length-crlf-drift",
        "kind": "Rejection Rescue",
        "form_code": "750-Byte Line Geometry",
        "pub1220_type": "Fixed 750-Byte Logical Records (Positions 1–750 + CR/LF)",
        "key_boxes": "750-Byte Width · UTF-8 BOM Removal · Trailing Space Trimming Hazards",
        "title": "Fix IRS FIRE 750-Byte Record Length, BOM & CRLF Drift Errors — VergeDocs",
        "description": "Detect and repair 748/749-byte truncated FIRE lines, UTF-8 byte-order marks (BOM), and multi-byte Unicode characters that break fixed-width 750-byte Pub 1220 parsing.",
        "h1": "Fix <code>750-byte</code> fixed-width record drift, BOMs &amp; line-ending errors.",
        "lead": "Every record in an IRS Publication 1220 file must measure exactly 750 ASCII bytes before CR/LF. Saving a FIRE file in a modern editor that strips trailing spaces, injects a UTF-8 BOM (`EF BB BF`), or leaves accented characters shifts every downstream byte offset.",
        "mapping_rows": [
            ("Valid Record Width", "750 bytes + \\r\\n (or \\n)", "Required by Pub 1220 Sec. 2"),
            ("UTF-8 BOM (EF BB BF)", "Shifts T-Record pos 1 by +3 bytes", "T-Record becomes unrecognized; file rejected"),
            ("Trimmed Trailing Spaces", "Lines shrink to 540–745 bytes", "State code (pos 749–750) & sequence numbers vanish"),
        ],
        "pitfall": "Opening and saving a `.txt` FIRE file in certain text editors trims trailing whitespace at byte 560, destroying positions 561–750 (Special Data Entries, Combined Federal/State Code, and Sequence Numbers).",
        "code_snippet": """# Check exact byte lengths of every line in a FIRE file (Pure Python)
python -c '
raw = open("fire_batch.txt", "rb").read()
print("Has UTF-8 BOM:", raw.startswith(b"\\xef\\xbb\\xbf"))
bad = [(i+1, len(l)) for i, l in enumerate(raw.splitlines()) if len(l) != 750]
print("Non-750-byte lines:", bad[:10])
'""",
    },
    {
        "slug": "iris-csv-leading-zero-zip-tin-excel-corruption",
        "kind": "Rejection Rescue",
        "form_code": "IRIS CSV Leading Zeros",
        "pub1220_type": "IRIS Taxpayer Portal CSV String Quoting & Formatting",
        "key_boxes": "Northeast ZIPs (0xxxx) · Leading-Zero SSNs (0xx-xx-xxxx) · Phone & TIN Formatting",
        "title": "Fix IRS IRIS CSV Leading-Zero ZIP & TIN Corruption (Excel Bug) — VergeDocs",
        "description": "Prevent Excel from stripping leading zeros off 01851 ZIP codes and 0xx-xx-xxxx taxpayer TINs when preparing IRS IRIS CSV bulk uploads.",
        "h1": "Stop Excel from corrupting leading-zero ZIPs &amp; TINs in IRIS CSV uploads.",
        "lead": "Even after converting FIRE to CSV, double-clicking the file in Microsoft Excel silently converts `01851` (Massachusetts) to `1851` and `012345678` to an invalid 8-digit TIN if saved back to disk. VergeDocs 1099 Converter writes RFC 4180 IRIS CSVs directly without touching Excel.",
        "mapping_rows": [
            ("Boston / MA / NJ / CT ZIP", "01851 / 07030 / 06103", "Excel auto-formats to 4 digits -> IRIS rejects ZIP"),
            ("East Coast SSNs", "012-34-5678 -> 012345678", "Excel drops leading 0 -> invalid 8-digit TIN"),
            ("VergeDocs 1099 Converter", "Direct UTF-8 CSV / XML output", "Preserves exact string widths; never open in Excel"),
        ],
        "pitfall": "If your team wants to review an IRIS CSV visually before uploading, inspect it in a read-only viewer or VergeDocs rather than double-clicking it in Excel and hitting Save.",
        "code_snippet": """# Verify zero truncated ZIPs or TINs in an IRIS CSV export without opening Excel
python -c '
import csv
rows = list(csv.DictReader(open("iris_export.csv", encoding="utf-8", newline="")))
bad_zips = [r for r in rows if len(r.get("RecipientZIP", "").strip()) < 5]
print("Total rows:", len(rows), "| Truncated ZIPs:", len(bad_zips))
'""",
    },
]


def build_1099_entry(spec: dict) -> dict:
    slug = spec["slug"]
    form_code = spec["form_code"]
    return {
        "slug": slug,
        "kind": spec["kind"],
        "form_code": form_code,
        "pub1220_type": spec["pub1220_type"],
        "key_boxes": spec["key_boxes"],
        "category": f"IRS 1099 · {spec['kind']}",
        "title": spec["title"],
        "description": spec["description"],
        "h1": spec["h1"],
        "lead": spec["lead"],
        "mapping_rows": spec["mapping_rows"],
        "pitfall": spec["pitfall"],
        "code_snippet": spec["code_snippet"],
        "faqs": [
            (
                f"Does VergeDocs upload taxpayer SSNs or EINs when validating {form_code} files?",
                "Never. VergeDocs 1099 Converter runs 100% locally in your Mac or Windows browser (zero .exe required, offline WebCrypto Ed25519 unlock) or via our standalone offline Windows .exe — zero SSNs or TINs ever leave your computer.",
            ),
            (
                "Why did IRS IRIS reject our CSV with 'Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits'?",
                "Opening or saving a CSV in Excel strips leading zeros from Northeast ZIP codes (02138 -> 2138) and 9-digit TINs. Since IRS FIRE permanently closed on November 19, 2026 (TY 2026 1099-NEC due Feb 1, 2027), VergeDocs writes raw spec-locked Pub. 5717 IRIS CSVs and 100-row Portal ZIP batches directly with exact integer-cent B-to-C control tie-outs.",
            ),
            (
                "What does VergeDocs 1099 Converter cost compared to Yearli or Sovos?",
                "One-time perpetual licensing is $49 (Standard, 1 seat) or $149 (Practice, 5 seats) — vs. Yearli up to $7.79/form peak ($1,947/yr for 250 forms) or Sovos $669+/yr — backed by a 30-day money-back guarantee.",
            ),
        ],
        "primary_cta": ("Open Browser 1099 Converter ($49)", "/tools/1099-converter/"),
        "secondary_cta": ("Download Free Windows Trial (.exe)", "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-1099Converter-1.0.0-win64.exe"),
        "related_links": [
            ("All 18 1099 & IRIS Rescue Guides", "/1099/"),
            ("IRS FIRE 1099 Format Spec", "/formats/irs-fire-1099/"),
            ("Accounting & Tax 1099 Solution", "/solutions/accounting-tax-1099/"),
        ],
    }


GUIDES_1099: list[dict] = [build_1099_entry(s) for s in FORM_1099_SPECS]
