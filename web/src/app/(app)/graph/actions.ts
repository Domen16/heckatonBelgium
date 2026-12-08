"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { ok, type ActionResult } from "@/lib/api/result";
import type { EntityDetail, EntitySummary, GraphPath } from "@/lib/api/models";
import type { KgPage } from "@/lib/api/kg-models";

export async function getEntity(id: number): Promise<ActionResult<EntityDetail>> {
  return toResult(() => unwrap<EntityDetail>(api().GET("/graph/entity/{eid}", { params: { path: { eid: id } } })));
}

/** Why two entities are connected: the chain of verified lines between them, oldest first (no model). */
export async function getPath(a: number, b: number): Promise<ActionResult<GraphPath>> {
  return toResult(() => unwrap<GraphPath>(api().GET("/graph/path", { params: { query: { a, b } } })));
}

export async function searchEntities(q: string): Promise<ActionResult<EntitySummary[]>> {
  const search = q.trim();
  if (search.length < 2) return ok([]);
  return toResult(() =>
    unwrap<EntitySummary[]>(api().GET("/graph/entities", { params: { query: { search: search.slice(0, 80), limit: 12 } } })),
  );
}

/** Approvers only; the database checks the role and logs who and why. */
export async function decideProposal(id: number, decision: "accept" | "reject", reason: string): Promise<ActionResult<unknown>> {
  const r = await toResult(() =>
    unwrap(api().POST("/graph/resolver/queue/{pid}/{decision}", { params: { path: { pid: id, decision } }, body: { reason } })),
  );
  revalidatePath("/graph");
  return r;
}

export async function undoMerge(id: number, reason: string): Promise<ActionResult<unknown>> {
  const r = await toResult(() =>
    unwrap(api().POST("/graph/resolver/merges/{mid}/undo", { params: { path: { mid: id } }, body: { reason } })),
  );
  revalidatePath("/graph");
  return r;
}

/** The ontology view of one entity (type, canonical id, relevance to Elia, evidence): the Explore side panel. */
export async function getKgPage(id: number): Promise<ActionResult<KgPage>> {
  return toResult(() => unwrap<KgPage>(api().GET("/kg/entity/{eid}", { params: { path: { eid: id } } })));
}
