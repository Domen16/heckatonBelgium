"use server";

import { api, toResult, unwrap } from "@/lib/api/server";
import { ok, type ActionResult } from "@/lib/api/result";
import type { SearchResult } from "@/lib/api/models";

/** Search every kind of data at once (full-text in the database, no model). */
export async function searchAll(q: string, limit = 4): Promise<ActionResult<SearchResult | null>> {
  const query = q.trim().slice(0, 200);
  if (query.length < 2) return ok(null);
  return toResult(() => unwrap<SearchResult>(api().GET("/search", { params: { query: { q: query, limit } } })));
}
