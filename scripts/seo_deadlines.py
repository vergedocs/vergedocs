"""Deadline guides. Separate paragraphs with blank lines, tables with pipes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    path: str
    topic: str
    title: str
    lead: str
    sources: list[tuple[str, str]]
    body: str


PORTAL = ("IRS Publication 5717 · Taxpayer Portal", "https://www.irs.gov/pub/irs-pdf/p5717.pdf")
FIRE = ("IRS Publication 1220 · legacy records", "https://www.irs.gov/pub/irs-pdf/p1220.pdf")
NEC = ("2026 instructions for Forms 1099-NEC and MISC", "https://www.irs.gov/instructions/i1099mec")
TRANSITION = ("IRS filing system transition", "https://www.irs.gov/newsroom/irs-reminder-information-return-e-file-system-transitioning-to-a-new-platform")
PUBLISHER = ("Microsoft’s Publisher retirement notice", "https://support.microsoft.com/en-us/publisher/microsoft-publisher-will-no-longer-be-supported-after-october-2026")
BRIDGE = ("PubBridge project and limitations", "https://github.com/asleepattheterminal/pubbridge")
SMTP = ("Exchange Online SMTP AUTH timeline", "https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835")
RBAC = ("Exchange Online RBAC for Applications", "https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac")
GRAPH = ("Graph attachment upload sessions", "https://learn.microsoft.com/en-us/graph/outlook-large-attachments")

DEADLINES = [
    Guide(
        "/1099/quickbooks-desktop-fire-to-iris-csv/", "tax",
        "QuickBooks Desktop 1099 FIRE to IRS IRIS CSV",
        "Use QuickBooks Desktop reports to reconcile contractor payments. Convert a genuine FIRE export separately, then check recipient identifiers before filing.",
        [("Intuit’s 1099 reports", "https://quickbooks.intuit.com/learn-support/en-us/help-article/payroll/understand-contractors-need-1099s/L9Wqjtfif_US_en_US"), FIRE, PORTAL, NEC],
        """
# Which file did QuickBooks give you?

Open the company file for the business that actually paid the contractors. Under Reports, look in Vendors & Payables for 1099 Summary and 1099 Detail. Set the calendar year explicitly. Use Summary to establish the expected population and Detail to trace a disputed total back to individual payments. Save the report settings with your close notes so a second reviewer can reproduce the result after January rolls over.

Look at the first few records of a copy in a local text viewer with word wrap off. A QuickBooks Desktop installation, a payroll service and an independent filing add-on can all produce different artifacts for the same company. The source of a file matters more than its name.

What you have|Common export quirk|Next step
Summary workbook|Subtotals and headings repeat across printed pages|Keep it as a control report
Vendor list|May include inactive suppliers with no payments|Use for identity review only
Filing service receipt|A transmission may already exist|Check acceptance before preparing another original
Legacy transmitter text|Starts with T and contains issuer A and payee B records|Validate record widths and payer identity
Template CSV|Contains named fields and delimiters|Compare directly with the current IRIS template

# Resolve missing TIN type at the source

A masked number on a report cannot supply a complete taxpayer identification number. Even nine visible digits do not distinguish an employer identification number from a Social Security number. Review the payee’s signed Form W-9 through your approved process. Check the tax name separately from the vendor display name and the name used on checks. A trade name in the wrong field can leave a perfectly balanced file with an identity problem.

In a legacy B record, position 11 carries the type and positions 12 through 20 hold the number. The converter interprets 1 as EIN and 2 as SSN. If the type is blank or the documentation indicates another identifier, hold that record for review against the current form instructions. Never infer the answer from punctuation added by a workbook. Preserve leading zeros when moving verified digits into the matching portal fields.

# Trace a difference before splitting

Suppose the detail report shows three checks of $800 and a $400 card transaction. The vendor activity totals $2,800. If the card payment falls under the payment settlement reporting rules, the checks contribute $2,400 to the service total. Review exclusions, refunds and expense account mappings before changing any amount. An unmapped subcontractor account can make an entire vendor disappear from the summary even when the checks cleared.

Compare the resulting totals by payer and form. A single supplier can receive both rent and service payments. Keep those payment categories separate throughout reconciliation. Keep an exception list with the internal vendor reference, reason and reviewer instead of copying full tax numbers into email.

# Submit 218 returns without losing the last 18

Use the IRS template for the filing year as the final check. If a legacy export omits a required field or a new box applies, resolve it before filing. Passing the converter’s structural checks cannot establish that the source captured everything required for 2026.

For one payer and one form, the converter packages 218 original returns into groups of 100, 100 and 18. Extract the ZIP locally and inspect each CSV with the debugger. Every file needs its own complete header. Publication 5717 distinguishes a CSV upload of up to 250 forms from a submission of up to 100. These smaller batches make the submission boundaries easy to track.

Record the count and dollar sum for each group before signing in. Match the three receipts to those groups and check processing status before retrying anything. A saved draft still needs submission. Finish by comparing accepted totals to the original QuickBooks reports and accounting explicitly for every held vendor.
"""),
    Guide(
        "/1099/sage-50-100-300-fire-to-iris-migration/", "tax",
        "Sage 50, 100 and 300 FIRE to IRIS migration",
        "Check whether your Sage workflow produces usable Pub. 1220 records, diagnose CRLF padding and compare the cost of Aatrix filing with self-filing.",
        [FIRE, PORTAL, ("Sage 50 and Aatrix integration", "https://help-sage50.na.sage.com/en-us/2023/Content/WhatsNew/WhatsNew.htm")],
        """
# Start with the year-end handoff

Ask the operator who closed accounts payable last year to show you the step immediately before transmission. In some installations that step opens a filing service with a populated worksheet. In others a custom report writes a fixed-width file to a company directory. Only the latter is a candidate for direct FIRE conversion. An Aatrix worksheet backup, a printed 1099 and a general ledger export each need a different route.

Record the installed edition, payroll or payables module, reporting year and service entitlement. Sage product numbers identify different accounting systems. A menu path documented for one edition can be absent in another, especially where a reseller maintains the year-end reports.

Environment|Control to collect|Question for the administrator
Sage 50 US|Company backup and vendor payment detail|Does the filing plan include Aatrix transmission or only preparation?
Sage 100|Company code and accounts payable 1099 totals|Which company was active when the reporting task launched?
Sage 300|Database identifier, reporting currency and vendor tax summary|Did a local customization translate amounts or concatenate companies?

# Read the last two bytes first

Publication 1220 assigns positions 749 and 750 to blanks or the carriage return and line feed pair. Both representations can occupy exactly 750 bytes. A line reader that removes the pair may report only 748 characters. Padding every such line to 750 and then writing another newline produces a different physical file. Repeated over a thousand records, two extra bytes per record put the last issuer well away from its expected position.

~~~Expected tail in hexadecimal
20 20    two reserved spaces
0D 0A    CR and LF within the record
20 20 0D 0A    investigate an extra separator

