import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import worker, {
  DEFAULT_RESEND_FROM,
  constantTimeEqual,
  escapeCsvCell,
  isAllowedOrigin,
  isValidEmail,
  sha256Hex,
  stripControlChars
} from "./worker.js";

const SCHEMA_SQL = readFileSync(new URL("./schema.sql", import.meta.url), "utf8");

function createMockD1() {
  const sqlite = new DatabaseSync(":memory:");
  sqlite.exec(SCHEMA_SQL);
  const state = { queryCount: 0, queries: [] };

  return {
    sqlite,
    get queryCount() {
      return state.queryCount;
    },
    get queries() {
      return state.queries;
    },
    resetQueryCount() {
      state.queryCount = 0;
      state.queries = [];
    },
    prepare(sql) {
      let boundParams = [];
      const statementApi = {
        bind(...params) {
          boundParams = params;
          return statementApi;
        },
        async first() {
          state.queryCount += 1;
          state.queries.push(sql);
          const stmt = sqlite.prepare(sql);
          const row = stmt.get(...boundParams);
          return row === undefined ? null : { ...row };
        },
        async all() {
          state.queryCount += 1;
          state.queries.push(sql);
          const stmt = sqlite.prepare(sql);
          const rows = stmt.all(...boundParams);
          return { success: true, results: rows.map((r) => ({ ...r })) };
        },
        async run() {
          state.queryCount += 1;
          state.queries.push(sql);
          const stmt = sqlite.prepare(sql);
          const info = stmt.run(...boundParams);
          return { success: true, meta: { changes: info.changes } };
        }
      };
      return statementApi;
    }
  };
}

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

test("D1 POST /api/waitlist prefers WAITLIST_DB over KV and performs idempotent email deduplication", async () => {
  const db = createMockD1();
  const kv = createMockKv();
  const env = { WAITLIST_DB: db, VERGEDOCS_WAITLIST: kv };

  // First submission -> 201 recorded
  const firstRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Origin: "https://vergedocs.com"
      },
      body: JSON.stringify({
        email: "  Lead.CPA@FirmOne.Example  ",
        company: "Firm One LLP",
        slot: "1099-firm-stripe",
        product: "VergeDocs 1099 IRIS Converter — Practice",
        price: "$149 one-time",
        page: "/tools/1099-converter/",
        notes: "Initial inquiry"
      })
    }),
    env
  );
  assert.equal(firstRes.status, 201);
  const firstJson = await firstRes.json();
  assert.equal(firstJson.ok, true);
  assert.equal(firstJson.stored, true);
  assert.equal(firstJson.status, "recorded");
  assert.equal(firstJson.deduplicated, false);
  assert.equal(firstJson.doi_status, "pending");
  assert.equal(kv.store.size, 0, "KV fallback must not be written when WAITLIST_DB is bound");

  // Second submission with same email (different casing) -> 200 idempotent upsert
  const secondRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Origin: "https://vergedocs.com"
      },
      body: JSON.stringify({
        email: "lead.cpa@firmone.example",
        company: "",
        slot: "1099-firm-stripe",
        product: "VergeDocs 1099 IRIS Converter — Practice",
        notes: "Updated: need 10 seats"
      })
    }),
    env
  );
  assert.equal(secondRes.status, 200);
  const secondJson = await secondRes.json();
  assert.equal(secondJson.ok, true);
  assert.equal(secondJson.stored, true);
  assert.equal(secondJson.status, "updated");
  assert.equal(secondJson.deduplicated, true);
  assert.equal(secondJson.id, firstJson.id, "Upsert must preserve original lead id");

  const rows = db.sqlite.prepare("SELECT * FROM waitlist_leads").all();
  assert.equal(rows.length, 1, "Duplicate email must not create a second row");
  assert.equal(rows[0].email_norm, "lead.cpa@firmone.example");
  assert.equal(rows[0].company, "Firm One LLP", "Empty company on retry must preserve prior company");
  assert.equal(rows[0].notes, "Updated: need 10 seats");
  assert.equal(rows[0].doi_status, "pending");
  assert.match(rows[0].doi_token_hash, /^[0-9a-f]{64}$/);
});

