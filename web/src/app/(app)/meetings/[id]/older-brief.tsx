"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import { FileText, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useServerAction } from "@/hooks/use-server-action";
import type { MeetingBriefFull } from "@/lib/api/meeting-models";
import { fmtDateTime } from "@/lib/format";
import { loadOlderBrief } from "../actions";

/** An earlier brief of this meeting, as it was written (its Markdown: the sources are in it). */
export function OlderBrief({ meetingId, briefId, at }: { meetingId: number; briefId: number; at: string }) {
  const [brief, setBrief] = useState<MeetingBriefFull | null>(null);
  const [pending, run] = useServerAction();
  return (
    <>
      <Button size="xs" variant="ghost" disabled={pending} onClick={() => run(() => loadOlderBrief(meetingId, briefId), { onSuccess: setBrief })}>
        {pending ? <Loader2 className="animate-spin" aria-hidden /> : <FileText aria-hidden />} {fmtDateTime(at)}
      </Button>
      <Dialog open={!!brief} onOpenChange={(o) => !o && setBrief(null)}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>Brief written {brief ? fmtDateTime(brief.created_at) : ""}</DialogTitle>
          </DialogHeader>
          {brief && (
            <article className="max-h-[65vh] overflow-y-auto text-sm [&_h1]:hidden [&_h2]:mt-3 [&_h2]:mb-1 [&_h2]:font-semibold [&_li]:ml-4 [&_li]:list-disc [&_p]:mb-2">
              <ReactMarkdown>{brief.markdown}</ReactMarkdown>
            </article>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
