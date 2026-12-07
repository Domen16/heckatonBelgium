"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ActionResult } from "@/lib/api/result";
import type { components } from "@/lib/api/schema";

type WatchIn = components["schemas"]["WatchIn"];
type WatchPatch = components["schemas"]["WatchPatch"];

function refresh() {
  revalidatePath("/watches");
  revalidatePath("/feed");
}

export async function createWatch(body: WatchIn): Promise<ActionResult<{ id: number; delivered: number }>> {
  const r = await toResult(() => unwrap<{ id: number; delivered: number }>(api().POST("/watches", { body })));
  if (r.ok) refresh();
  return r;
}

export async function updateWatch(
  id: number,
  body: WatchPatch,
): Promise<ActionResult<{ id: number; updated: string[]; delivered: number }>> {
  const r = await toResult(() =>
    unwrap<{ id: number; updated: string[]; delivered: number }>(
      api().PATCH("/watches/{wid}", { params: { path: { wid: id } }, body }),
    ),
  );
  if (r.ok) refresh();
  return r;
}

export async function setWatchActive(id: number, active: boolean): Promise<ActionResult<unknown>> {
  const r = active
    ? await toResult(() => unwrap(api().PATCH("/watches/{wid}", { params: { path: { wid: id } }, body: { active: true } })))
    : await toResult(() => unwrap(api().POST("/watches/{wid}/disable", { params: { path: { wid: id } } })));
  if (r.ok) refresh();
  return r;
}
