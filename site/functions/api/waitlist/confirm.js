/**
 * Cloudflare Pages Function: GET /api/waitlist/confirm?token=...
 * Transactional double opt-in (DOI) confirmation endpoint backed by Cloudflare D1 (WAITLIST_DB).
 *
 * © 2026 VergeDocs
 */

import { handleConfirmRequest } from "../waitlist.js";

export async function onRequestGet(context) {
  const { request, env } = context;
  return handleConfirmRequest(request, env);
}