Measure a copy before opening it in a spreadsheet. For contiguous records, byte offsets zero, 750 and 1500 should each start a recognizable record. If the first boundary lands on a newline and the next record begins at 752, check whether the export utility added line endings after padding. If the distance varies, investigate text conversion or a wrapped report. Never trim all trailing spaces globally because reserved fields can carry structural meaning.

Ask for a fresh binary-preserving export when possible. Once boundaries are stable, reconcile the number of B records against each issuer trailer and compare compensation and withholding independently with the Sage totals. A successful parse alone says nothing about whether the operator chose the correct company.

# What would skipping a service fee actually save?

Consider a hypothetical quote of $2 per return for 120 forms. That is $240 before extras. With a $49 Standard license and three additional hours of staff work at $40 per hour, the first run costs $169 before distribution. The apparent saving is $71. If printing and postage add $1 per recipient on the local route and are included in the quote, the local total rises to $289. The service now costs $49 less.

Replace those example inputs with the incremental charge on your own renewal. An included filing allowance can make the marginal fee zero. Include state submissions, recipient copies, rejected records and who answers delivery questions. A converter cannot replace those services or create an IRIS account.

# Choose one transmission owner

If you keep Aatrix for filing, mark the local export as reconciliation only. If you switch to IRIS, confirm that nobody has queued the same returns with the service. Preserve the original export, a record of any approved transformation and the final portal acknowledgments together under the payer’s retention policy.
"""),
    Guide(
        "/1099/dynamics-gp-netsuite-fire-to-iris-export/", "practice",
        "Dynamics GP and NetSuite 1099 FIRE exports to IRIS",
        "Map legacy B-record amounts, reconcile subsidiaries and design a Practice CLI batch for multiple payers without mixing their returns.",
        [FIRE, NEC, ("NetSuite vendor payment eligibility", "https://docs.oracle.com/en/cloud/saas/netsuite-quickstart/help/article_2026082421.html")],
        """
# Identify the reporting entity before choosing a parser

In Dynamics GP, start with the company database selected during the payables close. Capture the vendor’s annual 1099 detail by tax type and box alongside the output from the reporting add-on. A vendor card shows current settings. Historical transactions may have been posted before a category changed. Investigate discrepancies in the period detail before relying on the card to explain a year’s worth of distributions.

In NetSuite, save the subsidiary filter with the report and review vendor eligibility and payment inclusion separately. A consolidated saved search can repeat a transaction across expense lines or omit payments filtered by a custom field. Compare a single payment with its source transaction, particularly when the vendor serves several subsidiaries. Verify the reporting currency with finance before aggregating anything.

Neither product name guarantees a legacy transmitter export. A comma-separated saved search belongs in a field mapping exercise. Use the following offsets only for an actual Publication 1220 text stream produced by your ERP integration.

# Decode an amount without guessing its box

Read the A record immediately preceding a payee group. The return type and amount codes determine the meaning of its B records. Each payment field occupies twelve positions with implied cents. Positions in the specification start at one. A language that indexes bytes from zero needs a different start value and an exclusive end.

B positions|Python byte slice|Meaning in the legacy layout
6|row[5:6]|Correction indicator to review before export
11|row[10:11]|Identifier type
12–20|row[11:20]|Recipient identifier, kept as text
55–66|row[54:66]|Amount code 1, legacy NEC compensation
67–78|row[66:78]|Amount code 2, interpret by return type
91–102|row[90:102]|Amount code 4, NEC federal withholding

For example, 000000245075 represents $2,450.75. An implementation that treats it as dollars overstates compensation a hundredfold. Sum the integer cents first and format once at output. Check the current target template separately because a legacy payment code does not establish the current printed box label or CSV column order.

# Organize a recursive Practice run

The $149 Practice edition includes recursive CLI processing for a firm. Use the installed version’s help to check the required arguments before automation. Keep generated output outside the input tree so a rerun cannot ingest last night’s results. A useful staging layout uses opaque company references instead of tax identifiers in folder names.

~~~vergedocs-1099 batch --help
incoming/2026/GP-01/original.txt
incoming/2026/NS-02/original.txt
review/2026/run-01/

Run a pilot containing two issuers that share a vendor. Confirm the recipient appears under each correct payer with the appropriate amount. Deduplicating by vendor number across companies would silently erase a legitimate return. Conversely, two exports of the same company with different timestamps can duplicate every payment. Compare source fingerprints and payer totals before accepting the run.

# Close the batch by exception

Build a manifest with source reference, issuer, form family, original count, correction count, compensation and withholding. Reconcile each issuer with its C control record before checking the file trailer. A surplus in one subsidiary can cancel a shortfall in another when only consolidated totals are reviewed.

Keep corrected payees separate from the original CSV queue. Assign a reviewer to every imbalance and record which version of the export superseded the previous one. At filing time, connect each accepted receipt to the exact manifest entry so a single rejected subsidiary can be resolved without resending the entire firm’s work.
"""),
    Guide(
        "/1099/2026-1099-nec-2000-threshold-iris-tcc-checklist/", "tax",
        "2026 1099-NEC $2,000 threshold and IRIS TCC checklist",
        "Apply the OBBBA service payment threshold to tax year 2026, check exceptions and plan for the February 1, 2027 filing deadline.",
        [NEC, TRANSITION, PORTAL, ("IRS information return filing requirements", "https://www.irs.gov/businesses/small-businesses-self-employed/am-i-required-to-file-a-form-1099-or-other-information-return")],
        """
# Which payments count toward $2,000?

For a calendar-year business preparing 2026 information returns, the One Big Beautiful Bill Act (OBBBA) raised the general federal reporting threshold for qualifying nonemployee service payments from $600 to $2,000. Exactly $2,000 qualifies. Apply the test to the total reportable payments from the payer to the payee for the year. A separate invoice number, department or project does not restart the count.

Start with paid transactions. Verify that the work was performed by a nonemployee in the course of your trade or business and that the recipient is subject to reporting. Personal expenditures belong outside that calculation. Review corporate exceptions carefully, particularly legal services. Fees for an attorney’s work and gross proceeds paid to an attorney can follow different reporting rules and use different forms.

Calendar-year example|Qualifying total|Federal NEC review
Four checks of $500 for consulting|$2,000|Meets the threshold exactly
Two service payments of $950|$1,900|Below the ordinary test, check exceptions
$1,500 by check plus $800 by credit card covered by section 6050W|$1,500|Exclude the covered card amount from this calculation
$900 with federal backup withholding|$900|Report withholding regardless of the ordinary dollar test

# Update the report before filtering vendors

Run an unfiltered vendor report alongside the year-end filing extract. Group duplicate vendor records for the same taxpayer under the same payer after verifying the identity. Two internal accounts with $1,200 each can represent one reportable $2,400 relationship. Document any exclusions so another preparer can reconstruct the calculation without relying on the filter settings of the previous year.