test("D1 suppressed email handling blocks lead storage, Resend dispatch, and DOI confirmation", async () => {
  const db = createMockD1();
  db.sqlite
    .prepare("INSERT INTO suppressed (email_norm, reason, suppressed_at) VALUES (?, ?, ?)")
    .run("opted.out@company.example", "unsubscribed", "2026-12-10T00:00:00.000Z");

  const fetchCalls = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    fetchCalls.push({ url, init });
    return new Response(JSON.stringify({ id: "re_should_not_happen" }), { status: 200 });
  };

  try {
    const res = await worker.fetch(
      new Request("https://vergedocs.com/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: "OPTED.OUT@Company.Example",
          company: "Do Not Contact Inc",
          slot: "scan-relay-single-stripe",
          product: "VergeDocs Scan Relay"
        })
      }),
      { WAITLIST_DB: db, RESEND_API_KEY: "re_test_key_123" }
    );
    assert.equal(res.status, 200);
    const json = await res.json();
    assert.equal(json.ok, true);
    assert.equal(json.stored, false);
    assert.equal(json.suppressed, true);
    assert.equal(json.status, "suppressed");

    const leads = db.sqlite.prepare("SELECT * FROM waitlist_leads").all();
    assert.equal(leads.length, 0, "Suppressed email must not be inserted into waitlist_leads");
    assert.equal(fetchCalls.length, 0, "Suppressed email must not trigger Resend API dispatch");

    // Existing lead added to suppressed later must receive 410 on /api/waitlist/confirm
    const rawToken = "a".repeat(64);
    const tokenHash = await sha256Hex(rawToken);
    db.sqlite
      .prepare(
        `INSERT INTO waitlist_leads
         (id, email_norm, email, company, slot, product, price, page, notes, country, doi_token_hash, doi_status, created_at, confirmed_at)
         VALUES (?, ?, ?, '', '', 'Scan Relay', '', '', '', NULL, ?, 'pending', ?, NULL)`
      )
      .run(
        "lead:2026-12-10T00:00:00.000Z:0001",
        "opted.out@company.example",
        "opted.out@company.example",
        tokenHash,
        "2026-12-10T00:00:00.000Z"
      );

    const confirmRes = await worker.fetch(
      new Request(`https://vergedocs.com/api/waitlist/confirm?token=${rawToken}`, {
        method: "GET",
        headers: { Accept: "application/json" }
      }),
      { WAITLIST_DB: db }
    );
    assert.equal(confirmRes.status, 410);
    const confirmJson = await confirmRes.json();
    assert.equal(confirmJson.confirmed, false);
    assert.equal(confirmJson.suppressed, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("D1 single-query GET /api/waitlist exports 65 leads as JSON and CSV in 1 query (no KV 50-subrequest cliff)", async () => {
  const db = createMockD1();
  const insertStmt = db.sqlite.prepare(
    `INSERT INTO waitlist_leads
     (id, email_norm, email, company, slot, product, price, page, notes, country, doi_token_hash, doi_status, created_at, confirmed_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );

  for (let i = 1; i <= 65; i += 1) {
    const pad = String(i).padStart(3, "0");
    const email = `lead${pad}@example.org`;
    const company = i === 1 ? "=CMD|' /C calc'!A0" : `Company ${pad}`;
    const notes = i === 2 ? "+SUM(A1:A5)" : `Note ${pad}`;
    const confirmed = i % 2 === 0;
    insertStmt.run(
      `lead:2026-12-10T00:${String(Math.floor(i / 60)).padStart(2, "0")}:${String(i % 60).padStart(2, "0")}.000Z:${pad}`,
      email,
      email,
      company,
      "1099-firm-stripe",
      "VergeDocs 1099 Converter",
      "$149 one-time",
      "/tools/1099-converter/",
      notes,
      "US",
      null,
      confirmed ? "confirmed" : "pending",
      `2026-12-10T00:${String(Math.floor(i / 60)).padStart(2, "0")}:${String(i % 60).padStart(2, "0")}.000Z`,
      confirmed ? "2026-12-10T01:00:00.000Z" : null
    );
  }

  const env = { WAITLIST_DB: db, ADMIN_EXPORT_TOKEN: "d1-admin-token-999" };

  // JSON export — MUST execute exactly 1 D1 query for all 65 rows
  db.resetQueryCount();
  const jsonRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist", {
      method: "GET",
      headers: { Authorization: "Bearer d1-admin-token-999" }
    }),
    env
  );
  assert.equal(jsonRes.status, 200);
  assert.equal(db.queryCount, 1, "D1 JSON export must use a single SQL query");
  const jsonData = await jsonRes.json();
  assert.equal(jsonData.ok, true);
  assert.equal(jsonData.count, 65);
  assert.equal(jsonData.leads.length, 65);
  assert.equal(jsonData.leads[0].email, "lead001@example.org");
  assert.equal(jsonData.leads[0].doi_status, "pending");
  assert.equal(jsonData.leads[1].doi_status, "confirmed");
  assert.equal(jsonData.leads[1].confirmed_at, "2026-12-10T01:00:00.000Z");

  // CSV export — MUST execute exactly 1 D1 query and neutralize CSV formula cells
  db.resetQueryCount();
  const csvRes = await worker.fetch(
    new Request("https://vergedocs.com/api/waitlist?format=csv", {
      method: "GET",
      headers: { Authorization: "Bearer d1-admin-token-999" }
    }),
    env
  );
  assert.equal(csvRes.status, 200);
  assert.equal(db.queryCount, 1, "D1 CSV export must use a single SQL query");
  const csvText = await csvRes.text();
  const lines = csvText.trim().split("\r\n");
  assert.equal(lines.length, 66);
  assert.equal(
    lines[0],
    "id,received_at,email,company,slot,product,price,page,notes,country,doi_status,confirmed_at"
  );
  assert.ok(lines[1].includes("'=CMD|' /C calc'!A0"), "Leading '=' must be neutralized in D1 CSV");
  assert.ok(lines[2].includes("'+SUM(A1:A5)"), "Leading '+' must be neutralized in D1 CSV");
  assert.ok(lines[2].endsWith(",confirmed,2026-12-10T01:00:00.000Z"));
});

test("Resend transactional DOI dispatch + GET /api/waitlist/confirm full end-to-end flow", async () => {
  const db = createMockD1();
  const resendCalls = [];
  const originalFetch = globalThis.fetch;

  globalThis.fetch = async (url, init) => {
    resendCalls.push({ url, init, body: JSON.parse(init.body) });
    return new Response(JSON.stringify({ id: "re_msg_001" }), {
      status: 200,
      headers: { "Content-Type": "application/json" }
    });
  };

  try {
    const env = {
      WAITLIST_DB: db,
      RESEND_API_KEY: "re_test_secret_token"
    };

    const postRes = await worker.fetch(
      new Request("https://vergedocs.com/api/waitlist", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Origin: "https://vergedocs.com"
        },
        body: JSON.stringify({
          email: "compliance@northstar.example",
          company: "Northstar Audit",
          slot: "airgap-eval-request",
          product: "VergeDocs Airgap VPC Evaluation",
          page: "/airgap/"
        })
      }),
      env
    );
    assert.equal(postRes.status, 201);
    const postJson = await postRes.json();
    assert.equal(postJson.ok, true);
    assert.equal(postJson.stored, true);
    assert.equal(postJson.doi_status, "pending");
    assert.equal(postJson.doi_email_sent, true);

    // Assert Resend REST API payload (16 C.F.R. § 316.3 transactional compliance)
    assert.equal(resendCalls.length, 1);
    const call = resendCalls[0];
    assert.equal(call.url, "https://api.resend.com/emails");
    assert.equal(call.init.method, "POST");
    assert.equal(call.init.headers.Authorization, "Bearer re_test_secret_token");
    assert.equal(call.body.from, DEFAULT_RESEND_FROM);
    assert.deepEqual(call.body.to, ["compliance@northstar.example"]);
    assert.match(call.body.subject, /confirm/i);
    assert.doesNotMatch(
      `${call.body.subject} ${call.body.text} ${call.body.html}`,
      /\b(discount|coupon|promo|limited[- ]time|sale|buy now|subscribe now)\b/i,
      "DOI email must contain strictly transactional text (16 C.F.R. § 316.3)"
    );

    const tokenMatch = /https:\/\/vergedocs\.com\/api\/waitlist\/confirm\?token=([0-9a-f]{64})/.exec(
      call.body.text
    );
    assert.ok(tokenMatch, "Resend email text must include transactional DOI confirmation URL");
    const rawToken = tokenMatch[1];

    // Confirm raw token is NEVER stored in plaintext in D1
    const dbRowBefore = db.sqlite
      .prepare("SELECT doi_token_hash, doi_status, confirmed_at FROM waitlist_leads WHERE email_norm = ?")
      .get("compliance@northstar.example");
    assert.notEqual(dbRowBefore.doi_token_hash, rawToken);
    assert.equal(dbRowBefore.doi_token_hash, await sha256Hex(rawToken));
    assert.equal(dbRowBefore.doi_status, "pending");
    assert.equal(dbRowBefore.confirmed_at, null);

    // 1. Browser GET /api/waitlist/confirm?token=... -> 200 HTML confirmation page
    const confirmHtmlRes = await worker.fetch(
      new Request(`https://vergedocs.com/api/waitlist/confirm?token=${rawToken}`, {
        method: "GET",
        headers: { Accept: "text/html" }
      }),
      env
    );
    assert.equal(confirmHtmlRes.status, 200);
    assert.match(confirmHtmlRes.headers.get("Content-Type") || "", /^text\/html/);
    const html = await confirmHtmlRes.text();
    assert.match(html, /Email confirmed/i);
    assert.match(html, /2026 VergeDocs/);

    const dbRowAfter = db.sqlite
      .prepare("SELECT doi_status, confirmed_at FROM waitlist_leads WHERE email_norm = ?")
      .get("compliance@northstar.example");
    assert.equal(dbRowAfter.doi_status, "confirmed");
    assert.ok(dbRowAfter.confirmed_at);

    // 2. Idempotent repeat click with Accept: application/json -> 200 already_confirmed=true
    const confirmRepeatRes = await worker.fetch(
      new Request(`https://vergedocs.com/api/waitlist/confirm?token=${rawToken}`, {
        method: "GET",
        headers: { Accept: "application/json" }
      }),
      env
    );
    assert.equal(confirmRepeatRes.status, 200);
    const repeatJson = await confirmRepeatRes.json();
    assert.equal(repeatJson.ok, true);
    assert.equal(repeatJson.confirmed, true);
    assert.equal(repeatJson.already_confirmed, true);
    assert.equal(repeatJson.doi_status, "confirmed");

    // 3. Re-submitting an already-confirmed email preserves confirmed status & sends ZERO duplicate DOI emails
    const resubRes = await worker.fetch(
      new Request("https://vergedocs.com/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: "compliance@northstar.example",
          notes: "Follow-up note"
        })
      }),
      env
    );
    assert.equal(resubRes.status, 200);
    const resubJson = await resubRes.json();
    assert.equal(resubJson.doi_status, "confirmed");
    assert.equal(resubJson.doi_email_sent, false);
    assert.equal(resendCalls.length, 1, "Already-confirmed lead must not trigger another DOI email");

    // 4. Malformed token -> 400, unknown token -> 404, non-GET -> 405
    const badTokRes = await worker.fetch(
      new Request("https://vergedocs.com/api/waitlist/confirm?token=short", {
        method: "GET",
        headers: { Accept: "application/json" }
      }),
      env
    );
    assert.equal(badTokRes.status, 400);

    const unknownTokRes = await worker.fetch(
      new Request(`https://vergedocs.com/api/waitlist/confirm?token=${"f".repeat(64)}`, {
        method: "GET",
        headers: { Accept: "application/json" }
      }),
      env
    );
    assert.equal(unknownTokRes.status, 404);

    const postConfirmRes = await worker.fetch(
      new Request(`https://vergedocs.com/api/waitlist/confirm?token=${rawToken}`, {
        method: "POST"
      }),
      env
    );
    assert.equal(postConfirmRes.status, 405);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Resend failure is non-fatal when D1 persistence succeeds, and custom RESEND_FROM is respected", async () => {
  const db = createMockD1();
  const captured = [];
  const originalFetch = globalThis.fetch;

  globalThis.fetch = async (url, init) => {
    captured.push({ url, body: JSON.parse(init.body) });
    return new Response(JSON.stringify({ message: "rate limited" }), { status: 429 });
  };

  try {
    const res = await worker.fetch(
      new Request("https://vergedocs.com/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: "ops@resilient.example",
          product: "VergeDocs Studio"
        })
      }),
      {
        WAITLIST_DB: db,
        RESEND_API_KEY: "re_test_key",
        RESEND_FROM: "VergeDocs Ops <ops@mail.vergedocs.com>"
      }
    );
    assert.equal(res.status, 201);
    const json = await res.json();
    assert.equal(json.ok, true);
    assert.equal(json.stored, true);
    assert.equal(json.doi_email_sent, false);
    assert.equal(captured.length, 1);
    assert.equal(captured[0].body.from, "VergeDocs Ops <ops@mail.vergedocs.com>");
    assert.equal(db.sqlite.prepare("SELECT COUNT(*) AS c FROM waitlist_leads").get().c, 1);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Pages Function (/api/waitlist + /api/waitlist/confirm) supports D1 upsert, suppression, DOI confirm, and single-query export", async () => {
  const { onRequestPost: pagesPost, onRequestGet: pagesGet } = await import(
    "../../site/functions/api/waitlist.js"
  );
  const { onRequestGet: pagesConfirmGet } = await import(
    "../../site/functions/api/waitlist/confirm.js"
  );

  const db = createMockD1();
  const resendCalls = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    resendCalls.push({ url, body: JSON.parse(init.body) });
    return new Response(JSON.stringify({ id: "re_pages_001" }), { status: 200 });
  };

  try {
    const env = {
      WAITLIST_DB: db,
      ADMIN_EXPORT_TOKEN: "pages-export-token",
      RESEND_API_KEY: "re_pages_key"
    };

    // 1. Insert lead via Pages Function
    const postRes = await pagesPost({
      request: new Request("https://vergedocs.com/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: "pages.lead@firm.example",
          company: "Pages CPA",
          slot: "1099-standard-stripe",
          product: "VergeDocs 1099 Standard"
        })
      }),
      env
    });
    assert.equal(postRes.status, 201);
    const postJson = await postRes.json();
    assert.equal(postJson.ok, true);
    assert.equal(postJson.stored, true);
    assert.equal(postJson.doi_email_sent, true);
    assert.equal(resendCalls.length, 1);

    // 2. Confirm via site/functions/api/waitlist/confirm.js
    const tokenMatch = /token=([0-9a-f]{64})/.exec(resendCalls[0].body.text);
    assert.ok(tokenMatch);
    const confirmRes = await pagesConfirmGet({
      request: new Request(`https://vergedocs.com/api/waitlist/confirm?token=${tokenMatch[1]}`, {
        method: "GET",
        headers: { Accept: "application/json" }
      }),
      env
    });
    assert.equal(confirmRes.status, 200);
    const confirmJson = await confirmRes.json();
    assert.equal(confirmJson.confirmed, true);
    assert.equal(confirmJson.doi_status, "confirmed");

    // 3. Export via Pages Function GET /api/waitlist (single D1 query)
    db.resetQueryCount();
    const exportRes = await pagesGet({
      request: new Request("https://vergedocs.com/api/waitlist", {
        method: "GET",
        headers: { Authorization: "Bearer pages-export-token" }
      }),
      env
    });
    assert.equal(exportRes.status, 200);
    assert.equal(db.queryCount, 1);
    const exportJson = await exportRes.json();
    assert.equal(exportJson.count, 1);
    assert.equal(exportJson.leads[0].doi_status, "confirmed");

    // 4. Unauthorized GET fails closed with 401
    const unauthRes = await pagesGet({
      request: new Request("https://vergedocs.com/api/waitlist", { method: "GET" }),
      env
    });
    assert.equal(unauthRes.status, 401);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Pages rejects foreign origins before processing the body", async () => {
  const { onRequestPost } = await import("../../site/functions/api/waitlist.js");
  for (const origin of ["https://vergedocs.com.invalid", "null", "https://preview.pages.dev"]) {
    const request = new Request("https://vergedocs.com/api/waitlist", {
      method: "POST", headers: { Origin: origin }, body: "{}"
    });
    assert.equal((await onRequestPost({ request, env: {} })).status, 403);
    assert.equal(request.bodyUsed, false);
  }
});

