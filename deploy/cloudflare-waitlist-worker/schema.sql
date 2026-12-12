-- VergeDocs Waitlist & Early Access Cloudflare D1 Schema
-- Apply locally or remotely with:
--   npx wrangler d1 execute vergedocs-waitlist --remote --file=schema.sql
--
-- © 2026 VergeDocs — https://vergedocs.com

CREATE TABLE IF NOT EXISTS waitlist_leads (
  id TEXT PRIMARY KEY,
  email_norm TEXT NOT NULL UNIQUE,
  email TEXT NOT NULL,
  company TEXT NOT NULL DEFAULT '',
  slot TEXT NOT NULL DEFAULT '',
  product TEXT NOT NULL DEFAULT '',
  price TEXT NOT NULL DEFAULT '',
  page TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  country TEXT,
  doi_token_hash TEXT,
  doi_status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  confirmed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_waitlist_leads_doi_token_hash
  ON waitlist_leads (doi_token_hash);

CREATE INDEX IF NOT EXISTS idx_waitlist_leads_created_at
  ON waitlist_leads (created_at);

CREATE TABLE IF NOT EXISTS suppressed (
  email_norm TEXT PRIMARY KEY,
  reason TEXT NOT NULL DEFAULT 'unsubscribed',
  suppressed_at TEXT NOT NULL
);
