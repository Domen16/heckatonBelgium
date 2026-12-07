"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, type ActionResult } from "@/lib/api/result";

export type DigestPeriod = "daily" | "weekly" | "all";

export async function createDigest(watchId: number, period: DigestPeriod): Promise<ActionResult<{ id: number }>> {
  const r = await toResult(() => unwrap<{ id: number }>(api().POST("/digests", { body: { watch_id: watchId, period } })));
  if (r.ok) revalidatePath("/digests");
  return explainBudget(r, "digests");
}