The December 2026 instructions place nonemployee compensation in box 1a. Compare the current template with any older export that simply says box 1. Review additional fields against the new instructions before submission. Never discard a row solely because an older converter uses different labels. Likewise, do not apply the service threshold across interest, dividends, royalties or state returns. Check the applicable year again for 2027 payments because inflation adjustments can change the amount.

# Check access independently of the dollar test

A FIRE Transmitter Control Code does not transfer to IRIS. Ask the person responsible for filing to sign in under the correct organization and confirm an active IRIS Taxpayer Portal TCC. Check the role for your actual operation, including whether you transmit for other businesses. Application-to-application software uses a different channel. A desktop CSV license supplies neither credential.

Allow up to 45 calendar days for application processing. Counting back from February 1 puts December 18 at the edge of that window, leaving no room for a missing signature or a delayed identity check. Start earlier when possible. Confirm all required people have completed their steps and keep a record of the application status. If approval is uncertain, arrange an authorized transmitter early enough to review data and deliver recipient copies.

# Put two deadlines on the close calendar

January 31, 2027 falls on Sunday. For ordinary 2026 Form 1099-NEC returns, plan to file with the IRS and furnish recipient statements by Monday, February 1. Assign separate owners for those tasks. An accepted electronic return alone does not deliver the payee’s copy.

Count required information returns across applicable form types for the separate ten-return electronic filing rule. Reconcile your final population, confirm state requirements and preserve evidence of filing and furnishing. Escalate uncertain classifications to your tax adviser before locking the final export.
"""),
    Guide(
        "/errors/irs-iris-zip-code-5-9-12-digits-excel/", "tax",
        "Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits",
        "Fix the IRIS ZIP code error by comparing the original address, Excel’s stored value and the actual CSV bytes before you upload again.",
        [PORTAL, ("USPS ZIP Code lookup", "https://tools.usps.com/zip-code-lookup.htm"),
         ("IRIS header troubleshooting", "/errors/irs-iris-csv-column-mismatch/")],
        """
# Locate the character that disappeared

When IRIS reports “Recipient ZIP/Postal Code must be exactly 5, 9 or 12 digits”, find the affected recipient in the exported file using a local text editor. Compare that field with the mailing address on file. Avoid opening the CSV by double-clicking it in Excel. Automatic number detection can repeat the very conversion you are investigating, even if the original file was fine.

For example, the Boston ZIP code 02108 looks like the integer 2108 to a spreadsheet. An Excel custom format can display five places while the stored number still has four digits. Different export paths may preserve the display or the underlying value. Inspect what actually went into the upload. These hexadecimal examples show only the field contents, excluding surrounding quotes and commas.

Visible field|UTF-8 bytes in hex|Interpretation
02108|30 32 31 30 38|Five ordinary digits
2108|32 31 30 38|Missing the first byte
02108 followed by a space|30 32 31 30 38 20|Extra ASCII whitespace
02108 followed by a nonbreaking space|30 32 31 30 38 C2 A0|Invisible character from copied text
02108-1234|30 32 31 30 38 2D 31 32 33 34|Separator remains in a digits-only field

# Find other rows at risk

Check Northeast addresses first. Massachusetts, Connecticut, Rhode Island, Vermont, New Hampshire, Maine and New Jersey all have leading-zero ZIP codes. New York also has exceptions such as 00501. Outside the Northeast, Puerto Rico and the US Virgin Islands are worth checking. Treat that list as a search aid. The verified mailing address determines the value to restore.

A ZIP+4 entry can suffer two transformations in one pass. Removing the hyphen from 02108-1234 produces nine digits. Converting the result to a number leaves eight. Confirm the complete extension before restoring it. Do not invent a four-digit suffix, extend an ordinary ZIP to twelve places or blindly pad every short field. A truncated export may have lost digits at the end instead.

# Rebuild the address column as text

Work from a clean copy of the address data. In Excel, import through Data and From Text/CSV. Choose Transform Data and review the applied steps. Remove automatic numeric conversion for postal codes before assigning the Text type. Converting an already shortened integer to text preserves the damage. Restore missing values from the verified source and keep the field as text through the final export.

If the visible address is correct but the debugger points to an unexpected value, inspect the preceding columns with a CSV-aware reader. An unquoted comma in a company name can push the state into the ZIP position. Compare the parsed width with the header and check whether the payer and recipient address groups have been reversed. Review foreign addresses against the template’s country and postal field instructions separately.

# Confirm the repair without exposing recipients

Export a fresh copy and inspect it before reopening any spreadsheet. Compare the number of records, the distribution of field lengths and the list of changed rows. Confirm that only intended address fields changed. Unexpected differences in taxpayer numbers or payment amounts are grounds to restart from the original export.

Use the local validator for the full file. If support needs an example, reproduce the issue with a fabricated row and the same byte sequence. Keep actual names, tax numbers and addresses inside the approved filing environment.
"""),
    Guide(
        "/errors/irs-iris-file-must-be-csv-format-xlsx-bom/", "tax",
        "IRIS error “File uploaded must be in CSV format”",
        "Distinguish a renamed XLSX workbook from UTF-16 text, a UTF-8 BOM or a delimiter problem using four bytes from the rejected file.",
        [PORTAL, ("Check ZIP and postal fields", "/errors/irs-iris-zip-code-5-9-12-digits-excel/")],
        r"""
# Read the container before editing the data

“File uploaded must be in CSV format” can appear before you get any useful row numbers. First enable file extensions in your file manager. A workbook saved as returns.csv.xlsx may display as returns.csv. Changing its name leaves the workbook structure intact. Keep the original spreadsheet for editing and create a separate export for the portal.

This local Python check prints only the first four bytes in hexadecimal. Run it in the directory containing a working copy named returns.csv. It opens the file in binary mode so the operating system cannot translate line endings or remove an encoding marker before inspection.

~~~from pathlib import Path
with Path("returns.csv").open("rb") as source:
    print(source.read(4).hex(" "))

Opening bytes|Likely explanation|What to try
50 4b 03 04|PK\x03\x04 ZIP signature, common for XLSX|Open the source workbook and export the correct sheet
d0 cf 11 e0|Compound binary container, possibly older XLS|Identify the source application first
ff fe or fe ff|Possible UTF-16 byte order mark|Confirm the encoding and check for tabs
ef bb bf|UTF-8 with a byte order mark|Compare the first parsed header with the template
Ordinary letters|Possible plain text|Inspect delimiters, quotes and the complete first record

# Choose the right export path

For an Excel workbook, select the worksheet containing exactly the form template and its data. Save a copy using the comma-delimited UTF-8 CSV option. Excel may warn that only one worksheet will be saved. Check the worksheet name against the form family before accepting. A cover sheet with instructions can produce perfectly valid text that contains no usable returns.

