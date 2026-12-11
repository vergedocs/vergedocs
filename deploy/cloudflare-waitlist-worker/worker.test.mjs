import test from "node:test";
import assert from "node:assert/strict";
import worker, {
  constantTimeEqual,
  escapeCsvCell,
  isAllowedOrigin,
  isValidEmail,
  stripControlChars
} from "./worker.js";

function createMockKv(initialEntries = {}) {
  const store = new Map(Object.entries(initialEntries));
  return {
    store,
    async put(key, value) {
      store.set(key, String(value));
    },
    async get(key) {
      return store.has(key) ? store.get(key) : null;
    },
    async list({ prefix = "", cursor } = {}) {
      const matching = [...store.keys()]
        .filter((k) => k.startsWith(prefix))
        .sort();
      const pageSize = 2; // Small page size to exercise pagination in tests
      const offset = cursor ? Number(cursor) : 0;
      const slice = matching.slice(offset, offset + pageSize);
      const nextOffset = offset + slice.length;
      const done = nextOffset >= matching.length;
      return {
        keys: slice.map((name) => ({ name })),
        list_complete: done,
        ...(done ? {} : { cursor: String(nextOffset) })
      };
    }
  };
}

test("GET /api/waitlist/health returns 200 with zero counts and zero secrets", async () => {
  const kv = createMockKv({
    "lead:2026-12-10T00:00:00.000Z:abcd1234abcd1234": JSON.stringify({ email: "secret@example.com" })
  });
  const env = { VERGEDOCS_WAITLIST: kv, ADMIN_EXPORT_TOKEN: "super-secret-token" };
  const req = new Request("https://vergedocs.com/api/waitlist/health", { method: "GET" });
  const res = await worker.fetch(req, env);

  assert.equal(res.status, 200);
  const body = await res.json();
  assert.deepEqual(body, { ok: true, service: "vergedocs-waitlist" });
  assert.equal("count" in body, false);
  assert.equal(JSON.stringify(body).includes("super-secret-token"), false);
});

test("OPTIONS /api/waitlist handles CORS preflight for allowed and disallowed origins", async () => {
  const env = { VERGEDOCS_WAITLIST: createMockKv() };

  for (const origin of [
    "https://vergedocs.com",
    "https://www.vergedocs.com",
    "https://abc123.vergedocs.pages.dev"
  ]) {
    const req = new Request("https://vergedocs.com/api/waitlist", {
      method: "OPTIONS",
      headers: { Origin: origin }
    });
    const res = await worker.fetch(req, env);
    assert.equal(res.status, 204);
    assert.equal(res.headers.get("Access-Control-Allow-Origin"), origin);
    assert.match(res.headers.get("Access-Control-Allow-Methods") || "", /POST/);
  }

  for (const badOrigin of [
    "https://evil.example",
    "https://vergedocs.com.evil.example",
    "http://vergedocs.com",
    "https://bad.vergedocs.pages.dev.evil.com"
  ]) {
    const req = new Request("https://vergedocs.com/api/waitlist", {
      method: "OPTIONS",
      headers: { Origin: badOrigin }
    });
    const res = await worker.fetch(req, env);
    assert.equal(res.status, 403);
    assert.equal(res.headers.get("Access-Control-Allow-Origin"), null);
  }
});

test("POST /api/waitlist stores normalized lead JSON in KV and returns 201", async () => {
  const kv = createMockKv();
  const env = { VERGEDOCS_WAITLIST: kv };

  const req = new Request("https://vergedocs.com/api/waitlist", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Origin": "https://vergedocs.com"
    },
    body: JSON.stringify({
      email: "  CPA.Lead@FirmExample.COM \r\n",
      company: "Northstar\x00 Accounting\tLLP",
      slot: "1099-firm-stripe",
      product: "VergeDocs 1099 IRIS Converter — Practice",
      price: "$149 one-time",
      page: "/tools/1099-converter/",
      notes: "Need 5 seats\x07 before Jan 31"
    })
  });

  const res = await worker.fetch(req, env);
  assert.equal(res.status, 201);
  assert.equal(res.headers.get("Access-Control-Allow-Origin"), "https://vergedocs.com");

  const payload = await res.json();
  assert.equal(payload.ok, true);
  assert.equal(payload.stored, true);
  assert.match(payload.id, /^lead:\d{4}-\d{2}-\d{2}T.+Z:[0-9a-f]{16}$/);

  const rawStored = await kv.get(payload.id);
  assert.ok(rawStored);
  const stored = JSON.parse(rawStored);
  assert.equal(stored.email, "cpa.lead@firmexample.com");
  assert.equal(stored.company, "Northstar Accounting LLP");
  assert.equal(stored.notes, "Need 5 seats before Jan 31");
  assert.equal(stored.slot, "1099-firm-stripe");
  assert.equal(stored.price, "$149 one-time");
  assert.equal(stored.page, "/tools/1099-converter/");
});

