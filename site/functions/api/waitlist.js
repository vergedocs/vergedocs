/**
 * Cloudflare Pages Function: POST /api/waitlist
 * Zero-dependency Early Access & Airgap Evaluation lead capture.
 *
 * Optional Cloudflare Pages bindings (configure in Dashboard or wrangler.toml):
 *   - env.WAITLIST_KV          (Cloudflare KV Namespace for durable storage)
 *   - env.WAITLIST_WEBHOOK_URL (Optional webhook URL for instant lead alerts)
 */

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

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
  return value.trim().replace(/[\r\n\t]+/g, " ").slice(0, maxLen);
}

export async function onRequestPost(context) {
  const { request, env } = context;

  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "Invalid JSON payload." }, 400);
  }

  if (!body || typeof body !== "object") {
    return jsonResponse({ ok: false, error: "Request body must be a JSON object." }, 400);
  }

  const email = cleanText(body.email, 254).toLowerCase();
  const company = cleanText(body.company, 200);
  const slot = cleanText(body.slot, 120);
  const product = cleanText(body.product, 200) || slot;
  const price = cleanText(body.price, 80);
  const page = cleanText(body.page, 200);

  if (!email || !EMAIL_RE.test(email)) {
    return jsonResponse({ ok: false, error: "Please provide a valid work email address." }, 400);
  }

  if (!product) {
    return jsonResponse({ ok: false, error: "Selected product or checkout slot is required." }, 400);
  }

  const receivedAt = new Date().toISOString();
  const id =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

  const record = {
    id,
    email,
    company,
    slot: slot || product,
    product,
    price,
    page,
    received_at: receivedAt,
    country: request.cf && typeof request.cf.country === "string" ? request.cf.country : null
  };

  if (env && env.WAITLIST_KV && typeof env.WAITLIST_KV.put === "function") {
    try {
      const kvKey = `lead:${receivedAt}:${id}`;
      await env.WAITLIST_KV.put(kvKey, JSON.stringify(record));
    } catch {
      // Do not leak storage internals; continue gracefully.
    }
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
      // Webhook errors should never fail lead capture confirmation.
    }
  }

  return jsonResponse({ ok: true, status: "recorded", id }, 200);
}

export async function onRequestGet() {
  return jsonResponse({ ok: false, error: "Method not allowed. Use POST." }, 405);
}
