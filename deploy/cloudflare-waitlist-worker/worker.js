/**
 * VergeDocs Waitlist & Early Access Cloudflare Worker
 * Routes:
 *   - POST    /api/waitlist         Store validated lead in KV (VERGEDOCS_WAITLIST)
 *   - OPTIONS /api/waitlist         CORS preflight (204)
 *   - GET     /api/waitlist         Authenticated lead export (JSON or ?format=csv)
 *   - GET     /api/waitlist/health  Liveness probe (no secrets, no counts)
 *
 * Bindings:
 *   - env.VERGEDOCS_WAITLIST  (Cloudflare KV Namespace)
 *   - env.ADMIN_EXPORT_TOKEN  (Wrangler Secret; required for GET /api/waitlist)
 *
 * © 2026 VergeDocs — https://vergedocs.com
 */

const MAX_BODY_BYTES = 8 * 1024; // 8 KiB

const ALLOWED_ORIGINS = new Set([
  "https://vergedocs.com",
  "https://www.vergedocs.com"
]);

const PAGES_PREVIEW_ORIGIN_RE =
  /^https:\/\/[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.vergedocs\.pages\.dev$/i;

// Strict RFC-aligned email validation (no whitespace, no consecutive dots, valid TLD >= 2 chars)
const STRICT_EMAIL_RE =
  /^[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/i;

const CSV_FORMULA_PREFIX_RE = /^[\t\r\n ]*[=+\-@]|^[\t\r]/;

export function isAllowedOrigin(origin) {
  if (!origin || typeof origin !== "string") return false;
  return ALLOWED_ORIGINS.has(origin) || PAGES_PREVIEW_ORIGIN_RE.test(origin);
}

export function buildCorsHeaders(origin) {
  const headers = {
    "Vary": "Origin",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff"
  };
  if (origin && isAllowedOrigin(origin)) {
    headers["Access-Control-Allow-Origin"] = origin;
    headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS";
    headers["Access-Control-Allow-Headers"] = "Content-Type, Accept, Authorization";
    headers["Access-Control-Max-Age"] = "86400";
  }
  return headers;
}

export function stripControlChars(value, maxLen) {
  if (typeof value !== "string") return "";
  // Normalize CR/LF/TAB to spaces, strip all other C0/C1 control characters
  const cleaned = value
    .replace(/[\r\n\t]+/g, " ")
    .replace(/[\u0000-\u001F\u007F-\u009F]/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  return cleaned.slice(0, maxLen);
}

export function isValidEmail(email) {
  if (typeof email !== "string" || email.length < 5 || email.length > 254) {
    return false;
  }
  const atIndex = email.indexOf("@");
  if (atIndex < 1 || atIndex > 64) {
    return false;
  }
  const domain = email.slice(atIndex + 1);
  const lastDot = domain.lastIndexOf(".");
  if (lastDot < 1 || domain.length - lastDot - 1 < 2) {
    return false;
  }
  return STRICT_EMAIL_RE.test(email);
}

export function constantTimeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const encoder = new TextEncoder();
  const bufA = encoder.encode(a);
  const bufB = encoder.encode(b);
  const maxLen = Math.max(bufA.length, bufB.length);
  let diff = bufA.length ^ bufB.length;
  for (let i = 0; i < maxLen; i += 1) {
    const byteA = i < bufA.length ? bufA[i] : 0;
    const byteB = i < bufB.length ? bufB[i] : 0;
    diff |= byteA ^ byteB;
  }
  return diff === 0;
}

export function escapeCsvCell(value) {
  let str = value == null ? "" : String(value);
  // Neutralize Excel / Calc / Sheets CSV formula injection (=, +, -, @, leading tab/CR)
  if (CSV_FORMULA_PREFIX_RE.test(str)) {
    str = "'" + str;
  }
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function leadsToCsv(leads) {
  const columns = [
    "id",
    "received_at",
    "email",
    "company",
    "slot",
    "product",
    "price",
    "page",
    "notes",
    "country"
  ];
  const lines = [columns.join(",")];
  for (const lead of leads) {
    const row = columns.map((col) => escapeCsvCell(lead && lead[col] != null ? lead[col] : ""));
    lines.push(row.join(","));
  }
  return lines.join("\r\n") + "\r\n";
}

function generateRandomHex(byteLength = 8) {
  const bytes = new Uint8Array(byteLength);
  crypto.getRandomValues(bytes);
  let out = "";
  for (const b of bytes) {
    out += b.toString(16).padStart(2, "0");
  }
  return out;
}

function jsonResponse(payload, status, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      ...extraHeaders
    }
  });
}

