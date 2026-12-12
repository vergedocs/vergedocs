"""Structured definitions for the 6 VergeDocs Free Browser-Local Micro-Tools.

All 6 micro-tools run 100% locally in browser RAM using external CSP-safe scripts
under /assets/tools/<slug>.js with zero inline JS, zero external CDNs, and zero
document uploads.
"""

from __future__ import annotations

MICROTOOLS: list[dict] = [
    {
        "slug": "ssn-ein-redactor",
        "short_name": "SSN & EIN Redactor",
        "app_name": "VergeDocs Browser-Local SSN, EIN & ITIN Redactor",
        "category": "BusinessApplication",
        "badge": "Tax & PII Redaction",
        "title": "Free SSN, EIN & ITIN Redactor (Browser-Local) | VergeDocs",
        "description": "Mask Social Security Numbers, Employer Identification Numbers, and ITINs in text or CSV files 100% locally in browser RAM with zero uploads and instant .txt/.csv export.",
        "llms_summary": "Mask SSNs, EINs, and ITINs in pasted text or CSV strictly in browser memory with audit counts and .txt/.csv download.",
        "eyebrow": "Free Browser-Local Tool · Zero Data Upload · Tax & PII Masking",
        "h1": "SSN, EIN & ITIN Redactor.",
        "lead": "Paste plain text or CSV rows to detect and mask Social Security Numbers (XXX-XX-6789), Employer Identification Numbers (XX-XXX6789), and ITINs completely inside browser memory. Zero bytes ever leave your workstation.",
        "preview_title": "Local Masking Preview (0 Bytes Uploaded)",
        "preview_code": (
            "Input:   Vendor A, SSN 123-45-6789, EIN 12-3456789, ITIN 912-70-1234\n"
            "Output:  Vendor A, SSN XXX-XX-6789, EIN XX-XXX6789, ITIN XXX-XX-1234\n"
            "Counts:  1 SSN · 1 EIN · 1 ITIN · 3 Total masked\n"
            "Egress:  0 bytes sent over network (100% browser RAM)"
        ),
        "workspace_eyebrow": "Browser RAM Tax-ID Masker · Zero Network Calls",
        "workspace_title": "Mask SSNs, EINs & ITINs Locally",
        "workspace_html": """            <div class="vd-mt-grid">
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-ssn-input">Input Text or CSV</label>
                  <span class="vd-mt-counter">Live masking</span>
                </div>
                <textarea id="mt-ssn-input" class="vd-mt-textarea" spellcheck="false" placeholder="Paste text or CSV here…&#10;e.g. Account 01, SSN 123-45-6789, EIN 12-3456789"></textarea>
                <div class="vd-mt-actions">
                  <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-ssn-redact">Redact Now</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-ssn-sample">Load Sample</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-ssn-clear">Clear</button>
                </div>
              </div>
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-ssn-output">Redacted Output</label>
                  <span class="vd-mt-counter">Last-4 preserved</span>
                </div>
                <textarea id="mt-ssn-output" class="vd-mt-textarea" spellcheck="false" readonly placeholder="Redacted result appears here…"></textarea>
                <div class="vd-mt-actions">
                  <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-ssn-copy">Copy Output</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-ssn-dl-txt">Download .txt</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-ssn-dl-csv">Download .csv</button>
                </div>
              </div>
            </div>

            <div class="vd-mt-stats" aria-label="Redaction counts">
              <div class="vd-mt-stat"><strong id="mt-ssn-count">0</strong><span>SSN</span></div>
              <div class="vd-mt-stat"><strong id="mt-ein-count">0</strong><span>EIN</span></div>
              <div class="vd-mt-stat"><strong id="mt-itin-count">0</strong><span>ITIN</span></div>
              <div class="vd-mt-stat"><strong id="mt-total-count">0</strong><span>Total Masked</span></div>
            </div>

            <div class="vd-mt-audit" id="mt-ssn-audit" role="status" aria-live="polite">Audit summary will appear here after redaction.</div>

            <div class="vd-mt-status-bar">
              <span>100% browser-local execution · 0 bytes uploaded</span>
              <span class="vd-mt-status-msg" id="mt-ssn-status" role="status" aria-live="polite">Ready · 0 bytes uploaded</span>
            </div>""",
        "waitlist": {
            "slot": "1099-standard-stripe",
            "product": "VergeDocs 1099 IRIS Converter — Standard",
            "label": "VergeDocs 1099 Converter & Studio",
            "price": "Pre-LLC Early Access",
            "note": "Join the early access waitlist for full batch desktop redaction and offline 1099 conversion — no payment created.",
            "button": "Request Early Access",
        },
        "cta_heading": "Need batch redaction across DOCX, XLSX, CSV & 1099 files?",
        "cta_body": "VergeDocs Playground and VergeDocs Studio bring deterministic local PII, HIPAA, and tax redaction to multi-format enterprise files without uploading a single byte to third-party servers.",
        "cta_primary": ("Open Multi-Format Playground", "/playground/"),
        "faqs": [
            (
                "Does the SSN & EIN Redactor upload any taxpayer identifiers to a server?",
                "No. Every regex pass, last-4 mask, audit count, and `.txt` or `.csv` download runs strictly inside your local browser memory. You can verify zero outbound file bytes in your browser DevTools Network tab.",
            ),
            (
                "How does it tell the difference between an SSN, an EIN, and an ITIN?",
                "ITINs (9-digit numbers beginning with 9 and valid IRS middle ranges) are matched first, followed by dashed `XX-XXXXXXX` Employer Identification Numbers, and then valid Social Security Numbers (excluding invalid `000`, `666`, and `900+` area prefixes).",
            ),
            (
                "Why are the last four digits preserved in the masked output?",
                "Preserving the trailing four digits (`XXX-XX-6789` and `XX-XXX6789`) allows accounting, payroll, and legal teams to reconcile vendor or payee rows while removing the full sensitive identifier before sharing.",
            ),
        ],
    },
    {
        "slug": "hipaa-18-checker",
        "short_name": "HIPAA 18 Checker",
        "app_name": "VergeDocs HIPAA 18 Safe Harbor Identifier Scanner",
        "category": "HealthApplication",
        "badge": "Healthcare & PHI",
        "title": "Free HIPAA 18 Safe Harbor Identifier Scanner | VergeDocs",
        "description": "Scan clinical notes and healthcare CSVs locally in browser RAM against all 18 HIPAA Safe Harbor identifier classes with side-by-side highlights and redaction preview.",
        "llms_summary": "Scan pasted clinical notes or CSVs locally against all 18 HIPAA Safe Harbor identifier classes with highlighted source and redacted preview.",
        "eyebrow": "Free Browser-Local Tool · Zero PHI Upload · 45 CFR 164.514(b)(2)",
        "h1": "HIPAA 18 Safe Harbor Identifier Scanner.",
        "lead": "Paste a clinical note, intake summary, or CSV snippet to triage all 18 HIPAA Safe Harbor identifier classes directly inside browser RAM. Inspect highlighted source matches beside a redacted preview with zero server uploads.",
        "preview_title": "Local Safe Harbor Triage Preview (0 Bytes Uploaded)",
        "preview_code": (
            "Classes Checked:  18 HIPAA Safe Harbor identifier categories\n"
            "Highlighted:      Dates, Phone, Fax, Email, SSN, MRN, Account, VIN, IP...\n"
            "Redacted Output:  [DATE], [PHONE], [EMAIL], [SSN], [MRN], [ACCOUNT]...\n"
            "Network Egress:   0 bytes transmitted (local triage only)"
        ),
        "workspace_eyebrow": "Browser RAM Safe Harbor Triage · Zero PHI Egress",
        "workspace_title": "Scan All 18 HIPAA Safe Harbor Identifier Classes",
        "workspace_html": """            <div class="vd-mt-panel">
              <div class="vd-mt-panel-head">
                <label class="vd-mt-panel-label" for="mt-hipaa-input">Clinical Note or CSV Input</label>
                <span class="vd-mt-counter">18 Safe Harbor classes</span>
              </div>
              <textarea id="mt-hipaa-input" class="vd-mt-textarea vd-mt-textarea--compact" spellcheck="false" placeholder="Paste clinical note or CSV here…"></textarea>
              <div class="vd-mt-actions">
                <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-hipaa-scan">Scan Identifiers</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-hipaa-sample">Load Sample</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-hipaa-copy">Copy Redacted</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-hipaa-dl">Download .txt</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-hipaa-clear">Clear</button>
              </div>
              <p class="vd-mt-note">Heuristic triage only — always perform qualified human review before certifying HIPAA Safe Harbor de-identification.</p>
            </div>

            <div class="vd-mt-pill-stats" id="mt-hipaa-stats" aria-label="HIPAA scan summary"></div>

            <div class="vd-mt-grid">
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <span class="vd-mt-panel-label">Highlighted Source</span>
                </div>
                <div class="vd-mt-preview" id="mt-hipaa-highlighted"><span class="vd-mt-empty">Awaiting input…</span></div>
              </div>
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <span class="vd-mt-panel-label">Redaction Preview</span>
                </div>
                <div class="vd-mt-preview" id="mt-hipaa-redacted"><span class="vd-mt-empty">Awaiting input…</span></div>
              </div>
            </div>

            <div class="vd-mt-panel">
              <div class="vd-mt-panel-head">
                <span class="vd-mt-panel-label">18 Identifier Classes Coverage</span>
              </div>
              <div class="vd-mt-legend" id="mt-hipaa-legend"></div>
            </div>

            <div class="vd-mt-status-bar">
              <span>100% browser-local execution · 0 bytes uploaded</span>
              <span class="vd-mt-status-msg" id="mt-hipaa-status" role="status" aria-live="polite">Ready · 0 bytes uploaded</span>
            </div>""",
        "waitlist": {
            "slot": "airgap-eval-request",
            "product": "VergeDocs Airgap VPC & Studio HIPAA Redaction",
            "label": "VergeDocs Healthcare & Airgap",
            "price": "Pre-LLC Early Access",
            "note": "Join the early access waitlist for zero-egress Airgap VPC containers and batch HIPAA document redaction — no payment created.",
            "button": "Request Early Access",
        },
        "cta_heading": "Automate HIPAA redaction inside your private VPC.",
        "cta_body": "VergeDocs Airgap runs with --network=none inside your own infrastructure to extract and redact DOCX, XLSX, CSV, Outlook archives, and legacy files with zero cloud egress.",
        "cta_primary": ("Explore VergeDocs Airgap", "/airgap/"),
        "faqs": [
            (
                "Does this HIPAA scanner send Protected Health Information to VergeDocs servers?",
                "No. All pattern matching, highlighting, and `.txt` export run purely in local JavaScript inside your browser tab. Zero document text is transmitted over the network.",
            ),
            (
                "Which 18 HIPAA Safe Harbor identifier classes are checked?",
                "The scanner checks patterns across names, street addresses, dates, phone numbers, fax numbers, emails, SSNs, medical record numbers, health plan beneficiary numbers, account numbers, license/certificate numbers, vehicle identifiers, device serials, URLs, IP addresses, biometric references, photographic references, and unique identifying codes.",
            ),
            (
                "Is automated regex scanning sufficient for legal HIPAA Safe Harbor certification?",
                "No. Pattern-based scanning is a fast local pre-flight triage step that catches structured PHI, but free-text clinical notes can contain unpatterned names, rare ages over 89, or contextual geographic clues that always require human compliance sign-off.",
            ),
        ],
    },
    {
        "slug": "credit-card-luhn-scrubber",
        "short_name": "Credit Card Luhn Scrubber",
        "app_name": "VergeDocs PCI-DSS Credit Card & IBAN Luhn Scrubber",
        "category": "FinanceApplication",
        "badge": "PCI-DSS & Payments",
        "title": "Free Credit Card & IBAN Luhn Scrubber (PCI-DSS) | VergeDocs",
        "description": "Validate payment card numbers with the Luhn checksum and IBANs with ISO 13616 mod-97 locally in browser RAM, masking valid PANs and IBANs while ignoring false positives.",
        "llms_summary": "Validate payment cards (Luhn) and IBANs (mod-97) locally in browser memory, masking valid account numbers while leaving non-valid digit strings intact.",
        "eyebrow": "Free Browser-Local Tool · Zero PAN Upload · Luhn + Mod-97 Validation",
        "h1": "PCI-DSS Credit Card & IBAN Luhn Scrubber.",
        "lead": "Paste support transcripts, billing logs, or payment exports to validate candidate card numbers with the Luhn algorithm and IBANs with mod-97 math in browser RAM. Valid PANs and IBANs are masked automatically while non-card reference numbers stay untouched.",
        "preview_title": "Local Checksum & Masking Preview (0 Bytes Uploaded)",
        "preview_code": (
            "Valid Card:    4532015112830366 -> [CARD: 453201******0366]\n"
            "Invalid Card:  1234 5678 9012 3456 -> untouched (fails Luhn)\n"
            "Valid IBAN:    DE89370400440532013000 -> [IBAN: DE89**************3000]\n"
            "Network Calls: 0 bytes uploaded (pure client-side verification)"
        ),
        "workspace_eyebrow": "Browser RAM PCI-DSS Scrubber · Luhn & IBAN Mod-97",
        "workspace_title": "Validate & Scrub Card PANs and IBANs Locally",
        "workspace_html": """            <div class="vd-mt-panel">
              <div class="vd-mt-panel-head">
                <label class="vd-mt-panel-label" for="mt-luhn-input">Paste Text Containing Card Numbers or IBANs</label>
                <span class="vd-mt-counter">Luhn + ISO 13616 mod-97</span>
              </div>
              <textarea id="mt-luhn-input" class="vd-mt-textarea vd-mt-textarea--compact" spellcheck="false" placeholder="e.g. 4532015112830366, DE89370400440532013000, 5500 0055 5555 5559 ..."></textarea>
              <div class="vd-mt-actions">
                <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-luhn-scrub">Validate &amp; Scrub</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-luhn-sample">Load Sample Data</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-luhn-copy">Copy Result</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-luhn-dl">Download .txt</button>
                <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-luhn-clear">Clear</button>
              </div>
            </div>

            <div class="vd-mt-panel">
              <div class="vd-mt-panel-head">
                <span class="vd-mt-panel-label">Scrubbed Output</span>
                <span class="vd-mt-counter" id="mt-luhn-stats">0 cards · 0 IBANs</span>
              </div>
              <div class="vd-mt-preview" id="mt-luhn-output"><span class="vd-mt-empty">No data processed yet. Paste text or load sample data.</span></div>
            </div>

            <div class="vd-mt-status-bar">
              <span>100% browser-local execution · 0 bytes uploaded</span>
              <span class="vd-mt-status-msg" id="mt-luhn-status" role="status" aria-live="polite">Ready · 0 bytes uploaded</span>
            </div>""",
        "waitlist": {
            "slot": "suite-solo-stripe",
            "product": "VergeDocs Studio Solo",
            "label": "VergeDocs Studio Local Suite",
            "price": "$29 Solo / $79 Team one-time",
            "note": "Free Pre-LLC Early Access alert for offline desktop redaction & multi-format parsing — no payment created.",
            "button": "Request Early Access",
        },
        "cta_heading": "Scrub payment data across spreadsheets and archives offline.",
        "cta_body": "Compare VergeDocs local redaction against cloud PII APIs or test multi-format extraction and Luhn card scrubbing in the zero-upload Playground.",
        "cta_primary": ("Open Multi-Format Playground", "/playground/"),
        "faqs": [
            (
                "Why use Luhn and IBAN mod-97 validation instead of a plain digit regex?",
                "Plain 13–19 digit regexes corrupt order IDs, timestamps, and tracking numbers. Running the Luhn checksum on card candidates and BigInt ISO 13616 mod-97 on IBAN candidates ensures only mathematically valid payment identifiers are masked.",
            ),
            (
                "How are valid credit card numbers masked for PCI-DSS review?",
                "Following standard PCI-DSS display truncation, the scrubber keeps at most the first 6 digits (BIN/IIN) and last 4 digits while replacing all middle digits with asterisks inside `[CARD: ...]`.",
            ),
            (
                "Are any payment card numbers or IBANs transmitted over the internet?",
                "Never. Validation and masking run strictly in local browser memory with zero outbound requests, keeping cardholder data out of external cloud services.",
            ),
        ],
    },
    {
        "slug": "email-phone-anonymizer",
        "short_name": "Email & Phone Anonymizer",
        "app_name": "VergeDocs Reversible Support-Log PII Anonymizer",
        "category": "DeveloperApplication",
        "badge": "Support & Ticket Logs",
        "title": "Free Reversible Email, Phone & IP Log Anonymizer | VergeDocs",
        "description": "Replace email addresses, phone numbers, and IPv4 addresses in support tickets or logs with deterministic tokens ([EMAIL_01], [PHONE_01], [IP_01]) and export a local JSON mapping.",
        "llms_summary": "Replace emails, phone numbers, and IP addresses in logs with deterministic indexed tokens and export a local reversible JSON mapping.",
        "eyebrow": "Free Browser-Local Tool · Deterministic Tokens · Reversible JSON Map",
        "h1": "Reversible Support-Log PII Anonymizer.",
        "lead": "Sanitize customer support tickets, incident transcripts, and helpdesk exports before sharing them with engineering or AI tools. Emails, phone numbers, and IPv4 addresses become deterministic tokens like [EMAIL_01] with a downloadable local JSON reverse-mapping.",
        "preview_title": "Deterministic Tokenization Preview (0 Bytes Uploaded)",
        "preview_code": (
            "Input:   support@northwindsupply.co · +1 (555) 010-4477 · 203.0.113.42\n"
            "Output:  [EMAIL_01] · [PHONE_01] · [IP_01]\n"
            "Map:     {\"[EMAIL_01]\": \"support@northwindsupply.co\", ...}\n"
            "Egress:  0 bytes transmitted (local mapping JSON stays on device)"
        ),
        "workspace_eyebrow": "Browser RAM Deterministic Tokenizer · Zero Log Upload",
        "workspace_title": "Anonymize Emails, Phones & IPs with Reversible JSON Map",
        "workspace_html": """            <div class="vd-mt-grid">
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-anon-input">Raw Support Log</label>
                  <span class="vd-mt-counter">Live tokenization</span>
                </div>
                <textarea id="mt-anon-input" class="vd-mt-textarea" spellcheck="false" placeholder="Paste support log text here..."></textarea>
                <div class="vd-mt-actions">
                  <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-anon-run">Anonymize</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-anon-sample">Load Sample</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-anon-clear">Clear</button>
                </div>
              </div>
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-anon-output">Anonymized Output</label>
                  <div class="vd-mt-pill-stats">
                    <span class="vd-mt-pill">Emails: <strong id="mt-anon-emails">0</strong></span>
                    <span class="vd-mt-pill">Phones: <strong id="mt-anon-phones">0</strong></span>
                    <span class="vd-mt-pill">IPs: <strong id="mt-anon-ips">0</strong></span>
                  </div>
                </div>
                <textarea id="mt-anon-output" class="vd-mt-textarea" spellcheck="false" readonly placeholder="Deterministic tokens appear here..."></textarea>
                <div class="vd-mt-actions">
                  <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-anon-copy">Copy Output</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-anon-dl">Download JSON Map</button>
                </div>
              </div>
            </div>

            <div class="vd-mt-panel">
              <div class="vd-mt-panel-head">
                <label class="vd-mt-panel-label" for="mt-anon-mapping">Reversible Mapping (JSON)</label>
                <span class="vd-mt-counter">Keep locally to restore originals</span>
              </div>
              <textarea id="mt-anon-mapping" class="vd-mt-textarea vd-mt-textarea--compact" spellcheck="false" readonly placeholder="Mapping JSON appears here after anonymizing..."></textarea>
            </div>

            <div class="vd-mt-status-bar">
              <span>100% browser-local execution · 0 bytes uploaded</span>
              <span class="vd-mt-status-msg" id="mt-anon-status" role="status" aria-live="polite">Ready · 0 bytes uploaded</span>
            </div>""",
        "waitlist": {
            "slot": "suite-solo-stripe",
            "product": "VergeDocs Studio Solo",
            "label": "VergeDocs Studio Local Suite",
            "price": "$29 Solo / $79 Team one-time",
            "note": "Free Pre-LLC Early Access alert for offline Outlook .pst/.msg & multi-format anonymization — no payment created.",
            "button": "Request Early Access",
        },
        "cta_heading": "Extract and redact full Outlook .pst & .msg threads locally.",
        "cta_body": "When customer context lives inside email archives or legacy documents, VergeDocs parses and redacts the entire file offline with structured audit counts.",
        "cta_primary": ("Compare Local vs Cloud PII APIs", "/compare/vergedocs-vs-cloud-pii-apis/"),
        "faqs": [
            (
                "How does deterministic tokenization help when debugging support logs?",
                "Repeated occurrences of the exact same email address, phone number, or IPv4 address receive the exact same token (for example `[EMAIL_01]`), preserving thread continuity and troubleshooting correlations without exposing raw customer PII.",
            ),
            (
                "Where is the reversible JSON mapping stored?",
                "It exists only in your local browser tab memory until you click Download JSON Map or clear the tab. VergeDocs never receives or stores the input text or the mapping file.",
            ),
            (
                "Can I safely paste anonymized output into an external issue tracker or AI assistant?",
                "Yes, once you review the anonymized text to confirm no unpatterned names or account notes remain, sharing the tokenized output keeps raw emails, phones, and IPs local while letting you map answers back via your private JSON file.",
            ),
        ],
    },
    {
        "slug": "foia-exemption-estimator",
        "short_name": "FOIA Redaction Risk Checker",
        "app_name": "VergeDocs Discovery & FOIA Redaction Risk Checker",
        "category": "BusinessApplication",
        "badge": "Legal & FOIA",
        "title": "Free Discovery & FOIA Redaction Risk Checker | VergeDocs",
        "description": "Score court discovery, deposition excerpts, and FOIA responses locally in browser RAM for SSNs, DOBs, minor identifiers, bank routing numbers, and addresses before release.",
        "llms_summary": "Score court discovery and FOIA release text locally for high-risk PII (SSNs, DOBs, minors, bank routing, MRNs) with a downloadable risk report.",
        "eyebrow": "Free Browser-Local Tool · Legal & FOIA Pre-Flight · Zero Upload",
        "h1": "Discovery & FOIA Redaction Risk Checker.",
        "lead": "Paste deposition transcripts, eDiscovery text, or public-records draft responses to calculate a local Redaction Readiness Score before filing or release. Flags SSNs, DOBs, minor references, bank routing numbers, MRNs, and home addresses strictly in browser memory.",
        "preview_title": "Local Filing-Risk Triage Preview (0 Bytes Uploaded)",
        "preview_code": (
            "Score:     Readiness 0-100 gauge with severity-weighted findings\n"
            "High Risk: SSN, DOB, Minor Initials, Account/Routing #, Tax ID\n"
            "Review:    Medical Record #, Phone, Street Address, Minor Refs\n"
            "Export:    Downloadable plain-text Risk Report (0 bytes uploaded)"
        ),
        "workspace_eyebrow": "Browser RAM Court-Filing & FOIA Triage · Zero Upload",
        "workspace_title": "Check Redaction Readiness Before Filing or Release",
        "workspace_html": """            <div class="vd-mt-grid--risk">
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-foia-input">Paste Document or FOIA Draft Text</label>
                  <span class="vd-mt-counter">FRCP 5.2 &amp; FOIA PII triage</span>
                </div>
                <textarea id="mt-foia-input" class="vd-mt-textarea" spellcheck="false" placeholder="Paste discovery, deposition, or FOIA response text here…"></textarea>
                <div class="vd-mt-actions">
                  <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-foia-scan">Scan for Risk</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-foia-sample">Load Sample</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-foia-copy">Copy Report</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-foia-dl">Download Report</button>
                  <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-foia-clear">Clear</button>
                </div>
              </div>

              <div class="vd-mt-panel vd-mt-score-panel">
                <div class="vd-mt-panel-head">
                  <span class="vd-mt-panel-label">Readiness Score</span>
                  <span class="vd-mt-counter">Local audit</span>
                </div>
                <div class="vd-mt-ring">
                  <svg width="148" height="148" viewBox="0 0 150 150" aria-hidden="true">
                    <circle cx="75" cy="75" r="64" fill="none" stroke="#CBD5D0" stroke-width="12"></circle>
                    <circle id="mt-foia-ring" cx="75" cy="75" r="64" fill="none" stroke="#2E5A44" stroke-width="12" stroke-linecap="round" stroke-dasharray="402" stroke-dashoffset="402"></circle>
                  </svg>
                  <div class="vd-mt-ring-val">
                    <div class="vd-mt-ring-num" id="mt-foia-score">—</div>
                    <div class="vd-mt-ring-cap">Readiness</div>
                  </div>
                </div>
                <div class="vd-mt-verdict" id="mt-foia-verdict">Awaiting scan</div>
                <div class="vd-mt-meta" id="mt-foia-meta">No document scanned yet.</div>
                <div class="vd-mt-findings" id="mt-foia-findings">
                  <div class="vd-mt-empty">Findings will appear here after a scan.</div>
                </div>
              </div>
            </div>

            <div class="vd-mt-status-bar">
              <span>100% browser-local execution · 0 bytes uploaded</span>
              <span class="vd-mt-status-msg" id="mt-foia-status" role="status" aria-live="polite">Ready · 0 bytes uploaded</span>
            </div>""",
        "waitlist": {
            "slot": "suite-solo-stripe",
            "product": "VergeDocs Studio Solo",
            "label": "VergeDocs Legal & eDiscovery Studio",
            "price": "$29 Solo / $79 Team one-time",
            "note": "Free Pre-LLC Early Access alert for offline WordPerfect .wpd, Outlook .pst, and multi-format redaction — no payment created.",
            "button": "Request Early Access",
        },
        "cta_heading": "Avoid hidden text-layer redaction leaks in legal productions.",
        "cta_body": "See why manual black-box PDF overlays leak underlying text and how VergeDocs performs deterministic structural redaction across legal document formats offline.",
        "cta_primary": ("Read Manual Black-Box Comparison", "/compare/vergedocs-vs-manual-black-box/"),
        "faqs": [
            (
                "What court-filing and FOIA redaction risks does this checker flag?",
                "It flags high-risk FRCP 5.2 and FOIA Exemption 6 / 7(C) patterns including Social Security Numbers, Dates of Birth, minor child references and initials, financial account and bank routing numbers, tax IDs, medical record numbers, street addresses, phone numbers, and email addresses.",
            ),
            (
                "How is the 0–100 Readiness Score calculated?",
                "Every document starts at 100 and deducts weighted risk penalties for each unique finding (18 points per High finding, 9 per Review finding, 4 per Low finding). Scores below 50 warn against releasing as-is.",
            ),
            (
                "Does scanning a privileged deposition or draft FOIA response upload text to the cloud?",
                "No. All pattern scanning, scoring, and plain-text report generation happen strictly in local browser memory so privileged legal material never leaves your machine.",
            ),
        ],
    },
    {
        "slug": "json-log-sanitizer",
        "short_name": "JSON & API Log Sanitizer",
        "app_name": "VergeDocs JSON & API Log Secret Sanitizer",
        "category": "DeveloperApplication",
        "badge": "DevOps & APIs",
        "title": "Free JSON & API Log Secret Sanitizer (Browser-Local) | VergeDocs",
        "description": "Recursively sanitize JSON payloads and API logs locally in browser RAM: redact Bearer tokens, JWTs, API keys, passwords, emails, and SSNs with pretty-printed JSON export.",
        "llms_summary": "Recursively sanitize JSON payloads and API logs locally in browser memory, masking Bearer tokens, API keys, passwords, emails, and SSNs.",
        "eyebrow": "Free Browser-Local Tool · Recursive JSON & Plain-Text · Zero Upload",
        "h1": "JSON & API Log Secret Sanitizer.",
        "lead": "Paste nested JSON webhook payloads, HTTP headers, or raw API logs to recursively mask Bearer tokens, API keys, password fields, email addresses, and SSNs inside browser memory. Preserves clean JSON formatting for bug reports and postmortems.",
        "preview_title": "Recursive JSON Secret Masking Preview (0 Bytes Uploaded)",
        "preview_code": (
            "\"Authorization\": \"Bearer ***REDACTED***\"\n"
            "\"X-Api-Key\":     \"***REDACTED***\"\n"
            "\"email\":         \"***EMAIL***\"\n"
            "\"ssn\":           \"***SSN***\""
        ),
        "workspace_eyebrow": "Browser RAM Recursive Secret Sanitizer · Ctrl+Enter",
        "workspace_title": "Sanitize Nested JSON Payloads & API Logs Locally",
        "workspace_html": """            <div class="vd-mt-grid">
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-json-input">Input · JSON or Raw Log</label>
                  <span class="vd-mt-counter" id="mt-json-in-size">0 chars</span>
                </div>
                <textarea id="mt-json-input" class="vd-mt-textarea" spellcheck="false" placeholder='Paste JSON or API log here... e.g. {"email":"account-01@example.com","Authorization":"Bearer tok_12345678","ssn":"123-45-6789"}'></textarea>
              </div>
              <div class="vd-mt-panel">
                <div class="vd-mt-panel-head">
                  <label class="vd-mt-panel-label" for="mt-json-output">Output · Sanitized JSON</label>
                  <span class="vd-mt-counter" id="mt-json-out-size">0 chars</span>
                </div>
                <textarea id="mt-json-output" class="vd-mt-textarea" spellcheck="false" readonly placeholder="Sanitized result will appear here..."></textarea>
              </div>
            </div>

            <div class="vd-mt-actions">
              <button type="button" class="vd-btn vd-btn--pine vd-btn--sm" id="mt-json-sanitize">Sanitize JSON</button>
              <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-json-sample">Load Sample Data</button>
              <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-json-copy">Copy Result</button>
              <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-json-dl">Download .json</button>
              <button type="button" class="vd-btn vd-btn--outline vd-btn--sm" id="mt-json-clear">Clear</button>
            </div>

            <div class="vd-mt-status-bar">
              <span>100% browser-local execution · Shortcut: Ctrl/Cmd + Enter · 0 bytes uploaded</span>
              <span class="vd-mt-status-msg" id="mt-json-status" role="status" aria-live="polite">Ready · 0 bytes uploaded</span>
            </div>""",
        "waitlist": {
            "slot": "airgap-eval-request",
            "product": "VergeDocs Airgap VPC Container",
            "label": "VergeDocs Airgap & Developer CLI",
            "price": "Pre-LLC Early Access",
            "note": "Join the early access waitlist for zero-egress Airgap VPC parsing & deterministic redaction pipelines — no payment created.",
            "button": "Request Early Access",
        },
        "cta_heading": "Need deterministic redaction inside CI, RAG, or VPC pipelines?",
        "cta_body": "VergeDocs parses legacy enterprise documents and applies structured redaction profiles inside an isolated container with zero outbound network access.",
        "cta_primary": ("Read Developer Documentation", "/docs/"),
        "faqs": [
            (
                "What happens if my pasted log is not valid JSON?",
                "If `JSON.parse()` fails (for example on multi-line NDJSON, curl transcripts, or stack traces), the sanitizer automatically falls back to plain-text regex scrubbing so Bearer tokens, inline API keys, emails, and SSNs are still masked cleanly.",
            ),
            (
                "Which JSON keys and value patterns are redacted automatically?",
                "The recursive walker masks `Bearer ...` headers, inline `api_key`/`token`/`secret_key` assignments, email addresses, SSNs, and string values stored under sensitive key names such as `token`, `secret`, `key`, `auth`, `password`, and `credential`.",
            ),
            (
                "Is it safe to paste production tokens into this browser sanitizer?",
                "The tool runs 100% client-side with zero network calls, so nothing is uploaded to VergeDocs. Even so, you should always rotate any real production credential that was accidentally exposed in a log file.",
            ),
        ],
    },
]
