import type { Metadata } from "next";
import Link from "next/link";
import { ChevronRight, Database, GitMerge, Inbox } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { ResolverProposal, SourceRow } from "@/lib/api/models";
import { PageHeader } from "@/components/page-header";
import { ErrorPanel } from "@/components/error-panel";
import { EmptyState } from "@/components/empty-state";
import { Panel } from "@/components/panel";
import { ToneBadge } from "@/components/tone-badge";
import { timeAgo } from "@/lib/format";

export const metadata: Metadata = { title: "Review queue" };

/** Everything waiting for a person: sources to approve (four-eyes) and graph bubbles that may be the same thing. */
export default async function ReviewPage() {
  const [me, s, q] = await Promise.all([
    getMe(),
    toResult(() => unwrap<SourceRow[]>(api().GET("/sources"))),
    toResult(() => unwrap<ResolverProposal[]>(api().GET("/graph/resolver/queue"))),
  ]);
  const approver = can(me, "approve");
  const waiting = s.ok ? s.data.filter((x) => x.status === "proposed") : [];
  const pairs = q.ok ? q.data : [];

  return (
    <div data-full>
      <PageHeader
        title="Review queue"
        description={
          approver
            ? "Decisions waiting for an approver. Open an item to decide; every decision needs a reason and is logged."
            : "What is waiting for an approver. You can look; an approver decides."
        }
      />
      {waiting.length === 0 && pairs.length === 0 && s.ok && q.ok ? (
        <EmptyState icon={Inbox} title="Nothing to review">
          New sources and possible duplicates in the knowledge graph show up here.
        </EmptyState>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[24rem_minmax(0,1fr)]">
          <Panel title={`Sources waiting for approval (${waiting.length})`} icon={Database} hint="A different person than the proposer must approve (four-eyes).">
            {!s.ok ? (
              <ErrorPanel title="Could not load sources" message={s.message} />
            ) : waiting.length === 0 ? (
              <p className="text-sm text-muted-foreground">None.</p>
            ) : (
              <ul className="divide-y">
                {waiting.map((x) => (
                  <li key={x.id}>
                    <Link href={`/sources/${x.id}`} className="-mx-2 flex items-center gap-3 rounded-md px-2 py-2.5 hover:bg-muted/60">
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{x.name}</span>
                        <span className="block text-xs text-muted-foreground">
                          {x.publisher} · {x.type.replace("_", " ")} · proposed {timeAgo(x.updated_at)}
                        </span>
                      </span>
                      <ToneBadge tone="warning">Waiting</ToneBadge>
                      <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel
            title={`Possible duplicates in the knowledge graph (${pairs.length})`}
            icon={GitMerge}
            hint="The resolver was not sure these are the same thing."
            actions={
              pairs.length > 0 && (
                <Link href="/graph?tab=review" className="text-sm font-medium text-brand-strong hover:underline">
                  Decide in the graph →
                </Link>
              )
            }
          >
            {!q.ok ? (
              <ErrorPanel title="Could not load the resolver queue" message={q.message} />
            ) : pairs.length === 0 ? (
              <p className="text-sm text-muted-foreground">None.</p>
            ) : (
              <ul className="grid gap-2 md:grid-cols-2 2xl:grid-cols-3">
                {pairs.map((p) => (
                  <li key={p.id} className="rounded-md border bg-surface px-3 py-2 text-sm">
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="truncate font-medium" title={p.merge_this.name}>{p.merge_this.name}</span>
                      <span className="shrink-0 text-muted-foreground">→</span>
                      <span className="truncate font-medium" title={p.into_this.name}>{p.into_this.name}</span>
                    </span>
                    <span className="mt-0.5 block text-xs text-muted-foreground">
                      {p.merge_this.kind} · score {p.score.toFixed(2)}
                      {p.llm_suggestion && ` · AI says ${p.llm_suggestion}`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}
