/**
 * VergeDocs Waitlist & Early Access Cloudflare Worker
 * Routes:
 *   - POST    /api/waitlist          Store validated lead in D1 (WAITLIST_DB) or KV fallback
 *   - OPTIONS /api/waitlist          CORS preflight (204)
 *   - GET     /api/waitlist          Authenticated lead export (single-query D1 or KV fallback; JSON or ?format=csv)
 *   - GET     /api/waitlist/confirm  Transactional double opt-in (DOI) confirmation (?token=...)
 *   - GET     /api/waitlist/health   Liveness probe (no secrets, no counts)
 *
 * Bindings:
 *   - env.WAITLIST_DB         (Preferred: Cloudflare D1 Database — eliminates KV 50-subrequest export cliff)
 *   - env.VERGEDOCS_WAITLIST  (Legacy fallback: Cloudflare KV Namespace)
 *   - env.WAITLIST_KV         (Legacy Pages fallback: Cloudflare KV Namespace)
 *   - env.ADMIN_EXPORT_TOKEN  (Wrangler Secret; required for GET /api/waitlist)
 *   - env.RESEND_API_KEY      (Optional Secret; enables transactional 16 C.F.R. § 316.3 DOI emails via Resend)
 *   - env.RESEND_FROM         (Optional Var; defaults to "VergeDocs <notify@mail.vergedocs.com>")
 *
 * © 2026 VergeDocs — https://vergedocs.com
 */

const MAX_BODY_BYTES = 8 * 1024; // 8 KiB
export const DEFAULT_RESEND_FROM = "VergeDocs <notify@mail.vergedocs.com>";
const RESEND_API_ENDPOINT = "https://api.resend.com/emails";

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
const DOI_TOKEN_RE = /^[0-9a-f]{32,128}$/i;

const D1_UPSERT_LEAD_SQL = `
INSERT INTO waitlist_leads (
  id, email_norm, email, company, slot, product, price, page, notes, country,
  doi_token_hash, doi_status, created_at, confirmed_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL)
ON CONFLICT(email_norm) DO UPDATE SET
  -- Merge in the same write so concurrent registrations cannot lose a selection.
  slot = CASE
    WHEN excluded.slot = '' OR instr('|' || slot || '|', '|' || excluded.slot || '|') THEN slot
    WHEN slot = '' THEN excluded.slot
    ELSE slot || '|' || excluded.slot END,
  product = CASE
    WHEN excluded.product = '' OR instr('|' || product || '|', '|' || excluded.product || '|') THEN product
    WHEN excluded.slot != '' AND instr('|' || slot || '|', '|' || excluded.slot || '|') THEN product
    WHEN product = '' THEN excluded.product
    ELSE product || '|' || excluded.product END,
  company = CASE WHEN doi_status = 'pending' AND excluded.company != '' THEN excluded.company ELSE company END,
  price = CASE WHEN doi_status = 'pending' AND excluded.price != '' THEN excluded.price ELSE price END,
  page = CASE WHEN doi_status = 'pending' AND excluded.page != '' THEN excluded.page ELSE page END,
  notes = CASE
    WHEN doi_status = 'confirmed' OR excluded.notes = '' THEN notes
    WHEN instr(excluded.notes, ' [attribution] ') = 1 AND notes != '' THEN
      CASE WHEN instr(notes, ' [attribution] ') THEN notes ELSE notes || excluded.notes END
    WHEN instr(notes, ' [attribution] ') THEN
      substr(excluded.notes, 1, instr(excluded.notes || ' [attribution] ', ' [attribution] ') - 1)
      || substr(notes, instr(notes, ' [attribution] '))
    ELSE excluded.notes END,
  country = CASE WHEN doi_status = 'pending' THEN COALESCE(excluded.country, country) ELSE country END,
  doi_token_hash = CASE WHEN doi_status = 'pending' THEN excluded.doi_token_hash ELSE doi_token_hash END
RETURNING id, doi_status, created_at, confirmed_at
`.trim();

