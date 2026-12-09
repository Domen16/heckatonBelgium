"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Eye, Loader2, Send, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useServerAction } from "@/hooks/use-server-action";
import { deleteNewsletter, makeIssue } from "../actions";

/** Preview (write an issue, don't send) or Send now (write and send). Each takes about a minute. */
export function IssueButtons({ id, channel }: { id: number; channel: string }) {
  const router = useRouter();
  const [previewing, runPreview] = useServerAction();
  const [sending, runSend] = useServerAction();
  const busy = previewing || sending;
  const open = (d: { id: number }) => router.push(`/newsletters/issues/${d.id}`);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="outline" disabled={busy} onClick={() => runPreview(() => makeIssue(id, false), { success: () => "Issue written", onSuccess: open })}>
        {previewing ? <Loader2 className="animate-spin" aria-hidden /> : <Eye aria-hidden />}
        {previewing ? "Writing and checking…" : "Preview an issue"}
      </Button>
      {channel !== "log" && (
        <Button
          disabled={busy}
          onClick={() =>
            runSend(() => makeIssue(id, true), {
              success: (d) => (d.delivery?.status === "sent" ? "Issue written and sent" : `Issue written; sending: ${d.delivery?.status}`),
              onSuccess: open,
            })
          }
        >
          {sending ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
          {sending ? "Writing and sending…" : "Send an issue now"}
        </Button>
      )}
      <span className="text-xs text-muted-foreground">About a minute; one checked agent run per section (≈ $0.002 each).</span>
    </div>
  );
}

export function DeleteNewsletter({ id }: { id: number }) {
  const router = useRouter();
  const [pending, run] = useServerAction();
  const [sure, setSure] = useState(false);
  return (
    <Button
      variant={sure ? "destructive" : "ghost"}
      disabled={pending}
      onBlur={() => setSure(false)}
      onClick={() =>
        sure
          ? run(() => deleteNewsletter(id), { success: () => "Newsletter deleted", onSuccess: () => router.push("/newsletters") })
          : setSure(true)
      }
    >
      <Trash2 aria-hidden /> {sure ? "Delete it and its issues?" : "Delete"}
    </Button>
  );
}