For a UTF-16 export, inspect the separator before transcoding. Some spreadsheet programs use tabs in their Unicode Text format. A tab is hexadecimal 09 and a comma is 2C. Changing the encoding alone preserves the tabs. Import using the source delimiter and export with a CSV writer that quotes embedded commas and doubles embedded quotation marks. A global replacement can damage addresses and quoted descriptions.

# Is a BOM always wrong?

A UTF-8 byte order mark is a signature at the beginning of a text stream. Many readers consume it transparently. Others expose it as an invisible character attached to the first column label. Its presence alone does not prove the reason for an IRIS rejection. If only the first heading differs, compare a clean copy saved as UTF-8 without a BOM against the current portal download. Never delete the first three bytes of an unmarked file.

Check regional settings as well. An export that uses semicolons to separate fields and commas for decimal fractions may look normal on the workstation that produced it. A comma-based parser will read a different number of columns. Use the formatting guidelines for that specific tax year and form when selecting the decimal representation.

# Test one change at a time

Open both the fresh template and the repaired export with the same CSV reader. Compare the complete ordered headings, including empty trailing fields. Count logical records instead of physical lines because quoted fields can span lines. Remove report footers and ensure there is no second header midway through a merged file.

Validate locally and compare the payee count and withholding totals with your source workbook. If the next message names a particular column, record that change in the filing log. A field-level error calls for a targeted data check. Repeatedly changing encodings after the file parses can introduce new problems.
"""),
    Guide(
        "/errors/irs-iris-correction-csv-g-c-rejected/", "tax",
        "IRIS correction CSV rejected? Trace FIRE G/C records and URIDs",
        "Separate legacy correction indicators from original returns, identify the accepted record and choose the right IRIS correction or replacement path.",
        [FIRE, PORTAL, ("IRS Publication 5718 · IRIS A2A", "https://www.irs.gov/pub/irs-pdf/p5718.pdf")],
        """
# Determine whether the IRS accepted anything

Find the acknowledgment for the exact payer, year, form and recipient before changing a row. A format error during upload means the file needs repair. A saved draft can be edited before submission. A rejected transmission needs the applicable replacement procedure. An accepted return with an incorrect dollar amount requires correction against the accepted history. Treat pending status as a reason to wait for the result.

A frequent migration problem starts when an accounting system exports both current originals and historical adjustments. In a FIRE payee B record, position six can carry G or C. G can describe a single correction or the first part of a two-transaction change. C can identify the second part. The C record that totals an issuer group is a different structure entirely. Its letter appears in position one.

# Why the original CSV route fails

An original portal template has no mechanism for interpreting a pair of FIRE transaction markers as instructions to reverse a prior filing. Removing the marker converts the row into an apparent new original. For a payment corrected from $7,200 to $7,020, sending another original could leave both amounts on record. Keep the marked rows in a separate review queue and retain their relationship to the original file.

For portal submissions, open the submitted forms history and locate Correct/Replace. Follow the current Publication 5717 correction table. Most changes use one step. A wrong form type can require two. Save the new acknowledgment alongside the previous receipt and arrange a corrected recipient statement when required.

For application-to-application filing, retain the Unique Record Identifier (URID) returned through IRIS and use the correction process supported by the transmitting software. A transmission receipt can cover several recipients and cannot simply stand in for a record identifier. A historical FIRE filing may have no IRIS identifier at all. Consult the use-in-lieu provisions in Publication 5718 and your transmitter before attempting that case. Never manufacture a URID from the old sequence number.

# Review ten state exceptions separately

These are the ten jurisdictions flagged for separate review by the converter’s non-CF/SF checklist. The February 2026 portal guide removed Missouri from its participating table. Confirm the filing season, channel and form with each agency before acting. Absence from Combined Federal/State Filing does not automatically create a direct filing obligation.

State|Evidence to bring to the state review
Iowa|Iowa withholding amount and annual reconciliation
Illinois|Form type and any state withholding change
Kentucky|Withholding account and amended wage or payment totals
Missouri|Current participation notice and original state receipt
New York|Payment category and New York reporting basis
Oregon|Prior iWire submission and affected payer
Utah|State account identifier and reconciliation period
Virginia|Recipient statement and Virginia withholding difference
Vermont|Prior income total allocated to Vermont
West Virginia|Original filing channel and corrected state amount

# Close the exception without duplicating it

Assign each adjustment a reference that links the original amount, revised amount, reason, federal status and applicable state outcomes. Keep state-only changes out of the federal correction queue when federal data remains unchanged. If a service filed the original, ask it to identify the accepted record before anyone submits through another account.

Finally reconcile the corrected total as the original amount plus the net change. In the example above the change is negative $180. Check the updated recipient copy against $7,020 and preserve the evidence that the correction reached its final status.
"""),
    Guide(
        "/compare/vergedocs-1099-vs-yearli-track1099-tax1099-sovos/", "tax",
        "Yearli vs Track1099 vs Tax1099 vs Sovos vs offline IRIS",
        "Compare first-year 1099 costs at 25, 100, 250 and 1,000 forms. Include staff time, recipient delivery and the work left after conversion.",
        [("Avalara Track1099 federal tiers", "https://www.avalara.com/us/en/products/1099/pricing.html"),
         ("Yearli plan inclusions", "https://yearli.com/plans-pricing"),
         ("Tax1099 volume pricing", "https://www.tax1099.com/tax-1099-efile-pricing"),
         ("Sovos direct state reporting", "https://sovos.com/content-library/trr/direct-state-reporting-map/"), PORTAL],
        """
# Which part of filing are you buying?

VergeDocs converts supported legacy FIRE files locally. You supply the IRIS access, submit the returns and handle recipient statements. A hosted provider can take on transmission and distribution. If your organization has no active portal TCC and little time before the deadline, confirm whether a provider can transmit under its own credentials and complete onboarding in time. A low conversion price cannot solve an authorization delay.

Start by counting forms across the account and asking how a provider groups payers for volume pricing. A firm with ten clients filing 25 forms each might qualify for a single 250-form schedule or face ten minimum charges. Check how corrected forms, mailed copies and state submissions are counted before comparing totals.

# First-year cost model for one payer

The example uses the published Avalara federal schedule linked below. Apply $3.10 to the first 15 forms, $2.30 to the next 150, $1.30 to the next 335 and $0.63 thereafter. Electronic delivery is included in that schedule. Confirm current rates when ordering. The local columns include a one-time $49 Standard or $149 Practice license. Budget one hour of local preparation plus fifteen minutes per group of up to 100 returns, at $40 per hour. Allow the hosted operator thirty minutes at the same wage.

Forms|Standard with labor|Practice with labor|Track1099 filing fee|Track1099 with labor
25|$99|$199|$69.50|$89.50
100|$99|$199|$242.00|$262.00
250|$119|$219|$502.00|$522.00
1,000|$189|$289|$1,142.00|$1,162.00

