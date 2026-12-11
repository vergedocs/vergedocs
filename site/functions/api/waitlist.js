/**
 * Cloudflare Pages Function: POST /api/waitlist
 * Zero-dependency Early Access & Airgap Evaluation lead capture.
 *
 * Unified response contract (matches deploy/cloudflare-waitlist-worker/worker.js):
 *   - Durable KV write succeeded -> HTTP 201 { ok: true, stored: true, status: "recorded", id }
 *   - Missing or failed KV write -> HTTP 503 { ok: false, stored: false, error: "..." }
 *
 * Required Cloudflare Pages binding (configure in Dashboard or wrangler.toml):
 *   - env.WAITLIST_KV (or env.VERGEDOCS_WAITLIST) — Cloudflare KV Namespace
 * Optional:
 *   - env.WAITLIST_WEBHOOK_URL — HTTPS webhook URL for instant lead alerts
 *
 * © 2026 VergeDocs — https://vergedocs.com
 */

const MAX_BODY_BYTES = 8 * 1024; // 8 KiB
const STRICT_EMAIL_RE =
  /^[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/i;

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff"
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

export async function onRequestPost(context) {
  const { request, env } = context;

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
  const slot = cleanText(body.slot, 120);
  const product = cleanText(body.product, 200) || slot;
  const price = cleanText(body.price, 80);
  const page = cleanText(body.page, 200);
  const notes = cleanText(body.notes, 1000);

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

  const kv = env && (env.WAITLIST_KV || env.VERGEDOCS_WAITLIST);
  if (!kv || typeof kv.put !== "function") {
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
    country: request.cf && typeof request.cf.country === "string" ? request.cf.country : null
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

export async function onRequestGet() {
  return jsonResponse({ ok: false, stored: false, error: "Method not allowed. Use POST." }, 405);
}
