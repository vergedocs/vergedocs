/**
 * VergeDocs — Zero-Dependency Native JavaScript Fallback Extractors.
 *
 * Provides out-of-the-box offline extraction in Node.js (zero Python or external
 * packages required) for:
 *   - Primavera P6 schedules (.xer)
 *   - Delimited spreadsheets (.csv / .tsv)
 *   - IRS Pub. 1220 FIRE 750-byte fixed-width 1099 filings (.fire / .txt)
 *
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

import path from "node:path";
import { performance } from "node:perf_hooks";

export class VergeDocsError extends Error {
  constructor(code, message, statusCode = 422, details = {}) {
    super(message);
    this.name = "VergeDocsError";
    this.code = code;
    this.statusCode = statusCode;
    this.details = details;
  }
}

export const JS_NATIVE_FORMATS = {
  xer: {
    format: "xer",
    extension: ".xer",
    name: "Primavera P6 Schedule (XER)",
    media_type: "application/x-primavera-xer",
    engine: "vergedocs-js-xer",
    capabilities: ["tables", "wbs_hierarchy", "predecessors", "markdown", "chunks"],
  },
  csv: {
    format: "csv",
    extension: ".csv",
    name: "Comma/Delimited Values (CSV)",
    media_type: "text/csv",
    engine: "vergedocs-js-csv",
    capabilities: ["dialect_sniff", "tables", "markdown", "chunks"],
  },
  fire: {
    format: "fire",
    extension: ".fire",
    name: "IRS Pub. 1220 FIRE Fixed-Width 1099",
    media_type: "text/x-irs-fire",
    engine: "vergedocs-js-fire",
    capabilities: ["t_a_b_c_k_f_records", "tin_masking", "iris_csv_rows", "control_validation", "markdown", "chunks"],
  },
};

export const PYTHON_LOCAL_FORMATS = {
  vsdx: { format: "vsdx", extension: ".vsdx", name: "Microsoft Visio Drawing (VSDX)", media_type: "application/vnd.ms-visio.drawing" },
  ods: { format: "ods", extension: ".ods", name: "OpenDocument Spreadsheet (ODS)", media_type: "application/vnd.oasis.opendocument.spreadsheet" },
  odt: { format: "odt", extension: ".odt", name: "OpenDocument Text (ODT)", media_type: "application/vnd.oasis.opendocument.text" },
  odp: { format: "odp", extension: ".odp", name: "OpenDocument Presentation (ODP)", media_type: "application/vnd.oasis.opendocument.presentation" },
  rtf: { format: "rtf", extension: ".rtf", name: "Rich Text Format (RTF)", media_type: "application/rtf" },
  eml: { format: "eml", extension: ".eml", name: "Email Message (RFC 5322 EML)", media_type: "message/rfc822" },
  mbox: { format: "mbox", extension: ".mbox", name: "Email Mailbox Archive (MBOX)", media_type: "application/mbox" },
  docx: { format: "docx", extension: ".docx", name: "Microsoft Word Document (DOCX)", media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" },
  xlsx: { format: "xlsx", extension: ".xlsx", name: "Microsoft Excel Workbook (XLSX)", media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
  xps: { format: "xps", extension: ".xps", name: "XML Paper Specification (XPS/OXPS)", media_type: "application/vnd.ms-xpsdocument" },
};

export const ENTERPRISE_FORMATS = {
  mpp: { format: "mpp", extension: ".mpp", name: "Microsoft Project Schedule (MPP)", media_type: "application/vnd.ms-project" },
  pub: { format: "pub", extension: ".pub", name: "Microsoft Publisher (PUB)", media_type: "application/x-mspublisher" },
  mdb: { format: "mdb", extension: ".mdb", name: "Microsoft Access Legacy Database (MDB)", media_type: "application/x-msaccess" },
  accdb: { format: "accdb", extension: ".accdb", name: "Microsoft Access Database (ACCDB)", media_type: "application/x-msaccess" },
  wpd: { format: "wpd", extension: ".wpd", name: "Corel WordPerfect Document (WPD)", media_type: "application/vnd.wordperfect" },
  pst: { format: "pst", extension: ".pst", name: "Microsoft Outlook Personal Storage (PST)", media_type: "application/vnd.ms-outlook" },
};

const FORMAT_ALIASES = {
  oxps: "xps",
  tsv: "csv",
};

function decodeText(buf) {
  let text = Buffer.isBuffer(buf) ? buf.toString("utf8") : String(buf);
  if (text.charCodeAt(0) === 0xfeff) {
    text = text.slice(1);
  }
  return text;
}

function mdEscapeCell(value) {
  const s = value === null || value === undefined ? "" : String(value);
  return s.replace(/\s+/g, " ").trim().replace(/\|/g, "\\|");
}

function renderMarkdownTable(columns, rows) {
  if (!columns || columns.length === 0) return "";
  const header = `| ${columns.map(mdEscapeCell).join(" | ")} |`;
  const sep = `| ${columns.map(() => "---").join(" | ")} |`;
  const lines = [header, sep];
  for (const row of rows) {
    const padded = [];
    for (let i = 0; i < columns.length; i += 1) {
      padded.push(i < row.length ? row[i] : "");
    }
    lines.push(`| ${padded.map(mdEscapeCell).join(" | ")} |`);
  }
  return lines.join("\n");
}

export function buildChunks(markdown, chunkSize = 1500) {
  const maxLen = Math.max(200, Number.parseInt(chunkSize, 10) || 1500);
  const text = String(markdown || "").trim();
  if (!text) return [];

  const sections = [];
  let currentHeading = "Document";
  let currentLines = [];

  for (const line of text.split(/\r?\n/)) {
    const m = /^(#{1,4})\s+(.*)$/.exec(line);
    if (m) {
      if (currentLines.length > 0) {
        const body = currentLines.join("\n").trim();
        if (body) sections.push([currentHeading, body]);
      }
      currentHeading = m[2].trim();
      currentLines = [line];
    } else {
      currentLines.push(line);
    }
  }
  if (currentLines.length > 0) {
    const body = currentLines.join("\n").trim();
    if (body) sections.push([currentHeading, body]);
  }

  const chunks = [];
  let idx = 0;
  const pushChunk = (sectionTitle, chunkText) => {
    const trimmed = chunkText.trim();
    if (!trimmed) return;
    chunks.push({
      id: `chunk_${String(idx + 1).padStart(4, "0")}`,
      index: idx,
      section: sectionTitle,
      text: trimmed,
      char_count: trimmed.length,
    });
    idx += 1;
  };

  for (const [sectionTitle, body] of sections) {
    if (body.length <= maxLen) {
      pushChunk(sectionTitle, body);
      continue;
    }
    const blocks = body.split("\n\n");
    let buf = [];
    let bufLen = 0;
    for (const block of blocks) {
      if (buf.length > 0 && bufLen + block.length + 2 > maxLen) {
        pushChunk(sectionTitle, buf.join("\n\n"));
        buf = [];
        bufLen = 0;
      }
      if (block.length > maxLen) {
        const lines = block.split("\n");
        let lineBuf = [];
        let lineLen = 0;
        for (const ln of lines) {
          if (lineBuf.length > 0 && lineLen + ln.length + 1 > maxLen) {
            pushChunk(sectionTitle, lineBuf.join("\n"));
            lineBuf = [ln];
            lineLen = ln.length;
          } else {
            lineBuf.push(ln);
            lineLen += ln.length + 1;
          }
        }
        if (lineBuf.length > 0) {
          const joined = lineBuf.join("\n");
          buf.push(joined);
          bufLen += joined.length + 2;
        }
      } else {
        buf.push(block);
        bufLen += block.length + 2;
      }
    }
    if (buf.length > 0) {
      pushChunk(sectionTitle, buf.join("\n\n"));
    }
  }

  return chunks;
}

export function looksLikeIrsFire(data) {
  const sample = decodeText(Buffer.isBuffer(data) ? data.subarray(0, 4096) : data);
  const lines = sample.split(/\r?\n/).filter((l) => l.length > 0);
  if (lines.length === 0) return false;
  const first = lines[0];
  return first.length >= 748 && (first[0] === "T" || first[0] === "A" || first[0] === "B") && /^\d{4}$/.test(first.slice(1, 5));
}

export function detectFormat(data, filename = null, formatHint = null) {
  let candidate = "";
  if (formatHint) {
    candidate = String(formatHint).trim().toLowerCase().replace(/^\./, "");
  } else if (filename) {
    candidate = path.extname(filename).toLowerCase().replace(/^\./, "");
  }

  candidate = FORMAT_ALIASES[candidate] || candidate;

  if ((candidate === "" || candidate === "txt") && looksLikeIrsFire(data)) {
    return "fire";
  }

  if (candidate in JS_NATIVE_FORMATS || candidate in PYTHON_LOCAL_FORMATS || candidate in ENTERPRISE_FORMATS) {
    return candidate;
  }

  const head = decodeText(Buffer.isBuffer(data) ? data.subarray(0, 2048) : String(data).slice(0, 2048));
  if (head.startsWith("ERMHDR\t") || head.includes("\n%T\t")) {
    return "xer";
  }
  if (head.trimStart().startsWith("{\\rtf")) {
    return "rtf";
  }
  if (head.startsWith("From ")) {
    return "mbox";
  }

  return candidate || "unknown";
}

// ---------------------------------------------------------------------------
// 1. Primavera P6 .xer Native JS Extractor
// ---------------------------------------------------------------------------

export function extractXer(data) {
  const text = decodeText(data);
  const lines = text.split(/\r?\n/);

  let headerInfo = {};
  const tablesRaw = new Map();
  let currentTable = null;
  let currentFields = [];

  for (const rawLine of lines) {
    if (!rawLine) continue;
    if (rawLine.startsWith("ERMHDR")) {
      const parts = rawLine.split("\t");
      headerInfo = {
        version: parts[1] || "",
        export_date: parts[2] || "",
        currency: parts[7] || "",
      };
    } else if (rawLine.startsWith("%T\t")) {
      currentTable = rawLine.slice(3).trim();
      currentFields = [];
      if (!tablesRaw.has(currentTable)) {
        tablesRaw.set(currentTable, { fields: [], rows: [] });
      }
    } else if (rawLine.startsWith("%F\t") && currentTable) {
      currentFields = rawLine.split("\t").slice(1).map((f) => f.trim());
      tablesRaw.get(currentTable).fields = currentFields;
    } else if (rawLine.startsWith("%R\t") && currentTable && currentFields.length > 0) {
      const vals = rawLine.split("\t").slice(1);
      const rowObj = {};
      for (let i = 0; i < currentFields.length; i += 1) {
        rowObj[currentFields[i]] = i < vals.length ? vals[i] : "";
      }
      tablesRaw.get(currentTable).rows.push(rowObj);
    } else if (rawLine.startsWith("%E")) {
      break;
    }
  }

  if (tablesRaw.size === 0) {
    throw new VergeDocsError("parse_error", "No valid Primavera P6 %T/%F/%R tables found in XER input.");
  }

  const projects = tablesRaw.get("PROJECT")?.rows || [];
  const wbsRows = tablesRaw.get("PROJWBS")?.rows || [];
  const tasks = tablesRaw.get("TASK")?.rows || [];
  const preds = tablesRaw.get("TASKPRED")?.rows || [];

  const wbsById = new Map();
  for (const r of wbsRows) {
    if (r.wbs_id) wbsById.set(r.wbs_id, r);
  }

  const wbsPath = (wbsId) => {
    const chain = [];
    const seen = new Set();
    let curr = wbsId || "";
    while (curr && wbsById.has(curr) && !seen.has(curr)) {
      seen.add(curr);
      const node = wbsById.get(curr);
      chain.push(node.wbs_short_name || node.wbs_name || curr);
      curr = node.parent_wbs_id || "";
    }
    return chain.reverse().join(" / ");
  };

  const taskById = new Map();
  for (const t of tasks) {
    if (t.task_id) taskById.set(t.task_id, t);
  }

  const structuredTables = [];
  const mdParts = ["# Primavera P6 Schedule (XER)"];

  const metaEntries = Object.entries(headerInfo).filter(([, v]) => Boolean(v));
  if (metaEntries.length > 0) {
    mdParts.push(metaEntries.map(([k, v]) => `**${k}**: ${v}`).join(", "));
  }

  if (projects.length > 0) {
    const cols = ["proj_id", "proj_short_name", "plan_start_date", "plan_end_date", "last_recalc_date"];
    const rows = projects.map((p) => cols.map((c) => p[c] || ""));
    structuredTables.push({ name: "PROJECT", columns: cols, rows });
    mdParts.push(`## Projects\n\n${renderMarkdownTable(cols, rows)}`);
  }

  if (wbsRows.length > 0) {
    const cols = ["wbs_id", "wbs_short_name", "wbs_name", "parent_wbs_id", "wbs_path"];
    const rows = wbsRows.map((w) => [
      w.wbs_id || "",
      w.wbs_short_name || "",
      w.wbs_name || "",
      w.parent_wbs_id || "",
      wbsPath(w.wbs_id || ""),
    ]);
    structuredTables.push({ name: "PROJWBS", columns: cols, rows });
    mdParts.push(`## Work Breakdown Structure (PROJWBS)\n\n${renderMarkdownTable(cols, rows)}`);
  }

  if (tasks.length > 0) {
    const cols = [
      "task_code",
      "task_name",
      "wbs_path",
      "status_code",
      "target_drtn_hr_cnt",
      "early_start_date",
      "early_end_date",
      "total_float_hr_cnt",
    ];
    const rows = tasks.map((t) => [
      t.task_code || t.task_id || "",
      t.task_name || "",
      wbsPath(t.wbs_id || ""),
      t.status_code || "",
      t.target_drtn_hr_cnt || "",
      t.early_start_date || t.target_start_date || "",
      t.early_end_date || t.target_end_date || "",
      t.total_float_hr_cnt || "",
    ]);
    structuredTables.push({ name: "TASK", columns: cols, rows });
    mdParts.push(`## Activities (TASK)\n\n${renderMarkdownTable(cols, rows)}`);
  }

  if (preds.length > 0) {
    const cols = ["pred_task_code", "task_code", "pred_type", "lag_hr_cnt"];
    const rows = preds.map((p) => [
      taskById.get(p.pred_task_id || "")?.task_code || p.pred_task_id || "",
      taskById.get(p.task_id || "")?.task_code || p.task_id || "",
      p.pred_type || "",
      p.lag_hr_cnt || "0",
    ]);
    structuredTables.push({ name: "TASKPRED", columns: cols, rows });
    mdParts.push(`## Predecessor Relationships (TASKPRED)\n\n${renderMarkdownTable(cols, rows)}`);
  }

  const tablesDiscovered = {};
  for (const [name, entry] of tablesRaw.entries()) {
    tablesDiscovered[name] = entry.rows.length;
  }

  return {
    metadata: {
      header: headerInfo,
      tables_discovered: tablesDiscovered,
      project_count: projects.length,
      wbs_count: wbsRows.length,
      task_count: tasks.length,
      predecessor_count: preds.length,
    },
    tables: structuredTables,
    markdown: mdParts.join("\n\n"),
  };
}

// ---------------------------------------------------------------------------
// 2. Delimited CSV / TSV Native JS Extractor
// ---------------------------------------------------------------------------

function sniffDelimiter(sample) {
  const candidates = [",", "\t", ";", "|"];
  const lines = sample.split(/\r?\n/).filter((l) => l.trim().length > 0).slice(0, 10);
  if (lines.length === 0) return ",";

  let bestDelim = ",";
  let bestScore = -1;
  for (const delim of candidates) {
    const counts = lines.map((line) => {
      let inQuotes = false;
      let count = 0;
      for (let i = 0; i < line.length; i += 1) {
        const ch = line[i];
        if (ch === '"') inQuotes = !inQuotes;
        else if (!inQuotes && ch === delim) count += 1;
      }
      return count;
    });
    const nonZero = counts.filter((c) => c > 0);
    if (nonZero.length === 0) continue;
    const consistent = counts.every((c) => c === counts[0]);
    const score = (consistent ? 1000 : 0) + counts.reduce((a, b) => a + b, 0);
    if (score > bestScore) {
      bestScore = score;
      bestDelim = delim;
    }
  }
  return bestDelim;
}

function parseDelimited(text, delimiter) {
  const rows = [];
  let row = [];
  let cell = "";
  let inQuotes = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const next = i + 1 < text.length ? text[i + 1] : "";

    if (inQuotes) {
      if (ch === '"' && next === '"') {
        cell += '"';
        i += 1;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === delimiter) {
      row.push(cell);
      cell = "";
    } else if (ch === "\r" && next === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
      i += 1;
    } else if (ch === "\n" || ch === "\r") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += ch;
    }
  }

  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }

  return rows.filter((r) => r.some((c) => c.trim().length > 0));
}

export function extractCsv(data) {
  const text = decodeText(data);
  const delimiter = sniffDelimiter(text.slice(0, 4096));
  const rows = parseDelimited(text, delimiter);
  if (rows.length === 0) {
    throw new VergeDocsError("parse_error", "CSV input is empty.");
  }
  const maxCols = Math.max(...rows.map((r) => r.length));
  const norm = rows.map((r) => [...r, ...Array(maxCols - r.length).fill("")]);
  const cols = norm[0];
  const body = norm.slice(1);
  return {
    metadata: {
      row_count: body.length,
      column_count: cols.length,
      delimiter,
    },
    tables: [{ name: "csv_data", columns: cols, rows: body }],
    markdown: `# Delimited Table (CSV)\n\n${renderMarkdownTable(cols, body)}`,
  };
}

// ---------------------------------------------------------------------------
// 3. IRS Pub. 1220 FIRE Fixed-Width 1099 Native JS Extractor
// ---------------------------------------------------------------------------

const IRS_RETURN_TYPES = {
  A: "1099-MISC",
  NE: "1099-NEC",
  6: "1099-INT",
  1: "1099-DIV",
  B: "1099-B",
  9: "1099-R",
  MC: "1099-K",
  3: "1099-G",
  5: "1099-C",
  S: "1099-S",
  7: "1099-PATR",
  2: "1098",
};

function formatTin(tin, tinType, unmask) {
  const digits = String(tin || "").replace(/\D/g, "");
  if (!digits) return "";
  if (!unmask) {
    if (digits.length !== 9) return "***";
    return tinType === "1" ? `**-***${digits.slice(5)}` : `***-**-${digits.slice(5)}`;
  }
  if (digits.length === 9) {
    return tinType === "1"
      ? `${digits.slice(0, 2)}-${digits.slice(2)}`
      : `${digits.slice(0, 3)}-${digits.slice(3, 5)}-${digits.slice(5)}`;
  }
  return digits;
}

function parseCentsBigInt(raw) {
  const digits = String(raw || "").trim();
  if (!digits || !/^\d+$/.test(digits)) return 0n;
  return BigInt(digits);
}

function formatCents(cents) {
  const sign = cents < 0n ? "-" : "";
  const abs = cents < 0n ? -cents : cents;
  const whole = abs / 100n;
  const frac = String(abs % 100n).padStart(2, "0");
  return `${sign}${whole}.${frac}`;
}

export function extractFire(data, { unmaskTin = false } = {}) {
  const text = decodeText(data);
  const rawLines = text.split(/\r?\n/).filter((ln) => ln.trim().length > 0);
  if (rawLines.length === 0) {
    throw new VergeDocsError("parse_error", "Empty IRS FIRE input.");
  }

  let transmitter = {};
  const payers = [];
  const payees = [];
  const cRecords = [];
  const kRecords = [];
  let fRecord = {};
  const lengthWarnings = [];
  let currentPayer = null;

  rawLines.forEach((line, i) => {
    const recType = line.slice(0, 1);
    if (line.length !== 748 && line.length !== 750) {
      lengthWarnings.push(`Line ${i + 1} (${recType}): length ${line.length} (expected 750)`);
    }
    const rec = line.padEnd(750, " ");

    if (recType === "T") {
      const declRaw = rec.slice(295, 303).trim();
      transmitter = {
        payment_year: rec.slice(1, 5).trim(),
        prior_year_indicator: rec.slice(5, 6).trim(),
        transmitter_tin: formatTin(rec.slice(6, 15), "1", unmaskTin),
        tcc: rec.slice(15, 20).trim(),
        test_indicator: rec.slice(27, 28).trim(),
        transmitter_name: `${rec.slice(29, 69).trim()} ${rec.slice(69, 109).trim()}`.trim(),
        company_name: rec.slice(109, 149).trim(),
        city: rec.slice(229, 269).trim(),
        state: rec.slice(269, 271).trim(),
        zip: rec.slice(271, 280).trim(),
        declared_payee_count: /^\d+$/.test(declRaw) ? Number.parseInt(declRaw, 10) : 0,
        contact_name: rec.slice(303, 343).trim(),
        contact_email: rec.slice(358, 408).trim(),
      };
    } else if (recType === "A") {
      const retCode = rec.slice(25, 27).trim();
      currentPayer = {
        payer_index: payers.length + 1,
        payment_year: rec.slice(1, 5).trim(),
        cfsf_indicator: rec.slice(5, 6).trim(),
        payer_tin: formatTin(rec.slice(11, 20), "1", unmaskTin),
        payer_name_control: rec.slice(20, 24).trim(),
        return_type_code: retCode,
        form_type: IRS_RETURN_TYPES[retCode] || `1099-${retCode}`,
        amount_codes: rec.slice(27, 45).trim(),
        payer_name: `${rec.slice(52, 92).trim()} ${rec.slice(92, 132).trim()}`.trim(),
        address: rec.slice(133, 173).trim(),
        city: rec.slice(173, 213).trim(),
        state: rec.slice(213, 215).trim(),
        zip: rec.slice(215, 224).trim(),
      };
      payers.push(currentPayer);
    } else if (recType === "B") {
      const tinType = rec.slice(10, 11).trim();
      const amounts = {};
      let totalCents = 0n;
      for (let idx = 0; idx < 18; idx += 1) {
        const start = 54 + idx * 12;
        const val = parseCentsBigInt(rec.slice(start, start + 12));
        if (val !== 0n) {
          amounts[`amount_${idx + 1}`] = formatCents(val);
          totalCents += val;
        }
      }
      const stateTax = parseCentsBigInt(rec.slice(722, 734));
      const localTax = parseCentsBigInt(rec.slice(734, 746));
      payees.push({
        payment_year: rec.slice(1, 5).trim(),
        corrected: rec.slice(5, 6).trim(),
        form_type: currentPayer ? currentPayer.form_type : "1099",
        payer_tin: currentPayer ? currentPayer.payer_tin : "",
        payer_name: currentPayer ? currentPayer.payer_name : "",
        tin_type: tinType === "1" ? "EIN" : "SSN/ITIN",
        payee_tin: formatTin(rec.slice(11, 20), tinType, unmaskTin),
        account_number: rec.slice(20, 40).trim(),
        payee_name: `${rec.slice(286, 326).trim()} ${rec.slice(326, 366).trim()}`.trim(),
        address: rec.slice(367, 407).trim(),
        city: rec.slice(447, 487).trim(),
        state: rec.slice(487, 489).trim(),
        zip: rec.slice(489, 498).trim(),
        amounts,
        total_amount: formatCents(totalCents),
        state_tax_withheld: formatCents(stateTax),
        local_tax_withheld: formatCents(localTax),
        cfsf_state_code: rec.slice(746, 748).trim(),
      });
    } else if (recType === "C") {
      const cntRaw = rec.slice(1, 9).trim();
      let ctrlTotal = 0n;
      for (let idx = 0; idx < 18; idx += 1) {
        const start = 15 + idx * 18;
        ctrlTotal += parseCentsBigInt(rec.slice(start, start + 18));
      }
      cRecords.push({
        payer_name: currentPayer ? currentPayer.payer_name : "",
        declared_payees: /^\d+$/.test(cntRaw) ? Number.parseInt(cntRaw, 10) : 0,
        control_total: formatCents(ctrlTotal),
      });
    } else if (recType === "K") {
      const cntRaw = rec.slice(1, 9).trim();
      let ctrlTotal = 0n;
      for (let idx = 0; idx < 18; idx += 1) {
        const start = 15 + idx * 18;
        ctrlTotal += parseCentsBigInt(rec.slice(start, start + 18));
      }
      kRecords.push({
        cfsf_state_code: rec.slice(746, 748).trim(),
        declared_payees: /^\d+$/.test(cntRaw) ? Number.parseInt(cntRaw, 10) : 0,
        control_total: formatCents(ctrlTotal),
      });
    } else if (recType === "F") {
      const aCnt = rec.slice(1, 9).trim();
      const bCnt = rec.slice(49, 57).trim();
      fRecord = {
        declared_payers: /^\d+$/.test(aCnt) ? Number.parseInt(aCnt, 10) : 0,
        declared_payees: /^\d+$/.test(bCnt) ? Number.parseInt(bCnt, 10) : 0,
      };
    }
  });

  if (Object.keys(transmitter).length === 0 && payers.length === 0 && payees.length === 0) {
    throw new VergeDocsError("parse_error", "No valid IRS FIRE T/A/B records found.");
  }

  const hasF = Object.keys(fRecord).length > 0;
  const validation = {
    tin_masked: !unmaskTin,
    actual_payers: payers.length,
    actual_payees: payees.length,
    f_record_payer_match: hasF ? fRecord.declared_payers === payers.length : null,
    f_record_payee_match: hasF ? fRecord.declared_payees === 0 || fRecord.declared_payees === payees.length : null,
    length_warnings: lengthWarnings,
  };

  const irisColumns = [
    "Tax Year",
    "Form Type",
    "Payer TIN",
    "Payer Name",
    "Payee TIN",
    "Payee Name",
    "Account Number",
    "Address",
    "City",
    "State",
    "ZIP",
    "Amount 1",
    "Total Payments",
    "State Tax Withheld",
  ];

  const irisRows = payees.map((p) => [
    p.payment_year,
    p.form_type,
    p.payer_tin,
    p.payer_name,
    p.payee_tin,
    p.payee_name,
    p.account_number,
    p.address,
    p.city,
    p.state,
    p.zip,
    p.amounts.amount_1 || "0.00",
    p.total_amount,
    p.state_tax_withheld,
  ]);

  const mdParts = ["# IRS FIRE 1099 Filing Extract"];
  if (Object.keys(transmitter).length > 0) {
    mdParts.push(
      [
        "## Transmitter (T Record)",
        "",
        `- **Payment Year:** ${transmitter.payment_year || ""}`,
        `- **Transmitter:** ${transmitter.transmitter_name || ""}`,
        `- **TCC:** ${transmitter.tcc || ""}`,
        `- **TIN (${unmaskTin ? "Unmasked" : "Masked"}):** ${transmitter.transmitter_tin || ""}`,
      ].join("\n")
    );
  }
  if (payers.length > 0) {
    const pCols = ["Form Type", "Payer TIN", "Payer Name", "City", "State", "ZIP"];
    const pRows = payers.map((p) => [p.form_type, p.payer_tin, p.payer_name, p.city, p.state, p.zip]);
    mdParts.push(`## Payers (A Records)\n\n${renderMarkdownTable(pCols, pRows)}`);
  }
  if (irisRows.length > 0) {
    mdParts.push(`## Payees — IRIS-Ready Schedule (B Records)\n\n${renderMarkdownTable(irisColumns, irisRows)}`);
  }

  return {
    metadata: {
      transmitter,
      payer_count: payers.length,
      payee_count: payees.length,
      c_records: cRecords,
      k_records: kRecords,
      f_record: fRecord,
      validation,
      iris_csv_ready: true,
    },
    tables: [
      { name: "iris_1099_payees", columns: irisColumns, rows: irisRows },
      {
        name: "payers",
        columns: ["payment_year", "form_type", "payer_tin", "payer_name", "city", "state", "zip"],
        rows: payers.map((p) => [p.payment_year, p.form_type, p.payer_tin, p.payer_name, p.city, p.state, p.zip]),
      },
    ],
    markdown: mdParts.join("\n\n"),
  };
}

export function extractNativeJs(data, { filename = null, formatHint = null, chunkSize = 1500, unmaskTin = false } = {}) {
  const buf = Buffer.isBuffer(data) ? data : Buffer.from(data);
  if (buf.length === 0) {
    throw new VergeDocsError("empty_payload", "Document payload is empty.", 400);
  }

  const t0 = performance.now();
  const fmt = detectFormat(buf, filename, formatHint);

  let raw;
  if (fmt === "xer") {
    raw = extractXer(buf);
  } else if (fmt === "csv") {
    raw = extractCsv(buf);
  } else if (fmt === "fire") {
    raw = extractFire(buf, { unmaskTin });
  } else {
    throw new VergeDocsError(
      "js_extractor_unavailable",
      `Format '.${fmt}' is not handled by the built-in JS fallback extractor.`,
      501,
      { format: fmt }
    );
  }

  const spec = JS_NATIVE_FORMATS[fmt];
  const markdown = raw.markdown || "";
  const chunks = buildChunks(markdown, chunkSize);
  const elapsedMs = Math.round((performance.now() - t0) * 1000) / 1000;

  return {
    format: fmt,
    media_type: spec.media_type,
    engine: spec.engine,
    elapsed_ms: elapsedMs,
    metadata: raw.metadata || {},
    tables: raw.tables || [],
    markdown,
    chunks,
  };
}
