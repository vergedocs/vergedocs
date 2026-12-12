/* VergeDocs Browser-Local HIPAA 18 Safe Harbor Identifier Scanner
 * 100% client-side in browser RAM — zero network calls.
 */
(function () {
  "use strict";

  var input = document.getElementById("mt-hipaa-input");
  var highlighted = document.getElementById("mt-hipaa-highlighted");
  var redacted = document.getElementById("mt-hipaa-redacted");
  var stats = document.getElementById("mt-hipaa-stats");
  var legend = document.getElementById("mt-hipaa-legend");
  var statusEl = document.getElementById("mt-hipaa-status");
  if (!input || !highlighted || !redacted || !stats || !legend) return;

  var RULES = [
    { id: "name", label: "1. Names", re: /\b(?:Dr\.?|Mr\.?|Mrs\.?|Ms\.?)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?/g, rep: "[NAME]" },
    { id: "geo", label: "2. Geography", re: /\b\d{1,5}\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*\s+(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Lane|Ln|Dr|Drive|Ct|Court|Way|Pl|Place)\b/g, rep: "[ADDRESS]" },
    { id: "date", label: "3. Dates", re: /\b(?:\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}|\d{4}-\d{2}-\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})\b/g, rep: "[DATE]" },
    { id: "phone", label: "4. Phone", re: /\b(?:\+?1[\s\-.]?)?\(?\d{3}\)?[\s\-.]\d{3}[\s\-.]\d{4}\b/g, rep: "[PHONE]" },
    { id: "fax", label: "5. Fax", re: /\bfax[:\s]*\+?[\d\s\-().]{7,}/gi, rep: "[FAX]" },
    { id: "email", label: "6. Email", re: /\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b/g, rep: "[EMAIL]" },
    { id: "ssn", label: "7. SSN", re: /\b\d{3}-\d{2}-\d{4}\b/g, rep: "[SSN]" },
    { id: "mrn", label: "8. Medical Record #", re: /\b(?:MRN|MR#|Medical Record)[:\s#]*[A-Z0-9\-]{4,}\b/gi, rep: "[MRN]" },
    { id: "health", label: "9. Health Plan #", re: /\b(?:Health Plan|Plan ID|Member ID|Policy)[:\s#]*[A-Z0-9\-]{4,}\b/gi, rep: "[PLAN]" },
    { id: "acct", label: "10. Account #", re: /\b(?:Account|Acct)[:\s#]*[A-Z0-9\-]{3,}\b/gi, rep: "[ACCOUNT]" },
    { id: "cert", label: "11. Certificate/License", re: /\b(?:License|Lic#|Cert(?:ificate)?)[:\s#]*[A-Z0-9\-]{4,}\b/gi, rep: "[LICENSE]" },
    { id: "vehicle", label: "12. Vehicle ID", re: /\b(?:VIN|Plate)[:\s#]*[A-Z0-9\-]{4,}\b/gi, rep: "[VEHICLE]" },
    { id: "device", label: "13. Device ID", re: /\b(?:Device|Serial|SN)[:\s#]*[A-Z0-9\-]{4,}\b/gi, rep: "[DEVICE]" },
    { id: "url", label: "14. URLs", re: /\bhttps?:\/\/[^\s<>"]+/gi, rep: "[URL]" },
    { id: "ip", label: "15. IP Address", re: /\b(?:\d{1,3}\.){3}\d{1,3}\b/g, rep: "[IP]" },
    { id: "biometric", label: "16. Biometric", re: /\b(?:fingerprint|retina|iris scan|voiceprint|biometric)[a-z]*\b/gi, rep: "[BIOMETRIC]" },
    { id: "photo", label: "17. Photos", re: /\b(?:photo|photograph|headshot|image file)[a-z]*\b/gi, rep: "[PHOTO]" },
    { id: "other", label: "18. Unique ID", re: /\b(?:ID|Identifier)[:\s#]*[A-Z0-9\-]{4,}\b/gi, rep: "[UNIQUE-ID]" }
  ];

  var SAMPLE = [
    "Patient #4021 — Northwind Supply Co. intake note",
    "Visit date: 2024-03-14",
    "Contact: (555) 010-4477 | fax: 555-010-9988",
    "Email: records@northwind-supply.example",
    "Address: 1200 Harbor Ave",
    "MRN: A9-4471  Account: ACCT-88213",
    "Health Plan: HP-77321  License: LIC-55210",
    "SSN: 123-45-6789",
    "Device: SN-0091  VIN: 1HGCM82633A004352",
    "Portal: https://portal.example.org/chart  IP: 192.0.2.24",
    "Identifier: CLINIC-9042",
    "Dr. Sample Clinician reviewed the biometric fingerprint log and attached photo."
  ].join("\n");

  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function setStatus(msg, isError) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.classList.toggle("is-error", Boolean(isError));
  }

  function findMatches(text) {
    var matches = [];
    RULES.forEach(function (rule) {
      rule.re.lastIndex = 0;
      var m;
      while ((m = rule.re.exec(text)) !== null) {
        if (m[0].length === 0) {
          rule.re.lastIndex++;
          continue;
        }
        matches.push({ start: m.index, end: m.index + m[0].length, text: m[0], rule: rule });
      }
    });
    matches.sort(function (a, b) {
      return a.start - b.start || (b.end - b.start) - (a.end - a.start);
    });
    var chosen = [];
    var lastEnd = -1;
    for (var i = 0; i < matches.length; i++) {
      if (matches[i].start >= lastEnd) {
        chosen.push(matches[i]);
        lastEnd = matches[i].end;
      }
    }
    return chosen;
  }

  function renderLegend(hits) {
    legend.innerHTML = RULES.map(function (r) {
      var on = hits[r.id] ? " is-on" : "";
      var n = hits[r.id] ? " (" + hits[r.id] + ")" : "";
      return '<span class="vd-mt-tag' + on + '">' + esc(r.label) + n + "</span>";
    }).join("");
  }

  function scan() {
    var text = input.value;
    if (!text.trim()) {
      highlighted.innerHTML = '<span class="vd-mt-empty">Awaiting input…</span>';
      redacted.innerHTML = '<span class="vd-mt-empty">Awaiting input…</span>';
      stats.innerHTML = "";
      renderLegend({});
      setStatus("Ready · 0 bytes uploaded", false);
      return;
    }

    var chosen = findMatches(text);
    var hOut = "";
    var rOut = "";
    var cursor = 0;
    var hits = {};
    for (var i = 0; i < chosen.length; i++) {
      var m = chosen[i];
      hOut += esc(text.slice(cursor, m.start));
      rOut += esc(text.slice(cursor, m.start));
      hOut += '<mark title="' + esc(m.rule.label) + '">' + esc(m.text) + "</mark>";
      rOut += '<span class="vd-mt-redact">' + esc(m.rule.rep) + "</span>";
      hits[m.rule.id] = (hits[m.rule.id] || 0) + 1;
      cursor = m.end;
    }
    hOut += esc(text.slice(cursor));
    rOut += esc(text.slice(cursor));
    highlighted.innerHTML = hOut;
    redacted.innerHTML = rOut;

    var total = chosen.length;
    var classes = Object.keys(hits).length;
    var stateCls = total ? "vd-mt-pill--hit" : "vd-mt-pill--clean";
    stats.innerHTML =
      '<span class="vd-mt-pill ' + stateCls + '">Matches: <strong>' + total + "</strong></span>" +
      '<span class="vd-mt-pill ' + stateCls + '">Classes hit: <strong>' + classes + "/18</strong></span>" +
      '<span class="vd-mt-pill">Characters: <strong>' + text.length + "</strong></span>";
    renderLegend(hits);
    setStatus("Detected " + total + " identifier(s) across " + classes + "/18 HIPAA classes", false);
  }

  function buildRedactedText() {
    var text = input.value;
    var chosen = findMatches(text);
    var out = "";
    var cursor = 0;
    for (var i = 0; i < chosen.length; i++) {
      var m = chosen[i];
      out += text.slice(cursor, m.start) + m.rule.rep;
      cursor = m.end;
    }
    out += text.slice(cursor);
    return out;
  }

  var scanBtn = document.getElementById("mt-hipaa-scan");
  var sampleBtn = document.getElementById("mt-hipaa-sample");
  var copyBtn = document.getElementById("mt-hipaa-copy");
  var dlBtn = document.getElementById("mt-hipaa-dl");
  var clearBtn = document.getElementById("mt-hipaa-clear");

  if (scanBtn) scanBtn.addEventListener("click", scan);
  if (sampleBtn) {
    sampleBtn.addEventListener("click", function () {
      input.value = SAMPLE;
      scan();
    });
  }
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      input.value = "";
      scan();
      input.focus();
    });
  }
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var out = buildRedactedText();
      if (!out.trim()) {
        setStatus("Nothing to copy yet", true);
        return;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(out).then(
          function () {
            setStatus("Copied redacted text", false);
          },
          function () {
            var ta = document.createElement("textarea");
            ta.value = out;
            document.body.appendChild(ta);
            ta.select();
            document.execCommand("copy");
            ta.remove();
            setStatus("Copied redacted text", false);
          }
        );
      } else {
        var ta = document.createElement("textarea");
        ta.value = out;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        setStatus("Copied redacted text", false);
      }
    });
  }
  if (dlBtn) {
    dlBtn.addEventListener("click", function () {
      var out = buildRedactedText();
      if (!out.trim()) {
        setStatus("Nothing to download yet", true);
        return;
      }
      var blob = new Blob([out], { type: "text/plain;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = "vergedocs-hipaa-redacted.txt";
      document.body.appendChild(a);
      a.click();
      setTimeout(function () {
        URL.revokeObjectURL(url);
        a.remove();
      }, 500);
      setStatus("Downloaded vergedocs-hipaa-redacted.txt", false);
    });
  }

  renderLegend({});
})();
