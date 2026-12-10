"use client";

import { useState } from "react";
import { Loader2, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useServerAction } from "@/hooks/use-server-action";
import type { MeetingNote } from "@/lib/api/meeting-models";
import { fmtDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { addNote, setFollowUpDone } from "../actions";

function AddNote({ meetingId, kind }: { meetingId: number; kind: "note" | "follow_up" }) {
  const [text, setText] = useState("");
  const [pending, run] = useServerAction();
  const id = `add-${kind}`;
  return (
    <form
      className="mt-3 grid gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (!text.trim()) return;
        run(() => addNote(meetingId, kind, text.trim()), { onSuccess: () => setText("") });
      }}
    >
      <Label htmlFor={id} className="sr-only">
        {kind === "note" ? "New note" : "New follow-up"}
      </Label>
      <Textarea id={id} rows={2} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} placeholder={kind === "note" ? "What was said, what to remember…" : "e.g. Send ENGIE the aFRR capacity figures for 7 December"} />
      <Button type="submit" size="sm" variant="outline" className="justify-self-start" disabled={pending || !text.trim()}>
        {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Plus aria-hidden />} {kind === "note" ? "Add note" : "Add follow-up"}
      </Button>
    </form>
  );
}

export function FollowUps({ meetingId, items }: { meetingId: number; items: MeetingNote[] }) {
  const [pending, run] = useServerAction();
  return (
    <div>
      {!items.length ? (
        <p className="text-sm text-muted-foreground">No follow-ups yet.</p>
      ) : (
        <ul className="space-y-2" aria-busy={pending}>
          {items.map((n) => (
            <li key={n.id} className="flex items-start gap-2 text-sm">
              <Checkbox
                id={`fu-${n.id}`}
                checked={n.done}
                onCheckedChange={(v) => run(() => setFollowUpDone(meetingId, n.id, v === true))}
                className="mt-0.5"
              />
              <label htmlFor={`fu-${n.id}`} className={cn("min-w-0 flex-1", n.done && "text-muted-foreground line-through")}>
                {n.text}
                {n.done && n.done_at && <span className="ml-1 text-xs no-underline">(done {fmtDateTime(n.done_at)})</span>}
              </label>
            </li>
          ))}
        </ul>
      )}
      <AddNote meetingId={meetingId} kind="follow_up" />
    </div>
  );
}

export function Notes({ meetingId, items }: { meetingId: number; items: MeetingNote[] }) {
  return (
    <div>
      {!items.length ? (
        <p className="text-sm text-muted-foreground">No notes yet.</p>
      ) : (
        <ul className="divide-y">
          {items.map((n) => (
            <li key={n.id} className="py-2 text-sm">
              <p className="whitespace-pre-wrap">{n.text}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                {n.created_by}, {fmtDateTime(n.created_at)}
              </p>
            </li>
          ))}
        </ul>
      )}
      <AddNote meetingId={meetingId} kind="note" />
    </div>
  );
}
