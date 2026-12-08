"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ActionResult } from "@/lib/api/result";
import type { RecStatus, Recommendation } from "@/lib/api/models";

/** Record what was done with a recommendation (append-only on the API: who, when, note). */
export async function setRecStatus(id: number, status: RecStatus, note: string): Promise<ActionResult<Recommendation>> {
  const r = await toResult(() =>
    unwrap<Recommendation>(
      api().POST("/recommendations/{rec_id}/status", { params: { path: { rec_id: id } }, body: { status, note: note.trim() || null } }),
    ),
  );
  if (r.ok) revalidatePath("/reports", "layout");
  return r;
}
