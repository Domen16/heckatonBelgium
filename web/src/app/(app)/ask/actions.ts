"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, fail, type ActionResult } from "@/lib/api/result";
import type { AskConversationSummary, AskResult } from "@/lib/api/models";
import { MAX_QUESTION_LENGTH } from "./limits";

/** Asks one question. With a conversation id it is a follow-up there; without, a new saved conversation starts. */
export async function askAction(question: string, conversationId: number | null = null): Promise<ActionResult<AskResult>> {
  const q = question.trim();
  if (q.length < 2) return fail(422, "Type a question first.");
  if (q.length > MAX_QUESTION_LENGTH) return fail(422, `Keep the question under ${MAX_QUESTION_LENGTH} characters.`);
  return explainBudget(
    await toResult(() =>
      unwrap<AskResult>(api().POST("/ask", { body: { question: q, conversation_id: conversationId, save: true } })),
    ),
    "answers",
  );
}

export async function renameConversationAction(id: number, title: string): Promise<ActionResult<AskConversationSummary>> {
  const t = title.trim();
  if (!t) return fail(422, "A title can't be empty.");
  const r = await toResult(() =>
    unwrap<AskConversationSummary>(
      api().PATCH("/ask/conversations/{cid}", { params: { path: { cid: id } }, body: { title: t.slice(0, 120) } }),
    ),
  );
  if (r.ok) revalidatePath("/ask", "layout");
  return r;
}

export async function pinConversationAction(id: number, pinned: boolean): Promise<ActionResult<AskConversationSummary>> {
  const r = await toResult(() =>
    unwrap<AskConversationSummary>(
      api().PATCH("/ask/conversations/{cid}", { params: { path: { cid: id } }, body: { pinned } }),
    ),
  );
  if (r.ok) revalidatePath("/ask", "layout");
  return r;
}

export async function deleteConversationAction(id: number): Promise<ActionResult<{ deleted: number }>> {
  const r = await toResult(() =>
    unwrap<{ deleted: number }>(api().DELETE("/ask/conversations/{cid}", { params: { path: { cid: id } } })),
  );
  if (r.ok) revalidatePath("/ask", "layout");
  return r;
}
