/* VergeDocs Browser-Local JSON & API Log Secret Sanitizer
 * 100% client-side in browser RAM — zero network calls.
 */
(function () {
  "use strict";

  var inputArea = document.getElementById("mt-json-input");
  var outputArea = document.getElementById("mt-json-output");
  var sanitizeBtn = document.getElementById("mt-json-sanitize");
  var sampleBtn = document.getElementById("mt-json-sample");
  var copyBtn = document.getElementById("mt-json-copy");
  var downloadBtn = document.getElementById("mt-json-dl");
  var clearBtn = document.getElementById("mt-json-clear");
  var statusMsg = document.getElementById("mt-json-status");
  var inputSize = document.getElementById("mt-json-in-size");
  var outputSize = document.getElementById("mt-json-out-size");
  if (!inputArea || !outputArea) return;

  function updateCharCounts() {
    if (inputSize) inputSize.textContent = inputArea.value.length + " chars";
    if (outputSize) outputSize.textContent = outputArea.value.length + " chars";
  }

  function setStatus(text, isError) {
    if (!statusMsg) return;
    statusMsg.textContent = text;
    statusMsg.classList.toggle("is-error", Boolean(isError));
  }

  function sanitizeString(str, key) {
    if (typeof str !== "string") return str;
    var result = str;

    // 1. Bearer tokens
    result = result.replace(/(Bearer\s+)([A-Za-z0-9\-._~+/]+=*)/gi, function (_, prefix) {
      return prefix + "***REDACTED***";
    });

    // 2. Inline API keys / auth tokens
    result = result.replace(
      /((?:api[_-]?key|apikey|access[_-]?key|secret[_-]?key|token|auth[_-]?token)\s*[:=]\s*["']?)([A-Za-z0-9\-._~+/]{8,})/gi,
      function (_, prefix) {
        return prefix + "***REDACTED***";
      }
    );

    // 3. Email addresses
    result = result.replace(/([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})/g, "***EMAIL***");

    // 4. SSNs
    result = result.replace(/\b\d{3}[-.\s]?\d{2}[-.\s]?\d{4}\b/g, "***SSN***");

    // 5. Values under sensitive keys
    var sensitiveKeyPattern = /(token|secret|key|auth|password|credential|ssn|email)/i;
    if (sensitiveKeyPattern.test(key || "") && result.length > 6 && result.indexOf("***") === -1) {
      if (/^[A-Za-z0-9\-._~+/=!@#$%^&*]{8,}$/.test(result)) {
        return "***REDACTED***";
      }
    }

    return result;
  }

  function sanitizeValue(value, key) {
    if (value === null || value === undefined) return value;
    if (Array.isArray(value)) {
      return value.map(function (item) {
        return sanitizeValue(item, key);
      });
    }
    if (typeof value === "object") {
      var out = {};
      Object.keys(value).forEach(function (k) {
        out[k] = sanitizeValue(value[k], k);
      });
      return out;
    }
    if (typeof value === "string") {
      return sanitizeString(value, key || "");
    }
    return value;
  }

  function performSanitize() {
    var rawInput = inputArea.value.trim();
    if (!rawInput) {
      outputArea.value = "";
      updateCharCounts();
      setStatus("Paste JSON or log lines first", true);
      return;
    }

    var parsed;
    try {
      parsed = JSON.parse(rawInput);
    } catch (e) {
      outputArea.value = sanitizeString(rawInput, "");
      updateCharCounts();
      setStatus("Sanitized as plain-text log (non-JSON input)", false);
      return;
    }

    var sanitized = sanitizeValue(parsed, "");
    try {
      outputArea.value = JSON.stringify(sanitized, null, 2);
    } catch (e) {
      outputArea.value = "Error formatting sanitized JSON output.";
    }
    updateCharCounts();
    setStatus("Sanitized JSON recursively in browser RAM", false);
  }

  function loadSample() {
    var sample = {
      timestamp: "2026-12-12T14:32:10Z",
      level: "INFO",
      service: "auth-service",
      request: {
        method: "POST",
        path: "/api/v1/login",
        headers: {
          Authorization: "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhY2NvdW50LTAxIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
          "X-Api-Key": "vd_sample_key_4eC39HqLyjWDarjt",
          "Content-Type": "application/json"
        },
        body: {
          email: "account-01@northwind-supply.example",
          password: "ExamplePassword123!",
          ssn: "123-45-6789",
          api_key: "a1b2c3d4e5f6g7h8i9j0",
          token: "tok_9x8y7z6w5v4u3t2s1r0q",
          nested: {
            email: "ops@vendor-a.example",
            auth_token: "Bearer abcdef1234567890"
          }
        }
      },
      response: {
        status: 200,
        body: {
          user_id: "usr_789",
          email: "account-01@northwind-supply.example",
          ssn_last4: "6789",
          session_token: "sess_eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9_sample_token"
        }
      }
    };
    inputArea.value = JSON.stringify(sample, null, 2);
    updateCharCounts();
    performSanitize();
    setStatus("Sample JSON loaded & sanitized locally", false);
  }

  function copyResult() {
    var text = outputArea.value;
    if (!text) {
      setStatus("Nothing to copy yet", true);
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function () {
          setStatus("Copied sanitized output", false);
        },
        function () {
          outputArea.select();
          document.execCommand("copy");
          setStatus("Copied sanitized output", false);
        }
      );
    } else {
      outputArea.select();
      document.execCommand("copy");
      setStatus("Copied sanitized output", false);
    }
  }

  function downloadResult() {
    var text = outputArea.value;
    if (!text) {
      setStatus("Nothing to download yet", true);
      return;
    }
    var blob = new Blob([text], { type: "application/json;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = "vergedocs-sanitized-log.json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 500);
    setStatus("Downloaded vergedocs-sanitized-log.json", false);
  }

  if (sanitizeBtn) sanitizeBtn.addEventListener("click", performSanitize);
  if (sampleBtn) sampleBtn.addEventListener("click", loadSample);
  if (copyBtn) copyBtn.addEventListener("click", copyResult);
  if (downloadBtn) downloadBtn.addEventListener("click", downloadResult);
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      inputArea.value = "";
      outputArea.value = "";
      updateCharCounts();
      setStatus("Ready · 0 bytes uploaded", false);
      inputArea.focus();
    });
  }

  inputArea.addEventListener("input", updateCharCounts);
  inputArea.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      performSanitize();
    }
  });

  updateCharCounts();
})();