const D1_SELECT_SUPPRESSED_SQL =
  "SELECT email_norm, reason FROM suppressed WHERE email_norm = ? LIMIT 1";

const D1_SELECT_BY_DOI_TOKEN_HASH_SQL = `
SELECT l.id, l.email_norm, l.slot, l.product, l.doi_status, l.confirmed_at, s.email_norm AS suppressed_email
FROM waitlist_leads l
LEFT JOIN suppressed s ON s.email_norm = l.email_norm
WHERE l.doi_token_hash = ?
LIMIT 1
`.trim();

const D1_CONFIRM_LEAD_SQL =
  "UPDATE waitlist_leads SET doi_status = 'confirmed', confirmed_at = COALESCE(confirmed_at, ?) WHERE id = ?";

const D1_EXPORT_ALL_LEADS_SQL = `
SELECT id, email, company, slot, product, price, page, notes, country, doi_status, created_at, confirmed_at
FROM waitlist_leads
ORDER BY created_at ASC, id ASC
`.trim();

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

export function normalizeEmail(email) {
  return stripControlChars(email, 254).toLowerCase();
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

export function leadsToCsv(leads, { includeDoi = false } = {}) {
  const columns = includeDoi
    ? [
        "id",
        "received_at",
        "email",
        "company",
        "slot",
        "product",
        "price",
        "page",
        "notes",
        "country",
        "doi_status",
        "confirmed_at"
      ]
    : [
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

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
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

export async function sha256Hex(value) {
  const bytes = new TextEncoder().encode(String(value));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const view = new Uint8Array(digest);
  let hex = "";
  for (const b of view) {
    hex += b.toString(16).padStart(2, "0");
  }
  return hex;
}

function getD1Binding(env) {
  if (env && env.WAITLIST_DB && typeof env.WAITLIST_DB.prepare === "function") {
    return env.WAITLIST_DB;
  }
  return null;
}

function getKvBinding(env) {
  const kv = env && (env.VERGEDOCS_WAITLIST || env.WAITLIST_KV);
  if (kv && typeof kv.put === "function") {
    return kv;
  }
  return null;
}

function jsonResponse(payload, status, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Robots-Tag": "noindex",
      "X-Content-Type-Options": "nosniff",
      ...extraHeaders
    }
  });
}

// Keep the existing D1 schema and CSV columns. Never store referrer queries or fragments.
function leadNotes(body) {
  const notes = stripControlChars(body.notes, 1000);
  const attribution = {};
  for (const key of ["utm_source", "utm_medium", "utm_campaign"]) {
    const value = stripControlChars(body[key], 120);
    if (value) attribution[key] = value;
  }
  const ref = stripControlChars(body.ref_code || body.ref, 80);
  if (/^[a-z0-9_-]+$/i.test(ref)) attribution.ref_code = ref;
  if (body.referrer) {
    try {
      const url = new URL(stripControlChars(body.referrer, 512));
      if (/^https?:$/.test(url.protocol)) attribution.referrer = url.origin;
    } catch { /* Ignore malformed referrers. */ }
  }
  return Object.keys(attribution).length ? notes + " [attribution] " + JSON.stringify(attribution) : notes;
}

