/* VergeDocs Wave-1 Interactive Conversion Tools (100% Zero-Upload Client-Side)
 * Powers:
 *   1. /tools/1099-converter/    — Zero-Upload 2027 IRS FIRE-to-IRIS Validator & 100-Row Batch Previewer
 *   2. /tools/publisher-rescue/  — Zero-Upload .pub OLE2 File Inspector & Preview Widget
 *   3. /tools/scan-relay/        — M365 535 5.7.139 Fleet Diagnostic & Entra Mail.Send Config Generator
 *
 * Strictly client-side RAM processing. Zero external requests.
 * © 2026 VergeDocs — https://vergedocs.com
 */
(function () {
  "use strict";

  var USPS_STATES = {
    AL: 1, AK: 1, AZ: 1, AR: 1, CA: 1, CO: 1, CT: 1, DE: 1, FL: 1, GA: 1,
    HI: 1, ID: 1, IL: 1, IN: 1, IA: 1, KS: 1, KY: 1, LA: 1, ME: 1, MD: 1,
    MA: 1, MI: 1, MN: 1, MS: 1, MO: 1, MT: 1, NE: 1, NV: 1, NH: 1, NJ: 1,
    NM: 1, NY: 1, NC: 1, ND: 1, OH: 1, OK: 1, OR: 1, PA: 1, RI: 1, SC: 1,
    SD: 1, TN: 1, TX: 1, UT: 1, VT: 1, VA: 1, WA: 1, WV: 1, WI: 1, WY: 1,
    DC: 1, PR: 1, VI: 1, GU: 1, AS: 1, MP: 1, FM: 1, MH: 1, PW: 1, AA: 1, AE: 1, AP: 1
  };

  /* Unified VergeDocs 1099 Converter offline Ed25519 public key (raw 32 bytes, base64url).
   * Exact parity with billing-server/license_issuer.py & tools/1099-converter/license_gate.py.
   */
  var LICENSE_1099_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM";
  var LICENSE_1099_STORAGE_KEY = "vergedocs_1099_license_v1";
  var LICENSE_1099_PREFIX = "vd_1099_v1";
  var LICENSE_1099_PRODUCT_ID = "1099-converter";
  var LICENSE_1099_VALID_TIERS = { standard: 1, firm: 1 };
  var LICENSE_CLOCK_SKEW_MS = 300 * 1000;
  var FREE_PREVIEW_PAYEE_LIMIT = 3;
  var IRIS_PORTAL_MAX_PER_FILE = 100;

  /* Official IRS Publication 1220 p.56 A-Record Type of Return Codes (Pos 26-27).
   * RETURN_TYPE_LABELS lists forms supported for full IRIS CSV export;
   * RECOGNIZED_RETURN_TYPE_LABELS identifies additional Pub. 1220 forms so they are named accurately & blocked from lossy export.
   */
  var RETURN_TYPE_LABELS = {
    "NE": "1099-NEC",
    "A": "1099-MISC",
    "6": "1099-INT",
    "1": "1099-DIV",
    "9": "1099-R",
    "MC": "1099-K",
    "B": "1099-B"
  };

  var RECOGNIZED_RETURN_TYPE_LABELS = {
    "NE": "1099-NEC",
    "A": "1099-MISC",
    "6": "1099-INT",
    "1": "1099-DIV",
    "9": "1099-R",
    "MC": "1099-K",
    "B": "1099-B",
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
    "W": "W-2G"
  };

  /* Official IRS Pub. 1220 Part A, Section 12, Table 1: Participating CF/SF States (32 jurisdictions; MO code 29 removed) */
  var CFSF_CODE_TO_STATE = {
    "01": "AL", "04": "AZ", "05": "AR", "06": "CA", "07": "CO", "08": "CT",
    "10": "DE", "11": "DC", "13": "GA", "15": "HI", "16": "ID", "18": "IN",
    "20": "KS", "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI",
    "27": "MN", "28": "MS", "30": "MT", "31": "NE", "34": "NJ", "35": "NM",
    "37": "NC", "38": "ND", "39": "OH", "40": "OK", "42": "PA", "44": "RI",
    "45": "SC", "55": "WI"
  };

  var CFSF_PARTICIPATING_STATES = {};
  Object.keys(CFSF_CODE_TO_STATE).forEach(function (k) {
    CFSF_PARTICIPATING_STATES[CFSF_CODE_TO_STATE[k]] = 1;
  });

  var NON_CFSF_DIRECT_FILING_STATES = {
    IA: 1, IL: 1, KY: 1, MO: 1, NY: 1, OR: 1, UT: 1, VA: 1, VT: 1, WV: 1
  };
  var NON_CFSF_NO_INCOME_TAX_STATES = {
    AK: 1, FL: 1, NH: 1, NV: 1, SD: 1, TN: 1, TX: 1, WA: 1, WY: 1
  };

  /* All 18 Pub. 1220 payment amount / control total slot codes */
  var B_AMOUNT_CODES = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "A", "B", "C", "D", "E", "F", "G", "H", "J"];

  /* Exact IRS Pub. 1220 B-record 1-based FATCA Filing Requirement Indicator byte position per form */
  var FORM_FATCA_POSITION = {
    "1099-MISC": 548,
    "1099-DIV": 587,
    "1099-INT": 600,
    "1099-B": 619
  };

  /* Form-specific Pub. 1220 p.65 & Pub. 5717 IRIS Taxpayer Portal box column definitions (all 7 supported 1099 forms).
   * Entries: [amountCode, officialIrisHeader, shortBoxLabel]
   */
  var FORM_BOX_DEFINITIONS = {
    "1099-NEC": [
      ["1", "Box 1 - Nonemployee Compensation", "Box 1 (Nonemployee Compensation)"],
      ["3", "Box 3 - Excess golden parachute payments", "Box 3 (Excess Golden Parachute Payments)"],
      ["4", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"]
    ],
    "1099-MISC": [
      ["1", "Box 1 - Rents", "Box 1 (Rents)"],
      ["2", "Box 2 - Royalties", "Box 2 (Royalties)"],
      ["3", "Box 3 - Other income", "Box 3 (Other Income)"],
      ["4", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"],
      ["5", "Box 5 - Fishing boat proceeds", "Box 5 (Fishing Boat Proceeds)"],
      ["6", "Box 6 - Medical and health care payments", "Box 6 (Medical/Health Payments)"],
      ["8", "Box 8 - Substitute payments in lieu of dividends or interest", "Box 8 (Substitute Payments)"],
      ["A", "Box 9 - Crop insurance proceeds", "Box 9 (Crop Insurance)"],
      ["C", "Box 10 - Gross proceeds paid to an attorney", "Box 10 (Attorney Proceeds)"],
      ["F", "Box 11 - Fish purchased for resale", "Box 11 (Fish Purchased for Resale)"],
      ["D", "Box 12 - Section 409A deferrals", "Box 12 (Section 409A Deferrals)"],
      ["E", "Box 15 - Nonqualified deferred compensation", "Box 15 (Nonqualified Deferred Comp / Sec. 409A)"]
    ],
    "1099-INT": [
      ["1", "Box 1 - Interest Income", "Box 1 (Interest Income)"],
      ["2", "Box 2 - Early withdrawal penalty", "Box 2 (Early Withdrawal Penalty)"],
      ["3", "Box 3 - Interest on U.S. Savings Bonds and Treasury obligations", "Box 3 (US Savings Bonds/Treasury)"],
      ["4", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"],
      ["5", "Box 5 - Investment expenses", "Box 5 (Investment Expenses)"],
      ["6", "Box 6 - Foreign tax paid", "Box 6 (Foreign Tax Paid)"],
      ["8", "Box 8 - Tax-exempt interest", "Box 8 (Tax-Exempt Interest)"],
      ["9", "Box 9 - Specified private activity bond interest", "Box 9 (Private Activity Bond Interest)"],
      ["A", "Box 10 - Market discount", "Box 10 (Market Discount)"],
      ["B", "Box 11 - Bond premium", "Box 11 (Bond Premium)"],
      ["E", "Box 12 - Bond premium on Treasury obligations", "Box 12 (Treasury Bond Premium)"],
      ["D", "Box 13 - Bond premium on tax-exempt bond", "Box 13 (Tax-Exempt Bond Premium)"]
    ],
    "1099-DIV": [
      ["1", "Box 1a - Total ordinary dividends", "Box 1a (Ordinary Dividends)"],
      ["2", "Box 1b - Qualified dividends", "Box 1b (Qualified Dividends)"],
      ["3", "Box 2a - Total capital gain distribution", "Box 2a (Capital Gain Distribution)"],
      ["6", "Box 2b - Unrecap. Sec. 1250 gain", "Box 2b (Sec 1250 Gain)"],
      ["7", "Box 2c - Section 1202 gain", "Box 2c (Sec 1202 Gain)"],
      ["8", "Box 2d - Collectibles (28%) gain", "Box 2d (Collectibles Gain)"],
      ["H", "Box 2e - Section 897 ordinary dividends", "Box 2e (Sec 897 Ordinary Dividends)"],
      ["J", "Box 2f - Section 897 capital gain", "Box 2f (Sec 897 Capital Gain)"],
      ["9", "Box 3 - Nondividend distributions", "Box 3 (Nondividend Distributions)"],
      ["A", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"],
      ["5", "Box 5 - Section 199A dividends", "Box 5 (Sec 199A Dividends)"],
      ["B", "Box 6 - Investment expenses", "Box 6 (Investment Expenses)"],
      ["C", "Box 7 - Foreign tax paid", "Box 7 (Foreign Tax Paid)"],
      ["D", "Box 9 - Cash liquidation distributions", "Box 9 (Cash Liquidation)"],
      ["E", "Box 10 - Noncash liquidation distributions", "Box 10 (Noncash Liquidation)"],
      ["F", "Box 12 - Exempt-interest dividends", "Box 12 (Exempt-Interest Dividends)"],
      ["G", "Box 13 - Specified private activity bond interest dividends", "Box 13 (Private Activity Dividends)"]
    ],
    "1099-R": [
      ["1", "Box 1 - Gross distribution", "Box 1 (Gross Distribution)"],
      ["2", "Box 2a - Taxable amount", "Box 2a (Taxable Amount)"],
      ["3", "Box 3 - Capital gain (included in box 2a)", "Box 3 (Capital Gain)"],
      ["4", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"],
      ["5", "Box 5 - Employee contributions/Designated Roth contributions or insurance premiums", "Box 5 (Employee Contributions)"],
      ["6", "Box 6 - Net unrealized appreciation in employer's securities", "Box 6 (Net Unrealized Appreciation)"],
      ["8", "Box 8 - Other/Amount", "Box 8 (Other)"],
      ["9", "Box 9b - Total employee contributions", "Box 9b (Total Employee Contributions)"],
      ["A", "Traditional IRA/SEP/SIMPLE or Roth Conversion", "Traditional IRA/SEP/SIMPLE or Roth Conversion"],
      ["B", "Box 10 - Amount allocable to IRR within 5 years", "Box 10 (Amount Allocable to IRR)"]
    ],
    "1099-K": [
      ["1", "Box 1a - Gross amount of payment card/third party network transactions", "Box 1a (Gross Payment Transactions)"],
      ["2", "Box 1b - Card Not Present transactions", "Box 1b (Card Not Present)"],
      ["4", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"],
      ["5", "Box 5a - January", "Box 5a (January)"],
      ["6", "Box 5b - February", "Box 5b (February)"],
      ["7", "Box 5c - March", "Box 5c (March)"],
      ["8", "Box 5d - April", "Box 5d (April)"],
      ["9", "Box 5e - May", "Box 5e (May)"],
      ["A", "Box 5f - June", "Box 5f (June)"],
      ["B", "Box 5g - July", "Box 5g (July)"],
      ["C", "Box 5h - August", "Box 5h (August)"],
      ["D", "Box 5i - September", "Box 5i (September)"],
      ["E", "Box 5j - October", "Box 5j (October)"],
      ["F", "Box 5k - November", "Box 5k (November)"],
      ["G", "Box 5l - December", "Box 5l (December)"]
    ],
    "1099-B": [
      ["2", "Box 1d - Proceeds", "Box 1d (Proceeds)"],
      ["3", "Box 1e - Cost or other basis", "Box 1e (Cost or Other Basis)"],
      ["4", "Box 4 - Federal income tax withheld", "Box 4 (Federal Tax Withheld)"],
      ["5", "Box 1g - Wash sale loss disallowed", "Box 1g (Wash Sale Loss Disallowed)"],
      ["7", "Box 13 - Bartering", "Box 13 (Bartering)"],
      ["9", "Box 8 - Profit or (loss) realized in 2025 on closed contracts", "Box 8 (Closed Contracts Profit/Loss)"],
      ["A", "Box 9 - Unrealized profit or (loss) on open contracts\u201412/31/2024", "Box 9 (Unrealized Prior Year)"],
      ["B", "Box 10 - Unrealized profit or (loss) on open contracts\u201412/31/2025", "Box 10 (Unrealized Current Year)"],
      ["C", "Box 11 - Aggregate profit or (loss) on contracts", "Box 11 (Aggregate Profit/Loss)"],
      ["D", "Box 1f - Accrued market discount", "Box 1f (Accrued Market Discount)"]
    ]
  };

  var PRIOR_YEAR_ONLY_AMOUNT_CODES = {
    "1099-MISC": {
      "B": [2024, "Excess golden parachute payments moved to Form 1099-NEC Box 3 starting Tax Year 2025."],
      "G": [2019, "1099-MISC Amount Code G (Nonemployee Compensation) is only valid for Tax Year 2019 and prior."]
    }
  };

  var CORRECTED_QUARANTINE_FILENAME = "corrected_records_use_iris_urid_or_a2a.csv";

  /* Exact Official IRS Pub. 5717 IRIS Taxpayer Portal CSV Schemas (TY2025 / TY2026) */
  var IRIS_PORTAL_PAYER_HEADERS = [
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
    "Payer Phone"
  ];

  var IRIS_PORTAL_RECIPIENT_HEADERS = [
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
    "Recipient ZIP/Postal Code"
  ];

  var IRIS_PORTAL_1099K_FILER_HEADERS = [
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
    "Filer Phone"
  ];

  var IRIS_PORTAL_1099K_PAYEE_HEADERS = [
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
    "Payee ZIP/Postal Code"
  ];

  var IRIS_PORTAL_STATE_HEADERS = [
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
    "State 2 - Special Data Entries"
  ];

  var IRIS_PORTAL_TEMPLATE_HEADERS = {
    "1099-NEC": IRIS_PORTAL_PAYER_HEADERS.concat(
      IRIS_PORTAL_RECIPIENT_HEADERS,
      [
        "Office Code",
        "Form Account Number",
        "2nd TIN Notice",
        "Box 1 - Nonemployee Compensation",
        "Box 2 - Payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale",
        "Box 3 - Excess golden parachute payments",
        "Box 4 - Federal income tax withheld"
      ],
      IRIS_PORTAL_STATE_HEADERS
    ),
    "1099-MISC": IRIS_PORTAL_PAYER_HEADERS.concat(
      IRIS_PORTAL_RECIPIENT_HEADERS,
      [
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
        "Box 15 - Nonqualified deferred compensation"
      ],
      IRIS_PORTAL_STATE_HEADERS
    ),
    "1099-INT": IRIS_PORTAL_PAYER_HEADERS.concat(
      IRIS_PORTAL_RECIPIENT_HEADERS,
      [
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
        "Box 14 - Tax-exempt and tax credit bond CUSIP no."
      ],
      IRIS_PORTAL_STATE_HEADERS
    ),
    "1099-DIV": IRIS_PORTAL_PAYER_HEADERS.concat(
      IRIS_PORTAL_RECIPIENT_HEADERS,
      [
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
        "Box 13 - Specified private activity bond interest dividends"
      ],
      IRIS_PORTAL_STATE_HEADERS
    ),
    "1099-R": IRIS_PORTAL_PAYER_HEADERS.concat(
      IRIS_PORTAL_RECIPIENT_HEADERS,
      [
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
        "Box 13 - Date of Payment"
      ],
      IRIS_PORTAL_STATE_HEADERS
    ),
    "1099-K": IRIS_PORTAL_1099K_FILER_HEADERS.concat(
      IRIS_PORTAL_1099K_PAYEE_HEADERS,
      [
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
        "Box 5l - December"
      ],
      IRIS_PORTAL_STATE_HEADERS
    ),
    "1099-B": IRIS_PORTAL_PAYER_HEADERS.concat(
      IRIS_PORTAL_RECIPIENT_HEADERS,
      [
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
        "Box 11 - Aggregate profit or (loss) on contracts"
      ],
      IRIS_PORTAL_STATE_HEADERS
    )
  };

  /* Legacy summary CSV header columns (kept strictly for legacy summary exports) */
  var IRIS_CSV_BASE_HEADERS = [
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
    "Account Number"
  ];

  var IRIS_CSV_EXTRA_HEADERS_DEFAULT = [
    "Direct Sales Indicator",
    "Second TIN Notice",
    "FATCA Filing Requirement",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code"
  ];

  var IRIS_CSV_EXTRA_HEADERS_1099R = [
    "Box 7 Distribution Code",
    "Box 2b Taxable Amount Not Determined",
    "Box 7 IRA/SEP/SIMPLE",
    "Box 2b Total Distribution",
    "Second TIN Notice",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code"
  ];

  var IRIS_CSV_EXTRA_HEADERS_1099K = [
    "Filer Type Indicator",
    "Payment Type Indicator",
    "Second TIN Notice",
    "State Income Tax Withheld",
    "Local Income Tax Withheld",
    "Combined Fed State Code"
  ];

  var NAME_SUFFIXES = {
    JR: 1, SR: 1, II: 1, III: 1, IV: 1, V: 1, PHD: 1, MD: 1, ESQ: 1, CPA: 1
  };

  var BUSINESS_ENTITY_TOKENS = {
    LLC: 1, INC: 1, CORP: 1, CORPORATION: 1, LTD: 1, LP: 1, LLP: 1, PLLC: 1, PC: 1, PA: 1,
    CO: 1, COMPANY: 1, HOLDINGS: 1, GROUP: 1, SERVICES: 1, PARTNERS: 1, TRUST: 1,
    BANK: 1, ASSOCIATION: 1, ENTERPRISES: 1, SYSTEMS: 1, SOLUTIONS: 1, LABS: 1,
    CAPITAL: 1, PROPERTIES: 1, MANAGEMENT: 1, FUND: 1, FOUNDATION: 1, INSTITUTE: 1
  };

  /* Per-form [primaryCode, withholdingCode, primaryHeader, withholdingHeader] */
  var FORM_AMOUNT_META = {
    "1099-NEC":  ["1", "4", "Box 1 - Nonemployee Compensation", "Box 4 - Federal income tax withheld"],
    "1099-MISC": ["1", "4", "Box 1 - Rents", "Box 4 - Federal income tax withheld"],
    "1099-INT":  ["1", "4", "Box 1 - Interest Income", "Box 4 - Federal income tax withheld"],
    "1099-DIV":  ["1", "A", "Box 1a - Total ordinary dividends", "Box 4 - Federal income tax withheld"],
    "1099-B":    ["2", "4", "Box 1d - Proceeds", "Box 4 - Federal income tax withheld"],
    "1099-R":    ["1", "4", "Box 1 - Gross distribution", "Box 4 - Federal income tax withheld"],
    "1099-K":    ["1", "4", "Box 1a - Gross amount of payment card/third party network transactions", "Box 4 - Federal income tax withheld"],
    "1098":      ["1", "4", "Box 1 - Mortgage interest received", "Federal income tax withheld"],
    "1099-G":    ["1", "4", "Box 1 - Unemployment compensation", "Box 4 - Federal income tax withheld"],
    "1099-C":    ["2", "4", "Box 2 - Amount of debt discharged", "Federal income tax withheld"],
    "1099-S":    ["2", "4", "Box 2 - Gross proceeds", "Federal income tax withheld"],
    "1099-PATR": ["1", "4", "Box 1 - Patronage dividends", "Box 4 - Federal income tax withheld"]
  };

  /* Official IRS 2-digit EIN campus prefixes */
  var VALID_EIN_PREFIXES = {};
  (function () {
    var ranges = [[1, 6], [10, 16], [20, 27], [30, 48], [50, 68], [71, 77], [80, 88], [90, 95]];
    ranges.forEach(function (r) {
      for (var n = r[0]; n <= r[1]; n++) {
        VALID_EIN_PREFIXES[(n < 10 ? "0" : "") + n] = 1;
      }
    });
    VALID_EIN_PREFIXES["98"] = 1;
    VALID_EIN_PREFIXES["99"] = 1;
  })();

  /* Valid IRS ITIN 4th-5th digit groups (50-65, 70-88, 90-92, 94-99) */
  function isValidItinGroup(g) {
    return (g >= 50 && g <= 65) || (g >= 70 && g <= 88) || (g >= 90 && g <= 92) || (g >= 94 && g <= 99);
  }

  var TIN_TYPE_LABELS = {
    "1": "EIN",
    "2": "SSN"
  };

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMoneyCents(cents) {
    var num = Number(cents) || 0;
    var neg = num < 0;
    var val = Math.abs(num) / 100;
    return (neg ? "-$" : "$") + val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function formatBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(2) + " MB";
  }

  function sanitizeCsvCell(v) {
    var s = String(v == null ? "" : v);
    if (!s) return "";
    if (/^-?\d+(?:\.\d+)?$/.test(s)) return s;
    var first = s.charAt(0);
    if (first === "=" || first === "+" || first === "-" || first === "@" || first === "\t" || first === "\r") {
      return "'" + s;
    }
    var trimmed = s.replace(/^[ \t\r\n]+/, "");
    if (trimmed && /^[=+\-@]/.test(trimmed) && !/^-?\d+(?:\.\d+)?$/.test(trimmed)) {
      return "'" + s;
    }
    return s;
  }

  function csvCell(v) {
    var s = sanitizeCsvCell(v);
    if (/[",\r\n]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  function decodeLatin1Bytes(bytes) {
    if (!bytes || !bytes.length) return "";
    if (typeof TextDecoder !== "undefined") {
      try {
        return new TextDecoder("iso-8859-1").decode(bytes);
      } catch (_) {
        // Fallback below
      }
    }
    var chunks = [];
    for (var i = 0; i < bytes.length; i += 8192) {
      var slice = bytes.subarray(i, Math.min(bytes.length, i + 8192));
      chunks.push(String.fromCharCode.apply(null, slice));
    }
    return chunks.join("");
  }

  function triggerLocalDownload(filename, content, mimeType) {
    var blob = new Blob([content], { type: mimeType || "text/plain;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  function copyTextWithFeedback(text, btn, defaultLabel) {
    var done = function () {
      btn.textContent = "Copied";
      setTimeout(function () { btn.textContent = defaultLabel; }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () {
        fallbackCopy(text, done);
      });
    } else {
      fallbackCopy(text, done);
    }
  }

  function fallbackCopy(text, cb) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (_) {}
    document.body.removeChild(ta);
    if (cb) cb();
  }

  /* =========================================================================
   * MODULE 1: Zero-Upload 2027 IRS FIRE-to-IRIS Validator & Batch Previewer
   * ========================================================================= */
  function padFixed(str, len, padChar, alignRight) {
    var s = String(str == null ? "" : str);
    var ch = padChar || " ";
    if (s.length > len) return s.slice(0, len);
    var fill = new Array(len - s.length + 1).join(ch);
    return alignRight ? fill + s : s + fill;
  }

  function makeFixedRecord(len, placements) {
    var chars = new Array(len + 1).join(" ").split("");
    placements.forEach(function (p) {
      var pos1 = p[0];
      var width = p[1];
      var val = padFixed(p[2], width, p[3] || " ", !!p[4]);
      for (var i = 0; i < width && (pos1 - 1 + i) < len; i++) {
        chars[pos1 - 1 + i] = val.charAt(i);
      }
    });
    return chars.join("");
  }

  function buildSampleFire2026() {
    /* 12 realistic Payee B-records for Tax Year 2026 1099-NEC (due Feb 1, 2027).
     * Exact IRS Publication 1220 750-byte field positions.
     * Intentionally includes 2 pre-flight errors so buyers see the validator catch them:
     *   - Payee #3: Truncated 8-digit TIN ("99004128") — classic Excel/ERP zero-strip bug
     *   - Payee #5: Invalid USPS state code ("XX") — causes immediate IRS IRIS rejection
     */
    var payees = [
      { tinType: "1", tin: "990014821", acct: "VEND-1042", ctrl: "NORT", name: "NORTHSTAR CIVIL SURVEY LLC", name2: "", addr: "410 CONGRESS ST STE 400", city: "BOSTON", state: "MA", zip: "02108", box1: 4850000, box4: 0 },
      { tinType: "2", tin: "800128842", acct: "CONT-2019", ctrl: "CONT", name: "CONTRACTOR ONE CONSULTING", name2: "", addr: "84 FEDERAL ST", city: "HOBOKEN", state: "NJ", zip: "07030", box1: 1940050, box4: 465612 },
      { tinType: "1", tin: "99004128",  acct: "VEND-1088", ctrl: "CASC", name: "CASCADE FIELD SURVEYING LLC", name2: "", addr: "1120 NW FLANDERS ST", city: "PORTLAND", state: "OR", zip: "97209", box1: 3125000, box4: 0 },
      { tinType: "2", tin: "800245179", acct: "CONT-2084", ctrl: "CONT", name: "CONTRACTOR TWO STRUCTURAL PE", name2: "", addr: "19 STATE ST", city: "HARTFORD", state: "CT", zip: "06103", box1: 1485000, box4: 0 },
      { tinType: "1", tin: "990035904", acct: "VEND-1155", ctrl: "HARB", name: "HARBORVIEW ELECTRICAL SUPPLY", name2: "", addr: "225 WATER ST", city: "NEWARK", state: "XX", zip: "07102", box1: 6280000, box4: 0 },
      { tinType: "1", tin: "990051203", acct: "VEND-1190", ctrl: "PINE", name: "PINECREST GEOTECH SERVICES INC", name2: "", addr: "88 COMMERCIAL ST", city: "PORTLAND", state: "ME", zip: "04101", box1: 2745000, box4: 0 },
      { tinType: "2", tin: "800319402", acct: "CONT-2114", ctrl: "CONT", name: "CONTRACTOR THREE COMPLIANCE CPA", name2: "", addr: "300 ELM ST", city: "MANCHESTER", state: "NH", zip: "03101", box1: 1890000, box4: 0 },
      { tinType: "1", tin: "990063418", acct: "VEND-1212", ctrl: "ALDE", name: "ALDERBROOK RIGGING & CRANE LLC", name2: "", addr: "512 MARKET ST", city: "TACOMA", state: "WA", zip: "98402", box1: 5412500, box4: 0 },
      { tinType: "1", tin: "990074192", acct: "VEND-1248", ctrl: "SUMM", name: "SUMMIT THERMAL INSPECTION INC", name2: "", addr: "740 17TH ST STE 900", city: "DENVER", state: "CO", zip: "80202", box1: 2260000, box4: 0 },
      { tinType: "2", tin: "800482195", acct: "CONT-2160", ctrl: "CONT", name: "CONTRACTOR FOUR CONTROLS ENG", name2: "", addr: "1450 CONGRESS AVE", city: "AUSTIN", state: "TX", zip: "78701", box1: 3180000, box4: 0 },
      { tinType: "1", tin: "990081560", acct: "VEND-1291", ctrl: "REDB", name: "REDBRIDGE SAFETY AUDITORS LLC", name2: "", addr: "101 N TRYON ST", city: "CHARLOTTE", state: "NC", zip: "28246", box1: 1640000, box4: 0 },
      { tinType: "1", tin: "990092347", acct: "VEND-1305", ctrl: "IRON", name: "IRONWOOD ENVIRONMENTAL LABS", name2: "", addr: "2100 POWELL ST", city: "EMERYVILLE", state: "CA", zip: "94608", box1: 3665000, box4: 0 }
    ];

    var totalBox1 = payees.reduce(function (a, p) { return a + p.box1; }, 0);
    var totalBox4 = payees.reduce(function (a, p) { return a + p.box4; }, 0);

    /* Pub 1220 T-Record: City=230-269, State=270-271, ZIP=272-280 */
    var recT = makeFixedRecord(750, [
      [1, 1, "T"],
      [2, 4, "2026"],
      [7, 9, "990090001"],
      [16, 5, "9Z401"],
      [30, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [110, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [190, 40, "100 SUMMER ST STE 1200"],
      [230, 40, "BOSTON"],
      [270, 2, "MA"],
      [272, 9, "02116"],
      [296, 8, String(payees.length), "0", true],
      [304, 40, "AP COMPLIANCE"],
      [344, 15, "6175550199"],
      [500, 8, "00000001"]
    ]);

    /* Pub 1220 A-Record: Amount Codes=28-45, Addr=134-173, City=174-213, State=214-215, ZIP=216-224 */
    var recA = makeFixedRecord(750, [
      [1, 1, "A"],
      [2, 4, "2026"],
      [12, 9, "990090001"],
      [21, 4, "MERI"],
      [26, 2, "NE"],
      [28, 18, "14"],
      [53, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [134, 40, "100 SUMMER ST STE 1200"],
      [174, 40, "BOSTON"],
      [214, 2, "MA"],
      [216, 9, "02116"],
      [500, 8, "00000002"]
    ]);

    /* Pub 1220 B-Record: Foreign Ind=287, Name 1=288-327, Name 2=328-367, Addr=368-407, City=448-487, State=488-489, ZIP=490-498 */
    var recBs = payees.map(function (p, idx) {
      return makeFixedRecord(750, [
        [1, 1, "B"],
        [2, 4, "2026"],
        [7, 4, p.ctrl],
        [11, 1, p.tinType],
        [12, 9, p.tin],
        [21, 20, p.acct],
        [55, 12, String(p.box1), "0", true],
        [91, 12, String(p.box4), "0", true],
        [287, 1, " "],
        [288, 40, p.name],
        [328, 40, p.name2 || ""],
        [368, 40, p.addr],
        [448, 40, p.city],
        [488, 2, p.state],
        [490, 9, p.zip],
        [500, 8, String(idx + 3), "0", true]
      ]);
    });

    var recC = makeFixedRecord(750, [
      [1, 1, "C"],
      [2, 8, String(payees.length), "0", true],
      [16, 18, String(totalBox1), "0", true],
      [70, 18, String(totalBox4), "0", true],
      [500, 8, String(payees.length + 3), "0", true]
    ]);

    var recF = makeFixedRecord(750, [
      [1, 1, "F"],
      [2, 8, "00000001"],
      [50, 8, String(payees.length), "0", true],
      [500, 8, String(payees.length + 4), "0", true]
    ]);

    return [recT, recA].concat(recBs, [recC, recF]).join("\n");
  }

  function validateTin(rawTin, tinType) {
    var clean = String(rawTin || "").replace(/[^0-9]/g, "");
    if (clean.length !== 9) {
      return { valid: false, reason: "Expected 9 digits (found " + clean.length + ")" };
    }
    if (/^(\d)\1{8}$/.test(clean)) {
      return { valid: false, reason: "Repeating digits placeholder" };
    }
    if (clean === "123456789" || clean === "987654321") {
      return { valid: false, reason: "Sequential digits placeholder" };
    }
    if (tinType === "2") {
      var area = parseInt(clean.slice(0, 3), 10);
      var grp = parseInt(clean.slice(3, 5), 10);
      var serial = parseInt(clean.slice(5), 10);
      if (area === 0 || area === 666) {
        return { valid: false, reason: "Invalid SSN area prefix (" + clean.slice(0, 3) + ")" };
      }
      if (area >= 900) {
        if (!isValidItinGroup(grp)) {
          return { valid: false, reason: "Invalid ITIN group (" + clean.slice(3, 5) + ")" };
        }
      } else if (grp === 0) {
        return { valid: false, reason: "Invalid zero SSN group (00)" };
      }
      if (serial === 0) {
        return { valid: false, reason: "Invalid zero SSN/ITIN serial (0000)" };
      }
      return { valid: true, reason: "" };
    }
    if (tinType === "1") {
      var prefix = clean.slice(0, 2);
      if (!VALID_EIN_PREFIXES[prefix]) {
        return { valid: false, reason: "Unassigned IRS EIN prefix (" + prefix + ")" };
      }
      if (clean.slice(2) === "0000000") {
        return { valid: false, reason: "Invalid all-zero EIN serial" };
      }
      return { valid: true, reason: "" };
    }
    /* Unknown TIN type: accept if valid as either EIN or SSN/ITIN */
    if (validateTin(clean, "1").valid || validateTin(clean, "2").valid) {
      return { valid: true, reason: "" };
    }
    return { valid: false, reason: "Failed strict IRS EIN/SSN/ITIN digit validation" };
  }

  function parseFireAmountCents(raw, allowNegative) {
    var s = String(raw == null ? "" : raw).trim();
    if (!s) return { cents: 0, valid: true };
    if (s.charAt(0) === "-") {
      var restNeg = s.slice(1).trim();
      if (!allowNegative) {
        return { cents: 0, valid: false, reason: "Negative amount not permitted in this box" };
      }
      if (/^\d+$/.test(restNeg)) {
        return { cents: -parseInt(restNeg, 10), valid: true };
      }
      return { cents: 0, valid: false, reason: "Non-numeric negative amount" };
    }
    if (s.charAt(0) === "+") {
      var restPos = s.slice(1).trim();
      if (/^\d+$/.test(restPos)) {
        return { cents: parseInt(restPos, 10), valid: true };
      }
      return { cents: 0, valid: false, reason: "Non-numeric signed amount" };
    }
    if (/^\d+$/.test(s)) {
      return { cents: parseInt(s, 10), valid: true };
    }
    return { cents: 0, valid: false, reason: "Non-numeric amount" };
  }

  function maskTin(rawTin, tinType) {
    var cleaned = String(rawTin || "").trim();
    if (!cleaned) return "";
    var digits = cleaned.replace(/[^0-9]/g, "");
    if (digits.length <= 4) {
      return "***-**-****";
    }
    var last4 = digits.slice(-4);
    if (tinType === "1") return "**-***" + last4;
    if (tinType === "2") return "***-**-" + last4;
    return "*****" + last4;
  }

  function formatCentsPlain(cents) {
    var n = Number(cents) || 0;
    var neg = n < 0;
    var abs = Math.abs(Math.round(n));
    var dollars = Math.floor(abs / 100);
    var rem = abs % 100;
    return (neg ? "-" : "") + dollars + "." + (rem < 10 ? "0" : "") + rem;
  }

  function encodeUtf8Bytes(str) {
    var s = String(str == null ? "" : str);
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(s);
    }
    var out = [];
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c < 0x80) {
        out.push(c);
      } else if (c < 0x800) {
        out.push(0xC0 | (c >> 6), 0x80 | (c & 0x3F));
      } else {
        out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F));
      }
    }
    return new Uint8Array(out);
  }

  function decodeUtf8Bytes(bytes) {
    if (typeof TextDecoder !== "undefined") {
      return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    }
    var s = "";
    for (var i = 0; i < bytes.length; i++) {
      s += String.fromCharCode(bytes[i]);
    }
    return decodeURIComponent(escape(s));
  }

  function b64urlToBytes(segment) {
    if (typeof segment !== "string" || !segment || !/^[A-Za-z0-9_-]+$/.test(segment)) {
      throw new Error("Invalid base64url segment.");
    }
    var b64 = segment.replace(/-/g, "+").replace(/_/g, "/");
    var pad = (4 - (b64.length % 4)) % 4;
    if (pad) b64 += new Array(pad + 1).join("=");
    var bin = atob(b64);
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) {
      out[i] = bin.charCodeAt(i) & 0xFF;
    }
    return out;
  }

  function parseStrictIsoMs(rawVal) {
    if (typeof rawVal !== "string" || !rawVal.trim()) return NaN;
    var s = rawVal.trim();
    if (!/^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$/.test(s)) {
      return NaN;
    }
    return Date.parse(s);
  }

  /* =========================================================================
   * Zero-Dependency Browser WebCrypto Ed25519 Offline License Verifier
   * ========================================================================= */
  function verify1099LicenseOffline(token) {
    return Promise.resolve().then(function () {
      if (typeof token !== "string" || !token.trim()) {
        return { valid: false, code: "license_missing", message: "Paste a vd_1099_v1 license key to unlock." };
      }
      var trimmed = token.trim();
      var parts = trimmed.split(".");
      if (parts.length !== 3 || parts[0] !== LICENSE_1099_PREFIX) {
        return {
          valid: false,
          code: "license_malformed",
          message: "Invalid license key format. Expected vd_1099_v1.<payload>.<signature>."
        };
      }
      var prefix = parts[0];
      var payloadB64 = parts[1];
      var sigB64 = parts[2];

      if (typeof crypto === "undefined" || !crypto.subtle || typeof crypto.subtle.importKey !== "function") {
        return {
          valid: false,
          code: "webcrypto_unavailable",
          message: "Browser WebCrypto API requires HTTPS or localhost. Open on https://vergedocs.com or use the offline desktop app."
        };
      }

      var pubKeyBytes;
      var sigBytes;
      var payloadBytes;
      try {
        pubKeyBytes = b64urlToBytes(LICENSE_1099_PUBLIC_KEY_B64URL);
        sigBytes = b64urlToBytes(sigB64);
        payloadBytes = b64urlToBytes(payloadB64);
      } catch (e) {
        return { valid: false, code: "license_malformed", message: "License key contains invalid base64url characters." };
      }

      if (pubKeyBytes.length !== 32 || sigBytes.length !== 64) {
        return { valid: false, code: "license_malformed", message: "Invalid Ed25519 key or signature length." };
      }

      var signingInput = encodeUtf8Bytes(prefix + "." + payloadB64);
      return crypto.subtle.importKey("raw", pubKeyBytes, { name: "Ed25519" }, false, ["verify"])
        .then(function (cryptoKey) {
          return crypto.subtle.verify("Ed25519", cryptoKey, sigBytes, signingInput);
        })
        .then(function (sigOk) {
          if (!sigOk) {
            return {
              valid: false,
              code: "license_invalid_signature",
              message: "Offline Ed25519 signature verification failed — key is tampered or invalid."
            };
          }

          var payload;
          try {
            payload = JSON.parse(decodeUtf8Bytes(payloadBytes));
          } catch (_) {
            return { valid: false, code: "license_malformed", message: "License payload JSON could not be decoded." };
          }
          if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
            return { valid: false, code: "license_malformed", message: "License payload must be a JSON object." };
          }

          var product = String(payload.product || "").trim();
          if (product !== LICENSE_1099_PRODUCT_ID) {
            return {
              valid: false,
              code: "license_wrong_product",
              message: "License key is for product '" + (product || "unknown") + "', not '1099-converter'."
            };
          }

          var org = String(payload.org || "").trim();
          if (!org) {
            return { valid: false, code: "license_malformed", message: "License payload is missing organization name." };
          }

          var tier = String(payload.tier || "standard").trim().toLowerCase();
          if (!LICENSE_1099_VALID_TIERS[tier]) {
            return { valid: false, code: "license_malformed", message: "Unsupported license tier '" + tier + "'." };
          }

          var seats = payload.seats !== undefined ? payload.seats : (tier === "firm" ? 5 : 1);
          if (typeof seats !== "number" || Math.floor(seats) !== seats || seats <= 0) {
            return { valid: false, code: "license_malformed", message: "License seat count must be a positive integer." };
          }

          var nowMs = Date.now();
          var issuedMs = parseStrictIsoMs(payload.issued_at);
          if (isNaN(issuedMs)) {
            return { valid: false, code: "license_malformed", message: "License payload has missing or invalid issued_at timestamp." };
          }
          if (issuedMs > nowMs + LICENSE_CLOCK_SKEW_MS) {
            return { valid: false, code: "license_not_yet_valid", message: "License issued_at timestamp is in the future." };
          }

          var expiresAt = null;
          if (payload.expires_at !== null && payload.expires_at !== undefined && payload.expires_at !== "") {
            var expMs = parseStrictIsoMs(payload.expires_at);
            if (isNaN(expMs)) {
              return { valid: false, code: "license_malformed", message: "License payload has invalid expires_at timestamp." };
            }
            if (expMs < nowMs - LICENSE_CLOCK_SKEW_MS) {
              return { valid: false, code: "license_expired", message: "License expired on " + String(payload.expires_at) + "." };
            }
            expiresAt = String(payload.expires_at);
          }

          return {
            valid: true,
            code: "ok",
            token: trimmed,
            product: product,
            org: org,
            tier: tier,
            tierLabel: tier === "firm" ? "Practice" : "Standard",
            seats: seats,
            licenseId: String(payload.license_id || ""),
            issuedAt: String(payload.issued_at),
            expiresAt: expiresAt
          };
        })
        .catch(function (err) {
          var name = err && err.name ? err.name : "";
          if (name === "NotSupportedError") {
            return {
              valid: false,
              code: "ed25519_unsupported",
              message: "This browser does not support WebCrypto Ed25519. Use Chrome 137+, Edge 137+, Firefox 129+, Safari 17+, or the offline desktop app."
            };
          }
          return {
            valid: false,
            code: "license_verify_error",
            message: "Offline Ed25519 signature verification failed."
          };
        });
    });
  }

  /* RFC 8032 Section 7.1 TEST 2 known-answer Ed25519 verification vector (public, zero secrets) */
  var ED25519_KAT_PK_HEX = "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c";
  var ED25519_KAT_MSG_HEX = "72";
  var ED25519_KAT_SIG_HEX = "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00";

  function hexToBytes(hexStr) {
    var out = new Uint8Array(hexStr.length / 2);
    for (var i = 0; i < out.length; i++) {
      out[i] = parseInt(hexStr.slice(i * 2, i * 2 + 2), 16);
    }
    return out;
  }

  var lastEd25519ProbeResult = null;

  function probeEd25519Support() {
    var unsupportedMsg =
      "This browser does not support WebCrypto Ed25519 signature verification (< Chrome/Edge 137). " +
      "Use the offline Windows Desktop App (.exe) for fulfillment, or upgrade to Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+ before purchasing browser unlock.";
    if (
      typeof crypto === "undefined" ||
      !crypto.subtle ||
      typeof crypto.subtle.importKey !== "function" ||
      typeof crypto.subtle.verify !== "function"
    ) {
      var noApi = {
        supported: false,
        verified: false,
        reason: "Browser WebCrypto Ed25519 API requires HTTPS or localhost on Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+. Use the offline Windows Desktop App (.exe) instead."
      };
      lastEd25519ProbeResult = noApi;
      return Promise.resolve(noApi);
    }
    var pubKeyBytes;
    var katPk;
    var katMsg;
    var katSig;
    var katBadSig;
    try {
      pubKeyBytes = b64urlToBytes(LICENSE_1099_PUBLIC_KEY_B64URL);
      katPk = hexToBytes(ED25519_KAT_PK_HEX);
      katMsg = hexToBytes(ED25519_KAT_MSG_HEX);
      katSig = hexToBytes(ED25519_KAT_SIG_HEX);
      katBadSig = new Uint8Array(katSig);
      katBadSig[0] = katBadSig[0] ^ 0xFF;
    } catch (_) {
      var badInit = { supported: false, verified: false, reason: "WebCrypto Ed25519 probe initialization failed." };
      lastEd25519ProbeResult = badInit;
      return Promise.resolve(badInit);
    }
    return crypto.subtle.importKey("raw", pubKeyBytes, { name: "Ed25519" }, false, ["verify"])
      .then(function () {
        return crypto.subtle.importKey("raw", katPk, { name: "Ed25519" }, false, ["verify"]);
      })
      .then(function (katKey) {
        return Promise.all([
          crypto.subtle.verify("Ed25519", katKey, katSig, katMsg),
          crypto.subtle.verify("Ed25519", katKey, katBadSig, katMsg)
        ]);
      })
      .then(function (checks) {
        var validPass = checks[0] === true;
        var tamperReject = checks[1] === false;
        if (validPass && tamperReject) {
          var okRes = { supported: true, verified: true, reason: "" };
          lastEd25519ProbeResult = okRes;
          return okRes;
        }
        var failRes = { supported: false, verified: false, reason: unsupportedMsg };
        lastEd25519ProbeResult = failRes;
        return failRes;
      })
      .catch(function () {
        var errRes = { supported: false, verified: false, reason: unsupportedMsg };
        lastEd25519ProbeResult = errRes;
        return errRes;
      });
  }

  function loadSaved1099LicenseToken() {
    try {
      return window.localStorage ? (window.localStorage.getItem(LICENSE_1099_STORAGE_KEY) || "") : "";
    } catch (_) {
      return "";
    }
  }

  function save1099LicenseToken(token) {
    try {
      if (window.localStorage) window.localStorage.setItem(LICENSE_1099_STORAGE_KEY, token);
    } catch (_) {}
  }

  function clearSaved1099LicenseToken() {
    try {
      if (window.localStorage) window.localStorage.removeItem(LICENSE_1099_STORAGE_KEY);
    } catch (_) {}
  }

  /* =========================================================================
   * Zero-Dependency Pure-JS PKZIP 2.0 Builder (STORE + IEEE 802.3 CRC-32)
   * ========================================================================= */
  var CRC32_TABLE = null;

  function getCrc32Table() {
    if (CRC32_TABLE) return CRC32_TABLE;
    var tbl = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) {
        c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      }
      tbl[n] = c >>> 0;
    }
    CRC32_TABLE = tbl;
    return tbl;
  }

  function crc32Bytes(u8) {
    var tbl = getCrc32Table();
    var crc = 0xFFFFFFFF;
    for (var i = 0; i < u8.length; i++) {
      crc = tbl[(crc ^ u8[i]) & 0xFF] ^ (crc >>> 8);
    }
    return (crc ^ 0xFFFFFFFF) >>> 0;
  }

  function getDosDateTime(dt) {
    var d = dt || new Date();
    var year = Math.max(1980, d.getFullYear());
    var dosTime = ((d.getHours() & 0x1F) << 11) | ((d.getMinutes() & 0x3F) << 5) | ((d.getSeconds() >> 1) & 0x1F);
    var dosDate = (((year - 1980) & 0x7F) << 9) | (((d.getMonth() + 1) & 0x0F) << 5) | (d.getDate() & 0x1F);
    return { time: dosTime & 0xFFFF, date: dosDate & 0xFFFF };
  }

  function buildZipStore(entries) {
    var nowDos = getDosDateTime(new Date());
    var prepared = [];
    var localTotal = 0;
    var cdTotal = 0;

    for (var i = 0; i < entries.length; i++) {
      var nameBytes = encodeUtf8Bytes(entries[i].name);
      var dataBytes = entries[i].data instanceof Uint8Array
        ? entries[i].data
        : encodeUtf8Bytes(String(entries[i].data == null ? "" : entries[i].data));
      var crc = crc32Bytes(dataBytes);
      prepared.push({
        nameBytes: nameBytes,
        dataBytes: dataBytes,
        crc: crc,
        localOffset: localTotal
      });
      localTotal += 30 + nameBytes.length + dataBytes.length;
      cdTotal += 46 + nameBytes.length;
    }

    var totalSize = localTotal + cdTotal + 22;
    var out = new Uint8Array(totalSize);
    var view = new DataView(out.buffer);
    var pos = 0;

    for (var j = 0; j < prepared.length; j++) {
      var e = prepared[j];
      view.setUint32(pos, 0x04034B50, true);
      view.setUint16(pos + 4, 20, true);
      view.setUint16(pos + 6, 0x0800, true); // UTF-8 filename flag
      view.setUint16(pos + 8, 0, true);      // STORE (method 0)
      view.setUint16(pos + 10, nowDos.time, true);
      view.setUint16(pos + 12, nowDos.date, true);
      view.setUint32(pos + 14, e.crc, true);
      view.setUint32(pos + 18, e.dataBytes.length, true);
      view.setUint32(pos + 22, e.dataBytes.length, true);
      view.setUint16(pos + 26, e.nameBytes.length, true);
      view.setUint16(pos + 28, 0, true);
      out.set(e.nameBytes, pos + 30);
      out.set(e.dataBytes, pos + 30 + e.nameBytes.length);
      pos += 30 + e.nameBytes.length + e.dataBytes.length;
    }

    var cdOffset = pos;
    for (var m = 0; m < prepared.length; m++) {
      var c = prepared[m];
      view.setUint32(pos, 0x02014B50, true);
      view.setUint16(pos + 4, 20, true);
      view.setUint16(pos + 6, 20, true);
      view.setUint16(pos + 8, 0x0800, true);
      view.setUint16(pos + 10, 0, true);
      view.setUint16(pos + 12, nowDos.time, true);
      view.setUint16(pos + 14, nowDos.date, true);
      view.setUint32(pos + 16, c.crc, true);
      view.setUint32(pos + 20, c.dataBytes.length, true);
      view.setUint32(pos + 24, c.dataBytes.length, true);
      view.setUint16(pos + 28, c.nameBytes.length, true);
      view.setUint16(pos + 30, 0, true);
      view.setUint16(pos + 32, 0, true);
      view.setUint16(pos + 34, 0, true);
      view.setUint16(pos + 36, 0, true);
      view.setUint32(pos + 38, 0, true);
      view.setUint32(pos + 42, c.localOffset, true);
      out.set(c.nameBytes, pos + 46);
      pos += 46 + c.nameBytes.length;
    }

    view.setUint32(pos, 0x06054B50, true);
    view.setUint16(pos + 4, 0, true);
    view.setUint16(pos + 6, 0, true);
    view.setUint16(pos + 8, prepared.length, true);
    view.setUint16(pos + 10, prepared.length, true);
    view.setUint32(pos + 12, cdTotal, true);
    view.setUint32(pos + 16, cdOffset, true);
    view.setUint16(pos + 20, 0, true);

    return out;
  }

  /* =========================================================================
   * Pub. 5717 Entity vs. Individual Name Splitting & IRIS CSV Formatting
   * ========================================================================= */
  function splitPersonName(fullName, nameOrder) {
    var cleaned = String(fullName || "").trim().replace(/\s+/g, " ");
    if (!cleaned) return { first: "", middle: "", last: "", suffix: "" };

    var commaIdx = cleaned.indexOf(",");
    if (commaIdx !== -1) {
      var lastPart = cleaned.slice(0, commaIdx).trim();
      var rest = cleaned.slice(commaIdx + 1).trim();
      var restTokens = rest ? rest.split(" ") : [];
      var suffix = "";
      if (restTokens.length >= 2) {
        var maybeSuf = restTokens[restTokens.length - 1].replace(/\.+$/, "").toUpperCase();
        if (NAME_SUFFIXES[maybeSuf]) {
          suffix = restTokens.pop().replace(/\.+$/, "");
        }
      }
      return {
        first: restTokens[0] || "",
        middle: restTokens.length > 1 ? restTokens.slice(1).join(" ") : "",
        last: lastPart,
        suffix: suffix
      };
    }

    var tokens = cleaned.split(" ");
    var suf = "";
    if (tokens.length >= 3) {
      var tail = tokens[tokens.length - 1].replace(/\.+$/, "").toUpperCase();
      if (NAME_SUFFIXES[tail]) {
        suf = tokens.pop().replace(/\.+$/, "");
      }
    }
    if (tokens.length === 1) return { first: tokens[0], middle: "", last: "", suffix: suf };
    var order = String(nameOrder || "first_last").trim().toLowerCase().replace(/-/g, "_");
    if (order === "last_first") {
      if (tokens.length === 2) return { first: tokens[1], middle: "", last: tokens[0], suffix: suf };
      if (tokens.length === 3) return { first: tokens[1], middle: tokens[2], last: tokens[0], suffix: suf };
      return { first: tokens[1], middle: tokens.slice(2).join(" "), last: tokens[0], suffix: suf };
    }
    if (tokens.length === 2) return { first: tokens[0], middle: "", last: tokens[1], suffix: suf };
    if (tokens.length === 3) return { first: tokens[0], middle: tokens[1], last: tokens[2], suffix: suf };
    return { first: tokens[0], middle: tokens[1], last: tokens.slice(2).join(" "), suffix: suf };
  }

  function isIndividualNameOrderAmbiguous(fullName) {
    var cleaned = String(fullName || "").trim().replace(/\s+/g, " ");
    if (!cleaned || cleaned.indexOf(",") !== -1) return false;
    var tokens = cleaned.split(" ");
    if (tokens.length >= 3) {
      var tail = tokens[tokens.length - 1].replace(/\.+$/, "").toUpperCase();
      if (NAME_SUFFIXES[tail]) tokens = tokens.slice(0, -1);
    }
    return tokens.length >= 2;
  }

  function isPayerTinTypeAmbiguous(payerTin) {
    var tin = String(payerTin || "").trim();
    if (!/^\d{9}$/.test(tin)) return false;
    return !!(validateTin(tin, "1").valid && validateTin(tin, "2").valid);
  }

  function resolvePayerTinOverride(payerTin, override) {
    if (!override) return null;
    if (typeof override === "string") {
      var norm = override.trim().toUpperCase();
      return (norm === "EIN" || norm === "SSN") ? norm : null;
    }
    if (typeof override === "object") {
      var tin = String(payerTin || "").trim();
      var candidates = [tin, tin.slice(0, 2) + "-" + tin.slice(2), tin.slice(0, 3) + "-" + tin.slice(3, 5) + "-" + tin.slice(5), "*"];
      for (var i = 0; i < candidates.length; i++) {
        var val = override[candidates[i]];
        if (typeof val === "string") {
          var up = val.trim().toUpperCase();
          if (up === "EIN" || up === "SSN") return up;
        }
      }
    }
    return null;
  }

  function inferPayerTinType(payerTin, payerName, override) {
    var explicit = resolvePayerTinOverride(payerTin, override);
    if (explicit) return explicit;
    var tin = String(payerTin || "").trim();
    if (/^\d{9}$/.test(tin)) {
      var einOk = validateTin(tin, "1").valid;
      var ssnOk = validateTin(tin, "2").valid;
      if (!einOk && ssnOk) {
        var words = String(payerName || "").toUpperCase().split(/\s+/);
        var hasBiz = words.some(function (w) {
          return !!BUSINESS_ENTITY_TOKENS[w.replace(/[.,]+$/, "")];
        });
        if (!hasBiz) return "SSN";
      }
    }
    return "EIN";
  }

  function detectFieldAmbiguities(parsed, overrides) {
    var ov = overrides || {};
    if (ov.confirmed === true) return [];
    var payerTinOverride = ov.payerTinType || null;
    var nameOrderOverride = ov.nameOrder ? String(ov.nameOrder).trim().toLowerCase().replace(/-/g, "_") : "";
    var holds = [];
    var seenPayers = {};

    (parsed.payerGroups || []).forEach(function (grp, idx) {
      var pTin = String(grp.payerTin || "").trim();
      var key = idx + "|" + pTin;
      if (seenPayers[key]) return;
      seenPayers[key] = true;
      var explicitType = resolvePayerTinOverride(pTin, payerTinOverride);
      if (isPayerTinTypeAmbiguous(pTin) && !explicitType) {
        var inferred = inferPayerTinType(pTin, grp.payerName);
        holds.push({
          code: "ambiguous_payer_tin_type",
          recordType: "A",
          line: grp.lineNumber || (idx + 1),
          payerIndex: idx + 1,
          field: "Payer TIN Type",
          rawSource: grp.payerName || "",
          rawTinMasked: maskTin(pTin, ""),
          inferredValue: inferred,
          alternatives: ["EIN", "SSN"],
          message:
            "Payer #" + (idx + 1) + " (" + (grp.payerName || "Payer") + ") has a 9-digit TIN (" + maskTin(pTin, "") +
            ") valid as both EIN and SSN (heuristic defaulted to " + inferred + "). Confirm or override Payer TIN Type before IRS Portal export."
        });
      }
    });

    (parsed.payees || []).forEach(function (p) {
      var rawRecNm = p.rawName !== undefined ? p.rawName : (p.name || "");
      if (String(p.tinType || "").trim() === "2" && isIndividualNameOrderAmbiguous(rawRecNm) && !nameOrderOverride) {
        var fl = splitPersonName(rawRecNm, "first_last");
        var lf = splitPersonName(rawRecNm, "last_first");
        holds.push({
          code: "ambiguous_recipient_name_order",
          recordType: "B",
          line: p.lineNumber || p.rowNum,
          rowNum: p.rowNum,
          field: "Recipient Name",
          rawSource: rawRecNm,
          inferredValue: fl,
          alternatives: { first_last: fl, last_first: lf },
          message:
            "Row #" + p.rowNum + " individual name '" + rawRecNm + "' has no comma (ambiguous between First-Last '" +
            fl.first + " / " + fl.last + "' and Last-First '" + lf.first + " / " + lf.last + "'). Confirm name order before IRS Portal export."
        });
      }
    });

    return holds;
  }

  function formatIrisTin(rawTin, tinTypeLabel, maskTins) {
    var cleaned = String(rawTin || "").trim();
    if (!cleaned) return "";
    var label = String(tinTypeLabel || "").trim().toUpperCase();
    if (maskTins) {
      if (label === "EIN" || label === "QI-EIN" || label === "1") return maskTin(cleaned, "1");
      if (label === "SSN" || label === "ITIN" || label === "ATIN" || label === "2") return maskTin(cleaned, "2");
      return maskTin(cleaned, "");
    }
    if (/^\d{9}$/.test(cleaned)) {
      if (label === "EIN" || label === "QI-EIN" || label === "1") {
        return cleaned.slice(0, 2) + "-" + cleaned.slice(2);
      }
      if (label === "SSN" || label === "ITIN" || label === "ATIN" || label === "2") {
        return cleaned.slice(0, 3) + "-" + cleaned.slice(3, 5) + "-" + cleaned.slice(5);
      }
      return cleaned;
    }
    return cleaned;
  }

  function isCorrectedPayee(payee) {
    var code = String(payee && payee.correctedInd || "").trim().toUpperCase();
    return code === "G" || code === "C";
  }

  function formatPayerIrisFields(payee, maskTins, hyphenateTin, fieldOpts) {
    var fOpts = fieldOpts || {};
    var rawPayerNm = payee.rawPayerName !== undefined ? payee.rawPayerName : (payee.payerName || "");
    var tinType = inferPayerTinType(payee.payerTinRaw, rawPayerNm, fOpts.payerTinType);
    var tinCode = tinType === "SSN" ? "2" : "1";
    var tinOut;
    if (maskTins) {
      tinOut = maskTin(payee.payerTinRaw, tinCode);
    } else if (hyphenateTin) {
      tinOut = formatIrisTin(payee.payerTinRaw, tinType, false);
    } else {
      tinOut = payee.payerTinRaw || "";
    }
    if (tinType === "SSN") {
      var nm = splitPersonName(rawPayerNm, fOpts.nameOrder || "first_last");
      return {
        tinType: "SSN",
        nameType: "I",
        tin: tinOut,
        biz1: "",
        biz2: "",
        first: nm.first,
        middle: nm.middle,
        last: nm.last,
        suffix: nm.suffix,
        rawSourceName: rawPayerNm
      };
    }
    return {
      tinType: "EIN",
      nameType: "B",
      tin: tinOut,
      biz1: rawPayerNm,
      biz2: payee.payerName2 || "",
      first: "",
      middle: "",
      last: "",
      suffix: "",
      rawSourceName: rawPayerNm
    };
  }

  function formatRecipientIrisFields(payee, maskTins, hyphenateTin, fieldOpts) {
    var fOpts = fieldOpts || {};
    var rawRecNm = payee.rawName !== undefined ? payee.rawName : (payee.name || "");
    var ttype = String(payee.tinType || "").trim();
    var tinDigits = String(payee.rawTin || "").trim();
    var tinLabel;
    if (ttype === "2") {
      if (hyphenateTin && /^\d{9}$/.test(tinDigits) && parseInt(tinDigits.slice(0, 3), 10) >= 900) {
        tinLabel = "ITIN";
      } else {
        tinLabel = "SSN";
      }
    } else if (ttype === "1") {
      tinLabel = "EIN";
    } else {
      tinLabel = hyphenateTin ? "UND" : (TIN_TYPE_LABELS[ttype] || (ttype || "UNKNOWN"));
    }

    var tinOut;
    if (maskTins) {
      tinOut = maskTin(payee.rawTin, ttype);
    } else if (hyphenateTin) {
      tinOut = formatIrisTin(payee.rawTin, tinLabel, false);
    } else {
      tinOut = payee.rawTin || "";
    }
    if (ttype === "2") {
      var nm = splitPersonName(rawRecNm, fOpts.nameOrder || "first_last");
      return {
        tinType: tinLabel,
        nameType: "I",
        tin: tinOut,
        biz1: "",
        biz2: "",
        first: nm.first,
        middle: nm.middle,
        last: nm.last,
        suffix: nm.suffix,
        rawSourceName: rawRecNm
      };
    }
    return {
      tinType: tinLabel,
      nameType: "B",
      tin: tinOut,
      biz1: rawRecNm,
      biz2: payee.name2 || "",
      first: "",
      middle: "",
      last: "",
      suffix: "",
      rawSourceName: rawRecNm
    };
  }

  function selectBoxColumnsForForms(formTypes) {
    var unique = [];
    (formTypes || []).forEach(function (ft) {
      if (ft && unique.indexOf(ft) === -1) unique.push(ft);
    });
    if (unique.length === 1 && FORM_BOX_DEFINITIONS[unique[0]]) {
      return FORM_BOX_DEFINITIONS[unique[0]].map(function (triple) {
        return [triple[0], triple[1].replace(" - ", " ")];
      });
    }
    var seenCodes = [];
    unique.forEach(function (ft) {
      var defs = FORM_BOX_DEFINITIONS[ft];
      if (defs) {
        defs.forEach(function (triple) {
          if (seenCodes.indexOf(triple[0]) === -1) seenCodes.push(triple[0]);
        });
      }
    });
    if (!seenCodes.length) seenCodes = ["1", "4"];
    return seenCodes.map(function (c) { return [c, "Payment Amount Code " + c]; });
  }

  function selectIrisExtraHeaders(formTypes) {
    var unique = [];
    (formTypes || []).forEach(function (ft) {
      if (ft && unique.indexOf(ft) === -1) unique.push(ft);
    });
    if (unique.length === 1 && unique[0] === "1099-R") return IRIS_CSV_EXTRA_HEADERS_1099R;
    if (unique.length === 1 && unique[0] === "1099-K") return IRIS_CSV_EXTRA_HEADERS_1099K;
    var hasR = unique.indexOf("1099-R") !== -1;
    var hasK = unique.indexOf("1099-K") !== -1;
    if (!hasR && !hasK) return IRIS_CSV_EXTRA_HEADERS_DEFAULT;
    var cols = ["Direct Sales Indicator", "FATCA Filing Requirement"];
    if (hasR) {
      cols.push(
        "Box 7 Distribution Code",
        "Box 2b Taxable Amount Not Determined",
        "Box 7 IRA/SEP/SIMPLE",
        "Box 2b Total Distribution"
      );
    }
    if (hasK) {
      cols.push("Filer Type Indicator", "Payment Type Indicator");
    }
    cols.push(
      "Second TIN Notice",
      "State Income Tax Withheld",
      "Local Income Tax Withheld",
      "Combined Fed State Code"
    );
    return cols;
  }

  function getIrisPortalHeaders(formTypes, allowDiagnosticMixed) {
    var unique = [];
    (formTypes || []).forEach(function (ft) {
      if (ft && unique.indexOf(ft) === -1) unique.push(ft);
    });
    if (unique.length === 1 && IRIS_PORTAL_TEMPLATE_HEADERS[unique[0]]) {
      return IRIS_PORTAL_TEMPLATE_HEADERS[unique[0]].slice();
    }
    if (!allowDiagnosticMixed) {
      if (unique.length > 1) {
        throw new Error(
          "Mixed form types (" + unique.join(", ") + ") cannot be exported as a single IRS IRIS Taxpayer Portal CSV. " +
          "Use the Per-Form Portal Batch ZIP to emit separate official per-form CSVs, or request a non-portal diagnostic CSV."
        );
      }
      throw new Error("Form type '" + (unique[0] || "unknown") + "' has no verified IRS IRIS Taxpayer Portal CSV template.");
    }
    var seenCodes = [];
    unique.forEach(function (ft) {
      var defs = FORM_BOX_DEFINITIONS[ft];
      if (defs) {
        defs.forEach(function (triple) {
          if (seenCodes.indexOf(triple[0]) === -1) seenCodes.push(triple[0]);
        });
      }
    });
    if (!seenCodes.length) seenCodes = ["1", "4"];
    var middle = [
      "Office Code",
      "Form Account Number",
      "FATCA Filing Requirements",
      "2nd TIN Notice",
      "Direct Sales Indicator"
    ];
    seenCodes.forEach(function (code) {
      middle.push("Payment Amount Code " + code);
    });
    if (unique.indexOf("1099-R") !== -1) {
      middle.push(
        "Box 7 - Distribution code(s)",
        "Box 2b - Taxable amount not determined",
        "IRA/SEP/SIMPLE",
        "Box 2b - Total distribution"
      );
    }
    if (unique.indexOf("1099-K") !== -1) {
      middle.push(
        "Check to indicate if FILER is a (an)",
        "Check to indicate transactions reported are",
        "Box 2 - Merchant category code",
        "Box 3 - Number of payment transactions"
      );
    }
    return IRIS_PORTAL_PAYER_HEADERS.concat(IRIS_PORTAL_RECIPIENT_HEADERS, middle, IRIS_PORTAL_STATE_HEADERS);
  }

  function formatFireDateToIris(raw) {
    var s = String(raw || "").trim();
    if (/^\d{8}$/.test(s)) {
      return s.slice(4, 6) + "/" + s.slice(6, 8) + "/" + s.slice(0, 4);
    }
    return s;
  }

  function map1099kFilerTypeToIris(code) {
    var c = String(code || "").trim().toUpperCase();
    if (c === "1") return "P";
    if (c === "2") return "E";
    return c;
  }

  function map1099kPaymentTypeToIris(code) {
    var c = String(code || "").trim().toUpperCase();
    if (c === "1") return "P";
    if (c === "2") return "T";
    return c;
  }

  function infer1099bFormType(payee) {
    var amts = payee.amountsCents || {};
    if (amts["9"] || amts["A"] || amts["B"] || amts["C"]) return "R";
    if (amts["7"] && !amts["2"]) return "B";
    return "S";
  }

  function resolveCfsfAndState1(payee) {
    var cfsCode = String(payee.combinedFedStateCode || "").trim();
    var cfsState = CFSF_CODE_TO_STATE[cfsCode] || "";
    var hasStateData = !!(payee.stateTaxCents || payee.localTaxCents || cfsState);
    if (!hasStateData) return [cfsState, ""];
    if (cfsState) return [cfsState, cfsState];
    if (!String(payee.foreignInd || "").trim()) {
      var st = String(payee.state || "").trim().toUpperCase();
      if (/^[A-Z]{2}$/.test(st)) return ["", st];
    }
    return ["", ""];
  }

  function buildIrisPortalCsvRow(payee, headers, maskTins, defaultTaxYear, fieldOpts) {
    var payerF = formatPayerIrisFields(payee, maskTins, true, fieldOpts);
    var recF = formatRecipientIrisFields(payee, maskTins, true, fieldOpts);
    var ft = payee.formType;
    var taxYear = payee.taxYear || defaultTaxYear || "2026";
    var payerIsForeign = !!String(payee.payerForeignInd || "").trim();
    var recIsForeign = !!String(payee.foreignInd || "").trim();
    var payerCountry = payerIsForeign ? "" : "US";
    var recCountry = recIsForeign ? "" : "US";
    var payerPhoneClean = String(payee.payerPhone || "").trim();
    var payerPhoneType = payerPhoneClean ? (payerIsForeign ? "I" : "D") : "";

    var stateResolved = resolveCfsfAndState1(payee);
    var cfsfStates = stateResolved[0];
    var state1 = stateResolved[1];
    var state1Tax = payee.stateTaxCents ? formatCentsPlain(payee.stateTaxCents) : "";
    var local1Tax = payee.localTaxCents ? formatCentsPlain(payee.localTaxCents) : "";

    var defs = FORM_BOX_DEFINITIONS[ft] || [];
    var rowBoxCents = 0;
    var boxByHeader = {};
    var boxByCode = {};
    for (var i = 0; i < defs.length; i++) {
      var code = defs[i][0];
      var hdr = defs[i][1];
      var valCents = (payee.amountsCents && payee.amountsCents[code]) || 0;
      if (valCents !== 0) {
        rowBoxCents += valCents;
        var formatted = formatCentsPlain(valCents);
        boxByHeader[hdr] = formatted;
        boxByCode[code] = formatted;
      } else {
        boxByHeader[hdr] = "";
        boxByCode[code] = "";
      }
    }

    var isR = ft === "1099-R";
    var isK = ft === "1099-K";
    var isB = ft === "1099-B";

    var values = {
      "Form Type": ft,
      "Tax Year": taxYear,
      "Payer TIN Type": payerF.tinType,
      "Payer Taxpayer ID Number": payerF.tin,
      "Payer Name Type": payerF.nameType,
      "Payer Business or Entity Name Line 1": payerF.biz1,
      "Payer Business or Entity Name Line 2": payerF.biz2,
      "Payer First Name": payerF.first,
      "Payer Middle Name": payerF.middle,
      "Payer Last Name (Surname)": payerF.last,
      "Payer Suffix": payerF.suffix,
      "Payer Country": payerCountry,
      "Payer Address Line 1": payee.payerAddr || "",
      "Payer Address Line 2": "",
      "Payer City/Town": payee.payerCity || "",
      "Payer State/Province/Territory": payee.payerState || "",
      "Payer ZIP/Postal Code": payee.payerZip || "",
      "Payer Phone Type": payerPhoneType,
      "Payer Phone": payerPhoneClean,
      "Filer TIN Type": payerF.tinType,
      "Filer Taxpayer ID Number": payerF.tin,
      "Filer Name Type": payerF.nameType,
      "Filer Business or Entity Name Line 1": payerF.biz1,
      "Filer Business or Entity Name Line 2": payerF.biz2,
      "Filer First Name": payerF.first,
      "Filer Middle Name": payerF.middle,
      "Filer Last Name (Surname)": payerF.last,
      "Filer Suffix": payerF.suffix,
      "Filer Country": payerCountry,
      "Filer Address Line 1": payee.payerAddr || "",
      "Filer Address Line 2": "",
      "Filer City/Town": payee.payerCity || "",
      "Filer State/Province/Territory": payee.payerState || "",
      "Filer ZIP/Postal Code": payee.payerZip || "",
      "Filer Phone Type": payerPhoneType,
      "Filer Phone": payerPhoneClean,
      "Recipient TIN Type": recF.tinType,
      "Recipient Taxpayer ID Number": recF.tin,
      "Recipient Name Type": recF.nameType,
      "Recipient Business or Entity Name Line 1": recF.biz1,
      "Recipient Business or Entity Name Line 2": recF.biz2,
      "Recipient First Name": recF.first,
      "Recipient Middle Name": recF.middle,
      "Recipient Last Name (Surname)": recF.last,
      "Recipient Suffix": recF.suffix,
      "Recipient Country": recCountry,
      "Recipient Address Line 1": payee.addr || "",
      "Recipient Address Line 2": "",
      "Recipient City/Town": payee.city || "",
      "Recipient State/Province/Territory": payee.state || "",
      "Recipient ZIP/Postal Code": payee.zip || "",
      "Payee TIN Type": recF.tinType,
      "Payee Taxpayer ID Number": recF.tin,
      "Payee Name Type": recF.nameType,
      "Payee Business or Entity Name Line 1": recF.biz1,
      "Payee Business or Entity Name Line 2": recF.biz2,
      "Payee First Name": recF.first,
      "Payee Middle Name": recF.middle,
      "Payee Last Name (Surname)": recF.last,
      "Payee Suffix": recF.suffix,
      "Payee Country": recCountry,
      "Payee Address Line 1": payee.addr || "",
      "Payee Address Line 2": "",
      "Payee City/Town": payee.city || "",
      "Payee State/Province/Territory": payee.state || "",
      "Payee ZIP/Postal Code": payee.zip || "",
      "Office Code": payee.officeCode || "",
      "Form Account Number": payee.acct || "",
      "2nd TIN Notice": payee.secondTinNotice === "2" ? "Y" : "N",
      "FATCA Filing Requirements": (!isR && !isK && payee.fatcaInd === "1") ? "Y" : "N",
      "Direct Sales Indicator": ((ft === "1099-NEC" || ft === "1099-MISC") && payee.directSalesInd === "1") ? "Y" : "N",
      "Box 2 - Payer made direct sales totaling $5,000 or more of consumer products to a recipient for resale":
        (ft === "1099-NEC" && payee.directSalesInd === "1") ? "Y" : "N",
      "Box 7 - Direct sales of $5,000 or more of consumer products to a recipient for resale":
        (ft === "1099-MISC" && payee.directSalesInd === "1") ? "Y" : "N",
      "Box 2b - Taxable amount not determined": (isR && payee.taxableAmountNotDetermined === "1") ? "Y" : "N",
      "Box 2b - Total distribution": (isR && payee.totalDistributionInd === "1") ? "Y" : "N",
      "Box 7 - Distribution code(s)": isR ? (payee.distributionCode || "") : "",
      "IRA/SEP/SIMPLE": (isR && payee.iraSepSimpleInd === "1") ? "Y" : "N",
      "Check to indicate if FILER is a (an)": isK ? map1099kFilerTypeToIris(payee.filerTypeInd) : "",
      "Check to indicate transactions reported are": isK ? map1099kPaymentTypeToIris(payee.paymentTypeInd) : "",
      "Payment Settlement Entity (PSE) Name Line 1": isK ? String(payee.pseName || "").slice(0, 35) : "",
      "Domestic or International Payment Settlement Entity (PSE) Phone Number":
        (isK && payee.psePhone) ? (payerIsForeign ? "I" : "D") : "",
      "Payment Settlement Entity (PSE) Phone Number International Number": isK ? (payee.psePhone || "") : "",
      "Box 2 - Merchant category code": isK ? (payee.merchantCategoryCode || "") : "",
      "Box 3 - Number of payment transactions": isK ? (payee.numberOfPaymentTransactions || "") : "",
      "1099-B Form Type": isB ? infer1099bFormType(payee) : "",
      "CUSIP Number": isB ? String(payee.cusipNumber || "").slice(0, 9) : "",
      "Box 1a - Description of property": isB ? (payee.propertyDescription || "") : "",
      "Box 1b - Date acquired": isB ? formatFireDateToIris(payee.dateAcquired) : "",
      "Box 1c - Date sold or disposed": isB ? formatFireDateToIris(payee.dateSoldOrDisposed) : "",
      "Combined Federal/State Filing (CF/SF) Check all states that apply.": cfsfStates,
      "State 1": state1,
      "State 1 - State Tax Withheld": state1Tax,
      "State 1 - State/Payer state number": "",
      "State 1 - State income": "",
      "State 1 - Local income tax withheld": local1Tax,
      "State 1 - Special Data Entries": "",
      "State 2": "",
      "State 2 - State Tax Withheld": "",
      "State 2 - State/Payer state number": "",
      "State 2 - State income": "",
      "State 2 - Local income tax withheld": "",
      "State 2 - Special Data Entries": ""
    };

    Object.keys(boxByHeader).forEach(function (h) { values[h] = boxByHeader[h]; });
    Object.keys(boxByCode).forEach(function (c) { values["Payment Amount Code " + c] = boxByCode[c]; });

    var row = headers.map(function (col) {
      return Object.prototype.hasOwnProperty.call(values, col) ? values[col] : "";
    });
    return { row: row, boxCents: rowBoxCents };
  }

  function renderCorrectedQuarantineCsv(parsed, maskTins) {
    var corrected = (parsed.payees || []).filter(isCorrectedPayee);
    var headers = [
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
      "All Populated Boxes"
    ];
    var lines = [headers.map(csvCell).join(",")];
    corrected.forEach(function (payee) {
      var pf = formatPayerIrisFields(payee, !!maskTins, true);
      var rf = formatRecipientIrisFields(payee, !!maskTins, true);
      var corrCode = String(payee.correctedInd || "").trim().toUpperCase();
      var pAmt = payee.box1Cents ? formatCentsPlain(payee.box1Cents) : "";
      var wAmt = payee.box4Cents ? formatCentsPlain(payee.box4Cents) : "";
      var stAmt = payee.stateTaxCents ? formatCentsPlain(payee.stateTaxCents) : "";
      var defs = FORM_BOX_DEFINITIONS[payee.formType] || [];
      var labelByCode = {};
      defs.forEach(function (triple) { labelByCode[triple[0]] = triple[2]; });
      var popParts = [];
      B_AMOUNT_CODES.forEach(function (c) {
        var v = (payee.amountsCents && payee.amountsCents[c]) || 0;
        if (v !== 0) {
          popParts.push((labelByCode[c] || ("Code " + c)) + "=" + formatCentsPlain(v));
        }
      });
      var row = [
        String(payee.lineNumber || payee.rowNum),
        corrCode,
        "QUARANTINED: IRS IRIS Portal forbids CSV corrections — correct in-portal via Original URID or IRS A2A XML",
        payee.formType,
        payee.taxYear || parsed.taxYear || "2026",
        pf.tinType,
        pf.tin,
        payee.rawPayerName !== undefined ? payee.rawPayerName : (payee.payerName || ""),
        rf.tinType,
        rf.tin,
        payee.rawName !== undefined ? payee.rawName : (payee.name || ""),
        payee.acct || "",
        payee.state || "",
        payee.zip || "",
        pAmt,
        wAmt,
        stAmt,
        popParts.join("; ")
      ];
      lines.push(row.map(csvCell).join(","));
    });
    return { csvText: lines.join("\n") + "\n", count: corrected.length };
  }

  function buildIrisCsvRow(payee, boxColumns, extraHeaders, maskTins, defaultTaxYear) {
    var payerF = formatPayerIrisFields(payee, maskTins, false);
    var recF = formatRecipientIrisFields(payee, maskTins, false);
    var corrChar = String(payee.correctedInd || "").trim().toUpperCase();
    var correctedVal = (corrChar === "G" || corrChar === "C") ? corrChar : "N";

    var row = [
      payee.taxYear || defaultTaxYear || "2026",
      payee.formType,
      correctedVal,
      payerF.tinType,
      payerF.tin,
      payerF.biz1,
      payerF.biz2,
      payerF.first,
      payerF.middle,
      payerF.last,
      payerF.suffix,
      payee.payerAddr || "",
      payee.payerCity || "",
      payee.payerState || "",
      payee.payerZip || "",
      payee.payerPhone || "",
      recF.tinType,
      recF.tin,
      payee.nameControl || "",
      recF.biz1,
      recF.biz2,
      recF.first,
      recF.middle,
      recF.last,
      recF.suffix,
      payee.foreignInd || "",
      payee.addr || "",
      payee.city || "",
      payee.state || "",
      payee.zip || "",
      payee.acct || ""
    ];

    var rowBoxCents = 0;
    for (var i = 0; i < boxColumns.length; i++) {
      var code = boxColumns[i][0];
      var valCents = (payee.amountsCents && payee.amountsCents[code]) || 0;
      if (valCents !== 0) {
        rowBoxCents += valCents;
        row.push(formatCentsPlain(valCents));
      } else {
        /* Pub. 5717: emit blank "" for unused/zero-dollar optional boxes instead of "0.00" */
        row.push("");
      }
    }

    var isR = payee.formType === "1099-R";
    var isK = payee.formType === "1099-K";
    var extraMap = {
      "Direct Sales Indicator": (!isR && !isK && payee.directSalesInd === "1") ? "X" : "",
      "FATCA Filing Requirement": (!isR && !isK && payee.fatcaInd === "1") ? "X" : "",
      "Box 7 Distribution Code": isR ? (payee.distributionCode || "") : "",
      "Box 2b Taxable Amount Not Determined": (isR && payee.taxableAmountNotDetermined === "1") ? "Y" : "",
      "Box 7 IRA/SEP/SIMPLE": (isR && payee.iraSepSimpleInd === "1") ? "Y" : "",
      "Box 2b Total Distribution": (isR && payee.totalDistributionInd === "1") ? "Y" : "",
      "Filer Type Indicator": isK ? (payee.filerTypeInd || "") : "",
      "Payment Type Indicator": isK ? (payee.paymentTypeInd || "") : "",
      "Second TIN Notice": payee.secondTinNotice === "2" ? "X" : "",
      "State Income Tax Withheld": payee.stateTaxCents ? formatCentsPlain(payee.stateTaxCents) : "",
      "Local Income Tax Withheld": payee.localTaxCents ? formatCentsPlain(payee.localTaxCents) : "",
      "Combined Fed State Code": payee.combinedFedStateCode || ""
    };

    for (var j = 0; j < extraHeaders.length; j++) {
      var h = extraHeaders[j];
      row.push(Object.prototype.hasOwnProperty.call(extraMap, h) ? extraMap[h] : "");
    }

    return { row: row, boxCents: rowBoxCents };
  }

  function zeroSlotMap() {
    var m = {};
    B_AMOUNT_CODES.forEach(function (c) { m[c] = 0; });
    return m;
  }

  function parseFireText(text, filename) {
    var t0 = performance.now();
    var rawStr = String(text == null ? "" : text);
    var normalized = rawStr.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    var hasNewlines = normalized.indexOf("\n") !== -1;
    var trimmedTrailing = normalized.endsWith("\n") ? normalized.slice(0, -1) : normalized;
    var rawLines = trimmedTrailing ? trimmedTrailing.split("\n").filter(function (l) { return l.length > 0; }) : [];
    var records = [];
    var isContinuous = false;

    if (rawLines.length === 1 && rawLines[0].length >= 750 && rawLines[0].length % 750 === 0 && (!hasNewlines || rawLines[0].length > 750)) {
      isContinuous = true;
      for (var i = 0; i < rawLines[0].length; i += 750) {
        records.push(rawLines[0].slice(i, i + 750));
      }
    } else {
      records = rawLines;
    }

    function slice1(line, pos1, len) {
      return line.slice(pos1 - 1, pos1 - 1 + len);
    }

    var counts = { T: 0, A: 0, B: 0, C: 0, K: 0, F: 0, other: 0 };
    var taxYear = "";
    var primaryPayerName = "";
    var formTypesMap = {};
    var unsupportedFormsMap = {};
    var payerGroups = [];
    var currentGroup = null;
    var payees = [];
    var sumBox1 = 0;
    var sumBox4 = 0;
    var non750Count = 0;
    var orphanBCount = 0;
    var amountErrors = [];
    var structureErrors = [];
    var tRecord = null;
    var fRecord = null;

    records.forEach(function (line, lineIdx) {
      var lineNo = lineIdx + 1;
      var len = line.length;
      /* Standard Pub 1220 records are 750 bytes (or 748 payload bytes + 2-byte CRLF) */
      var validLength = (len === 750) || (!isContinuous && hasNewlines && len === 748);
      if (!validLength) non750Count++;

      var rtype = line.charAt(0).toUpperCase();
      if (counts[rtype] !== undefined) {
        counts[rtype]++;
      } else {
        counts.other++;
      }

      if (rtype === "T") {
        var tyT = slice1(line, 2, 4).trim();
        if (tyT) taxYear = tyT;
        var tPayeesRaw = slice1(line, 296, 8).trim();
        tRecord = {
          present: true,
          declaredPayees: /^\d+$/.test(tPayeesRaw) ? parseInt(tPayeesRaw, 10) : 0,
          declaredPayeesValid: !tPayeesRaw || /^\d+$/.test(tPayeesRaw)
        };
      } else if (rtype === "A") {
        var tyA = slice1(line, 2, 4).trim();
        if (tyA) taxYear = tyA;
        var retCode = slice1(line, 26, 2).trim().toUpperCase();
        var supportedForm = Object.prototype.hasOwnProperty.call(RETURN_TYPE_LABELS, retCode);
        var recognizedForm = Object.prototype.hasOwnProperty.call(RECOGNIZED_RETURN_TYPE_LABELS, retCode);
        var formType = supportedForm
          ? RETURN_TYPE_LABELS[retCode]
          : (recognizedForm ? RECOGNIZED_RETURN_TYPE_LABELS[retCode] : ("UNKNOWN(" + (retCode || "BLANK") + ")"));
        if (!supportedForm) {
          unsupportedFormsMap[formType] = true;
          if (recognizedForm) {
            structureErrors.push(
              "Unsupported Pub. 1220 form type " + formType + " (return code '" + retCode + "', pos 26-27) — filing export blocked to prevent lossy box mapping"
            );
          } else {
            structureErrors.push("Unsupported A-Record return type '" + (retCode || "BLANK") + "' (pos 26-27)");
          }
        }
        formTypesMap[formType] = true;
        var pName = slice1(line, 53, 40).trim();
        if (pName && !primaryPayerName) primaryPayerName = pName;
        currentGroup = {
          index: payerGroups.length + 1,
          taxYear: tyA || taxYear || "2026",
          formType: formType,
          supportedForm: supportedForm,
          returnCode: retCode,
          payerTin: slice1(line, 12, 9).trim(),
          payerNameControl: slice1(line, 21, 4).trim(),
          payerForeignInd: slice1(line, 52, 1).trim(),
          rawPayerName: pName,
          payerName: pName || ("Payer #" + (payerGroups.length + 1)),
          payerName2: slice1(line, 93, 40).trim(),
          payerAddr: slice1(line, 134, 40).trim(),
          payerCity: slice1(line, 174, 40).trim(),
          payerState: slice1(line, 214, 2).trim().toUpperCase(),
          payerZip: slice1(line, 216, 9).trim(),
          payerPhone: slice1(line, 225, 15).trim(),
          payees: [],
          sumSlotsCents: zeroSlotMap(),
          sumBox1Cents: 0,
          sumBox4Cents: 0,
          cRecord: null,
          kRecords: []
        };
        payerGroups.push(currentGroup);
      } else if (rtype === "B") {
        if (!currentGroup) {
          orphanBCount++;
          currentGroup = {
            index: payerGroups.length + 1,
            taxYear: taxYear || "2026",
            formType: "1099-NEC",
            supportedForm: true,
            returnCode: "NE",
            payerTin: "",
            payerNameControl: "",
            payerForeignInd: "",
            payerName: "Missing A-Record Payer",
            payerName2: "",
            payerAddr: "",
            payerCity: "",
            payerState: "",
            payerZip: "",
            payerPhone: "",
            payees: [],
            sumSlotsCents: zeroSlotMap(),
            sumBox1Cents: 0,
            sumBox4Cents: 0,
            cRecord: null,
            kRecords: [],
            orphan: true
          };
          payerGroups.push(currentGroup);
        }

        var bTaxYear = slice1(line, 2, 4).trim() || currentGroup.taxYear || taxYear || "2026";
        var correctedInd = slice1(line, 6, 1).trim();
        var nameControl = slice1(line, 7, 4).trim();
        var tinType = slice1(line, 11, 1).trim();
        var rawTin = slice1(line, 12, 9).trim();
        var acct = slice1(line, 21, 20).trim();
        var officeCode = slice1(line, 41, 4).trim();
        var formMeta = FORM_AMOUNT_META[currentGroup.formType] || ["1", "4", "Primary Box Amount", "Federal Income Tax Withheld"];
        var primaryCode = formMeta[0];
        var whCode = formMeta[1];

        var formDefs = FORM_BOX_DEFINITIONS[currentGroup.formType] || [];
        var validBoxCodeSet = {};
        formDefs.forEach(function (triple) { validBoxCodeSet[triple[0]] = 1; });
        var priorOnlyMap = PRIOR_YEAR_ONLY_AMOUNT_CODES[currentGroup.formType] || {};

        var amountsCents = zeroSlotMap();
        var amtErrors = [];
        B_AMOUNT_CODES.forEach(function (code, idx) {
          var rawSlot = slice1(line, 55 + idx * 12, 12);
          var allowNeg = (currentGroup.formType === "1099-B" && code !== "4");
          var parsedAmt = parseFireAmountCents(rawSlot, allowNeg);
          if (!parsedAmt.valid) {
            var bAmtErr = "Amount " + code + ": " + parsedAmt.reason;
            amtErrors.push(bAmtErr);
            amountErrors.push("Payee #" + (payees.length + 1) + " " + bAmtErr);
          }
          amountsCents[code] = parsedAmt.cents;
          currentGroup.sumSlotsCents[code] += parsedAmt.cents;
          if (parsedAmt.valid && parsedAmt.cents !== 0 && currentGroup.supportedForm && !validBoxCodeSet[code]) {
            var priorInfo = priorOnlyMap[code];
            var unmappedErr = priorInfo
              ? ("Unmapped prior-year Amount Code " + code + " (" + formatMoneyCents(parsedAmt.cents) + "): " + priorInfo[1])
              : ("Unmapped Amount Code " + code + " (" + formatMoneyCents(parsedAmt.cents) + ") has no destination on " + currentGroup.formType);
            amtErrors.push(unmappedErr);
            amountErrors.push("Payee #" + (payees.length + 1) + " " + unmappedErr);
          }
        });

        var primaryCents = amountsCents[primaryCode] || 0;
        var whCents = amountsCents[whCode] || 0;

        /* IRS Pub 1220 B-record exact offsets: pos 287 Foreign Ind, 288-327 Name 1, 328-367 Name 2 */
        var foreignInd = slice1(line, 287, 1).trim();
        var name1 = slice1(line, 288, 40).trim();
        var name2 = slice1(line, 328, 40).trim();
        var displayName = name1 || ("Payee #" + (payees.length + 1));
        var addr = slice1(line, 368, 40).trim();
        var city = slice1(line, 448, 40).trim();
        var state = slice1(line, 488, 2).trim().toUpperCase();
        var zip = slice1(line, 490, 9).trim();
        var seq = slice1(line, 500, 8).trim() || String(lineNo);
        var secondTinNotice = slice1(line, 544, 1).trim();

        var directSalesInd = "";
        var fatcaInd = "";
        var distributionCode = "";
        var taxableAmountNotDetermined = "";
        var iraSepSimpleInd = "";
        var totalDistributionInd = "";
        var filerTypeInd = "";
        var paymentTypeInd = "";
        var numberOfPaymentTransactions = "";
        var merchantCategoryCode = "";
        var pseName = "";
        var psePhone = "";
        var dateSoldOrDisposed = "";
        var cusipNumber = "";
        var propertyDescription = "";
        var dateAcquired = "";

        if (currentGroup.formType === "1099-R") {
          distributionCode = slice1(line, 545, 2).trim();
          taxableAmountNotDetermined = slice1(line, 547, 1).trim();
          iraSepSimpleInd = slice1(line, 548, 1).trim();
          totalDistributionInd = slice1(line, 549, 1).trim();
        } else if (currentGroup.formType === "1099-K") {
          filerTypeInd = slice1(line, 547, 1).trim();
          paymentTypeInd = slice1(line, 548, 1).trim();
          var rawTxCnt = slice1(line, 549, 13).trim();
          if (/^\d+$/.test(rawTxCnt)) {
            var txInt = parseInt(rawTxCnt, 10);
            numberOfPaymentTransactions = txInt > 0 ? String(txInt) : "";
          } else {
            numberOfPaymentTransactions = rawTxCnt;
          }
          merchantCategoryCode = slice1(line, 605, 4).trim();
          pseName = slice1(line, 609, 40).trim();
          psePhone = slice1(line, 649, 15).trim();
        } else {
          if (currentGroup.formType === "1099-NEC" || currentGroup.formType === "1099-MISC") {
            directSalesInd = slice1(line, 547, 1).trim();
          }
          if (currentGroup.formType === "1099-B") {
            dateSoldOrDisposed = slice1(line, 548, 8).trim();
            cusipNumber = slice1(line, 556, 13).trim();
            propertyDescription = slice1(line, 569, 39).trim();
            dateAcquired = slice1(line, 608, 8).trim();
          }
          var fatcaPos = FORM_FATCA_POSITION[currentGroup.formType];
          if (fatcaPos) {
            fatcaInd = slice1(line, fatcaPos, 1).trim();
          }
        }

        var stateTaxParsed = parseFireAmountCents(slice1(line, 723, 12), false);
        if (!stateTaxParsed.valid) {
          var stErr = "State Tax Withheld: " + stateTaxParsed.reason;
          amtErrors.push(stErr);
          amountErrors.push("Payee #" + (payees.length + 1) + " " + stErr);
        }
        var localTaxParsed = parseFireAmountCents(slice1(line, 735, 12), false);
        if (!localTaxParsed.valid) {
          var locErr = "Local Tax Withheld: " + localTaxParsed.reason;
          amtErrors.push(locErr);
          amountErrors.push("Payee #" + (payees.length + 1) + " " + locErr);
        }
        var combinedFedStateCode = slice1(line, 747, 2).trim();

        sumBox1 += primaryCents;
        sumBox4 += whCents;
        currentGroup.sumBox1Cents += primaryCents;
        currentGroup.sumBox4Cents += whCents;

        var tinCheck = validateTin(rawTin, tinType);
        var isForeign = foreignInd === "1";
        var stateValid = isForeign ? true : !!USPS_STATES[state];
        var errors = [];
        if (!validLength) errors.push("Length: " + len + " bytes (expected 750)");
        if (!currentGroup.supportedForm) errors.push("Form: " + currentGroup.formType + " unsupported");
        if (!tinCheck.valid) errors.push("TIN: " + tinCheck.reason);
        if (!stateValid) errors.push("State: invalid code '" + (state || "blank") + "'");
        if (amtErrors.length) errors.push(amtErrors[0]);

        var payeeObj = {
          rowNum: payees.length + 1,
          lineNumber: lineNo,
          seq: seq.replace(/^0+/, "") || String(payees.length + 1),
          taxYear: bTaxYear,
          correctedInd: correctedInd,
          nameControl: nameControl,
          payerIndex: currentGroup.index,
          payerTinRaw: currentGroup.payerTin,
          payerForeignInd: currentGroup.payerForeignInd,
          rawPayerName: currentGroup.rawPayerName !== undefined ? currentGroup.rawPayerName : "",
          payerName: currentGroup.payerName,
          payerName2: currentGroup.payerName2,
          payerTinMasked: currentGroup.payerTin ? maskTin(currentGroup.payerTin, "1") : "",
          payerAddr: currentGroup.payerAddr,
          payerCity: currentGroup.payerCity,
          payerState: currentGroup.payerState,
          payerZip: currentGroup.payerZip,
          payerPhone: currentGroup.payerPhone,
          formType: currentGroup.formType,
          acct: acct,
          officeCode: officeCode,
          rawName: name1,
          name: displayName,
          name2: name2,
          foreignInd: foreignInd,
          tinType: tinType,
          tinTypeLabel: TIN_TYPE_LABELS[tinType] || "UNKNOWN",
          rawTin: rawTin,
          maskedTin: maskTin(rawTin, tinType),
          tinValid: tinCheck.valid,
          tinReason: tinCheck.reason,
          addr: addr,
          city: city,
          state: state,
          stateValid: stateValid,
          zip: zip,
          amountsCents: amountsCents,
          primaryCode: primaryCode,
          withholdingCode: whCode,
          box1Cents: primaryCents,
          box4Cents: whCents,
          secondTinNotice: secondTinNotice,
          directSalesInd: directSalesInd,
          fatcaInd: fatcaInd,
          distributionCode: distributionCode,
          taxableAmountNotDetermined: taxableAmountNotDetermined,
          iraSepSimpleInd: iraSepSimpleInd,
          totalDistributionInd: totalDistributionInd,
          filerTypeInd: filerTypeInd,
          paymentTypeInd: paymentTypeInd,
          numberOfPaymentTransactions: numberOfPaymentTransactions,
          merchantCategoryCode: merchantCategoryCode,
          pseName: pseName,
          psePhone: psePhone,
          dateSoldOrDisposed: dateSoldOrDisposed,
          cusipNumber: cusipNumber,
          propertyDescription: propertyDescription,
          dateAcquired: dateAcquired,
          stateTaxCents: stateTaxParsed.valid ? stateTaxParsed.cents : 0,
          localTaxCents: localTaxParsed.valid ? localTaxParsed.cents : 0,
          combinedFedStateCode: combinedFedStateCode,
          errors: errors
        };
        currentGroup.payees.push(payeeObj);
        payees.push(payeeObj);
      } else if (rtype === "C") {
        var cSlots = zeroSlotMap();
        var cSlotErrors = [];
        var cFormType = currentGroup ? currentGroup.formType : "1099-NEC";
        var cMeta = FORM_AMOUNT_META[cFormType] || ["1", "4"];
        B_AMOUNT_CODES.forEach(function (code, idx) {
          var rawCtrl = slice1(line, 16 + idx * 18, 18);
          var allowNegC = (cFormType === "1099-B" && code !== "4");
          var parsedCtrl = parseFireAmountCents(rawCtrl, allowNegC);
          if (!parsedCtrl.valid) {
            var cErr = "C-Record Control " + code + ": " + parsedCtrl.reason;
            cSlotErrors.push(cErr);
            amountErrors.push("Payer #" + (currentGroup ? currentGroup.index : 0) + " " + cErr);
          }
          cSlots[code] = parsedCtrl.cents;
        });
        var cCountRaw = slice1(line, 2, 8).trim();
        var cCountValid = /^\d+$/.test(cCountRaw);
        if (!cCountValid) {
          var cCntErr = "C-Record Number of Payees (pos 2-9) is invalid: '" + (cCountRaw || "blank") + "'";
          cSlotErrors.push(cCntErr);
          amountErrors.push("Payer #" + (currentGroup ? currentGroup.index : 0) + " " + cCntErr);
        }
        var cRec = {
          count: cCountValid ? parseInt(cCountRaw, 10) : -1,
          countValid: cCountValid,
          slotsCents: cSlots,
          slotErrors: cSlotErrors,
          box1Cents: cSlots[cMeta[0]] || 0,
          box4Cents: cSlots[cMeta[1]] || 0
        };
        if (!currentGroup) {
          structureErrors.push("Orphan C-Record at line " + lineNo + " without preceding A-Record");
        } else if (currentGroup.cRecord) {
          structureErrors.push("Duplicate C-Record at line " + lineNo + " for Payer #" + currentGroup.index);
        } else {
          currentGroup.cRecord = cRec;
        }
      } else if (rtype === "K") {
        if (!currentGroup) {
          structureErrors.push("Orphan K-Record at line " + lineNo + " without preceding A-Record");
        } else {
          var kSlots = zeroSlotMap();
          var kFormType = currentGroup.formType;
          B_AMOUNT_CODES.forEach(function (code, idx) {
            var rawKCtrl = slice1(line, 16 + idx * 18, 18);
            var allowNegK = (kFormType === "1099-B" && code !== "4");
            var parsedKCtrl = parseFireAmountCents(rawKCtrl, allowNegK);
            if (!parsedKCtrl.valid) {
              amountErrors.push("Payer #" + currentGroup.index + " K-Record Control " + code + ": " + parsedKCtrl.reason);
            }
            kSlots[code] = parsedKCtrl.cents;
          });
          var kCountRaw = slice1(line, 2, 8).trim();
          var kCountValid = /^\d+$/.test(kCountRaw);
          if (!kCountValid) {
            amountErrors.push("Payer #" + currentGroup.index + " K-Record Number of Payees (pos 2-9) is invalid");
          }
          var kStateTaxParsed = parseFireAmountCents(slice1(line, 707, 18), false);
          if (!kStateTaxParsed.valid) {
            amountErrors.push("Payer #" + currentGroup.index + " K-Record State Tax Total: " + kStateTaxParsed.reason);
          }
          var kLocalTaxParsed = parseFireAmountCents(slice1(line, 725, 18), false);
          if (!kLocalTaxParsed.valid) {
            amountErrors.push("Payer #" + currentGroup.index + " K-Record Local Tax Total: " + kLocalTaxParsed.reason);
          }
          currentGroup.kRecords.push({
            lineNumber: lineNo,
            count: kCountValid ? parseInt(kCountRaw, 10) : -1,
            countValid: kCountValid,
            slotsCents: kSlots,
            stateTaxCents: kStateTaxParsed.valid ? kStateTaxParsed.cents : 0,
            localTaxCents: kLocalTaxParsed.valid ? kLocalTaxParsed.cents : 0,
            cfsCode: slice1(line, 747, 2).trim()
          });
        }
      } else if (rtype === "F") {
        var fPayersRaw = slice1(line, 2, 8).trim();
        var fPayeesRaw = slice1(line, 50, 8).trim();
        fRecord = {
          present: true,
          declaredPayers: /^\d+$/.test(fPayersRaw) ? parseInt(fPayersRaw, 10) : 0,
          declaredPayees: /^\d+$/.test(fPayeesRaw) ? parseInt(fPayeesRaw, 10) : 0,
          declaredPayersValid: /^\d+$/.test(fPayersRaw),
          declaredPayeesValid: !fPayeesRaw || /^\d+$/.test(fPayeesRaw)
        };
      }
    });

    var cTotals = { count: 0, box1Cents: 0, box4Cents: 0, present: false };
    var payerMismatches = [];
    var stateMismatches = [];
    var missingCRecordPayers = 0;

    payerGroups.forEach(function (g) {
      if (!g.cRecord) {
        missingCRecordPayers++;
      } else {
        cTotals.present = true;
        cTotals.count += g.cRecord.count;
        cTotals.box1Cents += g.cRecord.box1Cents;
        cTotals.box4Cents += g.cRecord.box4Cents;

        var slotDiffs = [];
        B_AMOUNT_CODES.forEach(function (code) {
          var bSum = g.sumSlotsCents[code] || 0;
          var cVal = g.cRecord.slotsCents[code] || 0;
          if (bSum !== cVal) {
            slotDiffs.push("Code " + code + ": B=" + formatMoneyCents(bSum) + " vs C=" + formatMoneyCents(cVal));
          }
        });
        var countOk = g.cRecord.countValid !== false && g.cRecord.count === g.payees.length;
        if (!countOk || slotDiffs.length > 0) {
          var parts = [];
          if (!countOk) parts.push("payees B=" + g.payees.length + " vs C=" + g.cRecord.count);
          if (slotDiffs.length) parts.push(slotDiffs.slice(0, 3).join(", "));
          payerMismatches.push("Payer #" + g.index + " (" + g.payerName + "): " + parts.join("; "));
        }
      }

      /* K-Record State Control Tie-Out (exact parity with Python fire_parser.py) */
      (g.kRecords || []).forEach(function (kRec) {
        var matching = g.payees.filter(function (p) { return p.combinedFedStateCode === kRec.cfsCode; });
        var kDiffs = [];
        if (!kRec.countValid || kRec.count !== matching.length) {
          kDiffs.push("payees B=" + matching.length + " vs K=" + kRec.count);
        }
        B_AMOUNT_CODES.forEach(function (code) {
          var sumB = 0;
          matching.forEach(function (p) { sumB += (p.amountsCents[code] || 0); });
          var kVal = kRec.slotsCents[code] || 0;
          if (sumB !== kVal) {
            kDiffs.push("Code " + code + ": B=" + formatMoneyCents(sumB) + " vs K=" + formatMoneyCents(kVal));
          }
        });
        var stSum = 0;
        var locSum = 0;
        matching.forEach(function (p) {
          stSum += (p.stateTaxCents || 0);
          locSum += (p.localTaxCents || 0);
        });
        if (stSum !== kRec.stateTaxCents) {
          kDiffs.push("State Tax: B=" + formatMoneyCents(stSum) + " vs K=" + formatMoneyCents(kRec.stateTaxCents));
        }
        if (locSum !== kRec.localTaxCents) {
          kDiffs.push("Local Tax: B=" + formatMoneyCents(locSum) + " vs K=" + formatMoneyCents(kRec.localTaxCents));
        }
        if (kDiffs.length) {
          var kMsg = "Payer #" + g.index + " K-Record state '" + (kRec.cfsCode || "blank") + "': " + kDiffs.slice(0, 3).join("; ");
          stateMismatches.push(kMsg);
          payerMismatches.push(kMsg);
        }
      });
    });

    var transmissionErrors = structureErrors.slice();
    if (!tRecord || !tRecord.present) {
      transmissionErrors.push("Missing required Transmitter T-Record");
    } else if (!tRecord.declaredPayeesValid || tRecord.declaredPayees !== payees.length) {
      transmissionErrors.push(
        "T-Record declares " + tRecord.declaredPayees + " payees (pos 296-303), parsed " + payees.length
      );
    }
    if (counts.A === 0) {
      transmissionErrors.push("Missing required Payer A-Record");
    }
    if (!fRecord || !fRecord.present) {
      transmissionErrors.push("Missing required End of Transmission F-Record");
    } else {
      /* IRS Pub. 1220 p.141 permits all-zero F-Record pos 2-9 (Number of A Records) */
      if (!fRecord.declaredPayersValid || (fRecord.declaredPayers !== 0 && fRecord.declaredPayers !== counts.A)) {
        transmissionErrors.push(
          "F-Record declares " + fRecord.declaredPayers + " payers (pos 2-9), parsed " + counts.A
        );
      }
      if (!fRecord.declaredPayeesValid || (fRecord.declaredPayees !== 0 && fRecord.declaredPayees !== payees.length)) {
        transmissionErrors.push(
          "F-Record declares " + fRecord.declaredPayees + " payees (pos 50-57), parsed " + payees.length
        );
      }
    }

    var formTypes = Object.keys(formTypesMap);
    var unsupportedForms = Object.keys(unsupportedFormsMap);
    var hasUnsupportedForms = unsupportedForms.length > 0;
    var tinErrors = payees.filter(function (p) { return !p.tinValid; });
    var stateErrors = payees.filter(function (p) { return !p.stateValid; });

    /* Corrected ('G'/'C') Quarantine + Non-CF/SF State + State Withholding Compliance Warnings */
    var correctedPayees = payees.filter(isCorrectedPayee);
    var originalPayees = payees.filter(function (p) { return !isCorrectedPayee(p); });
    var nonCfsfPayees = [];
    var nonCfsfDirectStatesMap = {};
    var nonCfsfNoTaxStatesMap = {};
    var nonCfsfOtherStatesMap = {};
    var stateWithholdingPayees = [];
    var invalidCfsfCodePayees = [];

    payees.forEach(function (p) {
      if (p.stateTaxCents > 0) {
        stateWithholdingPayees.push(p);
      }
      if (p.combinedFedStateCode && !CFSF_CODE_TO_STATE[p.combinedFedStateCode]) {
        invalidCfsfCodePayees.push(p);
      }
      if (!p.foreignInd && p.stateValid && p.state && !CFSF_PARTICIPATING_STATES[p.state]) {
        nonCfsfPayees.push(p);
        if (NON_CFSF_DIRECT_FILING_STATES[p.state]) {
          nonCfsfDirectStatesMap[p.state] = (nonCfsfDirectStatesMap[p.state] || 0) + 1;
        } else if (NON_CFSF_NO_INCOME_TAX_STATES[p.state]) {
          nonCfsfNoTaxStatesMap[p.state] = (nonCfsfNoTaxStatesMap[p.state] || 0) + 1;
        } else {
          nonCfsfOtherStatesMap[p.state] = (nonCfsfOtherStatesMap[p.state] || 0) + 1;
        }
      }
    });

    var tieOutPass = (
      payerGroups.length > 0 &&
      counts.A > 0 &&
      orphanBCount === 0 &&
      missingCRecordPayers === 0 &&
      payerMismatches.length === 0 &&
      amountErrors.length === 0 &&
      transmissionErrors.length === 0 &&
      !hasUnsupportedForms &&
      cTotals.present
    );
    var totalErrors = (
      tinErrors.length +
      stateErrors.length +
      payerMismatches.length +
      missingCRecordPayers +
      orphanBCount +
      amountErrors.length +
      transmissionErrors.length
    );

    /* Fail closed on empty files, 0 valid Payee B-records, or malformed record lengths */
    var invalidReasons = [];
    if (records.length === 0) {
      invalidReasons.push("File is empty (0 records found)");
    }
    if (payees.length === 0) {
      invalidReasons.push("0 valid Payee B-records detected");
    }
    if (non750Count > 0) {
      invalidReasons.push(non750Count + " record line" + (non750Count === 1 ? "" : "s") + " failed IRS Pub 1220 750-byte width validation");
    }
    var isInvalidFile = invalidReasons.length > 0;

    /* Exact IRS Pub. 5717 IRIS Portal batch count bucketed by (tax_year, payer_tin, form_type) on original payees */
    var irisBuckets = {};
    originalPayees.forEach(function (p) {
      var bKey = [(p.taxYear || taxYear || "2026").trim(), (p.payerTinRaw || "").trim(), (p.formType || "UNKNOWN").trim().toUpperCase()].join("|");
      irisBuckets[bKey] = (irisBuckets[bKey] || 0) + 1;
    });
    var batchCount = 0;
    Object.keys(irisBuckets).forEach(function (k) {
      batchCount += Math.ceil(irisBuckets[k] / IRIS_PORTAL_MAX_PER_FILE);
    });

    var parsedResult = {
      filename: filename,
      taxYear: taxYear || "2026",
      payerName: primaryPayerName || (isInvalidFile ? "Unrecognized File" : "Uploaded FIRE Payer"),
      formTypes: formTypes,
      unsupportedForms: unsupportedForms,
      hasUnsupportedForms: hasUnsupportedForms,
      payerGroups: payerGroups,
      counts: counts,
      totalLines: records.length,
      payees: payees,
      originalPayees: originalPayees,
      correctedPayees: correctedPayees,
      nonCfsfPayees: nonCfsfPayees,
      nonCfsfDirectStates: Object.keys(nonCfsfDirectStatesMap).sort(),
      nonCfsfNoTaxStates: Object.keys(nonCfsfNoTaxStatesMap).sort(),
      nonCfsfOtherStates: Object.keys(nonCfsfOtherStatesMap).sort(),
      stateWithholdingPayees: stateWithholdingPayees,
      invalidCfsfCodePayees: invalidCfsfCodePayees,
      sumBox1Cents: sumBox1,
      sumBox4Cents: sumBox4,
      cTotals: cTotals,
      payerMismatches: payerMismatches,
      stateMismatches: stateMismatches,
      missingCRecordPayers: missingCRecordPayers,
      orphanBCount: orphanBCount,
      amountErrors: amountErrors,
      transmissionErrors: transmissionErrors,
      tRecord: tRecord,
      fRecord: fRecord,
      totalErrors: totalErrors,
      tieOutPass: tieOutPass,
      batchCount: batchCount,
      tinErrors: tinErrors,
      stateErrors: stateErrors,
      non750Count: non750Count,
      isInvalidFile: isInvalidFile,
      invalidReasons: invalidReasons,
      parseMs: performance.now() - t0
    };
    parsedResult.ambiguityHolds = detectFieldAmbiguities(parsedResult);
    return parsedResult;
  }

  function buildIrisCsv(parsed, opts) {
    var options = opts || {};
    var maskTins = options.maskTins !== false;
    var maxPayees = typeof options.maxPayees === "number" ? options.maxPayees : null;
    var csvFormat = options.csvFormat || "iris";
    var excludeCorrected = options.excludeCorrected === true;
    var fieldOpts = {
      payerTinType: options.payerTinType || null,
      nameOrder: options.nameOrder || "first_last"
    };
    if (options.strictAmbiguity === true) {
      var unresolved = detectFieldAmbiguities(parsed, {
        payerTinType: options.payerTinType || null,
        nameOrder: options.nameOrder || "",
        confirmed: options.confirmed === true
      });
      if (unresolved.length > 0) {
        throw new Error(
          "Strict portal export held due to " + unresolved.length + " unresolved field ambiguity issue(s). " +
          unresolved[0].message
        );
      }
    }
    var sourcePayees = excludeCorrected
      ? (parsed.payees || []).filter(function (p) { return !isCorrectedPayee(p); })
      : (parsed.payees || []);
    var slice = maxPayees !== null ? sourcePayees.slice(0, Math.max(0, maxPayees)) : sourcePayees;
    var formTypes = [];
    slice.forEach(function (p) {
      if (p.formType && formTypes.indexOf(p.formType) === -1) formTypes.push(p.formType);
    });
    if (!formTypes.length && parsed.formTypes) formTypes = parsed.formTypes;

    if (csvFormat === "legacy") {
      var boxColumns = selectBoxColumnsForForms(formTypes);
      var extraHeaders = selectIrisExtraHeaders(formTypes);
      var legacyHeaders = IRIS_CSV_BASE_HEADERS
        .concat(boxColumns.map(function (b) { return b[1]; }))
        .concat(extraHeaders);
      var legacyLines = [legacyHeaders.map(csvCell).join(",")];
      for (var j = 0; j < slice.length; j++) {
        var builtLegacy = buildIrisCsvRow(slice[j], boxColumns, extraHeaders, maskTins, parsed.taxYear);
        legacyLines.push(builtLegacy.row.map(csvCell).join(","));
      }
      return legacyLines.join("\n") + "\n";
    }

    var allowDiag = csvFormat === "diagnostic";
    var headers = getIrisPortalHeaders(formTypes, allowDiag);
    var lines = [headers.map(csvCell).join(",")];
    for (var i = 0; i < slice.length; i++) {
      var built = buildIrisPortalCsvRow(slice[i], headers, maskTins, parsed.taxYear, fieldOpts);
      lines.push(built.row.map(csvCell).join(","));
    }
    return lines.join("\n") + "\n";
  }

  function buildMaskedIrisCsv(parsed, fieldOpts) {
    /* Free Preview export: strictly capped at 3 payees with masked TINs (exact desktop trial parity).
     * Mixed-form or unsupported-form inputs emit an explicitly non-portal diagnostic preview CSV. */
    var fTypes = parsed && parsed.formTypes ? parsed.formTypes : [];
    var singleSupported = fTypes.length === 1 && !!IRIS_PORTAL_TEMPLATE_HEADERS[fTypes[0]];
    var fOpts = fieldOpts || {};
    return buildIrisCsv(parsed, {
      maskTins: true,
      maxPayees: FREE_PREVIEW_PAYEE_LIMIT,
      csvFormat: singleSupported ? "iris" : "diagnostic",
      excludeCorrected: false,
      payerTinType: fOpts.payerTinType || null,
      nameOrder: fOpts.nameOrder || "first_last"
    });
  }

  function formSlug(formType) {
    return String(formType || "1099").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "1099";
  }

  function padNum(n, width) {
    var s = String(n);
    while (s.length < width) s = "0" + s;
    return s;
  }

  function buildIrisPortalBatchesZip(parsed, opts) {
    /* Strictly quarantine Corrected ('G'/'C') B-records and bucket original returns by
     * (tax_year, payer_tin, form_type) into <=100-row official IRS Pub. 5717 IRIS Portal CSVs.
     */
    var options = opts || {};
    var fieldOpts = {
      payerTinType: options.payerTinType || null,
      nameOrder: options.nameOrder || "first_last"
    };
    var bucketOrder = [];
    var buckets = {};
    var formBucketCounts = {};
    var originalPayees = [];
    var quarantinedPayees = [];

    (parsed.payees || []).forEach(function (p) {
      if (isCorrectedPayee(p)) {
        quarantinedPayees.push(p);
        return;
      }
      originalPayees.push(p);
      var effYear = (p.taxYear || parsed.taxYear || "2026").trim();
      var pTin = (p.payerTinRaw || "").trim();
      var ft = (p.formType || "UNKNOWN").trim().toUpperCase();
      var bKey = effYear + "|" + pTin + "|" + ft;
      if (!Object.prototype.hasOwnProperty.call(buckets, bKey)) {
        buckets[bKey] = { taxYear: effYear, payerTin: pTin, formType: ft, payees: [] };
        bucketOrder.push(bKey);
        formBucketCounts[ft] = (formBucketCounts[ft] || 0) + 1;
      }
      buckets[bKey].payees.push(p);
    });

    var zipEntries = [];
    var batchEntries = [];
    var formsSummary = {};
    var grandTotalCents = 0;
    var formGroupSeq = {};

    bucketOrder.forEach(function (bKey) {
      var bucket = buckets[bKey];
      var ft = bucket.formType;
      var slug = formSlug(ft);
      var rows = bucket.payees;
      var chunkCount = Math.ceil(rows.length / IRIS_PORTAL_MAX_PER_FILE);
      formGroupSeq[ft] = (formGroupSeq[ft] || 0) + 1;
      var grpSeq = formGroupSeq[ft];
      var multiBucket = (formBucketCounts[ft] || 1) > 1;
      var headers = getIrisPortalHeaders([ft]);

      if (!formsSummary[ft]) {
        formsSummary[ft] = {
          return_count: 0,
          batch_count: 0,
          files: [],
          total_box_amount_cents: 0
        };
      }

      for (var cIdx = 0; cIdx < chunkCount; cIdx++) {
        var chunk = rows.slice(cIdx * IRIS_PORTAL_MAX_PER_FILE, (cIdx + 1) * IRIS_PORTAL_MAX_PER_FILE);
        var batchNum = cIdx + 1;
        var fname;
        if (multiBucket) {
          var safeYear = bucket.taxYear.replace(/[^0-9A-Za-z]/g, "") || "yr";
          fname = "iris_" + slug + "_" + safeYear + "_p" + padNum(grpSeq, 2) + "_batch_" + padNum(batchNum, 3) + ".csv";
        } else {
          fname = "iris_" + slug + "_batch_" + padNum(batchNum, 3) + ".csv";
        }

        var csvLines = [headers.map(csvCell).join(",")];
        var batchBoxCents = 0;
        for (var r = 0; r < chunk.length; r++) {
          var built = buildIrisPortalCsvRow(chunk[r], headers, false, bucket.taxYear, fieldOpts);
          batchBoxCents += built.boxCents;
          csvLines.push(built.row.map(csvCell).join(","));
        }
        var csvText = csvLines.join("\n") + "\n";

        zipEntries.push({ name: fname, data: encodeUtf8Bytes(csvText) });
        formsSummary[ft].files.push(fname);
        formsSummary[ft].return_count += chunk.length;
        formsSummary[ft].batch_count += 1;
        formsSummary[ft].total_box_amount_cents += batchBoxCents;
        grandTotalCents += batchBoxCents;

        batchEntries.push({
          filename: fname,
          form_type: ft,
          tax_year: bucket.taxYear,
          payer_tin: bucket.payerTin,
          payer_name: chunk[0].payerName,
          batch_index: batchNum,
          batch_count_for_form: chunkCount,
          row_count: chunk.length,
          total_box_amount_cents: batchBoxCents,
          total_box_amount_usd: formatCentsPlain(batchBoxCents)
        });
      }
    });

    var quarantineFile = null;
    if (quarantinedPayees.length > 0) {
      var qRendered = renderCorrectedQuarantineCsv(parsed, false);
      quarantineFile = CORRECTED_QUARANTINE_FILENAME;
      zipEntries.push({
        name: CORRECTED_QUARANTINE_FILENAME,
        data: encodeUtf8Bytes(qRendered.csvText)
      });
    }

    Object.keys(formsSummary).forEach(function (ft) {
      formsSummary[ft].total_box_amount_usd = formatCentsPlain(formsSummary[ft].total_box_amount_cents);
    });

    var manifest = {
      product: "VergeDocs 1099 Converter",
      engine: "browser-offline-ed25519",
      source_file: parsed.filename,
      target_tax_year: parsed.taxYear,
      iris_portal_limit_per_file: IRIS_PORTAL_MAX_PER_FILE,
      csv_format: "iris",
      tins_masked: false,
      total_returns: originalPayees.length,
      quarantined_corrected_count: quarantinedPayees.length,
      quarantined_corrected_file: quarantineFile,
      total_batches: batchEntries.length,
      total_box_amount_cents: grandTotalCents,
      total_box_amount_usd: formatCentsPlain(grandTotalCents),
      forms: formsSummary,
      batches: batchEntries
    };

    zipEntries.push({
      name: "batch_manifest.json",
      data: encodeUtf8Bytes(JSON.stringify(manifest, null, 2) + "\n")
    });

    var baseStem = String(parsed.filename || "iris_batches").replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]+/g, "_");
    var zipFilename = (baseStem || "vergedocs_iris") + "_iris_portal_batches.zip";

    return {
      zipBytes: buildZipStore(zipEntries),
      filename: zipFilename,
      totalBatches: batchEntries.length,
      totalReturns: originalPayees.length,
      quarantinedCount: quarantinedPayees.length,
      manifest: manifest
    };
  }

  function init1099Validator() {
    var root = document.querySelector("[data-w1-1099]");
    if (!root) return;

    var dropEl = root.querySelector("[data-w1-drop]");
    var fileInput = root.querySelector("[data-w1-file]");
    var sampleBtn = root.querySelector("[data-w1-sample]");
    var fileStatus = root.querySelector("[data-w1-file-status]");
    var kpiMount = root.querySelector("[data-w1-kpis]");
    var auditMount = root.querySelector("[data-w1-audit]");
    var tbodyMount = root.querySelector("[data-w1-tbody]");
    var previewTitle = root.querySelector("[data-w1-preview-title]");
    var previewNote = root.querySelector("[data-w1-preview-note]");
    var tinHeaderEl = root.querySelector("[data-w1-tin-th]");
    var downloadBtn = root.querySelector("[data-w1-download-csv]");
    var downloadZipBtn = root.querySelector("[data-w1-download-zip]");
    var unlockCtaLink = root.querySelector("[data-w1-unlock-cta]");
    var timingEl = root.querySelector("[data-w1-timing]");

    var licBanner = root.querySelector("[data-w1-license-banner]");
    var licBadgeText = root.querySelector("[data-w1-license-badge-text]");
    var licClearBtn = root.querySelector("[data-w1-license-clear]");
    var licDetails = root.querySelector("[data-w1-license-details]");
    var licInput = root.querySelector("[data-w1-license-input]");
    var licApplyBtn = root.querySelector("[data-w1-license-apply]");
    var licMsg = root.querySelector("[data-w1-license-msg]");

    var currentParsed = null;
    var activeLicense = null;
    var activeFileReqId = 0;
    var operatorOverrides = { payerTinType: "", nameOrder: "", confirmed: false };
    var purchaseNoticeEl = document.querySelector("[data-w1-ed25519-purchase-notice]");
    var pricingSectionEl = document.getElementById("converter-pricing");

    function applyEd25519ProbeToPurchaseUi(probe) {
      if (pricingSectionEl) {
        pricingSectionEl.setAttribute("data-ed25519-supported", probe.supported ? "true" : "false");
      }
      if (purchaseNoticeEl) {
        if (probe.supported) {
          purchaseNoticeEl.hidden = true;
          purchaseNoticeEl.setAttribute("data-probe-state", "supported");
        } else {
          purchaseNoticeEl.hidden = false;
          purchaseNoticeEl.setAttribute("data-probe-state", "unsupported");
          var detailEl = purchaseNoticeEl.querySelector("[data-w1-ed25519-purchase-detail]");
          if (detailEl) {
            detailEl.textContent = probe.reason;
          }
        }
      }
    }

    function setLicenseMessage(tone, text) {
      if (!licMsg) return;
      licMsg.className = "vd-w1-lic-msg" + (tone ? " vd-w1-lic-msg--" + tone : "");
      licMsg.textContent = text;
    }

    function clearBeforeLoad(pendingName) {
      activeFileReqId += 1;
      currentParsed = null;
      operatorOverrides = { payerTinType: "", nameOrder: "", confirmed: false };
      if (downloadBtn) downloadBtn.disabled = true;
      if (downloadZipBtn) {
        downloadZipBtn.disabled = true;
        downloadZipBtn.setAttribute("aria-disabled", "true");
      }
      if (fileStatus && pendingName) {
        fileStatus.textContent = "Reading " + pendingName + " locally in browser RAM...";
      }
      return activeFileReqId;
    }

    function updateLicenseUi() {
      var unlocked = !!(activeLicense && activeLicense.valid);

      if (licBanner) {
        licBanner.classList.toggle("is-unlocked", unlocked);
        licBanner.setAttribute("data-license-state", unlocked ? "licensed" : "preview");
      }
      if (licBadgeText) {
        if (unlocked) {
          licBadgeText.textContent =
            "Unlocked (" + activeLicense.tierLabel + " · " + activeLicense.org +
            ") — Unlimited unmasked Pub. 5717 IRIS CSV & 100-row Portal ZIP batches enabled locally (Offline Ed25519 Verified)";
        } else {
          licBadgeText.textContent =
            "Free Browser Preview (3 masked payees) — Paste vd_1099_v1 license key to unlock unlimited unmasked IRIS CSV + 100-row Portal ZIP batches right in your browser (Mac & Windows)";
        }
      }
      if (licClearBtn) {
        licClearBtn.hidden = !unlocked;
      }
      if (unlockCtaLink) {
        unlockCtaLink.hidden = unlocked;
      }
      if (tinHeaderEl) {
        tinHeaderEl.textContent = unlocked ? "Recipient TIN" : "Masked TIN";
      }
      if (previewTitle) {
        previewTitle.textContent = unlocked
          ? "Unmasked Payee Preview (Full Export Unlocked)"
          : "Masked-TIN Payee Preview (First 3 Rows)";
      }

      if (currentParsed) {
        renderParsed(currentParsed);
      }
    }

    function applyLicenseToken(rawToken, persist) {
      if (licApplyBtn) licApplyBtn.disabled = true;
      return verify1099LicenseOffline(rawToken).then(function (res) {
        if (licApplyBtn) licApplyBtn.disabled = false;
        if (res.valid) {
          activeLicense = res;
          if (persist) save1099LicenseToken(res.token);
          if (licInput) licInput.value = "";
          if (licDetails) licDetails.open = false;
          setLicenseMessage("pass", "Verified offline via Ed25519 for " + res.org + " (" + res.tierLabel + "). Zero network requests made.");
          updateLicenseUi();
        } else {
          activeLicense = null;
          if (!persist) clearSaved1099LicenseToken();
          setLicenseMessage("fail", res.message || "Invalid license key.");
          updateLicenseUi();
        }
        return res;
      });
    }

    function renderAuditCard(tone, pill, title, detail, extraHtml) {
      return [
        '<div class="vd-w1-audit-item vd-w1-audit-item--' + tone + '">',
          '<span class="vd-w1-status-pill vd-w1-status-pill--' + tone + '">' + esc(pill) + '</span>',
          '<div class="vd-w1-audit-text">',
            '<span class="vd-w1-audit-title">' + esc(title) + '</span>',
            '<span class="vd-w1-audit-detail">' + esc(detail) + '</span>',
            extraHtml || '',
          '</div>',
        '</div>'
      ].join("");
    }

    function renderParsed(parsed) {
      currentParsed = parsed;
      var unlocked = !!(activeLicense && activeLicense.valid);
      var origCount = parsed.originalPayees ? parsed.originalPayees.length : parsed.payees.length;
      var corrCount = parsed.correctedPayees ? parsed.correctedPayees.length : 0;

      if (fileStatus) {
        if (parsed.isInvalidFile) {
          fileStatus.textContent = parsed.filename + " — INVALID FILE (non-750-byte lines: " + parsed.non750Count + ", B-records: " + parsed.payees.length + ")";
        } else {
          fileStatus.textContent = parsed.filename + " · TY " + parsed.taxYear + " · " + parsed.payerName + (parsed.payerGroups.length > 1 ? " (+" + (parsed.payerGroups.length - 1) + " payers)" : "");
        }
      }

      if (kpiMount) {
        var non750Note = parsed.non750Count > 0
          ? ' · <strong style="color:#B42318;">' + esc(parsed.non750Count) + ' non-750-byte line' + (parsed.non750Count === 1 ? '' : 's') + '</strong>'
          : '';
        var corrSubNote = corrCount > 0
          ? ' (' + esc(origCount) + ' original, ' + esc(corrCount) + ' quarantined G/C)'
          : '';
        kpiMount.innerHTML = [
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">Parsed Records</span>',
            '<span class="vd-w1-kpi-val"' + (parsed.isInvalidFile ? ' style="color:#B42318;"' : '') + '>' + esc(parsed.payees.length) + ' Payees</span>',
            '<span class="vd-w1-kpi-sub">' + esc(parsed.totalLines) + ' lines (T:' + parsed.counts.T + ' A:' + parsed.counts.A + ' B:' + parsed.counts.B + ' C:' + parsed.counts.C + ' K:' + parsed.counts.K + ' F:' + parsed.counts.F + ')' + non750Note + '</span>',
          '</div>',
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">Form Types Detected</span>',
            '<span class="vd-w1-kpi-val">' + esc(parsed.formTypes.length ? parsed.formTypes.join(" / ") : "None") + '</span>',
            '<span class="vd-w1-kpi-sub">' + (parsed.isInvalidFile ? 'Not a valid Pub 1220 FIRE file' : ('Tax Year ' + esc(parsed.taxYear) + ' Pub 5717 IRIS')) + '</span>',
          '</div>',
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">Total Reported Dollars</span>',
            '<span class="vd-w1-kpi-val">' + esc(formatMoneyCents(parsed.sumBox1Cents)) + '</span>',
            '<span class="vd-w1-kpi-sub">Box 4 Withheld: ' + esc(formatMoneyCents(parsed.sumBox4Cents)) + '</span>',
          '</div>',
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">IRIS 100-Row Batches</span>',
            '<span class="vd-w1-kpi-val">' + esc(parsed.batchCount) + (parsed.batchCount === 1 ? " Batch" : " Batches") + '</span>',
            '<span class="vd-w1-kpi-sub">' + (parsed.isInvalidFile ? 'Blocked until valid FIRE file' : (unlocked ? ('Exact IRS Portal CSV' + corrSubNote) : 'Auto-split at 100 rows / CSV')) + '</span>',
          '</div>'
        ].join("");
      }

      if (auditMount) {
        if (parsed.isInvalidFile) {
          auditMount.innerHTML = [
            '<div class="vd-w1-audit-item vd-w1-audit-item--fail" style="grid-column:1 / -1;">',
              '<span class="vd-w1-status-pill vd-w1-status-pill--fail">INVALID FILE</span>',
              '<div class="vd-w1-audit-text">',
                '<span class="vd-w1-audit-title">INVALID FILE — NOT A VALID 750-BYTE IRS FIRE FILE</span>',
                '<span class="vd-w1-audit-detail">' + esc(parsed.invalidReasons.join(" · ")) + '. Upload an unmodified IRS Publication 1220 fixed-width 750-byte ASCII/Latin-1 FIRE text file (containing T, A, B, C, and F records) or load our Tax Year 2026 sample.</span>',
              '</div>',
            '</div>',
            renderAuditCard("fail", "BLOCKED", "Record Width & Structure", "Found " + parsed.non750Count + " non-750-byte line(s) across " + parsed.totalLines + " total line(s) and " + parsed.payees.length + " Payee B-record(s)."),
            renderAuditCard("fail", "BLOCKED", "IRS IRIS Pre-Flight Status", "Cannot pass TIN, USPS state, or C-record tie-out checks on an invalid or empty input file.")
          ].join("");
        } else {
          var tinTone = parsed.tinErrors.length ? "fail" : "pass";
          var tinPill = parsed.tinErrors.length ? (parsed.tinErrors.length + " Error" + (parsed.tinErrors.length > 1 ? "s" : "")) : "PASS";
          var tinDetail = parsed.tinErrors.length
            ? parsed.tinErrors.slice(0, 3).map(function (e) { return "Row #" + e.rowNum + " (" + e.name + "): " + e.tinReason; }).join(" · ")
            : "All " + parsed.payees.length + " payee TINs match 9-digit EIN/SSN rules with leading zeros preserved.";

          var stateTone = parsed.stateErrors.length ? "fail" : "pass";
          var statePill = parsed.stateErrors.length ? (parsed.stateErrors.length + " Error" + (parsed.stateErrors.length > 1 ? "s" : "")) : "PASS";
          var stateDetail = parsed.stateErrors.length
            ? parsed.stateErrors.slice(0, 3).map(function (e) { return "Row #" + e.rowNum + " (" + e.name + "): invalid USPS state '" + (e.state || "blank") + "'"; }).join(" · ")
            : "All " + parsed.payees.length + " payee state abbreviations match valid USPS codes.";

          var tieIssues = parsed.payerMismatches.concat(parsed.amountErrors || [], parsed.transmissionErrors || []);
          var tieTone = tieIssues.length > 0 ? "fail" : (parsed.missingCRecordPayers > 0 || !parsed.cTotals.present ? "warn" : "pass");
          var tiePill = tieIssues.length > 0 ? "MISMATCH" : (parsed.missingCRecordPayers > 0 || !parsed.cTotals.present ? "WARN" : "PASS");
          var tieDetail = tieIssues.length > 0
            ? tieIssues.slice(0, 2).join(" · ")
            : (parsed.missingCRecordPayers > 0 || !parsed.cTotals.present
              ? parsed.missingCRecordPayers + " payer group(s) missing a C-Record control trailer; verify total " + formatMoneyCents(parsed.sumBox1Cents) + " against ERP ledger."
              : "Per-payer Sum(B-Record) " + formatMoneyCents(parsed.sumBox1Cents) + " matches C/K-Record control totals across " + parsed.payerGroups.length + " payer(s) / " + parsed.cTotals.count + " payees.");

          var isMixedForms = (parsed.formTypes || []).length > 1;
          var allAmbiguities = parsed.ambiguityHolds || [];
          var unresolvedAmbiguities = detectFieldAmbiguities(parsed, operatorOverrides);
          var hasUnresolvedAmbiguity = unresolvedAmbiguities.length > 0;

          var totalErrors = typeof parsed.totalErrors === "number"
            ? parsed.totalErrors
            : (parsed.tinErrors.length + parsed.stateErrors.length + parsed.payerMismatches.length + parsed.orphanBCount + (parsed.amountErrors ? parsed.amountErrors.length : 0) + (parsed.transmissionErrors ? parsed.transmissionErrors.length : 0));
          var deadlineTone = totalErrors > 0 ? "fail" : (hasUnresolvedAmbiguity ? "warn" : "pass");
          var deadlinePill = totalErrors > 0 ? "BLOCKED" : (hasUnresolvedAmbiguity ? "HOLD" : "READY");
          var deadlineDetail = totalErrors > 0
            ? "Filing export gated: resolve " + totalErrors + " pre-flight rejection issue" + (totalErrors > 1 ? "s" : "") + " before IRS IRIS upload (Feb 1, 2027 1099-NEC deadline)."
            : (hasUnresolvedAmbiguity
              ? "Filing export held: confirm " + unresolvedAmbiguities.length + " ambiguous Payer TIN type / individual name-order field(s) below before IRS IRIS upload."
              : "Ready for official IRS Pub. 5717 IRIS CSV upload (" + origCount + " original return" + (origCount === 1 ? "" : "s") + ") ahead of Feb 1, 2027.");

          var cards = [
            renderAuditCard(tinTone, tinPill, "TIN Format & Leading-Zero Check", tinDetail),
            renderAuditCard(stateTone, statePill, "USPS State Code Validation", stateDetail),
            renderAuditCard(tieTone, tiePill, "Per-Payer C/K-Record Control Tie-Out", tieDetail),
            renderAuditCard(deadlineTone, deadlinePill, "IRS Pub. 5717 IRIS Export Gate", deadlineDetail)
          ];

          if (allAmbiguities.length > 0) {
            var payerAmbigs = allAmbiguities.filter(function (h) { return h.code === "ambiguous_payer_tin_type"; });
            var nameAmbigs = allAmbiguities.filter(function (h) { return h.code === "ambiguous_recipient_name_order"; });
            var ambigSummaryParts = [];
            if (payerAmbigs.length) {
              ambigSummaryParts.push(payerAmbigs.length + " payer TIN(s) valid as both EIN & SSN (e.g. " + payerAmbigs[0].rawSource + ")");
            }
            if (nameAmbigs.length) {
              ambigSummaryParts.push(nameAmbigs.length + " comma-free individual name(s) (e.g. '" + nameAmbigs[0].rawSource + "')");
            }
            var controlsHtml = [
              '<div style="display:flex;flex-wrap:wrap;gap:0.55rem;align-items:center;margin-top:0.5rem;">',
                payerAmbigs.length ? (
                  '<label style="font-size:0.78rem;display:inline-flex;align-items:center;gap:0.35rem;">' +
                    '<span>Payer TIN Type:</span>' +
                    '<select data-w1-override-payer-tin style="font-size:0.78rem;padding:0.2rem 0.4rem;border:1px solid var(--vd-border);border-radius:6px;background:#fff;">' +
                      '<option value=""' + (!operatorOverrides.payerTinType ? ' selected' : '') + '>Unconfirmed (default EIN)</option>' +
                      '<option value="EIN"' + (operatorOverrides.payerTinType === "EIN" ? ' selected' : '') + '>Confirm EIN (Business)</option>' +
                      '<option value="SSN"' + (operatorOverrides.payerTinType === "SSN" ? ' selected' : '') + '>Override SSN (Individual)</option>' +
                    '</select>' +
                  '</label>'
                ) : '',
                nameAmbigs.length ? (
                  '<label style="font-size:0.78rem;display:inline-flex;align-items:center;gap:0.35rem;">' +
                    '<span>Comma-Free Name Order:</span>' +
                    '<select data-w1-override-name-order style="font-size:0.78rem;padding:0.2rem 0.4rem;border:1px solid var(--vd-border);border-radius:6px;background:#fff;">' +
                      '<option value=""' + (!operatorOverrides.nameOrder ? ' selected' : '') + '>Unconfirmed (First Last)</option>' +
                      '<option value="first_last"' + (operatorOverrides.nameOrder === "first_last" ? ' selected' : '') + '>First Last (GIVEN FAMILY)</option>' +
                      '<option value="last_first"' + (operatorOverrides.nameOrder === "last_first" ? ' selected' : '') + '>Last First (FAMILY GIVEN)</option>' +
                    '</select>' +
                  '</label>'
                ) : '',
                '<label style="font-size:0.78rem;display:inline-flex;align-items:center;gap:0.35rem;cursor:pointer;">' +
                  '<input type="checkbox" data-w1-confirm-ambiguity' + (operatorOverrides.confirmed ? ' checked' : '') + '>' +
                  '<span>Confirm inferred fields for IRS Portal export</span>' +
                '</label>',
              '</div>'
            ].join("");
            cards.push(
              renderAuditCard(
                hasUnresolvedAmbiguity ? "warn" : "pass",
                hasUnresolvedAmbiguity ? "CONFIRM" : "CONFIRMED",
                "Ambiguous Payer TIN Type / Name Order Hold (" + allAmbiguities.length + ")",
                (hasUnresolvedAmbiguity
                  ? "Raw source strings preserved for reconciliation. Confirm explicit mapping before filing export: "
                  : "Operator confirmation recorded for ") + ambigSummaryParts.join(" · ") + ".",
                controlsHtml
              )
            );
          }

          if (isMixedForms) {
            cards.push(
              renderAuditCard(
                "warn",
                "PER-FORM ZIP",
                "Mixed Form Types Detected (" + parsed.formTypes.join(" + ") + ")",
                "IRS IRIS Taxpayer Portal requires one official CSV template per form type and rejects combined multi-form CSVs. Use Download Per-Form Portal Batch ZIP to emit separate validated CSVs per form type."
              )
            );
          }

          if (corrCount > 0) {
            var gCount = parsed.correctedPayees.filter(function (p) { return String(p.correctedInd || "").toUpperCase() === "G"; }).length;
            var cCount = parsed.correctedPayees.filter(function (p) { return String(p.correctedInd || "").toUpperCase() === "C"; }).length;
            var qBtnHtml = '<div style="margin-top:0.45rem;"><button type="button" class="vd-btn vd-btn--outline vd-btn--sm" data-w1-download-quarantine>Download Quarantined Corrections CSV (' + esc(corrCount) + ')</button></div>';
            cards.push(
              renderAuditCard(
                "warn",
                "QUARANTINED",
                "Corrected ('G'/'C') Returns Excluded from Portal CSV",
                corrCount + " corrected B-record(s) (G:" + gCount + ", C:" + cCount + ") quarantined. IRS IRIS Taxpayer Portal forbids CSV uploads for corrected 1099s — submit them in-portal via Original URID or IRS A2A XML.",
                qBtnHtml
              )
            );
          }

          if (parsed.nonCfsfPayees && parsed.nonCfsfPayees.length > 0) {
            var directList = parsed.nonCfsfDirectStates || [];
            var noTaxList = parsed.nonCfsfNoTaxStates || [];
            var otherList = parsed.nonCfsfOtherStates || [];
            var parts = [];
            if (directList.length) {
              parts.push("Direct state filing required (NOT in IRS CF/SF): " + directList.join(", "));
            }
            if (noTaxList.length) {
              parts.push("No-income-tax non-CF/SF states: " + noTaxList.join(", "));
            }
            if (otherList.length) {
              parts.push("Non-CF/SF jurisdictions: " + otherList.join(", "));
            }
            cards.push(
              renderAuditCard(
                "warn",
                "NON-CF/SF",
                "State Direct-Filing Advisory (" + parsed.nonCfsfPayees.length + " Payees)",
                parts.join(" · ") + ". IRS Pub. 1220 CF/SF covers 32 participating states (MO removed) and does not forward these states."
              )
            );
          }

          if (parsed.invalidCfsfCodePayees && parsed.invalidCfsfCodePayees.length > 0) {
            var badCodes = [];
            parsed.invalidCfsfCodePayees.forEach(function (p) {
              if (badCodes.indexOf(p.combinedFedStateCode) === -1) badCodes.push(p.combinedFedStateCode);
            });
            cards.push(
              renderAuditCard(
                "warn",
                "CF/SF CODE",
                "Non-Participating CF/SF Code Detected",
                parsed.invalidCfsfCodePayees.length + " payee(s) carry non-participating CF/SF code(s) [" + badCodes.join(", ") + "] (e.g. MO code 29 was removed from IRS CF/SF). File directly with those states."
              )
            );
          }

          if (parsed.stateWithholdingPayees && parsed.stateWithholdingPayees.length > 0) {
            cards.push(
              renderAuditCard(
                "warn",
                "STATE W/H",
                "State Tax Withholding Direct-Filing Check",
                parsed.stateWithholdingPayees.length + " payee(s) report State Income Tax Withheld. Many states require direct withholding reconciliation filings even when participating in CF/SF."
              )
            );
          }

          auditMount.innerHTML = cards.join("");
        }
      }

      if (tbodyMount) {
        var previewCap = unlocked ? 10 : FREE_PREVIEW_PAYEE_LIMIT;
        var rowsToShow = parsed.payees.slice(0, previewCap);
        if (!rowsToShow.length) {
          tbodyMount.innerHTML = '<tr class="is-row-error"><td colspan="6"><strong>INVALID FILE — NOT A VALID 750-BYTE IRS FIRE FILE.</strong> No valid Payee B-Records detected.</td></tr>';
        } else {
          tbodyMount.innerHTML = rowsToShow.map(function (p) {
            var hasErr = p.errors.length > 0;
            var isCorr = isCorrectedPayee(p);
            var statusHtml;
            if (hasErr) {
              statusHtml = '<span class="vd-w1-status-pill vd-w1-status-pill--fail">' + esc(p.errors[0]) + '</span>';
            } else if (isCorr) {
              statusHtml = '<span class="vd-w1-status-pill vd-w1-status-pill--warn">QUARANTINED (' + esc(String(p.correctedInd).toUpperCase()) + ')</span>';
            } else {
              statusHtml = '<span class="vd-w1-status-pill vd-w1-status-pill--pass">PASS</span>';
            }
            var tinDisplay = unlocked ? (p.rawTin || "(blank)") : p.maskedTin;
            return [
              '<tr' + (hasErr ? ' class="is-row-error"' : '') + '>',
                '<td><code>#' + esc(p.rowNum) + '</code></td>',
                '<td class="vd-w1-cell-wrap"><strong>' + esc(p.name) + '</strong><br><span style="font-size:0.76rem;color:var(--vd-ink-muted);">' + esc(p.acct || p.formType) + '</span></td>',
                '<td><code>' + esc(tinDisplay) + '</code></td>',
                '<td><code>' + esc(p.state || "--") + ' ' + esc(p.zip) + '</code></td>',
                '<td><code>' + esc(formatMoneyCents(p.box1Cents)) + '</code></td>',
                '<td>' + statusHtml + '</td>',
              '</tr>'
            ].join("");
          }).join("");
        }
      }

      var isMixedFormsExport = (parsed.formTypes || []).length > 1;
      var unresolvedHoldsExport = detectFieldAmbiguities(parsed, operatorOverrides);
      var canExportPreview = !parsed.isInvalidFile && parsed.payees.length > 0;
      var canExportFiling = (
        !parsed.isInvalidFile &&
        parsed.tieOutPass &&
        parsed.totalErrors === 0 &&
        !parsed.hasUnsupportedForms &&
        origCount > 0 &&
        unresolvedHoldsExport.length === 0
      );

      if (previewNote) {
        var cap = unlocked ? 10 : FREE_PREVIEW_PAYEE_LIMIT;
        var shown = Math.min(cap, parsed.payees.length);
        if (parsed.isInvalidFile) {
          previewNote.textContent = "Validation failed (" + parsed.non750Count + " non-750-byte line(s), " + parsed.payees.length + " B-record(s))";
        } else if (unlocked && parsed.totalErrors > 0) {
          previewNote.textContent = "Showing " + shown + " of " + parsed.payees.length + " payees — filing export blocked until " + parsed.totalErrors + " pre-flight error(s) are fixed (or upload a clean FIRE file)";
        } else if (unlocked && unresolvedHoldsExport.length > 0) {
          previewNote.textContent = "Showing " + shown + " of " + parsed.payees.length + " payees — confirm " + unresolvedHoldsExport.length + " ambiguous Payer TIN / name-order field(s) above to unlock filing export";
        } else if (unlocked && isMixedFormsExport) {
          previewNote.textContent = "Showing " + shown + " of " + parsed.payees.length + " payees (unmasked — mixed forms route into separate official per-form CSVs inside the Portal Batch ZIP)";
        } else if (unlocked) {
          previewNote.textContent = "Showing " + shown + " of " + parsed.payees.length + " payees (unmasked — " + origCount + " original returns ready for official IRS Portal CSV & ZIP" + (corrCount ? "; " + corrCount + " corrected quarantined" : "") + ")";
        } else {
          previewNote.textContent = "Showing first " + shown + " of " + parsed.payees.length + " payees (capped at 3 masked payees in Free Browser Preview)";
        }
      }

      if (downloadBtn) {
        if (unlocked) {
          var singleCsvAllowed = canExportFiling && !isMixedFormsExport;
          downloadBtn.disabled = !singleCsvAllowed;
          if (parsed.totalErrors > 0 || !parsed.tieOutPass || parsed.hasUnsupportedForms) {
            downloadBtn.textContent = "Filing CSV Blocked (" + (parsed.totalErrors || 1) + " Error" + ((parsed.totalErrors || 1) === 1 ? "" : "s") + ")";
          } else if (unresolvedHoldsExport.length > 0) {
            downloadBtn.textContent = "Confirm Ambiguous Fields First";
          } else if (isMixedFormsExport) {
            downloadBtn.textContent = "Mixed Forms — Use Per-Form Portal ZIP";
          } else {
            downloadBtn.textContent = "Download Official IRIS CSV (" + origCount + " Payees)";
          }
        } else {
          downloadBtn.disabled = !canExportPreview;
          downloadBtn.textContent = isMixedFormsExport
            ? "Download Non-Portal Diagnostic Preview CSV (3 Masked)"
            : "Download Diagnostic Preview CSV (3 Masked)";
        }
      }

      if (downloadZipBtn) {
        var zipEnabled = unlocked && canExportFiling;
        downloadZipBtn.disabled = !zipEnabled;
        downloadZipBtn.setAttribute("aria-disabled", zipEnabled ? "false" : "true");
        downloadZipBtn.classList.toggle("vd-btn--pine", zipEnabled);
        downloadZipBtn.classList.toggle("vd-btn--outline", !zipEnabled);
        if (!unlocked) {
          downloadZipBtn.textContent = "100-Row Portal ZIP (License Key Required)";
        } else if (parsed.totalErrors > 0 || !parsed.tieOutPass || parsed.hasUnsupportedForms) {
          downloadZipBtn.textContent = "100-Row Portal ZIP (Fix Audit Errors First)";
        } else if (unresolvedHoldsExport.length > 0) {
          downloadZipBtn.textContent = "100-Row Portal ZIP (Confirm Ambiguities First)";
        } else if (isMixedFormsExport) {
          downloadZipBtn.textContent = "Download Per-Form Portal Batch ZIP (" + parsed.batchCount + (parsed.batchCount === 1 ? " Batch)" : " Batches)");
        } else {
          downloadZipBtn.textContent = "Download 100-Row Portal ZIP (" + parsed.batchCount + (parsed.batchCount === 1 ? " Batch)" : " Batches)");
        }
      }

      if (timingEl) {
        var ms = parsed.parseMs < 1 ? parsed.parseMs.toFixed(2) : parsed.parseMs.toFixed(1);
        timingEl.textContent = (parsed.isInvalidFile ? "Rejected" : "Validated") + " locally in " + ms + " ms · 0 bytes uploaded · 100% browser RAM";
      }
    }

    function loadSample() {
      var reqId = clearBeforeLoad("sample_ty2026_1099_nec_fire.txt");
      var text = buildSampleFire2026();
      var parsed = parseFireText(text, "sample_ty2026_1099_nec_fire.txt");
      parsed.requestId = reqId;
      if (reqId === activeFileReqId) {
        renderParsed(parsed);
      }
    }

    function handleFile(file) {
      if (!file) return;
      var reqId = clearBeforeLoad(file.name);
      var reader = new FileReader();
      reader.onload = function () {
        if (reqId !== activeFileReqId) return;
        var bytes = new Uint8Array(reader.result || new ArrayBuffer(0));
        var decoded = decodeLatin1Bytes(bytes);
        var parsed = parseFireText(decoded, file.name);
        parsed.requestId = reqId;
        if (reqId === activeFileReqId) {
          renderParsed(parsed);
        }
      };
      reader.onerror = function () {
        if (reqId !== activeFileReqId) return;
        var parsed = parseFireText("", file.name);
        parsed.requestId = reqId;
        if (reqId === activeFileReqId) {
          renderParsed(parsed);
        }
      };
      reader.readAsArrayBuffer(file);
    }

    if (sampleBtn) {
      sampleBtn.addEventListener("click", loadSample);
    }

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files[0]) {
          handleFile(fileInput.files[0]);
          fileInput.value = "";
        }
      });
    }

    if (dropEl) {
      ["dragenter", "dragover"].forEach(function (ev) {
        dropEl.addEventListener(ev, function (e) {
          e.preventDefault();
          dropEl.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (ev) {
        dropEl.addEventListener(ev, function (e) {
          e.preventDefault();
          dropEl.classList.remove("is-dragover");
        });
      });
      dropEl.addEventListener("drop", function (e) {
        var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) handleFile(f);
      });
    }

    if (licApplyBtn) {
      licApplyBtn.addEventListener("click", function () {
        applyLicenseToken(licInput ? licInput.value : "", true);
      });
    }

    if (licInput) {
      licInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
          e.preventDefault();
          applyLicenseToken(licInput.value, true);
        }
      });
    }

    if (licClearBtn) {
      licClearBtn.addEventListener("click", function () {
        activeLicense = null;
        clearSaved1099LicenseToken();
        setLicenseMessage("", "License key removed from this browser. Reverted to Free Browser Preview.");
        updateLicenseUi();
      });
    }

    if (auditMount) {
      auditMount.addEventListener("click", function (e) {
        var target = e.target && e.target.closest ? e.target.closest("[data-w1-download-quarantine]") : null;
        if (!target || !currentParsed || currentParsed.requestId !== activeFileReqId) return;
        if (!currentParsed.correctedPayees || !currentParsed.correctedPayees.length) return;
        var maskQ = !(activeLicense && activeLicense.valid);
        var qOut = renderCorrectedQuarantineCsv(currentParsed, maskQ);
        triggerLocalDownload(CORRECTED_QUARANTINE_FILENAME, qOut.csvText, "text/csv;charset=utf-8");
      });
      auditMount.addEventListener("change", function (e) {
        if (!currentParsed || currentParsed.requestId !== activeFileReqId) return;
        var el = e.target;
        if (!el || !el.matches) return;
        if (el.matches("[data-w1-override-payer-tin]")) {
          operatorOverrides.payerTinType = el.value || "";
          renderParsed(currentParsed);
        } else if (el.matches("[data-w1-override-name-order]")) {
          operatorOverrides.nameOrder = el.value || "";
          renderParsed(currentParsed);
        } else if (el.matches("[data-w1-confirm-ambiguity]")) {
          operatorOverrides.confirmed = !!el.checked;
          renderParsed(currentParsed);
        }
      });
    }

    if (downloadBtn) {
      downloadBtn.addEventListener("click", function () {
        if (!currentParsed || currentParsed.requestId !== activeFileReqId) return;
        if (currentParsed.isInvalidFile || !currentParsed.payees.length) return;
        if (activeLicense && activeLicense.valid) {
          if (!currentParsed.tieOutPass || currentParsed.totalErrors > 0 || currentParsed.hasUnsupportedForms) return;
          if ((currentParsed.formTypes || []).length > 1) return;
          if (detectFieldAmbiguities(currentParsed, operatorOverrides).length > 0) return;
          var origLen = currentParsed.originalPayees ? currentParsed.originalPayees.length : 0;
          if (!origLen) return;
          var fullCsv = buildIrisCsv(currentParsed, {
            maskTins: false,
            maxPayees: null,
            csvFormat: "iris",
            excludeCorrected: true,
            payerTinType: operatorOverrides.payerTinType || null,
            nameOrder: operatorOverrides.nameOrder || "first_last",
            strictAmbiguity: true,
            confirmed: operatorOverrides.confirmed
          });
          var stem = String(currentParsed.filename || "vergedocs_iris").replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]+/g, "_");
          triggerLocalDownload((stem || "vergedocs_iris") + "_iris_portal.csv", fullCsv, "text/csv;charset=utf-8");
        } else {
          var isMixedPreview = (currentParsed.formTypes || []).length > 1;
          var csv = buildMaskedIrisCsv(currentParsed, {
            payerTinType: operatorOverrides.payerTinType || null,
            nameOrder: operatorOverrides.nameOrder || "first_last"
          });
          var previewName = isMixedPreview
            ? "vergedocs_non_portal_diagnostic_preview_masked.csv"
            : "vergedocs_iris_preview_masked.csv";
          triggerLocalDownload(previewName, csv, "text/csv;charset=utf-8");
        }
      });
    }

    if (downloadZipBtn) {
      downloadZipBtn.addEventListener("click", function () {
        if (!activeLicense || !activeLicense.valid) return;
        if (!currentParsed || currentParsed.requestId !== activeFileReqId) return;
        if (currentParsed.isInvalidFile || !currentParsed.tieOutPass || currentParsed.totalErrors > 0 || currentParsed.hasUnsupportedForms) return;
        if (detectFieldAmbiguities(currentParsed, operatorOverrides).length > 0) return;
        var origLen = currentParsed.originalPayees ? currentParsed.originalPayees.length : 0;
        if (!origLen) return;
        var builtZip = buildIrisPortalBatchesZip(currentParsed, {
          payerTinType: operatorOverrides.payerTinType || null,
          nameOrder: operatorOverrides.nameOrder || "first_last"
        });
        triggerLocalDownload(builtZip.filename, builtZip.zipBytes, "application/zip");
      });
    }

    // Proactively verify BOTH WebCrypto Ed25519 importKey AND verify() with known-answer vector on load
    // (Chrome 137+ / Edge 137+ / Firefox 129+ / Safari 17+) and reflect result beside purchase controls.
    probeEd25519Support().then(function (probe) {
      applyEd25519ProbeToPurchaseUi(probe);
      if (!probe.supported && (!activeLicense || !activeLicense.valid)) {
        setLicenseMessage("fail", probe.reason);
      }
    });

    if (typeof window !== "undefined") {
      window.VergeDocs1099 = {
        probeEd25519Support: probeEd25519Support,
        getEd25519ProbeResult: function () { return lastEd25519ProbeResult; }
      };
    }

    // Hydrate immediately with realistic TY2026 sample so buyers see live audit on arrival
    loadSample();
    updateLicenseUi();

    // Auto-restore saved offline license key if present in localStorage
    var savedToken = loadSaved1099LicenseToken();
    if (savedToken) {
      applyLicenseToken(savedToken, false);
    }
  }

  /* =========================================================================
   * MODULE 2: Zero-Upload .pub OLE2 File Inspector & Preview Widget
   * ========================================================================= */
  function isAllowedUtf16BmpLocal(code) {
    return (
      (code >= 0x0020 && code <= 0x007E) ||
      code === 0x0009 || code === 0x000A || code === 0x000D ||
      (code >= 0x00A0 && code <= 0x024F) ||
      (code >= 0x2010 && code <= 0x2027) ||
      (code >= 0x2030 && code <= 0x203E) ||
      (code >= 0x20A0 && code <= 0x20CF) ||
      code === 0x2122
    );
  }

  function extractUtf16LeRunsLocal(bytes, minChars, maxRuns) {
    minChars = minChars || 3;
    maxRuns = maxRuns || 500;
    var runs = [];
    var seen = {};
    var i = 0;
    var n = bytes.length;
    while (i + 1 < n && runs.length < maxRuns) {
      var chars = [];
      var j = i;
      while (j + 1 < n) {
        var code = bytes[j] | (bytes[j + 1] << 8);
        if (isAllowedUtf16BmpLocal(code)) {
          chars.push(String.fromCharCode(code));
          j += 2;
        } else {
          break;
        }
      }
      if (chars.length >= minChars) {
        var s = chars.join("").replace(/\s+/g, " ").trim();
        if (s.length >= minChars && !seen[s]) {
          seen[s] = true;
          runs.push(s);
        }
        i = j + 2;
      } else {
        i += 2;
      }
    }
    return runs;
  }

  function extractAsciiRunsLocal(bytes, minChars, maxRuns) {
    minChars = minChars || 5;
    maxRuns = maxRuns || 500;
    var runs = [];
    var seen = {};
    var buf = [];
    for (var i = 0; i <= bytes.length; i++) {
      var b = i < bytes.length ? bytes[i] : 0;
      if ((b >= 0x20 && b <= 0x7E) || b === 0x09) {
        buf.push(String.fromCharCode(b));
      } else {
        if (buf.length >= minChars && runs.length < maxRuns) {
          var s = buf.join("").replace(/\s+/g, " ").trim();
          if (s.length >= minChars && !seen[s]) {
            seen[s] = true;
            runs.push(s);
          }
        }
        buf = [];
      }
    }
    return runs;
  }

  function extractPubParagraphsFromOle(ole) {
    var streamPaths = Object.keys(ole.streams || {});
    var quillPaths = streamPaths.filter(function (p) {
      var low = p.toLowerCase();
      var leaf = low.split("/").pop();
      return (low.indexOf("quill") !== -1 || leaf === "contents") && low.indexOf("summaryinformation") === -1;
    });
    var ordered = quillPaths.concat(streamPaths.filter(function (p) {
      var low = p.toLowerCase();
      return quillPaths.indexOf(p) === -1 && low.indexOf("summaryinformation") === -1 && low.indexOf("escherdelay") === -1;
    }));

    var paragraphs = [];
    var seen = {};
    ordered.forEach(function (sp) {
      var payload = ole.streams[sp];
      if (!payload || !payload.length) return;
      var runs = extractUtf16LeRunsLocal(payload, 3, 500);
      if (!runs.length) runs = extractAsciiRunsLocal(payload, 5, 500);
      runs.forEach(function (para) {
        if (seen[para]) return;
        seen[para] = true;
        paragraphs.push(para);
      });
    });
    return paragraphs;
  }

  function hasPublisherOle2Signature(ole) {
    var entries = ole && Array.isArray(ole.entries) ? ole.entries : [];
    var names = entries.map(function (e) {
      return String(e.path || e.name || "").toLowerCase();
    });
    return names.some(function (p) {
      var leaf = p.split("/").pop();
      return p.indexOf("quill") !== -1 || leaf === "contents" || p.indexOf("escher") !== -1;
    });
  }

  function detectNonPublisherOle2Hint(ole) {
    var names = (ole && Array.isArray(ole.entries) ? ole.entries : []).map(function (e) {
      return String(e.path || e.name || "").toLowerCase();
    });
    if (names.some(function (n) { return n.indexOf("worddocument") !== -1; })) return "Microsoft Word (.doc)";
    if (names.some(function (n) { return n === "workbook" || n === "book" || n.slice(-9) === "/workbook"; })) return "Microsoft Excel (.xls)";
    if (names.some(function (n) { return n.indexOf("__substg1.0") !== -1; })) return "Outlook Message (.msg)";
    if (names.some(function (n) { return n.indexOf("_stringpool") !== -1 || n.indexOf("msi") !== -1; })) return "Windows Installer (.msi)";
    return "non-Publisher OLE2 container";
  }

  function countEmbeddedImages(streamsMap) {
    var jpegCount = 0;
    var pngCount = 0;
    var bmpCount = 0;
    var escherBlips = 0;

    Object.keys(streamsMap).forEach(function (spath) {
      var b = streamsMap[spath];
      if (!b || b.length < 8) return;
      var low = spath.toLowerCase();
      if (low.indexOf("escher") !== -1 || low.indexOf("pictures") !== -1) {
        escherBlips++;
      }
      for (var i = 0; i < b.length - 7; i++) {
        // JPEG SOI + APP0/APP1/DQT marker
        if (b[i] === 0xFF && b[i + 1] === 0xD8 && b[i + 2] === 0xFF && (b[i + 3] === 0xE0 || b[i + 3] === 0xE1 || b[i + 3] === 0xDB)) {
          jpegCount++;
          i += 16;
        } else if (b[i] === 0x89 && b[i + 1] === 0x50 && b[i + 2] === 0x4E && b[i + 3] === 0x47 &&
                   b[i + 4] === 0x0D && b[i + 5] === 0x0A && b[i + 6] === 0x1A && b[i + 7] === 0x0A) {
          pngCount++;
          i += 16;
        }
      }
      if (b[0] === 0x42 && b[1] === 0x4D && b.length > 54) {
        bmpCount++;
      }
    });

    return {
      total: jpegCount + pngCount + bmpCount,
      jpeg: jpegCount,
      png: pngCount,
      bmp: bmpCount,
      escherStreams: escherBlips
    };
  }

  function classifyPubStream(path) {
    var low = String(path || "").toLowerCase();
    if (low.indexOf("quill") !== -1) return "Quill Story Text";
    if (low === "contents" || low.slice(-9) === "/contents") return "Document Contents";
    if (low.indexOf("escherdelay") !== -1 || low.indexOf("pictures") !== -1) return "Embedded Media / Blips";
    if (low.indexOf("escher") !== -1) return "Escher Page Layout";
    if (low.indexOf("summaryinformation") !== -1 || low.indexOf("compobj") !== -1) return "OLE2 Metadata";
    return "Container Stream";
  }

  function buildSamplePubBrochure(engine) {
    var storyText = [
      "SPRING & SUMMER MUNICIPAL PARKS GUIDE (TRI-FOLD BROCHURE)",
      "Cover & Civic Highlights: Regional trail maintenance schedules, community center hours, and seasonal aquatic facility openings across all six park districts.",
      "Facility Rental Policies: Pavilion reservations open 90 days in advance. Submit group permit applications to parks@civic-ops.example or call (503) 555-0144.",
      "Youth Athletics & Trail Map: Updated soccer complex field assignments, ADA accessible trailhead parking, and emergency call-box coordinates.",
      "October 2026 Publisher EOL Archival Notice: Legacy Microsoft Publisher (.pub) templates must be converted to PDF, DOCX, and PPTX prior to Microsoft 365 Publisher retirement."
    ].join("\0\0");

    var contentsText = [
      "Publisher Document Layout - Letter Tri-Fold",
      "Master Layout A: Two-column municipal newsletter header with seal graphic",
      "Master Layout B: Schedule table and contact footer block"
    ].join("\0\0");

    // Synthetic EscherDelayStm containing genuine JPEG and PNG magic byte headers so binary asset scanner detects 3 embedded media candidates
    var mediaBuf = new Uint8Array(256);
    mediaBuf.set([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46], 16);
    mediaBuf.set([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52], 96);
    mediaBuf.set([0xFF, 0xD8, 0xFF, 0xE1, 0x00, 0x12, 0x45, 0x78, 0x69, 0x66], 176);

    return engine.buildOle2([
      { name: "Quill", data: engine.encodeUtf16LeBytes(storyText) },
      { name: "Contents", data: engine.encodeUtf16LeBytes(contentsText) },
      { name: "EscherStm", data: engine.encodeUtf8("ESCHER_PUB_LAYOUT_FRAMES") },
      { name: "EscherDelayStm", data: mediaBuf },
      { name: "CompObj", data: engine.encodeUtf8("Microsoft Publisher 16.0 Document") }
    ]);
  }

  function initPubInspector() {
    var root = document.querySelector("[data-w1-pub]");
    if (!root) return;

    var engine = window.VergeDocsEngine;
    if (!engine || !engine.parseOle2 || !engine.buildOle2) return;

    var dropEl = root.querySelector("[data-w1-drop]");
    var fileInput = root.querySelector("[data-w1-file]");
    var sampleBtn = root.querySelector("[data-w1-sample]");
    var fileStatus = root.querySelector("[data-w1-file-status]");
    var kpiMount = root.querySelector("[data-w1-kpis]");
    var tabBtns = root.querySelectorAll("[data-w1-pub-tab]");
    var panelText = root.querySelector('[data-w1-pub-panel="text"]');
    var panelStreams = root.querySelector('[data-w1-pub-panel="streams"]');
    var storyMount = root.querySelector("[data-w1-story]");
    var streamsTbody = root.querySelector("[data-w1-streams-tbody]");
    var downloadTxtBtn = root.querySelector("[data-w1-download-txt]");
    var timingEl = root.querySelector("[data-w1-timing]");

    var currentExtractText = "";
    var currentFilename = "sample_brochure.pub";

    function switchTab(target) {
      tabBtns.forEach(function (b) {
        var active = b.getAttribute("data-w1-pub-tab") === target;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      if (panelText) panelText.hidden = target !== "text";
      if (panelStreams) panelStreams.hidden = target !== "streams";
    }

    tabBtns.forEach(function (b) {
      b.addEventListener("click", function () {
        switchTab(b.getAttribute("data-w1-pub-tab"));
      });
    });

    function renderPubError(filename, title, detail) {
      currentExtractText = "";
      if (downloadTxtBtn) downloadTxtBtn.disabled = true;
      if (fileStatus) fileStatus.textContent = filename + " — " + title;
      /* Clear stale KPIs/badges so prior sample status never lingers on error */
      if (kpiMount) {
        kpiMount.innerHTML = [
          '<div class="vd-w1-audit-item vd-w1-audit-item--fail" style="grid-column:1 / -1;">',
            '<span class="vd-w1-status-pill vd-w1-status-pill--fail">INVALID .PUB</span>',
            '<div class="vd-w1-audit-text">',
              '<span class="vd-w1-audit-title">' + esc(title) + '</span>',
              '<span class="vd-w1-audit-detail">' + esc(detail) + '</span>',
            '</div>',
          '</div>'
        ].join("");
      }
      if (storyMount) {
        storyMount.innerHTML = [
          '<div class="vd-w1-audit-item vd-w1-audit-item--fail">',
            '<span class="vd-w1-status-pill vd-w1-status-pill--fail">ERROR</span>',
            '<div class="vd-w1-audit-text">',
              '<span class="vd-w1-audit-title">' + esc(title) + '</span>',
              '<span class="vd-w1-audit-detail">' + esc(detail) + '</span>',
            '</div>',
          '</div>'
        ].join("");
      }
      if (streamsTbody) {
        streamsTbody.innerHTML = '<tr class="is-row-error"><td colspan="4">' + esc(title) + ' — no valid Microsoft Publisher streams to display.</td></tr>';
      }
      if (timingEl) {
        timingEl.textContent = "Rejected locally in browser RAM · 0 bytes uploaded";
      }
    }

    function inspectPubBytes(bytes, filename) {
      var t0 = performance.now();
      currentFilename = filename;

      if (!bytes || !bytes.length || !engine.isOle2(bytes)) {
        renderPubError(
          filename,
          "Not a Microsoft Publisher (.pub) file",
          "Selected file does not begin with the Microsoft OLE2 Compound File magic header (D0 CF 11 E0 A1 B1 1A E1). Choose a valid .pub file or click Load Sample Legacy .pub Brochure."
        );
        return;
      }

      try {
        /* Single OLE2 parse per upload — no duplicate parseOle2 invocation */
        var ole = engine.parseOle2(bytes);
        if (!hasPublisherOle2Signature(ole)) {
          var hint = detectNonPublisherOle2Hint(ole);
          renderPubError(
            filename,
            "Not a Microsoft Publisher (.pub) file",
            "This OLE2 file appears to be a " + hint + " (missing Microsoft Publisher Quill, Contents, or Escher streams). Publisher Rescue strictly requires genuine Microsoft Publisher (.pub) containers."
          );
          return;
        }

        var assets = countEmbeddedImages(ole.streams);
        var paragraphs = extractPubParagraphsFromOle(ole);
        var joinedText = paragraphs.join("\n\n");
        var extractedChars = joinedText.length;
        var wordCount = joinedText ? joinedText.split(/\s+/).filter(Boolean).length : 0;
        var streamEntries = ole.entries.filter(function (e) { return e.typeLabel === "stream"; });
        var elapsed = performance.now() - t0;

        currentExtractText = [
          "VergeDocs Publisher Rescue — Local Zero-Upload Extraction Preview",
          "Source File: " + filename + " (" + formatBytes(bytes.length) + ")",
          "OLE2 CFBF Version: " + ole.majorVersion + "." + ole.minorVersion + " | OLE2 Streams: " + streamEntries.length + " | Extracted Text Chars: " + extractedChars,
          "----------------------------------------------------------------",
          ""
        ].concat(paragraphs).join("\n\n");

        if (downloadTxtBtn) downloadTxtBtn.disabled = false;

        if (fileStatus) {
          fileStatus.textContent = filename + " · " + formatBytes(bytes.length) + " · OLE2 CFBF v" + ole.majorVersion + "." + ole.minorVersion;
        }

        var assetSub = assets.total > 0
          ? [assets.jpeg ? assets.jpeg + " JPEG" : "", assets.png ? assets.png + " PNG" : "", assets.bmp ? assets.bmp + " BMP" : ""].filter(Boolean).join(" · ")
          : (assets.escherStreams + " Escher layout stream" + (assets.escherStreams === 1 ? "" : "s"));

        if (kpiMount) {
          kpiMount.innerHTML = [
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">OLE2 Streams</span>',
              '<span class="vd-w1-kpi-val">' + esc(streamEntries.length) + ' Streams</span>',
              '<span class="vd-w1-kpi-sub">CFBF v' + esc(ole.majorVersion + "." + ole.minorVersion) + ' · Publisher signature verified</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Extracted Text Chars</span>',
              '<span class="vd-w1-kpi-val">' + esc(extractedChars.toLocaleString("en-US")) + ' chars</span>',
              '<span class="vd-w1-kpi-sub">' + esc(paragraphs.length) + ' text runs · ' + esc(wordCount) + ' words</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Embedded Media Candidates</span>',
              '<span class="vd-w1-kpi-val">' + esc(assets.total > 0 ? assets.total + " Candidates" : assets.escherStreams + " Layout") + '</span>',
              '<span class="vd-w1-kpi-sub">' + esc(assetSub) + '</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Container Status</span>',
              '<span class="vd-w1-kpi-val" style="color:var(--vd-steel);">Valid .pub OLE2</span>',
              '<span class="vd-w1-kpi-sub">PDF · DOCX · PPTX desktop export</span>',
            '</div>'
          ].join("");
        }

        if (storyMount) {
          if (!paragraphs.length) {
            storyMount.innerHTML = '<p class="vd-w1-story-para">Valid Microsoft Publisher OLE2 container detected, but no uncompressed UTF-16LE/ASCII story text runs were found in this file. The full desktop app extracts compressed Quill frames and renders archival PDFs.</p>';
          } else {
            storyMount.innerHTML = paragraphs.slice(0, 12).map(function (p) {
              return '<p class="vd-w1-story-para">' + esc(p) + '</p>';
            }).join("");
          }
        }

        if (streamsTbody) {
          streamsTbody.innerHTML = ole.entries.map(function (entry) {
            return [
              '<tr>',
                '<td><code>' + esc(entry.path) + '</code></td>',
                '<td>' + esc(classifyPubStream(entry.path)) + '</td>',
                '<td><code>' + esc(entry.typeLabel) + '</code></td>',
                '<td><code>' + esc(formatBytes(entry.size)) + '</code></td>',
              '</tr>'
            ].join("");
          }).join("");
        }

        if (timingEl) {
          var ms = elapsed < 1 ? elapsed.toFixed(2) : elapsed.toFixed(1);
          timingEl.textContent = "Inspected locally in " + ms + " ms · 0 bytes uploaded · Oct 2026 Publisher EOL safe";
        }
      } catch (err) {
        renderPubError(
          filename,
          "Corrupt or unreadable OLE2 .pub container",
          "Local parser could not read this OLE2 compound binary structure (" + (err && err.message ? err.message : "malformed sector table") + ")."
        );
      }
    }

    function loadSample() {
      var bytes = buildSamplePubBrochure(engine);
      inspectPubBytes(bytes, "municipal_parks_brochure_2022.pub");
    }

    function handleFile(file) {
      if (!file) return;
      var rd = new FileReader();
      rd.onload = function () {
        inspectPubBytes(new Uint8Array(rd.result || new ArrayBuffer(0)), file.name);
      };
      rd.onerror = function () {
        renderPubError(file.name, "Unable to read local file", "Browser FileReader encountered an I/O error reading the selected file.");
      };
      rd.readAsArrayBuffer(file);
    }

    if (sampleBtn) sampleBtn.addEventListener("click", loadSample);

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files[0]) {
          handleFile(fileInput.files[0]);
          fileInput.value = "";
        }
      });
    }

    if (dropEl) {
      ["dragenter", "dragover"].forEach(function (ev) {
        dropEl.addEventListener(ev, function (e) {
          e.preventDefault();
          dropEl.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (ev) {
        dropEl.addEventListener(ev, function (e) {
          e.preventDefault();
          dropEl.classList.remove("is-dragover");
        });
      });
      dropEl.addEventListener("drop", function (e) {
        var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) handleFile(f);
      });
    }

    if (downloadTxtBtn) {
      downloadTxtBtn.addEventListener("click", function () {
        if (!currentExtractText) return;
        var outName = currentFilename.replace(/\.pub$/i, "") + "_extracted_preview.txt";
        triggerLocalDownload(outName, currentExtractText, "text/plain;charset=utf-8");
      });
    }

    loadSample();
  }

  /* =========================================================================
   * MODULE 3: M365 535 5.7.139 Fleet Diagnostic & Entra Mail.Send Generator
   * ========================================================================= */
  var BRAND_PROFILES = {
    ricoh: {
      name: "Ricoh (MP / IM / Aficio)",
      uiPath: "Web Image Monitor -> Device Management -> Configuration -> Email -> SMTP",
      port: 2525,
      tlsMode: "Plain LAN SMTP inside IP allowlist (bypasses legacy Ricoh TLS 1.0/1.1 handshake failures)",
      authSetting: "SMTP Authentication: Off (enforced by VergeDocs Scan Relay LAN IP allowlist)",
      note: "Legacy Ricoh MP C-series units lack OAuth 2.0 and often fail TLS 1.2+ cipher negotiation with Exchange Online."
    },
    canon: {
      name: "Canon (imageRUNNER / ADVANCE)",
      uiPath: "Remote UI -> Settings/Registration -> Function Settings -> Send -> E-Mail/I-Fax Settings",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (optional STARTTLS if firmware >= v3.10)",
      authSetting: "SMTP Authentication (SMTP AUTH): Unchecked (LAN IP allowlist enforced)",
      note: "Canon imageRUNNER units throw error #801 / 535 5.7.139 immediately once M365 SMTP Basic Auth is blocked."
    },
    xerox: {
      name: "Xerox (WorkCentre / AltaLink / VersaLink)",
      uiPath: "Embedded Web Server -> Properties -> Connectivity -> Setup -> Email -> SMTP",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (Connection Encryption: None or STARTTLS)",
      authSetting: "SMTP Authentication: None (locked to copier static IP in relay config)",
      note: "Older WorkCentre 78xx/58xx firmware cannot complete Entra ID OAuth 2.0 token refresh."
    },
    brother: {
      name: "Brother (MFC-L / HL-L Series)",
      uiPath: "Web Based Management -> Network -> Protocol -> Send E-mail Server (SMTP)",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (SSL/TLS: None on trusted VLAN)",
      authSetting: "Server Authentication Method: None (relay restricts source IP)",
      note: "Brother desktop MFPs reject M365 Basic Auth with 'Authentication Error' / 535 5.7.139."
    },
    hp: {
      name: "HP (LaserJet Enterprise / PageWide)",
      uiPath: "Embedded Web Server (EWS) -> Scan/Digital Send -> E-mail Setup -> Outgoing E-mail Servers",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (STARTTLS optional on FutureSmart 4+)",
      authSetting: "Server Authentication: Server does not require authentication (IP allowlisted)",
      note: "HP FutureSmart 3/4 scanners fail M365 SMTP AUTH when Security Defaults or Conditional Access enforces Modern Auth."
    },
    konica: {
      name: "Konica Minolta (bizhub C-Series)",
      uiPath: "Web Connection -> Network -> Email Setting -> Email TX (SMTP)",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (SSL/TLS: Off on isolated printer subnet)",
      authSetting: "SMTP Authentication: Off (LAN IP allowlist enforced on relay)",
      note: "bizhub C224e/C364e/C458 units commonly fail both Basic Auth retirement and Exchange TLS 1.2 strict ciphers."
    },
    kyocera: {
      name: "Kyocera (TASKalfa / ECOSYS)",
      uiPath: "Command Center RX -> Function Settings -> E-mail -> SMTP Protocol",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (SMTP Security: Off inside local LAN)",
      authSetting: "Authentication Protocol: Off (relay allows only registered copier IPs)",
      note: "TASKalfa devices return Error 1102 / 535 5.7.139 when Exchange Online disables legacy SMTP AUTH."
    },
    sharp: {
      name: "Sharp (MX / BP Series)",
      uiPath: "Sharp Web Page -> Network Settings -> Services -> SMTP",
      port: 2525,
      tlsMode: "LAN-only SMTP :2525 (SSL/TLS: Disable on local VLAN)",
      authSetting: "SMTP Authentication: Disable (IP allowlist enforced by Scan Relay)",
      note: "Sharp MX-series copiers do not natively support Entra ID Mail.Send client credentials."
    }
  };

  function psSingleQuote(str) {
    /* Safe single-quoted PowerShell literal:
     * - Strip CR/LF/NUL and Unicode line terminators (U+0085 NEL, U+2028 LS, U+2029 PS)
     * - Normalize Unicode smart single quotes (U+2018..U+201B) to ASCII ' before doubling
     *   (PowerShell treats smart single quotes as string delimiters!)
     */
    var clean = String(str == null ? "" : str)
      .replace(/[\r\n\0\u0085\u2028\u2029]+/g, "")
      .replace(/[\u2018\u2019\u201A\u201B]/g, "'")
      .trim();
    return "'" + clean.replace(/'/g, "''") + "'";
  }

  function sanitizeSingleLine(str, fallback) {
    var clean = String(str == null ? "" : str)
      .replace(/[\r\n\0\u0085\u2028\u2029]+/g, "")
      .trim();
    return clean || fallback;
  }

  function getRecommendedTier(fleetSize, authMode) {
    if (fleetSize === "msp" || authMode === "msp_multi") {
      return {
        name: "MSP Unlimited",
        price: "$625 one-time",
        cardId: "tier-msp-unlimited",
        detail: "Unlimited client sites & MFPs across your MSP portfolio, W-9 / PO invoice ready."
      };
    }
    if (fleetSize === "16+") {
      return {
        name: "Multi-Site",
        price: "$290 one-time",
        cardId: "tier-msp-5site",
        detail: "Up to 250 / Unlimited-class site MFPs across branch offices with scripted deployment."
      };
    }
    if (fleetSize === "4-15") {
      return {
        name: "Office",
        price: "$149 one-time",
        cardId: "tier-multi-device",
        detail: "Up to 15 MFPs across one office organization with IP allowlist & auto token refresh."
      };
    }
    return {
      name: "Single Site",
      price: "$99 one-time",
      cardId: "tier-single-site",
      detail: "1 office site (up to 3 MFPs). Windows Service & Docker."
    };
  }

  function buildExchangePowerShell(brandKey, fleetSize, authMode, cfg) {
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var sender = sanitizeSingleLine(cfg.sender, "scans@contoso-ops.example");
    var domain = sender.indexOf("@") !== -1 ? sanitizeSingleLine(sender.split("@").slice(1).join("@"), "contoso-ops.example") : "contoso-ops.example";
    var appId = sanitizeSingleLine(cfg.appId, "00000000-0000-0000-0000-000000000000");
    var objId = "11111111-1111-1111-1111-111111111111";

    var scopeNote = authMode === "msp_multi"
      ? "# Run per client M365 tenant (multi-tenant MSP Entra App Registration + Graph Client Credentials)"
      : "# Scope Graph Mail.Send strictly to the dedicated scan mailbox group (least-privilege Exchange RBAC)";

    return [
      "# VergeDocs Scan Relay — Exchange Online RBAC for Applications (Graph Client Credentials + Mail.Send)",
      "# Replaces deprecated New-ApplicationAccessPolicy & resolves SMTP 535 5.7.139",
      "# Target Fleet: " + brand.name + " (" + fleetSize + " MFPs)",
      scopeNote,
      "",
      "$AdminUpn      = " + psSingleQuote("admin@" + domain),
      "$SenderMailbox = " + psSingleQuote(sender),
      "$GroupAddress  = " + psSingleQuote("scan-senders@" + domain),
      "$AppId         = " + psSingleQuote(appId),
      "$ObjectId      = " + psSingleQuote(objId) + "  # Enterprise Application Object ID",
      "",
      "Connect-ExchangeOnline -UserPrincipalName $AdminUpn",
      "",
      "# 1. Create a mail-enabled security group holding ONLY approved scan sender mailbox(es)",
      "New-DistributionGroup -Name 'VergeDocs-Scan-Senders' -Type 'Security' -PrimarySmtpAddress $GroupAddress",
      "Add-DistributionGroupMember -Identity 'VergeDocs-Scan-Senders' -Member $SenderMailbox",
      "",
      "# 2. Register your Entra ID Enterprise App Service Principal in Exchange Online",
      "New-ServicePrincipal -AppId $AppId -ObjectId $ObjectId -DisplayName 'VergeDocs Scan Relay'",
      "",
      "# 3. Restrict Mail.Send strictly to VergeDocs-Scan-Senders via RBAC Management Scope",
      "$Group = Get-DistributionGroup -Identity 'VergeDocs-Scan-Senders'",
      "$EscapedDn = $Group.DistinguishedName.Replace(\"'\", \"''\")",
      "$Filter = \"MemberOfGroup -eq '$EscapedDn'\"",
      "New-ManagementScope -Name 'Scope-VergeDocs-Scanners' -RecipientRestrictionFilter $Filter",
      "New-ManagementRoleAssignment -Name 'VergeDocs-MailSend-Scoped' -Role 'Application Mail.Send' -App $AppId -CustomResourceScope 'Scope-VergeDocs-Scanners'",
      "",
      "# 4. Verify least-privilege authorization (should return Allowed = True ONLY for $SenderMailbox)",
      "Test-ServicePrincipalAuthorization -Identity $AppId -Resource $SenderMailbox | Format-Table RoleName, Allowed, ScopeName"
    ].join("\n");
  }

  function buildRelayLanConfig(brandKey, fleetSize, authMode, cfg) {
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var bindIp = sanitizeSingleLine(cfg.bindIp, "127.0.0.1");
    var sender = sanitizeSingleLine(cfg.sender, "scans@contoso-ops.example");
    var appId = sanitizeSingleLine(cfg.appId, "00000000-0000-0000-0000-000000000000");
    var tenantId = sanitizeSingleLine(cfg.tenantId, "");

    var allowedIps;
    if (fleetSize === "msp" || authMode === "msp_multi") {
      allowedIps = ["127.0.0.1", "192.168.10.0/24", "10.20.30.0/24"];
    } else if (fleetSize === "16+") {
      allowedIps = ["127.0.0.1", "192.168.10.0/24"];
    } else if (fleetSize === "4-15") {
      allowedIps = ["127.0.0.1", "192.168.10.48/28"];
    } else {
      allowedIps = ["127.0.0.1", "192.168.10.51", "192.168.10.52", "192.168.10.53"];
    }

    var relayConfig = {
      smtp: {
        host: bindIp,
        port: brand.port,
        hostname: "vergedocs-scan-relay.local",
        allowed_ips: allowedIps,
        max_message_bytes: 36700160
      },
      graph: {
        tenant_id: tenantId,
        client_id: appId,
        client_secret: "",
        sender_mailbox: sender,
        default_sender: sender,
        force_default_sender: true,
        save_to_sent_items: false
      },
      admin: {
        enabled: true,
        host: "127.0.0.1",
        port: 8090
      },
      license_key: ""
    };

    return JSON.stringify(relayConfig, null, 2);
  }

  function initScanRelayGenerator() {
    var root = document.querySelector("[data-w1-scan]");
    if (!root) return;

    var brandSel = root.querySelector("[data-w1-brand]");
    var authSel = root.querySelector("[data-w1-auth]");
    var fleetBtns = root.querySelectorAll("[data-w1-fleet]");
    var bindInput = root.querySelector("[data-w1-bind-ip]");
    var senderInput = root.querySelector("[data-w1-sender]");
    var appIdInput = root.querySelector("[data-w1-appid]");

    var diagTitle = root.querySelector("[data-w1-diag-title]");
    var diagPath = root.querySelector("[data-w1-diag-path]");
    var diagNote = root.querySelector("[data-w1-diag-note]");
    var recTierName = root.querySelector("[data-w1-rec-name]");
    var recTierPrice = root.querySelector("[data-w1-rec-price]");
    var recTierMeta = root.querySelector("[data-w1-rec-meta]");
    var recTierBtn = root.querySelector("[data-w1-rec-btn]");

    var outTabs = root.querySelectorAll("[data-w1-scan-tab]");
    var codeTitle = root.querySelector("[data-w1-code-title]");
    var codeMount = root.querySelector("[data-w1-code-out]");
    var copyBtn = root.querySelector("[data-w1-copy-btn]");

    var state = {
      brand: (brandSel && brandSel.value) || "ricoh",
      fleet: "1-3",
      auth: (authSel && authSel.value) || "app_rbac",
      tab: "powershell"
    };

    var activeCodeText = "";
    var activeTierCardId = "tier-single-site";

    function render() {
      var brand = BRAND_PROFILES[state.brand] || BRAND_PROFILES.ricoh;
      var tier = getRecommendedTier(state.fleet, state.auth);
      activeTierCardId = tier.cardId;

      var cfg = {
        bindIp: bindInput ? bindInput.value.trim() : "",
        sender: senderInput ? senderInput.value.trim() : "",
        appId: appIdInput ? appIdInput.value.trim() : ""
      };

      if (diagTitle) diagTitle.textContent = brand.name + " · Port :" + brand.port + " LAN Relay";
      if (diagPath) diagPath.textContent = "Copier Path: " + brand.uiPath;
      if (diagNote) diagNote.textContent = brand.note;

      if (recTierName) recTierName.textContent = tier.name + " (" + tier.price + ")";
      if (recTierPrice) recTierPrice.textContent = tier.price;
      if (recTierMeta) recTierMeta.textContent = tier.detail;

      if (state.tab === "config") {
        activeCodeText = buildRelayLanConfig(state.brand, state.fleet, state.auth, cfg);
        if (codeTitle) codeTitle.textContent = "LAN Relay Configuration (relay.json — set VERGEDOCS_TENANT_ID & VERGEDOCS_CLIENT_SECRET env vars)";
      } else {
        activeCodeText = buildExchangePowerShell(state.brand, state.fleet, state.auth, cfg);
        if (codeTitle) codeTitle.textContent = "Exchange Online RBAC Application Access Policy (PowerShell)";
      }

      if (codeMount) codeMount.textContent = activeCodeText;
    }

    if (brandSel) {
      brandSel.addEventListener("change", function () {
        state.brand = brandSel.value;
        render();
      });
    }

    if (authSel) {
      authSel.addEventListener("change", function () {
        state.auth = authSel.value;
        render();
      });
    }

    fleetBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.fleet = btn.getAttribute("data-w1-fleet") || "1-3";
        fleetBtns.forEach(function (x) {
          var on = x === btn;
          x.classList.toggle("is-active", on);
          x.setAttribute("aria-pressed", on ? "true" : "false");
        });
        render();
      });
    });

    outTabs.forEach(function (tabBtn) {
      tabBtn.addEventListener("click", function () {
        state.tab = tabBtn.getAttribute("data-w1-scan-tab") || "powershell";
        outTabs.forEach(function (x) {
          var on = x === tabBtn;
          x.classList.toggle("is-active", on);
          x.setAttribute("aria-selected", on ? "true" : "false");
        });
        render();
      });
    });

    [bindInput, senderInput, appIdInput].forEach(function (inp) {
      if (inp) inp.addEventListener("input", render);
    });

    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        copyTextWithFeedback(activeCodeText, copyBtn, "Copy Snippet");
      });
    }

    if (recTierBtn) {
      recTierBtn.addEventListener("click", function () {
        document.querySelectorAll(".vd-w1-card-highlight").forEach(function (el) {
          el.classList.remove("vd-w1-card-highlight");
        });
        var card = document.getElementById(activeTierCardId);
        if (card) {
          card.classList.add("vd-w1-card-highlight");
          card.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
    }

    render();
  }

  function boot() {
    init1099Validator();
    initPubInspector();
    initScanRelayGenerator();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
