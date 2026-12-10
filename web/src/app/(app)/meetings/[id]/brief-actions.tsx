"use client";

import { useState } from "react";
import { Loader2, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { useServerAction } from "@/hooks/use-server-action";
import { removeMeeting, writeMeetingBrief } from "../actions";

/** Write (or write again) the brief. A model call of about $0.015 that takes up to a minute, so only on click. */
export function WriteBriefButton({ meetingId, again }: { meetingId: number; again: boolean }) {
  const router = useRouter();
  const [pending, run] = useServerAction();
  return (
    <div className="flex items-center gap-3">
      <Button
        onClick={() => run(() => writeMeetingBrief(meetingId), { success: () => "Brief written and kept with the meeting", onSuccess: () => router.refresh() })}
        disabled={pending}
        variant={again ? "outline" : "default"}
      >
        {pending ? <Loader2 className="animate-spin" aria-hidden /> : again ? <RefreshCw aria-hidden /> : <Sparkles aria-hidden />}
        {again ? "Write again with today's data" : "Write the brief"}
      </Button>
      <span className="text-xs text-muted-foreground" aria-live="polite">
        {pending ? "Collecting the facts and checking every sentence… this takes up to a minute." : "About $0.015; the earlier brief is kept."}
      </span>
    </div>
  );
}

/** Remove a meeting that has no brief yet (a brief is kept, so then the meeting stays). */
export function RemoveMeetingButton({ meetingId }: { meetingId: number }) {
  const router = useRouter();
  const [pending, run] = useServerAction();
  const [sure, setSure] = useState(false);
  return sure ? (
    <span className="flex items-center gap-2 text-sm">
      Remove this meeting?
      <Button size="xs" variant="destructive" disabled={pending} onClick={() => run(() => removeMeeting(meetingId), { success: () => "Meeting removed", onSuccess: () => router.push("/meetings") })}>
        Remove
      </Button>
      <Button size="xs" variant="ghost" onClick={() => setSure(false)}>
        Keep
      </Button>
    </span>
  ) : (
    <Button size="xs" variant="ghost" onClick={() => setSure(true)}>
      <Trash2 aria-hidden /> Remove
    </Button>
  );
}