function htmlResponse(title, heading, message, status, slot = "") {
  let path = "/";
  let label = "VergeDocs";
  if (slot.includes("|") || slot.startsWith("suite-") || slot === "vergedocs-wave1-pricing") {
    path = "/pricing/";
    label = "Wave 1 pricing";
  } else if (slot.startsWith("1099-")) {
    path = "/tools/1099-converter/";
    label = "1099 Converter";
  } else if (slot.startsWith("scan-relay-")) {
    path = "/tools/scan-relay/";
    label = "Scan Relay";
  } else if (slot.startsWith("publisher-rescue-")) {
    path = "/tools/publisher-rescue/";
    label = "Publisher Rescue";
  }
  const body = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>${escapeHtml(title)}</title>
  <style>
    body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:560px;margin:48px auto;padding:0 20px;color:#111827;line-height:1.5}
    main{border:1px solid #e5e7eb;border-radius:10px;padding:24px}
    h1{font-size:1.25rem;margin:0 0 12px}
    p{margin:0 0 12px;color:#374151}
    footer{margin-top:20px;font-size:.85rem;color:#6b7280}
    a{color:#1d4ed8}
  </style>
</head>
<body>
  <main>
    <h1>${escapeHtml(heading)}</h1>
    <p>${escapeHtml(message)}</p>
    <p><a href="https://vergedocs.com${path}">Back to ${label}</a></p>
  </main>
  <footer>&copy; 2026 VergeDocs</footer>
</body>
</html>`;
  return new Response(body, {
    status,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Robots-Tag": "noindex",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"
    }
  });
}

function resolvePublicOrigin(request, env) {
  if (env && typeof env.WAITLIST_PUBLIC_ORIGIN === "string" && env.WAITLIST_PUBLIC_ORIGIN.trim()) {
    return env.WAITLIST_PUBLIC_ORIGIN.trim().replace(/\/+$/, "");
  }
  try {
    return new URL(request.url).origin;
  } catch {
    return "https://vergedocs.com";
  }
}

/**
 * Dispatch strictly transactional double opt-in (DOI) confirmation email via Resend Free REST API.
 * Strictly 16 C.F.R. § 316.3 transactional: confirms receipt of the user's request and provides
 * the verification link with zero promotional or marketing copy.
 */
export async function sendResendDoiEmail(env, { to, product, confirmUrl }) {
  const apiKey = env && typeof env.RESEND_API_KEY === "string" ? env.RESEND_API_KEY.trim() : "";
  if (!apiKey) {
    return { attempted: false, sent: false };
  }
  const from =
    (env && typeof env.RESEND_FROM === "string" && env.RESEND_FROM.trim()) ||
    DEFAULT_RESEND_FROM;
  const safeProduct = stripControlChars(product, 200) || "VergeDocs waitlist";
  const subject = "Confirm your VergeDocs waitlist request";
  const text = [
    `We received your request to verify this email address for ${safeProduct}.`,
    "",
    "To complete your confirmation, open this transactional verification link:",
    confirmUrl,
    "",
    "If you did not submit this request, you may ignore this message and no further emails will be sent.",
    "",
    "© 2026 VergeDocs — https://vergedocs.com"
  ].join("\n");

  const html = [
    "<!doctype html><html><body style=\"font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#111827;line-height:1.5\">",
    `<p>We received your request to verify this email address for <strong>${escapeHtml(safeProduct)}</strong>.</p>`,
    `<p>To complete your confirmation, open this transactional verification link:</p>`,
    `<p><a href="${escapeHtml(confirmUrl)}">Confirm email address</a></p>`,
    `<p style="font-size:12px;color:#4b5563">Direct link: ${escapeHtml(confirmUrl)}</p>`,
    "<p style=\"font-size:12px;color:#4b5563\">If you did not submit this request, you may ignore this message and no further emails will be sent.</p>",
    "<p style=\"font-size:12px;color:#6b7280\">&copy; 2026 VergeDocs &mdash; https://vergedocs.com</p>",
    "</body></html>"
  ].join("");

  try {
    const res = await fetch(RESEND_API_ENDPOINT, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${apiKey}`,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        from,
        to: [to],
        subject,
        text,
        html
      })
    });
    return { attempted: true, sent: Boolean(res && res.ok), status: res ? res.status : 0 };
  } catch {
    return { attempted: true, sent: false, status: 0 };
  }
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

  const email = normalizeEmail(body.email);
  if (!isValidEmail(email)) {
    return jsonResponse({ ok: false, error: "Please provide a valid work email address." }, 400, corsHeaders);
  }

  const company = stripControlChars(body.company, 200);
  const slot = stripControlChars(body.slot, 120).replace(/\|/g, " ").trim();
  const product = stripControlChars(body.product, 200).replace(/\|/g, " ").trim() || slot;
  const price = stripControlChars(body.price, 80);
  const page = stripControlChars(body.page, 200);
  const notes = leadNotes(body);
  const country = request.cf && typeof request.cf.country === "string" ? request.cf.country : null;

  const db = getD1Binding(env);
  if (db) {
    try {
      const suppressedRow = await db.prepare(D1_SELECT_SUPPRESSED_SQL).bind(email).first();
      if (suppressedRow) {
        return jsonResponse(
          { ok: true, stored: false, suppressed: true, status: "suppressed" },
          200,
          corsHeaders
        );
      }

      const iso = new Date().toISOString();
      const id = `lead:${iso}:${generateRandomHex(8)}`;
      const doiToken = generateRandomHex(32);
      const doiTokenHash = await sha256Hex(doiToken);

      const saved = await db
        .prepare(D1_UPSERT_LEAD_SQL)
        .bind(
          id,
          email,
          email,
          company,
          slot || product,
          product,
          price,
          page,
          notes,
          country,
          doiTokenHash,
          iso
        )
        .first();

      const persistedId = saved.id;
      const doiStatus = saved.doi_status;
      const deduplicated = persistedId !== id;

      let doiEmailSent = false;
      if (doiStatus !== "confirmed") {
        const confirmUrl = `${resolvePublicOrigin(request, env)}/api/waitlist/confirm?token=${encodeURIComponent(doiToken)}`;
        const mailResult = await sendResendDoiEmail(env, { to: email, product, confirmUrl });
        doiEmailSent = mailResult.sent;
      }

      return jsonResponse(
        {
          ok: true,
          stored: true,
          status: doiStatus === "confirmed" ? "confirmed" : deduplicated ? "updated" : "recorded",
          id: persistedId,
          deduplicated,
          doi_status: doiStatus,
          doi_email_sent: doiEmailSent
        },
        deduplicated ? 200 : 201,
        corsHeaders
      );
    } catch {
      return jsonResponse(
        { ok: false, stored: false, error: "Failed to persist waitlist entry." },
        503,
        corsHeaders
      );
    }
  }

  // Legacy KV fallback (100% backward compatible when WAITLIST_DB is not bound)
  const kv = getKvBinding(env);
  if (!kv) {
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
    country
  };

  try {
    await kv.put(key, JSON.stringify(record));
  } catch {
    return jsonResponse(
      { ok: false, stored: false, error: "Failed to persist waitlist entry." },
      503,
      corsHeaders
    );
  }

  return jsonResponse({ ok: true, stored: true, id: key }, 201, corsHeaders);
}

