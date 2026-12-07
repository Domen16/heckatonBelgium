/**
 * The result of a server call, safe to pass to client components (no server-only imports here).
 * Server actions and pages return this instead of throwing, so every caller handles failure the same way.
 */
export type ActionResult<T> = { ok: true; data: T } | { ok: false; status: number; message: string };

export function ok<T>(data: T): ActionResult<T> {
  return { ok: true, data };
}

export function fail(status: number, message: string): ActionResult<never> {
  return { ok: false, status, message };
}

/** Turns the API's 429 (daily LLM budget reached) into a sentence a user understands. */
export function explainBudget<T>(r: ActionResult<T>, what: string): ActionResult<T> {
  if (r.ok || r.status !== 429) return r;
  return { ...r, message: `Today's AI budget is used up, so no new ${what} until tomorrow (UTC). ${r.message}` };
}
