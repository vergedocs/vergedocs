/**
 * Cloudflare Pages Function: /api/waitlist
 * Zero-dependency Early Access & Airgap Evaluation lead capture with Cloudflare D1
 * primary persistence, transactional Resend DOI confirmation, and legacy KV fallback.
 *
 * Unified response contract (matches deploy/cloudflare-waitlist-worker/worker.js):
 *   - Durable D1/KV write succeeded -> HTTP 201 (or 200 on D1 dedup update) { ok: true, stored: true, status, id, ... }
 *   - Suppressed address (D1)       -> HTTP 200 { ok: true, stored: false, suppressed: true, status: "suppressed" }
 *   - Missing or failed write       -> HTTP 503 { ok: false, stored: false, error: "..." }
 *
 * Cloudflare Pages bindings (configure in Dashboard or wrangler.toml):
 *   - env.WAITLIST_DB         (Preferred: Cloudflare D1 Database)
 *   - env.WAITLIST_KV         (Legacy fallback: Cloudflare KV Namespace)
 *   - env.VERGEDOCS_WAITLIST  (Legacy fallback: Cloudflare KV Namespace)
 *   - env.ADMIN_EXPORT_TOKEN  (Optional Secret; enables authenticated GET /api/waitlist export)
 *   - env.RESEND_API_KEY      (Optional Secret; enables transactional 16 C.F.R. § 316.3 DOI emails via Resend)
 *   - env.RESEND_FROM         (Optional Var; defaults to "VergeDocs <notify@mail.vergedocs.com>")
 *   - env.WAITLIST_WEBHOOK_URL (Optional HTTPS webhook URL for instant lead alerts)
 *
 * © 2026 VergeDocs — https://vergedocs.com
 */

const MAX_BODY_BYTES = 8 * 1024; // 8 KiB
const DEFAULT_RESEND_FROM = "VergeDocs <notify@mail.vergedocs.com>";
const RESEND_API_ENDPOINT = "https://api.resend.com/emails";
const ALLOWED_ORIGINS = new Set([
  "https://vergedocs.com",
  "https://www.vergedocs.com"
]);