test("POST /api/waitlist rejects invalid emails, oversized payloads (>8 KB), and disallowed origins", async () => {
  const kv = createMockKv();
  const env = { VERGEDOCS_WAITLIST: kv };

  // Bad origin
  const badOriginRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: "https://attacker.test" },
      body: JSON.stringify({ email: "valid@company.com" })
    }),
    env
  );
  assert.equal(badOriginRes.status, 403);

  // Oversized body (> 8 KB)
  const bigBody = JSON.stringify({
    email: "valid@company.com",
    notes: "x".repeat(9000)
  });
  const bigRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: bigBody
    }),
    env
  );
  assert.equal(bigRes.status, 413);

  // Invalid emails
  for (const badEmail of [
    "",
    "not-an-email",
    "a@b.c",
    "double..dot@example.com",
    ".leading@example.com",
    "user@bad_domain.com",
    "user@-hyphen.com"
  ]) {
    const res = await worker.fetch(
      new Request("https://vergedocs.com/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: badEmail, company: "Acme" })
      }),
      env
    );
    assert.equal(res.status, 400, `Expected 400 for email: ${badEmail}`);
  }

  assert.equal(kv.store.size, 0);
});

test("GET /api/waitlist fails closed when ADMIN_EXPORT_TOKEN is unset or invalid", async () => {
  const kv = createMockKv({
    "lead:2026-12-10T01:00:00.000Z:0000000000000001": JSON.stringify({
      email: "a@example.com",
      company: "Acme"
    })
  });

  // Token unset in env -> 401
  const resUnset = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "GET",
      headers: { Authorization: "Bearer anything" }
    }),
    { VERGEDOCS_WAITLIST: kv }
  );
  assert.equal(resUnset.status, 401);

  // Missing Authorization header -> 401
  const resMissing = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", { method: "GET" }),
    { VERGEDOCS_WAITLIST: kv, ADMIN_EXPORT_TOKEN: "top-secret-export-key" }
  );
  assert.equal(resMissing.status, 401);

  // Wrong token -> 401
  const resWrong = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "GET",
      headers: { Authorization: "Bearer wrong-token" }
    }),
    { VERGEDOCS_WAITLIST: kv, ADMIN_EXPORT_TOKEN: "top-secret-export-key" }
  );
  assert.equal(resWrong.status, 401);
});

test("GET /api/waitlist lists paginated lead:* keys as JSON and CSV (formula-injection safe)", async () => {
  const kv = createMockKv({
    "other:ignored": JSON.stringify({ email: "ignore@example.com" }),
    "lead:2026-12-10T01:00:00.000Z:0000000000000001": JSON.stringify({
      id: "lead:2026-12-10T01:00:00.000Z:0000000000000001",
      received_at: "2026-12-10T01:00:00.000Z",
      email: "first@example.com",
      company: "=CMD|' /C calc'!A0",
      slot: "scan-relay-single-stripe",
      product: "Scan Relay",
      price: "$99 one-time",
      page: "/tools/scan-relay/",
      notes: "+SUM(A1:A2)",
      country: "US"
    }),
    "lead:2026-12-10T02:00:00.000Z:0000000000000002": JSON.stringify({
      id: "lead:2026-12-10T02:00:00.000Z:0000000000000002",
      received_at: "2026-12-10T02:00:00.000Z",
      email: "second@example.com",
      company: "@evil, \"Inc.\"",
      slot: "1099-standard-stripe",
      product: "1099 Converter",
      price: "$49 one-time",
      page: "/tools/1099-converter/",
      notes: "-2+3",
      country: "CA"
    }),
    "lead:2026-12-10T03:00:00.000Z:0000000000000003": JSON.stringify({
      id: "lead:2026-12-10T03:00:00.000Z:0000000000000003",
      received_at: "2026-12-10T03:00:00.000Z",
      email: "third@example.com",
      company: "Normal Corp",
      slot: "publisher-rescue-solo-stripe",
      product: "Publisher Rescue",
      price: "$49 one-time",
      page: "/tools/publisher-rescue/",
      notes: "Clean note",
      country: "US"
    })
  });
  const env = { VERGEDOCS_WAITLIST: kv, ADMIN_EXPORT_TOKEN: "export-token-123" };

  // JSON export (paginates past pageSize=2 and skips other:ignored)
  const jsonRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "GET",
      headers: { Authorization: "Bearer export-token-123" }
    }),
    env
  );
  assert.equal(jsonRes.status, 200);
  const jsonData = await jsonRes.json();
  assert.equal(jsonData.ok, true);
  assert.equal(jsonData.count, 3);
  assert.equal(jsonData.leads.length, 3);
  assert.equal(jsonData.leads[0].email, "first@example.com");
  assert.equal(jsonData.leads[2].email, "third@example.com");

  // CSV export (formula-injection safe)
  const csvRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist?format=csv", {
      method: "GET",
      headers: { Authorization: "Bearer export-token-123" }
    }),
    env
  );
  assert.equal(csvRes.status, 200);
  assert.match(csvRes.headers.get("Content-Type") || "", /^text\/csv/);
  const csvText = await csvRes.text();
  const lines = csvText.trim().split("\r\n");
  assert.equal(lines.length, 4); // header + 3 leads
  assert.equal(lines[0], "id,received_at,email,company,slot,product,price,page,notes,country");
  assert.ok(lines[1].includes("'=CMD|' /C calc'!A0"), "Leading '=' must be neutralized");
  assert.ok(lines[1].includes("'+SUM(A1:A2)"), "Leading '+' must be neutralized");
  assert.ok(lines[2].includes("\"'@evil, \"\"Inc.\"\"\""), "Leading '@' + quotes/comma must be neutralized & quoted");
  assert.ok(lines[2].includes("'-2+3"), "Leading '-' must be neutralized");
});