These are planning totals for federal preparation and submission only. They assume a clean export and exclude tax, postage, state charges, onboarding, exception handling and any additional local distribution work. For 250 forms the local labor allowance is 105 minutes. At that volume the hosted fee is $46.50 plus $345 plus $110.50. Applying the lowest tier to every form would understate the invoice.

# Normalize the other quotes

Yearli bundles federal filing, applicable state reporting and recipient print and mail in its plan comparison. Ask for the annual plan charge and the incremental filing price for your actual mix. If you need 250 mailed statements and your internal print room charges $1.25 each, add $312.50 to the local column before comparing with an inclusive quote.

Tax1099 uses submission volume in its pricing. Request the federal amount for your form family and separate prices for state routing, delivery and any validation services. Confirm whether your account’s earlier submissions affect the next order. Use the quoted subtotal plus operator time to replace the hosted column.

For Sovos, bring a list of state obligations and ask for a proposal covering implementation, recurring service, direct reporting and corrections. A centralized compliance team may value managed state workflows more than the difference in federal transmission fees. An unquoted service belongs in the budget as an open item.

# Decide who owns delivery failures

Run one representative payer through a dry review. Time the work required to handle an invalid address, a recipient who needs paper and a rejected state record. Include the cost of obtaining appropriate consent for electronic furnishing. A small office with few forms can spend more on that work than on filing.

Choose Standard for a single operator with a clean source and an established filing process. Price Practice when recursive batches and five seats save staff time. Choose a hosted service when the written offer covers the tasks your team cannot reliably finish by filing week.
"""),
    Guide(
        "/compare/vergedocs-scan-relay-vs-microsoft-hve/", "scan",
        "Scan Relay vs Microsoft HVE for copier email",
        "Compare Microsoft High Volume Email’s 10 MB message cap and internal delivery with Graph uploads, external recipients and local relay costs.",
        [("Microsoft HVE limits and billing", "https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/high-volume-mails-m365"), GRAPH, SMTP],
        """
# Start with the delivery address

A warehouse scanner sending small dispatch slips to an internal queue is a good candidate for Microsoft High Volume Email (HVE). A reception desk sending signed agreements to customers has a different requirement. The generally available HVE service supports internal delivery. If a single copier job needs to reach an external address, plan a route that permits that destination and complies with your outbound mail policy.

Check the final destination behind each address book entry. A familiar display name may represent an external contact. An internal distribution list can expand into many recipients, changing both the delivery outcome and the cost estimate. Test representative groups with a harmless sample document before deciding to switch an entire site.

Decision|Microsoft HVE|VergeDocs Scan Relay
First connection|Compatible device to smtp.hve.mx.microsoft on port 587|Approved copier to a local SMTP listener
Cloud submission|HVE account using supported SMTP authentication|Microsoft Graph with application OAuth
Recipient reach|Internal only|Internal and external subject to Exchange rules
Size boundary|10 MB for the whole message|Graph upload sessions support attachments up to 150 MB
Billing basis|Azure-linked pay-as-you-go policy|Single Site starts at $99 once, plus hosting and Microsoft services
Operations|Manage HVE accounts and billing|Maintain the local host, app identity and mailbox scope

# Measure the encoded message

A scanner’s display usually reports the PDF size. SMTP sends a message containing encoded data, headers, separators and possibly several attachments. Base64 converts each three bytes to four characters before line wrapping. An 8 MB binary PDF therefore needs roughly 10.7 MB just for encoded content. That already exceeds the HVE message limit. A 6 MB scan leaves more room but additional pages or a second file can use it quickly.

Collect size statistics for ordinary jobs and the largest recurring packet. Include color pages, which often compress differently from black text. Try a lower resolution only after someone checks small print, signatures and barcodes. If the business needs the original image quality, choose an approved large-document workflow.

Graph’s attachment ceiling describes an upload operation. Exchange mailbox limits, transport policies and the receiving system can each impose a smaller ceiling. Large attachment handling also uses a draft and an upload session. Confirm that the app has the necessary scoped draft permissions before relying on this path. A successful small scan exercises only part of the configuration.

# Estimate recurring cost by recipient

At Microsoft’s listed rate of $0.000042 per expanded delivered recipient, 20,000 monthly scans reaching three internal recipients each amount to 60,000 deliveries or $2.52 per month. Verify the current regional rate and billing policy in your tenant. At that volume HVE can be inexpensive for compatible equipment. Compare it with the cost of operating a Windows host, maintaining its availability and reviewing application permissions as well as the relay license.

# Pilot the failure cases

The December 2026 SMTP AUTH Basic Authentication default change is a reason to inventory existing devices. It does not establish whether a particular model supports the connection required by HVE. Check firmware capabilities and authentication settings separately.

Test an ordinary internal scan, the largest regular job and an authorized external delivery where supported. Record the job identifier and final mailbox outcome for each. Decide who monitors the queue when a device says sent but a later delivery fails. A mixed fleet may need HVE for routine internal jobs and a separate Graph route for customer correspondence.
"""),
    Guide(
        "/errors/m365-451-5-7-3-starttls-tls12-copier/", "scan",
        "451 5.7.3 STARTTLS is required on a Microsoft 365 copier",
        "Read the last successful SMTP step, distinguish old TLS firmware from a certificate failure and check the device’s Microsoft 365 submission settings.",
        [("Microsoft multifunction device setup", "https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365"),
         ("Microsoft STARTTLS error reference", "https://learn.microsoft.com/en-us/exchange/troubleshoot/email-delivery/send-receive-emails-socketerror"), SMTP],
        """
# Find where the copier stopped

A panel showing “451 5.7.3 STARTTLS is required” points to the transport stage of the conversation. Another version reads “451 5.7.3 Must issue a STARTTLS command first”. Before changing the mailbox, compare the device job history with the mail administrator’s connection log. Record the time zone, model, firmware build and configured destination. Keep credentials and document contents out of the ticket.

For Microsoft 365 authenticated client submission, check smtp.office365.com, port 587 and explicit STARTTLS. The client first speaks SMTP and then asks to upgrade the connection. A device setting labeled SSL may instead start an encrypted connection immediately. Look for the vendor’s definition of the option. An implicit TLS profile on port 465 is a different configuration.

# Compare two illustrative traces

When the job log contains only a numeric vendor error, capture a fresh timestamp from a single test and ask the mail administrator whether the connection reached the expected endpoint. Some copiers use a separate outgoing profile for the address book test and the scan workflow. Compare the active profile on each screen before concluding that an intermittent fault exists.

The first example shows a device trying to start a message before encryption. The second reaches the upgrade but cannot agree on a supported protocol. The last two lines are diagnostic summaries a device might record locally. A failed TLS negotiation may close the socket without producing any subsequent SMTP reply.

~~~S  250-STARTTLS
C  MAIL FROM:<scanner@example.invalid>
S  451 5.7.3 Must issue a STARTTLS command first