async function handleConfirmWaitlist(request, env, url) {
  const accept = (request.headers.get("Accept") || "").toLowerCase();
  const wantsJson = accept.includes("application/json");
  const token = (url.searchParams.get("token") || "").trim();

  if (!token || !DOI_TOKEN_RE.test(token)) {
    if (wantsJson) {
      return jsonResponse({ ok: false, confirmed: false, error: "Invalid confirmation token." }, 400);
    }
    return htmlResponse(
      "Invalid Confirmation Link — VergeDocs",
      "Invalid confirmation link",
      "The waitlist confirmation link is missing or malformed.",
      400
    );
  }

  const db = getD1Binding(env);
  if (!db) {
    if (wantsJson) {
      return jsonResponse(
        { ok: false, confirmed: false, error: "Waitlist database is not configured." },
        503
      );
    }
    return htmlResponse(
      "Service Unavailable — VergeDocs",
      "Confirmation temporarily unavailable",
      "Waitlist confirmation storage is not currently configured.",
      503
    );
  }

  try {
    const tokenHash = await sha256Hex(token.toLowerCase());
    const row = await db.prepare(D1_SELECT_BY_DOI_TOKEN_HASH_SQL).bind(tokenHash).first();
    if (!row) {
      if (wantsJson) {
        return jsonResponse(
          { ok: false, confirmed: false, error: "Confirmation token not found." },
          404
        );
      }
      return htmlResponse(
        "Link Not Found — VergeDocs",
        "Confirmation link not found",
        "This confirmation link is invalid or has been replaced by a newer request.",
        404
      );
    }

    if (row.suppressed_email) {
      if (wantsJson) {
        return jsonResponse(
          { ok: false, confirmed: false, suppressed: true, error: "Email address is suppressed." },
          410
        );
      }
      return htmlResponse(
        "Address Suppressed — VergeDocs",
        "Email address suppressed",
        "This email address is on the suppression list and cannot be confirmed.",
        410
      );
    }

    const alreadyConfirmed = row.doi_status === "confirmed";
    const confirmedAt = row.confirmed_at || new Date().toISOString();

    if (!alreadyConfirmed) {
      await db.prepare(D1_CONFIRM_LEAD_SQL).bind(confirmedAt, row.id).run();
    }

    if (wantsJson) {
      return jsonResponse(
        {
          ok: true,
          confirmed: true,
          already_confirmed: alreadyConfirmed,
          id: row.id,
          doi_status: "confirmed",
          confirmed_at: confirmedAt
        },
        200
      );
    }

    const productLabel = row.product ? ` for ${row.product.split("|").join(", ")}` : "";
    return htmlResponse(
      "Waitlist Confirmed — VergeDocs",
      alreadyConfirmed ? "Email already confirmed" : "Email confirmed",
      alreadyConfirmed
        ? `Your waitlist request${productLabel} was already confirmed.`
        : `Your email address has been confirmed${productLabel}.`,
      200, row.slot
    );
  } catch {
    if (wantsJson) {
      return jsonResponse(
        { ok: false, confirmed: false, error: "Failed to confirm waitlist entry." },
        503
      );
    }
    return htmlResponse(
      "Confirmation Error — VergeDocs",
      "Unable to complete confirmation",
      "Please try opening the confirmation link again in a few moments.",
      503
    );
  }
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

  const format = (url.searchParams.get("format") || "json").toLowerCase();

  // Preferred: Single-query Cloudflare D1 export (eliminates KV's 50-subrequest limit)
  const db = getD1Binding(env);
  if (db) {
    try {
      const result = await db.prepare(D1_EXPORT_ALL_LEADS_SQL).all();
      const rows = Array.isArray(result && result.results) ? result.results : [];
      const leads = rows.map((row) => ({
        id: row.id,
        received_at: row.created_at,
        created_at: row.created_at,
        email: row.email,
        company: row.company || "",
        slot: row.slot || "",
        product: row.product || "",
        price: row.price || "",
        page: row.page || "",
        notes: row.notes || "",
        country: row.country ?? null,
        doi_status: row.doi_status || "pending",
        confirmed_at: row.confirmed_at ?? null
      }));

      if (format === "csv") {
        const csv = leadsToCsv(leads, { includeDoi: true });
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
    } catch {
      return jsonResponse({ ok: false, error: "Failed to export waitlist leads." }, 503);
    }
  }

  // Legacy KV fallback
  const kv = getKvBinding(env);
  if (!kv || typeof kv.list !== "function") {
    return jsonResponse({ ok: false, error: "Waitlist storage is not configured." }, 503);
  }

  const keys = [];
  let cursor = undefined;
  let complete = false;
  while (!complete) {
    const listed = await kv.list({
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
    const raw = await kv.get(key);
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

    if (pathname === "/api/waitlist/confirm") {
      if (method !== "GET") {
        return jsonResponse({ ok: false, error: "Method not allowed." }, 405, {
          "Allow": "GET"
        });
      }
      return handleConfirmWaitlist(request, env, url);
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
