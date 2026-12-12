/* VergeDocs Browser-Local PCI-DSS Credit Card & IBAN Luhn Scrubber
 * 100% client-side in browser RAM — zero network calls.
 */
(function () {
  "use strict";

  var inputEl = document.getElementById("mt-luhn-input");
  var sampleBtn = document.getElementById("mt-luhn-sample");
  var scrubBtn = document.getElementById("mt-luhn-scrub");
  var copyBtn = document.getElementById("mt-luhn-copy");
  var downloadBtn = document.getElementById("mt-luhn-dl");
  var clearBtn = document.getElementById("mt-luhn-clear");
  var resultContent = document.getElementById("mt-luhn-output");
  var resultStats = document.getElementById("mt-luhn-stats");
  var statusEl = document.getElementById("mt-luhn-status");
  if (!inputEl || !resultContent || !resultStats) return;

  var lastScrubbedText = "";

  function setStatus(msg, isError) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.classList.toggle("is-error", Boolean(isError));
  }

  function luhnCheck(numStr) {
    var digits = numStr.replace(/\D/g, "");
    if (digits.length < 13 || digits.length > 19) return false;
    var sum = 0;
    var alternate = false;
    for (var i = digits.length - 1; i >= 0; i--) {
      var n = parseInt(digits[i], 10);
      if (alternate) {
        n *= 2;
        if (n > 9) n -= 9;
      }
      sum += n;
      alternate = !alternate;
    }
    return sum % 10 === 0;
  }

  function ibanCheck(ibanStr) {
    var clean = ibanStr.replace(/\s+/g, "").toUpperCase();
    if (clean.length < 15 || clean.length > 34) return false;
    if (!/^[A-Z]{2}\d{2}[A-Z0-9]+$/.test(clean)) return false;
    var checkDigits = parseInt(clean.slice(2, 4), 10);
    if (checkDigits < 2 || checkDigits > 98) return false;
    var rearranged = clean.slice(4) + clean.slice(0, 4);
    var numeric = "";
    for (var i = 0; i < rearranged.length; i++) {
      var ch = rearranged[i];
      if (/[A-Z]/.test(ch)) {
        numeric += String(ch.charCodeAt(0) - 55);
      } else {
        numeric += ch;
      }
    }
    try {
      var mod = BigInt(numeric) % 97n;
      return mod === 1n;
    } catch (e) {
      return false;
    }
  }

  function maskCardNumber(digits) {
    if (digits.length <= 10) {
      return "*".repeat(Math.max(0, digits.length - 4)) + digits.slice(-4);
    }
    return digits.slice(0, 6) + "*".repeat(digits.length - 10) + digits.slice(-4);
  }

  function maskIBAN(iban) {
    var clean = iban.replace(/\s+/g, "").toUpperCase();
    if (clean.length <= 8) {
      return "*".repeat(Math.max(0, clean.length - 4)) + clean.slice(-4);
    }
    return clean.slice(0, 4) + "*".repeat(clean.length - 8) + clean.slice(-4);
  }

  function scrubText(text) {
    if (!text || !text.trim()) {
      return { output: "", stats: { cards: 0, ibans: 0, total: 0 } };
    }

    var ibanRegex = /\b[A-Z]{2}\d{2}(?:[ \t]?[A-Z0-9]){11,30}\b/gi;
    var cardRegex = /\b(?:\d[ -]*?){13,19}\b/g;

    var stats = { cards: 0, ibans: 0, total: 0 };
    var output = text;

    output = output.replace(ibanRegex, function (match) {
      var clean = match.replace(/\s+/g, "");
      if (ibanCheck(clean)) {
        stats.ibans++;
        stats.total++;
        return "[IBAN: " + maskIBAN(clean) + "]";
      }
      return match;
    });

    output = output.replace(cardRegex, function (match) {
      var digits = match.replace(/\D/g, "");
      if (digits.length >= 13 && digits.length <= 19 && luhnCheck(digits)) {
        stats.cards++;
        stats.total++;
        return "[CARD: " + maskCardNumber(digits) + "]";
      }
      return match;
    });

    return { output: output, stats: stats };
  }

  function renderResult(scrubbed, stats) {
    if (!scrubbed || scrubbed.trim() === "") {
      resultContent.innerHTML =
        '<span class="vd-mt-empty">No data processed yet. Paste text or load sample data.</span>';
      resultStats.textContent = "0 cards · 0 IBANs";
      lastScrubbedText = "";
      return;
    }

    var escaped = scrubbed
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");

    var highlighted = escaped
      .replace(/\[CARD: ([^\]]+)\]/g, '<span class="vd-mt-masked">[CARD: $1]</span>')
      .replace(/\[IBAN: ([^\]]+)\]/g, '<span class="vd-mt-masked">[IBAN: $1]</span>');

    resultContent.innerHTML = highlighted;
    resultStats.textContent =
      stats.cards +
      " card" +
      (stats.cards !== 1 ? "s" : "") +
      " · " +
      stats.ibans +
      " IBAN" +
      (stats.ibans !== 1 ? "s" : "");
    lastScrubbedText = scrubbed;
  }

  if (sampleBtn) {
    sampleBtn.addEventListener("click", function () {
      var sample = [
        "Customer payment details:",
        "Card 1: 4532015112830366 (valid Luhn)",
        "Card 2: 5500 0055 5555 5559 (valid Luhn)",
        "Card 3: 1234 5678 9012 3456 (invalid Luhn)",
        "IBAN 1: DE89370400440532013000 (valid)",
        "IBAN 2: GB29 NWBK 6016 1331 9268 19 (valid)",
        "IBAN 3: FR14 2004 1010 0505 0001 3M02 606 (valid)",
        "Invalid IBAN: XX00 1234 5678 9012 3456 78",
        "Mixed: 378282246310005 and DE44 5001 0517 5407 3249 31"
      ].join("\n");
      inputEl.value = sample;
      var res = scrubText(sample);
      renderResult(res.output, res.stats);
      setStatus("Sample loaded — scrubbed " + res.stats.total + " valid payment number(s)", false);
    });
  }

  if (scrubBtn) {
    scrubBtn.addEventListener("click", function () {
      var text = inputEl.value;
      if (!text.trim()) {
        setStatus("Paste text or load sample data first", true);
        return;
      }
      var res = scrubText(text);
      renderResult(res.output, res.stats);
      if (res.stats.total === 0) {
        setStatus("No Luhn-valid cards or mod-97 IBANs found", false);
      } else {
        setStatus("Scrubbed " + res.stats.total + " valid payment number(s) locally", false);
      }
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      inputEl.value = "";
      renderResult("", { cards: 0, ibans: 0, total: 0 });
      setStatus("Ready · 0 bytes uploaded", false);
      inputEl.focus();
    });
  }

  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      if (!lastScrubbedText) {
        setStatus("Nothing to copy — run Validate & Scrub first", true);
        return;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(lastScrubbedText).then(
          function () {
            setStatus("Scrubbed output copied", false);
          },
          function () {
            var ta = document.createElement("textarea");
            ta.value = lastScrubbedText;
            document.body.appendChild(ta);
            ta.select();
            document.execCommand("copy");
            document.body.removeChild(ta);
            setStatus("Scrubbed output copied", false);
          }
        );
      } else {
        var ta = document.createElement("textarea");
        ta.value = lastScrubbedText;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        setStatus("Scrubbed output copied", false);
      }
    });
  }

  if (downloadBtn) {
    downloadBtn.addEventListener("click", function () {
      if (!lastScrubbedText) {
        setStatus("Nothing to download — run Validate & Scrub first", true);
        return;
      }
      var blob = new Blob([lastScrubbedText], { type: "text/plain;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = "vergedocs-luhn-scrubbed.txt";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 500);
      setStatus("Downloaded vergedocs-luhn-scrubbed.txt", false);
    });
  }
})();
