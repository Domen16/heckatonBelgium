"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { explainBudget, type ActionResult } from "@/lib/api/result";
import type { MeetingBriefFull, MeetingNote } from "@/lib/api/meeting-models";
import type { AskResult } from "@/lib/api/models";

function refresh(id?: number) {
  revalidatePath("/meetings");
  revalidatePath("/workspace");
  if (id) revalidatePath(`/meetings/${id}`);
}

export interface MeetingInput { company_id: number; meeting_on: string; topic: string | null; event_day: string | null }

/** Plan a meeting with a tracked company (only the logged-in user's own). */
export async function planMeeting(body: MeetingInput): Promise<ActionResult<{ id: number; company: string }>> {
  const r = await toResult(() => unwrap<{ id: number; company: string }>(api().POST("/meetings", { body })));
  if (r.ok) refresh();
  return r;
}

export async function removeMeeting(id: number): Promise<ActionResult<null>> {
  const r = await toResult(async () => {
    await unwrap(api().DELETE("/meetings/{mid}", { params: { path: { mid: id } } }));
    return null;
  });
  if (r.ok) refresh();
  return r;
}

/** Write the meeting brief with Ask (a model call of about $0.015, only on click) and keep it with the meeting. */
export async function writeMeetingBrief(id: number): Promise<ActionResult<{ id: number; result: AskResult }>> {
  const r = await toResult(() =>
    unwrap<{ id: number; result: AskResult }>(api().POST("/meetings/{mid}/brief", { params: { path: { mid: id } } })),
  );
  if (r.ok) refresh(id);
  return explainBudget(r, "briefs");
}

export async function loadOlderBrief(meetingId: number, briefId: number): Promise<ActionResult<MeetingBriefFull>> {
  return toResult(() =>
    unwrap<MeetingBriefFull>(api().GET("/meetings/{mid}/briefs/{bid}", { params: { path: { mid: meetingId, bid: briefId } } })),
  );
}

export async function addNote(id: number, kind: "note" | "follow_up", text: string): Promise<ActionResult<MeetingNote>> {
  const r = await toResult(() =>
    unwrap<MeetingNote>(api().POST("/meetings/{mid}/notes", { params: { path: { mid: id } }, body: { kind, text } })),
  );
  if (r.ok) refresh(id);
  return r;
}

export async function setFollowUpDone(meetingId: number, noteId: number, done: boolean): Promise<ActionResult<MeetingNote>> {
  const r = await toResult(() =>
    unwrap<MeetingNote>(api().PATCH("/meeting-notes/{nid}", { params: { path: { nid: noteId } }, body: { done } })),
  );
  if (r.ok) refresh(meetingId);
  return r;
}