test("Worker and Pages merge confirmed products without changing the original lead or DOI token", async () => {
  const { onRequestPost } = await import("../../site/functions/api/waitlist.js");
  for (const post of [({ request, env }) => worker.fetch(request, env), onRequestPost]) {
    const db = createMockD1();
    const submit = (product, company) => post({
      env: { WAITLIST_DB: db },
      request: new Request("https://vergedocs.com/api/waitlist", {
        method: "POST", headers: { Origin: "https://qa.vergedocs.pages.dev", "Content-Type": "application/json" },
        body: JSON.stringify({ email: "ops@firm.example", product, company })
      })
    });
    assert.equal((await submit("Studio", "Original")).status, 201);
    db.sqlite.exec("UPDATE waitlist_leads SET doi_status = 'confirmed'");
    const read = () => db.sqlite.prepare("SELECT * FROM waitlist_leads").get();
    const before = read();
    assert.equal((await submit("Studio", "Changed")).status, 200);
    assert.deepEqual(read(), before);
    for (let i = 0; i < 2; i++) {
      const response = await submit("Scan Relay", "Changed");
      assert.equal(response.status, 200);
      const data = await response.json();
      assert.equal(data.stored, true);
      assert.equal(data.doi_status, "confirmed");
      assert.equal(data.doi_email_sent, false);
      assert.equal(data.id, before.id);
      assert.deepEqual({ ...read() }, { ...before, slot: "Studio|Scan Relay", product: "Studio|Scan Relay" });
    }
  }
});

