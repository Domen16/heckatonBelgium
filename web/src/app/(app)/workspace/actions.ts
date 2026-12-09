"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, type ActionResult } from "@/lib/api/result";
import type { Briefing, MyProfile, PersonaWidget, ProfileIn, Workspace } from "@/lib/api/persona-models";

function refresh() {
  revalidatePath("/workspace");
  revalidatePath("/settings/profile");
}

type Saved = MyProfile & { created: boolean; layout_reset: boolean; alerts: { watch: number | null; name?: string; note?: string } | null };

/** Onboarding and later changes: always the logged-in user's own profile (the API allows nothing else). */
export async function saveProfile(body: ProfileIn): Promise<ActionResult<Saved>> {
  const r = await toResult(() => unwrap<Saved>(api().PUT("/me/profile", { body: { ...body, create_alerts: !!body.create_alerts } })));
  if (r.ok) {
    refresh();
    if (r.data.alerts?.watch) revalidatePath("/watches");
  }
  return r;
}

/** My own widget layout; null goes back to my persona's layout. */
export async function saveLayout(widgets: PersonaWidget[] | null): Promise<ActionResult<Workspace>> {
  const r = await toResult(() =>
    unwrap<Workspace>(api().PUT("/me/profile/widgets", { body: { widgets: widgets as never } })),
  );
  if (r.ok) refresh();
  return r;
}

/** A role-specific briefing from one of my persona's templates ($0, nothing stored). */
export async function generateBriefing(template: string): Promise<ActionResult<Briefing>> {
  return toResult(() => unwrap<Briefing>(api().POST("/me/briefing", { body: { template } })));
}

export interface MeetingBrief { id: number; company: string; topic: string | null; markdown: string }

/** Pre-meeting briefing on one company (the Companies agent; a model call of about $0.001, only on click). */
export async function prepareMeetingBrief(companyId: number, topic: string | null): Promise<ActionResult<MeetingBrief>> {
  const r = await toResult(() =>
    unwrap<MeetingBrief>(api().POST("/companies/{cid}/briefing", { params: { path: { cid: companyId } }, body: { topic } })),
  );
  if (r.ok) revalidatePath("/workspace");
  return explainBudget(r, "briefings");
}

export async function loadMeetingBrief(id: number): Promise<ActionResult<MeetingBrief>> {
  return toResult(() => unwrap<MeetingBrief>(api().GET("/meeting-briefs/{bid}", { params: { path: { bid: id } } })));
}
