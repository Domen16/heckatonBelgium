"use client";

import { ChevronRight, ShieldCheck } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import type { RemovedSentence } from "@/lib/api/models";
import { VerifiedSentence } from "./verified-sentence";

/** "Removed by the checks" toggle: what the citation checker and the verifier took out, and why. */
export function RemovedAudit({ removed }: { removed: RemovedSentence[] }) {
  if (!removed.length) {
    return (
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <ShieldCheck className="size-3.5 text-success" aria-hidden /> Nothing was removed by the checks.
      </p>
    );
  }
  return (
    <Collapsible>
      <CollapsibleTrigger className="group flex items-center gap-1.5 rounded text-xs font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <ChevronRight className="size-3.5 transition-transform group-data-[state=open]:rotate-90" aria-hidden />
        {removed.length} sentence{removed.length === 1 ? "" : "s"} removed by the checks
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ul className="mt-2 space-y-2 border-l-2 border-danger/30 pl-3 text-sm">
          {removed.map((r, i) => (
            <li key={i}>
              <VerifiedSentence removed={r} />
            </li>
          ))}
        </ul>
      </CollapsibleContent>
    </Collapsible>
  );
}
