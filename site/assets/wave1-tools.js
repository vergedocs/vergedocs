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
    DC: 1, PR: 1, VI: 1, GU: 1, AS: 1, MP: 1, AA: 1, AE: 1, AP: 1
  };

  var RETURN_TYPE_LABELS = {
    "NE": "1099-NEC",
    "A": "1099-MISC",
    "6": "1099-INT",
    "1": "1099-DIV",
    "B": "1099-B",
    "R": "1099-R",
    "S": "1099-S",
    "7": "1099-K"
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
    var val = (Number(cents) || 0) / 100;
    return "$" + val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function formatBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(2) + " MB";
  }

  function csvCell(v) {
    var s = String(v == null ? "" : v);
    if (/[",\r\n]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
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
     * Intentionally includes 2 pre-flight errors so buyers see the validator catch them:
     *   - Payee #3: Truncated 8-digit TIN ("99004128") — classic Excel/ERP zero-strip bug
     *   - Payee #5: Invalid USPS state code ("XX") — causes immediate IRS IRIS rejection
     */
    var payees = [
      { tinType: "1", tin: "990014821", acct: "VEND-1042", ctrl: "NORT", name: "NORTHSTAR CIVIL SURVEY LLC", addr: "410 CONGRESS ST STE 400", city: "BOSTON", state: "MA", zip: "02108", box1: 4850000, box4: 0 },
      { tinType: "2", tin: "800128842", acct: "CONT-2019", ctrl: "VANC", name: "ELENA VANCE CONSULTING", addr: "84 FEDERAL ST", city: "HOBOKEN", state: "NJ", zip: "07030", box1: 1940050, box4: 465612 },
      { tinType: "1", tin: "99004128",  acct: "VEND-1088", ctrl: "CASC", name: "CASCADE FIELD SURVEYING LLC", addr: "1120 NW FLANDERS ST", city: "PORTLAND", state: "OR", zip: "97209", box1: 3125000, box4: 0 },
      { tinType: "2", tin: "800245179", acct: "CONT-2084", ctrl: "CHEN", name: "MARCUS CHEN STRUCTURAL PE", addr: "19 STATE ST", city: "HARTFORD", state: "CT", zip: "06103", box1: 1485000, box4: 0 },
      { tinType: "1", tin: "990035904", acct: "VEND-1155", ctrl: "HARB", name: "HARBORVIEW ELECTRICAL SUPPLY", addr: "225 WATER ST", city: "NEWARK", state: "XX", zip: "07102", box1: 6280000, box4: 0 },
      { tinType: "1", tin: "990051203", acct: "VEND-1190", ctrl: "PINE", name: "PINECREST GEOTECH SERVICES INC", addr: "88 COMMERCIAL ST", city: "PORTLAND", state: "ME", zip: "04101", box1: 2745000, box4: 0 },
      { tinType: "2", tin: "800319402", acct: "CONT-2114", ctrl: "PATEL", name: "PRIYA PATEL COMPLIANCE CPA", addr: "300 ELM ST", city: "MANCHESTER", state: "NH", zip: "03101", box1: 1890000, box4: 0 },
      { tinType: "1", tin: "990063418", acct: "VEND-1212", ctrl: "ALDE", name: "ALDERBROOK RIGGING & CRANE LLC", addr: "512 MARKET ST", city: "TACOMA", state: "WA", zip: "98402", box1: 5412500, box4: 0 },
      { tinType: "1", tin: "990074192", acct: "VEND-1248", ctrl: "SUMM", name: "SUMMIT THERMAL INSPECTION INC", addr: "740 17TH ST STE 900", city: "DENVER", state: "CO", zip: "80202", box1: 2260000, box4: 0 },
      { tinType: "2", tin: "800482195", acct: "CONT-2160", ctrl: "SOTO", name: "DAVID SOTO CONTROLS ENGINEER", addr: "1450 CONGRESS AVE", city: "AUSTIN", state: "TX", zip: "78701", box1: 3180000, box4: 0 },
      { tinType: "1", tin: "990081560", acct: "VEND-1291", ctrl: "REDB", name: "REDBRIDGE SAFETY AUDITORS LLC", addr: "101 N TRYON ST", city: "CHARLOTTE", state: "NC", zip: "28246", box1: 1640000, box4: 0 },
      { tinType: "1", tin: "990092347", acct: "VEND-1305", ctrl: "IRON", name: "IRONWOOD ENVIRONMENTAL LABS", addr: "2100 POWELL ST", city: "EMERYVILLE", state: "CA", zip: "94608", box1: 3665000, box4: 0 }
    ];

    var totalBox1 = payees.reduce(function (a, p) { return a + p.box1; }, 0);
    var totalBox4 = payees.reduce(function (a, p) { return a + p.box4; }, 0);

    var recT = makeFixedRecord(750, [
      [1, 1, "T"],
      [2, 4, "2026"],
      [7, 9, "990090001"],
      [16, 5, "9Z401"],
      [30, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [160, 40, "BOSTON"],
      [200, 2, "MA"],
      [202, 9, "02116"],
      [296, 8, String(payees.length), "0", true],
      [304, 40, "AP COMPLIANCE"],
      [344, 15, "6175550199"],
      [500, 8, "00000001"]
    ]);

    var recA = makeFixedRecord(750, [
      [1, 1, "A"],
      [2, 4, "2026"],
      [12, 9, "990090001"],
      [21, 4, "MERI"],
      [26, 2, "NE"],
      [53, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [175, 40, "BOSTON"],
      [215, 2, "MA"],
      [217, 9, "02116"],
      [500, 8, "00000002"]
    ]);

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
        [248, 40, p.name],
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
      return { valid: false, reason: "Repeating digits (" + clean + ")" };
    }
    if (tinType === "2") {
      var prefix = clean.slice(0, 3);
      if (prefix === "000" || prefix === "666") {
        return { valid: false, reason: "Invalid SSN area prefix (" + prefix + ")" };
      }
      if (clean.slice(3, 5) === "00" || clean.slice(5) === "0000") {
        return { valid: false, reason: "Invalid zero SSN group/serial" };
      }
    } else if (clean.slice(0, 2) === "00") {
      return { valid: false, reason: "Invalid EIN prefix (00)" };
    }
    return { valid: true, reason: "" };
  }

  function maskTin(rawTin, tinType) {
    var clean = String(rawTin || "").replace(/[^0-9]/g, "");
    if (clean.length !== 9) {
      return "INVALID (" + clean.length + " digits)";
    }
    var last4 = clean.slice(5);
    return tinType === "1" ? "**-***" + last4 : "***-**-" + last4;
  }

  function parseFireText(text, filename) {
    var t0 = performance.now();
    var normalized = String(text || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    var rawLines = normalized.split("\n").filter(function (l) { return l.trim().length > 0; });
    var records = [];

    if (rawLines.length === 1 && rawLines[0].length >= 1500 && rawLines[0].length % 750 === 0) {
      for (var i = 0; i < rawLines[0].length; i += 750) {
        records.push(rawLines[0].slice(i, i + 750));
      }
    } else {
      records = rawLines;
    }

    function slice1(line, pos1, len) {
      return line.slice(pos1 - 1, pos1 - 1 + len);
    }

    var counts = { T: 0, A: 0, B: 0, C: 0, F: 0 };
    var taxYear = "";
    var payerName = "";
    var formTypesMap = {};
    var activeFormType = "1099-NEC";
    var payees = [];
    var cTotals = { count: 0, box1Cents: 0, box4Cents: 0, present: false };
    var sumBox1 = 0;
    var sumBox4 = 0;
    var non750Count = 0;

    records.forEach(function (line, lineIdx) {
      var rtype = line.charAt(0).toUpperCase();
      if (line.length !== 750) non750Count++;
      if (counts[rtype] !== undefined) counts[rtype]++;

      if (rtype === "T") {
        var tyT = slice1(line, 2, 4).trim();
        if (tyT) taxYear = tyT;
      } else if (rtype === "A") {
        var tyA = slice1(line, 2, 4).trim();
        if (tyA) taxYear = tyA;
        var retCode = slice1(line, 26, 2).trim().toUpperCase();
        activeFormType = RETURN_TYPE_LABELS[retCode] || RETURN_TYPE_LABELS[retCode.charAt(0)] || "1099-NEC";
        formTypesMap[activeFormType] = true;
        var pName = slice1(line, 53, 40).trim();
        if (pName) payerName = pName;
      } else if (rtype === "B") {
        var tinType = slice1(line, 11, 1).trim() || "1";
        var rawTin = slice1(line, 12, 9).trim();
        var acct = slice1(line, 21, 20).trim();
        var box1 = parseInt(slice1(line, 55, 12).replace(/\D/g, "") || "0", 10) || 0;
        var box4 = parseInt(slice1(line, 91, 12).replace(/\D/g, "") || "0", 10) || 0;
        var name = slice1(line, 248, 40).trim() || ("Payee #" + (payees.length + 1));
        var addr = slice1(line, 368, 40).trim();
        var city = slice1(line, 448, 40).trim();
        var state = slice1(line, 488, 2).trim().toUpperCase();
        var zip = slice1(line, 490, 9).trim();
        var seq = slice1(line, 500, 8).trim() || String(lineIdx + 1);

        sumBox1 += box1;
        sumBox4 += box4;

        var tinCheck = validateTin(rawTin, tinType);
        var stateValid = !!USPS_STATES[state];
        var errors = [];
        if (!tinCheck.valid) errors.push("TIN: " + tinCheck.reason);
        if (!stateValid) errors.push("State: invalid code '" + (state || "blank") + "'");

        payees.push({
          rowNum: payees.length + 1,
          seq: seq.replace(/^0+/, "") || String(payees.length + 1),
          formType: activeFormType,
          acct: acct,
          name: name,
          tinType: tinType,
          maskedTin: maskTin(rawTin, tinType),
          tinValid: tinCheck.valid,
          tinReason: tinCheck.reason,
          addr: addr,
          city: city,
          state: state,
          stateValid: stateValid,
          zip: zip,
          box1Cents: box1,
          box4Cents: box4,
          errors: errors
        });
      } else if (rtype === "C") {
        cTotals.present = true;
        cTotals.count += parseInt(slice1(line, 2, 8).replace(/\D/g, "") || "0", 10) || 0;
        cTotals.box1Cents += parseInt(slice1(line, 16, 18).replace(/\D/g, "") || "0", 10) || 0;
        cTotals.box4Cents += parseInt(slice1(line, 70, 18).replace(/\D/g, "") || "0", 10) || 0;
      }
    });

    var formTypes = Object.keys(formTypesMap);
    if (!formTypes.length) formTypes = ["1099-NEC"];

    var tinErrors = payees.filter(function (p) { return !p.tinValid; });
    var stateErrors = payees.filter(function (p) { return !p.stateValid; });
    var tieOutPass = !cTotals.present || (cTotals.count === payees.length && cTotals.box1Cents === sumBox1 && cTotals.box4Cents === sumBox4);
    var batchCount = Math.max(1, Math.ceil(payees.length / 100));

    return {
      filename: filename,
      taxYear: taxYear || "2026",
      payerName: payerName || "Uploaded FIRE Payer",
      formTypes: formTypes,
      counts: counts,
      totalLines: records.length,
      payees: payees,
      sumBox1Cents: sumBox1,
      sumBox4Cents: sumBox4,
      cTotals: cTotals,
      tieOutPass: tieOutPass,
      batchCount: batchCount,
      tinErrors: tinErrors,
      stateErrors: stateErrors,
      non750Count: non750Count,
      parseMs: performance.now() - t0
    };
  }

  function buildMaskedIrisCsv(parsed) {
    var headers = [
      "Tax_Year", "Form_Type", "Payer_Name", "Payee_Account", "Payee_Name",
      "Payee_TIN_Masked_Preview", "Street_Address", "City", "State", "ZIP_Code",
      "Box_1_NEC_USD", "Box_4_Fed_Withheld_USD", "PreFlight_Audit"
    ];
    var previewRows = parsed.payees.slice(0, 5).map(function (p) {
      return [
        parsed.taxYear,
        p.formType,
        parsed.payerName,
        p.acct,
        p.name,
        p.maskedTin,
        p.addr,
        p.city,
        p.state,
        p.zip,
        (p.box1Cents / 100).toFixed(2),
        (p.box4Cents / 100).toFixed(2),
        p.errors.length ? "ERROR: " + p.errors.join("; ") : "PASS"
      ];
    });
    return [headers.map(csvCell).join(",")].concat(
      previewRows.map(function (row) { return row.map(csvCell).join(","); })
    ).join("\n");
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
    var previewNote = root.querySelector("[data-w1-preview-note]");
    var downloadBtn = root.querySelector("[data-w1-download-csv]");
    var timingEl = root.querySelector("[data-w1-timing]");

    var currentParsed = null;

    function renderParsed(parsed) {
      currentParsed = parsed;

      if (fileStatus) {
        fileStatus.textContent = parsed.filename + " · TY " + parsed.taxYear + " · " + parsed.payerName;
      }

      if (kpiMount) {
        kpiMount.innerHTML = [
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">Parsed Records</span>',
            '<span class="vd-w1-kpi-val">' + esc(parsed.payees.length) + ' Payees</span>',
            '<span class="vd-w1-kpi-sub">' + esc(parsed.totalLines) + ' FIRE lines (T:' + parsed.counts.T + ' A:' + parsed.counts.A + ' B:' + parsed.counts.B + ' C:' + parsed.counts.C + ' F:' + parsed.counts.F + ')</span>',
          '</div>',
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">Form Types Detected</span>',
            '<span class="vd-w1-kpi-val">' + esc(parsed.formTypes.join(" / ")) + '</span>',
            '<span class="vd-w1-kpi-sub">Tax Year ' + esc(parsed.taxYear) + ' Pub 1220</span>',
          '</div>',
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">Total Reported Dollars</span>',
            '<span class="vd-w1-kpi-val">' + esc(formatMoneyCents(parsed.sumBox1Cents)) + '</span>',
            '<span class="vd-w1-kpi-sub">Box 4 Withheld: ' + esc(formatMoneyCents(parsed.sumBox4Cents)) + '</span>',
          '</div>',
          '<div class="vd-w1-kpi">',
            '<span class="vd-w1-kpi-label">IRIS 100-Row Batches</span>',
            '<span class="vd-w1-kpi-val">' + esc(parsed.batchCount) + (parsed.batchCount === 1 ? " Batch" : " Batches") + '</span>',
            '<span class="vd-w1-kpi-sub">Auto-split at 100 rows / CSV</span>',
          '</div>'
        ].join("");
      }

      if (auditMount) {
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

        var tieTone = !parsed.cTotals.present ? "warn" : (parsed.tieOutPass ? "pass" : "fail");
        var tiePill = !parsed.cTotals.present ? "WARN" : (parsed.tieOutPass ? "PASS" : "MISMATCH");
        var tieDetail = !parsed.cTotals.present
          ? "No C-Record control trailer found in file; verify total " + formatMoneyCents(parsed.sumBox1Cents) + " against ERP ledger."
          : (parsed.tieOutPass
            ? "Sum(B-Record Box 1) " + formatMoneyCents(parsed.sumBox1Cents) + " matches C-Record control total across " + parsed.cTotals.count + " payees."
            : "Mismatch: B-Records total " + formatMoneyCents(parsed.sumBox1Cents) + " vs C-Record " + formatMoneyCents(parsed.cTotals.box1Cents) + ".");

        var totalErrors = parsed.tinErrors.length + parsed.stateErrors.length + (parsed.tieOutPass ? 0 : 1);
        var deadlineTone = totalErrors > 0 ? "warn" : "pass";
        var deadlinePill = totalErrors > 0 ? "ACTION REQ" : "READY";
        var deadlineDetail = totalErrors > 0
          ? "Feb 1, 2027 TY2026 1099-NEC IRIS deadline: resolve " + totalErrors + " pre-flight rejection issue" + (totalErrors > 1 ? "s" : "") + " before uploading."
          : "Ready for IRS IRIS CSV submission ahead of the Feb 1, 2027 TY2026 1099-NEC filing deadline.";

        auditMount.innerHTML = [
          renderAuditCard(tinTone, tinPill, "TIN Format & Leading-Zero Check", tinDetail),
          renderAuditCard(stateTone, statePill, "USPS State Code Validation", stateDetail),
          renderAuditCard(tieTone, tiePill, "C-Record Control Tie-Out", tieDetail),
          renderAuditCard(deadlineTone, deadlinePill, "Feb 1, 2027 IRS IRIS Readiness", deadlineDetail)
        ].join("");
      }

      if (tbodyMount) {
        var first5 = parsed.payees.slice(0, 5);
        if (!first5.length) {
          tbodyMount.innerHTML = '<tr><td colspan="6">No Payee B-Records detected. Verify your file is an IRS Publication 1220 FIRE .txt batch.</td></tr>';
        } else {
          tbodyMount.innerHTML = first5.map(function (p) {
            var hasErr = p.errors.length > 0;
            var statusHtml = hasErr
              ? '<span class="vd-w1-status-pill vd-w1-status-pill--fail">' + esc(p.errors[0]) + '</span>'
              : '<span class="vd-w1-status-pill vd-w1-status-pill--pass">PASS</span>';
            return [
              '<tr' + (hasErr ? ' class="is-row-error"' : '') + '>',
                '<td><code>#' + esc(p.rowNum) + '</code></td>',
                '<td class="vd-w1-cell-wrap"><strong>' + esc(p.name) + '</strong><br><span style="font-size:0.76rem;color:var(--vd-ink-muted);">' + esc(p.acct || p.formType) + '</span></td>',
                '<td><code>' + esc(p.maskedTin) + '</code></td>',
                '<td><code>' + esc(p.state || "--") + ' ' + esc(p.zip) + '</code></td>',
                '<td><code>' + esc(formatMoneyCents(p.box1Cents)) + '</code></td>',
                '<td>' + statusHtml + '</td>',
              '</tr>'
            ].join("");
          }).join("");
        }
      }

      if (previewNote) {
        var shown = Math.min(5, parsed.payees.length);
        previewNote.textContent = "Showing first " + shown + " of " + parsed.payees.length + " payees (TINs masked in browser preview)";
      }

      if (downloadBtn) {
        downloadBtn.disabled = parsed.payees.length === 0;
      }

      if (timingEl) {
        var ms = parsed.parseMs < 1 ? parsed.parseMs.toFixed(2) : parsed.parseMs.toFixed(1);
        timingEl.textContent = "Validated locally in " + ms + " ms · 0 bytes uploaded · 100% browser RAM";
      }
    }

    function renderAuditCard(tone, pill, title, detail) {
      return [
        '<div class="vd-w1-audit-item vd-w1-audit-item--' + tone + '">',
          '<span class="vd-w1-status-pill vd-w1-status-pill--' + tone + '">' + esc(pill) + '</span>',
          '<div class="vd-w1-audit-text">',
            '<span class="vd-w1-audit-title">' + esc(title) + '</span>',
            '<span class="vd-w1-audit-detail">' + esc(detail) + '</span>',
          '</div>',
        '</div>'
      ].join("");
    }

    function loadSample() {
      var text = buildSampleFire2026();
      renderParsed(parseFireText(text, "sample_ty2026_1099_nec_fire.txt"));
    }

    function handleFile(file) {
      if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        renderParsed(parseFireText(String(reader.result || ""), file.name));
      };
      reader.readAsText(file);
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

    if (downloadBtn) {
      downloadBtn.addEventListener("click", function () {
        if (!currentParsed || !currentParsed.payees.length) return;
        var csv = buildMaskedIrisCsv(currentParsed);
        triggerLocalDownload("vergedocs_iris_preview_masked.csv", csv, "text/csv;charset=utf-8");
      });
    }

    // Hydrate immediately with realistic TY2026 sample so buyers see live audit on arrival
    loadSample();
  }

  /* =========================================================================
   * MODULE 2: Zero-Upload .pub OLE2 File Inspector & Preview Widget
   * ========================================================================= */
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
        // JPEG SOI + APP0/APP1 marker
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
      "SPRING & SUMMER MUNICIPAL PARKS GUIDE (4-PAGE TRI-FOLD BROCHURE)",
      "Page 1 - Cover & Civic Highlights: Regional trail maintenance schedules, community center hours, and seasonal aquatic facility openings across all six park districts.",
      "Page 2 - Facility Rental Policies: Pavilion reservations open 90 days in advance. Submit group permit applications to parks@civic-ops.example or call (503) 555-0144.",
      "Page 3 - Youth Athletics & Trail Map: Updated soccer complex field assignments, ADA accessible trailhead parking, and emergency call-box coordinates.",
      "Page 4 - October 2026 Publisher EOL Archival Notice: Legacy Microsoft Publisher (.pub) templates must be converted to PDF, DOCX, and PPTX prior to Microsoft 365 Publisher retirement."
    ].join("\0\0");

    var contentsText = [
      "Publisher Document Layout - 4 Pages - Letter Tri-Fold",
      "Master Page A: Two-column municipal newsletter header with seal graphic",
      "Master Page B: Schedule table and contact footer block"
    ].join("\0\0");

    // Synthetic EscherDelayStm containing genuine JPEG and PNG magic byte headers so binary asset scanner detects 3 embedded images
    var mediaBuf = new Uint8Array(256);
    // Embedded JPEG #1 (cover hero photo marker)
    mediaBuf.set([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46], 16);
    // Embedded PNG #1 (municipal seal graphic marker)
    mediaBuf.set([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52], 96);
    // Embedded JPEG #2 (trail map graphic marker)
    mediaBuf.set([0xFF, 0xD8, 0xFF, 0xE1, 0x00, 0x12, 0x45, 0x78, 0x69, 0x66], 176);

    return engine.buildOle2([
      { name: "Quill", data: engine.encodeUtf16LeBytes(storyText) },
      { name: "Contents", data: engine.encodeUtf16LeBytes(contentsText) },
      { name: "EscherStm", data: engine.encodeUtf8("ESCHER_PUB_LAYOUT_FRAMES_P1_P2_P3_P4") },
      { name: "EscherDelayStm", data: mediaBuf },
      { name: "CompObj", data: engine.encodeUtf8("Microsoft Publisher 16.0 Document") }
    ]);
  }

  function estimatePubPages(paragraphs, streamCount, rawByteLen) {
    var joined = paragraphs.join("\n");
    var pageMatches = joined.match(/\bPage\s+(\d+)\b/gi) || [];
    var maxPageNum = 0;
    pageMatches.forEach(function (m) {
      var n = parseInt(m.replace(/\D/g, ""), 10) || 0;
      if (n > maxPageNum && n <= 200) maxPageNum = n;
    });
    if (maxPageNum > 0) return maxPageNum;
    var wordCount = joined.split(/\s+/).filter(Boolean).length;
    var byWords = Math.ceil(wordCount / 220);
    var bySize = Math.ceil(rawByteLen / 95000);
    return Math.max(1, Math.min(200, Math.max(byWords, bySize, streamCount >= 5 ? 2 : 1)));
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

    function inspectPubBytes(bytes, filename) {
      var t0 = performance.now();
      currentFilename = filename;

      if (!engine.isOle2(bytes)) {
        if (fileStatus) fileStatus.textContent = filename + " — Not a valid OLE2 .pub container";
        if (storyMount) {
          storyMount.innerHTML = '<p class="vd-w1-story-para">Selected file does not begin with the Microsoft OLE2 Compound File magic header (<code>D0 CF 11 E0 A1 B1 1A E1</code>). Please choose a valid <code>.pub</code> file or click Load Sample Legacy .pub Brochure.</p>';
        }
        return;
      }

      var ole = engine.parseOle2(bytes);
      var assets = countEmbeddedImages(ole.streams);

      engine.parseBytes(bytes, filename, "pub").then(function (parsed) {
        var elapsed = performance.now() - t0;
        var paragraphs = (parsed.json && parsed.json.paragraphs) || [];
        var wordCount = (parsed.metadata && parsed.metadata.word_count) || 0;
        var streamEntries = ole.entries.filter(function (e) { return e.typeLabel === "stream"; });
        var estPages = estimatePubPages(paragraphs, streamEntries.length, bytes.length);

        currentExtractText = [
          "VergeDocs Publisher Rescue — Local Zero-Upload Extraction Preview",
          "Source File: " + filename + " (" + formatBytes(bytes.length) + ")",
          "OLE2 CFBF Version: " + ole.majorVersion + "." + ole.minorVersion + " | Streams: " + streamEntries.length + " | Estimated Pages: " + estPages,
          "----------------------------------------------------------------",
          ""
        ].concat(paragraphs).join("\n\n");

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
              '<span class="vd-w1-kpi-sub">CFBF v' + esc(ole.majorVersion + "." + ole.minorVersion) + ' verified</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Estimated Pages</span>',
              '<span class="vd-w1-kpi-val">' + esc(estPages) + (estPages === 1 ? " Page" : " Pages") + '</span>',
              '<span class="vd-w1-kpi-sub">' + esc(paragraphs.length) + ' story blocks · ' + esc(wordCount) + ' words</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Images &amp; Assets</span>',
              '<span class="vd-w1-kpi-val">' + esc(assets.total > 0 ? assets.total + " Embedded" : assets.escherStreams + " Layout") + '</span>',
              '<span class="vd-w1-kpi-sub">' + esc(assetSub) + '</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Oct 2026 EOL Status</span>',
              '<span class="vd-w1-kpi-val" style="color:var(--vd-steel);">Migration Ready</span>',
              '<span class="vd-w1-kpi-sub">PDF · DOCX · PPTX supported</span>',
            '</div>'
          ].join("");
        }

        if (storyMount) {
          if (!paragraphs.length) {
            storyMount.innerHTML = '<p class="vd-w1-story-para">OLE2 container parsed successfully, but no uncompressed UTF-16LE/ASCII story text runs were found in this file. The full desktop app extracts compressed Quill frames and renders fixed-layout PDFs.</p>';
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
      });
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

  function getRecommendedTier(fleetSize, authMode) {
    if (fleetSize === "25+") {
      return {
        name: "MSP Unlimited",
        price: "$625 one-time",
        cardId: "tier-msp-unlimited",
        detail: "Unlimited client tenants & devices, priority setup support, W-9 / PO invoice ready."
      };
    }
    if (fleetSize === "6-25" || authMode === "msp_multi") {
      return {
        name: authMode === "msp_multi" ? "MSP 5-Site" : "MSP 5-Site / Multi-Device",
        price: authMode === "msp_multi" ? "$290 one-time" : "$149–$290 one-time",
        cardId: authMode === "msp_multi" ? "tier-msp-5site" : "tier-multi-device",
        detail: authMode === "msp_multi"
          ? "Deploy across up to 5 distinct client M365 tenants with silent MSI / scripted config."
          : "Covers unlimited MFPs across one org ($149) or up to 5 branch sites / tenants ($290)."
      };
    }
    return {
      name: "Single Site",
      price: "$99 one-time",
      cardId: "tier-single-site",
      detail: "1 office site (up to 3 MFPs; upgrade to Multi-Device $149 for 4–5 MFPs). Windows Service & Docker."
    };
  }

  function buildExchangePowerShell(brandKey, fleetSize, authMode, cfg) {
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var sender = cfg.sender || "scans@contoso-ops.example";
    var domain = sender.indexOf("@") !== -1 ? sender.split("@")[1] : "contoso-ops.example";
    var appId = cfg.appId || "00000000-0000-0000-0000-000000000000";
    var objId = "11111111-1111-1111-1111-111111111111";

    if (authMode === "delegated_shared") {
      return [
        "# VergeDocs Scan Relay — Delegated Shared Mailbox OAuth 2.0 Setup",
        "# Fleet Profile: " + brand.name + " (" + fleetSize + " MFPs) | Zero Basic Auth",
        "Install-Module ExchangeOnlineManagement -Scope CurrentUser -Force",
        "Connect-ExchangeOnline -UserPrincipalName admin@" + domain,
        "",
        "# 1. Create dedicated unlicensed Shared Mailbox for copier scans",
        "New-Mailbox -Shared -Name \"VergeDocs Scan Sender\" -PrimarySmtpAddress \"" + sender + "\"",
        "",
        "# 2. Confirm legacy SMTP Basic Auth remains disabled tenant-wide (secure default)",
        "Set-TransportConfig -SmtpClientAuthenticationDisabled $true",
        "",
        "# 3. Grant Send-As to the relay service account (used with OAuth 2.0 refresh token)",
        "Add-RecipientPermission -Identity \"" + sender + "\" -Trustee \"relay-svc@" + domain + "\" -AccessRights SendAs -Confirm:$false",
        "",
        "# Next: Authorize VergeDocs Scan Relay locally via OAuth 2.0 Device Code flow (Mail.Send delegated)."
      ].join("\n");
    }

    var scopeNote = authMode === "msp_multi"
      ? "# Run per client M365 tenant (multi-tenant MSP Entra App Registration)"
      : "# Scope Mail.Send strictly to the dedicated scan mailbox group (least-privilege RBAC)";

    return [
      "# VergeDocs Scan Relay — Exchange Online RBAC for Applications (Mail.Send)",
      "# Replaces deprecated New-ApplicationAccessPolicy & resolves SMTP 535 5.7.139",
      "# Target Fleet: " + brand.name + " (" + fleetSize + " MFPs)",
      scopeNote,
      "",
      "Connect-ExchangeOnline -UserPrincipalName admin@" + domain,
      "",
      "# 1. Create a mail-enabled security group holding ONLY approved scan sender mailbox(es)",
      "New-DistributionGroup -Name \"VergeDocs-Scan-Senders\" -Type \"Security\" -PrimarySmtpAddress \"scan-senders@" + domain + "\"",
      "Add-DistributionGroupMember -Identity \"VergeDocs-Scan-Senders\" -Member \"" + sender + "\"",
      "",
      "# 2. Register your Entra ID Enterprise App Service Principal in Exchange Online",
      "$AppId = \"" + appId + "\"",
      "$ObjectId = \"" + objId + "\"  # Enterprise Application Object ID",
      "New-ServicePrincipal -AppId $AppId -ObjectId $ObjectId -DisplayName \"VergeDocs Scan Relay\"",
      "",
      "# 3. Restrict Mail.Send strictly to VergeDocs-Scan-Senders via RBAC Management Scope",
      "$Group = Get-DistributionGroup -Identity \"VergeDocs-Scan-Senders\"",
      "New-ManagementScope -Name \"Scope-VergeDocs-Scanners\" -RecipientRestrictionFilter \"MemberOfGroup -eq '$($Group.DistinguishedName)'\"",
      "New-ManagementRoleAssignment -Name \"VergeDocs-MailSend-Scoped\" -Role \"Application Mail.Send\" -App $AppId -CustomResourceScope \"Scope-VergeDocs-Scanners\"",
      "",
      "# 4. Verify least-privilege authorization (should return Allowed = True ONLY for " + sender + ")",
      "Test-ServicePrincipalAuthorization -Identity $AppId -Resource \"" + sender + "\" | Format-Table RoleName, Allowed, ScopeName"
    ].join("\n");
  }

  function buildRelayLanConfig(brandKey, fleetSize, authMode, cfg) {
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var bindIp = cfg.bindIp || "127.0.0.1";
    var sender = cfg.sender || "scans@contoso-ops.example";
    var appId = cfg.appId || "00000000-0000-0000-0000-000000000000";
    var subnetComment = fleetSize === "25+"
      ? '["127.0.0.1", "192.168.10.0/24", "10.20.30.0/24"]  # Multi-VLAN printer subnets'
      : (fleetSize === "6-25"
        ? '["127.0.0.1", "192.168.10.50/28"]  # Office copier static IP range'
        : '["127.0.0.1", "192.168.10.51", "192.168.10.52"]  # Exact copier static IPs');

    return [
      "# VergeDocs Scan Relay — Local On-Prem Configuration (relay-config.toml)",
      "# Copier Brand: " + brand.name,
      "# Copier UI:    " + brand.uiPath,
      "",
      "[smtp_listener]",
      "bind_address = \"" + bindIp + ":" + brand.port + "\"   # Loopback or LAN-only NIC (never public WAN)",
      "require_tls_inbound = false             # " + brand.tlsMode,
      "ip_allowlist = " + subnetComment,
      "max_message_mb = 35                     # Supports large multi-page PDF scans",
      "",
      "[microsoft_graph]",
      "auth_mode = \"" + authMode + "\"",
      "client_id = \"" + appId + "\"",
      "default_sender = \"" + sender + "\"",
      "outbound_tls_min = \"1.3\"                # Direct HTTPS to graph.microsoft.com/v1.0/users/{sender}/sendMail",
      "retain_attachments = false              # Zero disk persistence after 202 Accepted handoff",
      "",
      "# Copier Web UI Settings (" + brand.name + "):",
      "#   SMTP Server: " + (bindIp === "127.0.0.1" ? "<LAN IP of this Scan Relay host>" : bindIp),
      "#   SMTP Port:   " + brand.port,
      "#   Auth:        " + brand.authSetting
    ].join("\n");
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
      fleet: "1-5",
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
        if (codeTitle) codeTitle.textContent = "LAN Relay & Copier Config (relay-config.toml)";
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
        state.fleet = btn.getAttribute("data-w1-fleet") || "1-5";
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
