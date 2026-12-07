import { ShieldX } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { RejectedLine } from "@/lib/api/models";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { predicateLabel } from "@/components/graph/kinds";

/** Lines the checks refused: never in the graph, kept for audit. */
export async function RejectedTab() {
  const r = await toResult(() => unwrap<RejectedLine[]>(api().GET("/graph/rejected", { params: { query: { limit: 200 } } })));
  if (!r.ok) return <ErrorPanel title="Could not load the refused lines" message={r.message} />;
  if (!r.data.length) return <EmptyState icon={ShieldX} title="No refused lines" />;
  return (
    <>
      <p className="mb-3 text-sm text-muted-foreground">
        Lines the extractor proposed but the quote check or the verifier refused. They are never shown in the graph; they stay here for audit.
      </p>
      <ul className="space-y-2">
        {r.data.map((l) => (
          <li key={l.id} className="rounded-lg border bg-card px-4 py-3 text-sm shadow-xs">
            <p>
              <span className="font-medium">{l.subject}</span> <span className="rounded bg-muted px-1 text-xs">{predicateLabel(l.predicate)}</span>{" "}
              <span className="font-medium">{l.object}</span>
            </p>
            {l.quote && <blockquote className="mt-1 border-l-2 border-danger/40 pl-2 text-xs text-muted-foreground italic">&ldquo;{l.quote}&rdquo;</blockquote>}
            <p className="mt-1 text-xs text-danger">
              {l.verdict.replace(/_/g, " ")}
              {l.verdict_reason && `: ${l.verdict_reason}`}
            </p>
          </li>
        ))}
      </ul>
    </>
  );
}
