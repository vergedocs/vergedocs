/* VergeDocs Browser-Local Reversible Support-Log PII Anonymizer
 * 100% client-side in browser RAM — zero network calls.
 */
(function () {
  "use strict";

  var input = document.getElementById("mt-anon-input");
  var output = document.getElementById("mt-anon-output");
  var mappingEl = document.getElementById("mt-anon-mapping");
  var statusEl = document.getElementById("mt-anon-status");
  if (!input || !output || !mappingEl) return;

  var cEmail = document.getElementById("mt-anon-emails");
  var cPhone = document.getElementById("mt-anon-phones");
  var cIp = document.getElementById("mt-anon-ips");

  var counters = { email: 0, phone: 0, ip: 0 };
  var map = {};

  var SAMPLE = [
    "Ticket #4021 — Customer reports login failure.",
    "Contact: support@northwindsupply.co / backup: ops-team@northwindsupply.co",
    "Callback number: +1 (555) 010-4477 or 555.010.9932",
    "Client IP observed: 203.0.113.42 and 198.51.100.7",
    "Vendor A escalation: billing@vendor-a.example",
    "Internal note: Account 01 flagged, retry from 192.0.2.15",
    "Patient #4021 verified via phone 555-010-2210",
    "No further action required."
  ].join("\n");

  function setStatus(msg, isError) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.classList.toggle("is-error", Boolean(isError));
  }

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function tokenFor(kind, original) {
    for (var t in map) {
      if (Object.prototype.hasOwnProperty.call(map, t) && map[t] === original) {
        return t;
      }
    }
    counters[kind]++;
    var label = kind === "email" ? "EMAIL" : kind === "phone" ? "PHONE" : "IP";
    var tok = "[" + label + "_" + pad(counters[kind]) + "]";
    map[tok] = original;
    return tok;
  }

  function anonymize(text) {
    counters = { email: 0, phone: 0, ip: 0 };
    map = {};

    var emailRe = /[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}/g;
    var ipRe = /\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b/g;
    var phoneRe = /(?:\+?\d{1,3}[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]?\d{3}[\s.\-]?\d{4}\b/g;

    var out = text.replace(emailRe, function (m) {
      return tokenFor("email", m);
    });
    out = out.replace(ipRe, function (m) {
      return tokenFor("ip", m);
    });
    out = out.replace(phoneRe, function (m) {
      return tokenFor("phone", m);
    });
    return out;
  }

  function updateStats() {
    if (cEmail) cEmail.textContent = String(counters.email);
    if (cPhone) cPhone.textContent = String(counters.phone);
    if (cIp) cIp.textContent = String(counters.ip);
  }

  function render() {
    var text = input.value;
    if (!text.trim()) {
      output.value = "";
      mappingEl.value = "";
      counters = { email: 0, phone: 0, ip: 0 };
      map = {};
      updateStats();
      setStatus("Ready · 0 bytes uploaded", false);
      return;
    }
    output.value = anonymize(text);
    mappingEl.value = JSON.stringify(map, null, 2);
    updateStats();
    var total = counters.email + counters.phone + counters.ip;
    setStatus("Tokenized " + total + " unique identifier(s) locally", false);
  }

  function fallbackCopy(text, msg) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      setStatus(msg, false);
    } catch (e) {
      setStatus("Copy unavailable — use Download", true);
    }
    document.body.removeChild(ta);
  }

  function copyText(text, msg) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function () {
          setStatus(msg, false);
        },
        function () {
          fallbackCopy(text, msg);
        }
      );
    } else {
      fallbackCopy(text, msg);
    }
  }

  var btnAnon = document.getElementById("mt-anon-run");
  var btnSample = document.getElementById("mt-anon-sample");
  var btnClear = document.getElementById("mt-anon-clear");
  var btnCopy = document.getElementById("mt-anon-copy");
  var btnDownload = document.getElementById("mt-anon-dl");

  if (btnAnon) btnAnon.addEventListener("click", render);

  if (btnSample) {
    btnSample.addEventListener("click", function () {
      input.value = SAMPLE;
      render();
      setStatus("Sample loaded & anonymized locally", false);
    });
  }

  if (btnClear) {
    btnClear.addEventListener("click", function () {
      input.value = "";
      render();
      input.focus();
    });
  }

  if (btnCopy) {
    btnCopy.addEventListener("click", function () {
      if (!output.value) {
        setStatus("Nothing to copy yet", true);
        return;
      }
      copyText(output.value, "Anonymized output copied");
    });
  }

  if (btnDownload) {
    btnDownload.addEventListener("click", function () {
      if (!mappingEl.value) {
        setStatus("No mapping generated yet", true);
        return;
      }
      var blob = new Blob([mappingEl.value], { type: "application/json;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = "vergedocs-pii-mapping.json";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 1000);
      setStatus("Downloaded vergedocs-pii-mapping.json", false);
    });
  }

  input.addEventListener("input", render);
})();