const PAGES_PREVIEW_ORIGIN_RE =
  /^https:\/\/[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.vergedocs\.pages\.dev$/i;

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

function jsonResponse(payload, status = 200, extraHeaders = {}) {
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

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Keep the existing D1 schema and CSV columns. Never store referrer queries or fragments.
function leadNotes(body) {
  const notes = cleanText(body.notes, 1000);
  const attribution = {};
  for (const key of ["utm_source", "utm_medium", "utm_campaign"]) {
    const value = cleanText(body[key], 120);
    if (value) attribution[key] = value;
  }
  const ref = cleanText(body.ref_code || body.ref, 80);
  if (/^[a-z0-9_-]+$/i.test(ref)) attribution.ref_code = ref;
  if (body.referrer) {
    try {
      const url = new URL(cleanText(body.referrer, 512));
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

function cleanText(value, maxLen) {
  if (typeof value !== "string") return "";
  return value
    .replace(/[\r\n\t]+/g, " ")
    .replace(/[\u0000-\u001F\u007F-\u009F]/g, "")
    .replace(/\s{2,}/g, " ")
    .trim()
    .slice(0, maxLen);
}

function isValidEmail(email) {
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

function constantTimeEqual(a, b) {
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

function escapeCsvCell(value) {
  let str = value == null ? "" : String(value);
  if (CSV_FORMULA_PREFIX_RE.test(str)) {
    str = "'" + str;
  }
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function leadsToCsv(leads, { includeDoi = false } = {}) {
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

function generateRandomHex(byteLength = 8) {
  const bytes = new Uint8Array(byteLength);
  crypto.getRandomValues(bytes);
  let out = "";
  for (const b of bytes) {
    out += b.toString(16).padStart(2, "0");
  }
  return out;
}

async function sha256Hex(value) {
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
  const kv = env && (env.WAITLIST_KV || env.VERGEDOCS_WAITLIST);
  if (kv && typeof kv.put === "function") {
    return kv;
  }
  return null;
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

async function sendResendDoiEmail(env, { to, product, confirmUrl }) {
  const apiKey = env && typeof env.RESEND_API_KEY === "string" ? env.RESEND_API_KEY.trim() : "";
  if (!apiKey) {
    return { attempted: false, sent: false };
  }
  const from =
    (env && typeof env.RESEND_FROM === "string" && env.RESEND_FROM.trim()) ||
    DEFAULT_RESEND_FROM;
  const safeProduct = cleanText(product, 200) || "VergeDocs waitlist";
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
    "<p>To complete your confirmation, open this transactional verification link:</p>",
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

export async function handleConfirmRequest(request, env) {
  const url = new URL(request.url);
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

export async function onRequestPost(context) {
  const { request, env } = context;

  const origin = request.headers.get("Origin");
  if (origin !== null && !ALLOWED_ORIGINS.has(origin) && !PAGES_PREVIEW_ORIGIN_RE.test(origin)) {
    return jsonResponse({ ok: false, stored: false, error: "Origin not allowed." }, 403);
  }

  const contentLengthHeader = request.headers.get("Content-Length");
  if (contentLengthHeader !== null) {
    const declared = Number(contentLengthHeader);
    if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) {
      return jsonResponse({ ok: false, stored: false, error: "Payload exceeds 8 KB limit." }, 413);
    }
  }

  let rawBuffer;
  try {
    rawBuffer = await request.arrayBuffer();
  } catch {
    return jsonResponse({ ok: false, stored: false, error: "Unable to read request body." }, 400);
  }

  if (rawBuffer.byteLength === 0) {
    return jsonResponse({ ok: false, stored: false, error: "Request body is required." }, 400);
  }
  if (rawBuffer.byteLength > MAX_BODY_BYTES) {
    return jsonResponse({ ok: false, stored: false, error: "Payload exceeds 8 KB limit." }, 413);
  }

  let body;
  try {
    const rawText = new TextDecoder("utf-8", { fatal: true }).decode(rawBuffer);
    body = JSON.parse(rawText);
  } catch {
    return jsonResponse({ ok: false, stored: false, error: "Invalid JSON payload." }, 400);
  }

  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return jsonResponse({ ok: false, stored: false, error: "Request body must be a JSON object." }, 400);
  }

  const email = cleanText(body.email, 254).toLowerCase();
  const company = cleanText(body.company, 200);
  const slot = cleanText(body.slot, 120).replace(/\|/g, " ").trim();
  const product = cleanText(body.product, 200).replace(/\|/g, " ").trim() || slot;
  const price = cleanText(body.price, 80);
  const page = cleanText(body.page, 200);
  const notes = leadNotes(body);
  const country = request.cf && typeof request.cf.country === "string" ? request.cf.country : null;

  if (!email || !isValidEmail(email)) {
    return jsonResponse(
      { ok: false, stored: false, error: "Please provide a valid work email address." },
      400
    );
  }

  if (!product) {
    return jsonResponse(
      { ok: false, stored: false, error: "Selected product or checkout slot is required." },
      400
    );
  }

  const db = getD1Binding(env);
  if (db) {
    try {
      const suppressedRow = await db.prepare(D1_SELECT_SUPPRESSED_SQL).bind(email).first();
      if (suppressedRow) {
        return jsonResponse(
          { ok: true, stored: false, suppressed: true, status: "suppressed" },
          200
        );
      }

      const receivedAt = new Date().toISOString();
      const id =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? `lead:${receivedAt}:${crypto.randomUUID()}`
          : `lead:${receivedAt}:${generateRandomHex(8)}`;
      const doiToken = generateRandomHex(32);
      const doiTokenHash = await sha256Hex(doiToken);
      const effectiveSlot = slot || product;

      const saved = await db
        .prepare(D1_UPSERT_LEAD_SQL)
        .bind(
          id,
          email,
          email,
          company,
          effectiveSlot,
          product,
          price,
          page,
          notes,
          country,
          doiTokenHash,
          receivedAt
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

      if (doiStatus !== "confirmed" && env && typeof env.WAITLIST_WEBHOOK_URL === "string" && env.WAITLIST_WEBHOOK_URL.startsWith("https://")) {
        try {
          await fetch(env.WAITLIST_WEBHOOK_URL, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              event: "vergedocs.waitlist.submitted",
              lead: {
                id: persistedId,
                email,
                company,
                slot: effectiveSlot,
                product,
                price,
                page,
                notes,
                received_at: receivedAt,
                country,
                doi_status: doiStatus
              }
            })
          });
        } catch {
          // Optional webhook notification errors do not negate durable D1 persistence.
        }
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
        deduplicated ? 200 : 201
      );
    } catch {
      return jsonResponse(
        { ok: false, stored: false, error: "Failed to persist waitlist entry." },
        503
      );
    }
  }

  // Legacy KV fallback (100% backward compatible when WAITLIST_DB is not bound)
  const kv = getKvBinding(env);
  if (!kv) {
    return jsonResponse(
      { ok: false, stored: false, error: "Waitlist storage is not configured." },
      503
    );
  }

  const receivedAt = new Date().toISOString();
  const id =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  const kvKey = `lead:${receivedAt}:${id}`;

  const record = {
    id: kvKey,
    email,
    company,
    slot: slot || product,
    product,
    price,
    page,
    notes,
    received_at: receivedAt,
    country
  };

  try {
    await kv.put(kvKey, JSON.stringify(record));
  } catch {
    return jsonResponse(
      { ok: false, stored: false, error: "Failed to persist waitlist entry." },
      503
    );
  }

  if (env && typeof env.WAITLIST_WEBHOOK_URL === "string" && env.WAITLIST_WEBHOOK_URL.startsWith("https://")) {
    try {
      await fetch(env.WAITLIST_WEBHOOK_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event: "vergedocs.waitlist.submitted",
          lead: record
        })
      });
    } catch {
      // Optional webhook notification errors do not negate durable KV persistence.
    }
  }

  return jsonResponse({ ok: true, stored: true, status: "recorded", id: kvKey }, 201);
}

export async function onRequestGet(context) {
  const { request, env } = context || {};
  const expectedToken = env && typeof env.ADMIN_EXPORT_TOKEN === "string" ? env.ADMIN_EXPORT_TOKEN : "";
  if (!expectedToken) {
    return jsonResponse({ ok: false, error: "Unauthorized." }, 401, {
      "WWW-Authenticate": 'Bearer realm="vergedocs-waitlist"'
    });
  }

  const authHeader = (request && request.headers.get("Authorization")) || "";
  const match = /^Bearer\s+(\S+)$/.exec(authHeader);
  const providedToken = match ? match[1] : "";

  if (!providedToken || !constantTimeEqual(providedToken, expectedToken)) {
    return jsonResponse({ ok: false, error: "Unauthorized." }, 401, {
      "WWW-Authenticate": 'Bearer realm="vergedocs-waitlist"'
    });
  }

  const url = new URL(request.url);
  const format = (url.searchParams.get("format") || "json").toLowerCase();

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
