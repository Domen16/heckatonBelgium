"use server";

import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, fail, type ActionResult } from "@/lib/api/result";
import type { AskResult } from "@/lib/api/models";
import type { LiveData } from "@/lib/api/live-models";
import { MAX_QUESTION_LENGTH } from "../ask/limits";

/** The live panels' recent values (polled by the page); panel keys are checked by the API's whitelist. */
export async function liveAction(panels: string[], minutes: number): Promise<ActionResult<LiveData>> {
  if (!panels.length) return fail(422, "Pick at least one panel.");
  return toResult(() =>
    unwrap<LiveData>(api().GET("/live", { params: { query: { panels: panels.join(","), minutes } } })),
  );
}

/** "Draw me ...": the Ask agent picks the chart (make_chart); not saved as an Ask conversation. */
export async function drawAction(request: string): Promise<ActionResult<AskResult>> {
  const q = request.trim();
  if (q.length < 2) return fail(422, "Describe the chart first.");
  if (q.length > MAX_QUESTION_LENGTH) return fail(422, `Keep it under ${MAX_QUESTION_LENGTH} characters.`);
  // everything asked here is a chart request: say so, so Ask's router offers make_chart ("Show the ..." alone does not)
  const question = /\b(chart|plot|graph|visuali[sz]e|draw)\b/i.test(q) ? q : `Draw a chart: ${q}`;
  return explainBudget(
    await toResult(() => unwrap<AskResult>(api().POST("/ask", { body: { question, save: false } }))),
    "answers",
  );
}
