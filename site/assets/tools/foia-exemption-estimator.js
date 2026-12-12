/* VergeDocs Browser-Local Discovery & FOIA Redaction Risk Checker
 * 100% client-side in browser RAM — zero network calls.
 */
(function () {
  "use strict";

  var input = document.getElementById("mt-foia-input");
  var findingsEl = document.getElementById("mt-foia-findings");
  var scoreNum = document.getElementById("mt-foia-score");
  var verdictEl = document.getElementById("mt-foia-verdict");
  var metaEl = document.getElementById("mt-foia-meta");
  var ringFill = document.getElementById("mt-foia-ring");
  var statusEl = document.getElementById("mt-foia-status");
  if (!input || !findingsEl || !scoreNum || !verdictEl || !metaEl || !ringFill) return;

  var lastReport = "";

  var SAMPLE = [
    "DEPOSITION EXCERPT — Matter 2024-CV-0187",
    "Witness: Patient #4021 (DOB 03/14/1987)",
    "Counsel noted minor child, initials J.R., age 9, present in the home.",
    "Payment routed to Account 01 ending 4471; routing 021000021.",
    "Tax identifier on file: 412-55-9087.",
    "Vendor A (Northwind Supply Co) issued invoice INV-88213.",
    "Contact email: records@northwindsupply.example",
    "Home address referenced: 1420 Elm Court, Unit 3B.",
    "Medical record MRN 0087-4421 attached as Exhibit C."
  ].join("\n");

  var PATTERNS = [
    { id: "ssn", label: "Social Security Number", sev: "high", re: /\b\d{3}-\d{2}-\d{4}\b/g },
    { id: "dob", label: "Date of Birth", sev: "high", re: /\b(?:DOB|D\.O\.B\.?|date of birth)\s*[:#]?\s*\d{1,2}[\/\-\.]\d{1,2}[\/\-\.]\d{2,4}/gi },
    { id: "dob2", label: "Standalone Date (possible DOB)", sev: "low", re: /\b(?:0?[1-9]|1[0-2])[\/\-](?:0?[1-9]|[12]\d|3[01])[\/\-](?:19|20)\d{2}\b/g },
    { id: "minor", label: "Minor Name Pattern", sev: "high", re: /\b(?:minor|child|juvenile)\b[^.\n]{0,40}?\b(?:initials?\s+)?[A-Z]\.[A-Z]\.?/gi },
    { id: "minor2", label: "Minor Reference", sev: "warn", re: /\b(?:minor child|minor|juvenile|age\s+\d{1,2})\b/gi },
    { id: "acct", label: "Account Number", sev: "high", re: /\b(?:account|acct|a\/c)\s*(?:#|no\.?|number)?\s*[:#]?\s*[\dXx*\-]{4,}/gi },
    { id: "routing", label: "Routing / Bank Number", sev: "high", re: /\b(?:routing|aba|swift)\s*(?:#|no\.?)?\s*[:#]?\s*\d{6,}/gi },
    { id: "mrn", label: "Medical Record Number", sev: "warn", re: /\b(?:MRN|medical record)\s*(?:#|no\.?)?\s*[:#]?\s*[\d\-]{4,}/gi },
    { id: "email", label: "Email Address", sev: "low", re: /\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b/g },
    { id: "phone", label: "Phone Number", sev: "warn", re: /\b(?:\+?1[\s\-\.]?)?\(?\d{3}\)?[\s\-\.]\d{3}[\s\-\.]\d{4}\b/g },
    { id: "addr", label: "Street Address", sev: "warn", re: /\b\d{1,5}\s+[A-Z][A-Za-z]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Court|Ct|Lane|Ln|Drive|Dr|Boulevard|Blvd)\b[^.\n]{0,30}/g },
    { id: "taxid", label: "Tax Identifier", sev: "high", re: /\b(?:EIN|TIN|tax id)\s*[:#]?\s*[\d\-]{5,}/gi }
  ];

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function setStatus(msg, isError) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.classList.toggle("is-error", Boolean(isError));
  }

  function buildReport(score, verdict, found, len) {
    var lines = [
      "VergeDocs — Discovery & FOIA Redaction Risk Report",
      "Generated: " + new Date().toISOString(),
      "Readiness Score: " + score + "/100",
      "Verdict: " + verdict,
      "Document length: " + len + " characters",
      "Findings: " + found.length,
      "----------------------------------------"
    ];
    if (found.length === 0) {
      lines.push("No PII patterns detected.");
    } else {
      found.forEach(function (f, i) {
        lines.push((i + 1) + ". [" + f.sev.toUpperCase() + "] " + f.label + " -> " + f.match);
      });
    }
    lines.push("----------------------------------------");
    lines.push("Browser-local scan. Zero bytes uploaded.");
    return lines.join("\n");
  }

  function scan() {
    var text = input.value || "";
    if (!text.trim()) {
      findingsEl.innerHTML = '<div class="vd-mt-empty">Paste text or load the sample to begin.</div>';
      scoreNum.textContent = "—";
      scoreNum.style.color = "";
      verdictEl.textContent = "Awaiting scan";
      verdictEl.style.color = "";
      metaEl.textContent = "No document scanned yet.";
      ringFill.setAttribute("stroke-dashoffset", "402");
      ringFill.setAttribute("stroke", "#2E5A44");
      lastReport = "";
      setStatus("Ready · 0 bytes uploaded", false);
      return;
    }

    var found = [];
    var seen = {};
    PATTERNS.forEach(function (p) {
      var m;
      p.re.lastIndex = 0;
      while ((m = p.re.exec(text)) !== null) {
        var key = p.id + "::" + m[0].toLowerCase();
        if (seen[key]) continue;
        seen[key] = true;
        found.push({ label: p.label, sev: p.sev, match: m[0].trim() });
        if (m.index === p.re.lastIndex) p.re.lastIndex++;
      }
    });

    var hasDob = found.some(function (f) {
      return f.label === "Date of Birth";
    });
    if (hasDob) {
      found = found.filter(function (f) {
        return f.label !== "Standalone Date (possible DOB)";
      });
    }

    var weight = { high: 18, warn: 9, low: 4 };
    var penalty = 0;
    found.forEach(function (f) {
      penalty += weight[f.sev] || 5;
    });
    var score = Math.max(0, Math.min(100, 100 - penalty));

    var color = score >= 80 ? "#0E5A3C" : score >= 50 ? "#B45309" : "#B42318";
    var verdict =
      score >= 80
        ? "Low risk — review recommended"
        : score >= 50
          ? "Moderate risk — redact before filing"
          : "High risk — do not release as-is";

    scoreNum.textContent = String(score);
    scoreNum.style.color = color;
    verdictEl.textContent = verdict;
    verdictEl.style.color = color;
    metaEl.textContent =
      found.length +
      " potential issue" +
      (found.length === 1 ? "" : "s") +
      " across " +
      text.length +
      " characters.";

    var circ = 2 * Math.PI * 64;
    ringFill.setAttribute("stroke", color);
    ringFill.setAttribute("stroke-dasharray", circ.toFixed(1));
    ringFill.setAttribute("stroke-dashoffset", (circ * (1 - score / 100)).toFixed(1));

    if (found.length === 0) {
      findingsEl.innerHTML =
        '<div class="vd-mt-empty">No PII patterns detected. Still verify manually before release.</div>';
    } else {
      var order = { high: 0, warn: 1, low: 2 };
      found.sort(function (a, b) {
        return order[a.sev] - order[b.sev];
      });
      findingsEl.innerHTML = found
        .map(function (f) {
          var cls = f.sev === "high" ? " is-high" : f.sev === "low" ? " is-low" : "";
          var tag = f.sev === "high" ? "High" : f.sev === "warn" ? "Review" : "Low";
          return (
            '<div class="vd-mt-finding' +
            cls +
            '"><span class="vd-mt-sev">' +
            tag +
            '</span><div class="vd-mt-finding-body"><strong>' +
            esc(f.label) +
            "</strong><code>" +
            esc(f.match) +
            "</code></div></div>"
          );
        })
        .join("");
    }

    lastReport = buildReport(score, verdict, found, text.length);
    setStatus("Readiness " + score + "/100 · " + found.length + " finding(s)", false);
  }

  function fallbackCopy() {
    var ta = document.createElement("textarea");
    ta.value = lastReport;
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      setStatus("Report copied to clipboard", false);
    } catch (e) {
      setStatus("Copy unavailable — use Download Report", true);
    }
    document.body.removeChild(ta);
  }

  var scanBtn = document.getElementById("mt-foia-scan");
  var sampleBtn = document.getElementById("mt-foia-sample");
  var copyBtn = document.getElementById("mt-foia-copy");
  var dlBtn = document.getElementById("mt-foia-dl");
  var clearBtn = document.getElementById("mt-foia-clear");

  if (scanBtn) scanBtn.addEventListener("click", scan);
  if (sampleBtn) {
    sampleBtn.addEventListener("click", function () {
      input.value = SAMPLE;
      scan();
    });
  }
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      if (!lastReport) {
        setStatus("Run a scan first", true);
        return;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(lastReport).then(
          function () {
            setStatus("Report copied to clipboard", false);
          },
          fallbackCopy
        );
      } else {
        fallbackCopy();
      }
    });
  }
  if (dlBtn) {
    dlBtn.addEventListener("click", function () {
      if (!lastReport) {
        setStatus("Run a scan first", true);
        return;
      }
      var blob = new Blob([lastReport], { type: "text/plain;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = "vergedocs-foia-risk-report.txt";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 1000);
      setStatus("Downloaded vergedocs-foia-risk-report.txt", false);
    });
  }
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      input.value = "";
      scan();
      input.focus();
    });
  }

  var debounceTimer = null;
  input.addEventListener("input", function () {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(scan, 300);
  });
})();
