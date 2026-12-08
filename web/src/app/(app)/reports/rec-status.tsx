"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useServerAction } from "@/hooks/use-server-action";
import type { RecStatus } from "@/lib/api/models";
import { REC_STATUS_LABEL } from "@/lib/domain/reports";
import { setRecStatus } from "./actions";

/** Change a recommendation's status. Dismissing needs a reason (the API refuses it without one). */
export function RecStatusControl({ id, status }: { id: number; status: RecStatus }) {
  const [next, setNext] = useState<RecStatus>(status);
  const [note, setNote] = useState("");
  const [pending, run] = useServerAction();
  const needsNote = next === "dismissed" && !note.trim();
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        run(() => setRecStatus(id, next, note), {
          success: () => `Marked ${REC_STATUS_LABEL[next].toLowerCase()}`,
          onSuccess: () => setNote(""),
        });
      }}
    >
      <Select value={next} onValueChange={(v) => setNext(v as RecStatus)}>
        <SelectTrigger className="h-8 w-36" aria-label="Status">
          <SelectValue>{REC_STATUS_LABEL[next]}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          {(Object.keys(REC_STATUS_LABEL) as RecStatus[]).map((s) => (
            <SelectItem key={s} value={s}>
              {REC_STATUS_LABEL[s]}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Input
        className="h-8 min-w-40 flex-1"
        placeholder={next === "dismissed" ? "Why dismiss? (required)" : "Note (optional)"}
        value={note}
        maxLength={500}
        onChange={(e) => setNote(e.target.value)}
        aria-label="Note"
      />
      <Button type="submit" size="sm" variant="outline" disabled={pending || needsNote || (next === status && !note.trim())}>
        {pending && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
        Save
      </Button>
    </form>
  );
}
