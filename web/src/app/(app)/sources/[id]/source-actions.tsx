"use client";

import { Ban, Check, RotateCcw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ReasonDialog } from "@/components/reason-dialog";
import type { SourceStatus } from "@/lib/api/models";
import { allowedActions, type SourceAction } from "@/lib/domain/sources";
import { setSourceStatus } from "../actions";

const ACTIONS: Record<
  SourceAction,
  { label: string; icon: typeof Check; title: string; done: string; destructive?: boolean; variant?: "default" | "outline" }
> = {
  approve: { label: "Approve", icon: Check, title: "Approve this source", done: "Source approved: it will be collected from now on" },
  reject: { label: "Reject", icon: X, title: "Reject this source", done: "Source rejected", destructive: true, variant: "outline" },
  disable: { label: "Disable", icon: Ban, title: "Disable this source", done: "Source disabled: its data disappears from answers, feeds and digests", destructive: true, variant: "outline" },
  reopen: { label: "Send back to proposed", icon: RotateCcw, title: "Send back to proposed", done: "Source is proposed again and needs a new approval", variant: "outline" },
};


export function SourceActions({
  id,
  name,
  status,
  permissions,
  fourEyesBlocked,
}: {
  id: number;
  name: string;
  status: SourceStatus;
  permissions: string[];
  fourEyesBlocked: boolean;
}) {
  const allowed = allowedActions(status, permissions);
  if (!allowed.length) {
    return <p className="text-xs text-muted-foreground">Your role can view this source but not change its status.</p>;
  }
  return (
    <div className="flex flex-wrap gap-2">
      {allowed.map((a) => {
        const s = ACTIONS[a];
        const Icon = s.icon;
        return (
          <ReasonDialog
            key={a}
            title={s.title}
            description={
              <>
                <span className="font-medium text-foreground">{name}</span>
                {a === "approve" && fourEyesBlocked && (
                  <span className="mt-2 block text-warning">
                    You put this source into &lsquo;proposed&rsquo;, so the four-eyes rule will refuse your approval. Ask another approver.
                  </span>
                )}
              </>
            }
            confirmLabel={s.label}
            destructive={s.destructive}
            successMessage={s.done}
            onConfirm={(reason) => setSourceStatus(id, a, reason)}
            trigger={
              <Button variant={s.variant ?? "default"}>
                <Icon aria-hidden /> {s.label}
              </Button>
            }
          />
        );
      })}
    </div>
  );
}
