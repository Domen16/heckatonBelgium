"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";
import { fail, type ActionResult } from "@/lib/api/result";
import type { OnboardResult } from "@/lib/api/models";
import type { SourceAction } from "@/lib/domain/sources";
import { safeHttpUrl } from "@/lib/url";

/** Roles and four-eyes are enforced by database triggers; their refusal text comes back as the message. */
export async function setSourceStatus(id: number, action: SourceAction, reason: string): Promise<ActionResult<unknown>> {
  const r = await toResult(() =>
    unwrap(api().POST("/sources/{sid}/{action}", { params: { path: { sid: id, action } }, body: { reason } })),
  );
  revalidatePath("/sources");
  revalidatePath(`/sources/${id}`);
  return r;
}

export async function onboardSource(input: {
  url: string;
  publisher: string;
  name?: string;
  dry_run: boolean;
  robots_exempt_reason?: string;
}): Promise<ActionResult<OnboardResult>> {
  if (!safeHttpUrl(input.url.trim())) return fail(422, "Enter a full web address, starting with https://");
  if (!input.publisher.trim()) return fail(422, "Name the publisher (e.g. European Commission).");
  const r = await toResult(() =>
    unwrap<OnboardResult>(
      api().POST("/onboard", {
        body: {
          url: input.url.trim(),
          publisher: input.publisher.trim(),
          name: input.name?.trim() || null,
          dry_run: input.dry_run,
          robots_exempt_reason: input.robots_exempt_reason?.trim() || null,
        },
      }),
    ),
  );
  if (r.ok && !input.dry_run) revalidatePath("/sources");
  return r;
}
