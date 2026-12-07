"use server";

import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, fail, type ActionResult } from "@/lib/api/result";
import type { AskResult } from "@/lib/api/models";
import { MAX_QUESTION_LENGTH } from "./limits";

export async function askAction(question: string): Promise<ActionResult<AskResult>> {
  const q = question.trim();
  if (q.length < 3) return fail(422, "Type a question first.");
  if (q.length > MAX_QUESTION_LENGTH) return fail(422, `Keep the question under ${MAX_QUESTION_LENGTH} characters.`);
  return explainBudget(await toResult(() => unwrap<AskResult>(api().POST("/ask", { body: { question: q } }))), "answers");
}