~~~C  EHLO copier.example.invalid
S  250-STARTTLS
C  STARTTLS
S  220 Ready to start TLS
Device  Client offers TLS 1.0 or 1.1 only
Device  Handshake failed before authentication

If the client offers TLS 1.2 but the log reports no shared cipher, check the supported cipher suites for that exact firmware release with the manufacturer. A protocol version checkbox alone cannot establish compatibility. If a certificate validation error appears instead, verify the copier clock, configured host name and trusted root updates. Keep certificate verification enabled.

# Classify the firmware cutoff

Use the release notes for the exact controller and region. Two printers sold under the same family name can have different network boards. Record the first supported release in the fleet inventory after the vendor confirms it. A manufacturing year alone cannot establish the cutoff.

Documented SMTP capability|Decision for direct submission|Maintenance action
Only SSL or TLS 1.0 and 1.1|Below the TLS 1.2 minimum|Check for a supported upgrade or isolate behind an approved relay
TLS 1.2 for web administration only|SMTP support still unknown|Verify the outgoing mail module separately
SMTP STARTTLS with TLS 1.2 but old trust store|Review the certificate failure|Install approved trust and firmware updates
Modern TLS with password-only SMTP|Encryption may succeed|Plan an OAuth-capable submission route
Modern TLS and supported OAuth|Candidate for direct use|Validate mailbox policy and a test job

# Retest in the right order

Keep the device’s configuration export in the maintenance record. Note the old server name, port, encryption mode and active firmware revision without recording passwords. If a vendor update is necessary, check whether it resets address book entries or certificate settings. Pick a quiet maintenance window and agree on a fallback scan destination with the department.

After an approved configuration change, send a single blank page to an internal test mailbox. Confirm the upgrade succeeds, the device issues its second greeting and the submission advances to authentication. A subsequent 535 response is a separate identity or policy issue. Microsoft’s scheduled end-of-December 2026 default change for Basic Authentication can affect that stage even when the handshake succeeds.

When the controller cannot be updated, review the local relay option with IT. Restrict access to approved devices on the managed network, document how the LAN connection is protected and verify the cloud connection uses modern authentication. Test a printer restart and a host restart before restoring queued jobs. Review duplicates first because a temporary 451 can trigger automatic retries.
"""),
    Guide(
        "/guides/exchange-online-application-rbac-copier-mail-send/", "scan",
        "Exchange Online Application RBAC for copier Mail.Send",
        "Move a scan relay from legacy Application Access Policies to mailbox-scoped Exchange roles without tenant-wide Graph Mail.Send consent.",
        [RBAC, ("Legacy Application Access Policies", "https://learn.microsoft.com/en-us/exchange/permissions-exo/application-access-policies"), GRAPH],
        """
# Define which mailbox the application may use

A copier relay that submits through Microsoft Graph needs a sending identity. For a site with one shared scanner mailbox, grant the application access to that mailbox through Exchange Online RBAC for Applications. Microsoft treats Application Access Policies as a legacy feature. For a new deployment, assign the Exchange application role directly to a restricted resource scope.

Separate two decisions during review. The resource scope determines which mailbox the app may act as. It does not limit the destinations to which that mailbox can send. Use the organization’s mail flow controls for recipient restrictions and review those controls with whoever owns the scanned material.

# Identify the enterprise application

Use a dedicated application for the pilot. In Microsoft Entra, collect the application client ID and the object ID of the service principal from Enterprise applications. The object ID shown on the app registration refers to a different object. Confirm that both values belong to the intended tenant before opening an authorized Exchange Online PowerShell session.

The example assumes an existing scanner mailbox. Replace the example addresses with your designated sender and a separate control mailbox. Run the creation steps once. If the service principal already exists in Exchange, verify its identifiers and reuse it. Select a unique scope name when managing several locations.

~~~Connect-ExchangeOnline
$appId = [guid](Read-Host 'Application client ID')
$spId = [guid](Read-Host 'Enterprise application object ID')
New-ServicePrincipal -AppId $appId -ObjectId $spId -DisplayName 'Copier relay'
$filter = "PrimarySmtpAddress -eq 'scanner@example.com'"
Get-Recipient -Filter $filter

# Check membership before assigning the role

Stop if the preview returns zero recipients or anything besides the intended mailbox. Investigate address changes, directory synchronization and the selected tenant first. Have the mailbox owner confirm the result. Then create the management scope and assign only the sending role for a simple direct send workflow.

~~~New-ManagementScope -Name 'Copier sender' -RecipientRestrictionFilter $filter
New-ManagementRoleAssignment -Name 'Copier send' -Role 'Application Mail.Send' -App $spId -CustomResourceScope 'Copier sender'
Test-ServicePrincipalAuthorization -Identity $spId -Resource scanner@example.com
Test-ServicePrincipalAuthorization -Identity $spId -Resource control@example.com

Review the InScope result for the specific role in both outputs. The scanner should qualify and the control mailbox should fall outside the scope. Allow time for authorization caches to refresh before drawing conclusions from an application test.

Operation|Scoped role to review|Acceptance evidence
Direct Graph sendMail|Application Mail.Send|Approved sender delivers a small test
Create a draft for a large upload|Application Mail.ReadWrite|Draft operation works only in the designated mailbox
Send the completed draft|Application Mail.Send|Message arrives and the draft leaves the queue

# Avoid an overlapping grant

Exchange role assignments and Microsoft Entra application permissions are additive. A broad Graph grant can continue to authorize other mailboxes even when the Exchange scope test looks perfect. The test cmdlet evaluates Exchange authorization. Review Entra grants separately. For this scoped design, do not grant tenant-wide Graph mail permissions. Evaluate the additional read and write access needed for draft uploads before enabling large attachments.

For a migration, inventory every workload sharing the old identity. Pilot the dedicated scoped application while the old policy still protects the existing deployment. Switch the relay only after the approved sender works and the control case is denied. Coordinate retirement of obsolete broad grants before removing the corresponding legacy restriction. Removing a policy while its broad grant remains can widen access.

Record the role assignment names, scope filter, mailbox owner and review date. Repeat the membership checks after a mailbox rename or site consolidation. A changed primary address can leave the service with no eligible sender even though the application itself continues to authenticate.
"""),
    Guide(
        "/compare/vergedocs-publisher-rescue-vs-markzware-pubbridge-libreoffice/", "pub",
        "Publisher Rescue vs OmniMarkz vs PubBridge vs LibreOffice",
        "Choose a .pub converter by the result you need after Publisher’s October 2026 retirement, from editable IDML to bulk PDF and searchable text.",
        [PUBLISHER, BRIDGE, ("Markzware Publisher to IDML", "https://markzware.com/company/convert-microsoft-publisher-to-idml-online-offline-markzportal-omnimarkz-convert-ms-pub-files/"),
         ("LibreOffice import filters", "https://help.libreoffice.org/latest/en-US/text/shared/guide/convertfilters.html")],
        """