test("Worker and Pages preserve first-touch attribution and deduplicate pending and confirmed slots", async () => {
  const { onRequestPost, onRequestGet } = await import("../../site/functions/api/waitlist.js");
  const fetchWorker = ({ request, env }) => worker.fetch(request, env);
  for (const [post, get] of [[fetchWorker, fetchWorker], [onRequestPost, onRequestGet]]) {
    const db = createMockD1();
    const env = { WAITLIST_DB: db, ADMIN_EXPORT_TOKEN: "test-export-token" };
    const url = "https://vergedocs.com/api/waitlist";
    const submit = async (slot, product, extra = {}) => {
      const response = await post({ env, request: new Request(url, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: "ops@firm.example", slot, product, ...extra })
      }) });
      assert.equal(response.headers.get("X-Robots-Tag"), "noindex");
      const data = await response.json();
      assert.equal(data.stored, true);
      return data;
    };
    await submit("1099-standard-stripe", "1099", {
      utm_source: "search", utm_medium: "cpc", utm_campaign: "wave\u00011",
      ref_code: "PARTNER-123", referrer: "https://example.org/path?private=1"
    });
    const pending = await submit("scan-relay-single-stripe", "Scan Relay", { notes: "Five seats", utm_source: "later" });
    assert.equal(pending.doi_status, "pending");
    db.sqlite.exec("UPDATE waitlist_leads SET doi_status = 'confirmed'");
    await submit("1099-standard-stripe", "1099 (different page)");
    await submit("publisher-rescue-solo-stripe", "Publisher Rescue");
    const rows = db.sqlite.prepare("SELECT * FROM waitlist_leads").all();
    assert.equal(rows.length, 1);
    assert.equal(rows[0].slot, "1099-standard-stripe|scan-relay-single-stripe|publisher-rescue-solo-stripe");
    assert.equal(rows[0].product, "1099|Scan Relay|Publisher Rescue");
    const [notes, attribution] = rows[0].notes.split(" [attribution] ");
    assert.equal(notes, "Five seats");
    assert.deepEqual(JSON.parse(attribution), {
      utm_source: "search", utm_medium: "cpc", utm_campaign: "wave1",
      ref_code: "PARTNER-123", referrer: "https://example.org"
    });
    const csv = await get({ env, request: new Request(url + "?format=csv", {
      headers: { Authorization: "Bearer " + env.ADMIN_EXPORT_TOKEN }
    }) });
    assert.match(await csv.text(), /PARTNER-123/);
  }
});
