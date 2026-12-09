/* VergeDocs Client-Side Live Playground Engine
 * 100% local in-browser parsing — zero uploads, zero external dependencies.
 * Parsers: Primavera P6 (.xer), IRS Pub. 1220 FIRE 750-byte (1099), RFC 5322 (.eml), CSV/TSV.
 */
(function () {
  "use strict";

  /* -------------------------------------------------------------------------
   * 1. Utility Helpers
   * ------------------------------------------------------------------------- */
  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeMdCell(str) {
    return String(str == null ? "" : str)
      .replace(/\r?\n/g, " ")
      .replace(/\|/g, "\\|")
      .trim();
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function formatMoneyCents(cents) {
    var sign = cents < 0 ? "-" : "";
    var abs = Math.abs(Math.round(cents));
    var dollars = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    var rem = abs % 100;
    return sign + "$" + dollars + "." + (rem < 10 ? "0" : "") + rem;
  }

  function formatPlainDollars(cents) {
    var sign = cents < 0 ? "-" : "";
    var abs = Math.abs(Math.round(cents));
    var dollars = Math.floor(abs / 100);
    var rem = abs % 100;
    return sign + dollars + "." + (rem < 10 ? "0" : "") + rem;
  }

  function maskTin(rawTin, tinType) {
    var digits = String(rawTin || "").replace(/\D/g, "");
    if (digits.length < 4) return "REDACTED";
    var last4 = digits.slice(-4);
    if (tinType === "1") return "**-***" + last4;
    return "***-**-" + last4;
  }

  function mdTable(headers, rows) {
    var head = "| " + headers.map(escapeMdCell).join(" | ") + " |";
    var sep = "| " + headers.map(function () { return "---"; }).join(" | ") + " |";
    var body = rows.map(function (r) {
      return "| " + r.map(escapeMdCell).join(" | ") + " |";
    });
    return [head, sep].concat(body).join("\n");
  }

  function csvEscape(val) {
    var s = String(val == null ? "" : val);
    if (/[",\r\n]/.test(s)) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  }

  /* -------------------------------------------------------------------------
   * 2. Realistic Enterprise Sample Generators (Synthetic, Real Spec-Compliant)
   * ------------------------------------------------------------------------- */
  function buildSampleXER() {
    var lines = [
      "ERMHDR\t20.12\t2026-03-14\tProject\tvergedocs\tDemo\tdbxDatabaseNoName\tProject Management\tUSD",
      "%T\tPROJECT",
      "%F\tproj_id\tproj_short_name\tplan_start_date\tplan_end_date\tlast_recalc_date\torig_proj_id",
      "%R\t4102\tSUB-WEST-26\t2026-04-06 08:00\t2026-08-21 17:00\t2026-04-06 08:00\t",
      "%T\tPROJWBS",
      "%F\twbs_id\tproj_id\tparent_wbs_id\twbs_short_name\twbs_name",
      "%R\t9001\t4102\t\tSUB26\tWest Grid 230kV Substation Upgrade",
      "%R\t9002\t4102\t9001\t1.1\tPermitting & Engineering",
      "%R\t9003\t4102\t9001\t1.2\tCivil & Foundation Works",
      "%R\t9004\t4102\t9001\t1.3\tSwitchgear & Transformer Install",
      "%R\t9005\t4102\t9001\t1.4\tProtection Commissioning & Cutover",
      "%T\tTASK",
      "%F\ttask_id\tproj_id\twbs_id\ttask_code\ttask_name\tstatus_code\ttask_type\ttarget_drtn_hr_cnt\tremain_drtn_hr_cnt\ttotal_float_hr_cnt\ttarget_start_date\ttarget_end_date\tdriving_path_flag",
      "%R\t1001\t4102\t9002\tA1010\tNotice to Proceed & Outage Window Lock\tTK_Complete\tTT_Mile\t0\t0\t0\t2026-04-06 08:00\t2026-04-06 08:00\tY",
      "%R\t1002\t4102\t9002\tA1020\tIssued-for-Construction Relay Schematics\tTK_Complete\tTT_Task\t80\t0\t0\t2026-04-06 08:00\t2026-04-17 17:00\tY",
      "%R\t1003\t4102\t9003\tA1030\tExcavation & Ground Grid Trenching\tTK_Active\tTT_Task\t120\t48\t0\t2026-04-20 08:00\t2026-05-08 17:00\tY",
      "%R\t1004\t4102\t9003\tA1040\tOil Containment Basin Concrete Pour\tTK_NotStart\tTT_Task\t96\t96\t0\t2026-05-11 08:00\t2026-05-26 17:00\tY",
      "%R\t1005\t4102\t9003\tA1050\tPerimeter Security Fence & Lighting\tTK_NotStart\tTT_Task\t64\t64\t160\t2026-05-11 08:00\t2026-05-20 17:00\tN",
      "%R\t1006\t4102\t9004\tA1060\t230kV Autotransformer Factory Acceptance Test\tTK_Active\tTT_Task\t40\t16\t24\t2026-05-04 08:00\t2026-05-08 17:00\tN",
      "%R\t1007\t4102\t9004\tA1070\tHeavy Haul Delivery & Crane Pad Rigging\tTK_NotStart\tTT_Task\t48\t48\t0\t2026-05-27 08:00\t2026-06-03 17:00\tY",
      "%R\t1008\t4102\t9004\tA1080\tSF6 Gas-Insulated Switchgear Bay Erection\tTK_NotStart\tTT_Task\t160\t160\t0\t2026-06-04 08:00\t2026-07-01 17:00\tY",
      "%R\t1009\t4102\t9004\tA1090\tControl House Fiber & SCADA Pulling\tTK_NotStart\tTT_Task\t80\t80\t40\t2026-06-15 08:00\t2026-06-26 17:00\tN",
      "%R\t1010\t4102\t9005\tA1100\tRelay End-to-End Trip & Protection Testing\tTK_NotStart\tTT_Task\t120\t120\t0\t2026-07-02 08:00\t2026-07-22 17:00\tY",
      "%R\t1011\t4102\t9005\tA1110\t72-Hour Soak Test & Grid Energization\tTK_NotStart\tTT_FinMile\t0\t0\t0\t2026-07-23 08:00\t2026-07-23 08:00\tY",
      "%T\tTASKPRED",
      "%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_type\tlag_hr_cnt",
      "%R\t501\t1002\t1001\t4102\tPR_FS\t0",
      "%R\t502\t1003\t1002\t4102\tPR_FS\t0",
      "%R\t503\t1004\t1003\t4102\tPR_FS\t0",
      "%R\t504\t1005\t1003\t4102\tPR_FS\t0",
      "%R\t505\t1007\t1004\t4102\tPR_FS\t0",
      "%R\t506\t1007\t1006\t4102\tPR_FS\t0",
      "%R\t507\t1008\t1007\t4102\tPR_FS\t0",
      "%R\t508\t1009\t1007\t4102\tPR_SS\t80",
      "%R\t509\t1010\t1008\t4102\tPR_FS\t0",
      "%R\t510\t1010\t1009\t4102\tPR_FS\t0",
      "%R\t511\t1011\t1010\t4102\tPR_FS\t0",
      "%T\tRSRC",
      "%F\trsrc_id\trsrc_short_name\trsrc_name\trsrc_type",
      "%R\t301\tCIV-CREW\tSubstation Civil & Concrete Crew\tRT_Labor",
      "%R\t302\tHV-TEST\tHigh-Voltage Protection Engineers\tRT_Labor",
      "%R\t303\tCRANE-300T\t300-Ton Hydraulic Mobile Crane\tRT_Equip",
      "%R\t304\tSCADA-ENG\tSCADA & Telemetry Commissioning\tRT_Labor",
      "%E"
    ];
    return lines.join("\n");
  }

  /* Helper to construct strictly 750-byte IRS Pub. 1220 FIRE records */
  function makeFixedRecord(len, fields) {
    var arr = new Array(len);
    for (var i = 0; i < len; i++) arr[i] = " ";
    fields.forEach(function (f) {
      var pos = f[0] - 1; // 1-based Pub 1220 position -> 0-based index
      var width = f[1];
      var val = String(f[2] == null ? "" : f[2]);
      var padChar = f[3] || " ";
      var alignRight = !!f[4];
      if (val.length > width) val = val.slice(0, width);
      if (alignRight) {
        while (val.length < width) val = padChar + val;
      } else {
        while (val.length < width) val = val + padChar;
      }
      for (var j = 0; j < width; j++) {
        arr[pos + j] = val[j];
      }
    });
    return arr.join("");
  }

  function buildSampleFIRE() {
    var payees = [
      { tinType: "1", tin: "990014821", acct: "VEND-1042", ctrl: "NORT", name: "NORTHSTAR CIVIL SURVEY LLC", addr: "410 CONGRESS ST STE 400", city: "BOSTON", state: "MA", zip: "02110", box1: 4850000, box4: 0 },
      { tinType: "1", tin: "990027319", acct: "VEND-1088", ctrl: "CASC", name: "CASCADIA MILLWORK SYSTEMS INC", addr: "1120 NW FLANDERS ST", city: "PORTLAND", state: "OR", zip: "97209", box1: 3125000, box4: 0 },
      { tinType: "2", tin: "900018842", acct: "CONT-2019", ctrl: "VANC", name: "ELENA VANCE CONSULTING", addr: "84 FEDERAL ST", city: "PROVIDENCE", state: "RI", zip: "02903", box1: 1940050, box4: 465612 },
      { tinType: "1", tin: "990035904", acct: "VEND-1155", ctrl: "HARB", name: "HARBORVIEW ELECTRICAL SUPPLY", addr: "225 WATER ST", city: "NEWARK", state: "NJ", zip: "07102", box1: 6280000, box4: 0 },
      { tinType: "1", tin: "990049102", acct: "VEND-1204", ctrl: "SUMM", name: "SUMMIT GEOTECHNICAL PARTNERS", addr: "780 MARKET ST FL 12", city: "DENVER", state: "CO", zip: "80202", box1: 2715025, box4: 0 },
      { tinType: "2", tin: "900024517", acct: "CONT-2084", ctrl: "CHEN", name: "MARCUS CHEN STRUCTURAL PE", addr: "19 STATE ST", city: "HARTFORD", state: "CT", zip: "06103", box1: 1485000, box4: 0 }
    ];

    var totalBox1 = 0;
    var totalBox4 = 0;
    payees.forEach(function (p) {
      totalBox1 += p.box1;
      totalBox4 += p.box4;
    });

    var recT = makeFixedRecord(750, [
      [1, 1, "T"],
      [2, 4, "2025"],
      [7, 9, "990090001"],
      [16, 5, "9Z401"],
      [30, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [80, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [120, 40, "500 BOYLSTON ST SUITE 1400"],
      [160, 40, "BOSTON"],
      [200, 2, "MA"],
      [202, 9, "02116"],
      [296, 8, String(payees.length), "0", true],
      [304, 40, "ACCOUNTS PAYABLE COMPLIANCE"],
      [344, 15, "6175550199"],
      [500, 8, "00000001"]
    ]);

    var recA = makeFixedRecord(750, [
      [1, 1, "A"],
      [2, 4, "2025"],
      [12, 9, "990090001"],
      [21, 4, "MERI"],
      [26, 2, "NE"],
      [28, 16, "14"],
      [53, 40, "MERIDIAN INDUSTRIAL HOLDINGS INC"],
      [135, 40, "500 BOYLSTON ST SUITE 1400"],
      [175, 40, "BOSTON"],
      [215, 2, "MA"],
      [217, 9, "02116"],
      [500, 8, "00000002"]
    ]);

    var recBs = payees.map(function (p, idx) {
      return makeFixedRecord(750, [
        [1, 1, "B"],
        [2, 4, "2025"],
        [6, 1, " "],
        [7, 4, p.ctrl],
        [11, 1, p.tinType],
        [12, 9, p.tin],
        [21, 20, p.acct],
        [55, 12, String(p.box1), "0", true],
        [67, 12, "0", "0", true],
        [79, 12, "0", "0", true],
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
      [34, 18, "0", "0", true],
      [52, 18, "0", "0", true],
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

  function buildSampleEML() {
    return [
      "Return-Path: <counsel@northbridge-legal.example>",
      "From: \"Claire Sterling, Esq.\" <counsel@northbridge-legal.example>",
      "To: \"David Kowalski\" <dkowalski@meridian-infra.example>, \"eDiscovery Vault\" <vault@meridian-infra.example>",
      "Cc: \"Litigation Support\" <litsupport@northbridge-legal.example>",
      "Date: Tue, 17 Mar 2026 14:22:08 -0500",
      "Subject: Re: [MATTER-2026-0418] Substation Delay Claim - Schedule Baseline & Privilege Review",
      "Message-ID: <20260317192208.8412@northbridge-legal.example>",
      "In-Reply-To: <20260317160511.3190@meridian-infra.example>",
      "X-Matter-ID: MATTER-2026-0418",
      "X-Privilege-Flag: Attorney-Client Work Product",
      "MIME-Version: 1.0",
      "Content-Type: multipart/mixed; boundary=\"----=_VergeDocs_Mime_Boundary_0418\"",
      "",
      "------=_VergeDocs_Mime_Boundary_0418",
      "Content-Type: text/plain; charset=\"utf-8\"",
      "Content-Transfer-Encoding: 7bit",
      "",
      "David,",
      "",
      "We completed our review of the March Primavera baseline (.xer) and the contractor's",
      "delay notice. Key findings for tomorrow's mediation brief:",
      "",
      "1. Activity A1060 (Autotransformer FAT) still carries 24 hours of positive float.",
      "2. The actual driving critical path runs through A1030 -> A1040 -> A1070 -> A1080.",
      "3. Please place a litigation hold on all subcontractor RFIs submitted between April 1",
      "   and June 30 before indexing into the air-gapped case repository.",
      "",
      "Attached are the schedule variance memo and the Bates custody log.",
      "",
      "Best regards,",
      "Claire Sterling",
      "Partner, Construction Disputes",
      "",
      "On Tue, Mar 17, 2026 at 11:05 AM David Kowalski <dkowalski@meridian-infra.example> wrote:",
      "> Claire,",
      ">",
      "> Uploading the contractor's revised P6 export (SUB-WEST-26.xer) and the RFI register.",
      "> They claim transformer testing pushed energization by 14 calendar days, which does",
      "> not match our site superintendent's daily log.",
      ">",
      "> Can your team confirm whether A1060 sits on the driving path?",
      ">",
      "> Thanks,",
      "> David",
      "",
      "On Mon, Mar 16, 2026 at 4:40 PM Elena Park <epark@meridian-infra.example> wrote:",
      "> Team,",
      ">",
      "> Contractor formally issued Delay Notice #07 citing factory acceptance testing delays.",
      "> Preserving all correspondence under MATTER-2026-0418.",
      "",
      "------=_VergeDocs_Mime_Boundary_0418",
      "Content-Type: application/pdf; name=\"Schedule_Variance_Memo_0418.pdf\"",
      "Content-Disposition: attachment; filename=\"Schedule_Variance_Memo_0418.pdf\"",
      "Content-Transfer-Encoding: base64",
      "",
      "JVBERi0xLjQKJeLjz9MKMSAwIG9iago8PC9UeXBlL0NhdGFsb2cvUGFnZXMgMiAwIFI+PgplbmRvYmoK",
      "------=_VergeDocs_Mime_Boundary_0418",
      "Content-Type: text/csv; name=\"Bates_Custody_Log_0418.csv\"",
      "Content-Disposition: attachment; filename=\"Bates_Custody_Log_0418.csv\"",
      "Content-Transfer-Encoding: 7bit",
      "",
      "bates_id,custodian,source_format,privilege",
      "MRD-000101,dkowalski,xer,Non-Privileged",
      "MRD-000102,counsel,pdf,Attorney-Client Work Product",
      "------=_VergeDocs_Mime_Boundary_0418--"
    ].join("\r\n");
  }

  var SAMPLES = {
    xer: {
      id: "xer",
      label: "Primavera P6 .xer Schedule",
      filename: "substation_west_2026.xer",
      getContent: buildSampleXER
    },
    fire: {
      id: "fire",
      label: "IRS FIRE 1099-NEC Batch",
      filename: "irs_fire_1099nec_2025.1099",
      getContent: buildSampleFIRE
    },
    eml: {
      id: "eml",
      label: "eDiscovery .eml Thread",
      filename: "matter_2026_0418_delay_claim.eml",
      getContent: buildSampleEML
    }
  };

  /* -------------------------------------------------------------------------
   * 3. Parser 1: Real Primavera P6 (.xer) Parser
   * ------------------------------------------------------------------------- */
  function parseXER(text, filename) {
    var rawLines = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    var header = null;
    var tables = {};
    var currentTable = null;
    var currentFields = [];

    for (var i = 0; i < rawLines.length; i++) {
      var line = rawLines[i];
      if (!line) continue;
      if (line.indexOf("ERMHDR\t") === 0) {
        var h = line.split("\t");
        header = {
          version: h[1] || "",
          export_date: h[2] || "",
          export_type: h[3] || "",
          currency: h[8] || ""
        };
      } else if (line.indexOf("%T\t") === 0) {
        currentTable = line.slice(3).trim();
        if (!tables[currentTable]) {
          tables[currentTable] = { fields: [], rows: [] };
        }
        currentFields = [];
      } else if (line.indexOf("%F\t") === 0 && currentTable) {
        currentFields = line.slice(3).split("\t");
        tables[currentTable].fields = currentFields;
      } else if (line.indexOf("%R\t") === 0 && currentTable && currentFields.length) {
        var vals = line.slice(3).split("\t");
        var obj = {};
        for (var c = 0; c < currentFields.length; c++) {
          obj[currentFields[c]] = vals[c] !== undefined ? vals[c] : "";
        }
        tables[currentTable].rows.push(obj);
      }
    }

    var projects = (tables.PROJECT && tables.PROJECT.rows) || [];
    var wbsRows = (tables.PROJWBS && tables.PROJWBS.rows) || [];
    var taskRows = (tables.TASK && tables.TASK.rows) || [];
    var predRows = (tables.TASKPRED && tables.TASKPRED.rows) || [];
    var rsrcRows = (tables.RSRC && tables.RSRC.rows) || [];

    var wbsById = {};
    wbsRows.forEach(function (w) {
      wbsById[w.wbs_id] = w;
    });

    function getWbsLabel(wbsId) {
      var w = wbsById[wbsId];
      if (!w) return wbsId || "—";
      var code = w.wbs_short_name ? w.wbs_short_name + " · " : "";
      return code + (w.wbs_name || "");
    }

    var taskCodeById = {};
    taskRows.forEach(function (t) {
      taskCodeById[t.task_id] = t.task_code || t.task_id;
    });

    var predsByTaskId = {};
    predRows.forEach(function (p) {
      if (!predsByTaskId[p.task_id]) predsByTaskId[p.task_id] = [];
      var predCode = taskCodeById[p.pred_task_id] || p.pred_task_id;
      var rel = (p.pred_type || "PR_FS").replace(/^PR_/, "");
      var lag = parseFloat(p.lag_hr_cnt || "0");
      predsByTaskId[p.task_id].push(predCode + " (" + rel + (lag ? "+" + lag + "h" : "") + ")");
    });

    var statusLabels = {
      TK_Complete: "Complete",
      TK_Active: "In Progress",
      TK_NotStart: "Not Started"
    };

    var tasks = taskRows.map(function (t) {
      var targetHrs = parseFloat(t.target_drtn_hr_cnt || "0");
      var remainHrs = parseFloat(t.remain_drtn_hr_cnt || "0");
      var floatRaw = t.total_float_hr_cnt;
      var floatHrs = floatRaw === "" || floatRaw == null ? null : parseFloat(floatRaw);
      var isCritical = t.driving_path_flag === "Y" || (floatHrs !== null && !isNaN(floatHrs) && floatHrs <= 0);
      return {
        task_id: t.task_id || "",
        task_code: t.task_code || "",
        wbs_id: t.wbs_id || "",
        wbs_name: getWbsLabel(t.wbs_id),
        task_name: t.task_name || "",
        status: statusLabels[t.status_code] || t.status_code || "",
        task_type: t.task_type || "",
        target_hours: isNaN(targetHrs) ? 0 : targetHrs,
        remain_hours: isNaN(remainHrs) ? 0 : remainHrs,
        total_float_hours: floatHrs !== null && !isNaN(floatHrs) ? floatHrs : null,
        start_date: (t.target_start_date || t.early_start_date || "").slice(0, 10),
        end_date: (t.target_end_date || t.early_end_date || "").slice(0, 10),
        critical: isCritical,
        predecessors: predsByTaskId[t.task_id] || []
      };
    });

    var criticalTasks = tasks.filter(function (t) { return t.critical; });

    // WBS rollup
    var wbsSummary = wbsRows.map(function (w) {
      var wTasks = tasks.filter(function (t) { return t.wbs_id === w.wbs_id; });
      var critCount = wTasks.filter(function (t) { return t.critical; }).length;
      var totalHrs = wTasks.reduce(function (acc, t) { return acc + t.target_hours; }, 0);
      return {
        wbs_code: w.wbs_short_name || w.wbs_id,
        wbs_name: w.wbs_name || "",
        tasks: wTasks.length,
        critical_tasks: critCount,
        target_hours: totalHrs
      };
    });

    var projCode = (projects[0] && projects[0].proj_short_name) || filename.replace(/\.[^.]+$/, "");
    var totalTargetHrs = tasks.reduce(function (a, t) { return a + t.target_hours; }, 0);

    var tableNames = Object.keys(tables);
    var jsonObj = {
      format: "xer",
      parser: "vergedocs-browser-xer",
      filename: filename,
      header: header,
      summary: {
        project_code: projCode,
        tables_count: tableNames.length,
        wbs_nodes: wbsRows.length,
        tasks_count: tasks.length,
        critical_tasks_count: criticalTasks.length,
        predecessors_count: predRows.length,
        resources_count: rsrcRows.length,
        total_target_hours: totalTargetHrs
      },
      wbs_summary: wbsSummary,
      tasks: tasks,
      resources: rsrcRows.map(function (r) {
        return {
          code: r.rsrc_short_name || r.rsrc_id,
          name: r.rsrc_name || "",
          type: (r.rsrc_type || "").replace(/^RT_/, "")
        };
      }),
      tables_found: tableNames.map(function (k) {
        return { table: k, columns: tables[k].fields.length, rows: tables[k].rows.length };
      })
    };

    // Build RAG Markdown
    var mdLines = [
      "# Primavera P6 Schedule: " + projCode + " (`" + filename + "`)",
      "",
      "- **P6 Version:** " + ((header && header.version) || "N/A") + (header && header.export_date ? " · **Exported:** " + header.export_date : ""),
      "- **Structure:** " + wbsRows.length + " WBS Nodes · " + tasks.length + " Tasks · " + criticalTasks.length + " Critical Path Tasks · " + predRows.length + " Predecessors · " + rsrcRows.length + " Resources",
      "- **Total Planned Effort:** " + totalTargetHrs + " hrs (" + (totalTargetHrs / 8).toFixed(1) + " work days)",
      "",
      "## Schedule Activities & Critical Path",
      "",
      mdTable(
        ["Code", "WBS", "Activity", "Status", "Duration", "Float", "Critical", "Predecessors"],
        tasks.slice(0, 120).map(function (t) {
          return [
            t.task_code,
            t.wbs_name,
            t.task_name,
            t.status,
            t.target_hours + "h",
            t.total_float_hours === null ? "—" : t.total_float_hours + "h",
            t.critical ? "YES" : "No",
            t.predecessors.join(", ") || "—"
          ];
        })
      )
    ];

    if (wbsSummary.length) {
      mdLines.push("", "## WBS Breakdown", "", mdTable(
        ["WBS Code", "WBS Name", "Tasks", "Critical", "Target Hours"],
        wbsSummary.map(function (w) {
          return [w.wbs_code, w.wbs_name, w.tasks, w.critical_tasks, w.target_hours + "h"];
        })
      ));
    }

    if (rsrcRows.length) {
      mdLines.push("", "## Resources", "", mdTable(
        ["Code", "Resource Name", "Type"],
        jsonObj.resources.map(function (r) { return [r.code, r.name, r.type]; })
      ));
    }

    // Build Rendered Tables View
    var htmlParts = [];
    htmlParts.push(renderKpiRow([
      { label: "Project Code", value: projCode },
      { label: "WBS Nodes", value: String(wbsRows.length) },
      { label: "Activities", value: String(tasks.length) },
      { label: "Critical Path", value: String(criticalTasks.length), accent: true },
      { label: "Predecessors", value: String(predRows.length) },
      { label: "Resources", value: String(rsrcRows.length) }
    ]));

    htmlParts.push(renderDataTable(
      "Activities & Driving Critical Path",
      tasks.length + " parsed from %T TASK / TASKPRED",
      ["Code", "WBS", "Activity Name", "Status", "Duration", "Total Float", "Predecessors", "Path"],
      tasks.slice(0, 200).map(function (t) {
        return [
          '<span class="vd-pill-mono">' + escapeHtml(t.task_code) + "</span>",
          escapeHtml(t.wbs_name),
          "<strong>" + escapeHtml(t.task_name) + "</strong>",
          escapeHtml(t.status),
          escapeHtml(t.target_hours + "h"),
          escapeHtml(t.total_float_hours === null ? "—" : t.total_float_hours + "h"),
          '<span class="vd-pg-mono-muted">' + escapeHtml(t.predecessors.join(", ") || "—") + "</span>",
          t.critical
            ? '<span class="vd-pg-badge vd-pg-badge--crit">Critical</span>'
            : '<span class="vd-pg-badge vd-pg-badge--ok">Float</span>'
        ];
      }),
      true
    ));

    if (wbsSummary.length) {
      htmlParts.push(renderDataTable(
        "WBS Hierarchy Summary",
        wbsSummary.length + " nodes from %T PROJWBS",
        ["WBS Code", "Section Name", "Tasks", "Critical Tasks", "Target Effort"],
        wbsSummary.map(function (w) {
          return [
            '<span class="vd-pill-mono">' + escapeHtml(w.wbs_code) + "</span>",
            escapeHtml(w.wbs_name),
            escapeHtml(w.tasks),
            escapeHtml(w.critical_tasks),
            escapeHtml(w.target_hours + " hrs")
          ];
        }),
        true
      ));
    }

    return {
      formatLabel: "Primavera P6 (.xer)",
      filename: filename,
      json: jsonObj,
      markdown: mdLines.join("\n"),
      tablesHtml: htmlParts.join(""),
      downloadExt: { tables: "csv", markdown: "md", json: "json" },
      csvExport: buildCsvFromRows(
        ["task_code", "wbs_name", "task_name", "status", "target_hours", "total_float_hours", "critical", "predecessors"],
        tasks.map(function (t) {
          return [t.task_code, t.wbs_name, t.task_name, t.status, t.target_hours, t.total_float_hours === null ? "" : t.total_float_hours, t.critical, t.predecessors.join("; ")];
        })
      )
    };
  }

  /* -------------------------------------------------------------------------
   * 4. Parser 2: Real IRS Pub. 1220 FIRE 750-Byte Fixed-Width 1099 Parser
   * ------------------------------------------------------------------------- */
  function parseFIRE(text, filename) {
    var records = [];
    var cleaned = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    var rawLines = cleaned.split("\n").filter(function (l) { return l.trim().length > 0; });

    // Support both newline-delimited 750-byte records and continuous 750-byte streams
    if (rawLines.length === 1 && rawLines[0].length >= 1500 && rawLines[0].length % 750 === 0) {
      for (var off = 0; off < rawLines[0].length; off += 750) {
        records.push(rawLines[0].slice(off, off + 750));
      }
    } else {
      records = rawLines;
    }

    var returnTypeMap = {
      NE: "1099-NEC",
      "A ": "1099-MISC",
      A: "1099-MISC",
      "1 ": "1099-INT",
      "1": "1099-INT",
      "6 ": "1099-DIV",
      "6": "1099-DIV",
      "9 ": "1099-R",
      "9": "1099-R"
    };

    var transmitter = null;
    var payers = [];
    var payees = [];
    var controls = [];
    var endRecord = null;
    var recordCounts = { T: 0, A: 0, B: 0, C: 0, F: 0, other: 0 };

    function slicePos(rec, start1, len) {
      return rec.slice(start1 - 1, start1 - 1 + len);
    }

    function parseCents(raw) {
      var digits = raw.replace(/\D/g, "");
      return digits ? parseInt(digits, 10) : 0;
    }

    records.forEach(function (rec) {
      var type = rec.charAt(0);
      if (recordCounts.hasOwnProperty(type)) recordCounts[type]++;
      else recordCounts.other++;

      if (type === "T") {
        transmitter = {
          tax_year: slicePos(rec, 2, 4).trim(),
          tin_masked: maskTin(slicePos(rec, 7, 9), "1"),
          tcc: slicePos(rec, 16, 5).trim(),
          transmitter_name: slicePos(rec, 30, 40).trim(),
          company_name: slicePos(rec, 80, 40).trim(),
          city: slicePos(rec, 160, 40).trim(),
          state: slicePos(rec, 200, 2).trim(),
          zip: slicePos(rec, 202, 9).trim(),
          declared_payees: parseInt(slicePos(rec, 296, 8).trim(), 10) || 0,
          record_length: rec.length
        };
      } else if (type === "A") {
        var rCode = slicePos(rec, 26, 2);
        payers.push({
          tax_year: slicePos(rec, 2, 4).trim(),
          tin_masked: maskTin(slicePos(rec, 12, 9), "1"),
          return_type_code: rCode.trim(),
          return_type: returnTypeMap[rCode] || returnTypeMap[rCode.trim()] || ("FIRE-" + rCode.trim()),
          amount_codes: slicePos(rec, 28, 16).trim(),
          payer_name: slicePos(rec, 53, 40).trim(),
          address: slicePos(rec, 135, 40).trim(),
          city: slicePos(rec, 175, 40).trim(),
          state: slicePos(rec, 215, 2).trim(),
          zip: slicePos(rec, 217, 9).trim(),
          record_length: rec.length
        });
      } else if (type === "B") {
        var tinType = slicePos(rec, 11, 1).trim();
        var box1Cents = parseCents(slicePos(rec, 55, 12));
        var box4Cents = parseCents(slicePos(rec, 91, 12));
        payees.push({
          tax_year: slicePos(rec, 2, 4).trim(),
          name_control: slicePos(rec, 7, 4).trim(),
          tin_type: tinType === "1" ? "EIN" : tinType === "2" ? "SSN/ITIN" : "Unknown",
          tin_masked: maskTin(slicePos(rec, 12, 9), tinType),
          account_number: slicePos(rec, 21, 20).trim(),
          payee_name: slicePos(rec, 248, 40).trim(),
          address: slicePos(rec, 368, 40).trim(),
          city: slicePos(rec, 448, 40).trim(),
          state: slicePos(rec, 488, 2).trim(),
          zip: slicePos(rec, 490, 9).trim(),
          box1_cents: box1Cents,
          box1_formatted: formatMoneyCents(box1Cents),
          box4_cents: box4Cents,
          box4_formatted: formatMoneyCents(box4Cents),
          record_length: rec.length
        });
      } else if (type === "C") {
        controls.push({
          payee_count: parseInt(slicePos(rec, 2, 8).trim(), 10) || 0,
          control_total_1_cents: parseCents(slicePos(rec, 16, 18)),
          control_total_4_cents: parseCents(slicePos(rec, 70, 18)),
          record_length: rec.length
        });
      } else if (type === "F") {
        endRecord = {
          payer_count: parseInt(slicePos(rec, 2, 8).trim(), 10) || 0,
          total_payees: parseInt(slicePos(rec, 50, 8).trim(), 10) || 0,
          record_length: rec.length
        };
      }
    });

    var sumBox1 = payees.reduce(function (acc, p) { return acc + p.box1_cents; }, 0);
    var sumBox4 = payees.reduce(function (acc, p) { return acc + p.box4_cents; }, 0);
    var controlBox1 = controls.reduce(function (acc, c) { return acc + c.control_total_1_cents; }, 0);
    var controlBox4 = controls.reduce(function (acc, c) { return acc + c.control_total_4_cents; }, 0);
    var controlPayees = controls.reduce(function (acc, c) { return acc + c.payee_count; }, 0);

    var box1Variance = sumBox1 - controlBox1;
    var countMatch = controls.length > 0 ? (payees.length === controlPayees) : true;
    var tieOutPass = controls.length > 0 ? (box1Variance === 0 && countMatch) : false;

    var leadingZeroZips = payees.filter(function (p) { return /^0/.test(p.zip); }).length;
    var primaryPayer = payers[0] || {};
    var formType = primaryPayer.return_type || "1099-NEC";

    // Build IRS IRIS CSV rows (leading-zero ZIPs preserved as text strings)
    var irisHeaders = [
      "Tax Year",
      "Form Type",
      "Payer Name",
      "Recipient Name",
      "TIN Type",
      "Masked TIN",
      "Account Number",
      "Address",
      "City",
      "State",
      "ZIP (Preserved)",
      "Box 1 Nonemployee Comp",
      "Box 4 Fed Tax Withheld"
    ];
    var irisRows = payees.map(function (p) {
      return [
        p.tax_year || primaryPayer.tax_year || "",
        formType,
        primaryPayer.payer_name || "",
        p.payee_name,
        p.tin_type,
        p.tin_masked,
        p.account_number,
        p.address,
        p.city,
        p.state,
        p.zip,
        formatPlainDollars(p.box1_cents),
        formatPlainDollars(p.box4_cents)
      ];
    });
    var irisCsv = buildCsvFromRows(irisHeaders, irisRows);

    var jsonObj = {
      format: "irs_fire_1220",
      parser: "vergedocs-browser-fire1220",
      filename: filename,
      pii_masking: "All TINs/SSNs masked in browser output; 0 bytes uploaded",
      record_counts: recordCounts,
      transmitter: transmitter,
      payers: payers,
      control_tie_out: {
        status: tieOutPass ? "PASS" : (controls.length ? "VARIANCE_DETECTED" : "NO_C_RECORD"),
        parsed_b_payees: payees.length,
        c_record_payees: controlPayees,
        b_sum_box1: formatMoneyCents(sumBox1),
        c_control_box1: formatMoneyCents(controlBox1),
        box1_variance: formatMoneyCents(box1Variance),
        b_sum_box4: formatMoneyCents(sumBox4),
        c_control_box4: formatMoneyCents(controlBox4),
        leading_zero_zips_preserved: leadingZeroZips
      },
      payees: payees,
      end_of_transmission: endRecord
    };

    var mdLines = [
      "# IRS Pub. 1220 FIRE Batch Audit: " + formType + " (`" + filename + "`)",
      "",
      "- **Payer:** " + (primaryPayer.payer_name || "N/A") + " (`" + (primaryPayer.tin_masked || "—") + "`) · **Tax Year:** " + (primaryPayer.tax_year || (transmitter && transmitter.tax_year) || "N/A"),
      "- **Record Topology:** T:" + recordCounts.T + " · A:" + recordCounts.A + " · B:" + recordCounts.B + " · C:" + recordCounts.C + " · F:" + recordCounts.F + " (750-byte fixed-width)",
      "- **Box 1 Control Tie-Out:** **" + (tieOutPass ? "PASS ($0.00 variance)" : formatMoneyCents(box1Variance) + " variance") + "** — Sum(B) = `" + formatMoneyCents(sumBox1) + "` vs C-Record = `" + formatMoneyCents(controlBox1) + "`",
      "- **Leading-Zero ZIPs Preserved:** " + leadingZeroZips + " payee(s) · **TIN Masking:** Active",
      "",
      "## Payee B-Records (Masked TINs)",
      "",
      mdTable(
        ["Account", "Payee Name", "TIN Type", "Masked TIN", "City / State", "ZIP", "Box 1", "Box 4"],
        payees.map(function (p) {
          return [
            p.account_number || "—",
            p.payee_name,
            p.tin_type,
            "`" + p.tin_masked + "`",
            p.city + ", " + p.state,
            "`" + p.zip + "`",
            p.box1_formatted,
            p.box4_formatted
          ];
        })
      ),
      "",
      "## IRS IRIS CSV Preview",
      "",
      "```csv",
      irisCsv,
      "```"
    ];

    var htmlParts = [];
    htmlParts.push(renderKpiRow([
      { label: "Form Type", value: formType },
      { label: "Payee B-Records", value: String(payees.length) },
      { label: "Box 1 Sum (B)", value: formatMoneyCents(sumBox1) },
      { label: "C-Record Tie-Out", value: tieOutPass ? "PASS · $0.00" : "Variance", accent: tieOutPass },
      { label: "Box 4 Withheld", value: formatMoneyCents(sumBox4) },
      { label: "0-Prefix ZIPs", value: leadingZeroZips + " kept" }
    ]));

    htmlParts.push(renderDataTable(
      "Payee B-Records (TINs Automatically Masked)",
      "T:" + recordCounts.T + " · A:" + recordCounts.A + " · B:" + recordCounts.B + " · C:" + recordCounts.C + " · F:" + recordCounts.F + " · 750-byte fixed width",
      ["Account", "Payee Name", "TIN Type", "Masked TIN", "Location", "ZIP", "Box 1 Comp", "Box 4 Withheld"],
      payees.map(function (p) {
        return [
          '<span class="vd-pill-mono">' + escapeHtml(p.account_number || "—") + "</span>",
          "<strong>" + escapeHtml(p.payee_name) + "</strong>",
          escapeHtml(p.tin_type),
          '<span class="vd-pill-mono">' + escapeHtml(p.tin_masked) + "</span>",
          escapeHtml(p.city + ", " + p.state),
          '<span class="vd-pill-mono">' + escapeHtml(p.zip) + "</span>",
          "<strong>" + escapeHtml(p.box1_formatted) + "</strong>",
          escapeHtml(p.box4_formatted)
        ];
      }),
      true
    ));

    htmlParts.push(
      '<div class="vd-pg-subblock">' +
        '<div class="vd-pg-table-head">' +
          '<div><h3 class="vd-pg-table-title">IRS IRIS Upload CSV Preview</h3>' +
          '<span class="vd-pg-table-sub">Ready for IRIS bulk import with leading-zero ZIP preservation</span></div>' +
          '<span class="vd-pg-badge vd-pg-badge--ok">' + (tieOutPass ? "Control Tie-Out Verified" : "Check Control Totals") + "</span>" +
        "</div>" +
        '<pre class="vd-pg-mini-code"><code>' + escapeHtml(irisCsv) + "</code></pre>" +
      "</div>"
    );

    return {
      formatLabel: "IRS FIRE 1220 (" + formType + ")",
      filename: filename,
      json: jsonObj,
      markdown: mdLines.join("\n"),
      tablesHtml: htmlParts.join(""),
      downloadExt: { tables: "csv", markdown: "md", json: "json" },
      csvExport: irisCsv
    };
  }

  /* -------------------------------------------------------------------------
   * 5. Parser 3: Real RFC 5322 / MIME (.eml) eDiscovery Parser
   * ------------------------------------------------------------------------- */
  function decodeQuotedPrintable(str) {
    return str
      .replace(/=\r?\n/g, "")
      .replace(/=([0-9A-Fa-f]{2})/g, function (_, hex) {
        return String.fromCharCode(parseInt(hex, 16));
      });
  }

  function parseHeadersBlock(rawHeaderText) {
    var unfolded = rawHeaderText.replace(/\r?\n[ \t]+/g, " ");
    var lines = unfolded.split(/\r?\n/);
    var headers = {};
    var order = [];
    lines.forEach(function (line) {
      var idx = line.indexOf(":");
      if (idx <= 0) return;
      var name = line.slice(0, idx).trim();
      var val = line.slice(idx + 1).trim();
      var key = name.toLowerCase();
      if (!headers[key]) {
        headers[key] = { name: name, value: val };
        order.push(key);
      } else {
        headers[key].value += "; " + val;
      }
    });
    return { map: headers, order: order };
  }

  function stripHtmlTags(html) {
    return html
      .replace(/<style[\s\S]*?<\/style>/gi, " ")
      .replace(/<script[\s\S]*?<\/script>/gi, " ")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<\/p>/gi, "\n\n")
      .replace(/<[^>]+>/g, "")
      .replace(/&nbsp;/g, " ")
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .trim();
  }

  function splitEmailTurns(bodyText, rootFrom, rootDate) {
    var lines = bodyText.replace(/\r\n/g, "\n").split("\n");
    var turns = [];
    var current = {
      turn: 1,
      sender: rootFrom || "Sender",
      timestamp: rootDate || "",
      lines: []
    };

    var replyRegex = /^On\s+(.+?)\s+(.+?)\s+wrote:\s*$/i;
    var origRegex = /^-{3,}\s*Original Message\s*-{3,}/i;

    for (var i = 0; i < lines.length; i++) {
      var raw = lines[i];
      var unquoted = raw.replace(/^(?:>\s*)+/, "");
      var m = unquoted.match(replyRegex);
      if (m) {
        turns.push(current);
        current = {
          turn: turns.length + 1,
          sender: m[2].trim(),
          timestamp: m[1].trim(),
          lines: []
        };
      } else if (origRegex.test(unquoted)) {
        turns.push(current);
        current = {
          turn: turns.length + 1,
          sender: "Quoted Sender",
          timestamp: "",
          lines: []
        };
      } else {
        current.lines.push(unquoted);
      }
    }
    turns.push(current);

    return turns
      .map(function (t, idx) {
        var text = t.lines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
        return {
          turn: idx + 1,
          sender: t.sender,
          timestamp: t.timestamp,
          body: text,
          excerpt: text.replace(/\s+/g, " ").slice(0, 150) + (text.length > 150 ? "..." : "")
        };
      })
      .filter(function (t) { return t.body.length > 0; });
  }

  function parseEML(text, filename) {
    var normalized = text.replace(/\r\n/g, "\n");
    var splitIdx = normalized.indexOf("\n\n");
    var rawHeaders = splitIdx >= 0 ? normalized.slice(0, splitIdx) : normalized;
    var rawBody = splitIdx >= 0 ? normalized.slice(splitIdx + 2) : "";

    var parsedHdrs = parseHeadersBlock(rawHeaders);
    var hMap = parsedHdrs.map;
    function getH(k) { return (hMap[k] && hMap[k].value) || ""; }

    var contentType = getH("content-type") || "text/plain";
    var boundaryMatch = contentType.match(/boundary=(?:"([^"]+)"|([^;\s]+))/i);
    var plainBody = "";
    var htmlBody = "";
    var attachments = [];

    if (boundaryMatch) {
      var boundary = boundaryMatch[1] || boundaryMatch[2];
      var parts = rawBody.split("--" + boundary);
      for (var i = 1; i < parts.length; i++) {
        var part = parts[i];
        if (!part || part.trim() === "--" || part.indexOf("--") === 0) continue;
        part = part.replace(/^\n/, "");
        var pSplit = part.indexOf("\n\n");
        var pHdrText = pSplit >= 0 ? part.slice(0, pSplit) : "";
        var pBody = pSplit >= 0 ? part.slice(pSplit + 2).replace(/\n$/, "") : "";
        var pHdr = parseHeadersBlock(pHdrText).map;
        var pCt = (pHdr["content-type"] && pHdr["content-type"].value) || "text/plain";
        var pDisp = (pHdr["content-disposition"] && pHdr["content-disposition"].value) || "";
        var pEnc = ((pHdr["content-transfer-encoding"] && pHdr["content-transfer-encoding"].value) || "7bit").toLowerCase();

        var fnMatch = (pDisp + "; " + pCt).match(/filename="([^"]+)"|filename=([^;\s]+)|name="([^"]+)"|name=([^;\s]+)/i);
        var attName = fnMatch ? (fnMatch[1] || fnMatch[2] || fnMatch[3] || fnMatch[4]) : "";

        if (/attachment/i.test(pDisp) || attName) {
          var estBytes = pEnc.indexOf("base64") >= 0
            ? Math.floor(pBody.replace(/\s+/g, "").length * 0.75)
            : pBody.length;
          attachments.push({
            filename: attName || ("attachment_" + (attachments.length + 1)),
            content_type: pCt.split(";")[0].trim(),
            encoding: pEnc,
            size_bytes: estBytes
          });
        } else if (/^text\/plain/i.test(pCt) && !plainBody) {
          plainBody = pEnc.indexOf("quoted-printable") >= 0 ? decodeQuotedPrintable(pBody) : pBody;
        } else if (/^text\/html/i.test(pCt) && !htmlBody) {
          htmlBody = pEnc.indexOf("quoted-printable") >= 0 ? decodeQuotedPrintable(pBody) : pBody;
        }
      }
    } else {
      var enc = (getH("content-transfer-encoding") || "7bit").toLowerCase();
      var decoded = enc.indexOf("quoted-printable") >= 0 ? decodeQuotedPrintable(rawBody) : rawBody;
      if (/^text\/html/i.test(contentType)) htmlBody = decoded;
      else plainBody = decoded;
    }

    var finalBody = (plainBody || stripHtmlTags(htmlBody) || "").trim();
    var turns = splitEmailTurns(finalBody, getH("from"), getH("date"));

    var keyHeaders = [];
    parsedHdrs.order.forEach(function (k) {
      if (["from", "to", "cc", "date", "subject", "message-id", "in-reply-to", "x-matter-id", "x-privilege-flag"].indexOf(k) >= 0) {
        keyHeaders.push({ header: hMap[k].name, value: hMap[k].value });
      }
    });
    if (!keyHeaders.length) {
      parsedHdrs.order.slice(0, 10).forEach(function (k) {
        keyHeaders.push({ header: hMap[k].name, value: hMap[k].value });
      });
    }

    var jsonObj = {
      format: "eml",
      parser: "vergedocs-browser-eml",
      filename: filename,
      envelope: {
        subject: getH("subject"),
        from: getH("from"),
        to: getH("to"),
        cc: getH("cc"),
        date: getH("date"),
        message_id: getH("message-id"),
        matter_id: getH("x-matter-id") || null,
        privilege_flag: getH("x-privilege-flag") || null
      },
      summary: {
        headers_count: parsedHdrs.order.length,
        thread_turns: turns.length,
        attachments_count: attachments.length
      },
      turns: turns,
      attachments: attachments
    };

    var mdLines = [
      "# eDiscovery Thread: " + (getH("subject") || filename),
      "",
      "- **From:** " + (getH("from") || "—"),
      "- **To:** " + (getH("to") || "—"),
      getH("cc") ? "- **Cc:** " + getH("cc") : null,
      "- **Date:** " + (getH("date") || "—"),
      getH("x-matter-id") ? "- **Matter ID:** `" + getH("x-matter-id") + "`" : null,
      getH("x-privilege-flag") ? "- **Privilege Flag:** `" + getH("x-privilege-flag") + "`" : null,
      "- **Thread Turns:** " + turns.length + " · **MIME Attachments:** " + attachments.length,
      ""
    ].filter(function (x) { return x !== null; });

    turns.forEach(function (t) {
      mdLines.push("## Turn " + t.turn + " — " + t.sender + (t.timestamp ? " (" + t.timestamp + ")" : ""), "", t.body, "");
    });

    if (attachments.length) {
      mdLines.push("## MIME Attachments", "", mdTable(
        ["Filename", "Content-Type", "Encoding", "Estimated Size"],
        attachments.map(function (a) {
          return [a.filename, a.content_type, a.encoding, formatBytes(a.size_bytes)];
        })
      ));
    }

    var htmlParts = [];
    htmlParts.push(renderKpiRow([
      { label: "RFC 5322 Headers", value: String(parsedHdrs.order.length) },
      { label: "Thread Turns", value: String(turns.length), accent: true },
      { label: "MIME Attachments", value: String(attachments.length) },
      { label: "Matter / Tag", value: getH("x-matter-id") || "Standard" }
    ]));

    htmlParts.push(renderDataTable(
      "RFC 5322 Envelope Metadata",
      "Extracted deterministically without remote image loading",
      ["Header", "Value"],
      keyHeaders.map(function (h) {
        return ['<span class="vd-pill-mono">' + escapeHtml(h.header) + "</span>", escapeHtml(h.value)];
      }),
      true
    ));

    htmlParts.push(renderDataTable(
      "Conversation Turns (" + turns.length + ")",
      "Chronological reply chain segmented for RAG chunking",
      ["Turn", "Sender", "Timestamp", "Message Excerpt"],
      turns.map(function (t) {
        return [
          '<span class="vd-pill-mono">#' + t.turn + "</span>",
          "<strong>" + escapeHtml(t.sender) + "</strong>",
          escapeHtml(t.timestamp || "—"),
          escapeHtml(t.excerpt)
        ];
      }),
      true
    ));

    if (attachments.length) {
      htmlParts.push(renderDataTable(
        "MIME Attachments Inventory",
        attachments.length + " embedded part(s) detected",
        ["Filename", "Content-Type", "Encoding", "Decoded Size"],
        attachments.map(function (a) {
          return [
            "<strong>" + escapeHtml(a.filename) + "</strong>",
            '<span class="vd-pill-mono">' + escapeHtml(a.content_type) + "</span>",
            escapeHtml(a.encoding),
            escapeHtml(formatBytes(a.size_bytes))
          ];
        }),
        true
      ));
    }

    return {
      formatLabel: "RFC 5322 Email (.eml)",
      filename: filename,
      json: jsonObj,
      markdown: mdLines.join("\n"),
      tablesHtml: htmlParts.join(""),
      downloadExt: { tables: "csv", markdown: "md", json: "json" },
      csvExport: buildCsvFromRows(
        ["turn", "sender", "timestamp", "body"],
        turns.map(function (t) { return [t.turn, t.sender, t.timestamp, t.body]; })
      )
    };
  }

  /* -------------------------------------------------------------------------
   * 6. Parser 4: Real RFC 4180 CSV / TSV Parser
   * ------------------------------------------------------------------------- */
  function detectDelimiter(text, filename) {
    if (/\.tsv$|\.tab$/i.test(filename)) return "\t";
    var sample = text.split(/\r?\n/).slice(0, 5).join("\n");
    var tabs = (sample.match(/\t/g) || []).length;
    var commas = (sample.match(/,/g) || []).length;
    var semis = (sample.match(/;/g) || []).length;
    if (tabs > commas && tabs >= semis) return "\t";
    if (semis > commas && semis > tabs) return ";";
    return ",";
  }

  function parseCSVRows(text, delimiter) {
    var rows = [];
    var row = [];
    var field = "";
    var inQuotes = false;
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      var next = text[i + 1];
      if (inQuotes) {
        if (ch === '"' && next === '"') {
          field += '"';
          i++;
        } else if (ch === '"') {
          inQuotes = false;
        } else {
          field += ch;
        }
      } else {
        if (ch === '"') {
          inQuotes = true;
        } else if (ch === delimiter) {
          row.push(field);
          field = "";
        } else if (ch === "\r" && next === "\n") {
          row.push(field);
          rows.push(row);
          row = [];
          field = "";
          i++;
        } else if (ch === "\n" || ch === "\r") {
          row.push(field);
          rows.push(row);
          row = [];
          field = "";
        } else {
          field += ch;
        }
      }
    }
    if (field.length > 0 || row.length > 0) {
      row.push(field);
      rows.push(row);
    }
    return rows.filter(function (r) {
      return r.length > 1 || (r[0] && r[0].trim().length > 0);
    });
  }

  function inferColumnType(values) {
    var nonEmpty = values.filter(function (v) { return String(v).trim() !== ""; });
    if (!nonEmpty.length) return "empty";
    if (nonEmpty.every(function (v) { return /^-?\d+$/.test(v.trim()); })) return "integer";
    if (nonEmpty.every(function (v) { return /^-?\d+(\.\d+)?$/.test(v.trim()); })) return "number";
    if (nonEmpty.every(function (v) { return /^\$?-?[\d,]+(\.\d{2})?$/.test(v.trim()); })) return "currency";
    if (nonEmpty.every(function (v) { return /^(true|false|yes|no)$/i.test(v.trim()); })) return "boolean";
    if (nonEmpty.every(function (v) { return /^\d{4}-\d{2}-\d{2}/.test(v.trim()); })) return "date";
    return "string";
  }

  function parseDelimited(text, filename) {
    var delim = detectDelimiter(text, filename);
    var delimName = delim === "\t" ? "TSV (Tab)" : delim === ";" ? "CSV (Semicolon)" : "CSV (Comma)";
    var allRows = parseCSVRows(text, delim);
    var headers = allRows.length ? allRows[0].map(function (h, idx) { return h.trim() || ("col_" + (idx + 1)); }) : [];
    var dataRows = allRows.slice(1);

    var schema = headers.map(function (h, idx) {
      var colVals = dataRows.map(function (r) { return r[idx] !== undefined ? r[idx] : ""; });
      var empties = colVals.filter(function (v) { return String(v).trim() === ""; }).length;
      return {
        column: h,
        type: inferColumnType(colVals),
        non_empty: dataRows.length - empties,
        empty: empties
      };
    });

    var records = dataRows.slice(0, 500).map(function (r) {
      var o = {};
      headers.forEach(function (h, idx) { o[h] = r[idx] !== undefined ? r[idx] : ""; });
      return o;
    });

    var jsonObj = {
      format: delim === "\t" ? "tsv" : "csv",
      parser: "vergedocs-browser-delimited",
      filename: filename,
      delimiter: delimName,
      summary: {
        rows_count: dataRows.length,
        columns_count: headers.length
      },
      schema: schema,
      rows: records
    };

    var previewRows = dataRows.slice(0, 50).map(function (r) {
      return headers.map(function (_, idx) { return r[idx] !== undefined ? r[idx] : ""; });
    });

    var mdLines = [
      "# Structured Table: `" + filename + "`",
      "",
      "- **Format:** " + delimName + " · **Rows:** " + dataRows.length + " · **Columns:** " + headers.length,
      "",
      mdTable(headers, previewRows)
    ];
    if (dataRows.length > 50) {
      mdLines.push("", "_Showing first 50 of " + dataRows.length + " rows in Markdown preview._");
    }

    var htmlParts = [];
    htmlParts.push(renderKpiRow([
      { label: "Format", value: delimName },
      { label: "Data Rows", value: String(dataRows.length), accent: true },
      { label: "Columns", value: String(headers.length) }
    ]));

    htmlParts.push(renderDataTable(
      "Parsed Records",
      dataRows.length > 200 ? ("Showing first 200 of " + dataRows.length + " rows") : (dataRows.length + " rows parsed"),
      headers,
      dataRows.slice(0, 200).map(function (r) {
        return headers.map(function (_, idx) { return escapeHtml(r[idx] !== undefined ? r[idx] : ""); });
      }),
      true
    ));

    htmlParts.push(renderDataTable(
      "Inferred Column Schema",
      headers.length + " columns profiled",
      ["Column", "Inferred Type", "Populated", "Empty"],
      schema.map(function (s) {
        return [
          "<strong>" + escapeHtml(s.column) + "</strong>",
          '<span class="vd-pill-mono">' + escapeHtml(s.type) + "</span>",
          escapeHtml(s.non_empty),
          escapeHtml(s.empty)
        ];
      }),
      true
    ));

    return {
      formatLabel: delimName,
      filename: filename,
      json: jsonObj,
      markdown: mdLines.join("\n"),
      tablesHtml: htmlParts.join(""),
      downloadExt: { tables: "csv", markdown: "md", json: "json" },
      csvExport: buildCsvFromRows(headers, dataRows.map(function (r) {
        return headers.map(function (_, idx) { return r[idx] !== undefined ? r[idx] : ""; });
      }))
    };
  }

  /* -------------------------------------------------------------------------
   * 7. Binary Format Inspector (Zero-Upload Detection for .mpp/.pub/.mdb/.vsdx/.pst/.wpd)
   * ------------------------------------------------------------------------- */
  function inspectBinaryFile(bytes, filename) {
    var ext = (filename.split(".").pop() || "").toLowerCase();
    var hex = [];
    for (var i = 0; i < Math.min(bytes.length, 16); i++) {
      hex.push((bytes[i] < 16 ? "0" : "") + bytes[i].toString(16).toUpperCase());
    }
    var magic = hex.join(" ");
    var container = "Native Binary Stream";
    if (bytes.length >= 4 && bytes[0] === 0xD0 && bytes[1] === 0xCF && bytes[2] === 0x11 && bytes[3] === 0xE0) {
      container = "OLE2 / Compound Binary File (CFBF)";
    } else if (bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4B && bytes[2] === 0x03 && bytes[3] === 0x04) {
      container = "Open Packaging Convention (ZIP / XML)";
    } else if (bytes.length >= 4 && bytes[0] === 0x21 && bytes[1] === 0x42 && bytes[2] === 0x44 && bytes[3] === 0x4E) {
      container = "Microsoft Outlook PST / OST (!BDN)";
    }

    var cliCmd = "pip install vergedocs && vergedocs parse \"" + filename + "\" --format markdown";
    var jsonObj = {
      format: ext || "binary",
      parser: "vergedocs-browser-inspector",
      filename: filename,
      size_bytes: bytes.length,
      detected_container: container,
      magic_header_hex: magic,
      browser_parsed: false,
      recommended_engine: "VergeDocs Python SDK / VergeDocs Airgap Docker",
      cli_command: cliCmd
    };

    var md = [
      "# Binary Enterprise File Detected: `" + filename + "`",
      "",
      "- **Container Signature:** " + container + " (`" + magic + "`)",
      "- **File Size:** " + formatBytes(bytes.length) + " (inspected locally in RAM — 0 bytes uploaded)",
      "- **Full Native Binary Extraction:** Run locally with the VergeDocs Python CLI or self-hosted Airgap Docker container:",
      "",
      "```bash",
      cliCmd,
      "```"
    ].join("\n");

    var html =
      renderKpiRow([
        { label: "Detected Format", value: "." + (ext || "bin"), accent: true },
        { label: "File Size", value: formatBytes(bytes.length) },
        { label: "Bytes Uploaded", value: "0 B" }
      ]) +
      '<div class="vd-pg-notice">' +
        '<h3>Native Binary Format Detected Locally</h3>' +
        '<p><strong>' + escapeHtml(filename) + '</strong> uses <code>' + escapeHtml(container) + '</code> (magic bytes <code>' + escapeHtml(magic) + '</code>). Browser-only parsing covers text &amp; fixed-width enterprise formats (<code>.xer</code>, IRS FIRE <code>1099</code>, <code>.eml</code>, <code>.csv</code>/<code>.tsv</code>). For full binary extraction of <code>.mpp</code>, <code>.pub</code>, <code>.mdb</code>, <code>.vsdx</code>, <code>.wpd</code>, and <code>.pst</code> with zero uploads, run VergeDocs locally:</p>' +
        '<pre class="vd-pg-mini-code"><code>' + escapeHtml(cliCmd) + '</code></pre>' +
        '<div class="vd-btn-row" style="margin-top:16px;">' +
          '<a class="vd-btn vd-btn--pine vd-btn--sm" href="/airgap/">Deploy VergeDocs Airgap</a>' +
          '<a class="vd-btn vd-btn--outline vd-btn--sm" href="/pricing/#cloud">Python SDK &amp; API</a>' +
        '</div>' +
      '</div>';

    return {
      formatLabel: "Binary (." + (ext || "bin") + ")",
      filename: filename,
      json: jsonObj,
      markdown: md,
      tablesHtml: html,
      downloadExt: { tables: "json", markdown: "md", json: "json" },
      csvExport: JSON.stringify(jsonObj, null, 2)
    };
  }

  /* -------------------------------------------------------------------------
   * 8. HTML Rendering & CSV Export Helpers
   * ------------------------------------------------------------------------- */
  function buildCsvFromRows(headers, rows) {
    var lines = [headers.map(csvEscape).join(",")];
    rows.forEach(function (r) {
      lines.push(r.map(csvEscape).join(","));
    });
    return lines.join("\n");
  }

  function renderKpiRow(items) {
    return (
      '<div class="vd-pg-kpis">' +
      items.map(function (k) {
        return (
          '<div class="vd-pg-kpi' + (k.accent ? " vd-pg-kpi--accent" : "") + '">' +
            '<span class="vd-pg-kpi-label">' + escapeHtml(k.label) + "</span>" +
            '<strong class="vd-pg-kpi-val">' + escapeHtml(k.value) + "</strong>" +
          "</div>"
        );
      }).join("") +
      "</div>"
    );
  }

  function renderDataTable(title, subtitle, headers, rows, cellsAreHtml) {
    return (
      '<div class="vd-pg-subblock">' +
        '<div class="vd-pg-table-head">' +
          '<div>' +
            '<h3 class="vd-pg-table-title">' + escapeHtml(title) + "</h3>" +
            (subtitle ? '<span class="vd-pg-table-sub">' + escapeHtml(subtitle) + "</span>" : "") +
          "</div>" +
        "</div>" +
        '<div class="vd-table-wrap">' +
          '<table class="vd-table vd-pg-table">' +
            "<thead><tr>" +
              headers.map(function (h) { return "<th>" + escapeHtml(h) + "</th>"; }).join("") +
            "</tr></thead>" +
            "<tbody>" +
              rows.map(function (r) {
                return "<tr>" + r.map(function (cell) {
                  return "<td>" + (cellsAreHtml ? cell : escapeHtml(cell)) + "</td>";
                }).join("") + "</tr>";
              }).join("") +
            "</tbody>" +
          "</table>" +
        "</div>" +
      "</div>"
    );
  }

  /* -------------------------------------------------------------------------
   * 9. Auto-Detection & Dispatcher
   * ------------------------------------------------------------------------- */
  function detectTextFormat(text, filename) {
    var ext = (filename.split(".").pop() || "").toLowerCase();
    var head = text.slice(0, 2000);
    if (ext === "xer" || /^ERMHDR\t/.test(head) || /\n%T\t/.test(head)) {
      return "xer";
    }
    var firstLine = text.replace(/\r\n/g, "\n").split("\n")[0] || "";
    if (
      ext === "1099" ||
      ext === "fire" ||
      (firstLine.length >= 740 && firstLine.length <= 760 && /^[TABCF]20\d{2}/.test(firstLine)) ||
      (firstLine.length >= 1500 && firstLine.length % 750 === 0 && /^[TABCF]20\d{2}/.test(firstLine))
    ) {
      return "fire";
    }
    if (
      ext === "eml" ||
      (/^(?:Return-Path|Delivered-To|From|MIME-Version|Message-ID):/im.test(head) && /^Subject:/im.test(head))
    ) {
      return "eml";
    }
    return "delimited";
  }

  function parseTextDocument(text, filename, forcedType) {
    var t0 = performance.now();
    var type = forcedType || detectTextFormat(text, filename);
    var result;
    if (type === "xer") result = parseXER(text, filename);
    else if (type === "fire") result = parseFIRE(text, filename);
    else if (type === "eml") result = parseEML(text, filename);
    else result = parseDelimited(text, filename);
    var elapsed = performance.now() - t0;
    result.parseMs = elapsed;
    result.byteLength = new Blob([text]).size;
    result.rawText = text;
    if (result.json && typeof result.json === "object") {
      result.json.parse_ms = Number(elapsed.toFixed(2));
      result.json.size_bytes = result.byteLength;
    }
    return result;
  }

  /* -------------------------------------------------------------------------
   * 10. Playground UI Controller
   * ------------------------------------------------------------------------- */
  var root = document.querySelector("[data-playground-root]");
  if (!root) return;

  var sampleBtns = root.querySelectorAll("[data-sample-id]");
  var dropzone = root.querySelector("[data-dropzone]");
  var fileInput = root.querySelector("[data-file-input]");
  var outTabs = root.querySelectorAll("[data-out-tab]");
  var outPanels = root.querySelectorAll("[data-out-panel]");
  var tablesMount = root.querySelector("[data-tables-mount]");
  var mdMount = root.querySelector("[data-md-mount]");
  var jsonMount = root.querySelector("[data-json-mount]");
  var rawMount = root.querySelector("[data-raw-mount]");
  var fileBadge = root.querySelector("[data-active-file]");
  var formatBadge = root.querySelector("[data-active-format]");
  var timingBadge = root.querySelector("[data-parse-timing]");
  var copyBtn = root.querySelector("[data-pg-copy]");
  var downloadBtn = root.querySelector("[data-pg-download]");
  var statusLive = root.querySelector("[data-pg-status]");

  var activeTab = "tables";
  var activeSample = "xer";
  var lastResult = null;

  function setOutputTab(tabId) {
    activeTab = tabId;
    outTabs.forEach(function (btn) {
      var on = btn.getAttribute("data-out-tab") === tabId;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    outPanels.forEach(function (panel) {
      var on = panel.getAttribute("data-out-panel") === tabId;
      panel.classList.toggle("is-active", on);
      panel.hidden = !on;
    });
  }

  function renderResult(result) {
    lastResult = result;
    var msStr = result.parseMs < 1 ? result.parseMs.toFixed(2) : result.parseMs.toFixed(1);
    if (fileBadge) fileBadge.textContent = result.filename;
    if (formatBadge) formatBadge.textContent = result.formatLabel + " · " + formatBytes(result.byteLength);
    if (timingBadge) timingBadge.textContent = "Parsed in " + msStr + " ms · 0 B uploaded";
    if (tablesMount) tablesMount.innerHTML = result.tablesHtml;
    if (mdMount) mdMount.textContent = result.markdown;
    if (jsonMount) jsonMount.textContent = JSON.stringify(result.json, null, 2);
    if (rawMount) {
      rawMount.textContent = result.rawText
        ? (result.rawText.length > 20000 ? result.rawText.slice(0, 20000) + "\n\n... [truncated preview]" : result.rawText)
        : "[Binary file inspected locally in memory]";
    }
    if (statusLive) {
      statusLive.textContent = "Parsed " + result.filename + " in " + msStr + " milliseconds locally.";
    }
  }

  function loadSample(sampleId) {
    var sample = SAMPLES[sampleId];
    if (!sample) return;
    activeSample = sampleId;
    sampleBtns.forEach(function (btn) {
      var on = btn.getAttribute("data-sample-id") === sampleId;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var raw = sample.getContent();
    var res = parseTextDocument(raw, sample.filename, sampleId);
    renderResult(res);
  }

  function handleLocalFile(file) {
    if (!file) return;
    activeSample = "";
    sampleBtns.forEach(function (btn) {
      btn.classList.remove("is-active");
      btn.setAttribute("aria-pressed", "false");
    });

    var ext = (file.name.split(".").pop() || "").toLowerCase();
    var binaryExts = ["mpp", "mpt", "pub", "mdb", "accdb", "vsdx", "vsd", "wpd", "pst", "ost", "msg", "xps", "pdf", "docx", "xlsx"];

    var reader = new FileReader();
    if (binaryExts.indexOf(ext) >= 0) {
      reader.onload = function () {
        var t0 = performance.now();
        var bytes = new Uint8Array(reader.result || new ArrayBuffer(0));
        var res = inspectBinaryFile(bytes, file.name);
        res.parseMs = performance.now() - t0;
        res.byteLength = file.size;
        res.json.parse_ms = Number(res.parseMs.toFixed(2));
        renderResult(res);
      };
      reader.readAsArrayBuffer(file);
    } else {
      reader.onload = function () {
        var content = String(reader.result || "");
        var res = parseTextDocument(content, file.name);
        renderResult(res);
      };
      reader.readAsText(file);
    }
  }

  function getActiveOutputPayload() {
    if (!lastResult) return { text: "", ext: "txt", mime: "text/plain" };
    if (activeTab === "markdown") {
      return { text: lastResult.markdown, ext: "md", mime: "text/markdown;charset=utf-8" };
    }
    if (activeTab === "json") {
      return { text: JSON.stringify(lastResult.json, null, 2), ext: "json", mime: "application/json;charset=utf-8" };
    }
    var tblExt = (lastResult.downloadExt && lastResult.downloadExt.tables) || "csv";
    return {
      text: lastResult.csvExport || lastResult.markdown,
      ext: tblExt,
      mime: tblExt === "csv" ? "text/csv;charset=utf-8" : "application/json;charset=utf-8"
    };
  }

  sampleBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      loadSample(btn.getAttribute("data-sample-id"));
    });
  });

  outTabs.forEach(function (btn) {
    btn.addEventListener("click", function () {
      setOutputTab(btn.getAttribute("data-out-tab"));
    });
  });

  if (fileInput) {
    fileInput.addEventListener("change", function () {
      if (fileInput.files && fileInput.files[0]) {
        handleLocalFile(fileInput.files[0]);
        fileInput.value = "";
      }
    });
  }

  if (dropzone) {
    ["dragenter", "dragover"].forEach(function (evt) {
      dropzone.addEventListener(evt, function (e) {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach(function (evt) {
      dropzone.addEventListener(evt, function (e) {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.remove("is-dragover");
      });
    });
    dropzone.addEventListener("drop", function (e) {
      var files = e.dataTransfer && e.dataTransfer.files;
      if (files && files[0]) {
        handleLocalFile(files[0]);
      }
    });
  }

  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var payload = getActiveOutputPayload();
      var prev = copyBtn.textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(payload.text).then(function () {
          copyBtn.textContent = "Copied";
          setTimeout(function () { copyBtn.textContent = prev; }, 1600);
        });
      }
    });
  }

  if (downloadBtn) {
    downloadBtn.addEventListener("click", function () {
      if (!lastResult) return;
      var payload = getActiveOutputPayload();
      var baseName = lastResult.filename.replace(/\.[^.]+$/, "");
      var outName = baseName + ".vergedocs." + payload.ext;
      var blob = new Blob([payload.text], { type: payload.mime });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = outName;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    });
  }

  // Initial load: parse default Primavera P6 .xer sample immediately
  setOutputTab("tables");
  loadSample("xer");
})();
