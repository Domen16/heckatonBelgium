"use client";

import { Check, Undo2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ReasonDialog } from "@/components/reason-dialog";
import { decideProposal, undoMerge } from "./actions";

export function ProposalButtons({ id, a, b }: { id: number; a: string; b: string }) {
  const pair = (
    <>
      &ldquo;{a}&rdquo; and &ldquo;{b}&rdquo;
    </>
  );
  return (
    <div className="flex flex-wrap gap-2">
      <ReasonDialog
        title="Merge these two bubbles"
        description={<>Merge {pair} into one. You can undo it later from the merge log.</>}
        confirmLabel="Merge"
        successMessage="Merged"
        onConfirm={(reason) => decideProposal(id, "accept", reason)}
        trigger={
          <Button size="sm">
            <Check aria-hidden /> Same thing: merge
          </Button>
        }
      />
      <ReasonDialog
        title="Keep them apart"
        description={<>Record that {pair} are different things.</>}
        confirmLabel="Keep apart"
        successMessage="Kept apart"
        onConfirm={(reason) => decideProposal(id, "reject", reason)}
        trigger={
          <Button size="sm" variant="outline">
            <X aria-hidden /> Different
          </Button>
        }
      />
    </div>
  );
}

export function UndoMergeButton({ id, from, into }: { id: number; from: string; into: string }) {
  return (
    <ReasonDialog
      title="Undo this merge"
      description={
        <>
          &ldquo;{from}&rdquo; is split from &ldquo;{into}&rdquo; and becomes its own bubble again. The merge stays in the log as history.
        </>
      }
      confirmLabel="Undo merge"
      destructive
      successMessage="Merge undone"
      onConfirm={(reason) => undoMerge(id, reason)}
      trigger={
        <Button size="sm" variant="ghost">
          <Undo2 aria-hidden /> Undo
        </Button>
      }
    />
  );
}
