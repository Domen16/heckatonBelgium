import { Bot, ListChecks } from "lucide-react";
import { api, toResult, unwrap } from "@/lib/api/server";
import type { ResolverProposal } from "@/lib/api/models";
import { EmptyState } from "@/components/empty-state";
import { ErrorPanel } from "@/components/error-panel";
import { EntityName } from "@/components/graph/kind-dot";
import { ToneBadge } from "@/components/tone-badge";
import { ProposalButtons } from "../resolver-buttons";

/** Pairs the resolver was unsure about; approvers decide, everyone else reads along. */
export async function ReviewTab({ canDecide }: { canDecide: boolean }) {
  const r = await toResult(() => unwrap<(ResolverProposal & { advice?: "accept" | "reject" | "unsure"; advice_reason?: string })[]>(api().GET("/graph/resolver/queue")));
  if (!r.ok) return <ErrorPanel title="Could not load the review queue" message={r.message} />;
  if (!r.data.length) return <EmptyState icon={ListChecks} title="Nothing waiting for review" />;
  return (
    <>
      <p className="mb-3 text-sm text-muted-foreground">
        The resolver agent merges certain duplicates itself. These pairs are uncertain, so a person decides.{" "}
        {canDecide ? "Your role can decide." : "Only approvers can decide; you can read along."}
      </p>
      <ul className="space-y-3">
        {r.data.map((q) => (
          <li key={q.id} className="rounded-lg border bg-card p-4 shadow-xs">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <EntityName {...q.merge_this} />
              <span className="text-muted-foreground" aria-hidden>
                ⇄
              </span>
              <EntityName {...q.into_this} />
              <span className="ml-auto rounded bg-muted px-1.5 text-xs tabular-nums">
                {Math.round(q.score * 100)}% · {q.method}
              </span>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">{q.evidence}</p>
            {q.advice && (
              <p className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
                <ToneBadge tone={q.advice === "accept" ? "success" : q.advice === "reject" ? "danger" : "neutral"}>
                  Rules advise: {q.advice}
                </ToneBadge>
                <span className="text-muted-foreground">{q.advice_reason} Advice only: an approver decides.</span>
              </p>
            )}
            {q.llm_suggestion && (
              <p className="mt-2 flex items-start gap-1.5 rounded-md bg-muted px-2.5 py-1.5 text-xs">
                <Bot className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden />
                <span>
                  <span className="font-semibold">
                    Hint from {q.llm_model ?? "the model"}: {q.llm_suggestion}.
                  </span>{" "}
                  {q.llm_reason} It never merges by itself.
                </span>
              </p>
            )}
            {canDecide && (
              <div className="mt-3">
                <ProposalButtons id={q.id} a={q.merge_this.name} b={q.into_this.name} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
