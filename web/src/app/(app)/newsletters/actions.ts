"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, type ActionResult } from "@/lib/api/result";
import type { components } from "@/lib/api/schema";

type NewsletterIn = components["schemas"]["NewsletterIn"];
type IssueMade = { id: number; title: string; cost_usd: number; delivery: { status: string; detail?: string } | null };

function refresh(id?: number) {
  revalidatePath("/newsletters");
  if (id) revalidatePath(`/newsletters/${id}`);
}

export async function createNewsletter(body: NewsletterIn): Promise<ActionResult<{ id: number }>> {
  const r = await toResult(() => unwrap<{ id: number }>(api().POST("/newsletters", { body })));
  if (r.ok) refresh();
  return r;
}

export async function updateNewsletter(id: number, body: NewsletterIn): Promise<ActionResult<{ id: number }>> {
  const r = await toResult(() =>
    unwrap<{ id: number }>(api().PUT("/newsletters/{nid}", { params: { path: { nid: id } }, body })),
  );
  if (r.ok) refresh(id);
  return r;
}

export async function deleteNewsletter(id: number): Promise<ActionResult<unknown>> {
  const r = await toResult(() => unwrap(api().DELETE("/newsletters/{nid}", { params: { path: { nid: id } } })));
  if (r.ok) refresh();
  return r;
}

/** Write an issue now (one checked agent run per section, about a minute) and send it if asked. */
export async function makeIssue(id: number, send: boolean): Promise<ActionResult<IssueMade>> {
  const r = await toResult(() =>
    unwrap<IssueMade>(api().POST("/newsletters/{nid}/issues", { params: { path: { nid: id } }, body: { send } })),
  );
  if (r.ok) refresh(id);
  return explainBudget(r, "newsletter issues");
}

export async function sendIssue(issueId: number, newsletterId: number): Promise<ActionResult<{ status: string; detail?: string }>> {
  const r = await toResult(() =>
    unwrap<{ status: string; detail?: string }>(
      api().POST("/newsletter-issues/{iid}/send", { params: { path: { iid: issueId } } }),
    ),
  );
  if (r.ok) {
    refresh(newsletterId);
    revalidatePath(`/newsletters/issues/${issueId}`);
  }
  return r;
}