# What should survive conversion?

A designer updating a monthly magazine needs movable frames and linked stories. A records team wants a legible copy of every approved issue and a list of missing files. An editor rewriting policy may only need paragraphs in reading order. These three assignments produce different winners even when everyone starts with the same Publisher document.

Microsoft Publisher retired in October 2026. Before buying a replacement, choose an acceptance test that reflects what the next person will actually do. Ask the designer to extend an article by three lines, the records reviewer to locate a specific issue and the editor to change a heading across the document.

Tool|Platform and route|Useful output|Batch and review considerations
VergeDocs Publisher Rescue|Local browser or Windows desktop|CSV inventory and recovered text, plus desktop PDF, DOCX and PPTX workflows|Folder audit and exception review, desktop rendering uses LibreOffice
Markzware OmniMarkz|Commercial desktop conversion, check Mac and Windows edition support|IDML for a layout editor|Check automation features for the purchased edition and inspect page geometry
PubBridge|Free open-source desktop tool for Mac and Windows|Editable IDML interchange|Supports batch work, plan separate inventory and visual review
LibreOffice Draw|Free desktop suite on Mac, Windows and Linux|Imported drawing, ODG working copy or exported PDF|Manual inspection or scripted conversion, build your own exception log

# When the design is the deliverable

Try PubBridge first if the team already has an IDML-capable editor such as InDesign or Affinity Publisher. Open the converted file in the destination application and save a native working copy. Confirm that story threads, image crops and master elements behave as expected. A successful IDML import does not establish that every text frame remains connected.

Evaluate OmniMarkz if the studio handles several publishing formats or wants a commercial conversion workflow. Confirm the exact product edition accepts your sample Publisher version before committing. Compare the labor required to fix the same difficult spread through both IDML routes. A paid license may be economical when it eliminates repeated manual reconstruction.

# When the archive is the deliverable

For a handful of files, open a duplicate in LibreOffice Draw and inspect each page before exporting to PDF. Draw is also a useful early test for desktop Publisher Rescue because both can depend on the same underlying import technology. A missing graphic in Draw may also be missing from the automated output. Budget for the audit and batch workflow on its own merits.

Publisher Rescue makes sense when a migration owner needs a folder inventory, a list of files that require attention and Office-oriented deliverables. Its browser engine recovers text locally. For a visual copy use the Windows desktop rendering path and compare it with a trusted proof. Choose a layout converter if the next step is professional page design.

# Score a pilot before processing the archive

Select a two-sided flyer, a folded brochure, an image-heavy newsletter and a long document with linked columns. Include an older file and a recent issue. Give each output a score for page count, missing text, image placement, font substitution and minutes of repair. Keep failed imports in the denominator.

If three of twelve samples require twenty minutes each, the observed repair burden is five minutes per source file. Applied provisionally to 600 similar publications, that means fifty hours of review work. Repeat the estimate by document family before setting a production schedule. Keep originals and approved proofs together even after the new files pass inspection.
"""),
    Guide(
        "/guides/convert-microsoft-publisher-pub-to-canva-affinity-word/", "pub",
        "Convert Microsoft Publisher .pub to Canva, Affinity or Word",
        "Pick PDF, IDML, DOCX or PPTX for the next editor. Check which Publisher elements remain editable and which need rebuilding.",
        [PUBLISHER, ("Canva PDF import", "https://www.canva.com/help/import-and-edit-pdfs-canva/"), BRIDGE,
         ("Affinity Resource Manager", "https://affinity.help/publisher/en-US.lproj/pages/Advanced/resourceManager.html")],
        """
# Choose the file that will become the master

A newsletter may need a PDF for today’s print run and a reusable template for next month. Make both deliverables explicit. After Microsoft Publisher’s October 2026 retirement, the first person to recover the document often chooses its future format by accident. Name the future editor and find out which application they can maintain before converting a whole folder.

Keep a reference image or approved PDF of the original. If you have only the .pub file, make a visual proof from a copy with a supported desktop importer and ask the publication owner to check it. The browser recovery PDF contains extracted text. Use that for editorial review when the original arrangement is unimportant.

Destination|Starting file|First editing test
Canva|Reviewed visual PDF|Change the date and replace the cover image
Affinity Publisher|IDML from a compatible converter|Extend a story across linked frames
Microsoft Word|DOCX with recovered text|Increase body type and regenerate pagination
PowerPoint or Google Slides|PPTX|Replace a title and check slide boundaries
Print archive|Approved fixed-layout PDF|Print at actual size and check folds

# Move a flyer into Canva

Start with a single-page visual PDF. Confirm that your organization permits uploading the material to Canva, especially if the document contains membership information or unpublished photographs. Import the PDF as a design and compare its physical dimensions with the source. Select the title and see whether the whole sentence behaves as one editable block or several individual fragments.

Rebuild recurring fields such as dates, prices and locations as native text boxes. Replace low-resolution graphics with approved originals when available. Lock background elements after checking the crop. Export a fresh PDF and compare the edges, line breaks and printable margins. For a standing template, duplicate the design and make next month’s changes before approving it.

# Move a publication into Affinity

Use an IDML converter such as PubBridge for an editable layout experiment. Open the interchange file in Affinity Publisher and save a new native document. Check spread orientation, page size and facing pages first. A mirrored inside margin is easy to overlook on screen and expensive to discover after binding.

Inspect linked resources and missing fonts. Restore images from the original asset directory where permitted. Add a paragraph near the beginning of a long story and watch where the overflow goes. Reconnect frames or rebuild paragraph styles if the imported text cannot flow through the layout. A PDF can serve as a tracing reference for a difficult spread.

# Turn a handbook into Word or a presentation

For Word, recover a DOCX and rebuild hierarchy using heading styles. Compare the end of each column with the start of the next because stored text order can differ from visual reading order. Move recurring page numbers and publication dates to headers and footers. Recreate tabular information as actual tables, then test the navigation pane and accessibility checker.

For a slide deck, open the PPTX in PowerPoint or import an approved copy into Google Slides. Browser text recovery supplies content for rebuilding slides. Check aspect ratio and font availability on the presentation computer. A portrait bulletin usually benefits from several landscape slides with one topic each.

# Hand over the editable source

Store the native working file, reference PDF, approved fonts or licensing notes and linked assets in a shared project folder. Have a second editor open the package from another workstation. If the graphics vanish or fonts change, resolve those dependencies before retiring the old working directory.
"""),
    Guide(
        "/guides/open-convert-pub-files-on-mac-chromebook/", "pub",
        "Open .pub files on a Mac or Chromebook without Publisher",
        "Inspect a local Publisher file in the browser, recover readable text and identify when you need a desktop layout converter.",
        [PUBLISHER, BRIDGE, ("Compare desktop conversion options", "/compare/vergedocs-publisher-rescue-vs-markzware-pubbridge-libreoffice/")],
        """
