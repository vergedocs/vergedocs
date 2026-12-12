/* VergeDocs Browser-Local SSN, EIN & ITIN Redactor
 * 100% client-side in browser RAM — zero network calls.
 */
(function () {
  "use strict";

  var inputEl = document.getElementById("mt-ssn-input");
  var outputEl = document.getElementById("mt-ssn-output");
  var auditEl = document.getElementById("mt-ssn-audit");
  var statusEl = document.getElementById("mt-ssn-status");
  if (!inputEl || !outputEl || !auditEl) return;

  var sSSN = document.getElementById("mt-ssn-count");
  var sEIN = document.getElementById("mt-ein-count");
  var sITIN = document.getElementById("mt-itin-count");
  var sTotal = document.getElementById("mt-total-count");

  var counts = { ssn: 0, ein: 0, itin: 0 };

  var RE_SSN = /\b(?!000|666|9\d\d)\d{3}[- ]?\d{2}[- ]?\d{4}\b/g;
  var RE_EIN = /\b\d{2}-\d{7}\b/g;
  var RE_ITIN = /\b9\d{2}[- ]?(?:7[0-9]|8[0-8]|9[0-2]|9[4-9])[- ]?\d{4}\b/g;

  function maskSSN(m) {
    return "XXX-XX-" + m.replace(/\D/g, "").slice(-4);
  }

  function maskEIN(m) {
    return "XX-XXX" + m.replace(/\D/g, "").slice(-4);
  }

  function maskITIN(m) {
    return "XXX-XX-" + m.replace(/\D/g, "").slice(-4);
  }

  function setStatus(msg, isError) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.classList.toggle("is-error", Boolean(isError));
  }

  function redact(text) {
    counts = { ssn: 0, ein: 0, itin: 0 };
    var out = text;
    // ITIN first (starts with 9) so it is counted separately from SSN
    out = out.replace(RE_ITIN, function (m) {
      counts.itin++;
      return maskITIN(m);
    });
    out = out.replace(RE_EIN, function (m) {
      counts.ein++;
      return maskEIN(m);
    });
    out = out.replace(RE_SSN, function (m) {
      counts.ssn++;
      return maskSSN(m);
    });
    return out;
  }

  function updateStats() {
    if (sSSN) sSSN.textContent = String(counts.ssn);
    if (sEIN) sEIN.textContent = String(counts.ein);
    if (sITIN) sITIN.textContent = String(counts.itin);
    if (sTotal) sTotal.textContent = String(counts.ssn + counts.ein + counts.itin);
  }

  function renderAudit() {
    var total = counts.ssn + counts.ein + counts.itin;
    if (total === 0) {
      auditEl.innerHTML =
        '<span class="vd-mt-audit-clean">No SSN, EIN, or ITIN patterns detected. Output matches input.</span>';
      return;
    }
    auditEl.innerHTML =
      'Redaction complete — <span class="vd-mt-audit-hit">' +
      total +
      '</span> identifier(s) masked: <span class="vd-mt-audit-hit">' +
      counts.ssn +
      '</span> SSN, <span class="vd-mt-audit-hit">' +
      counts.ein +
      '</span> EIN, <span class="vd-mt-audit-hit">' +
      counts.itin +
      "</span> ITIN. Processed locally in browser RAM.";
  }

  function render() {
    var src = inputEl.value;
    if (!src.trim()) {
      outputEl.value = "";
      counts = { ssn: 0, ein: 0, itin: 0 };
      updateStats();
      auditEl.textContent = "Audit summary will appear here after redaction.";
      setStatus("Ready · 0 bytes uploaded", false);
      return;
    }
    outputEl.value = redact(src);
    updateStats();
    renderAudit();
    var total = counts.ssn + counts.ein + counts.itin;
    setStatus("Masked " + total + " identifier(s) locally", false);
  }

  function download(filename, content, mime) {
    var blob = new Blob([content], { type: mime || "text/plain;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  function fallbackCopy() {
    outputEl.removeAttribute("readonly");
    outputEl.select();
    try {
      document.execCommand("copy");
      setStatus("Copied redacted output", false);
    } catch (e) {
      setStatus("Copy unavailable — use Download", true);
    }
    outputEl.setAttribute("readonly", "readonly");
    if (window.getSelection) window.getSelection().removeAllRanges();
  }

  var redactBtn = document.getElementById("mt-ssn-redact");
  var sampleBtn = document.getElementById("mt-ssn-sample");
  var clearBtn = document.getElementById("mt-ssn-clear");
  var copyBtn = document.getElementById("mt-ssn-copy");
  var txtBtn = document.getElementById("mt-ssn-dl-txt");
  var csvBtn = document.getElementById("mt-ssn-dl-csv");

  if (redactBtn) redactBtn.addEventListener("click", render);

  if (sampleBtn) {
    sampleBtn.addEventListener("click", function () {
      inputEl.value =
        "Vendor A — Account 01\n" +
        "Primary SSN: 123-45-6789\n" +
        "Backup SSN: 456 78 9012\n" +
        "Federal EIN: 12-3456789\n" +
        "ITIN on file: 912-70-1234\n" +
        "Northwind Supply Co, EIN 98-7654321\n" +
        "Patient #4021, SSN 321-54-9876\n" +
        "CSV row: Account 02,555-12-3456,87-6543210,912-88-4321";
      render();
      setStatus("Sample loaded & redacted locally", false);
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      inputEl.value = "";
      render();
      inputEl.focus();
    });
  }

  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var txt = outputEl.value;
      if (!txt) {
        setStatus("Nothing to copy yet", true);
        return;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(
          function () {
            setStatus("Copied redacted output", false);
          },
          fallbackCopy
        );
      } else {
        fallbackCopy();
      }
    });
  }

  if (txtBtn) {
    txtBtn.addEventListener("click", function () {
      if (!outputEl.value) {
        setStatus("Nothing to download yet", true);
        return;
      }
      download("vergedocs-redacted.txt", outputEl.value, "text/plain;charset=utf-8");
      setStatus("Downloaded vergedocs-redacted.txt", false);
    });
  }

  if (csvBtn) {
    csvBtn.addEventListener("click", function () {
      if (!outputEl.value) {
        setStatus("Nothing to download yet", true);
        return;
      }
      download("vergedocs-redacted.csv", outputEl.value, "text/csv;charset=utf-8");
      setStatus("Downloaded vergedocs-redacted.csv", false);
    });
  }

  inputEl.addEventListener("input", render);
})();