async function handlePostWaitlist(request, env) {
  const origin = request.headers.get("Origin");
  if (origin && !isAllowedOrigin(origin)) {
    return jsonResponse({ ok: false, error: "Origin not allowed." }, 403, {
      "Vary": "Origin"
    });
  }
  const corsHeaders = buildCorsHeaders(origin);

  const contentLengthHeader = request.headers.get("Content-Length");
  if (contentLengthHeader !== null) {
    const declared = Number(contentLengthHeader);
    if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) {
      return jsonResponse({ ok: false, error: "Payload exceeds 8 KB limit." }, 413, corsHeaders);
    }
  }

  let rawBuffer;
  try {
    rawBuffer = await request.arrayBuffer();
  } catch {
    return jsonResponse({ ok: false, error: "Unable to read request body." }, 400, corsHeaders);
  }

  if (rawBuffer.byteLength === 0) {
    return jsonResponse({ ok: false, error: "Request body is required." }, 400, corsHeaders);
  }
  if (rawBuffer.byteLength > MAX_BODY_BYTES) {
    return jsonResponse({ ok: false, error: "Payload exceeds 8 KB limit." }, 413, corsHeaders);
  }

  let body;
  try {
    const rawText = new TextDecoder("utf-8", { fatal: true }).decode(rawBuffer);
    body = JSON.parse(rawText);
  } catch {
    return jsonResponse({ ok: false, error: "Invalid JSON payload." }, 400, corsHeaders);
  }

  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return jsonResponse({ ok: false, error: "Request body must be a JSON object." }, 400, corsHeaders);
  }

  const email = stripControlChars(body.email, 254).toLowerCase();
  if (!isValidEmail(email)) {
    return jsonResponse({ ok: false, error: "Please provide a valid work email address." }, 400, corsHeaders);
  }

  const company = stripControlChars(body.company, 200);
  const slot = stripControlChars(body.slot, 120);
  const product = stripControlChars(body.product, 200) || slot || "vergedocs-waitlist";
  const price = stripControlChars(body.price, 80);
  const page = stripControlChars(body.page, 200);
  const notes = stripControlChars(body.notes, 1000);

  if (!env || !env.VERGEDOCS_WAITLIST || typeof env.VERGEDOCS_WAITLIST.put !== "function") {
    return jsonResponse(
      { ok: false, stored: false, error: "Waitlist storage is not configured." },
      503,
      corsHeaders
    );
  }

  const iso = new Date().toISOString();
  const randomHex = generateRandomHex(8);
  const key = `lead:${iso}:${randomHex}`;

  const record = {
    id: key,
    email,
    company,
    slot,
    product,
    price,
    page,
    notes,
    received_at: iso,
    country: request.cf && typeof request.cf.country === "string" ? request.cf.country : null
  };

  try {
    await env.VERGEDOCS_WAITLIST.put(key, JSON.stringify(record));
  } catch {
    return jsonResponse(
      { ok: false, stored: false, error: "Failed to persist waitlist entry." },
      500,
      corsHeaders
    );
  }

  return jsonResponse({ ok: true, stored: true, id: key }, 201, corsHeaders);
}

async function handleGetWaitlist(request, env, url) {
  const expectedToken = env && typeof env.ADMIN_EXPORT_TOKEN === "string" ? env.ADMIN_EXPORT_TOKEN : "";
  if (!expectedToken) {
    return jsonResponse({ ok: false, error: "Unauthorized." }, 401, {
      "WWW-Authenticate": 'Bearer realm="vergedocs-waitlist"'
    });
  }

  const authHeader = request.headers.get("Authorization") || "";
  const match = /^Bearer\s+(\S+)$/.exec(authHeader);
  const providedToken = match ? match[1] : "";

  if (!providedToken || !constantTimeEqual(providedToken, expectedToken)) {
    return jsonResponse({ ok: false, error: "Unauthorized." }, 401, {
      "WWW-Authenticate": 'Bearer realm="vergedocs-waitlist"'
    });
  }

  if (!env.VERGEDOCS_WAITLIST || typeof env.VERGEDOCS_WAITLIST.list !== "function") {
    return jsonResponse({ ok: false, error: "Waitlist storage is not configured." }, 503);
  }

  const keys = [];
  let cursor = undefined;
  let complete = false;
  while (!complete) {
    const listed = await env.VERGEDOCS_WAITLIST.list({
      prefix: "lead:",
      ...(cursor ? { cursor } : {})
    });
    if (Array.isArray(listed.keys)) {
      for (const entry of listed.keys) {
        if (entry && typeof entry.name === "string" && entry.name.startsWith("lead:")) {
          keys.push(entry.name);
        }
      }
    }
    complete = Boolean(listed.list_complete);
    cursor = listed.cursor;
    if (!complete && !cursor) break;
  }

  const leads = [];
  for (const key of keys) {
    const raw = await env.VERGEDOCS_WAITLIST.get(key);
    if (!raw) continue;
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        leads.push({ id: key, ...parsed });
      }
    } catch {
      // Skip malformed KV values rather than crashing the export.
    }
  }

  const format = (url.searchParams.get("format") || "json").toLowerCase();
  if (format === "csv") {
    const csv = leadsToCsv(leads);
    return new Response(csv, {
      status: 200,
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="vergedocs-waitlist.csv"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"
      }
    });
  }

  return jsonResponse({ ok: true, count: leads.length, leads }, 200);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const pathname = url.pathname.replace(/\/+$/, "") || "/";
    const method = request.method.toUpperCase();

    if (pathname === "/api/waitlist/health") {
      if (method !== "GET") {
        return jsonResponse({ ok: false, error: "Method not allowed." }, 405, {
          "Allow": "GET"
        });
      }
      return jsonResponse({ ok: true, service: "vergedocs-waitlist" }, 200);
    }

    if (pathname === "/api/waitlist") {
      if (method === "OPTIONS") {
        const origin = request.headers.get("Origin");
        if (origin && !isAllowedOrigin(origin)) {
          return jsonResponse({ ok: false, error: "Origin not allowed." }, 403, {
            "Vary": "Origin"
          });
        }
        return new Response(null, {
          status: 204,
          headers: buildCorsHeaders(origin)
        });
      }

      if (method === "POST") {
        return handlePostWaitlist(request, env);
      }

      if (method === "GET") {
        return handleGetWaitlist(request, env, url);
      }

      return jsonResponse({ ok: false, error: "Method not allowed." }, 405, {
        "Allow": "POST, GET, OPTIONS"
      });
    }

    return jsonResponse({ ok: false, error: "Not found." }, 404);
  }
};
