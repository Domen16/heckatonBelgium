"use client";

import { Check, CheckCheck, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useServerAction } from "@/hooks/use-server-action";
import { markAllRead, markRead } from "./actions";

export function MarkReadButton({ id }: { id: number }) {
  const [pending, run] = useServerAction();
  return (
    <Button variant="ghost" size="sm" disabled={pending} onClick={() => run(() => markRead(id))}>
      {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Check aria-hidden />}
      Mark read
    </Button>
  );
}

export function MarkAllReadButton({ disabled }: { disabled?: boolean }) {
  const [pending, run] = useServerAction();
  return (
    <Button
      variant="outline"
      disabled={disabled || pending}
      onClick={() => run(markAllRead, { success: (d) => `${d.marked_read} alert${d.marked_read === 1 ? "" : "s"} marked read` })}
    >
      {pending ? <Loader2 className="animate-spin" aria-hidden /> : <CheckCheck aria-hidden />}
      Mark all read
    </Button>
  );
}