# Open a copy without installing Windows software

If you need an address, a paragraph or the date of an event from a Microsoft Publisher document, start with the local browser inspector. It works on selected files in browser memory. You can check the contents before deciding whether it is worth reconstructing the page. Microsoft retired Publisher in October 2026 and the Windows application is unavailable on ChromeOS and macOS.

On a Mac, use Finder to duplicate the file and confirm the extension under Get Info. On a Chromebook, open Files and copy the item to an approved local folder. For a cloud placeholder, wait for the download to finish before trying to read it offline. A shortcut to a shared item contains no publication data for the inspector.

# Try the sample before selecting private documents

Open Publisher Rescue and choose Load Sample .pub Archive. Check that the inventory appears and that your browser permits a local download. The hosted page needs a connection to load initially. For disconnected work, leave the page open, disconnect after loading and repeat the sample test. Reloading a tab or restarting the browser may require a connection again.

Choose .pub Files for one document. Use Select Folder for a collection when the browser offers directory access. If a managed Chromebook blocks that control, select permitted individual files or ask the administrator about the approved workflow. The browser tool accepts batches up to 2,000 files or 512 MB. Start smaller on a device with limited memory because unpacked data and generated downloads also consume RAM.

Observation|Likely explanation|Useful next step
Sample works but selected item is empty|Placeholder or incomplete copy|Check the local byte count
Folder picker unavailable|Browser or device policy|Use the individual file picker
Recognized container with little text|Artwork, scans or unsupported text structures|Find a visual proof or desktop importer
Readable text in unexpected order|Independent frames stored separately|Reassemble against an approved copy
Tab closes during export|Memory pressure|Retry a smaller group and save each result

# What the inspector can recover

Many Publisher files use an OLE2 compound container. The first eight bytes of that container commonly read D0 CF 11 E0 A1 B1 1A E1. Think of the contents as several internal streams. Text can live separately from drawings, object placement and formatting. Other older Office documents also use this signature, so the bytes alone cannot prove the file is a valid publication.

Download the CSV inventory before closing the tab. Compare the listed filenames with the folder you selected. Use the free trial to recover up to three text PDFs in a batch. Open one in Preview on macOS or the Chromebook PDF viewer and search for a distinctive phrase. Verify phone numbers, accented characters and paragraph endings against a trusted source.

# When a text PDF is insufficient

A party invitation may make sense with only recovered wording. A seating chart loses meaning when the names are separated from their positions. A blank text result can still belong to a publication full of artwork. Do not classify that file as empty without visual review.

On macOS, try opening a copy in LibreOffice Draw or converting it to IDML for a compatible layout editor. On a managed Chromebook, request a reviewed visual PDF from a colleague with an approved desktop workflow. Check where the browser saved the exports, especially when Downloads syncs to a shared account. Keep the original .pub file alongside the recovered material.
"""),
    Guide(
        "/errors/microsoft-publisher-removed-from-microsoft-365-cannot-open-pub/", "pub",
        "Microsoft Publisher removed from Microsoft 365? Open .pub files",
        "Diagnose missing Publisher shortcuts after an Office update, inventory a Windows share with PowerShell and recover urgent publications.",
        [PUBLISHER, ("Open files without a Windows workstation", "/guides/open-convert-pub-files-on-mac-chromebook/")],
        r"""
# Separate application removal from document loss

If Windows suddenly asks which app should open a .pub file, first check whether Publisher is still listed among installed applications. Microsoft began removing Publisher from Microsoft 365 subscriptions on or shortly after October 1, 2026. Support for the perpetual version ended October 13. A perpetual installation may still launch. Record the license type, Office build and update date before comparing two computers.

Check a known working publication and the affected file from the same approved location. If every shortcut fails but the documents are still present with plausible sizes, start with application availability. If only one file fails, compare its size and modification date with version history. Reinstalling a current Microsoft 365 subscription will not restore the retired product.

Symptom|What to check|Recovery route
Windows offers to find an app|Installed applications and extension association|Use a supported .pub importer on a copy
Pinned shortcut has no target|Office update history and license|Replace the obsolete shortcut with migration instructions
Access denied on a department folder|Share permissions and the signed-in account|Ask the folder owner to confirm authorized access
File shows zero bytes|Sync state, previous versions and backups|Restore a separate copy before inspection
One brochure opens with missing images|Original linked artwork and fonts|Retrieve the project folder and compare a print proof

# Count the affected publications

Agree on a boundary with the records owner before counting files. A server may hold a current working folder, a nightly replica and years of snapshots. Including all three inflates the estimate of editing work. Excluding older material without consulting the archive owner can hide the only intact version of a damaged template.

For a Windows file share you administer, the following PowerShell inventory reads directory metadata without modifying any source publications. Replace the sample root with the authorized folder. Run it from a private reporting directory. The command uses a timestamped output name and refuses to overwrite an existing report. File paths may reveal sensitive project names, so restrict access to the CSV.

~~~$root = '\\fileserver\Publications'
$report = "pub-inventory-$(Get-Date -Format yyyyMMdd-HHmmss).csv"
$issues = @()
Get-ChildItem -LiteralPath $root -Filter '*.pub' -File -Recurse -Force -ErrorAction Continue -ErrorVariable +issues |
    Select-Object FullName, Length, LastWriteTimeUtc |
    Export-Csv -LiteralPath $report -NoTypeInformation -Encoding UTF8 -NoClobber
$issues.Count

Review any errors before calling the inventory complete. An inaccessible subfolder represents unknown coverage. A local sync directory may contain only part of a SharePoint library. Confirm the search boundary with the library owner and keep a separate list of locations still outstanding. Compare the count with the department’s expectations before allocating conversion time.

# Restore urgent work first

Sort the CSV by length to find empty items, then by last modification time to find clusters worth reviewing together. Identical sizes and dates are useful leads for duplicates. Verify the contents before grouping them, since two regional editions can have nearly identical metadata and different contact details.

Ask each department for its next publication date and the last approved version. An old annual enrollment form may be more urgent than a recently edited draft. Separate documents needed for immediate printing from templates that need future editing. Search for approved PDFs alongside the original files. Printing an existing reviewed copy can resolve the immediate ticket while the template is rebuilt.

Use the browser inspector to identify readable text and produce an audit report for selected folders. For a visual deliverable, process a duplicate through the desktop workflow and review pagination, embedded logos and any linked graphics. For a form, print at actual size and verify that labels still align with the intended response areas.

# Close the support ticket with a usable replacement

Give the owner a link to the replacement and identify which file should receive future edits. Record the source path, output path, reviewer and acceptance date in the inventory. A conversion marked successful by software still needs a human check for missing content. Retain the source according to policy and flag unreadable files for backup recovery. Use the migration calculator with the reviewed counts to estimate work remaining across departments.
"""),
]