test("Helper unit assertions (constantTimeEqual, escapeCsvCell, stripControlChars, isValidEmail, isAllowedOrigin)", () => {
  assert.equal(constantTimeEqual("abc123", "abc123"), true);
  assert.equal(constantTimeEqual("abc123", "abc124"), false);
  assert.equal(constantTimeEqual("abc", "abcd"), false);
  assert.equal(escapeCsvCell("=HYPERLINK()"), "'=HYPERLINK()");
  assert.equal(escapeCsvCell("\t=1+1"), "'\t=1+1");
  assert.equal(stripControlChars("hello\x00\x1fworld\r\nnow", 50), "helloworld now");
  assert.equal(isValidEmail("ops@vergedocs.com"), true);
  assert.equal(isValidEmail("bad@localhost"), false);
  assert.equal(isAllowedOrigin("https://preview-42.vergedocs.pages.dev"), true);
  assert.equal(isAllowedOrigin("https://vergedocs.pages.dev.evil.com"), false);
});

test("POST /api/waitlist returns HTTP 503 { ok: false, stored: false } on missing or failing KV (Worker + Pages Function parity)", async () => {
  const { onRequestPost: pagesWaitlistPost } = await import("../../site/functions/api/waitlist.js");

  const validBody = JSON.stringify({
    email: "ops@example.org",
    company: "Northwind Ops",
    slot: "1099-standard-stripe",
    product: "VergeDocs 1099 Standard",
    price: "$49 one-time",
    page: "/tools/1099-converter/"
  });

  const failingKv = {
    async put() {
      throw new Error("KV write timeout");
    }
  };

  // 1. Worker missing KV -> 503 { ok: false, stored: false }
  const wMissing = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: validBody
    }),
    {}
  );
  assert.equal(wMissing.status, 503);
  const wMissingJson = await wMissing.json();
  assert.equal(wMissingJson.ok, false);
  assert.equal(wMissingJson.stored, false);

  // 2. Worker failing KV -> 503 { ok: false, stored: false }
  const wFail = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: validBody
    }),
    { VERGEDOCS_WAITLIST: failingKv }
  );
  assert.equal(wFail.status, 503);
  const wFailJson = await wFail.json();
  assert.equal(wFailJson.ok, false);
  assert.equal(wFailJson.stored, false);

  // 3. Pages Function missing KV -> 503 { ok: false, stored: false }
  const pMissing = await pagesWaitlistPost({
    request: new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: validBody
    }),
    env: {}
  });
  assert.equal(pMissing.status, 503);
  const pMissingJson = await pMissing.json();
  assert.equal(pMissingJson.ok, false);
  assert.equal(pMissingJson.stored, false);

  // 4. Pages Function failing KV -> 503 { ok: false, stored: false }
  const pFail = await pagesWaitlistPost({
    request: new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: validBody
    }),
    env: { WAITLIST_KV: failingKv }
  });
  assert.equal(pFail.status, 503);
  const pFailJson = await pFail.json();
  assert.equal(pFailJson.ok, false);
  assert.equal(pFailJson.stored, false);

  // 5. Pages Function durable KV write -> 201 { ok: true, stored: true, status: "recorded", id }
  const kv = createMockKv();
  const pOk = await pagesWaitlistPost({
    request: new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: validBody
    }),
    env: { WAITLIST_KV: kv }
  });
  assert.equal(pOk.status, 201);
  const pOkJson = await pOk.json();
  assert.equal(pOkJson.ok, true);
  assert.equal(pOkJson.stored, true);
  assert.equal(pOkJson.status, "recorded");
  assert.ok(await kv.get(pOkJson.id));
});
